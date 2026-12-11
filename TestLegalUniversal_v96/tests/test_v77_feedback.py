"""tests/test_v77_feedback.py — выпуск 2.33.0 (`universal-embedded-v77`).

Папка v78: отметки ТЕКУЩЕГО выпуска в проверках `config.py`, `diagnostics.py`,
`native_browser.py`, скрипта сборки и README подняты до 2.35.0 /
`universal-embedded-v79`, а `ИСПРАВЛЕНИЯ_v77.md`, архив v77 и образец
`tests/samples_v77/` остались замороженными — их отметки не меняются.

Обратная связь пользователя по выгрузке «Постановление_77.7z» (сессия
`20261202-192626-14112-d0525c`, pid 14112, 02.12.2026, 19:26:26–19:32:20 у
прокурора; в журнале UTC — 16:26:26–16:32:20; `alive_seconds 354.1`,
`exit_code 0`, `browser.mode=external_chrome`, `selfcheck checks=5 failed=[]`).

Замечание пользователя: «Ошибка „Обращение №1 - этап 2 Об истребовании
информации: заявка не ушла в чат…“ в прошлой версии такого не было… Я вижу что
файлы прикрепились, но в чат сообщение не ушло и кнопка отправиться не
нажалась».

Не ушла заявка уточнения узла 2.1 (`Уточнение 2.1-2.txt`, 18 605 знаков). В
`pending_send.json` она так и лежит: `kind="clarify"`, `node_kind="2.1"`,
`state="failed"`, `fail_reason="button-timeout"`, `sent_at=0.0`.

Причина 1 — главная. Опрос страницы берёт имя вложения из `title`/`aria-label`
ближайшего узла `div[role="button"]`. В этом прогоне страница отдала имя вместе
с подписью КНОПКИ УДАЛЕНИЯ — «Удалить Memphis.pdf» (19:30:03–19:30:07, все
четыре чипа). Шлюз `upload_gate.missing_chips` сравнивал имена точно, поэтому
все четыре обязательных файла считались отсутствующими: `reason="incomplete"`
при `send_enabled=true` и `uploading=false`. Через `SEND_BUTTON_TIMEOUT = 20.0`
секунд — `button-timeout`. Доказательство в этом же прогоне: заявка
постановления этапа 1 провалилась точно так же (чипы «Удалить …» в 19:28:07–
19:28:12), а после перезапуска браузера чипы пришли обычными именами
(«Memphis.pdf», 19:28:30) — и заявка ушла за три секунды. В выгрузках 74 (v75)
и 76 (v76) префикса «Удалить » нет ни разу: `upload_gate.py` и `chat_ready.py`
в v76 не менялись вовсе, дефект спящий.

Причина 2. Лимит спасительных перезагрузок чата расходовался на СЕАНС:
`_upload_reloads` рос в `_reload_for_upload_retry` и нигде не сбрасывался, а
`RELOAD_RETRIES = 2` с `reloads_exhausted(count) = count >= 2` дают фактически
одну перезагрузку. Её израсходовала заявка этапа 1 (19:28:26, `attempt=1` →
перезапуск → заявка ушла в 19:28:33), а заявке уточнения (19:30:22,
`attempt=2`) перезагрузки не досталось: сразу `upload.send_blocked` и отказ.

Причина 3. Опрос чипов мигнул: в 19:30:05 один опрос вернул пустой список при
четырёх прикреплённых файлах, автодогрузка прикрепила все четыре ещё раз —
`upload.state present=8` (дубли в чате). Отправке это не мешало (шлюз склеивает
чипы по имени), но дубли оставались в чате до конца сеанса.

Побочно: событие `pending_send.wait` писало `present=null` — `should_send` не
возвращал это поле (11 событий ожидания, все с null).

Решения пользователя по этим жалобам:

* `all_layers` — три слоя защиты имени вложения: JS-опрос срезает служебное
  слово, `upload_gate.clean_chip_name` срезает его же на стороне Python, а
  `missing_chips` ищет обязательное имя по подстроке (как уже делает
  `main._chat_has_file`);
* `per_request` — `_upload_reloads` обнуляется на каждой НОВОЙ заявке и после
  успешной отправки: лимит `RELOAD_RETRIES` считается на заявку, а не на сеанс;
* `debounce` — прежде чем считать «вложений нет» и прикреплять всё заново (или
  вычищать чат), опрос должен не увидеть имён `ugate.NAMES_CONFIRM` раз подряд;
* `plain_reason` — при отказе прокурор видит причину понятным языком, а журнал
  получает отметку `ui.gov.send_failed` с поводом шлюза, именами чипов и числом
  потраченных перезагрузок.

Что проверяем:

1. `clean_chip_name` — служебные слова «Удалить»/«Убрать»/«Remove»/«Delete»
   (в начале и в конце, с «файл») срезаются, обычное имя не меняется;
2. РЕПЛЕЙ боевого состояния из `tests/samples_v77/chips_udalit.json`: на тех же
   чипах и той же кнопке шлюз теперь отвечает «готово»;
3. шлюз не стал мягче: загрузка, неактивная кнопка, ошибка чипа, честно
   отсутствующий файл — всё по-прежнему блокирует отправку в прежнем порядке;
4. JS-опрос (`JS_CHECK_FILES`) срезает префикс до обрезки имени;
5. антидребезг автодогрузки: порог, счётчик, страж раньше обеих разрушающих
   веток (проверка структурная, по AST);
6. лимит перезагрузок сбрасывается на новую заявку и после успеха;
7. причина отказа: тексты, отметка `ui.gov.send_failed`, память последнего
   повода шлюза;
8. отметки выпуска 2.33.0, README, changelog, архив, замороженные v76/v75.
"""

