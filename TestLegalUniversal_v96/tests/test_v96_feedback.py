from pathlib import Path

import json
import shutil
import subprocess

import pytest

import upload_gate as gate

ROOT = Path(__file__).resolve().parents[1]


class TestAttachmentReadinessV96Tests:
    def test_expected_names_are_used_as_fallback_when_gemini_chip_labels_are_blank(self):
        main = (ROOT / "main.py").read_text(encoding="utf-8")
        js = main[main.index("JS_CHECK_FILES = r\"\"\""):main.index("JS_SEND_BUTTON = r\"\"\"")]
        assert "__EXPECTED_NAMES_JSON__" in js
        assert "near-composer-chip" in js
        assert "const attachmentSelector = 'div.ArblTe, [class*=\"attachment\"]" in js
        assert "depth <= 6" in js
        assert "const scopedChips = attachmentCandidates.filter(nearComposer)" in js
        assert "const attrNames = ['aria-label', 'title', 'download', 'data-name'" in js
        assert "document.body" not in js
        assert "composerScope.innerText" not in js
        assert "check_state(page: CDP, expected_names=None)" in main
        assert "check_state(self.page, self._wanted_names())" in main
        assert "state = check_state(page, required)" in main

    def test_js_fallback_ignores_old_message_and_accepts_current_nearby_chip(self):
        node = shutil.which("node")
        if not node:
            pytest.skip("Node.js is optional; JS fallback runtime test skipped")
        main = (ROOT / "main.py").read_text(encoding="utf-8")
        js = main[main.index('JS_CHECK_FILES = r"""') + len('JS_CHECK_FILES = r"""'):]
        js = js[:js.index('"""', js.index("return { present:"))].strip()
        js = js.replace("__EXPECTED_NAMES_JSON__", json.dumps(["Memphis.pdf"]))
        runner = r"""
const vm = require('vm');
const source = __JS_SOURCE__;
function makeNode(text, top, className='') {
  const rect = {top, bottom: top + 32, left: 10, right: 150, width: 140, height: 32};
  return {innerText: text, textContent: text, className, parentElement: null,
    getBoundingClientRect: () => rect, getAttribute: () => '', closest: () => null,
    querySelector: () => null, querySelectorAll: () => []};
}
function execute({currentText='', oldMessage='', oldChip=false}) {
  const old = makeNode('', 90, '');
  const current = makeNode(currentText, 410, 'attachment-chip');
  const container = {parentElement: null, closest: () => null,
    querySelectorAll: selector => selector.indexOf('attachment') >= 0
      ? (currentText ? [current] : []) : []};
  current.parentElement = container;
  const composer = {parentElement: container,
    getBoundingClientRect: () => ({top:430,bottom:454,left:10,right:450,width:440,height:24}),
    querySelectorAll: () => []};
  const document = {
    querySelectorAll: selector => selector === 'div.ArblTe' && oldChip ? [old] : [],
    querySelector: selector => selector.indexOf('textarea') >= 0 ? composer : null,
    body: {innerText: oldMessage}
  };
  return vm.runInNewContext(source, {document});
}
const stale = execute({oldMessage:'Earlier message mentioned Memphis.pdf', oldChip:true});
const current = execute({currentText:'Memphis.pdf'});
console.log(JSON.stringify({stale, current}));
""".replace("__JS_SOURCE__", json.dumps(js))
        proc = subprocess.run([node, "-e", runner], capture_output=True, text=True, check=True)
        result = json.loads(proc.stdout.strip())
        assert result["stale"]["present"] == 0
        assert result["stale"]["names"] == []
        assert result["current"]["present"] == 1
        assert result["current"]["names"] == ["Memphis.pdf"]
        assert result["current"]["names_source"] == "near-composer-chip"

    def test_send_button_is_not_a_prerequisite_before_prompt_text_is_inserted(self):
        gate_source = (ROOT / "upload_gate.py").read_text(encoding="utf-8")
        should_send = gate_source[gate_source.index("def should_send("):gate_source.index("def button_timed_out(")]
        assert "send[\"enabled\"]" not in should_send
        main = (ROOT / "main.py").read_text(encoding="utf-8")
        send = main[main.index("def _try_send_pending("):main.index("def _on_pending_send_done(")]
        assert send.index('page.send("Input.insertText"') < send.index("wait_send_button(page)")

    def test_files_must_still_match_the_required_names(self):
        chips = [
            {"name": "Memphis.pdf", "uploading": False, "error": False},
            {"name": "Шаблон.txt", "uploading": False, "error": False},
            {"name": "Проверка ситуации (заявка).txt", "uploading": False, "error": False},
        ]
        # Gemini may leave the button disabled while the composer text is empty;
        # the file gate should proceed, then the sender activates the button.
        result = gate.should_send(
            chips,
            {"found": True, "enabled": False, "reason": "disabled"},
            ["Memphis.pdf", "Шаблон.txt", "Проверка ситуации (заявка).txt"],
            confirmed_at=5.0,
            now=8.0,
        )
        assert result["ready"] is True
        assert result["present"] == 3

    def test_unknown_or_missing_file_names_remain_blocked(self):
        result = gate.should_send(
            [{"name": "", "uploading": False, "error": False}],
            {"found": True, "enabled": False},
            ["Memphis.pdf", "Шаблон.txt"],
            confirmed_at=5.0,
            now=8.0,
        )
        assert result["ready"] is False
        assert result["reason"] == gate.REASON_INCOMPLETE
        assert result["missing"] == ["Memphis.pdf", "Шаблон.txt"]
