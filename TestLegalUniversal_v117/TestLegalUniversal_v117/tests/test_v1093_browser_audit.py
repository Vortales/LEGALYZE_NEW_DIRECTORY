import json
import queue
from pathlib import Path

import browser_trace as btrace
import diagnostics as diag


def _activate_trace(monkeypatch):
    monkeypatch.setattr(btrace, "_enabled", True)
    monkeypatch.setattr(btrace, "_started", True)
    monkeypatch.setattr(btrace, "_queue", queue.Queue())
    monkeypatch.setattr(btrace, "_timeline_queue", queue.Queue())
    monkeypatch.setattr(btrace, "_network_pending", {})
    monkeypatch.setattr(btrace, "_network_sequence", 0)
    monkeypatch.setattr(btrace, "_last_audit", {})
    return btrace._queue


def test_network_trace_keeps_only_allowlisted_metadata(monkeypatch):
    q = _activate_trace(monkeypatch)
    secret_url = "https://alice:secret@gemini.google.com/private/case?id=SECRET#fragment"
    btrace.record_cdp_event({
        "method": "Network.requestWillBeSent",
        "params": {"requestId": "private-request-id", "type": "XHR",
                  "request": {"url": secret_url, "method": "POST",
                              "headers": {"Authorization": "Bearer TOPSECRET"},
                              "postData": "PRIVATE BODY"}},
    }, observed_during="Runtime.evaluate", operation="Document.submit")
    btrace.record_cdp_event({
        "method": "Network.responseReceived",
        "params": {"requestId": "private-request-id", "response": {
            "status": 503, "mimeType": "application/json", "headers": {"Set-Cookie": "SECRET"}}},
    }, observed_during="Runtime.evaluate")
    btrace.record_cdp_event({
        "method": "Network.loadingFinished",
        "params": {"requestId": "private-request-id", "encodedDataLength": 128},
    }, observed_during="Runtime.evaluate")
    lines = []
    while not q.empty():
        lines.append(json.dumps(q.get_nowait(), ensure_ascii=False))
    output = "\n".join(lines)
    assert "private-request-id" not in output
    assert "gemini.google.com" not in output
    assert "alice" not in output and "SECRET" not in output
    assert "TOPSECRET" not in output and "PRIVATE BODY" not in output
    assert '"status": 503' in output
    assert '"bytes": 128' in output
    assert '"operation": "Document.submit"' in output


def test_dom_audit_allowlists_structure_and_rejects_text(monkeypatch):
    q = _activate_trace(monkeypatch)
    btrace.record_dom_snapshot({
        "ready": "complete", "elements": 12, "mutations": 7,
        "added": 2, "removed": 1, "attribute_changes": 4,
        "tags": {"DIV": 5, "INPUT": 2, "private-user-value": 90},
        "attributes": {"aria-expanded": 2, "value": 999, "private": 1},
        "page_text": "DO NOT LOG THIS PAGE TEXT",
    }, operation="Documents.generate")
    event = json.dumps(q.get_nowait(), ensure_ascii=False)
    assert "DO NOT LOG" not in event
    assert "private-user-value" not in event
    assert "value" not in event
    assert '"div": 5' in event
    assert '"operation": "Documents.generate"' in event


def test_export_audit_does_not_write_file_names_or_chip_text(monkeypatch, tmp_path):
    q = _activate_trace(monkeypatch)
    secret_name = "CASE-SECRET-2026.txt"
    file_path = tmp_path / secret_name
    file_path.write_text("private request body", encoding="utf-8")

    class Page:
        def eval(self, *_args, **_kwargs):
            return {"value": {
                "file_inputs": 1, "inputs_with_files": 0, "chips": 1,
                "chip_names": [secret_name],
                "alerts": ["PRIVATE ALERT TEXT"], "alert_count": 1,
                "ready": "complete", "active": "textarea",
            }}

    result = btrace.audit_export(Page(), "final", [file_path])
    record = q.get_nowait()
    output = json.dumps(record, ensure_ascii=False)
    assert result["verdict"] == "confirmed_attached"
    assert secret_name not in output
    assert "PRIVATE ALERT TEXT" not in output
    assert "private request body" not in output
    assert "sha256" not in output
    assert record["file_count"] == 1
    assert record["total_bytes"] == len("private request body")


def test_structural_snapshot_artifacts_have_no_text_or_attribute_values():
    assert "textContent" not in btrace.JS_SANITIZED_DOM
    assert "location.href" not in btrace.JS_SANITIZED_DOM
    assert "el.id" not in btrace.JS_OUTLINE
    assert "el.classList" not in btrace.JS_OUTLINE
    assert "location.pathname" not in btrace.JS_META


def test_existing_upload_diagnostics_redact_file_names(monkeypatch):
    emitted = []
    monkeypatch.setattr(diag, "_emit", emitted.append)
    diag.event("upload.state", names=["private-case.txt"], chips=[{
        "name": "private-case.txt", "name_source": "text",
        "uploading": False, "error": True,
    }])
    encoded = json.dumps(emitted, ensure_ascii=False)
    assert "private-case.txt" not in encoded
    assert "name_source" not in encoded
    assert emitted[0]["names_count"] == 1
    assert emitted[0]["chips"][0] == {
        "name_present": True, "uploading": False, "error": True,
    }
