from pathlib import Path
import re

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


def test_each_document_method_requires_its_own_exact_attachment_set():
    assert send.compare_attachment_sets(IAD_FILES, IAD_FILES)["ready"]
    assert send.compare_attachment_sets(GOV_FILES, GOV_FILES)["ready"]
    missing_iad = send.compare_attachment_sets(
        [name for name in IAD_FILES if name != "Заявка (отправлено в чат).txt"],
        IAD_FILES,
    )
    assert not missing_iad["ready"]
    assert "заявка (отправлено в чат).txt" in missing_iad["missing"]
    mixed = send.compare_attachment_sets([*GOV_FILES, "iad_lspd.txt"], GOV_FILES)
    assert not mixed["ready"]
    assert mixed["extra"] == ["iad_lspd.txt"]


def test_send_confirmation_requires_a_new_user_turn_when_turn_probe_exists():
    before = {"found": True, "count": 1, "signature": "old-turn"}
    assert send.has_new_user_turn(
        before, {"found": True, "count": 2, "signature": "new-turn"})
    assert send.has_new_user_turn(
        before, {"found": True, "count": 1, "signature": "different-turn"})
    assert not send.has_new_user_turn(
        before, {"found": True, "count": 1, "signature": "old-turn"})
    assert not send.has_new_user_turn(before, {"found": False, "count": 0})


def test_stale_response_and_explicit_wrong_attachment_count_are_rejected():
    assert not send.response_is_new("old answer", "same", "same")
    assert send.response_is_new("new answer", "same", "new")
    wrong_iad = send.response_attachment_mismatch(
        "Ответ режима ИИ на следующие входные данные: 4 файлов\nMemphis.pdf\nШаблон.txt",
        IAD_FILES,
    )
    assert wrong_iad == {"mismatch": True, "reported_count": 4, "expected_count": 5}
    assert not send.response_attachment_mismatch(
        "Готовое постановление по заявке.", IAD_FILES)["mismatch"]


def test_instruction_attachment_names_are_short_and_all_routes_resolve():
    active_names = [
        instructions.IAD_COMMON_FILE,
        *instructions.IAD_DEPARTMENT_FILES.values(),
        instructions.GOVERNMENT_COMMON_FILE,
        *instructions.GOVERNMENT_MODE_FILES.values(),
        instructions.OGP_APPEAL_FILE,
        instructions.IB_FILE,
    ]
    assert all(len(name) <= 20 for name in active_names)
    assert len(set(active_names)) == len(active_names)
    assert all((ROOT / "data" / "instructions" / name).is_file()
               for name in active_names)
    assert [Path(p).name for p in instructions.paths_for(instructions.SECTION_LSPD)] == [
        "iad_common.txt", "iad_lspd.txt"]
    assert [Path(p).name for p in instructions.paths_for_mode("decree")] == [
        "gov_common.txt", "gov_decree.txt"]
    assert [Path(p).name for p in instructions.paths_for_mode("review")] == [
        "gov_common.txt", "gov_review.txt"]


def test_missing_turn_probe_does_not_block_send_click_or_trigger_reupload():
    source = (ROOT / "main.py").read_text(encoding="utf-8")
    sender = source.split("def _send_and_confirm_document_attachments", 1)[1].split(
        "def _try_send_pending", 1)[0]
    click_at = sender.index('evaluated = page.eval(JS_STOP_AND_SEND')
    unavailable_at = sender.rindex('if not baseline_turn_available:')
    assert click_at < unavailable_at
    after_click = sender[unavailable_at:]
    assert '"clicked": True' in after_click
    assert '"reason": "send_confirmation_unavailable"' in after_click
    assert '"reason": "user_turn_probe_unavailable"' not in sender
    # Errors after asking the browser to execute the click are also ambiguous;
    # neither queued nor direct flow may repeat the attachment attempt.
    assert '"reason": "send_click_result_unavailable"' in sender
    eval_failure = sender.split(
        'except Exception:\n            diag.exception("documents.send.click_result_unavailable")',
        1)[1].split("result = dict(raw)", 1)[0]
    assert '"clicked": True' in eval_failure
    js_send = source.split('JS_STOP_AND_SEND = r"""', 1)[1].split('"""', 1)[0]
    assert "clicked: true, reason: 'click_result_unavailable'" in js_send

    pending = source.split("def _on_pending_send_done", 1)[1].split(
        "def _request_key", 1)[0]
    direct = source.split("def _on_direct_document_send_done", 1)[1].split(
        "def _watch_document_answer", 1)[0]
    for block in (pending, direct):
        clicked_branch = block.split('if outcome.get("clicked"):', 1)[1].split(
            "return", 1)[0]
        assert "_reload_for_upload_retry" not in clicked_branch
        assert "_schedule_direct_send_retry" not in clicked_branch
        assert "_document_send_waiting_for_reply = True" in clicked_branch
        assert "_doc_pre_send_answer_hash" in clicked_branch
        assert "_watch_document_answer()" in clicked_branch
        assert "STATE_SENT" not in clicked_branch
    assert 'self._request_sent_key = key' in direct.split(
        'if outcome.get("clicked"):', 1)[1].split("return", 1)[0]


