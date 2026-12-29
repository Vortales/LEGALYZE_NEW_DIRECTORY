import json
import queue
import threading

import browser_trace as btrace
import diagnostics as diag
from audio_attachment import normalize_input_probe


def test_distinct_export_operations_are_not_deduplicated(monkeypatch):
    events = queue.Queue()
    monkeypatch.setattr(btrace, "_enabled", True)
    monkeypatch.setattr(btrace, "_started", True)
    monkeypatch.setattr(btrace, "_queue", events)
    monkeypatch.setattr(btrace, "_last_audit", {})
    monkeypatch.setattr(btrace, "_counters", {})

    first = btrace.audit_export(None, "inject_failed", [], extra={"operation_id": 21})
    second = btrace.audit_export(None, "inject_failed", [], extra={"operation_id": 22})

    assert not first.get("repeated", False)
    assert not second.get("repeated", False)
    recorded = []
    while not events.empty():
        row = events.get_nowait()
        if row.get("kind") == "export.audit":
            recorded.append(row)
    assert [row["operation_id"] for row in recorded] == [21, 22]


def test_export_outcome_uses_final_stage_of_same_operation():
    rows = [
        {"kind": "export.audit", "operation_id": 7, "stage": "after_inject",
         "verdict": "surface_without_file_input"},
        {"kind": "export.audit", "operation_id": 7, "stage": "complete",
         "verdict": "confirmed_attached"},
    ]

    result = btrace.summarize_export_audits(rows)

    assert result == [{
        "operation_id": 7,
        "stage": "complete",
        "verdict": "confirmed_attached",
        "completed": True,
        "audit_count": 2,
        "stages": [
            {"stage": "after_inject", "verdict": "surface_without_file_input"},
            {"stage": "complete", "verdict": "confirmed_attached"},
        ],
    }]
    assert btrace.export_outcome_check(result) == {
        "ok": True,
        "detail": "op7:complete=confirmed_attached",
        "advice": "",
    }


def test_export_diagnostics_describe_intermediate_failure_without_final_false_alarm():
    outcome = btrace.summarize_export_audits([
        {"kind": "export.audit", "operation_id": 8, "stage": "after_inject",
         "verdict": "surface_without_file_input"},
        {"kind": "export.audit", "operation_id": 8, "stage": "complete",
         "verdict": "confirmed_attached"},
    ])
    summary = {"export_operations": outcome, "counters": {}, "watchers": {},
               "selfcheck": {}, "machine": None}

    problems, hints = btrace._diagnose(summary, None)
    understanding = btrace.render_understanding(summary)

    assert not any(problem.startswith("export:") for problem in problems)
    assert any("op8" in hint and "complete=confirmed_attached" in hint for hint in hints)
    assert "| 8 | complete | confirmed_attached | after_inject=surface_without_file_input" in understanding


def test_export_outcomes_keep_separate_operations_and_incomplete_failure():
    rows = [
        {"kind": "export.audit", "operation_id": 1, "stage": "complete",
         "verdict": "confirmed_attached"},
        {"kind": "export.audit", "operation_id": 2, "stage": "inject_failed",
         "verdict": "not_attached"},
        {"kind": "export.audit", "operation_id": 3, "stage": "after_inject",
         "verdict": "surface_without_file_input"},
    ]

    result = btrace.summarize_export_audits(rows)

    assert [item["operation_id"] for item in result] == [1, 2, 3]
    assert result[0]["verdict"] == "confirmed_attached"
    assert result[1]["verdict"] == "not_attached"
    assert result[1]["completed"] is False
    assert result[2]["verdict"] == "surface_without_file_input"
    assert result[2]["completed"] is False
    assert btrace.export_outcome_check(result[1:])["ok"] is False
    assert btrace.export_outcome_check([]) is None


def test_later_unresolved_export_stage_invalidates_stale_completion():
    result = btrace.summarize_export_audits([
        {"kind": "export.audit", "operation_id": 31, "stage": "complete",
         "verdict": "confirmed_attached"},
        {"kind": "export.audit", "operation_id": 31, "stage": "after_inject",
         "verdict": "not_attached"},
    ])

    assert result[0]["stage"] == "after_inject"
    assert result[0]["verdict"] == "not_attached"
    assert result[0]["completed"] is False


def test_export_summary_discards_untrusted_fields_and_repeats():
    rows = [
        {"kind": "export.audit", "operation_id": 4, "stage": "complete",
         "verdict": "confirmed_attached", "repeated": True,
         "filename": "PRIVATE_CASE.pdf", "page_text": "SECRET"},
        {"kind": "export.audit", "operation_id": 4, "stage": "complete",
         "verdict": "unexpected-verdict", "filename": "PRIVATE_CASE.pdf",
         "page_text": "SECRET"},
    ]

    encoded = json.dumps(btrace.summarize_export_audits(rows))

    assert "PRIVATE_CASE" not in encoded
    assert "SECRET" not in encoded
    assert "unexpected-verdict" not in encoded
    assert "page_unavailable" in encoded


def test_audio_input_probe_is_allowlisted_and_bounded():
    result = normalize_input_probe({
        "probe_ok": True,
        "file_input_count": 2,
        "inputs_with_files": 1,
        "files_selected": 1,
        "target_file_count": 1,
        "filename": "PRIVATE_CASE.mp3",
        "page_text": "SECRET",
    })

    assert result == {
        "probe_ok": True,
        "file_input_count": 2,
        "inputs_with_files": 1,
        "files_selected": 1,
        "target_file_count": 1,
    }
    assert normalize_input_probe({"file_input_count": 5000})["file_input_count"] == 1000
    assert "PRIVATE_CASE" not in json.dumps(result)
    assert "SECRET" not in json.dumps(result)


def test_trace_scope_is_thread_local_and_restores_outer_label():
    observed = []
    with diag.trace_scope("audio.upload:12"):
        observed.append(diag.active_trace())
        thread = threading.Thread(target=lambda: observed.append(diag.active_trace()))
        thread.start()
        thread.join()
        with diag.trace_scope("audio.upload:13"):
            observed.append(diag.active_trace())
        observed.append(diag.active_trace())

    assert observed == ["audio.upload:12", "", "audio.upload:13", "audio.upload:12"]
    assert diag.active_trace() == ""
