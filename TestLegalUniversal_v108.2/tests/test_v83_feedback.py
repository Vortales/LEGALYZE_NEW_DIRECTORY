"""tests/test_v83_feedback.py — пины выпуска v83 («Обратная связь.docx»).

ТЗ — выгрузка `Запрос/Постановление_83.7z`, файл «Обратная связь.docx»
(4 пункта), решения пользователя приняты в двух раундах уточнений:

* пункт 1 — ведомство FIB в шапке «Постановление FIB-ID-N»:
  «FEDERAL INVESTIGATION BUREAU» вместо «DEPARTMENT OF JUSTICE»
  (`fib_vedomstvo`, `fib_doj`, `fib_guard`);
* пункт 1 (продолжение) — реквизиты «Ведомство» и «Подразделение» форма
  подставляет из профиля, а любые профильные и пользовательские значения
  теперь защищены от подмены ответа ИИ (уточнение v104);
* пункт 2 — материал надзорного режима уходил в папку функции «Рассмотреть
  Обращение»: режим окна фиксируется в записи отложенной отправки, а разбор
  ответа берёт хранилище дел СВОЕГО режима (`decree_answer_mode`);
* пункт 3 — надпись «обратная связь ds@insideofdead» ровно посередине
  свободного промежутка между «Готов к работе» и «промт: …»
  (`feedback_center_gap`);
* пункт 4 — краткий анализ «IB | Intelligence Branch» под будущую функцию
  «Постановление IB»: документ `АНАЛИЗ_IB.md`, код функции НЕ пишется
  (`ib_analysis_doc`);
* промт — выпущен `promt 1.48.txt` (копия 1.47 + блок v83), прежние промты не
  тронуты (`promt_148_full`);
* дата выпуска — 08.12.2026, срок тестовой версии до 07.01.2027
  (`release_date_1208`).

PyQt6 в окружении нет, поэтому GUI-проверки ведутся по исходнику
(`ast.parse` + поиск по тексту), а поведенческие — по чистым функциям
`postanovlenie_data`, `gov_case`, `gov_modes`, `doc_layout`, `pending_send` и
`trial_gate`.
"""
import ast
import pathlib
import re
import tarfile
import tempfile
import unittest
from datetime import date, datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
REPO = ROOT.parent
PROMPTS = REPO / "Для новой версии" / "Текущий промт"

import config  # noqa: E402
import doc_layout as dl  # noqa: E402
import gov_case as gcase  # noqa: E402
import gov_modes as gmodes  # noqa: E402
import ogp_chain as ochain  # noqa: E402
import ogp_stages as stages  # noqa: E402
import pending_send as psend  # noqa: E402
import postanovlenie_data as pdoc  # noqa: E402
import trial_gate  # noqa: E402


def _src(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def _func(source: str, name: str) -> str:
    """Текст функции верхнего уровня по имени."""
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                and node.name == name:
            return ast.get_source_segment(source, node) or ""
    raise AssertionError(f"функция {name} не найдена")


def _method(filename: str, cls_name: str, name: str) -> str:
    source = _src(filename)
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ClassDef) and node.name == cls_name:
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                        and item.name == name:
                    return ast.get_source_segment(source, item) or ""
    raise AssertionError(f"метод {cls_name}.{name} не найден в {filename}")


def _assign(source: str, name: str) -> str:
    """Текст присваивания верхнего уровня (без предшествующих комментариев)."""
    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == name:
                    return ast.get_source_segment(source, node) or ""
    raise AssertionError(f"присваивание {name} не найдено")


def _prompt(name: str) -> str:
    path = PROMPTS / name
    if not path.exists():
        raise AssertionError(f"нет файла {path}")
    return path.read_text(encoding="utf-8")


# --------------------------------------------------------------------------- #
#  Отметки выпуска
# --------------------------------------------------------------------------- #

class ReleaseMarksTests(unittest.TestCase):
    """2.42.0 / 08.12.2026 / `universal-embedded-v88` — во всех пяти местах."""

    def test_version_and_dates_in_config(self):
        self.assertEqual(config.CURRENT_VERSION, "2.48.0")
        self.assertEqual(config.RELEASE_DATE, "2026-12-13")
        self.assertEqual(config.TRIAL_DAYS, 30)

    def test_release_revision(self):
        self.assertIn("universal-embedded-v92", _src("diagnostics.py"))
        self.assertIn('release="universal-embedded-v92"',
                      _src("native_browser.py"))
        self.assertNotIn("universal-embedded-v82", _src("diagnostics.py"))
        self.assertNotIn("universal-embedded-v82", _src("native_browser.py"))

    def test_build_scripts(self):
        script = _src("build_nuitka_standalone.ps1")
        self.assertIn('"--file-version=2.48.0.0"', script)
        self.assertIn('"--product-version=2.48.0.0"', script)
        build = _src("СБОРКА_NUITKA.txt")
        self.assertIn("2.48.0.0", build)
        self.assertIn("TestLegalUniversal_v92", build)
        # отметка выпуска в тексте сборочной записки поднимается с папкой (v85)
        # Пин переписан в v92: отметка выпуска в записке сборки
        # поднимается вместе с папкой — теперь это v92.
        self.assertIn("(v92)", build)

    def test_previous_release_stays_frozen(self):
        old = REPO / "TestLegalUniversal_v82" / "config.py"
        if not old.exists():
            self.skipTest("папка прежнего выпуска не найдена рядом")
        text = old.read_text(encoding="utf-8")
        self.assertIn('CURRENT_VERSION = "2.38.0"', text)
        self.assertIn('RELEASE_DATE = "2026-12-07"', text)

    def test_readme_block_order(self):
        text = _src("README.md")
        self.assertIn("v83", text)
        self.assertLess(text.index("v83"), text.index("**v82**"))
        self.assertIn("2.42.0", text)

    def test_fixes_document_exists(self):
        path = ROOT / "ИСПРАВЛЕНИЯ_v83.md"
        self.assertTrue(path.exists(), "нет ИСПРАВЛЕНИЯ_v83.md")
        text = path.read_text(encoding="utf-8")
        for mark in ("Пункт 1", "Пункт 2", "Пункт 3", "Пункт 4",
                     "Пункт 5", "FEDERAL INVESTIGATION BUREAU",
                     "promt 1.48.txt"):
            self.assertIn(mark, text)


    def test_readme_carries_the_run_count_and_the_archive(self):
        text = _src("README.md")
        # Счётчик поднят пунктом 5 «Дополнение.txt»: 2444 → 2489 (+45 пинов).
        self.assertIn("Ran 2489", text)
        self.assertIn("TestLegalUniversal_v92_полная_версия.tar.gz", text)
        self.assertIn("АНАЛИЗ_IB.md", text)
        self.assertIn("ИСПРАВЛЕНИЯ_v83.md", text)
        self.assertIn("ЛОГИКА_НАДЗОРНОГО_РЕЖИМА.md", text)

    def test_release_archive_lies_in_the_answer_folder(self):
        # Правило v82 п.9 (`request_answer_folders`): архив программы — в
        # «Ответ», прежний архив удаляется. С v85 правило дополнено
        # (`docs_plus_promt`): рядом лежит Общий архив материала.
        archive = REPO / "Ответ" / \
            "TestLegalUniversal_v92_полная_версия.tar.gz"
        if not archive.is_file():
            self.skipTest("архив выпуска ещё не собран")
        with tarfile.open(archive) as pack:
            names = pack.getnames()
        prefix = "TestLegalUniversal_v92/"
        self.assertTrue(any(name.startswith(prefix) for name in names))
        self.assertFalse(any("data/law_base" in name for name in names))
        for required in ("АНАЛИЗ_IB.md", "ИСПРАВЛЕНИЯ_v83.md",
                         "ЛОГИКА_НАДЗОРНОГО_РЕЖИМА.md", "README.md",
                         "tests/test_v83_feedback.py"):
            self.assertIn(prefix + required, names)
        old = REPO / "Ответ" / "TestLegalUniversal_v82_полная_версия.tar.gz"
        self.assertFalse(old.exists(), "папка «Ответ» не очищена от архива v82")


class TrialTermTests(unittest.TestCase):
    """Срок тестовой версии считается от новой даты выпуска."""

    # Пин переписан в v89, поднят в v92: выпуск 13.12.2026 (2.48.0), срок до
    # 12.01.2027.
    RELEASE = date(2026, 12, 13)

    def test_expiry_moves_with_the_release(self):
        self.assertEqual(trial_gate.expiry_date(self.RELEASE, 30),
                         date(2027, 1, 12))
        self.assertEqual(trial_gate.parse_release_date(config.RELEASE_DATE),
                         self.RELEASE)

    def test_last_day_is_allowed(self):
        # Пин поднят в v92: последний день срока — 12.01.2027.
        got = trial_gate.verdict(datetime(2027, 1, 12, tzinfo=timezone.utc),
                                 self.RELEASE, config.TRIAL_DAYS)
        self.assertTrue(got["allowed"])
        self.assertEqual(got["reason"], "ok")
        self.assertEqual(got["days_left"], 0)

    def test_next_day_is_blocked(self):
        # Пин поднят в v92: первый день после срока — 13.01.2027.
        got = trial_gate.verdict(datetime(2027, 1, 13, tzinfo=timezone.utc),
                                 self.RELEASE, config.TRIAL_DAYS)
        self.assertFalse(got["allowed"])
        self.assertEqual(got["reason"], "expired")

    def test_block_text_names_the_new_version_and_date(self):
        got = trial_gate.verdict(datetime(2027, 2, 1, tzinfo=timezone.utc),
                                 self.RELEASE, config.TRIAL_DAYS)
        title, body = trial_gate.block_text(got)
        self.assertEqual(title, "Срок тестовой версии истёк")
        self.assertIn("2.48.0", body)
        self.assertIn("12.01.2027", body)


# --------------------------------------------------------------------------- #
#  Пункт 1: ведомство FIB
# --------------------------------------------------------------------------- #

