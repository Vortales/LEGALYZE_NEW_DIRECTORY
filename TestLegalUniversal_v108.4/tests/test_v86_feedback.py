# -*- coding: utf-8 -*-
"""v86 — выпуск по боевой выгрузке «Постановление_86.7z» (08.12.2026).

Обратная связь пользователя — шесть пунктов (`/tmp/feedback86.txt`, дословно):

1. «Прими к сведению, но не упоминай нигде данную информацию по правилам
   внутри статик = ID карта = удостоверение № = номер ОПЗ. Поэтому когда я
   говорю у сотрудника с номером ОПЗ №1000, считай это и номер удостоверения и
   номер ID карты. А то если ты обратишь внимание, то ИИ задает данный вопрос
   несколько раз» → решение `same_number_names`: один номер — одно упоминание,
   а равенство названий не печатается ни в .png, ни в .html, ни в заявке;
2. «Удали «Направление дела» вставь это в вопросы «Уточнение» … то есть
   уточнять до, а не после» → решения `remove_all_harvest_from_clarify`
   (раунд и модуль `gov_direction.py` удалены), `memory_only` (ответы
   прокурора живут в памяти дела), `block_plus_field` (тот же ответ — разделом
   «УТОЧНЕНИЯ …» в заявке «Дела» и служебной строкой поля «Решение
   прокурора»), `marked_service_lines` (строки помечены «Ответ прокурора (…)»),
   `dedupe_and_keep` (одна строка на ответ, строки не теряются, когда поле
   перезаписывает ИИ), `migrate_to_memory` (`case.direction` старых дел
   переносится в память), `reason_for_adaptation` (отказ прокурора от шага —
   повод пересобрать остаток цепочки);
3. «DJA-08122026JR-01.html не содержит гиперссылок в материалах, запрашивай в
   уточнении прямые ссылки, так они необходимы, все что необходимы» → решения
   `any_url_context` (ссылки из всех раундов уточнения и всех полей памяти),
   `dossier_node_both` (блокирующий раунд на узле «Дела» в обоих режимах),
   `once_per_case_blocking` (один раз на дело, заявка ждёт ответа),
   `clarify_file_in_folder` (файл «Уточнение дела.txt» в папке дела),
   `one_try_then_plain` (одна попытка «Дела-уточнения», дальше раздел VI
   текстом);
4. «Взять в пример подэтап 2.1 раунд 2.1-4 в нем появились вопросы но кнопка
   «Отправить ответы» не активна» → решение `reopen_on_new_round`: новый раунд
   с вопросами снимает прежнее «Достаточно»;
5. «После формирования «Дело» очищай браузер, а не оставляй его» → решение
   `fresh_chat_after_dossier`: чистый чат планируется и после «Дела»;
6. «Задавай уточняющие вопросы, чтобы я понимал, что ты понимаешь» → пять
   раундов вопросов до реализации, 23 решения; промт — `promt 1.51.txt`
   (копия 1.50 + блок v86), прежние промты не тронуты.

PyQt6 в окружении нет, поэтому GUI-проверки ведутся по исходнику
(`ast.parse` + поиск по тексту), а поведенческие — по чистым функциям
`gov_case`, `dossier`, `ogp_stages`, `postanovlenie_prokuror_data` и
`pending_send`.
"""
import ast
import pathlib
import tarfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
REPO = ROOT.parent
PROMPTS = REPO / "Для новой версии" / "Текущий промт"
ANSWER = REPO / "Ответ"

import config  # noqa: E402
import doc_layout as dl  # noqa: E402
import dossier  # noqa: E402
import gov_case as gcase  # noqa: E402
import gov_modes as gmodes  # noqa: E402
import ogp_stages  # noqa: E402
import pending_send as psend  # noqa: E402
import postanovlenie_data as pdata  # noqa: E402
import postanovlenie_prokuror_data as gdata  # noqa: E402

MAIN = "main.py"
UI = "postanovlenie_prokuror_ui.py"
DIALOG = "PostanovlenieProkuroraDialog"
WINDOW = "MainWindow"

PROGRAM_ARCHIVE = "TestLegalUniversal_v92_полная_версия.tar.gz"
MATERIAL_ARCHIVE = "Документы_выпуска_v86.tar.gz"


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


# --------------------------------------------------------------------------- #
#  Материал выгрузки: дословные строки «Постановление_86.7z»
# --------------------------------------------------------------------------- #

#: Пункт 1: один номер сотрудника, напечатанный ИИ дважды под разными
#: названиями («ИИ-документ.txt» подэтапа 1.1, резолютивная часть).
POINT_ONE = (
    "Возбудить уголовное дело в отношении сотрудника Полицейского департамента "
    "г. Лос-Сантос с идентификационным знаком № 1000 (ID-карта № 1000) по "
    "признакам преступлений, предусмотренных частью 2 статьи 16.1.1 и частью 1 "
    "статьи 15.6 Уголовного кодекса штата San-Andreas.")
POINT_ONE_CLEAN = POINT_ONE.replace(" (ID-карта № 1000)", "")

#: Тот же дефект в описательной части: «с идентификационным номером (ОПЗ) 1000
#: (номер ID-карты 1000)».
ESTABLISHED_ONE = (
    "07.12.2026 в 16:00 прокурором выявлен факт нарушения законодательства со "
    "стороны сотрудника Полицейского департамента г. Лос-Сантос с "
    "идентификационным номером (ОПЗ) 1000 (номер ID-карты 1000). Указанный "
    "сотрудник отказался предоставить видеофиксацию задержания.")
ESTABLISHED_ONE_CLEAN = ESTABLISHED_ONE.replace(
    " (номер ID-карты 1000)", "").replace("идентификационным номером (ОПЗ) 1000",
                                          "идентификационным номером (ОПЗ) 1000")

#: Третий пункт постановления: номер назван один раз, а рядом — другое лицо
#: (руководство подразделения). Такой текст менять нельзя.
POINT_THREE = (
    "Уведомить о принятом решении сотрудника Полицейского департамента "
    "г. Лос-Сантос с идентификационным знаком № 1000 и руководство "
    "Полицейского департамента г. Лос-Сантос в порядке части 3 статьи 33 "
    "Процессуального кодекса штата San-Andreas.")

#: Шапка ответа ИИ из «Заявка (Этап 2.2).txt»: номер сотрудника повторён
#: отдельной строкой-меткой «Удостоверение: 1000», а номер прокурора — свой.
ANSWER_HEAD = """ПОСТАНОВЛЕНИЕ
Номер: 0001-2
Дата: 08.12.2026
Вид документа: О возбуждении уголовного дела
Постановление вынес: Jonathan Raine
Должность: Прокурор
Удостоверение прокурора: 198632
Город: г. Лос-Сантос
Предмет обращения: Надзорная деятельность Офиса Генерального прокурора штата Сан-Андреас
В отношении: Сотрудника Полицейского департамента г. Лос-Сантос (ID-карта № 1000)
Удостоверение: 1000
Отдел сотрудника: LOS SANTOS POLICE DEPARTMENT
Дата и время события: 07.12.2026 в 16:00
Место события: Допросная комната участка Полицейского департамента г. Лос-Сантос"""

#: Пункт 3: прямая ссылка, которую прокурор дал в ответе на уточнение раунда
#: 2.1-2 (`work_chains.0.nodes.2.1.clarify.rounds.0.answers.1.own`), а в раздел
#: «VI. МАТЕРИАЛЫ ДЕЛА» страницы `DJA-08122026JR-01.html` она не попала.
MATERIAL_LINK = "https://youtu.be/88HVoEYULf8"

