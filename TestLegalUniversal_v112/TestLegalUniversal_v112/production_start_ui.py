"""User-confirmed branch-start form embedded in the existing Government/IB chain."""
from __future__ import annotations

from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel,
    QLineEdit, QMessageBox, QPlainTextEdit, QVBoxLayout,
)

import production_cases
import production_registry


class ProductionStartDialog(QDialog):
    """Collect explicit operator confirmations; never infer authority from AI."""

    def __init__(self, source_episode: dict, parent=None):
        super().__init__(parent)
        self.source_episode = dict(source_episode or {})
        self.setWindowTitle("Начало отдельного производства")
        self.setMinimumWidth(560)
        layout = QVBoxLayout(self)
        notice = QLabel(
            "Производство будет создано как отдельная ветвь из выбранного "
            "завершённого шага. Исходное дело и его последовательность "
            "документов не изменяются. Ответ ИИ и второй слой уточнения сами "
            "по себе не подтверждают полномочия или правовое основание. Форма "
            "проверяет только заполнение полей, а не юридическую правильность нормы.")
        notice.setWordWrap(True)
        layout.addWidget(notice)
        source_label = QLabel(
            f"Основание связи: Шаг {self.source_episode.get('step_number', '')} — "
            f"{self.source_episode.get('step_title', '')}; документ "
            f"{self.source_episode.get('source_episode_id', '')}")
        source_label.setWordWrap(True)
        layout.addWidget(source_label)

        self.type_combo = QComboBox()
        self.type_combo.addItem("Уголовное производство · DJA-…-УГ",
                                 production_registry.CRIMINAL)
        self.type_combo.addItem("Административное производство · DJA-…-АД",
                                 production_registry.ADMINISTRATIVE)
        self.source_context = QPlainTextEdit()
        self.source_context.setReadOnly(True)
        self.source_context.setMaximumHeight(170)
        self.source_context.setPlainText(
            str(self.source_episode.get("answer_context") or "")
            or "Для выбранного шага не сохранено текста ответа или уточнений.")
        self.initials = QLineEdit()
        self.initials.setPlaceholderText("Инициалы для отдельной серии DJA")
        self.subject = QLineEdit()
        self.subject.setPlaceholderText("Лицо / событие, к которому относится ветвь")
        self.event_summary = QPlainTextEdit()
        self.event_summary.setPlaceholderText(
            "Кратко изложите установленное событие и связь с исходным документом")
        self.basis_source = QLineEdit()
        self.basis_source.setPlaceholderText("Источник правовой нормы")
        self.basis_citation = QLineEdit()
        self.basis_citation.setPlaceholderText("Точная статья / часть / пункт")
        self.basis_rule = QPlainTextEdit()
        self.basis_rule.setPlaceholderText(
            "Какое правило применимо к этому производству и почему")

        form = QFormLayout()
        form.addRow("Вид ветви", self.type_combo)
        form.addRow("Инициалы для серии DJA", self.initials)
        form.addRow("Ответ и уточнения по исходному шагу", self.source_context)
        form.addRow("Субъект", self.subject)
        form.addRow("Установленное событие", self.event_summary)
        form.addRow("Источник нормы", self.basis_source)
        form.addRow("Реквизиты нормы", self.basis_citation)
        form.addRow("Применимое правило", self.basis_rule)
        layout.addLayout(form)

        self.user_confirmed = QCheckBox(
            "Я явно подтверждаю начало отдельного производства")
        self.competence_confirmed = QCheckBox(
            "Я отдельно проверил(а), что орган и должностное лицо компетентны")
        self.procedure_confirmed = QCheckBox(
            "Я отдельно проверил(а) применимый процессуальный порядок")
        layout.addWidget(self.user_confirmed)
        layout.addWidget(self.competence_confirmed)
        layout.addWidget(self.procedure_confirmed)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Создать ветвь")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Отмена")
        buttons.accepted.connect(self._accept_if_complete)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def payload(self) -> dict:
        return {
            "production_type": str(self.type_combo.currentData() or ""),
            "initials": self.initials.text().strip(),
            "subject": self.subject.text().strip(),
            "event_summary": self.event_summary.toPlainText().strip(),
            "legal_basis": {
                "source": self.basis_source.text().strip(),
                "citation": self.basis_citation.text().strip(),
                "rule": self.basis_rule.toPlainText().strip(),
            },
            "user_confirmed": self.user_confirmed.isChecked(),
            "competence_confirmed": self.competence_confirmed.isChecked(),
            "procedure_confirmed": self.procedure_confirmed.isChecked(),
        }

    def _accept_if_complete(self) -> None:
        data = self.payload()
        missing = []
        for key, label in (("subject", "субъект"),
                           ("event_summary", "описание события")):
            if not data[key]:
                missing.append(label)
        gate = {
            "user_confirmed": data["user_confirmed"],
            "legal_basis": data["legal_basis"],
            "competence_confirmed": data["competence_confirmed"],
            "procedure_confirmed": data["procedure_confirmed"],
        }
        check = production_cases.production_start_gate(**gate)
        if missing or not check["allowed"]:
            missing.extend({"source": "источник нормы",
                            "citation": "точные реквизиты нормы",
                            "rule": "применимое правило"}[key]
                           for key in check.get("missing", []))
            if not data["user_confirmed"]:
                missing.append("явное подтверждение начала")
            if not data["competence_confirmed"]:
                missing.append("подтверждение компетенции")
            if not data["procedure_confirmed"]:
                missing.append("подтверждение процессуального порядка")
            QMessageBox.warning(
                self, "Недостаточно данных",
                "Ветвь не создана. Заполните и подтвердите: "
                + ", ".join(dict.fromkeys(missing)))
            return
        self.accept()
