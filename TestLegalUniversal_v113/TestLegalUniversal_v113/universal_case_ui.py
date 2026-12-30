"""Qt screens for fresh universal cases; old split branch records are not loaded."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QComboBox, QDialog, QFormLayout, QHBoxLayout, QInputDialog, QLabel,
    QLineEdit, QListWidget, QMessageBox, QPushButton, QPlainTextEdit,
    QVBoxLayout,
)

import universal_case as uc


class UniversalCaseManagerDialog(QDialog):
    def __init__(self, store: uc.UniversalCaseStore, number_registry_root,
                 parent=None, source_context: dict | None = None):
        super().__init__(parent)
        self.store = store
        self.number_registry_root = Path(number_registry_root)
        self.source_context = dict(source_context or {})
        self.setWindowTitle("Единые дела")
        self.resize(680, 500)
        root = QVBoxLayout(self)
        root.addWidget(QLabel(
            "Одно дело объединяет ситуацию и всех её участников. "
            "Уголовные и административные позиции каждого лица ведутся раздельно."))
        self.cases = QListWidget()
        root.addWidget(self.cases, 1)
        actions = QHBoxLayout()
        new_case = QPushButton("Новое единое дело")
        new_case.clicked.connect(self._new_case)
        actions.addWidget(new_case)
        open_case = QPushButton("Открыть")
        open_case.clicked.connect(self._open_case)
        actions.addWidget(open_case)
        close = QPushButton("Закрыть")
        close.clicked.connect(self.reject)
        actions.addWidget(close)
        root.addLayout(actions)
        self.cases.itemDoubleClicked.connect(lambda _item: self._open_case())
        self._refresh()

    def _refresh(self):
        self.cases.clear()
        for case in self.store.list_cases():
            label = f"{case.title or 'Дело без названия'} · {case.status} · лиц: {len(case.persons)}"
            self.cases.addItem(label)
            self.cases.item(self.cases.count() - 1).setData(Qt.ItemDataRole.UserRole,
                                                             case.case_id)

    def _new_case(self):
        origin_id = str(self.source_context.get("origin_case_id") or "")
        origin_document = str(self.source_context.get("origin_document_id") or "")
        origin_mode = str(self.source_context.get("origin_mode") or "")
        existing = self.store.find_by_origin(origin_case_id=origin_id,
                                             origin_mode=origin_mode)
        if existing is not None:
            self._edit(existing)
            self._refresh()
            return
        title, ok = QInputDialog.getText(
            self, "Новое единое дело", "Ситуация / обращение",
            text=str(self.source_context.get("title") or ""))
        if not ok or not title.strip():
            return
        source_kind = str(self.source_context.get("source_kind") or "")
        if not source_kind:
            selected_kind, accepted_kind = QInputDialog.getItem(
                self, "Основание", "Источник единого дела",
                ["Обращение", "Надзорная ситуация"], 0, False)
            if not accepted_kind:
                return
            source_kind = "appeal" if selected_kind == "Обращение" else "situation"
        source, accepted = QInputDialog.getMultiLineText(
            self, "Исходный материал", "Текст ситуации или обращения:",
            text=str(self.source_context.get("source_text") or ""))
        if not accepted or not source.strip():
            QMessageBox.warning(self, "Единое дело", "Нужен исходный материал ситуации/обращения.")
            return
        try:
            case = self.store.create(
                title=title.strip(),
                source_kind=source_kind,
                source_text=source,
                origin_case_id=origin_id,
                origin_document_id=origin_document,
                origin_mode=str(self.source_context.get("origin_mode") or ""))
            self._edit(case)
            self._refresh()
        except Exception as exc:
            QMessageBox.warning(self, "Единое дело не создано", str(exc))

    def _open_case(self):
        item = self.cases.currentItem()
        if item is None:
            return
        case = self.store.load(str(item.data(Qt.ItemDataRole.UserRole) or ""))
        if case is not None:
            self._edit(case)
            self._refresh()

    def _edit(self, case):
        editor = UniversalCaseEditorDialog(
            self.store, case, self.number_registry_root, self)
        editor.exec()


class UniversalCaseEditorDialog(QDialog):
    def __init__(self, store: uc.UniversalCaseStore, case: uc.UniversalCase,
                 number_registry_root, parent=None):
        super().__init__(parent)
        self.store = store
        self.case = case
        self.number_registry_root = Path(number_registry_root)
        self.setWindowTitle(f"Единое дело · {case.title}")
        self.resize(980, 850)
        root = QVBoxLayout(self)
        header = QLabel(
            "Финальное «Дело» — один DJA-документ по всем участникам. "
            "Каждая статья/эпизод закрывается отдельно; возможная квалификация "
            "не становится установленной автоматически.")
        header.setWordWrap(True)
        root.addWidget(header)

        fact_form = QFormLayout()
        self.fact_key = QLineEdit()
        self.fact_key.setPlaceholderText("Ключ факта, например event_date")
        self.fact_value = QLineEdit()
        self.fact_value.setPlaceholderText("Новое актуальное значение факта")
        self.fact_status = QComboBox()
        for label, value in (("Заявлено", "reported"), ("Подтверждено", "confirmed"),
                             ("Неизвестно", "unknown"), ("Оспаривается", "disputed"),
                             ("Опровергнуто", "refuted")):
            self.fact_status.addItem(label, value)
        self.fact_source = QLineEdit()
        self.fact_source.setPlaceholderText("Документ/источник, подтверждающий значение")
        self.fact_note = QLineEdit()
        self.fact_note.setPlaceholderText("Почему значение уточнено (необязательно)")
        fact_form.addRow("Факт", self.fact_key)
        fact_form.addRow("Текущее значение", self.fact_value)
        fact_form.addRow("Статус", self.fact_status)
        fact_form.addRow("Источник", self.fact_source)
        fact_form.addRow("История уточнения", self.fact_note)
        root.addLayout(fact_form)
        fact_actions = QHBoxLayout()
        add_fact = QPushButton("Сохранить уточнение факта")
        add_fact.clicked.connect(self._add_fact_revision)
        fact_actions.addWidget(add_fact)
        self.current_facts_label = QLabel("")
        self.current_facts_label.setWordWrap(True)
        fact_actions.addWidget(self.current_facts_label, 1)
        root.addLayout(fact_actions)

        people_row = QHBoxLayout()
        self.people = QListWidget()
        self.people.currentRowChanged.connect(self._person_selected)
        people_row.addWidget(self.people, 1)
        person_form_host = QVBoxLayout()
        self.person_name = QLineEdit()
        self.person_name.setPlaceholderText("ФИО участника")
        self.person_card = QLineEdit()
        self.person_card.setPlaceholderText("ID-карта / удостоверение")
        self.person_role = QLineEdit()
        self.person_role.setPlaceholderText("Роль в ситуации")
        person_form_host.addWidget(self.person_name)
        person_form_host.addWidget(self.person_card)
        person_form_host.addWidget(self.person_role)
        add_person = QPushButton("Добавить участника")
        add_person.clicked.connect(self._add_person)
        person_form_host.addWidget(add_person)
        people_row.addLayout(person_form_host, 2)
        root.addLayout(people_row)

        track_row = QHBoxLayout()
        self.track_type = QComboBox()
        self.track_type.addItem("Уголовное", uc.TRACK_CRIMINAL)
        self.track_type.addItem("Административное", uc.TRACK_ADMINISTRATIVE)
        track_row.addWidget(self.track_type)
        add_track = QPushButton("Добавить производство этому лицу")
        add_track.clicked.connect(self._add_track)
        track_row.addWidget(add_track)
        self.tracks = QComboBox()
        self.tracks.currentIndexChanged.connect(self._track_selected)
        track_row.addWidget(self.tracks, 1)
        root.addLayout(track_row)

        self.positions = QListWidget()
        self.positions.currentRowChanged.connect(self._position_selected)
        root.addWidget(self.positions, 1)

        position_form = QFormLayout()
        self.article = QLineEdit()
        self.article.setPlaceholderText("Статья/правовая норма")
        self.episode = QLineEdit()
        self.episode.setPlaceholderText("Отдельный эпизод")
        self.qualification = QComboBox()
        self.qualification.addItem("Возможная квалификация", uc.QUALIFICATION_POSSIBLE)
        self.qualification.addItem("Подтверждённая квалификация", uc.QUALIFICATION_CONFIRMED)
        self.qualification.addItem("Не применима", uc.QUALIFICATION_NOT_APPLICABLE)
        self.facts = QPlainTextEdit()
        self.facts.setPlaceholderText("Факты этой позиции, по одному на строку")
        self.evidence = QPlainTextEdit()
        self.evidence.setPlaceholderText("Доказательства этой позиции, по одному на строку")
        self.facts.setMaximumHeight(80)
        self.evidence.setMaximumHeight(80)
        position_form.addRow("Статья", self.article)
        position_form.addRow("Эпизод", self.episode)
        position_form.addRow("Квалификация", self.qualification)
        position_form.addRow("Факты", self.facts)
        position_form.addRow("Доказательства", self.evidence)
        root.addLayout(position_form)
        position_actions = QHBoxLayout()
        add_position = QPushButton("Добавить позицию")
        add_position.clicked.connect(self._add_position)
        position_actions.addWidget(add_position)
        self.outcome = QLineEdit()
        self.outcome.setPlaceholderText("Отдельный исход выбранной позиции")
        position_actions.addWidget(self.outcome, 1)
        resolve = QPushButton("Разрешить выбранную позицию")
        resolve.clicked.connect(self._resolve_position)
        position_actions.addWidget(resolve)
        root.addLayout(position_actions)
        empty_track = QPushButton("Закрыть производство без статей/эпизодов с основанием")
        empty_track.clicked.connect(self._resolve_empty_track)
        root.addWidget(empty_track)

        intermediate_form = QFormLayout()
        self.intermediate_people = QListWidget()
        self.intermediate_people.setSelectionMode(QListWidget.SelectionMode.MultiSelection)
        self.intermediate_people.setMaximumHeight(80)
        intermediate_form.addRow("Лица для промежуточного документа", self.intermediate_people)
        self.intermediate_type = QLineEdit()
        self.intermediate_type.setPlaceholderText("Например: постановление по одному лицу")
        self.intermediate_title = QLineEdit()
        self.intermediate_title.setPlaceholderText("Заголовок промежуточного документа")
        self.intermediate_body = QPlainTextEdit()
        self.intermediate_body.setPlaceholderText("Текст документа")
        self.intermediate_body.setMaximumHeight(80)
        intermediate_form.addRow("Вид документа", self.intermediate_type)
        intermediate_form.addRow("Заголовок", self.intermediate_title)
        intermediate_form.addRow("Текст", self.intermediate_body)
        root.addLayout(intermediate_form)
        add_intermediate = QPushButton("Сохранить промежуточный документ для выбранных лиц")
        add_intermediate.clicked.connect(self._add_intermediate_document)
        root.addWidget(add_intermediate)

        self.initials = QLineEdit()
        self.initials.setPlaceholderText("Инициалы ответственного (например MN)")
        self.request = QPlainTextEdit()
        self.request.setReadOnly(True)
        self.request.setMaximumHeight(110)
        self.response = QPlainTextEdit()
        self.response.setPlaceholderText(
            "Вставьте ответ ИИ с блоком ===ДЕЛО=== … ===КОНЕЦ ДЕЛА===")
        self.response.setMaximumHeight(120)
        final_form = QFormLayout()
        final_form.addRow("Инициалы DJA", self.initials)
        final_form.addRow("Заявка итогового DJA", self.request)
        final_form.addRow("Ответ ИИ", self.response)
        root.addLayout(final_form)
        final_actions = QHBoxLayout()
        generate = QPushButton("Сформировать заявку ИИ для итогового «Дела»")
        generate.clicked.connect(self._make_request)
        final_actions.addWidget(generate)
        issue = QPushButton("Сохранить итоговое «Дело» (DJA)")
        issue.clicked.connect(self._issue_dja)
        final_actions.addWidget(issue)
        root.addLayout(final_actions)

        self.as_row = QHBoxLayout()
        self.as_decision = QComboBox()
        self.as_decision.addItem("Выберите решение по AS…", "")
        self.as_decision.addItem("AS требуется", "required")
        self.as_decision.addItem("AS не требуется", "not_required")
        self.as_save = QPushButton("Сохранить решение после DJA")
        self.as_save.clicked.connect(self._save_as_decision)
        self.as_row.addWidget(QLabel("После итогового DJA:"))
        self.as_row.addWidget(self.as_decision, 1)
        self.as_row.addWidget(self.as_save)
        root.addLayout(self.as_row)
        self.as_decision.setVisible(bool(case.final_dja.get("number")))
        self.as_save.setVisible(bool(case.final_dja.get("number")))

        bottom = QHBoxLayout()
        save = QPushButton("Сохранить дело")
        save.clicked.connect(self._save)
        bottom.addWidget(save)
        close_case = QPushButton("Закрыть общее дело")
        close_case.clicked.connect(self._close_case)
        bottom.addWidget(close_case)
        done = QPushButton("Готово")
        done.clicked.connect(self.accept)
        bottom.addWidget(done)
        root.addLayout(bottom)
        self._refresh_people()
        self._refresh_current_facts()

    def _refresh_current_facts(self):
        rows = self.case.current_facts()
        self.current_facts_label.setText(
            "Актуальные факты: " + ("; ".join(
                f"{row.get('key')}: {row.get('value')} [{row.get('status')}]"
                for row in rows) if rows else "пока не внесены"))

    def _save(self):
        self.case.title = self.case.title.strip() or "Единое дело"
        try:
            self.store.save(self.case)
            QMessageBox.information(self, "Единое дело", "Изменения сохранены.")
        except Exception as exc:
            QMessageBox.warning(self, "Не сохранено", str(exc))

    def _add_fact_revision(self):
        try:
            row = self.case.add_fact_revision(
                fact_key=self.fact_key.text(), value=self.fact_value.text(),
                status=self.fact_status.currentData(), source=self.fact_source.text(),
                note=self.fact_note.text())
            self.store.save(self.case)
            self.fact_key.clear()
            self.fact_value.clear()
            self.fact_source.clear()
            self.fact_note.clear()
            self._refresh_lifecycle_labels()
            self._refresh_current_facts()
        except Exception as exc:
            QMessageBox.warning(self, "Факт не сохранён", str(exc))

    def _selected_person(self):
        item = self.people.currentItem()
        return self.case.person(str(item.data(Qt.ItemDataRole.UserRole) or "")) if item else None

    def _selected_track(self):
        person = self._selected_person()
        track_id = str(self.tracks.currentData() or "")
        if not person or not track_id:
            return None
        return next((row for row in person.get("tracks", []) if row.get("id") == track_id), None)

    def _refresh_people(self, select_id=""):
        self.people.blockSignals(True)
        self.people.clear()
        for person in self.case.persons:
            label = f"{person.get('name', '')} · позиций: " + str(sum(
                len(track.get("positions", [])) for track in person.get("tracks", [])))
            self.people.addItem(label)
            self.people.item(self.people.count() - 1).setData(Qt.ItemDataRole.UserRole,
                                                               person.get("id"))
        self.people.blockSignals(False)
        self.intermediate_people.clear()
        for person in self.case.persons:
            self.intermediate_people.addItem(str(person.get("name") or ""))
            self.intermediate_people.item(self.intermediate_people.count() - 1).setData(
                Qt.ItemDataRole.UserRole, person.get("id"))
        index = next((i for i in range(self.people.count())
                      if self.people.item(i).data(Qt.ItemDataRole.UserRole) == select_id),
                     0 if self.people.count() else -1)
        if index >= 0:
            self.people.setCurrentRow(index)
        self._refresh_lifecycle_labels()

    def _person_selected(self, _index):
        person = self._selected_person()
        self.tracks.blockSignals(True)
        self.tracks.clear()
        if person:
            for track in person.get("tracks", []):
                label = ("Уголовное" if track.get("type") == uc.TRACK_CRIMINAL
                         else "Административное")
                label += f" · {track.get('status')} · позиций {len(track.get('positions', []))}"
                self.tracks.addItem(label, track.get("id"))
        self.tracks.blockSignals(False)
        self._refresh_positions()

    def _track_selected(self, _index):
        self._refresh_positions()

    def _refresh_positions(self, select_id=""):
        self.positions.clear()
        track = self._selected_track()
        if not track:
            return
        for position in track.get("positions", []):
            label = (f"{position.get('article')} · {position.get('episode')} · "
                     f"{position.get('qualification')} · {position.get('status')}")
            self.positions.addItem(label)
            self.positions.item(self.positions.count() - 1).setData(
                Qt.ItemDataRole.UserRole, position.get("id"))
        index = next((i for i in range(self.positions.count())
                      if self.positions.item(i).data(Qt.ItemDataRole.UserRole) == select_id), -1)
        if index >= 0:
            self.positions.setCurrentRow(index)

    def _position_selected(self, _index):
        track = self._selected_track()
        item = self.positions.currentItem()
        if not track or item is None:
            self.article.clear()
            self.episode.clear()
            self.facts.clear()
            self.evidence.clear()
            self.outcome.clear()
            return
        pid = str(item.data(Qt.ItemDataRole.UserRole) or "")
        position = next((row for row in track.get("positions", []) if row.get("id") == pid), None)
        if not position:
            return
        self.article.setText(position.get("article", ""))
        self.episode.setText(position.get("episode", ""))
        qindex = self.qualification.findData(position.get("qualification"))
        self.qualification.setCurrentIndex(max(0, qindex))
        self.facts.setPlainText("\n".join(position.get("facts") or []))
        self.evidence.setPlainText("\n".join(position.get("evidence") or []))
        self.outcome.setText(position.get("outcome", ""))

    def _add_person(self):
        try:
            person = self.case.add_person(name=self.person_name.text(),
                                          person_id_value=self.person_card.text(),
                                          role=self.person_role.text())
            self.person_name.clear()
            self.person_card.clear()
            self.person_role.clear()
            self.store.save(self.case)
            self._refresh_people(person["id"])
        except Exception as exc:
            QMessageBox.warning(self, "Участник не добавлен", str(exc))

    def _add_track(self):
        person = self._selected_person()
        if not person:
            QMessageBox.information(self, "Производство", "Сначала добавьте и выберите участника.")
            return
        try:
            track = self.case.add_track(person["id"], self.track_type.currentData())
            self.store.save(self.case)
            self._refresh_people(person["id"])
            index = self.tracks.findData(track["id"])
            if index >= 0:
                self.tracks.setCurrentIndex(index)
        except Exception as exc:
            QMessageBox.warning(self, "Производство не добавлено", str(exc))

    def _add_position(self):
        person, track = self._selected_person(), self._selected_track()
        if not person or not track:
            QMessageBox.information(self, "Позиция", "Сначала выберите лицо и производство.")
            return
        try:
            row = self.case.add_position(
                person["id"], track["id"], article=self.article.text(),
                episode=self.episode.text(), qualification=self.qualification.currentData(),
                facts=self._lines(self.facts.toPlainText()),
                evidence=self._lines(self.evidence.toPlainText()))
            self.store.save(self.case)
            self._refresh_people(person["id"])
            self._refresh_positions(row["id"])
        except Exception as exc:
            QMessageBox.warning(self, "Позиция не добавлена", str(exc))

    @staticmethod
    def _lines(text):
        return [line.strip() for line in str(text or "").splitlines() if line.strip()]

    def _resolve_position(self):
        person, track = self._selected_person(), self._selected_track()
        item = self.positions.currentItem()
        if not person or not track or item is None:
            return
        try:
            self.case.resolve_position(
                person["id"], track["id"],
                str(item.data(Qt.ItemDataRole.UserRole) or ""),
                outcome=self.outcome.text(), facts=self._lines(self.facts.toPlainText()),
                evidence=self._lines(self.evidence.toPlainText()))
            self.store.save(self.case)
            self._refresh_people(person["id"])
            self._refresh_positions(item.data(Qt.ItemDataRole.UserRole))
            self._refresh_lifecycle_labels()
        except Exception as exc:
            QMessageBox.warning(self, "Позиция не разрешена", str(exc))

    def _resolve_empty_track(self):
        person, track = self._selected_person(), self._selected_track()
        if not person or not track:
            return
        reason, ok = QInputDialog.getMultiLineText(
            self, "Закрыть пустое производство",
            "Основание, почему по этому лицу в данной ветви нет статей/эпизодов:")
        if not ok or not reason.strip():
            return
        try:
            self.case.resolve_empty_track(person["id"], track["id"], outcome=reason)
            self.store.save(self.case)
            self._refresh_people(person["id"])
            self._refresh_lifecycle_labels()
        except Exception as exc:
            QMessageBox.warning(self, "Производство не закрыто", str(exc))

    def _add_intermediate_document(self):
        person_ids = [str(item.data(Qt.ItemDataRole.UserRole) or "")
                      for item in self.intermediate_people.selectedItems()]
        try:
            self.case.add_intermediate_document(
                person_ids=person_ids, document_type=self.intermediate_type.text(),
                title=self.intermediate_title.text(),
                body=self.intermediate_body.toPlainText())
            self.store.save(self.case)
            self.intermediate_body.clear()
            QMessageBox.information(
                self, "Промежуточный документ",
                "Документ сохранён только для выбранных лиц.")
        except Exception as exc:
            QMessageBox.warning(self, "Документ не сохранён", str(exc))

    def _make_request(self):
        try:
            request = self.case.final_dja_request()
            self.request.setPlainText(request)
            from PyQt6.QtWidgets import QApplication
            QApplication.clipboard().setText(request)
            QMessageBox.information(
                self, "Заявка DJA готова",
                "Заявка скопирована. Отправьте её ИИ, затем вставьте сюда ответ "
                "с маркерами ===ДЕЛО=== и ===КОНЕЦ ДЕЛА===.")
        except Exception as exc:
            QMessageBox.warning(self, "Итоговое дело пока недоступно", str(exc))

    def _issue_dja(self):
        answer = self.response.toPlainText()
        start_marker, end_marker = "===ДЕЛО===", "===КОНЕЦ ДЕЛА==="
        start, end = answer.find(start_marker), answer.find(end_marker)
        if start < 0 or end < start:
            QMessageBox.warning(self, "Ответ ИИ не разобран",
                                "Не найден полный блок ===ДЕЛО=== … ===КОНЕЦ ДЕЛА===.")
            return
        body = answer[start + len(start_marker):end].strip()
        initials = self.initials.text().strip()
        if not body or not initials:
            QMessageBox.warning(self, "Номер или текст не указан",
                                "Нужны инициалы ответственного и текст итогового документа.")
            return
        formed_at = datetime.now()
        try:
            registry = uc.DJASequenceRegistry(self.number_registry_root)
            number = registry.reserve(initials=initials, case_id=self.case.case_id,
                                      formed_at=formed_at)
            document = self.case.accept_final_dja(number=number, body=body,
                                                  formed_at=formed_at)
            folder = self.store.path(self.case.case_id).parent / "documents"
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / f"{number}.txt"
            path.write_text(f"{document['kind']} № {number}\n\n{body}\n", encoding="utf-8")
            self.store.save(self.case)
            self.as_decision.setVisible(True)
            self.as_save.setVisible(True)
            QMessageBox.information(self, "DJA сформирован",
                                    f"Итоговое дело сохранено:\n{number}\n{path}")
        except Exception as exc:
            QMessageBox.warning(self, "Итоговое DJA не сохранено", str(exc))

    def _save_as_decision(self):
        decision = str(self.as_decision.currentData() or "")
        if not decision:
            return
        try:
            self.case.record_as_decision(
                decision, source_document_number=self.case.final_dja.get("number", ""))
            self.store.save(self.case)
            QMessageBox.information(self, "AS", "Решение после итогового DJA сохранено.")
        except Exception as exc:
            QMessageBox.warning(self, "Решение AS не сохранено", str(exc))

    def _close_case(self):
        reason, ok = QInputDialog.getText(
            self, "Закрыть общее дело", "Основание завершения всех производств:")
        if not ok or not reason.strip():
            return
        try:
            self.case.close(reason=reason)
            self.store.save(self.case)
            self._refresh_lifecycle_labels()
        except Exception as exc:
            QMessageBox.warning(self, "Общее дело не закрыто", str(exc))

    def _refresh_lifecycle_labels(self):
        if self.case.final_dja.get("number"):
            self.setWindowTitle(f"Единое дело · {self.case.final_dja['number']} · {self.case.status}")
        else:
            self.setWindowTitle(f"Единое дело · {self.case.title} · {self.case.status}")