CHAINS = [{"letter": "Z",
           "title": "Вариант 1",
           "steps": [{"n": 1, "title": "О возбуждении уголовного дела"},
                     {"n": 2, "title": "Об истребовании видеофиксации"},
                     {"n": 3, "title": "О передаче дела в суд"}]}]


def _decree_case(number: str = "1", doc_base: str = "0001"):
    """Дело надзорного режима — как `cases_decree/1/case.json` из выгрузки."""
    case = gcase.GovCase(number=number, appeal_raw="Ситуация, установленная "
                                                   "прокурором самостоятельно")
    case.mode = gmodes.MODE_DECREE
    case.numbering = dl.NEW_NUMBERING
    case.doc_base = doc_base
    case.adaptive = True
    case.apply_chains(CHAINS)
    return case


def _review_case(number: str = "1", doc_base: str = "0001"):
    """Дело «Рассмотреть Обращение»: принято, цепочка получена."""
    case = gcase.GovCase(number=number, appeal_raw="Прошу провести проверку")
    case.mode = gmodes.MODE_REVIEW
    case.numbering = dl.NEW_NUMBERING
    case.doc_base = doc_base
    case.adaptive = True
    case.apply_chains(CHAINS)
    return case


def _answered_case(link: str = MATERIAL_LINK):
    """Дело с раундом уточнения 2.1-2, в ответе которого есть ссылка (п.3)."""
    case = _decree_case()
    case.apply_clarify_answer("2.1", "Сведений пока недостаточно")
    case.set_clarify_answers("2.1", [
        {"n": 1, "question": "Кто присутствовал при отказе?",
         "chosen": ["Адвокат"], "own": "", "text": ""},
        {"n": 2, "question": "Есть ли видеозапись задержания?",
         "chosen": [], "own": f"Да, {link}", "text": ""}])
    return case


# --------------------------------------------------------------------------- #
#  Отметки выпуска
# --------------------------------------------------------------------------- #

class ReleaseMarksTests(unittest.TestCase):
    """2.42.0 / `universal-embedded-v88` — во всех местах."""

    def test_version_and_dates_in_config(self):
        self.assertEqual(config.CURRENT_VERSION, "2.48.0")
        self.assertEqual(config.RELEASE_DATE, "2026-12-13")
        self.assertEqual(config.TRIAL_DAYS, 30)

    def test_release_revision(self):
        self.assertIn("universal-embedded-v92", _src("diagnostics.py"))
        self.assertIn('release="universal-embedded-v92"',
                      _src("native_browser.py"))
        self.assertNotIn("universal-embedded-v85", _src("diagnostics.py"))
        self.assertNotIn("universal-embedded-v85", _src("native_browser.py"))

    def test_build_scripts(self):
        script = _src("build_nuitka_standalone.ps1")
        self.assertIn('"--file-version=2.48.0.0"', script)
        self.assertIn('"--product-version=2.48.0.0"', script)
        build = _src("СБОРКА_NUITKA.txt")
        self.assertIn("2.48.0.0", build)
        self.assertIn("TestLegalUniversal_v92", build)
        # Пин переписан в v92: отметка выпуска в записке сборки
        # поднимается вместе с папкой — теперь это v92.
        self.assertIn("(v92)", build)

    def test_previous_release_stays_frozen(self):
        old = REPO / "TestLegalUniversal_v85" / "config.py"
        if not old.exists():
            self.skipTest("папка прежнего выпуска не найдена рядом")
        self.assertIn('CURRENT_VERSION = "2.41.0"',
                      old.read_text(encoding="utf-8"))
        self.assertIn("universal-embedded-v85",
                      (REPO / "TestLegalUniversal_v85" / "diagnostics.py")
                      .read_text(encoding="utf-8"))

    def test_fixes_document_exists(self):
        path = ROOT / "ИСПРАВЛЕНИЯ_v86.md"
        self.assertTrue(path.exists(), "нет ИСПРАВЛЕНИЯ_v86.md")
        text = path.read_text(encoding="utf-8")
        for mark in ("Пункт 1", "Пункт 2", "Пункт 3", "Пункт 4", "Пункт 5",
                     "Пункт 6", "same_number_names",
                     "remove_all_harvest_from_clarify", "memory_only",
                     "block_plus_field", "marked_service_lines",
                     "dedupe_and_keep", "migrate_to_memory",
                     "reason_for_adaptation", "any_url_context",
                     "dossier_node_both", "once_per_case_blocking",
                     "clarify_file_in_folder", "one_try_then_plain",
                     "reopen_on_new_round", "fresh_chat_after_dossier",
                     "Постановление_86.7z", "promt 1.51.txt",
                     "gov_direction", "Уточнение дела.txt"):
            self.assertIn(mark, text)

    def test_readme_carries_the_v86_block_first(self):
        text = _src("README.md")
        self.assertIn("**v86**", text)
        self.assertIn("2.42.0", text)
        for mark in ("same_number_names", "remove_all_harvest_from_clarify",
                     "memory_only", "block_plus_field", "marked_service_lines",
                     "dedupe_and_keep", "migrate_to_memory",
                     "reason_for_adaptation", "any_url_context",
                     "dossier_node_both", "once_per_case_blocking",
                     "clarify_file_in_folder", "one_try_then_plain",
                     "reopen_on_new_round", "fresh_chat_after_dossier",
                     "promt 1.51.txt", PROGRAM_ARCHIVE, MATERIAL_ARCHIVE):
            self.assertIn(mark, text)
        # блок нового выпуска — первый, блоки прежних сохранены
        self.assertLess(text.index("**v86**"), text.index("**v85**"))
        self.assertLess(text.index("**v85**"), text.index("**v84**"))
        self.assertRegex(text, r"Ran \d{4} — OK")


# --------------------------------------------------------------------------- #
#  Пункт 1: один номер сотрудника — одно упоминание
# --------------------------------------------------------------------------- #

class SameNumberDedupeTests(unittest.TestCase):
    """`same_number_names`: дубль номера под другим названием убирается."""

    def test_the_material_point_loses_the_second_mention(self):
        cleaned = gdata.dedupe_number_mentions(POINT_ONE)
        self.assertEqual(cleaned, POINT_ONE_CLEAN)
        self.assertEqual(cleaned.count("1000"), 1)

    def test_the_material_established_loses_the_parenthetical_copy(self):
        cleaned = gdata.dedupe_number_mentions(ESTABLISHED_ONE)
        self.assertEqual(cleaned.count("1000"), 1)
        self.assertIn("с идентификационным номером (ОПЗ) 1000.", cleaned)
        self.assertNotIn("номер ID-карты", cleaned)

    def test_a_single_mention_with_another_person_is_untouched(self):
        # № 1000 назван один раз, а рядом — руководство подразделения: резать
        # нечего, текст обязан остаться дословным.
        self.assertEqual(gdata.dedupe_number_mentions(POINT_THREE), POINT_THREE)

    def test_two_different_numbers_are_never_merged(self):
        text = ("Сотрудник с ОПЗ № 1000 и сотрудник с ОПЗ № 2000, "
                "удостоверение № 1000")
        cleaned = gdata.dedupe_number_mentions(text)
        self.assertIn("1000", cleaned)
        self.assertIn("2000", cleaned)

    def test_two_people_with_their_own_numbers_are_untouched(self):
        text = ("(ID-карта № 1000) уведомить Иванова, (ID-карта № 2000) "
                "уведомить Петрова")
        self.assertEqual(gdata.dedupe_number_mentions(text), text)

    def test_dates_and_document_numbers_are_not_touched(self):
        for text in ("ПОСТАНОВЛЕНИЕ № 0001-2 от 08.12.2026",
                     "Приказ № 152 от 07.12.2026 в 16:00",
                     "назначить штраф 5000 рублей",
                     "удостоверение № 198632 прокурора Jonathan Raine"):
            self.assertEqual(gdata.dedupe_number_mentions(text), text)

    def test_a_placeholder_instead_of_a_number_is_not_touched(self):
        text = "(идентификационные данные подлежат установлению)"
        self.assertEqual(gdata.dedupe_number_mentions(text), text)

    def test_an_empty_text_stays_empty(self):
        self.assertEqual(gdata.dedupe_number_mentions(""), "")
        self.assertEqual(gdata.dedupe_number_mentions(None), "")

    def test_a_group_inside_one_pair_of_brackets_is_kept_whole(self):
        text = "привлечь сотрудника (удостоверение № 1000, ID-карта № 1000)"
        cleaned = gdata.dedupe_number_mentions(text)
        self.assertEqual(cleaned.count("1000"), 2, cleaned)


