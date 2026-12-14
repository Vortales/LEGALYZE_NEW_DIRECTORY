"""Independent IB intake and decision dialog.

This is intentionally a separate window/store from Government, IAD and ID.
AI response generation remains the application's normal browser workflow; the
operator can export a scoped prompt and import the resulting marked document.
"""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QListWidget, QMessageBox, QPushButton, QSplitter, QTextEdit,
    QVBoxLayout, QWidget,
)

import ib_case
import ib_documents
import ib_instructions
import ib_render


ROUTES = (
    ("Поступило по завершённой официальной передаче ОГП",
     ib_case.SOURCE_OGP_TRANSFERRED),
    ("Есть только копия; ожидание решения ОГП",
     ib_case.SOURCE_OGP_PENDING),
    ("Сообщение подано непосредственно в IB",
     ib_case.SOURCE_DIRECT),
    ("Ситуация выявлена IB самостоятельно",
     ib_case.SOURCE_SITUATION),
)


class StableComboBox(QComboBox):
    """Defer popup display until the opening mouse/key event has completed.

    Some supported Windows styles dismiss a native QComboBox popup at once
    when it is opened from the first mouse press in a newly shown modal dialog.
    Scheduling the actual popup for the next event-loop turn avoids that
    press/release race while leaving normal selection and outside-click closing
    behavior unchanged.
    """
    def __init__(self, parent=None):
        super().__init__(parent)
        self._popup_pending = False

    def showPopup(self) -> None:
        if self._popup_pending:
            return
        self._popup_pending = True
        QTimer.singleShot(40, self._show_popup_after_input)

    def _show_popup_after_input(self) -> None:
        self._popup_pending = False
        if self.isVisible() and self.isEnabled():
            QComboBox.showPopup(self)


