"""postanovlenie_prokuror_ui.py — форма постановления Прокурора (v43.2).

Логика работы с обращением переработана по замечаниям v42:

1. **Мало текста в форме.** Подсказки-абзацы про статьи Регламента убраны:
   в бланке остались только поля и короткие пояснения.
2. **Вид решения всегда «Определит ИИ».** Конкретные виды решений — только
   дополнительные варианты списка; по умолчанию стоит «определит ИИ» своего
   этапа.
3. **Нет «Предпросмотра» и «Сохранить без отправки».** Бланк печатается из
   ответа ИИ по кнопке «Сформировать»; отдельный предпросмотр и сохранение
   без отправки только путали.
4. **Работа идёт по делу «Обращение №X»:**
   * в v96 заявка и обращение сохраняются как `.txt`-вложения; composer остаётся пустым, в том числе при **«Проверка ИИ»**;
   * по ответу ИИ дело получает состояние **«В процессе»** или **«Отказано»**;
   * при отказе прокурор может проверить снова или принять обращение вопреки
     ответу ИИ («Принять всё равно»);
   * у принятого обращения открываются «Обстоятельства» прокурора четырьмя
     частями: видеофиксация, доводы за, доводы против, предложенное
     наказание и собственное решение;
   * работа поэтапна: минимальная цепочка «принять → постановить», но
     доступны и дополнительные этапы (доп. проверка, перепроверка,
     переадресация, жалоба, завершение);
   * PNG каждого этапа получает своё имя
     («AG-1_Постановление_Этап_1_принятие_Вид_…») и свою папку: номер
     постановления у этапов один, а метки этапа и вида решения — разные (v49),
     поэтому первый документ не затирается следующим;
   * **реквизиты обращения определяет ИИ** (v49): заявитель, нарушитель, дата
     события и предмет приходят ключевыми словами в ответе и подставляются в
     форму — локального «распознавания» по тексту больше нет;
   * **этап выбирается в одном месте** — на вкладке «Постановление» (v49),
     дубль этих полей из «Обстоятельств» убран;
   * окно не закрывается по «Проверке ИИ» и «Сформировать» (v49): форма
     обновляется по отправленному запросу и полученному ответу ИИ.
"""

from __future__ import annotations

import json
import json
import time
from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import QEvent, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QPixmap, QTextOption
from PyQt6.QtWidgets import (
    QAbstractItemView, QAbstractScrollArea, QApplication, QButtonGroup,
    QCheckBox, QComboBox,
    QDialog, QFileDialog,
    QFormLayout, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMessageBox, QInputDialog,
    QPlainTextEdit, QProgressBar, QPushButton, QScrollArea,
    QSizePolicy, QTabWidget, QVBoxLayout, QWidget,
)

import ai_request
import diagnostics as diag
import doc_render as render
import postanovlenie_data as pdata
import postanovlenie_prokuror_data as gdata
import gov_case as cases
import dossier as dossier_data
import gov_modes as modes   # v80: обращение / постановление прокурора
import gov_steps as steps   # v88: плоская нумерация «Шаг N»
import doc_layout as dl
import ogp_chain
import ogp_flow
import ogp_stages
import pending_send
import instructions   # v90: файлы инструкций раздела «Документы»


# --------------------------------------------------------------------------- #
#  v67 (п.4): окно «Постановления» — просмотр готовых PNG по этапам
# --------------------------------------------------------------------------- #

#: «Страница целиком» не увеличивает PNG крупнее исходного размера.
DOCS_MAX_FIT_ZOOM = 1.0
#: Пределы ручного масштаба (колесо мыши и кнопки «−» / «+»).
DOCS_MIN_ZOOM = 0.1
DOCS_MAX_ZOOM = 4.0
#: Шаг масштаба колеса: одно деление — ×1.25 (или ÷1.25).
DOCS_ZOOM_STEP = 1.25
#: Поля вокруг страницы в окне просмотра, px.
DOCS_VIEW_PADDING = 24
#: v69 (решение пользователя `fit_width`): режимы автоматического масштаба.
#: `width` — страница по ширине области просмотра (текст читается, лист вниз
#: прокручивается), `page` — страница целиком, не крупнее 100 % (v67).
DOCS_FIT_WIDTH = "width"
DOCS_FIT_PAGE = "page"
#: v69 (решение пользователя `wide_one_row`): в окне «Постановления» девять
#: кнопок стоят в ОДНОМ ряду, поэтому окно не уже 1500 px (или 1.2 ширины
#: формы). В v68 ширина была max(620, 0.7 × формы) = 868 px при минимуме окна
#: 900 px — кнопки не вмещались и обрезались.
DOCS_WINDOW_MIN_WIDTH = 1500
DOCS_WINDOW_WIDTH_FACTOR = 1.2
#: v70 (решение пользователя `narrow`): ширина окна считается и от ЭКРАНА.
#: В бою форма — это узкое окно встроенного браузера (выгрузка
#: «Постановление_69-2.7z»: 453 px при экране 2560 px), поэтому
#: `1.2 × формы` = 543 px и окно оставалось на минимуме; а когда форма стояла
#: у правого края экрана, справа было 4 px и окно сжималось до 900 px —
#: область просмотра ≈587 px, автомасштаб 34 % (журнал: 15 нажатий «−/+» за
#: 42 с, `ui.gov.docs_zoom percent=22…43`). Не меньше 0.6 ширины экрана.
DOCS_WINDOW_SCREEN_FACTOR = 0.6
#: Ширина списка постановлений: у v68 было 300–430 px, и странице оставалось
#: меньше половины окна.
DOCS_LIST_MIN_WIDTH = 260
DOCS_LIST_MAX_WIDTH = 300
#: Окно «Уточнение»: ряд кнопок включает «Достаточно — действовать по
#: имеющейся информации» целиком (в v68 при ширине 620 px подпись обрезалась до
#: «таточно — действовать по имеющейся информа»). v85 (пункт 3 обратной связи,
#: решение `silent_after_send`): стоп-кран стоит в ОДНОМ ряду с «Отправить
#: ответы», а минимальная ширина окна ниже не даёт подписи обрезаться.
CLARIFY_WINDOW_MIN_WIDTH = 780
CLARIFY_WINDOW_WIDTH_FACTOR = 0.66
#: v70 (решение `narrow`): то же правило от экрана — 0.66 × 453 px формы
#: давали 299 px, и окно «Уточнение» открывалось на минимуме 780 px
#: (скриншот выгрузки: 820 × 912 px с рамкой), хотя на экране 2560 px
#: помещается 1690 px: варианты ответов ИИ — длинные юридические формулировки.
CLARIFY_WINDOW_SCREEN_FACTOR = 0.66
#: Сколько секунд окно «Уточнение» показывает плашку ожидания ответа ИИ
#: (решение пользователя `send_banner`): дальше окно снова показывает раунд.
CLARIFY_WAIT_TIMEOUT = 900.0
#: v99: окно «Уточнение дела» — статическая форма без AI-вызовов. Ссылки
#: принимаются только из ручного ввода пользователя и используются только в VI.
DOSSIER_LINKS_WINDOW_MIN_WIDTH = 560
DOSSIER_LINKS_WINDOW_MIN_HEIGHT = 420
DOSSIER_LINKS_NOTE = (
    "Статическая форма без запросов к ИИ: введите подпись материала и его "
    "прямую ссылку. Только эти записи станут гиперссылками в разделе VI.")

#: v80, пункт 4.1: виджеты блоков этапа, которые режим окна убирает с вкладки
#: «Цепочка этапов». В постановлении прокурора (надзорная деятельность) нет
#: обращения — поэтому блок этапа решения по обращению и блок итога скрыты,
#: а цепочка постановлений по существу показана как «Этап 1».
STAGE_MODE_WIDGETS: dict = {
    "intake": ("stage1_title", "stage1_basis", "stage1_reco",
               "stage1_save_caption", "stage1_save", "stage1_png",
               "intake_btn", "accept_btn", "recheck_btn", "recheck_count",
               "intake_hint"),
    "close": ("stage3_title", "etap3_label", "stage3_save_caption",
              "stage3_save", "stage3_png"),
}

#: v73 (дефект выгрузки «Постановление_73.7z», шаг «Уточнение 2.1-2»): стиль
#: одиночного выбора вопроса ИИ. Перенос длинного варианта по ширине окна умеет
#: только QCheckBox (`setWordWrap`), а у QRadioButton такого метода нет — вызов
#: `QRadioButton.setWordWrap(True)` в v72 давал AttributeError и ронял окно
#: «Уточнение» на каждом вопросе типа «один вариант». Единственный выбор теперь
#: даёт эксклюзивная QButtonGroup из галочек, а индикатор рисуется круглым,
#: поэтому «один вариант» по-прежнему выглядит радиокнопкой и отличается от
#: «несколько вариантов» (квадратная галочка).
CLARIFY_SINGLE_CHOICE_STYLE = """
QCheckBox::indicator {
    width: 14px; height: 14px; border-radius: 8px;
    border: 1px solid #4a5080; background: #171b38;
}
QCheckBox::indicator:hover { border-color: #7c83ff; }
QCheckBox::indicator:checked {
    border: 4px solid #171b38; background: #7c83ff;
}
"""


def fit_page_scale(image_w, image_h, view_w, view_h,
                   max_zoom: float = DOCS_MAX_FIT_ZOOM) -> float:
    """Масштаб «страница целиком»: наибольший, при котором PNG влезает в окно.

    v67 (п.4 обратной связи 66v), уточнение пользователя `fit_page`: «страница
    целиком, не крупнее 100 %». Без верхнего ограничения страница А4 при
    200 dpi (1654 × 2339 px) показывалась бы «пиксель в пиксель» и не влезала
    ни в одно окно; с ним прокурор видит весь лист сразу и приближает колесом
    только то, что нужно прочесть.
    """
    image_w = float(image_w or 0)
    image_h = float(image_h or 0)
    view_w = float(view_w or 0)
    view_h = float(view_h or 0)
    if image_w <= 0 or image_h <= 0 or view_w <= 0 or view_h <= 0:
        return 1.0
    scale = min(view_w / image_w, view_h / image_h)
    return max(DOCS_MIN_ZOOM, min(float(max_zoom), scale))


def fit_width_scale(image_w, view_w,
                    max_zoom: float = DOCS_MAX_FIT_ZOOM) -> float:
    """Масштаб «страница по ширине окна» (v69, решение пользователя `fit_width`).

    Замечание по выгрузке «Обратная свзять по 68 версии.7z»: «страница целиком»
    для А4 при 200 dpi (1654 × 2339 px) давала 32 % — в журнале
    `ui.gov.docs_zoom percent=26` и `percent=32`, прокурор крутил колесо вокруг
    автоматического масштаба, пытаясь прочесть текст. По ширине страница
    занимает всю область просмотра, а вниз листается прокруткой.
    """
    image_w = float(image_w or 0)
    view_w = float(view_w or 0)
    if image_w <= 0 or view_w <= 0:
        return 1.0
    return max(DOCS_MIN_ZOOM, min(float(max_zoom), view_w / image_w))


def _docs_signature(items, case_number) -> tuple:
    """Отпечаток списка постановлений: что и когда лежит на диске (v67, п.4).

    По нему `_refresh_docs_window` понимает, что перестраивать список не нужно,
    и не сбрасывает выбор прокурора при каждом опросе состояния дела.
    """
    marks = []
    for item in items or []:
        pages = list(item.get("pages") or [])
        newest = 0.0
        for page in pages:
            try:
                newest = max(newest, float(Path(str(page)).stat().st_mtime))
            except OSError:
                continue
        marks.append((str(item.get("caption", "")), str(item.get("folder", "")),
                      len(pages), round(newest, 3)))
    return (str(case_number or ""), tuple(marks))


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
    """


#: Сколько секунд после последнего нажатия клавиши форма считается «печатающей»
#: (v67, п.2): всё это время обновление формы откладывается.
TYPING_IDLE_SEC = 1.2


class StableComboBox(QComboBox):
    """Выпадающий список, который сообщает форме, что он открыт (v67, п.2).

    Замечание пользователя (п.2 обратной связи 66v): «Общая проблема! Обьект
    „Выпадающий список", например, в „Обстоятельства" „Этап – 1 – решение по
    обращению" при нажатии на данные обьект, выпадает список значений, который
    можно выбрать, но как я понимаю, если работает какой-либо процесс то список
    открывается и сразу закрывается».

    Причина: опрос клиента (`main.py`, 250 мс) вызывал `refresh_case` →
    `_sync_right_window` → `_refresh_facts_nodes`, а тот перестраивал список
    (`clear()` + `addItem(...)`). Перестройка модели закрывает открытый popup —
    выбрать значение было невозможно.

    Решение пользователя `defer_and_diff`: пока список открыт (или пользователь
    печатает), обновление откладывается и применяется после закрытия; список
    перестраивается только если состав пунктов реально изменился. Этот класс
    даёт форме признак «список открыт» и вызывает `on_close` после закрытия.
    """

    def __init__(self, parent=None, on_close=None):
        super().__init__(parent)
        self._popup_open = False
        self._on_popup_close = on_close

    def popup_is_open(self) -> bool:
        """Список значений сейчас раскрыт."""
        return bool(self._popup_open)

    def showPopup(self) -> None:                      # noqa: N802 (имя Qt)
        self._popup_open = True
        super().showPopup()

    def hidePopup(self) -> None:                      # noqa: N802 (имя Qt)
        was_open = self._popup_open
        self._popup_open = False
        super().hidePopup()
        if was_open and self._on_popup_close is not None:
            try:
                self._on_popup_close()
            except Exception:
                diag.exception("ui.gov.popup_closed")


class GovCasesDialog(QDialog):
    """Стартовое окно «Обращения»: список дел и их состояний (v43).

    Замечание: «хочу, чтобы при нажатии Документ → Постановление Прокурора
    открывалось стартовое окно с обращениями и их состояниями». Поэтому форма
    постановления больше не открывается «в пустое поле»: сначала список дел,
    из которого можно открыть обращение или начать новое.
    """

    def __init__(self, store, parent=None, title="", mode: str = ""):
        super().__init__(parent)
        self.store = store
        #: v80: режим списка — обращения или постановления прокурора.
        self.mode = modes.normalize(mode)
        #: Выбранное дело (None — начать новое дело).
        self.selected_case = None
        #: Пользователь попросил начать новое дело.
        self.new_requested = False
        self.setWindowTitle(str(title or "").strip()
                            or modes.text(self.mode, "cases_window_title"))
        self.setMinimumSize(720, 460)
        self.resize(820, 520)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Dialog
        )
        self.setModal(True)
        self.setStyleSheet(_dark_style())
        self._build()
        self._refresh()
        self._drag_pos = None

    # ------------------------------------------------------------------ вид
    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 14, 18, 14)
        root.setSpacing(8)
        head = QHBoxLayout()
        head.addWidget(self._title(
            modes.text(self.mode, "cases_window_title")))
        head.addStretch()
        self.count_label = QLabel("")
        self.count_label.setObjectName("Caption")
        head.addWidget(self.count_label)
        root.addLayout(head)

        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda _i: self._open_selected())
        self.list.currentRowChanged.connect(lambda _i: self._refresh_buttons())
        root.addWidget(self.list, 1)

        self.empty_label = QLabel(modes.text(self.mode, "empty_note"))
        self.empty_label.setObjectName("Caption")
        self.empty_label.setWordWrap(True)
        root.addWidget(self.empty_label)

        self.info_label = QLabel("")
        self.info_label.setObjectName("Caption")
        self.info_label.setWordWrap(True)
        root.addWidget(self.info_label)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        close_btn = QPushButton("Закрыть")
        close_btn.clicked.connect(lambda _c=False: self.reject())
        buttons.addWidget(close_btn)
        delete_btn = QPushButton("Удалить")
        # v89 (`window_names`): дело режима прокурора зовётся «Ситуация»
        # (женский род), поэтому фраза берётся из профиля режима целиком.
        delete_btn.setToolTip(
            modes.text(self.mode, "case_delete_note") or
            f"Удалить выбранное {modes.text(self.mode, 'case_word_accusative')}"
            " из списка дел")
        delete_btn.clicked.connect(lambda _c=False: self._delete_selected())
        self.delete_btn = delete_btn
        buttons.addWidget(delete_btn)
        buttons.addStretch()
        # v80, пункт 4.1: «Новое постановление» в режиме прокурора.
        new_btn = QPushButton(modes.text(self.mode, "new_case_button"))
        new_btn.clicked.connect(lambda _c=False: self._new_case())
        buttons.addWidget(new_btn)
        open_btn = QPushButton("Открыть")
        open_btn.setObjectName("Primary")
        open_btn.clicked.connect(lambda _c=False: self._open_selected())
        self.open_btn = open_btn
        buttons.addWidget(open_btn)
        root.addLayout(buttons)

    @staticmethod
    def _title(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("Title")
        return label

    # -------------------------------------------------------------- данные
    def _refresh(self) -> None:
        self.list.clear()
        rows = cases.case_rows(self.store)
        for row in rows:
            # v43.1: `QListWidget.addItem(str)` в PyQt6 возвращает None, и
            # `item.setForeground(...)` падал с AttributeError — стартовое окно
            # обращений вообще не открывалось (лог 20261108-004441-4820-baf125,
            # postanovlenie_prokuror_ui.py:198). Создаём элемент явно.
            # v67 (п.5): реквизиты из ответа ИИ — своей строкой, чтобы после
            # «Этапа 1» в списке появлялись заявитель и нарушитель, а не только
            # «заявитель не распознан» из текста обращения.
            lines = [f"{row['title']} — {row['status']}"]
            if row.get("requisites"):
                lines.append(f"    {row['requisites']}")
            lines.append(f"    {row['progress']} · обновлено {row['updated']}")
            item = QListWidgetItem("\n".join(lines))
            # состояние дела видно сразу: цвет строки = цвет состояния
            item.setForeground(QBrush(QColor(row["color"])))
            item.setData(Qt.ItemDataRole.UserRole, row["number"])
            self.list.addItem(item)
        self.count_label.setText(f"Всего: {len(rows)}")
        self.empty_label.setVisible(not rows)
        if rows:
            self.list.setCurrentRow(0)
        self._refresh_buttons()

    def reload(self) -> None:
        """Перечитать дела с диска и перерисовать список (v46).

        Нужно после корректного ответа «Проверки ИИ»: окно обращений и
        подпись выбранной строки показывали состояние на момент открытия, и
        пользователь видел «Обращение №1: Отказано (…)» — как будто программа
        зависла на старом ответе (замечание пользователя).
        """
        selected = None
        if self.list.currentRow() >= 0:
            selected = self.list.currentItem().data(Qt.ItemDataRole.UserRole)
        self._refresh()
        if selected is not None:
            for row in range(self.list.count()):
                item = self.list.item(row)
                if str(item.data(Qt.ItemDataRole.UserRole) or "") == str(selected):
                    self.list.setCurrentRow(row)
                    break
        self._refresh_buttons()
        self.list.viewport().update()

    def _refresh_buttons(self) -> None:
        has_choice = self.list.currentRow() >= 0
        for button in (getattr(self, "open_btn", None),
                       getattr(self, "delete_btn", None)):
            if button is not None:
                button.setEnabled(has_choice)
        if not has_choice:
            self.info_label.setText("")
            return
        number = self.list.currentItem().data(Qt.ItemDataRole.UserRole)
        case = self.store.load(str(number or ""))
        if case is None:
            self.info_label.setText("")
            return
        facts = "обстоятельства заполнены" if case.has_facts() else "обстоятельств пока нет"
        basis = f" · основание: {case.intake_basis}" if case.intake_basis else ""
        self.info_label.setText(
            f"{modes.case_ref(self.mode, case.number)}: "
            f"{case.status_label()} ({facts}){basis}")

    # ------------------------------------------------------------ действия
    def _current_case(self):
        row = self.list.currentRow()
        if row < 0:
            return None
        number = self.list.item(row).data(Qt.ItemDataRole.UserRole)
        return self.store.load(str(number or ""))

    def _open_selected(self) -> None:
        case = self._current_case()
        if case is None:
            self.info_label.setText("Выберите обращение в списке.")
            return
        self.selected_case = case
        self.accept()

    def _new_case(self) -> None:
        self.new_requested = True
        self.selected_case = None
        self.accept()

    def _delete_selected(self) -> None:
        case = self._current_case()
        if case is None:
            return
        confirm = QMessageBox.question(
            self, "Удалить обращение?",
            f"Удалить из списка обращение №{case.number}?\n\n"
            "Файлы постановлений в папке документов останутся на диске.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        if confirm != QMessageBox.StandardButton.Yes:
            return
        self.store.delete(case.number)
        self._refresh()

    # ------------------------------------------------- перетаскивание окна
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            child = self.childAt(event.position().toPoint())
            if not isinstance(child, QListWidget):
                self._drag_pos = (event.globalPosition().toPoint()
                                  - self.frameGeometry().topLeft())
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


class PostanovlenieProkuroraDialog(QDialog):
    """Форма постановления Прокурора: дело по обращению → этапы → PNG."""

    #: Документ сформирован: (PostanovlenieProkurora, путь к .txt-вложению, [png]).
    formed = pyqtSignal(object, str, object)
    #: Нужна проверка обращения ИИ: (текст запроса, номер дела).
    intake_requested = pyqtSignal(str, str)
    #: Заявка готова, но отправлять её нужно ПОСЛЕ перезапуска (v43.2):
    #: (запись отложенной отправки, путь к .txt заявки).
    #: v65: через этот сигнал уходит ЛЮБАЯ заявка формы — «Этап 1»,
    #: «Этап 2.N», «Этап 3», «Сформировать», «Согласовать порядок»: чат
    #: очищается перед каждым шагом (решение пользователя по выгрузке
    #: «Обращение №1.7z»), а память дела ИИ получает из файла заявки.
    restart_requested = pyqtSignal(object, str)
    #: v65 (`keep_draft`): «Повторить отправку» повторно прикрепляет сохранённые
    #: файлы после чистого диалога; текст в composer не вводится.
    resend_requested = pyqtSignal()
    #: v63: нажата «Закрыть обращение» на этапе 3: (номер дела).
    case_closed = pyqtSignal(str)
    #: v72: нажата «Собрать дело» в окне «Постановления» — main запрашивает у
    #: ИИ итоговое «Дело» (архив «По новым документам.7z», решение
    #: `after_stage3`): (дело). Автозапрос после этапа 3 идёт тем же путём.
    dossier_requested = pyqtSignal(object)
    production_start_requested = pyqtSignal(object, object, object)
    incoming_petition_requested = pyqtSignal(object, object)
    #: v99: пользователь сохранил или пропустил статическую форму материалов;
    #: заявка «Дела» не отправляется этим сигналом — нужен отдельный клик шага.
    dossier_links_answered = pyqtSignal(str, str)

    def __init__(self, cfg, base_dir=None, history=None, assets=None,
                 regulation=None, parent=None, case_store=None, case=None,
                 ask_case=True, mode: str = ""):
        super().__init__(parent)
        # v80, пункт 4.1 обратной связи: режим окна. «review» — «Рассмотреть
        # Обращение» (прежнее «Постановление Прокурора»: обращение подаёт
        # сотрудник, три этапа). «decree» — «Постановление Прокурора»:
        # надзорная деятельность, прокурор сам описывает ситуацию, обращения
        # нет, поэтому этапа решения по обращению и этапа итога нет, а цепочка
        # постановлений по существу нумеруется с единицы. Формулировки, состав
        # этапов и нумерацию даёт `gov_modes` — единый источник названий.
        self.mode = modes.normalize(mode)
        self.cfg = cfg or {}
        self.base_dir = Path(base_dir) if base_dir else Path(__file__).resolve().parent
        self.assets = assets or render.DocAssets(self.base_dir)
        self.regulation = regulation
        self.history = history or gdata.GovHistory(self.base_dir / "postanovleniya")
        self.cases = case_store or cases.GovCaseStore(
            self.base_dir / "postanovleniya", mode=self.mode)
        #: Текущее дело: «Обращение №X» или «Постановление №X» (v80).
        self.case = self._new_blank_case()
        self.case.mode = self.mode
        self.document = gdata.PostanovlenieProkurora()
        # v87 (`supervision_preamble`): документ формы помнит режим окна.
        self.document.gov_mode = str(getattr(self, "mode", "") or "")
        self.chat_txt_path = ""
        #: v50: путь к «Обращение.txt» — второе вложение заявки.
        self.appeal_txt_path = ""
        self.png_paths: list = []
        self._drag_pos = None
        # Current user-selected chain row is separate from the workflow's
        # next-unfinished node; rebuilding a completed step must not move it.
        self._selected_plan_kind = ""
        #: v67 (п.2): обновление формы откладывается, пока открыт выпадающий
        #: список или пользователь печатает; таймер применяет его позже.
        self._sync_pending = False
        self._last_edit_at = 0.0
        #: v75: карта «подпись варианта (QLabel) -> галочка» для фильтра
        #: событий: клик по тексту варианта отмечает сам вариант.
        self._clarify_label_boxes = {}
        self._sync_timer = QTimer(self)
        self._sync_timer.setSingleShot(True)
        self._sync_timer.setInterval(600)
        self._sync_timer.timeout.connect(lambda: self._apply_deferred_sync())
        #: v67 (п.4): окно «Постановления» — список найденных на диске .png,
        #: текущая страница и масштаб (0.0 = «страница целиком»).
        #: v85 (п.3, решение `node_or_substage`): узел, на котором окно
        #: «Уточнение» открыто, — по нему определяется переход и автозакрытие.
        self._clarify_opened_kind = ""
        #: v99: окно «Уточнение дела» — ручная форма подписи/URL без ИИ.
        self.dossier_links_window = None
        self._dossier_links_edit = None
        self.docs_window = None
        self._docs_items: list = []
        self._docs_page_index = 0
        self._docs_zoom = 0.0
        self._docs_current_caption = ""
        self._docs_wheel_target = None
        self._docs_signature = None
        #: v69 (решение `fit_width`): автоматический масштаб — по ширине окна;
        #: «По размеру» переключает на «страница целиком» (v67), «По ширине»
        #: возвращает режим по умолчанию.
        self._docs_fit_mode = DOCS_FIT_WIDTH
        #: v69 (решение `send_banner`): заявка уточнения в полёте — окно
        #: «Уточнение» показывает плашку ожидания и не зовёт нажать кнопку,
        #: которую прокурор только что нажал.
        self._clarify_waiting: dict = {}
        #: Ответ ИИ на проверку обращения ещё не пришёл.
        self.intake_pending = False
        #: Что отправлено и ждёт ответа ИИ («Проверка ИИ» / «Постановление»).
        #: v49: окно не закрывается, поэтому отметка живёт в самой форме.
        self.waiting_for_answer = ""
        #: Дело, открытое сразу (из стартового окна обращений, v43).
        self.initial_case = case
        #: Нужно спросить, какое обращение открыть, при первом показе (v43).
        self.ask_case_on_show = bool(ask_case) and case is None

        # v80: «Рассмотреть Обращение» / «Постановление Прокурора».
        self.setWindowTitle(modes.text(self.mode, "window_title"))
        self.setMinimumSize(1080, 720)
        self.resize(1240, 880)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Dialog
        )
        self.setModal(True)
        self.setStyleSheet(_dark_style())
        self._build()
        # v67 (п.2): следим за нажатиями клавиш — пока прокурор печатает, опрос
        # клиента не перерисовывает форму (см. `_typing_now`).
        self._watch_typing()
        self._fill_defaults()
        self._refresh_case_view()
        if self.initial_case is not None:
            self.open_case(self.initial_case)

    # ------------------------------------------------------------------ утиль

    @staticmethod
    def _clean(text) -> str:
        """Схлопнутые пробелы: подписи формы и значения ключевых слов (v49)."""
        return " ".join(str(text or "").split())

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
        field.setMinimumWidth(190)
        field.setSizePolicy(QSizePolicy.Policy.Expanding,
                            QSizePolicy.Policy.Fixed)
        field.setClearButtonEnabled(False)
        return field

    def _text_area(self, placeholder: str = "", height: int = 120) -> QPlainTextEdit:
        """Текстовое поле с переносом по словам и без «уезжания» вправо (v38)."""
        area = QPlainTextEdit()
        area.setPlaceholderText(placeholder)
        area.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        area.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setSizeAdjustPolicy(
            QAbstractScrollArea.SizeAdjustPolicy.AdjustIgnored)
        area.setMinimumWidth(220)
        area.setMinimumHeight(height)
        area.setSizePolicy(QSizePolicy.Policy.Expanding,
                           QSizePolicy.Policy.Expanding)
        return area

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
        # v84 (пункт 2 «Обратная свзяь.docx», решение пользователя
        # `case_title` = drop_prefix_both): общего слова «Постановление» перед
        # ссылкой на дело больше нет — заголовок читается как «Постановление
        # №1» в надзорном режиме и «Обращение №1» в рассмотрении обращения.
        # Замечание пользователя: «почему окно по нажатие „новое обращение“ в
        # „Постановление Прокурора“ называется „Постановление Постановление
        # №1“» — вторая надпись и была этим жёстким заголовком.
        self.case_title = self._label("", "Title")
        head.addWidget(self.case_title)
        self.chain_badge = self._label("", "Caption")
        self.chain_badge.setStyleSheet("color: #8f96bf; font-size: 11px;")
        head.addWidget(self.chain_badge)
        self.status_badge = self._label("Новое", "Caption")
        self.status_badge.setStyleSheet("color: #8f96bf; font-size: 12px; font-weight: 700;")
        head.addWidget(self.status_badge)
        head.addStretch()
        self.status = self._label("", "Caption")
        head.addWidget(self.status)
        root.addLayout(head)

        # v62 (замечание пользователя): вкладки «Постановление» и
        # «Обстоятельства» убраны — «Цепочка этапов» делает всё сама, а
        # обстоятельства живут в отдельном окне.
        self.tabs = QTabWidget()
        # v80: начальная вкладка называется по режиму. v89 (решение
        # пользователя `window_names`): она зовётся по тому, что в ней лежит —
        # «Обращение» в рассмотрении обращения и «Ситуация» в постановлении по
        # ситуации (прежнее «Постановление» спорило с постановлениями шагов,
        # которые лежат рядом в папке дела).
        self.tabs.addTab(self._build_appeal_tab(),
                         modes.text(self.mode, "tab_case"))
        # v89 (`window_names`): вкладка говорит «шагов», а не «этапов» — v88
        # (решение `flat_chain`) убрал этапы, в заголовках разделов уже «Шаг 1»
        # и «Цепочка шагов по существу».
        self.tabs.addTab(self._build_chain_tab(), "Цепочка шагов")
        self.tabs.addTab(self._build_history_tab(), "История")
        root.addWidget(self.tabs, 1)
        # v61: общие реквизиты — отдельным блоком снизу окна.
        root.addWidget(self._build_requisites())

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        close_btn = QPushButton("Закрыть")
        close_btn.clicked.connect(lambda _c=False: self.reject())
        buttons.addWidget(close_btn)
        self.cases_btn = QPushButton("Обращения")
        self.cases_btn.setToolTip(
            "Открыть список обращений и их состояний (или начать новое)")
        self.cases_btn.clicked.connect(lambda _c=False: self._open_case_dialog())
        buttons.addWidget(self.cases_btn)
        # v62: обстоятельства — отдельное окно слева, открывается/скрывается.
        self.facts_btn = QPushButton("Обстоятельства")
        self.facts_btn.setToolTip(
            f"Показать окно обстоятельств: ввод "
            f"{modes.operator_role(self.mode, 'genitive')} и ответ ИИ по "
            "каждому этапу и подэтапу")
        self.facts_btn.clicked.connect(lambda _c=False: self._toggle_facts_window())
        buttons.addWidget(self.facts_btn)
        # v67 (п.4 обратной связи 66v): «Необходимо предусмотреть кнопку в одной
        # строке с „Закрыть", „Обращения", „Обстоятельства" и справа от
        # обстоятельства кнопку с каким-нибудь названием „Постановления", в
        # котором можно будет посмотреть .png постановления по всем
        # этапам/подэтапам, которые уже сформированы». Уточнение пользователя:
        # отдельное окно, список из существующих файлов, страница целиком,
        # «Открыть папку» именно того постановления.
        self.docs_btn = QPushButton("Постановления")
        self.docs_btn.setToolTip(
            "Постановления этого обращения: .png по всем этапам и подэтапам, "
            "которые уже сформированы")
        self.docs_btn.clicked.connect(lambda _c=False: self._toggle_docs_window())
        buttons.addWidget(self.docs_btn)
        buttons.addStretch()
        # v65 (решение пользователя `keep_draft`): если ИИ не ответил — заявка
        # остаётся сохранённой, и её можно отправить ещё раз одной кнопкой, не
        # собирая документ заново. Кнопка видна только пока запись жива.
        self.resend_btn = QPushButton("Повторить отправку")
        self.resend_btn.setToolTip(
            "Отправить сохранённую заявку ещё раз: страница ИИ очистится, "
            "файлы выгрузятся заново")
        self.resend_btn.setVisible(False)
        self.resend_btn.clicked.connect(
            lambda _c=False: self.resend_requested.emit())
        buttons.addWidget(self.resend_btn)
        # v61 (замечание пользователя): главная кнопка одна и сама знает свой
        # шаг. v88 (решение `flat_chain`): название — «Шаг N» плоской цепочки,
        # а не «Этап 1 / Этап 2 / Этап 3»; первое нажатие на шаг открывает
        # раунд уточнения, следующие формируют постановление (решение
        # `clarify_on_step_press`).
        self.form_btn = QPushButton(steps.caption_of(1))
        self.form_btn.setObjectName("Primary")
        self.form_btn.setToolTip(f"{steps.caption_of(1)}: Проверка ИИ")
        self.form_btn.setEnabled(False)
        self.form_btn.clicked.connect(lambda _c=False: self._run_main_action())
        buttons.addWidget(self.form_btn)
        root.addLayout(buttons)
        # v85 (пункт 2 обратной связи, решение пользователя `retry_plus_reason`):
        # заявка ушла, ответ ИИ получен, но программа его не увидела — и дальше
        # ничего не происходило. Теперь под рядом кнопок (рядом с «Повторить
        # отправку») печатается ПРИЧИНА: какую проверку служебного разбора ответ
        # не прошёл. Заявка повторно сама не уходит.
        self.answer_reason_label = self._label("", "Caption")
        self.answer_reason_label.setWordWrap(True)
        self.answer_reason_label.setStyleSheet("color: #f59e0b; font-size: 11px;")
        self.answer_reason_label.setVisible(False)
        root.addWidget(self.answer_reason_label)

    # ------------------------------------------------ v61: реквизиты (подокно)

    def _build_requisites(self) -> QWidget:
        """Общий блок реквизитов под формой (v61, переверстан в v62).

        Замечание пользователя (v62): «„Реквизиты постановления (общие для
        этапов)" слегка налезают друг на друга, в „Кто выносит" аналогично…
        убери длинную строку про путь сохранения, оставь просто надпись
        „Сохранение" над „Папка…"». Поэтому блок собран сеткой: у каждой
        подписи своя ячейка, поля тянутся по ширине, а длинных пояснений нет.
        """
        panel = QWidget()
        panel.setObjectName("Sheet")
        grid = QGridLayout(panel)
        grid.setContentsMargins(0, 4, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(3)

        grid.addWidget(self._label("Реквизиты документа", "Section"), 0, 0, 1, 3)
        grid.addWidget(self._label("Кто выносит", "Section"), 0, 3, 1, 3)
        grid.addWidget(self._label("Сохранение", "Section"), 0, 6, 1, 2)

        # --- номер и дата
        self.fields["doc_number"] = self._input("AG-1")
        self.fields["doc_number"].setMinimumWidth(150)
        self.fields["doc_number"].setMaximumWidth(220)
        self.fields["doc_number"].textChanged.connect(self._on_doc_base_changed)
        self.fields["doc_date"] = self._input("06.11.2026")
        self.fields["doc_date"].setMaximumWidth(110)
        suggestion = QPushButton("Следующий №")
        suggestion.setFixedWidth(110)
        suggestion.setToolTip(
            "Подставить следующий предложенный общий номер дела; этапы получат суффиксы")
        suggestion.clicked.connect(lambda _c=False: self._suggest_number(force=True))
        self.doc_number_label = self._field_label("Номер")
        self.doc_number_suggestion = suggestion
        grid.addWidget(self.doc_number_label, 1, 0)
        grid.addWidget(self.fields["doc_number"], 1, 1)
        grid.addWidget(self._field_label("Дата"), 1, 2)
        grid.addWidget(self.fields["doc_date"], 1, 3)
        grid.addWidget(suggestion, 1, 4)

        # --- кто выносит
        self.fields["author_name"] = self._input("Mekyla Barbosov")
        self.fields["author_name"].setMinimumWidth(150)
        self.fields["author_rank"] = self._input(
            modes.operator_role(self.mode, "label"))
        self.fields["author_rank"].setMinimumWidth(110)
        self.fields["author_id"] = self._input("15902")
        self.fields["author_id"].setMaximumWidth(90)
        grid.addWidget(self._field_label("ФИО"), 1, 5)
        grid.addWidget(self.fields["author_name"], 1, 6)
        grid.addWidget(self._field_label("Должность"), 2, 0)
        grid.addWidget(self.fields["author_rank"], 2, 1)
        grid.addWidget(self._field_label("Удостоверение"), 2, 2)
        grid.addWidget(self.fields["author_id"], 2, 3)
        self.signature_hint = self._label("", "Caption")
        self.signature_hint.setWordWrap(True)
        grid.addWidget(self.signature_hint, 3, 0, 1, 5)
        self.fields["author_name"].textChanged.connect(
            lambda text: self.signature_hint.setText(
                f"Подпись в документе: {pdata.initials_signature(text) or '—'}"))

        # --- папка сохранения: только подпись «Сохранение» и кнопки
        folder_row = QHBoxLayout()
        folder_row.setSpacing(6)
        choose_folder = QPushButton("Папка…")
        choose_folder.setToolTip("Папка, куда сохраняются документы дела")
        choose_folder.clicked.connect(lambda _c=False: self._choose_folder())
        open_folder = QPushButton("Открыть")
        open_folder.clicked.connect(lambda _c=False: self._open_folder())
        folder_row.addWidget(choose_folder)
        folder_row.addWidget(open_folder)
        grid.addLayout(folder_row, 1, 6, 1, 2)
        self.folder_label = self._label("", "Caption")
        self.folder_label.setWordWrap(True)
        self.folder_label.setVisible(False)
        grid.addWidget(self.folder_label, 2, 6, 1, 2)

        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(6, 2)
        return panel

    def _refresh_main_action(self) -> None:
        """Подпись и доступность главной кнопки по текущему этапу (v61, v68).

        v84 (пункт 2 «Обратная свзяь.docx», решение пользователя `wait_state`
        = remove_everywhere): СОСТОЯНИЯ «ЖДЁМ ОТВЕТ ИИ» У КНОПКИ БОЛЬШЕ НЕТ —
        ни в надзорном режиме, ни в рассмотрении обращения. Замечание
        пользователя: «В „Постановление прокурора №1“ кнопка „Этап X“
        постоянно принимала значение „Ждем ответ ИИ“ и не нажималась, поэтому
        я не мог сформировать „Дело“. Убери данное состояние „Ждем ответ ИИ“,
        сделай логику цепочки как в „Рассмотреть Обращение“». Кнопка всегда
        показывает СВОЙ ЭТАП и нажимаема по состоянию узла, а ожидание ответа
        видно в строке статуса и в подсказке кнопки. От повторной отправки
        защищает очередь `pending_send`: заявка той же цели с тем же текстом
        возвращается как «duplicate» и второй раз в чат не уходит.

        Причина дефекта: состояние ставил `_mark_request_sent`, а снимал
        только `note_answer_received`. Ответ уточнения приходит через
        `main._apply_gov_clarify → refresh_case`, где отметка сбрасывалась
        лишь при `waiting_for_answer == "Проверка ИИ"`, — и после первого
        раунда уточнения кнопка оставалась «Ждём ответ ИИ» до конца сессии
        (выгрузка «Постановление_84.7z», 02:04:45 — конец). Постановления
        дальше уходили второй кнопкой «Сформировать», а у «Дела» такой кнопки
        нет, поэтому дело собрать не удалось.
        """
        if not hasattr(self, "form_btn"):
            return
        # v62: подпись кнопки — активный узел («Этап 1» → «Этап 2.1» →
        # «Этап 3»), доступность решает состояние этого узла.
        # v68 (решение пользователя `optional`): у адаптивного дела после
        # документа подэтапа («2.N-1») главный шаг — слой уточнения, и подпись
        # становится «Этап 2.N-2 (уточнение)». Порядок и блокировки v67 при
        # этом не меняются: уточнение можно пропустить одной кнопкой
        # («Пропустить уточнение» здесь или «Достаточно» в окне), и тогда
        # кнопка снова зовёт следующий подэтап.
        clarify = ogp_stages.clarify_target(self.case)
        caption = (ogp_stages.clarify_caption(self.case) if clarify
                   else ogp_stages.node_caption(self.case))
        kind = self._active_node_kind()
        node = ogp_stages.node_state(self.case, kind)
        # v70 (решение пользователя `close_and_dedupe`): после документа
        # этапа 3 главная кнопка называется «Закрыть обращение» и доступна —
        # узел «3» уже собран, поэтому `can_run` у него False, а действие
        # (закрытие дела) всё равно должно быть выполнимым.
        # v83 (`decree_wording`): надпись закрытия даёт режим — в
        # постановлении прокурора это «Закрыть постановление».
        closing = (not clarify) and caption == ogp_stages.close_caption(self.case)
        # v76 (решение пользователя `stage4_manual`): «Дело» — четвёртый этап.
        # Главная кнопка отправляет заявку итогового дела — то же действие, что
        # кнопка «Собрать дело» в окне «Постановления» (решение `badge_only`:
        # обе кнопки остаются, действие одно).
        # v88 (`flat_chain`, `ai_decides_final_step`): «Дело» — ПОСЛЕДНИЙ ШАГ
        # цепочки, и его подпись содержит номер («Шаг 8 — Дело»), поэтому шаг
        # определяется признаком `ogp_stages.dossier_step`, а не сравнением
        # подписей.
        dossier_step = (not clarify) and ogp_stages.dossier_step(self.case)
        if clarify:
            hint = ogp_stages.clarify_hint(self.case)
        elif dossier_step:
            hint = ("Последний шаг — итоговое «Дело»: заявка уходит в ИИ, "
                    "дело печатается страницами PNG, рядом ложится страница "
                    "HTML. " + ogp_stages.close_caption(self.case)
                    + " можно после этого")
        elif closing:
            closed = str(getattr(self.case, "status", "") or "") == "closed"
            word = modes.text(self.mode, "case_word") or "Обращение"
            if closed:
                # v89 (`window_names`): «Обращение уже закрыто…» и «Ситуация
                # уже закрыта…» — фраза из профиля режима (род слова дела
                # в режимах разный).
                note = modes.text(self.mode, "case_closed_note")
                when = str(getattr(self.case, "closed_at", "") or "")
                hint = (note.format(closed_at=when) if note else
                        f"{word} уже закрыто как отработанное " + when)
            elif modes.is_decree(self.mode):
                # v83 (`decree_wording`): этапа 3 в надзорном режиме нет.
                hint = ("Цепочка постановлений по существу пройдена и итоговое "
                        "дело собрано: закрыть дело (помечается отработанным, "
                        "браузер перезагружается с чистым чатом)")
            else:
                hint = ("Предпоследний и последний шаги выполнены: закрыть "
                        "обращение (дело помечается отработанным, браузер "
                        "перезагружается с чистым чатом)")
        else:
            hint = node.get("hint", "")
        # v84 (`wait_state`): заявка в полёте — подпись кнопки НЕ меняется,
        # ожидание добавляется в подсказку и в строку статуса.
        waiting = str(getattr(self, "waiting_for_answer", "") or "").strip()
        if waiting:
            hint = ((hint + " " if hint else "")
                    + f"Заявка «{waiting}» отправлена в ИИ — ждём ответ: окно "
                      "обновится само. Кнопка остаётся на своём этапе, а "
                      "повторный клик не дублирует запрос (очередь отбрасывает "
                      "такую же заявку).")
        self.form_btn.setText(caption)
        self.form_btn.setToolTip(hint or caption)
        self.form_btn.setEnabled(bool(clarify) or closing or dossier_step
                                 or bool(node.get("can_run")))
        if hasattr(self, "chain_badge"):
            self.chain_badge.setText(ogp_stages.overall_badge(self.case))
        # v72: кнопки итогового дела в окне «Постановления» живут по состоянию
        # дела: «Страница дела» — когда HTML напечатан, «Собрать дело» — когда
        # этап 3 пройден, а дело ещё не собрано (`case.dossier_due`).
        dossier = getattr(self.case, "dossier", None) or {}
        if hasattr(self, "docs_dossier_btn"):
            self.docs_dossier_btn.setEnabled(bool(str(dossier.get("html") or "")))
        if hasattr(self, "docs_dossier_build_btn"):
            self.docs_dossier_build_btn.setEnabled(
                bool(self.case) and bool(getattr(self.case, "dossier_due", None))
                and self.case.dossier_due())

    def _active_node_kind(self) -> str:
        """Активный узел цепочки: «1», «2.N» или «3» (v62)."""
        # v82 (`decree_flow`): в режиме постановления прокурора этапа
        # обращения нет — `outcome` пустой всегда, и прежняя ветка вечно
        # возвращала «1». Как только цепочка получена, активен её первый
        # подэтап (узел «2.1», на экране «Этап 1.1»).
        if modes.is_decree(self.mode):
            number = int(self.case.next_work_step() or 0)
            if number:
                return f"2.{number}"
            return "1"
        state = ogp_stages.stage1_from_outcome(self.case.outcome)
        if not state or ogp_stages.stage1_closes(state):
            return "1"
        number = int(self.case.next_work_step() or 0)
        if number:
            return f"2.{number}"
        # v66: обращение принято, а цепочки нет. Раньше возвращался «3», и
        # подсказка говорила про этап 3, которого по делу нет: без цепочки
        # этап 3 не наступает. Возвращаем «1» — его кнопка запрашивает
        # цепочки повторно (согласовано с подписью кнопки в `node_caption`).
        if not (self.case.work_chains or self.case.work_plan):
            return "1"
        return "3"

    def _ensure_as_authority_preflight(self, kind: str) -> bool:
        """Require an explicit operator role/authority decision for AS work."""
        parsed = ogp_stages.parse_node(kind)
        if not parsed or parsed.get("etap") != 2:
            return True
        step_number = int(parsed.get("step") or 0)
        step = next((row for row in self.case.current_plan()
                     if int(row.get("n") or 0) == step_number), {})
        if str(step.get("kind") or "") != "as":
            return True
        if self.case.as_authority_preflight():
            return True
        role, accepted = QInputDialog.getText(
            self, "AS: полномочия",
            "Укажите вашу должность/роль при принятии решения по ордеру AS:")
        role = str(role or "").strip()
        if not accepted or not role:
            self.status.setText("Действие AS отменено: роль уполномоченного лица не указана.")
            return False
        answer = QMessageBox.question(
            self, "AS: проверка полномочий",
            f"Роль: {role}. Вы лично уполномочены выдать/авторизовать ордер AS?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No |
            QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel)
        if answer == QMessageBox.StandardButton.Cancel:
            return False
        authorized = answer == QMessageBox.StandardButton.Yes
        recipient = ""
        if not authorized:
            recipient, accepted = QInputDialog.getText(
                self, "AS: направление на авторизацию",
                "Укажите должность/получателя, которому следует направить запрос:")
            recipient = str(recipient or "").strip()
            if not accepted or not recipient:
                self.status.setText(
                    "Действие AS отменено: для запроса авторизации нужен получатель.")
                return False
        if not self.case.record_as_authority_preflight(role, authorized, recipient):
            self.status.setText("Действие AS отменено: проверка полномочий не сохранена.")
            return False
        self.cases.save(self.case)
        self.status.setText(
            "AS: полномочия подтверждены; будет подготовлен акт авторизации." if authorized
            else f"AS: полномочия не подтверждены; запрос адресуется {recipient}.")
        return True

    def _run_main_action(self) -> None:
        """Главная кнопка: ОДИН запрос к ИИ по активному узлу (v62, v67).

        v67 (п.3 обратной связи 66v, решение пользователя `one_call`): кнопка
        «Этап N» сразу отправляет заявку «ЗАЯВКА НА ПОСТАНОВЛЕНИЕ ПО ОБРАЩЕНИЮ
        … (этап N) — ДОКУМЕНТ» — память дела, ввод прокурора, обстоятельства,
        «УЖЕ ВЫНЕСЕНО / ОСТАЛОСЬ ПО ПЛАНУ» и номер постановления. Ответ
        сохраняется в узел и ИЗ НЕГО печатается PNG: один номер, одна запись в
        «Истории», одна папка версии.

        Раньше кнопка отправляла заявку на ОТВЕТ узла, а следом клиент сам
        ставил в очередь авто-заявку документа — узел собирался дважды. В
        выгрузке «Постановление_66v.7z» это 12 `gov.rendered` на 6 узлов и 15
        снимков истории, причём второй (худший) ответ затирал первый: узел 2.2
        — 1 страница вместо 2, «Marcus Nomad» вместо «Jonathan Raine».

        Этап 1 работает как прежде: сначала «ПРОВЕРКА ОБРАЩЕНИЯ» с вариантами
        цепочек, затем постановление этапа 1 автоматической заявкой.
        """
        self._collect_case()
        if not self._ensure_as_authority_preflight(self._active_node_kind()):
            return
        # v70 (решение пользователя `close_and_dedupe`): этап 3 выполнен —
        # главная кнопка закрывает обращение. Отдельная кнопка «Закрыть
        # обращение» внизу формы убрана: действие одно и живёт на главной
        # кнопке. В выгрузке «Постановление_69-2.7z» клик по «Этап 3» после
        # итога отправлял заявку ещё раз — документ 0001-6 собран дважды
        # (09:03:57 и 09:05:00, `gov.rendered` ×2 для узла 3).
        if (not ogp_stages.clarify_target(self.case)
                and ogp_stages.node_caption(self.case)
                == ogp_stages.close_caption(self.case)):
            if str(getattr(self.case, "status", "") or "") == "closed":
                self.status.setText(
                    f"{self._case_ref()} уже закрыто как "
                    f"отработанное ({self.case.closed_at})")
                return
            # v76 (решение пользователя `warn_block`): «пока дело не
            # сформировано не закрывать обращение». Кнопка и так становится
            # «Закрыть обращение» только после напечатанного дела (или после
            # постановления этапа 1 с отказом/переадресацией — решение
            # `always_except_refuse`), а это страховка от иного пути к закрытию.
            blocked = ogp_stages.close_blocked(self.case)
            if blocked:
                diag.event("ui.gov.close_blocked", reason=blocked,
                           case=str(self.case.number))
                QMessageBox.information(
                    self, ogp_stages.close_caption(self.case),
                    f"{self._case_ref()} нельзя закрыть: {blocked}."
                    "\n\nСначала соберите итоговое дело — последний шаг "
                    "цепочки «Дело».")
                return
            self._close_case_requested()
            return
        # v76 (решения пользователя `stage4_manual` и `clarify_first`):
        # четвёртый этап — «Дело». Слой уточнения этапа 3 проверяется ниже и
        # идёт ПЕРЕД «Делом»: порядок «уточнение → Дело → закрыть обращение».
        # v88 (решения `flat_chain` и `ai_decides_final_step`): подпись
        # последнего шага несёт его сквозной номер («Шаг 8 — Дело»), поэтому
        # ветка сверяется не с подписью кнопки, а с признаком шага.
        if (not ogp_stages.clarify_target(self.case)
                and ogp_stages.dossier_step(self.case)):
            self._dossier_build_requested()
            return
        # Hard gate for every IB investigative/document step: two explicit
        # positive preflight results for this exact node are required. A
        # negative/unknown result may only lead to the constrained clarification
        # request; it cannot fall through to intake, chain generation, or a
        # document request.
        if modes.is_ib(self.mode):
            ib_kind = str(self._active_node_kind() or "1")
            # Regulation/competence are checked once, before the first IB
            # clarification. Their result is shown to the operator; it does
            # not suppress the clarification window or repeat on each later
            # step. Every later act remains constrained by its own legal basis.
            if (ib_kind == "1" and
                    not cases.ib_clarify_preflight_complete(self.case, ib_kind)):
                same_node = (str(self.case.ib_preflight_node or "").strip()
                             == ib_kind)
                phase = ("competence" if same_node
                         and self.case.ib_preflight_regulation else "regulation")
                self._send_ib_clarify_preflight(ib_kind, phase)
                return
        # v68: слой уточнения — главный шаг адаптивного дела после документа
        # подэтапа (решение пользователя `optional`: слой не обязателен,
        # «Пропустить уточнение» возвращает прежний ход цепочки).
        clarify = ogp_stages.clarify_target(self.case)
        if clarify:
            # v72: заявка этого раунда уже в полёте — второй клик по главной
            # кнопке не должен дублировать запрос (окно «Уточнение» в это время
            # показывает анимированное ожидание).
            if self._clarify_waiting_for(clarify):
                self.status.setText(
                    f"Заявка уточнения {clarify} уже отправлена — ждём ответ "
                    "ИИ (окно «Уточнение» показывает ожидание)")
                return
            # IB appeal step 1: the current question must be answered in the
            # clarification window; pressing the main step button again must
            # not silently issue an empty request that merely repeats it.
            if (modes.is_ib_appeal(self.mode) and str(clarify) == "1"
                    and cases.ib_clarify_has_unanswered_questions(
                        self.case, clarify)):
                self.show_clarify(clarify)
                self.status.setText(
                    "Сначала ответьте на текущий вопрос маршрута в окне "
                    "«Уточнение». Для явной повторной отправки используйте "
                    "«Повторить уточнение».")
                diag.event("ui.ib.clarify.duplicate_blocked", node=clarify,
                           case=str(self.case.number))
                return
            self._send_clarify_request(clarify)
            return
        kind = self._active_node_kind()
        if kind == "1":
            self._intake_check()
            return
        # v63 (ответ пользователя о коллизиях): этап 3 — итог по выводам этапа 2.
        # Если ИИ по какому-то шагу ответил отрицательно (нарушение не
        # подтверждено), итог всё равно можно вынести, но прокурор должен
        # видеть основание: «отказать» по шагу — это не «завершить производство».
        if str(kind) == "3":
            negative = ogp_stages.negative_steps(self.case)
            if negative:
                answer = QMessageBox.question(
                    self, "Этап 3 при отрицательном итоге",
                    "По шагам " + ", ".join("2." + str(n) for n in negative)
                    + " ИИ ответил отрицательно (нарушение не подтверждено).\n\n"
                    "Итог этапа 3 будет опираться на эти выводы: выбирайте вид "
                    "завершения соответственно. Продолжить?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.Yes)
                if answer != QMessageBox.StandardButton.Yes:
                    return
        # v67 (п.3): один запрос — заявка на документ узла. Её ответ и есть
        # ответ узла: он пишется в поле 2 «Обстоятельств» и печатается в PNG.
        # v87 (`request_name_mode_number`), v88 (`flat_chain`): имя файла
        # заявки — в нумерации окна, а окно показывает плоскую цепочку шагов
        # («Заявка (Шаг 2).txt» в папке «Шаг 2 — возбуждение УД»).
        shown = steps.caption_by_case(self.case, kind) or steps.SITUATION_WORD
        self._send_node_document(kind, request_name=f"Заявка ({shown}).txt")

    # ------------------------------------------- v62: пересборка выбранного узла

    def _save_node_document(self, kind) -> None:
        """«Пересобрать»: повторная заявка на документ выбранного узла.

        v67 (п.3, решение `one_call`): это ТОТ ЖЕ единственный запрос, что и
        кнопка «Этап N» (`_send_node_document`), — отличаются только имя файла
        заявки и подпись в форме. Кнопка нужна, чтобы повторить сбор, не
        проходя этап заново (критерий 4 приёмки: явный ручной повтор).
        """
        self._send_node_document(kind, request_name="Заявка (Пересобрать).txt",
                                 title_prefix="Пересобрать")

    def _send_node_document(self, kind, request_name: str,
                            title_prefix: str = "") -> None:
        """Заявка на ДОКУМЕНТ узла уходит в чат ИИ — один запрос (v64, v67).

        Решение пользователя по выгрузке `этап-1 — принятие.7z`: «по нажатию
        „Сформировать“ ДЛЯ ВСЕХ ЭТАПОВ данные отправляются в ИИ и по ответу ты
        уже формируешь .png постановление… в чат с ИИ должна попасть
        информация из полей „Что стало известно“ + „Ответ ИИ“ от Этап 1,
        Этап 2.1, Этап 2.2 (если есть)», и «желательно всю информацию в .txt
        файле, прямой текст по минимуму».

        Поэтому кнопка больше не печатает PNG из сохранённого ответа: она
        готовит заявку (`gov_case.node_document_request`) как `.txt`-вложение;
        legacy-короткая реплика переносится внутрь файла, composer пуст. PNG
        печатает ответ ИИ (`main._apply_gov_answer`), он же заменяет поле 2 «Ответ ИИ».

        v65 (решение пользователя по выгрузке «Обращение №1.7z»): страница ИИ
        очищается ПЕРЕД отправкой, как и на «Этап N». Память дела ИИ получает
        из файла заявки, а не из истории переписки; на чистой странице ровно
        один ответ, и клиент не разбирает прошлый шаг вместо текущего.
        """
        kind = str(kind or "").strip()
        request_name = str(request_name or "Заявка (Сформировать).txt")
        if not self._ensure_as_authority_preflight(kind):
            return
        if not str(self.case.appeal_raw or "").strip():
            QMessageBox.information(self, "Обращение",
                                    "Вставьте текст обращения целиком.")
            return
        state = ogp_stages.node_state(self.case, kind)
        if not state.get("can_run"):
            QMessageBox.information(self, "Пересобрать", state.get("hint", "")
                                    or "Этот этап ещё нельзя выносить.")
            return
        if kind.startswith("2."):
            step_number = int(kind.split(".")[-1] or 0)
            step_info = next((row for row in self.case.current_plan()
                              if int(row.get("n") or 0) == step_number), {})
            if step_info.get("kind") == "production_branch":
                QMessageBox.information(
                    self, "Отдельное производство",
                    "Этот шаг открывает связанную уголовную/административную "
                    "ветвь и не является постановлением исходного обращения. "
                    "Используйте кнопку начала производства.")
                return
            if (modes.is_ib_appeal(self.mode) and step_info
                    and not ogp_stages.step_requires_document(step_info)):
                self.case.mark_work_step(
                    step_number, note="Формальный шаг выполнен без документа")
                self.cases.save(self.case)
                self._refresh_case_view()
                self.status.setText(
                    f"Шаг {step_number} отмечен выполненным без постановления; "
                    "заявка ИИ не отправлялась.")
                return
        if kind.startswith("2."):
            self.case.work_step = int(kind.split(".")[-1] or 0)
        stage_kind = cases.stage_kind_for_node(kind)
        stage_index = self.case.stage_number(stage_kind)
        step_number = int(kind.split(".")[-1]) if kind.startswith("2.") else 0
        doc = self._collect(kind)
        # v83 (`decree_wording`), v88 (`flat_chain`): «Шаг 2 · Постановление
        # №1» — подпись читается в форме и в «Повторить отправку».
        title = steps.caption_by_case(self.case, kind) or kind
        caption = f"{title_prefix} · {title}" if title_prefix else title
        try:
            folder = cases.node_folder(
                self._documents_root(), self.case, kind,
                doc_type=doc.get("doc_type"), doc_number=doc.get("doc_number"))
            # v111: reserve a criminal-file number before either document or
            # clarification requests, so the AI receives the exact value.
            self.cases.reserve_criminal_case_number_if_needed(self.case)
            # v91 (решение `dja_number_registry`): номер делопроизводства
            # итогового дела назначается ДО сборки заявки, чтобы строка номера
            # попала в заявку и ИИ не спрашивал его у прокурора.
            cases.reserve_dossier_number_for(
                self.cases, self.case, kind, self._prosecutor_name())
            request_text = cases.node_document_request(
                self.case, kind, self._prosecutor_name())
            request_path = folder / request_name
            request_path.write_text(request_text, encoding="utf-8")
            # Документ этапа — рядом с заявкой: по нему main.py восстановит
            # этап, номер дела и вид решения, когда придёт ответ ИИ.
            (folder / "Заявка-поля.json").write_text(
                json.dumps({"поля": doc.to_dict()}, ensure_ascii=False, indent=2),
                encoding="utf-8")
            appeal_path = ai_request.write_appeal_file(
                folder, str(self.case.appeal_raw or ""), mode=self.mode)
            self.chat_txt_path = str(request_path)
            self.appeal_txt_path = str(appeal_path)
            self.png_paths = []
            self.cases.save(self.case)
            record = pending_send.build_record(
                kind="document",
                request_text=request_text,
                message_text=ai_request.document_message(
                    request_path.name, appeal_path.name, mode=self.mode),
                appeal_path=str(appeal_path),
                appeal_text=str(self.case.appeal_raw or ""),
                source_path=str(request_path),
                case_number=str(self.case.number),
                stage_kind=stage_kind,
                stage_index=stage_index,
                doc_type=doc.get("doc_type"),
                document_kind="gov",
                mode=self.mode,
                # v100: режим этой формы задаёт общий Government-файл и
                # только собственную инструкцию функции на всех этапах.
                section=(instructions.SECTION_IB if modes.is_ib(self.mode)
                         else instructions.SECTION_GOVERNMENT),
                node_kind=kind,
                title=f"{caption} · {self._case_ref()}")
            mode, record = pending_send.enqueue(self._documents_root(), record)
        except Exception as exc:
            diag.exception("ui.gov.form_document.pending")
            QMessageBox.warning(self, "Ошибка",
                                f"Не удалось отправить заявку: {exc}")
            return
        self.history.save(doc, draft=True)
        self._refresh_history()
        if mode != "saved":
            # v76 (решение пользователя `queue_fix`): заявка в очереди — чат
            # занят другой заявкой. Ни `formed`, ни `restart_requested` не
            # отправляем: `_on_document_formed` сбросил бы состояние чужой
            # заявки в полёте и начал выгрузку в текущую страницу. Когда ответ
            # придёт, очередь поднимется (`main._drain_pending_queue`), и эта
            # заявка уйдёт в чистый чат тем же путём, что автозапрос узла.
            self._note_deferred(record, mode, "ui.gov.form_document.deferred")
            return
        self.formed.emit(doc, self.chat_txt_path, self.png_paths)
        # v65: как и «Этап N» — заявка на документ уходит в чистый диалог
        # (решение пользователя: «не оставлять браузер для памяти, а
        # очищать»). Память дела — в файле заявки.
        self.restart_requested.emit(record, str(self.chat_txt_path))
        self._mark_request_sent(caption)

    def _close_case_requested(self) -> None:
        """«Закрыть обращение» на этапе 3: дело отработано (v63).

        Пользователь: «в конце предусмотреть кнопку „Закрыть обращение“ на
        Этапе 3, по нажатию обращение закрывается и помечается как
        отработанное, и браузер перезагружается».

        Документ при этом не печатается: .png на каждом узле делает своя
        кнопка «Сформировать». Здесь только состояние дела и чистый чат.
        """
        # v63 (решение пользователя): закрывать можно в любой момент, но если
        # шаги цепочки не вынесены — сначала вопрос, а не тихий отказ.
        # v83 (`decree_wording`): слова вопроса и причина закрытия берутся из
        # профиля режима — в постановлении прокурора нет ни обращения, ни
        # этапа 3, ни «папки обращения» (материал лежит в «Постановление
        # прокурора №N»).
        decree = modes.is_decree(self.mode)
        title = ogp_stages.close_caption(self.case) + "?"
        where = (f"по постановлению №{self.case.number}" if decree else
                 f"по обращению №{self.case.number}")
        folder = (f"в папке постановления {modes.operator_role(self.mode, 'genitive')}"
                  if decree and not modes.is_ib(self.mode) else
                  ("в папке постановления IB" if modes.is_ib(self.mode)
                   else "в папке обращения"))
        warning = ogp_stages.close_reason(self.case)
        if warning:
            confirm = QMessageBox.question(
                self, title,
                f"Не всё {where} отработано: {warning}.\n\n"
                "Закрыть всё равно? Дело будет помечено как отработанное, "
                "браузер перезагрузится с чистым чатом. Документы останутся "
                f"{folder}.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
        else:
            confirm = QMessageBox.question(
                self, title,
                f"{self._case_ref()} будет помечено как отработанное, "
                "браузер перезагрузится с чистым чатом.\n\n"
                f"Документы дела останутся {folder}.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes)
        if confirm != QMessageBox.StandardButton.Yes:
            return
        self.case.close_work(
            reason=("цепочка постановлений пройдена, итоговое дело собрано"
                    if decree else "этап 3 выполнен"),
            when=datetime.now().strftime("%d.%m.%Y %H:%M"))
        self.cases.save(self.case)
        self._refresh_case_view()
        self.status.setText(
            f"{self._case_ref()} закрыто — отработано")
        self.case_closed.emit(str(self.case.number))

    def _save_current_step(self) -> None:
        # Rebuild exactly the selected row. Do not follow `next_work_step()`:
        # it advances automatically after a successful answer, while the user
        # may still be correcting the previously selected document.
        item = self.plan_list.currentItem() if hasattr(self, "plan_list") else None
        selected_kind = self._selected_plan_kind or (
            str(item.data(Qt.ItemDataRole.UserRole) or "")
            if item is not None else "")
        fallback = int(self.case.work_step or self.case.next_work_step() or 0)
        kind = ogp_stages.selected_document_node(selected_kind, fallback)
        if kind:
            self._save_node_document(kind)

    # --------------------------------------------------------- вкладка «Обращение»

    def _build_appeal_tab(self) -> QWidget:
        page = QWidget()
        page.setObjectName("Sheet")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        top = QHBoxLayout()
        top.setSpacing(6)
        top.addWidget(self._field_label(
            modes.text(self.mode, "case_field_label")))
        self.fields = {}
        self.texts = {}
        self.fields["case_number"] = self._input("1")
        self.fields["case_number"].setMaximumWidth(90)
        top.addWidget(self.fields["case_number"])
        top.addWidget(self._field_label("Номер с форума"))
        self.fields["appeal_number"] = self._input("б/н")
        self.fields["appeal_number"].setMaximumWidth(140)
        top.addWidget(self.fields["appeal_number"])
        top.addStretch()
        # v61: главная кнопка формы — «Этап 1 / Этап 2 / Этап 3» внизу окна.
        # Эта кнопка остаётся отдельной: ею можно ПЕРЕпроверить обращение,
        # не сбивая цепочку этапа 2 (замечание пользователя: «с возможностью
        # вернуться на 1 этап»).
        # v88 (решение `flat_chain`): возврат — на ШАГ 1 плоской цепочки.
        self.intake_btn = QPushButton(
            modes.text(self.mode, "intake_action_label",
                       f"Вернуться на {steps.caption_of(1).lower()}"))
        self.intake_btn.setToolTip(
            modes.text(self.mode, "intake_action_tooltip",
                       "Повторно проверить материал и вернуться к первому шагу."))
        self.intake_btn.clicked.connect(lambda _c=False: self._intake_check())
        top.addWidget(self.intake_btn)
        layout.addLayout(top)

        # v80, пункт 4.1: вместо «Обращение (вставить целиком)» — «Описание
        # ситуации»: прокурор описывает то, что установил сам.
        layout.addWidget(self._label(
            modes.text(self.mode, "situation_label"), "Section"))
        self.texts["appeal_raw"] = self._text_area()
        self.texts["appeal_raw"].setPlaceholderText(
            "От: гражданина штата Сан-Андреас Mark Skywalker\n"
            "В: Уважаемый Офис Генерального Прокурора штата Сан-Андреас\n"
            "1. Данные о заявителе: Mark Skywalker 152306\n"
            "2. Предмет обращения: …\n"
            "3. Сведения о нарушителе: Kyria Suspectzx 8332\n"
            "4. Дата и время события: 27.10 00:40\n"
            "5. Подробное описание ситуации: …\n"
            "8. Доказательства правонарушения: тайм-код 00:04 … 02:09 …")
        if modes.is_decree(self.mode) or modes.is_ib(self.mode):
            self.texts["appeal_raw"].setPlaceholderText(
                modes.text(self.mode, "situation_placeholder"))
        self.texts["appeal_raw"].textChanged.connect(self._on_appeal_changed)
        self.texts["appeal_raw"].textChanged.connect(self._refresh_ooc_hint)
        layout.addWidget(self.texts["appeal_raw"], 1)

        self.appeal_hint = self._label("", "Caption")
        self.appeal_hint.setWordWrap(True)
        layout.addWidget(self.appeal_hint)

        self.intake_hint = self._label("", "Caption")
        self.intake_hint.setWordWrap(True)
        self.intake_hint.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.intake_hint)

        row = QHBoxLayout()
        row.setSpacing(6)
        self.accept_btn = QPushButton("Принять всё равно")
        self.accept_btn.setToolTip(
            f"{modes.operator_role(self.mode, 'label')} не согласен с отказом ИИ: "
            "принять обращение к производству")
        self.accept_btn.clicked.connect(lambda _c=False: self._force_accept())
        row.addWidget(self.accept_btn)
        self.recheck_btn = QPushButton(
            modes.text(self.mode, "recheck_action_label", "Проверить ещё раз"))
        self.recheck_btn.setToolTip(
            modes.text(self.mode, "recheck_action_tooltip",
                       "Отправить ИИ повторную проверку текущего материала."))
        self.recheck_btn.clicked.connect(lambda _c=False: self._intake_recheck())
        row.addWidget(self.recheck_btn)
        self.recheck_count = self._label("", "Caption")
        row.addWidget(self.recheck_count)
        if not bool(modes.profile(self.mode).get("manual_accept_available", False)):
            # Manual override «Принять всё равно» belongs only to Government
            # appeal review. Decree and both IB routes must not expose an OGP
            # acceptance override; IB has its own preliminary assessment and
            # an explicit route state.
            self.accept_btn.hide()
        if modes.is_decree(self.mode):
            # В режиме ситуации нет обращения для повторной проверки;
            # продолжение идёт кнопкой «Взять ситуацию в работу».
            self.recheck_btn.hide()
            self.recheck_count.hide()
        # v90 (`add_take_in_work`): свой ход вперёд у постановления по
        # ситуации — кнопка отправляет заявку раунда 2 узла «Описание
        # ситуации», то есть берёт ситуацию в работу и спрашивает у ИИ
        # варианты цепочки постановлений. Раунд уточнений не тратится, приём
        # обращения в дело не пишется.
        self.take_work_btn = QPushButton("Взять ситуацию в работу")
        self.take_work_btn.setToolTip(
            "Ситуация берётся в работу: отправить ИИ заявку цепочки "
            "постановлений (раунд 2 узла «Описание ситуации»)")
        self.take_work_btn.clicked.connect(
            lambda _c=False: self._take_in_work())
        row.addWidget(self.take_work_btn)
        if not modes.is_decree(self.mode):
            # В рассмотрении обращения ситуации прокурора нет: ход узла «1»
            # там прежний — проверка обращения.
            self.take_work_btn.hide()
        row.addStretch()
        self.ooc_hint = self._label("", "Caption")
        self.ooc_hint.setWordWrap(True)
        row.addWidget(self.ooc_hint)
        layout.addLayout(row)
        return page

    # ------------------------------------------------ v62: вкладка «Цепочка этапов»

    def _build_chain_tab(self) -> QWidget:
        """Три этапа обращения: этап 1, подэтапы этапа 2, этап 3 (v62).

        Замечание пользователя: «„Цепочка этапов“ должна исполнять функционал
        „Постановление“ — там три этапа по новому ТЗ». Поэтому здесь:
        * этап 1 — три состояния (принятие / отказ / переадресация);
        * этап 2 — до трёх вариантов цепочки от ИИ; активный вариант
          раскладывается подэтапами 2.1, 2.2 …; подэтапы идут строго по
          порядку, порядок можно править вручную и согласовать с ИИ;
        * этап 3 — итог: вид завершения выбирает ИИ по смыслу всех этапов.
        Кнопка этапа одна (внизу окна) и называется по активному узлу;
        .png печатает отдельная кнопка «Сформировать» у каждого блока, а
        индикатор показывает, сформировано постановление или нет.
        """
        page = QWidget()
        page.setObjectName("Sheet")
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        body = QWidget()
        body.setObjectName("Sheet")
        layout = QVBoxLayout(body)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        self.chain_hint = self._label("", "Caption")
        self.chain_hint.setWordWrap(True)
        layout.addWidget(self.chain_hint)

        # ---------------------------------------------------------- шаг 1
        # v80: заголовки разделов брал `gov_modes`; v88 (решение пользователя
        # `flat_chain`) — заголовки говорит `gov_steps`: раздел называется
        # шагом, а не «Этапом 1 / Этапом 2 / Этапом 3».
        self.stage1_title = self._label(
            steps.section_title(self.mode, "intake"), "Section")
        layout.addWidget(self.stage1_title)
        stage1 = QHBoxLayout()
        stage1.setSpacing(6)
        self.stage1_buttons = {}
        for state in ogp_stages.STAGE1_STATES:
            button = QPushButton(ogp_stages.stage1_label(state))
            button.setToolTip(ogp_stages.STAGE1_HINTS.get(state, ""))
            button.clicked.connect(
                lambda _c=False, value=state: self._set_stage1(value))
            self.stage1_buttons[state] = button
            stage1.addWidget(button)
        stage1.addStretch()
        layout.addLayout(stage1)
        self.stage1_basis = self._label("", "Caption")
        self.stage1_basis.setWordWrap(True)
        layout.addWidget(self.stage1_basis)
        # v64: блок «РЕКОМЕНДАЦИИ» из ответа этапа 1 (промт 1.34, п.8.1.3) —
        # подсказка прокурору: что сделать ДО первого постановления этапа 2.
        # В постановление он не идёт и в контекст ИИ не возвращается.
        self.stage1_reco = self._label("", "Caption")
        self.stage1_reco.setWordWrap(True)
        self.stage1_reco.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.stage1_reco)
        row = QHBoxLayout()
        row.setSpacing(8)
        stage1_save = QVBoxLayout()
        stage1_save.setSpacing(2)
        self.stage1_save_caption = self._label(
            self._node_caption("1"), "Caption")
        self.stage1_save_caption.setWordWrap(True)
        stage1_save.addWidget(self.stage1_save_caption)
        self.stage1_save = QPushButton("Сформировать")
        self.stage1_save.setToolTip(
            "Отправить ИИ заявку на ДОКУМЕНТ шага 1 (принятие / отказ / "
            "переадресация): в чат уходит .txt с решением шага 1 и вводом "
            f"{modes.operator_role(self.mode, 'genitive')}, по ответу ИИ печатается .png")
        self.stage1_save.clicked.connect(
            lambda _c=False: self._save_node_document("1"))
        stage1_save.addWidget(self.stage1_save)
        row.addLayout(stage1_save)
        self.stage1_png = self._label("", "Caption")
        self.stage1_png.setWordWrap(True)
        row.addWidget(self.stage1_png)
        row.addStretch()
        layout.addLayout(row)

        # ------------------------------------------------ цепочка шагов
        self.stage2_title = self._label(
            steps.section_title(self.mode, "measure"), "Section")
        layout.addWidget(self.stage2_title)
        self.chain_pick = StableComboBox(on_close=self._on_combo_popup_closed)
        self.chain_pick.setToolTip(
            "Варианты цепочки от ИИ. Прогресс каждого варианта сохраняется: "
            "можно вернуться и продолжить")
        self.chain_pick.currentIndexChanged.connect(self._on_chain_picked)
        layout.addWidget(self.chain_pick)
        self.chain_why = self._label("", "Caption")
        self.chain_why.setWordWrap(True)
        layout.addWidget(self.chain_why)

        self.plan_list = QListWidget()
        self.plan_list.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection)
        self.plan_list.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows)
        self.plan_list.setMinimumHeight(150)
        # v80, пункт 5 обратной связи: строка подэтапа длинная («2.1 Об
        # истребовании информации · PNG сформирован · уточнение: 1 раунд — …»),
        # а область узкая — текст переносится по ширине окна, как в окне
        # «Уточнение», а не обрезается.
        self.plan_list.setWordWrap(True)
        self.plan_list.setUniformItemSizes(False)
        self.plan_list.setToolTip(
            "Шаги активной цепочки. Шаги идут строго по порядку: следующий "
            "открывается после ответа ИИ по предыдущему.")
        self.plan_list.itemSelectionChanged.connect(
            lambda: self._on_plan_selected())
        layout.addWidget(self.plan_list, 1)
        self.production_start_btn = QPushButton(
            "Начать производство по выбранному шагу цепочки…")
        self.production_start_btn.setToolTip(
            "Уголовная или административная ветвь создаётся из документа "
            "завершённого шага текущей цепочки. Неразобранное или неотвеченное "
            "уточнение блокирует ветвь, пока пользователь явно не ответит или "
            "не закроет раунд. Затем отдельно подтверждаются основание, "
            "компетенция и процессуальный порядок.")
        self.production_start_btn.clicked.connect(
            lambda _c=False: self._start_separate_production())
        layout.addWidget(self.production_start_btn)
        self.production_refs_label = self._label("", "Caption")
        self.production_refs_label.setWordWrap(True)
        self.production_refs_label.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.production_refs_label)
        self.incoming_petition_btn = QPushButton("Зарегистрировать входящее ходатайство…")
        self.incoming_petition_btn.setToolTip(
            "Доступно только в активном обращении Government/IB. Каждое "
            "зарегистрированное ходатайство добавляет обязательный отдельный шаг ответа.")
        self.incoming_petition_btn.clicked.connect(self._register_incoming_petition)
        self.incoming_petition_btn.setVisible(
            modes.normalize(self.mode) in (modes.MODE_REVIEW, modes.MODE_IB_REVIEW))
        layout.addWidget(self.incoming_petition_btn)

        self.step_hint = self._label("", "Caption")
        self.step_hint.setWordWrap(True)
        layout.addWidget(self.step_hint)

        # ------------------------------------------------------- v68: слой 2
        #
        # Решение пользователя по выгрузке «Постановление_68.7z»: подэтап
        # делится на слои — «2.N-1» (документ, как в v67) и «2.N-2», «2.N-3», …
        # (уточнение: ИИ задаёт вопросы, прокурор отвечает, и сведения влияют
        # на дальнейшую цепочку). Уточнение НЕ блокирует порядок этапа 2
        # (решение `optional`): рядом всегда есть «Пропустить уточнение».
        adapt_row = QHBoxLayout()
        adapt_row.setSpacing(6)
        # v88 (решения пользователя `clarify_on_step_press` и `one_button`):
        # отдельной кнопки «Уточнение…» в строке шага НЕТ. Раунд открывается
        # ПЕРВЫМ нажатием на кнопку «Шаг N — название от ИИ», а следующие
        # нажатия формируют постановление. В строке шага остаются кнопка шага и
        # «Повторить отправку».
        self.clarify_skip_btn = QPushButton("Пропустить уточнение")
        self.clarify_skip_btn.setToolTip(
            "«Достаточно — действовать по имеющейся информации»: решение "
            f"{modes.operator_role(self.mode, 'genitive')} "
            "(решение `unlimited_with_brake`) закрывает раунды этого шага; "
            "порядок цепочки продолжается по имеющимся сведениям")
        self.clarify_skip_btn.clicked.connect(
            lambda _c=False: self._skip_clarify())
        adapt_row.addWidget(self.clarify_skip_btn)
        self.adapt_btn = QPushButton("Адаптировать цепочку")
        self.adapt_btn.setToolTip(
            "Явно попросить ИИ пересобрать остаток адаптивной цепочки шагов "
            "по сведениям дела. Выполненные шаги не меняются. Без повода "
            "цепочка сама не пересобирается")
        self.adapt_btn.clicked.connect(
            lambda _c=False: self._send_adaptive_request())
        adapt_row.addWidget(self.adapt_btn)
        # v94: отдельной кнопки «Уточнение дела…» нет. Первое нажатие
        # последнего шага «Дело» вызывает ссылочную форму через gate; сохранение
        # формы не отправляет заявку, её отправляет только повторный клик по
        # этому же шагу.
        adapt_row.addStretch()
        layout.addLayout(adapt_row)
        self.clarify_state = self._label("", "Caption")
        self.clarify_state.setWordWrap(True)
        layout.addWidget(self.clarify_state)
        self.dossier_links_state = self._label("", "Caption")
        self.dossier_links_state.setWordWrap(True)
        layout.addWidget(self.dossier_links_state)

        order_row = QHBoxLayout()
        order_row.setSpacing(6)
        self.step_input = QLineEdit()
        self.step_input.setPlaceholderText("Свой шаг: «О вызове на допрос свидетеля»")
        self.step_input.setMinimumHeight(28)
        order_row.addWidget(self.step_input, 1)
        self.step_add_btn = QPushButton("Добавить")
        self.step_add_btn.setToolTip("Добавить шаг в сквозную цепочку")
        self.step_add_btn.clicked.connect(lambda _c=False: self._add_own_step())
        order_row.addWidget(self.step_add_btn)
        self.step_del_btn = QPushButton("Убрать")
        self.step_del_btn.setToolTip("Убрать выбранный шаг из цепочки")
        self.step_del_btn.clicked.connect(lambda _c=False: self._remove_step())
        order_row.addWidget(self.step_del_btn)
        self.step_up_btn = QPushButton("Выше")
        self.step_up_btn.clicked.connect(lambda _c=False: self._move_step(-1))
        order_row.addWidget(self.step_up_btn)
        self.step_down_btn = QPushButton("Ниже")
        self.step_down_btn.clicked.connect(lambda _c=False: self._move_step(1))
        order_row.addWidget(self.step_down_btn)
        self.order_btn = QPushButton("Согласовать порядок")
        self.order_btn.setToolTip(
            "Отправить ИИ новый порядок сквозной цепочки. Выполненные шаги "
            "не меняются; завершающий документ остаётся внутри цепочки.")
        self.order_btn.clicked.connect(lambda _c=False: self._send_custom_order())
        order_row.addWidget(self.order_btn)
        layout.addLayout(order_row)

        save2_row = QHBoxLayout()
        save2_row.setSpacing(8)
        step_save = QVBoxLayout()
        step_save.setSpacing(2)
        self.step_save_caption = self._label(self._node_caption("2.1"),
                                             "Caption")
        self.step_save_caption.setWordWrap(True)
        step_save.addWidget(self.step_save_caption)
        self.step_save = QPushButton("Пересобрать")
        self.step_save.setToolTip(
            "Повторно отправить ИИ заявку на документ выбранного шага. "
            "Формальный шаг без документа отмечается выполненным без отправки "
            "заявки. Новая версия документа заменит действующие файлы шага, "
            "прежний комплект останется в архиве версий.")
        self.step_save.clicked.connect(
            lambda _c=False: self._save_current_step())
        step_save.addWidget(self.step_save)
        save2_row.addLayout(step_save)
        self.step_png = self._label("", "Caption")
        self.step_png.setWordWrap(True)
        save2_row.addWidget(self.step_png)
        save2_row.addStretch()
        layout.addLayout(save2_row)

        # ------------------------------------------- предпоследний шаг
        self.stage3_title = self._label(
            steps.section_title(self.mode, "close"), "Section")
        layout.addWidget(self.stage3_title)
        self.etap3_label = self._label("", "Caption")
        self.etap3_label.setWordWrap(True)
        layout.addWidget(self.etap3_label)
        save3_row = QHBoxLayout()
        save3_row.setSpacing(8)
        stage3_save = QVBoxLayout()
        stage3_save.setSpacing(2)
        self.stage3_save_caption = self._label(
            self._node_caption("3"), "Caption")
        self.stage3_save_caption.setWordWrap(True)
        stage3_save.addWidget(self.stage3_save_caption)
        self.stage3_save = QPushButton("Сформировать")
        self.stage3_save.setToolTip(
            "Отправить ИИ заявку на итоговый ДОКУМЕНТ этапа 3: в чат уходит "
            ".txt со всей памятью дела, по ответу печатается .png")
        self.stage3_save.clicked.connect(
            lambda _c=False: self._save_node_document("3"))
        stage3_save.addWidget(self.stage3_save)
        save3_row.addLayout(stage3_save)
        self.stage3_png = self._label("", "Caption")
        self.stage3_png.setWordWrap(True)
        save3_row.addWidget(self.stage3_png)
        save3_row.addStretch()
        layout.addLayout(save3_row)

        # v70 (решение пользователя `close_and_dedupe`): отдельной кнопки
        # «Закрыть обращение» здесь больше нет. В v63 она появилась внизу
        # вкладки цепочки, а в v70 главная кнопка после документа этапа 3
        # сама меняет подпись на «Закрыть обращение» (`ogp_stages
        # .CLOSE_CAPTION`) и вызывает тот же `_close_case_requested`:
        # действие одно, двух одинаковых кнопок в форме не держим.

        scroll.setWidget(body)
        outer.addWidget(scroll, 1)
        self._apply_mode_stages()
        return page

    def _apply_mode_stages(self) -> None:
        """Состав разделов вкладки «Цепочка этапов» — по режиму окна (v80).

        Пункт 4.1 обратной связи: в постановлении прокурора раздел решения по
        обращению УБРАН и раздел завершения обращения УБРАН — вся ситуация
        реализуется в цепочке шагов по существу. Кнопки шага обращения
        («Вернуться на шаг 1», «Принять всё равно», «Проверить ещё раз»)
        скрыты вместе с блоком: проверять обращение нечему — его нет.

        v88 (решение пользователя `flat_chain`): разделы называются шагами
        («Шаг 1. Решение по обращению», «Цепочка шагов по существу»,
        «Предпоследний шаг. Завершение обращения») — заголовки даёт
        `gov_steps.section_title`.

        Логика создания постановлений и уточнений сохранена: она живёт в
        `_save_node_document` и работает с теми же узлами цепочки.
        """
        for kind in ("intake", "close"):
            visible = modes.stage_visible(self.mode, kind)
            for name in STAGE_MODE_WIDGETS[kind]:
                widget = getattr(self, name, None)
                if widget is None:
                    continue
                widget.setVisible(visible)
            if kind == "intake":
                for button in getattr(self, "stage1_buttons", {}).values():
                    button.setVisible(visible)
        if modes.is_decree(self.mode):
            self.chain_hint.setText(
                "Прокурор сам описал ситуацию и сам выносит постановления: "
                "цепочка идёт по существу, обращение не подаётся.")
        diag.event("gov.chain_mode", mode=self.mode,
                   stages=",".join(modes.stages_of(self.mode)))

    # --------------------------------------------------- v62: состояние цепочки

    def set_resend_available(self, available: bool, title: str = "") -> None:
        """Показать/скрыть «Повторить отправку» (v65, решение `keep_draft`).

        Клиент знает состояние записи отложенной отправки лучше формы, поэтому
        кнопку включает он; форма лишь перерисовывает её при каждом обновлении
        дела (`refresh_resend_button`).
        """
        button = getattr(self, "resend_btn", None)
        if button is None:
            return
        label = str(title or "").strip()
        tip = ("Отправить сохранённую заявку ещё раз: страница ИИ очистится, "
               "файлы выгрузятся заново." +
               (f"\nЗаявка: {label}" if (available and label) else ""))
        # v66: та же кнопка есть в окне «Обстоятельства» — состояния синхронны.
        for name in ("resend_btn", "facts_resend_btn"):
            widget = getattr(self, name, None)
            if widget is None:
                continue
            widget.setVisible(bool(available))
            widget.setEnabled(bool(available))
            widget.setToolTip(tip)

    def set_answer_reason(self, reason: str = "") -> None:
        """Строка «Ответ не распознан: …» рядом с «Повторить отправку» (v85).

        Пункт 2 обратной связи: прокурор нажал «Дело», заявка ушла, ответ ИИ
        пришёл, а программа его не увидела — и ничего не происходило. Клиент
        передаёт сюда причину отказа (решение `retry_plus_reason`), форма
        печатает её под рядом кнопок; пустая строка прячет подпись.
        """
        label = getattr(self, "answer_reason_label", None)
        if label is None:
            return
        text = str(reason or "").strip()
        label.setText(text)
        label.setVisible(bool(text))
        button = getattr(self, "resend_btn", None)
        if button is not None and text:
            button.setToolTip(
                "Отправить сохранённую заявку ещё раз: страница ИИ очистится, "
                "файлы выгрузятся заново.\n" + text)
        if text:
            diag.event("ui.gov.answer_reason", text=text[:160],
                       mode=str(getattr(self, "mode", "") or ""))

    def show_answer_reason(self) -> None:
        """Вернуть форму на экран, если появилась причина отказа (v85, п.2).

        Клиент прячет форму на время перезапуска браузера; строка причины
        должна быть видна прокурору, поэтому форма показывается снова.
        """
        label = getattr(self, "answer_reason_label", None)
        if label is None or not label.text():
            return
        try:
            # У формы вызываются только унаследованные методы QWidget, которые
            # знает пин v62 (`INHERITED`): `show` и `activateWindow`.
            self.show()
            self.activateWindow()
        except Exception:
            diag.exception("ui.gov.answer_reason.show")

    def refresh_resend_button(self) -> None:
        """Состояние кнопки повтора — по записи на диске (v65)."""
        try:
            record = pending_send.load(self._documents_root()) or {}
        except Exception:
            diag.exception("ui.pending_send.load")
            record = {}
        self.set_resend_available(pending_send.can_resend(record),
                                  pending_send.describe(record))

    def _refresh_chain_view(self) -> None:
        """Перерисовывает три этапа по состоянию дела (v62)."""
        if not hasattr(self, "plan_list"):
            return
        case = self.case
        state = ogp_stages.stage1_from_outcome(case.outcome)
        for key, button in getattr(self, "stage1_buttons", {}).items():
            chosen = state == key
            if (modes.is_ib_appeal(self.mode)
                    and key == ogp_stages.STATE_ACCEPT
                    and not case.accepted()
                    and case.ib_route_status != cases.IB_ROUTE_PENDING):
                chosen = False
            button.setEnabled(not bool(getattr(case, "redirect_check_pending", False)))
            if modes.is_ib_appeal(self.mode) and key == ogp_stages.STATE_ACCEPT:
                if case.ib_route_status == cases.IB_ROUTE_PENDING:
                    button.setText("Продолжить цепочку IB")
                elif not case.accepted():
                    button.setText("Отдельно принять к производству")
                else:
                    button.setText("Принято к производству")
            else:
                button.setText(ogp_stages.stage1_label(key))
            button.setObjectName("Primary" if chosen else "")
            button.style().unpolish(button)
            button.style().polish(button)
        if hasattr(self, "stage1_basis"):
            basis = str(case.intake_basis or "").strip()
            if (modes.is_ib_appeal(self.mode)
                    and case.ib_route_status == cases.IB_ROUTE_PENDING):
                decision = "Предварительная работа IB продолжается; передача ОГП не подтверждена"
            elif (modes.is_ib_appeal(self.mode)
                    and case.ib_route_status == cases.IB_ROUTE_TRANSFERRED):
                decision = "Маршрут IB подтверждён; полномочия на действия проверяются отдельно"
            else:
                decision = "Решение ИИ: " + ogp_stages.stage1_label(state)
            self.stage1_basis.setText(
                (decision + (" · " + basis if basis else "")) if state else "")
        if hasattr(self, "stage1_reco"):
            self.stage1_reco.setText(self._recommendations_text())
        if hasattr(self, "chain_hint"):
            self.chain_hint.setText(self._chain_hint_text(state))
        self._refresh_chain_picker()
        self._refresh_plan_list()
        self._update_production_start_button()
        self._refresh_production_references()
        self._refresh_save_indicators()
        # v106: для новой цепочки завершение входит в план как обычный шаг;
        # отдельная панель узла 3 остаётся только для совместимости старых дел.
        show_legacy_close = ogp_stages.close_panel_visible(case)
        for name in STAGE_MODE_WIDGETS.get("close", ()):
            widget = getattr(self, name, None)
            if widget is not None:
                widget.setVisible(show_legacy_close)
        # v68: кнопки и строка состояния адаптивного слоя (уточнение +
        # «Адаптировать цепочку»). У дел прежних выпусков они скрыты.
        self._refresh_clarify_state()
        self.refresh_resend_button()
        if hasattr(self, "etap3_label"):
            self.etap3_label.setText(self._stage3_hint(state))
        if getattr(self, "clarify_window", None) is not None:
            self._refresh_clarify_window()

    def _recommendations_text(self) -> str:
        """Рекомендации ИИ прокурору из ответа этапа 1 (v64)."""
        rows = [str(row.get("text", "") or "").strip()
                for row in (getattr(self.case, "recommendations", None) or [])]
        rows = [row for row in rows if row]
        if not rows:
            return ""
        role = modes.operator_role(self.mode, "dative")
        return (f"Рекомендации ИИ {role}:\n" +
                "\n".join(f"{i}. {row}" for i, row in enumerate(rows, 1)))

    def _chain_hint_text(self, state: str) -> str:
        case = self.case
        # v83 (`decree_wording`): подсказка вкладки — в языке режима. Прежняя
        # строка «Нажмите «Этап 1» — ИИ решит судьбу обращения» печаталась при
        # пустом `state`, то есть в постановлении прокурора ВСЕГДА, и затирала
        # текст, который ставит `_apply_mode_stages`: прокурору предлагали
        # решить судьбу обращения, которого в этом режиме нет.
        # v88 (решение `flat_chain`): подсказка говорит о ШАГАХ одной цепочки.
        if modes.is_decree(self.mode):
            if modes.is_ib(self.mode):
                if not (case.work_chains or case.work_plan):
                    return ("IB самостоятельно выявляет ситуацию и ведёт её "
                            "рассмотрение: нажмите главную кнопку — ИИ оценит "
                            "полноту сведений и предложит последовательные "
                            "действия IB.")
                return ("IB самостоятельно выявил ситуацию; цепочка шагов "
                        "содержит действия по существу и не оформляет приём "
                        "входящего обращения. Шаги выполняются по порядку: «"
                        + ogp_stages.node_caption(case) + "».")
            if not (case.work_chains or case.work_plan):
                return ("Прокурор сам описал ситуацию и сам выносит "
                        "постановления: нажмите главную кнопку — ИИ оценит "
                        "полноту описания и назовёт цепочку шагов, включая "
                        "первый шаг (решение `ai_names_first_step_decree`).")
            return ("Прокурор сам описал ситуацию и сам выносит постановления: "
                    "цепочка шагов идёт по существу, обращение не подаётся. "
                    "Шаги выносятся строго по порядку: «"
                    + ogp_stages.node_caption(case) + "».")
        if (modes.is_ib_appeal(self.mode)
                and case.ib_route_status == cases.IB_ROUTE_PENDING):
            if case.work_chains or case.work_plan:
                return ("Маршрут передачи в IB пока не подтверждён ОГП. "
                        "Ходатайство остаётся отдельным шагом; проверку и "
                        "подготовительные действия IB можно продолжать "
                        "функционально, но это не означает принятия к производству.")
            return ("Маршрут передачи в IB не подтверждён. Сформируйте "
                    "отдельное ходатайство ОГП; его подготовка не означает, "
                    "что обращение уже передано или принято к производству IB.")
        if not state:
            return (f"Нажмите «{ogp_stages.first_caption(case)}» — ИИ решит "
                    "судьбу обращения.")
        if ogp_stages.stage1_closes(state):
            return (f"{steps.caption_of(1)}: {ogp_stages.stage1_label(state)} "
                    "— дело закрыто, дальнейшие шаги не наступают. Решение "
                    "можно изменить кнопками выше, тогда цепочка вернётся.")
        if not case.work_chains and not case.work_plan:
            # v66: причину блокировки не прячем, предлагаем ручной повтор.
            return ("Обращение принято, но варианты цепочки шагов от ИИ не "
                    "получены — следующий шаг не открывается. Нажмите «"
                    + ogp_stages.first_caption(case) + "» (или «Проверить ещё "
                    "раз»), чтобы запросить цепочку повторно; локально она не "
                    "выдумывается. Предпоследний шаг по делу без цепочки не "
                    "наступает.")
        return ""

    def _refresh_chain_picker(self) -> None:
        """Список вариантов цепочки: буква, название и прогресс (v62, v67).

        v67 (п.2): состав сравнивается по БУКВАМ вариантов, поэтому рост
        прогресса («пройдено 2 из 4») меняет только подпись пункта — список не
        перестраивается и открытый popup не закрывается.
        """
        if not hasattr(self, "chain_pick"):
            return
        rows = ogp_stages.chain_progress(self.case)
        items = [(f"{row['letter']}) {row['title']} — пройдено {row['done']} "
                  f"из {row['total']}", row["letter"]) for row in rows]
        self._refill_combo(self.chain_pick, items, "chain_pick",
                           prefer=str(self.case.work_letter or ""))
        self.chain_pick.setEnabled(bool(rows))
        if hasattr(self, "chain_why"):
            active = self.case.active_chain()
            self.chain_why.setText(str(active.get("why", "") or ""))

    def _refresh_plan_list(self) -> None:
        """ОДНА плоская цепочка шагов с отметками (v88, решение `flat_chain`).

        Прежнее деление на «Этап 1 / Этап 2.1 … / Этап 3» убрано: список
        показывает всю последовательность шагов дела — «Шаг 1», «Шаг 2», … —
        вместе с предпоследним шагом (завершение обращения) и последним
        («Дело»). Названия постановлений и вид деятельности печатаются
        дословно из ответа ИИ (решение `ai_named_steps`).
        """
        case = self.case
        self.plan_list.blockSignals(True)
        self.plan_list.clear()
        try:
            rows = ogp_stages.chain_rows(case)
        except Exception:
            diag.exception("ui.gov.chain_rows")
            rows = []
        for row in rows:
            number = int(row.get("index") or 0)
            kind = str(row.get("kind", "") or "")
            # Номер шага цепочки (1…N) — только у строк узлов «2.N»: по нему
            # кнопки «убрать шаг» и «выше/ниже» правят `case.work_plan`, а
            # служебные строки (узел «1», «3», «Дело») плана не имеют.
            plan_number = int(kind.split(".")[-1]) \
                if kind.startswith("2.") and kind.split(".")[-1].isdigit() \
                else 0
            # v89 (`row_numbered`): отметка «◀» — шаг, который сейчас ждёт
            # действия прокурора: раунд уточнения (`clarify`) или ход описания
            # ситуации в постановлении по ситуации (`situation`).
            active = str(row.get("press") or "") in ("clarify", "situation")
            mark = "✓" if row.get("done") else ("◀" if active else "•")
            parts = [f"{mark} {row.get('row', '')}"]
            parts.extend(str(item) for item in (row.get("state") or []))
            text = "  ·  ".join(parts)
            item = QListWidgetItem(text)
            # v88 (`flat_chain`): в строке списка живут ТРИ номера — служебный
            # узел (`UserRole`, строка), сквозной номер шага окна
            # (`UserRole + 1`) и номер шага цепочки ИИ (`UserRole + 2`).
            # Потребители прежних выпусков читали `UserRole` как ЦЕЛОЕ число
            # шага цепочки: теперь они берут его из `UserRole + 2`, иначе
            # «2.1» падало в `int(...)`.
            item.setData(Qt.ItemDataRole.UserRole, kind)
            item.setData(Qt.ItemDataRole.UserRole + 1, number)
            item.setData(Qt.ItemDataRole.UserRole + 2, plan_number)
            if str(row.get("press") or "") == "situation":
                # v89 (`row_numbered`, `gap_flow_back`): ход узла «1» режима
                # прокурора — две заявки, постановления по шагу нет.
                actor = modes.operator_role(self.mode, "nominative")
                document_kind = ("постановление" if not modes.is_ib(self.mode)
                                 else "документ")
                chain_kind = ("цепочки постановлений" if not modes.is_ib(self.mode)
                              else "плана действий IB")
                item.setToolTip(
                    f"«{row.get('caption', '')}» — {actor} описывает "
                    "ситуацию. Первое нажатие главной кнопки отправляет заявку "
                    "проверки полноты описания (раунд 1 — вопросы ИИ), после "
                    f"ответов уходит заявка {chain_kind} (раунд 2). "
                    f"{document_kind.capitalize()} по этому шагу не печатается.")
            else:
                result_kind = ("постановление" if not modes.is_ib(self.mode)
                               else "документ")
                item.setToolTip(
                    f"Первое нажатие на «{row.get('caption', '')}» открывает "
                    f"раунд уточнения, следующие — формируют {result_kind} "
                    "(решение `clarify_on_step_press`).")
            if active:
                item.setForeground(QBrush(QColor("#60a5fa")))
            elif row.get("done"):
                item.setForeground(QBrush(QColor("#34d399")))
            self.plan_list.addItem(item)
        self.plan_list.blockSignals(False)
        if hasattr(self, "step_hint"):
            self.step_hint.setText(self._step_hint_text())
        available = [str(item.data(Qt.ItemDataRole.UserRole) or "")
                     for row in range(self.plan_list.count())
                     if (item := self.plan_list.item(row)) is not None]
        preferred = ogp_stages.preferred_plan_selection(
            self._selected_plan_kind, available, self._active_node_kind())
        if not self._select_plan_kind(preferred):
            self._select_active_plan_row()

    def _select_plan_kind(self, kind: str) -> bool:
        """Выделить строку плана по каноническому узлу (`2.N`)."""
        if not hasattr(self, "plan_list") or not kind:
            return False
        for row in range(self.plan_list.count()):
            item = self.plan_list.item(row)
            if str(item.data(Qt.ItemDataRole.UserRole) or "") == str(kind):
                self.plan_list.blockSignals(True)
                self.plan_list.setCurrentItem(item)
                self.plan_list.blockSignals(False)
                self._selected_plan_kind = str(kind)
                return True
        return False

    def _select_active_plan_row(self) -> None:
        """Выделяет строку активного шага, пока пользователь не выбрал другую."""
        if not hasattr(self, "plan_list"):
            return
        self._select_plan_kind(self._active_node_kind())

    # --------------------------------------------------- v82: подписи режима
    def _case_ref(self, number=None) -> str:
        """Подпись дела: «Обращение №1» / «Постановление №1» (v82).

        Пункт 6 «Обратная связь.docx»: «Окно почему-то называется
        „Постановление Обращение №1“ а не „Постановление №1“ ссылаясь
        почему-то на „Обращение“, хотя данная тема самостоятельна». Слово
        берётся из профиля режима (`gov_modes.case_ref`), а не пишется в форме
        вручную: тема постановления прокурора самостоятельна, обращения в ней
        нет (решение `decree_titles`).
        """
        value = self.case.number if number is None else number
        return modes.case_ref(self.mode, value)

    def _use_case(self, case):
        """Закрепляет режим за делом и возвращает его (v82, `case_mode_pinned`).

        Дело режима постановления прокурора обязано лежать на диске с
        `mode="decree"`. Раньше `_new_blank_case` режим не ставил, а дело
        подменялось без него в шести местах, и в
        `postanovleniya/cases_decree/1/case.json` оказывалось `mode="review"`
        (выгрузка «Тестирование Постановление Прокурора»,
        `20261207-223043-18780-db9708`): подписи и нумерация этапов
        возвращались к обращению.
        """
        if case is None:
            return None
        try:
            if str(getattr(case, "mode", "") or "") != str(self.mode or ""):
                case.mode = self.mode
                self.cases.save(case)
                diag.event("ui.gov.case_mode_pinned", mode=str(self.mode),
                           case=str(case.number or ""))
        except Exception:
            diag.exception("ui.gov.case_mode_pin")
        # v83 (решение пользователя `old_case_0001` = no_migration): дело
        # надзорного режима, напечатанное прежней версией, могло оставить
        # материал в папке обращения — хранилище без режима (пункт 2 этого же
        # задания) не находило дело, и документ уходил в
        # «Обращение №1/0001-2/этап-2 — санкция». Ничего не переносим и не
        # переименовываем (правило v66 `v66_only`: дела прежних выпусков
        # остаются в своих папках), но событие в выгрузке объясняет, где лежат
        # PNG этого дела.
        self._note_legacy_case_folder(case)
        return case

    def _note_legacy_case_folder(self, case) -> None:
        """Событие: материал дела лежит в папке прежней схемы (v83, v84).

        v84 (решение пользователя `old_folders` = leave): обёртка стала
        ЕДИНОЙ («Постановление прокурора», «Обращение», «Постановление FIB»),
        а папки прежних выпусков несут номер дела («Постановление прокурора
        №1»). Ничего не переносится и не переименовывается — клиент лишь
        сообщает, где лежит материал прежней версии, чтобы это было видно в
        выгрузке. Проверяются две прежние схемы: папка обращения у дела
        надзорного режима (дефект v83, пункт 2 — материал уехал в папку
        режима рассмотрения) и папка режима с номером дела.
        """
        try:
            if case is None:
                return
            number = str(getattr(case, "number", "") or "").strip()
            if not number:
                return
            root = Path(self._documents_root())
            for legacy_mode in (modes.MODE_REVIEW, modes.MODE_DECREE):
                legacy = root / modes.legacy_folder(legacy_mode, number)
                if not legacy.is_dir():
                    continue
                where = ("обращения" if legacy_mode == modes.MODE_REVIEW
                         else "режима с номером дела")
                diag.event("gov.case_legacy_folder", case=number,
                           mode=legacy_mode, folder=str(legacy),
                           note="материал прежней версии лежит в папке "
                                f"{where}; переноса нет")
        except Exception:
            diag.exception("ui.gov.legacy_folder")

    def note_request_queued(self, what: str = "") -> None:
        """Заявку поставил клиент — форма честно показывает ожидание (v82).

        История (v82, `decree_flow`): в режиме постановления прокурора после
        цепочки и ответа на «Уточнение» клиент сам отправлял заявку первого
        постановления, и форма переходила в состояние ожидания — кнопка гасла.

        v84 (`auto_first` = remove_auto, `wait_state` = remove_everywhere):
        автозаявка первого постановления отменена — прокурор нажимает «Этап
        1.1» сам, как в «Рассмотреть Обращение», — а состояние ожидания больше
        не гасит кнопку. Метод оставлен: им сообщают о заявке, которую клиент
        поставил без нажатия кнопки (повтор отправки, «Дело»), и теперь он
        пишет ТОЛЬКО строку статуса.
        """
        self._mark_request_sent(str(what or "Постановление"))

    def _node_caption(self, node) -> str:
        """Подпись «Сформировать постановление для Шага N» (v88, `flat_chain`).

        Номер шага — сквозной: в рассмотрении обращения узел «2.1» — это «Шаг 2»,
        в постановлении прокурора — «Шаг 1». Служебный узел дела не меняется.
        """
        return ogp_stages.save_caption_for(self.case, node)

    def _step_hint_text(self) -> str:
        """Подсказка к активному шагу плоской цепочки (v88, `flat_chain`)."""
        case = self.case
        if not case.work_plan:
            return (f"{ogp_stages.CHAIN_CAPTION} не получена: нажмите главную "
                    "кнопку — ИИ определит порядок шагов по описанию ситуации"
                    if modes.is_decree(self.mode) else
                    "Цепочки шагов пока нет.")
        number = case.next_work_step()
        if not number:
            if modes.is_decree(self.mode):
                # v88 (`flat_chain`, `ai_decides_final_step`): «Дело» —
                # последний шаг цепочки, но подсказка по-прежнему зовёт
                # формировать «Дело», а не «этап 3» (правило v80).
                return ("Все шаги цепочки пройдены — можно формировать «Дело» "
                        "(последний шаг цепочки).")
            return ("Все шаги цепочки пройдены — впереди предпоследний шаг "
                    "(завершение обращения).")
        state = ogp_stages.node_state(case, f"2.{number}")
        return state.get("hint", "")

    def _stage3_hint(self, state: str) -> str:
        case = self.case
        if not state or ogp_stages.stage1_closes(state):
            return ""
        node = case.work_node("3")
        label = ogp_stages.steps.row_label(case, "3") or "Шаг завершения обращения"
        if node.get("answer"):
            return (f"Решение ИИ по «{label}» получено — нажмите «Сформировать», "
                    "чтобы напечатать .png.")
        if ogp_stages.node_state(case, "3").get("can_run"):
            return (f"«{label}» открыт: нажмите кнопку шага — ИИ сам выберет вид "
                    "завершения.")
        return (f"«{label}» откроется после прохождения всех шагов цепочки.")

    def _refresh_save_indicators(self) -> None:
        """Кнопки «Сформировать» и индикаторы PNG по каждому узлу (v62)."""
        case = self.case
        state = ogp_stages.stage1_from_outcome(case.outcome)
        self._set_save_state(
            getattr(self, "stage1_save", None),
            getattr(self, "stage1_png", None),
            ogp_stages.node_state(case, "1"),
            ogp_stages.save_caption_for(case, "1"))
        number = int(case.work_step or case.next_work_step() or 0)
        selected_kind = str(getattr(self, "_selected_plan_kind", "") or "")
        if not selected_kind.startswith("2."):
            selected_kind = f"2.{number}" if number else ""
        node = case.work_node(selected_kind) if selected_kind else {}
        self._set_save_state(
            getattr(self, "step_save", None),
            getattr(self, "step_png", None),
            ogp_stages.node_state(case, selected_kind),
            ogp_stages.save_caption_for(case, selected_kind or "2.1"))
        self._set_save_state(
            getattr(self, "stage3_save", None),
            getattr(self, "stage3_png", None),
            ogp_stages.node_state(case, "3"),
            ogp_stages.save_caption_for(case, "3"))
        step_info = (next((row for row in case.current_plan()
                           if int(row.get("n") or 0)
                           == int(selected_kind.split(".")[-1] or 0)), {})
                     if selected_kind.startswith("2.") else {})
        ib_formal_step = bool(
            modes.is_ib_appeal(self.mode) and step_info
            and not ogp_stages.step_requires_document(step_info))
        if hasattr(self, "step_save_caption") and selected_kind:
            self.step_save_caption.setText(
                "Формальный шаг — без документа" if ib_formal_step
                else self._node_caption(selected_kind))
        if hasattr(self, "step_save"):
            self.step_save.setText(
                "Отметить выполненным (без документа)"
                if ib_formal_step else "Пересобрать")
        if hasattr(self, "order_btn"):
            self.order_btn.setEnabled(bool(case.work_chains or case.work_plan))
        # v83 (пункт 5 «Дополнение.txt», решение пользователя
        # `decree_node_gate` = strict): ВТОРАЯ задвижка мёртвой кнопки. Первая
        # жила в `ogp_stages.node_state` (страж этапа обращения), эта — здесь:
        # в постановлении прокурора `state` пустое всегда, поэтому кнопка
        # «Сформировать постановление для Этапа 1.1» гасла вслед за главной,
        # даже когда узел можно выносить. В надзорном режиме решения этапа
        # обращения нет — проверять его нечего.
        if not state and not modes.is_decree(self.mode) \
                and hasattr(self, "step_save"):
            self.step_save.setEnabled(False)

    def _set_save_state(self, button, indicator, state: dict, caption: str) -> None:
        if button is None:
            return
        # v96: «Сформировать» создаёт .txt-заявку для file-only отправки;
        # кнопка доступна, когда узел в принципе можно выносить (`can_run`:
        # порядок подэтапов, наличие плана). Ответ ИИ по узлу не обязателен.
        button.setEnabled(bool(state.get("can_run") or state.get("can_save")))
        button.setToolTip(
            f"{caption}: " + (state.get("hint", "") or
                              "заявка сохранится в .txt и уйдёт вложением; "
                              ".png печатается по ответу ИИ"))
        if indicator is not None:
            indicator.setWordWrap(True)
            indicator.setMinimumWidth(130)
            indicator.setMaximumWidth(190)
            if state.get("png"):
                indicator.setText("PNG сформирован")
                indicator.setStyleSheet("color: #34d399; font-size: 11px;")
            elif state.get("answer"):
                indicator.setText("PNG: не сформирован")
                indicator.setStyleSheet("color: #f59e0b; font-size: 11px;")
            elif state.get("stale"):
                indicator.setText("Ввод изменён — прогоните этап снова")
                indicator.setStyleSheet("color: #f59e0b; font-size: 11px;")
            else:
                indicator.setText("")
                indicator.setStyleSheet("color: #8f96bf; font-size: 11px;")

    def _select_plan_row(self, number: int) -> None:
        if not hasattr(self, "plan_list"):
            return
        for row in range(self.plan_list.count()):
            item = self.plan_list.item(row)
            # v88 (`flat_chain`): номер шага цепочки — в `UserRole + 2`.
            if int(item.data(Qt.ItemDataRole.UserRole + 2) or 0) == int(number):
                self.plan_list.blockSignals(True)
                self.plan_list.setCurrentItem(item)
                self.plan_list.blockSignals(False)
                self._selected_plan_kind = str(
                    item.data(Qt.ItemDataRole.UserRole) or "")
                return

    def _refresh_production_references(self) -> None:
        label = getattr(self, "production_refs_label", None)
        if label is None:
            return
        refs = [row for row in (getattr(self.case, "production_refs", None) or [])
                if isinstance(row, dict)]
        if not refs:
            label.setText("Связанные уголовные/административные ветви: нет")
            return
        display = []
        for row in refs:
            kind = str(row.get("production_type") or "").casefold()
            kind_label = ("Уголовное" if kind in {"criminal", "уголовное"}
                          else "Административное" if kind in {
                              "administrative", "административное"}
                          else "Тип требует сверки")
            number = str(row.get("production_number") or "номер не сохранён")
            status = str(row.get("status") or "состояние не сохранено")
            episode = str(row.get("source_episode_id") or "источник не сохранён")
            display.append(f"• {kind_label}: {number} · источник {episode} · {status}")
        label.setText("Связанные производства:\n" + "\n".join(display))

    def _register_incoming_petition(self) -> None:
        if modes.normalize(self.mode) not in (modes.MODE_REVIEW, modes.MODE_IB_REVIEW):
            QMessageBox.warning(self, "Ходатайство", "Маршрут не является обращением.")
            return
        if str(getattr(self.case, "status", "")) == cases.STATUS_CLOSED:
            QMessageBox.warning(self, "Ходатайство", "Обращение уже завершено.")
            return
        text, accepted = QInputDialog.getMultiLineText(
            self, "Входящее ходатайство", "Полный текст ходатайства:")
        if not accepted or not str(text or "").strip():
            return
        petitioner, _ = QInputDialog.getText(
            self, "Входящее ходатайство", "Податель (если известен):")
        attachments, _ = QFileDialog.getOpenFileNames(
            self, "Приложения к ходатайству (необязательно)", "",
            "Все файлы (*.*)")
        self.incoming_petition_requested.emit(self.case, {
            "text": str(text).strip(), "petitioner": str(petitioner or "").strip(),
            "attachments": list(attachments or []),
        })

    def _selected_production_start(self) -> tuple[dict | None, str]:
        """Resolve either an AI-proposed branch step or a completed source step."""
        selected_kind = str(getattr(self, "_selected_plan_kind", "") or "")
        if not selected_kind.startswith("2."):
            return None, ""
        try:
            number = int(selected_kind.split(".", 1)[1])
        except (TypeError, ValueError):
            return None, ""
        plan = list(self.case.current_plan() or [])
        selected = next((row for row in plan
                         if int(row.get("n") or 0) == number), {})
        import production_cases
        if selected.get("kind") == "production_branch":
            preferred = str(selected.get("production_type") or "")
            for previous in reversed(plan[:max(0, number - 1)]):
                episode = production_cases.completed_source_episode(
                    self.case, int(previous.get("n") or 0))
                if episode:
                    return episode, preferred
            return None, preferred
        return production_cases.completed_source_episode(self.case, number), ""

    def _selected_completed_source_episode(self) -> dict | None:
        return self._selected_production_start()[0]

    def _update_production_start_button(self) -> None:
        button = getattr(self, "production_start_btn", None)
        if button is not None:
            button.setEnabled(bool(self._selected_completed_source_episode()))

    def _start_separate_production(self) -> None:
        episode, preferred_type = self._selected_production_start()
        if not episode:
            QMessageBox.information(
                self, "Нужен завершённый шаг",
                "Выберите завершённый шаг общей цепочки, у которого уже есть "
                "номер выданного документа. Исходная цепочка останется без "
                "изменения своей последовательности.")
            return
        from production_start_ui import ProductionStartDialog
        dialog = ProductionStartDialog(episode, self, preferred_type=preferred_type)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.production_start_requested.emit(
                self.case, episode, dialog.payload())

    def _on_plan_selected(self) -> None:
        """Клик по строке фиксирует свободный выбор прокурора."""
        item = self.plan_list.currentItem()
        if item is None:
            return
        selected_kind = str(item.data(Qt.ItemDataRole.UserRole) or "")
        if selected_kind.startswith("2."):
            self._selected_plan_kind = selected_kind
        # v88 (`flat_chain`): служебные строки (узел «1», завершение обращения,
        # «Дело») шага цепочки не имеют — активный шаг по ним не меняется.
        number = int(item.data(Qt.ItemDataRole.UserRole + 2) or 0)
        if not number:
            return
        self.case.work_step = number
        self.cases.save(self.case)
        self._sync_right_window()
        self._refresh_case_view()

    def _on_chain_picked(self, index: int) -> None:
        """Выбран другой вариант цепочки — прогресс прежнего сохраняется (v62)."""
        if index < 0 or not hasattr(self, "chain_pick"):
            return
        letter = self.chain_pick.itemData(index)
        if not letter:
            return
        if self.case.use_chain(str(letter)):
            self._selected_plan_kind = ""
            self.cases.save(self.case)
            self._refresh_case_view()
            self._sync_right_window()

    def _set_stage1(self, state: str) -> None:
        """Stage-one redirect goes through adaptive case clarification first."""
        if state == ogp_stages.STATE_REDIRECT:
            # The route button records intent, not a destination. Resolve missing
            # facts in the appeal's context through the ordinary adaptive
            # clarification flow before the operator can commit the redirect.
            self._collect_case()
            action = cases.stage1_redirect_action(self.case)
            if action == "answer":
                QMessageBox.information(
                    self, "Уточнение переадресации",
                    "Сначала ответьте на открытые вопросы в окне «Уточнение».")
                return
            if action == "clarify":
                self.cases.save(self.case)
                self._send_clarify_request("1", redirect_context=True)
                return
        if (state == ogp_stages.STATE_ACCEPT
                and modes.is_ib_appeal(self.mode)):
            ib_preflight_done = cases.ib_clarify_preflight_complete(self.case, "1")
            if (not int(getattr(self.case, "intake_checks", 0) or 0)
                    and not ib_preflight_done):
                QMessageBox.information(
                    self, "Предварительная оценка IB",
                    "Сначала завершите проверку и уточнение маршрута. "
                    "При отсутствии переадресации интерфейс позволяет пройти "
                    "цепочку функционально, но не выпустит постановления IB.")
                return
        if state != ogp_stages.STATE_REDIRECT:
            self.case.redirect_clarify_pending = False
        outcome = {ogp_stages.STATE_ACCEPT: ogp_chain.OUTCOME_ACCEPT,
                   ogp_stages.STATE_REFUSE: ogp_chain.OUTCOME_REFUSE,
                   ogp_stages.STATE_REDIRECT: ogp_chain.OUTCOME_REDIRECT}.get(state)
        if not outcome:
            return
        self.case.set_outcome(
            outcome, manual_accept=(state == ogp_stages.STATE_ACCEPT
                                    and modes.is_ib(self.mode)))
        if state != ogp_stages.STATE_ACCEPT:
            self.case.work_plan = []
            self.case.work_chains = []
            self.case.work_step = 0
        self.cases.save(self.case)
        self._refresh_case_view()
        self._sync_right_window()
        self.status.setText(
            f"{steps.caption_of(1)}: {ogp_stages.stage1_label(state)}")
    # ------------------------------------------- v62: ручной порядок подэтапов

    def _custom_titles(self) -> list:
        return [str(step.get("title", "")) for step in self.case.work_plan]

    def _add_own_step(self) -> None:
        title = self.step_input.text().strip()
        if not title:
            return
        self.case.add_work_step(title)
        self.case.set_custom_order(self._custom_titles())
        self.cases.save(self.case)
        self.step_input.clear()
        self.status.setText("Подэтап добавлен — нажмите «Согласовать порядок»")
        self._refresh_chain_view()

    def _remove_step(self) -> None:
        item = self.plan_list.currentItem()
        if item is None:
            return
        number = int(item.data(Qt.ItemDataRole.UserRole + 2) or 0)
        if self.case.remove_work_step(number):
            self.case.set_custom_order(self._custom_titles())
            self.cases.save(self.case)
            self.status.setText("Подэтап убран — нажмите «Согласовать порядок»")
            self._refresh_chain_view()

    def _move_step(self, delta: int) -> None:
        """Переставить выбранный подэтап выше/ниже вручную (v62)."""
        item = self.plan_list.currentItem()
        if item is None:
            return
        number = int(item.data(Qt.ItemDataRole.UserRole + 2) or 0)
        plan = [dict(step) for step in self.case.work_plan]
        index = next((pos for pos, step in enumerate(plan)
                      if int(step.get("n") or 0) == number), -1)
        target = index + int(delta)
        if index < 0 or target < 0 or target >= len(plan):
            return
        plan[index], plan[target] = plan[target], plan[index]
        for position, step in enumerate(plan, start=1):
            step["n"] = position
        chain = self.case.active_chain()
        if chain:
            chain["steps"] = [dict(step) for step in plan]
        self.case.work_plan = plan
        self.case.set_custom_order([str(step.get("title", "")) for step in plan])
        self.cases.save(self.case)
        self.status.setText("Порядок изменён — нажмите «Согласовать порядок»")
        self._refresh_chain_view()
        self._select_plan_row(target + 1)

    def _send_custom_order(self) -> None:
        """Отправка нового порядка в ИИ на калибровку (v62)."""
        self._collect_case()
        if not self.case.work_plan:
            return
        self.case.set_custom_order(self._custom_titles())
        doc = self._collect()
        try:
            folder = cases.node_folder(
                self._documents_root(), self.case, self._active_node_kind(),
                doc_type=doc.get("doc_type"), doc_number=doc.get("doc_number"))
            request_path = folder / "Заявка (порядок цепочки).txt"
            request_path.write_text(
                cases.reorder_request(self.case, self._prosecutor_name()),
                encoding="utf-8")
            appeal_path = ai_request.write_appeal_file(
                folder, str(self.case.appeal_raw or ""), mode=self.mode)
            record = pending_send.build_record(
                kind="document",
                request_text=request_path.read_text(encoding="utf-8"),
                # v89 (`clarify_chat_message`): заявка просит блок порядка
                # цепочки, а не постановление.
                message_text=ai_request.plan_message(
                    request_path.name, appeal_path.name, mode=self.mode),
                appeal_path=str(appeal_path),
                appeal_text=str(self.case.appeal_raw or ""),
                source_path=str(request_path),
                case_number=str(self.case.number),
                stage_kind="__reorder__",
                stage_index=2,
                doc_type=doc.get("doc_type"),
                document_kind="gov",
                mode=self.mode,
                # v100: режим этой формы задаёт общий Government-файл и
                # только собственную инструкцию функции на всех этапах.
                section=(instructions.SECTION_IB if modes.is_ib(self.mode)
                         else instructions.SECTION_GOVERNMENT),
                title=f"Порядок цепочки №{self.case.number}")
            mode, record = pending_send.enqueue(self._documents_root(), record)
            self.cases.save(self.case)
        except Exception as exc:
            diag.exception("ui.gov.order.pending")
            QMessageBox.warning(self, "Ошибка",
                                f"Не удалось отправить порядок: {exc}")
            return
        if mode != "saved":
            # v76 (решение пользователя `queue_fix`): порядок не затирает
            # заявку в полёте — он в очереди и уйдёт следом.
            self._note_deferred(record, mode, "ui.gov.order.deferred")
            return
        # v65: калибровка порядка тоже идёт в чистый диалог — прогресс
        # подэтапов и ответы ИИ по ним заявка несёт в разделе «СВЕДЕНИЯ ПО
        # ДЕЛУ», поэтому ИИ ничего не «забудет».
        self.restart_requested.emit(record, str(request_path))
        self._mark_request_sent("Порядок цепочки")

    # ------------------------------------- v68: раунды уточнения и адаптация
    #
    # Обратная связь по выгрузке «Постановление_68.7z»: прокурору между
    # подэтапами нужен второй слой — вопросы ИИ с вариантами ответа и своим
    # текстом, а сведения, которые он сообщает, должны менять дальнейшую
    # цепочку. Решения пользователя: `optional` (слой не блокирует порядок
    # v67), `stage2_3` (работает на подэтапах 2.N и на этапе 3), `separate`
    # (ответы живут в `node["clarify"]`, поле «Что стало известно» не
    # меняется), `ai_typed` (тип вопроса задаёт ИИ), `cap5` (потолок 5 раундов,
    # «Достаточно» доступна всегда), `smart` (пересборка остатка цепочки
    # автоматически только при поводе, иначе — кнопкой).

    def _decree_situation_answered(self) -> bool:
        """Раунд 1 проверки полноты описания ситуации отвечен? (v89).

        Решение пользователя `gap_flow_back` по выгрузке
        «Постановление_89.7z»: в надзорном режиме узел «1» — описание
        ситуации, а не шаг цепочки, и его ход состоит из ДВУХ заявок
        (`gov_case.gap_request`): раунд 1 — вопросы о полноте описания,
        раунд 2 — варианты цепочки постановлений. Общая заявка раунда
        (`clarify_request`) цепочку не запрашивает вовсе — она печатает
        «Порядок цепочки шагов в этом ответе не меняй: блока плана не нужно»,
        поэтому дело оставалось с `work_chains=[]` и вкладка цепочки была
        пуста. Признак «отвечен» — ответы прокурора в раундах узла «1» или
        стоп-кран (`close_clarify`).
        """
        try:
            node = self.case.clarify_node("1")
            if node.get("closed"):
                return True
            rounds = ogp_stages.clarify_rounds(self.case, "1")
        except Exception:
            diag.exception("ui.gov.decree_situation_answered")
            return False
        for row in rounds or []:
            if row.get("answers") or str(row.get("known") or "").strip():
                return True
        return False

    def _send_clarify_request(self, kind, redirect_context: bool = False) -> None:
        """Заявка раунда уточнения: «Этап 2.1-2 (уточнение)» (v68).

        Один узел — одна заявка — один ответ (стоящее правило v67): заявка
        уходит файлом в чистый чат, как и заявка документа, а ответ ИИ
        разбирает `main._apply_gov_clarify`. Документ при этом НЕ печатается и
        номер постановления не расходуется: уточнение — служебный слой.
        """
        kind = str(kind or "").strip()
        redirect_context = bool(
            redirect_context or
            (kind == "1" and getattr(self.case, "redirect_clarify_pending", False)))
        if not kind:
            return
        if not self._ensure_as_authority_preflight(kind):
            return
        if not str(self.case.appeal_raw or "").strip():
            QMessageBox.information(self, "Обращение",
                                    "Вставьте текст обращения целиком.")
            return
        # v89 (решение пользователя `gap_flow_back`, выгрузка
        # «Постановление_89.7z», пункт 1 «Обратная связь.docx»): узел «1»
        # надзорного режима идёт своим ходом проверки полноты описания —
        # «Проверка ситуации» (раунд 1, вопросы ИИ) и «Проверка ситуации
        # (цепочки)» (раунд 2, варианты цепочки). Общая заявка раунда здесь
        # запрещала ИИ присылать блок плана, и цепочка шагов не появлялась
        # вовсе. Нажатие на шаг триггером остаётся (решение v88
        # `clarify_on_step_press`) — меняется только заявка, которая уходит.
        # Так же поступают «Отправить ответы», «Достаточно» и «Повторить
        # уточнение» этого узла (v81, `one_round_before_chain`).
        if modes.is_ib(self.mode) and str(kind) == "1":
            if not cases.ib_clarify_preflight_complete(self.case, kind):
                same_node = (str(self.case.ib_preflight_node or "").strip()
                             == str(kind or "").strip())
                phase = ("competence" if same_node
                         and self.case.ib_preflight_regulation else "regulation")
                self._send_ib_clarify_preflight(kind, phase)
                return
        elif modes.is_decree(self.mode) and kind == "1":
            if self._decree_situation_answered():
                self._send_gap_chains_request()
            else:
                self._intake_check()
            return
        ib_preflight_clarify = (modes.is_ib(self.mode) and kind == "1"
                                and cases.ib_clarify_preflight_complete(
                                    self.case, kind))
        if (not ogp_stages.clarify_ready(self.case, kind)
                and not ib_preflight_clarify and not redirect_context):
            QMessageBox.information(
                self, "Уточнение",
                ogp_stages.clarify_hint(self.case) or
                "Раунд уточнения по этому этапу сейчас недоступен.")
            return
        # Ответы, которые прокурор уже ввёл в окне, попадают в дело ДО заявки:
        # тогда они уходят в ИИ этим же запросом (раздел «УТОЧНЕНИЯ ПОДЭТАПА»).
        # v72 (выгрузка «Постановление_72.7z»): списывать можно ТОЛЬКО окно,
        # которое показывает ЭТОТ же узел. В бою главная кнопка отправила
        # заявку этапа 3 (22:21:10), а окно ещё держало виджеты узла 2.3 с
        # отмеченными вариантами — ответы на вопросы 2.3 ушли в раунд-призрак
        # «3-2» узла 3 (без вопросов, но с чужими ответами), сдвинув нумерацию
        # раундов и файлов уточнения (3-3, 3-4 вместо 3-2, 3-3) и задаром
        # подняв `work_adapt_pending`.
        if str(getattr(self, "_clarify_node", "") or "").strip() == kind:
            self._collect_clarify_answers(kind)
        try:
            self.cases.reserve_criminal_case_number_if_needed(self.case)
        except Exception as exc:
            diag.exception("ui.gov.criminal_number_reserve")
            QMessageBox.warning(
                self, "Номер уголовного дела",
                "Не удалось автоматически закрепить номер уголовного дела. "
                "Заявка уточнения не отправлена, чтобы ИИ не запрашивал номер "
                f"вручную.\n\n{exc}")
            return
        rounds = len(ogp_stages.clarify_rounds(self.case, kind))
        # v84 (находка 1, `decree_wording`): метка раунда — в нумерации режима,
        # поэтому и файл заявки («Уточнение 1.1-2.txt»), и подпись записи
        # отложенной отправки, и строка статуса говорят «1.1-2», а не «2.1-2».
        label = ogp_stages.shown_clarify_label(
            self.case, ogp_chain.clarify_round_label(kind, rounds))
        doc = self._collect(kind)
        stage_kind = cases.stage_kind_for_node(kind)
        try:
            folder = cases.node_folder(
                self._documents_root(), self.case, kind,
                doc_type=doc.get("doc_type"), doc_number=doc.get("doc_number"))
            # v87 (пункт 2, решение `yes_missing`): раунд ПЕРЕД первым
            # постановлением — «Этап 1-Уточнение»: своя заявка (ИИ спрашивает
            # только недостающие сведения) и своё имя файла.
            intake_round = (str(kind) == "1"
                            and not redirect_context
                            and not modes.is_ib(self.mode)
                            and cases.intake_clarify_due(self.case, self.mode))
            if intake_round:
                request_text = cases.intake_clarify_request(
                    self.case, self.mode, self._prosecutor_name())
                request_name = cases.intake_clarify_request_name(
                    self.case, self.mode)
            else:
                # v91 (`dja_number_registry`): раунд уточнения итога знает
                # назначенный номер делопроизводства — вопрос «Какой номер
                # делопроизводства присваивается итоговому уголовному делу…»
                # прокурору больше не задаётся.
                cases.reserve_dossier_number_for(
                    self.cases, self.case, kind, self._prosecutor_name())
                request_text = cases.clarify_request(
                    self.case, kind, self._prosecutor_name(),
                    purpose="redirect" if redirect_context else "")
                # v88 (`flat_chain`): метка раунда в имени файла — в плоской
                # нумерации окна, поэтому размер цепочки обязателен: без него
                # узел «3» печатался бы как «Шаг 2».
                request_name = cases.clarify_request_name(
                    kind, rounds, self.mode, steps.plan_size(self.case))
            request_path = folder / request_name
            request_path.write_text(request_text, encoding="utf-8")
            appeal_path = ai_request.write_appeal_file(
                folder, str(self.case.appeal_raw or ""), mode=self.mode)
            self.chat_txt_path = str(request_path)
            self.appeal_txt_path = str(appeal_path)
            self.png_paths = []
            self.cases.save(self.case)
            record = pending_send.build_record(
                kind="clarify",
                request_text=request_text,
                # v89 (решение `clarify_chat_message`): сообщение раунда
                # уточнения просит вопросы, а не постановление — иначе оно
                # противоречит файлу заявки в том же отправлении.
                message_text=ai_request.clarify_message(
                    request_path.name, appeal_path.name, mode=self.mode),
                appeal_path=str(appeal_path),
                appeal_text=str(self.case.appeal_raw or ""),
                source_path=str(request_path),
                case_number=str(self.case.number),
                stage_kind=stage_kind,
                stage_index=self.case.stage_number(stage_kind),
                doc_type=doc.get("doc_type"),
                document_kind="gov",
                mode=self.mode,
                # v100: режим этой формы задаёт общий Government-файл и
                # только собственную инструкцию функции на всех этапах.
                section=(instructions.SECTION_IB if modes.is_ib(self.mode)
                         else instructions.SECTION_GOVERNMENT),
                node_kind=kind,
                title=(
                    f"{cases.intake_clarify_label(self.case, self.mode)} · "
                    f"{self._case_ref()}" if intake_round else
                    f"{steps.caption_by_case(self.case, kind)} — уточнение "
                    f"(раунд {label}) · {self._case_ref()}"))
            mode, record = pending_send.enqueue(self._documents_root(), record)
        except Exception as exc:
            diag.exception("ui.gov.clarify.pending")
            QMessageBox.warning(self, "Ошибка",
                                f"Не удалось отправить уточнение: {exc}")
            return
        if mode != "saved":
            # v76 (решение пользователя `queue_fix`): главная правка по
            # выгрузке «Постановление_76.7z». Заявка уточнения этапа 3
            # (16:05:10) записалась ПОВЕРХ заявки «Дела», которая в это время
            # прикрепляла файлы (16:05:09–16:05:10): «Дело» не ушло вовсе, а
            # обращение закрылось в 16:06:14 без него. Теперь уточнение встаёт в
            # очередь и уходит после «Дела»; окно «Уточнение» при этом не
            # поднимается с плашкой ожидания (ожидать ещё нечего), а ответы
            # прокурора уже сохранены в деле — они уйдут той же заявкой.
            self._note_deferred(record, mode, "ui.gov.clarify.deferred")
            return
        # Уточнение тоже идёт в чистый диалог: память дела заявка несёт в
        # разделе «СВЕДЕНИЯ ПО ДЕЛУ», поэтому ИИ ничего не «забудет».
        # У IB шага 1 сначала ставим состояние ожидания и только затем
        # запускаем сигналы отправки/обновления UI: иначе промежуточный refresh
        # видит старое пустое состояние и ошибочно пишет «сначала вынесите
        # постановление», хотя clarify уже поставлен в очередь.
        waiting_state = {
            "kind": kind,
            "label": label,
            "sent_at": time.time(),
            "when": datetime.now().strftime("%H:%M:%S"),
        }
        ib_route_clarify = modes.is_ib_appeal(self.mode) and kind == "1"
        if ib_route_clarify:
            self._clarify_waiting = waiting_state
        self.restart_requested.emit(record, str(request_path))
        self._mark_request_sent(f"Уточнение {label}")
        if not ib_route_clarify:
            self._clarify_waiting = waiting_state
        # v69 (решение пользователя `send_banner`): окно открывается сразу, но
        # НЕ пустым. В v68 оно поднималось с пустым слоем вопросов и подписью
        # «Нажмите главную кнопку «Этап 2.1-2 (уточнение)»» — то есть звало
        # нажать кнопку, которую прокурор только что нажал, и так все 15–25
        # секунд до ответа ИИ (выгрузка 68: заявка ушла в 17:02:35, ответ
        # пришёл в 17:02:59). Теперь до ответа в окне плашка ожидания, а кнопки
        # «Отправить ответы» и «Повторить уточнение» заблокированы.
        self.show_clarify(kind)

    def _send_ib_clarify_preflight(self, kind: str, phase: str) -> None:
        """Send one visible IB regulation/competence gate before clarification."""
        phase = str(phase or "").strip().lower()
        if phase not in ("regulation", "competence"):
            return
        if phase == "regulation":
            if str(self.case.ib_preflight_node or "") != str(kind):
                self.case.ib_preflight_report = ""
                self.case.ib_preflight_regulation = ""
                self.case.ib_preflight_competence = ""
                self.case.ib_preflight_approval = ""
            self.case.ib_preflight_node = str(kind)
            self.cases.save(self.case)
        if phase == "competence" and (
                str(self.case.ib_preflight_node or "") != str(kind)
                or not str(self.case.ib_preflight_regulation or "")):
            self.status.setText("Проверка компетенции остановлена: сначала нужна "
                                "проверка регламента этого же шага.")
            return
        request_text = cases.ib_clarify_preflight_request(
            self.case, kind, phase, self._prosecutor_name())
        if not request_text:
            self.status.setText("Не удалось подготовить предварительную проверку IB.")
            return
        folder = self.cases.folder(self.case.number)
        try:
            label = "Проверка регламента IB" if phase == "regulation" else \
                    "Проверка компетенции IB"
            request_path = folder / f"{label} (уточнение {kind}).txt"
            request_path.write_text(request_text, encoding="utf-8")
            appeal_path = ai_request.write_appeal_file(
                folder, str(self.case.appeal_raw or ""), mode=self.mode)
            record = pending_send.build_record(
                kind=f"ib_preflight_{phase}",
                request_text=request_text,
                message_text=(
                    f"Выполни только заявку «{request_path.name}» и приложенную "
                    f"правовую базу по ситуации «{appeal_path.name}». Не задавай "
                    "вопросы и не начинай расследование."),
                appeal_path=str(appeal_path),
                appeal_text=str(self.case.appeal_raw or ""),
                source_path=str(request_path),
                case_number=str(self.case.number),
                stage_kind=cases.stage_kind_for_node(kind),
                stage_index=self.case.stage_number(
                    cases.stage_kind_for_node(kind)),
                document_kind="gov", mode=self.mode,
                section=instructions.SECTION_IB, node_kind=kind,
                title=f"{label} · {self._case_ref()}")
            send_mode, record = pending_send.enqueue(
                self._documents_root(), record)
        except Exception as exc:
            diag.exception("ui.gov.ib_preflight.pending")
            QMessageBox.warning(self, "Ошибка",
                                f"Не удалось отправить предварительную проверку: {exc}")
            return
        if send_mode != "saved":
            self._note_deferred(record, send_mode,
                                "ui.gov.ib_preflight.deferred")
            return
        self.case.ib_preflight_node = str(kind)
        self.cases.save(self.case)
        visible = ("Проверка регламента по приложенной базе" if phase == "regulation"
                   else "Проверка компетенции IB и обязательных согласований")
        visible_status = visible + ": заявка отправлена; уточнение пока закрыто."
        self.status.setText(visible_status)
        if hasattr(self, "intake_hint"):
            self.intake_hint.setText(visible_status)
            self.intake_hint.setStyleSheet("color: #7c83ff; font-size: 11px;")
        self.restart_requested.emit(record, str(request_path))
        self._mark_request_sent(visible)

    def _show_ib_preflight_result(self) -> None:
        """Show the regulation and competence findings before clarification."""
        message = QMessageBox(self)
        message.setIcon(QMessageBox.Icon.Information)
        message.setWindowTitle("Предварительная проверка обращения IB")
        message.setText(cases.ib_clarify_preflight_summary(self.case))
        report = str(self.case.ib_preflight_report or "").strip()
        if report:
            message.setDetailedText(report)
        message.setStandardButtons(QMessageBox.StandardButton.Ok)
        message.exec()

    def _on_ib_clarify_preflight_answer(self, phase: str, result: dict) -> None:
        """Persist a preflight report and advance only to the next lawful gate."""
        phase = str(phase or "").strip().lower()
        if not result or phase not in ("regulation", "competence"):
            return
        report = str(result.get("report") or "").strip()
        if phase == "regulation":
            self.case.ib_preflight_regulation = str(result.get("regulation") or "")
            self.case.ib_preflight_report = report
            self.cases.save(self.case)
            summary = ("Предварительная проверка IB — этап 1/2: регламент "
                       f"{self.case.ib_preflight_regulation}. Полный ответ "
                       "сохранён в папке дела. Сейчас отдельно выполняется "
                       "этап 2/2: компетенция и согласования; уточнение закрыто.")
            self.status.setText(summary)
            if hasattr(self, "intake_hint"):
                self.intake_hint.setText(summary)
                self.intake_hint.setStyleSheet("color: #7c83ff; font-size: 11px;")
            self._send_ib_clarify_preflight(
                str(self.case.ib_preflight_node or "1"), "competence")
            return
        self.case.ib_preflight_competence = str(result.get("competence") or "")
        self.case.ib_preflight_approval = str(result.get("approval") or "")
        self.case.ib_preflight_report = (
            str(self.case.ib_preflight_report or "").rstrip() + "\n\n" + report)
        self.cases.save(self.case)
        summary = ("Проверки IB завершены. Результаты по регламенту, "
                   "компетенции и согласованиям показаны в отдельном окне. "
                   "После подтверждения откроется «Уточнение»; отрицательный "
                   "или неизвестный результат не скрывает это окно, но ИИ "
                   "сможет предлагать только подтверждённые законом действия.")
        self.status.setText(summary)
        if hasattr(self, "intake_hint"):
            self.intake_hint.setText(summary)
            self.intake_hint.setStyleSheet("color: #7c83ff; font-size: 11px;")
        if cases.ib_clarify_preflight_complete(
                self.case, str(self.case.ib_preflight_node or "1")):
            self._show_ib_preflight_result()
            self._send_clarify_request(str(self.case.ib_preflight_node or "1"))

    def _send_adaptive_request(self) -> None:
        """«Адаптировать цепочку»: явная пересборка остатка этапа 2 (v68).

        Решение пользователя `smart`: без повода остаток цепочки автоматически
        не пересобирается — тогда прокурор запрашивает пересборку этой кнопкой.
        Ответ ИИ — только блок плана этапа 2; применяется он тем же путём, что
        и согласованный порядок (`apply_new_order`), поэтому выполненные
        подэтапы остаются на своих местах.
        """
        self._collect_case()
        if not ogp_stages.adaptive_active(self.case):
            QMessageBox.information(
                self, "Адаптировать цепочку",
                "Пересборка работает в адаптивном варианте цепочки: выберите в "
                "списке «Адаптивный вариант».\n\nУ дел, открытых из прежних "
                "версий, адаптивного варианта нет (они работают как раньше) — "
                "там порядок согласуется кнопкой «Согласовать порядок».")
            return
        if not self.case.current_plan():
            QMessageBox.information(self, "Адаптировать цепочку",
                                    "Порядка этапа 2 пока нет — сначала "
                                    "выполните этап 1.")
            return
        try:
            folder = dl.case_dir(self._documents_root(), self.case.number,
                                 self.case.doc_base)
            folder.mkdir(parents=True, exist_ok=True)
            request_text = cases.adaptive_request(self.case,
                                                  self._prosecutor_name())
            request_path = folder / "Адаптация цепочки (заявка).txt"
            request_path.write_text(request_text, encoding="utf-8")
            appeal_path = ai_request.write_appeal_file(
                folder, str(self.case.appeal_raw or ""), mode=self.mode)
            self.chat_txt_path = str(request_path)
            self.appeal_txt_path = str(appeal_path)
            self.cases.save(self.case)
            record = pending_send.build_record(
                kind="adaptive",
                request_text=request_text,
                # v89 (`clarify_chat_message`): заявка просит блок плана.
                message_text=ai_request.plan_message(
                    request_path.name, appeal_path.name, mode=self.mode),
                appeal_path=str(appeal_path),
                appeal_text=str(self.case.appeal_raw or ""),
                source_path=str(request_path),
                case_number=str(self.case.number),
                stage_kind="__adapt__",
                stage_index=2,
                document_kind="gov",
                mode=self.mode,
                # v100: режим этой формы задаёт общий Government-файл и
                # только собственную инструкцию функции на всех этапах.
                section=(instructions.SECTION_IB if modes.is_ib(self.mode)
                         else instructions.SECTION_GOVERNMENT),
                node_kind="__adapt__",
                title=f"Адаптация цепочки · {self._case_ref()}")
            mode, record = pending_send.enqueue(self._documents_root(), record)
        except Exception as exc:
            diag.exception("ui.gov.adaptive.pending")
            QMessageBox.warning(self, "Ошибка",
                                f"Не удалось отправить заявку адаптации: {exc}")
            return
        if mode != "saved":
            # v76 (решение пользователя `queue_fix`): адаптация не затирает
            # заявку в полёте — она в очереди и уйдёт следом.
            self._note_deferred(record, mode, "ui.gov.adaptive.deferred")
            return
        self.restart_requested.emit(record, str(request_path))
        self._mark_request_sent("Адаптация цепочки")

    def _skip_clarify(self) -> None:
        """«Достаточно — действовать по имеющейся информации» (решение `cap5`).

        Стоп-кран слоя уточнения: раунды по узлу закрываются, и главная кнопка
        снова зовёт следующий подэтап — порядок этапа 2 не блокируется
        (решение пользователя `optional`). Введённые в окне ответы при этом
        сохраняются и уйдут в ИИ со следующей заявкой.
        """
        kind = ogp_stages.clarify_target(self.case)
        if not kind:
            self.status.setText("Уточнение сейчас не предлагается")
            return
        self._collect_clarify_answers(kind)
        self.case.close_clarify(kind)
        self.cases.save(self.case)
        diag.event("ui.gov.clarify.skip", node=kind,
                   rounds=len(ogp_stages.clarify_rounds(self.case, kind)))
        self.status.setText(
            f"Уточнения по этапу {kind} закончены — действуем по имеющейся "
            "информации")
        self._refresh_case_view()
        self._sync_right_window()

    def _clarify_kind(self) -> str:
        """Узел, чьи уточнения показывает окно."""
        kind = str(getattr(self, "_clarify_node", "") or "").strip()
        if kind and (ogp_stages.clarify_rounds(self.case, kind)
                     or ogp_stages.clarify_ready(self.case, kind)):
            return kind
        return ogp_stages.clarify_target(self.case)

    def _toggle_clarify_window(self) -> None:
        """Показать/скрыть окно «Уточнение» (немодальное, как «Обстоятельства»)."""
        window = getattr(self, "clarify_window", None)
        if window is None:
            self.clarify_window = self._build_clarify_window()
            window = self.clarify_window
            self._watch_typing(window)
        if window.isVisible():
            window.hide()
            return
        self.show_clarify(self._clarify_kind())

    def show_clarify(self, kind: str = "") -> None:
        """Открыть окно «Уточнение» на узле (его зовёт и клиент после ответа)."""
        kind = str(kind or "").strip()
        if kind:
            self._clarify_node = kind
        # v85 (п.3, решение `node_or_substage`): окно запоминает узел, на
        # котором открыто, — по нему `_maybe_close_clarify_window` отличает
        # переход на другой узел от нового раунда на том же.
        self._clarify_opened_kind = str(self._clarify_kind() or "")
        window = getattr(self, "clarify_window", None)
        if window is None:
            self.clarify_window = self._build_clarify_window()
            window = self.clarify_window
            self._watch_typing(window)
        self._refresh_clarify_window()
        self._place_clarify_window()
        window.show()
        window.raise_()
        self._log_clarify_window_snapshot("show", self._clarify_kind())

    def close_clarify_window(self, kind: str = "") -> None:
        """Закрыть окно «Уточнение» без участия прокурора (v71).

        Решение пользователя `close_enough` по выгрузке «Постановление_70.7z»:
        если ИИ ответил «Сведений достаточно: уточнение не требуется», вопросов
        в раунде нет и окно закрывается само — в бою прокурор закрывал его
        руками (`ui.gov.clarify.skip rounds=4` в 17:04:11), а строка-констатация
        показывалась ему как вопрос со свободным ответом.

        Раунды узла при этом НЕ закрываются: стоп-кран «Достаточно — действовать
        по имеющейся информации» остаётся у прокурора, и он может запросить
        следующий раунд, если захочет уточнить что-то сам.
        """
        kind = str(kind or "").strip() or self._clarify_kind()
        window = getattr(self, "clarify_window", None)
        if window is None:
            return
        # v76 (решение пользователя `close_anyway`): окно закрывается ВСЕГДА —
        # проверки «окно видимо?» больше нет. Основание — выгрузка
        # «Постановление_76.7z» (узел 2.1): прокурор скрыл главную форму
        # горячкой в 16:00:21, ответ «Сведений достаточно» пришёл в 16:01:35, и
        # автозакрытие молча вышло — окно «Уточнение» дочернее (`QDialog(self)`),
        # поэтому при скрытой форме оно считается невидимым. В 16:01:39 прокурор
        # вернул форму, и окно вернулось вместе с ней, хотя дело уже знало, что
        # уточнение завершено (`enough_ai: true`, `closed: true`). `hide()`
        # ставит окну явный признак «скрыто», и при возврате формы оно больше не
        # всплывает. Для узлов 2.2 (16:04:34) и 3 (16:06:05) форма была видима —
        # там окно закрылось само, что и подтверждает причину.
        window.hide()
        diag.event("ui.gov.clarify.auto_closed", node=kind,
                   rounds=len(ogp_stages.clarify_rounds(self.case, kind))
                   if kind else 0)
        self._refresh_clarify_window()

    def _side_window_rect(self, wanted_w: int, wanted_h: int, min_w: int):
        """Куда поставить боковое окно: (left, top, width, height) (v70).

        Решение пользователя `narrow`: в выгрузке «Постановление_69-2.7z»
        форма стояла у правого края экрана (x=2091 при ширине 2560), справа
        оставалось 4 px, и окно «Постановления» сжималось до 900 px — область
        просмотра ≈587 px, автомасштаб 34 %, текст не читался.

        Порядок выбора места: справа от формы → слева от формы → по центру
        экрана. Ширина при этом держится расчётная (не меньше `min_w` и не
        шире экрана): окно не сжимается до 900 px только потому, что справа
        нет места. Слева от формы пусто — там живёт лишь окно «Обстоятельства»,
        которое прокурор открывает сам.
        """
        form = self.frameGeometry()
        screen = self.screen().availableGeometry() if self.screen() else None
        width = max(int(min_w), int(wanted_w))
        height = max(480, int(wanted_h))
        if screen is None:
            return int(form.right() + 12), int(form.top()), width, height
        width = max(480, min(width, int(screen.width()) - 24))
        height = max(480, min(height, int(screen.height()) - 24))
        gap = 12
        right_room = int(screen.right()) - int(form.right() + gap)
        left_room = int(form.left() - gap) - int(screen.left())
        if right_room >= width:
            left = int(form.right() + gap)
        elif left_room >= width:
            left = int(form.left() - gap) - width
        else:
            left = int(screen.left()) + max(
                0, (int(screen.width()) - width) // 2)
        top = int(form.top())
        if top + height > int(screen.bottom()):
            top = max(int(screen.top()), int(screen.bottom()) - height)
        return left, top, width, height

    def _place_clarify_window(self) -> None:
        """Ставит окно «Уточнение» справа от формы (слева — «Обстоятельства»).

        v69: окно не уже `CLARIFY_WINDOW_MIN_WIDTH` (780 px) — в v68 ширина
        была `max(480, форма // 2)` = 620 px, и подпись стоп-крана обрезалась,
        а варианты ответов ИИ (длинные юридические формулировки) приходилось
        дочитывать горизонтальной прокруткой.

        v70 (решение пользователя `narrow`): ширина считается и от экрана
        (`CLARIFY_WINDOW_SCREEN_FACTOR`), а место выбирает
        `_side_window_rect` — справа, слева или по центру. В выгрузке
        «Постановление_69-2.7z» окно открылось на минимуме 780 px (скриншот
        820 × 912 с рамкой) при экране 2560 px: 0.66 × ширины формы (453 px)
        = 299 px, а справа от формы, стоявшей у самого края, места не было.
        """
        window = getattr(self, "clarify_window", None)
        if window is None:
            return
        geometry = self.frameGeometry()
        screen = self.screen().availableGeometry() if self.screen() else None
        wanted = max(CLARIFY_WINDOW_MIN_WIDTH,
                     int(geometry.width() * CLARIFY_WINDOW_WIDTH_FACTOR))
        if screen is not None:
            wanted = max(wanted,
                         int(screen.width() * CLARIFY_WINDOW_SCREEN_FACTOR))
        left, top, width, height = self._side_window_rect(
            wanted, max(600, geometry.height()), CLARIFY_WINDOW_MIN_WIDTH)
        window.resize(width, height)
        window.move(left, top)
        diag.event("ui.gov.clarify_geometry", width=int(width),
                   height=int(height), left=int(left), top=int(top),
                   form_width=int(geometry.width()),
                   screen_width=int(screen.width()) if screen else 0)

    # ------------------------- v99: статическая форма материалов итогового «Дела»

    def open_dossier_links(self) -> None:
        """Открыть статическую форму ручных материалов шага «Дело» (v99)."""
        window = getattr(self, "dossier_links_window", None)
        if window is None:
            self.dossier_links_window = self._build_dossier_links_window()
            window = self.dossier_links_window
        self._refresh_dossier_links_window()
        self._place_dossier_links_window()
        window.show()
        window.raise_()

    def _build_dossier_links_window(self) -> QDialog:
        """Статическая форма ручных материалов, открываемая шагом «Дело» (v99)."""
        window = QDialog(self)
        window.setWindowTitle("Доказательства дела")
        window.setModal(False)
        window.setMinimumSize(DOSSIER_LINKS_WINDOW_MIN_WIDTH,
                              DOSSIER_LINKS_WINDOW_MIN_HEIGHT)
        layout = QVBoxLayout(window)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        head = QHBoxLayout()
        head.setSpacing(8)
        self.dossier_links_head = self._label("Доказательства", "Title")
        self.dossier_links_head.setWordWrap(True)
        head.addWidget(self.dossier_links_head, 1)
        self.dossier_links_close_btn = QPushButton("Скрыть")
        self.dossier_links_close_btn.setToolTip(
            "Скрыть форму без сохранения; заявка итогового «Дела» не отправляется")
        self.dossier_links_close_btn.clicked.connect(
            lambda _c=False: window.hide())
        head.addWidget(self.dossier_links_close_btn)
        layout.addLayout(head)

        note = self._label(
            "Статическая форма: здесь нет запросов к ИИ. Для каждой страницы "
            "PNG, видео и иного материала укажите подпись и прямой URL. Только "
            "эти записи станут гиперссылками раздела VI.", "Caption")
        note.setWordWrap(True)
        layout.addWidget(note)

        field_note = self._label(
            "Поля подписи и URL заполняются вручную. Для PNG-постановлений "
            "предусмотрена отдельная запись для каждой страницы.", "Caption")
        field_note.setWordWrap(True)
        layout.addWidget(field_note)

        # v99: список PNG-страниц — у каждой страницы собственные поля подписи
        # и URL; постоянная метка страницы не меняется при редактировании.
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        # v90 (побочная находка выгрузки «Постановление_90.7z»): enum PyQt6
        # пишется полностью — короткая форма `QScrollArea.NoFrame` роняла окно
        # «Уточнение дела…» на `AttributeError` (журнал сессии
        # 20261211-011710-5592-9edec8, стек 1578 → 2759 → 2810).
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        holder = QWidget()
        self._dossier_links_rows_layout = QVBoxLayout(holder)
        self._dossier_links_rows_layout.setContentsMargins(0, 0, 0, 0)
        self._dossier_links_rows_layout.setSpacing(6)
        self._dossier_links_rows_layout.addStretch()
        scroll.setWidget(holder)
        layout.addWidget(scroll, 1)

        video_row = QHBoxLayout()
        video_row.addWidget(self._label("Видеозапись — название:", "Caption"))
        self._dossier_video_caption = QLineEdit()
        self._dossier_video_caption.setPlaceholderText("Название видео")
        video_row.addWidget(self._dossier_video_caption, 1)
        video_row.addWidget(self._label("URL:", "Caption"))
        self._dossier_video_edit = QLineEdit()
        self._dossier_video_edit.setPlaceholderText("https://…")
        self._dossier_video_edit.setToolTip(
            f"Прямая ссылка, введённая "
            f"{modes.operator_role(self.mode, 'instrumental')}")
        video_row.addWidget(self._dossier_video_edit, 1)
        layout.addLayout(video_row)

        layout.addWidget(self._label("Доказательства — название и прямая ссылка:",
                                     "Caption"))
        other_holder = QWidget()
        self._dossier_other_rows_layout = QVBoxLayout(other_holder)
        self._dossier_other_rows_layout.setContentsMargins(0, 0, 0, 0)
        self._dossier_other_rows_layout.setSpacing(5)
        self._dossier_other_inputs = []
        self._dossier_other_rows_layout.addStretch()
        layout.addWidget(other_holder)
        self.dossier_add_material_btn = QPushButton("Добавить материал")
        self.dossier_add_material_btn.clicked.connect(
            lambda _c=False: self._append_dossier_other_row())
        layout.addWidget(self.dossier_add_material_btn)

        self.dossier_links_status = self._label("", "Caption")
        self.dossier_links_status.setWordWrap(True)
        layout.addWidget(self.dossier_links_status)

        buttons = QHBoxLayout()
        buttons.setSpacing(6)
        self.dossier_links_send_btn = QPushButton("Сохранить материалы")
        self.dossier_links_send_btn.setToolTip(
            "Сохранить только записи этой формы. Она не отправляет запрос и "
            "не обращается к ИИ.")
        self.dossier_links_send_btn.clicked.connect(
            lambda _c=False: self._dossier_links_submit())
        buttons.addWidget(self.dossier_links_send_btn)
        self.dossier_links_skip_btn = QPushButton("Материалов нет")
        self.dossier_links_skip_btn.setToolTip(
            "Продолжить без материалов: в разделе VI не будет гиперссылок.")
        self.dossier_links_skip_btn.clicked.connect(
            lambda _c=False: self._dossier_links_skip())
        buttons.addWidget(self.dossier_links_skip_btn)
        buttons.addStretch()
        layout.addLayout(buttons)
        return window

    def _place_dossier_links_window(self) -> None:
        """Ставит окно «Уточнение дела» рядом с формой (как «Уточнение»)."""
        window = getattr(self, "dossier_links_window", None)
        if window is None:
            return
        geometry = self.frameGeometry()
        wanted = max(DOSSIER_LINKS_WINDOW_MIN_WIDTH,
                     int(geometry.width() * CLARIFY_WINDOW_WIDTH_FACTOR))
        left, top, width, height = self._side_window_rect(
            wanted, max(DOSSIER_LINKS_WINDOW_MIN_HEIGHT, geometry.height()),
            DOSSIER_LINKS_WINDOW_MIN_WIDTH)
        window.resize(width, height)
        window.move(left, top)

    def _dossier_links_pages(self) -> list:
        """Страницы .png постановлений дела — строки окна (v87, п.1).

        Список даёт `gov_case.png_page_rows`: каждая строка — одна страница
        постановления (`file` — имя страницы в папке, `title` — название
        постановления целиком, `label` — строка ответа «… — 1 страница»).
        Страницы итогового дела (DJA-…) в список не попадают: раунд спрашивает
        адреса постановлений, из которых дело состоит.
        """
        try:
            return cases.png_page_rows(
                self._documents_root(), self.case,
                str(getattr(self.case, "doc_base", "") or ""))
        except Exception:
            diag.exception("ui.gov.dossier_links.pages")
            return []

    def import_dossier_links_from_history(self) -> bool:
        """v99: не импортировать ссылки из ответов ИИ в ручную форму."""
        return False

    def _rebuild_dossier_links_rows(self, answers: dict,
                                    captions: dict | None = None) -> None:
        """Строит поля подписи и URL для каждой страницы .png."""
        layout = getattr(self, "_dossier_links_rows_layout", None)
        if layout is None:
            return
        while layout.count() > 1:
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._dossier_links_inputs = []
        pages = self._dossier_links_pages()
        for page in pages:
            label = str(page.get("label") or page.get("file") or "").strip()
            file_name = str(page.get("file") or "").strip()
            caption_text = label
            if file_name and file_name != label:
                caption_text = f"{label} · файл: {file_name}"
            row = QHBoxLayout()
            row.setSpacing(6)
            caption = QLineEdit(str((captions or {}).get(label) or caption_text))
            caption.setPlaceholderText("Название материала / страницы")
            caption.setToolTip("Подпись станет текстом гиперссылки в VI")
            row.addWidget(caption, 1)
            field = QLineEdit()
            field.setPlaceholderText("https://…")
            field.setToolTip(
                f"Прямая ссылка, введённая "
                f"{modes.operator_role(self.mode, 'instrumental')}")
            field.setText(str((answers or {}).get(label, "") or ""))
            row.addWidget(field, 1)
            layout.insertLayout(layout.count() - 1, row)
            self._dossier_links_inputs.append((caption, field, label))
        if not pages:
            note = self._label(
                "Страниц .png в папке документов пока нет: впишите материалы и "
                "их адреса строками «Название: https://…».", "Caption")
            note.setWordWrap(True)
            layout.insertWidget(layout.count() - 1, note)

    def _dossier_links_rows_text(self) -> str:
        """Записи формы «Уточнение дела»: отдельные подпись и URL на материал."""
        rows: list = []
        for caption_edit, url_edit, _page_label in (
                getattr(self, "_dossier_links_inputs", None) or []):
            caption = str(caption_edit.text() or "").strip()
            url = str(url_edit.text() or "").strip()
            if caption or url:
                rows.append(f"{caption}: {url}")
        caption_edit = getattr(self, "_dossier_video_caption", None)
        video_caption = str(caption_edit.text() or "").strip() if caption_edit else ""
        url_edit = getattr(self, "_dossier_video_edit", None)
        video_url = str(url_edit.text() or "").strip() if url_edit else ""
        if video_caption or video_url:
            rows.append(f"{video_caption}: {video_url}")
        for caption_edit, url_edit in (getattr(self, "_dossier_other_inputs", None)
                                      or []):
            caption = str(caption_edit.text() or "").strip()
            url = str(url_edit.text() or "").strip()
            if caption or url:
                rows.append(f"{caption}: {url}")
        return "\n".join(rows)

    def _append_dossier_other_row(self, caption: str = "", url: str = "") -> None:
        """Добавить пару полей «название / ссылка» для произвольного материала."""
        layout = getattr(self, "_dossier_other_rows_layout", None)
        if layout is None:
            return
        row = QHBoxLayout()
        caption_edit = QLineEdit(str(caption or ""))
        caption_edit.setPlaceholderText("Название материала")
        url_edit = QLineEdit(str(url or ""))
        url_edit.setPlaceholderText("https://…")
        remove_btn = QPushButton("Удалить")
        pair = (caption_edit, url_edit)
        def remove_row():
            self._dossier_other_inputs = [item for item in self._dossier_other_inputs
                                          if item is not pair]
            while row.count():
                item = row.takeAt(0)
                widget = item.widget()
                if widget is not None:
                    widget.deleteLater()
            layout.removeItem(row)
        remove_btn.clicked.connect(remove_row)
        row.addWidget(caption_edit, 1)
        row.addWidget(url_edit, 1)
        row.addWidget(remove_btn)
        layout.insertLayout(max(0, layout.count() - 1), row)
        self._dossier_other_inputs.append(pair)

    def _refresh_dossier_links_window(self) -> None:
        """Показывает только ранее сохранённые записи статической формы."""
        row = getattr(self.case, "dossier_links", None) or {}
        saved_lines = [] if row.get("imported_from_clarify") else list(row.get("lines") or [])
        pages = self._dossier_links_pages()
        form_state = cases.dossier_form_state(row, pages)
        page_answers = form_state["page_answers"]
        page_captions = form_state["page_captions"]
        video_caption = form_state["video_caption"]
        video_url = form_state["video_url"]
        material_pairs = form_state["material_pairs"]
        self._rebuild_dossier_links_rows(page_answers, page_captions)
        video_caption_edit = getattr(self, "_dossier_video_caption", None)
        if video_caption_edit is not None:
            video_caption_edit.setText(video_caption)
        video_edit = getattr(self, "_dossier_video_edit", None)
        if video_edit is not None:
            video_edit.setText(video_url)
        self._dossier_other_inputs = []
        other_layout = getattr(self, "_dossier_other_rows_layout", None)
        if other_layout is not None:
            while other_layout.count() > 1:
                item = other_layout.takeAt(0)
                sublayout = item.layout()
                if sublayout is not None:
                    while sublayout.count():
                        child = sublayout.takeAt(0)
                        widget = child.widget()
                        if widget is not None:
                            widget.deleteLater()
        for caption, url in material_pairs:
            self._append_dossier_other_row(caption, url)
        if hasattr(self, "dossier_links_head"):
            self.dossier_links_head.setText(
                "Уточнение дела · материалы · "
                + modes.case_ref(self.mode, self.case.number))
        if hasattr(self, "dossier_links_status"):
            links = [str(link) for link in (row.get("links") or [])
                     if str(link or "").strip()]
            if row.get("skipped"):
                text = ("Сохранено: пользователь отметил отсутствие материалов. "
                        "Форма не отправляла запрос к ИИ.")
            elif links:
                text = (f"Сохранено записей со ссылками: {len(links)}. "
                        "Форма не отправляла запрос к ИИ.")
            elif self.case.dossier_links_due() or self.case.dossier_links_per_page_due():
                text = ("Заполните статические поля подписи и прямой ссылки, "
                        "затем сохраните форму. Запрос к ИИ отсюда не отправляется.")
            else:
                text = "Форма материалов сохранена; она не запускает запрос к ИИ."
            self.dossier_links_status.setText(text)

    def _dossier_links_finish(self, lines: list, links: list,
                              skipped: bool, note: str) -> None:
        """Сохранить форму и закрыть её; отправку делает следующий клик шага."""
        now = datetime.now().strftime("%d.%m.%Y %H:%M")
        try:
            page_rows = []
            for caption_edit, url_edit, source_label in (
                    getattr(self, "_dossier_links_inputs", None) or []):
                caption = str(caption_edit.text() or "").strip()
                url = str(url_edit.text() or "").strip()
                if caption and url:
                    page_rows.append({"source_label": str(source_label),
                                      "caption": caption, "url": url})
            video_caption_edit = getattr(self, "_dossier_video_caption", None)
            video_url_edit = getattr(self, "_dossier_video_edit", None)
            video_material = {
                "caption": str(video_caption_edit.text() or "").strip()
                           if video_caption_edit else "",
                "url": str(video_url_edit.text() or "").strip()
                       if video_url_edit else "",
            }
            self.case.set_dossier_links(
                answered=now, lines=list(lines), links=list(links),
                skipped=bool(skipped), text="\n".join(lines),
                page_rows=page_rows, video_material=video_material,
                imported_from_clarify=False, source="user_form")
            self.cases.save(self.case)
        except Exception:
            diag.exception("ui.gov.dossier_links.save")
            return
        diag.event("ui.gov.dossier_links.answered",
                   case=str(self.case.number), mode=str(self.mode or ""),
                   lines=int(len(lines)), links=int(len(links)),
                   skipped=bool(skipped))
        if hasattr(self, "status"):
            self.status.setText(note)
        window = getattr(self, "dossier_links_window", None)
        if window is not None:
            window.hide()
        self._refresh_dossier_links_state()
        self.dossier_links_answered.emit(str(self.case.number), self.mode)

    def _dossier_links_submit(self) -> None:
        """Сохранить вручную введённые подписи и URL; не запускать ИИ."""
        text = self._dossier_links_rows_text()
        raw_rows = [line.strip() for line in text.splitlines() if line.strip()]
        invalid = []
        for line in raw_rows:
            urls = [match.group(0).rstrip(".,;:")
                    for match in cases.DOSSIER_LINK_RE.finditer(line)]
            first_url = line.find(urls[0]) if urls else -1
            caption = line[:first_url].strip().rstrip(" :—–-") if first_url >= 0 else ""
            if not caption or len(urls) != 1:
                invalid.append(line)
        lines, links = cases.parse_dossier_links(text)
        if invalid or not links:
            QMessageBox.information(
                self, "Уточнение дела",
                "Для каждой записи заполните название материала и ровно одну "
                "прямую ссылку http:// или https://. Неполная запись: "
                + (invalid[0] if invalid else "ссылок пока нет"))
            return
        self._dossier_links_finish(
            lines, links, False,
            f"Сохранено материалов: {len(links)}. Форма не отправляла запрос к ИИ.")

    def _dossier_links_skip(self) -> None:
        """Сохранить выбор пользователя «материалов нет» без запроса к ИИ."""
        # An explicit «no materials» choice clears incomplete/partially entered
        # rows rather than silently mixing them into the final dossier.
        lines, links = [], []
        self._dossier_links_finish(
            lines, links, True,
            "Сохранено: пользователь отметил, что материалов нет. Запрос к ИИ не отправлялся.")

    def _build_clarify_window(self) -> QDialog:
        """Окно «Уточнение»: два слоя (вопросы ИИ и свободный ввод) (v68).

        Пользователь: «адаптивное диалоговое окно… поля вопросов от ИИ и поля
        ввода ответов прокурора… в том же окне — отдельный слой „Что стало
        известно (ввод прокурора)“ для общей информации вне вопросов». Окно
        немодальное, по образцу «Обстоятельств»: прокурор видит и форму, и
        цепочку.
        """
        window = QDialog(self)
        window.setWindowTitle("Уточнение")
        window.setWindowFlags(
            Qt.WindowType.Window
            | Qt.WindowType.WindowStaysOnTopHint
        )
        window.setStyleSheet(_dark_style())
        window.setMinimumSize(560, 640)
        layout = QVBoxLayout(window)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(6)

        head = QHBoxLayout()
        head.addWidget(self._label("Уточнение", "Title"))
        self.clarify_round_caption = self._label("", "Caption")
        head.addWidget(self.clarify_round_caption)
        head.addStretch()
        self.clarify_close_btn = QPushButton("Скрыть")
        self.clarify_close_btn.setToolTip(
            "Скрыть окно (вернуть — кнопкой «Уточнение…» в цепочке этапов)")
        self.clarify_close_btn.clicked.connect(lambda _c=False: window.hide())
        head.addWidget(self.clarify_close_btn)
        layout.addLayout(head)

        self.clarify_head = self._label("", "Section")
        self.clarify_head.setWordWrap(True)
        layout.addWidget(self.clarify_head)

        # v72 (замечание пользователя по выгрузке «Постановление_72.7z»: «сделай
        # анимированное окно ожидания в „Уточнение…“, если вопросы ещё не
        # пришли»): пока заявка в полёте, под заголовком живёт индикатор —
        # прогресс-полоса в неопределённом режиме (бегущий сегмент рисует сама
        # Qt, без таймера) и подпись с прошедшими секундами (таймер раз в
        # секунду). Прокурор видит, что клиент ЖДЁТ ответ, а не завис.
        self.clarify_wait_bar = QProgressBar()
        self.clarify_wait_bar.setRange(0, 0)      # неопределённый режим
        self.clarify_wait_bar.setTextVisible(False)
        self.clarify_wait_bar.setFixedHeight(8)
        self.clarify_wait_bar.hide()
        layout.addWidget(self.clarify_wait_bar)
        self.clarify_wait_note = self._label("", "Caption")
        self.clarify_wait_note.setWordWrap(True)
        self.clarify_wait_note.hide()
        layout.addWidget(self.clarify_wait_note)
        self._clarify_wait_timer = QTimer(self)
        self._clarify_wait_timer.setInterval(1000)
        self._clarify_wait_timer.timeout.connect(self._tick_clarify_wait)

        actor_gen = modes.operator_role(self.mode, "genitive")
        layout.addWidget(self._label(
            f"Слой 1. Вопросы ИИ и ответы {actor_gen}", "Section"))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setStyleSheet(
            "QScrollArea { border: none; background: transparent; }")
        holder = QWidget()
        self.clarify_questions_box = QVBoxLayout(holder)
        self.clarify_questions_box.setContentsMargins(0, 0, 0, 0)
        self.clarify_questions_box.setSpacing(8)
        self.clarify_questions_box.addStretch()
        scroll.setWidget(holder)
        # v70 (решение пользователя `remove`): слой 1 — это ВОПРОСЫ, а не
        # дамп ответа. Read-only поле «Ответ ИИ (текстом, только чтение)»
        # убрано: в выгрузке «Постановление_69-2.7z» именно оно показывало
        # «кашу» из пяти вопросов, на которые нельзя было ответить (клик по
        # варианту и своё поле живут в `_build_question_rows`). Освободившееся
        # место отдано вопросам, полный текст ответа остаётся в файле
        # «Уточнение N-2 (ИИ-ответ).txt» в папке подэтапа.
        layout.addWidget(scroll, 4)

        self.clarify_status = self._label("", "Caption")
        self.clarify_status.setWordWrap(True)
        layout.addWidget(self.clarify_status)

        layout.addWidget(self._label(
            f"Слой 2. Что стало известно (ввод {actor_gen})", "Section"))
        self.clarify_known = self._text_area(
            "Общая информация по этапу вне вопросов: документы, даты, номера, "
            "результаты действий", 100)
        self.clarify_known.textChanged.connect(self._on_clarify_known_changed)
        layout.addWidget(self.clarify_known, 2)
        hint = self._label(
            "Ответы раунда уходят в дело отдельным разделом заявки "
            "(«УТОЧНЕНИЯ ПОДЭТАПА (вопрос — ответ)»): поле «Что стало "
            "известно» в «Обстоятельствах» не меняется, поэтому документ этапа "
            "не устаревает и лишнего запроса не будет.", "Caption")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        buttons = QHBoxLayout()
        buttons.setSpacing(6)
        self.clarify_send_btn = QPushButton("Отправить ответы")
        self.clarify_send_btn.setToolTip(
            "Записать ответы в дело, отправить их ИИ следующим раундом "
            "уточнения и тут же нажать «Достаточно — действовать по имеющейся "
            "информации»: раунды по этапу закрываются, лишних заявок нет "
            "(v85, пункт 3 обратной связи)")
        self.clarify_send_btn.clicked.connect(
            lambda _c=False: self._clarify_send_answers())
        buttons.addWidget(self.clarify_send_btn)
        # v85 (пункт 3 «Обратная связь.docx» из выгрузки «Постановление_85.7z»,
        # решение пользователя `silent_after_send`): стоп-кран стоит В ОДНОМ
        # РЯДУ с кнопкой ответа на вопросы — «поставить в один ряд с кнопкой
        # ответа на вопросы; если нажата кнопка ответа на вопрос — то и эта».
        # v69 вынес его в отдельный ряд на всю ширину, потому что в v68 три
        # кнопки в ряду обрезали подпись при ширине окна 620 px; теперь окно
        # не уже CLARIFY_WINDOW_MIN_WIDTH (780 px, v70), а подпись растягивает
        # ряд (`buttons.addWidget(..., 1)`), поэтому обрезания нет.
        self.clarify_enough_btn = QPushButton(ogp_stages.CLARIFY_ENOUGH)
        self.clarify_enough_btn.setToolTip(
            "Остановить уточнения по этому этапу и идти дальше по цепочке. "
            "Доступна всегда, в том числе на первом раунде. «Отправить ответы» "
            "нажимает её сама")
        self.clarify_enough_btn.clicked.connect(
            lambda _c=False: self._clarify_enough())
        buttons.addWidget(self.clarify_enough_btn, 1)
        self.clarify_retry_btn = QPushButton("Повторить уточнение")
        self.clarify_retry_btn.setToolTip(
            "Попросить ИИ задать вопросы ещё раз (например, если блок вопросов "
            "пришёл неразобранным)")
        self.clarify_retry_btn.clicked.connect(
            lambda _c=False: self._clarify_retry())
        buttons.addWidget(self.clarify_retry_btn)
        buttons.addStretch()
        layout.addLayout(buttons)
        return window

    def _clarify_waiting_for(self, kind: str) -> dict:
        """Заявка уточнения по этому узлу ещё в полёте (решение `send_banner`)."""
        waiting = dict(getattr(self, "_clarify_waiting", None) or {})
        if not waiting or str(waiting.get("kind", "")) != str(kind or ""):
            return {}
        sent_at = float(waiting.get("sent_at") or 0.0)
        if sent_at and (time.time() - sent_at) > CLARIFY_WAIT_TIMEOUT:
            # Ответ так и не пришёл (или клиент его не узнал): окно больше не
            # «ждёт», а показывает раунд — стоп-кран обязан остаться доступным.
            self._clarify_waiting = {}
            return {}
        return waiting

    def _clarify_answer_file_note(self, kind: str = "") -> str:
        """Ссылка на файл с полным текстом ответа ИИ (v70, решение `remove`).

        Read-only поля «Ответ ИИ (текстом, только чтение)» в окне больше нет,
        поэтому подписи пустого слоя 1 не могут говорить «текст ответа ниже»:
        они называют файл в папке подэтапа, где ответ сохранён целиком.
        """
        label = ogp_stages.clarify_label(self.case, kind) if kind else ""
        # v84 (находка 1): подпись файла ответа — в нумерации режима.
        shown = ogp_stages.shown_clarify_label(self.case, label)
        name = f"Уточнение {shown} (ИИ-ответ).txt" if shown else \
            "Уточнение N-2 (ИИ-ответ).txt"
        return f"Полный текст ответа ИИ — в файле «{name}» в папке этапа."

    def _clarify_empty_note(self, kind: str, data: dict, rounds: list,
                            waiting: dict) -> str:
        """Подпись пустого слоя 1 — по факту, а не одна на все случаи (v69).

        В v68 при любом пустом слое окно писало «Вопросов пока нет. Нажмите
        главную кнопку «Этап 2.1-2 (уточнение)»» — в том числе когда заявка уже
        отправлена или когда ИИ ответил неразобранным блоком. Прокурор нажимал
        кнопку ещё раз и получал второй такой же ответ (выгрузка 68: две заявки
        уточнения в 17:02:35 и 17:04:16).
        """
        if waiting:
            return ("Ждём ответ ИИ: как только он придёт, вопросы появятся "
                    "здесь, а окно обновится само.")
        if data.get("unparsed") and not rounds:
            return ("ИИ прислал блок уточнения в "
                    + str(data.get("unparsed", ""))
                    + ", но вопросы в нём разобрать не удалось. "
                    + self._clarify_answer_file_note(kind)
                    + " «Повторить уточнение» отправит ту же заявку ещё "
                      "раз (она теперь содержит дословный образец блока), а "
                      "«Достаточно» — продолжит порядок цепочки.")
        if data.get("petition_defaults_only") and not rounds:
            return ("Вопросы о фиксированных реквизитах ходатайства пропущены. "
                    "Окно оставлено открытым: автоматическое закрытие возможно "
                    "только по точному маркеру ИИ.")
        if data.get("repeated_only") and not rounds:
            return ("Новых вопросов нет: повторы пропущены, но точного маркера "
                    "завершения ИИ не прислал. Окно оставлено открытым. "
                    + self._clarify_answer_file_note(kind))
        if data.get("enough") and not rounds:
            return ("ИИ не вернул точный маркер «Сведений достаточно: уточнение "
                    "не требуется». Окно оставлено открытым; проверьте полный "
                    "ответ: " + self._clarify_answer_file_note(kind))
        archived = (self.case.archived_clarification(kind)
                    if kind and hasattr(self.case, "archived_clarification")
                    else {})
        if archived:
            return ("План цепочки изменился. Предыдущий раунд уточнения по "
                    f"«{archived.get('source_title') or archived.get('source_node')}» "
                    "сохранён в истории и не перенесён на другой шаг. "
                    "Проверьте сохранённый файл ответа ИИ в папке прежнего шага; "
                    "текущий слой не содержит вопросов для нового шага.")
        if not kind:
            return ""
        # v87.1: имя главной кнопки — в нумерации окна.
        return ("Вопросов пока нет. Нажмите главную кнопку «"
                + ogp_stages.clarify_caption(self.case)
                + "» — ИИ задаст вопросы по этому этапу.")

    def _refresh_clarify_buttons(self, kind: str, data: dict, rounds: list,
                                 questions, waiting: dict | None = None) -> None:
        """Доступность кнопок окна — отдельно от перестройки вопросов (v69).

        «Отправить ответы» доступна и БЕЗ вопросов, если прокурор заполнил слой
        2: `_clarify_send_answers` умеет отправить один свободный ввод, а в v68
        кнопка требовала вопросов и оставалась заблокированной (описание окна в
        выгрузке 68, пункт 6: «неактивная (заблокированная) кнопка»).
        """
        if waiting is None:
            waiting = self._clarify_waiting_for(kind)
        enough = bool(data.get("closed"))
        # v88 (решение `no_round_limit`): потолка раундов нет, поэтому
        # «Повторить отправку» не блокируется числом пройденных раундов.
        cap = False
        known = ""
        if hasattr(self, "clarify_known"):
            known = self.clarify_known.toPlainText().strip()
        if hasattr(self, "clarify_send_btn"):
            self.clarify_send_btn.setEnabled(
                bool(kind) and not enough and not waiting
                and (bool(questions) or bool(known)))
        if hasattr(self, "clarify_retry_btn"):
            self.clarify_retry_btn.setEnabled(
                bool(kind) and not enough and not cap and not waiting)
        if hasattr(self, "clarify_enough_btn"):
            # Решение пользователя `cap5`: стоп-кран доступен всегда, в том
            # числе на первом раунде и пока заявка в полёте, — слой уточнения
            # не блокирует порядок этапа 2 (решение `optional`).
            self.clarify_enough_btn.setEnabled(bool(kind) and not enough)

    def _refresh_clarify_send_state(self) -> None:
        """Пересчитать только кнопки окна (зовётся при печати в слое 2)."""
        kind = self._clarify_kind()
        if not kind or getattr(self, "clarify_window", None) is None:
            return
        data = ogp_stages.clarify_data(self.case, kind)
        rounds = ogp_stages.clarify_rounds(self.case, kind)
        row = dict(rounds[-1]) if rounds else {}
        questions = [item for item in (row.get("questions") or [])
                     if isinstance(item, dict)]
        self._refresh_clarify_buttons(kind, data, rounds, questions)

    def _refresh_clarify_window(self) -> None:
        """Рисует раунд узла: вопросы, ответы прокурора, текст ИИ, кнопки.

        v69 (решение пользователя `send_banner`): пока заявка уточнения в
        полёте, окно показывает плашку ожидания, а не пустой слой вопросов;
        после ответа рисует разобранные вопросы либо — если блок не разобрался
        — честную подпись и текст ответа ИИ.
        """
        window = getattr(self, "clarify_window", None)
        if window is None:
            return
        if self._ui_busy():
            # v67 (п.2): пока открыт popup или прокурор печатает, окно не
            # перестраивается — иначе ввод теряется.
            self._defer_sync("clarify_window")
            return
        self._sync_pending = False
        kind = self._clarify_kind()
        waiting = self._clarify_waiting_for(kind)
        self._sync_clarify_wait_ui(waiting)
        data = ogp_stages.clarify_data(self.case, kind) if kind else {}
        rounds = ogp_stages.clarify_rounds(self.case, kind) if kind else []
        row = dict(rounds[-1]) if rounds else {}
        questions = [dict(item) for item in (row.get("questions") or [])
                     if isinstance(item, dict)]
        # v87.1 (работа над ошибками), v88 (решения `flat_chain` и
        # `ai_names_first_step_decree`): подпись окна говорит СКВОЗНЫМ номером
        # шага («шаг 2»), а не служебным «подэтап 2.1» и не нумерацией режима
        # «подэтап 1.1». У постановления прокурора узел «1» шага не имеет —
        # это описание ситуации, а узел «3» в этом режиме — последний шаг
        # «Дело».
        decree = modes.is_decree(self.mode)
        if not kind:
            where = ""
        elif str(kind) == "3":
            where = ("последний шаг «Дело»" if decree else
                     (steps.row_label(self.case, "3")
                      or "шаг завершения обращения").lower())
        elif str(kind) == "1" and decree:
            where = steps.SITUATION_WORD.lower()
        else:
            where = (ogp_stages.shown_kind(self.case, kind)
                     or f"узел {kind}").lower()
        # Подпись карточки должна обозначать текущий/отправленный раунд.
        # `clarify_label` без сохранённого раунда показывает следующий номер,
        # поэтому для окна берём метку последнего раунда или заявки в полёте.
        round_label = (ogp_stages.clarify_current_label(
            self.case, kind, waiting) if kind else "")
        if hasattr(self, "clarify_head"):
            if not kind:
                self.clarify_head.setText(
                    "Уточнение сейчас не предлагается: сначала вынесите "
                    "постановление шага (раунд «N-2»).")
            elif waiting:
                self.clarify_head.setText(
                    f"{where} · раунд {round_label} — заявка "
                    f"отправлена в {waiting.get('when', '')}, ждём ответ ИИ")
            else:
                self.clarify_head.setText(
                    f"{where} · раунд {round_label} "
                    f"({ogp_stages.clarify_limit_text(len(rounds))})")
        if hasattr(self, "clarify_round_caption"):
            # v89 (`row_numbered`): узел «1» режима прокурора — Шаг 1, и
            # подпись раунда печатается целиком: «Шаг 1 — Описание ситуации».
            if decree and str(kind) == "1":
                caption = (steps.row_label(self.case, kind)
                           or steps.caption_by_case(self.case, kind)
                           or steps.SITUATION_WORD)
            else:
                caption = steps.caption_by_case(self.case, kind)
            self.clarify_round_caption.setText(
                f"{caption} — раунд {round_label}" if kind and caption else "")
        self._build_question_rows(
            questions, row,
            self._clarify_empty_note(kind, data, rounds, waiting))
        # v70 (решение `remove`): read-only поля «Ответ ИИ (текстом)» в окне
        # больше нет — слой 1 показывает только вопросы, варианты и поле
        # своего ответа. Текст ответа ИИ лежит в деле (`ai_text` /
        # `enough_text` / `unparsed_text`) и в файле «Уточнение N-2
        # (ИИ-ответ).txt», а окно на него лишь ссылается в подписи.
        if hasattr(self, "clarify_known"):
            known = str(row.get("known", "") or "")
            if self.clarify_known.toPlainText() != known:
                self.clarify_known.blockSignals(True)
                self.clarify_known.setPlainText(known)
                self.clarify_known.blockSignals(False)
        if hasattr(self, "clarify_status"):
            self.clarify_status.setText(
                self._clarify_status_text(kind, data, rounds, waiting))
            self.clarify_status.setStyleSheet(
                "color: #7c83ff; font-size: 11px;" if waiting else "")
        self._refresh_clarify_buttons(kind, data, rounds, questions, waiting)
        self._maybe_close_clarify_window(kind, rounds, questions, waiting)
        self._log_clarify_window_snapshot("refresh", kind, row, waiting)

    def _log_clarify_window_snapshot(self, reason: str = "refresh",
                                     kind: str = "", row: dict = None,
                                     waiting: dict = None) -> None:
        """Записать фактическое содержимое окна уточнения в diagnostic.jsonl.

        Пользовательский отзыв v95 просит видеть, какие вопросы и поля реально
        показались, что было выбрано/введено, и в каком состоянии были кнопки.
        Это специальная запись только для окна «Уточнение»; обычные логи
        ответов ИИ по-прежнему не сохраняют полные тексты ответа.
        """
        window = getattr(self, "clarify_window", None)
        if window is None:
            return
        if not isinstance(row, dict):
            current_kind = str(kind or self._clarify_kind() or "")
            rounds = (ogp_stages.clarify_rounds(self.case, current_kind)
                      if current_kind else [])
            row = dict(rounds[-1]) if rounds else {}
        if not isinstance(waiting, dict):
            waiting = self._clarify_waiting_for(str(kind or self._clarify_kind() or ""))
        def text_parts(value):
            text = str(value or "")
            return [text[index:index + 300]
                    for index in range(0, len(text), 300)] or [""]

        questions = []
        for widget in (getattr(self, "clarify_widgets", None) or []):
            if not isinstance(widget, dict):
                continue
            buttons = list(widget.get("buttons") or [])
            values = [str(item or "") for item in (widget.get("values") or [])]
            selected = []
            for index, button in enumerate(buttons):
                try:
                    if button.isChecked():
                        selected.append(values[index] if index < len(values)
                                        else str(button.text() or ""))
                except Exception:
                    continue
            own = widget.get("own")
            question_text = str(widget.get("question") or "")
            free_answer = str(own.text() or "") if own is not None else ""
            questions.append({
                "number": int(widget.get("n") or 0),
                "question": question_text,
                "question_parts": text_parts(question_text),
                "type": str(widget.get("type") or ""),
                "options": values,
                "options_parts": [text_parts(value) for value in values],
                "selected": selected,
                "selected_parts": [text_parts(value) for value in selected],
                "free_answer": free_answer,
                "free_answer_parts": text_parts(free_answer),
            })
        known_widget = getattr(self, "clarify_known", None)
        snapshot = {
            "reason": str(reason or "refresh"),
            "case": str(getattr(self.case, "number", "") or ""),
            "node": str(kind or self._clarify_kind() or ""),
            "window_visible": bool(window.isVisible()),
            "round": str(row.get("label") or ""),
            "round_number": int(row.get("n") or 0),
            "waiting": bool(waiting),
            "header": (str(self.clarify_head.text())
                       if hasattr(self, "clarify_head") else ""),
            "caption": (str(self.clarify_round_caption.text())
                        if hasattr(self, "clarify_round_caption") else ""),
            "status": (str(self.clarify_status.text())
                       if hasattr(self, "clarify_status") else ""),
            "known_text": (str(known_widget.toPlainText())
                           if known_widget is not None else ""),
            "known_text_parts": text_parts(
                str(known_widget.toPlainText()) if known_widget is not None else ""),
            "questions": questions,
            "ai_text_chars": len(str(row.get("ai_text") or "")),
            "send_enabled": bool(getattr(self, "clarify_send_btn", None)
                                  and self.clarify_send_btn.isEnabled()),
            "enough_enabled": bool(getattr(self, "clarify_enough_btn", None)
                                    and self.clarify_enough_btn.isEnabled()),
            "retry_enabled": bool(getattr(self, "clarify_retry_btn", None)
                                   and self.clarify_retry_btn.isEnabled()),
        }
        signature = json.dumps(snapshot, ensure_ascii=False, sort_keys=True)
        previous = getattr(self, "_last_clarify_window_snapshot", "")
        if reason == "refresh" and signature == previous:
            return
        self._last_clarify_window_snapshot = signature
        # Ordinary diagnostics contain metadata only.  User-selected values,
        # free answers, question prose and AI-provided context stay out of logs.
        safe_questions = [{
            "number": int(item.get("number") or 0),
            "type": str(item.get("type") or ""),
            "option_count": len(item.get("options") or []),
            "selected_count": len(item.get("selected") or []),
            "free_answer_present": bool(item.get("free_answer")),
        } for item in questions]
        diag.event(
            "ui.gov.clarify.snapshot",
            reason=snapshot["reason"],
            node=snapshot["node"],
            window_visible=snapshot["window_visible"],
            round_number=snapshot["round_number"],
            waiting=snapshot["waiting"],
            ai_text_chars=snapshot["ai_text_chars"],
            question_count=len(safe_questions),
            selected_count=sum(item["selected_count"] for item in safe_questions),
            free_answer_count=sum(item["free_answer_present"] for item in safe_questions),
            send_enabled=snapshot["send_enabled"],
            enough_enabled=snapshot["enough_enabled"],
            retry_enabled=snapshot["retry_enabled"],
        )
        for question in safe_questions:
            diag.event("ui.gov.clarify.question",
                       node=snapshot["node"],
                       number=question["number"],
                       type=question["type"],
                       option_count=question["option_count"],
                       selected_count=question["selected_count"],
                       free_answer_present=question["free_answer_present"])

    def _maybe_close_clarify_window(self, kind: str, rounds: list,
                                    questions: list, waiting: dict) -> None:
        """Close only after the exact AI completion marker is stored."""
        window = getattr(self, "clarify_window", None)
        if window is None or waiting:
            return
        try:
            kind = str(kind or "")
            node = dict((self.case.work_nodes or {}).get(kind) or {}) if kind else {}
            clarify = dict(node.get("clarify") or {})
            exact_completion = (
                bool(clarify.get("enough_ai"))
                and ogp_chain.clarify_enough(str(clarify.get("text") or "")))
            if not exact_completion or not window.isVisible():
                return
            opened = str(getattr(self, "_clarify_opened_kind", "") or "")
            self._clarify_opened_kind = ""
            window.hide()
            diag.event("ui.gov.clarify.autoclose", node=kind, opened=opened,
                       reason="ИИ вернул точный маркер достаточности")
            if hasattr(self, "status"):
                self.status.setText(
                    "Окно «Уточнение» закрыто: получен точный маркер ИИ о "
                    "достаточности сведений")
        except Exception:
            diag.exception("ui.gov.clarify.autoclose")

    def _sync_clarify_wait_ui(self, waiting: dict | None) -> None:
        """Анимированный индикатор ожидания ответа ИИ (v72).

        Полоса в неопределённом режиме (`setRange(0, 0)`) анимируется силами
        Qt; подпись раз в секунду обновляет прошедшее время. Индикатор живёт
        только пока заявка уточнения в полёте и окно видно: ответ пришёл —
        `_clarify_waiting` снят, полоса спрятана, таймер остановлен.
        """
        bar = getattr(self, "clarify_wait_bar", None)
        note = getattr(self, "clarify_wait_note", None)
        timer = getattr(self, "_clarify_wait_timer", None)
        if bar is None or note is None:
            return
        if waiting:
            bar.show()
            note.show()
            self._tick_clarify_wait()
            if timer is not None and not timer.isActive():
                timer.start()
            return
        bar.hide()
        note.hide()
        if timer is not None:
            timer.stop()

    def _tick_clarify_wait(self) -> None:
        """Раз в секунду: сколько уже ждём ответ ИИ (v72)."""
        timer = getattr(self, "_clarify_wait_timer", None)
        note = getattr(self, "clarify_wait_note", None)
        window = getattr(self, "clarify_window", None)
        waiting = self._clarify_waiting_for(self._clarify_kind())
        if not waiting or note is None or (window is not None
                                           and not window.isVisible()):
            if timer is not None:
                timer.stop()
            return
        seconds = max(0, int(time.time() - float(waiting.get("sent_at") or 0)))
        note.setText(
            f"Заявка в полёте: прошло {seconds} с после отправки "
            f"(в {waiting.get('when', '')}). Как только ответ ИИ придёт, "
            "вопросы появятся в слое 1, а окно закроется само только при "
            "точной фразе «Сведений достаточно: уточнение не требуется».")

    def _clarify_status_text(self, kind: str, data: dict, rounds: list,
                             waiting: dict | None = None) -> str:
        if not kind:
            return ""
        if waiting:
            return (f"Заявка «Уточнение {waiting.get('label', '')}» отправлена "
                    f"в {waiting.get('when', '')} — ждём ответ ИИ. Окно "
                    "обновится само: вопросы появятся в слое 1. Окно закроется "
                    "только при точном маркере «Сведений достаточно: уточнение не требуется». До ответа "
                    "«Отправить ответы» и «Повторить уточнение» заблокированы, "
                    "а идти дальше по цепочке можно и сейчас — главная кнопка "
                    "этапа или стоп-кран «Достаточно».")
        if data.get("closed"):
            return ("Уточнения по этапу закончены: " +
                    str(data.get("closed_when", "") or "") +
                    " — действуем по имеющейся информации.")
        if not rounds:
            if data.get("unparsed"):
                return ("ИИ ответил в " + str(data.get("unparsed", "")) +
                        ", но блок вопросов не разобрался. " +
                        self._clarify_answer_file_note(kind) +
                        " «Повторить уточнение» — та же заявка ещё раз, "
                        "«Достаточно» — идти дальше по цепочке.")
            if data.get("petition_defaults_only"):
                return ("Реквизиты ходатайства подставляются автоматически; "
                        "точного маркера завершения ИИ нет, окно оставлено открытым.")
            if data.get("repeated_only"):
                return ("Повторные вопросы пропущены, но точного маркера "
                        "завершения ИИ нет — окно оставлено открытым.")
            if data.get("enough"):
                return ("ИИ не вернул точный маркер «Сведений достаточно: "
                        "уточнение не требуется». Окно оставлено открытым. "
                        + self._clarify_answer_file_note(kind))
            archived = (self.case.archived_clarification(kind)
                        if kind and hasattr(self.case, "archived_clarification")
                        else {})
            if archived:
                return ("План изменён: прежний раунд уточнения по «"
                        + str(archived.get("source_title")
                              or archived.get("source_node") or kind)
                        + "» сохранён в истории, но относится к удалённому или "
                          "переименованному шагу. Проверьте файл ответа в папке "
                          "прежнего шага; он не прикреплён к текущему узлу.")
            # v87.1: имя главной кнопки прокурор видит в нумерации окна
            # («Этап 1.1-2 (уточнение)» в надзорном режиме, а не «2.1-2»).
            return ("Вопросов пока нет. Нажмите главную кнопку «"
                    + ogp_stages.clarify_caption(self.case)
                    + "» — ИИ задаст вопросы по этому этапу.")
        row = rounds[-1]
        if row.get("answers") and not row.get("answered"):
            return (f"Ранее данные ответы ({int(row.get('prefilled_count') or 0)}) "
                    "подставлены в поля текущего раунда. Проверьте их, при "
                    "необходимости измените и нажмите «Отправить ответы».")
        if row.get("answers"):
            return ("Ответы раунда " + ogp_stages.shown_clarify_label(
                        self.case, row.get("label", "")) +
                    " отправлены " + str(row.get("answered", "") or "") +
                    ". Ждём ответ ИИ или нажмите «Достаточно», чтобы идти "
                    "дальше по цепочке.")
        if data.get("enough"):
            return ("ИИ не вернул точный маркер «Сведений достаточно: уточнение "
                    "не требуется». Окно оставлено открытым.")
        return "Ответьте на вопросы и нажмите «Отправить ответы»."

    def _option_box(self, option: str, inner, chosen: list,
                    exclusive: bool, picker=None):
        """Строка варианта: галочка-индикатор + подпись с переносом (v75).

        v75 (выгрузка «Постановление_74.7z», сессия
        `20261202-131401-19084-2d7630`): перенос длинного варианта делает
        `QLabel` — это единственный виджет Qt с `setWordWrap`. Ни у
        `QCheckBox`, ни у `QRadioButton` такого метода нет: оба наследуются от
        `QAbstractButton`. Поэтому вызов переноса у галочки в v72–v74 ронял
        окно «Уточнение» с `AttributeError` на первом же вопросе с вариантами
        (`_build_question_rows`, ветка «один вариант»): ИИ задал четыре
        вопроса (`gov.clarify.applied`, `questions: 4`), строки
        не построились, а исключение проглотил `try/except` в
        `main._apply_gov_clarify` — прокурор видел пустое окно без ошибки, а
        повторное открытие кнопки «Уточнение» падало уже без перехвата
        (`sys.excepthook`).

        Текст варианта поэтому живёт в подписи, галочка остаётся пустым
        индикатором, клик по подписи перебрасывается на галочку фильтром
        событий (`eventFilter`, карта `_clarify_label_boxes`), а значение
        варианта хранится в `clarify_widgets[...]["values"]` — `button.text()`
        теперь пустой.
        """
        row = QWidget()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        widget = QCheckBox("")
        if exclusive:
            # Единственность выбора даёт эксклюзивная группа (v73), а круглый
            # индикатор — стиль окна: внешне это по-прежнему радиокнопка.
            widget.setStyleSheet(CLARIFY_SINGLE_CHOICE_STYLE)
            widget.setChecked(bool(chosen) and option == chosen[0])
            if picker is not None:
                picker.addButton(widget)
        else:
            widget.setChecked(option in chosen)
        label = QLabel(option)
        label.setWordWrap(True)          # v72: перенос вариантов по ширине
        # Клик по подписи обязан отмечать вариант: фильтр событий окна ловит
        # нажатие на QLabel и перебрасывает его на галочку (`eventFilter`).
        # `_watch_typing(group)` ставит тот же фильтр на все дочерние виджеты,
        # но здесь ставим явно — строка варианта должна быть кликабельной, даже
        # если её построили до вызова `_watch_typing`.
        label.installEventFilter(self)
        lay.addWidget(widget)
        lay.addWidget(label, 1)
        inner.addWidget(row)
        self._clarify_label_boxes[label] = (widget, bool(exclusive))
        return widget

    def _build_question_rows(self, questions: list, row: dict,
                             note: str = "") -> None:
        """Слой 1: по вопросу ИИ — одиночный выбор, галочки или поле ввода.

        v75: «один вариант» и «несколько вариантов» рисуются строкой
        `_option_box` — галочка-индикатор плюс подпись `QLabel` с переносом
        по ширине окна (`setWordWrap` есть только у QLabel); единственность
        выбора в первом случае даёт эксклюзивная QButtonGroup, а круглый
        индикатор — стиль окна.

        Решение пользователя `ai_typed`: тип вопроса задаёт ИИ («один
        вариант», «несколько вариантов», «свободный ответ»). Подстраховка
        разбора (`ogp_chain.question_type`): кривой тип с вариантами даёт
        одиночный выбор, а тип без вариантов — свободный ответ. К любому
        вопросу можно дописать свой текст.
        """
        box = getattr(self, "clarify_questions_box", None)
        if box is None:
            return
        while box.count() > 1:
            item = box.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self.clarify_widgets = []
        # v75: карта «подпись варианта -> галочка» пересобирается вместе со
        # строками, чтобы фильтр событий не держал удалённые виджеты.
        self._clarify_label_boxes = {}
        answers = {}
        for saved in row.get("answers") or []:
            if isinstance(saved, dict):
                answers[int(saved.get("n") or 0)] = saved
        for question in questions:
            number = int(question.get("n") or 0)
            text = str(question.get("text", "") or "")
            options = [str(item) for item in (question.get("options") or [])
                       if str(item).strip()]
            kind = str(question.get("type") or ogp_chain.QUESTION_FREE)
            # v72 (замечание пользователя: «сделай перенос текста
            # Вопросов/Ответов по ширине окна»): формулировка вопроса ЖИВЁТ в
            # заголовке QGroupBox, а заголовок не переносится — длинные вопросы
            # ИИ (200–300 знаков) упирались в край окна и обрезались. Теперь
            # заголовок группы — только номер, а текст вопроса стоит отдельной
            # подписью с переносом по ширине.
            group = QGroupBox(f"Вопрос {number}")
            inner = QVBoxLayout(group)
            inner.setContentsMargins(8, 6, 8, 8)
            inner.setSpacing(4)
            question_label = QLabel(text)
            question_label.setWordWrap(True)
            question_label.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse)
            inner.addWidget(question_label)
            saved = answers.get(number) or {}
            chosen = [str(item) for item in (saved.get("chosen") or [])]
            buttons = []
            values = []
            if options and kind == ogp_chain.QUESTION_MULTI:
                for option in options:
                    buttons.append(self._option_box(option, inner, chosen,
                                                    False))
                    values.append(option)
            elif options:
                # v73: одиночный выбор — эксклюзивная группа галочек, а не
                # QRadioButton (дефект выгрузки «Постановление_73.7z», шаг
                # «Уточнение 2.1-2»). v75: сама строка варианта вынесена в
                # `_option_box` — там подпись QLabel с переносом и пустая
                # галочка-индикатор; `setWordWrap` у кнопок не вызывается,
                # потому что такого метода у них нет (см. докстринг помощника).
                picker = QButtonGroup(group)
                picker.setExclusive(True)
                inner.addWidget(self._label(
                    "Один вариант — отметьте единственный пункт", "Caption"))
                for option in options:
                    buttons.append(self._option_box(option, inner, chosen,
                                                    True, picker))
                    values.append(option)
            own = QLineEdit()
            own.setText(str(saved.get("own", "") or ""))
            own.setPlaceholderText(
                f"Свободный ответ {modes.operator_role(self.mode, 'genitive')}"
                if not options else
                "Свой ответ (можно вместе с выбранным вариантом)")
            own.setMinimumHeight(28)
            inner.addWidget(own)
            box.insertWidget(box.count() - 1, group)
            # Новые поля окна тоже должны отмечать момент ввода: иначе опрос
            # клиента перестроит вопросы, пока прокурор печатает ответ.
            self._watch_typing(group)
            self.clarify_widgets.append({"n": number, "question": text,
                                         "type": kind, "buttons": buttons,
                                         "values": values, "own": own})
        if not questions:
            # v69: подпись пустого слоя приходит снаружи — она разная для
            # «ждём ответ ИИ», «блок не разобрался», «сведений достаточно» и
            # «уточнение ещё не запрашивали».
            empty = self._label(note or (
                "Вопросов в этом раунде нет: ИИ либо считает сведения "
                "достаточными, либо блок вопросов не разобрался. "
                + self._clarify_answer_file_note(
                    str(getattr(self, "_clarify_node", "") or ""))
                + " Можно «Повторить уточнение» или «Достаточно»."),
                "Caption")
            empty.setWordWrap(True)
            box.insertWidget(0, empty)

    def _collect_clarify_answers(self, kind: str = "") -> bool:
        """Записать ответы окна в дело (`node["clarify"]`, решение `separate`)."""
        kind = str(kind or "").strip() or self._clarify_kind()
        if not kind or not getattr(self, "clarify_widgets", None):
            return False
        rows = []
        for row in self.clarify_widgets:
            # v75: текст варианта живёт в подписи QLabel, а галочка пустая,
            # поэтому значение берётся из списка `values`, сохранённого при
            # постройке строк; `button.text()` — запасной путь.
            values = [str(item) for item in (row.get("values") or [])]
            chosen = []
            for index, button in enumerate(row.get("buttons") or []):
                if not button.isChecked():
                    continue
                if index < len(values):
                    chosen.append(values[index])
                else:
                    chosen.append(str(button.text()).strip())
            widget = row.get("own")
            own = str(widget.text()).strip() if widget is not None else ""
            if not chosen and not own:
                continue
            rows.append({"n": int(row.get("n") or 0),
                         "question": str(row.get("question", "") or ""),
                         "chosen": chosen, "own": own})
        known = (self.clarify_known.toPlainText().strip()
                 if hasattr(self, "clarify_known") else "")
        if not rows and not known:
            return False
        self.case.set_clarify_answers(kind, rows, known)
        if modes.is_ib_appeal(self.mode) and str(kind) == "1":
            route_status, route_answer = cases.ib_route_from_clarify_answers(
                rows, known)
            if route_status != cases.IB_ROUTE_UNKNOWN:
                self.case.ib_route_status = route_status
                self.case.ib_route_answer = route_answer
                if route_status == cases.IB_ROUTE_PENDING:
                    self.case.ib_petition_step_removed = False
                self.case.sync_ib_route_steps(add_when_pending=True)
        self.cases.save(self.case)
        return True

    def _on_clarify_known_changed(self) -> None:
        """Печать в слое 2: отметить момент ввода (окно не перестраивается).

        v67 (п.2, решение `defer_and_diff`): пока прокурор печатает, окно не
        обновляется — иначе вставка текста в поле терялась бы на каждом опросе
        клиента. Нажатия клавиш отмечает фильтр событий, а вставка мышью —
        этот сигнал.
        """
        self._last_edit_at = time.time()
        # v69: «Отправить ответы» зависит и от слоя 2 — пересчитываем только
        # доступность кнопок, не перестраивая вопросы (ввод не теряется).
        self._refresh_clarify_send_state()

    def _clarify_send_answers(self) -> None:
        """«Отправить ответы»: ответы — в дело и следующим раундом в ИИ."""
        kind = self._clarify_kind()
        if not kind:
            return
        data = ogp_stages.clarify_data(self.case, kind)
        rounds = ogp_stages.clarify_rounds(self.case, kind)
        row = dict(rounds[-1]) if rounds else {}
        self._log_clarify_window_snapshot("send", kind, row,
                                          self._clarify_waiting_for(kind))
        if not self._collect_clarify_answers(kind):
            QMessageBox.information(
                self, "Уточнение",
                "Ответьте хотя бы на один вопрос или заполните слой «Что стало "
                "известно» — пустой раунд отправлять не нужно.")
            return
        # v81 (`one_round_before_chain`): ответы прокурора на вопросы
        # полноты описания закрывают раунд 1 надзорного режима; следующим
        # запросом идёт заявка цепочки постановлений, а не новое уточнение.
        if modes.is_decree(self.mode) and not modes.is_ib(self.mode) \
                and str(kind) == "1":
            self._send_gap_chains_request()
            return
        self._send_clarify_request(kind)
        # v85 (пункт 3 обратной связи, решение пользователя `silent_after_send`):
        # «если нажата кнопка ответа на вопрос — то и эта». Ответы уже ушли в
        # ИИ заявкой раунда, поэтому стоп-кран нажимается здесь же: раунды по
        # узлу закрываются (`close_clarify`), новый раунд по нему не
        # поднимается, а цепочка идёт дальше. Лишней заявки нет — вторая
        # отправка не делается.
        self._clarify_close_after_send(kind)

    def _clarify_close_after_send(self, kind: str) -> None:
        """Закрыть раунды узла после «Отправить ответы» (v85, п.3).

        answers уже записаны в дело (`_send_clarify_request` →
        `_collect_clarify_answers`), поэтому стоп-кран не теряет ввод: он лишь
        помечает узел закрытым, и `clarify_target` переходит к следующему узлу.
        """
        kind = str(kind or "").strip()
        if not kind:
            return
        try:
            self.case.close_clarify(
                kind, note="ответы отправлены — достаточно сведений (v85)")
            self.cases.save(self.case)
        except Exception:
            diag.exception("ui.gov.clarify.close_after_send")
            return
        diag.event("ui.gov.clarify.closed_after_send", node=kind,
                   rounds=len(ogp_stages.clarify_rounds(self.case, kind)))
        if hasattr(self, "clarify_status"):
            self.clarify_status.setText(
                f"Ответы отправлены, уточнения по этапу {kind} закончены — "
                "действуем по имеющейся информации")
        self._refresh_clarify_state()

    def _clarify_retry(self) -> None:
        """«Повторить уточнение»: та же заявка ещё раз (решение `cap5`)."""
        kind = self._clarify_kind()
        if not kind:
            return
        rounds = ogp_stages.clarify_rounds(self.case, kind)
        row = dict(rounds[-1]) if rounds else {}
        self._log_clarify_window_snapshot("retry", kind, row,
                                          self._clarify_waiting_for(kind))
        # v81: повтор раунда полноты надзорного режима — та же заявка
        # проверки полноты (раунд 1), её отправляет `_intake_check`.
        if modes.is_decree(self.mode) and not modes.is_ib(self.mode) \
                and str(kind) == "1":
            self._intake_check()
            return
        self._send_clarify_request(kind)

    def _clarify_enough(self) -> None:
        """Стоп-кран окна — то же, что «Пропустить уточнение» в цепочке."""
        kind = self._clarify_kind()
        rounds = ogp_stages.clarify_rounds(self.case, kind) if kind else []
        self._log_clarify_window_snapshot(
            "enough", kind, dict(rounds[-1]) if rounds else {},
            self._clarify_waiting_for(kind) if kind else {})
        # v81 (`one_round_before_chain`): стоп-кран раунда полноты в
        # надзорном режиме — прокурор сказал «достаточно»: уходит заявка
        # цепочки, окно закрывается, новый раунд не поднимается.
        if (modes.is_decree(self.mode) and not modes.is_ib(self.mode)
                and str(self._clarify_kind()) == "1"):
            self._send_gap_chains_request()
            window = getattr(self, "clarify_window", None)
            if window is not None:
                window.hide()
            return
        self._skip_clarify()
        window = getattr(self, "clarify_window", None)
        if window is not None:
            self._refresh_clarify_window()

    def _refresh_clarify_state(self) -> None:
        """Подписи и доступность кнопок адаптивного слоя в цепочке этапов."""
        case = self.case
        adaptive = ogp_stages.adaptive_enabled(case)
        target = ogp_stages.clarify_target(case)
        # v88 (`clarify_on_step_press`): кнопки «Уточнение…» больше нет —
        # раунд открывает первое нажатие на кнопку шага.
        if hasattr(self, "clarify_skip_btn"):
            self.clarify_skip_btn.setVisible(bool(adaptive and target))
            self.clarify_skip_btn.setEnabled(bool(target))
        if hasattr(self, "adapt_btn"):
            self.adapt_btn.setVisible(adaptive)
            self.adapt_btn.setEnabled(
                ogp_stages.adaptive_active(case) and bool(case.current_plan()))
            reason = ogp_stages.adaptive_reason(case)
            self.adapt_btn.setToolTip(
                ("Есть повод пересобрать остаток цепочки: " + reason +
                 ". Пересборка произойдёт автоматически вместе со следующим "
                 "запросом к ИИ; кнопка запрашивает её сразу.")
                if reason else
                "Явно попросить ИИ пересобрать остаток адаптивной цепочки "
                "этапа 2 по сведениям дела. Выполненные подэтапы не меняются. "
                "Без повода цепочка сама не пересобирается")
        if hasattr(self, "clarify_state"):
            self.clarify_state.setVisible(adaptive)
            self.clarify_state.setText(self._clarify_chain_text(target))
        self._refresh_dossier_links_state()

    def _refresh_dossier_links_state(self) -> None:
        """Короткий статус ссылок в карточке цепочки (форма открывается шагом)."""
        case = self.case
        try:
            lines = list(case.dossier_links_lines())
        except Exception:
            diag.exception("ui.gov.dossier_links.lines")
            lines = []
        try:
            due = bool(case.dossier_links_due())
        except Exception:
            diag.exception("ui.gov.dossier_links.due")
            due = False
        if hasattr(self, "dossier_links_state"):
            if lines:
                text = ("Материалы из формы (названия и прямые ссылки): "
                        + "; ".join(lines))
            elif due:
                text = ("Перед отправкой итогового «Дела» заполните форму "
                        "ссылок по первому клику на последний шаг. Сохранение "
                        "формы заявку не отправляет.")
            else:
                text = ""
            self.dossier_links_state.setVisible(bool(text))
            self.dossier_links_state.setText(text)

    def _clarify_chain_text(self, target: str) -> str:
        """Строка состояния адаптивного слоя под списком подэтапов."""
        case = self.case
        if not ogp_stages.adaptive_enabled(case):
            return ""
        if not ogp_stages.adaptive_available(case):
            return ("Адаптивный вариант появится после этапа 1: ИИ пришлёт "
                    "свои цепочки, а клиент добавит основную — «Адаптивный "
                    "вариант» (копия первой цепочки ИИ).")
        if not target:
            return ("Уточнение сейчас не предлагается: слой работает после "
                    "того, как по этапу есть ответ ИИ (сначала «N-1» — "
                    "документ).")
        rounds = len(ogp_stages.clarify_rounds(case, target))
        # v87.1: и метка раунда, и номер этапа — в нумерации окна.
        layer = ogp_stages.shown_clarify_label(
            case, ogp_stages.clarify_label(case, target))
        parts = [f"Раунд уточнения {layer} перед «{ogp_stages.steps.row_label(case, target)}»: "
                 f"{ogp_stages.clarify_limit_text(rounds)}. Уточнение не "
                 "обязательно — «Пропустить уточнение» продолжает порядок "
                 "цепочки."]
        reason = ogp_stages.adaptive_reason(case)
        if reason:
            parts.append("Повод пересобрать остаток цепочки: " + reason + ".")
        return " ".join(parts)

    # ------------------------------------------- v62: окно «Обстоятельства»

    def _build_work_window(self) -> QDialog:
        """Отдельное окно «Обстоятельства» слева от формы (v62).

        Пользователь: «теперь справа от главного окна… для каждого этапа будет
        своя „Обстоятельства“». В окне выбирается этап/подэтап и видны два поля:
        * поле 1 — ввод прокурора (правится; при изменении помечает ответ ИИ
          устаревшим и блокирует переход к следующему подэтапу);
        * поле 2 — ответ ИИ (только чтение) в том виде, как он встанет в
          документ: шапка, УСТАНОВИЛ, ПОСТАНОВИЛ.
        Окно не модальное: прокурор работает с формой и видит обстоятельства.
        """
        window = QDialog(self)
        window.setWindowTitle("Обстоятельства")
        window.setWindowFlags(
            Qt.WindowType.Window
            | Qt.WindowType.WindowStaysOnTopHint
        )
        window.setStyleSheet(_dark_style())
        window.setMinimumSize(520, 600)
        layout = QVBoxLayout(window)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(6)
        head = QHBoxLayout()
        head.addWidget(self._label("Обстоятельства", "Title"))
        head.addStretch()
        self.facts_close_btn = QPushButton("Скрыть")
        self.facts_close_btn.setToolTip(
            "Скрыть окно (вернуть — кнопкой «Обстоятельства» в форме)")
        self.facts_close_btn.clicked.connect(lambda _c=False: window.hide())
        head.addWidget(self.facts_close_btn)
        # v66 (незакрытое замечание к v65 `keep_draft`): «Повторить отправку»
        # видна и в окне «Обстоятельства». Прокурор правит ввод этапа именно
        # здесь, и если заявка не ушла (ИИ не ответил), повторять её удобнее
        # отсюда, чем возвращаться в форму. Сигнал тот же — `resend_requested`.
        self.facts_resend_btn = QPushButton("Повторить отправку")
        main_resend = getattr(self, "resend_btn", None)
        self.facts_resend_btn.setToolTip(
            main_resend.toolTip() if main_resend is not None else
            "Отправить сохранённую заявку ещё раз: страница ИИ очистится, "
            "файлы выгрузятся заново")
        self.facts_resend_btn.setVisible(False)
        self.facts_resend_btn.clicked.connect(
            lambda _c=False: self.resend_requested.emit())
        head.addWidget(self.facts_resend_btn)
        layout.addLayout(head)

        self.facts_node = StableComboBox(on_close=self._on_combo_popup_closed)
        self.facts_node.setToolTip("Шаг цепочки, чьи обстоятельства смотреть")
        self.facts_node.currentIndexChanged.connect(lambda _i: self._on_facts_node())
        layout.addWidget(self.facts_node)

        actor_gen = modes.operator_role(self.mode, "genitive")
        layout.addWidget(self._label(f"Что стало известно (ввод {actor_gen})", "Section"))
        self.facts_input = self._text_area(
            "Что установлено по этому этапу: показания, записи, документы", 120)
        self.facts_input.textChanged.connect(self._on_facts_input_changed)
        layout.addWidget(self.facts_input, 2)

        self.facts_status = self._label("", "Caption")
        self.facts_status.setWordWrap(True)
        layout.addWidget(self.facts_status)

        layout.addWidget(self._label("Ответ ИИ (только чтение)", "Section"))
        self.facts_answer = self._text_area("", 160)
        self.facts_answer.setReadOnly(True)
        layout.addWidget(self.facts_answer, 3)

        self.facts_save_btn = QPushButton("Сохранить обстоятельства")
        self.facts_save_btn.setToolTip(
            f"Записать ввод {actor_gen} в дело (затем прогоните этап через ИИ)")
        self.facts_save_btn.clicked.connect(lambda _c=False: self._save_facts())
        layout.addWidget(self.facts_save_btn)
        return window

    # --------------------------------------------------- v67 (п.2): popup/ввод
    #
    # Решение пользователя `defer_and_diff`: «пока открыт любой popup (или
    # пользователь печатает), обновление формы/окна „Обстоятельства"
    # откладывается и применяется после закрытия; `clear()+addItem()` только
    # если состав пунктов реально изменился, иначе обновляются лишь тексты».

    def _combo_popup_open(self) -> bool:
        """Открыт ли сейчас хоть один выпадающий список формы."""
        for name in ("facts_node", "chain_pick"):
            widget = getattr(self, name, None)
            if widget is not None and hasattr(widget, "popup_is_open") \
                    and widget.popup_is_open():
                return True
        return False

    def _typing_now(self) -> bool:
        """Прокурор печатает в поле этой формы (или окна обстоятельств).

        Признак — нажатие клавиши меньше `TYPING_IDLE_SEC` назад И фокус в поле
        ввода этой формы. Просто стоящий в поле курсор обновлению не мешает:
        иначе опрос клиента останавливался бы на всё время, пока прокурор
        читает текст обращения.
        """
        if time.time() - float(getattr(self, "_last_edit_at", 0.0)) > TYPING_IDLE_SEC:
            return False
        try:
            widget = QApplication.focusWidget()
        except Exception:
            return False
        if widget is None or not isinstance(widget, (QLineEdit, QPlainTextEdit)):
            return False
        owners = [self]
        for name in ("facts_window", "clarify_window"):
            window = getattr(self, name, None)
            if window is not None:
                owners.append(window)
        parent = widget.parent()
        while parent is not None:
            if any(parent is owner for owner in owners):
                return True
            parent = parent.parent()
        return False

    def _watch_typing(self, root=None) -> None:
        """Ставит фильтр событий: нажатия клавиш отмечают момент ввода (v67)."""
        root = root or self
        try:
            root.installEventFilter(self)
            for child in root.findChildren(QWidget):
                child.installEventFilter(self)
        except Exception:
            diag.exception("ui.gov.typing_watch")

    def eventFilter(self, source, event) -> bool:         # noqa: N802 (имя Qt)
        """Отмечает момент ввода и крутит масштаб страницы (v67, п.2 и п.4)."""
        try:
            if event.type() == QEvent.Type.KeyPress:
                self._last_edit_at = time.time()
            elif (event.type() == QEvent.Type.MouseButtonPress
                  and source in getattr(self, "_clarify_label_boxes", {})):
                # v75: подпись варианта — QLabel (он переносит текст), а
                # галочка пустая, поэтому клик по подписи отмечает вариант.
                # Одиночный выбор снять нельзя — его переключает только другой
                # вариант (эксклюзивная QButtonGroup).
                box, exclusive = self._clarify_label_boxes[source]
                if exclusive:
                    box.setChecked(True)
                else:
                    box.toggle()
                self._last_edit_at = time.time()
                self._refresh_clarify_send_state()
                return True
            elif (event.type() == QEvent.Type.Wheel
                  and source is getattr(self, "_docs_wheel_target", None)):
                # v67 (п.4): в окне «Постановления» колесо приближает страницу,
                # а не прокручивает её — прокрутка остаётся полосами и «‹»/«›».
                self._docs_zoom_by(event.angleDelta().y())
                return True
            elif (event.type() == QEvent.Type.Resize
                  and source in (getattr(self, "docs_window", None),
                                 getattr(self, "docs_view", None))):
                # v70 (решение пользователя `narrow`): автомасштаб по ширине
                # пересчитывается при изменении размера окна — посчитанный до
                # компоновки он оставался 34 %, хотя окно стало широким.
                self._docs_refit_on_resize()
        except Exception:
            diag.exception("ui.gov.typing_event")
        return super().eventFilter(source, event)

    def _ui_busy(self) -> bool:
        """Форму сейчас нельзя перерисовывать: открыт список или идёт ввод."""
        return self._combo_popup_open() or self._typing_now()

    def _defer_sync(self, what: str) -> None:
        """Отложить обновление и попробовать снова через 600 мс."""
        self._sync_pending = True
        diag.event("ui.refresh_deferred", what=what,
                   popup=self._combo_popup_open(), typing=self._typing_now())
        timer = getattr(self, "_sync_timer", None)
        if timer is not None:
            timer.start()

    def _on_combo_popup_closed(self) -> None:
        """Список закрыт — применяем отложенное обновление (v67, п.2)."""
        timer = getattr(self, "_sync_timer", None)
        if timer is not None:
            timer.start()

    def _apply_deferred_sync(self) -> None:
        """Применить отложенное обновление, когда список закрыт и ввод кончился."""
        if not getattr(self, "_sync_pending", False):
            return
        if self._ui_busy():
            self._defer_sync("deferred")
            return
        self._sync_pending = False
        diag.event("ui.refresh_applied")
        try:
            self._refresh_chain_picker()
            window = getattr(self, "facts_window", None)
            if window is not None:
                self._refresh_facts_nodes()
                self._on_facts_node()
            # v68: окно «Уточнение» откладывается по тем же правилам, что и
            # «Обстоятельства» (решение пользователя v67 `defer_and_diff`):
            # пока прокурор печатает ответ на вопрос, список не перестраивается.
            if getattr(self, "clarify_window", None) is not None:
                self._refresh_clarify_window()
            self._refresh_docs_window()
        except Exception:
            diag.exception("ui.gov.deferred_sync")

    def _sync_right_window(self) -> None:
        """Обновляет окно обстоятельств по выбранному узлу (v62, v67)."""
        window = getattr(self, "facts_window", None)
        if window is None:
            return
        if self._ui_busy():
            # v67 (п.2): не перестраиваем список, пока он открыт или пока
            # прокурор печатает, — иначе popup закрывался сам.
            self._defer_sync("sync_right_window")
            return
        self._sync_pending = False
        self._refresh_facts_nodes()
        self._on_facts_node()

    def _facts_node_rows(self) -> list:
        """Пункты списка шагов окна «Обстоятельства»: [(подпись, данные)].

        v88 (решение `flat_chain`): список — та же плоская цепочка шагов, что
        и на вкладке цепочки. В постановлении прокурора узел «1» шага не имеет
        (это описание ситуации, решение `ai_names_first_step_decree`), а шаг
        завершения обращения есть только в рассмотрении обращения.
        """
        case = self.case
        rows: list = []
        for row in ogp_stages.chain_rows(case):
            rows.append((str(row.get("row") or row.get("caption") or ""),
                         str(row.get("kind") or "")))
        if not rows:
            decree = modes.is_decree(self.mode)
            rows = [(steps.SITUATION_WORD if decree
                     else f"{steps.caption_of(1)} — "
                     f"{steps.step_title(case, '1')}", "1")]
        return rows

    def _refill_combo(self, combo, rows: list, what: str, prefer=None) -> bool:
        """Обновить выпадающий список, не закрывая его без нужды (v67, п.2).

        Решение пользователя `defer_and_diff`: «`clear()+addItem()` только если
        состав пунктов реально изменился, иначе обновляются лишь тексты».
        Состав сравнивается по данным пунктов (узел «2.1», буква цепочки «A»),
        поэтому смена подписи («пройдено 2 из 4», новое название шага) список
        НЕ перестраивает и открытый popup остаётся открытым.

        Возвращает True, если список был перестроен целиком.
        """
        if combo is None:
            return False
        if self._ui_busy():
            self._defer_sync(what)
            return False
        current = combo.currentData()
        old_data = [combo.itemData(index) for index in range(combo.count())]
        new_data = [data for _text, data in rows]
        rebuilt = old_data != new_data
        combo.blockSignals(True)
        try:
            if rebuilt:
                combo.clear()
                for text, data in rows:
                    combo.addItem(text, data)
            else:
                for index, (text, _data) in enumerate(rows):
                    if combo.itemText(index) != text:
                        combo.setItemText(index, text)
            # выбор прокурора не теряем: сначала прежний пункт, затем —
            # запрошенный (`prefer`), например активная буква цепочки.
            selected = current if current is not None else prefer
            if selected is not None:
                position = combo.findData(selected)
                if position >= 0:
                    combo.setCurrentIndex(position)
        finally:
            combo.blockSignals(False)
        if rebuilt:
            diag.event("ui.combo_rebuilt", what=what, items=len(new_data))
        return rebuilt

    def _refresh_facts_nodes(self) -> None:
        """Список узлов окна «Обстоятельства» (v62, v67).

        v67 (п.2 обратной связи 66v): список перестраивается только когда
        изменился СОСТАВ узлов (добавился подэтап, сменился вариант цепочки,
        наступил этап 3). Обновление подписей и опрос клиента каждые 250 мс
        больше не закрывают открытый popup.
        """
        if not hasattr(self, "facts_node"):
            return
        self._refill_combo(self.facts_node, self._facts_node_rows(), "facts_node")

    def _on_facts_node(self) -> None:
        """Показывает поле 1 и поле 2 выбранного этапа (v62)."""
        kind = self.facts_node.currentData() if hasattr(self, "facts_node") else ""
        kind = str(kind or "1")
        node = self.case.work_node(kind)
        self.facts_input.blockSignals(True)
        self.facts_input.setPlainText(str(node.get("input", "") or ""))
        self.facts_input.blockSignals(False)
        self.facts_answer.setPlainText(
            self._pretty_node_answer(kind, str(node.get("answer", "") or "")))
        self._refresh_facts_status(kind, node)
        # Окно синхронизируется с формой: выбранный узел становится активным.
        parsed = ogp_stages.parse_node(kind)
        if self.case.work_chains and parsed["etap"] == 2 and parsed["step"]:
            if int(self.case.work_step or 0) != parsed["step"]:
                self.case.work_step = parsed["step"]
                self.cases.save(self.case)
                self._refresh_case_view()

    def _refresh_facts_status(self, kind: str, node: dict) -> None:
        if not hasattr(self, "facts_status"):
            return
        if node.get("stale"):
            text = "Ввод изменён после ответа ИИ — прогоните этот этап снова."
            color = "#f59e0b"
        elif node.get("answer"):
            text = ("Ответ ИИ получен · PNG сформирован" if node.get("png")
                    else "Ответ ИИ получен · PNG: не сформирован")
            color = "#34d399"
        else:
            state = ogp_stages.node_state(self.case, kind)
            text = state.get("hint", "")
            color = "#8f96bf"
        self.facts_status.setText(text)
        self.facts_status.setStyleSheet(f"color: {color}; font-size: 11px;")

    def _pretty_node_answer(self, kind: str, answer: str) -> str:
        """Ответ ИИ в виде документа (v62)."""
        if not answer:
            return ""
        doc = None
        try:
            doc = gdata.parse_gov_answer(answer)
        except Exception:
            diag.exception("ui.gov.pretty_answer")
        return ogp_stages.pretty_answer(doc, answer)

    def _on_facts_input_changed(self) -> None:
        """Правка поля 1: сразу в дело, ответ ИИ помечается устаревшим (v62)."""
        if not hasattr(self, "facts_input") or self.facts_input.signalsBlocked():
            return
        kind = str(self.facts_node.currentData() or "1") \
            if hasattr(self, "facts_node") else "1"
        if self.case.set_node_input(kind, self.facts_input.toPlainText()):
            self.cases.save(self.case)
            self._refresh_facts_status(kind, self.case.work_node(kind))
            self._refresh_case_view()

    def _save_facts(self) -> None:
        kind = str(self.facts_node.currentData() or "1") \
            if hasattr(self, "facts_node") else "1"
        self.case.set_node_input(kind, self.facts_input.toPlainText())
        self.cases.save(self.case)
        self.status.setText("Обстоятельства сохранены")
        self._refresh_case_view()

    def _toggle_facts_window(self) -> None:
        """Показать/скрыть окно обстоятельств (v62)."""
        window = getattr(self, "facts_window", None)
        if window is None:
            self.facts_window = self._build_work_window()
            window = self.facts_window
            self._watch_typing(window)
        if window.isVisible():
            window.hide()
            return
        self._sync_right_window()
        self._place_facts_window()
        window.show()
        window.raise_()

    def _place_facts_window(self) -> None:
        """Ставит окно обстоятельств слева от формы (v62)."""
        window = getattr(self, "facts_window", None)
        if window is None:
            return
        geometry = self.frameGeometry()
        screen = self.screen().availableGeometry() if self.screen() else None
        width = max(460, geometry.width() // 2)
        window.resize(width, max(560, geometry.height()))
        left = geometry.left() - window.width() - 12
        if screen is not None and left < screen.left():
            left = geometry.right() + 12
            if screen is not None and left + window.width() > screen.right():
                left = max(screen.left(), geometry.left())
        window.move(left, geometry.top())

    def _prosecutor_name(self) -> str:
        widget = self.fields.get("author_name") if hasattr(self, "fields") else None
        return widget.text().strip() if widget is not None else ""

    # ------------------------------------------------------ вкладка «История»

    def _build_history_tab(self) -> QWidget:
        page = QWidget()
        page.setObjectName("Sheet")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)
        layout.addWidget(self._label(
            "Сохранённые постановления: «Загрузить в форму» открывает запись, "
            "«Удалить» убирает выбранную, «Очистить историю» — все.", "Caption"))
        self.history_list = QListWidget()
        self.history_list.itemDoubleClicked.connect(lambda _i: self._load_history())
        layout.addWidget(self.history_list, 1)
        row = QHBoxLayout()
        refresh = QPushButton("Обновить")
        refresh.clicked.connect(lambda _c=False: self._refresh_history())
        self.history_delete_btn = QPushButton("Удалить")
        self.history_delete_btn.setToolTip("Удалить выбранное постановление из истории")
        self.history_delete_btn.clicked.connect(
            lambda _c=False: self._delete_history())
        self.history_clear_btn = QPushButton("Очистить историю")
        self.history_clear_btn.setToolTip("Удалить все записи истории")
        self.history_clear_btn.clicked.connect(
            lambda _c=False: self._clear_history())
        load = QPushButton("Загрузить в форму")
        load.setObjectName("Primary")
        load.clicked.connect(lambda _c=False: self._load_history())
        row.addWidget(refresh)
        row.addWidget(self.history_delete_btn)
        row.addWidget(self.history_clear_btn)
        row.addStretch()
        row.addWidget(load)
        layout.addLayout(row)
        self._refresh_history()
        return page

    # -------------------------------------------------- этап и вид решения (v39–v42)

    def _fill_types(self, stage: str) -> None:
        """v62.3: список «Вид решения» из формы убран вместе с вкладкой.

        Замечание пользователя: «„Цепочка этапов“ должна исполнять функционал
        „Постановление“». Вкладок «Постановление» и «Обстоятельства» в v62 нет,
        комбобоксов этапа и вида решения форма больше не создаёт, а этот метод
        остался от v43 и обращался к удалённому комбобоксу — из-за этого
        падало «Новое обращение» (лог 20261125-194436-20848-ebcda6:
        `AttributeError` в `new_case` → `_fill_types`). Метод сохранён как
        точка совместимости: список видов решений теперь показывает заявку
        ИИ, а вид решения берётся из ответа по узлу цепочки.
        """
        return

    def _on_stage_changed(self) -> None:
        """v62.3: этап документа берётся из узла цепочки, а не из комбобокса.

        Комбобокса «Этап» в форме больше нет (вкладка «Постановление» удалена
        в v62), поэтому смена этапа — это выбор узла в «Цепочке этапов».
        Метод оставлен, чтобы старые вызовы (в том числе из `main.py` и
        подокна обстоятельств) не падали с `AttributeError`.
        """
        self._on_stage_kind_changed()

    def _on_type_changed(self, text: str) -> None:
        """v62.3: «Вид решения» больше не выбирается вручную.

        Значение приходит из ответа ИИ по узлу (`ogp_stages.node_state`), форма
        хранит его в `self.document`. Ничего не делаем, если вид решения
        пришёл непустым: он уже записан в документ при разборе ответа.
        """
        text = (text or "").strip()
        if text:
            self._set_field("doc_type", text)

    # ------------------------------------------------------ дело: состояние, этапы

    def _stage_kind(self) -> str:
        """Вид этапа дела по активному узлу цепочки (v62.3).

        Раньше этап брался из комбобокса «Этап» вкладки «Постановление»
        (v43, v49). В v62 этой вкладки нет — этап определяется узлом:
        «1» — первичное решение, «2.N» — санкция по существу, «3» — итог.
        """
        return cases.stage_kind_for_node(self._active_node_kind())

    def _stage_index(self) -> int:
        """Номер этапа для файлов — постоянный для вида этапа (v43).

        Раньше номер считался по количеству выполненных этапов, поэтому после
        «Проверки ИИ» и «Сформировать» этап 1 превращался в этап 2.
        """
        return self.case.stage_number(self._stage_kind())

    def _select_stage(self, kind: str, keep_user_choice: bool = False) -> None:
        """v62.3: выбор этапа = выбор узла цепочки, комбобокса в форме нет.

        Оставлено для совместимости со старыми вызовами (`new_case`,
        `open_case`, `main.py`): запоминаем вид этапа в деле и перерисовываем
        «Цепочку этапов».
        """
        current = self._stage_kind()
        if keep_user_choice and current and current != kind:
            return
        self.case.set_stage_kind(kind)
        self._refresh_chain_view()

    def _refresh_stage_hint(self) -> None:
        """v62: подсказка этапа убрана — длинных пояснений в форме нет."""
        return

    def _on_stage_kind_changed(self) -> None:
        """Этап сменился: запоминаем его в деле и обновляем вид (v62.3).

        Раньше здесь подстраивался комбобокс «Этап» вкладки «Постановление».
        Вкладки больше нет, поэтому этап хранится в деле (`stage_kind`), а
        единственное место выбора этапа — узлы «Цепочки этапов».
        """
        kind = self._stage_kind()
        self.case.set_stage_kind(kind)
        self.cases.save(self.case)
        self._refresh_stage_hint()
        self._refresh_case_view()

    def _add_stage(self) -> None:
        """Добавляет выбранный этап в цепочку дела (v49: вкладка «Постановление»)."""
        kind = self._stage_kind()
        self.case.add_stage(kind)
        self.cases.save(self.case)
        self._refresh_case_view()
        self.status.setText(f"Этап добавлен: {cases.stage_title(kind)}")

    def _refresh_case_view(self) -> None:
        """Подписи дела: номер, состояние, доступность полей и этапов (v42)."""
        if hasattr(self, "case_title"):
            # v82 (`decree_titles`): «Обращение №1» / «Постановление №1».
            self.case_title.setText(f"{self._case_ref(self.case.number or '—')}")
        if hasattr(self, "status_badge"):
            self.status_badge.setText(self.case.status_label())
            self.status_badge.setStyleSheet(
                f"color: {self.case.status_color()}; font-size: 12px; font-weight: 700;")
        if hasattr(self, "fields") and "case_number" in self.fields:
            self.fields["case_number"].setText(str(self.case.number or ""))
            self.fields["appeal_number"].setText(str(self.case.appeal_number or ""))
        # v62 (замечание пользователя): длинные подсказки-абзацы из формы
        # убраны — под полями остаются только короткие статусы.
        for name in ("accept_btn", "recheck_btn"):
            button = getattr(self, name, None)
            if button is not None:
                # v90 (`add_take_in_work`, пункт 2 «Обратная связь.docx»
                # выгрузки «Постановление_90.7z»): в постановлении по ситуации
                # обращение не обрабатывается, поэтому кнопок приёма нет ни в
                # каком состоянии дела. Раньше условие не смотрело на режим, и
                # новое дело (статус «новое») возвращало обе кнопки на экран
                # вопреки v81 (`no_intake_gap_round`).
                is_ib = modes.is_ib(self.mode)
                button.setVisible(
                    (not is_ib and not modes.is_decree(self.mode)
                     and (self.case.refused() or self.case.status in
                          (cases.STATUS_NEW, cases.STATUS_CLOSED)))
                    or (is_ib and not modes.is_decree(self.mode)
                        and name == "recheck_btn"
                        and self.case.status in (cases.STATUS_NEW,
                                                 cases.STATUS_PRELIMINARY,
                                                 cases.STATUS_REFUSED,
                                                 cases.STATUS_CLOSED)))
                if is_ib and name == "recheck_btn":
                    button.setText(modes.text(
                        self.mode, "recheck_action_label", "Повторная проверка IB"))
                    button.setToolTip(modes.text(
                        self.mode, "recheck_action_tooltip",
                        "Повторно проверить текущий IB-материал."))
        # v61: доступность и подпись главной кнопки целиком определяет
        # `_refresh_main_action()` — прежняя проверка «Проверка ИИ сделана»
        # больше не нужна (она и была причиной двух кнопок).
        self._refresh_stage_hint()
        # v66: номер постановления выбранного узла — в поле «Номер»: тот же
        # номер уходит в заявку, печатается в PNG и попадает в имена файлов.
        self._show_number_state()
        # v60: после смены исхода этапа 1 перерисовываем цепочку — у отказа
        # этапы 2 и 3 не наступают, у принятия появляется план шагов.
        self._refresh_chain_view()
        # v61: подпись главной кнопки («Этап 1 / Этап 2 / Этап 3») зависит от
        # того же состояния дела.
        self._refresh_main_action()
        # v67 (п.4): если окно «Постановления» открыто — список перечитывается,
        # но только когда на диске что-то изменилось (см. `_refresh_docs_window`).
        self._refresh_docs_window(defer_if_busy=True)
        # Keep the main-window IB summary in sync with the selected case and
        # route changes, without changing the form's own status badge.
        parent = self.parent()
        refresh_status = getattr(parent, "_refresh_active_ib_main_status", None)
        if callable(refresh_status):
            refresh_status()

    def _on_appeal_changed(self) -> None:
        """Подсказка у поля «Обращение» (v37, v42, v49).

        v49 (замечание пользователя): «убрать локальные условия распознавания
        реквизитов — например, фразу „Распознано: заявитель …“. Все данные
        определяет ИИ: по „Проверке ИИ“ он отдаёт ключевые слова, парсим их из
        ответа и подставляем в программе; пользователь может менять реквизиты
        местами, что ломает фильтры».

        Поэтому здесь больше нет разбора текста обращения: показываем только
        то, что ИИ уже назвал ключевыми словами, либо просим выполнить
        «Проверку ИИ».

        v63 (п.1 выгрузки `Постановление.7z`): «Вставил Обращение — пытаюсь
        нажать „Этап 1“, а она недоступна». Причина была в том, что текст
        обращения записывался в дело ТОЛЬКО по этому сигналу, а доступность
        главной кнопки считалась по делу: вставил текст и сразу нажал — дело
        ещё пустое, кнопка выключена. Теперь текст пишется в дело здесь же и
        сразу пересчитывается доступность кнопки.
        """
        self.case.appeal_raw = self.texts["appeal_raw"].toPlainText()
        raw = self.case.appeal_raw
        # v67 (п.1, решение `no_save_until_used`): дело появляется на диске
        # вместе с текстом обращения. Записываем его ОДИН раз — когда записи ещё
        # нет: полная перезапись существующего дела из формы стёрла бы номер
        # постановления, путь к PNG и ответ узла, которые пишет main (пункт 6
        # диагноза v66 — для этого есть `merge_save` и `adopt_case`).
        if raw.strip():
            try:
                exists = self.cases.load(str(self.case.number or "")) is not None
            except Exception:
                diag.exception("ui.gov.appeal_exists")
                exists = True
            if not exists:
                try:
                    self.cases.save(self.case)
                    diag.event("gov.case_created_on_text",
                               number=str(self.case.number or ""),
                               doc_base=str(self.case.doc_base or ""))
                except Exception:
                    diag.exception("ui.gov.save_on_text")
        self._refresh_main_action()
        if not hasattr(self, "appeal_hint"):
            return
        if not raw.strip():
            self.appeal_hint.setText(
                "Вставьте обращение целиком и нажмите «Этап 1»: реквизиты "
                "определит ИИ.")
            self.appeal_hint.setStyleSheet("color: #8f96bf; font-size: 11px;")
            return
        found = self._keyword_summary()
        if found:
            self.appeal_hint.setText(
                "Реквизиты из ответа ИИ: " + "; ".join(found) + ".")
            self.appeal_hint.setStyleSheet("color: #34d399; font-size: 11px;")
            return
        self.appeal_hint.setText(
            "Реквизиты определит ИИ: нажмите «Этап 1» — заявитель, "
            "нарушитель, дата события и предмет придут ключевыми словами в "
            "ответе.")
        self.appeal_hint.setStyleSheet("color: #8f96bf; font-size: 11px;")

    def _keyword_summary(self) -> list:
        """Короткая сводка реквизитов, названных ИИ (v49)."""
        fields = dict(getattr(self.case, "intake_fields", {}) or {})
        found = []
        applicant = self._clean(fields.get("applicant_name", ""))
        if applicant:
            ident = self._clean(fields.get("applicant_id", ""))
            found.append(f"заявитель {applicant}{' ' + ident if ident else ''}")
        subject = self._clean(fields.get("subject_name", ""))
        if subject:
            found.append(f"нарушитель {subject}")
        when = self._clean(fields.get("event_date", ""))
        if when:
            found.append(f"событие {when}")
        return found

    # ------------------------------------------------------------- проверка ИИ

    def _intake_check(self, redirect_check: bool = False,
                      ib_route_assessment: bool = False) -> None:
        """Проверяет материал; optionally continue IB review after route clarification."""
        raw = self.texts["appeal_raw"].toPlainText().strip()
        if not raw and modes.is_decree(self.mode):
            # v89 (решение `gap_flow_back`): в надзорном режиме заявку проверки
            # полноты описания отправляет ещё и нажатие на шаг «Описание
            # ситуации» — оно приходит с вкладки цепочки, где поля описания
            # нет, поэтому текст берётся из дела (тот же запасной путь, что в
            # `_send_gap_chains_request`). В рассмотрении обращения запасного
            # пути нет: пустое поле — прежняя подсказка «вставьте текст».
            raw = str(self.case.appeal_raw or "").strip()
        if not raw:
            # v80 (пункт 4.1): в постановлении прокурора поле называется
            # «Описание ситуации», поэтому и подсказка — про ситуацию.
            QMessageBox.information(
                self, modes.text(self.mode, "tab_case"),
                modes.text(self.mode, "situation_placeholder"))
            return
        self.case.appeal_raw = raw
        number = self.fields["appeal_number"].text().strip()
        if number:
            self.case.appeal_number = number
        if (not modes.is_decree(self.mode)
                and not str(getattr(self.case, "pre_step_observations", "") or "").strip()):
            role = modes.operator_role(self.mode, "nominative")
            observations, accepted = QInputDialog.getMultiLineText(
                self,
                "Наблюдения до шага 1",
                f"{role.capitalize()}, до шага 1 укажите, что лично наблюдали "
                "в доказательствах и какие факты уже известны. Если наблюдений "
                "нет, напишите «наблюдений нет; анализировать приложенные "
                "материалы». Отмена оставит проверку неотправленной.",
            )
            if not accepted or not str(observations or "").strip():
                return
            self.case.pre_step_observations = str(observations).strip()
        self.cases.save(self.case)
        # IB first-step intake is not allowed to skip the separate regulation
        # and competence/approval screens. Even a negative result proceeds to
        # clarification, so the employee can report an earlier acceptance or
        # approval and supply the missing legal basis; it never falls directly
        # into investigative routing.
        if modes.is_ib(self.mode) and not ib_route_assessment:
            preflight_node = "1"
            if not cases.ib_clarify_preflight_complete(self.case, preflight_node):
                same_node = (str(self.case.ib_preflight_node or "").strip()
                             == preflight_node)
                phase = ("competence" if same_node
                         and self.case.ib_preflight_regulation else "regulation")
                self._send_ib_clarify_preflight(preflight_node, phase)
                return
            # Clarification always follows both preflight stages.
            self._send_clarify_request(preflight_node)
            return
        if ib_route_assessment and (
                not modes.is_ib_appeal(self.mode)
                or self.case.ib_route_status == cases.IB_ROUTE_UNKNOWN):
            QMessageBox.information(
                self, "Маршрут IB",
                "Сначала зафиксируйте, переадресовало ли ОГП обращение в IB.")
            return
        self.intake_pending = True
        self.status.setText(
            ("Проверка ситуации: перезапуск с чистым чатом…"
             if modes.is_decree(self.mode)
             else "Проверка обращения: перезапуск с чистым чатом…"))
        redirect_check = bool(redirect_check or self.case.redirect_check_pending)
        if redirect_check:
            self.case.redirect_check_pending = True
            self.case.redirect_check_passed = False
            self.case.redirect_check_previous = {
                "outcome": str(self.case.outcome or ""),
                "status": str(self.case.status or ""),
            }
            self.cases.save(self.case)
            self.status.setText("Переадресация не оформлена: проверяем форму и компетенцию IB…")
        text = cases.intake_request(
            self.case, self.fields["author_name"].text().strip(),
            mode=self.mode, redirect_check=redirect_check)
        # v43.2: заявка НЕ уходит сразу. Клиент перезапускается, чат
        # поднимается заново (без старых записей и ответов), и уже после этого
        # запрос отправляется — так решил пользователь.
        folder = self.cases.folder(self.case.number)
        try:
            request_name = ("Проверка ситуации (заявка).txt"
                            if modes.is_decree(self.mode) else
                            ("Проверка обращения IB после уточнения маршрута.txt"
                             if ib_route_assessment else
                             "Проверка обращения (заявка).txt"))
            request_path = folder / request_name
            request_path.write_text(text, encoding="utf-8")
            # v96: текст обращения и legacy-служебная фраза сохраняются
            # внутри связанных .txt-файлов; поле запроса/composer остаётся пустым.
            appeal_path = ai_request.write_appeal_file(
                folder, str(self.case.appeal_raw or ""), mode=self.mode)
            record = pending_send.build_record(
                kind="intake", request_text=text,
                message_text=ai_request.intake_message(appeal_path.name,
                                                       mode=self.mode),
                appeal_path=str(appeal_path),
                appeal_text=str(self.case.appeal_raw or ""),
                source_path=str(request_path),
                case_number=str(self.case.number),
                stage_kind=cases.STAGE_INTAKE,
                stage_index=self.case.stage_number(cases.STAGE_INTAKE),
                document_kind="gov",
                mode=self.mode,
                # v100: режим этой формы задаёт общий Government-файл и
                # только собственную инструкцию функции на всех этапах.
                section=(instructions.SECTION_IB if
                         (modes.is_ib(self.mode) or redirect_check) else
                         instructions.SECTION_GOVERNMENT),
                # v67 (п.3): заявка проверки обращения — это заявка УЗЛА «1».
                # Без `node_kind` клиент не узнавал свою заявку в
                # `_pending_answer_received`, слот оставался занятым и
                # очередь не поднималась: «Постановление этапа 1: заявка в
                # очереди…» висело, пока прокурор не жал «Сформировать».
                node_kind="1",
                title=("Проверка ситуации №" if modes.is_decree(self.mode)
                       else ("Проверка IB после маршрута №" if ib_route_assessment
                             else "Проверка обращения №")) + str(self.case.number))
            mode, record = pending_send.enqueue(self._documents_root(), record)
        except Exception:
            diag.exception("ui.gov.intake.pending")
            QMessageBox.warning(
                self, "Не удалось сохранить заявку",
                "Заявка на проверку обращения не сохранена, отправка отменена.")
            self.intake_pending = False
            return
        if mode != "saved":
            # v76 (решение пользователя `queue_fix`): проверка обращения тоже не
            # затирает заявку в полёте.
            self._note_deferred(record, mode, "ui.gov.intake.deferred")
            return
        self.intake_hint.setText(
            "Заявка сохранена в .txt. Чат перезапустится с чистым диалогом, "
            "прикрепит только файлы и отправит их штатной кнопкой; поле чата "
            "останется пустым. Ответ придёт служебным блоком "
            "«ПРОВЕРКА ОБРАЩЕНИЯ», а это окно обновится по нему.")
        self.intake_hint.setStyleSheet("color: #7c83ff; font-size: 11px;")
        self.restart_requested.emit(record, str(request_path))
        # v49 (замечание пользователя): «кнопки „Проверка ИИ“, „Сформировать“
        # и схожие не должны закрывать окно „Постановление Обращение №“ —
        # форма должна обновляться по отправленному запросу и полученному
        # ответу ИИ». Раньше здесь стоял `self.accept()`: окно исчезало, и
        # прокурор не видел ни заявки, ни ответа. Теперь окно остаётся
        # открытым и ждёт ответ (`intake_pending`).
        self._mark_request_sent("Проверка ИИ")

    def _send_gap_chains_request(self) -> None:
        """v81 (`one_round_before_chain`): заявка цепочки после ответов.

        Раунд 1 проверки полноты закрыт ответами прокурора (или стоп-краном),
        поэтому следующим запросом уходит заявка цепочки постановлений
        (`gap_request(round2=True)`): тот же file-only путь, что у проверки
        обращения, — заявка в `.txt`, чистый чат и только вложения.
        """
        raw = (self.texts["appeal_raw"].toPlainText().strip()
               or str(self.case.appeal_raw or ""))
        if not raw:
            QMessageBox.information(
                self, modes.text(self.mode, "tab_case"),
                modes.text(self.mode, "situation_placeholder"))
            return
        self.case.appeal_raw = raw
        self.cases.save(self.case)
        # v86 (п.2, решение `remove_all_harvest_from_clarify`): остановки
        # перед заявкой цепочки больше нет. Раунд «Направление дела» отменён, а
        # его вопросы («нужно ли истребовать информацию», «куда направить
        # дело») ИИ задаёт в «Уточнении» ДО соответствующего подэтапа —
        # правило стоит в промте 1.51. Ответ прокурора живёт в памяти дела.
        text = cases.intake_request(
            self.case, self.fields["author_name"].text().strip(),
            mode=self.mode, round2=True)
        folder = self.cases.folder(self.case.number)
        try:
            request_path = folder / "Проверка ситуации (цепочки, заявка).txt"
            request_path.write_text(text, encoding="utf-8")
            appeal_path = ai_request.write_appeal_file(
                folder, raw, mode=self.mode)
            record = pending_send.build_record(
                kind="intake", request_text=text,
                # v90 (`two_messages`): legacy-инструкция раунда 2 описывает
                # варианты цепочки без служебного блока проверки. В v96 она
                # переносится в связанный `.txt`, а не вводится в composer.
                message_text=ai_request.intake_message(
                    appeal_path.name, mode=self.mode, round2=True),
                appeal_path=str(appeal_path),
                appeal_text=raw,
                source_path=str(request_path),
                case_number=str(self.case.number),
                stage_kind=cases.STAGE_INTAKE,
                stage_index=self.case.stage_number(cases.STAGE_INTAKE),
                document_kind="gov",
                mode=self.mode,
                # v100: режим этой формы задаёт общий Government-файл и
                # только собственную инструкцию функции на всех этапах.
                section=(instructions.SECTION_IB if modes.is_ib(self.mode)
                         else instructions.SECTION_GOVERNMENT),
                node_kind="1",
                title="Проверка ситуации №" + str(self.case.number))
            mode, record = pending_send.enqueue(self._documents_root(), record)
        except Exception:
            diag.exception("ui.gov.gap.pending")
            QMessageBox.warning(
                self, "Не удалось сохранить заявку",
                "Заявка на цепочку постановлений не сохранена, отправка "
                "отменена.")
            return
        if mode != "saved":
            self._note_deferred(record, mode, "ui.gov.gap.deferred")
            return
        self.intake_hint.setText(
            "Ответы раунда полноты сохранены. Чат перезапустится и уйдёт "
            "заявка цепочки постановлений; варианты цепочки появятся в "
            "этой вкладке.")
        self.intake_hint.setStyleSheet("color: #7c83ff; font-size: 11px;")
        self.restart_requested.emit(record, str(request_path))
        self._mark_request_sent("Цепочка после уточнения")

    def _note_deferred(self, record, mode: str, event: str) -> None:
        """Заявка встала в очередь, а не в активный слот отправки (v76).

        Решение пользователя `queue_fix` по выгрузке «Постановление_76.7z»:
        «все заявки в очередь молча, ни одна не может затереть другую». В бою
        заявка уточнения этапа 3 перезаписала заявку «Дела» на лету — «Дело» не
        ушло вовсе. Теперь заявка, которая не попала в слот, ждёт в очереди
        (`pending_send.enqueue`), а прокурор видит это одной строкой в форме —
        без вопросов и диалогов. Отправка начнётся сама, как только придёт
        ответ по текущей заявке (`main._drain_pending_queue`).
        """
        try:
            diag.event(event, mode=str(mode or ""),
                       kind=(record or {}).get("kind"),
                       node=(record or {}).get("node_kind"),
                       case=(record or {}).get("case_number"),
                       queue=pending_send.queue_len(self._documents_root()))
        except Exception:
            diag.exception("ui.gov.deferred.event")
        note = pending_send.deferred_note(self._documents_root(), record, mode)
        if hasattr(self, "status"):
            self.status.setText(note)
        if hasattr(self, "intake_hint") and \
                str((record or {}).get("kind") or "") == "intake":
            self.intake_hint.setText(note)
            self.intake_hint.setStyleSheet("color: #f59e0b; font-size: 11px;")

    def _mark_request_sent(self, what: str) -> None:
        """Отмечает В СТРОКЕ СТАТУСА, что заявка ушла и ждём ответ ИИ (v49).

        Окно остаётся открытым (раньше `self.accept()` его закрывал), поэтому
        пользователь видит, что запрос отправлен. Снимается отметка ответом ИИ
        (`note_answer_received`).

        v84 (решение пользователя `wait_state` = remove_everywhere): отметка
        НЕ гасит главную кнопку и НЕ меняет её подпись — прежняя блокировка и
        была дефектом («кнопка „Этап X“ постоянно принимала значение „Ждем
        ответ ИИ“ и не нажималась, поэтому я не мог сформировать „Дело“»).
        Ожидание видно здесь, в строке статуса, и в подсказке кнопки
        (`_refresh_main_action`). От дубля защищает очередь `pending_send`
        (`same_request` → «duplicate»), а не недоступная кнопка.
        """
        self.waiting_for_answer = str(what or "")
        # Подсказка кнопки пересчитывается по новому состоянию ожидания, а
        # подпись и доступность остаются за этапом.
        self._refresh_main_action()
        self.status.setText(
            f"{what}: заявка отправлена — ждём ответ ИИ. Окно останется "
            "открытым и обновится по ответу; кнопка остаётся на своём "
            "этапе.")
        if hasattr(self, "intake_btn"):
            self.intake_btn.setToolTip(
                "Заявка отправлена: окно обновится по ответу ИИ")
        if hasattr(self, "intake_hint") and what == "Постановление":
            self.intake_hint.setText(
                "Заявка отправлена. Окно не закрывается: ответ ИИ обновит "
                "«Обстоятельства» и цепочку этапов.")
            self.intake_hint.setStyleSheet("color: #7c83ff; font-size: 11px;")

    def note_answer_received(self, text: str = "") -> None:
        """Ответ ИИ получен: форма снова готова к работе (v49).

        Вызывается из main при разборе ответа (`_apply_gov_intake` и
        `_apply_gov_answer`). Окно при этом НЕ закрывается и НЕ перезапускается:
        обновляются только поля, этап и статус.
        """
        self.waiting_for_answer = ""
        # v69 (решение `send_banner`): ответ пришёл — плашка ожидания в окне
        # «Уточнение» больше не нужна, окно покажет разобранные вопросы.
        self._clarify_waiting = {}
        if text and hasattr(self, "intake_hint"):
            self.intake_hint.setTextFormat(Qt.TextFormat.PlainText)
        # v61: после ответа ИИ подпись кнопки и её доступность пересчитывает
        # ogp_flow (этап 1 → этап 2 → этап 3).
        self._refresh_main_action()
        self.status.setText("Ответ ИИ получен — форма обновлена")

    def note_clarify_answer(self, kind: str = "") -> None:
        """Ответ ИИ на заявку уточнения получен: плашка ожидания снята (v69).

        Решение пользователя `send_banner`: окно «Уточнение» открывается при
        отправке заявки с плашкой «Заявка отправлена в HH:MM:SS — ждём ответ
        ИИ…», а по ответу плашка сменяется вопросами (или честной подписью,
        если блок вопросов не разобрался). Метод зовёт `main._apply_gov_clarify`
        ДО перерисовки окна, поэтому он обязан работать и когда окно закрыто.
        """
        waiting = dict(getattr(self, "_clarify_waiting", None) or {})
        self._clarify_waiting = {}
        if kind and str(waiting.get("kind", "")) not in ("", str(kind)):
            # Ответ пришёл на раунд другого узла: ожидание по этому узлу
            # оставляем, чтобы плашка не пропала раньше своего ответа.
            self._clarify_waiting = waiting
            return
        window = getattr(self, "clarify_window", None)
        if window is not None and window.isVisible():
            self._refresh_clarify_window()

    def _intake_recheck(self) -> None:
        """Repeat the mode-appropriate review rather than using Gov intake in IB."""
        if not self.texts["appeal_raw"].toPlainText().strip():
            return
        if modes.is_ib(self.mode):
            self.case.ib_preflight_node = ""
            self.case.ib_preflight_report = ""
            self.case.ib_preflight_regulation = ""
            self.case.ib_preflight_competence = ""
            self.case.ib_preflight_approval = ""
            self.cases.save(self.case)
            self._intake_check()
            self.recheck_count.setText(
                "Отправлена повторная проверка IB: регламент и компетенция.")
            return
        self.case.intake_checks = int(getattr(self.case, "intake_checks", 0) or 0)
        self._intake_check()
        self.recheck_count.setText(
            "Отправлена повторная проверка: ИИ перечитает обращение.")

    def _take_in_work(self) -> None:
        """«Взять ситуацию в работу» — заявка цепочки постановлений (v90).

        Решение пользователя `add_take_in_work` по выгрузке
        «Постановление_90.7z» (пункт 2 «Обратная связь.docx»): в постановлении
        по ситуации приёма обращения нет, кнопок «Принять всё равно» и
        «Проверить ещё раз» там нет вовсе, а ход вперёд прокурору нужен —
        особенно когда ответ ИИ на раунд проверки полноты не разобрался.
        Кнопка отправляет заявку раунда 2 узла «Описание ситуации»
        (`_send_gap_chains_request`): тот же file-only путь, что и после ответов
        прокурора, — `.txt`-заявка, чистый чат и отправка только вложений.
        """
        diag.event("ui.gov.take_in_work", case=str(self.case.number or ""))
        self._send_gap_chains_request()

    def _force_accept(self) -> None:
        """Прокурор не согласен с отказом ИИ и принимает обращение сам (v42).

        v90 (`add_take_in_work`): в постановлении по ситуации приёма обращения
        нет вовсе — запись «принято вопреки ответу ИИ» в дело прокурора не
        пишется. В выгрузке «Постановление_90.7z» нажатие этой кнопки (она
        вернулась на экран перерисовкой дела) дало делу основание «решение
        прокурора вопреки ответу ИИ (решение прокурора вопреки ответу ИИ)» —
        двойную обёртку — и отметку выполненного этапа приёма, которого в этом
        режиме нет.
        """
        if modes.is_ib(self.mode):
            diag.event("ui.ib.force_accept_ignored",
                       case=str(self.case.number or ""))
            self.intake_hint.setText(
                "В IB нет кнопки принятия вопреки проверке Government: "
                "сначала завершите проверку IB и уточните маршрут обращения.")
            self.intake_hint.setStyleSheet("color: #f59e0b; font-size: 11px;")
            return
        if modes.is_decree(self.mode):
            diag.event("ui.gov.force_accept_ignored",
                       case=str(self.case.number or ""))
            self.intake_hint.setText(
                "В постановлении по ситуации обращение не принимается: "
                "ситуация берётся в работу кнопкой «Взять ситуацию в работу» "
                "(заявка цепочки постановлений).")
            self.intake_hint.setStyleSheet("color: #f59e0b; font-size: 11px;")
            return
        if not self.case.appeal_raw.strip():
            return
        # v90: основание отказа ИИ берётся из дела — `apply_intake` сам
        # оборачивает его словами «решение прокурора вопреки ответу ИИ (…)»,
        # поэтому служебную фразу вторым основанием передавать нельзя.
        self.case.apply_intake({"state": cases.INTAKE_ACCEPTED,
                                "basis": str(self.case.intake_basis or ""),
                                "raw": self.case.intake_answer}, force_accept=True)
        self.cases.save(self.case)
        self._refresh_case_view()
        self.intake_hint.setText(
            f"Обращение принято решением "
            f"{modes.operator_role(self.mode, 'genitive')} (ИИ отказал). "
            "Основание отказа ИИ сохранено в деле.")
        self.intake_hint.setStyleSheet("color: #34d399; font-size: 11px;")
        self.tabs.setCurrentIndex(1)

    def apply_intake_answer(self, text: str) -> bool:
        """Вызывается из main, когда ответ ИИ на проверку пришёл (v42).

        Возвращает True, если состояние дела изменилось. Блок не распознан —
        состояние не трогаем: пользователь увидит подсказку и сможет нажать
        «Проверить ещё раз».
        """
        self.intake_pending = False
        result = cases.parse_intake_answer(text)
        if not result.get("ok"):
            self.intake_hint.setText(
                "В ответе ИИ нет служебного блока «ПРОВЕРКА ОБРАЩЕНИЯ» — "
                "состояние дела не изменено. Нажмите «Проверить ещё раз».")
            self.intake_hint.setStyleSheet("color: #f59e0b; font-size: 11px;")
            return False
        self.case.apply_intake(result)
        # v60: служебное слово ИИ переводится в исход этапа 1 (пять вариантов
        # блок-схемы), а отдельный блок «ПЛАН ЭТАПА 2» — в цепочку шагов.
        outcome = {
            cases.INTAKE_ACCEPTED: ogp_chain.OUTCOME_ACCEPT,
            cases.INTAKE_DEFECTS: ogp_chain.OUTCOME_DEFECTS,
            cases.INTAKE_REFUSED: ogp_chain.OUTCOME_REFUSE,
            cases.INTAKE_REDIRECTED: ogp_chain.OUTCOME_REDIRECT,
            cases.INTAKE_TERMINATED: ogp_chain.OUTCOME_STOP,
        }.get(result.get("state", ""))
        if outcome:
            previous = self.case.outcome
            self.case.set_outcome(outcome)
            # План шагов ОБНОВЛЯЕМ только у принятого обращения: при отказе
            # или прекращении цепочка этапа 2 не имеет смысла (ТЗ, п. 2.1).
            steps = ogp_chain.parse_plan(text)
            if outcome == ogp_chain.OUTCOME_ACCEPT:
                added = self.case.apply_plan(steps)
                if added:
                    self.status.setText(f"План этапа 2: шагов {added}")
            elif previous == ogp_chain.OUTCOME_ACCEPT:
                self.case.work_plan = []
                self.case.work_step = 0
        self.cases.save(self.case)
        # v49: окно не закрывается — обновляем подсказку реквизитов по
        # ключевым словам ответа ИИ.
        self._on_appeal_changed()
        if result["state"] == cases.INTAKE_ACCEPTED:
            if modes.is_ib(self.mode):
                self.intake_hint.setText(
                    "ИИ: предварительная проверка пройдена; это не означает "
                    "принятия к производству или возбуждения дела. Следующий "
                    "законный шаг определяется с учётом подтверждённого маршрута, "
                    "материалов и полномочий IB. Основание: "
                    f"{result.get('basis') or '—'}.")
            else:
                self.intake_hint.setText(
                    f"ИИ: обращение принято к производству. Основание: "
                    f"{result.get('basis') or '—'}. Дело в работе — переходите к "
                    "«Обстоятельствам».")
            self.intake_hint.setStyleSheet("color: #34d399; font-size: 11px;")
            # v43: вкладку открываем, но этап НЕ переключаем — прокурор сам
            # решает, каким документом продолжить.
            self.tabs.setCurrentIndex(1)
        else:
            self.intake_hint.setText(
                f"ИИ: {result['state']}. Основание: {result.get('basis') or '—'}. "
                "Можно проверить ещё раз или принять обращение вопреки ответу ИИ.")
            self.intake_hint.setStyleSheet("color: #f59e0b; font-size: 11px;")
        self.note_answer_received()
        self._refresh_case_view()
        self._refresh_chain_view()
        return True

    # -------------------------------------------------------------- открыть дело

    def _open_case_dialog(self) -> None:
        """«Открыть обращение №X»: тот же список дел, что и на старте (v43)."""
        dialog = GovCasesDialog(self.cases, parent=self,
                                title="Открыть обращение")
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        if dialog.new_requested:
            self.new_case()
            return
        if dialog.selected_case is not None:
            self.open_case(dialog.selected_case)

    def new_case(self) -> None:
        """Новое обращение: чистая форма БЕЗ записи на диске (v43, v67).

        v67 (п.1 обратной связи 66v, решение пользователя `no_save_until_used`):
        «„Новое обращение“ и открытие формы дают чистую форму БЕЗ записи; дело
        пишется на диск только когда появился текст обращения или ушла первая
        заявка». Раньше здесь стоял `self.cases.save(self.case)`, и каждое
        открытие формы заводило пустое дело: в выгрузке «Постановление_66v.7z»
        это `cases/1`, `cases/3`, `cases/4` с `appeal_raw=""` — они заняли общие
        номера 0001/0003/0004, и настоящее обращение стало №2 («0002-X» вместо
        «0001-X»). Теперь дело заводит `_on_appeal_changed`, как только в поле
        появился текст.
        """
        self.case = self._use_case(self._new_blank_case())
        self.texts["appeal_raw"].blockSignals(True)
        self.texts["appeal_raw"].clear()
        self.texts["appeal_raw"].blockSignals(False)
        for key in ("facts_video", "facts_for", "facts_against", "proposal",
                    "own_decision"):
            widget = self.texts.get(key)
            if widget is not None:
                widget.blockSignals(True)
                widget.clear()
                widget.blockSignals(False)
        self.fields["case_number"].setText(str(self.case.number or ""))
        self.fields["appeal_number"].clear()
        self.intake_hint.setText(
            "Вставьте обращение и нажмите «Проверка ИИ»: состояние дела "
            "обновится по ответу ИИ.")
        self.intake_hint.setStyleSheet("color: #8f96bf; font-size: 11px;")
        self.recheck_count.clear()
        self._fill_types(gdata.GOV_STAGE_PRIMARY)
        self._select_stage(cases.STAGE_INTAKE)
        self._on_appeal_changed()
        self._refresh_case_view()
        self.status.setText(f"Новое обращение №{self.case.number}")
        self.tabs.setCurrentIndex(0)

    def apply_answer_texts(self, doc: gdata.PostanovlenieProkurora | None = None) -> None:
        """Ответ ИИ → блоки «Обстоятельства» формы (v56).

        Замечание пользователя: «можешь её заполнять данными ИИ после
        „Сформировать“, но всё, что я пишу в Обстоятельства сам, попасть не
        должно… в .png идёт материал, который получен от ИИ».

        Поэтому после ответа ИИ блоки формы заполняются ТЕКСТОМ ИИ:

        * «а) Что видно на видеофиксации» ← раздел «УСТАНОВИЛ» из ответа;
        * «г) Решение прокурора» ← пункты «ПОСТАНОВИЛ» из ответа;
        * «б) Доводы за / против» и «в) Предлагаемое наказание» не трогаются:
          ИИ не делит свой ответ на эти части.

        Что именно записал ИИ, запоминается в деле (`ai_facts`): если
        пользователь поправит блок, в следующий запрос уйдёт только его
        правка, а не текст ИИ повторно.
        """
        if doc is None:
            return
        written = {}
        established = str(doc.get("established") or "").strip()
        if established:
            widget = self.texts.get("facts_video")
            if widget is not None:
                widget.blockSignals(True)
                widget.setPlainText(established)
                widget.blockSignals(False)
            written["facts_video"] = established
        points = [str(point).strip() for point in (doc.points or []) if str(point).strip()]
        if points:
            decision = "\n".join(f"{i}. {point}" for i, point in enumerate(points, 1))
            widget = self.texts.get("own_decision")
            if widget is not None:
                widget.blockSignals(True)
                widget.setPlainText(decision)
                widget.blockSignals(False)
            written["own_decision"] = decision
        if written:
            # v86 (п.2, решение `dedupe_and_keep`): текст ИИ перезаписывает блок
            # «Решение прокурора», а служебные строки ответов прокурора
            # («Ответ прокурора (уточнение 1.1-2, вопрос 2): …») вырезаются из
            # прежнего значения и дописываются к новому — память ответов
            # доживает до заявки итогового «Дела». Метод сам пишет поле,
            # поэтому вызывается ДО записи и значение берётся из дела.
            self.case.remember_ai_facts_with_answers(written)
            for key, value in written.items():
                if key == "own_decision":
                    continue
                setattr(self.case, key, value)
            decision = str(self.case.own_decision or "")
            widget = self.texts.get("own_decision")
            if widget is not None and decision:
                widget.blockSignals(True)
                widget.setPlainText(decision)
                widget.blockSignals(False)
            # v66 (п.6 диагноза): форму пишем ПОЛЕЗНО, а не целым объектом.
            # Раньше `self.cases.save(self.case)` перезаписывала `case.json`
            # устаревшей копией формы, и из дела пропадали `doc_number`, `png`
            # и ответ узла, которые только что записал `main._apply_gov_answer`.
            try:
                merged = self.cases.merge_save(
                    str(self.case.number or ""),
                    facts_video=str(written.get("facts_video", "") or ""),
                    own_decision=str(self.case.own_decision or ""),
                    ai_facts=dict(self.case.ai_facts or {}))
                if merged is not None:
                    self.case = self._use_case(merged)
            except Exception:
                diag.exception("ui.gov.save_case_facts")
            diag.event("gov.answer.facts_written", keys=sorted(written))

    def _clear_facts(self) -> None:
        """Кнопка «Очистить обстоятельства» (v56)."""
        for key in cases.GovCase.FACTS_KEYS:
            widget = self.texts.get(key)
            if widget is not None:
                widget.blockSignals(True)
                widget.setPlainText("")
                widget.blockSignals(False)
        self.case.clear_facts()
        try:
            self.cases.save(self.case)
        except Exception:
            diag.exception("ui.gov.clear_facts")
        # v62.3: подсказки-абзацы из формы убраны, `work_hint` больше нет
        # (поле проверялось через `hasattr`, поэтому вреда не было, но и
        # смысла держать мёртвую ссылку нет).
        diag.event("gov.facts.cleared")
        self._refresh_case_view()

    def refresh_document(self, doc: gdata.PostanovlenieProkurora | None = None) -> None:
        """Показывает в форме постановление, собранное из ответа ИИ (v49).

        Замечание пользователя: «окно „Постановление Обращение №“ не должно
        закрываться по „Проверке ИИ“ и „Сформировать“ — форма должна
        обновляться по отправленному запросу и полученному ответу ИИ». Поэтому
        после ответа ИИ форма остаётся открытой: поля «Постановления»
        заполняются значениями из ответа, этап и статус перечитываются.
        """
        if doc is not None:
            try:
                self.document = gdata.PostanovlenieProkurora.from_dict(doc.to_dict())
            except Exception:
                diag.exception("ui.gov.refresh_document")
            else:
                for key in ("doc_type", "doc_number", "doc_date", "author_name",
                            "author_rank", "author_id", "city", "violation_act",
                            "violation_clause", "legal_basis", "penalty"):
                    widget = self.fields.get(key)
                    value = self.document.get(key)
                    if widget is not None and value:
                        widget.setText(value)
                legal = self.texts.get("legal_basis")
                if legal is not None and self.document.get("legal_basis"):
                    legal.blockSignals(True)
                    legal.setPlainText(self.document.get("legal_basis"))
                    legal.blockSignals(False)
        self.note_answer_received()
        self._refresh_case_view()
        # v67 (п.4): новый PNG появился на диске — список постановлений в окне
        # «Постановления» обновляется, но не во время ввода и не при открытом
        # выпадающем списке (иначе сбросился бы выбор прокурора).
        self._refresh_docs_window(defer_if_busy=True)

    def adopt_case(self, case: cases.GovCase | None) -> None:
        """Принять свежую копию дела, сохранённую main (v66).

        Пункт 6 диагноза: после ответа ИИ у клиента оставалось две копии дела —
        свежая в main и устаревшая в форме. Любое сохранение из формы стирало
        номер постановления, путь к PNG и ответ узла. Поэтому main передаёт
        форме свою копию, и форма продолжает работу с ней.

        В отличие от `refresh_case`, вкладку и выбранный этап не трогаем:
        метод вызывается в момент, когда прокурор может быть на другой вкладке.
        """
        if case is None:
            return
        self.case = self._use_case(case)
        self.intake_pending = False
        try:
            self._refresh_case_view()
        except Exception:
            diag.exception("ui.gov.adopt_case")

    def refresh_case(self, case: cases.GovCase | None = None) -> None:
        """Перечитывает дело после ответа ИИ, не сбивая вкладку и этап (v43).

        Нужно, когда ответ на «Проверку ИИ» приходит при открытой форме: статус
        и кнопки обновляются, а выбранный пользователем этап и текущая вкладка
        остаются на месте (замечание про «этап 1 → этап 2»).
        """
        latest = case
        if latest is None:
            latest = self.cases.load(str(self.case.number or ""))
        if latest is None:
            return
        if str(getattr(latest, "number", "") or "") != \
                str(getattr(self.case, "number", "") or ""):
            self._selected_plan_kind = ""
        self.case = self._use_case(latest)
        # v69: дело перечитано после ответа ИИ (`main._apply_gov_clarify` зовёт
        # этот метод и затем `show_clarify`) — ожидание ответа уточнения снято.
        self._clarify_waiting = {}
        self.fields["case_number"].setText(str(latest.number or ""))
        self.fields["appeal_number"].setText(str(latest.appeal_number or ""))
        if latest.intake_answer:
            self.intake_hint.setText(
                f"Решение ИИ по обращению: {latest.status_label()}. Основание: "
                f"{latest.intake_basis or '—'}.")
            self.intake_hint.setStyleSheet("color: #8f96bf; font-size: 11px;")
        # v49: если форма ждала ответ — он получен, форма снова готова к
        # работе. Окно при этом остаётся открытым.
        #
        # v84 (пункт 2 «Обратная свзяь.docx», решение `wait_state` =
        # remove_everywhere): отметка снимается ВСЕГДА, а не только у
        # «Проверки ИИ». Прежняя проверка и была причиной дефекта: ответ
        # уточнения приходит через `main._apply_gov_clarify` сюда же, отметка
        # оставалась, и главная кнопка навсегда вставала в «Ждём ответ ИИ»
        # (выгрузка «Постановление_84.7z»: с 02:04:45 до закрытия браузера).
        if str(getattr(self, "waiting_for_answer", "") or "").strip():
            self.note_answer_received()
        # v66: ответ этапа 1 обработан — ожидание снимаем. Флаг живёт на форме
        # (`self.intake_pending`), а сбрасывал его только `apply_intake_answer`,
        # который main не вызывает: ожидание оставалось навсегда, и форма
        # вечно считалась «ждущей ответа».
        if latest.intake_answer or latest.outcome:
            self.intake_pending = False
        # v66: одна копия дела — форма продолжает работать с тем объектом,
        # который сохранил main (иначе следующее сохранение сотрёт его поля).
        if latest is not self.case:
            self.case = self._use_case(latest)
        self._refresh_case_view()
        # v63 (п.3): «если „В процессе“ — то есть решение „принятие“ — переход
        # в поле „Цепочка этапов“ (автопереход)». После ответа этапа 1 форма
        # сама открывает вкладку цепочки: там видны состояние этапа 1 и три
        # варианта цепочки этапа 2. При отказе и переадресации остаёмся на
        # вкладке «Обращение»: дальше по делу делать нечего.
        self._goto_chain_after_intake()

    def _goto_chain_after_intake(self) -> None:
        """Автопереход на «Цепочку этапов» после принятия обращения (v63)."""
        # v82 (`decree_flow`): в надзорном режиме решения о приёме нет, а
        # цепочка приходит ответом на проверку ситуации. Раньше форма
        # оставалась на вкладке «Постановление» без подсказки — прокурор не
        # видел, что цепочка получена и что делает клиент дальше.
        if modes.is_decree(self.mode):
            if not (self.case.work_chains or self.case.work_plan):
                return
            if hasattr(self, "tabs") and self.tabs.currentIndex() != 1:
                self.tabs.setCurrentIndex(1)
            if str(getattr(self, "waiting_for_answer", "") or "").strip():
                self.status.setText(
                    "Цепочка получена — заявка первого постановления ушла в "
                    "ИИ, ждём ответ")
            else:
                self.status.setText(
                    "Цепочка получена — выберите вариант и нажмите «"
                    + ogp_stages.node_caption(self.case) + "»")
            return
        state = ogp_stages.stage1_from_outcome(self.case.outcome)
        if not state or ogp_stages.stage1_closes(state):
            return
        # v66: флаг ожидания живёт на ФОРМЕ. В v65 здесь читался
        # `self.case.intake_pending` — у `GovCase` такого атрибута нет,
        # автопереход падал с AttributeError (`gov.intake.refresh_dialog` в
        # журнале выгрузки), и форма не открывала «Цепочку этапов».
        if self.intake_pending:
            return
        if hasattr(self, "tabs") and self.tabs.currentIndex() != 1:
            self.tabs.setCurrentIndex(1)
        if not (self.case.work_chains or self.case.work_plan):
            # v66: приняли ответ без цепочек — предлагаем ручной повтор, а не
            # сообщаем, что доступен этап 3.
            self.status.setText(
                "Этап 1: принятие, но варианты цепочки этапа 2 не получены — "
                "нажмите «Этап 1» (или «Проверить ещё раз»), чтобы запросить "
                "их повторно.")
            return
        self.status.setText(
            "Этап 1: принятие — выберите вариант цепочки и нажмите «Этап 2.1»")

    def open_case(self, case: cases.GovCase) -> None:
        """Загружает дело в форму: обращение, состояние, обстоятельства (v42)."""
        self.case = self._use_case(case)
        self.cases.save(case)
        self.texts["appeal_raw"].blockSignals(True)
        self.texts["appeal_raw"].setPlainText(case.appeal_raw)
        self.texts["appeal_raw"].blockSignals(False)
        self.fields["case_number"].setText(str(case.number or ""))
        self.fields["appeal_number"].setText(str(case.appeal_number or ""))
        for key in ("facts_video", "facts_for", "facts_against", "proposal",
                    "own_decision"):
            widget = self.texts.get(key)
            if widget is not None:
                widget.blockSignals(True)
                widget.setPlainText(getattr(case, key, "") or "")
                widget.blockSignals(False)
        if case.intake_answer:
            self.intake_hint.setText(
                f"Решение ИИ по обращению: {case.status_label()}. Основание: "
                f"{case.intake_basis or '—'}.")
            self.intake_hint.setStyleSheet("color: #8f96bf; font-size: 11px;")
        self._on_appeal_changed()
        # v43: этап выбирается один раз — при открытии дела, и дальше не
        # меняется сам (замечание про «этап 1 превращался в этап 2»).
        # v43.2: по делу со статусом «Отказано» открывается этап 1 — документ
        # об отказе это первичное решение, и его нужно напечатать в PNG.
        self._select_stage(cases.primary_stage_kind(case))
        self._refresh_case_view()
        self._show_number_state()
        if case.new_numbering():
            self.status.setText(
                f"Открыто обращение №{case.number} · общий номер постановлений "
                f"{case.doc_base}")
        else:
            self.status.setText(f"Открыто обращение №{case.number}")
        self.tabs.setCurrentIndex(0)

    # ------------------------------------------------------------------ данные

    def _collect_case(self) -> None:
        """Переносит поля формы в дело (v42, v49).

        v49: реквизиты обращения (заявитель, нарушитель, дата события, предмет)
        НЕ разбираются из текста обращения — их даёт ИИ ключевыми словами.
        Поэтому проверка ключевых слов выполняется здесь, а не в локальных
        фильтрах: если пользователь переставил реквизиты местами или ИИ
        прислал их в другом порядке, дело всё равно получит верные значения.
        """
        self.case.appeal_raw = self.texts["appeal_raw"].toPlainText().strip()
        number = self.fields["appeal_number"].text().strip()
        self.case.appeal_number = number
        for key in ("facts_video", "facts_for", "facts_against", "proposal",
                    "own_decision"):
            widget = self.texts.get(key)
            if widget is not None:
                setattr(self.case, key, widget.toPlainText().strip())
        self.case.stage_kind = self._stage_kind()
        self._refresh_case_keywords()
        if not self.case.number:
            self.case.number = self.cases.next_number()

    def _refresh_case_keywords(self) -> None:
        """Перечитывает ключевые слова из ответа ИИ на «Проверку ИИ» (v49).

        Ответ уже сохранён в деле (`intake_answer`). Если пользователь повторил
        проверку и ИИ уточнил реквизиты, дело получит новые значения — при
        этом без локального разбора текста обращения.
        """
        if getattr(self, "case", None) is None:
            return
        answer = str(getattr(self.case, "intake_answer", "") or "")
        if not answer.strip():
            return
        try:
            parsed = cases.parse_intake_answer(answer)
        except Exception:
            diag.exception("ui.gov.keywords")
            return
        keywords = (parsed or {}).get("keywords") or {}
        if keywords:
            self.case.apply_keywords(keywords)

    def _fill_defaults(self) -> None:
        """Автозаполнение из Шаблона активного персонажа (v37)."""
        from config import document_defaults
        defaults = document_defaults(self.cfg)
        doc = gdata.PostanovlenieProkurora()
        # v87 (`supervision_preamble`): автозаполнение из шаблона персонажа
        # создаёт новый документ — он тоже должен помнить режим окна, иначе
        # надзорная вводная печаталась формулировкой режима «Обращение».
        doc.gov_mode = str(getattr(self, "mode", "") or "")
        doc.author_name = defaults["author_name"]
        doc.author_rank = (defaults["author_rank"]
                           or modes.operator_role(self.mode, "label"))
        doc.author_id = defaults["author_id"]
        doc.city = defaults["city"]
        self.set_document(doc)
        self._suggest_number()

    def _doc_prefix(self) -> str:
        from config import document_defaults
        return document_defaults(self.cfg).get("gov_doc_prefix") or "AG"

    def _suggest_number(self, force: bool = False) -> None:
        """Suggest a shared case number without replacing a manual value.

        Opening or refreshing a case preserves its saved number, including a
        duplicate explicitly allowed by the user. Only the visible `Следующий
        №` button forces a fresh sequence suggestion.
        """
        if self.case.new_numbering():
            if self.case.has_issued_document():
                self.status.setText(
                    "Базовый номер уже закреплён за сформированными документами "
                    "и не меняется в середине дела.")
                return
            used = self.cases.used_doc_bases(exclude=self.case.number)
            current = dl.normalize_base(self.case.doc_base)
            if force or not current:
                current = dl.suggest_base(used)
                self.case.doc_base = current
                self.cases.save(self.case)
            if not self.case.numbering:
                self.case.numbering = dl.NEW_NUMBERING
                self.cases.save(self.case)
            widget = self.fields.get("doc_number")
            if widget is not None and widget.text().strip() != current:
                widget.blockSignals(True)
                widget.setText(current)
                widget.blockSignals(False)
            self.status.setText(
                f"Базовый номер: {current}. Документы получат хвосты -1, -2 и далее; "
                "следующее обращение/ситуация увеличит часть после «/» в своей серии.")
            return
        number = self.document.auto_number(self.history.used_numbers(),
                                           prefix=self._doc_prefix())
        self.fields["doc_number"].setText(number)

    def _on_doc_base_changed(self, value: str) -> None:
        """Persist a safe user-edited shared ID immediately, without uniqueness gating."""
        case = getattr(self, "case", None)
        if case is None or not case.new_numbering():
            return
        if case.has_issued_document():
            self.status.setText(
                "Базовый номер нельзя менять после формирования документа.")
            self._show_number_state()
            return
        raw = str(value or "")
        normalized = dl.normalize_base(raw)
        if raw.strip() and not normalized:
            self.status.setText(
                "Номер не сохранён: используйте до 64 букв/цифр и безопасные "
                "разделители; формат `115-24-5/31` разрешён.")
            return
        if normalized != str(case.doc_base or ""):
            case.doc_base = normalized
            self.cases.save(case)
        if normalized:
            self.status.setText(
                f"Общий номер дела: {normalized}. Номера документов этапов "
                "формируются с суффиксом шага.")

    def _node_number(self, kind: str = "") -> str:
        """Номер документа узла: общий ID дела плюс стабильный суффикс этапа."""
        try:
            if not self.case.new_numbering():
                return ""
            node = str(kind or "").strip() or self._active_node_kind()
            self.case.ensure_doc_base(self.cases.used_doc_bases(exclude=self.case.number))
            return self.case.doc_number_for(node)
        except Exception:
            diag.exception("ui.gov.node_number")
            return ""

    def _show_number_state(self) -> None:
        """Show the editable shared case number; duplicates are intentionally allowed."""
        if not hasattr(self, "fields") or not hasattr(self, "status"):
            return
        widget = self.fields.get("doc_number")
        if widget is None:
            return
        if not self.case.new_numbering():
            widget.setStyleSheet("")
            widget.setReadOnly(False)
            if hasattr(self, "doc_number_label"):
                self.doc_number_label.setText("Номер")
            if hasattr(self, "doc_number_suggestion"):
                self.doc_number_suggestion.setEnabled(True)
            return
        base = self.case.ensure_doc_base(
            self.cases.used_doc_bases(exclude=self.case.number))
        widget.setStyleSheet("")
        locked = bool(self.case.has_issued_document())
        widget.setReadOnly(locked)
        widget.setToolTip(
            "Базовый номер дела, например 115-24-5/31. До первого документа "
            "его можно изменить; документы получат суффиксы -1, -2 и далее. "
            "Номер следующего дела увеличится после «/» отдельно для обращения "
            "и ситуации."
            if not locked else
            "Базовый номер закреплён сформированными документами и уже не меняется.")
        if hasattr(self, "doc_number_label"):
            self.doc_number_label.setText("Базовый номер")
        if hasattr(self, "doc_number_suggestion"):
            self.doc_number_suggestion.setEnabled(not locked)
        if widget.text().strip() != base:
            widget.blockSignals(True)
            widget.setText(base)
            widget.blockSignals(False)

    def _set_field(self, key: str, value) -> None:
        self.document.set(key, value)

    def _refresh_ooc_hint(self) -> None:
        """Предупреждает о внеигровых терминах прямо при вводе (v36)."""
        if not hasattr(self, "ooc_hint"):
            return
        parts = [w.toPlainText() for w in self.texts.values()]
        parts += [w.text() for w in self.fields.values() if hasattr(w, "text")]
        found = pdata.ooc_terms(" ".join(parts))
        if not found:
            self.ooc_hint.setText("Внеигровых терминов (IC/OOC) нет.")
            self.ooc_hint.setStyleSheet("color: #34d399; font-size: 11px;")
            return
        self.ooc_hint.setStyleSheet("color: #f59e0b; font-size: 11px;")
        self.ooc_hint.setText(
            "Найдены внеигровые термины: " + ", ".join(found) +
            ". В документе их быть не должно.")

    # ------------------------------------------------- папка сохранения (v28)

    def _documents_root(self) -> Path:
        try:
            from config import postanovlenie_dir
            return postanovlenie_dir(self.cfg)
        except Exception:
            diag.exception("ui.postanovlenie.root")
            return self.base_dir / "postanovleniya"

    def _current_folder(self) -> Path:
        return self._documents_root()

    def _current_folder_text(self) -> str:
        # v62: длинный текст про путь сохранения убран (замечание
        # пользователя) — остался только заголовок «Сохранение» нал кнопками,
        # а полный путь виден в подсказке кнопки «Папка…».
        return ""

    def _choose_folder(self) -> None:
        start = str(self._current_folder())
        chosen = QFileDialog.getExistingDirectory(
            self, "Куда сохранять постановления", start)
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

    # ------------------------------------- v67 (п.4): окно «Постановления»

    def _build_docs_window(self) -> QDialog:
        """Отдельное окно «Постановления» справа от формы (v67, п.4).

        Замечание пользователя (обратная связь 66v, п.4): «Необходимо
        предусмотреть кнопку в одной строке с „Закрыть", „Обращения",
        „Обстоятельства" и справа от обстоятельства кнопку с каким-нибудь
        названием „Постановления", в котором можно будет посмотреть .png
        постановления по всем этапам/подэтапам, которые уже сформированы.
        А также кнопку „Открыть папку" именно того постановления, которое
        открыто в этом окне».

        Уточнение пользователя (`viewer_fit` = `fit_page`): страница видна
        ЦЕЛИКОМ и не крупнее 100 %, есть прокрутка, колесо мыши меняет масштаб.
        Список строится по файлам, которые УЖЕ лежат на диске
        (`doc_layout.documents_on_disk`), а не по данным дела: прокурор видит
        ровно то, что напечатано, включая дела прежних версий. Окно не
        модальное — форма остаётся рабочей.
        """
        window = QDialog(self)
        window.setWindowTitle("Постановления")
        window.setWindowFlags(
            Qt.WindowType.Window
            | Qt.WindowType.WindowStaysOnTopHint
        )
        window.setStyleSheet(_dark_style())
        window.setMinimumSize(900, 640)
        layout = QVBoxLayout(window)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(6)

        head = QHBoxLayout()
        head.addWidget(self._label("Постановления", "Title"))
        self.docs_case_label = self._label("", "Caption")
        head.addWidget(self.docs_case_label)
        head.addStretch()
        docs_refresh_btn = QPushButton("Обновить")
        docs_refresh_btn.setToolTip(
            "Перечитать папку обращения: только что напечатанные .png появятся "
            "в списке")
        docs_refresh_btn.clicked.connect(
            lambda _c=False: self._refresh_docs_window(force=True))
        head.addWidget(docs_refresh_btn)
        # v72 (архив «По новым документам.7z», решения `after_stage3` и
        # `system_browser`): итоговое «Дело» живёт отдельной папкой рядом с
        # этапами и попадает в этот список как свой комплект .png, а страница
        # HTML со кликабельными ссылками раздела VI открывается системным
        # браузером отсюда же.
        self.docs_dossier_btn = QPushButton("Страница дела")
        self.docs_dossier_btn.setToolTip(
            "Открыть читаемую страницу итогового дела (HTML) системным "
            "браузером: ссылки раздела «VI. МАТЕРИАЛЫ ДЕЛА» в ней кликабельны, "
            "а в PNG они напечатаны текстом")
        self.docs_dossier_btn.clicked.connect(
            lambda _c=False: self._open_dossier_page())
        head.addWidget(self.docs_dossier_btn)
        self.docs_dossier_build_btn = QPushButton("Собрать дело")
        self.docs_dossier_build_btn.setToolTip(
            "Запросить у ИИ итоговое «Дело» по обращению: доступно, когда "
            "итоговое постановление этапа 3 напечатано, а дело ещё не собрано")
        self.docs_dossier_build_btn.clicked.connect(
            lambda _c=False: self._dossier_build_requested())
        head.addWidget(self.docs_dossier_build_btn)
        self.docs_close_btn = QPushButton("Скрыть")
        self.docs_close_btn.setToolTip(
            "Скрыть окно (вернуть — кнопкой «Постановления» в форме)")
        self.docs_close_btn.clicked.connect(lambda _c=False: window.hide())
        head.addWidget(self.docs_close_btn)
        layout.addLayout(head)

        body = QHBoxLayout()
        body.setSpacing(8)

        side = QVBoxLayout()
        side.setSpacing(4)
        side.addWidget(self._label("Сформированы", "Section"))
        self.docs_list = QListWidget()
        # v69 (решение пользователя `wide_one_row`): список у́же (260–300 px
        # вместо 300–430), чтобы странице и ряду кнопок хватило места.
        self.docs_list.setMinimumWidth(DOCS_LIST_MIN_WIDTH)
        self.docs_list.setMaximumWidth(DOCS_LIST_MAX_WIDTH)
        self.docs_list.setToolTip(
            "Постановления по этапам и подэтапам: файл .png, который уже "
            "напечатан и лежит в папке дела")
        self.docs_list.currentRowChanged.connect(
            lambda _row: self._on_doc_selected())
        side.addWidget(self.docs_list, 1)
        body.addLayout(side, 0)

        right = QVBoxLayout()
        right.setSpacing(4)
        self.docs_view = QScrollArea()
        self.docs_view.setWidgetResizable(False)
        self.docs_view.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.docs_view.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.docs_view.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.docs_image = QLabel("Постановлений пока нет")
        self.docs_image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        # Без внутреннего отступа: метка получает размер ровно по странице
        # (`label.resize(scaled.size())`), иначе край PNG обрезался бы.
        self.docs_image.setStyleSheet("background: #151833;")
        self.docs_view.setWidget(self.docs_image)
        right.addWidget(self.docs_view, 1)
        # Колесо мыши над страницей меняет масштаб, а не прокручивает окно.
        self._docs_wheel_target = self.docs_view.viewport()
        self._docs_wheel_target.installEventFilter(self)

        nav = QHBoxLayout()
        nav.setSpacing(6)
        self.docs_prev_btn = QPushButton("‹ страница")
        self.docs_prev_btn.setToolTip("Предыдущая страница постановления")
        self.docs_prev_btn.clicked.connect(lambda _c=False: self._docs_step_page(-1))
        nav.addWidget(self.docs_prev_btn)
        self.docs_page_info = self._label("—", "Caption")
        nav.addWidget(self.docs_page_info)
        self.docs_next_btn = QPushButton("страница ›")
        self.docs_next_btn.setToolTip("Следующая страница постановления")
        self.docs_next_btn.clicked.connect(lambda _c=False: self._docs_step_page(1))
        nav.addWidget(self.docs_next_btn)
        nav.addSpacing(10)
        zoom_out_btn = QPushButton("−")
        zoom_out_btn.setToolTip("Уменьшить страницу (то же — колесо мыши вниз)")
        zoom_out_btn.clicked.connect(
            lambda _c=False: self._docs_zoom_step(1.0 / DOCS_ZOOM_STEP))
        nav.addWidget(zoom_out_btn)
        self.docs_zoom_label = self._label("100 %", "Caption")
        nav.addWidget(self.docs_zoom_label)
        zoom_in_btn = QPushButton("+")
        zoom_in_btn.setToolTip("Увеличить страницу (то же — колесо мыши вверх)")
        zoom_in_btn.clicked.connect(
            lambda _c=False: self._docs_zoom_step(DOCS_ZOOM_STEP))
        nav.addWidget(zoom_in_btn)
        width_btn = QPushButton("По ширине")
        width_btn.setToolTip(
            "Масштаб по умолчанию (v69): страница во всю ширину окна, вниз "
            "листается прокруткой — текст читается без лупы")
        width_btn.clicked.connect(lambda _c=False: self._docs_zoom_fit_width())
        nav.addWidget(width_btn)
        fit_btn = QPushButton("По размеру")
        fit_btn.setToolTip(
            "Страница целиком, не крупнее 100 % (масштаб v67): весь лист виден "
            "сразу, текст мельче")
        fit_btn.clicked.connect(lambda _c=False: self._docs_zoom_reset())
        nav.addWidget(fit_btn)
        nav.addStretch()
        self.docs_open_folder_btn = QPushButton("Открыть папку")
        self.docs_open_folder_btn.setToolTip(
            "Открыть папку того постановления, которое сейчас показано")
        self.docs_open_folder_btn.clicked.connect(
            lambda _c=False: self._open_doc_folder())
        nav.addWidget(self.docs_open_folder_btn)
        self.docs_open_file_btn = QPushButton("Открыть файл")
        self.docs_open_file_btn.setToolTip(
            "Открыть текущий .png в программе просмотра Windows")
        self.docs_open_file_btn.clicked.connect(
            lambda _c=False: self._open_doc_file())
        nav.addWidget(self.docs_open_file_btn)
        right.addLayout(nav)

        body.addLayout(right, 1)
        layout.addLayout(body, 1)
        return window

    def _toggle_docs_window(self) -> None:
        """Показать/скрыть окно «Постановления» (v67 п.4, v69 — порядок действий).

        v69: окно сначала получает размер и показывается, и ТОЛЬКО потом
        перечитывается папка обращения. В v68 `_refresh_docs_window(force=True)`
        вызывался ДО `show()`, а метод первой строкой выходил, если окно не
        видно, — список оставался пустым или вчерашним, пока его не заполнял
        следующий опрос состояния (да и тот откладывался, пока прокурор печатал
        или держал открытым выпадающий список). Кроме того, масштаб «по ширине»
        считается от реальной ширины области просмотра, поэтому рисовать
        страницу до показа окна бессмысленно.
        """
        window = getattr(self, "docs_window", None)
        if window is None:
            self.docs_window = self._build_docs_window()
            window = self.docs_window
        if window.isVisible():
            window.hide()
            return
        self._place_docs_window()
        window.show()
        window.raise_()
        self._refresh_docs_window(force=True)
        # После первого показа Qt ещё может уточнить размеры области просмотра:
        # пересчитываем страницу следующим оборотом цикла событий.
        QTimer.singleShot(0, lambda: self._show_doc_page())

    def _place_docs_window(self) -> None:
        """Ставит окно постановлений рядом с формой (v67 п.4, v69, v70).

        Окно «Обстоятельства» живёт слева, поэтому это — справа. v69 (решение
        пользователя `wide_one_row`): окно не уже `DOCS_WINDOW_MIN_WIDTH`
        (1500 px) или 1.2 ширины формы — в одном ряду должны вмещаться все
        кнопки. В v68 ширина была `max(620, 0.7 × формы)` = 868 px при минимуме
        окна 900 px, и кнопки обрезались.

        v70 (решение пользователя `narrow`): ширина считается и от экрана
        (`DOCS_WINDOW_SCREEN_FACTOR`), а место выбирает `_side_window_rect`:
        справа → слева → центр. Прежний запасной путь («справа не помещается —
        берём сколько есть») в бою дал 900 px окна и 587 px области просмотра:
        автомасштаб по ширине выходил 34 %, и прокурор 15 раз нажал «−/+» за
        42 секунды, дойдя только до 43 % (`ui.gov.docs_zoom`).
        """
        window = getattr(self, "docs_window", None)
        if window is None:
            return
        geometry = self.frameGeometry()
        screen = self.screen().availableGeometry() if self.screen() else None
        wanted = max(DOCS_WINDOW_MIN_WIDTH,
                     int(geometry.width() * DOCS_WINDOW_WIDTH_FACTOR))
        if screen is not None:
            # v70 (решение пользователя `narrow`): ширина и от экрана — форма
            # в бою узкая (окно встроенного браузера, 453 px), и прежняя
            # формула «1.2 × формы» оставляла окно на минимуме 1500 px, а при
            # форме у правого края экрана сжимала его до 900 px.
            wanted = max(wanted, int(screen.width() * DOCS_WINDOW_SCREEN_FACTOR))
        left, top, width, height = self._side_window_rect(
            wanted, max(640, geometry.height()), DOCS_WINDOW_MIN_WIDTH)
        window.resize(width, height)
        window.move(left, max(0, top))
        diag.event("ui.gov.docs_geometry", width=int(width), height=int(height),
                   left=int(left), top=int(top),
                   form_width=int(geometry.width()),
                   form_right=int(geometry.right()),
                   screen_width=int(screen.width()) if screen else 0)

    def _refresh_docs_window(self, defer_if_busy: bool = False,
                             force: bool = False) -> None:
        """Перечитать папку обращения и обновить список постановлений (v67, п.4).

        Список — по файлам на диске, поэтому в нём видны и постановления,
        напечатанные прежними версиями клиента, и все подэтапы цепочки.

        Метод зовётся часто (после каждого ответа ИИ и при обновлении вида
        дела), поэтому список ПЕРЕСТРАИВАЕТСЯ только когда на диске что-то
        изменилось: иначе выбор и прокрутка сбрасывались бы под руками
        прокурора — ровно та жалоба, из-за которой появился пункт 2 («выпадающие
        списки открываются и сразу закрываются»). Кнопка «Обновить» и открытие
        окна перечитывают папку принудительно (`force=True`).
        """
        window = getattr(self, "docs_window", None)
        if window is None:
            return
        if not force and not window.isVisible():
            # v69: принудительное обновление (открытие окна, кнопка «Обновить»)
            # работает и до `show()`. В v68 эта проверка стояла первой и
            # отменяла `_refresh_docs_window(force=True)` из
            # `_toggle_docs_window` — окно открывалось с пустым списком.
            return
        if defer_if_busy and self._ui_busy():
            # v67 (п.2): не перестраивать список под руками прокурора.
            self._defer_sync("docs")
            return
        try:
            items = dl.documents_on_disk(
                self._documents_root(), str(self.case.number or ""),
                str(self.case.doc_base or ""), mode=self.mode)
        except Exception:
            diag.exception("ui.gov.docs_scan")
            items = []
        list_widget = getattr(self, "docs_list", None)
        if list_widget is None:
            return
        signature = _docs_signature(items, str(self.case.number or ""))
        if not force and signature == getattr(self, "_docs_signature", None):
            return
        self._docs_signature = signature
        keep = self._current_doc_caption()
        self._docs_items = items
        label = getattr(self, "docs_case_label", None)
        if label is not None:
            base = str(self.case.doc_base or "").strip()
            label.setText(
                f"{self._case_ref()}"
                + (f" · общий номер {base}" if base else "")
                + f" · постановлений: {len(items)}")
        list_widget.blockSignals(True)
        try:
            list_widget.clear()
            for item in items:
                pages = item.get("pages") or []
                entry = QListWidgetItem(str(item.get("caption", "")))
                entry.setToolTip(
                    f"Страниц: {len(pages)}\nПапка: {item.get('folder', '')}")
                list_widget.addItem(entry)
        finally:
            list_widget.blockSignals(False)
        row = -1
        if keep:
            for index, item in enumerate(items):
                if str(item.get("caption", "")) == keep:
                    row = index
                    break
        if not items:
            self._docs_current_caption = ""
            self._docs_page_index = 0
            self._show_doc_page()
            return
        if row < 0:
            # v69 (решение пользователя `current_stage`): показать постановление
            # ТЕКУЩЕГО подэтапа/этапа, а если по нему ещё ничего не напечатано —
            # последнее напечатанное. В v68 всегда выбирался первый пункт списка
            # (этап 1), и прокурор каждый раз листал к нужному документу вручную.
            row = self._docs_preferred_row(items)
        list_widget.setCurrentRow(min(row, len(items) - 1))
        # `currentRowChanged` не придёт, если строка не изменилась.
        self._on_doc_selected()

    def _docs_preferred_row(self, items) -> int:
        """Какое постановление показать при открытии окна (решение `current_stage`).

        Порядок перебора: активный узел формы («1», «2.N», «3»), затем узел,
        которому доступен раунд уточнения (это последний отработанный подэтап),
        и только потом — последний пункт списка: он самый свежий, потому что
        `documents_on_disk` сортирует постановления по порядку этапов.
        """
        if not items:
            return 0
        wanted = []
        try:
            wanted.append(self._active_node_kind())
        except Exception:
            diag.exception("ui.gov.docs_active_node")
        try:
            wanted.append(ogp_stages.clarify_target(self.case))
        except Exception:
            diag.exception("ui.gov.docs_clarify_target")
        for kind in wanted:
            kind = str(kind or "").strip()
            if not kind:
                continue
            for index, item in enumerate(items):
                if str(item.get("node", "") or "") == kind:
                    return index
        return len(items) - 1

    def _current_doc_caption(self) -> str:
        item = self._current_doc()
        return str((item or {}).get("caption", "") or "")

    def _current_doc(self) -> dict | None:
        """Постановление, выбранное в списке окна «Постановления»."""
        items = list(getattr(self, "_docs_items", None) or [])
        list_widget = getattr(self, "docs_list", None)
        if not items or list_widget is None:
            return None
        row = list_widget.currentRow()
        if row < 0 or row >= len(items):
            return None
        return items[row]

    def _on_doc_selected(self) -> None:
        """Выбрано другое постановление — показать его первую страницу."""
        caption = self._current_doc_caption()
        if caption != str(getattr(self, "_docs_current_caption", "") or ""):
            self._docs_current_caption = caption
            self._docs_page_index = 0
        self._show_doc_page()

    def _show_doc_page(self) -> None:
        """Показать текущую страницу: целиком, не крупнее 100 % (v67, п.4)."""
        label = getattr(self, "docs_image", None)
        view = getattr(self, "docs_view", None)
        if label is None or view is None:
            return
        item = self._current_doc()
        pages = [Path(str(page)) for page in ((item or {}).get("pages") or [])]
        info = getattr(self, "docs_page_info", None)
        if not pages:
            label.clear()
            label.setText("Постановлений пока нет.\n"
                          ".png появятся здесь после первого сбора этапа.")
            label.adjustSize()
            if info is not None:
                info.setText("—")
            for name in ("docs_prev_btn", "docs_next_btn",
                         "docs_open_folder_btn", "docs_open_file_btn"):
                button = getattr(self, name, None)
                if button is not None:
                    button.setEnabled(False)
            return
        index = max(0, min(int(getattr(self, "_docs_page_index", 0) or 0),
                           len(pages) - 1))
        self._docs_page_index = index
        page = pages[index]
        pixmap = QPixmap(str(page))
        if pixmap.isNull():
            label.clear()
            label.setText(f"Не удалось открыть файл:\n{page}")
            label.adjustSize()
            if info is not None:
                info.setText(f"стр. {index + 1} из {len(pages)} · файл не читается")
            diag.event("ui.gov.docs_page_failed", page=str(page))
            return
        zoom = self._docs_effective_zoom(pixmap)
        width = max(1, int(round(pixmap.width() * zoom)))
        height = max(1, int(round(pixmap.height() * zoom)))
        scaled = pixmap.scaled(
            width, height,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation)
        label.setPixmap(scaled)
        label.resize(scaled.size())
        if info is not None:
            # v69: имя файла уехало в подсказку — в ряду кнопок оно съедало
            # ~200 px, из-за чего «Открыть папку» и «Открыть файл» не вмещались.
            info.setText(f"стр. {index + 1} из {len(pages)}")
            info.setToolTip(f"{page.name}\n{page}")
        zoom_label = getattr(self, "docs_zoom_label", None)
        if zoom_label is not None:
            zoom_label.setText(f"{int(round(zoom * 100))} %")
        # v70 (решение пользователя `narrow`): в журнал пишется не только
        # процент, но и откуда он взялся — размер области просмотра и листа.
        # По выгрузке «Постановление_69-2.7z» пришлось восстанавливать это
        # арифметикой: 34 % при листе 1654 px означали область просмотра
        # ≈587 px, то есть окно было узким.
        view = getattr(self, "docs_view", None)
        diag.event("ui.gov.docs_page", percent=int(round(zoom * 100)),
                   image_w=int(pixmap.width()), image_h=int(pixmap.height()),
                   view_w=int(view.viewport().width()) if view is not None else 0,
                   view_h=int(view.viewport().height()) if view is not None else 0,
                   manual=bool(float(getattr(self, "_docs_zoom", 0.0) or 0.0) > 0),
                   fit_mode=str(getattr(self, "_docs_fit_mode", "") or ""))
        prev_btn = getattr(self, "docs_prev_btn", None)
        if prev_btn is not None:
            prev_btn.setEnabled(index > 0)
        next_btn = getattr(self, "docs_next_btn", None)
        if next_btn is not None:
            next_btn.setEnabled(index < len(pages) - 1)
        for name in ("docs_open_folder_btn", "docs_open_file_btn"):
            button = getattr(self, name, None)
            if button is not None:
                button.setEnabled(True)

    def _docs_effective_zoom(self, pixmap) -> float:
        """Текущий масштаб: ручной, а без него — «страница целиком»."""
        manual = float(getattr(self, "_docs_zoom", 0.0) or 0.0)
        if manual > 0:
            return max(DOCS_MIN_ZOOM, min(DOCS_MAX_ZOOM, manual))
        return self._docs_fit_zoom(pixmap)

    def _docs_fit_zoom(self, pixmap=None) -> float:
        """Автоматический масштаб страницы: по ширине окна (v69) или целиком (v67).

        Решение пользователя `fit_width`: по умолчанию страница занимает всю
        ширину области просмотра и листается вниз прокруткой — «страница
        целиком» для А4 при 200 dpi давала 32 %, и текст был не прочитать
        (журнал выгрузки 68: `ui.gov.docs_zoom percent=26/32`). Кнопка «По
        размеру» возвращает прежний режим v67, «По ширине» — режим по
        умолчанию; «−», «+» и колесо мыши задают ручной масштаб.
        """
        view = getattr(self, "docs_view", None)
        if pixmap is None:
            item = self._current_doc()
            pages = list((item or {}).get("pages") or [])
            if not pages:
                return 1.0
            index = max(0, min(int(getattr(self, "_docs_page_index", 0) or 0),
                               len(pages) - 1))
            pixmap = QPixmap(str(pages[index]))
            if pixmap.isNull():
                return 1.0
        mode = str(getattr(self, "_docs_fit_mode", DOCS_FIT_WIDTH) or "")
        if view is None:
            if mode == DOCS_FIT_PAGE:
                return fit_page_scale(pixmap.width(), pixmap.height(), 1000, 700)
            return fit_width_scale(pixmap.width(), 1000)
        area_w = max(64, view.viewport().width() - DOCS_VIEW_PADDING)
        area_h = max(64, view.viewport().height() - DOCS_VIEW_PADDING)
        if mode == DOCS_FIT_PAGE:
            return fit_page_scale(pixmap.width(), pixmap.height(), area_w, area_h)
        return fit_width_scale(pixmap.width(), area_w)

    def _docs_refit_on_resize(self) -> None:
        """Заказывает пересчёт автомасштаба после изменения размера окна (v70).

        Ручной масштаб («−», «+», колесо) не сбрасывается: пересчёт нужен
        только пока масштаб автоматический (`_docs_zoom == 0`). Пересчёт
        откладывается на следующий оборот цикла событий — во время `Resize`
        область просмотра ещё не получила новый размер.
        """
        if float(getattr(self, "_docs_zoom", 0.0) or 0.0) > 0:
            return
        if getattr(self, "_docs_refit_pending", False):
            return
        self._docs_refit_pending = True
        QTimer.singleShot(0, self._docs_refit_now)

    def _docs_refit_now(self) -> None:
        """Пересчитать страницу по новой ширине области просмотра (v70)."""
        self._docs_refit_pending = False
        window = getattr(self, "docs_window", None)
        if window is None or not window.isVisible():
            return
        try:
            self._show_doc_page()
        except Exception:
            diag.exception("ui.gov.docs_refit")

    def _docs_step_page(self, delta: int) -> None:
        """«‹ страница» / «страница ›» — листать страницы постановления."""
        item = self._current_doc()
        pages = list((item or {}).get("pages") or [])
        if not pages:
            return
        index = int(getattr(self, "_docs_page_index", 0) or 0) + int(delta or 0)
        self._docs_page_index = max(0, min(index, len(pages) - 1))
        self._show_doc_page()

    def _docs_zoom_by(self, delta_y: int) -> None:
        """Колесо мыши над страницей меняет масштаб (v67, п.4)."""
        delta = int(delta_y or 0)
        if not delta:
            return
        steps = delta // 120 or (1 if delta > 0 else -1)
        self._docs_zoom_step(DOCS_ZOOM_STEP ** steps)

    def _docs_zoom_step(self, factor: float) -> None:
        """Шаг масштаба: от «страница целиком», если ручной ещё не задан."""
        if not self._current_doc():
            return
        manual = float(getattr(self, "_docs_zoom", 0.0) or 0.0)
        current = manual if manual > 0 else self._docs_fit_zoom()
        zoom = max(DOCS_MIN_ZOOM, min(DOCS_MAX_ZOOM, current * float(factor)))
        if abs(zoom - current) < 1e-6:
            return
        self._docs_zoom = zoom
        diag.event("ui.gov.docs_zoom", percent=int(round(zoom * 100)))
        self._show_doc_page()

    def _docs_zoom_reset(self) -> None:
        """«По размеру»: страница целиком, не крупнее 100 % (режим v67)."""
        self._docs_zoom = 0.0
        self._docs_fit_mode = DOCS_FIT_PAGE
        diag.event("ui.gov.docs_fit_mode", mode=DOCS_FIT_PAGE)
        self._show_doc_page()

    def _docs_zoom_fit_width(self) -> None:
        """«По ширине»: страница во всю ширину окна (режим по умолчанию, v69)."""
        self._docs_zoom = 0.0
        self._docs_fit_mode = DOCS_FIT_WIDTH
        diag.event("ui.gov.docs_fit_mode", mode=DOCS_FIT_WIDTH)
        self._show_doc_page()

    def _current_doc_page(self) -> Path | None:
        item = self._current_doc()
        pages = [Path(str(page)) for page in ((item or {}).get("pages") or [])]
        if not pages:
            return None
        index = max(0, min(int(getattr(self, "_docs_page_index", 0) or 0),
                           len(pages) - 1))
        return pages[index]

    def _open_doc_folder(self) -> None:
        """«Открыть папку» — папка того постановления, что сейчас показано."""
        item = self._current_doc()
        folder = (item or {}).get("folder")
        if not folder:
            QMessageBox.information(
                self, "Постановления",
                "Сначала выберите постановление в списке слева.")
            return
        self._reveal_path(Path(str(folder)), "ui.gov.docs_open_folder")

    def _open_doc_file(self) -> None:
        """«Открыть файл» — текущая страница .png в просмотре изображений."""
        page = self._current_doc_page()
        if page is None:
            QMessageBox.information(
                self, "Постановления",
                "Сначала выберите постановление в списке слева.")
            return
        self._reveal_path(page, "ui.gov.docs_open_file")

    def _open_dossier_page(self) -> None:
        """Страница итогового дела в системном браузере (v72, `system_browser`)."""
        html = str((getattr(self.case, "dossier", None) or {}).get("html") or "")
        if not html:
            QMessageBox.information(
                self, "Дело",
                "Итоговое дело ещё не собрано: страница появится после "
                "итогового постановления этапа 3 (кнопка «Собрать дело»).")
            return
        self._reveal_path(Path(html), "ui.gov.dossier_open")

    def _dossier_build_requested(self) -> None:
        """Кнопка «Собрать дело»: заявка итогового дела через main (v72)."""
        if self.case is None or not getattr(self.case, "dossier_due", None):
            return
        if not self.case.dossier_due():
            QMessageBox.information(
                self, "Дело",
                "Дело собирается после итогового постановления этапа 3: узел "
                "«3» ещё не пройден или ввод изменён после ответа ИИ.")
            return
        self.dossier_requested.emit(self.case)
        self._mark_request_sent("Итоговое дело")

    def _reveal_path(self, path: Path, event: str) -> None:
        """Открыть папку или файл средствами системы (v67, п.4)."""
        try:
            target = Path(str(path))
            if not target.exists():
                diag.event("ui.gov.docs_missing", path=str(target), event=event)
                QMessageBox.information(
                    self, "Постановления", f"Не найдено на диске:\n{target}")
                return
            import os
            import subprocess
            if os.name == "nt":
                os.startfile(str(target))            # noqa: S606
            elif sys_platform_is_mac():
                subprocess.Popen(["open", str(target)])
            else:
                subprocess.Popen(["xdg-open", str(target)])
            diag.event(event, path=str(target))
        except Exception:
            diag.exception(event)
            QMessageBox.warning(self, "Постановления",
                                f"Не удалось открыть:\n{path}")

    # ---------------------------------------------------------------- сборка

    def _collect(self, kind: str = "") -> gdata.PostanovlenieProkurora:
        """Документ этапа. Обстоятельства — из четырёх частей дела.

        v64: `kind` — узел, для которого собирается документ («1», «2.1», «3»).
        Без него этап берётся из АКТИВНОГО узла, и в выгрузке
        `этап-1 — принятие.7z` документ этапа 1 получил `case_stage_kind:
        measure` и `doc_stage: final`: после автоперехода активным был уже
        подэтап 2.1, а печатали этап 1.
        """
        self._collect_case()
        stage_kind = cases.stage_kind_for_node(kind) if str(kind or "").strip() \
            else self._stage_kind()
        doc = gdata.PostanovlenieProkurora.from_dict(self.document.to_dict())
        for key, widget in self.fields.items():
            if key in ("case_number", "appeal_number"):
                continue
            if widget is not None and hasattr(widget, "text"):
                doc.set(key, widget.text().strip())
        # v62.3: комбобоксов этапа и вида решения в форме нет — этап берётся
        # из активного узла цепочки, вид решения — из ответа ИИ (документа).
        doc.doc_stage = cases.gov_stage_for_kind(stage_kind)
        doc.doc_type = (str(doc.get("doc_type") or "").strip()
                        or gdata.auto_type_for(doc.doc_stage))
        # v91 (выгрузка «Постановление_91.7z»): документ формы знает режим
        # окна — без него разбор ответа и вводная часть возвращались к языку
        # рассмотрения обращения (`gov_mode: ""` в «Заявка-поля.json»).
        doc.gov_mode = modes.normalize(self.mode)
        if modes.is_ib(self.mode):
            doc.vedomstvo = "FEDERAL BUREAU OF INVESTIGATION"
            doc.podrazdelenie = "INTELLIGENCE BRANCH"
            doc.doc_type = ("Постановление по обращению" if modes.is_ib_appeal(self.mode)
                            else "Постановление по ситуации") if not doc.get("doc_type") else doc.get("doc_type")
        if modes.is_decree(self.mode) and stage_kind == cases.STAGE_CLOSE:
            # v91: вид решения итогового шага надзорного режима выбирает ИИ,
            # название предыдущего шага в поля не наследуется (замечание «в
            # шаге 3 вместо завершения продолжает писать о возбуждении»).
            doc.doc_type = gdata.auto_type_for(gdata.GOV_STAGE_FINAL)
        if str(kind or "").startswith("2."):
            step_no = int(str(kind).split(".", 1)[1] or 0)
            plan_step = next((step for step in self.case.current_plan()
                              if int(step.get("n") or 0) == step_no), {})
            if plan_step:
                # The rendered document heading follows the AI-named chain step.
                doc.doc_type = str(plan_step.get("title") or doc.doc_type or "").strip()
                if str(plan_step.get("kind") or "") == "as":
                    authority = self.case.as_authority_preflight()
                    if authority:
                        doc.doc_type = (
                            "Авторизация ордера Arrest and Search (AS)"
                            if authority["authorized"] else
                            "Запрос об авторизации ордера Arrest and Search (AS)")
        doc.city = doc.city or gdata.GOV_CITY or "г. Лос-Сантос"
        for key, widget in self.texts.items():
            if key == "appeal_raw" or key in (
                    "facts_video", "facts_for", "facts_against", "proposal",
                    "own_decision"):
                continue
            doc.set(key, widget.toPlainText().strip())
        # «Обстоятельства» прокурора (v56). Замечание пользователя: «это то,
        # что даётся ИИ для анализа, а уже ИИ, получая „Обстоятельства“,
        # анализирует и даёт информацию по Постановлению… все что я пишу в
        # Обстоятельства сам и исправляю, попасть не должно».
        #
        # Поэтому блоки формы в документ НЕ копируются: они уходят только в
        # заявку (`cases.stage_request` → `own_facts_text`) и служат входом для
        # ИИ. В «УСТАНОВИЛ» печатается исключительно ответ ИИ (`established`);
        # `situation`/`prosecutor_facts` заполняются из ответа ИИ уже после его
        # получения (см. `apply_answer_texts`), а не из блоков формы.
        if not cases.stage_meta(stage_kind)["needs_facts"]:
            doc.prosecutor_facts = ""
        doc.set("situation", "")
        # Дело: прокурор видит, к какому обращению относится документ, а имя
        # файла получает этап — PNG прошлых этапов не заменяются (v42).
        doc.appeal_raw = self.case.appeal_raw
        doc.case_number = str(self.case.number or "")
        doc.case_stage_kind = stage_kind
        if self.case.intake_basis:
            doc.preamble_basis = doc.get("preamble_basis")
        # v49: реквизиты постановления — из ключевых слов ответа ИИ, а не из
        # локального разбора текста обращения (заявитель, нарушитель, дата
        # события, предмет, нормы). Пользователь может переставить реквизиты
        # местами — это больше не ломает фильтры.
        doc.apply_keywords(self.case.intake_fields)
        if not doc.doc_date:
            doc.doc_date = pdata.today_ru()
        # v66: номер постановления этапа фиксирует клиент — «0001-2». Один и
        # тот же номер в форме, заявке, PNG, данных дела и именах файлов и
        # папок; ИИ его не подменяет (вид «AG-1» для новых дел отвергнут).
        number = self._node_number(kind)
        if number:
            doc.doc_number = number
        return doc

    # ------------------------------------------------------- v66: номера дел

    def _new_blank_case(self) -> cases.GovCase:
        """Чистое дело v66: сразу с общим номером постановлений.

        Общий номер («0001», «0002», …) предлагается автоматически по
        обращениям и правится вручную; совпадающие номера допустимы.
        """
        case = cases.GovCase(number=self.cases.next_number())
        case.numbering = dl.NEW_NUMBERING
        # v82 (решение `case_mode_pinned`): режим ставится сразу. Дело
        # постановления прокурора не должно сохраняться как обращение:
        # раньше режим ставился только в `__init__` формы, а чистое дело
        # заводилось без него, и `cases_decree/1/case.json` получал
        # `mode="review"` — подписи и нумерация этапов возвращались к
        # обращению («Обращение №1» вместо «Постановление №1»).
        case.mode = self.mode
        # v68: дело, созданное в этой версии, — адаптивное: у него будет
        # основная цепочка «Адаптивный вариант» и раунды уточнения между
        # подэтапами. Решение пользователя `new_only`: дела из прежних
        # `case.json` признака не имеют и работают точно как в v67.
        case.adaptive = True
        try:
            case.ensure_doc_base(self.cases.used_doc_bases(exclude=case.number))
        except Exception:
            diag.exception("ui.gov.new_case_base")
        return case

    def set_document(self, doc: gdata.PostanovlenieProkurora) -> None:
        self.document = gdata.PostanovlenieProkurora.from_dict(doc.to_dict())
        for key, widget in self.fields.items():
            if widget is not None and hasattr(widget, "setText"):
                if key == "doc_number":
                    widget.blockSignals(True)
                    widget.setText(doc.get(key))
                    widget.blockSignals(False)
                else:
                    widget.setText(doc.get(key))
        # v62.3: этап и вид решения больше не выставляются в комбобоксах —
        # их нет в форме. Вид решения из загруженного документа сохраняем в
        # самом документе, а этап определяет узел цепочки.
        stage = doc.stage() if hasattr(doc, "stage") else gdata.GOV_STAGE_PRIMARY
        self._on_type_changed(doc.get("doc_type") or gdata.auto_type_for(stage))
        for key, widget in self.texts.items():
            if key in ("appeal_raw", "facts_video", "facts_for", "facts_against",
                       "proposal", "own_decision"):
                continue
            widget.setPlainText(doc.get(key))
        if "appeal_raw" in self.texts:
            self.texts["appeal_raw"].blockSignals(True)
            self.texts["appeal_raw"].setPlainText(doc.appeal_raw_text())
            self.texts["appeal_raw"].blockSignals(False)
            self._on_appeal_changed()
        self.signature_hint.setText(
            f"Подпись в документе: {pdata.initials_signature(doc.author_name) or '—'}")
        self._refresh_ooc_hint()
        self.status.setText("Данные загружены — проверьте и нажмите «Сформировать»")

    # ----------------------------------------------------------------- история

    def _refresh_history(self) -> None:
        self.history_list.clear()
        for label in self.history.labels():
            self.history_list.addItem(label)
        empty = not self.history.items()
        if empty:
            self.history_list.addItem(
                "История пуста — сформированных постановлений ещё нет")
        self.history_list.setEnabled(not empty)
        for name in ("history_delete_btn", "history_clear_btn"):
            button = getattr(self, name, None)
            if button is not None:
                button.setEnabled(not empty)

    def _history_index(self) -> int:
        if not hasattr(self, "history_list"):
            return -1
        return self.history_list.currentRow()

    def _delete_history(self) -> None:
        index = self._history_index()
        if index < 0:
            QMessageBox.information(self, "Удаление",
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

    def _load_history(self) -> None:
        """Открывает запись истории в форме (v38, v41)."""
        index = self._history_index()
        doc = None
        if index >= 0:
            try:
                doc = self.history.load_index(index)
            except Exception:
                diag.exception("ui.gov.history_load")
                doc = None
        if doc is None:
            if index >= 0:
                QMessageBox.warning(
                    self, "Запись не открывается",
                    "Не удалось прочитать выбранное постановление из истории. "
                    "Выберите другую запись или сформируйте документ заново.")
            return
        try:
            self.set_document(doc)
        except Exception:
            diag.exception("ui.gov.history_set_document")
            QMessageBox.warning(
                self, "Запись не открывается",
                "Запись повреждена или сохранена другой версией программы.")
            return
        self.tabs.setCurrentIndex(2)

    # -------------------------------------------------------------- действия

    def _form(self):
        """Совместимость: главная кнопка теперь отправляет узел цепочки (v62).

        Метод оставлен, потому что его имя встречается в старых тестах и в
        истории: он просто делегирует активный узел в `_run_main_action`.
        """
        self._run_main_action()

    # --------------------------------------------------------- перетаскивание

    def showEvent(self, event):
        """Окно не должно открываться за краем экрана (v39.1).

        v43: если форма открыта без конкретного дела, первым делом показываем
        список обращений и их состояний — работа всегда начинается с выбора
        обращения или создания нового.
        """
        super().showEvent(event)
        if getattr(self, "ask_case_on_show", False):
            self.ask_case_on_show = False
            try:
                self._open_case_dialog()
            except Exception:
                diag.exception("ui.gov.start_cases")
        try:
            screen = self.screen() or QApplication.primaryScreen()
            if screen is None:
                return
            area = screen.availableGeometry()
            width = min(self.width(), max(area.width() - 40, 900))
            height = min(self.height(), max(area.height() - 40, 640))
            if (width, height) != (self.width(), self.height()):
                self.resize(width, height)
            x = area.x() + max(0, (area.width() - width) // 2)
            y = area.y() + max(0, (area.height() - height) // 2)
            self.move(x, y)
        except Exception:
            diag.exception("ui.postanovlenie.fit_screen")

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
