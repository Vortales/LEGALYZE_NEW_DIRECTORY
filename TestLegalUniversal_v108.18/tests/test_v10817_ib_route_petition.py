from pathlib import Path

import doc_render
import doc_layout
import diagnostics
import gov_case
import gov_modes
import ib_render


ROOT = Path(__file__).resolve().parents[1]


def test_ib_pending_redirect_is_functional_and_non_terminal():
    case = gov_case.GovCase(number="1", mode=gov_modes.MODE_IB_REVIEW,
                            ib_route_status=gov_case.IB_ROUTE_PENDING)
    result = {
        "state": gov_case.INTAKE_REDIRECTED,
        "basis": "Переадресация не подтверждена",
        "raw": "Ответ ИИ сохранён",
    }
    normalized = gov_case.ib_pending_route_result(case, result)
    assert normalized["state"] == gov_case.INTAKE_ACCEPTED
    assert normalized["raw"] == result["raw"]
    assert "не подтверждена" in normalized["basis"]
    case.apply_intake(normalized)
    case.apply_chains([{
        "letter": "A", "title": "Проверка видео", "steps": [
            {"title": "Об истребовании видеофиксации", "kind": "request"},
        ],
    }])
    assert case.status == gov_case.STATUS_PRELIMINARY
    assert case.status != gov_case.STATUS_CLOSED
    assert case.status_label() == "Переадресация IB не подтверждена"
    assert [step["title"] for step in case.current_plan()] == [
        "Ходатайство ОГП о передаче обращения в IB",
        "Об истребовании видеофиксации",
    ]
    # The helper returns a copy; it must not rewrite the source AI result.
    assert result["state"] == gov_case.INTAKE_REDIRECTED


def test_ib_transferred_route_does_not_rewrite_genuine_redirect():
    case = gov_case.GovCase(number="2", mode=gov_modes.MODE_IB_REVIEW,
                            ib_route_status=gov_case.IB_ROUTE_TRANSFERRED)
    result = {"state": gov_case.INTAKE_REDIRECTED, "basis": "Передача подтверждена"}
    assert gov_case.ib_pending_route_result(case, result) == result


def test_petition_marker_parser_excludes_chain_and_rejects_nonpetition():
    response = (
        "===IB-ЗАПРОС ОГП===\nХОДАТАЙСТВО о передаче обращения\n" 
        "Прошу передать обращение.\n===КОНЕЦ IB-ЗАПРОСА ОГП===\n"
        "===ЦЕПОЧКА ШАГОВ===\n3. Истребовать видео\n===КОНЕЦ ОТВЕТА==="
    )
    extracted = ib_render.extract_petition_text(response)
    assert "ХОДАТАЙСТВО" in extracted
    assert "Истребовать видео" not in extracted
    mixed_response = (
        "===IB-ЗАПРОС ОГП===\nХОДАТАЙСТВО о передаче обращения\n"
        "Прошу передать материал.\n===КОНЕЦ IB-ЗАПРОСА ОГП===\n"
        "ПОСТАНОВЛЕНИЕ № 1\nНомер: 1\nПОСТАНОВИЛ:\n1. Передать обращение."
    )
    petition_only = ib_render.extract_petition_text(mixed_response)
    assert "Прошу передать материал" in petition_only
    assert "ПОСТАНОВИЛ" not in petition_only
    assert "Номер: 1" not in petition_only
    assert ib_render.extract_petition_text("===IB-ЗАПРОС ОГП===\nпостановление\n") == ""


