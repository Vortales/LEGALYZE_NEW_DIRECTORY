from audio_attachment import exact_filename_count
from gui_state_transitions import changed_fields


def test_state_audit_reports_only_real_transitions():
    previous = {"text": {"fingerprint": "abc", "characters": 5}, "enabled": True}
    same = {"text": {"fingerprint": "abc", "characters": 5}, "enabled": True}
    changed = {"text": {"fingerprint": "def", "characters": 8}, "enabled": False}

    assert changed_fields(previous, same) == {}
    assert changed_fields(previous, changed) == {
        "enabled": {"from": True, "to": False},
        "text": {
            "from": {"fingerprint": "abc", "characters": 5},
            "to": {"fingerprint": "def", "characters": 8},
        },
    }


def test_upload_completion_signal_uses_names_when_chip_is_still_unlabelled():
    observed = {
        "probe_ok": True,
        "chips": [{"name": "", "uploading": False, "error": False}],
        "names": ["ЗЗ.mp3"],
    }
    assert exact_filename_count(observed, "ЗЗ.mp3") == 1