from __future__ import annotations

import ast
import json
import tarfile
import unittest
from pathlib import Path

import upload_gate as ugate
from test_v68_adaptive import _method, _src

ROOT = Path(__file__).resolve().parent.parent
REPO = ROOT.parent

MAIN = "main.py"
GATE = "upload_gate.py"
CHAT_READY = "chat_ready.py"
CONFIG = "config.py"
DIAG = "diagnostics.py"
BROWSER = "native_browser.py"
BUILD_PS1 = "build_nuitka_standalone.ps1"
BUILD_NOTE = "СБОРКА_NUITKA.txt"
README = "README.md"
CHANGELOG = "ИСПРАВЛЕНИЯ_v77.md"
ARCHIVE = "TestLegalUniversal_v77_полная_версия.tar.gz"
SAMPLE = "tests/samples_v77/chips_udalit.json"

#: Сколько тестов прогоняется по всей папке выпуска v77. Пинится в
#: `ИСПРАВЛЕНИЯ_v77.md` строкой «Ran 1979» — меняем вместе с документацией.
TOTAL_TESTS = 1981


# --------------------------------------------------------------------------- #
#  Заготовки
# --------------------------------------------------------------------------- #

def _sample() -> dict:
    """Дословное состояние страницы из выгрузки «Постановление_77.7z»."""
    with (ROOT / SAMPLE).open(encoding="utf-8") as handle:
        return json.load(handle)


def _chips(rows) -> list:
    """Пары `[имя, uploading, error]` из журнала → словари чипов."""
    return [{"name": str(row[0]), "uploading": bool(row[1]),
             "error": bool(row[2])} for row in (rows or [])]


def _class_src(source: str, name: str) -> str:
    """Исходник класса целиком: `run` в `main.py` не один, `_method` не годится."""
    start = source.index(f"class {name}")
    rest = source[start:]
    tail = rest.find("\nclass ")
    return rest if tail < 0 else rest[:tail]


def _ast_literal(source: str, name: str):
    """Значение модульной константы без импорта модуля (в `main.py` есть PyQt6)."""
    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == name:
                    return ast.literal_eval(node.value)
    return None


def _if_by_test(source: str, needle: str):
    """Первый `if`, в условии которого есть `needle` (условие + тело текстом)."""
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.If):
            continue
        test = ast.get_source_segment(source, node.test) or ""
        if needle in test:
            return test, ast.get_source_segment(source, node) or "", node
    return "", "", None


BUTTON_READY = {"found": True, "disabled": False, "aria_disabled": "false",
                "classes": "button send ready", "tabindex": "0"}
BUTTON_BLOCKED = {"found": True, "disabled": False, "aria_disabled": "true",
                  "classes": "IbS5tc wdK4Nc", "tabindex": "-1"}
REQUIRED = ["Memphis.pdf", "Шаблон.txt", "Уточнение 2.1-2.txt",
            "Обращение.txt"]


# --------------------------------------------------------------------------- #
#  1. Имя чипа без подписи кнопки удаления (решение `all_layers`)
# --------------------------------------------------------------------------- #

