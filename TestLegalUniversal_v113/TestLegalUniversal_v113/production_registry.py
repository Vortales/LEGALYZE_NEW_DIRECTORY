"""Independent DJA number series for criminal and administrative productions.

Source-material numbers (for example, ``0001``) and the source's shared
Document sequence (``0001-1``, ``0001-2``) are deliberately not managed here.
Each production type has its own counter per initials, shared across dates and
Government/IB routes. The type is also printed as a Cyrillic tail (``-УГ`` or
``-АД``) so separate branch series cannot produce indistinguishable DJA strings.
The final source dossier has its own classification tail (``-АД``, ``-УК`` or
``-К``); those final numbers are managed outside this branch registry.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime
import json
import os
from pathlib import Path
import re
import tempfile
import threading
from typing import Any


ADMINISTRATIVE = "administrative"
CRIMINAL = "criminal"
PRODUCTION_TYPES = frozenset({ADMINISTRATIVE, CRIMINAL})
TYPE_SUFFIX = {CRIMINAL: "УГ", ADMINISTRATIVE: "АД"}
_SUFFIX_TYPE = {value: key for key, value in TYPE_SUFFIX.items()}
_NUMBER_RE = re.compile(
    r"^DJA-(\d{8})([A-ZА-ЯЁ]{1,4})-(\d{2,})(?:-(УГ|АД))?$",
    re.IGNORECASE)
_LOCK = threading.RLock()


def _text(value: Any) -> str:
    return str(value or "").strip()


def normalize_type(value: str) -> str:
    key = _text(value).casefold()
    aliases = {
        "admin": ADMINISTRATIVE,
        "adm": ADMINISTRATIVE,
        "administrative": ADMINISTRATIVE,
        "административное": ADMINISTRATIVE,
        "административный": ADMINISTRATIVE,
        "criminal": CRIMINAL,
        "уголовное": CRIMINAL,
        "уголовный": CRIMINAL,
    }
    result = aliases.get(key, key)
    if result not in PRODUCTION_TYPES:
        raise ValueError("production type must be administrative or criminal")
    return result


def normalize_initials(value: str) -> str:
    initials = re.sub(r"[^A-ZА-ЯЁ]", "", _text(value).upper())
    if not initials:
        raise ValueError("production initials are required")
    return initials[:4]


def registry_root() -> Path:
    import storage_paths
    return Path(storage_paths.app_dir()) / "documents"


def registry_path(root: str | Path | None = None) -> Path:
    return Path(root or registry_root()) / "production_numbers.json"


def parse_number(value: str) -> dict[str, Any] | None:
    match = _NUMBER_RE.fullmatch(_text(value))
    if not match:
        return None
    suffix = (match.group(4) or "").upper()
    return {
        "date": match.group(1),
        "initials": match.group(2).upper(),
        "sequence": int(match.group(3)),
        "production_type": _SUFFIX_TYPE.get(suffix, ""),
        "number": _text(value),
    }


def number_in_use(number: str, root: str | Path | None = None) -> bool:
    """Whether an exact identifier is already held by a production branch."""
    candidate = _text(number).upper()
    if not candidate:
        return False
    path = registry_path(root)
    with _LOCK, _exclusive_registry_lock(path):
        return any(_text(row.get("number")).upper() == candidate
                   and _text(row.get("status")).casefold() != "cancelled"
                   for row in _read(path))


def _reservation_type(row: dict[str, Any]) -> str:
    parsed = parse_number(row.get("number", ""))
    if not parsed:
        raise ValueError("stored production DJA requires registry review")
    declared = _text(row.get("production_type"))
    if declared:
        kind = normalize_type(declared)
        if parsed["production_type"] and parsed["production_type"] != kind:
            raise ValueError("stored DJA suffix conflicts with registry production type")
        return kind
    return parsed["production_type"]


def _read(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    # A damaged registry is not an empty registry: silently resetting it could
    # issue numbers already used in records. Preserve the file for review.
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("reservations", []), list):
        raise ValueError("production number registry has an invalid structure")
    rows = payload.get("reservations", [])
    if any(not isinstance(row, dict) or not _text(row.get("number"))
           for row in rows):
        raise ValueError("production number registry contains an invalid reservation")
    return [dict(row) for row in rows]


@contextmanager
def _exclusive_registry_lock(path: Path):
    """Serialize reservations across processes on both Windows and POSIX."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_name(path.name + ".lock")
    with lock_path.open("a+b") as stream:
        if os.name == "nt":
            import msvcrt
            stream.seek(0, os.SEEK_END)
            if stream.tell() == 0:
                stream.write(b"\\0")
                stream.flush()
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def _write(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix="production-numbers-", suffix=".tmp",
                                     dir=path.parent)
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