class SplitGovSubjectTests(unittest.TestCase):
    """Номер уезжает в своё поле, а из «В отношении» disappears второй раз."""

    def test_the_number_moves_to_its_own_field(self):
        name, ident = gdata.split_gov_subject(
            "Сотрудника ПД г. Лос-Сантос (ID-карта № 1000)", "")
        self.assertEqual(name, "Сотрудника ПД г. Лос-Сантос")
        self.assertEqual(ident, "1000")

    def test_the_qualifier_chain_is_cut_whole(self):
        name, ident = gdata.split_gov_subject(
            "Сотрудника ПД г. Лос-Сантос с идентификационным знаком № 1000", "")
        self.assertEqual(name, "Сотрудника ПД г. Лос-Сантос")
        self.assertEqual(ident, "1000")

    def test_a_plain_name_keeps_its_own_identifier(self):
        name, ident = gdata.split_gov_subject("Marcus Nomad", "85028")
        self.assertEqual(name, "Marcus Nomad")
        self.assertEqual(ident, "85028")

    def test_a_conjunction_between_two_mentions_is_absorbed(self):
        name, ident = gdata.split_gov_subject(
            "Сотрудника LSPD с ОПЗ № 1000 и с удостоверением № 1000", "")
        self.assertEqual(name, "Сотрудника LSPD с ОПЗ № 1000")
        self.assertEqual(ident, "1000")

    def test_an_unknown_person_has_no_identifier(self):
        name, ident = gdata.split_gov_subject("Неизвестное лицо", "")
        self.assertEqual(name, "Неизвестное лицо")
        self.assertEqual(ident, "")

    def test_an_enumeration_of_two_people_is_not_cut(self):
        # пин v70 `test_requisites_enumerate_every_person`: у каждого лица свой
        # опознаватель внутри значения, а поле номера относится к одному из
        # них — «В отношении» обязано сохранить обоих.
        value = ("Сотрудник LSCSD с ОПЗ № 2283; сотрудник ОГП с "
                 "удостоверением № 14278")
        name, ident = gdata.split_gov_subject(value, "2283")
        self.assertEqual(name, value)
        self.assertEqual(ident, "2283")

    def test_a_composite_identifier_field_is_not_reduced_to_digits(self):
        name, ident = gdata.split_gov_subject("Иванов Иван; Петров Пётр",
                                              "2283; 14278")
        self.assertEqual(name, "Иванов Иван; Петров Пётр")
        self.assertEqual(ident, "2283; 14278")


class DocumentFieldsAreCleanedTests(unittest.TestCase):
    """Проводка правила: поля документа и пункты «ПОСТАНОВИЛ»."""

    def test_the_dataclass_cleans_the_subject_and_the_points(self):
        doc = gdata.PostanovlenieProkurora(
            subject_name="Сотрудника ПД г. Лос-Сантос (ID-карта № 1000)",
            subject_id="", established=ESTABLISHED_ONE,
            points=[POINT_ONE, POINT_THREE])
        self.assertEqual(doc.subject_name, "Сотрудника ПД г. Лос-Сантос")
        self.assertEqual(doc.subject_id, "1000")
        self.assertEqual(doc.established.count("1000"), 1)
        rows = doc.decision_points()
        self.assertEqual(rows[0], POINT_ONE_CLEAN)
        self.assertEqual(rows[1], POINT_THREE)

    def test_set_cleans_the_value_written_later(self):
        doc = gdata.PostanovlenieProkurora()
        doc.set("subject_name", "Сотрудника ПД г. Лос-Сантос (ID-карта № 1000)")
        self.assertEqual(doc.subject_name, "Сотрудника ПД г. Лос-Сантос")
        self.assertEqual(doc.subject_id, "1000")
        doc.set("established", ESTABLISHED_ONE)
        self.assertEqual(doc.established.count("1000"), 1)

    def test_the_rule_is_not_printed_anywhere(self):
        # «не упоминай нигде данную информацию» — равенство названий живёт в
        # подсказке форм и в промте, но не в заявках, документах и деле.
        case = _answered_case()
        case.set_dossier(need="yes")
        texts = [dossier.dossier_request(case, "Jonathan Raine",
                                         number="DJA-08122026JR-01",
                                         mode=case.mode),
                 gcase.node_request(case, "2.1", "Jonathan Raine"),
                 gdata.PostanovlenieProkurora(
                     subject_name="Сотрудника ПД (ID-карта № 1000)",
                     established=ESTABLISHED_ONE,
                     points=[POINT_ONE]).to_chat_txt()]
        for text in texts:
            self.assertNotIn("статик = ID", text)
            self.assertNotIn(gdata.ID_SAME_NUMBER_HINT, text)


class RepeatedLabelLinesTests(unittest.TestCase):
    """Строка «Удостоверение: 1000» не печатается рядом с «В отношении: …»."""

    def test_the_material_answer_head_loses_the_duplicate_line(self):
        cleaned = gdata.drop_repeated_id_label_lines(ANSWER_HEAD)
        self.assertNotIn("\nУдостоверение: 1000\n", cleaned)
        self.assertIn("В отношении: Сотрудника Полицейского департамента "
                      "г. Лос-Сантос (ID-карта № 1000)", cleaned)

    def test_the_prosecutor_number_stays(self):
        cleaned = gdata.drop_repeated_id_label_lines(ANSWER_HEAD)
        self.assertIn("Удостоверение прокурора: 198632", cleaned)
        self.assertIn("Постановление вынес: Jonathan Raine", cleaned)

    def test_other_label_lines_are_untouched(self):
        cleaned = gdata.drop_repeated_id_label_lines(ANSWER_HEAD)
        for line in ("Номер: 0001-2", "Дата: 08.12.2026",
                     "Город: г. Лос-Сантос",
                     "Отдел сотрудника: LOS SANTOS POLICE DEPARTMENT",
                     "Дата и время события: 07.12.2026 в 16:00"):
            self.assertIn(line, cleaned)

    def test_a_number_not_named_before_is_kept(self):
        text = "В отношении: Иванова И.И.\nУдостоверение: 14278"
        self.assertEqual(gdata.drop_repeated_id_label_lines(text), text)

    def test_the_rule_reaches_the_request_echo_and_the_field(self):
        body = _func("ogp_stages.py", "answer_for_context")
        self.assertIn("drop_repeated_id_label_lines", body)
        pretty = _func("ogp_stages.py", "pretty_answer")
        self.assertIn("drop_repeated_id_label_lines", pretty)

    def test_forms_explain_that_one_number_is_enough(self):
        hint = pdata.ID_SAME_NUMBER_HINT
        self.assertEqual(gdata.ID_SAME_NUMBER_HINT, hint)
        for word in ("ОПЗ", "ID-карта", "удостоверение"):
            self.assertIn(word, hint)
        self.assertIn("pdata.ID_SAME_NUMBER_HINT", _src("postanovlenie_ui.py"))
        appeal = _src("ogp_appeal_ui.py")
        self.assertIn("import postanovlenie_data as pdata", appeal)
        self.assertEqual(appeal.count("pdata.ID_SAME_NUMBER_HINT"), 2)