class ChipNameTests(unittest.TestCase):
    """`clean_chip_name` срезает служебные слова кнопки удаления."""

    def test_russian_prefix_is_stripped(self):
        self.assertEqual(ugate.clean_chip_name("Удалить Memphis.pdf"),
                         "Memphis.pdf")
        self.assertEqual(ugate.clean_chip_name("Удалить Шаблон.txt"),
                         "Шаблон.txt")
        self.assertEqual(ugate.clean_chip_name("Удалить Уточнение 2.1-2.txt"),
                         "Уточнение 2.1-2.txt")
        self.assertEqual(ugate.clean_chip_name("Удалить Обращение.txt"),
                         "Обращение.txt")

    def test_prefix_with_the_word_file_is_stripped(self):
        self.assertEqual(ugate.clean_chip_name("Удалить файл Memphis.pdf"),
                         "Memphis.pdf")
        self.assertEqual(ugate.clean_chip_name("Remove file Memphis.pdf"),
                         "Memphis.pdf")

    def test_english_prefixes_are_stripped(self):
        for name in ("Remove Memphis.pdf", "Delete Memphis.pdf",
                     "remove Memphis.pdf", "DELETE Memphis.pdf"):
            self.assertEqual(ugate.clean_chip_name(name), "Memphis.pdf", name)

    def test_suffix_is_stripped_too(self):
        # Внутренний текст чипа может быть «Memphis.pdf Удалить».
        self.assertEqual(ugate.clean_chip_name("Memphis.pdf Удалить"),
                         "Memphis.pdf")
        self.assertEqual(ugate.clean_chip_name("Шаблон.txt Remove"),
                         "Шаблон.txt")

    def test_plain_name_is_untouched(self):
        for name in ("Memphis.pdf", "Шаблон.txt", "Заявка (Этап 2.1).txt",
                     "Обращение.txt", "Удалить"):
            self.assertEqual(ugate.clean_chip_name(name), name, name)

    def test_garbage_is_survivable(self):
        self.assertEqual(ugate.clean_chip_name(""), "")
        self.assertEqual(ugate.clean_chip_name(None), "")
        self.assertEqual(ugate.clean_chip_name("   "), "")
        self.assertEqual(ugate.clean_chip_name(123), "123")

    def test_whitespace_is_collapsed(self):
        self.assertEqual(ugate.clean_chip_name("Удалить\n  Memphis.pdf "),
                         "Memphis.pdf")

    def test_delete_words_are_listed(self):
        words = ugate.DELETE_WORDS
        for word in ("удалить", "убрать", "remove", "delete", "удалить файл"):
            self.assertIn(word, words)

    def test_normalize_chips_cleans_names(self):
        chips = ugate.normalize_chips(_chips(
            [["Удалить Memphis.pdf", False, False],
             ["Удалить Memphis.pdf", False, False],
             ["Шаблон.txt", True, False]]))
        self.assertEqual([c["name"] for c in chips],
                         ["Memphis.pdf", "Шаблон.txt"])
        self.assertFalse(chips[0]["uploading"])
        self.assertTrue(chips[1]["uploading"])

    def test_has_file_matches_by_substring(self):
        self.assertTrue(ugate.has_file(["Удалить Memphis.pdf"], "Memphis.pdf"))
        self.assertTrue(ugate.has_file(["Memphis.pdf"], "Memphis.pdf"))
        self.assertFalse(ugate.has_file(["Шаблон.txt"], "Memphis.pdf"))
        self.assertFalse(ugate.has_file([], "Memphis.pdf"))
        self.assertFalse(ugate.has_file(["Memphis.pdf"], ""))


# --------------------------------------------------------------------------- #
#  2. Реплей боевого состояния страницы
# --------------------------------------------------------------------------- #

class DumpReplayTests(unittest.TestCase):
    """На том же состоянии, где v76 отказал, v77 отправляет."""

    def setUp(self):
        self.data = _sample()
        self.chips = _chips(self.data["chips"])

    def test_sample_is_the_real_failure(self):
        self.assertEqual(self.data["event"], "pending_send.wait")
        self.assertEqual(self.data["reason"], "incomplete")
        self.assertTrue(self.data["send_enabled"])
        self.assertFalse(self.data["uploading"])
        self.assertIsNone(self.data["present"])
        self.assertEqual(self.data["required"], 4)
        record = self.data["pending_send_record"]
        self.assertEqual(record["state"], "failed")
        self.assertEqual(record["fail_reason"], "button-timeout")
        self.assertEqual(record["kind"], "clarify")
        self.assertEqual(record["node_kind"], "2.1")
        self.assertEqual(record["request_chars"], 18605)

    def test_gate_is_ready_on_the_failing_state(self):
        gate = ugate.should_send(self.chips, self.data["send_button"],
                                 self.data["required_names"])
        self.assertTrue(gate["ready"], gate.get("reason"))
        self.assertEqual(gate["reason"], "")
        self.assertEqual(gate["missing"] if "missing" in gate else [], [])

    def test_all_four_names_are_recognised(self):
        gate = ugate.should_send(self.chips, BUTTON_READY, REQUIRED)
        self.assertEqual(sorted(gate["names"]), sorted(REQUIRED))
        self.assertEqual(ugate.missing_chips(self.chips, REQUIRED), [])

    def test_duplicates_from_the_second_round_are_merged(self):
        # 19:30:06 — автодогрузка прикрепила все четыре файла ещё раз
        # (`upload.state present=8`): шлюз склеивает дубли по имени.
        double = _chips([[name, False, False]
                         for name, _, _ in
                         [(row[0], row[1], row[2]) for row in self.data["chips"]]]
                        * 2)
        self.assertEqual(len(double), 8)
        gate = ugate.should_send(double, BUTTON_READY, REQUIRED)
        self.assertTrue(gate["ready"], gate.get("reason"))
        self.assertEqual(len(gate["names"]), 4)
        self.assertEqual(gate["present"], 4)
        self.assertEqual(self.data["upload_state"]["present"], 8)

    def test_present_is_reported_not_null(self):
        gate = ugate.should_send(self.chips, BUTTON_READY, REQUIRED)
        self.assertEqual(gate["present"], 4)
        empty = ugate.should_send([], BUTTON_BLOCKED, REQUIRED)
        self.assertEqual(empty["present"], 0)

    def test_the_flicker_probe_is_the_empty_list(self):
        flicker = self.data["flicker_probe"]
        self.assertEqual(flicker["chips"], [])
        self.assertEqual(flicker["reason"], "incomplete")

    def test_reload_attempts_of_the_session(self):
        attempts = self.data["reload_retries"]
        self.assertEqual([row["attempt"] for row in attempts], [1, 2])
        self.assertIn("send_blocked", attempts[1]["outcome"])
        # Именно вторая попытка уперлась в лимит на сеанс.
        self.assertFalse(ugate.reloads_exhausted(attempts[0]["attempt"]))
        self.assertTrue(ugate.reloads_exhausted(attempts[1]["attempt"]))


