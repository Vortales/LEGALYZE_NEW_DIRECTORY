"""Compatibility facade for feature-scoped instruction routing.

Government and IB own separate domain resolvers. This module keeps the legacy
Documents-menu API, shared route/section metadata, and the independent IAD/ID
and citizen-OGP attachment routes.
"""
from __future__ import annotations

from pathlib import Path

import diagnostics as diag
import gov_instructions as gov
import ib_instructions as ib
import instruction_resources as resources

SECTION_COMMON = "common"
SECTION_LSPD = "lspd"
SECTION_SHERIFF = "sheriff"
SECTION_GOVERNMENT = "government"
SECTION_FIB = "fib"
SECTION_IB = "ib"
SECTIONS = (SECTION_LSPD, SECTION_SHERIFF, SECTION_GOVERNMENT, SECTION_FIB, SECTION_IB)

SECTION_TITLES = {
    SECTION_COMMON: "IAD-ID общие",
    SECTION_LSPD: "IAD LSPD",
    SECTION_SHERIFF: "IAD Sheriff Department",
    SECTION_GOVERNMENT: "Government Делопроизводство по обращению",
    SECTION_FIB: "ID FIB",
    SECTION_IB: "IB Intelligence Branch",
}
DIR_NAME = "instructions"
FILE_PREFIX = "Инструкции — "

IAD_COMMON_FILE = "iad_common.txt"
IAD_DEPARTMENT_FILES = {
    SECTION_LSPD: "iad_lspd.txt",
    SECTION_SHERIFF: "iad_sheriff.txt",
    SECTION_FIB: "id_fib.txt",
}
GOVERNMENT_COMMON_FILE = gov.GOVERNMENT_COMMON_FILE
GOVERNMENT_MODE_FILES = gov.GOVERNMENT_MODE_FILES
OGP_APPEAL_FILE = "ogp_appeal.txt"
IB_COMMON_FILE = ib.IB_COMMON_FILE
IB_MODE_FILES = ib.IB_MODE_FILES

DEPARTMENT_SECTIONS = {
    "LSPD": SECTION_LSPD,
    "LSCSD": SECTION_SHERIFF,
    "FIB": SECTION_FIB,
}
MODE_SECTIONS = {
    "decree": SECTION_GOVERNMENT,
    "review": SECTION_GOVERNMENT,
    "ib_review": SECTION_IB,
    "ib_situation": SECTION_IB,
}
NUMBER_SECTIONS = (
    ("FIB-ID", SECTION_FIB),
    ("LSPD-IAD", SECTION_LSPD),
    ("LSCSD-IAD", SECTION_SHERIFF),
)


def section_title(section: str) -> str:
    return SECTION_TITLES.get(str(section or "").strip().lower(), "")


def file_name(section: str) -> str:
    """Compatibility filename lookup for a logical section."""
    section = str(section or "").strip().lower()
    if section == SECTION_COMMON:
        return IAD_COMMON_FILE
    if section == SECTION_GOVERNMENT:
        return GOVERNMENT_MODE_FILES["review"]
    if section == SECTION_IB:
        return IB_MODE_FILES["ib_review"]
    return IAD_DEPARTMENT_FILES.get(section, "")


def common_name() -> str:
    """Compatibility accessor for IAD/ID family-common rules."""
    return IAD_COMMON_FILE


def directories() -> list[Path]:
    """Compatibility accessor for bundled instruction directories."""
    return resources.directories()


def _path_by_name(name: str) -> Path | None:
    return resources.path_by_name(name)


def path_of(section: str):
    """Resolve one section file (Government defaults to review for legacy callers)."""
    return _path_by_name(file_name(section))


def common_path():
    """Compatibility accessor for IAD/ID family-common rules."""
    return _path_by_name(IAD_COMMON_FILE)


def _existing(names) -> list[Path]:
    return resources.existing(names)


def paths_for(section: str) -> list[Path]:
    """IAD/ID family-common plus the selected department's instruction.

    For backward compatibility, Government without an explicit mode means the
    review mode. Use :func:`paths_for_mode` when a Government request has mode
    metadata.
    """
    section = str(section or "").strip().lower()
    if section == SECTION_GOVERNMENT:
        return gov.paths_for_mode("review")
    if section == SECTION_IB:
        return ib.paths_for_ib()
    department_file = IAD_DEPARTMENT_FILES.get(section)
    if not department_file:
        return []
    return _existing((IAD_COMMON_FILE, department_file))


