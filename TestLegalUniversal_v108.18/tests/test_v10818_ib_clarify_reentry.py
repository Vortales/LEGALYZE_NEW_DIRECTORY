"""Regression coverage for IB step-1 clarification re-entry and UI ordering."""
from pathlib import Path

import gov_case
import gov_modes


ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "postanovlenie_prokuror_ui.py"


def test_only_unanswered_ib_appeal_step1_questions_block_reentry():
    case = gov_case.GovCase(
        number="IB-1", mode=gov_modes.MODE_IB_REVIEW, adaptive=True)
    case.set_work_node("1", clarify={"rounds": [{
        "n": 1,
        "questions": [{"text": "Материал уже передан ОГП в IB?"}],
        "answers": [],
        "answered": "",
    }]})
    assert gov_case.ib_clarify_has_unanswered_questions(case, "1")

    # Once the prosecutor submitted an answer for this round, main-step
    # re-entry is no longer blocked by that old question.
    case.set_work_node("1", clarify={"rounds": [{
        "n": 1,
        "questions": [{"text": "Материал уже передан ОГП в IB?"}],
        "answers": [{"text": "Нет"}],
        "answered": "17.12.2026 19:54",
    }]})
    assert not gov_case.ib_clarify_has_unanswered_questions(case, "1")
    assert not gov_case.ib_clarify_has_unanswered_questions(case, "2.1")

    situation = gov_case.GovCase(
        number="IB-2", mode=gov_modes.MODE_IB_SITUATION, adaptive=True)
    situation.set_work_node("1", clarify={"rounds": [{
        "n": 1, "questions": [{"text": "Ситуация?"}], "answered": "",
    }]})
    assert not gov_case.ib_clarify_has_unanswered_questions(situation, "1")


def test_ib_main_step_reopens_existing_question_instead_of_sending_again():
    source = UI.read_text(encoding="utf-8")
    body = source.split("def _run_main_action(self)", 1)[1].split(
        "def _save_node_document", 1)[0]
    guard = body.index("ib_clarify_has_unanswered_questions")
    send = body.index("self._send_clarify_request(clarify)")
    assert guard < send
    assert "modes.is_ib_appeal(self.mode)" in body[guard - 120:guard]
    assert "self.show_clarify(clarify)" in body[guard:send]
    assert "ui.ib.clarify.duplicate_blocked" in body[guard:send]


def test_ib_waiting_state_is_set_before_send_and_refresh_signals():
    source = UI.read_text(encoding="utf-8")
    body = source.split("def _send_clarify_request(self, kind)", 1)[1].split(
        "def _send_ib_clarify_preflight", 1)[0]
    assignment = body.index("self._clarify_waiting = waiting_state")
    emit = body.index("self.restart_requested.emit(record, str(request_path))")
    refresh = body.index("self._mark_request_sent(f\"Уточнение {label}\")")
    assert assignment < emit < refresh
    assert 'ib_route_clarify = modes.is_ib_appeal(self.mode) and kind == "1"' in body
    assert "if not ib_route_clarify:" in body
