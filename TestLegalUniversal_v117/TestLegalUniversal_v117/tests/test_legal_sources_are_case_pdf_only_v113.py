from pathlib import Path

import attachment_manifest
import gov_case
import law_refs
import ogp_appeal
import ogp_chain
import postanovlenie_data as iad_data
import postanovlenie_prokuror_data as gov_data
import warrant_law


def test_law_reference_registry_has_no_citation_or_timing_defaults():
    assert law_refs.LAW_FACTS == {}
    assert all(not reference.value and "pdf" in reference.meaning.lower()
               for reference in law_refs.LAW_REFS.values())
    assert law_refs.law_ref("appeal_right") == ""
    assert law_refs.law_fact("deadline_full", "hours", "72") == ""
    assert law_refs.preamble_basis() == ("", "", "")


def test_generated_legal_basis_requests_require_current_attached_pdf_and_fallback():
    text = law_refs.request_basis("appeal")
    assert "нормативные PDF" in text
    assert "текущей заявке/маршруту" in text
    assert "статья X, часть Y" in text
    assert "не угадывай" in text
    assert "не подтверждено" in text


def test_warrant_route_has_no_static_types_authorities_or_rules():
    prompt = warrant_law.warrant_request_block().lower()
    assert warrant_law.WARRANT_TYPES == {}
    assert "реально приложенным" in prompt
    assert "не угадывай" in prompt
    assert all(code not in prompt for code in ("access to raid", "access to investigation"))
    assert warrant_law.warrant_author_ok("AI", "Governor") is False
    assert warrant_law.check_warrant_document("", [], "")


def test_ogp_category_is_not_a_cached_legal_list():
    assert ogp_appeal.CATEGORIES == ()
    request = ogp_appeal.build_request(
        {"applicant": "Test User", "applicant_id": "ID-1", "phone": "1",
         "email": "a@example.test", "category": "пример формата",
         "offender_org": "Agency", "date_time": "01.01.2026 12:00",
         "situation": "описание", "evidence": "ссылка"})
    assert "нормативными PDF, фактически приложенными" in request
    assert "не дополняй пробел памятью" in request
    assert "Доказательства правонарушения" not in request
    assert "обязательные пункты, порядок не менять" not in request
    assert "Подпись и расшифровка заявителя" not in request


def test_appeal_form_checker_does_not_claim_legal_completeness_from_static_fields():
    assert ogp_appeal.check_form("arbitrary draft") == []
    assert "24 часа" not in ogp_chain.OUTCOMES[ogp_chain.OUTCOME_DEFECTS]["label"]
    assert "24 часа" not in ogp_chain.OUTCOME_WORDS[ogp_chain.OUTCOME_DEFECTS]


def test_government_document_type_does_not_fall_back_to_a_static_legal_decision():
    document = gov_data.PostanovlenieProkurora()
    document.doc_type = gov_data.GOV_DOC_TYPE_AUTO
    assert gov_data.suggest_primary_type(document) == ""
    assert gov_data.suggest_doc_type(document) == ""
    assert document.title() == "Вид решения не установлен"
    assert any("Вид решения не установлен" in issue
               for issue in gov_data.check_gov_document(document))
    assert gov_data.GOV_SUBJECTS == ()


def test_government_and_iad_fallbacks_do_not_synthesize_legal_conclusions():
    document = gov_data.PostanovlenieProkurora()
    assert document._fallback_points() == []
    iad_document = iad_data.Postanovlenie()
    assert iad_document.decision_points() == []
    assert iad_data.PENALTIES == ()
    assert iad_data.suggest_penalty("условный пример события") == ""
    assert iad_data.normalize_penalty("выговор") == ""


def test_government_stage_guides_are_source_dynamic():
    for guide in (gov_data.gov_stage_guide(gov_data.GOV_STAGE_PRIMARY),
                  gov_data.gov_stage_guide(gov_data.GOV_STAGE_FINAL)):
        assert "фактически прилож" in guide
        assert "не угадывай" in guide
        assert "статья 36" not in guide
        assert "24 часа" not in guide and "72 часа" not in guide


def test_ib_petition_metadata_is_not_marked_as_confirmed_by_default():
    assert "leadership_approval" not in gov_case.ib_petition_default_slots(
        "Подтверждено ли руководством FIB ходатайство о передаче?")
    assert "ogp_recipient" not in gov_case.ib_petition_default_slots(
        "Какой адресат указан для ходатайства?")


def test_ib_redirect_requires_explicit_pdf_supported_status():
    assert not gov_case.ib_redirect_assessment_confirmed(
        "Форма обращения: СООТВЕТСТВУЕТ\nКомпетенция IB: ПОДТВЕРЖДЕНА")
    assert not gov_case.ib_redirect_assessment_confirmed(
        "Переадресация IB: ПОДТВЕРЖДЕНА\nОснование переадресации: по обстоятельствам")
    assert gov_case.ib_redirect_assessment_confirmed(
        "Переадресация IB: ПОДТВЕРЖДЕНА\nОснование переадресации: статья 3, страница 4 нормативного PDF")


def test_ib_preflight_accepts_an_unknown_source_status_without_guessing():
    answer = "\n".join((
        gov_case.IB_CLARIFY_PREFLIGHT_START,
        "Статус регламента: НЕ УСТАНОВЛЕН",
        "Источник и применимое содержание: нормативный PDF не приложен; требуется источник/проверка",
        gov_case.IB_CLARIFY_PREFLIGHT_END,
    ))
    parsed = gov_case.parse_ib_clarify_preflight(answer, phase="regulation")
    assert parsed["regulation"] == "unknown"


def test_attachment_manifest_never_assumes_norms_from_pdf_names():
    content = attachment_manifest.build_linked_request_text(
        request_name="Заявка.txt", request_body="Выполни задачу.",
        pdf_path="ЗБ.pdf")
    assert "только если его содержание подтверждает" in content
    assert "имени файла" in content
    assert "не угадывай" in content
    assert "обязательный источник права для каждого режима" not in content


def test_route_instructions_require_current_pdf_and_missing_source_fallback():
    root = Path(__file__).parents[1] / "data" / "instructions"
    common = (root / "gov_common.txt").read_text(encoding="utf-8").lower()
    iad = (root / "iad_common.txt").read_text(encoding="utf-8").lower()
    ib = (root / "ib_common.txt").read_text(encoding="utf-8").lower()
    id_fib = (root / "id_fib.txt").read_text(encoding="utf-8").lower()
    for text in (common, iad, ib, id_fib):
        assert "текущ" in text and "pdf" in text
        assert "не угадывай" in text
        assert "placeholder" in text
