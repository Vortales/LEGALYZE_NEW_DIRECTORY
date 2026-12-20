"""Resolve the encrypted legal PDFs required by each Documents workflow.

The common legislation file is attached to every chat request. Department and
regulation PDFs are selected from persisted request metadata so queued sends
and post-restart sends resolve the same kit as the original form.
"""
from __future__ import annotations

from pathlib import Path

import config
import diagnostics as diag
from crypto_utils import decrypt_data_auto


_COMMON = "zb"
_REGULATION = "ogp_regulation"
_DEPARTMENT = {
    "lspd": "lspd_charter",
    "sheriff": "sheriff_charter",
    "fib": "fib_charter",
}
_MATERIALS = {
    _COMMON: (Path("ПРОМТ") / "ЗБ.enc", "ЗБ.pdf"),
    _REGULATION: (Path("РЕГЛАМЕНТ ОГП") / "РОГП.enc", "РОГП.pdf"),
    "fib_charter": (Path("УСТАВ FIB") / "УFIB.enc", "УFIB.pdf"),
    "sheriff_charter": (Path("УСТАВ LSCSD") / "УLSCSD.enc", "УLSCSD.pdf"),
    "lspd_charter": (Path("УСТАВ LSPD") / "УLSPD.enc", "УLSPD.pdf"),
}
_CACHE: dict[tuple, Path] = {}


def _text(record, key: str) -> str:
    return str((record or {}).get(key) or "").strip().lower()


def material_keys_for_record(record=None) -> tuple[str, ...]:
    """Return the ordered legal kit: common base first, then applicable PDF."""
    record = record or {}
    keys = [_COMMON]
    kind = _text(record, "kind")
    action = _text(record, "action")
    mode = _text(record, "mode")
    section = _text(record, "section")
    document_kind = _text(record, "document_kind")
    stage_kind = _text(record, "stage_kind")

    # Only the initial Government review and the dedicated IB regulation gate
    # get the OGP regulation. IB competence explicitly receives common law only.
    if kind == "ib_preflight_regulation":
        keys.append(_REGULATION)
    elif (kind == "intake" and mode == "review" and stage_kind == "intake"
          and document_kind == "gov"):
        keys.append(_REGULATION)

    # IAD and ID are distinguished by the persisted logical section selected
    # from the responsible department; unrelated functions do not inherit a
    # department's charter just because a case number happens to resemble it.
    if document_kind in ("iad", "id") or action in ("iad", "id", "iad_id"):
        department_key = {
            "lspd": "lspd",
            "sheriff": "sheriff",
            "fib": "fib",
        }.get(section)
        if not department_key:
            department = _text(record, "department")
            department_key = {
                "lspd": "lspd",
                "lscsd": "sheriff",
                "sheriff department": "sheriff",
                "fib": "fib",
            }.get(department)
        material_key = _DEPARTMENT.get(department_key or "")
        if material_key:
            keys.append(material_key)

    return tuple(dict.fromkeys(keys))


def required_source_paths(record=None, prompts_dir=None) -> list[Path]:
    """Source .enc paths for the exact request, including missing files."""
    root = Path(prompts_dir or config.PROMPTS_DIR)
    return [root / _MATERIALS[key][0] for key in material_keys_for_record(record)]


def resolve_for_record(record=None, workspace=None, prompts_dir=None):
    """Decrypt required PDFs into an ephemeral secure workspace.

    Returns ``(paths, missing)``. A non-PDF or undecryptable source is reported
    as missing so callers can stop before sending an incomplete legal request.
    Plaintext is never written beside the encrypted source.
    """
    root = Path(prompts_dir or config.PROMPTS_DIR)
    paths: list[Path] = []
    missing: list[str] = []
    if workspace is None or not callable(getattr(workspace, "write", None)):
        raise ValueError("A secure workspace with write(name, bytes) is required")

    for key in material_keys_for_record(record):
        relative, output_name = _MATERIALS[key]
        source = root / relative
        try:
            if not source.is_file():
                missing.append(str(relative).replace("\\", "/"))
                continue
            stat = source.stat()
            workspace_root = getattr(workspace, "path", None)
            cache_key = (str(Path(workspace_root).resolve()) if workspace_root else id(workspace),
                         key, int(stat.st_mtime_ns), int(stat.st_size))
            cached = _CACHE.get(cache_key)
            if cached is not None and cached.is_file():
                paths.append(cached)
                continue
            raw = decrypt_data_auto(source.read_bytes())
            if not raw.startswith(b"%PDF"):
                raise ValueError("decrypted data is not a PDF")
            output = Path(workspace.write(output_name, raw))
            _CACHE[cache_key] = output
            paths.append(output)
            diag.event("law_material.attached", source=str(relative).replace("\\", "/"),
                       name=output_name, bytes=len(raw))
        except Exception as exc:
            missing.append(str(relative).replace("\\", "/"))
            diag.warn("law_material.unavailable",
                      source=str(relative).replace("\\", "/"),
                      error=type(exc).__name__)

    return paths, missing


def display_missing(missing) -> str:
    """A concise user-facing list of unavailable encrypted source files."""
    return ", ".join(str(item) for item in (missing or []))