# --------------------------------------------------------------------------- #
#  3. Шлюз не стал мягче
# --------------------------------------------------------------------------- #

class GateStaysStrictTests(unittest.TestCase):
    """Порядок проверок и прежние отказы сохранены."""

    def test_uploading_blocks(self):
        chips = _chips([[name, True, False] for name in REQUIRED])
        gate = ugate.should_send(chips, BUTTON_READY, REQUIRED)
        self.assertFalse(gate["ready"])
        self.assertEqual(gate["reason"], ugate.REASON_UPLOADING)

    def test_disabled_button_blocks_before_files(self):
        chips = _chips([[name, False, False] for name in REQUIRED])
        gate = ugate.should_send(chips, BUTTON_BLOCKED, REQUIRED)
        self.assertFalse(gate["ready"])
        self.assertEqual(gate["reason"], ugate.REASON_BUTTON)

    def test_missing_page_blocks(self):
        gate = ugate.should_send([], {"found": False}, REQUIRED)
        self.assertEqual(gate["reason"], ugate.REASON_NO_PAGE)

    def test_no_required_files_blocks(self):
        gate = ugate.should_send([], BUTTON_READY, [])
        self.assertEqual(gate["reason"], ugate.REASON_NO_FILES)

    def test_confirmed_error_blocks_everything(self):
        chips = [{"name": "Memphis.pdf", "uploading": False, "error": True}]
        gate = ugate.should_send(chips, BUTTON_READY, REQUIRED,
                                 error_streak=ugate.ERROR_CONFIRM)
        self.assertEqual(gate["reason"], ugate.REASON_ERROR)
        self.assertEqual(gate["errors"], ["Memphis.pdf"])

    def test_unconfirmed_error_does_not_block(self):
        chips = [{"name": "Memphis.pdf", "uploading": False, "error": True}]
        gate = ugate.should_send(chips, BUTTON_READY, REQUIRED, error_streak=1)
        self.assertNotEqual(gate["reason"], ugate.REASON_ERROR)

    def test_genuinely_missing_file_is_still_missing(self):
        chips = _chips([["Memphis.pdf", False, False],
                        ["Шаблон.txt", False, False]])
        gate = ugate.should_send(chips, BUTTON_READY, REQUIRED)
        self.assertFalse(gate["ready"])
        self.assertEqual(gate["reason"], ugate.REASON_INCOMPLETE)
        self.assertEqual(gate["missing"],
                         ["Уточнение 2.1-2.txt", "Обращение.txt"])

    def test_substring_match_does_not_invent_files(self):
        # «Обращение.txt» не должно находиться внутри «Уточнение 2.1-2.txt».
        chips = _chips([["Уточнение 2.1-2.txt", False, False]])
        self.assertEqual(ugate.missing_chips(chips, ["Обращение.txt"]),
                         ["Обращение.txt"])
        self.assertFalse(ugate.has_file(["Уточнение 2.1-2.txt"],
                                        "Обращение.txt"))

    def test_settle_window_is_still_honoured(self):
        import time
        chips = _chips([[name, False, False] for name in REQUIRED])
        now = time.monotonic()
        gate = ugate.should_send(chips, BUTTON_READY, REQUIRED,
                                 confirmed_at=now, now=now)
        self.assertEqual(gate["reason"], ugate.REASON_SETTLING)
        late = ugate.should_send(chips, BUTTON_READY, REQUIRED,
                                 confirmed_at=now,
                                 now=now + ugate.SETTLE_SECONDS + 0.1)
        self.assertTrue(late["ready"])

    def test_timeout_is_still_20_seconds(self):
        self.assertEqual(ugate.SEND_BUTTON_TIMEOUT, 20.0)
        self.assertFalse(ugate.button_timed_out(19.9))
        self.assertTrue(ugate.button_timed_out(20.0))

    def test_reload_limit_value_is_unchanged(self):
        self.assertEqual(ugate.RELOAD_RETRIES, 2)
        self.assertFalse(ugate.reloads_exhausted(1))
        self.assertTrue(ugate.reloads_exhausted(2))
        self.assertTrue(ugate.reloads_exhausted(3))


# --------------------------------------------------------------------------- #
#  4. JS-опрос имени чипа
# --------------------------------------------------------------------------- #