# --------------------------------------------------------------------------- #
#  Пункт 2: раунд «Направление дела» удалён
# --------------------------------------------------------------------------- #

class DirectionRoundRemovedTests(unittest.TestCase):
    """`remove_all_harvest_from_clarify`: модуля, окна и блока в заявке нет."""

    def test_the_module_is_deleted(self):
        self.assertFalse((ROOT / "gov_direction.py").exists())

    def test_no_direction_api_is_left_in_the_product(self):
        for name in (MAIN, UI, "gov_case.py", "dossier.py", "ogp_stages.py",
                     "postanovlenie_prokuror_ui.py"):
            text = _src(name)
            for mark in ("gov_direction", "direction_answered",
                         "set_direction", "open_direction",
                         "with_direction_block", "direction_block",
                         "direction_due", "_gov_direction_gate",
                         "_on_gov_direction_answered"):
                self.assertNotIn(mark, text, f"{name}: остался {mark}")

    def test_the_case_has_no_direction_field(self):
        case = _decree_case()
        self.assertFalse(hasattr(case, "direction"))
        self.assertNotIn("direction", case.to_dict())

    def test_requests_of_both_modes_carry_no_choice_block(self):
        for case, text in (
                (_decree_case(),
                 gcase.gap_request(_decree_case(), "Jonathan Raine",
                                   round2=True)),
                (_review_case(),
                 gcase.intake_request(_review_case(), "Jonathan Raine",
                                      mode=gmodes.MODE_REVIEW))):
            self.assertNotIn("ДЕЛО НАПРАВЛЯЕТСЯ В (выбор прокурора", text)
            self.assertNotIn("СЛЕДУЮЩИЕ ШАГИ (выбор прокурора", text)
            self.assertNotIn("ЧЕГО ПРОКУРОР ОТКЛОНИЛ", text)

    def test_the_chain_request_is_not_gated_by_the_form(self):
        body = _method(UI, DIALOG, "_send_gap_chains_request")
        self.assertNotIn("direction_due", body)
        self.assertIn("text = cases.intake_request(", body)

    def test_the_dossier_request_keeps_only_the_v81_destination_line(self):
        case = _decree_case()
        case.own_decision = "Направить материал в окружной суд"
        text = dossier.dossier_request(case, "Jonathan Raine",
                                       number="DJA-08122026JR-01",
                                       mode=case.mode)
        self.assertIn("ДЕЛО НАПРАВЛЯЕТСЯ В (выбор прокурора — повторите "
                      "дословно): Окружной Суд штата Сан-Андреас", text)
        self.assertEqual(text.count("ДЕЛО НАПРАВЛЯЕТСЯ В"), 1)
        self.assertFalse(hasattr(dossier, "direction_destination"))


class ProsecutorAnswersInMemoryTests(unittest.TestCase):
    """`memory_only` + `block_plus_field` + `marked_service_lines`."""

    def test_answers_of_every_round_are_collected(self):
        case = _answered_case()
        rows = case.prosecutor_answer_rows()
        self.assertEqual(len(rows), 2)
        self.assertEqual([row["n"] for row in rows], [1, 2])
        self.assertEqual(rows[0]["node"], "2.1")
        # Пин переписан в v88 (`flat_chain`, `one_round_before_and_after`):
        # узел хранится служебным («2.1»), а метка раунда печатается плоской —
        # «1-2» (единое правило `gov_steps.shown_round_label`).
        # Пин переписан в v89 (`row_numbered`): метка узла «2.1» — «2-2».
        self.assertEqual(rows[0]["label"], "2-2")
        self.assertIn(MATERIAL_LINK, rows[1]["text"])

    def test_answers_become_marked_service_lines(self):
        case = _answered_case()
        lines = case.prosecutor_answer_lines()
        # Пин переписан в v88 (пункт 5 блока промта 1.53, решения `flat_chain`
        # и `one_round_before_and_after`): служебная строка памяти дела говорит
        # СКВОЗНЫМ номером шага и плоской меткой раунда — «уточнение шага 1,
        # раунд 1-2», а не нумерацией режима «1.1-2».
        # Пин переписан в v89 (`row_numbered`): узел «2.1» — «шаг 2», метка
        # раунда «2-2» — одна на оба режима.
        self.assertEqual(lines[0], "Ответ прокурора (уточнение шага 2, "
                                   "раунд 2-2, вопрос 1): Адвокат")
        self.assertEqual(lines[1], "Ответ прокурора (уточнение шага 2, "
                                   f"раунд 2-2, вопрос 2): Да, {MATERIAL_LINK}")

    def test_answers_are_written_into_the_prosecutor_decision(self):
        case = _answered_case()
        self.assertEqual(case.own_decision,
                         "\n".join(case.prosecutor_answer_lines()))

    def test_one_answer_is_one_line(self):
        # `dedupe_and_keep`: повторная запись того же раунда строки не множит.
        case = _answered_case()
        first = case.own_decision
        case.set_clarify_answers("2.1", [
            {"n": 1, "question": "Кто присутствовал при отказе?",
             "chosen": ["Адвокат"], "own": "", "text": ""},
            {"n": 2, "question": "Есть ли видеозапись задержания?",
             "chosen": [], "own": f"Да, {MATERIAL_LINK}", "text": ""}])
        self.assertEqual(case.own_decision, first)
        self.assertEqual(case.own_decision.count(MATERIAL_LINK), 1)

    def test_the_ai_text_does_not_erase_the_service_lines(self):
        case = _answered_case()
        case.remember_ai_facts_with_answers(
            {"own_decision": "Возбудить уголовное дело и принять его "
                             "к производству."})
        self.assertIn("Возбудить уголовное дело", case.own_decision)
        for line in case.prosecutor_answer_lines():
            self.assertIn(line, case.own_decision)

    def test_the_prosecutor_edit_stays_his_own(self):
        case = _answered_case()
        case.remember_ai_facts_with_answers({"own_decision": "Текст ИИ"})
        case.own_decision = "Текст ИИ изменён прокурором\n" + \
            "\n".join(case.prosecutor_answer_lines())
        self.assertIn("own_decision", case.own_facts())

    def test_an_old_case_json_moves_the_choice_into_memory(self):
        # `migrate_to_memory`: дело v85 с отвеченным раундом направления.
        case = gcase.GovCase.from_dict({
            "number": "9", "appeal_raw": "текст",
            "mode": gmodes.MODE_DECREE,
            "direction": {"asked": True,
                          "answers": {
                              "destination":
                                  "Офис Генерального прокурора штата "
                                  "Сан-Андреас",
                              "court": "Нет — передача дела в суд не нужна"},
                          "destination":
                              "Офис Генерального прокурора штата Сан-Андреас"}})
        self.assertFalse(hasattr(case, "direction"))
        self.assertIn(gcase.MIGRATED_DIRECTION_PREFIX, case.own_decision)
        self.assertIn("адресат дела): Офис Генерального прокурора штата "
                      "Сан-Андреас", case.own_decision)
        self.assertIn("передача дела в суд): Нет", case.own_decision)
        # адресат ищется по памяти дела, как в v81
        self.assertEqual(dossier.destination_from_texts(
            *case.prosecutor_texts()),
            "Офис Генерального прокурора штата Сан-Андреас")

    def test_a_case_without_the_field_is_accepted(self):
        case = gcase.GovCase.from_dict({"number": "7", "appeal_raw": "текст"})
        self.assertEqual(case.dossier_links, {})
        self.assertEqual(case.migrated_answers, [])
        self.assertEqual(case.own_decision, "")
        broken = gcase.GovCase.from_dict({"number": "7", "direction": "нет"})
        self.assertEqual(broken.migrated_answers, [])