def reserve(root: str | Path, *, production_type: str, initials: str,
            source_case_id: str, production_id: str, route: str = "",
            when: datetime | None = None, confirmed: str = "") -> str:
    """Idempotently reserve the first free suffix in the selected DJA series.

    The series key is ``(production_type, initials)``; dates and routes are
    recorded for audit only and do not partition the counter. A caller must
    invoke this only after the production has been legally authorized to start.
    """
    kind = normalize_type(production_type)
    owner = normalize_initials(initials)
    source_id = _text(source_case_id)
    branch_id = _text(production_id)
    route_text = _text(route)
    if not source_id or not branch_id:
        raise ValueError("source case and production identifiers are required")
    now = when or datetime.now()
    date_part = now.strftime("%d%m%Y")
    path = registry_path(root)
    with _LOCK, _exclusive_registry_lock(path):
        rows = _read(path)
        row_types = [_reservation_type(row) for row in rows]
        existing = next((row for row, row_type in zip(rows, row_types)
                         if row_type == kind
                         and _text(row.get("status")).casefold() != "cancelled"
                         and _text(row.get("initials")).upper() == owner
                         and _text(row.get("source_case_id")) == source_id
                         and _text(row.get("production_id")) == branch_id), None)
        if existing:
            number = _text(existing.get("number"))
            parsed_existing = parse_number(number)
            if parsed_existing and parsed_existing["production_type"] == kind:
                return number
            if parsed_existing:
                raise ValueError(
                    "stored production number type requires registry review")

        used: set[int] = set()
        for row, row_type in zip(rows, row_types):
            if _text(row.get("status")).casefold() == "cancelled":
                continue
            parsed = parse_number(row.get("number", ""))
            if row_type == kind and parsed["initials"] == owner:
                used.add(parsed["sequence"])
        # An old DJA without a type suffix or explicit registry type is
        # ambiguous; never assign it to either production series by guessing.
        for row, row_type in zip(rows, row_types):
            if row_type or _text(row.get("status")).casefold() == "cancelled":
                continue
            parsed = parse_number(row.get("number", ""))
            if parsed["initials"] == owner:
                raise ValueError("untyped legacy DJA reservation requires review")

        sequence = 1
        while sequence in used:
            sequence += 1
        number = _text(confirmed)
        if number:
            parsed = parse_number(number)
            if (not parsed or parsed["initials"] != owner
                    or parsed["production_type"] != kind):
                raise ValueError(
                    "confirmed DJA number must match initials and production type")
            if parsed["sequence"] in used:
                raise ValueError("confirmed DJA suffix is already reserved in this production series")
            date_part = parsed["date"]
            sequence = parsed["sequence"]
        else:
            number = (f"DJA-{date_part}{owner}-{sequence:02d}-"
                      f"{TYPE_SUFFIX[kind]}")
        rows.append({
            "production_type": kind,
            "initials": owner,
            "date": date_part,
            "sequence": sequence,
            "number": number,
            "source_case_id": source_id,
            "production_id": branch_id,
            "route": route_text,
            "reserved_at": now.isoformat(timespec="seconds"),
        })
        _write(path, rows)
        return number


def find(root: str | Path, *, production_type: str, initials: str,
         source_case_id: str, production_id: str) -> str:
    kind = normalize_type(production_type)
    owner = normalize_initials(initials)
    path = registry_path(root)
    with _LOCK, _exclusive_registry_lock(path):
        rows = _read(path)
    for row in rows:
        row_type = _reservation_type(row)
        if (row_type == kind
                and _text(row.get("status")).casefold() != "cancelled"
                and _text(row.get("initials")).upper() == owner
                and _text(row.get("source_case_id")) == _text(source_case_id)
                and _text(row.get("production_id")) == _text(production_id)):
            return _text(row.get("number"))
    return ""


def cancel_reservation(root: str | Path, *, production_type: str,
                       initials: str, source_case_id: str,
                       production_id: str, reason: str = "") -> bool:
    """Retain a cancelled reservation in history but free its series suffix.

    Used only to roll back a failed, not-yet-committed atomic transition.
    Existing completed productions must never release their numbers.
    """
    kind = normalize_type(production_type)
    owner = normalize_initials(initials)
    path = registry_path(root)
    with _LOCK, _exclusive_registry_lock(path):
        rows = _read(path)
        for row in rows:
            if (_reservation_type(row) == kind
                    and _text(row.get("status")).casefold() != "cancelled"
                    and _text(row.get("initials")).upper() == owner
                    and _text(row.get("source_case_id")) == _text(source_case_id)
                    and _text(row.get("production_id")) == _text(production_id)):
                row["status"] = "cancelled"
                row["cancelled_at"] = datetime.now().isoformat(timespec="seconds")
                row["cancellation_reason"] = _text(reason)
                _write(path, rows)
                return True
    return False
