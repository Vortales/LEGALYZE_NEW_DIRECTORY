"""postanovlenie_ui.py — форма-конструктор постановления (v28).

Что изменилось после замечаний к v27:

* **Фон формы** — как в остальных окнах клиента (`BASE_QSS`): раньше на
  светлом/прозрачном фоне подписи сливались и их не было видно.
* **Компактные поля**: высокие строки «съедали» окно, теперь форма
  помещается на экран ноутбука.
* **«Нарушение и взыскание» — необязательно**: если пользователь заполняет
  только «Обстоятельства», текст постановления и правовую часть формирует
  ИИ (он же и исправляет формулировки).
* **Папка сохранения PNG** выбирается прямо в форме и запоминается в
  `config.json` (`postanovlenie_dir`).
* Подпись рисуется рукописным шрифтом (Caveat в `data/fonts`) — см. `doc_render`.
"""

from __future__ import annotations

import json
from pathlib import Path

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QListWidget, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea,
    QTabWidget, QVBoxLayout, QWidget,
)

import ai_request
import diagnostics as diag
import doc_render as render
import pending_send
import instructions   # v90: файлы инструкций раздела «Документы»
import postanovlenie_data as pdata
from stable_combo import StableComboBox


def _dark_style() -> str:
    """Стиль формы в палитре остального клиента (никаких «прозрачных» надписей)."""
    return """
    QDialog, QWidget { background: #0e1020; color: #e6e8f5; }
    QWidget#Sheet { background: #0e1020; }
    QLabel { color: #e6e8f5; font-size: 12px; background: transparent; }
    QLabel#Title { color: #9aa1ff; font-size: 17px; font-weight: 700; }
    QLabel#Caption { color: #8f96bf; font-size: 11px; }
    QLabel#Section {
        color: #9aa1ff; font-size: 11px; font-weight: 700;
        padding-top: 6px; letter-spacing: 0.4px;
    }
    QLabel#Field { color: #c9cde8; font-size: 12px; }
    QLineEdit, QPlainTextEdit, QComboBox {
        background: #171b38; color: #e6e8f5; border: 1px solid #262a4a;
        border-radius: 7px; padding: 5px 8px; font-size: 12px;
        selection-background-color: #5b61e8;
    }
    QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus {
        border-color: #7c83ff; background: #1b1f40;
    }
    QComboBox QAbstractItemView {
        background: #171b38; color: #e6e8f5; border: 1px solid #262a4a;
        selection-background-color: #5b61e8;
    }
    QPushButton {
        background: #171b38; color: #e6e8f5; border: 1px solid #262a4a;
        border-radius: 8px; padding: 7px 13px; font-size: 12px; font-weight: 600;
    }
    QPushButton:hover { border-color: #7c83ff; background: #1b1f40; }
    QPushButton:disabled { color: #5d6486; border-color: #22263f; }
    QPushButton#Primary {
        background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
            stop:0 #7c83ff, stop:1 #5b61e8);
        border: none; color: #ffffff;
    }
    QPushButton#Primary:hover { background: #5b61e8; }
    QTabWidget::pane { border: 1px solid #262a4a; border-radius: 8px; top: -1px; }
    QTabBar::tab {
        background: #12162b; color: #8f96bf; padding: 7px 16px;
        border: 1px solid #262a4a; border-bottom: none;
        border-top-left-radius: 7px; border-top-right-radius: 7px;
    }
    QTabBar::tab:selected { background: #1b1f40; color: #e6e8f5; }
    QScrollArea { border: none; background: transparent; }
    QListWidget {
        background: #171b38; color: #e6e8f5; border: 1px solid #262a4a;
        border-radius: 7px; font-size: 12px;
    }
    QListWidget::item:selected { background: #5b61e8; }
    QCheckBox {
        color: #e6e8f5; font-size: 12px; background: transparent; spacing: 7px;
    }
    QCheckBox::indicator {
        width: 15px; height: 15px; border: 1px solid #262a4a;
        border-radius: 4px; background: #171b38;
    }
    QCheckBox::indicator:checked { background: #5b61e8; border-color: #7c83ff; }
    """


