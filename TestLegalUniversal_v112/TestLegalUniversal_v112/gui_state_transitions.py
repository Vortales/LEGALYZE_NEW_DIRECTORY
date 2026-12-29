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
