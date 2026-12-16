"""Regression coverage for the successful v97 attachment flow and v98 send recovery."""
from pathlib import Path
import json
import shutil
import subprocess

import attachment_manifest as manifest

ROOT = Path(__file__).resolve().parents[1]


def _method_body(source, name):
    start = source.index(f"    def {name}(")
    end = source.find("\n    def ", start + 1)
    return source[start:end if end >= 0 else len(source)]


def test_attempt_ledger_can_release_only_confirmed_missing_paths(tmp_path):
    first = tmp_path / "Memphis.pdf"
    second = tmp_path / "Шаблон.txt"
    ledger = manifest.AttachmentAttemptLedger()
    assert ledger.claim_paths([first, second]) == [first, second]
    assert ledger.release_paths([second]) == 1
    assert ledger.claim_paths([first, second]) == [second]
    assert ledger.reset() == 2
    assert not ledger.has_attempted()


def test_runtime_chip_scan_is_anchored_but_not_limited_by_distance_or_six_levels():
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    js = main.split('JS_CHECK_FILES = r"""', 1)[1].split('"""', 1)[0]
    assert "scopeDepth" in js
    assert "depth <= 12" in js
    assert "visibleCandidates" in js
    assert "const composers =" in js
    assert "cardRoots.length > candidates.length" in js
    assert "getComputedStyle" in js
    assert "nearComposer" not in js
    assert "vg <= 180" not in js
    assert "chip_scan" in js


def test_browser_audit_uses_same_scope_and_exposes_text_free_scan_counts():
    trace = (ROOT / "browser_trace.py").read_text(encoding="utf-8")
    js = trace.split("JS_EXPORT_AUDIT = r\"\"\"", 1)[1].split('"""', 1)[0]
    assert "scopeDepth" in js
    assert "depth <= 12" in js
    assert "chip_scan" in js
    assert "const composers =" in js
    assert "cardRoots.length > candidates.length" in js
    assert "getComputedStyle" in js
    assert "el.closest('div.gcB4oc') || el" in js
    assert "nearComposer" not in js
    assert "vg <= 180" not in js


def test_confirmed_missing_file_is_rearmed_once_after_a_stable_second_probe():
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    start = main.index("class UploadThread(QThread):")
    end = main.index("\nclass PromptSelectionWindow", start)
    upload = main[start:end]
    rearm = _method_body(upload, "_rearm_confirmed_missing")
    assert "self.rearm_cleared" in rearm
    assert "again = check_state(self.page)" in rearm
    assert "self.attachment_ledger.release_paths(missing)" in rearm
    assert "self.rearm_cleared = False" in rearm
    assert "return missing" in rearm
    assert "self._rearm_confirmed_missing(state, names, chips)" in upload
    assert "self.attached.emit(False)" in upload
    assert "time.sleep(0.75)" in upload
    # Successful monitoring continues instead of ending the worker at first success.
    complete = upload[upload.index("if complete:"):upload.index("# Unknown chips", upload.index("if complete:"))]
    assert "self.rearm_cleared = True" in complete
    assert "continue" in complete
    assert "return\n" not in complete


def test_send_readiness_is_scoped_to_the_active_composer_and_can_clear_stale_progress():
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    js = main.split('JS_SEND_BUTTON = r"""', 1)[1].split('"""', 1)[0]
    assert "const composers = Array.from(document.querySelectorAll(" in js
    assert "buttons.filter((button) => scope === button || scope.contains(button))" in js
    assert "composerReady && !generationActive" in js
    assert "getComputedStyle" in js
    assert "send.get(\"enabled\") and chips" in main
    assert "not chip.get(\"error\")" in main
    assert 'dict(chip, uploading=False)' in main
    assert "upload.document_count_ready" in main
    assert "docsend.attachment_count_gate" in main
    assert "if self.document_path and doc_count[\"ready\"] and active_send:" in main
    assert "injected_all" not in main
    assert "active_send" in main


