"""Discover selected prompt packs and their encrypted functional materials.

The folder name is the user-facing selection. Individual ``.enc`` filenames
are deliberately ignored: each functional subfolder must contain exactly one
such file.
"""
from __future__ import annotations

from pathlib import Path, PurePosixPath


PROMPT_FOLDER = "ПРОМТ"
MATERIAL_FOLDERS = {
    "zb": PROMPT_FOLDER,
    "ogp_regulation": "РЕГЛАМЕНТ ОГП",
    "fib_charter": "УСТАВ FIB",
    "sheriff_charter": "УСТАВ LSCSD",
    "lspd_charter": "УСТАВ LSPD",
}


def list_prompt_sets(prompts_dir) -> list[str]:
    """Top-level prompt-pack folders, e.g. ``Memphis``."""
    root = Path(prompts_dir)
    if not root.is_dir():
        return []
    try:
        return sorted(
            (child.name for child in root.iterdir()
             if child.is_dir() and not child.is_symlink()
             and (child / PROMPT_FOLDER).is_dir()
             and not (child / PROMPT_FOLDER).is_symlink()),
            key=str.casefold,
        )
    except OSError:
        return []


def resolve_prompt_set(prompts_dir, selected) -> Path | None:
    """Resolve the selected kit folder, including legacy saved file names.

    Older builds stored a selected filename such as ``Memphis.enc``. Map its
    stem to a same-named pack folder; if that cannot identify a pack, only
    auto-migrate when there is exactly one available pack.
    """
    root = Path(prompts_dir)
    raw = str(selected or "").strip().replace("\\", "/")
    packs = list_prompt_sets(root)
    if not raw:
        return None

    name = PurePosixPath(raw).name
    if name in packs:
        return root / name

    if name.lower().endswith(".enc"):
        stem = name[:-4]
        if stem in packs:
            return root / stem

    if len(packs) == 1:
        return root / packs[0]
    return None


def enc_files(folder) -> list[Path]:
    """Direct, non-symlink ``.enc`` files in one functional folder."""
    directory = Path(folder)
    if not directory.is_dir() or directory.is_symlink():
        return []
    try:
        return sorted(
            (path for path in directory.iterdir()
             if path.is_file() and not path.is_symlink()
             and path.suffix.lower() == ".enc"),
            key=lambda path: path.name.casefold(),
        )
    except OSError:
        return []


def find_single_enc(folder) -> tuple[Path | None, str]:
    """Return the one source file or ``missing``/``multiple`` without guessing."""
    files = enc_files(folder)
    if not files:
        return None, "missing"
    if len(files) != 1:
        return None, "multiple"
    return files[0], ""


def resolve_material_source(prompts_dir, selected_set, material_key):
    """Find a functional source by its containing subfolder, not its filename."""
    folder_name = MATERIAL_FOLDERS.get(str(material_key or ""))
    prompt_set = resolve_prompt_set(prompts_dir, selected_set)
    if prompt_set is None or not folder_name:
        return None, "missing", None
    folder = prompt_set / folder_name
    path, issue = find_single_enc(folder)
    return path, issue, folder