def test_ambiguous_send_reply_wait_confirms_only_a_distinct_answer():
    source = (ROOT / "main.py").read_text(encoding="utf-8")
    confirm = source.split("def _confirm_ambiguous_send_from_reply", 1)[1].split(
        "def _apply_document_answer", 1)[0]
    assert "_document_send_waiting_for_reply" in confirm
    assert "current_hash == baseline_hash" in confirm
    assert "psend.mark_sent" in confirm
    assert '"documents.send.reply_confirmed"' in confirm
    assert "_drop_document_attachment(\"reply_confirmed_after_ambiguous_click\")" in confirm

    apply = source.split("def _apply_document_answer", 1)[1].split(
        "def _documents_root", 1)[0]
    assert apply.index("pdoc.is_own_request") < apply.index(
        "_confirm_ambiguous_send_from_reply(text)")
    assert "_confirm_ambiguous_send_from_reply(text)" in apply

    timeout = source.split("def _poll_document_answer", 1)[1].split(
        "def _documents_root", 1)[0]
    assert '"documents.send.reply_wait_unconfirmed"' in timeout
    assert "_document_send_waiting_for_reply = False" in timeout
    assert "_reload_for_upload_retry" not in timeout
    assert timeout.index('if now > hard:') < timeout.index('if page is None:')
    assert "_refresh_gov_resend_button()" in timeout

    resend = source.split("def _on_resend_pending_request", 1)[1].split(
        "def _pending_answer_received", 1)[0]
    assert "_document_send_waiting_for_reply" in resend
    assert "pending_send.resend_blocked_reply_wait" in resend


def test_all_shared_document_send_paths_use_conversation_confirmation():
    source = (ROOT / "main.py").read_text(encoding="utf-8")
    assert "self._pending_send_expected = False" in source
    assert "_confirm_automatic_send" in source
    assert "has_new_user_turn" in source
    assert "response_attachment_mismatch" in source
    assert "self._watch_document_answer()" in source
    assert "_doc_pre_send_answer_hash" in source
    for marker in ("def _try_send_pending", "def _auto_send_document_request"):
        start = source.index(marker)
        body = source[start:]
        end = body.find("\n    def ", 1)
        block = body[:end if end >= 0 else None]
        assert "_send_and_confirm_document_attachments" in block


def test_government_situation_workflow_and_instruction_content_match_v100():
    archive = ROOT.parent / "TestLegalUniversal_v100_source.zip"
    untouched = (
        ("postanovlenie_prokuror_ui.py", "postanovlenie_prokuror_ui.py"),
        ("postanovlenie_prokuror_data.py", "postanovlenie_prokuror_data.py"),
        ("gov_case.py", "gov_case.py"),
        ("gov_modes.py", "gov_modes.py"),
        ("gov_steps.py", "gov_steps.py"),
        ("data/instructions/Инструкции — Government Постановление по ситуации.txt",
         "data/instructions/gov_decree.txt"),
    )
    import zipfile
    name_map = {
        "Инструкции — IAD-ID общие.txt": "iad_common.txt",
        "Инструкции — IAD LSPD.txt": "iad_lspd.txt",
        "Инструкции — IAD Sheriff Department.txt": "iad_sheriff.txt",
        "Инструкции — ID FIB.txt": "id_fib.txt",
        "Инструкции — Government общие.txt": "gov_common.txt",
        "Инструкции — Government Постановление по обращению.txt": "gov_review.txt",
        "Инструкции — Government Постановление по ситуации.txt": "gov_decree.txt",
        "Инструкции — Обращение в ОГП.txt": "ogp_appeal.txt",
        "Инструкции — IB.txt": "ib.txt",
    }
    with zipfile.ZipFile(archive) as bundle:
        for old_relative, new_relative in untouched:
            old = bundle.read(f"TestLegalUniversal_v100/{old_relative}")
            if old_relative.startswith("data/instructions/"):
                text = old.decode("utf-8")
                for old_name, new_name in name_map.items():
                    text = text.replace(old_name, new_name)
                old = text.encode("utf-8")
            assert old == (ROOT / new_relative).read_bytes(), new_relative


def test_uncertain_clicked_send_is_not_retried_or_claimed_sent():
    source = (ROOT / "main.py").read_text(encoding="utf-8")
    pending = source.split("def _on_pending_send_done", 1)[1].split(
        "def _request_key", 1)[0]
    direct = source.split("def _on_direct_document_send_done", 1)[1].split(
        "def _watch_document_answer", 1)[0]
    for block in (pending, direct):
        assert "outcome.get(\"clicked\")" in block
        assert "send_transition_unconfirmed" in block
        assert "_schedule_direct_send_retry" not in block.split(
            "if outcome.get(\"clicked\")", 1)[1].split("return", 1)[0]
    assert "_reload_for_upload_retry" not in pending.split(
        "if outcome.get(\"clicked\")", 1)[1].split("return", 1)[0]
