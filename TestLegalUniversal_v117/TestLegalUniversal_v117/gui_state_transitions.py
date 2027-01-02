"""Pure change-only comparison shared by the GUI audit and its unit tests."""


def changed_fields(previous: dict | None, current: dict | None) -> dict:
    """Return changed keys only; equal repeated observations produce no event."""
    previous = previous or {}
    current = current or {}
    return {
        key: {"from": previous.get(key), "to": current.get(key)}
        for key in sorted(set(previous) | set(current))
        if previous.get(key) != current.get(key)
    }


def audio_indicator_labels(mode: str = "", phase: str = "") -> tuple[str, str]:
    """Return stable button captions that show recording and upload progress."""
    mode = str(mode or "")
    phase = str(phase or "")
    marker = {
        "recording": "● ",
        "finalizing": "… ",
        "uploading": "↑ ",
    }.get(phase, "") if mode in ("attach", "send") else ""
    return ((marker if mode == "attach" else "") + "З",
            (marker if mode == "send" else "") + "З+О")
