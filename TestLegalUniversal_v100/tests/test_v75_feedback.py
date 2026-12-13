"""tests/test_v75_feedback.py — выпуск 2.31.0 (`universal-embedded-v75`).

Основание выпуска — выгрузка обратной связи «Постановление_74.7z» (сессия
`20261202-131401-19084-2d7630`, pid 19084, старт 02.12.2026 10:14:01Z) и
прямая речь пользователя: «во-первых, вопросы не появляются, хотя ИИ дал
ответ; во-вторых, краш при нажатии на «Уточнение»».

Что показали логи этой сессии:

* `gov.clarify.applied` в 10:20:02 — ИИ задал ЧЕТЫРЕ вопроса (узел 2.1, раунд
  1, метка 2.1-2, 3785 знаков, `raw_used: false`), то есть ответ получен и
  разобран: парсер чинить не нужно;
* в ту же секунду `AttributeError` в `gov.clarify.refresh`
  (`main.py:8371 _apply_gov_clarify` -> `:3786 refresh_case` ->
  `:3263 _refresh_case_view` -> `:1489 _refresh_chain_view` ->
  `:2394 _refresh_clarify_window` -> `:2575 _build_question_rows`): исключение
  проглотил `try/except` с `diag.exception`, поэтому прокурор увидел ПУСТОЕ
  окно без ошибки;
* в 10:36:25 клик по кнопке «Уточнение» (`:1314 <lambda>` ->
  `:2004 _toggle_clarify_window` -> `:2016 show_clarify` -> `:2394` ->
  `:2575`) дал тот же `AttributeError` уже без перехвата — `sys.excepthook`;
* между этими событиями 16 минут ровных `gui.heartbeat` с `age_seconds`
  0.9–1.9 — GUI не висел, а «Timeout (0:05:00)!» в `stacks.log` оказался
  ложным следом разового таймера faulthandler, который никто не снимал.

Причина краха: `QCheckBox.setWordWrap` НЕ СУЩЕСТВУЕТ. Перенос текста по ширине
в Qt делает только `QLabel` (сверка по `PyQt6/QtWidgets.pyi`: `QLabel`
5070–5071 — `wordWrap`/`setWordWrap` есть; `QCheckBox` 1319 и `QRadioButton`
6222 — нет, оба наследуются от `QAbstractButton`). Вызов переноса у галочки
пришёл из v72, в v73 его закрепили AST-пины с белым списком «QLabel +
QCheckBox», и дефект уехал в v74: 1786 зелёных тестов соседствовали с
нерабочим окном «Уточнение».

Решения пользователя (ответы на вопросы агента):

* `release` — выпуск v75: новая папка `TestLegalUniversal_v75/`, версия
  2.31.0, `universal-embedded-v75`; v74 становится прежним выпуском и больше
  не меняется (вместе с его тестами);
* `wrap` — `label_plus_box`: подпись `QLabel(option)` с переносом и пустая
  галочка-индикатор `QCheckBox("")`, значения вариантов хранятся отдельно от
  `button.text()`;
* `stacks` — `fix_now`: снять разовый fault-таймер в этом же выпуске;
* `audit_file` — `expand`: дополнить аудит разделами по другим областям.

Что проверяем:

1. API Qt: перенос во всём клиенте зовут только у QLabel, белый список v73
   исправлен, а при доступном PyQt6 утверждение сверяется с рантаймом;
2. строка варианта ПОВЕДЕНИЕМ (исполнение метода из исходника без PyQt6,
   приём `test_backend.bind_methods`): подпись переносится, галочка пустая и
   не умеет перенос, клик по подписи отмечает вариант, одиночный выбор
   переключается и не снимается;
3. перестройка окна на РЕАЛЬНЫХ вопросах выгрузки: четыре вопроса, значения
   вариантов в `values`, собранные ответы дословны;
4. разовый fault-таймер снимается после запуска watchdog, а зависания
   по-прежнему ловит `gui.heartbeat`;
5. отметки выпуска, архив, README, changelog и замороженные прежние выпуски;
6. аудит отвергнутых решений ведётся и дополнен по решению `expand`;
7. пины исходника: ветки зовут помощника, сборщик читает значение по индексу.
"""

from __future__ import annotations

import ast
import tarfile
import textwrap
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

import ogp_chain
from test_v68_adaptive import _method, _src
from test_v73_feedback import (UI, UI_MODULES, WORD_WRAP_CLASSES,
                               WORD_WRAP_HELPERS, _function, _wrap_receivers)

ROOT = Path(__file__).resolve().parent.parent
REPO = ROOT.parent

DIAG = "diagnostics.py"
CONFIG = "config.py"
BROWSER = "native_browser.py"
BUILD_PS1 = "build_nuitka_standalone.ps1"
BUILD_NOTE = "СБОРКА_NUITKA.txt"
README = "README.md"
CHANGELOG = "ИСПРАВЛЕНИЯ_v75.md"
ARCHIVE = "TestLegalUniversal_v75_полная_версия.tar.gz"
AUDIT = "АУДИТ_отвергнутые_решения.md"

#: Класс окна «Постановление прокурора» в UI-исходнике.
WINDOW = "PostanovlenieProkuroraDialog"

#: Сколько тестов прогоняется по всей папке выпуска v75. Пинится в
#: Сколько тестов было в выпуске v75. Пинится в замороженном
#: `ИСПРАВЛЕНИЯ_v75.md` строкой «Ran NNNN» — это факт того выпуска, а не
#: счётчик текущей папки (в v76 он свой: `tests/test_v76_feedback.py`).
TOTAL_TESTS = 1837

