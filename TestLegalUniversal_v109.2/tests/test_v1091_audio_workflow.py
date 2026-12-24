import numpy as np
import pytest

from audio_attachment import (
    attachment_names_match,
    exact_filename_count,
    unexpected_attachment_names,
)
from audio_recorder import mix_audio_frames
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
    # The visible upload may already have completed while Google has not yet
    # associated its filename with the individual chip record.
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
