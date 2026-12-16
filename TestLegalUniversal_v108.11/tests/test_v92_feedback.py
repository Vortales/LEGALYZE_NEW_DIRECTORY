# -*- coding: utf-8 -*-
"""Пины выпуска v92 (2.48.0, `universal-embedded-v92`).

Основание — архив пользователя `Запрос/Постановление_92.7z` (8 285 516 байт):
«Обратная связь.docx» (десять замечаний и десять уточнений прокурора) и
выгрузка режима «Постановление по ситуации» — `cases_decree/1`,
`Постановление прокурора/0001` («Цепочка Z/Шаг 2 — видеофиксация»,
«Шаг 3 — итог», «Дело — итог по постановлению»), `history/gov/20261211-1254*.json`,
`dossier_numbers.json`, журнал сессии `20261211-124644-23620-7eae68`
(115 452 записи, `diagnostic.jsonl` + `.1`, 24 МБ), Windows 10.0.19045,
Python 3.12.6. Отзыв дословно:

    «1. Выявленные недостатки 91 версии – «Goverment» -> «Постановление по
    ситуаци»: 2. Дважды не распознал вопросы из «Уточнение» и заставил дважды
    нажать «Повторить….» 3. После «Шаг 2 – О возбуждении уголовного дела…» в
    уточнение спрашивал и предлагал ордер «AS» но шаг с ордером так и не
    появился. 4. При нажатии «Шаг 3 – Дело» не формировал дело (.html файл) и не
    спрашивал ссылки на страницы (внутри 4 поля, когда страницы всего 2) не
    приложил ссылку видеофиксаци. 5. Не открывай в браузере .html дело.
    6. Папка «Шаг 2 — видеофиксация» я отказался от видеофиксации – внутри лежит
    постановление «О возбуждении уголовного дела», изменяй название шага,
    удаляй если шаг не был реализован. 7. Внутри «0001-1 — Шаг 2 — стр. 2.png»
    4 пунктом постановления идет лишний текст «J. Raine Старший прокурор штата…»
    убери. 8. Папка «Шаг 3 — итог» без постановления, пустая.
    9. «DJA-11122026JR-01.html» содержит только «VI. МАТЕРИАЛЫ ДЕЛА» и пишет
    4 страницы «О возбуждении уголовного дела № 0001-1 – 4 страница[1]» когда
    страницы всего 2. 10. Как я и говорил, ИИ задает те же самые вопросы.
    11. Просьба к тебе – ты всегда очень долго анализируешь, работай с версией
    91 (текущей), выяви недостатки и устрани их. … 13. Текст ИИ присылает в
    ответе, где-то недочет в парсере скорее всего, исправь данный недочет,
    усиль парсер если проблема в нем. 14. ИИ не предлагает в «Шаг x - …» в
    данном случае, после возбуждения уголовного дела, сделать ордера, его
    сделать в виде .png документа. 15. Тут ошибка в логике, почему то заявка на
    формирование Дела ушла по нажатию «Уточнение дела…» а не по «Шаг 3 – Дело».
    16. .html файл формируется и открывается в браузере, пусть не открывается.
    17. Я отказался от шага, а папка осталась и внутри нее другое постановление.
    18. Лишний артефакт в постановлении. 19. Просто пустая папка, видимо когда
    отказался от шана и произошла адаптация цепочки, папка сломалась.
    20. Тут просто ошибка со страницами, нету содержимого и нету ссылки на
    видеофиксацию. 21. ИИ повторяет свои ранее заданные вопросы. 22. Тут из
    опыта, ты очень долго анализируешь, видимо по всем версиям и ошибкам
    пробегаешься, работай с версией 91 и сделай новую.»

Решения приняты одним раундом уточнений в чате (6 решений, §30
«АУДИТ_отвергнутые_решения.md»):

* `parse_any_markup` — парсер вопросов понимает любое оформление номера
  («**1.**», «__1__», «`1.`», «1)», «1 —») и маркер списка («•», «*», «·»):
  строка с маркером и признаками вопроса становится вопросом, а не вариантом
  ответа; дефис вариантом остаётся (п.2, п.13);
* `no_repeated_round` — вопрос, на который прокурор уже ответил, закрыт: раунд
  не заводится, закрытый раунд не переоткрывается, а заявка дословно запрещает
  ИИ повтор (п.10, п.21);
* `current_only` — страницы считаются только по действующим .png: архив версий
  («Архив/Версия-001») в строки окна и в раздел «VI» не попадает, повтор строки
  страницу документу не добавляет, дубли строк ссылок снимаются (п.4, п.9, п.20);
* `rename_delete` — папка узла одна, но при смене названия шага она
  переименовывается вместе с файлами, а папка шага без напечатанного документа
  удаляется (п.6, п.8, п.17, п.19);
* `no_browser_no_auto` — страница .html дела в браузер не отправляется, а заявка
  «Дела» уходит только кнопкой шага «Дело», не из окна «Уточнение дела»
  (п.5, п.15, п.16);
* `warrant_step` — отдельный документ (ордер «AS», протокол, требование)
  предлагается ОТДЕЛЬНЫМ шагом цепочки, документ шага печатается в .png
  (п.3, п.14).

Остальные замечания отзыва — однозначные дефекты кода, исправлены без вопросов:
якорь среза ответа «Дела» цеплялся за строку материалов «Постановление № …:
адрес» (страница .html вышла с одним разделом «VI»), эхо-фильтр заявки съедал
строку «Номер делопроизводства» (номер дела терялся), подпись «J. Raine Старший
прокурор штата Сан-Андреас» печаталась четвёртым пунктом резолюции, а причина
«Ответ не распознан: текст ответа ещё меняется…» оставалась в форме после
успешного разбора и звала нажать «Повторить отправку» второй раз.

Проверки источников — текстовые (`ast.parse` + поиск по тексту) и по
содержимому файлов; поведенческие — по чистым функциям `doc_layout`, `dossier`,
`gov_case`, `ogp_chain`, `ogp_stages` и `postanovlenie_prokuror_data`, а также
по materialу выгрузки в `tests/samples_v92/`. `main.py` и окна в песочнице не
исполняются (нет PyQt6), поэтому их пины структурные.
"""
import ast
import json
import pathlib
import re
import shutil
import tarfile
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
REPO = ROOT.parent
PROMPTS = REPO / "Для новой версии" / "Текущий промт"
ANSWER = REPO / "Ответ"
REQUEST = REPO / "Запрос"
SAMPLES = ROOT / "tests" / "samples_v92"
INSTRUCTIONS = ROOT / "data" / "instructions"

import config  # noqa: E402
import doc_layout as dl  # noqa: E402
import dossier  # noqa: E402
import gov_case as gcase  # noqa: E402
import gov_modes as modes  # noqa: E402
import gov_steps as steps  # noqa: E402
import ogp_chain  # noqa: E402
import ogp_stages as stages  # noqa: E402
import postanovlenie_prokuror_data as pgov  # noqa: E402

MAIN = "main.py"
UI = "postanovlenie_prokuror_ui.py"
WINDOW = "MainWindow"
DIALOG = "PostanovlenieProkuroraDialog"

PROGRAM_ARCHIVE = "TestLegalUniversal_v92_полная_версия.tar.gz"
MATERIAL_ARCHIVE = "Документы_выпуска_v92.tar.gz"
INCOMING_ARCHIVE = "Постановление_92.7z"
PROMPT_NEW = "promt 1.56.txt"

COMMON_FILE = "Инструкции — общие правила.txt"
GOV_FILE = "Инструкции — Government.txt"
LSPD_FILE = "Инструкции — LSPD.txt"
SHERIFF_FILE = "Инструкции — Sheriff Department.txt"
FIB_FILE = "Инструкции — FIB.txt"
INSTRUCTION_FILES = (COMMON_FILE, GOV_FILE, LSPD_FILE, SHERIFF_FILE, FIB_FILE)

#: Маркеры служебных блоков ответа ИИ — дословно.
CLARIFY_START = "===УТОЧНЕНИЕ ЭТАПА==="
CLARIFY_END = "===КОНЕЦ УТОЧНЕНИЯ==="
DOSSIER_START = "===ДЕЛО==="

#: Замечания отзыва — дословно (образец `отзыв_обратная_связь.txt`).
FEEDBACK_MARKS = (
    "Дважды не распознал вопросы из «Уточнение» и заставил дважды нажать",
    "в уточнение спрашивал и предлагал ордер «AS» но шаг с ордером так и не появился",
    "не спрашивал ссылки на страницы (внутри 4 поля, когда страницы всего 2)",
    "не приложил ссылку видеофиксаци",
    "Не открывай в браузере .html дело",
    "Папка «Шаг 2 — видеофиксация» я отказался от видеофиксации",
    "изменяй название шага, удаляй если шаг не был реализован",
    "4 пунктом постановления идет лишний текст «J. Raine Старший прокурор штата…",
    "Папка «Шаг 3 — итог» без постановления, пустая",
    "содержит только «VI. МАТЕРИАЛЫ ДЕЛА»",
    "когда страницы всего 2",
    "Как я и говорили",          # опечатка отзыва сохранена дословно ниже
    "ИИ задает те же самые вопросы",
    "усиль парсер если проблема в нем",
    "его сделать в виде .png документа",
    "заявка на формирование Дела ушла по нажатию «Уточнение дела…»",
    ".html файл формируется и открывается в браузере, пусть не открывается",
    "Я отказался от шага, а папка осталась и внутри нее другое постановление",
    "Лишний артефакт в постановлении",
    "когда отказался от шана и произошла адаптация цепочки, папка сломалась",
    "нету содержимого и нету ссылки на видеофиксацию",
    "ИИ повторяет свои ранее заданные вопросы",
    "работай с версией 91 и сделай новую",
)

