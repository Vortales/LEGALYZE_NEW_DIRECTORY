"""tests/test_v79_feedback.py — выпуск 2.35.0 (`universal-embedded-v79`).

Обратная связь пользователя по выгрузке «Постановление_79.7z» (сессия
`20261204-120728-12412-2fd1f2`, 04.12.2026, `alive_seconds 428.8`,
`browser.mode=external_chrome`, `warnings: []` — прогон на сборке v78,
`release="universal-embedded-v78"`).

Замечаний три; по каждому принято решение пользователя (раунды вопросов 1 и 2).

**Пункт 1 — папка не того ведомства.** «В Постановление LSCSD №1 создалась
папка LSPD-IAD-1 и почему-то в ней файлы для LSCSD». Журнал:
09:10:42 `formed number="LSPD-IAD-1"` → 09:11:03 `raw_saved …Постановление
LSPD №1\LSPD-IAD-1\ИИ-ответ.txt` — первая заявка отработала штатно; затем
09:13:21 `department_switched LSCSD←LSPD`, 09:13:23 `auto_send.short chars=327`
(заявка ушла в страницу с ПРОШЛЫМ ответом), 09:13:28
`raw_saved …Постановление LSCSD №1\LSCSD-IAD-1\ИИ-ответ.txt chars=5254`
(побайтово равен ответу LSPD), 09:13:30 `rendered number="LSPD-IAD-1"`,
09:13:32 `answer.kept_in_chat`. Цепочка из четырёх дефектов:

* слот `pending_send.json` остался занятым записью LSPD (`state="sent"`) —
  `psend.clear` вызывался только для gov/intake;
* `_on_document_formed` при занятом слоте сбрасывал `_pending_send_record_data`
  и `_pending_send_expected`, после чего срабатывал старый
  `_auto_send_document_request` — отправка в грязную страницу;
* форма делала `enqueue` → `mode="queued"` (09:13:25) → `restart_requested` НЕ
  излучён, чат не обновился, а заявка LSCSD навсегда осталась `waiting` в
  `pending_queue.json`;
* опрос `_apply_iad_answer` подхватил чужой ответ: проверялся только «есть поля
  документа», ни ведомство, ни номер не сверялись.

Решения: `block_and_wait` + `keep_strict` (чужой ответ не сохраняется и не
печатается, статус ожидания, отметка `documents.answer_mismatch`), а по
«Сформировать» браузер обновляется КАК в «Этап X» окна Прокурора
(`same_as_stage`; в Прокуроре ничего не менять), и после готовности PNG —
обновить ещё раз (`as_prosecutor`, `show_dialog`).

**Пункт 2 — печать мала.** «увеличить stamp_lscsd.png/stamp_lspd.png, сдвинуть
капельку вправо и немного вверх, не заезжая на текст». Решение `iad_240`:
240 px (≈30 мм) вместо 165, вправо ~40 px, вверх ~20 px, запрет выше
`_text_bottom + 8` сохранён; только бланки IAD — Прокурор/ОГП (`for_gov`) и
страницы «Дела» не трогать.

**Пункт 3 — должность без склонения.** «Должность: Куратор отдела» попало в
бланк без склонения и без нормы. Решение `on_global`: чекбокс юридической
доводки, значение общее для обоих ведомств, по умолчанию включено,
запоминается в `config.json`. Дословно пользователь: «Все данные без
исключений, без отклонений и только с корректировкой падежа, орфографии,
наименования и тд.»; формулировка в заявке пишется в обоих состояниях
(`both_explicit`).

PyQt6 в окружении нет, поэтому UI-проверки ведутся по исходнику
(`ast.parse` + поиск по тексту), а поведенческие — по чистым функциям
`postanovlenie_data` и `doc_render`.
"""

import ast
import json
import tarfile
import tempfile
import unittest
from pathlib import Path

import config as cfgmod
import doc_render
import postanovlenie_data as pdoc

ROOT = Path(__file__).resolve().parent.parent
REPO = ROOT.parent

MAIN = "main.py"
UI = "postanovlenie_ui.py"
PROKUROR_UI = "postanovlenie_prokuror_ui.py"
#: Профиль «Этап X» окна Прокурора — образец порядка сигналов для формы IAD.
#: Метод `_form` в том же файле — legacy-заглушка («имя встречается в старых
#: тестах»), к профилю отношения не имеет.
PROKUROR_PROFILE = "_send_node_document"
DATA = "postanovlenie_data.py"
RENDER = "doc_render.py"
CONFIG = "config.py"
DIAG = "diagnostics.py"
BROWSER = "native_browser.py"
BUILD_PS1 = "build_nuitka_standalone.ps1"
BUILD_NOTE = "СБОРКА_NUITKA.txt"
README = "README.md"
CHANGELOG = "ИСПРАВЛЕНИЯ_v79.md"
NAVIGATION = "НАВИГАЦИЯ.md"
AUDIT = "АУДИТ_отвергнутые_решения.md"
ARCHIVE = "TestLegalUniversal_v79_полная_версия.tar.gz"
#: Папка предыдущего выпуска — заморожена, её тесты пинят 2.34.0 и архив v78.
PREV_CHANGELOG = "ИСПРАВЛЕНИЯ_v78.md"
PREV_TESTS = "test_v78_feedback.py"

#: Сколько тестов прогоняется по всей папке выпуска v79. В v78 было 2084;
#: пинится в `ИСПРАВЛЕНИЯ_v79.md` и в README строкой «Ran NNNN».
TOTAL_TESTS = 2218


