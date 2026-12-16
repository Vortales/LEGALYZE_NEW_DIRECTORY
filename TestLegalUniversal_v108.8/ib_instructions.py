"""IB-only instruction resource resolution; deliberately separate from ID."""
from __future__ import annotations

from pathlib import Path
import config

IB_FILE = "ib.txt"


def paths_for_ib() -> list[Path]:
    out = []
    for base in (getattr(config, "BUNDLE_DATA_DIR", None),
                 Path(__file__).resolve().parent / "data",
                 getattr(config, "DATA_DIR", None),
                 getattr(config, "RESOURCE_DIR", None)):
        if not base:
            continue
        candidate = Path(base) / "instructions" / IB_FILE
        if candidate.is_file() and candidate not in out:
            out.append(candidate)
    return out


def paths_for_record(record) -> list[Path]:
    record = record or {}
    if str(record.get("document_kind") or "").lower() != "ib":
        return []
    return paths_for_ib()


def names_for_ib() -> list[str]:
    return [path.name for path in paths_for_ib()]
