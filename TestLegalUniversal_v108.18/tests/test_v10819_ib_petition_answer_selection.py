from pathlib import Path

import ib_documents
import postanovlenie_prokuror_data as pgov


ROOT = Path(__file__).resolve().parents[1]


def test_ib_petition_markers_select_latest_document_response_over_old_decree():
    previous = (
        "===ПОСТАНОВЛЕНИЕ===\n"
        "Вид документа: старое постановление\n"
        "Установил: прежний документ\n"
        "Постановил: прежнее решение\n"
        "===КОНЕЦ ОТВЕТА===\n"
    )
    petition = (
        "===IB-ЗАПРОС ОГП===\n"
        "ХОДАТАЙСТВО о передаче обращения\n"
        "Прошу передать обращение в IB.\n"
        "===КОНЕЦ IB-ЗАПРОСА ОГП==="
    )
    captured_chat = (
        previous
        + "Ответ в режиме ИИ\nВы отправили 6 файлов и сделали запрос\n"
        + petition
    )

    extracted = pgov.extract_ai_answer(captured_chat, want="document")

    assert extracted.startswith("===IB-ЗАПРОС ОГП===")
    assert "===КОНЕЦ IB-ЗАПРОСА ОГП===" in extracted
    assert "старое постановление" not in extracted


def test_letter_like_petition_is_not_mistaken_for_a_government_decree():
    petition_body = (
        "В Офис Генерального прокурора штата San-Andreas\\n"
        "От: Сотрудника Intelligence Branch FIB (удостоверение № 85028)\\n"
        "ХОДАТАЙСТВО о передаче обращения\\n"
        "Дата: 17.12.2026\\n"
        "По результатам проверки прошу перенаправить обращение.\\n"
        "Подпись: M. Nomad\\n"
    )
    decree_body = (
        "ПОСТАНОВЛЕНИЕ № 1\\n"
        "УСТАНОВИЛ:\\nОбстоятельства дела.\\n"
        "ПОСТАНОВИЛ:\\nПередать материал."
    )

    assert not ib_documents.contains_decree_structure(petition_body)
    assert ib_documents.contains_decree_structure(decree_body)


def test_petition_answer_application_adopts_persisted_case_before_ui_refresh():
    source = (ROOT / "main.py").read_text(encoding="utf-8")
    handler = source.split("def _apply_ib_petition_answer", 1)[1].split(
        "@pyqtSlot(str)\n    @diag.trace\n    def _apply_gov_answer", 1)[0]

    assert "store.save(case)" in handler
    assert "adopt(case)" in handler
    assert handler.index("store.save(case)") < handler.index("adopt(case)")
    assert "refresh = getattr(dialog, \"_refresh_case_view\", None)" in handler
