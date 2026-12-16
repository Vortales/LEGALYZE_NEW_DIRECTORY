from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import ib_case
import ib_documents
import ib_instructions
import postanovlenie_prokuror_data as gov_documents


def test_ogp_pending_never_opens_ib_case():
    outcome = ib_case.classify_initial_route(
        source=ib_case.SOURCE_OGP_PENDING, original_text="Копия обращения")
    assert outcome["status"] == ib_case.STATUS_WAITING_OGP
    assert outcome["case_may_open"] is False
    assert ib_case.investigation_gate(
        source=ib_case.SOURCE_OGP_PENDING, competence=True,
        immunity=ib_case.IMMUNITY_NO)["allowed"] is False


def test_unknown_route_is_a_hard_gate_and_asks_before_opening():
    route = ib_case.classify_initial_route(
        source=ib_case.SOURCE_UNCONFIRMED, original_text="Полный материал")
    assert route["status"] == ib_case.STATUS_WAITING_REVIEW
    assert route["case_may_open"] is False
    assert "официально" in route["question"]
    gate = ib_case.investigation_gate(
        source=ib_case.SOURCE_UNCONFIRMED, competence=True,
        immunity=ib_case.IMMUNITY_NO)
    assert gate["allowed"] is False

    request = ib_documents.IBRequest(
        action="ROUTE_CLARIFICATION", source=ib_case.SOURCE_UNCONFIRMED,
        original_text="Полный материал").to_chat_txt()
    assert "только один вопрос" in request
    assert "Не делай предположений" in request
    assert "не печатай решение о принятии" in request


def test_official_ogp_transfer_requires_transfer_document():
    missing = ib_case.classify_initial_route(
        source=ib_case.SOURCE_OGP_TRANSFERRED, original_text="Обращение")
    assert missing["ok"] is False
    ready = ib_case.classify_initial_route(
        source=ib_case.SOURCE_OGP_TRANSFERRED, original_text="Обращение",
        transfer_document="Решение ОГП.pdf")
    assert ready["case_may_open"] is True


def test_direct_and_situation_are_distinct_sources():
    direct = ib_case.classify_initial_route(
        source=ib_case.SOURCE_DIRECT, original_text="Сообщение")
    situation = ib_case.classify_initial_route(
        source=ib_case.SOURCE_SITUATION, original_text="Наблюдение")
    assert direct["ok"] and situation["ok"]
    assert ib_case.SOURCE_DIRECT != ib_case.SOURCE_SITUATION


def test_unknown_competence_and_immunity_are_resolved_during_review():
    gate = ib_case.investigation_gate(
        source=ib_case.SOURCE_DIRECT, competence=None,
        immunity=ib_case.IMMUNITY_UNKNOWN)
    assert gate["allowed"] is True
    assert gate["reason"] == "review_facts_in_stages"
    assert ib_case.investigation_gate(
        source=ib_case.SOURCE_OGP_PENDING, competence=None,
        immunity=ib_case.IMMUNITY_UNKNOWN)["allowed"] is False


def test_lack_of_competence_is_not_refusal_ground():
    assert not ib_case.refusal_ground_allowed("lack_of_competence")
    assert ib_case.refusal_ground_allowed("no_event")


def test_outgoing_transfer_requires_leadership_and_is_idempotent(tmp_path):
    store = ib_case.IBCaseStore(tmp_path)
    case, created = store.create(source=ib_case.SOURCE_DIRECT,
                                 source_text="Сообщение")
    assert created
    output = tmp_path / "transfer.txt"
    output.write_text("transfer", encoding="utf-8")
    case.transfer_recipient = "ОГП"
    case.transfer_legal_route = "route verified"
    case.leadership_approved = False
    assert case.finalize_transfer(str(output)) is False
    assert case.status == ib_case.STATUS_WAITING_LEADERSHIP
    case.leadership_approved = True
    case.transfer_recipient = "не определён"
    assert case.finalize_transfer(str(output)) is False
    case.transfer_recipient = "ОГП"
    assert case.finalize_transfer(str(output)) is True
    assert case.finalize_transfer(str(output)) is False
    store.save(case)
    assert store.load(case.number).status == ib_case.STATUS_TRANSFERRED