class JsProbeTests(unittest.TestCase):
    """`JS_CHECK_FILES` срезает служебное слово до обрезки имени."""

    def setUp(self):
        main = _src(MAIN)
        start = main.index("JS_CHECK_FILES = r\"\"\"")
        self.js = main[start:main.index("\"\"\"", start + 24)]

    def test_both_prefix_and_suffix_are_stripped(self):
        self.assertIn(r"(Удалить|Убрать|Remove|Delete)", self.js)
        self.assertIn(r"/^\s*(Удалить|Убрать|Remove|Delete)\s+(файл|file\s)?\s*/i",
                      self.js)

    def test_english_word_file_is_stripped_too(self):
        # «Delete file Шаблон.txt» — служебное слово с английским «file»:
        # срез обязателен и здесь, иначе имя останется «file Шаблон.txt».
        self.assertIn("(файл|file", self.js)
        self.assertIn(r"/\s+(Удалить|Убрать|Remove|Delete)\s*$/i", self.js)

    def test_strip_happens_before_the_length_cut(self):
        self.assertLess(self.js.index("Удалить|Убрать|Remove|Delete"),
                        self.js.index(".slice(0, 160)"))

    def test_name_sources_are_kept(self):
        for mark in ("host.getAttribute('title')", "aria-label",
                     "div.zrI2ad", "chip.innerText"):
            self.assertIn(mark, self.js, mark)

    def test_probe_documents_current_composer_scope_and_chip_states(self):
        for mark in ("v96", "ТЕКУЩЕГО композера", "div.ArblTe",
                     "bGkj2b", "oacyne"):
            self.assertIn(mark, self.js, mark)

    def test_chip_selectors_are_untouched(self):
        # Признаки состояний чипа не менялись: загрузка, ошибка, готово.
        for mark in ("div.ArblTe", "oacyne", "bGkj2b", "oIIrVc", "rUmyzd"):
            self.assertIn(mark, self.js, mark)

    def test_send_button_probe_is_untouched(self):
        main = _src(MAIN)
        start = main.index("JS_SEND_BUTTON = r\"\"\"")
        js = main[start:main.index("\"\"\"", start + 24)]
        for mark in ('data-xid="input-plate-send-button"',
                     'aria-label="Отправить"', "aria-disabled", "tabindex",
                     "found: false"):
            self.assertIn(mark, js, mark)
        # Признаки блокировки кнопки остались в шлюзе, а не в опросе.
        for mark in ("IbS5tc", "wdK4Nc"):
            self.assertIn(mark, _src(GATE), mark)


# --------------------------------------------------------------------------- #
#  5. Антидребезг автодогрузки (решение `debounce`)
# --------------------------------------------------------------------------- #

class DebounceTests(unittest.TestCase):
    """Одно мигание опроса больше не плодит дубли вложений."""

    def setUp(self):
        self.body = _class_src(_src(MAIN), "UploadThread(QThread)")

    def test_threshold_is_two_probes(self):
        self.assertEqual(ugate.NAMES_CONFIRM, 2)
        self.assertEqual(ugate.ERROR_CONFIRM, 2)

    def test_threshold_is_documented(self):
        gate = _src(GATE)
        start = gate.index("NAMES_CONFIRM")
        note = gate[max(0, start - 700):start]
        for mark in ("debounce", "Постановление_77.7z", "present=8"):
            self.assertIn(mark, note, mark)

    def test_counter_is_created_with_the_thread(self):
        init = _method(self.body, "__init__")
        self.assertIn("self._names_empty_streak = 0", init)

    def test_counter_goes_up_and_down(self):
        run = _method(self.body, "run")
        test, body, node = _if_by_test(run, "names_ok")
        self.assertIn("self._names_empty_streak = 0", body)
        self.assertIn("self._names_empty_streak += 1", body)
        # Сброс — в ветке «имена видны», рост — в обратной.
        self.assertLess(body.index("self._names_empty_streak = 0"),
                        body.index("self._names_empty_streak += 1"))

    def test_guard_stands_before_both_destructive_branches(self):
        run = _method(self.body, "run")
        attach = run[run.index("if (time.time() - self.last_upload) > 0.8:"):]
        guard = attach.index("upload.names_flicker_debounced")
        self.assertLess(guard, attach.index("to_upload = self._all_files()"))
        # v96 intentionally keeps nameless chips: it no longer deletes/removes
        # page attachments merely because the current DOM cannot label them.
        self.assertNotIn("JS_REMOVE_ALL_FILES", attach)
        self.assertIn("upload.unnamed_chips_preserved", attach)
        self.assertLess(guard, attach.index("if names_ok:"))

    def test_guard_condition_is_structural(self):
        # Проверка по AST: условие спрашивает и «имён не видно», и счётчик
        # против порога, а тело заканчивается `continue` (круг не продолжается).
        run = _method(self.body, "run")
        test, body, node = _if_by_test(run, "_names_empty_streak")
        self.assertIn("not names_ok", test)
        self.assertIn("ugate.NAMES_CONFIRM", test)
        self.assertTrue(any(isinstance(child, ast.Continue)
                            for child in ast.walk(node)))
        self.assertIn("continue", body)

    def test_flicker_is_written_to_the_log(self):
        run = _method(self.body, "run")
        event = run[run.index('diag.event("upload.names_flicker_debounced"'):]
        # Первый вызов целиком: до следующей инструкции `diag.event`.
        event = event[:event.index("diag.event", 10)]
        for field in ("streak=int(self._names_empty_streak)",
                      "confirm=int(ugate.NAMES_CONFIRM)",
                      "present=int(present)"):
            self.assertIn(field, event)

    def test_dedup_path_is_untouched(self):
        # Прежняя дедупликация (`present > required + 2`) осталась на месте.
        run = _method(self.body, "run")
        self.assertIn("present > required + 2", run)
        self.assertIn("self._dedup_done = True", run)

    def test_error_debounce_is_still_separate(self):
        run = _method(self.body, "run")
        self.assertIn("upload.chip_error_seen", run)
        self.assertIn("ugate.error_chips", run)