def test_never_seen_missing_attachment_gets_an_immediate_per_path_retry():
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    start = main.index("class UploadThread(QThread):")
    end = main.index("\nclass PromptSelectionWindow", start)
    upload = main[start:end]
    rearm = _method_body(upload, "_rearm_confirmed_missing")
    assert "self._rearmed_paths" in rearm
    assert "again = check_state(self.page)" in rearm
    assert "self.attachment_ledger.release_paths(missing)" in rearm
    assert 'reason="immediate-missing-path-retry"' in rearm
    assert "self._rearmed_paths.update" in rearm
    assert "self._rearmed_paths.discard" in upload
    assert "self._rearm_confirmed_missing(state, names, chips)" in upload
    assert "not again_names" not in rearm
    assert "in self.observed_attachment_names" not in rearm


def test_documents_auto_send_after_verified_attachments_without_manual_step():
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    stop = _method_body(main, "_stop_upload_monitor_before_send")
    assert "thread.stop()" in stop
    assert "thread.wait(1200)" in stop
    pending = _method_body(main, "_try_send_pending")
    assert "_send_document_attachments" in pending
    sender = _method_body(main, "_send_document_attachments")
    assert "JS_DOCUMENT_SEND_COORDS" in sender
    assert '"Input.dispatchMouseEvent"' in sender
    assert "attachment_count_gate" in sender
    assert "_confirm_automatic_send" not in sender
    assert "user_action_required=False" in pending
    assert "threading.Thread(target=task" in pending
    assert "manual_send_required" not in pending
    done = _method_body(main, "_on_pending_send_done")
    assert 'reason="request-sent-new-attachment-cycle"' in done
    assert "self._attachment_attempt_ledger.reset()" in done
    assert "_reload_for_upload_retry(\"send-button-click-failed\")" in done
    direct = _method_body(main, "_auto_send_document_request")
    assert "_send_document_attachments" in direct
    assert "compare_attachment_sets" not in sender
    assert "_send_button_ready(state)" in direct
    assert "_direct_document_send_done.emit" in direct
    direct_done = _method_body(main, "_on_direct_document_send_done")
    assert "_schedule_direct_send_retry" in direct_done
    assert "вручную" not in direct_done
    attached = _method_body(main, "_on_files_attached")
    assert "self._auto_send_document_request" in attached
    assert "self._try_send_pending" in attached
    assert "_on_manual_documents_request_sent" not in main
    assert "manual_documents_sent" not in main


def test_completed_intake_and_service_answers_clear_chat_without_racing_followups():
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    intake = _method_body(main, "_apply_gov_intake")
    clarify = _method_body(main, "_apply_gov_clarify")
    adaptive = _method_body(main, "_apply_gov_adaptive")
    appeal = _method_body(main, "_apply_appeal_ogp")
    assert "_intake_answer_complete(text, result, chains)" in intake
    assert "_fresh_chat_after_processed_answer(\"gov.intake\")" in intake
    assert "_fresh_chat_after_processed_answer(\"gov.clarify\")" in clarify
    assert "_fresh_chat_after_processed_answer(\"gov.adaptive\")" in adaptive
    assert "APPEAL_END" in appeal and "_answer_settled(text)" in appeal
    assert "_fresh_chat_after_processed_answer(\"appeal.ogp\")" in appeal
    helper = _method_body(main, "_fresh_chat_after_processed_answer")
    assert "psend.is_busy" in helper and "psend.queue_len" in helper
    assert "self._schedule_fresh_chat_after_answer()" in helper


