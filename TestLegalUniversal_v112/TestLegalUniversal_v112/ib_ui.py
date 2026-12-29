"""Government-style staged intake and decision workflow for Intelligence Branch."""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QListWidget,
    QMessageBox, QPushButton, QSplitter, QTextEdit, QVBoxLayout, QWidget,
    QInputDialog,
)

import ib_case
import ib_documents
import ib_instructions
import ib_render
from stable_combo import StableComboBox


ROUTES = (
    ("Статус передачи неизвестен — сначала уточнить", ib_case.SOURCE_UNCONFIRMED),
    ("ОГП официально передал материал в IB", ib_case.SOURCE_OGP_TRANSFERRED),
    ("Материал пока у ОГП — ожидать решения о передаче", ib_case.SOURCE_OGP_PENDING),
    ("Прямое сообщение в IB", ib_case.SOURCE_DIRECT),
    ("Ситуация выявлена IB самостоятельно", ib_case.SOURCE_SITUATION),
)


class IBDialog(QDialog):
    """One source-text field, explicit transfer status, and sequential review."""

    def __init__(self, parent=None, root: str | Path | None = None,
                 assets=None):
        super().__init__(parent)
        self.setWindowTitle("Intelligence Branch — рассмотрение материала")
        self.resize(1050, 760)
        self.store = ib_case.IBCaseStore(root or self._default_root())
        self.assets = assets
        self.selected_case: ib_case.IBCase | None = None
        self.transfer_document_path = ""
        self._build()
        self._refresh_cases()
        self._source_changed()

    @staticmethod
    def _default_root() -> Path:
        import storage_paths
        return Path(storage_paths.app_dir()) / "documents"

    def _build(self) -> None:
        root = QVBoxLayout(self)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.addWidget(QLabel("Материалы IB · этапы рассмотрения"))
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
        form.addRow("Как поступил материал:", self.route)
        layout.addLayout(form)
        self.transfer_button = QPushButton("Выбрать документ официальной передачи ОГП")
        self.transfer_button.clicked.connect(self._choose_transfer_document)
        layout.addWidget(self.transfer_button)
        layout.addWidget(QLabel(
            "Полный исходный текст обращения или ситуации (не пересказывайте и "
            "не заполняйте юридические поля заранее):"))
        self.original = QTextEdit()
        self.original.setPlaceholderText(
            "Вставьте весь исходный текст. Неизвестные сведения будут выясняться "
            "в ходе раундов уточнения.")
        self.original.setMinimumHeight(190)
        layout.addWidget(self.original, 2)
        self.status_label = QLabel("Новый материал не сохранён")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        actions = QHBoxLayout()
        self.save_button = QPushButton("Сохранить и начать рассмотрение")
        self.save_button.clicked.connect(self._save_case)
        actions.addWidget(self.save_button)
        self.pending_button = QPushButton("Подготовить запрос о передаче в ОГП")
        self.pending_button.clicked.connect(self._export_ogp_request)
        actions.addWidget(self.pending_button)
        self.next_button = QPushButton("Следующий этап / повторная заявка")
        self.next_button.clicked.connect(self._continue_case)
        actions.addWidget(self.next_button)
        self.import_button = QPushButton("Разобрать ответ ИИ")
        self.import_button.clicked.connect(self._import_document)
        actions.addWidget(self.import_button)
        self.production_button = QPushButton("Начать отдельное производство из выданного документа")
        self.production_button.clicked.connect(self._start_independent_production)
        actions.addWidget(self.production_button)
        layout.addLayout(actions)
        layout.addWidget(QLabel("Вставьте полный ответ ИИ с маркерами раунда:"))
        self.ai_text = QTextEdit()
        self.ai_text.setPlaceholderText(
            "Раунд уточнения сохраняется в деле; после получения ответов "
            "сформируйте следующую заявку. Постановление будет разобрано отдельно.")
        layout.addWidget(self.ai_text, 2)
        splitter.addWidget(right)
        splitter.setSizes([270, 780])
        root.addWidget(splitter)

    def _source_changed(self, *_args) -> None:
        source = self.route.currentData()
        pending = source == ib_case.SOURCE_OGP_PENDING
        unknown = source == ib_case.SOURCE_UNCONFIRMED
        self.pending_button.setVisible(pending)
        self.transfer_button.setVisible(source == ib_case.SOURCE_OGP_TRANSFERRED)
        self.save_button.setEnabled(not pending)
        if unknown:
            self.status_label.setText(
                "Сначала выясните у сотрудника IB: материал уже официально "
                "передан ОГП в IB оформленным документом или IB только просит "
                "о передаче? До ответа дело не открывается и работа по существу не начинается.")
        elif pending:
            self.status_label.setText(
                "ОЖИДАНИЕ ОГП: IB-дело и расследование не начинаются. Подготовьте "
                "ходатайство/запрос о формальной передаче; после решения ОГП "
                "выберите маршрут официальной передачи.")
        else:
            self.status_label.setText("")

    def _choose_transfer_document(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Выбрать оформленный документ передачи ОГП", "",
            "Документы (*.pdf *.txt *.doc *.docx);;Все файлы (*)")
        if not path:
            return
        self.transfer_document_path = str(Path(path).resolve())
        self.status_label.setText(
            "Документ передачи выбран: " + Path(path).name +
            ". Проверьте, что это именно оформленное решение о передаче в IB.")

    def _refresh_cases(self) -> None:
        self.case_list.blockSignals(True)
        self.case_list.clear()
        status_names = {
            ib_case.STATUS_WAITING_OGP: "ожидает решения ОГП",
            ib_case.STATUS_WAITING_AI: "ожидает ордер/решение AI",
            ib_case.STATUS_WAITING_REVIEW: "ожидает уточнений или проверки",
            ib_case.STATUS_OPEN: "рассмотрение",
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
            self.transfer_document_path = str(case.transfer_document or "")
            self.original.setPlainText(case.source_text)
            rounds = len(case.notes)
            self.status_label.setText(
                f"{case.number} · {case.status} · сохранено раундов уточнения: {rounds}")

    def _new_material(self) -> None:
        self.selected_case = None
        self.route.setCurrentIndex(0)
        self.transfer_document_path = ""
        self.original.clear()
        self.ai_text.clear()
        self.status_label.setText("Новый материал не сохранён")

    def _request(self, case: ib_case.IBCase | None = None) -> ib_documents.IBRequest:
        source = self.route.currentData()
        action = {
            ib_case.SOURCE_UNCONFIRMED: "ROUTE_CLARIFICATION",
            ib_case.SOURCE_OGP_TRANSFERRED: "OGP_TRANSFERRED",
            ib_case.SOURCE_OGP_PENDING: "OGP_REFERRAL_REQUEST",
            ib_case.SOURCE_DIRECT: "DIRECT_REPORT",
            ib_case.SOURCE_SITUATION: "IB_SITUATION",
        }[source]
        source_text = self.original.toPlainText().strip()
        if not source_text and case:
            source_text = case.source_text
        if case and action not in {"ROUTE_CLARIFICATION", "OGP_REFERRAL_REQUEST"}:
            try:
                self.store.reserve_criminal_case_number(case)
            except Exception:
                # Keep the request usable, but do not invent a number when the
                # persistent route registry cannot be updated.
                pass
        rounds = "\n\n".join(case.notes) if case and case.notes else ""
        transfer_text = ""
        transfer_source = (self.transfer_document_path
                           or (case.transfer_document if case else ""))
        if transfer_source:
            transfer_path = Path(transfer_source)
            try:
                transfer_text = (transfer_path.read_text(encoding="utf-8")
                                 if transfer_path.is_file()
                                 else "")
            except (OSError, UnicodeError):
                transfer_text = ""
            if transfer_path.is_file() and not transfer_text.strip():
                transfer_text = (
                    f"ОФИЦИАЛЬНЫЙ ДОКУМЕНТ ВЫБРАН: {transfer_path.name}. "
                    "Текст локально не извлечён; обязательно приложи исходный "
                    "файл отдельно и проверь его содержание. Не считай выбор "
                    "файла самостоятельным подтверждением его реквизитов.")
        return ib_documents.IBRequest(
            action=action, source=source, original_text=source_text,
            case_number=case.number if case else "",
            criminal_case_number=case.criminal_case_number if case else "",
            transfer_document=transfer_text,
            original_document=case.original_document if case else "",
            transfer_id=case.transfer_id if case else "",
            clarification_answers=rounds,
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
            QMessageBox.warning(self, "Запрос в ОГП", "Вставьте полный исходный текст.")
            return
        text = request.to_chat_txt()
        instructions = "\n\n".join(
            f"--- Инструкция IB: {path.name} ---\n{path.read_text(encoding='utf-8')}"
            for path in ib_instructions.paths_for_ib(request.action))
        path = self._write_prompt(text + "\n\n" + instructions,
                                  "IB-запрос-о-передаче-в-ОГП.txt")
        if path:
            self.status_label.setText(
                "ОЖИДАНИЕ ОГП: запрос подготовлен; IB-дело не создано, "
                "расследование не начато. Файл: " + str(path))

    def _save_case(self) -> None:
        source = self.route.currentData()
        request = self._request()
        if not request.original_text:
            QMessageBox.warning(self, "IB", "Вставьте полный исходный текст материала.")
            return
        if source == ib_case.SOURCE_OGP_PENDING:
            QMessageBox.warning(self, "IB", "До формальной передачи можно только запросить решение ОГП.")
            return
        transfer_document = (self.transfer_document_path
                             or (self.selected_case.transfer_document
                                 if self.selected_case else ""))
        if source == ib_case.SOURCE_OGP_TRANSFERRED and (
                not transfer_document or not Path(transfer_document).is_file()):
            QMessageBox.warning(
                self, "IB",
                "Для статуса официальной передачи приложите/зарегистрируйте "
                "оформленный документ ОГП. Сам факт получения копии не подтверждает передачу.")
            return
        initial_status = (ib_case.STATUS_WAITING_REVIEW
                          if source == ib_case.SOURCE_UNCONFIRMED
                          else ib_case.STATUS_OPEN)
        if self.selected_case:
            case = self.selected_case
            case.source = source
            case.source_text = request.original_text
            case.transfer_document = transfer_document
            case.status = initial_status
            self.store.save(case)
        else:
            case, _created = self.store.create(
                source=source, source_text=request.original_text,
                status=initial_status,
                transfer_document=transfer_document,
                original_document="pasted-text")
        self.selected_case = case
        self.status_label.setText(
            (f"{case.number}: маршрут не установлен. ИИ задаст вопрос о "
             "официальной передаче; до ответа дело не открывается и действия "
             "по существу не начинаются."
             if source == ib_case.SOURCE_UNCONFIRMED else
             f"{case.number}: материал сохранён. Начинается поэтапная оценка; "
             "сохранение/получение материала само по себе не означает принятия "
             "к производству или возбуждения дела."))
        self._refresh_cases()
        self._export_case_prompt(case)

    def _continue_case(self) -> None:
        if not self.selected_case:
            QMessageBox.warning(self, "IB", "Сначала сохраните или выберите материал.")
            return
        source = self.route.currentData()
        if source == ib_case.SOURCE_UNCONFIRMED:
            QMessageBox.information(
                self, "IB — маршрут материала",
                "Сначала уточните у сотрудника IB, была ли оформлена "
                "официальная передача ОГП. Не выбирайте маршрут по предположению.")
            return
        if source == ib_case.SOURCE_OGP_PENDING:
            QMessageBox.information(
                self, "Ожидание ОГП",
                "До ответа ОГП можно подготовить только отдельный запрос "
                "о передаче; работа по существу IB не начинается.")
            return
        if source == ib_case.SOURCE_OGP_TRANSFERRED:
            transfer = self.transfer_document_path or self.selected_case.transfer_document
            if not transfer or not Path(transfer).is_file():
                QMessageBox.warning(
                    self, "IB",
                    "Подтвердите официальную передачу приложенным документом ОГП.")
                return
            self.selected_case.transfer_document = transfer
        updated_text = self.original.toPlainText().strip()
        if updated_text:
            self.selected_case.source_text = updated_text
        self.selected_case.source = source
        self.selected_case.status = ib_case.STATUS_OPEN
        self.store.save(self.selected_case)
        self._export_case_prompt(self.selected_case)

    def _export_case_prompt(self, case: ib_case.IBCase) -> None:
        request = self._request(case)
        instructions = "\n\n".join(
            f"--- Инструкция IB: {path.name} ---\n{path.read_text(encoding='utf-8')}"
            for path in ib_instructions.paths_for_ib(request.action))
        text = request.to_chat_txt() + "\n\n" + instructions
        round_number = len(case.notes) + 1
        self._write_prompt(text, f"{case.number}-этап-{round_number}.txt")

    def _resolve_clarifications_for_branch(self, case) -> bool:
        """Require an explicit operator answer for every stored IB question."""
        import ib_documents
        import production_workflow
        for round_index, note in enumerate(case.notes or []):
            raw_questions = ib_documents.extract_clarification(str(note))
            if not raw_questions:
                continue
            questions = production_workflow.parse_clarification_questions(
                "\n".join(raw_questions))
            if len(questions) != len(raw_questions):
                QMessageBox.warning(
                    self, "Неразобранное уточнение IB",
                    "Нельзя начать ветвь: вопросы в сохранённом раунде не удалось "
                    "однозначно разобрать. Проверьте и разрешите раунд в исходном деле.")
                return False
            for question in questions:
                already_answered = any(
                    row.get("round_index") == round_index
                    and str(row.get("question_id") or "") == question["id"]
                    and str(row.get("answer") or "").strip()
                    for row in (case.clarification_answers or []))
                if already_answered:
                    continue
                answer, accepted = QInputDialog.getMultiLineText(
                    self, "Ответ на уточнение IB", question["text"])
                if not accepted or not str(answer or "").strip():
                    return False
                if not case.answer_clarification_for_production(
                        round_index, question["id"], answer):
                    QMessageBox.warning(self, "IB", "Не удалось сохранить ответ на уточнение.")
                    return False
                self.store.save(case)
        return True

    def _start_independent_production(self) -> None:
        """Start a distinct branch only from a persisted, issued IB decision."""
        case = self.selected_case
        if case is None:
            QMessageBox.warning(self, "IB", "Сначала выберите сохранённое дело.")
            return
        if not self._resolve_clarifications_for_branch(case):
            return
        import production_cases
        episodes = []
        for row in (case.documents or []):
            episode = production_cases.completed_ib_source_episode(
                case, str(row.get("id") or ""))
            if episode:
                episodes.append(episode)
        if not episodes:
            QMessageBox.warning(
                self, "IB",
                "Нет сохранённого выданного документа решения. Черновик, "
                "ответ ИИ или несуществующий файл не могут быть основанием ветви.")
            return
        labels = [f"{row['source_episode_id']} · {row['step_title']}"
                  for row in episodes]
        label, accepted = QInputDialog.getItem(
            self, "Исходный документ IB", "Выберите выданный документ:", labels, 0, False)
        if not accepted:
            return
        episode = episodes[labels.index(label)]
        from production_start_ui import ProductionStartDialog
        start = ProductionStartDialog(episode, self)
        if start.exec() != QDialog.DialogCode.Accepted:
            return
        payload = start.payload()
        if not payload.get("initials"):
            QMessageBox.warning(self, "IB", "Введите инициалы для серии DJA.")
            return
        try:
            from production_cases import ProductionCaseStore
            store = ProductionCaseStore.for_application(payload["production_type"])
            production, result = store.create_for_source(
                source_store=self.store, source_case=case,
                source_episode_id=episode["source_episode_id"],
                initials=payload["initials"], legal_basis=payload["legal_basis"],
                user_confirmed=payload["user_confirmed"],
                competence_confirmed=payload["competence_confirmed"],
                procedure_confirmed=payload["procedure_confirmed"],
                route="ib", mode="ib", subject=payload["subject"],
                event_summary=payload["event_summary"],
                administrative_articles=(
                    [{"source": payload["legal_basis"]["source"],
                      "citation": payload["legal_basis"]["citation"]}]
                    if payload["production_type"] == "administrative" else []),
                facts=[{"source_document_number": episode["source_episode_id"],
                        "source_context": episode["answer_context"],
                        "legal_basis": payload["legal_basis"]}],
            )
            if not result.get("allowed") or production is None:
                raise ValueError(str(result.get("reason") or "Связь с IB не сохранена"))
            self.selected_case = self.store.load(case.number) or case
            self._refresh_cases()
            self.status_label.setText(
                f"Создано связанное независимое производство {production.production_number}; "
                "цепочка документов IB не изменена.")
            from production_ui import ProductionWorkflowDialog
            ProductionWorkflowDialog(store, production, self).exec()
        except Exception as exc:
            QMessageBox.warning(self, "Не удалось создать производство", str(exc))

    def _import_document(self) -> None:
        if not self.selected_case:
            QMessageBox.warning(self, "IB", "Сначала сохраните или выберите дело.")
            return
        request = self._request(self.selected_case)
        response = self.ai_text.toPlainText()
        clarification = ib_documents.extract_clarification(response)
        if clarification:
            if not self.selected_case.notes or self.selected_case.notes[-1] != response:
                self.selected_case.notes.append(response)
            self.selected_case.status = ib_case.STATUS_WAITING_REVIEW
            self.store.save(self.selected_case)
            self.status_label.setText(
                f"Раунд уточнения {len(self.selected_case.notes)} сохранён. "
                "Материал не закрыт; внесите полученные ответы в исходный текст "
                "или следующий раунд контекста и нажмите «Следующий этап / повторная заявка».")
            self._refresh_cases()
            QMessageBox.information(
                self, "Раунд уточнения сохранён",
                "Вопросы записаны в дело. Итоговое решение не сформировано и "
                "расследование не начинается автоматически.")
            return
        document = ib_documents.IBDocument.from_response(response, request)
        if not document:
            if self.selected_case.source == ib_case.SOURCE_UNCONFIRMED and response.strip():
                if not self.selected_case.notes or self.selected_case.notes[-1] != response:
                    self.selected_case.notes.append(response)
                self.selected_case.status = ib_case.STATUS_WAITING_REVIEW
                self.store.save(self.selected_case)
                self.status_label.setText(
                    "Первый вопрос ИИ о маршруте сохранён. Ответьте на него в "
                    "диалоге, затем выберите только подтверждённый маршрут "
                    "и приложите документ передачи, если она уже оформлена.")
                self._refresh_cases()
                return
            QMessageBox.warning(self, "IB", "Не найден блок постановления IB или раунд уточнения.")
            return
        if not document.decision_valid():
            QMessageBox.warning(
                self, "IB", "Решение не прошло проверку: проверьте код решения, "
                "конкретное основание отказа или подтверждённый маршрут передачи.")
            return
        if not document.type_matches_source(self.selected_case.source):
            expected = document.expected_type_for(self.selected_case.source)
            QMessageBox.warning(
                self, "IB", f"Тип документа не соответствует маршруту. Нужен: {expected or 'не определён'}.")
            return
        missing = document.missing_fields()
        if missing:
            QMessageBox.warning(self, "IB", "В документе не заполнены поля: " + ", ".join(missing))
            return
        if document.proposes_investigation():
            gate = self.selected_case.can_begin_investigation()
            if not gate["allowed"]:
                QMessageBox.warning(self, "IB", "До начала расследования требуется официальная передача из ОГП.")
                self.selected_case.status = gate["status"]
                self.store.save(self.selected_case)
                return
            if not document.investigation_prerequisites_clear():
                if not self.selected_case.notes or self.selected_case.notes[-1] != response:
                    self.selected_case.notes.append(response)
                self.selected_case.status = ib_case.STATUS_WAITING_REVIEW
                self.store.save(self.selected_case)
                QMessageBox.warning(
                    self, "Расследование пока не начинается",
                    "В постановлении не подтверждены компетенция, статус иммунитета "
                    "или необходимый ордер. Ответ сохранён в раундах дела. "
                    "Сформируйте уточнение по недостающему факту; оператору не нужно "
                    "самостоятельно заполнять юридические поля.")
                self.status_label.setText(
                    "Ожидает уточнения: расследование не начато, ответ сохранён.")
                self._refresh_cases()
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
        self.selected_case.status = document.decision_status or ib_case.STATUS_OPEN
        self.store.save(self.selected_case)
        self.status_label.setText(
            f"Документ сохранён: {raw_path} · страниц PNG: {len(pngs)}")
        self._refresh_cases()
        QMessageBox.information(self, "IB", f"Документ сохранён: {raw_path}\nСтраниц PNG: {len(pngs)}")
