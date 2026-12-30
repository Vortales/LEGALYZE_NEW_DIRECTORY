"""Helpers for guarding delayed GUI status updates against stale callbacks."""


class StatusLifecycle:
    """Monotonic status revision used to invalidate older delayed resets."""

    def __init__(self):
        self._revision = 0

    @property
    def revision(self) -> int:
        return self._revision

    def advance(self) -> int:
        self._revision += 1
        return self._revision

    def is_current(self, revision: int) -> bool:
        return revision == self._revision
