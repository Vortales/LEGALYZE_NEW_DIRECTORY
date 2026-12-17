from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import gov_case
import gov_modes
import ogp_chain


def _case(route):
    return gov_case.GovCase(
        number="T-1", mode=gov_modes.MODE_IB_REVIEW,
        appeal_raw="Жалоба на сотрудника Sheriff Department",
        ib_route_status=route,
    )


def test_initial_route_answer_accepts_employee_yes_no_without_a_file():
    question = "ОГП одобрило ходатайство и переадресовало обращение в IB?"
    assert gov_case.classify_ib_route_answer(question, "Да") == (
        gov_case.IB_ROUTE_TRANSFERRED, "Да")
    assert gov_case.classify_ib_route_answer(question, "Нет") == (
        gov_case.IB_ROUTE_PENDING, "Нет")
    assert gov_case.classify_ib_route_answer(
        question, "Да, ОГП одобрило ходатайство и передало обращение") [0] == (
            gov_case.IB_ROUTE_TRANSFERRED)


def test_no_handoff_adds_editable_petition_as_first_step():
    case = _case(gov_case.IB_ROUTE_PENDING)
    case.apply_chains([{
        "letter": "A", "title": "Основной путь", "steps": [
            {"title": "Проверка обстоятельств", "kind": "request",
             "why": "Установить факты"},
        ],
    }])
    plan = case.current_plan()
    assert plan[0]["title"] == "Ходатайство ОГП о передаче обращения в IB"
    assert plan[1]["title"] == "Проверка обстоятельств"
    assert case.ib_can_publish_document("2.1")
    assert not case.ib_can_publish_document("2.2")

    assert case.remove_work_step(1)
    assert [row["title"] for row in case.current_plan()] == ["Проверка обстоятельств"]
    assert not case.ib_can_publish_document("2.1")
    assert case.ib_petition_step_removed


def test_confirmed_handoff_removes_petition_and_unlocks_postanovleniya_without_file():
    case = _case(gov_case.IB_ROUTE_PENDING)
    case.apply_chains([{
        "letter": "A", "title": "Основной путь", "steps": [
            {"title": "Ходатайство ОГП о передаче обращения в IB",
             "kind": "request"},
            {"title": "Проверка обстоятельств", "kind": "request"},
        ],
    }])
    case.ib_route_status = gov_case.IB_ROUTE_TRANSFERRED
    case.ib_route_answer = "ОГП одобрило ходатайство и передало обращение"
    case.sync_ib_route_steps()
    assert [row["title"] for row in case.current_plan()] == ["Проверка обстоятельств"]
    assert case.ib_can_publish_document("2.1")
    assert "отдельный файл не требуется" in gov_case.node_document_request(
        case, "2.1").casefold()


def test_pending_appeal_steps_are_internal_except_petition_and_no_drafts():
    case = _case(gov_case.IB_ROUTE_PENDING)
    case.apply_chains([{
        "letter": "A", "title": "Основной путь", "steps": [
            {"title": "Ходатайство ОГП о передаче обращения в IB",
             "kind": "request"},
            {"title": "Проверка обстоятельств", "kind": "request"},
        ],
    }])
    petition_prompt = gov_case.node_document_request(case, "2.1")
    workflow_prompt = gov_case.node_document_request(case, "2.2")
    assert "это не постановление ib" in petition_prompt.casefold()
    assert "не формируй и не сохраняй постановление" in workflow_prompt.casefold()
    assert "черновик" in workflow_prompt.casefold()


def test_appeal_mode_internal_approval_not_a_user_question_and_situation_adapts():
    review = (ROOT / "data/instructions/ib_review.txt").read_text(encoding="utf-8")
    situation = (ROOT / "data/instructions/ib_decree.txt").read_text(encoding="utf-8")
    assert "не спрашивай" in review.casefold()
    assert "усиленный надзор относится" in review.casefold()
    assert "самостоятельно определи" in situation.casefold()
    assert "любого сообщения" in situation.casefold()
    assert "не проси сотрудника выбрать" in situation.casefold()
    assert "считается полученным" in situation.casefold()


def test_pretransfer_internal_handler_fails_closed_before_any_render():
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    handler = main.split("def _apply_ib_unpublished_workflow_answer", 1)[1].split(
        "@pyqtSlot(str)\n    @diag.trace\n    def _apply_gov_answer", 1)[0]
    assert "case.ib_can_publish_document(node_kind)" in handler
    assert "Постановление не сформировано и не сохранено" in handler
    assert "done=True" in handler
    assert "_apply_ib_unpublished_workflow_answer(text)" in main
    assert "render_document(" not in handler
