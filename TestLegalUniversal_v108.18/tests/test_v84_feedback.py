"""tests/test_v84_feedback.py — пины выпуска v84 («Обратная свзяь.docx»).

ТЗ — выгрузка `Запрос/Постановление_84.7z`, файл «Обратная свзяь.docx»
(2 пункта), решения пользователя приняты в одном раунде уточнений:

* пункт 1 — единая папка ведомства: «Постановление FIB» с папками «FIB-ID-1»,
  «FIB-ID-2» внутри, «и так аналогично ко всем папкам» (`single_wrapper`);
  папки прежних выпусков не переносятся, а остаются видимыми (`old_folders`
  = leave);
* пункт 2 — состояние «Ждём ответ ИИ» у главной кнопки убрано ВЕЗДЕ, в обоих
  режимах: кнопка всегда показывает этап и нажимаема, ожидание — только в
  строке статуса, а от дубля защищает очередь отправки (`wait_state`
  = remove_everywhere); автозаявка ПЕРВОГО постановления отменена — прокурор
  нажимает «Этап 1.1» сам, как в «Рассмотреть Обращение» (`auto_first`
  = remove_auto);
* пункт 2 (продолжение) — заголовок окна без удвоения слова: «Постановление
  №1» / «Обращение №1» (`case_title` = drop_prefix_both);
* находки выгрузки (`side_findings` = all_three): файлы уточнения в нумерации
  режима («Уточнение 1.1-2.txt»), одна папка на узел после пересборки плана,
  имена папок этапов в именительном падеже;
* промт — выпущен `promt 1.49.txt` (копия 1.48 + блок v84), прежние промты не
  тронуты (`promt_149_full`).

PyQt6 в окружении нет, поэтому GUI-проверки ведутся по исходнику
(`ast.parse` + поиск по тексту), а поведенческие — по чистым функциям
`postanovlenie_data`, `gov_case`, `gov_modes`, `doc_layout`, `ogp_chain`,
`ogp_stages` и `pending_send`.
"""
import ast
import pathlib
import re
import tarfile
import tempfile
import unittest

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

UI = "postanovlenie_prokuror_ui.py"
DIALOG = "PostanovlenieProkuroraDialog"


def _src(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def _method(filename: str, cls_name: str, name: str) -> str:
    source = _src(filename)
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ClassDef) and node.name == cls_name:
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                        and item.name == name:
                    return ast.get_source_segment(source, item) or ""
    raise AssertionError(f"метод {cls_name}.{name} не найден в {filename}")


def _func(filename: str, name: str) -> str:
    source = _src(filename)
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                and node.name == name:
            return ast.get_source_segment(source, node) or ""
    raise AssertionError(f"функция {name} не найдена в {filename}")


def _prompt(name: str) -> str:
    path = PROMPTS / name
    if not path.exists():
        raise AssertionError(f"нет файла {path}")
    return path.read_text(encoding="utf-8")


CHAINS = [{"letter": "A",
           "title": "Вариант 1",
           "steps": [{"n": 1, "title": "О возбуждении уголовного дела"},
                     {"n": 2, "title": "Об истребовании видеофиксации"},
                     {"n": 3, "title": "О вызове на допрос"}]}]


def _decree_case(number: str = "1", doc_base: str = "0001"):
    """Дело надзорного режима — как `cases_decree/1/case.json` из выгрузки."""
    case = gcase.GovCase(number=number, appeal_raw="Ситуация, установленная "
                                                   "прокурором самостоятельно")
    case.mode = gmodes.MODE_DECREE
    case.numbering = dl.NEW_NUMBERING
    case.doc_base = doc_base
    case.apply_chains(CHAINS)
    return case


def _review_case(number: str = "1", doc_base: str = "0001"):
    """Дело рассмотрения обращения: принято, цепочка получена."""
    case = gcase.GovCase(number=number, appeal_raw="Прошу провести проверку")
    case.mode = gmodes.MODE_REVIEW
    case.numbering = dl.NEW_NUMBERING
    case.doc_base = doc_base
    case.outcome = stages.STATE_ACCEPT
    case.apply_chains(CHAINS)
    return case


def _png(folder: pathlib.Path, name: str) -> pathlib.Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_bytes(b"\x89PNG\r\n\x1a\n")
    return path


# --------------------------------------------------------------------------- #
#  Отметки выпуска
# --------------------------------------------------------------------------- #

