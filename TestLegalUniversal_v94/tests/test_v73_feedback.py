"""tests/test_v73_feedback.py — выпуск 2.29.0 (`universal-embedded-v73`).

Обратная связь пользователя по выгрузке **`Постановление_73.7z`** (реальный
прогон v72: дело №1, сеанс `20261202-005644-1420-00e842`, шаг
«Уточнение 2.1-2»). Пользователь: «программа в целом работает отлично,
недоработки только в блоке „Постановление Прокурора“».

ГЛАВНЫЙ ДЕФЕКТ выгрузки 73 — окно «Уточнение» падало с AttributeError:

    File "postanovlenie_prokuror_ui.py", line 2539, in _build_question_rows
        widget.setWordWrap(True)      # v72: перенос вариантов
    AttributeError: 'QRadioButton' object has no attribute 'setWordWrap'

В v72 ради переноса длинных вариантов по ширине окна `setWordWrap(True)`
вызывался и у галочек, и у радиокнопок, но такой метод есть только у
`QCheckBox` (и `QLabel`). Падали оба пути, оба видны в `diagnostic.jsonl`:

* `gov.clarify.refresh` — `main._apply_gov_clarify` → `refresh_case` →
  `_refresh_case_view` → `_refresh_chain_view` → `_refresh_clarify_window` →
  `_build_question_rows` (применение раунда 2.1-2 в 22:04:30);
* `sys.excepthook` — `_toggle_clarify_window` → `show_clarify` →
  `_refresh_clarify_window` → `_build_question_rows` (открытие окна кнопкой).

Итог для прокурора: слой 1 не строился, ответы на вопросы раунда 2.1-2
собрать и отправить было нельзя. Раунд при этом разбирался правильно
(`gov.clarify.applied questions=3 chars=3191`), все три вопроса ИИ напечатал
с меткой «[тип: один вариант]» — то есть ровно той веткой, которая падала.

РЕШЕНИЕ v73: «один вариант» строится эксклюзивной `QButtonGroup` из галочек
(они переносят текст по ширине), индикатор рисуется круглым стилем
`CLARIFY_SINGLE_CHOICE_STYLE`, плюс подпись «Один вариант — отметьте
единственный пункт». Сбор ответов не менялся: `_collect_clarify_answers`
читает `isChecked()`/`text()` и класс виджета ему не важен.

PyQt6 в окружении нет, поэтому правки окна проверены по исходнику
(`ast.get_source_segment`), а от повторения дефекта страхует сквозная
AST-проверка всех модулей клиента: ни один виджет, у которого нет
`setWordWrap`, не должен его вызывать.
"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path

import ogp_chain
from test_v68_adaptive import _method, _src

ROOT = Path(__file__).resolve().parent.parent

UI = "postanovlenie_prokuror_ui.py"
MAIN = "main.py"
CHAIN = "ogp_chain.py"

#: Модули клиента, в которых строятся окна (проверяются нацело).
UI_MODULES = (UI, "ogp_appeal_ui.py", "postanovlenie_ui.py", MAIN)

#: Раунд «Уточнение 2.1-2» из выгрузки «Постановление_73.7z» дословно
#: («…/Цепочка Z/Этап 2.1 — истребование/Уточнение 2.1-2 (ИИ-ответ).txt»):
#: три вопроса, у всех тип «один вариант», варианты до 139 знаков — именно
#: этот блок ронял окно v72.
CLARIFY_21_2 = """===УТОЧНЕНИЕ ЭТАПА===
Поступили ли от руководства FIB или сотрудника Alister Suspect истребованные постановлением № 0001-2 материалы (решение о внесении в чёрный список, материалы внутренней проверки, выписка из кадрового аудита об увольнении 23.11.2026)? [тип: один вариант]
Да, документы и пояснения представлены в установленный 24-часовой срок
Нет, срок исполнения истёк, истребованные материалы не представлены
Срок исполнения постановления № 0001-2 ещё не истёк, ответ ожидается
Какой вывод следует из полученных материалов или проверки кадрового аудита об основаниях внесения Yang Lee в чёрный список FIB? [тип: один вариант]
Внесение в чёрный список подтверждено законными основаниями (материалами служебной проверки, вступившим в силу решением суда или актом ОГП)
Доказательства нарушений и материалы служебной проверки отсутствуют, внесение в чёрный список произведено произвольно
Увольнение 23.11.2026 оформлено по собственному желанию без взысканий, а запись в чёрный список внесена позднее или без оснований
Материалы по существу ещё не получены, требуется проведение последующих шагов плана (запрос личного дела и допрос)
Какую должность и порядковый ранг занимал Alister Suspect на момент внесения записи в чёрный список FIB (обладал ли он полномочиями работодателя согласно Уставу FIB)? [тип: один вариант]
Являлся Директором или Заместителем Директора FIB (имел полномочия работодателя и кадрового руководства)
Не входил в Директориат FIB и не обладал полномочиями на внесение лиц в чёрный список организации
Должность и полномочия сотрудника ещё не установлены (требуется запрос личного дела по подэтапу 2.2)
===КОНЕЦ УТОЧНЕНИЯ==="""

#: Виджеты Qt, у которых есть `setWordWrap` (перенос текста по ширине).
#: v75: перенос делает ТОЛЬКО QLabel. `QCheckBox` и `QRadioButton` —
#: наследники `QAbstractButton`, у них ни `setWordWrap`, ни `wordWrap` нет
#: (сверка по `PyQt6/QtWidgets.pyi`: QLabel 5070–5071, QCheckBox 1319,
#: QRadioButton 6222). Белый список v73 «QLabel + QCheckBox» закрепил
#: несуществующий API, поэтому 1786 зелёных тестов соседствовали с падающим
#: окном «Уточнение»: `widget.setWordWrap(True)` давал AttributeError.
#: v80 (пункт 5 обратной связи): строки списка подэтапов цепочки длинные
#: («2.1 Об истребовании информации · PNG сформирован · уточнение: 1 раунд»),
#: поэтому список переносит их по ширине окна — `QListWidget.setWordWrap`.
#: Метод существует: он объявлен у `QListView` (сверка по
#: `PyQt6/QtWidgets.pyi` 6.12.1: QLabel — 5020, QListView — 5290,
#: QTableView — 7766, QTreeView — 8449), а `QListWidget` наследует
#: `QListView`. Кнопки и галочки в списке по-прежнему запрещены:
#: `QCheckBox`/`QRadioButton` наследуют `QAbstractButton`, у них ни
#: `setWordWrap`, ни `wordWrap` нет (дефект v72–v74).
WORD_WRAP_CLASSES = frozenset({"QLabel", "QListWidget"})

#: Наши помощники, возвращающие QLabel: `_label`/`_field_label` из окон.
WORD_WRAP_HELPERS = frozenset({"_label", "_field_label"})

#: `setWordWrapMode` — это про QPlainTextEdit/QTextEdit, не про кнопки.
WORD_WRAP_MODE_CLASSES = frozenset({"QPlainTextEdit", "QTextEdit"})


def _function(source: str, name: str):
    """Узел FunctionDef по имени (None, если такого нет)."""
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                and node.name == name:
            return node
    return None


def _constructs(node) -> dict:
    """Карта «переменная → класс конструктора» для простых присваиваний.

    Учитываются и локальные имена, и `self.attr` (окна создают подписи в
    `_build_*`, а `setWordWrap` зовут из других методов того же класса).
    Классом считается только конструктор Qt (`Q…`) или наш помощник подписей:
    прочее (`hint = row.get("hint")`, `area = screen.availableGeometry()`) —
    не виджет, и приёмник остаётся «неизвестным».
    """
    table = {}
    for sub in ast.walk(node):
        if not isinstance(sub, ast.Assign) or not isinstance(sub.value, ast.Call):
            continue
        func = sub.value.func
        name = func.id if isinstance(func, ast.Name) else (
            func.attr if isinstance(func, ast.Attribute) else "")
        if not (name.startswith("Q") and name[1:2].isupper()) \
                and name not in WORD_WRAP_HELPERS:
            continue
        for target in sub.targets:
            if isinstance(target, ast.Name):
                table[target.id] = name
            elif isinstance(target, ast.Attribute) \
                    and isinstance(target.value, ast.Name) \
                    and target.value.id == "self":
                table["self." + target.attr] = name
    return table


def _wrap_receivers(path: Path) -> list:
    """Все вызовы `setWordWrap*` модуля: (строка, приёмник, класс, метод)."""
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    table = _constructs(tree)
    rows = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)):
            continue
        method = node.func.attr
        if method not in ("setWordWrap", "setWordWrapMode"):
            continue
        value = node.func.value
        if isinstance(value, ast.Name):
            recv = value.id
        elif isinstance(value, ast.Attribute) and isinstance(value.value, ast.Name) \
                and value.value.id == "self":
            recv = "self." + value.attr
        else:
            recv = ast.unparse(value)[:48]
        rows.append((node.lineno, recv, table.get(recv, ""), method))
    return rows


# --------------------------------------------------------------------------- #
#  1. Раунд «Уточнение 2.1-2»: что именно роняло окно v72
# --------------------------------------------------------------------------- #

class CrashingRoundTests(unittest.TestCase):
    """Вход дефекта: три вопроса «один вариант» с длинными вариантами."""

    def setUp(self):
        self.questions = ogp_chain.parse_questions(CLARIFY_21_2)

    def test_round_parses_into_three_single_choice_questions(self):
        self.assertEqual([q["n"] for q in self.questions], [1, 2, 3])
        for question in self.questions:
            self.assertEqual(question["type"], ogp_chain.QUESTION_SINGLE,
                             question["text"][:60])
            self.assertTrue(question["options"])
        self.assertEqual([len(q["options"]) for q in self.questions], [3, 4, 3])

    def test_options_are_long_enough_to_need_wrapping(self):
        """Перенос по ширине окна (v72) нужен: варианты длиннее 90 знаков."""
        longest = max(len(option)
                      for question in self.questions
                      for option in question["options"])
        self.assertGreater(longest, 90)
        self.assertLessEqual(longest, 139)

    def test_single_choice_is_not_multi(self):
        for question in self.questions:
            self.assertNotEqual(question["type"], ogp_chain.QUESTION_MULTI)

    def test_chain_docs_no_longer_promise_radio_buttons(self):
        """`QUESTION_SINGLE` — единственный выбор, а не «радиокнопки»."""
        source = _src(CHAIN)
        line = next(item for item in source.splitlines()
                    if item.startswith("QUESTION_SINGLE"))
        self.assertNotIn("радиокнопк", line)
        doc = _function(source, "question_type")
        self.assertNotIn("радиокнопк",
                         ast.get_docstring(doc) or "")


# --------------------------------------------------------------------------- #
#  2. Исправление окна: одиночный выбор без QRadioButton
# --------------------------------------------------------------------------- #

class QuestionRowsFixTests(unittest.TestCase):
    """`_build_question_rows` + `_option_box`: перенос есть, краша нет.

    v75: строку варианта строит помощник `_option_box` — пустая галочка
    `QCheckBox("")` как индикатор и подпись `QLabel(option)` с переносом по
    ширине окна, клик по подписи перебрасывается на галочку фильтром
    событий. Значение варианта хранится в `clarify_widgets[...]["values"]`.
    """

    def setUp(self):
        self.source = _src(UI)
        self.rows = _method(self.source, "_build_question_rows")
        self.assertTrue(self.rows)
        self.box = _method(self.source, "_option_box")
        self.assertTrue(self.box)

    def test_no_radio_button_is_constructed(self):
        node = _function(self.source, "_build_question_rows")
        calls = [sub for sub in ast.walk(node)
                 if isinstance(sub, ast.Call)
                 and isinstance(sub.func, ast.Name)
                 and sub.func.id == "QRadioButton"]
        self.assertEqual(calls, [])

    def test_module_does_not_import_radio_button(self):
        node = ast.parse(self.source)
        imported = set()
        for sub in ast.walk(node):
            if isinstance(sub, ast.ImportFrom) and sub.module \
                    and sub.module.startswith("PyQt6"):
                imported.update(alias.name for alias in sub.names)
        self.assertNotIn("QRadioButton", imported)
        self.assertIn("QCheckBox", imported)
        self.assertIn("QButtonGroup", imported)

    def test_both_option_kinds_are_checkboxes(self):
        # v75: индикатор строит помощник, а ветки зовут его — иначе приём
        # разъехался бы по двум местам, как в v72–v74.
        self.assertEqual(self.rows.count("self._option_box("), 2)
        self.assertNotIn("QCheckBox(", self.rows)
        self.assertIn("ogp_chain.QUESTION_MULTI", self.rows)
        self.assertIn("picker.setExclusive(True)", self.rows)
        self.assertIn('QCheckBox("")', self.box)
        self.assertIn("QLabel(option)", self.box)
        self.assertIn("picker.addButton(widget)", self.box)
        # Радиокнопка не конструируется (проверка по AST: докстринг помощника
        # объясняет историю дефекта и кодом не считается).
        node = _function(self.source, "_option_box")
        built = {sub.func.id for sub in ast.walk(node)
                 if isinstance(sub, ast.Call)
                 and isinstance(sub.func, ast.Name)}
        self.assertNotIn("QRadioButton", built)
        self.assertIn("QCheckBox", built)
        self.assertIn("QLabel", built)

    def test_every_option_still_wraps(self):
        """Перенос v72 сохранён, но делает его QLabel подписи (v75)."""
        self.assertEqual(self.box.count("label.setWordWrap(True)"), 1)
        self.assertIn("question_label.setWordWrap(True)", self.rows)
        # В помощнике перенос включён ровно у подписи и ни у чего больше.
        node = _function(self.source, "_option_box")
        wraps = [(sub.func.value.id, sub.func.attr)
                 for sub in ast.walk(node)
                 if isinstance(sub, ast.Call)
                 and isinstance(sub.func, ast.Attribute)
                 and sub.func.attr in ("setWordWrap", "setWordWrapMode")
                 and isinstance(sub.func.value, ast.Name)]
        self.assertEqual(wraps, [("label", "setWordWrap")])
        for line, recv, cls, method in _wrap_receivers(ROOT / UI):
            if method != "setWordWrap":
                continue
            if cls and cls not in WORD_WRAP_CLASSES | WORD_WRAP_HELPERS:
                self.fail(f"{UI}:{line} — setWordWrap у {recv} ({cls})")

    def test_single_choice_looks_single(self):
        """Круглый индикатор и подпись: «один вариант» не путается с галочками."""
        self.assertIn("widget.setStyleSheet(CLARIFY_SINGLE_CHOICE_STYLE)",
                      self.box)
        self.assertIn("Один вариант — отметьте единственный пункт", self.rows)
        style = self.source[
            self.source.index("CLARIFY_SINGLE_CHOICE_STYLE = ")
            :self.source.index('"""\n', self.source.index(
                "CLARIFY_SINGLE_CHOICE_STYLE = ") + 60) + 4]
        self.assertIn("QCheckBox::indicator", style)
        self.assertIn("border-radius: 8px", style)
        self.assertIn("QCheckBox::indicator:checked", style)

    def test_chosen_answer_is_restored_for_single_choice(self):
        # v75: восстановление прежнего ответа переехало в `_option_box`.
        self.assertIn("widget.setChecked(bool(chosen) and option == chosen[0])",
                      self.box)
        self.assertIn("widget.setChecked(option in chosen)", self.box)

    def test_answer_collection_does_not_care_about_the_widget_class(self):
        collect = _method(self.source, "_collect_clarify_answers")
        self.assertTrue(collect)
        self.assertIn("button.isChecked()", collect)
        self.assertIn("button.text()", collect)
        self.assertNotIn("QRadioButton", collect)
        self.assertNotIn("QCheckBox", collect)

    def test_rows_are_registered_for_the_collector(self):
        self.assertIn('"buttons": buttons', self.rows)
        self.assertIn('"own": own', self.rows)
        self.assertIn("self._watch_typing(group)", self.rows)