def test_duplicate_ogp_transfer_id_returns_existing_case(tmp_path):
    store = ib_case.IBCaseStore(tmp_path)
    first, created = store.create(source=ib_case.SOURCE_OGP_TRANSFERRED,
                                  source_text="Обращение",
                                  transfer_id="OGP-001")
    duplicate, created_again = store.create(source=ib_case.SOURCE_OGP_TRANSFERRED,
                                            source_text="Дубликат",
                                            transfer_id="OGP-001")
    assert created and not created_again
    assert duplicate.number == first.number
    assert duplicate.source_text == "Обращение"


def test_document_parser_and_refusal_validation():
    response = """===ПОСТАНОВЛЕНИЕ IB===
Вид документа: Постановление по обращению
Код решения: REFUSE
Код основания отказа: lack_of_competence
Статус решения: отказ
Номер дела IB: IB-0001
Номер документа: IB-0001-01
Дата: 11.12.2026
Должностное лицо: Сотрудник IB
Предмет и источник материала: прямое сообщение
Установленные обстоятельства: факт
Оценка компетенции и подследственности: не наша компетенция
Статус иммунитета и ордер: не требуется
Вопросы и ответы уточнения: нет
Правовое обоснование по приложенной базе: основание
Мотивировка: мотивировка
Постановил: отказать
Адресат и порядок передачи: не требуется
Согласование руководства: не требуется
Порядок уведомления и обжалования: уведомить
Приложения: нет
===КОНЕЦ ПОСТАНОВЛЕНИЯ IB==="""
    doc = ib_documents.IBDocument.from_response(response)
    assert doc is not None
    assert doc.decision_code == "REFUSE"
    assert doc.decision_valid() is False
    assert doc.type_matches_source(ib_case.SOURCE_DIRECT) is True
    assert doc.type_matches_source(ib_case.SOURCE_SITUATION) is False
    assert doc.proposes_investigation() is False


def test_investigation_text_is_detected_and_document_types_are_separate():
    situation = ib_documents.IBDocument(
        document_type="Постановление по ситуации",
        decision_status="расследование не начинать",
        reasoning="Следует начать расследование", resolution="Сохранить сведения")
    assert situation.proposes_investigation() is False
    situation.decision_status = "начать расследование"
    assert situation.proposes_investigation() is True
    assert situation.type_matches_source(ib_case.SOURCE_SITUATION)
    assert not situation.type_matches_source(ib_case.SOURCE_DIRECT)


def test_investigation_needs_ai_reported_prerequisites_not_operator_fields():
    unresolved = ib_documents.IBDocument(
        decision_code="INITIATE", competence_analysis="Компетенция подтверждена",
        immunity_and_order="Статус иммунитета не установлен")
    assert not unresolved.investigation_prerequisites_clear()
    no_immunity = ib_documents.IBDocument(
        decision_code="INITIATE", competence_analysis="Компетенция IB подтверждена",
        immunity_and_order="Иммунитет отсутствует; AI не требуется")
    assert no_immunity.investigation_prerequisites_clear()
    protected = ib_documents.IBDocument(
        decision_code="INITIATE", competence_analysis="Компетенция подтверждена",
        immunity_and_order="Иммунитет имеется; ордер AI выдан № 42")
    assert protected.investigation_prerequisites_clear()
    no_order = ib_documents.IBDocument(
        decision_code="INITIATE", competence_analysis="Компетенция подтверждена",
        immunity_and_order="Иммунитет имеется; ордер AI не получен")
    assert not no_order.investigation_prerequisites_clear()


def test_ib_instructions_are_isolated_from_other_document_types():
    assert ib_instructions.paths_for_record({"document_kind": "IAD"}) == []
    assert ib_instructions.paths_for_record({"document_kind": "ib"})


