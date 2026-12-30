from pathlib import Path
from unittest.mock import patch

import doc_render
import ib_documents
import ib_render


APP_DIR = Path(__file__).resolve().parents[1]


def test_ib_title_basis_and_handwritten_signature_apply_to_appeal_and_situation():
    assert doc_render._printed_document_title(ib_documents.IBDocument()) == (
        "Постановление IB")
    basis = ("пункт 3 части 2 статьи 9 Закона «О деятельности "
             "Intelligence Branch»")
    response = (
        "===ПОСТАНОВЛЕНИЕ IB===\n"
        "Название документа: Постановление о проведении проверки материалов\n"
        "Код решения: INITIATE\n"
        "Статус решения: Работа может начинаться\n"
        "Номер документа: IB-0001-1\n"
        "Дата: 11.12.2026\n"
        "Должностное лицо: Специальный агент Marcus Nomad\n"
        "Установленные обстоятельства: Представлены материалы для проверки.\n"
        "Оценка компетенции и подследственности: Компетенция подтверждена.\n"
        "Мотивировка: Указанные обстоятельства требуют проверки в пределах компетенции IB.\n"
        f"Правовое обоснование по приложенной базе: {basis}\n"
        "Постановил: Провести проверку в пределах подтверждённых полномочий.\n"
        "===КОНЕЦ ПОСТАНОВЛЕНИЯ IB===")
    doc = ib_documents.IBDocument.from_response(response)
    assert doc is not None
    assert doc.legal_basis == basis
    assert "проверки в пределах компетенции IB" in doc.reasoning
    assert doc.signature() == "M. Nomad"
    assert doc_render._printed_document_title(doc) == (
        "О проведении проверки материалов")
    assert doc.document_type.startswith("Постановление")
    assert doc.type_matches_source("ib_situation")
    assert doc.type_matches_source("ogp_transferred")


def test_ib_common_instruction_requires_pdf_backed_basis_and_citation_order():
    common = (APP_DIR / "data" / "instructions" / "ib_common.txt").read_text(
        encoding="utf-8")
    for contract in (
        "Правовое обоснование по приложенной базе",
        "Мотивировка:",
        "включая дополнительные применимые файлы",
        "пункт, часть, статья, точное название акта",
        "без лишнего начального слова «Постановление»",
    ):
        assert contract in common


def test_ib_png_script_font_is_the_bundled_handwritten_face():
    fonts = doc_render.Fonts(base_dir=APP_DIR)
    assert fonts.script_is_handwritten
    assert Path(fonts.script_path).name == "MarckScript-Regular.ttf"


def test_ib_png_renderer_uses_clean_title_and_script_signature(tmp_path):
    doc = ib_documents.IBDocument(
        document_type="Постановление о принятии обращения",
        document_number="IB-0001-1",
        document_date="11.12.2026",
        author="Специальный агент Marcus Nomad",
    )
    assets = doc_render.DocAssets(APP_DIR)
    original_title = doc_render._printed_document_title
    original_sign = ib_render._draw_signature
    with (patch.object(ib_render.layout, "_printed_document_title",
                       wraps=original_title) as title_call,
          patch.object(ib_render, "_draw_signature",
                       wraps=original_sign) as signature_call):
        paths = ib_render.render_ib_document(doc, tmp_path, "IB-test", assets=assets)

    assert len(paths) == 1
    title_call.assert_called_once_with(doc)
    signature_call.assert_called_once()
    assert signature_call.call_args.args[1] == "M. Nomad"
    assert signature_call.call_args.args[-1] is True
