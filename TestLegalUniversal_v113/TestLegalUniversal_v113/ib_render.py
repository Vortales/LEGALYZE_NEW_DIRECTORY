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


def _draw_signature(page, text: str, font, x: int, y: int,
                    handwritten: bool = True) -> None:
    """Draw the IB sign with the same bundled script face as other PNG forms."""
    if not text:
        return
    probe = Image.new("RGBA", (1, 1))
    bbox = ImageDraw.Draw(probe).textbbox((0, 0), text, font=font)
    layer = Image.new(
        "RGBA", (max(1, bbox[2] - bbox[0]) + 24,
                 max(1, bbox[3] - bbox[1]) + 24), (0, 0, 0, 0))
    ImageDraw.Draw(layer).text(
        (12 - bbox[0], 12 - bbox[1]), text, font=font, fill=ACCENT)
    if not handwritten:
        layer = layer.rotate(3.5, resample=Image.Resampling.BICUBIC, expand=True)
    page.paste(layer, (x, y), layer)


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
    draw.text((width // 2, y), layout._printed_document_title(doc).upper(),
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
        draw.text((width // 2, y), layout._printed_document_title(doc).upper(),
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
    draw.text((margin_x, y + 8), "Подпись:", font=font_body, fill=INK)
    signature_x = margin_x + 150
    signature_font = assets.fonts.get(52, "script")
    _draw_signature(page, doc.signature(), signature_font, signature_x, y - 6,
                    assets.fonts.script_is_handwritten)
    draw.line((signature_x, y + 48, signature_x + 360, y + 48),
              fill=LINE, width=2)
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
    """Render a standalone IB petition using the decree page's typography.

    The petition's wording/order stays untouched. Only visual hierarchy,
    alignment, paragraph indentation, justification and signature/seal placement
    mirror the established Government decree template.
    """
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
    center = width // 2
    right = width - margin
    max_width = width - margin * 2
    top = layout.MARGIN_TOP
    line_h = 44
    bottom_limit = height - layout.MARGIN_BOTTOM - 120
    font_body = assets.fonts.get(28, "body")
    font_recipient = assets.fonts.get(26, "body")
    font_subtitle = assets.fonts.get(28, "italic")
    font_section = assets.fonts.get(30, "body")
    font_title = assets.fonts.get(40, "bold")
    font_dept = assets.fonts.get(32, "bold")
    font_unit = assets.fonts.get(25, "body")
    font_footer = assets.fonts.get(22, "sans")

    lines = body.replace("\r\n", "\n").replace("\r", "\n").splitlines()
    title_index = next((i for i, line in enumerate(lines)
                        if re.match(r"^\s*ХОДАТАЙСТВО\b", line, re.IGNORECASE)), -1)
    if title_index < 0:
        raise ValueError("В тексте IB не найден заголовок «Ходатайство»")
    recipient_lines = [line.strip() for line in lines[:title_index] if line.strip()]
    title_line = lines[title_index].strip()
    subtitle_line = ""
    content_start = title_index + 1
    while content_start < len(lines) and not lines[content_start].strip():
        content_start += 1
    if content_start < len(lines) and re.match(r"^\s*о\s+", lines[content_start], re.IGNORECASE):
        subtitle_line = lines[content_start].strip()
        content_start += 1
    content_lines = lines[content_start:]
    footer_lines = [line.strip() for line in content_lines
                    if re.match(r"^(?:Дата|Подпись)\s*:", line.strip(), re.IGNORECASE)]
    content_lines = [line for line in content_lines
                     if not re.match(r"^(?:Дата|Подпись)\s*:",
                                     line.strip(), re.IGNORECASE)]

    page = layout._new_page(assets)
    draw = ImageDraw.Draw(page)
    pages: list[Image.Image] = []

    def letterhead(cont: bool = False) -> int:
        """Use the same centered IB crest/department hierarchy as decrees."""
        y = top
        logo_bottom = layout._paste_logo(page, assets.coat, 260, center, y)
        y = (logo_bottom + 18) if logo_bottom > y else (y + 8)
        draw.text((center, y), "ФЕДЕРАЛЬНОЕ РАССЛЕДОВАТЕЛЬСКОЕ БЮРО",
                  font=font_dept, fill=ACCENT, anchor="ma")
        y += 42
        draw.text((center, y), "INTELLIGENCE BRANCH (IB)",
                  font=font_unit, fill=MUTED, anchor="ma")
        y += 42
        draw.line((margin, y, width - margin, y), fill=LINE, width=2)
        y += 34
        if cont:
            draw.text((center, y), title_line.upper(),
                      font=assets.fonts.get(26, "bold"), fill=MUTED, anchor="ma")
            y += 54
        return y

    y = letterhead()

    def new_page() -> None:
        nonlocal page, draw, y
        pages.append(page)
        page = layout._new_page(assets)
        draw = ImageDraw.Draw(page)
        y = letterhead(cont=True)

    def ensure_space(lines_needed: int = 1, *, reserve_footer: bool = True) -> None:
        nonlocal y
        limit = bottom_limit if reserve_footer else height - 140
        if y + line_h * lines_needed > limit:
            new_page()

    # Recipient and sender retain their original order, styled as a right-side
    # address block like the metadata on the established decree form.
    address_width = int(max_width * 0.76)
    for item in recipient_lines:
        wrapped = _wrap(draw, item, font_recipient, address_width)
        for row in wrapped:
            ensure_space()
            draw.text((right, y), row, font=font_recipient, fill=INK, anchor="ra")
            y += 38
    if recipient_lines:
        y += 24

    # The original title and its subtitle are not rewritten or reordered.
    ensure_space(3)
    draw.text((center, y), title_line.upper(), font=font_title,
              fill=INK, anchor="ma")
    y += 58
    if subtitle_line:
        subtitle_rows = _wrap(draw, subtitle_line, font_subtitle, max_width)
        for row in subtitle_rows:
            ensure_space()
            draw.text((center, y), row, font=font_subtitle,
                      fill=INK, anchor="ma")
            y += 42
    y += 24

    def justified_paragraph(value: str, indent: int, gap: int) -> None:
        nonlocal y
        rows = layout._wrap_rows(draw, value, font_body, max_width,
                                 first_width=max_width - indent)
        printed = 0
        while printed < len(rows):
            room = int((bottom_limit - y) // line_h)
            if room <= 0:
                new_page()
                room = int((bottom_limit - y) // line_h)
            if room <= 0:
                raise ValueError("Не хватает места для строки ходатайства")
            chunk = rows[printed:printed + room]
            y = layout.draw_rows(
                draw, chunk, font_body, margin, y, max_width, line_h, INK,
                first_indent=(indent if printed == 0 else 0))
            printed += len(chunk)
            if printed < len(rows):
                new_page()
        y += gap

    for raw in content_lines:
        value = raw.strip()
        if not value:
            y += 20
            continue
        if re.match(r"^ПРОШУ(?:\s|:|$)", value, re.IGNORECASE):
            ensure_space(2)
            y += 10
            draw.text((center, y), value, font=font_section,
                      fill=ACCENT, anchor="ma")
            y += 54
            continue
        if re.match(r"^\d+[.)]\s*", value):
            justified_paragraph(value, layout.RED_LINE_POINTS_PX, 12)
        else:
            justified_paragraph(value, layout.RED_LINE_PX, 16)

    text_bottom = y
    # The seal/signature zone follows the same geometry as the decree footer;
    # the supplied date/signature text above remains in its original sequence.
    stamp_top = text_bottom + 20
    if assets.stamp and Path(assets.stamp).is_file():
        stamp_size, stamp_top, stamp_center = layout.stamp_geometry(
            text_bottom, government=False)
        layout._paste_logo(page, assets.stamp, stamp_size, stamp_center,
                           stamp_top, opacity=0.92, tilt=layout.stamp_tilt())
    # Date and signer remain the final textual elements, like the decree's
    # signature block; align them right beside the IB seal instead of leaving
    # them stranded at the bottom-left of the body.
    signature_y = max(text_bottom + 14, stamp_top + 8)
    for value in footer_lines:
        draw.text((right, signature_y), value, font=font_recipient,
                  fill=INK, anchor="ra")
        signature_y += 40

    pages.append(page)
    paths: list[Path] = []
    total = len(pages)
    for index, image in enumerate(pages, 1):
        foot = ImageDraw.Draw(image)
        foot.line((margin, height - 115, width - margin, height - 115),
                  fill=LINE, width=1)
        foot.text((center, height - 84), f"стр. {index} из {total}",
                  font=font_footer, fill=MUTED, anchor="ma")
        foot.text((margin, height - 84), "INTELLIGENCE BRANCH (IB)",
                  font=font_footer, fill=MUTED, anchor="la")
        path = target_dir / f"{stem} — стр. {index}.png"
        image.save(path, "PNG", dpi=(layout.DPI, layout.DPI))
        paths.append(path)
    return paths