try:                                    # pragma: no cover — зависит от среды
    from PyQt6.QtWidgets import QCheckBox, QLabel, QRadioButton  # noqa: F401
    HAS_QT = True
except Exception:                       # noqa: BLE001
    HAS_QT = False


#: Вопросы раунда «Уточнение 2.1-2» из выгрузки «Постановление_74.7z»
#: дословно (`Постановление/cases/1/case.json` -> `work_chains[0]` ->
#: `nodes["2.1"]` -> `clarify.rounds[0].questions`). Варианты длинные
#: (113–181 знак), поэтому перенос по ширине окна им действительно нужен.
REAL_QUESTIONS = [
    {"n": 1, "type": ogp_chain.QUESTION_SINGLE,
     "text": "Авторизован ли уполномоченным лицом (Губернатором, "
             "Вице-Губернатором, Генеральным прокурором, его заместителем, "
             "старшим прокурором или судом) ордер Access to Investigation "
             "(AI) в отношении Заместителя Главы Департамента Kimp Killa "
             "(ID 183822)?",
     "options": [
         "Да, ордер AI авторизован — допускается переход к следственным "
         "действиям (истребованию материалов кадрового аудита и вызову на "
         "допрос)",
         "Нет, в авторизации ордера AI отказано — проведение расследования в "
         "отношении неприкосновенного лица невозможно, требуется прекращение "
         "производства или обжалование отказа",
         "Ордер AI ещё не рассмотрен уполномоченным лицом — необходимо "
         "ожидать его авторизации до совершения проверочных и следственных "
         "действий"]},
    {"n": 2, "type": ogp_chain.QUESTION_FREE,
     "text": "Укажите реквизиты (номер и дату) авторизованного ордера Access "
             "to Investigation (AI) и должность лица, которое его "
             "авторизовало, для включения в дальнейшие процессуальные "
             "документы (если ордер ещё не выдан, оставьте поле пустым)",
     "options": []},
    {"n": 3, "type": ogp_chain.QUESTION_SINGLE,
     "text": "Поступали ли от заявителя Bob Pupko (ID 213351) или "
             "руководства Правительства (GOV) дополнительные сведения о том, "
             "в каком именно департаменте Правительства состоял заявитель и "
             "каким департаментом руководил Kimp Killa на момент увольнения "
             "26.11.2026?",
     "options": [
         "Да, сведения о конкретном департаменте получены — они уточняют "
         "подследственность и круг истребуемой кадровой документации",
         "Нет, дополнительных сведений не поступало — запрос кадровой "
         "документации следует адресовать руководству Правительства "
         "(Губернатору / Вице-Губернатору) и непосредственно Kimp Killa"]},
    {"n": 4, "type": ogp_chain.QUESTION_SINGLE,
     "text": "Известно ли, было ли внесение Bob Pupko (Bodyak Pupko, "
             "ID 213351) в чёрный список Правительства согласовано с "
             "Губернатором или Вице-Губернатором в соответствии со статьёй 7 "
             "Устава Правительства штата Сан-Андреас?",
     "options": [
         "Да, согласование с Губернатором или Вице-Губернатором подтверждено "
         "— проверяется законность оснований увольнения и внесения в чёрный "
         "список",
         "Нет, согласование отсутствовало либо решение принято Kimp Killa "
         "единолично — усматривается дополнительное нарушение статьи 7 "
         "Устава Правительства и превышение должностных полномочий",
         "Сведения о наличии согласования отсутствуют — этот факт подлежит "
         "обязательному истребованию на следующем подэтапе"]},
]

#: Сколько вариантов во всех четырёх вопросах (3 + 0 + 2 + 3).
REAL_OPTIONS = 8


# --------------------------------------------------------------------------- #
#  Заглушки Qt: исполняем методы из исходника, не импортируя PyQt6
# --------------------------------------------------------------------------- #

class _Absent:
    """Неизвестный метод виджета — AttributeError, как в настоящем Qt.

    Именно это отличает заглушку от «резинового» `Mock`: если правка вернётся
    к вызову `setWordWrap` у галочки, тест упадёт с той же ошибкой, что и
    клиент в выгрузке «Постановление_74.7z».
    """

    def __getattr__(self, name):
        raise AttributeError(
            f"у {type(self).__name__} нет метода {name!r} (как и в Qt)")


class _FakeButton(_Absent):
    """`QCheckBox`: индикатор варианта. Метода `setWordWrap` у него НЕТ."""

    def __init__(self, text=""):
        self._text = str(text)
        self.checked = False
        self.style = ""
        self.filters = []
        self.group = None
        self.calls = []

    def text(self):
        return self._text

    def setText(self, value):
        self._text = str(value)

    def setChecked(self, value):
        self.calls.append(("setChecked", bool(value)))
        self.checked = bool(value)

    def isChecked(self):
        return self.checked

    def toggle(self):
        self.calls.append(("toggle",))
        self.checked = not self.checked

    def setStyleSheet(self, style):
        self.calls.append(("setStyleSheet", style))
        self.style = style

    def installEventFilter(self, watcher):
        self.filters.append(watcher)


