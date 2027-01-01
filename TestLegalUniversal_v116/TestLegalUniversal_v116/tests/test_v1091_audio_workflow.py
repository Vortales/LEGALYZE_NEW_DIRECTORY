import builtins
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import numpy as np
import pytest

from audio_attachment import (
    attachment_names_match,
    audio_attachment_status,
    exact_filename_count,
    is_supported_attachment_filename,
    unexpected_attachment_names,
)
from audio_recorder import AudioRecordingSession, _resolve_ffmpeg, mix_audio_frames
from hotkey_policy import blocked_by_document_lock
from win32_hotkeys import (
    HOTKEY_AUDIO_ATTACH_ID,
    HOTKEY_AUDIO_SEND_ID,
    HOTKEY_MIC_ID,
    HOTKEY_TOGGLE_ID,
    HotkeyMonitor,
)


def test_mix_trims_to_shorter_stream_applies_gain_and_normalizes():
    mixed = mix_audio_frames(
        [np.array([0.4, 0.6, 0.2, 0.9], dtype=np.float32)],
        [np.array([0.2, 0.1, 0.3], dtype=np.float32)],
    )
    assert mixed.shape == (3,)
    assert mixed.tolist() == pytest.approx([0.68, 0.82, 0.54])
    normalized = mix_audio_frames(
        [np.array([1.0], dtype=np.float32)],
        [np.array([1.0], dtype=np.float32)],
    )
    assert normalized.tolist() == pytest.approx([1.0])


def test_mix_rejects_missing_audio_stream():
    with pytest.raises(ValueError, match="микрофона"):
        mix_audio_frames([], [np.ones(4, dtype=np.float32)])


