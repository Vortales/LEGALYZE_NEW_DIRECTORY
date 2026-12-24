"""Feature-scoped instruction attachment resolver for the Documents menu.

IAD/ID requests receive the family rules and only the selected department's
file. Government review and decree requests receive their genuinely shared
rules plus only the selected mode's file. The OGP appeal has its own single
file. IB receives its common rules plus exactly one mode-specific file.
"""
from __future__ import annotations

from pathlib import Path

import config
import diagnostics as diag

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
GOVERNMENT_COMMON_FILE = "gov_common.txt"
GOVERNMENT_MODE_FILES = {
    "review": "gov_review.txt",
    "decree": "gov_decree.txt",
}
OGP_APPEAL_FILE = "ogp_appeal.txt"
IB_COMMON_FILE = "ib_common.txt"
IB_MODE_FILES = {
    "ib_review": "ib_review.txt",
    "ib_situation": "ib_decree.txt",
}

DEPARTMENT_SECTIONS = {
    "LSPD": SECTION_LSPD,
    "LSCSD": SECTION_SHERIFF,
    "FIB": SECTION_FIB,
}
MODE_SECTIONS = {
    "decree": SECTION_GOVERNMENT, "review": SECTION_GOVERNMENT,
    "ib_review": SECTION_IB, "ib_situation": SECTION_IB,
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
    """IAD/ID family-common file; Government has its own common file."""
    return IAD_COMMON_FILE


def directories() -> list:
    """Folders searched for bundled instruction resources."""
    out = []
    for base in (getattr(config, "BUNDLE_DATA_DIR", None),
                 Path(__file__).resolve().parent / "data",
                 getattr(config, "DATA_DIR", None),
                 getattr(config, "RESOURCE_DIR", None)):
        try:
            if not base:
                continue
            folder = Path(base) / DIR_NAME
            if str(folder) not in [str(p) for p in out]:
                out.append(folder)
        except Exception:
            diag.exception("instructions.directories")
    return out


def _path_by_name(name: str):
    if not name:
        return None
    for folder in directories():
        try:
            candidate = Path(folder) / name
            if candidate.is_file():
                return candidate
        except Exception:
            diag.exception("instructions.path_by_name")
    return None


def path_of(section: str):
    """Resolve one section file (Government defaults to review for legacy callers)."""
    return _path_by_name(file_name(section))


def common_path():
    """Compatibility accessor for IAD/ID family-common rules."""
    return _path_by_name(IAD_COMMON_FILE)


def _existing(names) -> list:
    out = []
    for name in names:
        found = _path_by_name(name)
        if found is not None and str(found) not in [str(p) for p in out]:
            out.append(found)
    return out


def paths_for(section: str) -> list:
    """IAD/ID family-common plus the selected department's instruction.

    For backward compatibility, Government without an explicit mode means the
    review mode. Use :func:`paths_for_mode` when a Government request has mode
    metadata.
    """
    section = str(section or "").strip().lower()
    if section == SECTION_GOVERNMENT:
        return paths_for_mode("review")
    if section == SECTION_IB:
        return paths_for_ib()
    department_file = IAD_DEPARTMENT_FILES.get(section)
    if not department_file:
        return []
    return _existing((IAD_COMMON_FILE, department_file))


def paths_for_mode(mode: str) -> list:
    """Resolve only the instruction family appropriate to this workflow."""
    key = str(mode or "review").strip().lower()
    if key in IB_MODE_FILES:
        return _existing((IB_COMMON_FILE, IB_MODE_FILES[key]))
    own = GOVERNMENT_MODE_FILES.get(key)
    if not own:
        return []
    return _existing((GOVERNMENT_COMMON_FILE, own))


def paths_for_ogp_appeal() -> list:
    """The OGP appeal gets its own instruction and no Government mode rules."""
    return _existing((OGP_APPEAL_FILE,))


def paths_for_ib(mode: str = "ib_review") -> list:
    """Resolve IB common rules plus exactly one IB mode-specific file."""
    key = str(mode or "ib_review").strip().lower()
    own = IB_MODE_FILES.get(key)
    if not own:
        return []
    return _existing((IB_COMMON_FILE, own))


def paths_for_action(action: str, department: str = "", mode: str = "") -> list:
    """Resolve instruction files from a Documents-menu action identifier."""
    action = str(action or "").strip().lower()
    if action in ("appeal_ogp", "ogp_appeal"):
        return paths_for_ogp_appeal()
    if action in ("review_appeal", "prosecutor_review"):
        return paths_for_mode("review")
    if action in ("prosecutor_decree", "decree"):
        return paths_for_mode("decree")
    if action == "ib_decree":
        return paths_for_mode("ib_situation")
    if action == "ib_appeal":
        return paths_for_mode("ib_review")
    if action == "ib":
        return paths_for_mode(mode or "ib_review")
    if action in ("iad", "id", "iad_id"):
        section = section_of_department(department)
        return paths_for(section) if section else []
    return []


def names_for(section: str) -> list:
    return [Path(p).name for p in paths_for(section)]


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


def paths_for_record(record) -> list:
    """Resolve the narrowly scoped files for a pending Documents request."""
    record = record or {}
    action = str(record.get("action") or "").strip().lower()
    kind = str(record.get("document_kind") or "").strip().lower()
    mode = str(record.get("mode") or "").strip().lower()

    if action in ("appeal_ogp", "ogp_appeal") or kind in ("appeal_ogp", "ogp_appeal"):
        paths = paths_for_ogp_appeal()
        label = "appeal_ogp"
    elif (action in ("ib_decree", "ib_appeal", "ib") or kind == "ib"
          or mode in ("ib_review", "ib_situation")
          or section_of_record(record) == SECTION_IB):
        selected_mode = mode or {
            "ib_decree": "ib_situation", "ib_appeal": "ib_review",
        }.get(action, "ib_review")
        paths = paths_for_mode(selected_mode)
        label = selected_mode
    elif mode in GOVERNMENT_MODE_FILES or section_of_record(record) == SECTION_GOVERNMENT:
        paths = paths_for_mode(mode or "review")
        label = f"government_{mode or 'review'}"
    else:
        section = section_of_record(record)
        paths = paths_for(section) if section else []
        label = section or "unknown"

    if not paths:
        diag.event("instructions.missing", section=label)
    else:
        diag.event("instructions.attached", section=label,
                   files=", ".join(Path(p).name for p in paths))
    return paths


def available(section: str = "") -> bool:
    return bool(paths_for(section))


def note(section: str = "") -> str:
    names = names_for(section) if section else []
    if not names:
        return ""
    return "К заявке прикладываются инструкции: " + ", ".join(f"«{n}»" for n in names)