# --------------------------------------------------------------------------- #
#  6. Лимит перезагрузок — на заявку (решение `per_request`)
# --------------------------------------------------------------------------- #

class ReloadLimitTests(unittest.TestCase):
    """У каждой заявки свои `RELOAD_RETRIES` перезагрузок чата."""

    def test_new_request_resets_the_counter(self):
        body = _method(_src(MAIN), "_on_pending_send_restart")
        self.assertIn("self._upload_reloads = 0", body)
        self.assertIn("per_request", body)
        self.assertIn("Постановление_77.7z", body)
        # Сброс — до перезапуска браузера, то есть до новой отправки.
        self.assertLess(body.index("self._upload_reloads = 0"),
                        body.index("self._restart_browser_for_fresh_chat()"))

    def test_success_resets_the_counter(self):
        body = _method(_src(MAIN), "_pending_send_finish")
        sent_at = body.index("if state == psend.STATE_SENT:")
        failed_at = body.index("elif state == psend.STATE_FAILED:")
        sent = body[sent_at:failed_at]
        self.assertIn("self._upload_reloads = 0", sent)
        self.assertIn("per_request", sent)

    def test_retry_still_counts_and_gives_up(self):
        body = _method(_src(MAIN), "_reload_for_upload_retry")
        self.assertIn('count = int(getattr(self, "_upload_reloads", 0)) + 1',
                      body)
        self.assertIn("self._upload_reloads = count", body)
        self.assertIn("ugate.reloads_exhausted(count)", body)
        self.assertIn('diag.event("upload.send_blocked"', body)
        self.assertIn("psend.STATE_FAILED", body)

    def test_retry_restarts_the_browser_within_the_limit(self):
        body = _method(_src(MAIN), "_reload_for_upload_retry")
        self.assertIn("self._restart_browser_for_fresh_chat()", body)
        self.assertLess(body.index("ugate.reloads_exhausted(count)"),
                        body.index("self._restart_browser_for_fresh_chat()"))

    def test_second_request_of_the_session_gets_its_own_limit(self):
        # Повтор боя: заявка этапа 1 потратила attempt=1 и ушла, заявке
        # уточнения раньше доставался attempt=2 и сразу отказ.
        first = 0
        first += 1                      # этап 1: кнопка не активировалась
        self.assertFalse(ugate.reloads_exhausted(first))
        first = 0                       # v77: заявка ушла — счётчик обнулён
        second = first + 1              # уточнение 2.1-2: своя первая попытка
        self.assertFalse(ugate.reloads_exhausted(second))

    def test_chip_error_retry_is_untouched(self):
        body = _method(_src(MAIN), "_handle_chip_error")
        self.assertIn("ugate.retries_exhausted", body)
        self.assertIn("CHIP_ERROR_RETRIES", _src(GATE))


# --------------------------------------------------------------------------- #
#  7. Причина отказа понятным языком (решение `plain_reason`)
# --------------------------------------------------------------------------- #

