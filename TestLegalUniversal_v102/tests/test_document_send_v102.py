from pathlib import Path

import document_send as send
import instructions

ROOT = Path(__file__).resolve().parents[1]

IAD_FILES = [
    "Memphis.pdf", "Шаблон.txt", "Заявка (отправлено в чат).txt",
    "iad_common.txt", "iad_lspd.txt",
]
GOV_FILES = [
    "Memphis.pdf", "Шаблон.txt", "Проверка ситуации (заявка).txt",
    "Описание ситуации.txt", "gov_common.txt", "gov_decree.txt",
]


def test_document_send_gate_uses_expected_count_not_chip_names():
    # IAD expects five attachments; a different five-name rendering still
    # passes this deliberately count-only gate.
    assert send.attachment_count_gate(5, len(IAD_FILES))["ready"]
    assert send.attachment_count_gate(6, len(GOV_FILES))["ready"]
    assert not send.attachment_count_gate(4, len(IAD_FILES))["ready"]
    assert not send.attachment_count_gate(6, len(IAD_FILES))["ready"]
    assert not send.attachment_count_gate(5, len(IAD_FILES), probe_ok=False)["ready"]
    assert not send.attachment_count_gate(0, 0)["ready"]


def test_document_routes_keep_their_method_specific_attachment_counts():
    assert len(IAD_FILES) == 5
    assert len(GOV_FILES) == 6
    assert [Path(p).name for p in instructions.paths_for(instructions.SECTION_LSPD)] == [
        "iad_common.txt", "iad_lspd.txt"]
    assert [Path(p).name for p in instructions.paths_for_mode("decree")] == [
        "gov_common.txt", "gov_decree.txt"]
    assert [Path(p).name for p in instructions.paths_for_mode("review")] == [
        "gov_common.txt", "gov_review.txt"]


def test_send_gate_checks_count_and_current_active_composer_before_one_click():
    source = (ROOT / "main.py").read_text(encoding="utf-8")
    sender = source.split("def _send_document_attachments", 1)[1].split(
        "def _try_send_pending", 1)[0]
    assert sender.count("attachment_count_gate") == 2  # before and immediately before click
    assert sender.count("_send_button_ready(") == 2
    assert "page.eval(JS_STOP_AND_SEND" in sender
    assert '"confirmed_by"] = "expected_attachment_count_and_active_send"' in sender
    assert "_confirm_automatic_send" not in sender
    assert "_document_conversation_snapshot" not in source
    assert "JS_DOCUMENT_CONVERSATION_SNAPSHOT" not in source
    assert "compare_attachment_sets" not in sender


def test_pending_and_direct_document_paths_wait_after_click_without_retrying():
    source = (ROOT / "main.py").read_text(encoding="utf-8")
    pending = source.split("def _on_pending_send_done", 1)[1].split(
        "def _request_key", 1)[0]
    direct = source.split("def _on_direct_document_send_done", 1)[1].split(
        "def _watch_document_answer", 1)[0]
    for block in (pending, direct):
        clicked = block.split('if outcome.get("clicked"):', 1)[1].split(
            "return", 1)[0]
        assert "_document_send_waiting_for_reply = True" in clicked
        assert "_watch_document_answer()" in clicked
        assert "_reload_for_upload_retry" not in clicked
        assert "_schedule_direct_send_retry" not in clicked
    assert '"baseline_answer_hash"' in source


def test_upload_thread_accepts_document_count_and_active_send_without_name_matching():
    source = (ROOT / "main.py").read_text(encoding="utf-8")
    start = source.index("class UploadThread(QThread):")
    body = source[start:source.index("\nclass ", start + 1)]
    run = body[body.index("def run(self):"):body.index("def stop(self):")]
    assert "docsend.attachment_count_gate" in run
    assert "active_send" in run
    assert "if self.document_path and doc_count[\"ready\"] and active_send:" in run
    assert "injected_all" not in run
    assert 'self.attached.emit(True)' in run
    assert "gate\": \"count-and-active-send\"" in run


def test_pending_resume_and_all_document_send_paths_use_count_gate():
    source = (ROOT / "main.py").read_text(encoding="utf-8")
    assert source.count("docsend.attachment_count_gate(") >= 4
    for marker, next_marker in (
        ("def _try_send_pending", "def _on_pending_send_done"),
        ("def _auto_send_document_request", "def _on_direct_document_send_done"),
    ):
        block = source.split(marker, 1)[1].split(next_marker, 1)[0]
        assert "attachment_count_gate" in block
        assert "_send_button_ready(state)" in block
        assert "_send_document_attachments" in block


def test_answer_processing_waits_for_end_marker_or_stable_text():
    source = (ROOT / "main.py").read_text(encoding="utf-8")
    settled = source.split("def _answer_settled", 1)[1].split(
        "def _gap_answer_final", 1)[0]
    assert "count >= max(1, int(need))" in settled
    intake_complete = source.split("def _intake_answer_complete", 1)[1].split(
        "def _gov_intake_watch_stop", 1)[0]
    assert "pdoc.has_answer_end(text)" in intake_complete
    assert "_intake_settled(text)" in intake_complete

    iad = source.split("def _apply_iad_answer", 1)[1].split(
        "def _apply_gov_intake", 1)[0]
    assert "pdoc.has_answer_end(text)" in iad
    assert "self._answer_settled(text)" in iad

    gov = source.split("def _intake_answer_complete", 1)[1].split(
        "def _", 1)[0]
    assert "pdoc.has_answer_end" in gov or "_gov_service_answer" in source
    assert "_watch_document_answer()" in source
