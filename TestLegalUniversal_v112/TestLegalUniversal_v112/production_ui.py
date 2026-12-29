"""Operator-facing form for the independent production document chain."""
from __future__ import annotations

from PyQt6.QtWidgets import (
    QCheckBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QMessageBox, QPushButton, QPlainTextEdit, QVBoxLayout,
    QInputDialog, QApplication,
)

import production_workflow


class ProductionWorkflowDialog(QDialog):
    """Create steps, record clarifications, issue documents and close a branch."""

    def __init__(self, store, case, parent=None,
                 document_number_allocator=None):
        super().__init__(parent)
        self.store = store
        self.case = case
        self.workflow = production_workflow.ProductionWorkflow(
            store, case, document_number_allocator=document_number_allocator)
        self.setWindowTitle(f"Производство {case.production_number}")
        self.resize(900, 790)
        root = QVBoxLayout(self)
        root.addWidget(QLabel(
            f"{case.production_number} · независимая цепочка документов · "
            "связано с исходным делом " + case.source_case_id +
            f" / документ {case.source_episode_id}"))
        root.addWidget(QLabel(
            "Форма сохраняет введённые оператором тексты, ответы и файлы. "
            "Она не создаёт правовой вывод и не подтверждает юридическую "
            "правильность нормы."))

        self.steps = QListWidget()
        self.steps.currentRowChanged.connect(self._select_step)
        root.addWidget(self.steps, 1)

        self.step_title = QLineEdit()
        self.step_instruction = QPlainTextEdit()
        self.step_instruction.setMaximumHeight(70)
        self.basis_source = QLineEdit()
        self.basis_citation = QLineEdit()
        self.basis_rule = QPlainTextEdit()
        self.basis_rule.setMaximumHeight(70)
        self.confirm_user = QCheckBox("Я явно подтверждаю этот следующий шаг")
        self.confirm_competence = QCheckBox("Компетенция отдельно проверена")
        self.confirm_procedure = QCheckBox("Процессуальный порядок отдельно проверен")
        step_form = QFormLayout()
        step_form.addRow("Название шага", self.step_title)
        step_form.addRow("Запрашиваемое действие", self.step_instruction)
        step_form.addRow("Источник нормы", self.basis_source)
        step_form.addRow("Реквизиты нормы", self.basis_citation)
        step_form.addRow("Применимое правило", self.basis_rule)
        root.addLayout(step_form)
        for widget in (self.confirm_user, self.confirm_competence,
                       self.confirm_procedure):
            root.addWidget(widget)
        add_step = QPushButton("Добавить следующий шаг")
        add_step.clicked.connect(self._add_step)
        root.addWidget(add_step)

        self.clarification_text = QPlainTextEdit()
        self.clarification_text.setPlaceholderText(
            "Вставьте вопросы в нумерованном или маркированном виде. "
            "Например: 1. Где находился предмет?  2) Кто присутствовал?")
        self.clarification_text.setMaximumHeight(90)
        root.addWidget(self.clarification_text)
        clarification_actions = QHBoxLayout()
        parse_button = QPushButton("Разобрать и сохранить вопросы")
        parse_button.clicked.connect(self._parse_clarifications)
        clarification_actions.addWidget(parse_button)
        answer_button = QPushButton("Ответить на следующий вопрос")
        answer_button.clicked.connect(self._answer_question)
        clarification_actions.addWidget(answer_button)
        root.addLayout(clarification_actions)

        self.document_id = QLineEdit()
        self.document_id.setReadOnly(bool(document_number_allocator))
        self.document_title = QLineEdit()
        self.document_body = QPlainTextEdit()
        self.document_body.setPlaceholderText("Текст документа; итоговый текст формируется ИИ по заявке")
        self.document_body.setMaximumHeight(110)
        self.ai_response = QPlainTextEdit()
        self.ai_response.setPlaceholderText("Вставьте ответ ИИ с маркерами PRODUCTION_DOCUMENT_JSON")
        self.ai_response.setMaximumHeight(120)
        self.ai_request_button = QPushButton("Скопировать заявку ИИ для выбранного шага")
        self.ai_request_button.clicked.connect(self._copy_ai_request)
        self.ai_apply_button = QPushButton("Сохранить окончательный документ из ответа ИИ")
        self.ai_apply_button.clicked.connect(self._issue_ai_document)
        root.addWidget(self.ai_request_button)
        root.addWidget(self.ai_response)
        root.addWidget(self.ai_apply_button)
        document_form = QFormLayout()
        document_form.addRow("Номер документа", self.document_id)
        document_form.addRow("Заголовок", self.document_title)
        document_form.addRow("Текст", self.document_body)
        root.addLayout(document_form)
        issue = QPushButton("Сохранить документ и завершить выбранный шаг")
        issue.clicked.connect(self._issue_document)
        root.addWidget(issue)

        self.close_reason = QLineEdit()
        self.close_source = QLineEdit()
        self.close_citation = QLineEdit()
        self.close_rule = QPlainTextEdit()
        self.close_rule.setMaximumHeight(60)
        self.close_document_id = QLineEdit()
        self.close_title = QLineEdit()
        self.close_body = QPlainTextEdit()
        self.close_body.setMaximumHeight(80)
        close_form = QFormLayout()
        close_form.addRow("Основание результата/закрытия", self.close_reason)
        close_form.addRow("Источник нормы закрытия", self.close_source)
        close_form.addRow("Реквизиты нормы", self.close_citation)
        close_form.addRow("Применимое правило", self.close_rule)
        close_form.addRow("Номер отдельного документа закрытия", self.close_document_id)
        close_form.addRow("Заголовок документа", self.close_title)
        close_form.addRow("Текст документа закрытия", self.close_body)
        root.addLayout(close_form)
        self.close_user = QCheckBox("Я явно подтверждаю закрытие производства")
        self.close_competence = QCheckBox("Компетенция проверена")
        self.close_procedure = QCheckBox("Порядок закрытия проверен")
        for widget in (self.close_user, self.close_competence, self.close_procedure):
            root.addWidget(widget)
        close_button = QPushButton("Выдать документ закрытия и закрыть производство")
        close_button.clicked.connect(self._close_production)
        root.addWidget(close_button)
        self._refresh_steps()

    def _current_step(self):
        item = self.steps.currentItem()
        return str(item.data(256)) if item else ""

    def _refresh_steps(self, select_id: str = "") -> None:
        self.steps.blockSignals(True)
        self.steps.clear()
        selected = -1
        for index, step in enumerate(self.case.steps):
            label = (f"{step.get('number', '')}. {step.get('title', '')} · "
                     f"{step.get('status', '')} · документов: "
                     f"{len(step.get('document_ids') or [])}")
            self.steps.addItem(label)
            self.steps.item(index).setData(256, step.get("id", ""))
            if step.get("id") == select_id:
                selected = index
        self.steps.blockSignals(False)
        if selected >= 0:
            self.steps.setCurrentRow(selected)

    def _select_step(self, _row: int) -> None:
        step_id = self._current_step()
        step = next((item for item in self.case.steps if item.get("id") == step_id), None)
        if not step:
            return
        docs = step.get("document_ids") or []
        self.document_id.setText(f"{self.case.production_number}-{len(docs) + 1}")
        self.document_title.setText(step.get("title", ""))

    def _run(self, callback, success: str) -> None:
        try:
            callback()
            self.store.save(self.case)
            self._refresh_steps()
            QMessageBox.information(self, "Производство", success)
        except Exception as exc:
            QMessageBox.warning(self, "Действие не выполнено", str(exc))

    def _add_step(self) -> None:
        data = {
            "title": self.step_title.text().strip(),
            "instruction": self.step_instruction.toPlainText().strip(),
            "legal_basis": {"source": self.basis_source.text().strip(),
                            "citation": self.basis_citation.text().strip(),
                            "rule": self.basis_rule.toPlainText().strip()},
            "user_confirmed": self.confirm_user.isChecked(),
            "competence_confirmed": self.confirm_competence.isChecked(),
            "procedure_confirmed": self.confirm_procedure.isChecked(),
        }
        made = {}
        def action():
            made.update(self.workflow.add_step(**data))
        self._run(action, "Шаг сохранён отдельно от исходного дела.")
        if made:
            self._refresh_steps(made["id"])

    def _parse_clarifications(self) -> None:
        step_id = self._current_step()
        self._run(lambda: self.workflow.add_clarifications(
            step_id, self.clarification_text.toPlainText()),
            "Вопросы сохранены. Каждый вопрос требует явного ответа пользователя "
            "или отдельного подтверждённого закрытия раунда.")

    def _answer_question(self) -> None:
        step_id = self._current_step()
        step = next((row for row in self.case.steps if row.get("id") == step_id), None)
        pending = []
        if step:
            for round_row in step.get("clarification_rounds", []):
                for question in round_row.get("questions", []):
                    if not str(question.get("answer") or "").strip() and not round_row.get("closed"):
                        pending.append((round_row, question))
        if not pending:
            QMessageBox.information(self, "Уточнения", "Нет ожидающих вопросов.")
            return
        round_row, question = pending[0]
        answer, ok = QInputDialog.getMultiLineText(
            self, "Ответ пользователя", question.get("text", ""))
        if not ok:
            return
        self._run(lambda: self.workflow.answer_clarification(
            step_id, round_row["id"], question["id"], answer),
            "Ответ пользователя сохранён.")

    def _copy_ai_request(self) -> None:
        step_id = self._current_step()
        try:
            request = self.workflow.document_generation_request(step_id)
        except Exception as exc:
            QMessageBox.warning(self, "Заявка не подготовлена", str(exc))
            return
        QApplication.clipboard().setText(request)
        QMessageBox.information(
            self, "Заявка ИИ скопирована",
            "Заявка скопирована в буфер обмена. Получите ответ ИИ и вставьте "
            "его ниже, не изменяя служебные маркеры.")

    def _issue_ai_document(self) -> None:
        step_id = self._current_step()
        made = {}
        def action():
            made.update(self.workflow.issue_ai_document(
                step_id=step_id, response=self.ai_response.toPlainText(),
                document_id=self.document_id.text()))
        self._run(action,
                  "Окончательный документ из структурированного ответа ИИ сохранён.")
        if made:
            self.document_id.setText(made.get("id", ""))
            self.document_title.setText(made.get("title", ""))
            self.document_body.setPlainText("")

    def _issue_document(self) -> None:
        step_id = self._current_step()
        self._run(lambda: self.workflow.issue_document(
            step_id=step_id, document_id=self.document_id.text(),
            title=self.document_title.text(), body=self.document_body.toPlainText()),
            "Документ записан в хранилище этого производства; выбранный шаг завершён.")

    def _close_production(self) -> None:
        data = {
            "reason": self.close_reason.text().strip(),
            "legal_basis": {"source": self.close_source.text().strip(),
                            "citation": self.close_citation.text().strip(),
                            "rule": self.close_rule.toPlainText().strip()},
            "document_id": self.close_document_id.text().strip(),
            "title": self.close_title.text().strip(),
            "body": self.close_body.toPlainText().strip(),
            "user_confirmed": self.close_user.isChecked(),
            "competence_confirmed": self.close_competence.isChecked(),
            "procedure_confirmed": self.close_procedure.isChecked(),
        }
        self._run(lambda: self.workflow.close(**data),
                  "Документ закрытия сохранён; производство закрыто.")
        if self.case.status == "closed":
            self.accept()