def test_petition_dispatch_precedes_decree_field_parsing_and_fails_closed():
    source = (ROOT / "main.py").read_text(encoding="utf-8")
    handler = source.split("def _apply_gov_answer", 1)[1]
    route_call = handler.index("_apply_ib_petition_answer(text)")
    field_parse = handler.index("pgov.parse_gov_answer(text)")
    assert route_call < field_parse
    assert "if not has_fields and self._apply_ib_petition_answer" not in handler
    petition = source.split("def _apply_ib_petition_answer", 1)[1].split(
        "@pyqtSlot(str)\n    @diag.trace\n    def _apply_gov_answer", 1)[0]
    assert "if not body or body_has_decree_fields" in petition
    assert "ib_documents.contains_decree_structure(body)" in petition
    assert "pgov.parse_gov_answer(body)" not in petition
    assert "return True" in petition
    assert "ib_petition_folder(root, case, node_kind)" in petition
    assert "doc_number=\"\"" in petition


def test_petition_renderer_is_separate_and_ib_branded():
    source = (ROOT / "main.py").read_text(encoding="utf-8")
    renderer = (ROOT / "ib_render.py").read_text(encoding="utf-8")
    assert "_apply_ib_petition_answer(text)" in source
    assert "render_ib_petition_text(" in source
    assert "Ходатайство IB сформировано, но не отправлено в ОГП" in source
    petition_renderer = renderer.split("def render_ib_petition_text", 1)[1]
    assert "assets = assets.for_ib()" in petition_renderer
    assert "ПОСТАНОВИЛ:" not in petition_renderer
    render_document = (ROOT / "doc_render.py").read_text(encoding="utf-8")
    assert 'selector = "for_ib" if _workflow_modes.is_ib(mode) else "for_gov"' in render_document
    case_model = (ROOT / "gov_case.py").read_text(encoding="utf-8")
    ui = (ROOT / "postanovlenie_prokuror_ui.py").read_text(encoding="utf-8")
    assert "Переадресация IB не подтверждена" in case_model
    assert "Ходатайство остаётся отдельным шагом" in ui


def test_petition_renderer_writes_descriptive_folder_and_actual_png_name(tmp_path):
    assets = doc_render.DocAssets(ROOT)
    response = (
        "===IB-ЗАПРОС ОГП===\nХОДАТАЙСТВО о передаче обращения\n"
        "Прошу передать материал.\n===КОНЕЦ IB-ЗАПРОСА ОГП==="
    )
    case = gov_case.GovCase(
        number="1", mode=gov_modes.MODE_IB_REVIEW,
        ib_route_status=gov_case.IB_ROUTE_PENDING)
    case.numbering = doc_layout.NEW_NUMBERING
    case.doc_base = "0001"
    case.apply_chains([{
        "letter": "A", "title": "Основной путь", "steps": [
            {"title": "Истребовать видеозапись", "kind": "request"},
        ],
    }])
    folder = gov_case.ib_petition_folder(tmp_path, case, "2.1")
    assert folder.name == "Ходатайство ОГП о передаче обращения в IB"
    assert "0001-1" not in str(folder)
    folder.mkdir(parents=True)
    (folder / "Ходатайство IB.txt").write_text("Ходатайство", encoding="utf-8")
    (folder / "ИИ-ответ.txt").write_text("Ходатайство", encoding="utf-8")
    stem = "Ходатайство ОГП о передаче обращения в IB"
    paths = ib_render.render_ib_petition_text(response, folder, stem, assets)
    assert len(paths) == 1
    assert paths[0].name == stem + " — стр. 1.png"
    assert not paths[0].name.startswith("0001-")
    assert {path.name for path in folder.iterdir()} == {
        "Ходатайство IB.txt", "ИИ-ответ.txt", stem + " — стр. 1.png"}
    assert paths[0].is_file() and paths[0].stat().st_size > 1000