class DeclinedStepAdaptationTests(unittest.TestCase):
    """`reason_for_adaptation`: отказ прокурора — повод пересобрать остаток."""

    def test_the_decline_is_read_from_the_last_round(self):
        case = _answered_case()
        case.apply_clarify_answer("2.2", "Сведений пока недостаточно")
        case.set_clarify_answers("2.2", [
            {"n": 1, "question": "Нужно ли истребовать видеофиксацию?",
             "chosen": [], "own": "Нет, не нужно — запись уже приложена",
             "text": ""}])
        self.assertEqual(ogp_stages.declined_next_step(case, "2.2"),
                         "Нет, не нужно — запись уже приложена")

    def test_the_decline_becomes_the_adaptation_reason(self):
        case = _answered_case()
        case.apply_clarify_answer("2.2", "Сведений пока недостаточно")
        case.set_clarify_answers("2.2", [
            {"n": 1, "question": "Нужно ли вызывать лицо на допрос?",
             "chosen": [], "own": "Не требуется", "text": ""}])
        case.work_adapt_pending = True
        reason = ogp_stages.adaptive_reason(case)
        # Пин переписан в v88 (решение `flat_chain`): повод называет шаг
        # плоской цепочки, а исключается ШАГ. Пин переписан в v89 (решение
        # пользователя `row_numbered`): узел «2.2» — «Шаг 3» в обоих режимах.
        self.assertIn("прокурор отклонил следующий шаг в уточнении Шага 3",
                      reason)
        self.assertIn("Не требуется", reason)
        self.assertIn("шаг из остатка цепочки исключается", reason)
        self.assertIn("в порядке цепочки шагов", reason)

    def test_a_positive_answer_is_not_a_decline(self):
        case = _answered_case()
        self.assertEqual(ogp_stages.declined_next_step(case, "2.1"), "")
        case.work_adapt_pending = True
        self.assertNotIn("отклонил", ogp_stages.adaptive_reason(case))

    def test_the_reason_reaches_the_request(self):
        case = _answered_case()
        case.apply_clarify_answer("2.2", "Сведений пока недостаточно")
        case.set_clarify_answers("2.2", [
            {"n": 1, "question": "Нужно ли истребовать видеофиксацию?",
             "chosen": [], "own": "Не нужно", "text": ""}])
        case.work_adapt_pending = True
        text = gcase.clarify_request(case, "2.2", "Jonathan Raine")
        self.assertIn("ПОВОД ПЕРЕСОБРАТЬ ОСТАТОК ЦЕПОЧКИ", text)
        self.assertIn("прокурор отклонил следующий шаг", text)


# --------------------------------------------------------------------------- #
#  Пункт 3: прямые ссылки на материалы дела
# --------------------------------------------------------------------------- #

class MemoryLinksTests(unittest.TestCase):
    """`any_url_context`: ссылка из ответа уточнения — память дела."""

    def test_the_material_link_is_found_in_the_clarify_answer(self):
        case = _answered_case()
        self.assertIn(MATERIAL_LINK, dossier.memory_links(case))

    def test_the_link_keeps_the_words_of_the_prosecutor(self):
        case = _answered_case()
        rows = dossier.clarify_answer_link_rows(case)
        self.assertEqual(len(rows), 1)
        link, context = rows[0]
        self.assertEqual(link, MATERIAL_LINK)
        # Пин переписан в v88 (`flat_chain`): метка раунда в строке ссылки —
        # плоская, а не в нумерации режима («1.1-2»). Пин переписан в v89
        # (`row_numbered`): узел «2.1» — «Шаг 2», метка «2-2» в обоих режимах.
        self.assertIn("Уточнение 2-2", context)
        self.assertIn("Есть ли видеозапись задержания?", context)

    def test_two_links_of_one_domain_stay_separate(self):
        case = _decree_case()
        case.apply_clarify_answer("2.1", "Сведений пока недостаточно")
        case.set_clarify_answers("2.1", [
            {"n": 1, "question": "Дайте ссылку на первую запись",
             "chosen": [], "own": "https://youtu.be/88HVoEYULf8", "text": ""},
            {"n": 2, "question": "Дайте ссылку на вторую запись",
             "chosen": [], "own": "https://youtu.be/DGFMUYgu6_g", "text": ""}])
        links = dossier.memory_links(case)
        self.assertEqual(len(links), 2)
        rows = dossier.clarify_answer_link_rows(case)
        self.assertEqual([row[0] for row in rows], links)

    def test_the_request_carries_the_clarify_answers_and_the_links(self):
        case = _answered_case()
        case.set_dossier(need="yes")
        text = dossier.dossier_request(case, "Jonathan Raine",
                                       number="DJA-08122026JR-01",
                                       mode=case.mode)
        # Пин переписан в v88 (решение пользователя `flat_chain`): раздел
        # памяти дела в заявке «Дела» называется «УТОЧНЕНИЯ ШАГОВ …» и шапка
        # печатается один раз — её даёт сама память дела.
        self.assertIn("УТОЧНЕНИЯ ШАГОВ (вопрос — ответ прокурора):", text)
        self.assertEqual(
            text.count("УТОЧНЕНИЯ ШАГОВ (вопрос — ответ прокурора):"), 1)
        self.assertIn("Ответ прокурора: Да, " + MATERIAL_LINK, text)
        self.assertIn(MATERIAL_LINK, text)
        # адрес печатается один раз, а подпись — словами прокурора
        section = text[text.index("ССЫЛКИ, КОТОРЫЕ НАДО ПОМЕСТИТЬ"):]
        section = section[:section.index("ЗАДАЧА:")]
        self.assertEqual(section.count(MATERIAL_LINK), 1)
        self.assertIn("Есть ли видеозапись задержания?", section)

    def test_the_self_check_reports_the_lost_link(self):
        case = _answered_case()
        notes = dossier.check_dossier(
            {"number": "DJA-08122026JR-01",
             "general": "текст", "preamble": "текст", "course": "текст",
             "legal": "текст", "indictment": "текст",
             "articles": "текст", "materials": "Видеозапись: youtu.be",
             "defendants": "Сотрудник ПД", "author": "Jonathan Raine"}, case)
        self.assertTrue(any("не попали в раздел" in note for note in notes),
                        notes)
        self.assertIn(MATERIAL_LINK, " ".join(notes))

    def test_the_link_is_restored_into_the_bare_domain_line(self):
        case = _answered_case()
        fields = {"materials": "Видеозапись задержания: youtu.be"}
        restored = dossier.restore_material_links(fields, case)
        self.assertEqual(restored, 1)
        self.assertIn(MATERIAL_LINK, fields["materials"])
        self.assertEqual(fields["materials_links"], [MATERIAL_LINK])