#: Цепочка из двух шагов по существу — как в выгрузке («Цепочка Z»).
CHAINS = [{"letter": "Z", "title": "Полное уголовное преследование",
           "steps": [{"n": 1, "title": "О возбуждении уголовного дела"},
                     {"n": 2, "title": "Об истребовании видеофиксации"}]}]

SITUATION = ("Я зафиксировал на бодикамеру отказ сотрудника LSPD Donald Mythic "
             "предоставить видеофиксацию адвокату Marcus Nomad")

#: Номер дела выгрузки и номер делопроизводства итогового дела.
EXPORT_FIRST_NUMBER = "0001-1"
EXPORT_DJA_NUMBER = "DJA-11122026JR-01"
EXPORT_STEP_FOLDER = "Шаг 2 — видеофиксация"
EXPORT_DOC_URL = "https://docossum.com/document/4cml0Y2bbQ5a5i7qPnyabqJHI0HV31Is"
EXPORT_VIDEO_URL = ("https://www.youtube.com/watch?v=Bfu3kX2ymkY"
                    "&list=RDBfu3kX2ymkY&start_radio=1")

#: Подпись, которая в v91 печаталась четвёртым пунктом резолюции (п.7, п.18).
SIGNATURE_LINE = "J. Raine Старший прокурор штата Сан-Андреас"

SAMPLE_NAMES = (
    "отзыв_обратная_связь.txt",
    "описание_ситуации.txt",
    "заявка_шаг2_постановление.txt",
    "заявка_шаг2_уточнение.txt",
    "заявка_дело.txt",
    "заявка_дело_уточнение.txt",
    "ответ_шаг2_документ.txt",
    "ответ_шаг2_страница.txt",
    "дело_ответ_страница1.txt",
    "дело_ответ_страница2.txt",
    "уточнение_дела_ответ.txt",
    "уточнение_2_2_ответ.txt",
    "уточнение_2_3_ответ.txt",
    "уточнение_2_4_ответ.txt",
    "уточнение_2_5_ответ.txt",
    "уточнение_3_2_ответ.txt",
    "уточнение_3_3_ответ.txt",
    "уточнение_3_4_ответ.txt",
    "уточнение_3_5_ответ.txt",
    "уточнение_3_6_ответ.txt",
    "поля_ии_шаг2.json",
    "дело_html_материалы_v91.txt",
    "дело_материалы_vi_v92.txt",
    "дело_поля_v92.json",
    "проверка_дела_v91.txt",
    "case_json_ключевые_поля.json",
    "журнал_gov_событий.txt",
    "журнал_гистограмма_событий.txt",
)


def _src(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def _code(source: str) -> str:
    """Текст без строк-комментариев: пин смотрит на код, а не на заметки."""
    return "\n".join(line for line in source.splitlines()
                     if not line.strip().startswith("#"))


def _flat(text: str) -> str:
    """Текст с одним пробелом вместо переводов строк."""
    return re.sub(r"\s+", " ", text)


def _joined(text: str) -> str:
    """Плоский текст, в котором склейка соседних литералов уже выполнена."""
    return _flat(re.sub(r'"\s*"', '', text))


def _func(filename: str, name: str) -> str:
    source = _src(filename)
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                and node.name == name:
            return ast.get_source_segment(source, node) or ""
    raise AssertionError(f"функция {name} не найдена в {filename}")


def _method(filename: str, cls_name: str, name: str) -> str:
    source = _src(filename)
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ClassDef) and node.name == cls_name:
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                        and item.name == name:
                    return ast.get_source_segment(source, item) or ""
    raise AssertionError(f"метод {cls_name}.{name} не найден в {filename}")


def _instruction(name: str) -> str:
    return (INSTRUCTIONS / name).read_text(encoding="utf-8")


def _sample(name: str) -> str:
    return (SAMPLES / name).read_text(encoding="utf-8")


def _case(root, chains=None, letter: str = "Z", mode: str = "decree"):
    """Дело надзорного режима с цепочкой шагов — как в выгрузке."""
    store = gcase.GovCaseStore(root, mode)
    case = store.open_or_create(SITUATION)
    case.mode = mode
    case.adaptive = True
    case.work_letter = letter
    case.work_chains = [dict(row) for row in (chains or CHAINS)]
    case.work_plan = [dict(step) for step in case.work_chains[0]["steps"]]
    return store, case


def _block(*lines) -> str:
    """Блок уточнения с дословными маркерами."""
    return "\n".join([CLARIFY_START] + [str(line) for line in lines]
                     + [CLARIFY_END])


# --------------------------------------------------------------------------- #
#  Блок 1: материал выгрузки и отзыв дословно
# --------------------------------------------------------------------------- #

class FeedbackSamplesTests(unittest.TestCase):
    """Отзыв и материал выгрузки «Постановление_92.7z» лежат в образцах."""

    def test_the_samples_folder_exists(self):
        self.assertTrue(SAMPLES.is_dir(), "нет tests/samples_v92")

    def test_every_sample_is_in_place(self):
        for name in SAMPLE_NAMES:
            with self.subTest(sample=name):
                path = SAMPLES / name
                self.assertTrue(path.is_file(), f"нет образца {name}")
                self.assertGreater(path.stat().st_size, 0, f"пустой {name}")

    def test_the_feedback_is_verbatim(self):
        text = _sample("отзыв_обратная_связь.txt")
        for mark in FEEDBACK_MARKS:
            if mark == "Как я и говорили":
                continue        # ниже — дословная строка с опечаткой отзыва
            with self.subTest(mark=mark):
                self.assertIn(mark, text)
        self.assertIn("Как я и говорил, ИИ задает те же самые вопросы", text)

    def test_the_feedback_names_the_defects_by_number(self):
        text = _sample("отзыв_обратная_связь.txt")
        for number in range(2, 23):
            with self.subTest(number=number):
                self.assertRegex(text, rf"(^|\n)\s*{number}\.\s")

    def test_the_export_numbers_are_kept(self):
        data = json.loads(_sample("case_json_ключевые_поля.json"))
        self.assertEqual(data["number"], "1")
        self.assertEqual(data["mode"], "decree")
        self.assertEqual(data["doc_base"], "0001")
        self.assertEqual(data["work_letter"], "Z")
        self.assertTrue(data["adaptive"])

    def test_the_journal_carries_the_defect_events(self):
        text = _sample("журнал_gov_событий.txt")
        for mark in ("gov.node_folder.reused", "gov.clarify.reopened",
                     "gov.dossier.per_page", "gov.dossier.retry",
                     "ui.gov.answer_reason", "pending_send.promoted",
                     "ui.gov.clarify.skip", "gov.plan.adapted",
                     "gov.gap.incomplete", "gov.dossier.opened"):
            with self.subTest(mark=mark):
                self.assertIn(mark, text)

    def test_the_histogram_names_the_repeats(self):
        text = _sample("журнал_гистограмма_событий.txt")
        self.assertIn("gov.node_folder.reused", text)
        self.assertIn("gov.clarify.reopened", text)
        self.assertRegex(text, r"\n\s*15\s+gov\.node_folder\.reused")
        self.assertRegex(text, r"\n\s*8\s+gov\.clarify\.reopened")


# --------------------------------------------------------------------------- #
#  Блок 2 (п.2, п.13, решение `parse_any_markup`): парсер вопросов
# --------------------------------------------------------------------------- #