class _FakeLabel(_Absent):
    """`QLabel`: единственный виджет Qt с переносом текста по ширине."""

    def __init__(self, text=""):
        self._text = str(text)
        self.wrap = False
        self.filters = []
        self.calls = []

    def text(self):
        return self._text

    def setWordWrap(self, on):
        self.calls.append(("setWordWrap", bool(on)))
        self.wrap = bool(on)

    def wordWrap(self):
        return self.wrap

    def setTextInteractionFlags(self, flags):
        self.calls.append(("setTextInteractionFlags", flags))

    def setStyleSheet(self, style):
        self.calls.append(("setStyleSheet", style))

    def installEventFilter(self, watcher):
        self.filters.append(watcher)


class _FakeEdit(_Absent):
    """`QLineEdit` свободного ответа."""

    def __init__(self):
        self._text = ""
        self.placeholder = ""
        self.height = 0

    def setText(self, value):
        self._text = str(value)

    def text(self):
        return self._text

    def setPlaceholderText(self, value):
        self.placeholder = str(value)

    def setMinimumHeight(self, value):
        self.height = int(value)


class _FakeGroup(_Absent):
    """`QButtonGroup`: единственность одиночного выбора."""

    def __init__(self, parent=None):
        self.parent = parent
        self.exclusive = None
        self.buttons = []

    def setExclusive(self, value):
        self.exclusive = bool(value)

    def addButton(self, button):
        self.buttons.append(button)
        button.group = self


class _FakeItem:
    def __init__(self, widget, stretch=0):
        self._widget = widget
        self.stretch = stretch

    def widget(self):
        return self._widget


class _FakeWidget(_Absent):
    """`QWidget` строки варианта."""

    def __init__(self, parent=None):
        self.parent = parent
        self.deleted = False
        self.filters = []
        self.layout_ = None

    def deleteLater(self):
        self.deleted = True

    def installEventFilter(self, watcher):
        self.filters.append(watcher)


class _FakeGroupBox(_FakeWidget):
    """`QGroupBox`: заголовок — только номер вопроса (приём v72)."""

    def __init__(self, title=""):
        super().__init__()
        self.title = str(title)


class _FakeLayout(_Absent):
    """Раскладка: `QHBoxLayout`, `QVBoxLayout` и содержимое окна."""

    def __init__(self, parent=None):
        self.parent = parent
        self.items = []
        self.margins = None
        self.spacing = None
        if isinstance(parent, _FakeWidget):
            parent.layout_ = self

    def setContentsMargins(self, *values):
        self.margins = tuple(values)

    def setSpacing(self, value):
        self.spacing = value

    def addWidget(self, widget, stretch=0):
        self.items.append(_FakeItem(widget, stretch))

    def addLayout(self, layout, stretch=0):
        self.items.append(_FakeItem(layout, stretch))

    def insertWidget(self, index, widget):
        self.items.insert(index, _FakeItem(widget))

    def count(self):
        return len(self.items)

    def takeAt(self, index):
        return self.items.pop(index)

    def widgets(self):
        return [item.widget() for item in self.items]


class _FakeEventType:
    KeyPress = "KeyPress"
    MouseButtonPress = "MouseButtonPress"
    Wheel = "Wheel"
    Resize = "Resize"


class _FakeQEvent:
    Type = _FakeEventType


class _FakeEvent:
    def __init__(self, kind):
        self._kind = kind

    def type(self):
        return self._kind


def _const(name: str):
    """Константа верхнего уровня UI-исходника (без импорта PyQt6)."""
    tree = ast.parse(_src(UI))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == name
                for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError(f"в {UI} нет константы {name}")


def _qt_scope() -> dict:
    """Пространство имён для исполнения методов окна без PyQt6."""
    return {
        "QWidget": _FakeWidget,
        "QGroupBox": _FakeGroupBox,
        "QHBoxLayout": _FakeLayout,
        "QVBoxLayout": _FakeLayout,
        "QCheckBox": _FakeButton,
        "QLabel": _FakeLabel,
        "QLineEdit": _FakeEdit,
        "QButtonGroup": _FakeGroup,
        "QEvent": _FakeQEvent,
        "Qt": SimpleNamespace(TextInteractionFlag=SimpleNamespace(
            TextSelectableByMouse="TextSelectableByMouse")),
        "CLARIFY_SINGLE_CHOICE_STYLE": _const("CLARIFY_SINGLE_CHOICE_STYLE"),
        "ogp_chain": ogp_chain,
        "time": time,
        "diag": SimpleNamespace(exception=lambda tag: None,
                                event=lambda *a, **k: None,
                                warn=lambda *a, **k: None),
        # `super()` вне класса недоступен, а ветка «не наш источник» до него
        # доходит — подменяем ответом «событие не обработано».
        "super": lambda *a, **k: SimpleNamespace(
            eventFilter=lambda source, event: False),
    }


def _bind(owner, name: str, scope: dict) -> None:
    """Привязать метод окна к заглушке (приём `test_backend.bind_methods`)."""
    source = _src(UI)
    tree = ast.parse(source)
    window = next(n for n in tree.body if isinstance(n, ast.ClassDef)
                  and n.name == WINDOW)
    node = next(n for n in window.body if isinstance(n, ast.FunctionDef)
                and n.name == name)
    code = textwrap.dedent(ast.get_source_segment(source, node))
    exec(compile(code, f"<{UI}:{name}>", "exec"), scope)      # noqa: S102
    if name not in scope:
        raise AssertionError(f"метод {name} не исполнился")
    setattr(owner, name, scope[name].__get__(owner))


