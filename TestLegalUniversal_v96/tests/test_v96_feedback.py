"""Regression checks for v96's stop-once attachment workflow."""
from pathlib import Path
import upload_gate

ROOT = Path(__file__).resolve().parents[1]


def test_attachment_attempt_ledger_deduplicates_only_within_one_job(tmp_path):
    one = tmp_path / "one.pdf"
    two = tmp_path / "two.txt"
    one.write_bytes(b"pdf")
    two.write_bytes(b"txt")
    ledger = upload_gate.AttachmentAttemptLedger()

    assert ledger.claim_paths([one, one, two]) == [one, two]
    assert ledger.claim_paths([one, two]) == []
    assert ledger.has_attempted()

    # Starting a new job explicitly clears the ledger, so legitimate re-use is allowed.
    ledger.reset()
    assert ledger.claim_paths([one, two]) == [one, two]
    assert ledger.claim_paths([one]) == []


def test_attachment_ledger_detects_replaced_file_and_path_alias(tmp_path):
    original = tmp_path / "document.txt"
    original.write_text("old", encoding="utf-8")
    alias = tmp_path / "document-alias.txt"
    alias.symlink_to(original)
    ledger = upload_gate.AttachmentAttemptLedger()

    assert ledger.claim_paths([original]) == [original]
    assert ledger.claim_paths([alias]) == []
    original.write_text("replacement with new content", encoding="utf-8")
    # Size changes, so the updated local file is a distinct upload attempt.
    assert ledger.claim_paths([original]) == [original]


def test_upload_flow_claims_before_injecting_and_stops_without_retry():
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    assert "UPLOAD_CONFIRM_TIMEOUT = 30.0" in main
    assert "self._attachment_attempts.claim_paths(to_upload)" in main
    assert "fresh_uploads = self._attachment_attempts.claim_paths(to_upload)" in main
    assert 'self._fail_upload_once("attachment_unconfirmed", state)' in main
    assert "attachment_unconfirmed" in main
    assert "повторная загрузка остановлена" in main


def test_ai_target_route_and_readiness_exclude_other_services():
    native = (ROOT / "native_browser.py").read_text(encoding="utf-8")
    config = (ROOT / "config.py").read_text(encoding="utf-8")
    assert "CHAT_URL = \"https://google.com/ai\"" in config
    assert "def is_app_target" in native
    assert "gemini.google.com" not in native
    assert "aistudio.google.com" not in native


def test_unconfirmed_result_stops_upload_without_deleting_chips():
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    fail = main[main.index("def _fail_upload_once("):main.index("def _missing_files(")]
    message = main[main.index('if reason == "attachment_unconfirmed":'):]
    message = message[:message.index("else:")]
    assert "self._stop = True" in fail
    assert "JS_REMOVE_ALL_FILES" not in fail
    assert "не подтвердил" in message.lower()
    assert "Автоматические повторы остановлены" in message
