"""Resolve the encrypted legal PDFs required by the selected prompt pack.

The user selects a top-level pack folder (for example ``Memphis``). Each
functional subfolder must contain exactly one ``.enc`` file; filenames are not
used to route the material. Plaintext is written only to the secure workspace.
"""
from __future__ import annotations

from pathlib import Path

import config
import diagnostics as diag
from crypto_utils import decrypt_data_auto
import prompt_files


_COMMON = "zb"
_REGULATION = "ogp_regulation"
_DEPARTMENT = {
    "lspd": "lspd_charter",
    "sheriff": "sheriff_charter",
    "fib": "fib_charter",
}
_MATERIALS = {
    _COMMON: ("zb", "ЗБ.pdf"),
    _REGULATION: ("ogp_regulation", "РОГП.pdf"),
    "fib_charter": ("fib_charter", "УFIB.pdf"),
    "sheriff_charter": ("sheriff_charter", "УLSCSD.pdf"),
    "lspd_charter": ("lspd_charter", "УLSPD.pdf"),
}
_CACHE: dict[tuple, Path] = {}


def _text(record, key: str) -> str:
    return str((record or {}).get(key) or "").strip().lower()


def material_keys_for_record(record=None) -> tuple[str, ...]:
    """Return common law first, followed by the sources for this workflow."""
    record = record or {}
    keys = [_COMMON]
    kind = _text(record, "kind")
    action = _text(record, "action")
    mode = _text(record, "mode")
    section = _text(record, "section")
    document_kind = _text(record, "document_kind")
    stage_kind = _text(record, "stage_kind")

    # Government gets OGP regulation only for initial appeal review; IB gets
    # it only for the dedicated regulation preflight, never competence review.
    if kind == "ib_preflight_regulation":
        keys.append(_REGULATION)
    elif (kind == "intake" and mode == "review" and stage_kind == "intake"
          and document_kind == "gov"):
        keys.append(_REGULATION)

    if document_kind in ("iad", "id") or action in ("iad", "id", "iad_id"):
        department_key = {
            "lspd": "lspd",
            "sheriff": "sheriff",
            "fib": "fib",
        }.get(section)
        if not department_key:
            department_key = {
                "lspd": "lspd",
                "lscsd": "sheriff",
                "sheriff department": "sheriff",
                "fib": "fib",
            }.get(_text(record, "department"))
        material_key = _DEPARTMENT.get(department_key or "")
        if material_key:
            keys.append(material_key)

    return tuple(dict.fromkeys(keys))


def _selected_pack(prompts_dir=None, prompt_set=None):
    root = Path(prompts_dir or config.PROMPTS_DIR)
    selected = prompt_set
    if selected is None:
        try:
            selected = config.load_config().get("selected_prompt", "")
        except Exception:
            selected = ""
    return root, prompt_files.resolve_prompt_set(root, selected), str(selected or "").strip()


def required_source_paths(record=None, prompts_dir=None,
                          prompt_set=None) -> list[Path]:
    """Resolve direct source paths; unresolved folders are returned for diagnostics."""
    root, pack, selected = _selected_pack(prompts_dir, prompt_set)
    if pack is None:
        return [root / selected / prompt_files.MATERIAL_FOLDERS[
            _MATERIALS[key][0]] for key in material_keys_for_record(record)]
    paths = []
    for key in material_keys_for_record(record):
        material_key, _ = _MATERIALS[key]
        folder = pack / prompt_files.MATERIAL_FOLDERS[material_key]
        files = prompt_files.enc_files(folder)
        paths.append(files[0] if len(files) == 1 else folder)
    return paths


def _missing_label(pack_name, folder_name, issue, count=0) -> str:
    path = f"{pack_name}/{folder_name}" if pack_name else folder_name
    if issue == "multiple":
        return f"{path} (найдено .enc файлов: {count}; нужен ровно один)"
    return f"{path} (не найден .enc файл)"


def resolve_for_record(record=None, workspace=None, prompts_dir=None,
                       prompt_set=None):
    """Decrypt the exact required source set into an ephemeral workspace.

    Returns ``(paths, missing)``. Missing, ambiguous, non-PDF, or undecryptable
    sources are reported so the caller can block incomplete legal requests.
    """
    paths: list[Path] = []
    missing: list[str] = []
    if workspace is None or not callable(getattr(workspace, "write", None)):
        raise ValueError("A secure workspace with write(name, bytes) is required")

    root, pack, selected = _selected_pack(prompts_dir, prompt_set)
    if pack is None:
        missing.append(f"{selected or '(комплект не выбран)'}/ПРОМТ")
        return paths, missing

    for key in material_keys_for_record(record):
        material_key, output_name = _MATERIALS[key]
        folder_name = prompt_files.MATERIAL_FOLDERS[material_key]
        source, issue = prompt_files.find_single_enc(pack / folder_name)
        if source is None:
            count = len(prompt_files.enc_files(pack / folder_name))
            missing.append(_missing_label(pack.name, folder_name, issue, count))
            continue
        try:
            stat = source.stat()
            workspace_root = getattr(workspace, "path", None)
            cache_key = (
                str(Path(workspace_root).resolve()) if workspace_root else id(workspace),
                key,
                str(source.resolve()),
                int(stat.st_mtime_ns),
                int(stat.st_size),
            )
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
            diag.event("law_material.attached",
                       source=f"{pack.name}/{folder_name}",
                       name=output_name, bytes=len(raw))
        except Exception as exc:
            missing.append(_missing_label(pack.name, folder_name, "invalid"))
            diag.warn("law_material.unavailable",
                      source=f"{pack.name}/{folder_name}",
                      error=type(exc).__name__)

    return paths, missing


def display_missing(missing) -> str:
    """A concise user-facing list of unavailable encrypted source folders."""
    return ", ".join(str(item) for item in (missing or []))