def _window(**attrs):
    """Заглушка окна: атрибуты, нужные методам исправления."""
    owner = SimpleNamespace()
    owner._clarify_label_boxes = {}
    owner.clarify_widgets = []
    owner._last_edit_at = 0.0
    owner.refreshed = 0
    owner.labels = []
    owner.watched = []

    def refresh():
        owner.refreshed += 1

    def label(text, style=""):
        owner.labels.append((text, style))
        return _FakeLabel(text)

    owner._refresh_clarify_send_state = refresh
    owner._label = label
    owner._watch_typing = lambda root=None: owner.watched.append(root)
    owner._clarify_answer_file_note = lambda node: "(ИИ-ответ).txt"
    for name, value in attrs.items():
        setattr(owner, name, value)
    return owner


def _click(owner, label) -> bool:
    """Клик по подписи варианта: тот же путь, что в окне."""
    return owner.eventFilter(label, _FakeEvent("MouseButtonPress"))


# --------------------------------------------------------------------------- #
#  1. API Qt: перенос делает только QLabel
# --------------------------------------------------------------------------- #

class WordWrapApiTests(unittest.TestCase):
    """Белый список v73 был утверждением о несуществующем API — исправлен."""

    def test_white_list_names_only_widgets_that_have_the_api(self):
        # v80: белый список пополнен `QListWidget` — перенос строк списка
        # подэтапов цепочки (пункт 5 обратной связи). Метод у него есть:
        # `setWordWrap` объявлен у `QListView` (`PyQt6/QtWidgets.pyi` 6.12.1,
        # строка 5290), а `QListWidget` — наследник `QListView`. Правило v75
        # сохранено: кнопок и галочек в списке нет — у `QAbstractButton`
        # такого API не существует.
        self.assertEqual(set(WORD_WRAP_CLASSES), {"QLabel", "QListWidget"})
        self.assertNotIn("QCheckBox", WORD_WRAP_CLASSES)
        self.assertNotIn("QRadioButton", WORD_WRAP_CLASSES)
        self.assertNotIn("QPushButton", WORD_WRAP_CLASSES)

    def test_no_word_wrap_on_buttons_in_any_ui_module(self):
        for name in UI_MODULES:
            for line, recv, cls, method in _wrap_receivers(ROOT / name):
                if method != "setWordWrap":
                    continue
                if cls and cls not in WORD_WRAP_CLASSES | WORD_WRAP_HELPERS:
                    self.fail(f"{name}:{line} — setWordWrap у {recv} ({cls})")

    def test_option_helper_wraps_the_label_only(self):
        # По AST: докстринг помощника объясняет историю дефекта и кодом не
        # считается, поэтому текстовый поиск здесь дал бы ложный след.
        node = _function(_src(UI), "_option_box")
        self.assertTrue(node)
        wraps = [(sub.func.value.id, sub.func.attr)
                 for sub in ast.walk(node)
                 if isinstance(sub, ast.Call)
                 and isinstance(sub.func, ast.Attribute)
                 and sub.func.attr in ("setWordWrap", "setWordWrapMode")
                 and isinstance(sub.func.value, ast.Name)]
        self.assertEqual(wraps, [("label", "setWordWrap")])

    @unittest.skipUnless(HAS_QT, "PyQt6 не установлен — API сверен по .pyi")
    def test_runtime_api_agrees_with_the_pin(self):
        # Утверждение «у виджета X есть метод Y» обязано сверяться с рантаймом,
        # а не с памятью автора правки (грабли v73, см. аудит, раздел 1).
        self.assertTrue(hasattr(QLabel, "setWordWrap"))
        self.assertTrue(hasattr(QLabel, "wordWrap"))
        self.assertFalse(hasattr(QCheckBox, "setWordWrap"))
        self.assertFalse(hasattr(QRadioButton, "setWordWrap"))


# --------------------------------------------------------------------------- #
#  2. Строка варианта: поведение без PyQt6
# --------------------------------------------------------------------------- #

