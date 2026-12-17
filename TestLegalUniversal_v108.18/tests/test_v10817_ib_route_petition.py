from pathlib import Path

import doc_render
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
    assert ib_render.extract_petition_text("===IB-ЗАПРОС ОГП===\nпостановление\n") == ""


def test_petition_renderer_is_separate_and_ib_branded():
    source = (ROOT / "main.py").read_text(encoding="utf-8")
    renderer = (ROOT / "ib_render.py").read_text(encoding="utf-8")
    assert "_apply_ib_petition_answer(text)" in source
    assert "render_ib_petition_text(" in source
    assert "Ходатайство IB сформировано отдельным документом (не постановление)" in source
    petition_renderer = renderer.split("def render_ib_petition_text", 1)[1]
    assert "assets = assets.for_ib()" in petition_renderer
    assert "ПОСТАНОВИЛ:" not in petition_renderer
    render_document = (ROOT / "doc_render.py").read_text(encoding="utf-8")
    assert 'selector = "for_ib" if _workflow_modes.is_ib(mode) else "for_gov"' in render_document
    case_model = (ROOT / "gov_case.py").read_text(encoding="utf-8")
    ui = (ROOT / "postanovlenie_prokuror_ui.py").read_text(encoding="utf-8")
    assert "Переадресация IB не подтверждена" in case_model
    assert "Ходатайство остаётся отдельным шагом" in ui


def test_petition_renderer_writes_a_standalone_png(tmp_path):
    assets = doc_render.DocAssets(ROOT)
    response = (
        "===IB-ЗАПРОС ОГП===\nХОДАТАЙСТВО о передаче обращения\n"
        "Прошу передать материал.\n===КОНЕЦ IB-ЗАПРОСА ОГП==="
    )
    paths = ib_render.render_ib_petition_text(response, tmp_path, "Ходатайство", assets)
    assert len(paths) == 1
    assert paths[0].is_file() and paths[0].stat().st_size > 1000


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
