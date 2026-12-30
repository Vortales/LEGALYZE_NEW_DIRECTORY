from pathlib import Path
import re

from PIL import Image, ImageDraw, ImageFont

import doc_render
import dossier
import gov_modes
import law_refs
import postanovlenie_prokuror_data as gov_documents
from status_lifecycle import StatusLifecycle


APP_DIR = Path(__file__).resolve().parents[1]


def test_png_print_title_drops_redundant_postanovlenie_prefix():
    doc = gov_documents.PostanovlenieProkurora(
        doc_type="Постановление о принятии обращения",
        printed_title="Постановление о принятии обращения к производству",
        gov_mode=gov_modes.MODE_REVIEW,
    )

    assert doc_render._printed_document_title(doc) == (
        "О принятии обращения к производству")
    assert doc.doc_type == "Постановление о принятии обращения"


def test_ai_preamble_basis_is_parsed_from_document_response_and_printed():
    basis = ("пункт 2 части 1 статьи 8 Закона «О деятельности офиса "
             "Генерального прокурора штата Сан-Андреас»")
    response = (
        "===ПОСТАНОВЛЕНИЕ===\n"
        "Название документа: Постановление о принятии обращения\n"
        "Руководствуясь " + basis + ",\n"
        "УСТАНОВИЛ:\nМатериалы обращения проверены.\n"
        "ПОСТАНОВИЛ:\nПринять обращение к производству.\n"
        "===КОНЕЦ ПОСТАНОВЛЕНИЯ===")
    base = gov_documents.PostanovlenieProkurora(
        doc_type="Постановление о принятии обращения",
        gov_mode=gov_modes.MODE_REVIEW,
        author_name="Marcus Nomad",
        applicant_name="Yomogi Chide",
        appeal_date="30.12.2026",
    )

    doc = gov_documents.parse_gov_answer(response, base_doc=base)

    assert doc is not None
    assert doc.preamble_basis == basis
    assert basis in doc.preamble()
    assert "руководствуясь основанием, подлежащим проверке" not in doc.preamble().lower()


def test_missing_ai_basis_does_not_print_a_fake_placeholder():
    doc = gov_documents.PostanovlenieProkurora(
        doc_type="Постановление о принятии обращения",
        gov_mode=gov_modes.MODE_REVIEW,
        applicant_name="Yomogi Chide",
    )
    preamble = doc.preamble().lower()
    assert "подлежащим проверке по нормативному pdf" not in preamble
    assert "руководствуясь" not in preamble


def test_law_request_requires_case_pdf_refs_in_point_part_article_order():
    request = law_refs.request_basis("accept")
    assert "дополнительные нормативные PDF" in request
    assert "пункт → часть → статья → точное название акта" in request
    assert not re.search(r"стать\w*\s+\d", request, re.IGNORECASE)


def test_signature_is_bundled_handwritten_and_html_has_one_signature_no_fake_portal():
    fonts = doc_render.Fonts(base_dir=APP_DIR)
    assert fonts.script_is_handwritten
    assert Path(fonts.script_path).name == "MarckScript-Regular.ttf"

    author = "Прокурор Marcus Nomad (ID-карта 85028); 30.12.2026; M. Nomad"
    html = dossier.dossier_html({
        "number": "DJA-TEST-01",
        "date": "30.12.2026",
        "author": author,
    }, case_number="DJA-TEST-01")
    assert html.count("M. Nomad") == 1
    assert "Портал: www.ls.gov" not in html
    assert "30.12.2026; M. Nomad" not in html


def test_case_request_mentions_ai_print_title_basis_and_reference_order():
    doc = gov_documents.PostanovlenieProkurora(
        doc_type="Постановление о принятии обращения",
        gov_mode=gov_modes.MODE_REVIEW,
    )
    request = doc.to_chat_txt()
    assert "Основание вводной части:" in request
    assert "пункт, часть, статья" in request
    assert "дополнительные PDF" in request


def test_long_id_requisite_date_uses_available_first_line_without_large_stretch():
    canvas = Image.new("RGB", (doc_render.PAGE_W, 40), "white")
    try:
        draw = ImageDraw.Draw(canvas)
        font = ImageFont.truetype(
            str(APP_DIR / "data" / "fonts" / "PTSerif-Regular.ttf"), 28)
        text = ("1. Принять обращение гражданки Yomogi Chide "
                "(ID-карта 195480) от 30.12.2026 к производству Офиса "
                "Генерального прокурора штата San-Andreas.")
        indent = doc_render._compact_point_indent_for_date(
            draw, text, font, doc_render.PAGE_W - 2 * doc_render.MARGIN_X,
            doc_render.RED_LINE_POINTS_PX)
        assert indent == 0
        first = doc_render._wrap(
            draw, text, font, doc_render.PAGE_W - 2 * doc_render.MARGIN_X,
            first_width=doc_render.PAGE_W - 2 * doc_render.MARGIN_X - indent)[0]
        assert "195480) от 30.12.2026" in first
    finally:
        canvas.close()


def test_delayed_ready_timer_is_invalidated_by_a_newer_status():
    lifecycle = StatusLifecycle()
    old_status = lifecycle.advance()
    assert lifecycle.is_current(old_status)

    new_status = lifecycle.advance()
    assert not lifecycle.is_current(old_status)
    assert lifecycle.is_current(new_status)