class OptionBoxBehaviourTests(unittest.TestCase):
    """`_option_box` исполняется на заглушках Qt и ведёт себя как в окне."""

    OPTION = REAL_QUESTIONS[0]["options"][1]      # 169 знаков — нужен перенос

    def setUp(self):
        self.owner = _window()
        self.scope = _qt_scope()
        _bind(self.owner, "_option_box", self.scope)
        _bind(self.owner, "eventFilter", self.scope)
        self.inner = _FakeLayout()

    def _build(self, option=None, chosen=(), exclusive=False, picker=None):
        text = self.OPTION if option is None else option
        box = self.owner._option_box(text, self.inner, list(chosen),
                                     exclusive, picker)
        label = next(label for label, pair
                     in self.owner._clarify_label_boxes.items()
                     if pair[0] is box)
        return box, label

    def test_row_is_a_wrapping_label_next_to_an_empty_box(self):
        box, label = self._build()
        self.assertIsInstance(label, _FakeLabel)
        self.assertEqual(label.text(), self.OPTION)
        self.assertTrue(label.wrap, "подпись обязана переноситься по ширине")
        self.assertIsInstance(box, _FakeButton)
        self.assertEqual(box.text(), "", "галочка — пустой индикатор")
        self.assertEqual(self.inner.count(), 1)
        row = self.inner.widgets()[0]
        self.assertIsInstance(row, _FakeWidget)
        # Индикатор слева, подпись занимает всё оставшееся место (stretch 1).
        self.assertEqual(row.layout_.margins, (0, 0, 0, 0))
        self.assertEqual(row.layout_.spacing, 6)
        self.assertEqual(row.layout_.widgets(), [box, label])
        self.assertEqual([item.stretch for item in row.layout_.items], [0, 1])

    def test_box_never_gets_word_wrap(self):
        box, _ = self._build()
        with self.assertRaises(AttributeError):
            box.setWordWrap(True)
        self.assertEqual([c for c in box.calls if c[0] == "setWordWrap"], [])

    def test_every_label_is_registered_and_watched(self):
        box, label = self._build()
        self.assertEqual(label.filters, [self.owner])
        self.assertEqual(self.owner._clarify_label_boxes[label], (box, False))
        other_text = REAL_QUESTIONS[2]["options"][0]
        other, other_label = self._build(option=other_text)
        self.assertIsNot(other, box)
        self.assertEqual(other_label.text(), other_text)
        self.assertEqual(self.owner._clarify_label_boxes[other_label],
                         (other, False))
        self.assertEqual(len(self.owner._clarify_label_boxes), 2)

    def test_click_on_the_label_marks_the_option(self):
        box, label = self._build()
        self.assertFalse(box.isChecked())
        self.assertTrue(_click(self.owner, label), "клик по подписи обработан")
        self.assertTrue(box.isChecked())
        self.assertGreater(self.owner._last_edit_at, 0.0)
        self.assertEqual(self.owner.refreshed, 1)
        # Повторный клик снимает отметку: это вопрос «несколько вариантов».
        self.assertTrue(_click(self.owner, label))
        self.assertFalse(box.isChecked())
        self.assertEqual(self.owner.refreshed, 2)

    def test_click_on_the_label_switches_single_choice(self):
        picker = _FakeGroup(None)
        box, label = self._build(exclusive=True, picker=picker)
        self.assertEqual(picker.buttons, [box])
        self.assertIs(box.group, picker)
        self.assertEqual(box.style, _const("CLARIFY_SINGLE_CHOICE_STYLE"))
        self.assertTrue(_click(self.owner, label))
        self.assertTrue(box.isChecked())
        # Одиночный выбор снять нельзя — его переключает другой вариант.
        self.assertTrue(_click(self.owner, label))
        self.assertTrue(box.isChecked(),
                        "эксклюзивная отметка не снимается кликом")
        self.assertEqual([c for c in box.calls if c[0] == "toggle"], [])

    def test_single_choice_restores_the_saved_answer(self):
        box, _ = self._build(chosen=(self.OPTION,), exclusive=True)
        self.assertTrue(box.isChecked())
        self.assertEqual([c for c in box.calls if c[0] == "setChecked"],
                         [("setChecked", True)])
        other, _ = self._build(option=REAL_QUESTIONS[0]["options"][0],
                               chosen=(self.OPTION,), exclusive=True)
        self.assertFalse(other.isChecked(), "чужой вариант не отмечается")

    def test_multi_choice_restores_only_the_chosen_options(self):
        chosen = [REAL_QUESTIONS[0]["options"][0], self.OPTION]
        owner = _window()
        scope = _qt_scope()
        _bind(owner, "_option_box", scope)
        inner = _FakeLayout()
        states = []
        for option in REAL_QUESTIONS[0]["options"]:
            states.append(owner._option_box(option, inner, chosen,
                                            False, None).isChecked())
        self.assertEqual(states, [True, True, False])

    def test_foreign_widgets_are_not_swallowed(self):
        self._build()
        # Нажатие на чужой виджет фильтр не перехватывает.
        self.assertFalse(self.owner.eventFilter(
            _FakeWidget(), _FakeEvent("MouseButtonPress")))
        self.assertEqual(self.owner.refreshed, 0)


# --------------------------------------------------------------------------- #
#  3. Перестройка окна на вопросах выгрузки «Постановление_74.7z»
# --------------------------------------------------------------------------- #