def test_manual_send_observer_tracks_only_trusted_events_and_never_reads_prompt_text():
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    js = main.split('JS_CHECK_FILES = r"""', 1)[1].split('"""', 1)[0]
    observer = js[js.index("// Observe trusted user-send gestures"):
                   js.index("const composers =")]
    assert "event.isTrusted" in observer
    assert "window.__legalyzeManualSendAt = Date.now()" in observer
    assert "window.addEventListener('click', markSend, true)" in observer
    assert "window.addEventListener('keydown', markSend, true)" in observer
    assert "innerText" not in observer and "textContent" not in observer
    assert '"user_send_ts": int(value.get("user_send_ts", 0) or 0)' in main
    node = shutil.which("node")
    if not node:
        import pytest
        pytest.skip("Node.js is not installed")
    harness = r'''const vm = require('vm');
const handlers = {};
const scope = {contains: (node) => node === button || node === composer};
const composer = {parentElement: scope, getBoundingClientRect: () => ({width:10,height:10}),
  closest: (sel) => sel.includes('textarea') ? composer : null};
const button = {parentElement: scope, getBoundingClientRect: () => ({width:10,height:10}),
  closest: (sel) => sel.includes('button[aria-label="Send"]') ? button : null};
const document = {querySelectorAll: (sel) => sel.includes('textarea') ? [composer] : []};
const window = {addEventListener: (name, fn) => { handlers[name] = fn; }};
const isVisible = () => true;
vm.runInNewContext(OBSERVER, {window, document, isVisible, Date});
handlers.click({type:'click', isTrusted:false, target:button});
if(window.__legalyzeManualSendAt) throw Error('synthetic click must not count');
handlers.click({type:'click', isTrusted:true, target:button});
if(!(window.__legalyzeManualSendAt > 0)) throw Error('trusted send click was missed');
window.__legalyzeManualSendAt = 0;
handlers.keydown({type:'keydown', isTrusted:true, key:'Enter', shiftKey:true, target:composer});
if(window.__legalyzeManualSendAt) throw Error('Shift+Enter must not count as send');
handlers.keydown({type:'keydown', isTrusted:true, key:'Enter', shiftKey:false, target:composer});
if(!(window.__legalyzeManualSendAt > 0)) throw Error('trusted Enter send was missed');
'''.replace('OBSERVER', json.dumps(observer))
    result = subprocess.run([node, "-e", harness], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_manual_send_cleared_chips_rearm_only_when_composer_is_ready():
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    start = main.index("class UploadThread(QThread):")
    end = main.index("\nclass PromptSelectionWindow", start)
    upload = main[start:end]
    run = _method_body(upload, "run")
    assert "self._manual_send_pending = True" in run
    assert "self._manual_send_ready_rounds >= 1" in run
    assert 'reason="trusted-manual-send-and-editable-composer"' in run
    assert 'composer_ready = bool(state.get("composer_ready")' in run
    assert "after_manual_send=self._manual_send_pending" in run
    assert "if not self._manual_send_pending:\n                        self.attached.emit(False)" in run
    assert "self.wait_started = (None if self._manual_send_pending" in run
    assert "[] if self._manual_send_pending else" in run


def test_explicit_cleanup_still_releases_only_its_intended_upload_claims():
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    refresh = _method_body(main, "_reload_prompt")
    assert "_stop_upload_before_prompt_refresh" in refresh
    assert "release_paths(" in refresh
    assert "self._attachment_attempt_ledger.reset()" in refresh
    assert 'reason="explicit-full-cleanup"' in refresh
    fresh = _method_body(main, "_restart_browser_for_fresh_chat")
    assert "self._attachment_attempt_ledger.reset()" in fresh
    template = refresh[refresh.index("if template_only:"):refresh.index("self.pdf_attached", refresh.index("if template_only:"))]
    assert "release_paths" in template
    assert "reset()" not in template


def test_runtime_scan_reads_google_attachment_card_and_waits_for_progress():
    node = shutil.which("node")
    if not node:
        import pytest
        pytest.skip("Node.js is not installed")
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    js = main.split('JS_CHECK_FILES = r"""', 1)[1].split('"""', 1)[0]
    # Mirrors the archived Google AI DOM: filename .zrI2ad and progress/icon
    # .ArblTe are siblings inside .gcB4oc, not descendants of each other.
    harness = r'''const vm = require('vm');
class El {
  constructor(tag, cls='', text='', rect={left:0,top:0,width:20,height:20}, attrs={}) {
    this.tagName=tag.toUpperCase(); this.className=cls; this.innerText=text;
    this.textContent=text; this.rect=rect; this.attrs=attrs; this.children=[];
    this.parentElement=null;
  }
  add(child) { child.parentElement=this; this.children.push(child); return child; }
  getBoundingClientRect() { return this.rect; }
  getAttribute(k) { return this.attrs[k] || null; }
  matches(sel) { return sel==='div.zrI2ad' && this.className.includes('zrI2ad'); }
  closest(sel) {
    for(let n=this;n;n=n.parentElement) {
      if(sel==='div.gcB4oc' && n.tagName==='DIV' && n.className.includes('gcB4oc')) return n;
      if(sel==='[role="button"]' && n.getAttribute('role')==='button') return n;
    }
    return null;
  }
  querySelectorAll(sel) {
    const all=[]; const walk=n=>n.children.forEach(c=>{all.push(c);walk(c)}); walk(this);
    if(sel==='*') return all;
    return all.filter(n => (sel.includes('div.gcB4oc') && n.tagName==='DIV' && n.className.includes('gcB4oc'))
      || (sel.includes('div.ArblTe') && n.tagName==='DIV' && n.className.includes('ArblTe'))
      || (sel.includes('attachment') && n.className.toLowerCase().includes('attachment'))
      || (sel.includes('file-chip') && n.className.toLowerCase().includes('file-chip'))
      || (sel.includes('fileChip') && n.className.includes('fileChip'))
      || (sel.includes('data-test-id') && n.getAttribute('data-test-id')?.includes('attachment')));
  }
  querySelector(sel) {
    return this.querySelectorAll('*').find(n =>
      (sel.includes('[role="progressbar"]') && n.getAttribute('role')==='progressbar')
      || (sel.includes('[aria-label*="Загрузка файла"]') && (n.getAttribute('aria-label')||'').includes('Загрузка файла'))
      || (sel.includes('[aria-label*="Uploading"]') && (n.getAttribute('aria-label')||'').includes('Uploading'))) || null;
  }
}
const emptyComposer=new El('textarea','ITIRGe','',{left:20,top:250,width:440,height:24});
const composer=new El('textarea','ITIRGe','',{left:100,top:500,width:440,height:24});
let root=composer;
for(let i=0;i<9;i++){ const p=new El('div','scope'+i); p.add(root); root=p; }
function card(name, uploading) {
  const card=root.add(new El('div','gcB4oc M67RHf OweJMc','',{left:100,top:80,width:220,height:90}));
  const icon=card.add(new El('div','ArblTe','',{left:100,top:80,width:20,height:20}));
  if(uploading) icon.add(new El('div','Hz4U2 vZZmY','',{left:100,top:80,width:20,height:20},{role:'progressbar','aria-label':'Загрузка файла'}));
  card.add(new El('div','zrI2ad',name,{left:110,top:90,width:180,height:30}));
  card.add(new El('div','f9BDY','',{left:200,top:90,width:20,height:20},{role:'button','aria-label':'Удалить '+name}));
}
card('Memphis.pdf',false); card('Шаблон.txt',true);
const document={querySelectorAll:(sel)=>sel.includes('textarea')?[emptyComposer,composer]:[]};
const result=vm.runInNewContext(SCRIPT,{document});
if(result.present!==1 || result.names[0]!=='Memphis.pdf') throw Error(JSON.stringify(result));
if(result.chips.length!==2 || result.chips[0].name!=='Memphis.pdf' || result.chips[1].name!=='Шаблон.txt') throw Error(JSON.stringify(result));
if(!result.chips[1].uploading) throw Error('progressbar must keep the attachment pending');
if(result.chip_scan.scope_depth!==9) throw Error('expected the deep nearest scope');
if(result.chip_scan.composer_count!==2) throw Error('must inspect both visible composer candidates');
'''.replace('SCRIPT', json.dumps(js))
    result = subprocess.run([node, "-e", harness], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
