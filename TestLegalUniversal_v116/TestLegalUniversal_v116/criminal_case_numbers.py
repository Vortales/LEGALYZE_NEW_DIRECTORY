"""Neutral persistent registry for criminal-file numbers across case routes."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import tempfile
from typing import Any


def _text(value: Any) -> str:
    return str(value or "").strip()


def registry_root() -> Path:
    """Canonical shared registry directory for Government and IB routes."""
    import storage_paths
    return Path(storage_paths.app_dir()) / "documents"


def reserve(root: str | Path, *, route: str, case_id: str,
            confirmed: str = "") -> str:
    """Return a stable criminal-file number, reserving it in the shared registry.

    An explicitly confirmed number is preserved verbatim. Automatic values are
    the first free four-digit sequence. Registry rows include route and case ID
    so the same case reopens its reservation while different routes do not
    silently reuse generated numbers.
    """
    root = Path(root)
    path = root / "criminal_case_numbers.json"
    route, case_id = _text(route), _text(case_id)
    try:
        payload = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except Exception:
        payload = {}
    rows = [dict(row) for row in (payload.get("reservations") or [])
            if isinstance(row, dict)] if isinstance(payload, dict) else []

    prior = next((row for row in rows
                  if _text(row.get("route")) == route
                  and _text(row.get("case_id")) == case_id), None)
    number = _text(confirmed)
    if prior and _text(prior.get("number")):
        prior_number = _text(prior.get("number"))
        # A confirmed external number supplied after an automatic reservation
        # supersedes the provisional value, without changing its case key.
        if number and number != prior_number:
            prior["number"] = number
            root.mkdir(parents=True, exist_ok=True)
            fd, temporary = tempfile.mkstemp(
                prefix="criminal-numbers-", suffix=".tmp", dir=root)
            try:
                with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
                    json.dump({"reservations": rows}, stream,
                              ensure_ascii=False, indent=2)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(temporary, path)
            finally:
                try:
                    Path(temporary).unlink(missing_ok=True)
                except OSError:
                    pass
            return number
        return prior_number

    number = _text(confirmed)
    used = {_text(row.get("number")) for row in rows if _text(row.get("number"))}
    if not number:
        candidate = 1
        while f"{candidate:04d}" in used:
            candidate += 1
        number = f"{candidate:04d}"
    rows.append({"route": route, "case_id": case_id, "number": number})
    root.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix="criminal-numbers-", suffix=".tmp",
                                     dir=root)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump({"reservations": rows}, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        try:
            Path(temporary).unlink(missing_ok=True)
        except OSError:
            pass
    return number


def confirmed_from_text(*texts: str) -> str:
    """Extract a number only when it is explicitly tied to a criminal case."""
    for text in texts:
        match = re.search(
            r"уголовн\w*\s+дел\w*\s*(?:№|N[оo]?\.?\s*)\s*([A-Za-zА-Яа-яЁё0-9][A-Za-zА-Яа-яЁё0-9./_-]{0,30})",
            str(text or ""), re.IGNORECASE)
        if match:
            return match.group(1).strip(".,;:)")
    return ""