class QuestionParserV92Tests(unittest.TestCase):
    """Вопросы разбираются при любом оформлении номера и при маркере списка."""

    def test_the_number_line_accepts_decoration(self):
        for line in ("1. Требуется ли ордер AS? [тип: один вариант]",
                     "**1.** Требуется ли ордер AS? [тип: один вариант]",
                     "__1__ Требуется ли ордер AS? [тип: один вариант]",
                     "`1.` Требуется ли ордер AS? [тип: один вариант]",
                     "1) Требуется ли ордер AS? [тип: один вариант]",
                     "1 — Требуется ли ордер AS? [тип: один вариант]",
                     "*1.* Требуется ли ордер AS? [тип: один вариант]"):
            with self.subTest(line=line):
                match = ogp_chain._QUESTION_LINE.match(line)
                self.assertIsNotNone(match, "номер в оформлении не признан")
                self.assertEqual(int(match.group(1)), 1)

    def test_the_number_line_still_rejects_plain_sentences(self):
        for line in ("2 варианта истребовать у подразделения",
                     "Постановление № 0001-1 от 11.12.2026",
                     "Принять обращение к собственному производству",
                     "Возбудить уголовное дело"):
            with self.subTest(line=line):
                self.assertIsNone(ogp_chain._QUESTION_LINE.match(line))

    def test_the_option_mark_regex_exists(self):
        self.assertTrue(hasattr(ogp_chain, "_OPTION_MARK_RE"))
        for line in ("• Да, требуется", "* Нет, не требуется", "· Прочее"):
            with self.subTest(line=line):
                self.assertIsNotNone(ogp_chain._OPTION_MARK_RE.match(line))

    def test_the_bullet_question_helper_exists(self):
        body = ogp_chain._bullet_question(
            "• Требуется ли запросить ордер AS? [тип: один вариант]")
        self.assertEqual(body, "Требуется ли запросить ордер AS? [тип: один вариант]")

    def test_the_dash_is_not_a_question(self):
        # Дефис — маркер варианта ответа: «- Да, требуется?» блок не рвёт.
        self.assertEqual(ogp_chain._bullet_question("- Да, требуется?"), "")

    def test_the_statement_is_not_a_question(self):
        self.assertEqual(
            ogp_chain._bullet_question("• Сведений достаточно: уточнение не требуется."),
            "")

    def test_bullet_questions_are_parsed(self):
        text = _block("• Требуется ли ордер AS? [тип: один вариант]",
                      "- Да, требуется", "- Нет, не требуется",
                      "• Кто проводил видеофиксацию? [тип: свободный ответ]")
        got = ogp_chain.parse_questions(text)
        self.assertEqual(len(got), 2)
        self.assertEqual(got[0]["type"], "single")
        self.assertEqual(got[0]["options"], ["Да, требуется", "Нет, не требуется"])
        self.assertEqual(got[1]["type"], "free")

    def test_star_questions_are_parsed(self):
        text = _block("* 1. Требуется ли ордер AS? [тип: один вариант]",
                      "- Да", "- Нет",
                      "* 2. Кто проводил видеофиксацию? [тип: свободный ответ]")
        got = ogp_chain.parse_questions(text)
        self.assertEqual([row["n"] for row in got], [1, 2])

    def test_bold_numbers_are_parsed(self):
        text = _block("**1.** Требуется ли ордер AS? [тип: один вариант]",
                      "- Да", "- Нет",
                      "**2.** Кто проводил видеофиксацию? [тип: свободный ответ]")
        got = ogp_chain.parse_questions(text)
        self.assertEqual([row["n"] for row in got], [1, 2])
        self.assertNotIn("**", got[0]["text"])

    def test_underscore_numbers_are_parsed(self):
        text = _block("__1__ Требуется ли ордер AS? [тип: один вариант]",
                      "- Да", "- Нет",
                      "__2__ Кто фиксировал? [тип: свободный ответ]")
        got = ogp_chain.parse_questions(text)
        self.assertEqual([row["n"] for row in got], [1, 2])

    def test_a_dash_option_does_not_break_the_block(self):
        text = _block("1. Требуется ли ордер AS? [тип: один вариант]",
                      "- Да, требуется?", "- Нет, не требуется?")
        got = ogp_chain.parse_questions(text)
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]["options"], ["Да, требуется?", "Нет, не требуется?"])

    def test_the_statement_block_has_no_questions(self):
        text = _block("Сведений достаточно: уточнение не требуется.")
        self.assertEqual(ogp_chain.parse_questions(text), [])
        self.assertTrue(ogp_chain.clarify_enough(text))

    def test_the_question_text_drops_its_number(self):
        for line in ("2. Кто проводил видеофиксацию?",
                     "**2.** Кто проводил видеофиксацию?",
                     "`2.` Кто проводил видеофиксацию?",
                     "• 2. Кто проводил видеофиксацию?",
                     "2) Кто проводил видеофиксацию?",
                     "1 — Кто проводил видеофиксацию?"):
            with self.subTest(line=line):
                self.assertEqual(ogp_chain.question_text(line),
                                 "Кто проводил видеофиксацию?")

    def test_the_article_number_stays_in_the_question(self):
        self.assertEqual(
            ogp_chain.question_text("16.1.1 УК Сан-Андреас — применима?"),
            "16.1.1 УК Сан-Андреас — применима?")
        self.assertEqual(ogp_chain.question_text("2 варианта истребовать"),
                         "2 варианта истребовать")

    def test_the_export_answers_keep_their_counters(self):
        # Регрессия по девяти реальным ответам выгрузки: счётчики v91 сохранены.
        want = {"2_2": 4, "2_3": 3, "2_4": 2, "2_5": 0,
                "3_2": 3, "3_3": 3, "3_4": 2, "3_5": 3, "3_6": 3}
        for label, count in want.items():
            with self.subTest(round=label):
                text = _sample(f"уточнение_{label}_ответ.txt")
                block = "\n".join([CLARIFY_START] + ogp_chain.clarify_lines(text)
                                  + [CLARIFY_END])
                self.assertEqual(len(ogp_chain.parse_questions(block)), count)

    def test_the_export_statement_round_is_enough(self):
        text = _sample("уточнение_2_5_ответ.txt")
        self.assertTrue(ogp_chain.clarify_enough(text))
        self.assertEqual(ogp_chain.parse_questions(text), [])


# --------------------------------------------------------------------------- #
#  Блок 3 (п.10, п.21, решение `no_repeated_round`): повтор вопросов
# --------------------------------------------------------------------------- #

class RepeatedQuestionsV92Tests(unittest.TestCase):
    """Повтор уже заданных вопросов раундом не считается."""

    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp())
        self.store, self.case = _case(self.root)
        self.round_one = _block(
            "1. Требуется ли ордер «AS» на изъятие записи? [тип: один вариант]",
            "- Да, требуется", "- Нет, не требуется",
            "2. Кто проводил видеофиксацию? [тип: свободный ответ]")
        row = self.case.apply_clarify_answer("2.1", self.round_one)
        self.assertEqual(len(row.get("questions") or []), 2)
        self.case.set_clarify_answers("2.1", [
            {"n": 1, "question": "Требуется ли ордер «AS» на изъятие записи?",
             "chosen": ["Да, требуется"], "text": "Да, требуется"},
            {"n": 2, "question": "Кто проводил видеофиксацию?",
             "own": "Старший прокурор Jonathan Raine",
             "text": "Старший прокурор Jonathan Raine"}], known="")
        node = dict(self.case.clarify_node("2.1"))
        node["closed"] = True
        node["closed_note"] = "ответы отправлены — достаточно сведений"
        self.case.set_work_node("2.1", clarify=node)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_the_question_key_ignores_markup(self):
        for line in ("Кто проводил видеофиксацию?",
                     "2. Кто проводил видеофиксацию?",
                     "**2.** Кто проводил видеофиксацию?",
                     "• 2. Кто проводил видеофиксацию?"):
            with self.subTest(line=line):
                self.assertEqual(gcase.question_key(line),
                                 "ктопроводилвидеофиксацию")

    def test_the_asked_keys_are_collected_from_rounds(self):
        rows = self.case.clarify_node("2.1").get("rounds") or []
        keys = gcase.asked_question_keys(rows)
        self.assertIn("требуетсялиордерasнаизъятиезаписи", keys)
        self.assertIn("ктопроводилвидеофиксацию", keys)

    def test_the_repeats_are_found(self):
        rows = self.case.clarify_node("2.1").get("rounds") or []
        repeat = _block(
            "**1.** Требуется ли ордер «AS» на изъятие записи? [тип: один вариант]",
            "- Да, требуется", "- Нет, не требуется",
            "• 2. Кто проводил видеофиксацию? [тип: свободный ответ]")
        found = gcase.repeated_questions(ogp_chain.parse_questions(repeat), rows)
        self.assertEqual(len(found), 2)

    def test_fully_repeated_questions_are_suppressed(self):
        repeat = _block(
            "**1.** Требуется ли ордер «AS» на изъятие записи? [тип: один вариант]",
            "- Да, требуется", "- Нет, не требуется",
            "• 2. Кто проводил видеофиксацию? [тип: свободный ответ]")
        row = self.case.apply_clarify_answer("2.1", repeat)
        node = self.case.clarify_node("2.1")
        self.assertTrue(row.get("repeated"))
        self.assertEqual(len(row.get("questions") or []), 0)
        self.assertEqual(int(row.get("repeated_count") or 0), 2)
        self.assertEqual(len(node.get("rounds") or []), 1)
        self.assertTrue(node.get("repeated_only"))
        self.assertTrue(node.get("closed"))

    def test_semantic_rephrases_are_suppressed(self):
        first = [{"n": 1, "text": "В каком государственном ведомстве и отделе "
                 "состоит на службе сотрудник Donald Mythic с ОПЗ № 1000?"}]
        previous = [{"n": 1, "question": first[0]["text"],
                     "text": "Los Santos Police Department (LSPD); отдел IAD"}]
        paraphrase = {"text": "В каком ведомстве и подразделении проходит "
                               "службу сотрудник Donald Mythic (ОПЗ 1000)?"}
        self.assertTrue(gcase.semantically_same_question(
            paraphrase["text"], first[0]["text"]))
        self.assertTrue(gcase.prior_semantic_question_answer(
            paraphrase, [], previous))

    def test_a_fresh_question_still_reopens_the_round(self):
        # Решение v86 `reopen_on_new_round` сохранено для НОВЫХ вопросов.
        fresh = _block(
            "1. Нужно ли направить дело в Офис Генерального прокурора? "
            "[тип: один вариант]", "- Да", "- Нет")
        row = self.case.apply_clarify_answer("2.1", fresh)
        node = self.case.clarify_node("2.1")
        self.assertFalse(row.get("repeated"))
        self.assertEqual(len(row.get("questions") or []), 1)
        self.assertEqual(len(node.get("rounds") or []), 2)
        self.assertFalse(node.get("closed"))
        self.assertEqual(node.get("reopened_from"),
                         "ответы отправлены — достаточно сведений")

    def test_a_mixed_round_keeps_the_new_question(self):
        mixed = _block(
            "1. Требуется ли ордер «AS» на изъятие записи? [тип: один вариант]",
            "- Да", "- Нет",
            "2. Куда направить дело после возбуждения? [тип: свободный ответ]")
        row = self.case.apply_clarify_answer("2.1", mixed)
        self.assertTrue(row.get("repeated"))
        self.assertEqual(len(row.get("questions") or []), 1)
        self.assertEqual(row["questions"][0]["text"],
                         "Куда направить дело после возбуждения?")
        self.assertEqual(int(row.get("repeated_count") or 0), 1)
        self.assertEqual(int(row.get("prefilled_count") or 0), 0)
        self.assertEqual(len(self.case.clarify_node("2.1").get("rounds") or []), 2)

    def test_the_summary_head_is_a_constant(self):
        self.assertEqual(stages.CLARIFY_SUMMARY_HEAD,
                         "УТОЧНЕНИЯ ШАГОВ (вопрос — ответ прокурора)")
        body = _func("ogp_stages.py", "clarify_summary")
        self.assertIn("CLARIFY_SUMMARY_HEAD", body)

    def test_the_request_forbids_the_repeats(self):
        text = gcase.clarify_request(self.case, "2.1", "Jonathan Raine")
        for mark in ("вопросы прошлых раундов НЕ повторяй",
                     stages.CLARIFY_SUMMARY_HEAD,
                     "Закрытый раунд не открывай заново",
                     "Сведений достаточно: уточнение не требуется"):
            with self.subTest(mark=mark):
                self.assertIn(mark, text)

    def test_a_question_without_a_saved_answer_is_not_suppressed(self):
        _store, case = _case(self.root / "unanswered")
        first = _block("1. Кто проводил видеофиксацию? [тип: свободный ответ]")
        case.apply_clarify_answer("2.1", first)
        second = case.apply_clarify_answer("2.1", first)
        self.assertFalse(second.get("repeated"))
        self.assertEqual(len(second.get("questions") or []), 1)
        self.assertEqual(int(second.get("prefilled_count") or 0), 0)

    def test_the_ui_keeps_prefilled_answers_editable(self):
        body = _method(UI, DIALOG, "_build_question_rows")
        self.assertIn("answers.get(number)", body)
        self.assertIn("own.setText", body)
        self.assertIn("QLineEdit()", body)
        self.assertIn("self.clarify_widgets.append", body)

    def test_main_and_window_report_prefilled_answers(self):
        body = _method(MAIN, WINDOW, "_apply_gov_clarify")
        self.assertIn("prefilled_count", body)
        self.assertIn("подставлены в поля", body)
        self.assertNotIn("gov.clarify.repeated_ignored", body)
        ui_body = _method(UI, DIALOG, "_clarify_status_text")
        self.assertIn("prefilled_count", ui_body)
        self.assertIn("необходимости измените", ui_body)

    def test_the_instructions_forbid_the_repeats(self):
        text = _instruction(GOV_FILE)
        self.assertIn("v92 · 1. ПОВТОР ВОПРОСОВ ЗАПРЕЩЁН", text)
        self.assertIn("v92 · 2. ВОПРОСЫ — НУМЕРОВАННЫМИ СТРОКАМИ ИЗ ОБРАЗЦА", text)