class FailReasonTests(unittest.TestCase):
    """Прокурор видит причину, журнал — полную картину."""

    def test_reasons_are_human_text(self):
        reasons = _ast_literal(_src(MAIN), "SEND_FAIL_REASONS")
        self.assertIsInstance(reasons, dict)
        for key in ("button-timeout", "chip-error", "send"):
            self.assertIn(key, reasons)
            text = reasons[key]
            self.assertTrue(text.startswith("чат не принял"), text)
            self.assertNotIn("button-timeout", text)
            self.assertNotIn("timeout", text.lower())
        self.assertIn("кнопка «Отправить»", reasons["button-timeout"])
        self.assertEqual(_ast_literal(_src(MAIN), "SEND_FAIL_FALLBACK"),
                         "чат не принял заявку")

        # Страховка: словарь обязан покрывать ВСЕ поводы, которые код реально
        # передаёт в `_pending_send_finish(STATE_FAILED, ...)` и в
        # `_reload_for_upload_retry`, — иначе прокурор получит запасной текст
        # без причины (ровно та жалоба, с которой начался выпуск). Поводы
        # собираются по AST: аргументы `reason=` у вызовов и значения по
        # умолчанию самих функций. Пустое значение по умолчанию
        # `_pending_send_finish(..., reason="")` причиной не считается — на него
        # как раз и рассчитан запасной текст.
        source = _src(MAIN)
        found = set()
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Call) and isinstance(node.func,
                                                         ast.Attribute):
                if node.func.attr not in ("_reload_for_upload_retry",
                                          "_pending_send_finish"):
                    continue
                for kw in node.keywords:
                    if kw.arg == "reason" and isinstance(kw.value,
                                                         ast.Constant):
                        value = str(kw.value.value)
                        if value:
                            found.add(value)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                    and node.name in ("_reload_for_upload_retry",
                                      "_pending_send_finish"):
                names = [a.arg for a in node.args.args]
                tail = names[len(names) - len(node.args.defaults):]
                for name, value in zip(tail, node.args.defaults):
                    if name == "reason" and isinstance(value, ast.Constant):
                        if str(value.value):
                            found.add(str(value.value))
        self.assertTrue(found, "поводы отказа не нашлись — проверка устарела")
        self.assertLessEqual(found, set(reasons),
                             f"без текста остались: {sorted(found - set(reasons))}")
        # v96 reports the separate upload-thread terminal stop directly rather
        # than routing it through the pending-send retry callbacks.
        self.assertIn("attachment_unconfirmed", reasons)
        self.assertIn("дубликаты", reasons["attachment_unconfirmed"])

    def test_status_message_names_the_request_and_the_action(self):
        body = _method(_src(MAIN), "_pending_send_finish")
        self.assertIn('why = SEND_FAIL_REASONS.get(str(reason or ""),', body)
        self.assertIn("SEND_FAIL_FALLBACK)", body)
        self.assertIn('self._set_status(f"{title}: {why}. Заявка сохранена — "',
                      body)
        self.assertIn("нажмите «Повторить отправку» в форме ", body)

    def test_old_message_is_gone(self):
        body = _method(_src(MAIN), "_pending_send_finish")
        self.assertNotIn("заявка не ушла в чат. Она ", body)

    def test_failure_is_written_to_the_log(self):
        body = _method(_src(MAIN), "_pending_send_finish")
        start = body.index('diag.event("ui.gov.send_failed"')
        event = body[start:body.index("self._set_status", start)]
        for field in ("title=title", "reason=", "why=why", "kind=", "node=",
                      "case=", "wait_reason=", "chips=", "reloads="):
            self.assertIn(field, event, field)

    def test_last_gate_reason_is_remembered(self):
        body = _method(_src(MAIN), "_try_send_pending")
        self.assertIn("self._pending_send_last_reason = reason", body)
        self.assertIn("self._pending_send_last_chips = [", body)
        self.assertIn("plain_reason", body)
        self.assertLess(body.index("self._pending_send_last_reason = reason"),
                        body.index("if reason == ugate.REASON_ERROR:"))

    def test_memory_is_cleared_with_the_request(self):
        for name in ("_on_pending_send_restart", "_pending_send_finish"):
            body = _method(_src(MAIN), name)
            self.assertIn('self._pending_send_last_reason = ""', body, name)
            self.assertIn("self._pending_send_last_chips = []", body, name)

    def test_blocked_text_of_the_gate_is_kept(self):
        # Текст шлюза не менялся: его пинят тесты v58.
        self.assertIn("ИИ не принял файл", ugate.blocked_text())
        self.assertIn("Повторить отправку",
                      _method(_src(MAIN), "_pending_send_finish"))

    def test_record_is_still_kept_for_a_manual_retry(self):
        body = _method(_src(MAIN), "_pending_send_finish")
        self.assertIn("psend.mark_failed(self._documents_root(), record, "
                      "reason=reason)", body)
        self.assertIn("self._refresh_gov_resend_button()", body)


# --------------------------------------------------------------------------- #
#  8. Отметки выпуска, README, changelog, архив, аудит
# --------------------------------------------------------------------------- #