def _src(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def _code(source: str, name: str) -> str:
    """Исполняемый код метода: БЕЗ docstring и БЕЗ отдельных комментариев.

    Грабля v79: отсев по «сырым» строкам оставляет строки ВНУТРИ docstring, и
    пин `assertNotIn` ловит фразу соседнего метода (в `_restart_after_document`
    есть «а не `restart_app()`»). Здесь docstring снимается по дереву, а в текст
    попадают только исходные сегменты операторов.
    """
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                or node.name != name:
            continue
        body = list(node.body)
        first = body[0] if body else None
        if isinstance(first, ast.Expr) \
                and isinstance(getattr(first, "value", None), ast.Constant) \
                and isinstance(first.value.value, str):
            body = body[1:]                 # docstring — не исполняемый код
        return "\n".join(
            ast.get_source_segment(source, item) or "" for item in body)
    return ""


# --------------------------------------------------------------------------- #
#  Заготовки: дословные данные выгрузки «Постановление_79.7z»
# --------------------------------------------------------------------------- #

#: Чужой ответ, который опрос подхватил в окне LSCSD: номер и ведомство LSPD.
#: Заголовок — дословно из
#: `Постановление LSCSD №1/LSPD-IAD-1/ИИ-ответ.txt` (побайтово равен
#: `Постановление LSPD №1/LSPD-IAD-1/ИИ-ответ.txt`).
STALE_ANSWER_HEAD = """ПОСТАНОВЛЕНИЕ
Ведомство: LOS SANTOS POLICE DEPARTMENT
Подразделение: INTERNAL AFFAIRS DIVISION (IAD)
Вид документа: Постановление о выдаче дисциплинарного взыскания
Заголовок: О выдаче дисциплинарного взыскания
Номер: LSPD-IAD-1
Дата: 04.12.2026
Постановление вынес: Marcus Nomad
Должность: Куратор отдела
В отношении: Kyousuke Killa
Удостоверение: 42661
Нарушенный акт: Устав Департамента полиции Лос-Сантос"""

#: Тот же ответ целиком, в оболочке чата — как его видит опрос.
STALE_ANSWER = ("===ОТВЕТ ИИ===\n" + STALE_ANSWER_HEAD
                + "\nПункт: часть 1 статьи 12, 13, 20 Устава Департамента "
                  "полиции Лос-Сантос\nВзыскание: Выговор\n"
                  "КОНЕЦ ПОСТАНОВЛЕНИЯ\n===КОНЕЦ ОТВЕТА===\n")

#: Заявка, которая была сформирована в окне: ведомство и номер LSCSD.
REQUEST_FIELDS = {
    "department": "LSCSD",
    "doc_number": "LSCSD-IAD-1",
    "vedomstvo": "LOS SANTOS COUNTY SHERIFF'S DEPARTMENT",
    "subject_name": "Kyousuke Killa",
    "subject_id": "42661",
}

#: Ответ СВОЕГО ведомства: тот же бланк, но шапка LSCSD.
OWN_ANSWER = STALE_ANSWER.replace(
    "LOS SANTOS POLICE DEPARTMENT",
    "LOS SANTOS COUNTY SHERIFF'S DEPARTMENT").replace(
    "INTERNAL AFFAIRS DIVISION (IAD)", "INTERNAL AFFAIRS DIVISION").replace(
    "Номер: LSPD-IAD-1", "Номер: LSCSD-IAD-1").replace(
    "Устав Департамента полиции Лос-Сантос",
    "Устав Los Santos County Sheriff Department")


def _request(**kw) -> pdoc.Postanovlenie:
    """Заявка окна IAD: ведомство LSCSD, номер LSCSD-IAD-1."""
    fields = dict(REQUEST_FIELDS)
    fields.update(kw)
    doc = pdoc.Postanovlenie()
    doc.department = fields.pop("department")
    for key, value in fields.items():
        doc.set(key, value)
    return doc


# --------------------------------------------------------------------------- #
#  1. Сверка ответа с заявкой: `answer_mismatch` / `normalize_doc_number`
# --------------------------------------------------------------------------- #
class AnswerMismatchTests(unittest.TestCase):
    """Решение `keep_strict`: сверяются И ведомство, И номер."""

    def _mismatch(self, text: str, **kw) -> str:
        request = _request(**kw)
        # Разбор БЕЗ базовой заявки: иначе ведомство и номер достались бы от
        # формы и расхождение стало бы невидно.
        answer = pdoc.parse_ai_answer(text)
        return pdoc.answer_mismatch(answer, request)

    def test_stale_answer_of_the_other_department_is_reported(self):
        why = self._mismatch(STALE_ANSWER)
        self.assertTrue(why)
        self.assertIn("LSPD", why.replace("LOS SANTOS POLICE DEPARTMENT", "LSPD"))

    def test_reason_names_both_departments(self):
        """«ведомство X вместо Y» — прокурор видит, ЧЕЙ ответ подхвачен."""
        why = self._mismatch(STALE_ANSWER)
        self.assertIn("LOS SANTOS POLICE DEPARTMENT", why)
        self.assertIn("LOS SANTOS COUNTY SHERIFF'S DEPARTMENT", why)
        self.assertIn("вместо", why)

    def test_own_answer_is_not_a_mismatch(self):
        self.assertEqual("", self._mismatch(OWN_ANSWER))

    def test_answer_without_block_is_not_a_mismatch(self):
        """Нет полей документа — ждать дальше, а не сообщать о расхождении."""
        self.assertEqual("", self._mismatch("ИИ ещё печатает…"))

    def test_number_is_compared_too(self):
        """Номер чужой при том же ведомстве — тоже расхождение."""
        same_dept_other_number = OWN_ANSWER.replace("Номер: LSCSD-IAD-1",
                                                    "Номер: LSCSD-IAD-7")
        why = self._mismatch(same_dept_other_number)
        self.assertIn("номер", why)
        self.assertIn("LSCSDIAD7", why)
        self.assertIn("LSCSDIAD1", why)

    def test_department_wins_over_number(self):
        """При обоих расхождениях причиной называется ведомство — оно важнее."""
        why = self._mismatch(STALE_ANSWER)
        self.assertIn("ведомство", why)

    def test_missing_department_in_answer_falls_back_to_number(self):
        """Шапки «Ведомство» нет — ведомство определяется по префиксу номера."""
        without_head = STALE_ANSWER.replace(
            "Ведомство: LOS SANTOS POLICE DEPARTMENT\n", "")
        self.assertTrue(self._mismatch(without_head))

    def test_missing_number_falls_back_to_department_head(self):
        """Номера нет — ведомство определяется по шапке «Ведомство»."""
        without_number = STALE_ANSWER.replace("Номер: LSPD-IAD-1\n", "")
        why = self._mismatch(without_number)
        self.assertIn("ведомство", why)

    def test_answer_without_any_mark_is_not_a_mismatch(self):
        """ИИ не назвал ни ведомство, ни номер — не врать про расхождение."""
        bare = ("===ОТВЕТ ИИ===\nПОСТАНОВЛЕНИЕ\nВид документа: Постановление\n"
                "В отношении: Kyousuke Killa\nКОНЕЦ ПОСТАНОВЛЕНИЯ\n"
                "===КОНЕЦ ОТВЕТА===\n")
        self.assertEqual("", self._mismatch(bare))

    def test_request_of_the_other_department_accepts_its_answer(self):
        """Заявка LSPD на ответ LSPD — совпало (страж симметричен)."""
        fields = {"department": "LSPD", "doc_number": "LSPD-IAD-1",
                  "vedomstvo": "LOS SANTOS POLICE DEPARTMENT"}
        doc = pdoc.Postanovlenie()
        doc.department = fields.pop("department")
        for key, value in fields.items():
            doc.set(key, value)
        self.assertEqual("", pdoc.answer_mismatch(pdoc.parse_ai_answer(
            STALE_ANSWER), doc))

    def test_none_arguments_are_safe(self):
        self.assertEqual("", pdoc.answer_mismatch(None, None))
        self.assertEqual("", pdoc.answer_mismatch({}, _request()))
        self.assertEqual("", pdoc.answer_mismatch({"doc_number": "LSPD-IAD-1"},
                                                  None))


class NormalizeDocNumberTests(unittest.TestCase):
    """Оформление номера не должно выглядеть чужим документом."""

    def test_plain_number_is_folded_to_one_form(self):
        """Дефис — не часть номера: он снимается вместе с пробелами."""
        self.assertEqual("LSCSDIAD1", pdoc.normalize_doc_number("LSCSD-IAD-1"))

    def test_sign_and_spaces_are_removed(self):
        for raw in ("№ LSCSD-IAD-1 ", "  №LSCSD-IAD-1",
                    "LSCSD - IAD - 1", "№  LSCSD  IAD  1"):
            self.assertEqual("LSCSDIAD1", pdoc.normalize_doc_number(raw))

    def test_dashes_are_removed(self):
        """Грабля v79: дефис и тире тоже не часть номера."""
        for raw in ("LSCSD—IAD—1", "LSCSD–IAD–1", "lscsd iad 1"):
            self.assertEqual("LSCSDIAD1", pdoc.normalize_doc_number(raw))

    def test_case_is_folded(self):
        self.assertEqual(pdoc.normalize_doc_number("lscsd-iad-1"),
                         pdoc.normalize_doc_number("LSCSD-IAD-1"))

    def test_non_breaking_space_is_removed(self):
        self.assertEqual("LSCSDIAD1",
                         pdoc.normalize_doc_number("LSCSD\u00a0IAD\u00a01"))

    def test_empty_values_are_safe(self):
        for raw in ("", None, "   "):
            self.assertEqual("", pdoc.normalize_doc_number(raw))


class AnswerDepartmentTests(unittest.TestCase):
    """`answer_department`: ведомство ОТВЕТА ИИ, а не заявки."""

    def test_prefix_decides(self):
        self.assertEqual("LSPD", pdoc.answer_department("LSPD-IAD-1"))
        self.assertEqual("LSCSD", pdoc.answer_department("LSCSD-IAD-1"))

    def test_prefix_wins_over_head(self):
        """Префикс номера приоритетнее шапки — именно он попал в PNG."""
        self.assertEqual(
            "LSPD",
            pdoc.answer_department("LSPD-IAD-1",
                                   "LOS SANTOS COUNTY SHERIFF'S DEPARTMENT"))

    def test_head_is_used_without_prefix(self):
        self.assertEqual(
            "LSPD",
            pdoc.answer_department("", "LOS SANTOS POLICE DEPARTMENT"))
        self.assertEqual(
            "LSCSD",
            pdoc.answer_department(None,
                                   "LOS SANTOS COUNTY SHERIFF'S DEPARTMENT"))

    def test_head_is_matched_loosely(self):
        """ИИ мог дописать подразделение — совпадение по вхождению."""
        self.assertEqual(
            "LSPD",
            pdoc.answer_department("", "LOS SANTOS POLICE DEPARTMENT (LSPD)"))

    def test_unknown_marks_give_empty_string(self):
        self.assertEqual("", pdoc.answer_department("", ""))
        self.assertEqual("", pdoc.answer_department("IAD-3", ""))
        self.assertEqual("", pdoc.answer_department("IAD-3", "ФБР"))


class FolderDepartmentTests(unittest.TestCase):
    """Причина «папка LSPD-IAD-1 внутри „Постановление LSCSD №1“»."""

    def test_folder_department_follows_the_number(self):
        self.assertEqual("LSPD", pdoc.folder_department("LSPD-IAD-1", "LSCSD"))
        self.assertEqual("LSCSD", pdoc.folder_department("LSCSD-IAD-1", "LSPD"))

    def test_fallback_is_used_without_prefix(self):
        self.assertEqual("LSCSD", pdoc.folder_department("IAD-1", "LSCSD"))
        self.assertEqual("LSPD", pdoc.folder_department("", "LSPD"))

    def test_unknown_fallback_is_the_default_department(self):
        self.assertEqual(pdoc.DEFAULT_DEPARTMENT,
                         pdoc.folder_department("", ""))

    def test_wrapper_and_inner_folder_agree(self):
        """Обёртка и внутренняя папка — одно ведомство (было два источника)."""
        number = "LSPD-IAD-1"
        key = pdoc.folder_department(number, "LSCSD")
        with tempfile.TemporaryDirectory() as tmp:
            folder = pdoc.doc_folder(Path(tmp), number, department_key=key)
            # v84 (`single_wrapper`): обёртка ведомства одна — без номера.
            self.assertIn("Постановление LSPD", folder.parts)
            self.assertIn("LSPD-IAD-1", folder.parts)
            self.assertNotIn("LSCSD", str(folder))


class SaveAiAnswerFolderTests(unittest.TestCase):
    """`save_ai_answer` кладёт всё в папку ведомства ОТВЕТА."""

    def _save(self, number: str, department: str, text: str = STALE_ANSWER):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        doc = _request(doc_number=number)
        doc.department = department
        # `main.py` перед записью приводит ведомство к ведомству ОТВЕТА.
        doc.department = pdoc.folder_department(doc.get("doc_number"),
                                                doc.department)
        written = pdoc.save_ai_answer(root, doc, text)
        return root, written

    def test_files_land_in_one_folder(self):
        root, written = self._save("LSPD-IAD-1", "LSCSD")
        folders = {path.parent for path in written}
        self.assertEqual(1, len(folders), "все файлы — в одной папке")
        folder = next(iter(folders))
        # v84 (`single_wrapper`): обёртка ведомства одна — без номера.
        self.assertIn("Постановление LSPD", folder.parts)
        self.assertNotIn("LSCSD", str(folder))

    def test_three_files_are_written(self):
        _, written = self._save("LSCSD-IAD-1", "LSCSD", OWN_ANSWER)
        names = sorted(path.name for path in written)
        self.assertEqual(["ИИ-документ.txt", "ИИ-ответ.txt", "ИИ-поля.json"],
                         names)

    def test_raw_answer_is_kept_as_is(self):
        _, written = self._save("LSCSD-IAD-1", "LSCSD", OWN_ANSWER)
        raw = next(path for path in written if path.name == "ИИ-ответ.txt")
        self.assertEqual(OWN_ANSWER.replace("\r\n", "\n"),
                         raw.read_text(encoding="utf-8"))

    def test_fields_json_names_the_department_of_the_answer(self):
        """Грабля выгрузки: `"department":"LSCSD"` при `"doc_number":"LSPD-IAD-1"`."""
        _, written = self._save("LSPD-IAD-1", "LSCSD")
        payload = json.loads(
            next(path for path in written
                 if path.name == "ИИ-поля.json").read_text(encoding="utf-8"))
        self.assertEqual("LSPD-IAD-1", payload["поля"]["doc_number"])
        self.assertEqual("LSPD", payload["поля"]["department"])

    def test_fields_json_keeps_the_request_stamp(self):
        _, written = self._save("LSCSD-IAD-1", "LSCSD", OWN_ANSWER)
        payload = json.loads(
            next(path for path in written
                 if path.name == "ИИ-поля.json").read_text(encoding="utf-8"))
        self.assertEqual(sorted(("когда", "источник", "поля")),
                         sorted(payload))


# --------------------------------------------------------------------------- #
#  2. Страж в опросе: чужой ответ не сохраняется и не печатается
# --------------------------------------------------------------------------- #
class MismatchGuardTests(unittest.TestCase):
    """Порядок блоков `_apply_iad_answer` — решение `block_and_wait`."""

    @classmethod
    def setUpClass(cls):
        cls.source = _src(MAIN)
        cls.block = _code(cls.source, "_apply_iad_answer")
        cls.code = cls.block
        assert cls.block, "метод _apply_iad_answer не найден"

    def test_guard_compares_the_answer_with_the_request(self):
        self.assertIn("pdoc.answer_mismatch(probe, request_doc)", self.code)

    def test_guard_parses_without_the_base_request(self):
        """Разбор БЕЗ `base`: иначе ведомство досталось бы от формы."""
        self.assertIn("probe = pdoc.parse_ai_answer(text)", self.code)
        self.assertNotIn("parse_ai_answer(text, base", self.code)

    def _guard(self) -> str:
        """Только ветка расхождения: от сверки до отметки «уже обработан»."""
        start = self.code.index("why = pdoc.answer_mismatch")
        end = self.code.index(
            'if getattr(self, "_doc_handled_text", None) == text:')
        return self.code[start:end]

    def test_guard_is_a_return_not_a_stop(self):
        """Ожидание своей заявки ПРОДОЛЖАЕТСЯ — таймер не останавливается."""
        guard = self._guard()
        self.assertIn("return", guard)
        self.assertNotIn("stop()", guard)
        self.assertNotIn("write_text", guard)
        self.assertNotIn("render_document", guard)
        self.assertNotIn("save_ai_answer", guard)

    def test_guard_does_not_touch_the_deadlines(self):
        """Решение `keep_as_is`: дедлайны окна ожидания НЕ продлеваются.

        Пользователю предложены были «продлевать при каждом расхождении» и
        «продлевать только мягкий дедлайн»; выбран вариант «оставить как есть»:
        `_doc_watch_hard` (+900 с) — страховка от бесконечного ожидания в чате,
        а при оборванном ожидании прокурор формирует документ заново. Страж
        поэтому ничего не останавливает и не перезаписывает.
        """
        guard = self._guard()
        self.assertNotIn("_doc_watch_deadline", guard)
        self.assertNotIn("_doc_watch_hard", guard)
        self.assertNotIn("time.time()", guard)

    def test_guard_runs_before_the_handled_mark(self):
        """До `_doc_handled_text`: иначе чужой текст считался бы обработанным."""
        self.assertLess(self.code.index("pdoc.answer_mismatch"),
                        self.code.index('self._doc_handled_text = text'))

    def test_guard_runs_before_saving_and_rendering(self):
        for mark in ("pdoc.save_ai_answer", "prender.render_document"):
            self.assertIn(mark, self.code)
            self.assertLess(self.code.index("pdoc.answer_mismatch"),
                            self.code.index(mark))

    def test_event_is_reported(self):
        self.assertIn('diag.event("documents.answer_mismatch"', self.code)

    def test_event_carries_the_reason_and_both_numbers(self):
        index = self.code.index('diag.event("documents.answer_mismatch"')
        event = self.code[index:index + 400]
        for mark in ("reason=why", "found=", "want=", "department="):
            self.assertIn(mark, event)

    def test_status_names_the_stale_document_and_the_wait(self):
        self.assertIn("В чате предыдущее постановление", self.block)
        self.assertIn("ждём ответ на заявку", self.block)

    def test_status_is_written_once_per_text(self):
        """Опрос идёт каждые пару секунд — пишем один раз на этот текст."""
        self.assertIn("_doc_mismatch_text", self.code)
        self.assertIn('if getattr(self, "_doc_mismatch_text", None) != text:',
                      self._guard())

    def test_handled_mark_clears_the_mismatch_memo(self):
        """Свой ответ пришёл — памятка о чужом тексте сбрасывается."""
        index = self.code.index('self._doc_handled_text = text')
        self.assertIn("self._doc_mismatch_text = None",
                      self.code[index:index + 300])

    def test_the_old_answer_kept_in_chat_branch_is_gone(self):
        """v78 принимал чужой ответ «как есть» — этой ветки больше нет."""
        self.assertNotIn("documents.answer.kept_in_chat", self.source)

    def test_document_is_rendered_with_the_department_of_the_answer(self):
        """Единый источник ведомства: и PNG, и папка — по номеру ответа."""
        self.assertIn("answer_department = pdoc.folder_department(", self.code)
        self.assertIn("doc.department = answer_department", self.code)
        self.assertIn("for_department(answer_department)", self.code)


class WatchStillWaitsTests(unittest.TestCase):
    """Окно ожидания своего ответа остаётся прежним (`_watch_document_answer`)."""

    @classmethod
    def setUpClass(cls):
        cls.block = _code(_src(MAIN), "_watch_document_answer")
        assert cls.block, "метод _watch_document_answer не найден"

    def test_deadlines_are_unchanged(self):
        self.assertIn("180", self.block)
        self.assertIn("900", self.block)

    def test_timer_interval_is_unchanged(self):
        self.assertIn("2500", self.block)

    def test_base_length_is_remembered(self):
        self.assertIn("_doc_watch_base_len", self.block)


# --------------------------------------------------------------------------- #
#  3. Обновление браузера как в «Этап X» Прокурора
# --------------------------------------------------------------------------- #
class FormSignalOrderTests(unittest.TestCase):
    """Решение `same_as_stage`: порядок сигналов формы IAD = профиль Прокурора.

    Главный дефект пункта 1: `formed.emit` ДО `enqueue` — `_on_document_formed`
    не видел запись в `pending_send.json` и срабатывал старый
    `_auto_send_document_request`, отправляя заявку в страницу с прошлым
    ответом.
    """

    @classmethod
    def setUpClass(cls):
        cls.form = _code(_src(UI), "_form")
        cls.profile = _code(_src(PROKUROR_UI), PROKUROR_PROFILE)
        assert cls.form and cls.profile

    def test_enqueue_happens_before_formed(self):
        self.assertLess(self.form.index("enqueue"), self.form.index("formed"))

    def test_formed_happens_before_restart_requested(self):
        self.assertLess(self.form.index("formed"),
                        self.form.index("restart_requested"))

    def test_the_whole_order_matches_the_prosecutor_profile(self):
        marks = ("enqueue", "formed", "restart_requested")
        self.assertEqual([self.form.index(mark) for mark in marks],
                         sorted(self.form.index(mark) for mark in marks))
        self.assertEqual([self.profile.index(mark) for mark in marks],
                         sorted(self.profile.index(mark) for mark in marks))

    def test_deferred_branch_is_the_same_shape(self):
        """Профиль Прокурора: при `mode != "saved"` — отметка и `return`.

        У окна IAD отметка своя (`ui.postanovlenie.deferred` + `deferred_note`):
        `_note_deferred` — метод класса окна Прокурора, переносить его нельзя
        (решение «в Прокуроре ничего не менять»).
        """
        for block in (self.profile, self.form):
            self.assertIn('if mode != "saved":', block)
            index = block.index('if mode != "saved":')
            tail = block[index:]
            # Ветку режем по её первому `return`: фиксированное окно знаков
            # переливалось в следующую ветку, где `formed.emit` уже законен.
            branch = tail[:tail.index("return") + len("return")]
            self.assertNotIn("formed.emit", branch)
            self.assertNotIn("restart_requested.emit", branch)
        self.assertIn("_note_deferred", self.profile)
        self.assertIn('diag.event("ui.postanovlenie.deferred"', self.form)
        self.assertIn("pending_send.deferred_note", self.form)


class ProsecutorProfileUntouchedTests(unittest.TestCase):
    """«в Прокуроре ничего не менять» — профиль «Этап X» заморожен."""

    @classmethod
    def setUpClass(cls):
        cls.source = _src(PROKUROR_UI)
        cls.form = _code(cls.source, PROKUROR_PROFILE)

    def test_profile_is_identical_to_v78_except_mode_arguments(self):
        # v80 (пункт 4.1): профиль «Этап X» окна Прокурора не менялся, кроме
        # режимных аргументов файлов заявок — в постановлении прокурора
        # вложение называется «Описание ситуации.txt», а сообщение говорит о
        # ситуации. Пин усилен: если убрать режимные аргументы, метод обязан
        # побайтово совпасть с v78 — значит, больше в нём не тронуто ничего.
        previous = (REPO / "TestLegalUniversal_v78" / PROKUROR_UI)
        if not previous.is_file():
            self.skipTest("папка v78 недоступна в этой копии")
        current = _code(_src(PROKUROR_UI), PROKUROR_PROFILE)
        self.assertIn(", mode=self.mode", current)
        # v82 (пункт 6 «Обратная связь.docx», решение `decree_titles`): вторая
        # разрешённая разница — подпись дела в заголовке заявки. Слово
        # «Обращение» убрано из режима постановления прокурора («Окно
        # почему-то называется „Постановление Обращение №1“ а не
        # „Постановление №1“»), поэтому вместо жёсткого
        # `f"… · Обращение №{self.case.number}"` стоит `self._case_ref()`.
        # Всё остальное в профиле по-прежнему обязано совпадать с v78
        # побайтово — значит, больше в нём не тронуто ничего.
        title_now = 'f"{caption} · {self._case_ref()}"'
        title_v78 = 'f"{caption} · Обращение №{self.case.number}"'
        self.assertIn(title_now, current)
        # v83 (пункт 2 «Обратная связь.docx», решение `decree_answer_mode`):
        # третья разрешённая разница — режим окна в записи отложенной отправки
        # (`pending_send.mode`): по нему разбор ответа ищет дело в СВОЁМ
        # хранилище (`cases_decree`, а не `cases`), поэтому материал надзорного
        # режима больше не уезжает в «Обращение №1». Строка `mode=self.mode,`
        # добавлена в шесть вызовов `build_record` профиля; всё остальное в
        # профиле по-прежнему обязано совпадать с v78 побайтово.
        # v83 (пункт 5 «Дополнение.txt», решение `decree_wording` =
        # gui_and_request): четвёртая разрешённая разница — подпись этапа в
        # записи отложенной отправки печатается в нумерации ОКНА: «Этап 1.2 ·
        # Постановление №1» вместо «Этап 2.2 · Обращение №1». В постановлении
        # прокурора цепочка по существу показана как «Этап 1» (пункт 4.1
        # обратной связи v80), а подпись читается в форме и в кнопке
        # «Повторить отправку». Прежнее правило «профиль совпадает с v78
        # побайтово, кроме режимных аргументов» отменено в этой части.
        # v88 (решение пользователя `flat_chain`): четвёртая разрешённая
        # разница переписана — подпись шага больше не собирается из номера
        # режима («Этап 1.2» у постановления прокурора, «Этап 2.2» в
        # рассмотрении обращения), её считает `gov_steps` по плоской цепочке
        # окна («Шаг 2» в обоих режимах). Прежнее правило v83 `decree_wording`
        # («подпись этапа — в нумерации окна режима») в этой части отменено.
        # v90 (решение пользователя `by_section`, поручение вынести инструкции
        # разделов каталога «Документы» из промта в файлы): пятая разрешённая
        # разница — раздел каталога в записи отложенной отправки
        # (`pending_send.section`): по нему `main` прикладывает к чату ДВА файла
        # инструкций — «Инструкции — общие правила.txt» и файл раздела
        # (`instructions.py`, решение `common_plus_section`). Пояснение и строка
        # `section=instructions.SECTION_GOVERNMENT,` добавлены в вызов
        # `build_record` профиля; всё остальное в профиле по-прежнему обязано
        # совпадать с v78 побайтово.
        section_now = (
            "                # v90 (`by_section`): раздел каталога «Документы» "
            "— по нему\n"
            "                # клиент прикладывает к чату ДВА файла инструкций: "
            "общий и\n"
            "                # файл раздела Government (`instructions.py`).\n"
            "                section=instructions.SECTION_GOVERNMENT,\n")
        self.assertIn(section_now, current)
        # v91 (решение пользователя `dja_number_registry`): шестая разрешённая
        # разница — назначение номера делопроизводства ДО сборки заявки узла.
        # Замечание по выгрузке «Постановление_91.7z»: «постоянно спрашивает
        # номер дела … можно ли как-то помнить свободный номер?» — клиент
        # назначает номер сам, пишет его в реестр
        # `postanovleniya/dossier_numbers.json` и печатает строку номера в
        # заявке, поэтому ИИ больше не спрашивает его у прокурора. Всё
        # остальное в профиле по-прежнему обязано совпадать с v78 побайтово.
        reserve_now = (
            "            # v91 (решение `dja_number_registry`): номер "
            "делопроизводства\n"
            "            # итогового дела назначается ДО сборки заявки, чтобы "
            "строка номера\n"
            "            # попала в заявку и ИИ не спрашивал его у прокурора.\n"
            "            cases.reserve_dossier_number_for(\n"
            "                self.cases, self.case, kind, "
            "self._prosecutor_name())\n")
        self.assertIn(reserve_now, current)
        kind_title_now = "title = steps.caption_by_case(self.case, kind) or kind"
        kind_title_v78 = ('title = {"1": "Этап 1", "3": "Этап 3"}.get(\n'
                          '            kind, f"Этап {kind}")')
        self.assertIn(kind_title_now, current)
        normalized = (current.replace(", mode=self.mode", "")
                      .replace("                mode=self.mode,\n", "")
                      .replace(section_now, "")
                      .replace(reserve_now, "")
                      .replace(title_now, title_v78)
                      .replace(kind_title_now, kind_title_v78))
        self.assertEqual(normalized,
                         _code(previous.read_text(encoding="utf-8"),
                               PROKUROR_PROFILE),
                         "профиль «Этап X» окна Прокурора изменён сильнее, "
                         "чем режимные аргументы файлов заявок и подпись дела")

    def test_no_polish_checkbox_leaked_into_the_prosecutor_window(self):
        self.assertNotIn("cb_polish", self.source)
        self.assertNotIn("legal_polish", self.source)


class FreshChatAfterAnswerTests(unittest.TestCase):
    """Решение `as_prosecutor`: после готовности PNG браузер обновляется ещё раз."""

    @classmethod
    def setUpClass(cls):
        cls.source = _src(MAIN)
        cls.block = _code(cls.source, "_apply_iad_answer")
        assert cls.block

    def test_slot_is_released_first(self):
        """СНАЧАЛА слот, потом очередь и чат — иначе заявка уходила в очередь."""
        self.assertLess(self.block.index("self._pending_answer_received()"),
                        self.block.index("self._drain_pending_queue()"))

    def test_release_happens_before_the_fresh_chat(self):
        self.assertLess(
            self.block.index("self._pending_answer_received()"),
            self.block.index("self._schedule_fresh_chat_after_answer()"))

    def test_fresh_chat_is_scheduled_after_rendering(self):
        for mark in ("prender.render_document", "pdoc.save_ai_answer"):
            self.assertLess(self.block.index(mark),
                            self.block.index(
                                "self._schedule_fresh_chat_after_answer()"))

    def test_next_request_in_queue_skips_the_reload(self):
        """Образец Прокурора: следующая заявка очистит чат сама."""
        self.assertIn("psend.is_busy", self.block)
        self.assertIn("queue_len", self.block)
        self.assertIn('diag.event("documents.fresh_chat_skipped", '
                      'reason="next_request")', self.block)

    def test_user_is_told_the_chat_will_reload(self):
        """Решение `show_dialog`: диалог называет обновление, а не молчит."""
        self.assertIn("обновится сам", self.block)
        self.assertIn("откроется новый диалог", self.block)

    def test_queue_note_is_shown_too(self):
        """При заявке в очереди — своя фраза, а не тишина."""
        self.assertIn("Следующая заявка уже в очереди", self.block)

    def test_delay_constant_is_the_prosecutor_one(self):
        self.assertIn("FRESH_CHAT_AFTER_ANSWER_DELAY = 4", self.source)
        self.assertIn("FRESH_CHAT_AFTER_ANSWER_DELAY", self.block)

    def test_the_v63_do_not_reload_note_is_gone(self):
        """Решение v63 «страница не перезагружается» для IAD отменено."""
        self.assertNotIn("Чат с ИИ остаётся как есть", self.source)

    def test_scheduler_reuses_the_prosecutor_helper(self):
        """Обновление — тем же методом, что у Прокурора, а не своим."""
        helper = _code(self.source, "_schedule_fresh_chat_after_answer")
        self.assertTrue(helper)
        self.assertIn("FRESH_CHAT_AFTER_ANSWER_DELAY * 1000", helper)


class RestartAfterFormTests(unittest.TestCase):
    """`_on_document_formed`: заявка уходит в СВЕЖУЮ страницу."""

    @classmethod
    def setUpClass(cls):
        cls.source = _src(MAIN)
        cls.formed = _code(cls.source, "_on_document_formed")
        cls.restart = _code(cls.source, "_on_pending_send_restart")
        assert cls.formed and cls.restart

    def test_formed_handler_reads_the_pending_record(self):
        self.assertIn("_pending_send_record_data", self.formed)

    def test_restart_handler_updates_the_page(self):
        self.assertIn("_restart_browser_for_fresh_chat", self.restart)

    def test_old_auto_send_is_not_called_from_the_formed_handler(self):
        """Старая отправка в грязную страницу — причина `auto_send.short`."""
        self.assertNotIn("_auto_send_document_request()", self.formed)

# --------------------------------------------------------------------------- #
#  4. Печать IAD: 240 px, «капельку вправо и немного вверх» (решение `iad_240`)
# --------------------------------------------------------------------------- #
class StampConstantsTests(unittest.TestCase):
    """Замечание: «Печать мала, нужно увеличить stamp_lscsd.png и
    stamp_lspd.png и сместить капельку вправо и немного вверх, не заезжая на
    текст»."""

    def test_iad_stamp_is_240_px(self):
        """v79 дал 240 px; v82 (`stamp_uniform_264`) — 240 + 10% = 264 px."""
        self.assertEqual(240, doc_render.IAD_STAMP_SIZE_V79)
        self.assertEqual(int(round(240 * 1.10)), doc_render.IAD_STAMP_SIZE)
        self.assertEqual(264, doc_render.IAD_STAMP_SIZE)

    def test_iad_stamp_is_larger_than_the_government_one(self):
        """v82: размер один на оба бланка — печать IAD не больше прокурорской.

        Прежнее правило v79 «IAD крупнее Прокурора» отменено пунктом 3
        «Обратная связь.docx»: «все stamp_x.png приведи к единому размеру».
        """
        self.assertEqual(doc_render.IAD_STAMP_SIZE, doc_render.GOV_STAMP_SIZE)
        self.assertEqual(doc_render.STAMP_UNIFORM_SIZE,
                         doc_render.IAD_STAMP_SIZE)

    def test_government_stamp_is_unchanged(self):
        """v82: бланк Прокурора/ОГП печатается тем же единым размером 264 px.

        Прежние 165 px v34 остались полом уменьшения при нехватке места
        (`MIN_IAD_STAMP_SIZE`), а не рабочим размером.
        """
        self.assertEqual(264, doc_render.GOV_STAMP_SIZE)
        self.assertEqual(330 // 2, doc_render.MIN_IAD_STAMP_SIZE)

    def test_shifts_are_small(self):
        """«Капельку вправо» и «немного вверх» — сдвиги меньше самой печати."""
        self.assertEqual(40, doc_render.IAD_STAMP_SHIFT_X)
        self.assertEqual(20, doc_render.IAD_STAMP_SHIFT_UP)
        self.assertLess(doc_render.IAD_STAMP_SHIFT_X, doc_render.IAD_STAMP_SIZE)
        self.assertLess(doc_render.IAD_STAMP_SHIFT_UP, doc_render.IAD_STAMP_SIZE)

    def test_iad_stamp_never_shrinks_below_v78(self):
        """Пол уменьшения — прежние 165 px: бланк не становится хуже v78."""
        self.assertEqual(165, doc_render.MIN_IAD_STAMP_SIZE)
        self.assertEqual(330 // 2, doc_render.MIN_IAD_STAMP_SIZE)
        self.assertLess(doc_render.MIN_IAD_STAMP_SIZE,
                        doc_render.STAMP_UNIFORM_SIZE)

    def test_footer_clearance_is_kept(self):
        self.assertEqual(100, doc_render.FOOTER_CLEARANCE)


class StampGeometryTests(unittest.TestCase):
    """`stamp_geometry` — чистая функция: проверяется без рендера PNG."""

    def test_iad_geometry_on_an_empty_page(self):
        # v82: единые 264 px, прежние сдвиги IAD (вправо 40, вверх 20).
        self.assertEqual((264, 1874, 392), doc_render.stamp_geometry(0))

    def test_iad_geometry_on_a_usual_page(self):
        self.assertEqual((264, 1874, 392), doc_render.stamp_geometry(1315))

    def test_government_geometry_is_the_v78_one(self):
        """v82: бланк Прокурора/ОГП — тот же единый размер, без сдвигов IAD."""
        self.assertEqual((264, 1894, 352), doc_render.stamp_geometry(0, True))
        self.assertEqual((264, 1894, 352),
                         doc_render.stamp_geometry(1315, True))

    def test_iad_stamp_is_shifted_right_and_up(self):
        """Сдвиги v79 остались: IAD правее и выше; размер с v82 один."""
        size, top, center_x = doc_render.stamp_geometry(0)
        gov_size, gov_top, gov_center_x = doc_render.stamp_geometry(0, True)
        self.assertGreater(center_x, gov_center_x)
        self.assertLess(top, gov_top)
        self.assertEqual(size, gov_size)

    def test_stamp_never_rises_above_the_text(self):
        """Правило v34 «налезала на текст» приоритетнее нового размера."""
        for text_bottom in (1315, 1800, 2012, 2100, 2200):
            size, top, _ = doc_render.stamp_geometry(text_bottom)
            self.assertGreaterEqual(top, text_bottom + 8,
                                    f"печать выше текста при {text_bottom}")
            self.assertGreater(size, 0)

    def test_stamp_does_not_cover_the_page_footer(self):
        """Колонтитул «стр. N из M» — на `PAGE_H - 84`; печать его не накрывает.

        Пока под текстом есть высота, печать уменьшается и в колонтитул не
        заходит. Если высоты нет даже на прежние 165 px, действует пол
        `MIN_IAD_STAMP_SIZE` и приоритет «не выше текста» — тогда бланк IAD
        ровно равен бланку Прокурора v78 (низ 2273 при колонтитуле 2254), то
        есть не стал хуже.
        """
        footer_line = doc_render.PAGE_H - 84
        for text_bottom in (0, 1315, 1800, 1900, 2012, 2050):
            size, top, _ = doc_render.stamp_geometry(text_bottom)
            self.assertLessEqual(
                top + size, footer_line,
                f"печать накрывает колонтитул при {text_bottom}")

    def test_when_there_is_no_room_iad_matches_v78(self):
        """Пол уменьшения: при нехватке высоты IAD = геометрия Прокурора v78."""
        for text_bottom in (2100, 2200):
            size, top, _ = doc_render.stamp_geometry(text_bottom)
            gov_size, gov_top, _ = doc_render.stamp_geometry(text_bottom, True)
            self.assertEqual(doc_render.MIN_IAD_STAMP_SIZE, size)
            self.assertEqual((gov_size, gov_top), (size, top))

    def test_shrinking_follows_the_available_height(self):
        """Между полом и 240 px печать равна доступной высоте."""
        size, top, _ = doc_render.stamp_geometry(2050)
        available = doc_render.PAGE_H - doc_render.FOOTER_CLEARANCE - top
        self.assertEqual(available, size)
        self.assertLess(size, doc_render.IAD_STAMP_SIZE)
        self.assertGreater(size, doc_render.MIN_IAD_STAMP_SIZE)

    def test_long_document_shrinks_the_stamp_but_not_below_v78(self):
        """Таблица v82: 2012 → 218 px, 2050 → 180 px, 2100 и 2200 → 165 px."""
        self.assertEqual(218, doc_render.stamp_geometry(2012)[0])
        self.assertEqual(180, doc_render.stamp_geometry(2050)[0])
        self.assertEqual(165, doc_render.stamp_geometry(2100)[0])
        self.assertEqual(165, doc_render.stamp_geometry(2200)[0])

    def test_government_stamp_never_shrinks(self):
        """v82: на бланке Прокурора действуют те же ограничения v34/v79.

        Пока под текстом есть высота — единые 264 px; впритык печать
        уменьшается до доступной высоты, но не ниже прежних 165 px.
        """
        for text_bottom in (0, 1315, 1800):
            self.assertEqual(doc_render.GOV_STAMP_SIZE,
                             doc_render.stamp_geometry(text_bottom, True)[0])
        for text_bottom in (2012, 2050):
            size = doc_render.stamp_geometry(text_bottom, True)[0]
            self.assertLess(size, doc_render.GOV_STAMP_SIZE)
            self.assertGreater(size, doc_render.MIN_IAD_STAMP_SIZE)
        for text_bottom in (2100, 2200):
            self.assertEqual(doc_render.MIN_IAD_STAMP_SIZE,
                             doc_render.stamp_geometry(text_bottom, True)[0])

    def test_240_px_is_about_30_mm(self):
        """При 200 dpi: v34 ≈21 мм, v79 ≈30 мм, v82 (264 px) ≈33,5 мм."""
        mm = doc_render.IAD_STAMP_SIZE / doc_render.DPI * 25.4
        self.assertGreater(mm, 33)
        self.assertLess(mm, 34)
        floor_mm = doc_render.MIN_IAD_STAMP_SIZE / doc_render.DPI * 25.4
        self.assertLess(floor_mm, 22)
        self.assertEqual(mm, doc_render.GOV_STAMP_SIZE / doc_render.DPI * 25.4)

    def test_missing_text_bottom_is_safe(self):
        self.assertEqual(doc_render.stamp_geometry(0),
                         doc_render.stamp_geometry(None))
        self.assertEqual(doc_render.stamp_geometry(0),
                         doc_render.stamp_geometry(""))


class StampAppliesOnlyToIadTests(unittest.TestCase):
    """«только бланки IAD» — Прокурор/ОГП и страницы «Дела» не затронуты."""

    @classmethod
    def setUpClass(cls):
        cls.source = _src(RENDER)
        cls.footer = _code(cls.source, "_draw_footer")
        assert cls.footer

    def test_footer_asks_the_shared_function(self):
        self.assertIn("stamp_geometry(", self.footer)
        self.assertIn("getattr(doc, \"_text_bottom\", 0)", self.footer)

    def test_government_flag_comes_from_the_prosecutor_field(self):
        """`number_line` есть только у бланка Прокурора
        (`postanovlenie_prokuror_data.py`)."""
        self.assertIn('government = hasattr(doc, "number_line")', self.footer)
        prokuror_data = _src("postanovlenie_prokuror_data.py")
        self.assertIn("def number_line", prokuror_data)
        self.assertNotIn("def number_line", _src(DATA))

    def test_the_shifts_are_used_only_in_the_iad_branch(self):
        geometry = _code(self.source, "stamp_geometry")
        for mark in ("IAD_STAMP_SHIFT_X", "IAD_STAMP_SHIFT_UP",
                     "MIN_IAD_STAMP_SIZE"):
            self.assertIn(mark, geometry)
            self.assertIn("if not government:", geometry)
        self.assertNotIn("IAD_STAMP_SIZE =", geometry)

    def test_dossier_pages_do_not_use_the_new_geometry(self):
        """Страницы «Дела» рисует `dossier.py` — печать IAD их не касается."""
        self.assertNotIn("stamp_geometry", _src("dossier.py"))
        self.assertNotIn("IAD_STAMP_SIZE", _src("dossier.py"))

    def test_both_department_stamps_are_picked_by_the_answer(self):
        """`stamp_lscsd.png` и `stamp_lspd.png` — оба через `for_department`."""
        assets = _code(self.source, "for_department")
        self.assertIn("coat_lspd", assets)
        self.assertIn("stamp_lspd", assets)
        self.assertIn("department_profile", assets)


class RenderedStampIsBiggerTests(unittest.TestCase):
    """Проверка по настоящему PNG: печать IAD крупнее, а Прокурор — прежний."""

    @staticmethod
    def _render_iad(tmp: Path) -> Path:
        import doc_render as render
        doc = _request()
        doc.set("doc_title", "О выдаче дисциплинарного взыскания")
        doc.set("violation_act", "Устав Los Santos County Sheriff Department")
        doc.set("situation", "04.12.2026 сотрудник нарушил порядок несения "
                             "службы: отсутствовал на посту более трёх часов.")
        doc.set("penalty", "Выговор")
        assets = render.DocAssets(ROOT).for_department("LSCSD")
        pages = render.render_document(doc, assets)
        paths = render.save_pages(pages, tmp, "LSCSD-IAD-1")
        return paths[0]

    def test_png_is_rendered_with_the_department_assets(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._render_iad(Path(tmp))
            self.assertTrue(path.is_file())
            self.assertGreater(path.stat().st_size, 10_000)
            self.assertIn("LSCSD-IAD-1", path.name)


# --------------------------------------------------------------------------- #
#  5. Юридическая доводка формулировок (решения `on_global`, `both_explicit`)
# --------------------------------------------------------------------------- #
class LegalPolishWordingTests(unittest.TestCase):
    """Дословно пользователь: «Все данные без исключений, без отклонений и
    только с корректировкой падежа, орфографии, наименования и тд.»"""

    def test_enabled_wording_forbids_deviations(self):
        text = pdoc.LEGAL_POLISH_ON
        self.assertIn("без исключений и отклонений", text)

    def test_enabled_wording_lists_what_may_be_fixed(self):
        text = pdoc.LEGAL_POLISH_ON
        for mark in ("падеж", "орфографию", "пунктуацию", "наименования"):
            self.assertIn(mark, text)

    def test_enabled_wording_names_positions_and_acts(self):
        text = pdoc.LEGAL_POLISH_ON
        for mark in ("должностей", "подразделений", "ведомств", "актов"):
            self.assertIn(mark, text)

    def test_enabled_wording_protects_the_facts(self):
        """Факты, ФИО, удостоверения, даты, нормы и взыскания — не менять."""
        text = pdoc.LEGAL_POLISH_ON
        for mark in ("факты", "ФИО", "номера удостоверений", "даты", "нормы",
                     "взыскания не меняй"):
            self.assertIn(mark, text)

    def test_disabled_wording_is_verbatim(self):
        text = pdoc.LEGAL_POLISH_OFF
        self.assertIn("дословно", text)
        self.assertIn("ничего не правь", text)

    def test_the_two_wordings_differ(self):
        """`both_explicit`: строка пишется в обоих состояниях, но разная."""
        self.assertNotEqual(pdoc.LEGAL_POLISH_ON, pdoc.LEGAL_POLISH_OFF)

    def test_the_officer_case_is_covered(self):
        """Пункт 3: «Должность: Куратор отдела» — доводка правит наименование."""
        self.assertIn("должностей", pdoc.LEGAL_POLISH_ON)


class ChatRequestWordingTests(unittest.TestCase):
    """`to_chat_txt(legal_polish=…)`: строка доводки попадает в заявку."""

    def _request_text(self, polish: bool) -> str:
        doc = _request()
        doc.set("situation", "04.12.2026 сотрудник отсутствовал на посту.")
        doc.set("penalty", "Выговор")
        return doc.to_chat_txt(legal_polish=polish)

    def test_polish_is_on_by_default(self):
        doc = _request()
        doc.set("situation", "04.12.2026 сотрудник отсутствовал на посте.")
        self.assertIn(pdoc.LEGAL_POLISH_ON, doc.to_chat_txt())

    def test_enabled_request_carries_the_enabled_line(self):
        text = self._request_text(True)
        self.assertIn(pdoc.LEGAL_POLISH_ON, text)
        self.assertNotIn(pdoc.LEGAL_POLISH_OFF, text)

    def test_disabled_request_carries_the_disabled_line(self):
        text = self._request_text(False)
        self.assertIn(pdoc.LEGAL_POLISH_OFF, text)
        self.assertNotIn(pdoc.LEGAL_POLISH_ON, text)

    def test_user_text_is_kept_verbatim_in_both_states(self):
        """Доводка касается только СТРОКИ-указания, а не данных пользователя."""
        doc = _request()
        doc.set("situation", "Куратор отдела отсутствовал на посту 04.12.2026")
        for polish in (True, False):
            self.assertIn("Куратор отдела отсутствовал на посту 04.12.2026",
                          doc.to_chat_txt(legal_polish=polish))

    def test_both_departments_get_the_same_line(self):
        """Значение общее для LSCSD и LSPD."""
        for key in pdoc.department_keys():
            doc = _request()
            doc.department = key
            doc.set("situation", "04.12.2026 нарушение порядка несения службы.")
            for polish in (True, False):
                wanted = pdoc.LEGAL_POLISH_ON if polish \
                    else pdoc.LEGAL_POLISH_OFF
                self.assertIn(wanted, doc.to_chat_txt(legal_polish=polish),
                              f"ведомство {key}, доводка {polish}")

    def test_request_still_names_the_charter_of_its_department(self):
        """Правило v78 не сломано: устав называется своего ведомства."""
        doc = _request()
        doc.department = "LSPD"
        doc.set("situation", "04.12.2026 нарушение порядка несения службы.")
        self.assertIn("Устав Департамента полиции Лос-Сантос",
                      doc.to_chat_txt(legal_polish=True))

    def test_request_has_no_answer_triggers(self):
        """Правило v44: заявка не содержит признаков ответа ИИ."""
        text = self._request_text(True)
        for mark in ("===ОТВЕТ ИИ===", "===КОНЕЦ ОТВЕТА===",
                     "КОНЕЦ ПОСТАНОВЛЕНИЯ"):
            self.assertNotIn(mark, text)
        self.assertTrue(text.startswith("ЗАЯВКА НА ПОСТАНОВЛЕНИЕ"))


class LegalPolishConfigTests(unittest.TestCase):
    """`on_global`: значение в `config.json`, по умолчанию включено."""

    def test_default_config_has_the_key_enabled(self):
        self.assertIn("legal_polish", cfgmod.DEFAULT_CONFIG)
        self.assertTrue(cfgmod.DEFAULT_CONFIG["legal_polish"])

    def test_missing_key_means_enabled(self):
        """Старые `config.json` без ключа — доводка включена."""
        self.assertTrue(cfgmod.legal_polish({}))
        self.assertTrue(cfgmod.legal_polish(None))

    def test_false_is_respected(self):
        self.assertFalse(cfgmod.legal_polish({"legal_polish": False}))

    def test_string_values_are_parsed(self):
        for raw in ("0", "false", "no", "нет", ""):
            self.assertFalse(cfgmod.legal_polish({"legal_polish": raw}),
                             f"строка {raw!r} должна выключать доводку")
        for raw in ("1", "true", "да"):
            self.assertTrue(cfgmod.legal_polish({"legal_polish": raw}),
                            f"строка {raw!r} должна включать доводку")

    def test_loaded_config_keeps_the_value(self):
        """Значение переживает перезапуск: `config.json` → `load_config`."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(json.dumps({"legal_polish": False}),
                            encoding="utf-8")
            self.addCleanup(setattr, cfgmod, "CONFIG_FILE", cfgmod.CONFIG_FILE)
            cfgmod.CONFIG_FILE = path
            loaded = cfgmod.load_config()
            self.assertFalse(cfgmod.legal_polish(loaded))
            loaded["legal_polish"] = True
            cfgmod.save_config(loaded)
            again = json.loads(path.read_text(encoding="utf-8"))
            self.assertTrue(again["legal_polish"])

    def test_old_config_without_the_key_gets_it_from_defaults(self):
        """`load_config` дописывает недостающие ключи из `DEFAULT_CONFIG`."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(json.dumps({"chat_url": "https://example.test"}),
                            encoding="utf-8")
            self.addCleanup(setattr, cfgmod, "CONFIG_FILE", cfgmod.CONFIG_FILE)
            cfgmod.CONFIG_FILE = path
            self.assertTrue(cfgmod.legal_polish(cfgmod.load_config()))


class LegalPolishUiTests(unittest.TestCase):
    """Чекбокс доводки в окне IAD (PyQt6 нет — проверка по исходнику)."""

    @classmethod
    def setUpClass(cls):
        cls.source = _src(UI)

    def test_checkbox_exists_with_a_clear_caption(self):
        self.assertIn("self.cb_polish = QCheckBox(", self.source)
        self.assertIn("Юридическая доводка: падеж, орфография, наименования",
                      self.source)

    def test_checkbox_reads_the_global_value(self):
        self.assertIn("self.cb_polish.setChecked(self._legal_polish())",
                      self.source)

    def test_helper_uses_the_config_and_falls_back_to_enabled(self):
        helper = _code(self.source, "_legal_polish")
        self.assertIn("from config import legal_polish", helper)
        self.assertIn("return legal_polish(self.cfg)", helper)
        self.assertIn("return True", helper)

    def test_toggling_saves_the_config(self):
        """«запоминается между запусками» — значение уходит в `config.json`."""
        handler = _code(self.source, "_on_polish_toggled")
        self.assertIn('self.cfg["legal_polish"] = bool(checked)', handler)
        self.assertIn("save_config(self.cfg)", handler)
        self.assertIn('diag.event("documents.legal_polish", enabled=bool(checked))',
                      handler)

    def test_hint_explains_both_states(self):
        hint = _code(self.source, "_polish_hint_text")
        self.assertIn("Доводка включена", hint)
        self.assertIn("Доводка выключена", hint)
        self.assertIn("дословно", hint)

    def test_tooltip_says_the_value_is_shared(self):
        self.assertIn("Значение общее для LSCSD и LSPD", self.source)
        self.assertIn("config.json", self.source)

    def test_request_is_built_with_the_checkbox_value(self):
        form = _code(self.source, "_form")
        self.assertIn("doc.to_chat_txt(legal_polish=self._legal_polish())",
                      form)

    def test_the_prosecutor_window_has_no_such_checkbox(self):
        """Доводка — только для бланков IAD."""
        self.assertNotIn("cb_polish", _src(PROKUROR_UI))


# --------------------------------------------------------------------------- #
#  6. Замороженное: Прокурор, ОГП и страницы «Дела» не менялись
# --------------------------------------------------------------------------- #
class FrozenPathsTests(unittest.TestCase):
    """«в Прокуроре ничего не менять» — по файлам, а не на слово."""

    def test_prosecutor_ui_is_identical_to_v78(self):
        # v80: пин «файл побайтово равен v78» СНЯТ решением пользователя —
        # пункт 4 обратной связи по «Постановление_80.7z» требует изменить
        # окно прокурора: переименование в «Рассмотреть Обращение», новый
        # режим «Постановление Прокурора», состав этапов и их нумерация.
        # Проверка перевёрнута: теперь файл ОБЯЗАН отличаться от v78 и нести
        # режимы окна.
        previous = REPO / "TestLegalUniversal_v78" / PROKUROR_UI
        if not previous.is_file():
            self.skipTest("папка v78 недоступна в этой копии")
        current = _src(PROKUROR_UI)
        self.assertNotEqual(previous.read_text(encoding="utf-8"), current)
        self.assertIn("import gov_modes as modes", current)
        self.assertIn("_apply_mode_stages", current)

    def test_prosecutor_data_differs_from_v78_in_v86(self):
        # v86 (пункт 1 обратной связи по «Постановление_86.7z», решение
        # пользователя `same_number_names`): пин v79 «файл побайтово равен v78»
        # СНЯТ — один номер сотрудника (ОПЗ = ID-карта = удостоверение № =
        # статик) больше не печатается дважды: добавлены
        # `dedupe_number_mentions`, `_first_repeat_cut`, `split_gov_subject` и
        # `drop_repeated_id_label_lines`. Проверка перевёрнута, как в v80
        # сделано для `postanovlenie_prokuror_ui.py` и `dossier.py`.
        previous = REPO / "TestLegalUniversal_v78" / "postanovlenie_prokuror_data.py"
        if not previous.is_file():
            self.skipTest("папка v78 недоступна в этой копии")
        current = _src("postanovlenie_prokuror_data.py")
        self.assertNotEqual(previous.read_text(encoding="utf-8"), current)
        for mark in ("def dedupe_number_mentions", "def split_gov_subject",
                     "def drop_repeated_id_label_lines",
                     "ID_SAME_NUMBER_HINT"):
            self.assertIn(mark, current)

    def test_dossier_differs_from_v78_in_v80(self):
        # v80 (пункт 3 обратной связи): «Дело» меняется по ТЗ — гиперссылки
        # в тексте по всему документу, раздел «СТАТЬИ ОБВИНЕНИЯ», подразделы
        # наполнения `CF-IB-1002.pdf` и оформление страницы в стиле наших
        # постановлений. Пин v79 «dossier побайтово равен v78» перевёрнут, как
        # в v80 уже сделано с `test_prosecutor_ui_is_identical_to_v78`.
        # Сами признаки v80 закреплены в tests/test_v80_feedback.py.
        previous = REPO / "TestLegalUniversal_v78" / "dossier.py"
        if not previous.is_file():
            self.skipTest("папка v78 недоступна в этой копии")
        self.assertNotEqual(previous.read_text(encoding="utf-8"),
                            _src("dossier.py"))

    def test_government_assets_path_is_untouched(self):
        source = _src(RENDER)
        self.assertIn("def for_gov", source)
        assets = _code(source, "for_gov")
        self.assertNotIn("IAD_STAMP_SIZE", assets)
        self.assertNotIn("IAD_STAMP_SHIFT", assets)

    def test_the_slot_is_still_cleared_only_for_gov_and_intake(self):
        """`psend.clear` — у gov/intake; в ветке IAD слот освобождает
        `_pending_answer_received`."""
        source = _src(MAIN)
        iad_answer = _code(source, "_apply_iad_answer")
        self.assertNotIn("psend.clear", iad_answer)
        self.assertLess(1, source.count("psend.clear"))


# --------------------------------------------------------------------------- #
#  7. Отметки выпуска 2.35.0 и документы
# --------------------------------------------------------------------------- #
class ReleaseV79Tests(unittest.TestCase):
    """Отметки ТЕКУЩЕГО выпуска; артефакты v78/v79 заморожены в своих тестах."""

    def test_version_is_bumped(self):
        self.assertIn('CURRENT_VERSION = "2.48.0"', _src(CONFIG))
        self.assertIn("universal-embedded-v92", _src(DIAG))
        self.assertIn('release="universal-embedded-v92"', _src(BROWSER))

    def test_build_script_carries_the_new_version(self):
        script = _src(BUILD_PS1)
        self.assertIn('"--file-version=2.48.0.0"', script)
        self.assertIn('"--product-version=2.48.0.0"', script)
        build = _src(BUILD_NOTE)
        self.assertIn("2.48.0.0", build)
        self.assertIn("TestLegalUniversal_v92", build)

    def test_readme_documents_v79_first(self):
        readme = _src(README)
        self.assertIn("**v79**", readme)
        self.assertIn("**v78**", readme)
        self.assertLess(readme.index("**v79**"), readme.index("**v78**"))
        self.assertIn("2.35.0", readme)
        self.assertIn("universal-embedded-v79", readme)
        self.assertIn("Постановление_79.7z", readme)
        self.assertIn("test_v79_feedback.py", readme)
        self.assertIn(ARCHIVE, readme)
        self.assertIn(f"Ran {TOTAL_TESTS}", readme)

    def test_readme_names_all_three_remarks(self):
        readme = _src(README)
        self.assertIn("LSPD-IAD-1", readme)
        self.assertIn("answer_mismatch", readme)
        self.assertIn("stamp_geometry", readme)
        self.assertIn("legal_polish", readme)

    def test_changelog_describes_the_release(self):
        text = (ROOT / CHANGELOG).read_text(encoding="utf-8")
        for mark in ("Постановление_79.7z", "20261204-120728-12412-2fd1f2",
                     "2.35.0", "universal-embedded-v79",
                     "block_and_wait", "keep_strict", "same_as_stage",
                     "as_prosecutor", "show_dialog", "iad_240", "on_global",
                     "both_explicit", "keep_as_is", "answer_mismatch",
                     "stamp_geometry",
                     "legal_polish", "LSPD-IAD-1", "Куратор отдела",
                     f"Ran {TOTAL_TESTS}"):
            self.assertIn(mark, text, f"в {CHANGELOG} нет отметки {mark!r}")

    def test_changelog_quotes_the_user(self):
        text = (ROOT / CHANGELOG).read_text(encoding="utf-8")
        self.assertIn("создалась папка LSPD-IAD-1", text)
        self.assertIn("Печать мала", text)
        self.assertIn("без исключений, без отклонений", text)

    def test_navigation_records_the_request(self):
        text = (REPO / NAVIGATION).read_text(encoding="utf-8")
        self.assertIn("v79", text)
        self.assertIn("2.35.0", text)
        self.assertIn("Постановление_79.7z", text)

    def test_audit_records_the_rejected_alternatives(self):
        text = (REPO / AUDIT).read_text(encoding="utf-8")
        self.assertIn("v79", text)
        for mark in ("block_and_wait", "keep_strict", "iad_240", "on_global",
                     "keep_as_is"):
            self.assertIn(mark, text)

    def test_audit_records_the_deadline_decision(self):
        """Отклонённая альтернатива `keep_as_is` — записью 15.8 аудита."""
        text = (REPO / AUDIT).read_text(encoding="utf-8")
        self.assertIn("### 15.8 Продлевать дедлайны ожидания", text)
        self.assertIn("_doc_watch_hard", text)
        self.assertIn("ОТКЛОНЕНО", text)

    def test_previous_release_marks_are_frozen(self):
        """Тесты и документ v78 остались на 2.34.0 и архиве v78."""
        previous = (ROOT / "tests" / PREV_TESTS).read_text(encoding="utf-8")
        self.assertIn("2.34.0", previous)
        self.assertIn("universal-embedded-v78", previous)
        self.assertIn("TestLegalUniversal_v78_полная_версия.tar.gz", previous)
        self.assertIn("TOTAL_TESTS = 2084", previous)
        self.assertTrue((ROOT / PREV_CHANGELOG).is_file())

    def test_total_tests_grew(self):
        self.assertGreater(TOTAL_TESTS, 2084)

    def test_archive_is_complete(self):
        archive = ROOT / ARCHIVE
        if not archive.is_file():
            self.skipTest("архив выпуска ещё не собран")
        with tarfile.open(archive) as pack:
            names = pack.getnames()
        self.assertTrue(names)
        self.assertFalse(any("law_base" in name for name in names),
                         "снимок базы не должен попадать в архив")
        self.assertFalse(any(name.endswith(".tar.gz") for name in names),
                         "старый архив не должен попадать в новый")
        for needed in ("doc_render.py", "postanovlenie_data.py",
                       "postanovlenie_ui.py", "main.py", "config.py",
                       "data/stamp_lscsd.png", "data/stamp_lspd.png",
                       "data/gerb_lscsd.png", "data/gerb_lspd.png",
                       PREV_CHANGELOG, CHANGELOG,
                       f"tests/{PREV_TESTS}", "tests/test_v79_feedback.py"):
            self.assertTrue(any(name.endswith(needed) for name in names),
                            f"в архиве нет {needed}")
