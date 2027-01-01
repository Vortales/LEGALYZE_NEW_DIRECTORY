from unittest.mock import patch

import pytest

try:
    import main
except BaseException as exc:
    pytest.skip(f"main.py requires the optional desktop GUI runtime: {exc}",
                allow_module_level=True)


def _surface(verdict, *, composer=1, ready="complete"):
    return {
        "verdict": verdict, "ready": ready, "composer": composer,
        "files": 0, "chips": 0, "dark": False, "bg": "rgb(255, 255, 255)",
        "account": True, "pending": 0, "bodyChildren": 1, "lang": "ru",
        "host": "gemini.google.com", "path": "/app",
    }


def test_login_surface_never_reports_chat_ready():
    with patch.object(main, "probe_page_surface", return_value=_surface("login")):
        result = main.wait_for_chat_surface(object(), timeout=1, poll=1, light=False)
    assert result["ready"] is False
    assert result["blocked"] == "login"


def test_unknown_surface_with_textbox_never_reports_chat_ready():
    with patch.object(main, "probe_page_surface", return_value=_surface("unknown")), \
            patch.object(main.time, "sleep", return_value=None):
        result = main.wait_for_chat_surface(object(), timeout=1, poll=1, light=False)
    assert result["ready"] is False
    assert result["blocked"] == "unknown_surface"


def test_recognized_gemini_composer_can_become_ready_after_stable_samples():
    with patch.object(main, "probe_page_surface", return_value=_surface("gemini")), \
            patch.object(main.time, "sleep", return_value=None):
        result = main.wait_for_chat_surface(object(), timeout=1, poll=1, light=False)
    assert result["ready"] is True
    assert result["verdict"] == "gemini"