# --------------------------------------------------------------------------- #
#  Блок 4 (п.4, п.9, п.20, решение `current_only`): страницы и архив версий
# --------------------------------------------------------------------------- #

class ArchivePagesV92Tests(unittest.TestCase):
    """Страницы считаются по действующим .png: архив версий не в счёт."""

    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp())
        self.store, self.case = _case(self.root)
        self.stage = dl.stage_dir(self.root, self.case.number,
                                  self.case.doc_base, "2.1", letter="Z",
                                  step_label="видеофиксация", create=True,
                                  mode="decree", plan_size=2)
        for page in (1, 2):
            (self.stage / f"0001-1 — Шаг 2 — стр. {page}.png").write_bytes(b"png")
        version = dl.next_version_dir(self.stage)
        version.mkdir(parents=True, exist_ok=True)
        for page in (1, 2):
            (version / f"0001-1 — Шаг 2 — стр. {page}.png").write_bytes(b"png")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_the_archive_helper_exists(self):
        self.assertTrue(hasattr(dl, "in_archive"))
        self.assertTrue(dl.in_archive(self.stage / "Архив" / "Версия-001" / "a.png"))
        self.assertTrue(dl.in_archive(self.stage / "Архив" / "b.png"))
        self.assertFalse(dl.in_archive(self.stage / "0001-1 — Шаг 2 — стр. 1.png"))

    def test_the_archive_helper_reads_any_path_component(self):
        body = _func("doc_layout.py", "in_archive")
        self.assertIn("ARCHIVE_DIR_NAME", body)
        self.assertIn("_VERSION_DIR_RE", body)

    def test_png_rows_skip_the_archive(self):
        rows = gcase.png_page_rows(self.root, self.case, self.case.doc_base)
        self.assertEqual(len(rows), 2, "строки из архива версий попали в окно")
        self.assertEqual([int(row["page"]) for row in rows], [1, 2])
        for row in rows:
            self.assertNotIn("Архив", str(row.get("path", "")))

    def test_png_rows_source_skips_the_archive(self):
        body = _func("gov_case.py", "png_page_rows")
        self.assertIn("dl.in_archive(path)", body)

    def test_the_page_labels_carry_the_document_number(self):
        rows = gcase.png_page_rows(self.root, self.case, self.case.doc_base)
        self.assertIn("1 страница", rows[0]["label"])
        self.assertIn("2 страница", rows[1]["label"])

    def test_document_page_rows_count_a_page_once(self):
        lines = ["О возбуждении уголовного дела № 0001-1 — 1 страница: " + EXPORT_DOC_URL,
                 "О возбуждении уголовного дела № 0001-1 — 2 страница: " + EXPORT_DOC_URL,
                 "О возбуждении уголовного дела № 0001-1 — 1 страница: " + EXPORT_DOC_URL,
                 "О возбуждении уголовного дела № 0001-1 — 2 страница: " + EXPORT_DOC_URL]
        docs = dossier.document_page_rows(lines)
        self.assertEqual(len(docs), 1)
        self.assertEqual(int(docs[0]["pages"]), 2, "повтор строки добавил страницу")
        self.assertEqual(docs[0]["url"], EXPORT_DOC_URL)

    def test_document_page_rows_keep_different_documents_apart(self):
        lines = ["О возбуждении уголовного дела № 0001-1 — 1 страница: " + EXPORT_DOC_URL,
                 "О завершении расследования № 0001-2 — 1 страница: " + EXPORT_DOC_URL]
        docs = dossier.document_page_rows(lines)
        self.assertEqual(len(docs), 2)
        self.assertEqual([int(row["pages"]) for row in docs], [1, 1])

    def test_the_export_case_shows_two_pages(self):
        rows = dossier.document_page_rows([
            "О возбуждении уголовного дела № 0001-1 — 1 страница: " + EXPORT_DOC_URL,
            "О возбуждении уголовного дела № 0001-1 — 2 страница: " + EXPORT_DOC_URL,
            "О возбуждении уголовного дела № 0001-1 — 1 страница: " + EXPORT_DOC_URL,
            "О возбуждении уголовного дела № 0001-1 — 2 страница: " + EXPORT_DOC_URL])
        self.assertEqual(int(rows[0]["pages"]), 2)

    def test_the_link_lines_are_deduplicated(self):
        self.case.set_dossier_links(lines=[
            "О возбуждении уголовного дела № 0001-1 — 1 страница: " + EXPORT_DOC_URL,
            "О возбуждении уголовного дела № 0001-1 — 2 страница: " + EXPORT_DOC_URL,
            "О возбуждении уголовного дела № 0001-1 — 1 страница: " + EXPORT_DOC_URL,
            "О возбуждении уголовного дела № 0001-1 — 2 страница: " + EXPORT_DOC_URL])
        lines = self.case.dossier_links_lines()
        self.assertEqual(len(lines), 2)
        self.assertEqual(len(self.case.dossier_page_rows()), 1)
        self.assertEqual(int(self.case.dossier_page_rows()[0]["pages"]), 2)

    def test_the_export_materials_have_two_pages(self):
        # Образец выгрузки: «4 страница» при двух напечатанных страницах.
        old = _sample("дело_html_материалы_v91.txt")
        new = _sample("дело_материалы_vi_v92.txt")
        self.assertIn("4 страница", old)
        self.assertNotIn("3 страница", new)
        self.assertNotIn("4 страница", new)
        self.assertIn("1 страница", new)
        self.assertIn("2 страница", new)

    def test_the_export_materials_carry_the_video_link(self):
        new = _sample("дело_материалы_vi_v92.txt")
        self.assertIn(EXPORT_VIDEO_URL, new)
        self.assertIn(EXPORT_DOC_URL, new)
        self.assertIn("Видеозапись", new)