def test_document_dropdowns_expose_popup_state_and_defer_form_refresh():
    root = Path(__file__).resolve().parents[1]
    ib_source = (root / "ib_ui.py").read_text(encoding="utf-8")
    shared = (root / "stable_combo.py").read_text(encoding="utf-8")
    iad_source = (root / "postanovlenie_ui.py").read_text(encoding="utf-8")
    ogp_source = (root / "ogp_appeal_ui.py").read_text(encoding="utf-8")
    assert "from stable_combo import StableComboBox" in ib_source
    assert ib_source.count("= StableComboBox()") == 1
    assert "self.immunity" not in ib_source
    assert "self.competence" not in ib_source
    assert "self.ai_order" not in ib_source
    assert "self.original.setPlaceholderText" in ib_source
    assert "Следующий этап / повторная заявка" in ib_source
    assert "def popup_is_open(self)" in shared
    assert "def showPopup(self)" in shared
    assert "def hidePopup(self)" in shared
    assert "self.cb_type = StableComboBox" in iad_source
    assert "self.cb_penalty = StableComboBox" in iad_source
    assert "self.fields[\"category\"] = StableComboBox()" in ogp_source
    set_document = iad_source.split("    def set_document(", 1)[1].split(
        "    def _set_document_now(", 1)[0]
    assert "self._document_combo_open()" in set_document
    assert "self._deferred_document =" in set_document


def test_government_transfer_is_registered_in_ib_with_full_text_and_is_idempotent(tmp_path):
    root = tmp_path / "documents"
    government_decision = tmp_path / "issued-transfer.txt"
    government_decision.write_text("официальное постановление ОГП", encoding="utf-8")
    source_text = "Полный текст обращения\nвторая часть обращения"
    first, created = ib_case.receive_government_transfer(
        root, gov_case_number="0007", source_text=source_text,
        transfer_document=str(government_decision), document_number="0007-1",
        target="Intelligence Branch (IB) Федерального Расследовательского Бюро")
    duplicate, created_again = ib_case.receive_government_transfer(
        root, gov_case_number="0007", source_text="дублирующий текст",
        transfer_document=str(government_decision), document_number="0007-1",
        target="Intelligence Branch (IB) Федерального Расследовательского Бюро")
    assert created and not created_again
    assert duplicate.number == first.number
    assert first.source == ib_case.SOURCE_OGP_TRANSFERRED
    assert first.source_text == source_text
    assert first.transfer_id
    assert Path(first.original_document).read_text(encoding="utf-8") == source_text
    assert first.transfer_document_path == str(government_decision)


def test_ib_request_uses_whole_source_and_previous_clarifications():
    request = ib_documents.IBRequest(
        action="DIRECT_REPORT", source=ib_case.SOURCE_DIRECT,
        original_text="Первая часть.\nВторая часть.",
        clarification_answers="===IB-УТОЧНЕНИЕ===\nВопрос 1: дата?\n===КОНЕЦ IB-УТОЧНЕНИЯ===")
    text = request.to_chat_txt()
    assert "Первая часть.\nВторая часть." in text
    assert "ПРЕДЫДУЩИЕ РАУНДЫ УТОЧНЕНИЯ" in text
    assert "Не требуй от оператора заранее устанавливать компетенцию" in text
    transferred = ib_documents.IBRequest(
        action="OGP_TRANSFERRED", source=ib_case.SOURCE_OGP_TRANSFERRED,
        original_text="Полный материал", transfer_id="OGP-1-1",
        transfer_document="ОГП постановило передать в IB")
    assert "OGP-1-1" in transferred.to_chat_txt()
    assert "ОГП постановило передать в IB" in transferred.to_chat_txt()
    assert ib_documents.REQUEST_START in text and ib_documents.REQUEST_END in text


def test_government_ib_redirect_requires_ai_gate_before_document_or_transfer():
    root = Path(__file__).resolve().parents[1]
    ui = (root / "postanovlenie_prokuror_ui.py").read_text(encoding="utf-8")
    main = (root / "main.py").read_text(encoding="utf-8")
    assert 'self._intake_check(redirect_check=True)' in ui
    assert 'request_name="Заявка (переадресация).txt"' not in ui
    assert "Форма обращения: СООТВЕТСТВУЕТ" in (
        root / "gov_case.py").read_text(encoding="utf-8")
    assert "Компетенция IB: ПОДТВЕРЖДЕНА" in (
        root / "gov_case.py").read_text(encoding="utf-8")
    assert "if redirect_check and not redirect_positive" in main
    assert "case.redirect_check_passed" in main
    assert "ib_case.receive_government_transfer(" in main
    assert "ib_record.source = \"government_transfer\"" not in main
    doc = gov_documents.PostanovlenieProkurora(
        subject_department="Федеральное Расследовательское Бюро")
    assert "Intelligence Branch" in doc.redirect_target()