class FrozenReleaseMarksTests(unittest.TestCase):
    """Отметки v84 заморожены в своей папке; в выпуске v85 — отметки v85.

    Пин переписан в v85 (правило §3 п.2–3): «отметки текущей папки» поднимаются
    на новую версию, а строки про ЗАМОРОЖЕННЫЙ выпуск v84 проверяются по папке
    `TestLegalUniversal_v84/`, а не по текущей.
    """

    FROZEN = REPO / "TestLegalUniversal_v84"

    def test_frozen_folder_keeps_the_v84_marks(self):
        if not (self.FROZEN / "config.py").is_file():
            self.skipTest("папка прежнего выпуска не найдена рядом")
        text = (self.FROZEN / "config.py").read_text(encoding="utf-8")
        self.assertIn('CURRENT_VERSION = "2.40.0"', text)
        self.assertIn('RELEASE_DATE = "2026-12-08"', text)
        for name in ("diagnostics.py", "native_browser.py"):
            frozen = (self.FROZEN / name).read_text(encoding="utf-8")
            self.assertIn("universal-embedded-v84", frozen)
        build = (self.FROZEN / "СБОРКА_NUITKA.txt").read_text(encoding="utf-8")
        self.assertIn("2.40.0.0", build)
        self.assertIn("TestLegalUniversal_v84", build)
        self.assertIn("(v84)", build)

    def test_current_folder_carries_the_v88_marks(self):
        self.assertEqual(config.CURRENT_VERSION, "2.48.0")
        self.assertEqual(config.RELEASE_DATE, "2026-12-13")
        self.assertEqual(config.TRIAL_DAYS, 30)
        self.assertIn("universal-embedded-v92", _src("diagnostics.py"))
        self.assertIn('release="universal-embedded-v92"',
                      _src("native_browser.py"))
        script = _src("build_nuitka_standalone.ps1")
        self.assertIn('"--file-version=2.48.0.0"', script)
        self.assertIn('"--product-version=2.48.0.0"', script)
        build = _src("СБОРКА_NUITKA.txt")
        self.assertIn("2.48.0.0", build)
        # Пин переписан в v92: отметка выпуска в записке сборки
        # поднимается вместе с папкой — теперь это v92.
        self.assertIn("(v92)", build)
        self.assertNotIn("(v85)", build)

    def test_v84_documents_survive_in_the_current_folder(self):
        self.assertTrue((ROOT / "ИСПРАВЛЕНИЯ_v84.md").is_file())
        text = (ROOT / "ИСПРАВЛЕНИЯ_v84.md").read_text(encoding="utf-8")
        for mark in ("Пункт 1", "Пункт 2", "single_wrapper", "old_folders",
                     "wait_state", "auto_first", "case_title", "side_findings",
                     "Постановление FIB", "Ждём ответ ИИ", "promt 1.49.txt"):
            self.assertIn(mark, text)
        readme = _src("README.md")
        self.assertIn("**v84**", readme)
        # блок v85 — первый, блок v84 сохранён следом дословно
        self.assertLess(readme.index("**v85**"), readme.index("**v84**"))

    def test_the_release_archive_carries_the_v84_documents(self):
        archive = REPO / "Ответ" / "TestLegalUniversal_v92_полная_версия.tar.gz"
        if not archive.is_file():
            self.skipTest("архив выпуска ещё не собран")
        with tarfile.open(archive) as pack:
            names = pack.getnames()
        prefix = "TestLegalUniversal_v92/"
        for required in ("ИСПРАВЛЕНИЯ_v84.md", "tests/test_v84_feedback.py"):
            self.assertIn(prefix + required, names)
        self.assertFalse(any("data/law_base" in name for name in names))
        for old in (REPO / "Ответ" / "TestLegalUniversal_v84_полная_версия.tar.gz",
                    REPO / "Ответ" / "TestLegalUniversal_v83_полная_версия.tar.gz"):
            self.assertFalse(old.exists(),
                             f"папка «Ответ» не очищена: {old.name}")


class PromptReleaseTests(unittest.TestCase):
    """`promt 1.49.txt` не тронут; действующий промт v85 — `promt 1.50.txt`.

    Пин переписан в v85: прежние промты не меняются (правило §3 п.6), а блок v84
    теперь проверяется в промте v85, который несёт его дословно.
    """

    def test_the_v84_prompt_is_untouched(self):
        text = _prompt("promt 1.49.txt")
        self.assertIn("Версия промта: 1.49.", text.splitlines()[0])
        self.assertIn("ИСПРАВЛЕНИЯ v84", text)
        self.assertNotIn("ИСПРАВЛЕНИЯ v85", text)
        self.assertNotIn("ds@insideofdead", text)
        self.assertTrue((PROMPTS / "promt 1.48.txt").is_file())

    def test_the_current_prompt_carries_the_v84_block(self):
        text = _prompt("promt 1.50.txt")
        self.assertIn("Версия промта: 1.50.", text.splitlines()[0])
        boundary = text.rindex("Далее правила проекта и нормативная база:")
        self.assertLess(text.index("ИСПРАВЛЕНИЯ v85"), boundary)
        self.assertLess(text.index("ИСПРАВЛЕНИЯ v84"), boundary)
        self.assertLess(text.index("ИСПРАВЛЕНИЯ v83"), boundary)
        self.assertIn("ИТОГОВОЕ ДЕЛО И РЕЖИМ НАДЗОРНОЙ ДЕЯТЕЛЬНОСТИ (v81)", text)
        self.assertIn("[1. ОРИЕНТАЦИЯ НА ШАБЛОН.TXT", text)

    def test_the_v84_block_keeps_its_rules(self):
        text = _prompt("promt 1.49.txt")
        block = text[text.index("ИСПРАВЛЕНИЯ v84"):]
        for mark in ("Постановление FIB", "FIB-ID-1", "FIB-ID-2",
                     "Постановление прокурора", "Обращение",
                     "устарел и не применяется", "не переносит",
                     "Этап 1.1", "ЖДЁМ ОТВЕТ ИИ", "Автозаявка первого",
                     "очередью отправки", "Уточнение 1.1-2.txt",
                     "именительному падежу", "Постановление №1"):
            self.assertIn(mark, block)

    def test_the_request_first_line_is_untouched(self):
        # Правило v83 (`decree_wording`): первая строка заявок и маркеры
        # блоков читаются дословно — блок промта их не меняет.
        source = _src("ogp_chain.py")
        for marker in ("CLARIFY_START", "CLARIFY_END", "PLAN_START", "PLAN_END"):
            self.assertIn(marker, source)
        self.assertIn('PLAN_START = "===ПЛАН ЭТАПА 2==="', source)


# --------------------------------------------------------------------------- #
#  Пункт 1: единая папка ведомства и дела (`single_wrapper`)
# --------------------------------------------------------------------------- #

