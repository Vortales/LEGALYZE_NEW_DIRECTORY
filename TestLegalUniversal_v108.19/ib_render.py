"""Standalone IB decision renderer using the existing FIB crest and seal.

It does not modify or call the IAD/ID document rendering pipeline.
"""
from __future__ import annotations

from pathlib import Path
import re

from PIL import Image, ImageDraw

import doc_render as layout
from ib_documents import IBDocument


INK = (34, 39, 49)
MUTED = (90, 99, 113)
ACCENT = (31, 65, 105)
LINE = (185, 192, 202)
WHITE = (255, 255, 255)


def _wrap(draw, text: str, font, width: int) -> list[str]:
    lines: list[str] = []
    for paragraph in str(text or "").splitlines() or [""]:
        if not paragraph.strip():
            lines.append("")
            continue
        words = paragraph.split()
        line = ""
        for word in words:
            candidate = f"{line} {word}".strip()
            if draw.textbbox((0, 0), candidate, font=font)[2] <= width:
                line = candidate
            else:
                if line:
                    lines.append(line)
                # Preserve long identifiers/URLs by drawing them as a single row.
                line = word
        if line:
            lines.append(line)
    return lines


def render_ib_document(doc: IBDocument, target_dir: str | Path, stem: str,
                       assets=None) -> list[Path]:
    target_dir = Path(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    assets = assets or layout.DocAssets(Path(__file__).resolve().parent)
    assets = assets.for_ib()
    if not assets.coat or not Path(assets.coat).is_file():
        raise FileNotFoundError("Не найден герб IB (data/gerb_ib.png)")
    if not assets.stamp or not Path(assets.stamp).is_file():
        raise FileNotFoundError("Не найдена печать IB (data/stamp_ib.png)")

    width, height = layout.PAGE_W, layout.PAGE_H
    margin_x = layout.MARGIN_X
    top = layout.MARGIN_TOP
    bottom_limit = height - layout.MARGIN_BOTTOM - 210
    font_body = assets.fonts.get(27, "body")
    font_small = assets.fonts.get(20, "body")
    font_head = assets.fonts.get(31, "bold")
    font_title = assets.fonts.get(35, "bold")
    font_org = assets.fonts.get(24, "bold")
    line_height = 41
    page = Image.new("RGB", (width, height), WHITE)
    pages = []

    def add_page() -> None:
        nonlocal page
        page = Image.new("RGB", (width, height), WHITE)
        draw = ImageDraw.Draw(page)
        crest = Image.open(assets.coat).convert("RGBA")
        crest.thumbnail((210, 210), Image.Resampling.LANCZOS)
        page.paste(crest, (margin_x, top - 10), crest)
        draw.text((width // 2 + 72, top + 5), "ФЕДЕРАЛЬНОЕ РАССЛЕДОВАТЕЛЬСКОЕ БЮРО",
                  font=font_org, fill=ACCENT, anchor="ma")
        draw.text((width // 2 + 72, top + 47), "INTELLIGENCE BRANCH",
                  font=font_small, fill=MUTED, anchor="ma")
        draw.line((margin_x, top + 225, width - margin_x, top + 225),
                  fill=LINE, width=2)

    add_page()
    draw = ImageDraw.Draw(page)
    y = top + 265
    draw.text((width // 2, y), doc.document_title().upper(),
              font=font_title, fill=INK, anchor="ma")
    y += 80

    def ensure(lines_count: int) -> None:
        nonlocal page, draw, y
        if y + line_height * lines_count < bottom_limit:
            return
        pages.append(page)
        add_page()
        draw = ImageDraw.Draw(page)
        y = top + 265
        draw.text((width // 2, y), doc.document_title().upper(),
                  font=font_head, fill=MUTED, anchor="ma")
        y += 72

    def paragraph(text: str, *, font=font_body, gap=14, indent=0) -> None:
        nonlocal y
        lines = _wrap(draw, text, font, width - margin_x * 2 - indent)
        pos = 0
        while pos < len(lines):
            room = max(1, int((bottom_limit - y) // line_height))
            chunk = lines[pos:pos + room]
            ensure(len(chunk))
            for line in chunk:
                if line:
                    draw.text((margin_x + indent, y), line, font=font, fill=INK)
                y += line_height
            pos += len(chunk)
        y += gap

    paragraph(doc.preamble(), font=font_small, gap=24)
    for title, text in (("УСTАНОВИЛ:", doc.facts),
                        ("ОЦЕНИЛ:", doc.competence_analysis),
                        ("МОТИВИРОВКА:", doc.reasoning),
                        ("ПОСТАНОВИЛ:", "\n".join(
                            f"{i}. {point}" for i, point in enumerate(
                                doc.decision_points(), 1))),
                        ("ПРАВОВОЕ ОБОСНОВАНИЕ:", doc.legal_basis),
                        ("АДРЕСАТ И ПОРЯДОК ПЕРЕДАЧИ:", doc.recipient_and_route),
                        ("УТОЧНЕНИЯ И ОТВЕТЫ:", doc.clarifications),
                        ("СОГЛАСОВАНИЕ РУКОВОДСТВА:", doc.leadership_approval),
                        ("УВЕДОМЛЕНИЕ И ОБЖАЛОВАНИЕ:", doc.notice_and_appeal),
                        ("ПРИЛОЖЕНИЯ:", doc.attachments)):
        if not str(text or "").strip():
            continue
        ensure(3)
        draw.text((width // 2, y), title, font=font_head, fill=ACCENT, anchor="ma")
        y += 55
        paragraph(text, gap=17)

    ensure(5)
    y += 10
    draw.text((margin_x, y), f"Должностное лицо: {doc.author or '________________'}",
              font=font_body, fill=INK)
    y += 48
    draw.text((margin_x, y), "Подпись: ______________________________",
              font=font_body, fill=INK)
    stamp = Image.open(assets.stamp).convert("RGBA")
    stamp.thumbnail((330, 330), Image.Resampling.LANCZOS)
    page.paste(stamp, (width - margin_x - stamp.width, max(top, y - 75)), stamp)
    pages.append(page)

    paths = []
    total = len(pages)
    for index, image in enumerate(pages, 1):
        draw = ImageDraw.Draw(image)
        draw.line((margin_x, height - 115, width - margin_x, height - 115),
                  fill=LINE, width=1)
        draw.text((width // 2, height - 84), f"{index} / {total}",
                  font=font_small, fill=MUTED, anchor="mm")
        path = target_dir / f"{stem} — стр. {index}.png"
        image.save(path, "PNG", dpi=(layout.DPI, layout.DPI))
        paths.append(path)
    return paths


def extract_petition_text(text: str) -> str:
    """Extract only a standalone IB→OGP petition, excluding the following plan."""
    value = str(text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    start = "===IB-ЗАПРОС ОГП==="
    end = "===КОНЕЦ IB-ЗАПРОСА ОГП==="
    if start in value:
        left = value.find(start) + len(start)
        right = value.find(end, left)
        if right < 0:
            return ""
        value = value[left:right].strip()
    else:
        # Older models returned a letter followed by an unmarked chain. Keep
        # the petition only; never render the plan as part of the document.
        for marker in ("===ЦЕПОЧКА ШАГОВ===", "===ЦЕПОЧКИ ЭТАПА 2===",
                       "===ПЛАН===", "===КОНЕЦ ОТВЕТА==="):
            pos = value.find(marker)
            if pos >= 0:
                value = value[:pos].rstrip()
    if not re.search(r"\bходатайств\w*\b", value, re.IGNORECASE):
        return ""
    return value


def render_ib_petition_text(text: str, target_dir: str | Path, stem: str,
                            assets=None) -> list[Path]:
    """Render a request/letter, not a decree, using only IB visual assets."""
    body = extract_petition_text(text)
    if not body:
        raise ValueError("Не найден текст ходатайства IB")
    target_dir = Path(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    assets = assets or layout.DocAssets(Path(__file__).resolve().parent)
    assets = assets.for_ib()
    if not assets.coat or not Path(assets.coat).is_file():
        raise FileNotFoundError("Не найден герб IB (data/gerb_ib.png)")
    if not assets.stamp or not Path(assets.stamp).is_file():
        raise FileNotFoundError("Не найдена печать IB (data/stamp_ib.png)")

    width, height = layout.PAGE_W, layout.PAGE_H
    margin = layout.MARGIN_X
    top = layout.MARGIN_TOP
    bottom = height - layout.MARGIN_BOTTOM - 180
    font = assets.fonts.get(27, "body")
    font_small = assets.fonts.get(21, "body")
    font_head = assets.fonts.get(28, "bold")
    line_height = 41
    pages: list[Image.Image] = []
    page = Image.new("RGB", (width, height), WHITE)
    draw = ImageDraw.Draw(page)

    def header() -> None:
        nonlocal draw
        crest = Image.open(assets.coat).convert("RGBA")
        crest.thumbnail((185, 185), Image.Resampling.LANCZOS)
        page.paste(crest, (margin, top), crest)
        draw.text((width // 2 + 55, top + 16),
                  "ФЕДЕРАЛЬНОЕ РАССЛЕДОВАТЕЛЬСКОЕ БЮРО",
                  font=font_head, fill=ACCENT, anchor="ma")
        draw.text((width // 2 + 55, top + 63), "INTELLIGENCE BRANCH (IB)",
                  font=font_small, fill=MUTED, anchor="ma")
        draw.line((margin, top + 205, width - margin, top + 205),
                  fill=LINE, width=2)

    header()
    y = top + 232
    text_width = width - margin * 2

    def new_page() -> None:
        nonlocal page, draw, y
        pages.append(page)
        page = Image.new("RGB", (width, height), WHITE)
        draw = ImageDraw.Draw(page)
        header()
        y = top + 232

    for paragraph_text in body.splitlines():
        if not paragraph_text.strip():
            y += line_height // 2
            continue
        wrapped = _wrap(draw, paragraph_text, font, text_width)
        for line in wrapped:
            if y + line_height > bottom:
                new_page()
            draw.text((margin, y), line, font=font, fill=INK)
            y += line_height
    # An IB seal belongs on the request form. Do not borrow Government artwork.
    stamp = Image.open(assets.stamp).convert("RGBA")
    stamp.thumbnail((280, 280), Image.Resampling.LANCZOS)
    page.paste(stamp, (width - margin - stamp.width, height - margin - stamp.height), stamp)
    pages.append(page)

    paths: list[Path] = []
    total = len(pages)
    for index, image in enumerate(pages, 1):
        foot = ImageDraw.Draw(image)
        foot.line((margin, height - 115, width - margin, height - 115),
                  fill=LINE, width=1)
        foot.text((width // 2, height - 84), f"{index} / {total}",
                  font=font_small, fill=MUTED, anchor="mm")
        path = target_dir / f"{stem} — стр. {index}.png"
        image.save(path, "PNG", dpi=(layout.DPI, layout.DPI))
        paths.append(path)
    return paths
