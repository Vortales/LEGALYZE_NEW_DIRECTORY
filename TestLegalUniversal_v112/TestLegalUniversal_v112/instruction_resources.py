"""Shared file-system lookup for instruction resources.

This module knows where packaged instruction files live, but it does not choose
Government, IB, IAD/ID, or OGP rules. Domain resolvers own those decisions.
"""
from __future__ import annotations

from pathlib import Path

import config
import diagnostics as diag

DIR_NAME = "instructions"


def directories() -> list[Path]:
    """Return resource folders in the same priority order used by the app."""
    out: list[Path] = []
    for base in (
        getattr(config, "BUNDLE_DATA_DIR", None),
        Path(__file__).resolve().parent / "data",
        getattr(config, "DATA_DIR", None),
        getattr(config, "RESOURCE_DIR", None),
    ):
        try:
            if not base:
                continue
            folder = Path(base) / DIR_NAME
            if str(folder) not in [str(path) for path in out]:
                out.append(folder)
        except Exception:
            diag.exception("instruction_resources.directories")
    return out


def path_by_name(name: str) -> Path | None:
    """Find the first existing instruction resource with this basename."""
    if not name:
        return None
    for folder in directories():
        try:
            candidate = folder / name
            if candidate.is_file():
                return candidate
        except Exception:
            diag.exception("instruction_resources.path_by_name")
    return None


def existing(names) -> list[Path]:
    """Resolve names in order, omitting missing and duplicate resources."""
    out: list[Path] = []
    for name in names:
        found = path_by_name(name)
        if found is not None and str(found) not in [str(path) for path in out]:
            out.append(found)
    return out