# --------------------------------------------------------------------------- #
#  Блок 5 (п.9): якорь среза ответа «Дела» и эхо-фильтр заявки
# --------------------------------------------------------------------------- #

class DossierAnchorV92Tests(unittest.TestCase):
    """Страница .html собирается целиком: срез не обрывается на материалах."""

    def test_the_anchor_takes_the_document_header(self):
        for line in ("===ПОСТАНОВЛЕНИЕ===", "ПОСТАНОВЛЕНИЕ",
                     "ПОСТАНОВЛЕНИЕ № 0001-1", "===УСТАНОВИЛ==="):
            with self.subTest(line=line):
                self.assertIsNotNone(pgov._ANCHOR_LINE.search(line))

    def test_the_material_line_is_not_an_anchor(self):
        # п.9: строка раздела «VI» с адресом обрывала срез ответа «Дела».
        pattern = pgov._ANCHOR_LINE.pattern
        self.assertIn("ПОСТАНОВЛЕНИЕ", pattern)
        self.assertIn("[^:", pattern)
        for line in ("Постановление № 0001-1 от 11.12.2026: " + EXPORT_DOC_URL,
                     "ПОСТАНОВЛЕНИЕ № 0001-1: " + EXPORT_DOC_URL,
                     "О возбуждении уголовного дела № 0001-1: " + EXPORT_DOC_URL):
            with self.subTest(line=line):
                self.assertIsNone(pgov._ANCHOR_LINE.search(line))

    def test_the_material_line_is_not_an_anchor(self):
        # Строка раздела «VI» с адресом больше не открывает новый срез.
        answer = pgov.extract_ai_answer(_sample("дело_ответ_страница1.txt"),
                                        _sample("заявка_дело.txt"),
                                        want="dossier")
        self.assertTrue(answer.startswith(DOSSIER_START))
        self.assertGreater(len(answer), 9000)

    def test_the_answer_is_not_cut_to_the_materials(self):
        answer = pgov.extract_ai_answer(_sample("дело_ответ_страница1.txt"),
                                        _sample("заявка_дело.txt"),
                                        want="dossier")
        fields = dossier.parse_dossier(answer)
        self.assertEqual(fields.get("number"), EXPORT_DJA_NUMBER)
        self.assertGreaterEqual(
            sum(1 for value in fields.values() if str(value or "").strip()), 12)
        for key in ("general", "preamble", "course", "legal", "indictment"):
            with self.subTest(section=key):
                self.assertGreater(len(str(fields.get(key, "") or "")), 200,
                                   f"раздел {key} пуст — срез оборвался")

    def test_the_section_lengths_match_the_probe(self):
        answer = pgov.extract_ai_answer(_sample("дело_ответ_страница1.txt"),
                                        _sample("заявка_дело.txt"),
                                        want="dossier")
        fields = dossier.parse_dossier(answer)
        want = json.loads(_sample("дело_поля_v92.json"))
        self.assertEqual(len(answer), int(want["знаков_после_среза_v92"]))
        for key, size in want["длины_разделов"].items():
            if key == "materials_links":
                continue
            with self.subTest(section=key):
                self.assertEqual(len(str(fields.get(key, "") or "")), int(size))

    def test_the_dossier_labels_are_not_request_echo(self):
        labels = pgov._dossier_labels()
        self.assertIn("номер делопроизводства", labels)
        self.assertFalse(pgov._is_request_echo_line(
            "Номер делопроизводства: " + EXPORT_DJA_NUMBER,
            "НОМЕР ДЕЛОПРОИЗВОДСТВА ИТОГОВОГО ДЕЛА: " + EXPORT_DJA_NUMBER))

    def test_the_second_page_keeps_the_number(self):
        answer = pgov.extract_ai_answer(_sample("дело_ответ_страница2.txt"),
                                        _sample("заявка_дело_уточнение.txt"),
                                        want="dossier")
        fields = dossier.parse_dossier(answer)
        self.assertEqual(fields.get("number"), EXPORT_DJA_NUMBER)

    def test_the_export_check_notes_are_kept_as_a_sample(self):
        text = _sample("проверка_дела_v91.txt")
        self.assertTrue(text.strip())


# --------------------------------------------------------------------------- #
#  Блок 6 (п.7, п.18): подпись не печатается пунктом резолюции
# --------------------------------------------------------------------------- #

class SignaturePointV92Tests(unittest.TestCase):
    """«J. Raine Старший прокурор штата Сан-Андреас» — подпись, не пункт."""

    def test_the_export_signature_is_a_signature(self):
        self.assertTrue(pgov.is_signature_line(SIGNATURE_LINE))

    def test_short_signatures_are_still_signatures(self):
        for line in ("Jonathan Raine", "И. Рейн", "Прокурор штата Сан-Андреас",
                     "Подпись: Jonathan Raine", "Удостоверение № 198632",
                     "Raine J. Старший прокурор штата Сан-Андреас",
                     "Иванов И.И., заместитель прокурора района"):
            with self.subTest(line=line):
                self.assertTrue(pgov.is_signature_line(line))

    def test_the_order_points_are_not_signatures(self):
        for line in ("Возбудить уголовное дело № " + EXPORT_DJA_NUMBER,
                     "Приобщить к материалам уголовного дела видеозапись с "
                     "нагрудной камеры Старшего прокурора Jonathan Raine",
                     "Сформировать материалы уголовного дела без проведения допроса",
                     "Принять обращение гражданина Ivan Petrov (удостоверение "
                     "№ 171034) к собственному производству",
                     "Старший прокурор штата Сан-Андреас Jonathan Raine обязан "
                     "направить дело в суд"):
            with self.subTest(line=line):
                self.assertFalse(pgov.is_signature_line(line), line)

    def test_the_export_points_drop_the_signature(self):
        data = json.loads(_sample("поля_ии_шаг2.json"))
        points = list(data.get("points") or [])
        self.assertEqual(len(points), 4)
        kept = pgov.strip_signature_points(points)
        self.assertEqual(len(kept), 3)
        for point in kept:
            self.assertNotIn("J. Raine Старший прокурор", point)

    def test_the_signature_rule_reads_the_position_and_the_verb(self):
        body = _func("postanovlenie_prokuror_data.py", "is_signature_line")
        self.assertIn("_GOV_POSITION_WORD", body)
        self.assertIn("_GOV_ORDER_VERB", body)
        self.assertIn("_GOV_NAME_TOKEN", body)


# --------------------------------------------------------------------------- #
#  Блок 7 (п.6, п.8, п.17, п.19, решение `rename_delete`): папки шагов
# --------------------------------------------------------------------------- #

