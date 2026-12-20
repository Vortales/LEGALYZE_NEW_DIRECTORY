"""Safe discovery and resolution for the main prompt files.

The application stores regulatory source files below ``prompts/ПРОМТ`` too;
those files must not accidentally appear as selectable main prompts.
"""
from __future__ import annotations

from pathlib import Path, PurePosixPath


_PROMPT_DIR_NAME = "ПРОМТ"
_RESERVED_LEGAL_NAMES = frozenset({
    "зб.enc", "рогп.enc", "уfib.enc", "уlscsd.enc", "уlspd.enc",
})
_IGNORED_SUFFIXES = frozenset({".pdfenc", ".tmp"})


def _is_selectable(path: Path) -> bool:
    name = path.name
    return (
        path.is_file()
        and not path.is_symlink()
        and not name.startswith(".")
        and path.suffix.lower() not in _IGNORED_SUFFIXES
        and name.casefold() not in _RESERVED_LEGAL_NAMES
    )


def list_prompt_files(prompts_dir) -> list[str]:
    """List root prompts and prompts in the dedicated ``ПРОМТ`` subfolder.

    Paths are returned relative to ``prompts_dir`` with POSIX separators, so
    the saved selection remains stable on Windows and other platforms.
    """
    root = Path(prompts_dir)
    if not root.exists():
        return []

    found: set[str] = set()
    search_roots = (root, root / _PROMPT_DIR_NAME)
    for folder in search_roots:
        if not folder.is_dir():
            continue
        try:
            for path in folder.iterdir():
                if not _is_selectable(path):
                    continue
                try:
                    found.add(path.relative_to(root).as_posix())
                except ValueError:
                    continue
        except OSError:
            continue
    return sorted(found, key=str.casefold)


def resolve_prompt_source(prompts_dir, selected) -> Path | None:
    """Resolve a saved selection, including legacy basenames after a move.

    Only a root-level file or a file directly inside ``ПРОМТ`` is accepted.
    A former root selection such as ``Memphis.enc`` transparently falls back
    to ``ПРОМТ/Memphis.enc`` if the root copy no longer exists.
    """
    root = Path(prompts_dir)
    raw = str(selected or "").strip().replace("\\", "/")
    if not raw or ":" in raw:
        return None
    relative = PurePosixPath(raw)
    if relative.is_absolute() or any(part in ("", ".", "..") for part in relative.parts):
        return None
    parts = relative.parts
    if len(parts) == 1:
        candidates = (root / parts[0], root / _PROMPT_DIR_NAME / parts[0])
    elif len(parts) == 2 and parts[0].casefold() == _PROMPT_DIR_NAME.casefold():
        candidates = (root / _PROMPT_DIR_NAME / parts[1],)
    else:
        return None

    try:
        resolved_root = root.resolve()
    except OSError:
        resolved_root = root.absolute()
    for candidate in candidates:
        if not _is_selectable(candidate):
            continue
        try:
            resolved = candidate.resolve(strict=True)
            if resolved_root not in resolved.parents:
                continue
            return resolved
        except OSError:
            continue
    return None


def prompt_choice_label(relative_name: str, display_name) -> str:
    """Show the subfolder for nested prompts while keeping the base label."""
    relative = PurePosixPath(str(relative_name or ""))
    display = display_name(str(relative_name or ""))
    if len(relative.parts) > 1:
        return f"{relative.parent.name} — {display}"
    return display