class QuestionRowsBehaviourTests(unittest.TestCase):
    """`_build_question_rows` + сбор ответов: четыре вопроса из дела 1."""

    def setUp(self):
        self.box = _FakeLayout()
        self.box.addWidget(_FakeWidget())        # «хвост» окна под вопросами
        self.owner = _window(clarify_questions_box=self.box)
        self.owner._clarify_kind = lambda: "2.1-2"
        self.owner.clarify_known = SimpleNamespace(toPlainText=lambda: "")
        self.written = []
        self.saved = []
        self.owner.case = SimpleNamespace(set_clarify_answers=self._record)
        self.owner.cases = SimpleNamespace(
            save=lambda case: self.saved.append(case))
        self.scope = _qt_scope()
        _bind(self.owner, "_option_box", self.scope)
        _bind(self.owner, "_build_question_rows", self.scope)
        _bind(self.owner, "_collect_clarify_answers", self.scope)
        _bind(self.owner, "eventFilter", self.scope)

    def _record(self, kind, rows, known):
        self.written.append((kind, rows, known))

    def _build(self, questions=None, answers=()):
        self.owner._build_question_rows(
            REAL_QUESTIONS if questions is None else questions,
            {"answers": list(answers)})
        return self.owner.clarify_widgets

    def test_all_four_questions_are_built(self):
        rows = self._build()
        self.assertEqual(len(rows), 4)
        self.assertEqual([r["n"] for r in rows], [1, 2, 3, 4])
        self.assertEqual([len(r["buttons"]) for r in rows], [3, 0, 2, 3])
        # Группы вопросов вставлены перед «хвостом» окна, заголовок — номер.
        groups = self.box.widgets()[:-1]
        self.assertEqual([g.title for g in groups],
                         ["Вопрос 1", "Вопрос 2", "Вопрос 3", "Вопрос 4"])
        self.assertEqual(self.owner.watched, groups)
        self.assertFalse(self.box.widgets()[-1].deleted)

    def test_question_text_is_a_wrapping_label_of_its_own(self):
        self._build()
        groups = self.box.widgets()[:-1]
        for group, question in zip(groups, REAL_QUESTIONS):
            head = group.layout_.widgets()[0]
            self.assertIsInstance(head, _FakeLabel)
            self.assertEqual(head.text(), question["text"])
            self.assertTrue(head.wrap, "вопрос переносится по ширине окна")

    def test_every_option_text_lives_in_a_wrapping_label(self):
        self._build()
        labels = list(self.owner._clarify_label_boxes)
        self.assertEqual(len(labels), REAL_OPTIONS)
        self.assertTrue(all(label.wrap for label in labels))
        texts = [label.text() for label in labels]
        expected = [option for q in REAL_QUESTIONS for option in q["options"]]
        self.assertEqual(texts, expected)
        self.assertTrue(all(len(text) > 100 for text in texts),
                        "варианты длинные — перенос по ширине нужен")

    def test_boxes_are_empty_indicators_and_values_keep_the_text(self):
        rows = self._build()
        for row, question in zip(rows, REAL_QUESTIONS):
            self.assertEqual(row["values"], question["options"])
            for button in row["buttons"]:
                self.assertIsInstance(button, _FakeButton)
                self.assertEqual(button.text(), "")

    def test_single_choice_is_exclusive_and_styled(self):
        rows = self._build()
        style = _const("CLARIFY_SINGLE_CHOICE_STYLE")
        for row, question in zip(rows, REAL_QUESTIONS):
            if not row["buttons"]:
                continue
            self.assertEqual(question["type"], ogp_chain.QUESTION_SINGLE)
            groups = {id(button.group) for button in row["buttons"]}
            self.assertEqual(len(groups), 1, "одна эксклюзивная группа")
            self.assertTrue(row["buttons"][0].group.exclusive)
            self.assertEqual(len(row["buttons"][0].group.buttons),
                             len(question["options"]))
            for button in row["buttons"]:
                self.assertEqual(button.style, style)
        self.assertIn(("Один вариант — отметьте единственный пункт", "Caption"),
                      self.owner.labels)

    def test_free_question_keeps_the_own_field(self):
        rows = self._build()
        own = rows[1]["own"]
        self.assertIsInstance(own, _FakeEdit)
        self.assertEqual(own.placeholder, "Свободный ответ прокурора")
        self.assertEqual(own.height, 28)
        self.assertEqual(rows[0]["own"].placeholder,
                         "Свой ответ (можно вместе с выбранным вариантом)")

    def test_clicks_are_collected_word_for_word(self):
        # Главный дефект выпуска: окна не было, а ответы не собирались.
        self._build()
        labels = list(self.owner._clarify_label_boxes)
        # Подписи лежат по порядку вариантов: 0–2 — вопрос 1, 3–4 — вопрос 3,
        # 5–7 — вопрос 4 (у свободного вопроса 2 вариантов нет).
        for index in (0, 3, 7):          # первые варианты 1 и 3, последний 4
            self.assertTrue(_click(self.owner, labels[index]))
        own = self.owner.clarify_widgets[1]["own"]
        own.setText("Ордер AI №1234 от 02.12.2026, авторизовал Губернатор")
        self.assertTrue(self.owner._collect_clarify_answers(""))
        kind, rows, _ = self.written[0]
        self.assertEqual(kind, "2.1-2")
        self.assertEqual([r["n"] for r in rows], [1, 2, 3, 4])
        self.assertEqual(rows[0]["chosen"], [REAL_QUESTIONS[0]["options"][0]])
        self.assertEqual(rows[1]["chosen"], [])
        self.assertEqual(rows[1]["own"], own.text())
        self.assertEqual(rows[2]["chosen"], [REAL_QUESTIONS[2]["options"][0]])
        self.assertEqual(rows[3]["chosen"], [REAL_QUESTIONS[3]["options"][2]])
        # Ни один ответ не стал пустой строкой из-за пустой галочки.
        for row in rows:
            for answer in row["chosen"]:
                self.assertTrue(answer.strip())
            self.assertEqual(row["question"],
                             REAL_QUESTIONS[row["n"] - 1]["text"])
        self.assertEqual(self.saved, [self.owner.case])

    def test_two_options_of_one_question_are_collected_together(self):
        self._build()
        labels = list(self.owner._clarify_label_boxes)
        self.assertTrue(_click(self.owner, labels[0]))
        self.assertTrue(_click(self.owner, labels[2]))
        self.assertTrue(self.owner._collect_clarify_answers("2.1-2"))
        rows = self.written[0][1]
        self.assertEqual(rows[0]["chosen"], [REAL_QUESTIONS[0]["options"][0],
                                             REAL_QUESTIONS[0]["options"][2]])

    def test_saved_round_is_restored_on_rebuild(self):
        answers = [{"n": 1, "chosen": [REAL_QUESTIONS[0]["options"][2]],
                    "own": ""},
                   {"n": 4, "chosen": [REAL_QUESTIONS[3]["options"][1]],
                    "own": "проверено по реестру"}]
        rows = self._build(answers=answers)
        self.assertEqual([b.isChecked() for b in rows[0]["buttons"]],
                         [False, False, True])
        self.assertEqual([b.isChecked() for b in rows[3]["buttons"]],
                         [False, True, False])
        self.assertEqual(rows[3]["own"].text(), "проверено по реестру")

    def test_rebuild_resets_the_label_map(self):
        self._build()
        first = set(self.owner._clarify_label_boxes)
        self.assertEqual(len(first), REAL_OPTIONS)
        self._build()
        second = set(self.owner._clarify_label_boxes)
        self.assertEqual(len(second), REAL_OPTIONS)
        self.assertFalse(first & second,
                         "фильтр событий не должен держать удалённые подписи")

    def test_empty_round_shows_the_note(self):
        self._build(questions=[])
        self.assertEqual(self.owner.clarify_widgets, [])
        self.assertEqual(self.owner._clarify_label_boxes, {})
        self.assertTrue(self.owner.labels)
        self.assertIsInstance(self.box.widgets()[0], _FakeLabel)


