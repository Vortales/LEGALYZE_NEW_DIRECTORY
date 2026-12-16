"""Regression checks for v96's file-only, stop-once attachment workflow."""
from pathlib import Path
import json
import shutil
import subprocess

import pytest

import attachment_manifest as manifest

ROOT = Path(__file__).resolve().parents[1]


def test_attempt_ledger_deduplicates_paths_and_resets_for_new_chat(tmp_path):
    one = tmp_path / "one.pdf"
    two = tmp_path / "two.txt"
    one.write_bytes(b"pdf")
    two.write_bytes(b"txt")
    ledger = manifest.AttachmentAttemptLedger()

    assert ledger.claim_paths([one, one, two]) == [one, two]
    assert ledger.claim_paths([one, two]) == []
    assert ledger.has_attempted()
    ledger.reset()
    assert not ledger.has_attempted()
    assert ledger.claim_paths([one, two]) == [one, two]


def test_attempt_ledger_detects_alias_and_suppresses_replaced_file(tmp_path):
    original = tmp_path / "document.txt"
    original.write_text("old", encoding="utf-8")
    alias = tmp_path / "document-alias.txt"
    alias.symlink_to(original)
    ledger = manifest.AttachmentAttemptLedger()

    assert ledger.claim_paths([original]) == [original]
    assert ledger.claim_paths([alias]) == []
    original.write_text("replacement with new content", encoding="utf-8")
    assert ledger.claim_paths([original]) == []


def test_unique_paths_preserve_order_and_limit_counts_unique_files(tmp_path):
    files = [tmp_path / f"{n}.txt" for n in range(11)]
    assert manifest.unique_paths([files[0], files[1], files[0]]) == files[:2]
    assert len(manifest.validate_file_count(files[:10])) == 10
    with pytest.raises(ValueError, match="file_limit_exceeded:11:10"):
        manifest.validate_file_count(files)
    assert manifest.validate_file_count([files[0], files[0]]) == [files[0]]


def test_linked_request_contains_former_chat_message_and_explicit_reading_order(tmp_path):
    request = tmp_path / "Заявка.txt"
    appeal = tmp_path / "Обращение.txt"
    instructions = [tmp_path / "Инструкция общая.txt", tmp_path / "Инструкция раздел.txt"]
    body = manifest.write_linked_request(
        request,
        message_text="Коротко: подготовь ответ.",
        request_body="Полный текст заявки.",
        appeal_path=appeal,
        instruction_paths=instructions,
        pdf_path=tmp_path / "Memphis.pdf",
        template_path=tmp_path / "Шаблон.txt",
    )
    assert "Коротко: подготовь ответ." in body
    assert "Полный текст заявки." in body
    assert "[Обращение.txt](Обращение.txt)" in body
    assert "[Инструкция общая.txt](Инструкция общая.txt)" in body
    assert "[Инструкция раздел.txt](Инструкция раздел.txt)" in body
    assert body.index("[Инструкция общая.txt]") < body.index("[Инструкция раздел.txt]")
    assert body.index("Сначала примени инструкции") < body.index("Полный текст заявки.")
    assert request.read_text(encoding="utf-8") == body


def test_rewriting_request_preserves_old_message_section(tmp_path):
    request = tmp_path / "Заявка.txt"
    first = manifest.write_linked_request(
        request, message_text="Сообщение, ранее вводившееся в чат.",
        request_body="Текст задания.")
    second = manifest.write_linked_request(request, request_body=first)
    assert "Сообщение, ранее вводившееся в чат." in second
    assert second.count(manifest.TASK_BODY_MARKER) == 1
    assert second.count(manifest.MESSAGE_SECTION_MARKER) == 1


def _method_body(source, name):
    start = source.index(f"    def {name}(")
    end = source.find("\n    def ", start + 1)
    return source[start:end if end >= 0 else len(source)]


def test_document_methods_write_txt_and_never_type_into_chat():
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    ui = (ROOT / "postanovlenie_ui.py").read_text(encoding="utf-8")
    manifest_method = _method_body(main, "_ensure_file_only_request")
    assert 'path.suffix.lower() != ".txt"' in manifest_method
    assert "TASK_BODY_MARKER" in manifest_method
    assert "_prepare_linked_request_file" in manifest_method
    assert 'record["message_text"] = ""' in manifest_method

    for name in (
        "_on_appeal_ogp_requested", "_on_gov_intake_requested",
        "_on_document_formed", "_load_pending_document",
        "_auto_document_request", "_gov_dossier_request",
        "_gov_dossier_clarify", "_start_upload_thread",
        "_try_send_pending", "_auto_send_document_request",
    ):
        body = _method_body(main, name)
        assert "Input.insertText" not in body, name
    for name in ("_start_upload_thread", "_try_send_pending",
                 "_auto_send_document_request"):
        assert "_ensure_file_only_request" in _method_body(main, name), name
    assert 'chat_txt = out / "Заявка (отправлено в чат).txt"' in ui
    assert "chat_txt.write_text(" in ui
    assert "Input.insertText" not in main
    assert 'reason="request_file_invalid"' in main