def test_soundcard_import_error_is_included_in_recording_start_message(monkeypatch, tmp_path):
    real_import = builtins.__import__

    def fail_soundcard(name, *args, **kwargs):
        if name == "soundcard":
            raise ModuleNotFoundError("No module named 'soundcard'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fail_soundcard)
    session = AudioRecordingSession(tmp_path / "recording.mp3")
    with pytest.raises(RuntimeError, match="ModuleNotFoundError: No module named 'soundcard'") as error:
        session.start()
    assert isinstance(error.value.__cause__, ModuleNotFoundError)


def test_ffmpeg_resolver_uses_static_ffmpeg_absolute_path_not_path_search(monkeypatch, tmp_path):
    executable = tmp_path / "ffmpeg.exe"
    executable.write_bytes(b"test executable placeholder")
    fake = ModuleType("static_ffmpeg")
    fake.run = SimpleNamespace(
        get_or_fetch_platform_executables_else_raise=lambda: (str(executable), "ffprobe.exe"))
    monkeypatch.setitem(sys.modules, "static_ffmpeg", fake)

    assert _resolve_ffmpeg() == str(executable)


def test_ffmpeg_resolver_reports_missing_executable(monkeypatch, tmp_path):
    missing = tmp_path / "ffmpeg.exe"
    fake = ModuleType("static_ffmpeg")
    fake.run = SimpleNamespace(
        get_or_fetch_platform_executables_else_raise=lambda: (str(missing), "ffprobe.exe"))
    monkeypatch.setitem(sys.modules, "static_ffmpeg", fake)

    with pytest.raises(RuntimeError, match="не создал исполняемый файл ffmpeg"):
        _resolve_ffmpeg()


def test_ffmpeg_resolver_finds_exe_below_reported_bin_directory(monkeypatch, tmp_path):
    bin_dir = tmp_path / "static_ffmpeg" / "bin"
    executable = bin_dir / "win32" / "ffmpeg.exe"
    executable.parent.mkdir(parents=True)
    executable.write_bytes(b"test executable placeholder")
    fake = ModuleType("static_ffmpeg")
    fake.run = SimpleNamespace(
        SELF_DIR=str(bin_dir.parent),
        get_or_fetch_platform_executables_else_raise=lambda: (str(bin_dir), "ffprobe.exe"),
        get_platform_key=lambda: "win32",
    )
    monkeypatch.setitem(sys.modules, "static_ffmpeg", fake)

    assert _resolve_ffmpeg() == str(executable)


def test_ffmpeg_resolver_uses_writable_user_cache_when_supported(monkeypatch, tmp_path):
    cache_root = tmp_path / "appdata"
    monkeypatch.setattr("storage_paths.app_dir", lambda: cache_root)
    fake = ModuleType("static_ffmpeg")
    seen = {}

    def fetch(download_dir=None):
        seen["download_dir"] = download_dir
        executable = Path(download_dir) / "ffmpeg.exe"
        executable.parent.mkdir(parents=True, exist_ok=True)
        executable.write_bytes(b"test executable placeholder")
        return str(executable), "ffprobe.exe"

    fake.run = SimpleNamespace(
        get_or_fetch_platform_executables_else_raise=fetch,
        get_platform_key=lambda: "win32",
    )
    monkeypatch.setitem(sys.modules, "static_ffmpeg", fake)

    assert _resolve_ffmpeg() == str(cache_root / "ffmpeg-cache" / "win32" / "ffmpeg.exe")
    assert seen["download_dir"] == str(cache_root / "ffmpeg-cache" / "win32")


def test_ffmpeg_resolver_retries_when_user_cache_has_stale_install_marker(monkeypatch, tmp_path):
    cache_dir = tmp_path / "appdata" / "ffmpeg-cache" / "win32"
    cache_dir.mkdir(parents=True)
    (cache_dir / "installed.crumb").write_text("stale", encoding="utf-8")
    monkeypatch.setattr("storage_paths.app_dir", lambda: tmp_path / "appdata")
    fake = ModuleType("static_ffmpeg")
    calls = []

    def fetch(download_dir=None):
        calls.append(download_dir)
        executable = Path(download_dir) / "ffmpeg.exe"
        if len(calls) == 2:
            executable.write_bytes(b"re-downloaded executable")
        return str(executable), "ffprobe.exe"

    fake.run = SimpleNamespace(
        get_or_fetch_platform_executables_else_raise=fetch,
        get_platform_key=lambda: "win32",
    )
    monkeypatch.setitem(sys.modules, "static_ffmpeg", fake)

    assert _resolve_ffmpeg() == str(cache_dir / "ffmpeg.exe")
    assert len(calls) == 2
    assert not (cache_dir / "installed.crumb").exists()


def test_attachment_set_is_strict_and_case_insensitive():
    expected = ["X.pdf", "Шаблон.txt", "ЗЗ.mp3"]
    assert attachment_names_match(["x.PDF", "Шаблон.txt", "зз.mp3"], expected)
    assert not attachment_names_match(expected + ["extra.txt"], expected)
    assert unexpected_attachment_names(
        ["X.pdf", "Шаблон.txt", "extra.txt"], expected) == ["extra.txt"]
    assert unexpected_attachment_names(expected, ["X.pdf", "Шаблон.txt"]) == ["ЗЗ.mp3"]


def test_exact_audio_chip_count_does_not_match_substrings():
    state = {"chips": [{"name": "old_ЗЗ.mp3"}, {"name": "ЗЗ.mp3"},
                       {"name": "ЗЗ.mp3"}], "names": ["old_ЗЗ.mp3", "ЗЗ.mp3"]}
    assert exact_filename_count(state, "ЗЗ.mp3") == 2


def test_only_window_hotkey_is_allowed_during_document_workflow():
    assert not blocked_by_document_lock(HOTKEY_TOGGLE_ID, True, HOTKEY_TOGGLE_ID)
    for key_id in (HOTKEY_MIC_ID, HOTKEY_AUDIO_ATTACH_ID, HOTKEY_AUDIO_SEND_ID):
        assert blocked_by_document_lock(key_id, True, HOTKEY_TOGGLE_ID)
        assert not blocked_by_document_lock(key_id, False, HOTKEY_TOGGLE_ID)


def test_hotkey_monitor_preserves_two_key_call_and_accepts_audio_keys():
    monitor = HotkeyMonitor(lambda _key_id: None)
    monitor._get_state = lambda _vk: False
    assert monitor.set_keys(0x71, 0x72)
    assert monitor.keys[HOTKEY_TOGGLE_ID] == 0x71
    assert monitor.keys[HOTKEY_MIC_ID] == 0x72
    assert monitor.set_keys(0x71, 0x72, 0x73, 0x74)
    assert monitor.keys[HOTKEY_AUDIO_ATTACH_ID] == 0x73
    assert monitor.keys[HOTKEY_AUDIO_SEND_ID] == 0x74


def test_audio_chip_detection_falls_back_to_composer_names_when_chip_is_unlabelled():
    state = {
        "chips": [{"name": "", "uploading": False, "error": False}],
        "names": ["ЗЗ.mp3"],
    }
    assert exact_filename_count(state, "ЗЗ.mp3") == 1


def test_audio_chip_count_still_prefers_exact_named_chips():
    state = {
        "chips": [{"name": "other.mp3"}, {"name": "ЗЗ.mp3"}],
        "names": ["ЗЗ.mp3", "ЗЗ.mp3"],
    }
    assert exact_filename_count(state, "ЗЗ.mp3") == 1


def test_browser_filename_filter_accepts_cyrillic_mp3_exactly():
    assert is_supported_attachment_filename("ЗЗ.mp3")
    assert is_supported_attachment_filename("zz.MP3")
    assert not is_supported_attachment_filename("ЗЗ.mp3.exe")


def test_exact_mp3_ready_is_not_blocked_by_another_chip_uploading_or_failing():
    state = {
        "chips": [
            {"name": "ЗЗ.mp3", "uploading": False, "error": False},
            {"name": "other.pdf", "uploading": True, "error": False},
            {"name": "bad.txt", "uploading": False, "error": True},
        ],
        "names": ["ЗЗ.mp3"],
        "uploading": True,
        "errors": 1,
    }
    assert audio_attachment_status(state, "ЗЗ.mp3") == {
        "count": 1, "uploading": False, "error": False,
        "ready": True, "source": "named-chip",
    }


def test_exact_mp3_waits_for_its_own_progress_and_fails_on_its_own_error():
    progress = {"chips": [{"name": "ЗЗ.mp3", "uploading": True, "error": False}],
                "names": [], "uploading": True}
    error = {"chips": [{"name": "ЗЗ.mp3", "uploading": False, "error": True}],
             "names": [], "errors": 1}
    assert not audio_attachment_status(progress, "ЗЗ.mp3")["ready"]
    assert audio_attachment_status(progress, "ЗЗ.mp3")["uploading"]
    assert audio_attachment_status(error, "ЗЗ.mp3")["error"]


def test_unlabelled_chip_uses_ready_name_list_without_global_spinner_fallback():
    state = {"chips": [{"name": "", "uploading": True, "error": False}],
             "names": ["ЗЗ.mp3"], "uploading": True, "errors": 1}
    status = audio_attachment_status(state, "ЗЗ.mp3")
    assert status["ready"]
    assert status["source"] == "ready-name-list"