class SingleWrapperTests(unittest.TestCase):
    """«Постановление FIB» одна на все выдачи — «и так аналогично ко всем»."""

    def test_department_wrappers_have_no_number(self):
        for profile in pdoc.DEPARTMENTS:
            self.assertNotIn("№", profile.folder_name)
            self.assertIn("№", profile.folder_prefix)
        self.assertEqual(pdoc.DEPARTMENT_FIB_PROFILE.folder_name,
                         "Постановление FIB")
        self.assertEqual(pdoc.DEPARTMENT_LSPD_PROFILE.folder_name,
                         "Постановление LSPD")
        self.assertEqual(pdoc.DEPARTMENT_LSCSD_PROFILE.folder_name,
                         "Постановление LSCSD")

    def test_folder_name_ignores_the_document_number(self):
        self.assertEqual(pdoc.iad_folder_name("FIB-ID-1"), "Постановление FIB")
        self.assertEqual(pdoc.iad_folder_name("FIB-ID-2"), "Постановление FIB")
        self.assertEqual(pdoc.iad_folder_name("FIB-ID-12", "FIB"),
                         "Постановление FIB")
        self.assertEqual(pdoc.iad_folder_name("LSPD-IAD-7"),
                         "Постановление LSPD")
        self.assertEqual(pdoc.iad_folder_name(""), "Постановление LSCSD")

    def test_legacy_names_still_carry_the_number(self):
        self.assertEqual(pdoc.legacy_iad_folder_name("FIB-ID-1"),
                         "Постановление FIB №1")
        self.assertEqual(pdoc.legacy_iad_folder_name("FIB-ID-12", "FIB"),
                         "Постановление FIB №12")
        self.assertEqual(pdoc.legacy_iad_folder_name("LSPD-IAD-7"),
                         "Постановление LSPD №7")

    def test_two_issuances_share_one_wrapper(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = pdoc.doc_folder(tmp, "FIB-ID-1", department_key="FIB")
            second = pdoc.doc_folder(tmp, "FIB-ID-2", department_key="FIB")
            self.assertEqual(first.parent.name, "Постановление FIB")
            self.assertEqual(first.parent, second.parent)
            self.assertEqual([first.name, second.name],
                             ["FIB-ID-1", "FIB-ID-2"])
            self.assertEqual(len(list(first.parent.iterdir())), 2)

    def test_case_wrappers_have_no_number(self):
        self.assertEqual(pdoc.appeal_folder_name("1"), "Постановление по обращению ОГП")
        self.assertEqual(pdoc.appeal_folder_name(""), "Постановление по обращению ОГП")
        self.assertEqual(pdoc.decree_folder_name("1"),
                         "Постановление по ситуации ОГП")
        self.assertEqual(pdoc.legacy_appeal_folder_name("1"), "Обращение №1")
        self.assertEqual(pdoc.legacy_decree_folder_name("1"),
                         "Постановление прокурора №1")

    def test_mode_wrappers_have_no_number(self):
        for mode in ("decree", "review", ""):
            self.assertNotIn("№", gmodes.folder_name(mode))
        self.assertEqual(gmodes.folder_name("decree"),
                         "Постановление по ситуации ОГП")
        self.assertEqual(gmodes.folder_name("review"), "Постановление по обращению ОГП")
        self.assertEqual(gmodes.legacy_folder("decree", "1"),
                         "Постановление прокурора №1")
        self.assertEqual(gmodes.legacy_folder("review", "2"), "Обращение №2")

    def test_case_dir_lies_in_the_single_wrapper(self):
        with tempfile.TemporaryDirectory() as tmp:
            decree = dl.case_dir(tmp, "1", "0001", mode="decree")
            review = dl.case_dir(tmp, "2", "0002")
            self.assertEqual(decree.parts[-2:], ("Постановление по ситуации ОГП",
                                                 "0001"))
            self.assertEqual(review.parts[-2:], ("Постановление по обращению ОГП", "0002"))
            old = dl.legacy_case_dir(tmp, "1", "0001", mode="decree")
            self.assertEqual(old.parts[-2:], ("Постановление прокурора №1",
                                              "0001"))

    def test_two_decree_cases_share_the_wrapper_on_disk(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp) / "postanovleniya"
            first = gcase.node_folder(root, _decree_case("1", "0001"), "2.1",
                                      "О возбуждении уголовного дела")
            second = gcase.node_folder(root, _decree_case("2", "0002"), "2.1",
                                       "О возбуждении уголовного дела")
            self.assertEqual(first.parts[-4:-2], ("Постановление по ситуации ОГП",
                                                  "0001"))
            self.assertEqual(second.parts[-4:-2], ("Постановление по ситуации ОГП",
                                                   "0002"))
            wrapper = root / "Постановление по ситуации ОГП"
            self.assertEqual(sorted(item.name for item in wrapper.iterdir()),
                             ["0001", "0002"])

    def test_the_department_switch_shows_the_single_wrapper(self):
        source = _src("postanovlenie_ui.py")
        self.assertIn("self.profile.folder_name", source)
        self.assertNotIn("self.profile.folder_prefix}N", source)


class OldFoldersStayTests(unittest.TestCase):
    """`old_folders` = leave: старый материал виден, но не переносится."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self._tmp.name) / "postanovleniya"
        self.root.mkdir(parents=True)
        self.addCleanup(self._tmp.cleanup)

    def test_new_and_legacy_material_are_both_listed(self):
        _png(self.root / "Постановление по ситуации ОГП" / "0001" / "Цепочка A"
             / "Этап 1.1 — возбуждение УД",
             "0001-2 — Этап 1.1 — стр. 1.png")
        _png(self.root / "Постановление прокурора №1" / "0001" / "Цепочка A"
             / "Этап 1.2 — видеофиксация",
             "0001-3 — Этап 1.2 — стр. 1.png")
        items = dl.documents_on_disk(self.root, "1", "0001", mode="decree")
        self.assertEqual([item["caption"] for item in items],
                         ["0001-2 · Этап 1.1 — возбуждение УД",
                          "0001-3 · Этап 1.2 — видеофиксация"])
        self.assertEqual([item["legacy"] for item in items], [False, True])
        self.assertEqual([item["node"] for item in items], ["2.1", "2.2"])

    def test_the_same_folder_is_not_listed_twice(self):
        _png(self.root / "Обращение №2" / "0002" / "Цепочка A"
             / "Этап 2.1 — возбуждение УД",
             "0002-2 — Этап 2.1 — стр. 1.png")
        items = dl.documents_on_disk(self.root, "2", "0002")
        self.assertEqual(len(items), 1)
        self.assertTrue(items[0]["legacy"])
        self.assertEqual(items[0]["number"], "0002-2")

    def test_a_legacy_case_without_a_common_number_is_listed(self):
        _png(self.root / "Обращение №1" / "AG-1" / "этап-1 — принятие",
             "AG-1_Постановление_Этап_1_принятие_стр. 1.png")
        items = dl.documents_on_disk(self.root, "1")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["caption"], "AG-1 · этап-1 — принятие")
        self.assertEqual(items[0]["number"], "")

    def test_other_cases_of_the_shared_wrapper_are_not_listed(self):
        _png(self.root / "Обращение" / "0001" / "Этап 1 — принятие",
             "0001-1 — Этап 1 — стр. 1.png")
        _png(self.root / "Обращение" / "0002" / "Этап 1 — принятие",
             "0002-1 — Этап 1 — стр. 1.png")
        items = dl.documents_on_disk(self.root, "1", "0001")
        self.assertEqual([item["number"] for item in items], ["0001-1"])

    def test_the_legacy_folder_is_reported_not_moved(self):
        body = _method(UI, DIALOG, "_note_legacy_case_folder")
        self.assertIn("gov.case_legacy_folder", body)
        self.assertIn("modes.legacy_folder(legacy_mode, number)", body)
        self.assertIn("modes.MODE_REVIEW, modes.MODE_DECREE", body)
        for forbidden in ("shutil", "rename", "unlink", "mkdir"):
            self.assertNotIn(forbidden, body)

    def test_purge_removes_only_empty_folders(self):
        store = gcase.GovCaseStore(self.root, mode=gmodes.MODE_REVIEW)
        phantom = gcase.GovCase(number="3", status=gcase.STATUS_NEW,
                                doc_base="0003")
        store.save(phantom, force=True)
        (self.root / "Обращение" / "0003").mkdir(parents=True)
        (self.root / "Обращение №3").mkdir(parents=True)
        real = gcase.GovCase(number="1", appeal_raw="текст обращения",
                             doc_base="0001")
        store.save(real)
        kept = self.root / "Обращение №1" / "AG-1"
        kept.mkdir(parents=True)
        (kept / "Обращение.txt").write_text("текст", encoding="utf-8")

        purged = store.purge_empty()

        self.assertIn("3", purged)
        self.assertNotIn("1", purged)
        self.assertFalse((self.root / "Обращение" / "0003").exists())
        self.assertFalse((self.root / "Обращение №3").exists())
        # общая обёртка и материал прежней версии остаются
        self.assertTrue((self.root / "Обращение").is_dir())
        self.assertTrue(kept.is_dir())

    def test_the_store_knows_both_names(self):
        decree = gcase.GovCaseStore(self.root, mode=gmodes.MODE_DECREE)
        self.assertEqual(decree.wrapper_name(), "Постановление по ситуации ОГП")
        self.assertEqual(decree.legacy_folder_name("1"),
                         "Постановление прокурора №1")
        review = gcase.GovCaseStore(self.root, mode=gmodes.MODE_REVIEW)
        self.assertEqual(review.wrapper_name(), "Постановление по обращению ОГП")
        self.assertEqual(review.legacy_folder_name("2"), "Обращение №2")


# --------------------------------------------------------------------------- #
#  Пункт 2: состояния «Ждём ответ ИИ» больше нет (`wait_state`)
# --------------------------------------------------------------------------- #

class NoWaitingStateTests(unittest.TestCase):
    """Кнопка всегда показывает этап и нажимаема — в обоих режимах."""

    def setUp(self):
        self.refresh = _method(UI, DIALOG, "_refresh_main_action")
        self.sent = _method(UI, DIALOG, "_mark_request_sent")

    def test_the_button_never_says_it_is_waiting(self):
        self.assertNotIn('"Ждём ответ ИИ"', self.refresh)
        self.assertNotIn("setText(\"Ждём", self.refresh)
        self.assertIn("self.form_btn.setText(caption)", self.refresh)

    def test_the_button_is_not_disabled_by_the_waiting_mark(self):
        self.assertNotIn("setEnabled(False)", self.refresh)
        self.assertNotIn("setEnabled(False)", self.sent)
        # доступность решает состояние узла, как и прежде
        self.assertIn('bool(node.get("can_run"))', self.refresh)

    def test_the_waiting_mark_goes_to_the_hint_and_the_status_line(self):
        self.assertIn("waiting_for_answer", self.refresh)
        self.assertIn("hint = ((hint + \" \" if hint else \"\")", self.refresh)
        self.assertIn("self.status.setText(", self.sent)
        self.assertIn("self._refresh_main_action()", self.sent)
        self.assertIn("self.waiting_for_answer = str(what or \"\")", self.sent)

    def test_the_rule_is_the_same_in_both_modes(self):
        # Ожидание не разбирается по режимам: между отметкой и подписью
        # кнопки нет ни ветки `is_decree`, ни досрочного `return`.
        mark = 'waiting = str(getattr(self, "waiting_for_answer", "") or "")'
        self.assertIn(mark, self.refresh)
        tail = self.refresh[self.refresh.index(mark):]
        tail = tail[:tail.index("self.form_btn.setText(caption)")]
        self.assertNotIn("modes.is_decree", tail)
        self.assertNotIn("return", tail)
        self.assertNotIn("modes.is_decree", self.sent)

    def test_any_answer_clears_the_waiting_mark(self):
        body = _method(UI, DIALOG, "refresh_case")
        self.assertNotIn('== "Проверка ИИ"', body)
        self.assertIn("self.note_answer_received()", body)
        note = _method(UI, DIALOG, "note_answer_received")
        self.assertIn('self.waiting_for_answer = ""', note)

    def test_the_badge_is_still_refreshed(self):
        self.assertIn("ogp_stages.overall_badge(self.case)", self.refresh)
        self.assertIn("ogp_stages.node_caption(self.case)", self.refresh)

    def test_the_first_decree_step_is_pressable(self):
        # Логика цепочки как в «Рассмотреть Обращение»: после ответа с
        # цепочкой кнопка «Этап 1.1» доступна — автозаявка не нужна.
        decree = _decree_case()
        state = stages.node_state(decree, "2.1")
        self.assertTrue(state["can_run"], state["hint"])
        review = _review_case()
        self.assertTrue(stages.node_state(review, "2.1")["can_run"])

    def test_the_strict_order_is_kept(self):
        # `wait_state` не ломает порядок v67: второй подэтап закрыт, пока
        # первый не выполнен.
        case = _decree_case()
        self.assertFalse(stages.node_state(case, "2.2")["can_run"])
        case.set_work_node("2.1", answer="ответ ИИ", done=True)
        self.assertTrue(stages.node_state(case, "2.2")["can_run"])

    def test_the_dossier_step_is_reachable(self):
        # Пин переписан в v88 (`flat_chain`, `ai_decides_final_step`): подпись
        # последнего шага несёт номер («Шаг 8 — Дело»), поэтому шаг «Дело»
        # определяется признаком `ogp_stages.dossier_step`, а не сравнением
        # подписей.
        self.assertIn("ogp_stages.dossier_step(self.case)", self.refresh)
        run = _method(UI, DIALOG, "_run_main_action")
        self.assertIn("_dossier_build_requested()", run)
        self.assertIn("ogp_stages.dossier_step(self.case)", run)


class NoAutoFirstTests(unittest.TestCase):
    """`auto_first` = remove_auto: первый запрос отправляет прокурор."""

    def test_the_auto_first_helper_is_gone(self):
        source = _src("main.py")
        self.assertNotIn("_decree_auto_first_document", source)
        self.assertNotIn("gov.auto_document.decree_first", source)

    def test_the_gap_answer_invites_the_prosecutor(self):
        body = _method("main.py", "MainWindow", "_apply_gov_gap")
        self.assertIn("gov.gap.first_step_ready", body)
        # Пин переписан в v88 (`flat_chain`): статус зовёт нажать «Шаг 1».
        self.assertIn("нажмите «{shown}»", body)
        self.assertIn("gsteps.caption_by_case(case, kind)", body)
        self.assertIn("dialog.refresh_case(case)", body)
        self.assertNotIn("note_request_queued(", body)
        self.assertNotIn("_auto_document_request(", body)

    def test_the_form_opens_the_chain_tab_and_names_the_step(self):
        body = _method(UI, DIALOG, "_goto_chain_after_intake")
        self.assertIn("modes.is_decree(self.mode)", body)
        self.assertIn("self.tabs.setCurrentIndex(1)", body)
        self.assertIn("выберите вариант и нажмите «", body)
        self.assertIn("ogp_stages.node_caption(self.case)", body)

    def test_the_next_step_is_still_automatic(self):
        # Отменена только автозаявка ПЕРВОГО постановления: документ узла
        # после ответа ИИ клиент запрашивает сам, как прежде.
        source = _src("main.py")
        self.assertIn("_auto_document_request(", source)
        body = _func("main.py", "_auto_document_request")
        self.assertIn("case.auto_document_due(kind)", body)
        self.assertIn("gov.auto_document.queued", body)

    def test_the_first_step_follows_the_plan(self):
        case = _decree_case()
        self.assertEqual(case.next_work_step(), 1)
        self.assertEqual(gmodes.node_display("decree", "2.1"), "1.1")


class DoubleSendGuardTests(unittest.TestCase):
    """Защита от дубля — очередью отправки, а не недоступной кнопкой."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def _record(self, text: str = "заявка", node: str = "2.1"):
        return psend.build_record(
            kind="document", request_text=text, message_text="текст в чат",
            source_path="Заявка (Этап 1.1).txt", case_number="1",
            stage_kind=gcase.STAGE_MEASURE, stage_index=1,
            doc_type="О вызове на допрос", document_kind="gov",
            mode=gmodes.MODE_DECREE, node_kind=node,
            title="Этап 1.1 · Постановление №1")

    def test_the_same_request_is_not_sent_twice(self):
        first, _ = psend.enqueue(self.root, self._record())
        self.assertEqual(first, "saved")
        second, _ = psend.enqueue(self.root, self._record())
        self.assertEqual(second, "duplicate")
        self.assertEqual(psend.queue_len(self.root), 0)

    def test_a_changed_request_goes_to_the_queue(self):
        psend.enqueue(self.root, self._record())
        mode, _ = psend.enqueue(self.root, self._record("заявка после правки"))
        self.assertEqual(mode, "queued")
        self.assertEqual(psend.queue_len(self.root), 1)

    def test_the_modes_are_different_targets(self):
        psend.enqueue(self.root, self._record())
        other = self._record()
        other["mode"] = gmodes.MODE_REVIEW
        mode, _ = psend.enqueue(self.root, other)
        self.assertEqual(mode, "queued")

    def test_the_clarify_layer_keeps_its_own_guard(self):
        run = _method(UI, DIALOG, "_run_main_action")
        self.assertIn("self._clarify_waiting_for(clarify)", run)
        self.assertIn("уже отправлена", run)


# --------------------------------------------------------------------------- #
#  Пункт 3: заголовок окна без удвоения слова (`case_title`)
# --------------------------------------------------------------------------- #

class CaseTitleTests(unittest.TestCase):
    """«Постановление №1» / «Обращение №1» — без общего слова перед ссылкой."""

    def test_the_hardcoded_heading_is_gone(self):
        build = _method(UI, DIALOG, "_build")
        self.assertNotIn('self._label("Постановление", "Title")', build)
        self.assertIn('self.case_title = self._label("", "Title")', build)

    def test_the_title_is_the_case_reference(self):
        body = _method(UI, DIALOG, "_refresh_case_view")
        self.assertIn("self.case_title.setText(", body)
        self.assertIn("self._case_ref(", body)

    def test_the_document_window_template_is_the_reference(self):
        for mode in ("decree", "review"):
            self.assertEqual(gmodes.text(mode, "document_window"),
                             "{case_ref}")
        # Пин переписан в v89 (`window_names`): заголовок окна документов —
        # «Ситуация №1».
        self.assertEqual(gmodes.document_window_title("decree", "1"),
                         "Ситуация №1")
        self.assertEqual(gmodes.document_window_title("review", "1"),
                         "Обращение №1")

    def test_no_doubled_word_in_the_titles(self):
        for mode in ("decree", "review"):
            title = gmodes.document_window_title(mode, "1")
            self.assertNotIn("Постановление Постановление", title)
            self.assertNotIn("Обращение Обращение", title)
            self.assertEqual(len(title.split()), 2)
        build = _method(UI, DIALOG, "_build")
        head = build[build.index("head = QHBoxLayout()"):]
        head = head[:head.index("root.addLayout(head)")]
        self.assertEqual(head.count('"Title"'), 1)

    def test_the_case_reference_follows_the_mode(self):
        # Пин переписан в v89 (решение пользователя `window_names`): дело
        # режима прокурора — описанная им ситуация. Прежнее «Постановление №1»
        # спорило с постановлениями шагов («0001-2», «0001-3», …).
        self.assertEqual(gmodes.case_ref("decree", "1"), "Ситуация №1")
        self.assertEqual(gmodes.case_ref("review", "1"), "Обращение №1")
        body = _method(UI, DIALOG, "_case_ref")
        self.assertIn("modes.case_ref(self.mode, value)", body)


# --------------------------------------------------------------------------- #
#  Находка 1: файлы уточнения в нумерации режима
# --------------------------------------------------------------------------- #

class ClarifyFileNumberingTests(unittest.TestCase):
    """«Уточнение 1-2.txt» — метка плоской цепочки шагов (v88)."""

    def test_the_label_follows_the_flat_numbering(self):
        # Пин переписан в v88 (решение пользователя `flat_chain`): метка раунда
        # печатается СКВОЗНЫМ номером шага одной цепочки, а не нумерацией
        # режима (`decree_wording` v83/v84 отменено). Размер цепочки обязателен:
        # без него служебные узлы «3» и «dossier» номера не получают.
        # Пин переписан в v89 (решение пользователя `row_numbered`): метка
        # раунда ОДНА на оба режима — узел «2.1» везде «Шаг 2», поэтому
        # «2-2»/«2-3»; служебный узел «3» — «Шаг 6» при цепочке из 4 шагов.
        self.assertEqual(gcase.clarify_shown_label("2.1", 0, "decree", 4), "2-2")
        self.assertEqual(gcase.clarify_shown_label("2.1", 1, "decree", 4), "2-3")
        self.assertEqual(gcase.clarify_shown_label("2.4", 0, "decree", 4), "5-2")
        self.assertEqual(gcase.clarify_shown_label("2.1", 0, "review", 4), "2-2")
        self.assertEqual(gcase.clarify_shown_label("2.1", 0), "2-2")
        self.assertEqual(gcase.clarify_shown_label("3", 0, "decree", 4), "6-2")
        self.assertEqual(gcase.clarify_shown_label("3", 0, "review", 4), "6-2")
        # Раунд узла «1» режима прокурора (описание ситуации) — «1-2».
        self.assertEqual(gcase.clarify_shown_label("1", 0, "decree", 4), "1-2")

    def test_the_request_file_name_follows_the_flat_numbering(self):
        # Пин переписан в v89 (`row_numbered`): имя файла заявки раунда несёт
        # ту же метку, что и окно, — в обоих режимах.
        self.assertEqual(gcase.clarify_request_name("2.1", 0, "decree", 4),
                         "Уточнение 2-2.txt")
        self.assertEqual(gcase.clarify_request_name("2.1", 1, "decree", 4),
                         "Уточнение 2-3.txt")
        self.assertEqual(gcase.clarify_request_name("2.1", 0),
                         "Уточнение 2-2.txt")
        self.assertEqual(gcase.clarify_request_name("3", 0, "decree", 4),
                         "Уточнение 6-2.txt")
        self.assertEqual(gcase.clarify_request_name("1", 0, "decree", 4),
                         "Уточнение 1-2.txt")

    def test_the_answer_file_is_named_the_same_way(self):
        body = _method("main.py", "MainWindow", "_apply_gov_clarify")
        # Пин переписан в v88 (`flat_chain`): имя файла ответа раунда считает
        # `gov_steps.plan_size`, иначе метка осталась бы служебной.
        self.assertIn("name = pcases.clarify_request_name(", body)
        self.assertIn("gsteps.plan_size(case))", body)
        self.assertIn('(name[:-4] + " (ИИ-ответ).txt")', body)

    def test_the_form_uses_the_flat_numbering(self):
        body = _method(UI, DIALOG, "_send_clarify_request")
        self.assertIn("ogp_stages.shown_clarify_label(", body)
        # Пин переписан в v88 (`flat_chain`): форма передаёт размер цепочки.
        self.assertIn("request_name = cases.clarify_request_name(", body)
        self.assertIn("steps.plan_size(self.case))", body)
        note = _method(UI, DIALOG, "_clarify_answer_file_note")
        self.assertIn("ogp_stages.shown_clarify_label(self.case, label)", note)

    def test_the_storage_numbering_is_untouched(self):
        # Внутри дела раунд по-прежнему привязан к узлу «2.1».
        case = _decree_case()
        self.assertEqual(ochain.clarify_round_label("2.1", 0), "2.1-2")
        self.assertEqual(case.clarify_round_label("2.1"), "2.1-2")


# --------------------------------------------------------------------------- #
#  Находка 2: одна папка на узел
# --------------------------------------------------------------------------- #

class OneFolderPerNodeTests(unittest.TestCase):
    """Пересборка плана не плодит вторую папку того же узла."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self._tmp.name) / "postanovleniya"
        self.root.mkdir(parents=True)
        self.addCleanup(self._tmp.cleanup)

    def test_the_node_folder_survives_a_plan_rebuild(self):
        case = _decree_case()
        # Пин переписан в v89 (`row_numbered`): узел «2.3» — «Шаг 4».
        first = gcase.node_folder(self.root, case, "2.3", "О вызове на допрос")
        self.assertTrue(first.name.startswith("Шаг 4"), first.name)
        # ИИ пересобрал порядок: шаг 3 теперь называется иначе
        case.work_chains[0]["steps"][2]["title"] = \
            "О привлечении лица в качестве обвиняемого"
        second = gcase.node_folder(self.root, case, "2.3",
                                   "О привлечении лица в качестве "
                                   "обвиняемого")
        # Пин переписан в v92 (решение пользователя `rename_delete`, п.6, п.8,
        # п.17 и п.19 «Обратная связь.docx» выгрузки «Постановление_92.7z»:
        # «Папка «Шаг 2 — видеофиксация» я отказался от видеофиксации – внутри
        # лежит постановление «О возбуждении уголовного дела», изменяй
        # название шага, удаляй если шаг не был реализован»). Папка у узла
        # по-прежнему ОДНА — второй каталог не заводится (правило v84 в силе),
        # но имя у неё фактическое: папка переименовывается вместе с файлами.
        self.assertEqual(second.name,
                         "Шаг 4 — привлечение-лица-в-качестве-обвиняемого")
        chain_dir = second.parent
        self.assertEqual(chain_dir.name, "Цепочка A")
        self.assertEqual([item.name for item in chain_dir.iterdir()
                          if item.is_dir()],
                         ["Шаг 4 — привлечение-лица-в-качестве-обвиняемого"])
        self.assertFalse(first.exists(), "папка с прежним именем осталась")

    def test_the_reuse_is_reported(self):
        body = _method("gov_case.py", "GovCase", "stage_folder_v66")
        self.assertIn("gov.node_folder.reused", body)
        self.assertIn("self._node_folder_in_use(folder, kind, mode)", body)
        scan = _method("gov_case.py", "GovCase", "_node_folder_in_use")
        self.assertIn('dl.stage_dir_name(kind, "", mode=mode,', scan)
        self.assertIn("plan_size=len(self.current_plan() or [])", scan)
        self.assertIn('item.name.startswith(prefix + " — ")', scan)

    def test_the_guess_does_not_take_a_neighbour_node(self):
        case = _decree_case()
        gcase.node_folder(self.root, case, "2.1",
                          "О возбуждении уголовного дела")
        guess = gcase.node_folder_guess(self.root, case, "1", "0001-1")
        # Пин переписан в v88 (`flat_chain`, `ai_names_first_step_decree`):
        # узел «1» надзорного режима — описание ситуации, шага цепочки у него
        # нет, поэтому его папка называется «Описание ситуации» и не ловит
        # папку первого шага («Шаг 1 — возбуждение УД»).
        self.assertTrue(guess.name.startswith("Описание ситуации"), guess.name)
        self.assertNotIn("Шаг 1", guess.name)

    def test_the_answer_folder_is_the_request_folder(self):
        case = _decree_case()
        request = gcase.node_folder(self.root, case, "2.1",
                                    "О возбуждении уголовного дела")
        guess = gcase.node_folder_guess(self.root, case, "2.1", "0001-2")
        self.assertEqual(request, guess)


# --------------------------------------------------------------------------- #
#  Находка 3: имена папок этапов в именительном падеже
# --------------------------------------------------------------------------- #

class NominativeFolderNamesTests(unittest.TestCase):
    """«Этап 1.3 — вызов-на-допрос», а не «вызове-на-допрос»."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self._tmp.name) / "postanovleniya"
        self.root.mkdir(parents=True)
        self.addCleanup(self._tmp.cleanup)

    def test_every_known_step_has_a_nominative_form(self):
        self.assertEqual(set(ochain.STEP_NOMINATIVE), set(ochain.STEP_KINDS))
        for kind, title in ochain.STEP_NOMINATIVE.items():
            self.assertFalse(title.startswith(("О ", "Об ", "От ")), kind)
            self.assertNotIn("  ", title)

    def test_the_known_titles_are_converted(self):
        self.assertEqual(ochain.step_folder_word("О вызове на допрос"),
                         "вызов на допрос")
        self.assertEqual(ochain.step_folder_word("Об истребовании информации"),
                         "истребование информации")
        self.assertEqual(
            ochain.step_folder_word("О внесении изменений в постановление"),
            "внесение изменений в постановление")
        self.assertEqual(
            ochain.step_folder_word("О завершении уголовного дела и передаче "
                                    "его в окружной суд"),
            "завершение уголовного дела и передача его в окружной суд")

    def test_an_unknown_title_loses_the_preposition(self):
        self.assertEqual(
            ochain.step_folder_word("О привлечении лица в качестве "
                                    "обвиняемого"),
            "привлечение лица в качестве обвиняемого")
        self.assertEqual(ochain.step_folder_word("О запросе личного дела"),
                         "запрос личного дела сотрудника")

    def test_an_unknown_word_is_kept_as_is(self):
        # Список закрытый: незнакомое слово клиент не «угадывает».
        self.assertEqual(ochain.step_folder_word("О кваживании сотрудника"),
                         "кваживании сотрудника")
        self.assertEqual(ochain.step_folder_word(""), "")
        self.assertEqual(ochain.step_folder_word("Дополнительное соглашение"),
                         "Дополнительное соглашение")

    def test_the_folder_name_is_nominative(self):
        case = _decree_case()
        case.work_chains[0]["steps"][2]["title"] = \
            "О привлечении лица в качестве обвиняемого"
        folder = gcase.node_folder(self.root, case, "2.3",
                                   "О привлечении лица в качестве обвиняемого")
        # Пин переписан в v89 (`row_numbered`): узел «2.3» — «Шаг 4».
        self.assertEqual(folder.name,
                         "Шаг 4 — привлечение-лица-в-качестве-обвиняемого")
        self.assertNotIn("привлечении", folder.name)

    def test_the_known_step_keeps_its_short_label(self):
        case = _decree_case()
        self.assertEqual(gcase.node_step_label(case, "2.3"), "допрос")
        self.assertEqual(gcase.node_step_label(case, "2.1"),
                         "возбуждение УД")

    def test_the_label_comes_from_the_current_plan(self):
        # После пересборки плана шаг живёт в текущем порядке, а `work_plan`
        # мог отстать — подпись папки берётся из текущего плана.
        case = _decree_case()
        case.work_plan = []
        self.assertEqual(gcase.node_step_label(case, "2.2"), "видеофиксация")

    def test_the_unknown_step_falls_back_to_the_nominative_slug(self):
        case = _decree_case()
        case.work_chains[0]["steps"][0]["title"] = "О вызове на допрос"
        case.work_plan = []
        label = gcase.node_step_label(case, "2.9",
                                      "О привлечении лица в качестве "
                                      "обвиняемого")
        self.assertEqual(label, "привлечение-лица-в-качестве-обвиняемого")

    def test_the_file_stem_keeps_the_agreed_form(self):
        # v83 (`file_stem_mode`): метка подэтапа живёт в имени ПАПКИ, а имя
        # файла остаётся согласованным — «0001-3 — Этап 1.3 — стр. 1.png».
        # v87 (`first_doc_index_one`): в надзорном режиме узел «1» (проверка
        # ситуации) постановления не печатает, поэтому третье постановление
        # цепочки — «0001-3», а не «0001-4» (прежний номер резервировался за
        # несуществующим «принятием»). Согласованность имени файла с меткой
        # папки — прежняя.
        case = _decree_case()
        # Пин переписан в v89 (решение `row_numbered`): узел «2.3» режима
        # прокурора — «Шаг 4» (шаг 1 — описание ситуации), поэтому четвёртое
        # постановление цепочки — «0001-4 — Шаг 4», папка — «Шаг 4 — допрос».
        # Пин переписан в v91 (решение пользователя `doc_ordinal`, выгрузка
        # «Постановление_91.7z»: «документ ПЕРВЫЙ по очереди, а номер 0001-2 —
        # тут номер „-2“ вместо „-1“»): суффикс номера документа — его
        # ПОРЯДКОВЫЙ номер, а в постановлении по ситуации Шаг 1 (описание
        # ситуации) постановления не печатает, поэтому документ Шага 4 —
        # «0001-3». Номер ШАГА в имени сохранён («Шаг 4»), как и папка.
        stem = gcase.node_stem(case, "2.3", "0001-4", "О вызове на допрос")
        self.assertEqual(stem, "0001-3 — Шаг 4")
        folder = gcase.node_folder(self.root, case, "2.3",
                                   "О вызове на допрос")
        self.assertEqual(folder.name, "Шаг 4 — допрос")
        self.assertNotIn("вызове", folder.name)


if __name__ == "__main__":
    unittest.main()