class DossierLinksRoundTests(unittest.TestCase):
    """`once_per_case_blocking` + `dossier_node_both` + `clarify_file_in_folder`."""

    def test_the_round_is_due_when_there_are_no_links(self):
        case = _decree_case()
        case.set_dossier(need="yes")
        self.assertTrue(case.dossier_links_due())
        review = _review_case()
        review.set_dossier(need="yes")
        self.assertTrue(review.dossier_links_due())

    def test_the_round_is_not_due_when_a_link_is_known(self):
        case = _answered_case()
        case.set_dossier(need="yes")
        self.assertFalse(case.dossier_links_due())

    def test_the_round_is_raised_once_per_case(self):
        case = _decree_case()
        self.assertTrue(case.dossier_links_due())
        # v87 (пункт 1 «Обратная связь.docx», решение `per_page`): «спросили»
        # ещё не значит «ответили». Пока прокурор не ответил (или не сказал
        # «ссылок нет»), раунд остаётся должным — окно «Дело-Уточнение»
        # открывается и тогда, когда адреса уже есть, но не расписаны ПО
        # СТРАНИЦАМ постановлений. Второй остановки в одном запуске нет: их
        # снимает `main._gov_dossier_links_gate` (множество
        # `_gov_dossier_links_asked`), поэтому «Дело» не блокируется навсегда.
        case.set_dossier_links(asked="08.12.2026 12:20")
        self.assertTrue(case.dossier_links_due())
        self.assertTrue(case.dossier_links_per_page_due())
        case.set_dossier_links(answered="08.12.2026 12:21",
                               lines=[MATERIAL_LINK], links=[MATERIAL_LINK])
        self.assertFalse(case.dossier_links_due())
        self.assertFalse(case.dossier_links_per_page_due())
        self.assertTrue(case.dossier_links_answered())

    def test_skipping_the_round_closes_it(self):
        case = _decree_case()
        case.set_dossier_links(asked="08.12.2026 12:20",
                               answered="08.12.2026 12:21", skipped=True)
        self.assertFalse(case.dossier_links_due())
        self.assertTrue(case.dossier_links_answered())
        self.assertEqual(case.dossier_links_lines(), [])

    def test_the_answer_is_parsed_line_by_line(self):
        lines, links = gcase.parse_dossier_links(
            f"Видеозапись задержания: {MATERIAL_LINK}\n\n"
            "https://skrinshoter.ru/s/abc\n   \n")
        self.assertEqual(lines, [f"Видеозапись задержания: {MATERIAL_LINK}",
                                 "https://skrinshoter.ru/s/abc"])
        self.assertEqual(links, [MATERIAL_LINK, "https://skrinshoter.ru/s/abc"])

    def test_a_note_without_links_keeps_its_text_and_gives_no_links(self):
        # строки ответа сохраняются дословно (они попадают в «Уточнение
        # дела.txt»), а адресов в них нет — заявка печатает «(ссылок … нет)».
        self.assertEqual(gcase.parse_dossier_links("Ссылок нет"),
                         (["Ссылок нет"], []))
        self.assertEqual(gcase.parse_dossier_links(""), ([], []))

    def test_the_answer_lines_reach_the_memory_of_the_case(self):
        case = _decree_case()
        case.set_dossier_links(
            asked="08.12.2026 12:20", answered="08.12.2026 12:21",
            lines=[f"Видеозапись: {MATERIAL_LINK}"], links=[MATERIAL_LINK])
        case.remember_prosecutor_answers()
        # Пин переписан в v88 (`links_per_page_after_step`): строки прямых
        # ссылок на страницы .png помечены как ссылки итогового «Дела», а не
        # как раунд узла «дела».
        self.assertIn("Ответ прокурора (ссылки на страницы итогового «Дела»): "
                      "Видеозапись: " + MATERIAL_LINK, case.own_decision)
        self.assertIn(MATERIAL_LINK, dossier.memory_links(case))

    def test_the_round_file_name_and_text(self):
        self.assertEqual(gcase.DOSSIER_LINKS_FILE, "Уточнение дела.txt")
        case = _decree_case()
        case.set_dossier_links(
            asked="08.12.2026 12:20", answered="08.12.2026 12:21",
            lines=[f"Видеозапись: {MATERIAL_LINK}"], links=[MATERIAL_LINK])
        text = gcase.dossier_links_text(case, gmodes.MODE_DECREE)
        self.assertIn("УТОЧНЕНИЕ ДЕЛА", text)
        self.assertIn(gcase.DOSSIER_LINKS_QUESTION, text)
        self.assertIn(MATERIAL_LINK, text)
        self.assertIn("08.12.2026 12:21", text)
        empty = gcase.dossier_links_text(_decree_case(), gmodes.MODE_DECREE)
        self.assertIn("(ссылок нет — раздел останется текстом)", empty)

    def test_the_client_raises_the_round_before_the_dossier_request(self):
        gate = _method(MAIN, WINDOW, "_gov_dossier_links_gate")
        self.assertIn("case.dossier_links_due()", gate)
        self.assertIn("_gov_dossier_links_asked", gate)
        self.assertIn("gov.dossier_links.asked", gate)
        self.assertIn('self._gov_dossier_blocked = "dossier_links"', gate)
        self.assertIn("opener()", gate)
        request = _method(MAIN, WINDOW, "_gov_dossier_request")
        self.assertIn("self._gov_dossier_links_gate(case, window_mode)",
                      request)
        self.assertLess(
            request.index("self._gov_dossier_links_gate(case, window_mode)"),
            request.index("request_text = dossier.dossier_request("))

    def test_the_client_writes_the_file_and_waits_for_the_step(self):
        # Пин переписан в v92 (решение пользователя `no_browser_no_auto`,
        # п.15 «Обратная связь.docx» выгрузки «Постановление_92.7z»: «Тут
        # ошибка в логике, почему то заявка на формирование Дела ушла по
        # нажатию «Уточнение дела…» а не по «Шаг 3 – Дело»»). Окно раунда
        # по-прежнему пишет файл «Уточнение дела.txt» в папку итогового дела
        # (решение v86 `clarify_file_in_folder` в силе), но заявку «Дела»
        # больше НЕ повторяет: она уходит только кнопкой шага «Дело»
        # (`_on_gov_dossier_requested` → `_gov_dossier_request`), а строка
        # состояния называет прокурору эту кнопку
        # (`gov.dossier_links.wait_step`).
        body = _method(MAIN, WINDOW, "_on_gov_dossier_links_answered")
        self.assertIn("gov.dossier_links.answered", body)
        self.assertIn("self._gov_dossier_folder(case)", body)
        self.assertIn("pcases.DOSSIER_LINKS_FILE", body)
        self.assertIn("pcases.dossier_links_text(case, self._gov_mode)", body)
        self.assertIn("case.dossier_due()", body)
        self.assertIn('self._gov_dossier_blocked = ""', body)
        self.assertIn("gov.dossier_links.wait_step", body)
        self.assertIn("gsteps.DOSSIER_WORD", body)
        self.assertNotIn("self._gov_dossier_request(case)", body)
        self.assertIn("dlg.dossier_links_answered.connect(", _src(MAIN))
        step = _method(MAIN, WINDOW, "_on_gov_dossier_requested")
        self.assertIn("self._gov_dossier_request(case)", step)

    def test_the_manual_button_does_not_override_the_round_status(self):
        body = _method(MAIN, WINDOW, "_on_gov_dossier_requested")
        self.assertIn('if blocked == "dossier_links":', body)

    def test_one_clarify_try_then_the_section_stays_plain_text(self):
        # `one_try_then_plain`: автозапрос «Дела-уточнения» ровно один (v80),
        # а после него клиент честно говорит, что раздел VI остаётся текстом.
        body = _method(MAIN, WINDOW, "_apply_gov_dossier")
        self.assertIn("case.dossier_clarify_allowed()", body)
        self.assertIn("gov.dossier.clarify_exhausted", body)
        self.assertIn("остаётся текстом", body)
        case = _decree_case()
        case.set_dossier(clarify=1)
        self.assertFalse(case.dossier_clarify_allowed())


