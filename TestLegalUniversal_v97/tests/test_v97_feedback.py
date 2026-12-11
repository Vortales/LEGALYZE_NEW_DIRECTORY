"""Regression coverage for attachment re-detection and safe re-arming in v97."""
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
    assert "nearComposer" not in js
    assert "vg <= 180" not in js
    assert "chip_scan" in js


def test_browser_audit_uses_same_scope_and_exposes_text_free_scan_counts():
    trace = (ROOT / "browser_trace.py").read_text(encoding="utf-8")
    js = trace.split("JS_EXPORT_AUDIT = r\"\"\"", 1)[1].split('"""', 1)[0]
    assert "scopeDepth" in js
    assert "depth <= 12" in js
    assert "chip_scan" in js
    assert "nearComposer" not in js
    assert "vg <= 180" not in js


def test_upload_rearm_requires_prior_success_and_stable_missing_probe():
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    start = main.index("class UploadThread(QThread):")
    end = main.index("\nclass PromptSelectionWindow", start)
    upload = main[start:end]
    rearm = _method_body(upload, "_rearm_confirmed_missing")
    assert "self.rearm_cleared" in rearm
    assert "self.attachment_ledger.has_attempted()" in rearm
    assert "again = check_state(self.page)" in rearm
    assert '"upload.ledger_rearmed"' in rearm
    assert rearm.index("self.rearm_cleared = False") < rearm.index(
        "self.attachment_ledger.release_paths(missing)")
    assert "self._rearm_confirmed_missing(state, names, chips)" in upload


def test_explicit_cleanup_releases_dedup_claims_but_other_cleanup_is_targeted():
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    refresh = _method_body(main, "_reload_prompt")
    assert "_stop_upload_before_prompt_refresh" in refresh
    assert "release_paths(" in refresh
    assert "self._attachment_attempt_ledger.reset()" in refresh
    assert 'reason="explicit-full-cleanup"' in refresh
    assert "self._upload_rearm_allowed = False" in refresh
    fresh = main[main.index("def _restart_browser_for_fresh_chat"):]
    assert "self._upload_rearm_allowed = False" in fresh
    confirmed = _method_body(main, "_on_files_attached")
    assert "self._upload_rearm_allowed = True" in confirmed
    template = refresh[refresh.index("if template_only:"):refresh.index("self.pdf_attached", refresh.index("if template_only:"))]
    assert "release_paths" in template
    assert "reset()" not in template


def test_runtime_scan_finds_a_visible_chip_far_above_a_deep_composer_scope():
    node = shutil.which("node")
    if not node:
        import pytest
        pytest.skip("Node.js is not installed")
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    js = main.split('JS_CHECK_FILES = r"""', 1)[1].split('"""', 1)[0]
    harness = r'''const vm = require('vm');
class El {
  constructor(tag, cls='', text='', rect={left:0,top:0,width:20,height:20}, attrs={}) {
    this.tagName = tag.toUpperCase(); this.className = cls; this.innerText = text;
    this.textContent = text; this.rect = rect; this.attrs = attrs; this.children = [];
    this.parentElement = null;
  }
  add(child) { child.parentElement=this; this.children.push(child); return child; }
  getBoundingClientRect() { return this.rect; }
  getAttribute(k) { return this.attrs[k] || null; }
  matches(sel) { return sel === 'div.zrI2ad' && this.className.includes('zrI2ad'); }
  closest(sel) {
    for (let n=this; n; n=n.parentElement) {
      if (sel === 'div.ArblTe' && n.tagName === 'DIV' && n.className.includes('ArblTe')) return n;
      if (sel === '[role="button"]' && n.getAttribute('role') === 'button') return n;
    }
    return null;
  }
  querySelectorAll(sel) {
    const all=[]; const walk=n=>n.children.forEach(c=>{all.push(c);walk(c)}); walk(this);
    if (sel === '*') return all;
    return all.filter(n => (sel.includes('div.ArblTe') && n.tagName==='DIV' && n.className.includes('ArblTe'))
      || (sel.includes('attachment') && n.className.toLowerCase().includes('attachment'))
      || (sel.includes('file-chip') && n.className.toLowerCase().includes('file-chip'))
      || (sel.includes('fileChip') && n.className.includes('fileChip'))
      || (sel.includes('data-test-id') && n.getAttribute('data-test-id')?.includes('attachment')));
  }
  querySelector() { return null; }
}
const composer = new El('textarea','ITIRGe','',{left:100,top:500,width:440,height:24});
let root=composer;
for(let i=0;i<9;i++){ const p=new El('div','scope'+i); p.add(root); root=p; }
const chip=root.add(new El('div','ArblTe','Memphis.pdf',{left:100,top:80,width:220,height:90}));
chip.add(new El('div','zrI2ad','Memphis.pdf',{left:110,top:90,width:180,height:30}));
const document={querySelectorAll:(sel)=>sel.includes('textarea')?[composer]:[]};
const result=vm.runInNewContext(SCRIPT,{document});
if(result.present!==1 || result.names[0]!=='Memphis.pdf') throw Error(JSON.stringify(result));
if(result.chip_scan.scope_depth!==9) throw Error('expected the deep nearest scope');
'''.replace('SCRIPT', json.dumps(js))
    result = subprocess.run([node, "-e", harness], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