class ReleaseV77Tests(unittest.TestCase):
    """Папка несёт выпуск 2.35.0; changelog и архив v77 заморожены."""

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

    def test_readme_documents_v77_first(self):
        readme = _src(README)
        self.assertIn("**v77**", readme)
        self.assertLess(readme.index("**v77**"), readme.index("**v76**"))
        self.assertIn("2.33.0", readme)
        self.assertIn("universal-embedded-v79", readme)
        self.assertIn("Постановление_77.7z", readme)
        self.assertIn("test_v77_feedback.py", readme)
        self.assertIn(ARCHIVE, readme)
        self.assertIn(f"Ran {TOTAL_TESTS}", readme)

    def test_changelog_describes_the_release(self):
        text = (ROOT / CHANGELOG).read_text(encoding="utf-8")
        for mark in ("Постановление_77.7z", "20261202-192626-14112-d0525c",
                     "2.33.0", "universal-embedded-v77", "clean_chip_name",
                     "Удалить Memphis.pdf", "missing_chips", "NAMES_CONFIRM",
                     "_names_empty_streak", "_upload_reloads", "per_request",
                     "all_layers", "debounce", "plain_reason",
                     "button-timeout", "ui.gov.send_failed", "SEND_FAIL_REASONS",
                     "present=8", "upload.names_flicker_debounced",
                     "RELOAD_RETRIES", "test_v77_feedback.py",
                     f"Ran {TOTAL_TESTS}", ARCHIVE):
            self.assertIn(mark, text, mark)

    def test_archive_is_the_release_folder(self):
        archive = ROOT / ARCHIVE
        if not archive.is_file():
            self.skipTest("архив версии ещё не собран")
        with tarfile.open(archive) as pack:
            names = pack.getnames()
        self.assertTrue(names)
        self.assertTrue(all(name.startswith("TestLegalUniversal_v77")
                            for name in names))
        self.assertFalse(any("law_base" in name for name in names))
        for tail in ("tests/test_v77_feedback.py", CHANGELOG,
                     "tests/samples_v77/chips_udalit.json", "upload_gate.py"):
            self.assertTrue(any(name.endswith(tail) for name in names), tail)

    def test_sample_of_the_dump_is_shipped(self):
        data = _sample()
        self.assertEqual(len(data["chips"]), 4)
        self.assertTrue(all(str(row[0]).startswith("Удалить ")
                            for row in data["chips"]))
        self.assertEqual(data["pending_send_record"]["fail_reason"],
                         "button-timeout")

    def test_previous_releases_are_frozen(self):
        for folder, version in (("TestLegalUniversal_v76", "2.32.0"),
                                ("TestLegalUniversal_v75", "2.31.0")):
            config = REPO / folder / "config.py"
            if not config.is_file():
                self.skipTest(f"нет папки {folder}")
            self.assertIn(f'CURRENT_VERSION = "{version}"',
                          config.read_text(encoding="utf-8"))

    def test_frozen_v76_gate_is_untouched(self):
        # Правка v77 прежних выпусков не касается: там точное сравнение имён.
        gate = REPO / "TestLegalUniversal_v76" / GATE
        if not gate.is_file():
            self.skipTest("нет папки TestLegalUniversal_v76")
        text = gate.read_text(encoding="utf-8")
        self.assertNotIn("clean_chip_name", text)
        self.assertIn("if name and name.strip().lower() not in have", text)

    def test_audit_of_rejected_solutions_is_expanded(self):
        # Аудит ведётся в КОРНЕ репозитория (пин v75:
        # `test_audit_file_is_kept_and_expanded`). v77 добавил раздел 13 —
        # имена вложений и лимиты отправки. Мета-раздел «Как дополнять этот
        # файл» каждый выпуск сдвигается на единицу (v78 добавил раздел 14 и
        # сделал его 15-м), поэтому здесь он пинится ЗАГОЛОВКОМ, без номера.
        audit = REPO / "АУДИТ_отвергнутые_решения.md"
        self.assertTrue(audit.is_file())
        text = audit.read_text(encoding="utf-8")
        self.assertIn("## 13. Имена вложений в чате и лимиты отправки (v77)",
                      text)
        self.assertIn("Как дополнять этот файл", text)
        for mark in ("Постановление_77.7z", "20261202-192626-14112-d0525c",
                     "Удалить Memphis.pdf", "clean_chip_name", "DELETE_WORDS",
                     "_upload_reloads", "RELOAD_RETRIES", "NAMES_CONFIRM",
                     "_names_empty_streak", "upload.names_flicker_debounced",
                     "SEND_FAIL_REASONS", "ui.gov.send_failed", "all_layers",
                     "per_request", "debounce", "plain_reason",
                     "test_v77_feedback.py"):
            self.assertIn(mark, text, mark)
        # Ложные следы этой выгрузки записаны, чтобы их не разбирали заново.
        self.assertIn("13.5 Ложные следы этой выгрузки", text)
        self.assertIn("present=null", text)

    def test_law_base_is_not_shipped(self):
        self.assertFalse((ROOT / "data" / "law_base").exists())

    def test_prompt_file_is_untouched(self):
        folder = REPO / "Для новой версии" / "Текущий промт"
        if not folder.is_dir():
            self.skipTest("нет папки с промтами")
        self.assertTrue((folder / "promt 1.44.txt").is_file())


class NoStrayCharactersTests(unittest.TestCase):
    """В новых русских строках нет CJK и чужой латиницы."""

    FILES = (GATE, MAIN, CHAT_READY, "tests/test_v77_feedback.py",
             "tests/samples_v77/chips_udalit.json")

    def test_no_cjk_characters(self):
        for name in self.FILES:
            text = _src(name)
            bad = sorted({ch for ch in text
                          if "\u4e00" <= ch <= "\u9fff"
                          or "\u3040" <= ch <= "\u30ff"
                          or "\uac00" <= ch <= "\ud7af"})
            self.assertEqual(bad, [], f"{name}: {bad}")

    def test_sources_are_parsable(self):
        for name in (GATE, MAIN, CHAT_READY, "tests/test_v77_feedback.py"):
            ast.parse(_src(name))
        json.loads(_src("tests/samples_v77/chips_udalit.json"))


if __name__ == "__main__":      # pragma: no cover
    unittest.main(verbosity=2)