def paths_for_mode(mode: str) -> list[Path]:
    """Dispatch a route mode to its Government or IB domain resolver."""
    key = str(mode or "review").strip().lower()
    if key in GOVERNMENT_MODE_FILES:
        return gov.paths_for_mode(key)
    if key in IB_MODE_FILES:
        return ib.paths_for_ib(key)
    return []


def paths_for_ogp_appeal() -> list[Path]:
    """The citizen OGP appeal gets its own file, not Government or IB rules."""
    return _existing((OGP_APPEAL_FILE,))


def paths_for_ib(mode: str = "ib_review") -> list[Path]:
    """Compatibility entry point delegated to the IB-only resolver."""
    return ib.paths_for_ib(mode)


def paths_for_action(action: str, department: str = "", mode: str = "") -> list[Path]:
    """Resolve instruction files from a Documents-menu action identifier."""
    action = str(action or "").strip().lower()
    if action in ("appeal_ogp", "ogp_appeal"):
        return paths_for_ogp_appeal()
    if action in ("review_appeal", "prosecutor_review"):
        return gov.paths_for_mode("review")
    if action in ("prosecutor_decree", "decree"):
        return gov.paths_for_mode("decree")
    if action == "ib_decree":
        return ib.paths_for_ib("ib_situation")
    if action == "ib_appeal":
        return ib.paths_for_ib("ib_review")
    if action == "ib":
        return ib.paths_for_ib(mode or "ib_review")
    if action in ("iad", "id", "iad_id"):
        section = section_of_department(department)
        return paths_for(section) if section else []
    return []


def names_for(section: str) -> list[str]:
    return [Path(path).name for path in paths_for(section)]


def section_of_department(department: str) -> str:
    return DEPARTMENT_SECTIONS.get(str(department or "").strip().upper(), "")


def section_of_mode(mode: str) -> str:
    return MODE_SECTIONS.get(str(mode or "").strip().lower(), "")


def section_of_number(number: str) -> str:
    text = str(number or "").strip().upper()
    for prefix, section in NUMBER_SECTIONS:
        if text.startswith(prefix):
            return section
    return ""


def section_of_record(record) -> str:
    """Identify a pending request's group from persisted metadata."""
    record = record or {}
    section = str(record.get("section") or "").strip().lower()
    if section_title(section):
        return section
    section = section_of_mode(record.get("mode"))
    if section:
        return section
    if str(record.get("document_kind") or "") in ("iad", "id"):
        return (section_of_number(record.get("case_number"))
                or section_of_number(record.get("doc_type")))
    return ""


def paths_for_record(record) -> list[Path]:
    """Route pending requests while preserving feature-specific file ownership."""
    record = record or {}
    action = str(record.get("action") or "").strip().lower()
    kind = str(record.get("document_kind") or "").strip().lower()
    mode = str(record.get("mode") or "").strip().lower()

    if action in ("appeal_ogp", "ogp_appeal") or kind in ("appeal_ogp", "ogp_appeal"):
        paths = paths_for_ogp_appeal()
        label = "appeal_ogp"
    elif (action in ("ib_decree", "ib_appeal", "ib") or kind == "ib"
          or mode in IB_MODE_FILES or section_of_record(record) == SECTION_IB):
        ib_record = dict(record)
        ib_record["document_kind"] = "ib"
        paths = ib.paths_for_record(ib_record)
        label = ib.normalize_mode(mode or action) or "ib_review"
    elif (mode in GOVERNMENT_MODE_FILES
          or section_of_record(record) == SECTION_GOVERNMENT):
        selected_mode = mode or "review"
        paths = gov.paths_for_mode(selected_mode)
        label = f"government_{selected_mode}"
    else:
        section = section_of_record(record)
        paths = paths_for(section) if section else []
        label = section or "unknown"

    if not paths:
        diag.event("instructions.missing", section=label)
    else:
        diag.event("instructions.attached", section=label,
                   files=", ".join(Path(path).name for path in paths))
    return paths


def available(section: str = "") -> bool:
    return bool(paths_for(section))


def note(section: str = "") -> str:
    names = names_for(section) if section else []
    if not names:
        return ""
    return "К заявке прикладываются инструкции: " + ", ".join(f"«{name}»" for name in names)