class WordWrapApiTests(unittest.TestCase):
    """Сквозная страховка: `setWordWrap` только у тех виджетов, что его имеют."""

    def test_no_widget_without_word_wrap_calls_it(self):
        offenders = []
        for name in UI_MODULES:
            path = ROOT / name
            if not path.is_file():
                continue
            for line, recv, cls, method in _wrap_receivers(path):
                allowed = (WORD_WRAP_MODE_CLASSES if method == "setWordWrapMode"
                           else WORD_WRAP_CLASSES | WORD_WRAP_HELPERS)
                if cls and cls not in allowed:
                    offenders.append(f"{name}:{line} {recv} = {cls}(...)")
        self.assertEqual(offenders, [])

    def test_radio_button_is_not_constructed_anywhere_in_the_ui(self):
        found = []
        for name in UI_MODULES:
            path = ROOT / name
            if not path.is_file():
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                        and node.func.id == "QRadioButton":
                    found.append(f"{name}:{node.lineno}")
        self.assertEqual(found, [])


# --------------------------------------------------------------------------- #
#  3. Отметки выпуска в ЭТОЙ папке: 2.35.0 / `universal-embedded-v79`
# --------------------------------------------------------------------------- #

class ReleaseV73Tests(unittest.TestCase):
    """Папка несёт выпуск 2.35.0; прежние выпуски не тронуты."""

    def test_version_is_bumped(self):
        self.assertIn('CURRENT_VERSION = "2.48.0"', _src("config.py"))
        self.assertIn("universal-embedded-v92", _src("diagnostics.py"))
        self.assertIn('release="universal-embedded-v92"',
                      _src("native_browser.py"))
        script = _src("build_nuitka_standalone.ps1")
        self.assertIn('"--file-version=2.48.0.0"', script)
        self.assertIn('"--product-version=2.48.0.0"', script)
        build = _src("СБОРКА_NUITKA.txt")
        self.assertIn("2.48.0.0", build)
        self.assertIn("TestLegalUniversal_v92", build)

    def test_readme_documents_v73_first(self):
        readme = _src("README.md")
        self.assertIn("**v73**", readme)
        self.assertLess(readme.index("**v73**"), readme.index("**v72**"))
        self.assertIn("Постановление_73.7z", readme)
        self.assertIn("Уточнение 2.1-2", readme)
        self.assertIn("TestLegalUniversal_v73_полная_версия.tar.gz", readme)

    def test_changelog_describes_the_defect(self):
        notes = (ROOT / "ИСПРАВЛЕНИЯ_v73.md").read_text(encoding="utf-8")
        for mark in ("Постановление_73.7z", "2.29.0", "Уточнение 2.1-2",
                     "setWordWrap", "QRadioButton", "_build_question_rows",
                     "gov.clarify.refresh", "20261202-005644-1420-00e842",
                     "CLARIFY_SINGLE_CHOICE_STYLE"):
            self.assertIn(mark, notes, mark)

    def test_previous_release_notes_are_untouched(self):
        old = (ROOT / "ИСПРАВЛЕНИЯ_v72.md").read_text(encoding="utf-8")
        self.assertIn("2.28.0", old)
        self.assertIn("TestLegalUniversal_v72/", old)


if __name__ == "__main__":
    unittest.main()