def test_upload_and_send_are_file_only_and_stop_after_one_failed_attempt():
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    run = main[main.index("class UploadThread"):main.index("class PromptSelectionWindow")]
    assert "attachment_ledger.claim_paths(candidates)" in run
    assert 'self.failed.emit("injection_failed")' in run
    assert 'self.failed.emit("attachment_deadline")' in run
    assert "JS_REMOVE_ALL_FILES" not in run
    send_js = main[main.index("JS_STOP_AND_SEND ="):main.index("JS_REMOVE_ALL_FILES =")]
    assert "KeyboardEvent" not in send_js
    assert "dispatchEvent" not in send_js
    assert "fallback: 'enter'" not in main
    assert "text_inserted=False" in main
    assert "Input.insertText" not in main


def test_duplicate_positive_confirmation_refreshes_ready_timestamp():
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    handler = _method_body(main, "_on_files_attached")
    refresh = handler.index("self._upload_confirmed_at = time.monotonic()")
    duplicate_guard = handler.index("if duplicate_state:\n            return")
    assert refresh < duplicate_guard


def test_ledger_resets_for_fresh_chat_and_explicit_full_cleanup():
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    fresh = main[main.index("def _restart_browser_for_fresh_chat"):]
    refresh = main[main.index("def _reload_prompt("):]
    pending_done = _method_body(main, "_on_pending_send_done")
    direct_done = _method_body(main, "_on_direct_document_send_done")
    assert "self._attachment_attempt_ledger.reset()" in fresh
    assert "self._attachment_attempt_ledger.reset()" in pending_done
    assert "self._attachment_attempt_ledger.reset()" in direct_done
    assert 'reason="explicit-full-cleanup"' in refresh


def test_send_script_only_clicks_one_enabled_message_button():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is not installed")
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    js = main.split("JS_STOP_AND_SEND = r\"\"\"", 1)[1].split("\n\"\"\"", 1)[0]
    harness = r'''const vm = require('vm');
function run(buttons) {
  let clicks = 0;
  const controls = buttons.map((b) => ({
    disabled: !!b.disabled,
    className: b.className || '',
    getAttribute: (name) => name === 'aria-label' ? b.label :
      (name === 'data-xid' ? (b.xid || '') :
       (name === 'aria-disabled' ? (b.ariaDisabled ? 'true' : '') : '')),
    hasAttribute: (name) => name === 'disabled' && !!b.disabled,
    getClientRects: () => b.hidden ? [] : [{}],
    focus: () => {}, click: () => { clicks++; }
  }));
  const scope = { parentElement: null,
    querySelectorAll: () => controls };
  const composer = { disabled: false, readOnly: false, parentElement: scope,
    getClientRects: () => [{}], closest: () => scope };
  const body = {};
  const result = vm.runInNewContext(SCRIPT, {document: {
    body, querySelectorAll: () => [composer]
  }});
  return {result, clicks};
}
const positive = run([{label:'Отправить'}]);
if (!positive.result.ok || positive.clicks !== 1) throw Error('valid send not clicked once');
const disabled = run([{label:'Отправить', disabled:true}]);
if (disabled.result.ok || disabled.clicks !== 0) throw Error('disabled send was clicked');
const voice = run([{label:'Отправить голосовое сообщение', xid:'voice-send'}]);
if (voice.result.ok || voice.clicks !== 0) throw Error('voice action was used');
'''.replace('SCRIPT', json.dumps(js))
    result = subprocess.run([node, "-e", harness], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_google_ai_target_is_restricted_to_configured_ai_mode():
    native = (ROOT / "native_browser.py").read_text(encoding="utf-8")
    config = (ROOT / "config.py").read_text(encoding="utf-8")
    assert 'CHAT_URL = "https://google.com/ai"' in config
    assert "def is_app_target" in native
    assert "gemini.google.com" not in native
    assert "aistudio.google.com" not in native