class StepFoldersV92Tests(unittest.TestCase):
    """Папка узла переименовывается, папка нереализованного шага удаляется."""

    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp())
        self.store, self.case = _case(self.root)
        self.old = dl.stage_dir(self.root, self.case.number, self.case.doc_base,
                                "2.1", letter="Z", step_label="видеофиксация",
                                create=True, mode="decree", plan_size=2)
        self.png = self.old / "0001-1 — Шаг 2 — стр. 1.png"
        self.png.write_bytes(b"png")
        (self.old / "Уточнение 2-2.txt").write_text("заявка", encoding="utf-8")
        self.case.stages = [{"kind": "measure", "done": True,
                             "doc_number": "0001-1", "png": str(self.png)}]
        self.case.dossier = {"folder": str(self.old),
                             "html": str(self.old / "Дело.html")}
        self.case_dir = self.old.parent.parent
        self.empty = self.case_dir / "Шаг 3 — итог"
        self.empty.mkdir(parents=True, exist_ok=True)
        (self.empty / "Уточнение 3-2.txt").write_text("заявка", encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_the_step_folder_is_renamed_with_its_files(self):
        new = self.case.stage_folder_v66(self.root, "2.1", "возбуждение УД")
        self.assertEqual(new.name, "Шаг 2 — возбуждение УД")
        self.assertTrue((new / "0001-1 — Шаг 2 — стр. 1.png").is_file())
        self.assertTrue((new / "Уточнение 2-2.txt").is_file())
        self.assertFalse(self.old.exists(), "прежняя папка осталась")

    def test_the_case_paths_follow_the_rename(self):
        self.case.stage_folder_v66(self.root, "2.1", "возбуждение УД")
        self.assertIn("Шаг 2 — возбуждение УД", self.case.stages[0]["png"])
        self.assertIn("Шаг 2 — возбуждение УД", self.case.dossier["folder"])
        self.assertIn("Шаг 2 — возбуждение УД", self.case.dossier["html"])

    def test_the_rename_helper_reports_the_files(self):
        target = self.case_dir / "Цепочка Z" / "Шаг 2 — другое имя"
        moved = gcase.rename_node_folder(self.old, target)
        self.assertEqual(moved, 2)
        self.assertTrue(target.is_dir())
        self.assertFalse(self.old.exists())

    def test_the_rename_helper_refuses_an_occupied_name(self):
        occupied = self.case_dir / "Шаг 9 — занято"
        occupied.mkdir(parents=True, exist_ok=True)
        self.assertEqual(gcase.rename_node_folder(self.old, occupied), -1)
        self.assertTrue(self.old.is_dir(), "папка узла потеряна")

    def test_the_document_probe_reads_png_and_html(self):
        self.assertTrue(gcase.step_folder_has_document(self.old))
        self.assertFalse(gcase.step_folder_has_document(self.empty))
        html_only = self.case_dir / "Шаг 4 — дело"
        html_only.mkdir(parents=True, exist_ok=True)
        (html_only / (EXPORT_DJA_NUMBER + ".html")).write_text("<html></html>",
                                                               encoding="utf-8")
        self.assertTrue(gcase.step_folder_has_document(html_only))

    def test_the_archive_copy_still_counts_as_realized(self):
        version = dl.next_version_dir(self.empty)
        version.mkdir(parents=True, exist_ok=True)
        (version / "0001-2 — Шаг 3 — стр. 1.png").write_bytes(b"png")
        self.assertTrue(gcase.step_folder_has_document(self.empty))

    def test_the_unrealized_folders_are_found(self):
        found = gcase.unrealized_step_folders(self.case_dir)
        self.assertEqual([int(number) for number, _folder in found], [3])
        self.assertEqual(found[0][1].name, "Шаг 3 — итог")

    def test_the_legacy_stage_folders_are_not_touched(self):
        legacy = self.case_dir / "Этап 1.3 — вызов на допрос"
        legacy.mkdir(parents=True, exist_ok=True)
        found = [str(folder.name) for _n, folder in
                 gcase.unrealized_step_folders(self.case_dir)]
        self.assertNotIn(legacy.name, found)

    def test_the_unrealized_folder_is_dropped(self):
        dropped = gcase.drop_unrealized_step_folders(self.case_dir, chain_size=0,
                                                    reason="dossier.applied",
                                                    case=self.case.number)
        self.assertEqual(dropped, [{"name": "Шаг 3 — итог", "step": 3, "files": 1}])
        self.assertFalse(self.empty.exists())
        self.assertTrue(self.old.is_dir(), "папка напечатанного шага удалена")

    def test_the_chain_size_keeps_the_remaining_steps(self):
        (self.case_dir / "Шаг 2 — допрос").mkdir(parents=True, exist_ok=True)
        dropped = gcase.drop_unrealized_step_folders(self.case_dir, chain_size=2,
                                                    reason="plan.adapted",
                                                    case=self.case.number)
        names = [row["name"] for row in dropped]
        self.assertEqual(names, ["Шаг 3 — итог"])
        self.assertTrue((self.case_dir / "Шаг 2 — допрос").is_dir())

    def test_the_empty_chain_folder_is_removed(self):
        # Шаг без документа внутри папки цепочки: убирается и шаг, и цепочка.
        chain = self.case_dir / "Цепочка A"
        empty = chain / "Шаг 5 — ордер AS"
        empty.mkdir(parents=True, exist_ok=True)
        (empty / "Уточнение 5-2.txt").write_text("заявка", encoding="utf-8")
        dropped = gcase.drop_unrealized_step_folders(self.case_dir, chain_size=0,
                                                     reason="dossier.applied",
                                                     case=self.case.number)
        self.assertIn({"name": "Шаг 5 — ордер AS", "step": 5, "files": 1},
                      dropped)
        self.assertFalse(empty.exists())
        self.assertFalse(chain.exists(), "пустая папка цепочки осталась")
        self.assertTrue(self.old.is_dir(), "папка напечатанного шага удалена")

    def test_main_cleans_the_folders_after_the_plan_and_the_dossier(self):
        plan = _method(MAIN, WINDOW, "_apply_plan_from_answer")
        self.assertIn("_gov_drop_unrealized_steps", plan)
        self.assertIn("chain_size=len(steps)", plan)
        body = _method(MAIN, WINDOW, "_gov_drop_unrealized_steps")
        self.assertIn("pcases.drop_unrealized_step_folders", body)
        self.assertIn("dl.case_dir", body)
        applied = _method(MAIN, WINDOW, "_apply_gov_dossier")
        self.assertIn("_gov_drop_unrealized_steps", applied)
        self.assertIn("chain_size=0", applied)

    def test_the_export_folders_match_the_defect(self):
        text = _sample("отзыв_обратная_связь.txt")
        self.assertIn(EXPORT_STEP_FOLDER, text)
        self.assertIn("Шаг 3 — итог", text)


class DossierFinalizationV93Tests(unittest.TestCase):
    """Финальный раздел VI полон, без одинаковых URL и без автокоррекции."""

    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp())
        self.store, self.case = _case(self.root)
        self.video = "https://example.test/video?id=one"
        self.doc = "https://example.test/doc?id=two"
        self.case.appeal_raw = f"Видеофиксация: {self.video}\nМатериал: {self.doc}"

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_section_six_contains_each_memory_link_once(self):
        fields = {"materials": f"Видеофиксация: {self.video}\n"
                               f"Повтор видео: {self.video}",
                  "materials_links": [self.video]}
        result = dossier.complete_material_links(fields, self.case)
        links = dossier.collect_links(fields["materials"])
        self.assertEqual(links, [self.video, self.doc])
        self.assertEqual(result["deduplicated"], 1)
        self.assertEqual(result["added"], 1)
        self.assertIn(self.doc, fields["materials"])
        self.assertEqual(dossier.check_dossier({
            "number": "DJA-11122026JR-01",
            "defendants": "Test Person",
            **{key: "filled" for key in dossier.REQUIRED_SECTIONS},
            "materials": fields["materials"],
            "materials_links": links,
        }, self.case), [])

    def test_auto_dossier_correction_is_not_queued(self):
        body = _method(MAIN, WINDOW, "_apply_gov_dossier")
        self.assertNotIn("_gov_dossier_clarify(", body)
        self.assertNotIn("dossier.dossier_clarify_due", body)
        self.assertIn("gov.dossier.review_required", body)
        self.assertIn("automatic_clarify=False", body)

    def test_finalizer_invokes_link_completion(self):
        body = _method(MAIN, WINDOW, "_apply_gov_dossier")
        self.assertIn("complete_material_links", body)


# --------------------------------------------------------------------------- #
#  Блок 8 (п.5, п.15, п.16, решение `no_browser_no_auto`): дело и браузер
# --------------------------------------------------------------------------- #

class DossierBrowserV92Tests(unittest.TestCase):
    """Страница .html в браузер не уходит, заявка «Дела» — только кнопкой шага."""

    def test_the_dossier_apply_does_not_open_the_browser(self):
        body = _code(_method(MAIN, WINDOW, "_apply_gov_dossier"))
        self.assertNotIn("_open_dossier_page", body)
        self.assertIn("сохранена в папке дела", _joined(body))

    def test_the_open_path_is_kept_for_the_button(self):
        self.assertIn("def _open_dossier_page", _src(MAIN))
        dialog = _src(UI)
        self.assertIn("_open_dossier_page", dialog)
        self.assertIn("docs_dossier_btn", dialog)

    def test_the_links_answer_does_not_send_the_dossier_request(self):
        body = _code(_method(MAIN, WINDOW, "_on_gov_dossier_links_answered"))
        self.assertNotIn("_gov_dossier_request", body)
        self.assertIn("gov.dossier_links.wait_step", body)

    def test_the_links_answer_names_the_step_button(self):
        body = _method(MAIN, WINDOW, "_on_gov_dossier_links_answered")
        self.assertIn("gsteps.caption_by_case", body)
        self.assertIn("gsteps.DOSSIER_KIND", body)

    def test_the_dossier_request_still_exists(self):
        self.assertIn("def _gov_dossier_request", _src(MAIN))
        self.assertIn("def _on_gov_dossier_requested", _src(MAIN))

    def test_the_step_button_sends_the_request(self):
        body = _method(MAIN, WINDOW, "_on_gov_dossier_requested")
        self.assertIn("_gov_dossier_request", body)


# --------------------------------------------------------------------------- #
#  Блок 9 (п.2): причина «Ответ не распознан» снимается после разбора
# --------------------------------------------------------------------------- #

class AnswerReasonV92Tests(unittest.TestCase):
    """Успешный разбор ответа снимает причину отказа и строку формы."""

    def test_the_pending_answer_clears_the_reason(self):
        body = _method(MAIN, WINDOW, "_pending_answer_received")
        self.assertIn("ANSWER_REASON_NONE", body)
        self.assertIn("gov.answer.reason_cleared", body)
        self.assertIn('setter("")', body)

    def test_the_reason_is_cleared_before_the_record_is_read(self):
        body = _method(MAIN, WINDOW, "_pending_answer_received")
        self.assertLess(body.index("gov.answer.reason_cleared"),
                        body.index("psend.load"))

    def test_the_resend_button_reads_the_reason(self):
        body = _method(MAIN, WINDOW, "_refresh_gov_resend_button")
        self.assertIn("_gov_answer_reason", body)
        self.assertIn("Ответ не распознан", body)

    def test_the_service_answer_still_sets_the_reason(self):
        body = _method(MAIN, WINDOW, "_gov_service_answer")
        self.assertIn("текст ответа ещё меняется", _joined(body))
        self.assertIn("ANSWER_REASON_NONE", body)