def test_petition_response_stays_marker_only_and_adaptation_waits_for_next_request():
    case = gov_case.GovCase(
        number="IB-ADAPT", mode=gov_modes.MODE_IB_REVIEW,
        ib_route_status=gov_case.IB_ROUTE_PENDING, adaptive=True)
    case.apply_chains([{
        "letter": "Z", "title": "Адаптивный вариант", "steps": [
            {"title": "Об истребовании видео", "kind": "request",
             "activity": "Запрос материалов"},
        ],
    }])
    case.work_adapt_pending = True

    petition_request = gov_case.node_document_request(case, "2.1", "Сотрудник IB")
    assert "===IB-ЗАПРОС ОГП===" in petition_request
    assert "===КОНЕЦ IB-ЗАПРОСА ОГП===" in petition_request
    assert "не добавляй цепочку или пояснения" in petition_request
    assert "АДАПТАЦИЯ ЦЕПОЧКИ" not in petition_request
    assert case.work_adapt_pending  # defer; do not consume/reset the pending plan reason

    # The chain remains eligible for adaptation in the next separate node request.
    case.mark_work_step(1, doc_number="", png="", verdict="")
    next_request = gov_case.node_document_request(case, "2.2", "Сотрудник IB")
    assert "АДАПТАЦИЯ ЦЕПОЧКИ (повод:" in next_request
    assert "===IB-ЗАПРОС ОГП===" not in next_request


def test_ib_petition_and_internal_preflight_do_not_consume_official_ordinals():
    case = gov_case.GovCase(
        number="1", mode=gov_modes.MODE_IB_REVIEW,
        ib_route_status=gov_case.IB_ROUTE_PENDING)
    case.numbering = doc_layout.NEW_NUMBERING
    case.doc_base = "0001"
    case.apply_chains([{
        "letter": "A", "title": "Основной путь", "steps": [
            {"title": "Истребовать видеозапись", "kind": "request"},
            {"title": "Получить объяснения", "kind": "request"},
        ],
    }])
    case.doc_index["2.1"] = 1  # simulate an ordinal reserved by the old bug
    assert case.doc_number_for("1") == ""
    assert case.doc_number_for("2.1") == ""
    assert "2.1" not in case.doc_index

    case.ib_route_status = gov_case.IB_ROUTE_TRANSFERRED
    case.sync_ib_route_steps()
    # Sequence follows actual decree generation, not the step position.
    assert case.doc_number_for("2.2") == "0001-1"
    assert case.doc_number_for("2.1") == "0001-2"
    assert case.doc_number_for("2.2") == "0001-1"


def test_native_crash_metadata_is_minimal_and_contains_the_exception_code():
    row = diagnostics._native_exception_payload(
        0xCFFFFFFF, 1, 0x1234, 900, 27, "MainWindow._apply_gov_answer", 1.5)
    assert row["event"] == "windows.native_exception"
    assert row["exception_code"] == "0xCFFFFFFF"
    assert row["exception_flags"] == "0x00000001"
    assert row["exception_address"] == "0x1234"
    assert row["active_operation"] == "MainWindow._apply_gov_answer"
    assert not ({"memory", "dump", "screenshot", "response_text"} & set(row))


def test_exact_sufficient_marker_ends_ib_service_wait_early():
    source = (ROOT / "main.py").read_text(encoding="utf-8")
    service = source.split("def _gov_service_answer", 1)[1].split(
        "def _apply_plan_from_answer", 1)[0]
    assert "ogp_chain.clarify_enough(saved_text)" in service
    assert "exact_enough_marker" in service


def test_ib_instruction_and_petition_request_keep_exact_machine_markers():
    instructions = (ROOT / "data" / "instructions" / "ib_common.txt").read_text(
        encoding="utf-8")
    case_source = (ROOT / "gov_case.py").read_text(encoding="utf-8")
    for marker in ("===ПРОВЕРКА ОБРАЩЕНИЯ===", "===КОНЕЦ ПРОВЕРКИ===",
                   "===ЦЕПОЧКИ ЭТАПА 2===", "===КОНЕЦ ЦЕПОЧЕК===",
                   "===УТОЧНЕНИЕ ЭТАПА===", "===КОНЕЦ УТОЧНЕНИЯ===",
                   "===IB-ЗАПРОС ОГП===", "===КОНЕЦ IB-ЗАПРОСА ОГП==="):
        assert marker in instructions
        assert marker in case_source