class FibDepartmentTests(unittest.TestCase):
    """Шапка «Постановление FIB-ID-N» — название ведомства (решения
    `fib_vedomstvo` и `fib_doj`)."""

    def test_profile_carries_the_bureau_name(self):
        profile = pdoc.department("FIB")
        self.assertEqual(profile.key, "FIB")
        self.assertEqual(profile.vedomstvo, "FEDERAL INVESTIGATION BUREAU")
        self.assertEqual(profile.label, "FIB — Federal Investigation Bureau")

    def test_old_header_is_gone_from_the_profile(self):
        block = _assign(_src("postanovlenie_data.py"),
                        "DEPARTMENT_FIB_PROFILE")
        self.assertNotIn("DEPARTMENT OF JUSTICE", block)
        self.assertIn("FEDERAL INVESTIGATION BUREAU", block)

    def test_subdivision_and_numbering_are_untouched(self):
        profile = pdoc.department("FIB")
        self.assertEqual(profile.podrazdelenie, "INTERNAL DISCIPLINE (ID)")
        self.assertEqual(profile.prefix, "FIB-ID")
        self.assertEqual(profile.folder_prefix, "Постановление FIB №")
        self.assertEqual(profile.history_kind, "iad_fib")
        self.assertEqual(profile.charter,
                         "Устав Federal Investigation Bureau")

    def test_neighbours_keep_their_faction_names(self):
        self.assertEqual(pdoc.department("LSPD").vedomstvo,
                         "LOS SANTOS POLICE DEPARTMENT")
        self.assertEqual(pdoc.department("LSPD").podrazdelenie,
                         "INTERNAL AFFAIRS DIVISION (IAD)")
        self.assertEqual(pdoc.department("LSCSD").vedomstvo,
                         pdoc.DEFAULT_VEDOMSTVO)

    def test_every_department_has_its_own_header(self):
        heads = [profile.vedomstvo.upper() for profile in pdoc.DEPARTMENTS]
        self.assertEqual(len(heads), 3)
        self.assertEqual(len(set(heads)), 3)

    def test_answer_of_the_bureau_is_recognised(self):
        self.assertEqual(
            pdoc.answer_department("FIB-ID-1", "FEDERAL INVESTIGATION BUREAU"),
            "FIB")

    def test_old_answer_is_not_rejected_by_the_number(self):
        # V104 сохраняет текст шапки из формы; страж чужого ответа (v79,
        # `keep_strict`) по-прежнему определяет ведомство по префиксу номера,
        # поэтому старая надпись не делает ответ чужим.
        self.assertEqual(
            pdoc.answer_department("FIB-ID-1", "DEPARTMENT OF JUSTICE"), "FIB")
        request = pdoc.Postanovlenie()
        request.department = "FIB"
        request.set("doc_number", "FIB-ID-1")
        request.set("vedomstvo", "FEDERAL INVESTIGATION BUREAU")
        answer = pdoc.Postanovlenie()
        answer.set("doc_number", "FIB-ID-1")
        answer.set("vedomstvo", "DEPARTMENT OF JUSTICE")
        self.assertEqual(pdoc.answer_mismatch(answer, request), "")


class DepartmentAutofillTests(unittest.TestCase):
    """Форма подставляет реквизиты профиля автоматически (половина правила
    `rekvizity_hybrid`: «ставить данные значения автоматически»)."""

    def test_switch_fills_the_header_from_the_profile(self):
        source = _method("postanovlenie_ui.py", "PostanovlenieDialog",
                         "_on_department_changed")
        self.assertIn('("vedomstvo", profile.vedomstvo)', source)
        self.assertIn('("podrazdelenie", profile.podrazdelenie)', source)
        self.assertIn('("violation_act", profile.charter)', source)

    def test_autofill_is_silent_for_the_form(self):
        # Пользователь не видит «прыжка» полей: сигналы блокируются, а значение
        # пишется и в виджет, и в документ заявки.
        source = _method("postanovlenie_ui.py", "PostanovlenieDialog",
                         "_on_department_changed")
        self.assertIn("blockSignals(True)", source)
        self.assertIn("self.document.set(key, value)", source)


ANSWER_TEXT = (
    "===ОТВЕТ ИИ===\n"
    "ПОСТАНОВЛЕНИЕ\n"
    "Ведомство: Los Santos County Sheriff Department\n"
    "Подразделение: Internal Affairs Division (IAD)\n"
    "Номер: LSCSD-IAD-1\n"
    "Вид документа: Постановление о выдаче дисциплинарного взыскания\n"
    "В отношении: Kyousuke Killa (42661)\n"
    "Обстоятельства: установлено нарушение формы одежды\n"
    "Пункт: часть 1 статьи 12 Устава Los Santos County Sheriff Department\n"
    "Взыскание: Выговор\n"
    "КОНЕЦ ПОСТАНОВЛЕНИЯ\n"
    "===КОНЕЦ ОТВЕТА===\n"
)


def _request(department: str, vedomstvo: str = "", podrazdelenie: str = "",
             number: str = ""):
    """Заявка окна: то, что форма отправила в чат."""
    doc = pdoc.Postanovlenie()
    doc.department = department
    if number:
        doc.set("doc_number", number)
    if vedomstvo:
        doc.set("vedomstvo", vedomstvo)
    if podrazdelenie:
        doc.set("podrazdelenie", podrazdelenie)
    return doc


class RekvizityHybridTests(unittest.TestCase):
    """Профильные и пользовательские реквизиты шапки не переписывает ИИ."""

    def test_user_values_come_back_from_the_request(self):
        # Повод из выгрузки «Постановление_83.7z»: заявка несла «ATF» и
        # «ACADEMY», а ИИ напечатал стандартную шапку LSCSD.
        answer = pdoc.parse_ai_answer(ANSWER_TEXT)
        request = _request("LSCSD", "ATF", "ACADEMY", "LSCSD-IAD-1")
        changes = pdoc.restore_user_rekvizites(answer, request)
        self.assertEqual(answer.get("vedomstvo"), "ATF")
        self.assertEqual(answer.get("podrazdelenie"), "ACADEMY")
        self.assertEqual([(row[0], row[3]) for row in changes],
                         [("vedomstvo", True), ("podrazdelenie", True)])

    def test_standard_request_restores_profile_header_over_ai_values(self):
        # Профильные defaults — тоже поля формы и не отдаются на перезапись ИИ.
        answer = pdoc.parse_ai_answer(ANSWER_TEXT.replace(
            "Los Santos County Sheriff Department", "DEPARTMENT OF JUSTICE")
            .replace("Internal Affairs Division (IAD)",
                     "INTERNAL DISCIPLINE (ID)")
            .replace("LSCSD-IAD-1", "FIB-ID-1"))
        answer.department = "FIB"
        request = _request("FIB", "FEDERAL INVESTIGATION BUREAU",
                           "INTERNAL DISCIPLINE (ID)", "FIB-ID-1")
        changes = pdoc.restore_user_rekvizites(answer, request)
        self.assertEqual(answer.get("vedomstvo"), "FEDERAL INVESTIGATION BUREAU")
        self.assertEqual(answer.get("podrazdelenie"), "INTERNAL DISCIPLINE (ID)")
        self.assertEqual([(row[0], row[2], row[3]) for row in changes],
                         [("vedomstvo", "FEDERAL INVESTIGATION BUREAU", True)])

    def test_matching_answer_gives_no_events(self):
        answer = pdoc.parse_ai_answer(ANSWER_TEXT)
        request = _request("LSCSD", answer.get("vedomstvo"),
                           answer.get("podrazdelenie"), "LSCSD-IAD-1")
        self.assertEqual(pdoc.restore_user_rekvizites(answer, request), [])

    def test_nothing_to_compare_is_not_an_error(self):
        request = _request("LSCSD", "ATF", "ACADEMY")
        self.assertEqual(pdoc.restore_user_rekvizites(None, request), [])
        answer = pdoc.parse_ai_answer(ANSWER_TEXT)
        self.assertEqual(pdoc.restore_user_rekvizites(answer, None), [])

    def test_user_override_is_preserved_exactly_even_when_case_only_differs(self):
        answer = pdoc.parse_ai_answer(ANSWER_TEXT.replace(
            "Los Santos County Sheriff Department", "LOS SANTOS POLICE "
                                                    "DEPARTMENT")
            .replace("LSCSD-IAD-1", "LSPD-IAD-1"))
        answer.department = "LSPD"
        request = _request("LSPD", "los santos police department",
                           "internal affairs division (iad)", "LSPD-IAD-1")
        changes = pdoc.restore_user_rekvizites(answer, request)
        self.assertTrue(changes)
        self.assertTrue(all(row[3] for row in changes))
        self.assertEqual(answer.get("vedomstvo"), "los santos police department")
        self.assertEqual(answer.get("podrazdelenie"), "internal affairs division (iad)")

    def test_the_answer_is_fixed_before_rendering(self):
        source = _method("main.py", "MainWindow", "_apply_iad_answer")
        self.assertIn("pdoc.restore_user_rekvizites(", source)
        self.assertIn('diag.event("documents.rekvizity"', source)
        # Реквизиты возвращаются ПОСЛЕ разбора ответа и ДО рендера PNG.
        self.assertLess(source.index("parse_ai_answer(saved_text"),
                        source.index("restore_user_rekvizites"))
        self.assertLess(source.index("restore_user_rekvizites"),
                        source.index("prender.render_document"))

    def test_the_stale_answer_guard_still_runs_first(self):
        # Сверка «ответ на эту заявку» (v79, `keep_strict`) остаётся ДО правки
        # реквизитов: иначе чужой документ получил бы шапку своего окна.
        source = _method("main.py", "MainWindow", "_apply_iad_answer")
        self.assertLess(source.index("answer_mismatch"),
                        source.index("restore_user_rekvizites"))

    def test_the_guard_is_wrapped_in_a_try_block(self):
        source = _method("main.py", "MainWindow", "_apply_iad_answer")
        self.assertIn('diag.exception("documents.rekvizity_restore")', source)


# --------------------------------------------------------------------------- #
#  Пункт 2: материал надзорного режима — в папке своего режима
# --------------------------------------------------------------------------- #