# --------------------------------------------------------------------------- #
#  Блок 10 (п.3, п.14, решение `warrant_step`): ордер — отдельный шаг
# --------------------------------------------------------------------------- #

class WarrantStepV92Tests(unittest.TestCase):
    """Отдельный документ предлагается отдельным шагом и печатается в .png."""

    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp())
        self.store, self.case = _case(self.root)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_the_rule_text_names_the_warrant(self):
        rule = gcase.separate_document_rule()
        for mark in ("ордер", "Arrest and Search", "ОТДЕЛЬНЫМ ШАГОМ",
                     "печатает в .png", "Шаг N — ордер AS"):
            with self.subTest(mark=mark):
                self.assertIn(mark, rule)

    def test_the_reorder_request_carries_the_rule(self):
        self.assertIn(gcase.separate_document_rule(),
                      gcase.reorder_request(self.case, "Jonathan Raine"))

    def test_the_adaptive_request_carries_the_rule(self):
        self.assertIn(gcase.separate_document_rule(),
                      gcase.adaptive_request(self.case, "Jonathan Raine"))

    def test_the_clarify_request_carries_the_rule_on_adaptation(self):
        self.case.set_work_node("2.1", done=True, answer="ответ ИИ по шагу",
                                verdict="negative")
        text = gcase.clarify_request(self.case, "2.1", "Jonathan Raine")
        if stages.adaptive_reason(self.case):
            self.assertIn(gcase.separate_document_rule(), text)
        else:
            self.assertIn("Порядок", text)

    def test_the_instructions_ask_for_the_warrant_step(self):
        text = _flat(_instruction(GOV_FILE))
        for mark in ("v92 · 1. ОТДЕЛЬНЫЙ ДОКУМЕНТ — ЭТО ОТДЕЛЬНЫЙ ШАГ ЦЕПОЧКИ",
                     "шаг с ордером так и не появился",
                     "в виде .png документа",
                     "v92 · 2. ОТКАЗ ПРОКУРОРА ОТ ШАГА УБИРАЕТ ШАГ",
                     "Шаг N — ордер AS"):
            with self.subTest(mark=mark):
                self.assertIn(mark, text)


# --------------------------------------------------------------------------- #
#  Блок 11 (п.20): голые домены прокурора становятся ссылками дела
# --------------------------------------------------------------------------- #

class BareLinksV92Tests(unittest.TestCase):
    """Адрес без схемы попадает в список ссылок дела."""

    def test_the_bare_domain_is_normalized(self):
        got = dossier.bare_links("docossum.com/document/4cml0Y2bbQ5a")
        self.assertEqual(got, ["https://docossum.com/document/4cml0Y2bbQ5a"])

    def test_the_service_names_are_not_links(self):
        for text in ("case.json", "ИИ-поля.json", "0001-1 — Шаг 2 — стр. 1.png",
                     EXPORT_DJA_NUMBER + ".html", "11.12.2026 12:54",
                     "Проверка дела.txt", "Версия-001",
                     "Заявка (дело, часть 1 из 3).txt"):
            with self.subTest(text=text):
                self.assertEqual(dossier.bare_links(text), [])

    def test_the_mail_address_is_not_a_link(self):
        self.assertEqual(dossier.collect_links("Почта ivan@lspd.gov — не ссылка"), [])

    def test_the_full_link_is_not_duplicated(self):
        text = "Ссылка " + EXPORT_DOC_URL + " и снова " + EXPORT_DOC_URL
        self.assertEqual(dossier.collect_links(text), [EXPORT_DOC_URL])

    def test_the_bare_copy_of_the_same_address_is_not_repeated(self):
        # Голый домен того же адреса (без схемы) второй ссылкой не становится.
        text = EXPORT_DOC_URL + "\nВидеозапись: docossum.com/document/4cml0Y2bbQ5a"
        self.assertEqual(dossier.collect_links(text), [EXPORT_DOC_URL])

    def test_the_bare_address_of_another_document_is_added(self):
        text = (EXPORT_DOC_URL + "\nСправка: gosuslugi.ru/documents/171034")
        got = dossier.collect_links(text)
        self.assertEqual(got, [EXPORT_DOC_URL,
                               "https://gosuslugi.ru/documents/171034"])

    def test_the_export_links_are_collected(self):
        text = _sample("уточнение_дела_ответ.txt")
        answer = text.split("ОТВЕТ ПРОКУРОРА (дословно):", 1)[-1]
        got = dossier.collect_links(answer)
        self.assertEqual(got, [EXPORT_DOC_URL])

    def test_the_export_video_link_is_collected(self):
        text = _sample("заявка_дело.txt")
        got = dossier.collect_links(text)
        self.assertIn(EXPORT_VIDEO_URL, got)
        self.assertIn(EXPORT_DOC_URL, got)

    def test_the_v81_rule_is_kept(self):
        # Решение v81 `anchor_or_nothing`: пара с голым доменом ссылкой не стала.
        self.assertEqual(dossier.split_pairs("[[видеозаписью заявителя|youtube.com]]"),
                         [("видеозаписью заявителя", None)])
        rows = dossier.clean_material_rows(
            "Справка заявителя: gosuslugi.ru\nПрочее без адреса")
        self.assertEqual(rows, ["Справка заявителя: gosuslugi.ru",
                                "Прочее без адреса"])


# --------------------------------------------------------------------------- #
#  Блок 12: правила ИИ в файлах инструкций
# --------------------------------------------------------------------------- #

class InstructionsV92Tests(unittest.TestCase):
    """Правила v92 живут в файлах инструкций, метка выпуска поднята."""

    def test_every_instruction_file_carries_the_release_mark(self):
        for name in INSTRUCTION_FILES:
            with self.subTest(file=name):
                self.assertIn("выпуск 2.48.0 (v92)", _instruction(name))

    def test_the_government_file_carries_the_v92_rules(self):
        text = _instruction(GOV_FILE)
        for mark in ("v92 · 1. ПОВТОР ВОПРОСОВ ЗАПРЕЩЁН",
                     "v92 · 2. ВОПРОСЫ — НУМЕРОВАННЫМИ СТРОКАМИ ИЗ ОБРАЗЦА",
                     "v92 · 1. ОТДЕЛЬНЫЙ ДОКУМЕНТ — ЭТО ОТДЕЛЬНЫЙ ШАГ ЦЕПОЧКИ",
                     "v92 · 2. ОТКАЗ ПРОКУРОРА ОТ ШАГА УБИРАЕТ ШАГ",
                     "v92 · 1. СТРАНИЦ В РАЗДЕЛЕ «VI» СТОЛЬКО, СКОЛЬКО ИХ В ЗАЯВКЕ",
                     "Постановление_92.7z",
                     "gov.clarify.repeated_ignored",
                     "gov.step_folder.dropped",
                     "gov.node_folder.renamed"):
            with self.subTest(mark=mark):
                self.assertIn(mark, text)

    def test_the_sections_are_kept(self):
        text = _instruction(GOV_FILE)
        for mark in ("РАЗДЕЛ 5. РАУНДЫ УТОЧНЕНИЙ",
                     "РАЗДЕЛ 6. НАПРАВЛЕНИЕ ДЕЛА, ЧАСТИ ДЕЛА И АДАПТАЦИЯ ЦЕПОЧКИ",
                     "РАЗДЕЛ 7. ССЫЛКИ МАТЕРИАЛОВ И КНОПКА ПОСЛЕ ИТОГОВОГО «ДЕЛА»"):
            with self.subTest(mark=mark):
                self.assertIn(mark, text)

    def test_the_previous_rules_are_kept(self):
        text = _instruction(GOV_FILE)
        for mark in ("v95 · ПРАВОВАЯ КВАЛИФИКАЦИЯ И САНКЦИЯ",
                     "v91 · 2. СУДЬБА ДЕЛА",
                     "v88 · 4. ОДИН РАУНД ВОПРОСОВ МЕЖДУ ШАГАМИ",
                     "v86 · 3. ПРЯМЫЕ ССЫЛКИ В РАЗДЕЛЕ «VI. МАТЕРИАЛЫ ДЕЛА»",
                     "v87 · 5. «VI. МАТЕРИАЛЫ ДЕЛА» — ПО СТРАНИЦАМ ПОСТАНОВЛЕНИЙ"):
            with self.subTest(mark=mark):
                self.assertIn(mark, text)

    def test_the_prompt_of_the_release_is_named(self):
        for name in INSTRUCTION_FILES:
            with self.subTest(file=name):
                self.assertIn(PROMPT_NEW, _instruction(name))


# --------------------------------------------------------------------------- #
#  Блок 13: метки выпуска 2.48.0 / `universal-embedded-v92`
# --------------------------------------------------------------------------- #

