"""Regression for IB sufficient-marker handling in the service answer path."""
from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace


ROOT = Path(__file__).resolve().parents[1]


def _load_service_answer():
    source = (ROOT / "main.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    window = next(
        node for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == "MainWindow"
    )
    method = next(
        node for node in window.body
        if isinstance(node, ast.FunctionDef)
        and node.name == "_gov_service_answer"
    )

    namespace = {
        "gmodes": SimpleNamespace(is_ib=lambda mode: mode == "ib-review"),
        "ogp_chain": SimpleNamespace(clarify_enough=lambda text: True),
        "pgov": SimpleNamespace(
            extract_ai_answer=lambda saved, request: "Ответ уточнения"
        ),
        "SERVICE_SETTLE_POLLS": 8,
        "ANSWER_REASON_NONE": "",
    }
    module = ast.Module(body=[method], type_ignores=[])
    exec(compile(module, str(ROOT / "main.py"), "exec"), namespace)
    return namespace["_gov_service_answer"]


class _Timer:
    def __init__(self):
        self.stopped = False

    def stop(self):
        self.stopped = True


class _WindowStub:
    _doc_request_text = ""
    _service_handled_text = None
    _service_handled_node = ""
    _doc_settle_count = 0

    def __init__(self):
        self._doc_watch_timer = _Timer()
        self._gov_answer_reason = ""

    def _gov_answer_mode(self):
        return "ib-review"

    def _answer_settled(self, *_args, **_kwargs):
        raise AssertionError("closed exact marker must not wait for settling")


def test_ib_sufficient_marker_extracts_body_before_marker_check():
    handle = _load_service_answer()
    window = _WindowStub()

    ready, answer, raw = handle(
        window, "Сведений достаточно: уточнение не требуется", "1"
    )

    assert ready is True
    assert answer == "Ответ уточнения"
    assert raw == "Сведений достаточно: уточнение не требуется"
    assert window._doc_watch_timer.stopped is True
