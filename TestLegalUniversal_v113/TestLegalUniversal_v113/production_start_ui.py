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

    def __init__(self, source_episode: dict, parent=None, preferred_type: str = ""):
        super().__init__(parent)
        self.source_episode = dict(source_episode or {})
        self.setWindowTitle("Начало отдельного производства")
        self.setMinimumWidth(560)
        layout = QVBoxLayout(self)
        notice = QLabel(
            "Производство будет создано как отдельная ветвь из выбранного "
            "завершённого шага или предложенного адаптивной цепочкой шага. "
            "В исходную цепочку добавляется ссылка на отдельную ветвь, а документы "
            "ветви продолжают общую нумерацию 0001-N. Ответ ИИ и второй слой уточнения сами "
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
        preferred = production_registry.normalize_type(preferred_type) if preferred_type else ""
        if preferred:
            self.type_combo.setCurrentIndex(
                max(0, self.type_combo.findData(preferred)))
            self.type_combo.setEnabled(False)
            self.type_combo.setToolTip(
                "Вид производства предложен адаптивной цепочкой и зафиксирован "
                "для этого шага; правовое основание всё равно проверяется отдельно.")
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
        self.basis_source.setPlaceholderText("Название нормативного PDF, приложенного к текущему делу")
        self.basis_citation = QLineEdit()
        self.basis_citation.setPlaceholderText("Точные реквизиты, дословно из PDF; пример формата: статья X, часть Y")
        self.basis_rule = QPlainTextEdit()
        self.basis_rule.setPlaceholderText(
            "Содержание применимого правила по приложенному PDF; если не найдено — не угадывать, указать пробел")
        self.articles = QPlainTextEdit()
        self.articles.setPlaceholderText(
            "Реквизиты административных норм — только из PDF текущего дела, "
            "одна подтверждённая норма на строку; не угадывать/не переносить примеры")
        self.articles.setMaximumHeight(72)
        self.facts = QPlainTextEdit()
        self.facts.setPlaceholderText(
            "По строке: status | факт | конкретный источник. Статусы: reported, "
            "confirmed, unknown, no_material, declined, no_response, disputed, refuted. "
            "Для confirmed источник обязателен.")
        self.facts.setMaximumHeight(85)
        self.type_combo.currentIndexChanged.connect(self._sync_type_fields)

        form = QFormLayout()
        form.addRow("Вид ветви", self.type_combo)
        form.addRow("Инициалы для серии DJA", self.initials)
        form.addRow("Ответ и уточнения по исходному шагу", self.source_context)
        form.addRow("Субъект", self.subject)
        form.addRow("Установленное событие", self.event_summary)
        form.addRow("Источник нормы", self.basis_source)
        form.addRow("Реквизиты нормы", self.basis_citation)
        form.addRow("Применимое правило", self.basis_rule)
        form.addRow("Административные статьи", self.articles)
        self.articles_label = form.labelForField(self.articles)
        form.addRow("Существенные факты / статус / источник", self.facts)
        layout.addLayout(form)
        self._sync_type_fields()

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

    def _sync_type_fields(self) -> None:
        is_admin = (str(self.type_combo.currentData() or "")
                    == production_registry.ADMINISTRATIVE)
        self.articles.setVisible(is_admin)
        if getattr(self, "articles_label", None) is not None:
            self.articles_label.setVisible(is_admin)

    def payload(self) -> dict:
        fact_rows = []
        facts_error = ""
        for line in self.facts.toPlainText().splitlines():
            if not line.strip():
                continue
            parts = [part.strip() for part in line.split("|", 2)]
            if len(parts) != 3 or not parts[1]:
                facts_error = "Каждый факт задайте как status | факт | источник."
                continue
            status, value, source = parts
            if status not in production_cases.FACT_STATUSES:
                facts_error = f"Неизвестный статус факта: {status}"
                continue
            if status == "confirmed" and not source:
                facts_error = "Для подтверждённого факта укажите конкретный источник."
                continue
            fact_rows.append({"key": f"fact-{len(fact_rows) + 1}",
                              "value": value, "status": status, "source": source})
        article_rows = [
            {"article": line.strip(), "source": self.basis_source.text().strip()}
            for line in self.articles.toPlainText().splitlines() if line.strip()
        ]
        if (str(self.type_combo.currentData() or "")
                == production_registry.ADMINISTRATIVE and not article_rows):
            citation = self.basis_citation.text().strip()
            if citation:
                article_rows.append({"article": citation,
                                     "source": self.basis_source.text().strip()})
        return {
            "production_type": str(self.type_combo.currentData() or ""),
            "initials": self.initials.text().strip(),
            "subject": self.subject.text().strip(),
            "event_summary": self.event_summary.toPlainText().strip(),
            "administrative_articles": article_rows,
            "facts": fact_rows,
            "facts_error": facts_error,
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
        if data.get("facts_error"):
            missing.append(data["facts_error"])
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