# --------------------------------------------------------------------------- #
#  4. Разовый fault-таймер больше не пишет «Timeout (0:05:00)!»
# --------------------------------------------------------------------------- #

class FaultTimerTests(unittest.TestCase):
    """`stacks.log` выгрузки 74: ложный след таймера, который не снимали."""

    def setUp(self):
        self.source = _src(DIAG)
        self.install = _method(self.source, "install_qt")
        self.assertTrue(self.install)

    def test_one_shot_timer_is_cancelled_after_the_watchdog(self):
        self.assertIn("faulthandler.cancel_dump_traceback_later()",
                      self.install)
        watchdog = self.install.index("DiagnosticWatchdog")
        cancel = self.install.index("cancel_dump_traceback_later")
        self.assertLess(watchdog, cancel,
                        "таймер снимается после запуска watchdog-потока")

    def test_cancel_is_guarded(self):
        tail = self.install[self.install.index(
            "cancel_dump_traceback_later") - 120:]
        self.assertIn("try:", tail)
        self.assertIn("except Exception:", tail)
        self.assertIn("exception('diagnostics.cancel_fault_timer')", tail)

    def test_the_timer_is_still_armed_at_startup(self):
        setup = _method(self.source, "setup")
        self.assertIn("faulthandler.dump_traceback_later(", setup)
        self.assertIn("repeat=False", setup)
        self.assertIn("FAULT_TIMEOUT", setup)
        self.assertIn("\nFAULT_TIMEOUT = 300\n", self.source)

    def test_heartbeat_still_catches_real_freezes(self):
        self.assertIn("gui.heartbeat", self.install)
        self.assertIn("HEARTBEAT_WARN", self.install)
        self.assertIn("warn('gui_frozen'", self.install)
        self.assertIn("faulthandler.dump_traceback(file=FAULT_FILE",
                      self.install)
        self.assertIn("\nHEARTBEAT_WARN = 15\n", self.source)

    def test_the_false_trail_is_documented_in_code(self):
        self.assertIn("stacks.log", self.install)
        self.assertIn("Timeout (0:05:00)", self.install)
        self.assertIn("20261202-131401-19084-2d7630", self.install)


# --------------------------------------------------------------------------- #
#  5. Отметки выпуска, архив, README, changelog
# --------------------------------------------------------------------------- #

class ReleaseV75Tests(unittest.TestCase):
    """Папка несёт выпуск 2.35.0; прежние выпуски заморожены."""

    def test_version_is_bumped(self):
        self.assertIn('CURRENT_VERSION = "2.48.0"', _src(CONFIG))
        self.assertIn("universal-embedded-v92", _src(DIAG))
        self.assertIn('release="universal-embedded-v92"', _src(BROWSER))
        script = _src(BUILD_PS1)
        self.assertIn('"--file-version=2.48.0.0"', script)
        self.assertIn('"--product-version=2.48.0.0"', script)
        build = _src(BUILD_NOTE)
        self.assertIn("2.48.0.0", build)
        self.assertIn("TestLegalUniversal_v92", build)

    def test_readme_documents_v75_first(self):
        readme = _src(README)
        self.assertIn("**v75**", readme)
        self.assertLess(readme.index("**v75**"), readme.index("**v74**"))
        self.assertIn("2.31.0", readme)
        self.assertIn(ARCHIVE, readme)
        self.assertIn("Постановление_74.7z", readme)
        self.assertIn("test_v75_feedback.py", readme)
        self.assertIn("setWordWrap", readme)
        self.assertIn("_option_box", readme)

    def test_changelog_describes_the_fix(self):
        text = (ROOT / CHANGELOG).read_text(encoding="utf-8")
        for mark in ("Постановление_74.7z", "20261202-131401-19084-2d7630",
                     "2.31.0", "universal-embedded-v75", "_option_box",
                     "QLabel", "setWordWrap", "AttributeError",
                     "gov.clarify.applied", "gov.clarify.refresh",
                     "cancel_dump_traceback_later", "stacks.log",
                     "label_plus_box", "fix_now", "test_v75_feedback.py",
                     f"Ran {TOTAL_TESTS}", ARCHIVE):
            self.assertIn(mark, text, mark)

    def test_archive_is_the_release_folder(self):
        archive = ROOT / ARCHIVE
        if not archive.is_file():
            self.skipTest("архив версии ещё не собран")
        with tarfile.open(archive) as pack:
            names = pack.getnames()
        self.assertTrue(names)
        self.assertTrue(all(name.startswith("TestLegalUniversal_v75")
                            for name in names), names[:3])
        self.assertFalse(any("law_base" in name for name in names))
        self.assertFalse(any(name.endswith(".pyc") or "__pycache__" in name
                             for name in names))
        for tail in ("postanovlenie_prokuror_ui.py", "diagnostics.py",
                     CHANGELOG, "tests/test_v75_feedback.py"):
            self.assertTrue(any(name.endswith(tail) for name in names), tail)

    def test_previous_releases_are_frozen(self):
        v74 = REPO / "TestLegalUniversal_v74"
        v73 = REPO / "TestLegalUniversal_v73"
        if not v74.is_dir() or not v73.is_dir():
            self.skipTest("прежние выпуски не выгружены")
        self.assertIn('CURRENT_VERSION = "2.30.0"',
                      (v74 / CONFIG).read_text(encoding="utf-8"))
        self.assertIn("universal-embedded-v74",
                      (v74 / DIAG).read_text(encoding="utf-8"))
        self.assertIn('CURRENT_VERSION = "2.29.0"',
                      (v73 / CONFIG).read_text(encoding="utf-8"))
        # Правка v75 прежних выпусков не касается: там остался приём v72–v74.
        self.assertIn("widget.setWordWrap(True)",
                      (v74 / UI).read_text(encoding="utf-8"))

    def test_audit_file_is_kept_and_expanded(self):
        audit = REPO / AUDIT
        self.assertTrue(audit.is_file(), "аудит отвергнутых решений ведётся")
        text = audit.read_text(encoding="utf-8")
        for mark in ("setWordWrap", "QLabel", "QAbstractButton",
                     "cancel_dump_traceback_later", "label_plus_box",
                     "Постановление_74.7z", "v75"):
            self.assertIn(mark, text, mark)
        # Решение пользователя `expand`: разделы по другим областям клиента.
        for mark in ("чат", "браузер", "HWID", "лицензи", "PNG", "Экспорт"):
            self.assertIn(mark, text, mark)