class PostanovlenieDialog(QDialog):
    """Форма постановления. Возвращает `document` и `chat_txt` после «Сформировать»."""

    #: Документ сформирован: (Postanovlenie, путь к .txt для чата, [png...]).
    formed = pyqtSignal(object, str, object)
    #: v56: заявка готова — сначала чистый чат, потом отправка (запись
    #: отложенной отправки, как у формы Прокурора).
    restart_requested = pyqtSignal(object, str)

    def __init__(self, cfg, base_dir=None, history=None, assets=None,
                 regulation=None, parent=None, department=""):
        super().__init__(parent)
        self.cfg = cfg or {}
        self.base_dir = Path(base_dir) if base_dir else Path(__file__).resolve().parent
        # v78: у окна два ведомства (LSCSD и LSPD) — переключатель на форме.
        # Реквизиты, префикс номера, устав, герб и печать берутся из профиля
        # ведомства, а история и папки у каждого свои (решение пользователя
        # `fully_separate`).
        self.department = pdata.department(department).key
        if not str(department or "").strip():
            # v78: ведомство по умолчанию — из фракции активного персонажа
            # («Шаблон»): у полицейского окно открывается сразу для LSPD,
            # у шерифа — для LSCSD. Переключатель на форме остаётся.
            fraction = ""
            try:
                from config import document_defaults
                fraction = str(document_defaults(self.cfg).get("vedomstvo") or "")
            except Exception:
                diag.exception("ui.postanovlenie.department_default")
            if fraction:
                self.department = pdata.department_of_fraction(fraction)
        self.profile = pdata.department(self.department)
        self._assets_base = assets or render.DocAssets(self.base_dir)
        self.assets = self._assets_base.for_department(self.department)
        self.regulation = regulation
        self._history_passed = history
        self.history = self._history_for(self.department)
        self.document = pdata.Postanovlenie(department=self.department)
        self.chat_txt_path = ""
        self.png_paths: list = []
        self._deferred_document = None
        self._drag_pos = None

        self.setWindowTitle(self._window_title())
        self.setMinimumSize(720, 640)
        self.resize(780, 720)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Dialog
        )
        self.setModal(True)
        self.setStyleSheet(_dark_style())
        self._build()
        self._fill_defaults()

    # ------------------------------------------------------------------ утиль

    def _history_for(self, key: str):
        """История ведомства: своя папка записей и свой список в окне (v78).

        Решение пользователя `fully_separate`: «у каждого ведомства своя
        история (свой список в окне), свои папки, свой счётчик». Поэтому
        LSCSD пишет в `postanovleniya/history/iad`, а LSPD — в
        `postanovleniya/history/iad_lspd`, и номер «следующий» считается по
        записям своего ведомства.

        История, которую передал клиент, используется только если она того же
        ведомства — иначе окно показывало бы чужие постановления.
        """
        profile = pdata.department(key)
        passed = getattr(self, "_history_passed", None)
        if passed is not None and getattr(passed, "department", "") == profile.key:
            return passed
        try:
            root = self._documents_root()
        except Exception:
            diag.exception("ui.postanovlenie.history_root")
            root = self.base_dir / "postanovleniya"
        return pdata.DocumentHistory(root, kind=profile.history_kind,
                                     department=profile.key)

    def _label(self, text: str, kind: str = "") -> QLabel:
        label = QLabel(text)
        if kind:
            label.setObjectName(kind)
        return label

    def _field_label(self, text: str) -> QLabel:
        return self._label(text, "Field")

    def _input(self, placeholder: str = "") -> QLineEdit:
        field = QLineEdit()
        field.setPlaceholderText(placeholder)
        field.setMinimumHeight(28)
        return field

    @staticmethod
    def _compact(form: QFormLayout) -> QFormLayout:
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        form.setHorizontalSpacing(10)
        form.setVerticalSpacing(6)
        form.setContentsMargins(0, 0, 0, 0)
        return form

    # ------------------------------------------------------------- построение

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 14, 18, 14)
        root.setSpacing(8)

        head = QHBoxLayout()
        head.addWidget(self._label("Постановление", "Title"))
        head.addStretch()
        self.status = self._label("Заполните поля и нажмите «Сформировать»", "Caption")
        head.addWidget(self.status)
        root.addLayout(head)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_form_tab(), "Данные")
        self.tabs.addTab(self._build_history_tab(), "История")
        root.addWidget(self.tabs, 1)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        close_btn = QPushButton("Закрыть")
        close_btn.clicked.connect(lambda _c=False: self.reject())
        buttons.addWidget(close_btn)
        buttons.addStretch()
        form_btn = QPushButton("Сформировать")
        form_btn.setObjectName("Primary")
        form_btn.clicked.connect(lambda _c=False: self._form())
        buttons.addWidget(form_btn)
        root.addLayout(buttons)

    def _build_form_tab(self) -> QWidget:
        page = QWidget()
        page.setObjectName("Sheet")
        outer = QVBoxLayout(page)
        outer.setContentsMargins(12, 10, 12, 10)
        outer.setSpacing(6)

        self.fields: dict = {}
        self.texts: dict = {}

        # ── ведомство (v78; v80 — без переключателя) ──────────────────────
        #
        # Решение пользователя по выгрузке «Постановление_78.7z»: «Нужно
        # сделать переключатель ведомств внутри постановление IAD, но учесть
        # что номера у ведомств должны быть разные и независимые».
        #
        # v80, пункт 4 обратной связи по «Постановление_80.7z»: переключатель
        # «Постановление выносит» УБРАН. Ведомство задаёт раздел окна
        # «Документы»: Los-Santos Police Department → LSPD, Sheriff
        # Department → LSCSD, выбора пользователю не предлагается (решение
        # `two_histories`). Независимость номеров, истории и папок сохранена
        # (`fully_separate`, v78) — она в `_history_for`, а не в комбобоксе.
        outer.addWidget(self._label("Ведомство", "Section"))
        dept_form = self._compact(QFormLayout())
        self.department_bound = self._label(self.profile.vedomstvo, "Field")
        self.department_bound.setWordWrap(True)
        self.department_bound.setToolTip(
            "Ведомство задано разделом окна «Документы»: от него зависят "
            "шапка бланка, подразделение, префикс номера, название устава, "
            "герб и печать. Номера и история у ведомств свои.")
        dept_form.addRow(self._field_label("Постановление выносит"),
                         self.department_bound)
        outer.addLayout(dept_form)
        self.department_hint = self._label(self._department_hint_text(), "Caption")
        self.department_hint.setWordWrap(True)
        outer.addWidget(self.department_hint)

        # ── доводка формулировок (v79) ──────────────────────────
        #
        # Пункт 3 обратной связи по выгрузке «Постановление_79.7z»: в бланк
        # попало «Должность: Куратор отдела» без склонения и без нормы. Решение
        # пользователя: чекбокс юридической доводки, значение ГЛОБАЛЬНОЕ
        # (`config.json`, ключ `legal_polish`), по умолчанию включено, действует
        # для обоих ведомств окна (LSCSD и LSPD) и запоминается между запусками.
        outer.addWidget(self._label("Формулировки ИИ", "Section"))
        self.cb_polish = QCheckBox(
            "Юридическая доводка: падеж, орфография, наименования")
        self.cb_polish.setChecked(self._legal_polish())
        self.cb_polish.setToolTip(
            "Включено — ИИ переносит ВСЕ данные без исключений и отклонений, "
            "но правит только падеж, орфографию, пунктуацию и наименования "
            "должностей, подразделений, ведомств и актов (факты, ФИО, номера "
            "удостоверений, даты, нормы и взыскания не меняет).\n"
            "Выключено — ваши формулировки уходят в заявку дословно, без "
            "правок.\n\n"
            "Значение общее для LSCSD и LSPD и запоминается в config.json.")
        self.cb_polish.toggled.connect(self._on_polish_toggled)
        outer.addWidget(self.cb_polish)
        self.polish_hint = self._label(self._polish_hint_text(), "Caption")
        self.polish_hint.setWordWrap(True)
        outer.addWidget(self.polish_hint)

        # ── документ ──────────────────────────────────────────────────────
        outer.addWidget(self._label("Документ", "Section"))
        doc_form = self._compact(QFormLayout())

        self.cb_type = StableComboBox(on_close=self._on_combo_popup_closed)
        self.cb_type.addItems(pdata.DOC_TYPES)
        self.cb_type.setEditable(True)
        self.cb_type.currentTextChanged.connect(
            lambda text: self._set_field("doc_type", text))
        doc_form.addRow(self._field_label("Вид"), self.cb_type)

        self.fields["doc_number"] = self._input(f"{self.profile.prefix}-1")
        self.fields["doc_number"].setToolTip(
            "Можно ввести базу вида 115-24-5/31 без префикса — он добавится "
            "по выбранному ведомству. Следующий номер считается отдельно для "
            "LSCSD-IAD, LSPD-IAD и FIB-ID и увеличивает часть после «/».")
        self.fields["doc_date"] = self._input("06.11.2026")
        number_row = QHBoxLayout()
        number_row.setSpacing(6)
        number_row.addWidget(self.fields["doc_number"], 2)
        number_row.addWidget(self.fields["doc_date"], 1)
        suggestion = QPushButton("Следующий №")
        suggestion.setFixedWidth(112)
        suggestion.clicked.connect(lambda _c=False: self._suggest_number())
        number_row.addWidget(suggestion)
        wrap = QWidget()
        wrap.setLayout(number_row)
        number_row.setContentsMargins(0, 0, 0, 0)
        doc_form.addRow(self._field_label("Номер / дата"), wrap)

        self.fields["vedomstvo"] = self._input(self.profile.vedomstvo)
        self.fields["podrazdelenie"] = self._input(self.profile.podrazdelenie)
        doc_form.addRow(self._field_label("Ведомство"), self.fields["vedomstvo"])
        doc_form.addRow(self._field_label("Подразделение"), self.fields["podrazdelenie"])
        outer.addLayout(doc_form)

        # ── кто выносит ───────────────────────────────────────────────────
        outer.addWidget(self._label("Кто выносит постановление", "Section"))
        who = self._compact(QFormLayout())
        self.fields["author_name"] = self._input("Marcus Nomad")
        self.fields["author_rank"] = self._input("Куратор отдела IAD (Assistent sheriff)")
        who.addRow(self._field_label("ФИО"), self.fields["author_name"])
        who.addRow(self._field_label("Должность"), self.fields["author_rank"])
        self.signature_hint = self._label("Подпись: —", "Caption")
        who.addRow(self._label(""), self.signature_hint)
        self.fields["author_name"].textChanged.connect(
            lambda text: self.signature_hint.setText(
                f"Подпись в документе: {pdata.initials_signature(text) or '—'}"))
        outer.addLayout(who)

        # ── в отношении кого ──────────────────────────────────────────────
        outer.addWidget(self._label("В отношении кого", "Section"))
        subject = self._compact(QFormLayout())
        self.fields["subject_name"] = self._input("Aliya Nomad")
        self.fields["subject_id"] = self._input("131485")
        # v86 (п.1, решение `same_number_names`): ОПЗ, ID-карта и удостоверение
        # — один номер, поэтому подсказка общая и поле достаточно заполнить раз.
        self.fields["subject_id"].setToolTip(pdata.ID_SAME_NUMBER_HINT)
        self.fields["subject_rank"] = self._input("необязательно")
        self.fields["subject_department"] = self._input("необязательно")
        subject.addRow(self._field_label("ФИО"), self.fields["subject_name"])
        subject.addRow(self._field_label("Удостоверение №"), self.fields["subject_id"])
        subject.addRow(self._field_label("Звание"), self.fields["subject_rank"])
        subject.addRow(self._field_label("Отдел"), self.fields["subject_department"])
        outer.addLayout(subject)

        # ── обстоятельства (главное поле) ─────────────────────────────────
        outer.addWidget(self._label("Обстоятельства", "Section"))
        hint = self._label(
            "Опишите ситуацию своими словами — ИИ сам приведёт формулировки, "
            "должности и правовую часть к официальному виду.", "Caption")
        hint.setWordWrap(True)
        outer.addWidget(hint)
        self.texts["situation"] = QPlainTextEdit()
        self.texts["situation"].setPlaceholderText(
            "Что произошло, когда, при каких обстоятельствах, кто нарушил и что именно.")
        self.texts["situation"].setMinimumHeight(110)
        self.texts["situation"].textChanged.connect(self._update_penalty_hint)
        outer.addWidget(self.texts["situation"])
        # v33: ориентир по взысканию — не всё сводится к выговору.
        self.penalty_hint = self._label("", "Caption")
        self.penalty_hint.setWordWrap(True)
        outer.addWidget(self.penalty_hint)

        # v56: «Обстоятельства» IAD — такой же вход для ИИ, как блоки Прокурора.
        # После ответа ИИ поле заполняется текстом ИИ, а кнопка очищает и его,
        # и свой ввод.
        self.clear_facts_btn = QPushButton("Очистить обстоятельства")
        self.clear_facts_btn.setToolTip(
            "Очистить поле «Обстоятельства»: стирается и ваш текст, и текст, "
            "который записал ИИ после «Сформировать»")
        self.clear_facts_btn.clicked.connect(lambda _c=False: self._clear_facts())
        clear_row = QHBoxLayout()
        clear_row.addWidget(self.clear_facts_btn)
        clear_row.addStretch()
        outer.addLayout(clear_row)

        # ── нарушение и взыскание: НЕОБЯЗАТЕЛЬНО (v28) ────────────────────
        optional_head = QHBoxLayout()
        optional_head.addWidget(self._label("Нарушение и взыскание (необязательно)", "Section"))
        optional_head.addStretch()
        self.violation_hint = self._label(
            "Не указывайте квалификацию или меру без сверки с приложенным нормативным PDF",
            "Caption")
        optional_head.addWidget(self.violation_hint)
        outer.addLayout(optional_head)

        violation = self._compact(QFormLayout())
        self.fields["violation_act"] = self._input(self.profile.charter)
        self.fields["violation_clause"] = self._input(
            "Точные реквизиты из PDF; пример формата: статья X, часть Y (не норма)")
        # v78 (решение пользователя `ai_only`): список взысканий в окне не
        # предлагается — поле осталось свободным текстом. Перечень видов и
        # вилку по пунктам задаёт устав ведомства в слое 3 файла базы
        # (`ЗБ.pdf`, он приложен к заявке), а локальной копии устава у
        # клиента нет: `data/reestr` удалён. Встроенный список `PENALTIES`
        # показывать значило бы выдавать пример инструкции за норму.
        self.cb_penalty = StableComboBox(on_close=self._on_combo_popup_closed)
        self.cb_penalty.setEditable(True)
        self.cb_penalty.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.cb_penalty.lineEdit().setPlaceholderText(
            "Точная формулировка из нормативного PDF; пример — не значение нормы")
        self.cb_penalty.currentTextChanged.connect(lambda text: self._set_field("penalty", text))
        violation.addRow(self._field_label("Нарушенный акт"), self.fields["violation_act"])
        violation.addRow(self._field_label("Пункт / статья"), self.fields["violation_clause"])
        # v33: основание шире устава — УК, процессуальные кодексы, иные акты.
        self.texts["legal_basis"] = QPlainTextEdit()
        self.texts["legal_basis"].setPlaceholderText(
            "Правовое основание и точные реквизиты из нормативного PDF текущего дела; "
            "если PDF отсутствует или норма не найдена — не угадывать, указать пробел")
        self.texts["legal_basis"].setFixedHeight(56)
        self.texts["legal_basis"].textChanged.connect(
            lambda: self._set_field("legal_basis", self.texts["legal_basis"].toPlainText()))
        violation.addRow(self._field_label("Нормативное основание"),
                         self.texts["legal_basis"])
        violation.addRow(self._field_label("Взыскание"), self.cb_penalty)
        self.clause_hint = self._label("", "Caption")
        self.clause_hint.setWordWrap(True)
        violation.addRow(self._label(""), self.clause_hint)
        self.fields["violation_clause"].textChanged.connect(self._check_clause)
        outer.addLayout(violation)

        # ── куда сохранять PNG ────────────────────────────────────────────
        outer.addWidget(self._label("Сохранение", "Section"))
        folder_row = QHBoxLayout()
        folder_row.setSpacing(6)
        self.folder_label = self._label(self._current_folder_text(), "Caption")
        self.folder_label.setWordWrap(True)
        # v31: пользователь должен видеть, где окажется PNG и откуда он берётся.
        hint_folder = self._label(
            "После ответа ИИ здесь появится <номер>.png, собранный из ответа ИИ. "
            "Рядом — папка документа: заявка, ИИ-ответ.txt и копия PNG.", "Caption")
        hint_folder.setWordWrap(True)
        choose_folder = QPushButton("Выбрать папку…")
        choose_folder.clicked.connect(lambda _c=False: self._choose_folder())
        open_folder = QPushButton("Открыть")
        open_folder.clicked.connect(lambda _c=False: self._open_folder())
        folder_row.addWidget(self.folder_label, 1)
        folder_row.addWidget(choose_folder)
        folder_row.addWidget(open_folder)
        outer.addLayout(folder_row)
        outer.addWidget(hint_folder)

        outer.addStretch()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(page)
        return scroll

    def _build_history_tab(self) -> QWidget:
        page = QWidget()
        page.setObjectName("Sheet")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)
        layout.addWidget(self._label(
            "Сохранённые постановления — выберите запись и нажмите «Загрузить», "
            "чтобы поправить старое заполнение вместо повторного ввода. "
            "«Удалить» убирает выбранную запись, «Очистить историю» — все.", "Caption"))
        self.history_list = QListWidget()
        self.history_list.itemDoubleClicked.connect(lambda _i: self._load_history())
        layout.addWidget(self.history_list, 1)
        row = QHBoxLayout()
        refresh = QPushButton("Обновить")
        refresh.clicked.connect(lambda _c=False: self._refresh_history())
        # v38: удаление выбранного постановления из истории.
        self.history_delete_btn = QPushButton("Удалить")
        self.history_delete_btn.setToolTip(
            "Удалить выбранное постановление из истории")
        self.history_delete_btn.clicked.connect(
            lambda _c=False: self._delete_history())
        self.history_clear_btn = QPushButton("Очистить историю")
        self.history_clear_btn.setToolTip(
            "Удалить все сохранённые постановления из истории")
        self.history_clear_btn.clicked.connect(
            lambda _c=False: self._clear_history())
        delete = self.history_delete_btn
        clear = self.history_clear_btn
        load = QPushButton("Загрузить в форму")
        load.setObjectName("Primary")
        load.clicked.connect(lambda _c=False: self._load_history())
        row.addWidget(refresh)
        row.addWidget(delete)
        row.addWidget(clear)
        row.addStretch()
        row.addWidget(load)
        layout.addLayout(row)
        self._refresh_history()
        return page

    # ------------------------------------------------- удаление из истории (v38)

    def _history_index(self) -> int:
        """Выбранная запись истории (-1, если ничего не выбрано)."""
        if not hasattr(self, "history_list"):
            return -1
        return self.history_list.currentRow()

    def _delete_history(self) -> None:
        """Удаляет выбранное постановление из истории (v38).

        Замечание: «в «История» добавь возможность удалять «Постановления»».
        Удаляется запись истории — снимок полей; папка готового документа с
        PNG и текстами остаётся на диске (её могли уже отправить в чат).
        """
        index = self._history_index()
        if index < 0:
            QMessageBox.information(
                self, "Удаление",
                "Выберите постановление в списке истории.")
            return
        label = self.history.label_at(index) or "выбранную запись"
        confirm = QMessageBox.question(
            self, "Удалить постановление?",
            f"Удалить из истории запись «{label}»?\n\n"
            "Сам бланк (PNG и тексты в папке документа) останется на диске.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        if confirm != QMessageBox.StandardButton.Yes:
            return
        if self.history.delete_index(index):
            self.status.setText("Запись удалена из истории")
        else:
            QMessageBox.warning(self, "Ошибка",
                                "Не удалось удалить запись истории.")
        self._refresh_history()

    def _clear_history(self) -> None:
        """Очищает историю постановлений целиком (v38)."""
        if not self.history.items():
            QMessageBox.information(self, "История", "История уже пуста.")
            return
        confirm = QMessageBox.question(
            self, "Очистить историю?",
            "Удалить ВСЕ сохранённые постановления из истории?\n\n"
            "Готовые бланки в папках документов останутся на диске.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        if confirm != QMessageBox.StandardButton.Yes:
            return
        removed = self.history.delete_all()
        self.status.setText(f"История очищена: удалено записей — {removed}")
        self._refresh_history()

    # --------------------------------------------------------------- данные

    def _fill_defaults(self) -> None:
        """Заполняет форму данными активного персонажа и профиля ведомства.

        Имя и должность подписанта по-прежнему берутся из `Шаблон.txt`.
        `Fraction` выбирает окно/ведомство, `Department` остаётся данными
        персонажа; ни одно из этих полей не подменяет редактируемые реквизиты
        шапки. «Ведомство» и «Подразделение» начинаются с профильных значений,
        пользователь может заменить их; пустое поле при сборе возвращается к
        значению профиля.
        """
        from config import document_defaults
        defaults = document_defaults(self.cfg)
        doc = pdata.Postanovlenie(department=self.department)
        doc.author_name = defaults["author_name"]
        doc.author_rank = defaults["author_rank"] or defaults["rank"]
        # The organization header is profile-defaulted and user-editable.
        # Character template fields choose the section and identify the author;
        # they must not silently replace the form's header.
        self.set_document(doc)
        self._suggest_number()

    def _window_title(self) -> str:
        """Заголовок окна: ведомство видно сразу (v80, `two_histories`).

        Переключателя «Постановление выносит» в окне больше нет, поэтому
        ведомство показывается в заголовке — видно, из какого раздела окна
        «Документы» открыто постановление.
        """
        short = ""
        try:
            short = str(self.profile.label or "").split(" — ")[0].strip()
        except Exception:
            diag.exception("ui.postanovlenie.window_title")
        if not short:
            return "Документы — Постановление IAD"
        return f"Документы — Постановление IAD · {short}"

    def _department_hint_text(self) -> str:
        """Строка под ведомством: подразделение, вид номера, устав (v80).

        Пункт 5 обратной связи: из подписей убрано то, что нужно
        разработчику, а не пользователю, — объяснение про независимые
        истории и папки ведомств. Оставлены сведения, которые видны в
        бланке и в заявке.
        """
        profile = self.profile
        return (f"{profile.podrazdelenie}. Номер: {profile.prefix}-N. "
                f"Устав: «{profile.charter}» (в приложенной к заявке базе).")

    def _on_department_changed(self, label: str = "") -> None:
        """Применить ведомство: реквизиты, номер, история, герб (v78).

        v80 (`two_histories`): вызывается не переключателем — его убрали, —
        а при открытии окна из раздела «Документы» и при подстановке
        документа другого ведомства (`set_document`).

        Решение пользователя: «переключатель ведомств внутри постановление IAD,
        но учесть что номера у ведомств должны быть разные и независимые»
        (`fully_separate`). Поэтому вместе с ведомством меняются: шапка и
        подразделение бланка, название устава в полях «Нарушенный акт» и
        подсказках, префикс и следующий номер (по своей истории), папка
        выдачи, герб и печать, а также список на вкладке «История».
        """
        profile = pdata.department_by_label(label)
        if profile.key == self.department:
            return
        previous = self.department
        self.department = profile.key
        self.profile = profile
        self.document.department = profile.key
        self.history = self._history_for(profile.key)
        try:
            self.assets = self._assets_base.for_department(profile.key)
        except Exception:
            diag.exception("ui.postanovlenie.department_assets")
        for key, value in (("vedomstvo", profile.vedomstvo),
                           ("podrazdelenie", profile.podrazdelenie),
                           ("violation_act", profile.charter)):
            widget = self.fields.get(key)
            if widget is None:
                continue
            widget.blockSignals(True)
            widget.setText(value)
            widget.blockSignals(False)
            self.document.set(key, value)
        number_widget = self.fields.get("doc_number")
        if number_widget is not None:
            number_widget.setPlaceholderText(f"{profile.prefix}-1")
        self._suggest_number()
        self._update_penalty_hint()
        self._check_clause(self.fields["violation_clause"].text()
                           if "violation_clause" in self.fields else "")
        if hasattr(self, "department_bound"):
            self.department_bound.setText(profile.vedomstvo)
        if hasattr(self, "department_hint"):
            self.department_hint.setText(self._department_hint_text())
        self.setWindowTitle(self._window_title())
        if hasattr(self, "folder_label"):
            self.folder_label.setText(self._current_folder_text())
        self._refresh_history()
        self.status.setText(f"Ведомство: {profile.label}")
        diag.event("documents.department_switched", department=profile.key,
                   previous=previous, number=self.document.get("doc_number"),
                   history=str(self.history.folder))

    def _legal_polish(self) -> bool:
        """Юридическая доводка формулировок включена? (v79, `on_global`)."""
        try:
            from config import legal_polish
            return legal_polish(self.cfg)
        except Exception:
            diag.exception("ui.postanovlenie.legal_polish")
            return True

    def _polish_hint_text(self) -> str:
        """Подсказка под чекбоксом доводки — по текущему состоянию (v79)."""
        if self._legal_polish():
            return ("Доводка включена: ИИ перенесёт все данные без исключений и "
                    "отклонений, исправив только падеж, орфографию, пунктуацию и "
                    "наименования должностей, подразделений, ведомств и актов.")
        return ("Доводка выключена: все данные уйдут в заявку дословно, как "
                "написано, без правок.")

    def _on_polish_toggled(self, checked: bool) -> None:
        """Состояние доводки — в `config.json`: оно общее и запоминается (v79)."""
        self.cfg["legal_polish"] = bool(checked)
        try:
            from config import save_config
            save_config(self.cfg)
        except Exception:
            diag.exception("ui.postanovlenie.save_polish")
        if hasattr(self, "polish_hint"):
            self.polish_hint.setText(self._polish_hint_text())
        if hasattr(self, "status"):
            self.status.setText("Доводка формулировок: "
                                + ("включена" if checked else "выключена"))
        diag.event("documents.legal_polish", enabled=bool(checked))

    def _doc_prefix(self) -> str:
        """Префикс номера документа: у ведомства он свой (v78).

        `DocPrefix` из «Шаблон» по-прежнему побеждает — это явная настройка
        пользователя, — кроме случая, когда в шаблоне стоит префикс ДРУГОГО
        ведомства: тогда номер считался бы по чужой нумерации, а она
        независима (решение `fully_separate`).
        """
        from config import document_defaults
        custom = str(document_defaults(self.cfg).get("doc_prefix") or "").strip()
        if custom:
            foreign = [pdata.doc_prefix_for(key).upper()
                       for key in pdata.department_keys()
                       if key != self.department]
            if custom.upper().rstrip("-") not in foreign:
                return custom
        return self.profile.prefix

    def _suggest_number(self) -> None:
        number = self.document.auto_number(self.history.used_numbers(), prefix=self._doc_prefix())
        self.fields["doc_number"].setText(number)

    def _update_penalty_hint(self) -> None:
        """Ориентир по взысканию (v78, решение пользователя `ai_only`).

        Раньше подсказка называла «соразмерное взыскание» по тексту
        обстоятельств, а список видов брался из устава (`data/reestr`) или из
        встроенного запасного перечня. Локальной копии устава больше нет, а
        перечень видов и вилка по пунктам — это слой 3 файла базы
        (`ЗБ.pdf`), который читает ИИ. Поэтому подсказка не называет вид
        взыскания: его определит ИИ по уставу своего ведомства, а пользователь
        может вписать свой вид в поле «Взыскание».
        """
        try:
            if not hasattr(self, "penalty_hint"):
                return
            self.penalty_hint.setText(
                f"Вид взыскания определит ИИ по уставу «{self.profile.charter}» "
                "из приложенной к заявке законодательной базы. Если вид знаете — "
                "впишите его в поле «Взыскание», иначе оставьте поле пустым.")
        except Exception:
            diag.exception("ui.postanovlenie.penalty_hint")

    def _set_field(self, key: str, value) -> None:
        self.document.set(key, value)

    def _check_clause(self, text: str) -> None:
        """Подсказка у поля «Пункт / статья» (v78, решение `neutral_hint`).

        Локальной копии устава у клиента больше нет: `data/reestr` удалён по
        решению пользователя («устав есть в .pdf файле как для LSPD так и для
        LSCSD»), а устав ведомства лежит в слое 3 файла базы (`основной источник комплекта` →
        `ЗБ.pdf`), который приложен к заявке. Сверять пункт с локальным
        снимком нечем, поэтому прежняя подсказка «В загруженном уставе такой
        пункт не найден» на любой ввод стала бы враньём — она заменена
        нейтральной: называет устав выбранного ведомства и говорит, что норму
        и вилку взысканий назовёт ИИ.

        Если пользователь САМ положит JSON устава в `data/reestr`
        (`default_regulation_path` его найдёт), подробная подсказка с
        дословной нормой и вилкой взысканий остаётся — прежний порядок.
        """
        if not hasattr(self, "clause_hint"):
            return
        clause = str(text or "").strip()
        articles = getattr(self.regulation, "articles", None) if self.regulation else None
        if not articles:
            if not clause:
                self.clause_hint.setText("")
                return
            self.clause_hint.setStyleSheet("color: #8f96bf; font-size: 11px;")
            self.clause_hint.setText(
                f"Пункт проверьте по уставу «{self.profile.charter}» — он в "
                "приложенной к заявке законодательной базе: норму и вилку "
                "взысканий по этому пункту назовёт ИИ.")
            return
        found = self.regulation.clause_text(clause)
        # v34: показываем вилку взысканий из устава по введённым пунктам.
        allowed = pdata.allowed_penalties_for(text, self.regulation)
        if allowed:
            hint = "Устав за эти пункты допускает: " + ", ".join(allowed) + "."
            if found:
                hint += "  Найдено в уставе: " + found[:150].replace("\n", " ")
            self.clause_hint.setStyleSheet("color: #34d399; font-size: 11px;")
            self.clause_hint.setText(hint)
            return
        if found:
            self.clause_hint.setStyleSheet("color: #34d399; font-size: 11px;")
            self.clause_hint.setText("Найдено в уставе: " + found[:180].replace("\n", " "))
        else:
            self.clause_hint.setStyleSheet("color: #f59e0b; font-size: 11px;")
            self.clause_hint.setText(
                "В загруженном уставе такой пункт не найден — проверьте формулировку.")

    # ------------------------------------------------- папка сохранения (v28)

    def _documents_root(self) -> Path:
        r"""Корень папки постановлений — один и тот же для формы и для клиента.

        v30.2: это ВЫБРАННАЯ пользователем папка (config.postanovlenie_dir),
        по умолчанию `postanovleniya` рядом с программой. Раньше PNG писались
        сразу из формы, а ответ ИИ — в `%APPDATA%\Legalyze`, и «ИИ-документ»
        не попадал ни в выбранную папку, ни в PNG.
        """
        try:
            from config import postanovlenie_dir
            return postanovlenie_dir(self.cfg)
        except Exception:
            diag.exception("ui.postanovlenie.root")
            return self.base_dir / "postanovleniya"

    def _current_folder(self) -> Path:
        """Папка готовых постановлений — та же, куда пишется ответ ИИ."""
        return self._documents_root()

    def _current_folder_text(self) -> str:
        # v78: обёртка выдачи ведомственная («Постановление LSCSD №1» /
        # «Постановление LSPD №1»), поэтому путь показываем целиком.
        return (f"PNG сохраняется сюда: {self._documents_root()} "
                f"→ «{self.profile.folder_name}/{self.profile.prefix}-N»")

    def _choose_folder(self) -> None:
        start = str(self._current_folder())
        chosen = QFileDialog.getExistingDirectory(self, "Куда сохранять постановления", start)
        if not chosen:
            return
        self.cfg["postanovlenie_dir"] = chosen
        try:
            from config import save_config
            save_config(self.cfg)
        except Exception:
            diag.exception("ui.postanovlenie.save_folder")
        self.folder_label.setText(self._current_folder_text())
        self.status.setText(f"Папка сохранения: {chosen}")

    def _open_folder(self) -> None:
        folder = self._current_folder()
        try:
            import os
            import subprocess
            if os.name == "nt":
                os.startfile(str(folder))            # noqa: S606
            elif sys_platform_is_mac():
                subprocess.Popen(["open", str(folder)])
            else:
                subprocess.Popen(["xdg-open", str(folder)])
        except Exception:
            diag.exception("ui.postanovlenie.open_folder")

    def _collect(self) -> pdata.Postanovlenie:
        doc = pdata.Postanovlenie.from_dict(self.document.to_dict())
        # v78: ведомство окна — часть документа (по нему выбираются устав,
        # папка выдачи и история).
        doc.department = self.department
        for key, widget in self.fields.items():
            if widget is not None and hasattr(widget, "text"):
                value = widget.text().strip()
                if key in ("vedomstvo", "podrazdelenie"):
                    value = pdata.department_header_value(key, value, self.department)
                    if not widget.text().strip():
                        widget.blockSignals(True)
                        widget.setText(value)
                        widget.blockSignals(False)
                doc.set(key, value)
        doc.doc_type = self.cb_type.currentText().strip() or doc.doc_type
        doc.penalty = self.cb_penalty.currentText().strip()
        for key, widget in self.texts.items():
            doc.set(key, widget.toPlainText().strip())
        doc.doc_number = pdata.with_department_prefix(
            doc.get("doc_number"), self.profile.prefix)
        if not doc.doc_date:
            doc.doc_date = pdata.today_ru()
        return doc

    def apply_answer_texts(self, doc: pdata.Postanovlenie | None = None) -> None:
        """Ответ ИИ → поле «Обстоятельства» формы IAD (v56).

        Замечание пользователя: блоки обстоятельств — это вход для ИИ, а в PNG
        печатается только установленный ИИ текст (`established`). Поэтому после
        ответа поле заполняется тем же очищенным текстом, который возвращает
        `facts_text()` и который напечатан в PNG/ИИ-документ.txt; отдельное
        `situation` из ответа может содержать другой текст. Точный показанный
        текст запоминается в `ai_facts`, чтобы при повторной отправке уходила
        только правка пользователя.
        """
        if doc is None:
            return
        # Источник тот же, что использует рендер и v105 JSON-экспорт: не
        # подменять видимое/печатное обстоятельство соседним полем situation.
        text = str(doc.facts_text() or "").strip()
        widget = self.texts.get("situation")
        if widget is not None:
            widget.blockSignals(True)
            widget.setPlainText(text)
            widget.blockSignals(False)
            self.document.situation = text
            self.document.remember_ai_facts({"situation": text})
            diag.event("documents.answer.facts_written", key="situation",
                       chars=len(text))

    def reload_document(self, doc: pdata.Postanovlenie | None = None) -> None:
        """Показывает в форме документ, собранный из ответа ИИ (v56).

        Замечание пользователя: «после ответа ИИ заполняешь Обстоятельства
        ответом от ИИ и в .png идёт материал, который получен от ИИ». Поэтому
        поле «Обстоятельства» перечитывается из документа ответа, а не из
        того, что человек написал перед «Сформировать».
        """
        if doc is None:
            return
        try:
            self.set_document(doc)
        except Exception:
            diag.exception("ui.postanovlenie.reload_document")
            return
        self.apply_answer_texts(doc)
        if hasattr(self, "status"):
            self.status.setText("Документ собран из ответа ИИ — проверьте поля")
        diag.event("documents.form.reloaded", number=doc.get("doc_number"))

    def _clear_facts(self) -> None:
        """Кнопка «Очистить обстоятельства» (v56)."""
        widget = self.texts.get("situation")
        if widget is not None:
            widget.blockSignals(True)
            widget.setPlainText("")
            widget.blockSignals(False)
        self.document.clear_facts()
        self.status.setText("Обстоятельства очищены — опишите обстоятельства заново")
        diag.event("documents.facts.cleared")

    def _document_combo_open(self) -> bool:
        return any(combo.popup_is_open() for combo in
                   (getattr(self, "cb_type", None),
                    getattr(self, "cb_penalty", None))
                   if combo is not None)

    def _on_combo_popup_closed(self) -> None:
        if not self._document_combo_open() and self._deferred_document is not None:
            QTimer.singleShot(0, self._apply_deferred_document)

    def _apply_deferred_document(self) -> None:
        if self._document_combo_open() or self._deferred_document is None:
            return
        doc = self._deferred_document
        self._deferred_document = None
        self._set_document_now(doc)

    def set_document(self, doc: pdata.Postanovlenie) -> None:
        if self._document_combo_open():
            self._deferred_document = pdata.Postanovlenie.from_dict(doc.to_dict())
            return
        self._set_document_now(doc)

    def _set_document_now(self, doc: pdata.Postanovlenie) -> None:
        # v78: документ другого ведомства (запись истории LSPD, ответ ИИ по
        # LSPD) переключает окно на это ведомство — иначе шапка, устав, герб и
        # номер остались бы от прежнего ведомства.
        wanted = pdata.department(getattr(doc, "department", "") or "").key
        if wanted != self.department:
            # v80: комбобокса ведомства больше нет — профиль применяется тем
            # же методом, которым раньше управлял переключатель.
            self._on_department_changed(pdata.department(wanted).label)
        self.document = pdata.Postanovlenie.from_dict(doc.to_dict())
        for key, widget in self.fields.items():
            if widget is not None and hasattr(widget, "setText"):
                value = doc.get(key)
                if key in ("vedomstvo", "podrazdelenie"):
                    value = pdata.department_header_value(key, value, wanted)
                    self.document.set(key, value)
                widget.setText(value)
        if hasattr(self, "cb_type"):
            self.cb_type.setCurrentText(doc.get("doc_type") or pdata.DOC_TYPES[0])
        if hasattr(self, "cb_penalty"):
            self.cb_penalty.setCurrentText(doc.get("penalty"))
        for key, widget in self.texts.items():
            widget.setPlainText(doc.get(key))
        self.signature_hint.setText(
            f"Подпись в документе: {pdata.initials_signature(doc.author_name) or '—'}")
        self._check_clause(doc.get("violation_clause"))
        self.status.setText("Данные загружены — проверьте и нажмите «Сформировать»")

    def _refresh_history(self) -> None:
        self.history_list.clear()
        for label in self.history.labels():
            self.history_list.addItem(label)
        # v38: при пустой истории в списке стоит подсказка, а не запись, —
        # удалять из неё нечего, поэтому «Удалить»/«Очистить» не активны.
        empty = not self.history.items()
        if empty:
            self.history_list.addItem("История пуста — сформированных постановлений ещё нет")
        self.history_list.setEnabled(not empty)
        for name in ("history_delete_btn", "history_clear_btn"):
            button = getattr(self, name, None)
            if button is not None:
                button.setEnabled(not empty)

    def _load_history(self) -> None:
        index = self.history_list.currentRow()
        doc = self.history.load_index(index) if index >= 0 else None
        if doc is None:
            return
        self.set_document(doc)
        self.tabs.setCurrentIndex(0)

    # -------------------------------------------------------------- действия

    def _form(self):
        doc = self._collect()
        # v28: «нарушение и взыскание» можно не заполнять — их определит ИИ
        # из обстоятельств. Обязательны только реквизиты и обстоятельства.
        required_missing = [name for name in doc.missing_fields()
                            if name not in ("Нарушенный акт", "Пункт нарушения", "Взыскание")]
        if not doc.get("situation"):
            required_missing.append("Обстоятельства")
        if required_missing:
            QMessageBox.information(
                self, "Не хватает данных",
                "Заполните обязательные поля:\n• " + "\n• ".join(required_missing))
            return
        # v56: в заявку уходит только то, что человек написал в «Обстоятельства»
        # сам. Текст, который туда записал ИИ после прошлого «Сформировать»,
        # повторно не отправляется, а в PNG он и так не попадает.
        doc.situation = doc.own_situation()
        try:
            # v30.2 (замечание): на «Сформировать» PNG из формы БОЛЬШЕ НЕ ПЕЧАТАЕТСЯ.
            # Бланк собирается только из ответа ИИ (ИИ-документ.txt -> PNG), иначе
            # на экране оказывались данные конструктора, а не постановление ИИ.
            # Здесь готовим только заявку для чата и папку выдачи.
            # v30.2 (замечание «лишние файлы на рабочем столе»): заявка НЕ
            # плодится отдельными копиями — ровно один файл в папке выдачи
            # `postanovleniya/<номер>/`, он же прикрепляется к чату.
            out = pdata.doc_folder(self._documents_root(), doc.get("doc_number"),
                                   department_key=doc.department)
            chat_txt = out / "Заявка (отправлено в чат).txt"
            # v79 (решение `both_explicit`): строка доводки пишется в заявку
            # В ОБА состояниях чекбокса — включён он или выключен.
            chat_txt.write_text(doc.to_chat_txt(legal_polish=self._legal_polish()),
                                encoding="utf-8")
            self.chat_txt_path = str(chat_txt)
            self.png_paths = []
            (out / "Заявка-поля.json").write_text(
                json.dumps({"когда": doc.history_payload().get("human_created"),
                            "поля": doc.to_dict()}, ensure_ascii=False, indent=2),
                encoding="utf-8")
            self.history.save(doc)
            self._refresh_history()
        except Exception as exc:
            diag.exception("ui.postanovlenie.form")
            QMessageBox.warning(self, "Ошибка", f"Не удалось сформировать документ: {exc}")
            return
        self.document = doc
        # v56 (замечание п.3): «Сформировать» сперва обновляет чат, и только
        # потом материал уходит в ИИ. Здесь ничего не выгружается в текущую
        # страницу: собирается запись отложенной отправки, клиент открывает
        # чистый чат, и заявка уходит уже в него.
        #
        # v79 (новое требование пользователя, решение `same_as_stage`): порядок
        # сигналов — ДОСЛОВНО как в «Этап X» окна Прокурора
        # (`postanovlenie_prokuror_ui.py`: `enqueue` → `formed` →
        # `restart_requested`). Раньше `formed` уходил ПЕРВЫМ, записи на диске
        # ещё не было, `_on_document_formed` не находил её (`pending_here=False`)
        # и начинал выгрузку в ТЕКУЩУЮ страницу: заявка LSCSD-IAD-1 ушла в чат с
        # прошлым ответом LSPD-IAD-1 (выгрузка «Постановление_79.7z»: 09:13:23
        # `documents.formed` → 09:13:23 `documents.auto_send.short` → и только
        # 09:13:25 `ui.postanovlenie.deferred mode="queued"`).
        record = None
        try:
            record = pending_send.build_record(
                kind="document",
                request_text=Path(self.chat_txt_path).read_text(encoding="utf-8"),
                message_text=self._message_text(Path(self.chat_txt_path).name),
                source_path=self.chat_txt_path,
                case_number=str(doc.get("doc_number") or ""),
                stage_kind="",
                stage_index=1,
                doc_type=doc.get("doc_type"),
                document_kind="iad",
                # v100: раздел каталога определяется ведомством бланка —
                # LSPD, Sheriff Department (LSCSD) или FIB; резолвер добавляет
                # общее правило IAD/ID и только профиль этого ведомства.
                section=instructions.section_of_department(self.department),
                title=pending_send.describe({"case_number": doc.get("doc_number"),
                                             "stage_index": 1,
                                             "doc_type": doc.get("doc_type")}),
            )
            mode, record = pending_send.enqueue(self._documents_root(), record)
        except Exception as exc:
            diag.exception("ui.postanovlenie.pending")
            QMessageBox.warning(
                self, "Не удалось сохранить заявку",
                "Заявка не сохранена для отправки после обновления чата. "
                "Отправка отменена — сформируйте документ заново.\n\n"
                f"{exc}")
            return
        if mode != "saved":
            # v76 (решение пользователя `queue_fix`): заявка бланка не затирает
            # ту, что уже в полёте, — она встаёт в очередь и уходит следом,
            # когда придёт ответ. Чат при этом не перезапускается.
            diag.event("ui.postanovlenie.deferred", mode=str(mode or ""),
                       kind=(record or {}).get("kind"),
                       queue=pending_send.queue_len(self._documents_root()))
            if hasattr(self, "status"):
                self.status.setText(pending_send.deferred_note(
                    self._documents_root(), record, mode))
            return
        # v79: `formed` — ПОСЛЕ записи отложенной отправки (образец «Этап X»),
        # чтобы `_on_document_formed` увидел заявку на диске, отложил выгрузку
        # (`documents.upload_deferred reason="fresh_chat"`) и показал окно
        # «Заявка сохранена». Если заявка встала в очередь (ветка выше), ни
        # `formed`, ни `restart_requested` не отправляются: её поднимет
        # `_drain_pending_queue`, и чат очистится перед её отправкой.
        self.formed.emit(doc, self.chat_txt_path, self.png_paths)
        self.restart_requested.emit(record, self.chat_txt_path)
        # v56: окно не закрывается — оно обновится по ответу ИИ и покажет
        # обстоятельства, которые вернул ИИ.
        if hasattr(self, "status"):
            self.status.setText(
                "Заявка готова: чат обновляется, затем файлы уйдут в ИИ…")

    @staticmethod
    def _message_text(request_name: str) -> str:
        """Legacy-инструкция, переносимая v96 внутрь файла-заявки."""
        try:
            return ai_request.document_message(request_name)
        except Exception:
            diag.exception("ui.postanovlenie.message_text")
            return ""

    # --------------------------------------------------------- перетаскивание

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            child = self.childAt(event.position().toPoint())
            if not isinstance(child, (QLineEdit, QPlainTextEdit, QComboBox)):
                self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if event.buttons() == Qt.MouseButton.LeftButton and self._drag_pos is not None:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._drag_pos = None
        super().mouseReleaseEvent(event)


def sys_platform_is_mac() -> bool:
    import sys
    return sys.platform == "darwin"