class IBDialog(QDialog):
    def __init__(self, parent=None, root: str | Path | None = None,
                 assets=None):
        super().__init__(parent)
        self.setWindowTitle("Intelligence Branch — самостоятельное производство")
        self.resize(1050, 760)
        self.store = ib_case.IBCaseStore(root or self._default_root())
        self.assets = assets
        self.selected_case: ib_case.IBCase | None = None
        self._build()
        self._refresh_cases()
        self._source_changed()

    @staticmethod
    def _default_root() -> Path:
        import storage_paths
        return Path(storage_paths.app_dir()) / "documents"

    def _choose_file(self, target: QLineEdit) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Выбрать документ", "", "Документы (*.pdf *.txt *.docx *.png *.jpg *.jpeg);;Все файлы (*)")
        if path:
            target.setText(path)

    def _build(self) -> None:
        root = QVBoxLayout(self)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.addWidget(QLabel("Самостоятельные дела IB"))
        self.case_list = QListWidget()
        self.case_list.currentRowChanged.connect(self._select_case)
        left_layout.addWidget(self.case_list)
        self.new_button = QPushButton("Новый материал")
        self.new_button.clicked.connect(self._new_material)
        left_layout.addWidget(self.new_button)
        splitter.addWidget(left)

        right = QWidget()
        layout = QVBoxLayout(right)
        form = QFormLayout()
        self.route = StableComboBox()
        for label, key in ROUTES:
            self.route.addItem(label, key)
        self.route.currentIndexChanged.connect(self._source_changed)
        form.addRow("Входящий маршрут:", self.route)
        self.subject = QLineEdit()
        form.addRow("Лицо / предмет:", self.subject)
        self.department = QLineEdit()
        form.addRow("Ведомство:", self.department)
        self.immunity = StableComboBox()
        self.immunity.addItem("Не установлено", ib_case.IMMUNITY_UNKNOWN)
        self.immunity.addItem("Иммунитет есть", ib_case.IMMUNITY_YES)
        self.immunity.addItem("Иммунитета нет", ib_case.IMMUNITY_NO)
        form.addRow("Иммунитет:", self.immunity)
        self.competence = StableComboBox()
        self.competence.addItem("Не подтверждена", None)
        self.competence.addItem("Подтверждена", True)
        self.competence.addItem("Не подтверждена / нужен маршрут", False)
        form.addRow("Компетенция IB:", self.competence)
        self.leadership = StableComboBox()
        self.leadership.addItem("Согласование не получено", False)
        self.leadership.addItem("Согласование получено", True)
        form.addRow("Передача исходящего материала:", self.leadership)
        self.ai_order = QLineEdit()
        self.ai_order.setPlaceholderText("Реквизиты выданного AI; запрос/проект не подходит")
        form.addRow("Реквизиты AI:", self.ai_order)
        self.ai_verified = StableComboBox()
        self.ai_verified.addItem("Не получен / не проверен", False)
        self.ai_verified.addItem("Получен и проверен", True)
        form.addRow("Статус ордера AI:", self.ai_verified)
        self.original_file = QLineEdit()
        self.original_file.setPlaceholderText("Путь к исходному обращению (обязательно для ОГП-передачи)")
        original_row = QWidget()
        original_row_layout = QHBoxLayout(original_row)
        original_row_layout.setContentsMargins(0, 0, 0, 0)
        original_row_layout.addWidget(self.original_file, 1)
        original_browse = QPushButton("Выбрать…")
        original_browse.clicked.connect(lambda: self._choose_file(self.original_file))
        original_row_layout.addWidget(original_browse)
        form.addRow("Исходный документ:", original_row)
        self.transfer = QLineEdit()
        self.transfer.setPlaceholderText("Путь к документу завершённой передачи ОГП")
        transfer_row = QWidget()
        transfer_row_layout = QHBoxLayout(transfer_row)
        transfer_row_layout.setContentsMargins(0, 0, 0, 0)
        transfer_row_layout.addWidget(self.transfer, 1)
        transfer_browse = QPushButton("Выбрать…")
        transfer_browse.clicked.connect(lambda: self._choose_file(self.transfer))
        transfer_row_layout.addWidget(transfer_browse)
        form.addRow("Документ передачи:", transfer_row)
        self.transfer_id = QLineEdit()
        form.addRow("ID передачи ОГП:", self.transfer_id)
        self.original = QTextEdit()
        self.original.setPlaceholderText("Текст сообщения / исходного обращения")
        self.original.setMinimumHeight(120)
        form.addRow("Исходный материал:", self.original)
        self.situation = QTextEdit()
        self.situation.setPlaceholderText("Для самостоятельно выявленной ситуации IB")
        self.situation.setMinimumHeight(90)
        form.addRow("Описание ситуации:", self.situation)
        layout.addLayout(form)
        self.status_label = QLabel("Новый материал не сохранён")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)
        actions = QHBoxLayout()
        self.save_button = QPushButton("Сохранить и создать заявку")
        self.save_button.clicked.connect(self._save_case)
        actions.addWidget(self.save_button)
        self.pending_button = QPushButton("Сформировать запрос в ОГП")
        self.pending_button.clicked.connect(self._export_ogp_request)
        actions.addWidget(self.pending_button)
        self.import_button = QPushButton("Разобрать постановление из ответа")
        self.import_button.clicked.connect(self._import_document)
        actions.addWidget(self.import_button)
        layout.addLayout(actions)
        layout.addWidget(QLabel("Заявка / ответ ИИ (вставьте полный ответ с маркерами):"))
        self.ai_text = QTextEdit()
        layout.addWidget(self.ai_text, 1)
        splitter.addWidget(right)
        splitter.setSizes([270, 780])
        root.addWidget(splitter)

    def _source_changed(self, *_args) -> None:
        source = self.route.currentData()
        pending = source == ib_case.SOURCE_OGP_PENDING
        transferred = source == ib_case.SOURCE_OGP_TRANSFERRED
        self.transfer.setEnabled(transferred)
        self.transfer_id.setEnabled(transferred)
        self.original_file.setEnabled(transferred)
        self.pending_button.setVisible(pending)
        self.save_button.setEnabled(not pending)
        self.status_label.setText(
            "ОЖИДАНИЕ ОГП: IB-дело не создаётся, расследование не начинается. "
            "Сформируйте отдельный запрос о формальной переадресации."
            if pending else ""
        )

    def _refresh_cases(self) -> None:
        self.case_list.blockSignals(True)
        self.case_list.clear()
        status_names = {
            ib_case.STATUS_WAITING_OGP: "ожидает решения ОГП",
            ib_case.STATUS_WAITING_AI: "ожидает AI",
            ib_case.STATUS_WAITING_REVIEW: "ожидает проверки",
            ib_case.STATUS_OPEN: "открыто",
            ib_case.STATUS_WAITING_LEADERSHIP: "ожидает согласования руководства",
            ib_case.STATUS_TRANSFERRED: "передано",
            ib_case.STATUS_REFUSED: "отказано",
            ib_case.STATUS_CLOSED: "закрыто",
        }
        for case in self.store.list_cases():
            source_name = next((label for label, key in ROUTES if key == case.source),
                               case.source)
            self.case_list.addItem(
                f"{case.number} · {status_names.get(case.status, case.status)} · {source_name}")
        self.case_list.blockSignals(False)

    def _select_case(self, row: int) -> None:
        cases = self.store.list_cases()
        self.selected_case = cases[row] if 0 <= row < len(cases) else None
        if self.selected_case:
            case = self.selected_case
            self.route.setCurrentIndex(max(0, self.route.findData(case.source)))
            self.subject.setText(case.subject)
            self.department.setText(case.subject_department)
            self.immunity.setCurrentIndex(max(0, self.immunity.findData(case.immunity)))
            self.competence.setCurrentIndex(max(0, self.competence.findData(case.competence)))
            self.leadership.setCurrentIndex(max(0, self.leadership.findData(case.leadership_approved)))
            self.ai_order.setText(case.ai_order)
            self.ai_verified.setCurrentIndex(
                max(0, self.ai_verified.findData(case.ai_order_verified)))
            self.original_file.setText(case.original_document)
            self.transfer.setText(case.transfer_document)
            self.transfer_id.setText(case.transfer_id)
            self.original.setPlainText(case.source_text)
            self.status_label.setText(f"{case.number}: {case.status}")

    def _new_material(self) -> None:
        self.selected_case = None
        self.route.setCurrentIndex(0)
        for field in (self.subject, self.department, self.ai_order,
                      self.original_file, self.transfer, self.transfer_id):
            field.clear()
        self.original.clear()
        self.situation.clear()
        self.immunity.setCurrentIndex(0)
        self.competence.setCurrentIndex(0)
        self.ai_verified.setCurrentIndex(0)
        self.leadership.setCurrentIndex(0)
        self.ai_text.clear()
        self.status_label.setText("Новый материал не сохранён")

    def _request(self, case: ib_case.IBCase | None = None) -> ib_documents.IBRequest:
        source = self.route.currentData()
        action = {
            ib_case.SOURCE_OGP_TRANSFERRED: "OGP_TRANSFERRED",
            ib_case.SOURCE_OGP_PENDING: "OGP_REFERRAL_REQUEST",
            ib_case.SOURCE_DIRECT: "DIRECT_REPORT",
            ib_case.SOURCE_SITUATION: "IB_SITUATION",
        }[source]
        return ib_documents.IBRequest(
            action=action, source=source,
            original_text=(self.original.toPlainText()
                           or (self.situation.toPlainText()
                               if source == ib_case.SOURCE_SITUATION else "")),
            case_number=case.number if case else "",
            subject=self.subject.text(), subject_department=self.department.text(),
            situation=self.situation.toPlainText(),
            transfer_document=self.transfer.text(),
            original_document=self.original_file.text(),
            transfer_id=self.transfer_id.text(),
            immunity=self.immunity.currentData(), ai_order=self.ai_order.text(),
            ai_order_verified=bool(self.ai_verified.currentData()),
            competence_note=("confirmed" if self.competence.currentData() is True
                             else "not confirmed" if self.competence.currentData() is False
                             else "unknown"),
            leadership_approval=("approved" if self.leadership.currentData()
                                 else "pending"),
        )

    def _write_prompt(self, text: str, suggested: str) -> Path | None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Сохранить заявку IB", suggested, "Текст (*.txt)")
        if not path:
            return None
        target = Path(path)
        target.write_text(text, encoding="utf-8")
        self.ai_text.setPlainText(text)
        return target

    def _export_ogp_request(self) -> None:
        request = self._request()
        if not request.original_text.strip():
            QMessageBox.warning(self, "Запрос в ОГП", "Добавьте копию исходного обращения.")
            return
        text = request.to_chat_txt()
        instructions = "\n\n".join(
            f"--- Инструкция IB: {path.name} ---\n{path.read_text(encoding='utf-8')}"
            for path in ib_instructions.paths_for_ib())
        path = self._write_prompt(text + "\n\n" + instructions,
                                  "IB-запрос-в-ОГП.txt")
        if path:
            self.status_label.setText(
                "ОЖИДАНИЕ ОГП: запрос подготовлен, но IB-дело не создано. "
                "Сохранён файл: " + str(path))

    def _save_case(self) -> None:
        request = self._request()
        route = ib_case.classify_initial_route(
            source=request.source, original_text=request.original_text,
            transfer_document=request.transfer_document,
            ogp_request_document="")
        if not route.get("ok"):
            QMessageBox.warning(self, "IB", "Исходный материал обязателен.")
            return
        if not route.get("case_may_open"):
            QMessageBox.warning(self, "IB", "По этому маршруту IB-дело пока не создаётся.")
            return
        if request.source == ib_case.SOURCE_OGP_TRANSFERRED and not request.transfer_document:
            QMessageBox.warning(self, "IB", "Приложите документ завершённой передачи ОГП.")
            return
        if request.source == ib_case.SOURCE_OGP_TRANSFERRED:
            original_path = Path(request.original_document)
            if not original_path.is_file():
                QMessageBox.warning(self, "IB", "Приложите исходное обращение из передачи ОГП.")
                return
            if not request.transfer_id.strip():
                QMessageBox.warning(self, "IB", "Укажите уникальный номер/ID документа передачи ОГП.")
                return
            path = Path(request.transfer_document)
            if not path.is_file():
                QMessageBox.warning(self, "IB", "Файл передачи ОГП не найден на диске.")
                return
        if self.selected_case:
            case = self.selected_case
            case.source_text = request.original_text
            case.subject = request.subject
            case.subject_department = request.subject_department
            case.immunity = request.immunity
            case.competence = self.competence.currentData()
            case.ai_order = request.ai_order
            case.ai_order_verified = request.ai_order_verified
            case.leadership_approved = bool(self.leadership.currentData())
            case.original_document = request.original_document
            case.transfer_document = request.transfer_document
            case.transfer_id = request.transfer_id
            case.status = route["status"]
            self.store.save(case)
        else:
            case, created = self.store.create(
                source=request.source, source_text=request.original_text,
                transfer_id=request.transfer_id,
                subject=request.subject,
                subject_department=request.subject_department,
                immunity=request.immunity, ai_order=request.ai_order,
                ai_order_verified=request.ai_order_verified,
                competence=self.competence.currentData(),
                leadership_approved=bool(self.leadership.currentData()),
                original_document=request.original_document or "pasted-text",
                transfer_document=request.transfer_document,
                status=route["status"])
            if not created:
                self.selected_case = case
                QMessageBox.information(self, "IB", f"Передача уже учтена в деле {case.number}.")
        self.selected_case = case
        self.status_label.setText(f"Дело {case.number}: {case.status}")
        self._refresh_cases()
        self._export_case_prompt(case)

    def _export_case_prompt(self, case: ib_case.IBCase) -> None:
        request = self._request(case)
        instructions = "\n\n".join(
            f"--- Инструкция IB: {path.name} ---\n{path.read_text(encoding='utf-8')}"
            for path in ib_instructions.paths_for_ib())
        self._write_prompt(request.to_chat_txt() + "\n\n" + instructions,
                           f"{case.number}-заявка.txt")

    def _import_document(self) -> None:
        if not self.selected_case:
            QMessageBox.warning(self, "IB", "Сначала выберите или сохраните дело.")
            return
        request = self._request(self.selected_case)
        response = self.ai_text.toPlainText()
        if ib_documents.extract_clarification(response):
            self.selected_case.notes.append(response)
            self.selected_case.status = ib_case.STATUS_WAITING_REVIEW
            self.store.save(self.selected_case)
            QMessageBox.information(self, "IB", "Раунд уточнений сохранён. Решение не сформировано.")
            return
        document = ib_documents.IBDocument.from_response(response, request)
        if not document:
            QMessageBox.warning(self, "IB", "Не найден блок постановления IB с требуемыми маркерами.")
            return
        if not document.decision_valid():
            QMessageBox.warning(
                self, "IB", "Решение не прошло проверки. Отказ требует конкретного допустимого основания; "
                "передача — адресата, маршрута и согласования руководства.")
            return
        if not document.type_matches_source(self.selected_case.source):
            expected = document.expected_type_for(self.selected_case.source)
            QMessageBox.warning(
                self, "IB", f"Тип документа не соответствует входящему режиму. "
                f"Для этого маршрута нужен отдельный документ: {expected or 'не определён'}.")
            return
        missing = document.missing_fields()
        if missing:
            QMessageBox.warning(self, "IB", "В документе не заполнены поля: " + ", ".join(missing))
            return
        if document.proposes_investigation():
            gate = self.selected_case.can_begin_investigation()
            if not gate["allowed"]:
                QMessageBox.warning(self, "IB", "Начало расследования запрещено: " + gate["reason"])
                self.selected_case.status = gate["status"]
                self.store.save(self.selected_case)
                return
        if document.decision_code.upper() == "TRANSFER":
            self.selected_case.transfer_recipient = document.recipient_and_route
            self.selected_case.transfer_legal_route = document.legal_basis
            self.selected_case.leadership_approved = bool(self.leadership.currentData())
            if not self.selected_case.leadership_approved:
                self.selected_case.status = ib_case.STATUS_WAITING_LEADERSHIP
                self.store.save(self.selected_case)
                QMessageBox.warning(self, "IB", "Ожидается отдельная фиксация согласования руководства IB.")
                return
        case_dir = self.store.root / self.selected_case.number
        safe_doc = Path(document.document_number).name.replace("/", "_").replace("\\", "_")
        if not safe_doc or safe_doc in {".", ".."}:
            QMessageBox.warning(self, "IB", "Некорректный номер документа.")
            return
        raw_path = case_dir / f"{safe_doc}.txt"
        raw_path.write_text(document.to_chat_txt(), encoding="utf-8")
        pngs = ib_render.render_ib_document(document, case_dir, safe_doc, self.assets)
        self.selected_case.add_document({"id": safe_doc, "kind": "decision",
                                         "path": str(raw_path),
                                         "pages": [str(path) for path in pngs],
                                         "decision_code": document.decision_code})
        if document.decision_code.upper() == "TRANSFER":
            if not self.selected_case.finalize_transfer(str(raw_path)):
                self.store.save(self.selected_case)
                QMessageBox.warning(self, "IB", "Передача не завершена: требуется подтверждённый адресат, маршрут и согласование руководства.")
                return
        else:
            self.selected_case.status = document.decision_status or ib_case.STATUS_OPEN
        self.store.save(self.selected_case)
        QMessageBox.information(self, "IB", f"Документ сохранён: {raw_path}\nСтраниц PNG: {len(pngs)}")
        self._refresh_cases()