class PendingSendModeTests(unittest.TestCase):
    """Запись отложенной отправки хранит режим окна (`decree_answer_mode`)."""

    def test_record_carries_the_mode(self):
        record = psend.build_record(kind="document", request_text="заявка",
                                    mode="decree")
        self.assertEqual(record["mode"], "decree")

    def test_mode_is_normalised_but_not_invented(self):
        self.assertEqual(psend.build_record(kind="document", request_text="т",
                                            mode=" DECREE ")["mode"], "decree")
        self.assertEqual(psend.build_record(kind="document",
                                            request_text="т")["mode"], "")

    def test_modes_are_different_targets(self):
        decree = psend.build_record(kind="document", request_text="т",
                                    case_number="1", node_kind="2.1",
                                    mode="decree")
        review = psend.build_record(kind="document", request_text="т",
                                    case_number="1", node_kind="2.1",
                                    mode="review")
        self.assertFalse(psend.same_target(decree, review))
        self.assertFalse(psend.same_request(decree, review))
        self.assertTrue(psend.same_target(decree, dict(decree)))

    def test_old_records_without_the_mode_are_still_readable(self):
        record = {"kind": "document", "case_number": "1", "node_kind": "2.1"}
        self.assertEqual(record.get("mode"), None)
        self.assertTrue(psend.same_target(record, dict(record)))

    def test_describe_does_not_break_on_the_new_field(self):
        record = psend.build_record(kind="document", request_text="т",
                                    case_number="1", mode="decree")
        self.assertIsInstance(psend.describe(record), str)


class AnswerModeRoutingTests(unittest.TestCase):
    """Разбор ответа берёт хранилище дел СВОЕГО режима."""

    def test_helper_exists_and_reads_the_record_first(self):
        source = _method("main.py", "MainWindow", "_gov_answer_mode")
        self.assertIn("self._pending_send_record(allow_stale=True)", source)
        self.assertIn("gmodes.MODE_DECREE", source)
        self.assertIn("gmodes.MODE_REVIEW", source)
        # Записи нет или она прежней версии — режим текущего окна.
        self.assertIn('getattr(self, "_gov_mode", "")', source)
        self.assertIn("gmodes.normalize(", source)

    def test_helper_survives_a_broken_record(self):
        source = _method("main.py", "MainWindow", "_gov_answer_mode")
        self.assertIn('diag.exception("gov.answer_mode.record")', source)

    def test_no_modeless_store_call_is_left(self):
        source = _src("main.py")
        self.assertNotIn("self._document_case_store()", source)
        # Пин переписан в v91: седьмой вызов — режим ДОКУМЕНТА в разборе
        # ответа (`_apply_gov_answer`). Выгрузка «Постановление_91.7z» показала
        # `gov_mode: ""` в «ИИ-поля.json» обоих постановлений надзорного режима,
        # и разбор включал ветки рассмотрения обращения (название «О возбуждении
        # уголовного дела по обращению», вводная «рассмотрев обращение
        # гражданина», замечание «Не указан заявитель»).
        self.assertEqual(source.count("self._gov_answer_mode()"), 7)
        # Одна из шести записей перенесена на две строки — поэтому сравнение
        # идёт по тексту без пробелов и переносов.
        # Пин переписан в v91 (решение пользователя `dja_number_registry`):
        # шестой вызов — в `_dossier_number` — заменён на
        # `self._gov_section_stores()`: свободный порядковый номер итогового
        # дела один на ВСЁТ раздел «Документы → Government», поэтому занятые
        # номера собираются по обоим хранилищам раздела (`cases` и
        # `cases_decree`), а режим ответа выбирает, какое из них основное.
        joined = re.sub(r"\s+", "", source)
        self.assertEqual(joined.count("self._document_case_store("
                                      "self._gov_answer_mode())"), 5)
        section = _method("main.py", "MainWindow", "_gov_section_stores")
        self.assertIn("gmodes.MODE_REVIEW", section)
        self.assertIn("gmodes.MODE_DECREE", section)
        self.assertIn("self._gov_section_stores()",
                      _method("main.py", "MainWindow", "_dossier_number"))

    def test_the_answer_paths_are_mode_aware(self):
        for name in ("_gov_answer_folder", "_gov_raw_answer_folder",
                     "_gov_service_case", "_dossier_number"):
            source = _method("main.py", "MainWindow", name)
            self.assertIn("self._gov_answer_mode()", source,
                          f"{name}: хранилище берётся без режима")

    def test_the_render_path_is_mode_aware(self):
        source = _method("main.py", "MainWindow", "_apply_gov_answer")
        self.assertIn("self._document_case_store(self._gov_answer_mode())",
                      source)

    def test_main_requests_pin_the_mode(self):
        source = _src("main.py")
        self.assertEqual(source.count("mode=self._gov_mode,"), 4)

    def test_form_requests_pin_the_mode(self):
        # Шесть записей формы (документ, калибровка порядка, уточнение,
        # адаптация и две заявки проверки) несут режим окна.
        source = _src("postanovlenie_prokuror_ui.py")
        self.assertEqual(source.count("                mode=self.mode,\n"), 6)

    def test_the_mode_is_written_into_the_record(self):
        source = _func(_src("pending_send.py"), "build_record")
        self.assertIn('mode: str = ""', source)
        self.assertIn('"mode": str(mode or "").strip().lower()', source)


CHAINS = [{"title": "Вариант 1",
           "steps": [{"n": 1, "title": "О возбуждении уголовного дела"},
                     {"n": 2, "title": "Об истребовании видеофиксации"}]}]


def _decree_case(number: str = "1", doc_base: str = "0001"):
    """Дело надзорного режима — как `cases_decree/1/case.json` из выгрузки."""
    case = gcase.GovCase(number=number, appeal_raw="Ситуация, установленная "
                                                   "прокурором самостоятельно")
    case.mode = gmodes.MODE_DECREE
    case.numbering = dl.NEW_NUMBERING
    case.doc_base = doc_base
    case.apply_chains(CHAINS)
    return case