class DossierLinksWindowTests(unittest.TestCase):
    """Окно «Уточнение дела» в форме прокурора (оно же — в обращении)."""

    def test_signal_and_button_exist(self):
        source = _src(UI)
        self.assertIn("dossier_links_answered = pyqtSignal(str)", source)
        self.assertIn('self.dossier_links_btn = QPushButton("Уточнение дела…")',
                      source)
        row = source[source.index("adapt_row = QHBoxLayout()"):]
        row = row[:row.index("self.clarify_state = self._label(")]
        self.assertIn("adapt_row.addWidget(self.dossier_links_btn)", row)
        self.assertIn("self.dossier_links_state", source)

    def test_window_is_built_with_the_round_rules(self):
        build = _method(UI, DIALOG, "_build_dossier_links_window")
        self.assertIn('window.setWindowTitle("Уточнение дела")', build)
        self.assertIn("window.setModal(False)", build)
        self.assertIn("DOSSIER_LINKS_WINDOW_MIN_WIDTH", build)
        self.assertIn('self.dossier_links_send_btn = QPushButton('
                      '"Сохранить ссылки")', build)
        self.assertIn('self.dossier_links_skip_btn = QPushButton("Ссылок нет")',
                      build)
        self.assertIn("self._dossier_links_submit()", build)
        self.assertIn("self._dossier_links_skip()", build)
        self.assertNotIn("QRadioButton", build)
        # перенос текста делает QLabel (сквозной пин v75), поле ввода — без него
        self.assertNotIn("links_edit.setWordWrap", build)

    def test_the_answer_is_read_from_the_field_and_saved(self):
        submit = _method(UI, DIALOG, "_dossier_links_submit")
        self.assertIn("cases.parse_dossier_links(text)", submit)
        self.assertIn("QMessageBox.information", submit)
        finish = _method(UI, DIALOG, "_dossier_links_finish")
        self.assertIn("self.case.set_dossier_links(", finish)
        self.assertIn("self.case.remember_prosecutor_answers()", finish)
        self.assertIn("self.cases.save(self.case)", finish)
        self.assertIn("ui.gov.dossier_links.answered", finish)
        self.assertIn("window.hide()", finish)
        self.assertIn("self.dossier_links_answered.emit(str(self.case.number))",
                      finish)

    def test_the_window_is_placed_beside_the_form(self):
        body = _method(UI, DIALOG, "_place_dossier_links_window")
        self.assertIn("self._side_window_rect(", body)
        self.assertIn("CLARIFY_WINDOW_WIDTH_FACTOR", body)

    def test_the_state_label_shows_the_given_links(self):
        body = _method(UI, DIALOG, "_refresh_dossier_links_state")
        self.assertIn("case.dossier_links_lines()", body)
        self.assertIn("Материалы дела (прямые ссылки прокурора):", body)
        refresh = _method(UI, DIALOG, "_refresh_dossier_links_window")
        self.assertIn("edit.setPlainText(", refresh)


# --------------------------------------------------------------------------- #
#  Пункт 4: новый раунд снимает прежнее «Достаточно»
# --------------------------------------------------------------------------- #

class ReopenOnNewRoundTests(unittest.TestCase):
    """`reopen_on_new_round`: раунд 2.1-4 с вопросами снова открывает узел."""

    def test_a_new_round_with_questions_reopens_the_node(self):
        case = _decree_case()
        case.apply_clarify_answer("2.1", "Сведений пока недостаточно")
        case.close_clarify("2.1", "Достаточно — действовать по имеющейся "
                                  "информации")
        self.assertTrue(ogp_stages.clarify_closed(case, "2.1"))
        row = case.apply_clarify_answer(
            "2.1",
            "===УТОЧНЕНИЕ ЭТАПА===\n"
            "1. Кто присутствовал при отказе? [тип: один вариант]\n"
            "- Прокурор\n- Адвокат\n"
            "2. Есть ли видеозапись? [тип: свободный ответ]\n"
            "===КОНЕЦ УТОЧНЕНИЯ===")
        self.assertEqual(len(row.get("questions") or []), 2)
        data = case.clarify_node("2.1")
        self.assertFalse(data.get("closed"))
        self.assertFalse(data.get("closed_when"))
        self.assertFalse(data.get("closed_note"))
        self.assertTrue(data.get("reopened"))
        self.assertIn("Достаточно", str(data.get("reopened_from")))
        self.assertEqual(int(data.get("reopened_round") or 0), int(row["n"]))

    def test_a_round_without_questions_keeps_the_stop(self):
        case = _decree_case()
        case.apply_clarify_answer("2.1", "Сведений пока недостаточно")
        case.close_clarify("2.1", "Достаточно — действовать по имеющейся "
                                  "информации")
        case.apply_clarify_answer("2.1", "Сведений достаточно: уточнение не "
                                         "требуется")
        data = case.clarify_node("2.1")
        self.assertTrue(data.get("closed"))
        self.assertFalse(data.get("reopened"))

    def test_the_client_reports_the_reopened_node(self):
        body = _src(MAIN)
        self.assertIn("gov.clarify.reopened", body)
        self.assertIn("Прежнее «Достаточно» снято: пришёл новый раунд.", body)
        handler = body[body.index("was_closed_note"):]
        self.assertIn("apply_clarify_answer", handler[:4000])

    def test_the_marks_are_written_by_the_case(self):
        body = _func("gov_case.py", "apply_clarify_answer")
        for mark in ("reopen_on_new_round", '"reopened"', '"reopened_from"',
                     '"reopened_round"'):
            self.assertIn(mark, body)


# --------------------------------------------------------------------------- #
#  Пункт 5: чистый чат после итогового «Дела»
# --------------------------------------------------------------------------- #

class FreshChatAfterDossierTests(unittest.TestCase):
    """`fresh_chat_after_dossier`: браузер очищается и после «Дела»."""

    def test_the_handler_schedules_a_clean_chat(self):
        body = _method(MAIN, WINDOW, "_apply_gov_dossier")
        self.assertIn("fresh_chat_after_dossier", body)
        self.assertIn("psend_root = self._documents_root()", body)
        self.assertIn("psend.is_busy(psend.load(psend_root))", body)
        self.assertIn("psend.queue_len(psend_root)", body)
        self.assertIn("self._schedule_fresh_chat_after_answer()", body)
        self.assertIn('gov.dossier.fresh_chat_skipped", reason="next_request"',
                      body)
        self.assertIn('diag.exception("gov.dossier.fresh_chat_check")', body)
        # планирование стоит ПОСЛЕ очереди и после записи дела
        self.assertLess(body.index("self._drain_pending_queue()"),
                        body.index("psend_root = self._documents_root()"))

    def test_the_busy_check_is_the_same_as_after_a_document(self):
        # правило v67 одно и то же: чистый чат планируется, только если
        # следующая заявка не стоит в очереди.
        document = _method(MAIN, WINDOW, "_apply_gov_answer")
        dossier_body = _method(MAIN, WINDOW, "_apply_gov_dossier")
        self.assertIn("busy = psend.is_busy(psend.load(root)) or "
                      "psend.queue_len(root) > 0", document)
        self.assertIn("busy = psend.is_busy(psend.load(psend_root)) ",
                      dossier_body)
        self.assertIn("psend.queue_len(psend_root) > 0", dossier_body)
        self.assertTrue(hasattr(psend, "queue_len"))

    def test_the_soft_restart_after_a_document_is_untouched(self):
        body = _method(MAIN, WINDOW, "_restart_after_document")
        self.assertIn("self._schedule_fresh_chat_after_answer()", body)
        self.assertIn("documents.restart_soft", body)

    def test_the_scheduler_is_the_v67_one(self):
        body = _method(MAIN, WINDOW, "_schedule_fresh_chat_after_answer")
        self.assertIn("browser.fresh_chat.scheduled", body)