# --------------------------------------------------------------------------- #
#  6. Пины исходника: приём закреплён в обоих местах
# --------------------------------------------------------------------------- #

class OptionRowSourceTests(unittest.TestCase):
    """Ветки зовут помощника, значения вариантов хранятся отдельно от текста."""

    def setUp(self):
        self.source = _src(UI)
        self.rows = _method(self.source, "_build_question_rows")
        self.helper = _method(self.source, "_option_box")
        self.collect = _method(self.source, "_collect_clarify_answers")
        self.filter_ = _method(self.source, "eventFilter")
        for body in (self.rows, self.helper, self.collect, self.filter_):
            self.assertTrue(body)

    def test_both_branches_build_rows_through_the_helper(self):
        self.assertEqual(self.rows.count("self._option_box("), 2)
        self.assertNotIn("QCheckBox(", self.rows)
        self.assertNotIn("QRadioButton(", self.helper)
        node = _function(self.source, "_option_box")
        built = {sub.func.id for sub in ast.walk(node)
                 if isinstance(sub, ast.Call)
                 and isinstance(sub.func, ast.Name)}
        self.assertNotIn("QRadioButton", built)
        self.assertIn("QCheckBox", built)
        self.assertIn("QLabel", built)
        self.assertIn("QWidget", built)
        self.assertIn("QHBoxLayout", built)

    def test_helper_returns_the_box_and_keeps_the_pair(self):
        self.assertIn("return widget", self.helper)
        self.assertIn("self._clarify_label_boxes[label] = (widget, "
                      "bool(exclusive))", self.helper)
        self.assertIn("label.installEventFilter(self)", self.helper)
        self.assertIn("lay.addWidget(label, 1)", self.helper)
        self.assertIn("lay.setContentsMargins(0, 0, 0, 0)", self.helper)

    def test_values_are_stored_with_the_widgets(self):
        self.assertIn('"values": values', self.rows)
        self.assertEqual(self.rows.count("values.append(option)"), 2)

    def test_collector_reads_the_value_by_index(self):
        self.assertIn('row.get("values")', self.collect)
        self.assertIn('enumerate(row.get("buttons")', self.collect)
        self.assertIn("chosen.append(values[index])", self.collect)
        self.assertIn('chosen.append(str(button.text()).strip())',
                      self.collect)
        self.assertIn("button.isChecked()", self.collect)
        self.assertNotIn("QRadioButton", self.collect)
        self.assertNotIn("QCheckBox", self.collect)

    def test_event_filter_handles_the_label_click(self):
        self.assertIn("QEvent.Type.MouseButtonPress", self.filter_)
        self.assertIn("_clarify_label_boxes", self.filter_)
        self.assertIn("box.setChecked(True)", self.filter_)
        self.assertIn("box.toggle()", self.filter_)
        self.assertIn("self._last_edit_at = time.time()", self.filter_)
        self.assertIn("self._refresh_clarify_send_state()", self.filter_)
        self.assertIn("return True", self.filter_)

    def test_label_map_is_created_before_the_first_build(self):
        self.assertIn("self._clarify_label_boxes = {}", self.rows)
        init = self.source.index("def __init__")
        first = self.source.index("self._clarify_label_boxes = {}")
        helper = self.source.index("def _option_box")
        self.assertLess(init, first,
                        "карта создаётся в __init__, а не только при сборке")
        self.assertLess(first, helper)

    def test_no_radio_button_is_imported(self):
        head = self.source.split("from PyQt6.QtWidgets import", 1)[1]
        head = head.split("\n\n", 1)[0]
        self.assertNotIn("QRadioButton", head)
        self.assertIn("QCheckBox", head)
        self.assertIn("QLabel", head)
