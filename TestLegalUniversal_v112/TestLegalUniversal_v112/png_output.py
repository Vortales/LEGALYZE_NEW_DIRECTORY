"""Shared PNG output mode for the v112 application.

The legacy/default mode writes A4 sheets. Continuous mode is a true reflowed
single canvas produced by the renderer, not a vertical collage of page images.
"""
from __future__ import annotations

from pathlib import Path

PNG_MODE_PAGES = "pages"
PNG_MODE_CONTINUOUS = "continuous"
PNG_MODE_KEY = "png_output_mode"
CONTINUOUS_SUFFIX = " — единый"
MAX_CONTINUOUS_HEIGHT = 60_000


def normalize_png_mode(value) -> str:
    value = str(value or "").strip().casefold()
    return PNG_MODE_CONTINUOUS if value in {
        PNG_MODE_CONTINUOUS, "long", "single", "long_png", "единый", "непрерывный"
    } else PNG_MODE_PAGES


def configured_png_mode(config: dict | None = None) -> str:
    if config is None:
        try:
            from config import load_config
            config = load_config()
        except Exception:
            config = {}
    return normalize_png_mode((config or {}).get(PNG_MODE_KEY, PNG_MODE_PAGES))


def continuous_png_enabled(config: dict | None = None) -> bool:
    return configured_png_mode(config) == PNG_MODE_CONTINUOUS


def _remove_alternate_outputs(folder: Path, stem: str) -> None:
    prefixes = (f"{stem} — стр.", f"{stem} — стр", f"{stem} — page ")
    names = {f"{stem}.png", f"{stem}{CONTINUOUS_SUFFIX}.png"}
    for path in folder.iterdir():
        if (path.is_file() and path.suffix.casefold() == ".png"
                and (path.name in names or path.name.startswith(prefixes))):
            path.unlink(missing_ok=True)


def save_page_images(pages, folder, stem: str, *, dpi=(200, 200),
                     numbered: bool = False, mode: str | None = None,
                     page_suffix: str | None = None) -> list[Path]:
    """Save rendered pages according to the selected output mode.

    In continuous mode the renderer must supply exactly one reflowed canvas;
    this function intentionally refuses to stack separately paginated sheets.
    """
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    pages = list(pages or [])
    if not pages:
        return []
    stem = str(stem)
    mode = normalize_png_mode(mode) if mode is not None else configured_png_mode()
    if mode == PNG_MODE_CONTINUOUS and len(pages) != 1:
        raise ValueError(
            "Непрерывный режим требует одного перевёрстанного холста, "
            "а не набора страниц."
        )
    height = int(pages[0].height)
    if mode == PNG_MODE_CONTINUOUS and height > MAX_CONTINUOUS_HEIGHT:
        raise ValueError(
            f"Непрерывный PNG слишком высок: {height}px; "
            f"предел — {MAX_CONTINUOUS_HEIGHT}px."
        )

    _remove_alternate_outputs(folder, stem)
    if mode == PNG_MODE_CONTINUOUS:
        path = folder / f"{stem}{CONTINUOUS_SUFFIX}.png"
        converted = pages[0].convert("RGB")
        try:
            converted.save(path, "PNG", dpi=dpi)
        finally:
            if converted is not pages[0]:
                converted.close()
        return [path]

    if len(pages) == 1 and not numbered:
        path = folder / f"{stem}.png"
        converted = pages[0].convert("RGB")
        try:
            converted.save(path, "PNG", dpi=dpi)
        finally:
            if converted is not pages[0]:
                converted.close()
        return [path]

    suffix = page_suffix or (" — стр. {page}.png" if numbered
                             else " — стр.{page}.png")
    written = []
    for index, page in enumerate(pages, 1):
        path = folder / f"{stem}{suffix.format(page=index)}"
        converted = page.convert("RGB")
        try:
            converted.save(path, "PNG", dpi=dpi)
        finally:
            if converted is not page:
                converted.close()
        written.append(path)
    return written