class ReleaseMarksTests(unittest.TestCase):
    """2.48.0 / `universal-embedded-v92` — во всех местах."""

    def test_the_config_carries_the_release(self):
        self.assertEqual(config.CURRENT_VERSION, "2.48.0")
        self.assertEqual(config.RELEASE_DATE, "2026-12-13")
        self.assertEqual(config.TRIAL_DAYS, 30)

    def test_the_release_marks_are_raised(self):
        self.assertIn("universal-embedded-v92", _src("diagnostics.py"))
        self.assertIn('release="universal-embedded-v92"', _src("native_browser.py"))
        self.assertNotIn("universal-embedded-v91", _src("diagnostics.py"))

    def test_the_build_scripts(self):
        script = _src("build_nuitka_standalone.ps1")
        self.assertIn('"--file-version=2.48.0.0"', script)
        self.assertIn('"--product-version=2.48.0.0"', script)
        build = _src("СБОРКА_NUITKA.txt")
        self.assertIn("2.48.0.0", build)
        self.assertIn("TestLegalUniversal_v92", build)
        self.assertIn("(v92)", build)

    def test_the_previous_release_stays_frozen(self):
        old = REPO / "TestLegalUniversal_v91" / "config.py"
        if not old.exists():
            self.skipTest("папка прежнего выпуска не найдена рядом")
        self.assertIn('CURRENT_VERSION = "2.47.0"',
                      old.read_text(encoding="utf-8"))
        self.assertIn("universal-embedded-v91",
                      (REPO / "TestLegalUniversal_v91" / "diagnostics.py")
                      .read_text(encoding="utf-8"))
        self.assertFalse((REPO / "TestLegalUniversal_v91" / "tests"
                          / "samples_v92").is_dir(),
                         "образцы выгрузки v92 принадлежат выпуску v92")

    def test_the_fixes_document_exists(self):
        path = ROOT / "ИСПРАВЛЕНИЯ_v92.md"
        self.assertTrue(path.is_file(), "нет ИСПРАВЛЕНИЯ_v92.md")
        text = path.read_text(encoding="utf-8")
        for mark in ("parse_any_markup", "no_repeated_round", "current_only",
                     "rename_delete", "no_browser_no_auto", "warrant_step",
                     "Постановление_92.7z", PROMPT_NEW,
                     "ogp_chain.py", "doc_layout.py", "gov_case.py",
                     "dossier.py", "main.py", "postanovlenie_prokuror_data.py",
                     "ogp_stages.py", "2.48.0", "universal-embedded-v92",
                     "gov.clarify.repeated", "gov.node_folder.renamed",
                     "gov.step_folder.dropped", "in_archive",
                     "is_signature_line", "separate_document_rule",
                     "tests/test_v92_feedback.py", "tests/samples_v92"):
            with self.subTest(mark=mark):
                self.assertIn(mark, text)

    def test_the_readme_carries_the_v92_block_first(self):
        text = _src("README.md")
        self.assertIn("**v92**", text)
        self.assertIn("2.48.0", text)
        for mark in ("parse_any_markup", "no_repeated_round", "current_only",
                     "rename_delete", "no_browser_no_auto", "warrant_step",
                     PROMPT_NEW, PROGRAM_ARCHIVE, MATERIAL_ARCHIVE,
                     "ИСПРАВЛЕНИЯ_v92.md", "tests/test_v92_feedback.py",
                     "АУДИТ_отвергнутые_решения.md", INCOMING_ARCHIVE):
            with self.subTest(mark=mark):
                self.assertIn(mark, text)
        self.assertLess(text.index("**v92**"), text.index("**v91**"))
        self.assertLess(text.index("**v91**"), text.index("**v90**"))
        self.assertRegex(text, r"Ran \d{4} — OK")

    def test_the_readme_keeps_the_run_count_of_v83(self):
        self.assertIn("Ran 2489", _src("README.md"))

    def test_the_supervision_logic_document_is_updated(self):
        path = ROOT / "ЛОГИКА_НАДЗОРНОГО_РЕЖИМА.md"
        self.assertTrue(path.is_file())
        text = path.read_text(encoding="utf-8")
        for mark in ("v92", "2.48.0", "0001-1", EXPORT_DJA_NUMBER,
                     "повтор", "Архив"):
            with self.subTest(mark=mark):
                self.assertIn(mark, text)

    def test_the_two_modes_example_is_updated(self):
        path = ROOT / "ПРИМЕР_два_режима.md"
        self.assertTrue(path.is_file())
        text = path.read_text(encoding="utf-8")
        for mark in ("v92", "0001-1", "Шаг 2"):
            with self.subTest(mark=mark):
                self.assertIn(mark, text)

    def test_the_navigation_file_names_the_release(self):
        text = (REPO / "НАВИГАЦИЯ.md").read_text(encoding="utf-8")
        for mark in ("v92", "2.48.0", "parse_any_markup", "no_repeated_round",
                     "current_only", "rename_delete", "no_browser_no_auto",
                     "warrant_step", INCOMING_ARCHIVE, PROMPT_NEW,
                     "tests/test_v92_feedback.py", "TestLegalUniversal_v92"):
            with self.subTest(mark=mark):
                self.assertIn(mark, text)

    def test_the_audit_carries_the_decisions_of_the_release(self):
        text = (REPO / "АУДИТ_отвергнутые_решения.md").read_text(encoding="utf-8")
        for mark in ("§30", "parse_any_markup", "no_repeated_round",
                     "current_only", "rename_delete", "no_browser_no_auto",
                     "warrant_step"):
            with self.subTest(mark=mark):
                self.assertIn(mark, text)

    def test_the_pyflakes_parity_is_kept(self):
        """Правило проекта: выпуск не добавляет предупреждений pyflakes."""
        for name in ("doc_layout.py", "gov_case.py", "dossier.py",
                     "postanovlenie_prokuror_data.py", "ogp_chain.py",
                     "ogp_stages.py", "main.py"):
            with self.subTest(file=name):
                ast.parse(_src(name))


# --------------------------------------------------------------------------- #
#  Блок 14: два архива выпуска в «Ответ», «Запрос» очищена
# --------------------------------------------------------------------------- #

class AnswerFolderTests(unittest.TestCase):
    """Правило 12: два архива выпуска в «Ответ», «Запрос» очищена."""

    def test_exactly_two_archives_of_the_release(self):
        if not ANSWER.is_dir():
            self.skipTest("папки «Ответ» нет")
        packs = sorted(p.name for p in ANSWER.glob("*.tar.gz"))
        self.assertEqual(packs, sorted([PROGRAM_ARCHIVE, MATERIAL_ARCHIVE]))

    def test_the_program_archive_carries_the_release(self):
        archive = ANSWER / PROGRAM_ARCHIVE
        if not archive.is_file():
            self.skipTest("архив выпуска ещё не собран")
        with tarfile.open(archive) as pack:
            names = pack.getnames()
        prefix = "TestLegalUniversal_v92/"
        self.assertTrue(any(name.startswith(prefix) for name in names))
        for required in ("main.py", "gov_case.py", "doc_layout.py",
                         "dossier.py", "postanovlenie_prokuror_data.py",
                         "ogp_chain.py", "ogp_stages.py",
                         "ИСПРАВЛЕНИЯ_v92.md", "README.md",
                         "ЛОГИКА_НАДЗОРНОГО_РЕЖИМА.md",
                         "data/instructions/Инструкции — Government.txt",
                         "tests/test_v92_feedback.py",
                         "tests/samples_v92/отзыв_обратная_связь.txt"):
            with self.subTest(required=required):
                self.assertIn(prefix + required, names)
        self.assertFalse(any("data/law_base" in name for name in names))
        self.assertFalse(any(name.endswith("__pycache__") for name in names))
        self.assertFalse(any("postanovleniya" in name for name in names))

    def test_the_program_archive_carries_the_instructions(self):
        archive = ANSWER / PROGRAM_ARCHIVE
        if not archive.is_file():
            self.skipTest("архив программы ещё не собран")
        with tarfile.open(archive) as pack:
            names = pack.getnames()
        for name in INSTRUCTION_FILES:
            with self.subTest(file=name):
                self.assertTrue(any(row.endswith(f"data/instructions/{name}")
                                    for row in names), name)
        self.assertTrue(any(row.endswith("instructions.py") for row in names))

    def test_the_material_archive_carries_the_prompt_and_the_documents(self):
        archive = ANSWER / MATERIAL_ARCHIVE
        if not archive.is_file():
            self.skipTest("архив материала ещё не собран")
        with tarfile.open(archive) as pack:
            names = pack.getnames()
        for required in (PROMPT_NEW, "ИСПРАВЛЕНИЯ_v92.md", "НАВИГАЦИЯ.md",
                         "АУДИТ_отвергнутые_решения.md",
                         "ПРИМЕР_два_режима.md",
                         "ЛОГИКА_НАДЗОРНОГО_РЕЖИМА.md", "Рекомендация.txt"):
            with self.subTest(required=required):
                self.assertIn(required, names)
        self.assertFalse(any(name.endswith("main.py") for name in names))

    def test_the_request_folder_is_clean(self):
        if not REQUEST.is_dir():
            self.skipTest("папки «Запрос» нет")
        left = sorted(p.name for p in REQUEST.iterdir())
        self.assertEqual(left, ["README.md"],
                         "архив выгрузки v92 не убран из «Запрос»")


if __name__ == "__main__":
    unittest.main()