class DecreeFolderTests(unittest.TestCase):
    """Папки надзорного режима: воспроизведение дефекта и проверка пути."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self._tmp.name) / "postanovleniya"
        self.root.mkdir(parents=True)
        self.addCleanup(self._tmp.cleanup)

    def test_the_decree_case_is_invisible_to_the_review_store(self):
        # Так и рождался дефект: дело №1 есть только в `cases_decree`, поэтому
        # хранилище «Рассмотреть Обращение» возвращало None и материал уходил
        # в прежнюю схему папок.
        decree = gcase.GovCaseStore(self.root, mode=gmodes.MODE_DECREE)
        review = gcase.GovCaseStore(self.root, mode=gmodes.MODE_REVIEW)
        decree.save(_decree_case(), force=True)
        self.assertIsNotNone(decree.find("1"))
        self.assertIsNone(review.find("1"))
        self.assertTrue((self.root / "cases_decree" / "1" / "case.json")
                        .exists())

    def test_the_saved_case_keeps_its_mode(self):
        store = gcase.GovCaseStore(self.root, mode=gmodes.MODE_DECREE)
        store.save(_decree_case(), force=True)
        loaded = store.find("1")
        self.assertEqual(loaded.mode, "decree")
        self.assertTrue(gmodes.is_decree(loaded.case_mode()))

    def test_wrapper_folder_is_the_decree_one(self):
        # v84 (`single_wrapper`): обёртка общая на все дела режима — «0001»,
        # «0002» различают дела внутри неё.
        store = gcase.GovCaseStore(self.root, mode=gmodes.MODE_DECREE)
        self.assertEqual(store.appeal_folder("1").name,
                         "Постановление прокурора")
        self.assertEqual(store.appeal_folder("2").name,
                         "Постановление прокурора")
        self.assertEqual(store.legacy_folder_name("1"),
                         "Постановление прокурора №1")
        review = gcase.GovCaseStore(self.root, mode=gmodes.MODE_REVIEW)
        self.assertEqual(review.appeal_folder("1").name, "Обращение")
        self.assertEqual(review.legacy_folder_name("1"), "Обращение №1")

    def test_answer_folder_follows_the_mode(self):
        case = _decree_case()
        base = dl.normalize_base(case.doc_base)
        decree = dl.case_dir(self.root, case.number, base, mode="decree")
        review = dl.case_dir(self.root, case.number, base, mode="review")
        self.assertEqual(decree.parent.name, "Постановление прокурора")
        self.assertEqual(decree.name, "0001")
        self.assertEqual(review.parent.name, "Обращение")
        # прежняя схема (с номером дела в обёртке) осталась для старых папок
        old = dl.legacy_case_dir(self.root, case.number, base, mode="decree")
        self.assertEqual(old.parent.name, "Постановление прокурора №1")
        self.assertEqual(old.name, "0001")

    def test_stage_folder_is_numbered_in_the_mode_numbering(self):
        # Пин переписан в v88 (решение `flat_chain`): нумерация шагов сквозная.
        # Пин переписан в v89 (`row_numbered`): она ОДНА на оба режима — узел
        # «2.1» везде «Шаг 2», а различие режимов живёт в первом шаге
        # (описание ситуации / решение по обращению).
        self.assertEqual(dl.stage_dir_name("2.1", "возбуждение УД",
                                           mode="decree"),
                         "Шаг 2 — возбуждение УД")
        self.assertEqual(dl.stage_dir_name("2.1", "возбуждение УД"),
                         "Шаг 2 — возбуждение УД")

    def test_node_folder_of_the_decree_case(self):
        case = _decree_case()
        folder = gcase.node_folder(self.root, case, "2.1",
                                   "О возбуждении уголовного дела")
        parts = folder.relative_to(self.root).parts
        self.assertEqual(parts[0], "Постановление прокурора")
        self.assertEqual(parts[1], "0001")
        # Пин переписан в v89 (`row_numbered`): папка шага цепочки — «Шаг 2 — …»
        # (шаг 1 режима прокурора — описание ситуации).
        self.assertTrue(parts[-1].startswith("Шаг 2"), parts[-1])

    def test_node_folder_guess_looks_into_the_decree_wrapper(self):
        case = _decree_case()
        gcase.node_folder(self.root, case, "2.1",
                          "О возбуждении уголовного дела")
        guess = gcase.node_folder_guess(self.root, case, "2.1", "0001-1")
        parts = guess.relative_to(self.root).parts
        self.assertEqual(parts[0], "Постановление прокурора")
        self.assertEqual(parts[1], "0001")
        # Пин переписан в v89 (`row_numbered`): угаданная папка — того же шага
        # («Шаг 2 — …»), хотя номер документа в вызове прежний («0001-1»).
        self.assertTrue(parts[-1].startswith("Шаг 2"), parts[-1])
        self.assertNotIn("Обращение", str(guess))

    def test_modeless_case_would_land_in_the_appeal_folder(self):
        # Контрольный пример дефекта: без дела (case=None) путь строится по
        # прежней схеме и даёт папку обращения.
        folder = pdoc.doc_folder(self.root, "0001-2", "1")
        self.assertIn("Обращение", folder.parent.name + folder.name)


# --------------------------------------------------------------------------- #
#  Пункт 3: надпись ровно посередине промежутка
# --------------------------------------------------------------------------- #

class FeedbackCenterTests(unittest.TestCase):
    """«обратная связь ds@insideofdead» — по центру свободного промежутка
    (решение `feedback_center_gap`)."""

    def setUp(self):
        self.source = _method("main.py", "MainWindow", "_build_chrome_ui")

    def test_two_equal_stretches_hug_the_label(self):
        self.assertEqual(self.source.count("bottom_layout.addStretch(1)"), 2)
        first = self.source.index("bottom_layout.addStretch(1)")
        label = self.source.index("bottom_layout.addWidget(self.feedback_label)")
        second = self.source.index("bottom_layout.addStretch(1)", first + 1)
        self.assertLess(first, label)
        self.assertLess(label, second)

    def test_the_label_stays_between_status_and_prompt(self):
        status = self.source.index("bottom_layout.addWidget(self.status_label)")
        first = self.source.index("bottom_layout.addStretch(1)")
        second = self.source.index("bottom_layout.addStretch(1)", first + 1)
        prompt = self.source.index('QLabel("промт: —")')
        dot = self.source.index("bottom_layout.addWidget(self.dot_label)")
        self.assertLess(status, first)
        self.assertLess(second, prompt)
        self.assertLess(prompt, dot)

    def test_the_old_single_stretch_is_gone(self):
        self.assertNotIn("bottom_layout.addStretch()", self.source)

    def test_the_text_and_visibility_rule_are_from_v82(self):
        main = _src("main.py")
        self.assertIn('FEEDBACK_LABEL_TEXT = "обратная связь ds@insideofdead"',
                      main)
        self.assertIn('FEEDBACK_STATUS_READY = "Готов к работе"', main)
        source = _method("main.py", "MainWindow", "_update_feedback_label")
        self.assertIn("FEEDBACK_STATUS_READY", source)
        self.assertIn("label.setVisible(bool(ready))", source)

    def test_status_is_still_updated_on_every_change(self):
        source = _method("main.py", "MainWindow", "_set_status")
        self.assertIn("self._update_feedback_label()", source)

    def test_status_room_counts_the_label_only_when_visible(self):
        source = _method("main.py", "MainWindow", "_status_room")
        self.assertIn("feedback_label", source)
        self.assertIn("isVisible()", source)

    def test_the_label_is_plain_text(self):
        # v82: не кнопка и не ссылка — v83 этого не меняет.
        self.assertIn("NoTextInteraction", self.source)
        self.assertIn("ArrowCursor", self.source)
        self.assertIn("self.feedback_label.hide()", self.source)


# --------------------------------------------------------------------------- #
#  Промт 1.48
# --------------------------------------------------------------------------- #

class PromptReleaseTests(unittest.TestCase):
    """Выпущен `promt 1.48.txt`; прежние промты не тронуты (`promt_148_full`)."""

    def test_new_prompt_exists_and_is_a_copy_of_the_previous(self):
        old, new = _prompt("promt 1.47.txt"), _prompt("promt 1.48.txt")
        self.assertGreater(len(new), len(old))
        self.assertIn("[1. ОРИЕНТАЦИЯ НА ШАБЛОН.TXT", new)
        self.assertIn("Версия промта: 1.48.", new.splitlines()[0])
        self.assertIn("Версия промта: 1.47.", old.splitlines()[0])

    def test_previous_prompt_is_untouched(self):
        old = _prompt("promt 1.47.txt")
        self.assertIn("Версия промта: 1.47.", old.splitlines()[0])
        self.assertIn("ИТОГОВОЕ ДЕЛО И РЕЖИМ НАДЗОРНОЙ ДЕЯТЕЛЬНОСТИ (v81)", old)
        self.assertNotIn("ИСПРАВЛЕНИЯ v83", old)
        # Действующим промтом выпуска становится 1.48; 1.47 остаётся в папке
        # как история (правило НАВИГАЦИИ: промты прежних версий не трогать).
        self.assertTrue((PROMPTS / "promt 1.46.txt").exists())

    def test_the_v83_block_is_before_the_layer_boundary(self):
        new = _prompt("promt 1.48.txt")
        boundary = new.rindex("Далее правила проекта и нормативная база:")
        block = new.index("ИСПРАВЛЕНИЯ v83")
        self.assertLess(block, boundary)
        # Всё, что было в 1.47, осталось на месте.
        self.assertIn("ИТОГОВОЕ ДЕЛО И РЕЖИМ НАДЗОРНОЙ ДЕЯТЕЛЬНОСТИ (v81)", new)

    def test_the_block_fixes_the_fib_header(self):
        new = _prompt("promt 1.48.txt")
        block = new[new.index("ИСПРАВЛЕНИЯ v83"):]
        self.assertIn("FEDERAL INVESTIGATION BUREAU", block)
        self.assertIn("DEPARTMENT OF JUSTICE", block)      # названо устаревшим
        self.assertIn("устарел и не применяется", block)
        self.assertIn("INTERNAL DISCIPLINE (ID)", block)
        self.assertIn("FIB-ID-N", block)

    def test_the_block_protects_the_form_values(self):
        new = _prompt("promt 1.48.txt")
        block = new[new.index("ИСПРАВЛЕНИЯ v83"):]
        self.assertIn("ДОСЛОВНО", block)
        self.assertIn("ATF", block)
        self.assertIn("ACADEMY", block)
        self.assertIn("LOS SANTOS POLICE DEPARTMENT", block)

    def test_the_block_confirms_the_decree_folder(self):
        new = _prompt("promt 1.48.txt")
        block = new[new.index("ИСПРАВЛЕНИЯ v83"):]
        self.assertIn("Постановление прокурора №N", block)
        self.assertIn("Обращение №N", block)
        self.assertIn("Этап 1.1", block)

    def test_the_block_carries_the_ib_brief(self):
        new = _prompt("promt 1.48.txt")
        block = new[new.index("ИСПРАВЛЕНИЯ v83"):]
        for mark in ("Intelligence Branch", "ст. 21.1", "ст. 21.2", "ст. 21.3",
                     "ст. 21.4", "ст. 50 Процессуального кодекса",
                     "НЕ СМЕШИВАЙ"):
            self.assertIn(mark, block)


# --------------------------------------------------------------------------- #
#  Пункт 4: анализ IB — документ без кода
# --------------------------------------------------------------------------- #

class IbAnalysisTests(unittest.TestCase):
    """`АНАЛИЗ_IB.md` сдан, функция «Постановление IB» НЕ реализована
    (решение `ib_analysis_doc`)."""

    def setUp(self):
        path = ROOT / "АНАЛИЗ_IB.md"
        self.assertTrue(path.exists(), "нет АНАЛИЗ_IB.md")
        self.text = path.read_text(encoding="utf-8")

    def test_the_analysis_names_the_branch_and_its_articles(self):
        for mark in ("Intelligence Branch", "Статья 21", "ст. 21.1",
                     "ст. 21.2", "ст. 21.3", "ст. 21.4", "ст. 21.5"):
            self.assertIn(mark, self.text)

    def test_the_analysis_quotes_the_profile_law(self):
        self.assertIn("О Федеральном Расследовательском Бюро штата Сан-Андреас",
                      self.text)
        self.assertIn("Процессуальный кодекс", self.text)
        self.assertIn("О деятельности офиса Генерального прокурора", self.text)

    def test_the_analysis_lists_the_decrees_of_the_branch(self):
        for mark in ("о возбуждении уголовного дела",
                     "о принятии дела к производству",
                     "о выделении материалов в отдельное производство",
                     "о соединении уголовных дел",
                     "о приостановлении предварительного расследования",
                     "о возобновлении предварительного расследования",
                     "о привлечении лица в качестве обвиняемого",
                     "о прекращении уголовного преследования",
                     "вещественных доказательств",
                     "об истребовании видеофиксации",
                     "обязательство о явке"):
            self.assertIn(mark, self.text)

    def test_the_analysis_shows_the_limits_of_supervision(self):
        for mark in ("LSCSD/LSPD", "обычный", "усиленный",
                     "Офис Генерального Прокурора",
                     "обвинительного заключения", "ст. 12.7", "ст. 17.6"):
            self.assertIn(mark, self.text)

    def test_the_analysis_contrasts_with_the_prosecutor(self):
        self.assertIn("Чем постановления IB отличаются от прокурорских",
                      self.text)
        self.assertIn("OFFICE OF THE ATTORNEY GENERAL", self.text)
        self.assertIn("FEDERAL INVESTIGATION BUREAU", self.text)

    def test_the_analysis_offers_but_does_not_implement(self):
        self.assertIn("не реализовано", self.text)
        self.assertIn("FIB-IB-N", self.text)
        self.assertIn("Открытые вопросы к пользователю", self.text)

    def test_no_ib_mode_in_the_code(self):
        self.assertEqual(sorted(gmodes.PROFILES), ["decree", "review"])
        self.assertFalse(hasattr(gmodes, "MODE_IB"))
        self.assertEqual(gmodes.cases_dir("ib"), "cases")   # неизвестный → review
        self.assertNotIn("cases_ib", _src("gov_modes.py"))

    def test_no_ib_function_in_the_menus(self):
        import documents_menu as dmenu
        keys = [str(row.get("key") or "") for row in dmenu.organizations()]
        self.assertIn("fib", keys)
        self.assertNotIn("ib", keys)
        # Пин переписан в v89 (поручение пользователя `ib_placeholder`):
        # правило v83 «интерфейс IB не добавляется» ослаблено — в разделе FIB
        # виден документ «Постановление по ситуации», но он ЗАГЛУШКА: своего
        # раздела `ib`, режима, бланка и нумерации у IB по-прежнему нет, а
        # подпись говорит, что функция готовится.
        self.assertEqual([row["label"] for row in dmenu.documents_of("fib")],
                         ["Постановление ID", "Постановление по ситуации"])
        self.assertIn("Функция «Постановление IB» готовится", dmenu.IB_NOTE)
        self.assertEqual(
            dmenu.department_for_action("fib", dmenu.ACTION_IB_DECREE), "")
        self.assertNotIn("Постановление IB", _src("postanovlenie_data.py"))

    def test_the_fib_profile_is_not_the_branch(self):
        # «Постановление ID» остаётся дисциплинарным контуром FIB.
        profile = pdoc.department("FIB")
        self.assertEqual(profile.podrazdelenie, "INTERNAL DISCIPLINE (ID)")
        self.assertNotIn("INTELLIGENCE", profile.podrazdelenie.upper())


# --------------------------------------------------------------------------- #
#  Наблюдения выгрузки (вне ТЗ, без правок кода)
# --------------------------------------------------------------------------- #

class DumpObservationTests(unittest.TestCase):
    """Что проверено по выгрузке «Постановление_83.7z» и осталось как есть."""

    def test_the_trial_gate_events_are_the_same(self):
        # В сессии 20261208-020941 триал-гейт v82 отработал: `trial.allowed`,
        # `days_left=30`. Поведение не меняется, кроме даты выпуска.
        source = _func(_src("trial_gate.py"), "verdict")
        self.assertIn("allowed", source)
        self.assertIn("days_left", source)

    def test_the_soft_fresh_chat_of_v82_is_untouched(self):
        source = _method("main.py", "MainWindow", "_fresh_chat_reload_page")
        self.assertIn("reload", source.lower())

    def test_the_dossier_stays_html_only(self):
        source = _src("dossier.py")
        self.assertIn("stamp_data_uri", source)
        main = _src("main.py")
        self.assertNotIn("render_dossier_png(", main)


# --------------------------------------------------------------------------- #
#  Пункт 5 («Дополнение.txt»): кнопка «Этап 1.1» и дальнейшая логика
# --------------------------------------------------------------------------- #
#
# Пользователь: «Для Тестирование Постановление прокурора дополнительно
# предоставил лог 20261208-021840-3672-e1044d.7z, так же обрати внимание, что в
# „Постановление Прокурора“ кнопка „Этап 1.1“ была недоступна, цепочка
# отобразилась корректно на первый взгляд, интересует дальнейшая логика».
#
# Причина: `ogp_stages.node_state` требовал решения этапа обращения (`outcome`)
# для узлов цепочки, а в надзорном режиме его не бывает, — все узлы 2.1–2.4
# настоящего дела из выгрузки (цепочка Z, 4 шага) возвращали `can_run=False` с
# подсказкой «Сначала выполните этап 1.»; вторая задвижка —
# `_refresh_save_indicators` («нет этапа 1 → «Сформировать» выключить»).
# Решения пользователя: `decree_node_gate` = strict, `decree_context` = full,
# `decree_wording` = gui_and_request, `file_stem_mode` = mode_stem,
# `decree_auto_first` = keep_auto, `decree_clarify_layer` = parity,
# `old_case_0001` = no_migration, `decree_flow_doc` = separate_doc.

UI = "postanovlenie_prokuror_ui.py"
DIALOG = "PostanovlenieProkuroraDialog"

#: Цепочка из выгрузки: 4 постановления по существу (дело «Постановление №1»).
DECREE_STEPS = [{"n": 1, "title": "О возбуждении уголовного дела",
                 "kind": "case", "why": "возбудить уголовное дело"},
                {"n": 2, "title": "Об истребовании видеофиксации",
                 "kind": "video", "why": "истребовать видеозапись"},
                {"n": 3, "title": "О вызове на допрос",
                 "kind": "interrogation", "why": "вызвать на допрос"},
                {"n": 4, "title": "О передаче материалов дела в суд",
                 "kind": "court", "why": "направить материалы в суд"}]
DECREE_CHAINS = [{"title": "Полное уголовное преследование и суд",
                  "steps": DECREE_STEPS},
                 {"title": "Дисциплинарное взыскание через руководство",
                  "steps": [{"n": 1, "title": "О штрафе"},
                            {"n": 2, "title": "О выговоре"}]}]

SITUATION = ("Я проводя надзорную деятельность, увидел как сотрудник LSPD "
             "Donald Mythic 1000 не предоставил видеофиксацию адвокату")

CLARIFY_ANSWER = (ochain.CLARIFY_START + "\n"
                  "1. Укажите дату, время и место происшествия? "
                  "[тип: свободный ответ]\n"
                  "2. Кто присутствовал при отказе? [тип: один вариант]\n"
                  "- только заявитель\n"
                  "- заявитель и адвокат\n"
                  + ochain.CLARIFY_END + "\n")


def _decree_case(chains: bool = True):
    """Дело надзорного режима: ситуация прокурора, адаптивная цепочка."""
    case = gcase.GovCase(number="1", appeal_raw=SITUATION)
    case.mode = gmodes.MODE_DECREE
    case.adaptive = True
    case.numbering = dl.NEW_NUMBERING
    case.doc_base = "0001"
    if chains:
        case.apply_chains(DECREE_CHAINS)
    return case


def _review_case(chains: bool = True):
    """Дело рассмотрения обращения — прежнее поведение обязано остаться."""
    case = gcase.GovCase(number="2", appeal_raw="Обращение гражданина")
    case.adaptive = True
    case.numbering = dl.NEW_NUMBERING
    case.doc_base = "0002"
    if chains:
        case.apply_chains(DECREE_CHAINS)
    return case


def _walk(case, upto: int) -> None:
    """Отметить подэтапы 1..`upto` вынесенными (узел внутри дела — «2.N»)."""
    for step in range(1, upto + 1):
        case.set_work_node(f"2.{step}",
                           answer=f"Постановление подэтапа {step} вынесено",
                           input=f"Стало известно по подэтапу {step}",
                           done=True)


class DecreeNodeGateTests(unittest.TestCase):
    """Кнопка «Этап 1.1» доступна: стража этапа обращения в надзоре нет."""

    def test_the_first_decree_is_runnable(self):
        state = stages.node_state(_decree_case(), "2.1")
        self.assertTrue(state["can_run"], state["hint"])
        self.assertNotIn("Сначала выполните шаг 1", state["hint"])

    def test_the_hint_speaks_the_flat_numbering(self):
        # Пин переписан в v88 (решения `flat_chain` и `clarify_on_step_press`):
        # подсказка говорит номер шага и объясняет, что первое нажатие на
        # кнопку шага открывает раунд уточнения. Пин переписан в v89
        # (`row_numbered`): узел «2.1» — «Шаг 2».
        state = stages.node_state(_decree_case(), "2.1")
        self.assertIn("«Шаг 2»", state["hint"])
        self.assertIn("первое нажатие откроет раунд уточнения", state["hint"])
        self.assertNotIn("2.1", state["hint"])
        self.assertNotIn("1.1", state["hint"])

    def test_the_order_of_the_chain_stays_strict(self):
        # Решение `decree_node_gate` = strict: порядок v67 сохранён.
        case = _decree_case()
        blocked = stages.node_state(case, "2.2")
        self.assertFalse(blocked["can_run"])
        # Пин переписан в v88 (`flat_chain`). Пин переписан в v89
        # (`row_numbered`): порядок строгий по шагам цепочки — «Шаг 2».
        self.assertIn("Сначала пройдите «Шаг 2»", blocked["hint"])
        case.set_work_node("2.1", answer="Постановление вынесено", done=False)
        self.assertIn("ещё не отмечен выполненным",
                      stages.node_state(case, "2.2")["hint"])
        case.set_work_node("2.1", answer="Постановление вынесено", done=True)
        self.assertTrue(stages.node_state(case, "2.2")["can_run"])

    def test_the_appeal_outcome_stage_does_not_exist(self):
        state = stages.node_state(_decree_case(), "3")
        self.assertFalse(state["can_run"])
        # Пин переписан в v88 (`flat_chain`, `ai_decides_final_step`).
        self.assertIn("шага завершения обращения нет", state["hint"])
        self.assertIn("последний шаг цепочки — итоговое «Дело»", state["hint"])

    def test_the_situation_step_still_needs_the_text(self):
        case = _decree_case(chains=False)
        self.assertTrue(stages.node_state(case, "1")["can_run"])
        self.assertIn("Опишите ситуацию", stages.node_state(case, "1")["hint"])
        empty = gcase.GovCase(number="3", appeal_raw="")
        empty.mode = gmodes.MODE_DECREE
        self.assertFalse(stages.node_state(empty, "1")["can_run"])

    def test_the_review_mode_still_waits_for_the_intake(self):
        state = stages.node_state(_review_case(), "2.1")
        self.assertFalse(state["can_run"])
        # Пин переписан в v88 (`flat_chain`): шаг 1 — решение по обращению.
        self.assertEqual(state["hint"], "Сначала выполните шаг 1.")

    def test_the_gate_is_lifted_before_the_stage1_check(self):
        source = _func(_src("ogp_stages.py"), "node_state")
        self.assertLess(source.index("decree = modes.is_decree("),
                        source.index('stage1 = "" if decree else'))
        self.assertIn("if not decree and not stage1:", source)
        self.assertIn("if not decree and stage1_closes(stage1):", source)

    def test_the_form_has_no_second_lock(self):
        body = _method(UI, DIALOG, "_refresh_save_indicators")
        self.assertIn("not modes.is_decree(self.mode)", body)
        self.assertLess(body.index("not modes.is_decree(self.mode)"),
                        body.index("self.step_save.setEnabled(False)"))


class DecreeFlowTests(unittest.TestCase):
    """«Дальнейшая логика»: цепочка → постановления → «Дело» → закрытие."""

    def test_the_button_walks_the_chain(self):
        # Пин переписан в v88 (решение `flat_chain`): кнопка идёт по плоской
        # цепочке «Шаг 1» → «Шаг 2» → «Шаг 3» → «Шаг 4» (внутри дела это узлы
        # «2.1» … «2.4»).
        # Пин переписан в v89 (`row_numbered`): кнопка идёт «Шаг 2» → «Шаг 3»
        # → «Шаг 4» → «Шаг 5» (внутри дела это узлы «2.1» … «2.4»).
        case = _decree_case()
        self.assertEqual(stages.node_caption(case), "Шаг 2")
        for step, caption in ((1, "Шаг 3"), (2, "Шаг 4"), (3, "Шаг 5")):
            _walk(case, step)
            self.assertEqual(stages.node_caption(case), caption)

    def test_the_dossier_comes_after_the_chain(self):
        case = _decree_case()
        _walk(case, 4)
        self.assertTrue(case.dossier_due())
        # Пин переписан в v88 (`flat_chain`, `ai_decides_final_step`): «Дело» —
        # ПОСЛЕДНИЙ шаг цепочки, а не отдельный «четвёртый этап». Пин переписан
        # в v89 (`row_numbered`): у прокурора из четырёх шагов — «Шаг 6 — Дело»
        # (шаг 1 — описание ситуации).
        self.assertEqual(stages.DOSSIER_CAPTION, "Дело")
        self.assertEqual(stages.node_caption(case), stages.dossier_caption(case))
        self.assertEqual(stages.node_caption(case), "Шаг 6 — Дело")
        self.assertEqual(stages.close_blocked(case),
                         "итоговое дело не собрано (последний шаг «Дело»)")

    def test_the_close_comes_after_the_dossier(self):
        case = _decree_case()
        _walk(case, 4)
        case.set_dossier(png="C:/x/Дело-1.png", html="C:/x/Дело-1.html")
        # v87 (`plain_close`): надпись закрытия — «Закрыть» одним словом.
        self.assertEqual(stages.node_caption(case), "Закрыть")
        self.assertEqual(stages.close_blocked(case), "")
        self.assertEqual(stages.close_caption(case), "Закрыть")

    def test_the_ai_may_skip_the_dossier(self):
        # v80 `ai_decides`: «ИТОГОВОЕ ДЕЛО: не нужно» закрывает сборку.
        case = _decree_case()
        _walk(case, 4)
        case.set_dossier(need="no")
        self.assertTrue(stages.dossier_skipped(case))
        # v87 (`plain_close`): надпись закрытия — «Закрыть» одним словом.
        self.assertEqual(stages.node_caption(case), "Закрыть")
        self.assertEqual(stages.close_blocked(case), "")

    def test_the_badge_speaks_the_flat_chain(self):
        # Пин переписан в v88 (`flat_chain`): значок цепочки говорит шагами
        # одной цепочки в обоих режимах.
        case = _decree_case(chains=False)
        self.assertEqual(stages.overall_badge(case),
                         "цепочка шагов не получена")
        case.apply_chains(DECREE_CHAINS)
        # Открытый раунд шага виден в значке (`clarify_on_step_press`).
        # Пин переписан в v89 (`row_numbered`): первый шаг цепочки — «Шаг 2»,
        # а всего шагов 5 (четыре постановления + итоговое дело).
        self.assertEqual(stages.overall_badge(case),
                         "Шаг 2 из 5 (адаптивная цепочка) · уточнение 2-2")
        _walk(case, 4)
        self.assertEqual(stages.overall_badge(case),
                         "последний шаг: итоговое дело")
        case.set_dossier(png="p.png", html="p.html")
        self.assertEqual(stages.overall_badge(case),
                         "последний шаг: итоговое дело собрано")

    def test_the_close_question_counts_the_flat_steps(self):
        # Пин переписан в v88 (`flat_chain`): вопрос закрытия считает сквозные
        # номера шагов. Пин переписан в v89 (`row_numbered`): после первого
        # постановления прокурора («Шаг 2») не вынесены «шаги 3, 4, 5», а в
        # рассмотрении обращения невыполненный шаг 1 — «шаг 1 не выполнен».
        case = _decree_case()
        _walk(case, 1)
        self.assertEqual(stages.close_reason(case),
                         "шаги 3, 4, 5 не вынесены")
        self.assertEqual(stages.close_reason(_review_case()),
                         "шаг 1 не выполнен")

    def test_the_clarify_layer_stays_between_the_decrees(self):
        # Пин переписан в v88 (решения `clarify_on_step_press`,
        # `in_next_step_round`, `flat_chain`, `no_round_limit`): раунд живёт
        # ПЕРЕД постановлением шага и переходит на следующий шаг, когда
        # документ вынесен; метка раунда — плоская. Пин переписан в v89
        # (`row_numbered`): метки раундов ОДНИ на оба режима — «2-2», «2-3».
        case = _decree_case()
        self.assertEqual(stages.clarify_target(case), "2.1")
        self.assertEqual(stages.clarify_caption(case),
                         "Шаг 2 — уточнение (раунд 2-2)")
        case.apply_clarify_answer("2.1", CLARIFY_ANSWER)
        # Раунд 2 того же шага: «2-3» (лимит снят).
        self.assertEqual(stages.clarify_caption(case),
                         "Шаг 2 — уточнение (раунд 2-3)")
        self.assertIn("Раунд 2-3", stages.clarify_hint(case))
        self.assertIn("цепочки шагов продолжится по имеющимся сведениям",
                      stages.clarify_hint(case))
        # Документ шага вынесен — раунд перешёл на следующий шаг.
        case.set_work_node("2.1", answer="Постановление вынесено", done=True)
        self.assertEqual(stages.clarify_target(case), "2.2")
        self.assertEqual(stages.clarify_caption(case),
                         "Шаг 3 — уточнение (раунд 3-2)")

        review = _review_case()
        review.outcome = stages.STATE_ACCEPT
        # Раунд шага 2 открывается после ответа ИИ по шагу 1 (решение по
        # обращению): без него цепочка шагов ещё не идёт.
        review.set_work_node("1", answer="===ПРОВЕРКА ОБРАЩЕНИЯ===\n"
                                         "Состояние: Принято", done=True)
        self.assertEqual(stages.clarify_caption(review),
                         "Шаг 2 — уточнение (раунд 2-2)")
        review.set_work_node("2.1", answer="Постановление вынесено", done=True)
        self.assertEqual(stages.clarify_caption(review),
                         "Шаг 3 — уточнение (раунд 3-2)")
        self.assertIn("цепочки шагов продолжится по имеющимся сведениям",
                      stages.clarify_hint(review))

    def test_the_review_flow_is_untouched(self):
        case = _review_case()
        case.outcome = stages.STATE_ACCEPT
        # Пин переписан в v88 (`flat_chain`): узел «2.1» — «Шаг 2».
        self.assertEqual(stages.node_caption(case), "Шаг 2")
        # v87 (`plain_close`): «Закрыть» — одним словом в обоих режимах.
        self.assertEqual(stages.close_caption(case), "Закрыть")


class DecreeCaseMemoryTests(unittest.TestCase):
    """Решение `decree_context` = full: память дела печатается целиком."""

    def test_the_situation_replaces_the_appeal(self):
        block = stages.context_block(_decree_case(), "2.1")
        self.assertIn("СИТУАЦИЯ, УСТАНОВЛЕННАЯ ПРОКУРОРОМ (текст целиком — "
                      "во вложении «Описание ситуации.txt»):", block)
        self.assertNotIn("ОБРАЩЕНИЕ (текст целиком", block)

    def test_the_numbering_is_explained_to_the_ai(self):
        # Пин переписан в v88 (решение `flat_chain`): ИИ объясняются сквозные
        # НОМЕРА ШАГОВ одной цепочки — «Шаг 1», «Шаг 2», … — в обоих режимах.
        block = stages.context_block(_decree_case(), "2.1")
        # Пин переписан в v89 (решение пользователя `mode_names`): окно режима
        # прокурора без обращения зовётся «Постановление по ситуации».
        self.assertIn("НОМЕРА ШАГОВ В ЭТОЙ ЗАЯВКЕ — сквозные, как в окне "
                      "«Постановление по ситуации»", block)
        # v87.1 (работа над ошибками): прежнее «первая строка заявки
        # остаётся в служебной нумерации клиента» устарело с v87 — первая
        # строка надзорной заявки печатается в нумерации окна («ЗАЯВКА НА
        # ПОСТАНОВЛЕНИЕ ПРОКУРОРА (этап 1.1) — ДОКУМЕНТ»), а метки раундов
        # уточнения — «1.1-2», а не «2.1-2».
        self.assertIn("Первая строка заявки, метки раундов уточнения и "
                      "названия постановлений — в этой же нумерации шагов",
                      block)
        self.assertNotIn("остаётся в служебной нумерации клиента", block)
        self.assertNotIn("НОМЕРА ЭТАПОВ", block)

    def test_the_chain_variants_are_printed(self):
        # Пин переписан в v88 (`flat_chain`, `keep_chain_variants`): варианты
        # цепочки с буквами остались, а раздел один на оба режима — «ВАРИАНТЫ
        # ЦЕПОЧКИ ШАГОВ».
        block = stages.context_block(_decree_case(), "2.1")
        self.assertIn("ВАРИАНТЫ ЦЕПОЧКИ ШАГОВ:", block)
        self.assertIn("Адаптивный вариант", block)
        self.assertNotIn("ВАРИАНТЫ ЦЕПОЧКИ ЭТАПА 2", block)
        self.assertNotIn("ПОСТАНОВЛЕНИЙ ПО СУЩЕСТВУ", block)

    def test_the_previous_decrees_reach_the_ai(self):
        case = _decree_case()
        _walk(case, 2)
        block = stages.context_block(case, "2.3")
        # Пин переписан в v88 (`flat_chain`): пройденные постановления
        # печатаются шагами. Пин переписан в v89 (`row_numbered`): узел «1»
        # режима прокурора — «Шаг 1 — Описание ситуации», поэтому узел «2.1»
        # это «ШАГ 2».
        self.assertIn("ШАГ 2 — О возбуждении уголовного дела (выполнен)", block)
        self.assertIn("Постановление подэтапа 1 вынесено", block)
        self.assertIn("Что стало известно: Стало известно по подэтапу 2", block)
        self.assertNotIn("ПОДЭТАП 1.1", block)
        # Пин переписан в v89 (`row_numbered`): невыполненный шаг цепочки
        # («О вызове на допрос») в память не попадает — его номер теперь 4.
        self.assertNotIn("ШАГ 4 — О вызове на допрос (выполнен)", block)

    def test_the_answers_about_the_situation_reach_the_ai(self):
        # Раунд полноты описания (v81) живёт в узле «1» — прежде он не попадал
        # в память дела: обход начинался с подэтапов цепочки.
        case = _decree_case()
        case.apply_clarify_answer("1", CLARIFY_ANSWER)
        case.set_clarify_answers("1", [{"n": 1, "text": "07.12.2026 16:00, "
                                                        "Мишн-Роу"},
                                       {"n": 2, "text": "заявитель и адвокат"}],
                                 known="Отказ был грубым")
        block = stages.context_block(case, "2.1")
        # Пин переписан в v88 (пункт 5 блока промта 1.53): раздел ответов
        # прокурора называется «(вопрос — ответ прокурора)».
        self.assertIn("УТОЧНЕНИЯ ПРОВЕРКИ СИТУАЦИИ (вопрос — ответ прокурора):",
                      block)
        self.assertIn("07.12.2026 16:00, Мишн-Роу", block)
        self.assertIn("заявитель и адвокат", block)
        self.assertIn("Отказ был грубым", block)

    def test_the_appeal_outcome_sections_are_absent(self):
        block = stages.context_block(_decree_case(), "2.1")
        self.assertNotIn("ЭТАП 1 — решение:", block)
        self.assertNotIn("ЭТАП 3 — итог", block)

    def test_the_review_memory_is_untouched(self):
        case = _review_case()
        case.outcome = stages.STATE_ACCEPT
        _walk(case, 1)
        block = stages.context_block(case, "2.2")
        self.assertIn("ОБРАЩЕНИЕ (текст целиком — во вложении «Обращение.txt»):",
                      block)
        # Пин переписан в v88 (`flat_chain`): тот же раздел «ВАРИАНТЫ ЦЕПОЧКИ
        # ШАГОВ», а пройденный узел «2.1» рассмотрения обращения — «ШАГ 2»
        # (шаг 1 — решение по обращению).
        self.assertIn("ВАРИАНТЫ ЦЕПОЧКИ ШАГОВ:", block)
        self.assertIn("ШАГ 2 — О возбуждении уголовного дела", block)
        self.assertNotIn("НОМЕРА ШАГОВ В ЭТОЙ ЗАЯВКЕ", block)


class DecreeRequestWordingTests(unittest.TestCase):
    """Решение `decree_wording` = gui_and_request: первая строка дословна."""

    def test_the_first_lines_stay_verbatim(self):
        case = _decree_case()
        # v87 (`supervision_preamble`, `request_name_mode_number`): надзорный
        # режим — не обращение, поэтому в шапке заявки нет слов «по обращению»,
        # а этап напечатан в нумерации окна («1.1», а не служебной «2.1»).
        # Пин переписан в v88 (`flat_chain`): шапка заявки несёт сквозной
        # номер шага. Пин переписан в v89 (`row_numbered`): первое постановление
        # прокурора — «(ШАГ 2)», раунд уточнения — «ШАГА 2 … (раунд 2-2)».
        self.assertEqual(
            gcase.node_document_request(case, "2.1", "Jonathan Raine")
            .splitlines()[0],
            "ЗАЯВКА НА ПОСТАНОВЛЕНИЕ ПРОКУРОРА (ШАГ 2) — ДОКУМЕНТ")
        self.assertTrue(gcase.clarify_request(case, "2.1").splitlines()[0]
                        .startswith("ЗАЯВКА НА УТОЧНЕНИЕ ШАГА 2 — ВОПРОСЫ "
                                    "ПРОКУРОРУ (раунд 2-2"))
        # v87.1 (работа над ошибками): решение `decree_wording` в части
        # «первая строка заявки остаётся дословно прежней» отменено и для
        # адаптации с калибровкой — шапка говорит в нумерации окна, как и тело
        # заявки (`_chain_of`, `_plan_header`). Служебные маркеры ответа
        # (===ЦЕПОЧКИ ЭТАПА 2===, ===ПЛАН ЭТАПА 2===) не меняются: их читает
        # разбор клиента и они заданы промтом.
        self.assertEqual(
            gcase.adaptive_request(case).splitlines()[0],
            "ЗАЯВКА НА АДАПТАЦИЮ ЦЕПОЧКИ ШАГОВ (адаптивный вариант)")
        self.assertEqual(
            gcase.reorder_request(case).splitlines()[0],
            "ЗАЯВКА НА КАЛИБРОВКУ ЦЕПОЧКИ ШАГОВ")
        self.assertIn("===ПЛАН ЭТАПА 2===", gcase.adaptive_request(case))

    def test_the_document_task_uses_the_flat_numbering(self):
        text = gcase.node_document_request(_decree_case(), "2.2", "J. Raine")
        # Пин переписан в v88 (`flat_chain`): задача говорит «шаг N цепочки из
        # M шагов», а строки порядка — «Шаг N) …». Пин переписан в v89
        # (`row_numbered`): N — сквозной номер шага в окне («Шаг 3» для узла
        # «2.2» четырёхшаговой цепочки), M — число постановлений ИИ.
        self.assertIn("ЗАДАЧА: вынеси постановление шаг 3 цепочки из 4 шагов — "
                      "«Об истребовании видеофиксации».", text)
        self.assertIn("ОСТАЛОСЬ ПО ПЛАНУ: Шаг 2) О возбуждении уголовного дела; "
                      "Шаг 3) Об истребовании видеофиксации", text)
        self.assertNotIn("подэтапу", text)

    def test_the_document_task_does_not_mention_the_appeal(self):
        case = _decree_case()
        _walk(case, 1)
        text = gcase.node_document_request(case, "2.2", "J. Raine")
        # Пин переписан в v88 (`flat_chain`).
        # Пин переписан в v89 (`row_numbered`): вынесенное постановление —
        # «Шаг 2».
        self.assertIn("УЖЕ ВЫНЕСЕНО ПО ДЕЛУ: Шаг 2) О возбуждении уголовного "
                      "дела", text)
        self.assertIn("не подменяй его иным постановлением или итоговым "
                      "решением по делу", text)
        # Пин переписан в v88 (`flat_chain`): служебный блок — «цепочки шагов».
        self.assertIn("Служебные блоки (проверки ситуации, цепочки "
                      "шагов, рекомендации прокурору)", text)
        self.assertNotIn("итоговым решением по обращению", text)

    def test_the_clarify_request_speaks_the_mode(self):
        text = gcase.clarify_request(_decree_case(), "2.1", "J. Raine")
        # Пин переписан в v88 (`flat_chain`, пункт 4 блока промта 1.53):
        # раунд говорит о шаге цепочки, а служебный блок — о проверке
        # ситуации (язык режима сохранён).
        # Пин переписан в v89 (`row_numbered`): раунд говорит о шаге цепочки в
        # сквозной нумерации окна — «Шаг 2».
        self.assertIn("Шаг 2 — «О возбуждении уголовного дела»", text)
        self.assertIn("дальнейший порядок цепочки шагов", text)
        self.assertIn("служебного блока проверки ситуации", text)
        self.assertNotIn("порядок этапа 2.", text)

    def test_the_chain_requests_speak_the_mode(self):
        # Пин переписан в v88 (`flat_chain`): порядок один на оба режима.
        adapt = gcase.adaptive_request(_decree_case(), "J. Raine")
        self.assertIn("ТЕКУЩИЙ ПОРЯДОК ЦЕПОЧКИ ШАГОВ (вариант", adapt)
        self.assertIn("итоговое дело подстрой под новый порядок", adapt)
        self.assertIn("блоком плана цепочки шагов", adapt)
        order = gcase.reorder_request(_decree_case(), "J. Raine")
        self.assertIn("подстрой под него итоговое дело", order)

    def test_the_review_requests_speak_the_flat_chain(self):
        # Пин переписан в v88 (`flat_chain`): в рассмотрении обращения узел
        # «2.2» — это «Шаг 3» (шаг 1 — решение по обращению), а язык режима
        # сохранён там, где он и был: «итоговым решением по обращению».
        case = _review_case()
        case.outcome = stages.STATE_ACCEPT
        text = gcase.node_document_request(case, "2.2", "J. Raine")
        self.assertIn("ЗАДАЧА: вынеси постановление шаг 3 цепочки из 4 шагов",
                      text)
        self.assertIn("ОСТАЛОСЬ ПО ПЛАНУ: Шаг 2) О возбуждении уголовного дела",
                      text)
        self.assertIn("итоговым решением по обращению", text)
        self.assertIn("ТЕКУЩИЙ ПОРЯДОК ЦЕПОЧКИ ШАГОВ (вариант",
                      gcase.adaptive_request(case))
        self.assertIn("подстрой под него итоговое дело",
                      gcase.reorder_request(case))


class DecreeFileNamingTests(unittest.TestCase):
    """Решение `file_stem_mode` = mode_stem: имя файла в нумерации режима."""

    def test_the_stem_follows_the_folder(self):
        # Пин переписан в v88 (`flat_chain`): имя файла, подпись и имя папки
        # несут ОДИН сквозной номер шага. Пин переписан в v89 (`row_numbered`):
        # узел «2.1» режима прокурора — «Шаг 2», поэтому постановление шага 2
        # имеет номер «0001-2».
        self.assertEqual(dl.file_stem("0001-2", "2.1", "", mode="decree"),
                         "0001-2 — Шаг 2")
        self.assertEqual(dl.stage_dir_name("2.1", "возбуждение УД",
                                           mode="decree"),
                         "Шаг 2 — возбуждение УД")
        self.assertEqual(dl.stage_caption("2.1", mode="decree"), "Шаг 2")
        # v89 (`rename_scope`): папка узла «1» на диске остаётся БЕЗ номера —
        # имена папок и файлов прежних выпусков не переименовываются.
        self.assertEqual(dl.stage_dir_name("1", "принятие", mode="decree"),
                         "Описание ситуации — принятие")

    def test_the_review_names_are_untouched(self):
        # Пин переписан в v88 (`flat_chain`): в рассмотрении обращения шаг
        # цепочки «2.1» показывается как «Шаг 2» (шаг 1 — решение по
        # обращению), а номер документа совпадает с номером шага.
        self.assertEqual(dl.file_stem("0002-2", "2.1", "истребование"),
                         "0002-2 — Шаг 2")
        self.assertEqual(dl.stage_caption("2.1"), "Шаг 2")
        self.assertEqual(dl.stage_dir_name("2.1", "истребование"),
                         "Шаг 2 — истребование")

    def test_the_case_stem_takes_the_mode_from_the_case(self):
        case = _decree_case()
        case.set_doc_index("2.2", 3) if hasattr(case, "set_doc_index") else None
        # Пин переписан в v89 (`row_numbered`): нумерация шагов ОДНА на оба
        # режима — узел «2.1» везде «Шаг 2» (шаг 1 режима прокурора — описание
        # ситуации, шаг 1 рассмотрения обращения — решение по обращению).
        self.assertIn("Шаг 2", gcase.node_stem(case, "2.1"))
        review = _review_case()
        self.assertIn("Шаг 2", gcase.node_stem(review, "2.1"))

    def test_the_docs_window_reads_the_mode_folder(self):
        # v83: окно «Постановления» обходило «Обращение №N» — после правки
        # хранилища (пункт 2) материал надзорного режима лежит в
        # «Постановление прокурора №N», и список остался бы пустым.
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            stage = dl.stage_dir(root, "1", "0001", "2.1", letter="Z",
                                 step_label="возбуждение УД",
                                 mode=gmodes.MODE_DECREE)
            stem = dl.file_stem("0001-2", "2.1", mode=gmodes.MODE_DECREE)
            (stage / dl.page_name(stem, 1)).write_bytes(b"png")
            items = dl.documents_on_disk(root, "1", "0001",
                                         mode=gmodes.MODE_DECREE)
            self.assertEqual(len(items), 1)
            # Пин переписан в v89 (`row_numbered`): узел «2.1» — «Шаг 2».
            self.assertIn("Шаг 2 — возбуждение УД", items[0]["caption"])
            # Узел возвращается ВНУТРЕННИМ: форма сравнивает его со своим
            # активным узлом «2.1» (`_docs_preferred_row`).
            self.assertEqual(items[0]["node"], "2.1")
            self.assertEqual(dl.documents_on_disk(root, "1", "0001"), [])

    def test_the_form_passes_its_mode_to_the_scan(self):
        body = _method(UI, DIALOG, "_refresh_docs_window")
        self.assertIn("mode=self.mode", body)


class DecreeUiWordingTests(unittest.TestCase):
    """Надписи окна — в языке режима (решение `decree_wording`)."""

    def test_the_chain_hint_does_not_promise_an_appeal(self):
        body = _method(UI, DIALOG, "_chain_hint_text")
        decree = 'return ("Прокурор сам описал ситуацию'
        # Пин переписан в v88 (`flat_chain`): подпись первого шага даёт
        # `ogp_stages.first_caption`, а не жёсткое «Этап 1».
        appeal = ('return (f"Нажмите «{ogp_stages.first_caption(case)}» — ИИ '
                  'решит "')
        self.assertIn(decree, body)
        self.assertIn(appeal, body)
        # Надзорная ветка стоит раньше — прежняя строка до неё не доходит.
        self.assertLess(body.index(decree), body.index(appeal))
        self.assertIn("цепочка шагов идёт по существу, обращение не подаётся",
                      body)

    def test_the_facts_window_lists_the_flat_steps(self):
        # Пин переписан в v88 (`flat_chain`): окно «Обстоятельства» печатает ту
        # же плоскую цепочку шагов, что и вкладка цепочки (`chain_rows`);
        # запасной путь без цепочки называет описание ситуации в надзорном
        # режиме и «Шаг 1 — …» в рассмотрении обращения.
        body = _method(UI, DIALOG, "_facts_node_rows")
        self.assertIn("ogp_stages.chain_rows(case)", body)
        self.assertIn("steps.SITUATION_WORD", body)
        self.assertIn("steps.caption_of(1)", body)
        self.assertNotIn("modes.node_display(self.mode", body)

    def test_the_pending_send_title_uses_the_flat_numbering(self):
        # Пин переписан в v88 (`flat_chain`): подпись записи отложенной
        # отправки — «Шаг N» сквозной нумерации окна.
        body = _method(UI, DIALOG, "_send_node_document")
        self.assertIn("title = steps.caption_by_case(self.case, kind) or kind",
                      body)
        self.assertNotIn("modes.node_display(self.mode, kind)", body)

    def test_the_close_button_speaks_the_mode(self):
        source = _src("ogp_stages.py")
        # v87 (`plain_close`): обе надписи — «Закрыть» одним словом.
        self.assertIn('CLOSE_CAPTION = "Закрыть"', source)
        self.assertIn('CLOSE_CAPTION_DECREE = "Закрыть"', source)
        body = _method(UI, DIALOG, "_close_case_requested")
        self.assertIn("ogp_stages.close_caption(self.case)", body)
        self.assertIn("в папке постановления прокурора", body)
        self.assertIn("цепочка постановлений пройдена, итоговое дело собрано",
                      body)
        refresh = _method(UI, DIALOG, "_refresh_main_action")
        self.assertIn("caption == ogp_stages.close_caption(self.case)", refresh)

    def test_the_legacy_folder_is_reported_not_moved(self):
        # Решение `old_case_0001` = no_migration: материал прежней версии
        # остаётся где лежал, выгрузка лишь объясняет, где его искать.
        body = _method(UI, DIALOG, "_note_legacy_case_folder")
        self.assertIn("gov.case_legacy_folder", body)
        for forbidden in ("shutil", "rename", ".replace(", "unlink", "mkdir"):
            self.assertNotIn(forbidden, body)
        self.assertIn("self._note_legacy_case_folder(case)",
                      _method(UI, DIALOG, "_use_case"))

    def test_the_first_decree_is_sent_by_the_prosecutor(self):
        # v84 (пункт 2 «Обратная свзяь.docx»): решение `decree_auto_first` =
        # keep_auto ОТМЕНЕНО новым решением `auto_first` = remove_auto —
        # автозаявки первого постановления нет, прокурор нажимает «Этап 1.1»
        # сам, как в «Рассмотреть Обращение».
        self.assertNotIn("_decree_auto_first_document", _src("main.py"))
        body = _method("main.py", "MainWindow", "_apply_gov_gap")
        self.assertIn("gov.gap.first_step_ready", body)
        # Пин переписан в v88 (`flat_chain`): статус зовёт нажать «Шаг 1».
        self.assertIn("нажмите «{shown}»", body)
        self.assertIn("gsteps.caption_by_case(case, kind)", body)


class SupplementTests(unittest.TestCase):
    """«Дополнение.txt» прочитано и учтено до закрытия v83 (`dopolnenie`)."""

    def test_the_supplement_lies_in_the_request_folder(self):
        # v84: материал v83 забран и обработан, а папка «Запрос» после ответа
        # очищается (правило v82 п.9 `request_answer_folders` + явное указание
        # пользователя в задании v84). Поэтому пин проверяет дополнение, пока
        # файл лежит, и пропускает проверку после очистки — учтённость
        # дополнения в документах выпуска проверяется тестом ниже.
        path = REPO / "Запрос" / "Дополнение.txt"
        if not path.is_file():
            self.skipTest("папка «Запрос» очищена после ответа v84")
        text = path.read_text(encoding="utf-8")
        self.assertIn("20261208-021840-3672-e1044d.7z", text)
        self.assertIn("Этап 1.1", text)

    def test_the_extra_log_lies_next_to_it(self):
        if not (REPO / "Запрос" / "Дополнение.txt").is_file():
            self.skipTest("папка «Запрос» очищена после ответа v84")
        self.assertTrue((REPO / "Запрос" /
                         "20261208-021840-3672-e1044d.7z").is_file())

    def test_the_request_folder_is_cleaned_after_the_answer(self):
        # v84: после ответа в «Запрос» остаётся только README.md.
        folder = REPO / "Запрос"
        left = sorted(item.name for item in folder.iterdir())
        self.assertEqual(left, ["README.md"],
                         "папка «Запрос» не очищена после ответа")

    def test_the_release_documents_answer_the_supplement(self):
        text = (ROOT / "ИСПРАВЛЕНИЯ_v83.md").read_text(encoding="utf-8")
        for mark in ("Пункт 5", "Дополнение.txt",
                     "20261208-021840-3672-e1044d", "decree_node_gate",
                     "decree_context", "decree_wording", "file_stem_mode",
                     "ЛОГИКА_НАДЗОРНОГО_РЕЖИМА.md"):
            self.assertIn(mark, text)

    def test_the_flow_document_exists(self):
        # Решение `decree_flow_doc` = separate_doc.
        path = ROOT / "ЛОГИКА_НАДЗОРНОГО_РЕЖИМА.md"
        self.assertTrue(path.is_file(), "нет ЛОГИКА_НАДЗОРНОГО_РЕЖИМА.md")
        text = path.read_text(encoding="utf-8")
        for mark in ("Этап 1.1", "node_state", "СВЕДЕНИЯ ПО ДЕЛУ",
                     "Закрыть постановление", "gov.auto_document.decree_first",
                     "Дело"):
            self.assertIn(mark, text)

    def test_the_prompt_explains_the_mode_numbering(self):
        text = _prompt("promt 1.48.txt")
        # Блок свёрнут в одну строку: пункт 3.1 перенесён по 78 знакам, и
        # словосочетания разъезжаются на две строки.
        block = " ".join(text[text.index("ИСПРАВЛЕНИЯ v83"):].split())
        for mark in ("3.1. Нумерация и полнота памяти дела",
                     "СИТУАЦИЯ, УСТАНОВЛЕННАЯ ПРОКУРОРОМ",
                     "ПОДЭТАП 1.N", "ОДИН И ТОТ ЖЕ шаг",
                     "Память дела в надзорном режиме печатается ПОЛНОСТЬЮ",
                     "УТОЧНЕНИЯ ПРОВЕРКИ СИТУАЦИИ"):
            self.assertIn(mark, block)
