"""Accessible print PDF export for the final Government/IB dossier HTML data."""
from __future__ import annotations

from pathlib import Path
import re

from fpdf import FPDF

import dossier
import gov_modes


def material_pdf_text(line: str) -> str:
    """Keep material captions but omit raw URLs and orphaned link markers."""
    value = dossier.materials_line_plain(str(line or ""), {})
    return re.sub(r"\s+\[\d+\]", "", value).strip()


class _DossierPDF(FPDF):
    def __init__(self, mode: str = ""):
        super().__init__(orientation="P", unit="mm", format="A4")
        self.mode = str(mode or "")
        self.set_margins(23, 24, 22)
        self.set_auto_page_break(auto=True, margin=22)
        self.alias_nb_pages()

    def header(self):
        self.set_draw_color(26, 43, 77)
        self.set_text_color(26, 43, 77)
        self.set_line_width(0.45)
        self.set_font("PTSerif", "B", 9)
        title = ("FEDERAL BUREAU OF INVESTIGATION · INTELLIGENCE BRANCH"
                 if gov_modes.is_ib(self.mode)
                 else "ШТАТ САН-АНДРЕАС · OFFICE OF THE ATTORNEY GENERAL")
        self.cell(0, 6, title, align="C")
        self.ln(8)
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.ln(7)

    def footer(self):
        self.set_y(-15)
        self.set_draw_color(185, 191, 201)
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.set_y(-12)
        self.set_text_color(90, 96, 108)
        self.set_font("PTSerif", "", 8)
        self.cell(0, 6, f"Дело · {self.page_no()}/{{nb}}", align="R")


def render_dossier_pdf(fields: dict, path: str | Path, mode: str = "") -> Path:
    """Render the final dossier to a Unicode, paginated PDF using bundled fonts."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    normalized = dossier.normalize_dossier_fields(fields or {})
    pdf = _DossierPDF(mode)
    fonts = Path(__file__).resolve().parent / "data" / "fonts"
    regular = fonts / "PTSerif-Regular.ttf"
    bold = fonts / "PTSerif-Bold.ttf"
    italic = fonts / "PTSerif-Italic.ttf"
    if not regular.is_file() or not bold.is_file():
        raise FileNotFoundError("Bundled PT Serif fonts are required for dossier PDF")
    pdf.add_font("PTSerif", "", str(regular))
    pdf.add_font("PTSerif", "B", str(bold))
    if italic.is_file():
        pdf.add_font("PTSerif", "I", str(italic))
    pdf.set_title("Дело № " + str(normalized.get("number") or ""))
    pdf.set_author(str(normalized.get("author") or ""))
    pdf.add_page()
    pdf.set_text_color(25, 30, 40)

    def write_block(text: str, height: float, **options):
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(0, height, text, **options)

    pdf.set_font("PTSerif", "B", 17)
    write_block("ДЕЛО № " + str(normalized.get("number") or ""), 9, align="C")
    pdf.ln(2)

    for key, label in (("directed", "Дело направляется в"),
                       ("defendants", "Лица, в отношении которых ведутся производства")):
        value = str(normalized.get(key) or "").strip()
        if value:
            pdf.set_font("PTSerif", "B", 10)
            write_block(label + ":", 5.5)
            pdf.set_font("PTSerif", "", 10)
            write_block(value, 5.5)
            pdf.ln(2)

    keys = list(dossier.SECTION_ORDER) + [dossier.CHARGES_KEY, "materials"]
    for key in keys:
        value = str(normalized.get(key) or "").strip()
        if not value:
            continue
        heading = (dossier.materials_title(normalized) if key == "materials"
                   else dossier.SECTION_TITLES.get(key, ""))
        if heading:
            pdf.set_font("PTSerif", "B", 12)
            pdf.set_text_color(26, 43, 77)
            write_block(heading, 7)
            pdf.set_text_color(25, 30, 40)
            pdf.ln(1)
        rows = dossier.clean_material_rows(value) if key == "materials" else value.splitlines()
        for row in rows:
            line = str(row or "").strip()
            if not line:
                pdf.ln(2)
                continue
            if dossier.is_subsection(line):
                pdf.set_font("PTSerif", "B", 10)
                write_block(dossier.subsection_title(line), 6)
                pdf.set_font("PTSerif", "", 10)
                continue
            if key == "materials":
                line = material_pdf_text(line)
                if not line:
                    continue
                line = "•  " + line
            pdf.set_font("PTSerif", "", 10)
            write_block(line, 5.5)
            pdf.ln(1)
        pdf.ln(3)

    author = str(normalized.get("author") or "").strip()
    if author:
        pdf.set_font("PTSerif", "", 10)
        write_block(author, 5.5)
    pdf.output(str(target))
    if not target.is_file() or target.stat().st_size < 100:
        raise OSError("PDF export did not produce a complete file")
    return target
