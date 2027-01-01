import json
import shutil
import subprocess

import pytest

from audio_attachment import (
    SUPPORTED_ATTACHMENT_EXTENSION_PATTERN,
    scope_js_attachment_extension_pattern,
)


def test_probe_extension_regex_is_bound_in_a_fresh_function_scope():
    script = scope_js_attachment_extension_pattern("(() => true)()")
    assert script.startswith("(function(SUPPORTED_ATTACHMENT_EXTENSION_PATTERN) {")
    assert "const SUPPORTED_ATTACHMENT_EXTENSION_PATTERN" not in script
    assert json.dumps(SUPPORTED_ATTACHMENT_EXTENSION_PATTERN) in script


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is optional")
def test_wrapped_probe_can_be_evaluated_repeatedly_in_one_global_context():
    expression = (
        "(() => new RegExp('^(.+[.](' + SUPPORTED_ATTACHMENT_EXTENSION_PATTERN "
        "+ '))$', 'i').test('ЗЗ.mp3'))()"
    )
    script = scope_js_attachment_extension_pattern(expression)
    program = (
        "const vm = require('node:vm');\n"
        "const context = vm.createContext({});\n"
        "const expression = " + json.dumps(script) + ";\n"
        "for (let i = 0; i < 3; i++) {\n"
        "  if (vm.runInContext(expression, context) !== true) process.exit(1);\n"
        "}\n"
    )
    result = subprocess.run(
        [shutil.which("node"), "-e", program],
        capture_output=True, text=True, timeout=10,
    )
    assert result.returncode == 0, result.stderr
