from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import ib_case
import ib_documents
import ib_instructions


def test_ogp_pending_never_opens_ib_case():
    outcome = ib_case.classify_initial_route(
        source=ib_case.SOURCE_OGP_PENDING, original_text="Копия обращения")
    assert outcome["status"] == ib_case.STATUS_WAITING_OGP
    assert outcome["case_may_open"] is False
    assert ib_case.investigation_gate(
        source=ib_case.SOURCE_OGP_PENDING, competence=True,
        immunity=ib_case.IMMUNITY_NO)["allowed"] is False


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


def test_ai_is_required_only_for_immune_subject_and_as_not_a_gate():
    assert ib_case.investigation_gate(
        source=ib_case.SOURCE_DIRECT, competence=True,
        immunity=ib_case.IMMUNITY_YES)["reason"] == "verified_ai_order_required_before_investigation"
    assert ib_case.investigation_gate(
        source=ib_case.SOURCE_DIRECT, competence=True,
        immunity=ib_case.IMMUNITY_YES, ai_order="AI-123")["allowed"] is False
    assert ib_case.investigation_gate(
        source=ib_case.SOURCE_DIRECT, competence=True,
        immunity=ib_case.IMMUNITY_YES, ai_order="AI-123",
        ai_order_verified=True)["allowed"] is True
    assert ib_case.investigation_gate(
        source=ib_case.SOURCE_DIRECT, competence=True,
        immunity=ib_case.IMMUNITY_NO)["allowed"] is True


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
        decision_code="INFO", decision_status="расследование не начинать",
        reasoning="Следует начать расследование", resolution="Сохранить сведения")
    assert situation.proposes_investigation() is True
    assert situation.type_matches_source(ib_case.SOURCE_SITUATION)
    assert not situation.type_matches_source(ib_case.SOURCE_DIRECT)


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
    assert ib_source.count("= StableComboBox()") == 5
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
