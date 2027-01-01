"""QComboBox subclass that exposes popup state for live document-form refreshes.

Refreshing a form may replace item models while Qt's popup is visible; Qt then
closes the popup before the user can choose. Consumers can defer those updates
until ``on_close`` runs. Static combo boxes can use the same class without a
callback and retain normal Qt selection/outside-click behavior.
"""
from __future__ import annotations

from collections.abc import Callable
from PyQt6.QtWidgets import QComboBox


class StableComboBox(QComboBox):
    def __init__(self, parent=None, on_close: Callable[[], None] | None = None):
        super().__init__(parent)
        self._popup_open = False
        self._on_popup_close = on_close

    def popup_is_open(self) -> bool:
        return bool(self._popup_open)

    def showPopup(self) -> None:  # noqa: N802 — Qt virtual
        self._popup_open = True
        super().showPopup()

    def hidePopup(self) -> None:  # noqa: N802 — Qt virtual
        was_open = self._popup_open
        self._popup_open = False
        super().hidePopup()
        if was_open and self._on_popup_close is not None:
            self._on_popup_close()
