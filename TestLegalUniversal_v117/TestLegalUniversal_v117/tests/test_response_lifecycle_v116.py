import json
import tempfile
from pathlib import Path

from gov_as_decision import apply as apply_as_decision
from gov_as_decision import process as process_as_decision
from response_audit import ResponseAudit


class FakeCase:
    def __init__(self):
        self.dossier = {"as_decision": "requested"}
        self.applied = []
        self.number = "case-1"

    def apply_as_decision(self, need, answer):
        if self.dossier.get("as_decision") == "done":
            return False
        self.dossier.update(as_decision="done", as_need=need,
                            as_decision_answer=answer)
        self.applied.append(need)
        return True


def parse_as_answer(text):
    rows = dict(line.split(":", 1) for line in text.splitlines() if ":" in line)
    criminal = rows.get("УГОЛОВНОЕ ДЕЛО", "").strip()
    warrant = rows.get("ОРДЕР AS", "").strip()
    if criminal == "подтверждено" and warrant == "нужно":
        return "yes"
    if criminal == "не подтверждено" or warrant == "не нужно":
        return "no"
    return ""


def test_as_decision_accepts_need_and_no_and_replay_without_double_apply():
    yes = FakeCase()
    answer_yes = "УГОЛОВНОЕ ДЕЛО: подтверждено\nОРДЕР AS: нужно"
    assert apply_as_decision(yes, answer_yes, parse_as_answer) == ("applied", "yes")
    assert apply_as_decision(yes, answer_yes, parse_as_answer) == ("duplicate", "yes")
    assert yes.applied == ["yes"]

    no = FakeCase()
    answer_no = "УГОЛОВНОЕ ДЕЛО: не подтверждено\nОРДЕР AS: не нужно"
    assert apply_as_decision(no, answer_no, parse_as_answer) == ("applied", "no")
    assert no.applied == ["no"]


def test_as_decision_persists_before_releasing_only_accepted_requests():
    case = FakeCase()
    order = []

    class Store:
        def save(self, saved_case):
            assert saved_case is case
            order.append("saved")
            return Path("case.json")

    answer = "УГОЛОВНОЕ ДЕЛО: подтверждено\nОРДЕР AS: нужно"
    consume = lambda: order.append("released")
    assert process_as_decision(Store(), case, answer, parse_as_answer, consume) == (
        "applied", "yes")
    assert order == ["saved", "released"]

    order.clear()
    assert process_as_decision(Store(), case, answer, parse_as_answer, consume) == (
        "duplicate", "yes")
    assert order == ["saved", "released"]

    order.clear()
    assert process_as_decision(Store(), case, "не распознано", parse_as_answer,
                               consume) == ("unrecognized", "")
    assert order == []

    class FailedStore:
        def save(self, saved_case):
            return None

    fresh = FakeCase()
    assert process_as_decision(FailedStore(), fresh, answer, parse_as_answer,
                               consume) == ("save_failed", "yes")
    assert order == []


def test_as_decision_rejects_unrecognized_or_conflicting_replay():
    case = FakeCase()
    assert apply_as_decision(case, "Ответ без решения", parse_as_answer) == (
        "unrecognized", "")
    assert apply_as_decision(None, "УГОЛОВНОЕ ДЕЛО: подтверждено", parse_as_answer) == (
        "unrecognized", "")

    case.dossier.update(as_decision="done", as_need="no")
    conflicting = "УГОЛОВНОЕ ДЕЛО: подтверждено\nОРДЕР AS: нужно"
    assert apply_as_decision(case, conflicting, parse_as_answer) == (
        "rejected", "yes")


def test_response_lifecycle_saves_raw_answer_and_app_events_without_page_or_prompt():
    with tempfile.TemporaryDirectory() as folder:
        events = []
        audit = ResponseAudit(folder, on_event=lambda step, status: events.append(
            {"step": step, "status": status}), stable_polls=3)
        audit.begin_watch("as_decision")
        response_id = audit.observe("as_decision", "Частичный ответ")
        audit.observe("as_decision", "Частичный ответ")
        audit.observe("as_decision", "Полный текст ответа")
        audit.observe("as_decision", "Полный текст ответа")
        audit.observe("as_decision", "Полный текст ответа")
        audit.mark_parse_result("parsed")
        audit.flush()

        raw_path = Path(folder) / f"response_{response_id}.txt"
        assert raw_path.read_text(encoding="utf-8") == "Полный текст ответа"
        records = [json.loads(line) for line in
                   (Path(folder) / "response_lifecycle.jsonl").read_text(
                       encoding="utf-8").splitlines()]
        statuses = [row["status"] for row in records]
        assert "started" in statuses
        assert "updated" in statuses
        assert "completed" in statuses
        assert "parsed" in statuses
        assert all(set(row) <= {"time", "step", "status", "response_id"}
                   for row in records)
        assert not any("prompt" in row or "cookie" in row or "page" in row
                       for row in records)
        assert {"step": "as_decision", "status": "started"} in events
        audit.close()


def test_response_completion_is_independent_of_parse_result():
    events = []
    audit = ResponseAudit(None, on_event=lambda step, status: events.append(status),
                          stable_polls=3)
    audit.begin_watch("dossier")
    audit.observe("dossier", "Ответ целиком")
    audit.mark_parse_result("handled")
    assert "handled" in events
    assert "completed" not in events
    audit.observe("dossier", "Ответ целиком")
    assert "completed" not in events
    audit.observe("dossier", "Ответ целиком")
    assert events.index("completed") > events.index("handled")
    assert audit.current_completed
    audit.close()


def test_timeout_retains_partial_answer_and_marks_it_unrecognized():
    with tempfile.TemporaryDirectory() as folder:
        audit = ResponseAudit(folder, stable_polls=5)
        audit.begin_watch("as_decision")
        response_id = audit.observe("as_decision", "Незаконченный ответ")
        audit.timeout("as_decision")
        audit.mark_parse_result("unrecognized", step="as_decision")
        audit.flush()

        assert (Path(folder) / f"response_{response_id}.txt").read_text(
            encoding="utf-8") == "Незаконченный ответ"
        records = [json.loads(line) for line in
                   (Path(folder) / "response_lifecycle.jsonl").read_text(
                       encoding="utf-8").splitlines()]
        statuses = [row["status"] for row in records]
        assert "partial_timeout" in statuses
        assert "unrecognized" in statuses
        audit.close()