# --------------------------------------------------------------------------- #
#  Промт выпуска
# --------------------------------------------------------------------------- #

class PromptReleaseTests(unittest.TestCase):
    """Выпущен `promt 1.51.txt`; прежние промты не тронуты."""

    BOUNDARY = "Далее правила проекта и нормативная база:"

    def test_new_prompt_exists_and_is_a_copy_of_the_previous(self):
        old, new = _prompt("promt 1.50.txt"), _prompt("promt 1.51.txt")
        self.assertIn("Версия промта: 1.50.", old.splitlines()[0])
        self.assertIn("Версия промта: 1.51.", new.splitlines()[0])
        self.assertEqual(old.splitlines()[0].replace("1.50", "1.51"),
                         new.splitlines()[0])
        body_old = old.split("\n", 1)[1]
        body_new = new.split("\n", 1)[1]
        cut = body_old.rindex(self.BOUNDARY)
        self.assertIn(body_old[:cut], body_new)
        self.assertTrue(body_new.endswith(body_old[cut:]))
        self.assertGreater(len(new), len(old))
        for mark in ("ИСПРАВЛЕНИЯ v86", "ОДИН НОМЕР СОТРУЖНИКА",
                     "статик", "ОПЗ", "ID-карта",
                     "ДО ПОДЭТАПА, А НЕ ПОСЛЕ", "Направление дела",
                     "VI. МАТЕРИАЛЫ ДЕЛА", "Уточнение дела",
                     "Дело-уточнение", "ЧИСТЫЙ ЧАТ ПОСЛЕ ИТОГОВОГО «ДЕЛА»",
                     "ЭТАПОВ И ПОДЭТАПОВ (вопрос — ответ прокурора)",
                     "Ответ прокурора (уточнение 1.1-2, вопрос 2)"):
            self.assertIn(mark, new)

    def test_the_block_is_inserted_before_the_layer_boundary(self):
        new = _prompt("promt 1.51.txt")
        self.assertLess(new.index("ИСПРАВЛЕНИЯ v86"),
                        new.rindex(self.BOUNDARY))
        self.assertLess(new.index("ИСПРАВЛЕНИЯ v85"),
                        new.index("ИСПРАВЛЕНИЯ v86"))

    def test_previous_prompts_are_untouched(self):
        for name in ("promt 1.49.txt", "promt 1.50.txt"):
            text = _prompt(name)
            self.assertNotIn("v86", text)
            self.assertNotIn("ИСПРАВЛЕНИЯ v86", text)


# --------------------------------------------------------------------------- #
#  Документы и архивы выпуска
# --------------------------------------------------------------------------- #

class AnswerFolderTests(unittest.TestCase):
    """Правило 12: в «Ответ» — два архива выпуска v86."""

    def test_programme_archive_lies_in_the_answer_folder(self):
        archive = ANSWER / PROGRAM_ARCHIVE
        if not archive.is_file():
            self.skipTest("архив выпуска ещё не собран")
        with tarfile.open(archive) as pack:
            names = pack.getnames()
        prefix = "TestLegalUniversal_v92/"
        self.assertTrue(any(name.startswith(prefix) for name in names))
        self.assertFalse(any("data/law_base" in name for name in names))
        for required in ("ИСПРАВЛЕНИЯ_v86.md", "README.md", "config.py",
                         "main.py", "gov_case.py", "dossier.py",
                         "tests/test_v86_feedback.py",
                         "ЛОГИКА_НАДЗОРНОГО_РЕЖИМА.md", "АНАЛИЗ_IB.md"):
            self.assertIn(prefix + required, names)
        # модуль отменённого раунда в архив не попадает
        self.assertNotIn(prefix + "gov_direction.py", names)

    def test_material_archive_carries_the_prompt_and_the_documents(self):
        archive = ANSWER / MATERIAL_ARCHIVE
        if not archive.is_file():
            self.skipTest("общий архив материала ещё не собран")
        with tarfile.open(archive) as pack:
            names = pack.getnames()
        for required in ("promt 1.51.txt", "ИСПРАВЛЕНИЯ_v86.md",
                         "НАВИГАЦИЯ.md", "АУДИТ_отвергнутые_решения.md",
                         "ВОПРОСЫ_актуальность_законодательной_базы.md",
                         "ИССЛЕДОВАНИЕ_скрытие_GUI_от_записи_NVIDIA_App.md",
                         "Рекомендация.txt"):
            self.assertIn(required, names)
        self.assertFalse(any(name.endswith("main.py") for name in names))

    def test_previous_release_archives_are_removed(self):
        for old in (ANSWER / "TestLegalUniversal_v85_полная_версия.tar.gz",
                    ANSWER / "Документы_выпуска_v85.tar.gz",
                    ANSWER / "TestLegalUniversal_v84_полная_версия.tar.gz"):
            self.assertFalse(old.exists(),
                             f"папка «Ответ» не очищена: {old.name}")

    def test_request_folder_is_cleaned_after_the_release(self):
        folder = REPO / "Запрос"
        if not folder.is_dir():
            self.skipTest("папки «Запрос» нет")
        names = sorted(path.name for path in folder.iterdir())
        self.assertEqual(names, ["README.md"])


class ReleaseDocumentsTests(unittest.TestCase):
    """`НАВИГАЦИЯ.md` и `АУДИТ_отвергнутые_решения.md` обновлены."""

    def test_navigation_carries_the_v86_release(self):
        path = REPO / "НАВИГАЦИЯ.md"
        if not path.is_file():
            self.skipTest("нет НАВИГАЦИЯ.md")
        text = path.read_text(encoding="utf-8")
        for mark in ("v86", "2.42.0", "same_number_names",
                     "remove_all_harvest_from_clarify", "any_url_context",
                     "once_per_case_blocking", "reopen_on_new_round",
                     "fresh_chat_after_dossier", "promt 1.51.txt",
                     "Постановление_86.7z", "Уточнение дела.txt",
                     MATERIAL_ARCHIVE):
            self.assertIn(mark, text)

    def test_audit_records_the_rejected_alternatives(self):
        path = REPO / "АУДИТ_отвергнутые_решения.md"
        if not path.is_file():
            self.skipTest("нет АУДИТ_отвергнутые_решения.md")
        text = path.read_text(encoding="utf-8")
        for mark in ("v86", "same_number_names",
                     "remove_all_harvest_from_clarify", "memory_only",
                     "block_plus_field", "any_url_context",
                     "one_try_then_plain"):
            self.assertIn(mark, text)
        self.assertIn("## 23.", text)
        self.assertLess(text.index("## 22."), text.index("## 23."))
        self.assertIn("### 23.7", text)

    def test_supervisory_logic_document_mentions_the_release(self):
        path = ROOT / "ЛОГИКА_НАДЗОРНОГО_РЕЖИМА.md"
        if not path.is_file():
            self.skipTest("нет ЛОГИКА_НАДЗОРНОГО_РЕЖИМА.md")
        text = path.read_text(encoding="utf-8")
        self.assertIn("Пометка v86", text)
        self.assertIn("Уточнение дела", text)


if __name__ == "__main__":
    unittest.main()
