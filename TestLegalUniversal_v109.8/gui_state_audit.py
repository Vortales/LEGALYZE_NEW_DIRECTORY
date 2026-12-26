"""Change-only, privacy-safe audit of visible application widget state."""
from __future__ import annotations

import hashlib
import os
import re
import weakref

from PyQt6.QtCore import QObject, QEvent
from gui_state_transitions import changed_fields

from PyQt6.QtWidgets import (
    QAbstractButton,
    QComboBox,
    QLabel,
    QLineEdit,
    QListWidget,
    QPlainTextEdit,
    QProgressBar,
    QTabWidget,
    QTextEdit,
    QWidget,
)


_SESSION_SALT = os.urandom(32)
_TRACKED_TYPES = (QLabel, QAbstractButton, QComboBox, QLineEdit, QListWidget,
                  QPlainTextEdit, QProgressBar, QTabWidget, QTextEdit)
_TRACKED_EVENTS = {
    QEvent.Type.Paint,
    QEvent.Type.Show,
    QEvent.Type.Hide,
    QEvent.Type.EnabledChange,
    QEvent.Type.StyleChange,
    QEvent.Type.FontChange,
    QEvent.Type.LayoutRequest,
    QEvent.Type.DynamicPropertyChange,
    QEvent.Type.Polish,
    QEvent.Type.PolishRequest,
}


def _token(value: str) -> str:
    """Return a per-process keyed fingerprint; never persist displayed text."""
    raw = str(value or "").encode("utf-8", "replace")
    return hashlib.sha256(_SESSION_SALT + raw).hexdigest()[:16]


def _text_state(value: str) -> dict:
    value = str(value or "")
    return {"fingerprint": _token(value), "characters": len(value)}


class GuiStateAudit(QObject):
    """Observe text/control state changes for one MainWindow and its dialogs.

    Text itself, tooltips, document fields, chat content and filenames are never
    written to the log. Text-bearing states are represented by a salted,
    session-only fingerprint and character count. Repeated observations with
    the same values are discarded.
    """

    def __init__(self, root: QWidget, diagnostics, parent=None):
        super().__init__(parent or root)
        self.root_ref = weakref.ref(root)
        self.diagnostics = diagnostics
        self._last = weakref.WeakKeyDictionary()
        self._seed(root)
        from PyQt6.QtWidgets import QApplication
        application = QApplication.instance()
        if application is not None:
            application.installEventFilter(self)

    def _belongs_to_root(self, widget: QWidget) -> bool:
        root = self.root_ref()
        current = widget
        while current is not None:
            if current is root:
                return True
            parent = current.parentWidget()
            if parent is None:
                break
            current = parent
        return False

    def _state(self, widget: QWidget) -> dict:
        state = {
            "enabled": bool(widget.isEnabled()),
            "visible": bool(widget.isVisible()),
            "style": _text_state(widget.styleSheet()),
            "tooltip": _text_state(widget.toolTip()),
        }
        root = self.root_ref()
        is_main_status = widget is getattr(root, "status_label", None)
        # MainWindow.status_label has a richer transition event in _set_status;
        # skip only that exact widget, not a similarly named document label.
        if not is_main_status:
            if isinstance(widget, QLabel):
                state["text"] = _text_state(widget.text())
            elif isinstance(widget, QAbstractButton):
                state["text"] = _text_state(widget.text())
                state["checked"] = bool(widget.isCheckable() and widget.isChecked())
            elif isinstance(widget, QComboBox):
                state["selection"] = int(widget.currentIndex())
                state["selected_text"] = _text_state(widget.currentText())
            elif isinstance(widget, (QLineEdit, QPlainTextEdit, QTextEdit)):
                # Fingerprint only: these controls can contain personal/legal text.
                value = widget.text() if isinstance(widget, QLineEdit) else widget.toPlainText()
                state["text"] = _text_state(value)
            elif isinstance(widget, QListWidget):
                state["rows"] = int(widget.count())
                state["selection"] = int(widget.currentRow())
                item = widget.currentItem()
                state["selected_text"] = _text_state(item.text() if item else "")
            elif isinstance(widget, QTabWidget):
                index = int(widget.currentIndex())
                state["selection"] = index
                state["selected_text"] = _text_state(widget.tabText(index) if index >= 0 else "")
            elif isinstance(widget, QProgressBar):
                state["progress"] = int(widget.value())
        return state

    def _component(self, widget: QWidget) -> str:
        name = widget.objectName()
        if name and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.:-]{0,99}", name):
            return name
        return type(widget).__name__

    def _capture(self, widget: QWidget) -> None:
        if not isinstance(widget, _TRACKED_TYPES) or not self._belongs_to_root(widget):
            return
        current = self._state(widget)
        previous = self._last.get(widget)
        self._last[widget] = current
        if previous is None or previous == current:
            return
        changes = changed_fields(previous, current)
        if changes:
            self.diagnostics.event(
                "gui.widget_state_transition",
                component=self._component(widget),
                widget_type=type(widget).__name__,
                changes=changes,
                result_code="state_changed",
            )

    def _seed(self, root: QWidget) -> None:
        self._capture(root)
        for widget in root.findChildren(QWidget):
            self._capture(widget)

    def eventFilter(self, watched, event):
        try:
            if (isinstance(watched, QWidget)
                    and event.type() in _TRACKED_EVENTS):
                self._capture(watched)
        except Exception:
            self.diagnostics.exception("gui.state_audit")
        return False
