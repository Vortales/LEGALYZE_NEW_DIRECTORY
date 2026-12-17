"""Focused regressions for IB review intake, clarification, and formal steps."""
from pathlib import Path

import gov_case
import gov_modes
import ogp_chain
import ogp_stages


def _ib_case():
    case = gov_case.GovCase(
        number="IB-204",
        mode=gov_modes.MODE_IB_REVIEW,
        appeal_raw="Обращение гражданина Имя Фамилия.",
        outcome=gov_case.ogp_chain.OUTCOME_ACCEPT,
        status=gov_case.STATUS_IN_PROGRESS,
        ib_route_status=gov_case.IB_ROUTE_TRANSFERRED,
        ib_route_answer="Материал официально передан в IB.",
    )
    case.apply_chains([{
        "letter": "A",
        "title": "Порядок действий",
        "steps": [{"n": 1, "kind": "formal",
                   "title": "Формальный шаг без постановления",
                   "activity": "Передать обращение по подведомственности",
                   "why": "Решение о передаче оформляется маршрутом, отдельный документ не создаётся."},
                  {"n": 2, "kind": "request", "title": "Запросить документы",
                   "activity": "Подготовить запрос", "why": "Получить материалы."}],
    }])
    return case


def test_markered_clarification_questions_parse_and_reopen_closed_node():
    case = _ib_case()
    case.set_work_node("1", clarify={
        "closed": True, "closed_note": "ответы отправлены — достаточно сведений",
        "rounds": [],
    })
    response = """Чат в режиме ИИ:
===УТОЧНЕНИЕ ЭТАПА===
1. ОГП уже передал обращение в IB? [тип: один вариант]
Да, передал
Нет, передачи ещё нет
===КОНЕЦ УТОЧНЕНИЯ===
Перейти к предыдущему запросу"""
    result = case.apply_clarify_answer("1", response, raw=response)
    assert [q["text"] for q in result["questions"]] == [
        "ОГП уже передал обращение в IB?"
    ]
    clarify = case.work_node("1")["clarify"]
    assert clarify["rounds"][-1]["questions"]
    assert not clarify.get("closed")


def test_markered_enough_response_closes_clarification_without_bare_line():
    case = _ib_case()
    response = """===УТОЧНЕНИЕ ЭТАПА===
Сведений достаточно: уточнение не требуется
===КОНЕЦ УТОЧНЕНИЯ===
===КОНЕЦ ОТВЕТА==="""
    case.apply_clarify_answer("1", response, raw=response)
    clarify = case.work_node("1")["clarify"]
    assert clarify["enough_ai"] is True
    assert clarify["closed"] is True
    assert "Сведений достаточно" in clarify["enough_text"]


def test_non_exact_sufficiency_response_does_not_close_clarification():
    case = _ib_case()
    response = """===УТОЧНЕНИЕ ЭТАПА===
Сведений достаточно. Все факты уже установлены.
===КОНЕЦ УТОЧНЕНИЯ===
"""
    case.apply_clarify_answer("1", response, raw=response)
    clarify = case.work_node("1")["clarify"]
    assert clarify["enough_ai"] is False
    assert not clarify.get("closed")
    assert not ogp_chain.clarify_enough(response)


def test_ib_clarification_accepts_exact_marker_with_terminal_period():
    case = _ib_case()
    response = """===УТОЧНЕНИЕ ЭТАПА===
Сведений достаточно: уточнение не требуется.
===КОНЕЦ УТОЧНЕНИЯ===
===КОНЕЦ ОТВЕТА==="""
    case.apply_clarify_answer("1", response, raw=response)
    clarify = case.work_node("1")["clarify"]
    assert clarify["enough_ai"] is True
    assert clarify["closed"] is True
    assert ogp_chain.clarify_enough(response)


def test_formal_ib_step_is_completed_without_document_or_ai_request():
    case = _ib_case()
    state = ogp_stages.node_state(case, "2.1")
    assert state["document_required"] is False
    assert state["can_run"] is True
    assert "без постановления" in state["hint"]
    assert not state["can_save"]
    assert case.next_work_step() == 1
    case.mark_work_step(1, note="Формальный шаг выполнен без документа")
    assert case.next_work_step() == 2
    assert case.current_plan()[0]["done"] is True
    assert ogp_stages.node_state(case, "2.2")["can_run"] is True
    assert ogp_stages.chain_rows(case)[1]["done"] is True
    # No answer/document is fabricated to mark the step complete.
    assert not case.work_node("2.1").get("answer")
    assert not case.current_plan()[0].get("doc_number")
    assert gov_case.node_request(case, "2.1", "Сотрудник IB") == ""
    assert gov_case.node_document_request(case, "2.1", "Сотрудник IB") == ""
    gov_state = ogp_stages.node_state(
        gov_case.GovCase(mode=gov_modes.MODE_REVIEW,
                         outcome=gov_case.ogp_chain.OUTCOME_ACCEPT,
                         work_plan=[{"n": 1, "title": "Формальный шаг без постановления"}]),
        "2.1")
    assert gov_state.get("document_required") is True


def test_ib_preflight_has_binary_findings_and_distinguishes_competence_basis():
    regulation = gov_case.ib_clarify_preflight_request(
        _ib_case(), "1", "regulation")
    competence = gov_case.ib_clarify_preflight_request(
        _ib_case(), "1", "competence")
    assert "ПОДТВЕРЖДЁН | НЕ ПОДТВЕРЖДЁН" in regulation
    assert "НЕ УСТАНОВЛЕН" not in regulation
    assert "ПОДТВЕРЖДЕНА | НЕ ПОДТВЕРЖДЕНА" in competence
    assert "НЕ УСТАНОВЛЕНА" not in competence
    assert "по субъекту жалобы" in competence
    assert "Не подменяй этот критерий маршрутом передачи" in competence


def test_ib_review_buttons_and_shared_document_marker_syntax_are_mode_scoped():
    root = Path(__file__).parents[1]
    ui = (root / "postanovlenie_prokuror_ui.py").read_text(encoding="utf-8")
    assert '(is_ib and name == "recheck_btn"' in ui
    assert 'button.setText("Повторить проверку IB")' in ui
    assert 'if modes.is_ib(self.mode):' in ui
    for name in ("ib_common.txt", "gov_common.txt", "iad_common.txt"):
        text = (root / "data" / "instructions" / name).read_text(encoding="utf-8")
        assert "ЕДИНЫЙ СИНТАКСИС МАРКЕРОВ" in text
    assert 'indicator.setText("PNG: не сформирован")' in ui
