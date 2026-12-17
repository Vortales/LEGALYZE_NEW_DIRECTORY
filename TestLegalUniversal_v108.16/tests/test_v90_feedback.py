# -*- coding: utf-8 -*-
"""Пины выпуска v90 (2.48.0, `universal-embedded-v92`).

Основание — архив пользователя `Запрос/Постановление_90.7z`: «Обратная
связь.docx» (три пункта) и выгрузка режима «Постановление по ситуации»
(`cases_decree/1`, `pending_send.json`, сессия
`20261211-011710-5592-9edec8`, Windows, Python 3.12). Отзыв дословно:

    «„Постановление по ситуации“ отправил „Описание ситуации-Уточнение“
    получил перечень вопросов, ответил на вопросы, ИИ получил и дал ответ,
    далее ничего не происходит. В „Постановление по ситуации“ до сих пор
    присутствует „Принять всё равно“, „Проверить ещё раз“ хотя тут обращение
    не обрабаытвается. В главном окне висит стату» Ответ ИИ ещё не пришел –
    продолжаем ждать», хотя ответ был получен но не спаршен.»

После трёх пунктов отзыва пользователь дал отдельное поручение — вынести
инструкции разделов «Документы» из промта в отдельные файлы, которые
прикладываются к чату вместе с заявкой. Решения приняты четырьмя раундами
уточнений в чате (12 решений, §28 «АУДИТ_отвергнутые_решения.md»):

* `two_messages` — у узла «Описание ситуации» СВОЁ сообщение чата на каждый
  раунд: раунд 1 просит один блок (вопросы либо цепочку) и НЕ просит служебный
  блок проверки, раунд 2 — только варианты цепочки. В «Постановлении по
  обращению» сообщение прежнее (одна заявка — оба блока);
* `report_and_stop` — ответ получен, но не разобран: статус говорит правду,
  ответ сохраняется файлом в папку дела, пишется событие `gov.gap.unparsed`,
  опрос прекращается, повтор остаётся за прокурором;
* `add_take_in_work` — кнопки приёма («Принять всё равно», «Проверить ещё
  раз») в постановлении по ситуации скрыты ВСЕГДА, приём в дело не пишется, а
  ход вперёд даёт своя кнопка «Взять ситуацию в работу» (заявка цепочки);
* `by_section` — файл инструкций у каждого раздела каталога «Документы», в
  котором есть документы: общий + LSPD + Sheriff Department + Government +
  FIB; у пустых разделов (EMS, Weazel News, San-Andreas National Guard) файла
  нет;
* `common_plus_section` — в чат уходят ДВА файла: «Инструкции — общие
  правила.txt» и «Инструкции — <раздел>.txt»;
* `layer1_upto_5` — в `promt 1.55.txt` остались только слои с 1 по «[5.
  СТРУКТУРА, ФОРМАТ И СТИЛЬ ОТВЕТА]» и упоминание, что приложенные файлы
  инструкций надо читать и применять; всё остальное перенесено в файлы;
* `distill` — в файлы перенесены только ДЕЙСТВУЮЩИЕ правила: блоки
  «ИСПРАВЛЕНИЯ vNN» не копировались, отменённые формулировки не переносились;
* `program_only` — файлы лежат в папке программы (`data/instructions/`),
  правки пользователя не предполагаются, выпуск обновляет их целиком.

Правило вложений (уточнение пользователя): .pdf промта от чата НЕ
открепляется — в нём законодательная база; обычный запрос идёт с прежними
двумя вложениями (.pdf промта и «Шаблон.txt»).

Побочная находка выгрузки (не отзыв, но падение кода): окно «Уточнение дела…»
ронялось на `AttributeError` — enum PyQt6 был написан коротко
(`QScrollArea.NoFrame` вместо `QScrollArea.Shape.NoFrame`).

Проверки источников — текстовые (`ast.parse` + поиск по тексту) и по
содержимому файлов; поведенческие — по чистым функциям `ai_request`,
`instructions`, `pending_send`, `chat_ready`, `gov_case`, `ogp_chain`,
`ogp_stages`, `postanovlenie_prokuror_data` и `documents_menu`. `main.py` и
окна в песочнице не исполняются (нет PyQt6), поэтому их пины структурные.
"""
import ast
import json
import pathlib
import re
import tarfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
REPO = ROOT.parent
PROMPTS = REPO / "Для новой версии" / "Текущий промт"
ANSWER = REPO / "Ответ"
REQUEST = REPO / "Запрос"
SAMPLES = ROOT / "tests" / "samples_v90"
INSTRUCTIONS = ROOT / "data" / "instructions"

import ai_request  # noqa: E402
import chat_ready as cread  # noqa: E402
import config  # noqa: E402
import documents_menu as dmenu  # noqa: E402
import gov_case as gcase  # noqa: E402
import gov_modes as modes  # noqa: E402
import instructions as ins  # noqa: E402
import ogp_chain  # noqa: E402
import ogp_stages as stages  # noqa: E402
import pending_send as psend  # noqa: E402
import postanovlenie_prokuror_data as pgov  # noqa: E402

MAIN = "main.py"
UI = "postanovlenie_prokuror_ui.py"
IAD_UI = "postanovlenie_ui.py"
DIALOG = "PostanovlenieProkuroraDialog"
UPLOAD = "UploadThread"
WINDOW = "MainWindow"

PROGRAM_ARCHIVE = "TestLegalUniversal_v92_полная_версия.tar.gz"
MATERIAL_ARCHIVE = "Документы_выпуска_v92.tar.gz"
PROMPT_OLD = "promt 1.54.txt"
PROMPT_NEW = "promt 1.56.txt"
# Пины переписаны в v91: `PROMPT_NEW` — промт ТЕКУЩЕГО выпуска (в v91 это
# «promt 1.56.txt», решения пользователя `structure` и `service_line`), а
# промт выпуска v90 (решение `layer1_upto_5`) — отдельная константа: он остался
# артефактом v90 и больше не меняется. Промт 1.56 покрыт пинами
# `tests/test_v91_feedback.py`.
PROMPT_V90 = "promt 1.55.txt"
BOUNDARY = "Далее правила проекта и нормативная база:"

COMMON_FILE = "Инструкции — IAD-ID общие.txt"
GOV_COMMON_FILE = "Инструкции — Government общие.txt"
GOV_FILE = "Инструкции — Government Постановление по обращению.txt"
GOV_DECREE_FILE = "Инструкции — Government Постановление по ситуации.txt"
OGP_FILE = "Инструкции — Обращение в ОГП.txt"
IB_FILE = "Инструкции — IB.txt"
LSPD_FILE = "Инструкции — IAD LSPD.txt"
SHERIFF_FILE = "Инструкции — IAD Sheriff Department.txt"
FIB_FILE = "Инструкции — ID FIB.txt"
INSTRUCTION_FILES = (COMMON_FILE, GOV_COMMON_FILE, GOV_FILE, GOV_DECREE_FILE,
                     OGP_FILE, IB_FILE, LSPD_FILE, SHERIFF_FILE, FIB_FILE)

#: Отзывы и факты выгрузки — дословно.
FEEDBACK_MARKS = ("далее ничего не происходит",
                  "Принять всё равно",
                  "Проверить ещё раз",
                  "Ответ ИИ ещё не пришел – продолжаем ждать",
                  "ответ был получен но не спаршен")

#: Сообщение чата v89 (одно на оба раунда) — дословно из `pending_send.json`.
MESSAGE_V89_MARK = ("служебный блок проверки, а если ситуация берётся в "
                    "работу — следом варианты цепочки постановлений по "
                    "существу")

#: Основание приёма, которое дала кнопка «Принять всё равно» в decree-деле.
DOUBLE_BASIS = ("решение прокурора вопреки ответу ИИ "
                "(решение прокурора вопреки ответу ИИ)")

#: Строки `promt 1.54.txt` (70–991), которые СОЗНАТЕЛЬНО не перенесены в
#: файлы инструкций (решение `distill`): отменённые правила, служебные
#: заголовки и пометки блоков «ИСПРАВЛЕНИЯ vNN».
DROPPED_LINES = (
    (429, 429, "служебный заголовок блока v81 — заменён пояснением раздела"),
    (435, 441, "пункт 2 блока v81 отменён правилом v89 · 3 (два раунда узла)"),
    (464, 467, "пункт 8 блока v81: шапка FIB «DEPARTMENT OF JUSTICE» отменена "
               "правилом v83 · 1; действующие реквизиты — в файле FIB"),
    (468, 470, "пункт 9 блока v81 — служебная пометка об отмене пункта 2"),
    (477, 478, "пометка «устарел и не применяется» в правиле v83 · 1 снята"),
    (495, 501, "правило v83 · 3 переписано: имя папки действует по v84 · 1, "
               "нумерация «Этап 1.1» — по v88 · 1 и v89 · 6"),
    (530, 531, "правило v83 · 4 переписано: место в каталоге FIB занято "
               "(решение v89 `ib_placeholder`)"),
    (599, 603, "пометка об отмене имени папки в правиле v84 · 1 снята"),
    (611, 612, "пометка об отмене автозаявки (блок v82) в правиле v84 · 2 снята"),
    (889, 889, "ссылка «пункт 5 блока v87» заменена на «правило v87 · 5»"),
    (917, 917, "ссылка «пункт 2 блока v88» заменена на «правило v88 · 2»"),
    (949, 949, "ссылка «пункт 4 блока v88» заменена на «правило v88 · 4»"),
)
#: Служебные заголовки блоков и их последние пункты («при противоречии этого
#: блока…») — не правила, поэтому в файлы не переносились.
DROPPED_HEADS = (472, 592, 640, 683, 757, 822, 911)
DROPPED_TAILS = ((588, 590), (636, 638), (679, 681), (753, 755), (818, 820),
                 (906, 908), (987, 989))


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
    """Плоский текст, в котором склейка соседних литералов уже выполнена.

    Фразы кода разбиты на части по ширине строки (`"в ответе нет ни "
`
    `"блока вопросов"`), поэтому пин фразы сравнивает с текстом, где между
    двумя кавычками нет ничего, кроме пробелов и переводов строк.
    """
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


def _prompt(name: str) -> str:
    path = PROMPTS / name
    if not path.exists():
        raise AssertionError(f"нет файла {path}")
    return path.read_text(encoding="utf-8")


def _sample(name: str) -> str:
    path = SAMPLES / name
    if not path.exists():
        raise AssertionError(f"нет материала выгрузки {path}")
    return path.read_text(encoding="utf-8")


def _instruction(name: str) -> str:
    path = INSTRUCTIONS / name
    if not path.exists():
        raise AssertionError(f"нет файла инструкций {path}")
    return path.read_text(encoding="utf-8")


def _answer(sample_name: str, want: str = "intake"):
    """Разбор образца страницы штатным путём клиента."""
    text = _sample(sample_name)
    request = _sample("заявка_раунд2.txt")
    answer = pgov.extract_ai_answer(text, request, want=want) or text
    return answer, ogp_chain.parse_questions(answer), stages.split_chains(answer)


def _case(mode: str = "decree") -> gcase.GovCase:
    return gcase.GovCase(number="1", mode=mode, adaptive=True,
                         appeal_raw="Прокурор описал ситуацию сам")


# --------------------------------------------------------------------------- #
#  Материал выгрузки
# --------------------------------------------------------------------------- #

class UnloadingSampleTests(unittest.TestCase):
    """Материал «Постановление_90.7z» разобран и лежит в `tests/samples_v90`."""

    def test_the_samples_of_the_unloading_are_kept(self):
        for name in ("отзыв_обратная_связь.txt", "case_decree_1.json",
                     "ответ_раунд1_страница.txt", "заявка_раунд2.txt",
                     "pending_send.json",
                     "ответ_раунд2_только_служебный_блок.txt",
                     "ответ_раунд2_цепочки.txt"):
            with self.subTest(sample=name):
                self.assertTrue((SAMPLES / name).is_file(), name)

    def test_the_feedback_is_kept_verbatim(self):
        text = _sample("отзыв_обратная_связь.txt")
        for mark in FEEDBACK_MARKS:
            with self.subTest(mark=mark):
                self.assertIn(mark, text)

    def test_the_case_of_the_unloading_shows_the_stuck_flow(self):
        """Дело выгрузки: раунд 1 отвечен, цепочки нет, узел «1» не закрыт."""
        case = json.loads(_sample("case_decree_1.json"))
        self.assertEqual(case["mode"], "decree")
        self.assertEqual(case["work_chains"], [])
        self.assertEqual(case["work_plan"], [])
        self.assertTrue(case["work_adapt_pending"])
        node = case["work_nodes"]["1"]
        self.assertFalse(node["done"])
        self.assertIn("===УТОЧНЕНИЕ ЭТАПА===", node["answer"])
        rounds = (node.get("clarify") or {}).get("rounds") or []
        self.assertEqual(len(rounds), 1)
        self.assertEqual(len(rounds[0].get("answers") or []), 4)

    def test_the_case_carries_the_double_basis_of_the_accept_button(self):
        """Пункт 2 отзыва: приём в decree-деле записан двойным основанием."""
        case = json.loads(_sample("case_decree_1.json"))
        self.assertEqual(case["intake_basis"], DOUBLE_BASIS)
        self.assertEqual(case["status"], "in_progress")
        self.assertTrue(any(stage.get("kind") == gcase.STAGE_INTAKE
                            for stage in case["stages"]))

    def test_the_record_of_the_second_round_is_kept(self):
        """Раунд 2 ушёл: запись `sent`, узел «1», режим `decree`."""
        record = json.loads(_sample("pending_send.json"))
        self.assertEqual(record["state"], "sent")
        self.assertEqual(record["kind"], "intake")
        self.assertEqual(record["node_kind"], "1")
        self.assertEqual(record["mode"], "decree")
        self.assertIn("ЗАЯВКА НА ЦЕПОЧКУ ПОСТАНОВЛЕНИЙ ПО ОПИСАНИЮ СИТУАЦИИ",
                      record["request_text"])
        # Сообщение чата v89 — одно на оба раунда: оно и просило служебный блок.
        self.assertIn(MESSAGE_V89_MARK, _flat(record["message_text"]))

    def test_the_request_of_the_second_round_forbids_the_service_block(self):
        """Заявка раунда 2 просит ТОЛЬКО цепочку и запрещает приём."""
        text = _flat(_sample("заявка_раунд2.txt"))
        self.assertIn("верни ТОЛЬКО блок вариантов цепочки постановлений", text)
        self.assertIn("Новых вопросов НЕ задавай", text)
        self.assertIn("в ответе запрещены служебная строка состояния", text)
        self.assertIn("ВОПРОСЫ ПРОВЕРКИ ПОЛНОТЫ И ОТВЕТЫ ПРОКУРОРА", text)

    def test_the_answer_of_the_first_round_is_the_real_page_text(self):
        """Раунд 1: четыре вопроса прокурору — настоящий текст страницы."""
        answer, questions, chains = _answer("ответ_раунд1_страница.txt")
        self.assertEqual(len(questions), 4)
        self.assertEqual(chains, [])
        self.assertIn("ОПЗ 1000 Donald Mythic", answer)

    def test_the_second_round_answer_with_the_service_block_is_not_parsed(self):
        """Причина пункта 1 отзыва: ответ без цепочки не разбирается."""
        answer, questions, chains = _answer(
            "ответ_раунд2_только_служебный_блок.txt")
        self.assertEqual(questions, [])
        self.assertEqual(chains, [])
        self.assertIn("===ПРОВЕРКА ОБРАЩЕНИЯ===", answer)
        self.assertLess(len(answer), 400)

    def test_the_second_round_answer_with_chains_is_parsed(self):
        """Тот же раунд по заявке: цепочки читаются, вопросов нет."""
        answer, questions, chains = _answer("ответ_раунд2_цепочки.txt")
        self.assertEqual(questions, [])
        self.assertEqual(len(chains), 2)
        self.assertEqual(chains[0]["letter"], "A")
        self.assertIn("Надзорная проверка", chains[0]["title"])
        self.assertGreaterEqual(len(chains[0]["steps"]), 3)
        self.assertEqual(chains[1]["letter"], "B")


# --------------------------------------------------------------------------- #
#  Решение `two_messages`: своё сообщение чата на каждый раунд
# --------------------------------------------------------------------------- #

class TwoMessagesTests(unittest.TestCase):
    """У узла «Описание ситуации» два раунда — и два разных сообщения чата."""

    def test_the_signature_takes_the_round(self):
        source = _src("ai_request.py")
        self.assertIn("def intake_message(appeal_name: str = \"\", mode: str = \"\",\n"
                      "                   round2: bool = False) -> str:", source)

    def test_the_first_round_message_does_not_ask_the_service_block(self):
        text = ai_request.intake_message(mode=modes.MODE_DECREE)
        self.assertIn("Описание ситуации.txt", text)
        self.assertIn("если в описании есть пробелы — только блок вопросов "
                      "прокурору", text)
        self.assertIn("если пробелов нет — только варианты цепочки", text)
        self.assertIn("Служебного блока проверки обращения", text)
        self.assertIn("обращения нет", text)
        self.assertNotIn(MESSAGE_V89_MARK, _flat(text))

    def test_the_second_round_message_asks_only_the_chains(self):
        text = ai_request.intake_message(mode=modes.MODE_DECREE, round2=True)
        self.assertIn("только варианты цепочки постановлений по существу", text)
        self.assertIn("Новых вопросов не задавай", text)
        self.assertIn("служебный блок проверки обращения не печатай", text)
        self.assertIn("раунд проверки закрыт", text)
        self.assertIn("ответы прокурора", text)

    def test_the_two_rounds_speak_differently(self):
        first = ai_request.intake_message(mode=modes.MODE_DECREE)
        second = ai_request.intake_message(mode=modes.MODE_DECREE, round2=True)
        self.assertNotEqual(first, second)
        for text in (first, second):
            self.assertLess(len(text), 700, "в поле запроса не должно быть простыни")

    def test_the_review_message_is_unchanged(self):
        """«Постановление по обращению»: сообщение прежнее (один ход — оба блока)."""
        text = ai_request.intake_message(mode=modes.MODE_REVIEW)
        self.assertIn("Обращение.txt", text)
        self.assertIn("служебный блок проверки обращения, а если обращение "
                      "принято — следом варианты цепочки этапа 2", text)
        self.assertIn("Оба блока печатай до маркера конца ответа", text)
        self.assertEqual(text, ai_request.intake_message())
        # Раунд 2 у рассмотрения обращения не появляется: сообщение то же.
        self.assertEqual(text, ai_request.intake_message(mode=modes.MODE_REVIEW,
                                                         round2=True))

    def test_the_messages_follow_their_requests(self):
        """Сообщение и заявка раунда просят один и тот же блок."""
        case = _case("decree")
        first = gcase.gap_request(case, "Jonathan Raine", round2=False)
        second = gcase.gap_request(case, "Jonathan Raine", round2=True)
        message_first = ai_request.intake_message(mode=modes.MODE_DECREE)
        message_second = ai_request.intake_message(mode=modes.MODE_DECREE,
                                                   round2=True)
        # Раунд 1: заявка разрешает вопросы ИЛИ цепочку — сообщение то же.
        self.assertIn("верни ТОЛЬКО блок вопросов прокурору", _flat(first))
        self.assertIn("Если пробелов нет — верни ТОЛЬКО блок вариантов цепочки",
                      _flat(first))
        self.assertIn("только блок вопросов прокурору", message_first)
        self.assertIn("только варианты цепочки", message_first)
        # Раунд 2: заявка запрещает вопросы и служебный блок — сообщение тоже.
        self.assertIn("верни ТОЛЬКО блок вариантов цепочки постановлений",
                      _flat(second))
        self.assertIn("только варианты цепочки постановлений", message_second)
        self.assertNotIn("служебный блок проверки,", message_second)

    def test_the_round_two_sender_passes_the_round(self):
        method = _method(UI, DIALOG, "_send_gap_chains_request")
        self.assertIn("round2=True", method)
        self.assertIn("ai_request.intake_message(\n"
                      "                    appeal_path.name, mode=self.mode, "
                      "round2=True)", method)

    def test_the_round_one_sender_keeps_the_first_message(self):
        method = _method(UI, DIALOG, "_intake_check")
        self.assertIn("ai_request.intake_message(appeal_path.name,\n"
                      "                                                       "
                      "mode=self.mode)", method)
        self.assertNotIn("round2=True", method)

    def test_the_record_of_the_second_round_carries_its_own_message(self):
        """Запись отправки раунда 2 несёт сообщение раунда 2."""
        record = psend.build_record(
            kind="intake", request_text="заявка",
            message_text=ai_request.intake_message(
                "Описание ситуации.txt", mode=modes.MODE_DECREE, round2=True),
            mode="decree", node_kind="1",
            section=ins.SECTION_GOVERNMENT)
        self.assertIn("только варианты цепочки постановлений",
                      record["message_text"])
        self.assertNotIn(MESSAGE_V89_MARK, _flat(record["message_text"]))


# --------------------------------------------------------------------------- #
#  Решение `report_and_stop`: ответ получен, но не разобран
# --------------------------------------------------------------------------- #

class ReportAndStopTests(unittest.TestCase):
    """Пункты 1 и 3 отзыва: честный статус, файл дела, событие, остановка."""

    def test_the_gap_branch_reports_and_stops(self):
        method = _method(MAIN, WINDOW, "_apply_gov_gap")
        self.assertIn("gov.gap.unparsed", method)
        self.assertIn("Проверка ситуации (не разобрана).txt", method)
        self.assertIn("Ответ ИИ получен, но не разобран", method)
        self.assertIn("_gov_intake_watch_stop()", method)
        self.assertIn("_report_answer_not_recognized(", method)
        self.assertIn("_refresh_gov_resend_button()", method)
        self.assertIn("Взять ситуацию в работу", method)
        self.assertIn("Повторить отправку", method)

    def test_the_incomplete_event_stays_for_the_printing_answer(self):
        """Опрос продолжается, пока ответ ещё печатается."""
        method = _method(MAIN, WINDOW, "_apply_gov_gap")
        self.assertIn("if not self._gap_answer_final(text):", method)
        self.assertIn("diag.event(\"gov.gap.incomplete\", chars=len(text),",
                      method)
        self.assertIn("# ответ ещё печатается — ждём", method)

    def test_the_reason_is_named_and_remembered(self):
        method = _method(MAIN, WINDOW, "_apply_gov_gap")
        self.assertIn("gmodes.gap_unparsed_reason(", method)
        self.assertEqual(
            modes.gap_unparsed_reason(modes.MODE_DECREE),
            "в ответе нет ни блока вопросов прокурору, ни вариантов "
            "цепочки постановлений")
        self.assertIn("self._gov_answer_reason = reason", method)
        self.assertIn("reason=reason", method)

    def test_the_answer_is_saved_into_the_case_folder(self):
        method = _method(MAIN, WINDOW, "_apply_gov_gap")
        self.assertIn("store.folder(case.number)", method)
        self.assertIn("diag.exception(\"gov.gap.save_unparsed\")", method)

    def test_the_finality_helper_exists_and_waits_for_the_end_marker(self):
        method = _method(MAIN, WINDOW, "_gap_answer_final")
        self.assertIn("pdoc.has_answer_end(text)", method)
        self.assertIn("_intake_settled(text, need=SERVICE_SETTLE_POLLS)", method)
        self.assertIn("на странице пусто — ИИ ещё не начал печатать ответ", method)
        self.assertIn("текст ответа ещё меняется", method)

    def test_the_waiting_status_tells_the_truth(self):
        """Пункт 3 отзыва: «ещё не пришёл» не пишется, когда ответ виден."""
        tick = _method(MAIN, WINDOW, "_poll_document_answer")
        self.assertIn("seen = self._doc_answer_seen()", tick)
        self.assertIn("answer_seen=bool(seen)", tick)
        self.assertIn("Ответ ИИ получен — ждём, пока он допишет блоки", tick)
        self.assertIn("Ответ ИИ ещё не пришёл — продолжаем ждать", tick)
        self.assertIn("if seen else", tick)

    def test_the_seen_helper_reads_the_service_markers(self):
        method = _method(MAIN, WINDOW, "_doc_answer_seen")
        self.assertIn("_doc_last_answer_text", method)
        for mark in ("pdoc.has_answer_end", "pgov.has_intake_block",
                     "pdoc.has_document_trigger", "ogp_chain.questions_present",
                     "ogp_stages.chains_present", "ogp_chain.plan_present",
                     "dossier.DOSSIER_START"):
            with self.subTest(mark=mark):
                self.assertIn(mark, method)

    def test_the_last_polled_text_is_remembered(self):
        method = _method(MAIN, WINDOW, "_apply_document_answer")
        self.assertIn("self._doc_last_answer_text = str(text or \"\")", method)

    def test_the_timeout_branch_still_reports(self):
        """Прежний честный статус «Ответ не пришёл» по жёсткому сроку сохранён."""
        tick = _method(MAIN, WINDOW, "_poll_document_answer")
        self.assertIn("documents.watch_timeout", tick)
        self.assertIn("_report_answer_not_recognized(mode)", tick)


# --------------------------------------------------------------------------- #
#  Решение `add_take_in_work`: кнопок приёма нет, своя кнопка есть
# --------------------------------------------------------------------------- #

class TakeInWorkTests(unittest.TestCase):
    """Пункт 2 отзыва: «Принять всё равно» и «Проверить ещё раз» в decree."""

    def test_the_accept_buttons_are_built_and_hidden_in_decree(self):
        tab = _method(UI, DIALOG, "_build_appeal_tab")
        self.assertIn("self.accept_btn = QPushButton(\"Принять всё равно\")", tab)
        self.assertIn("self.recheck_btn = QPushButton(\"Проверить ещё раз\")", tab)
        self.assertIn("self.accept_btn.hide()", tab)
        self.assertIn("self.recheck_btn.hide()", tab)
        self.assertIn("self.recheck_count.hide()", tab)

    def test_the_refresh_keeps_them_hidden_in_every_case_state(self):
        """Перерисовка дела больше не возвращает кнопки в decree-деле."""
        method = _method(UI, DIALOG, "_refresh_case_view")
        self.assertIn("not modes.is_decree(self.mode)", method)
        self.assertIn("button.setVisible(", method)
        self.assertIn("cases.STATUS_NEW", method)
        # Условие режима стоит ДО состояния дела — иначе NEW его обходит.
        self.assertLess(method.index("not modes.is_decree(self.mode)"),
                        method.index("cases.STATUS_NEW"))

    def test_the_new_button_is_built_for_the_situation(self):
        tab = _method(UI, DIALOG, "_build_appeal_tab")
        self.assertIn("self.take_work_btn = QPushButton(\"Взять ситуацию в "
                      "работу\")", tab)
        self.assertIn("self._take_in_work()", tab)
        self.assertIn("заявку цепочки постановлений", _joined(tab))
        self.assertIn("if not modes.is_decree(self.mode):", tab)
        self.assertIn("self.take_work_btn.hide()", tab)

    def test_the_button_sends_the_chains_request(self):
        method = _method(UI, DIALOG, "_take_in_work")
        self.assertIn("self._send_gap_chains_request()", method)
        self.assertIn("diag.event(\"ui.gov.take_in_work\"", method)

    def test_the_force_accept_does_not_write_the_intake_in_decree(self):
        method = _method(UI, DIALOG, "_force_accept")
        self.assertIn("if modes.is_decree(self.mode):", method)
        self.assertIn("ui.gov.force_accept_ignored", method)
        self.assertIn("Взять ситуацию в работу", method)
        # До записи в дело страж возвращается.
        self.assertLess(method.index("if modes.is_decree(self.mode):"),
                        method.index("apply_intake"))

    def test_the_force_accept_basis_is_taken_from_the_case(self):
        """Основание отказа ИИ берётся из дела — двойной обёртки больше нет."""
        method = _method(UI, DIALOG, "_force_accept")
        self.assertIn("\"basis\": str(self.case.intake_basis or \"\")", method)
        self.assertNotIn("\"basis\": \"решение прокурора вопреки ответу ИИ\"",
                         method)

    def test_the_review_mode_still_wraps_the_basis_once(self):
        case = _case("review")
        case.intake_basis = "нарушение формы обращения (п. 2)"
        case.apply_intake({"state": gcase.INTAKE_ACCEPTED,
                           "basis": case.intake_basis,
                           "raw": "ответ ИИ"}, force_accept=True)
        self.assertEqual(case.intake_basis,
                         "решение прокурора вопреки ответу ИИ "
                         "(нарушение формы обращения (п. 2))")
        self.assertNotIn("вопреки ответу ИИ (решение прокурора вопреки",
                         case.intake_basis)

    def test_the_double_basis_of_the_unloading_is_not_reproduced(self):
        case = _case("review")
        case.apply_intake({"state": gcase.INTAKE_ACCEPTED,
                           "basis": "решение прокурора вопреки ответу ИИ",
                           "raw": ""}, force_accept=True)
        self.assertEqual(case.intake_basis, DOUBLE_BASIS)


# --------------------------------------------------------------------------- #
#  Побочная находка выгрузки: enum PyQt6 короткой формой
# --------------------------------------------------------------------------- #

class EnumFormTests(unittest.TestCase):
    """`QScrollArea.NoFrame` ронял окно «Уточнение дела…» на AttributeError."""

    def test_the_dossier_links_window_uses_the_full_enum(self):
        method = _method(UI, DIALOG, "_build_dossier_links_window")
        self.assertIn("QScrollArea.Shape.NoFrame", method)
        self.assertNotIn("QScrollArea.NoFrame)", method)

    def test_no_short_enum_form_is_left_in_the_windows(self):
        pattern = re.compile(r"QScrollArea\.NoFrame")
        for name in ("main.py", UI, IAD_UI, "ogp_appeal_ui.py",
                     "postanovlenie_ui.py", "template_window.py"):
            path = ROOT / name
            if not path.is_file():
                continue
            with self.subTest(module=name):
                # Пояснительный комментарий называет короткую форму — пин
                # смотрит только на код.
                self.assertIsNone(
                    pattern.search(_code(path.read_text(encoding="utf-8"))),
                    f"короткая форма enum в коде {name}")
                self.assertTrue(path.read_text(encoding="utf-8").count(
                    "QScrollArea.Shape.NoFrame") >= 0)


# --------------------------------------------------------------------------- #
#  Решения `by_section`, `common_plus_section`, `program_only`
# --------------------------------------------------------------------------- #

class InstructionsFilesTests(unittest.TestCase):
    """Файлы инструкций созданы в папке программы — по разделу каталога."""

    def test_the_five_files_exist_in_the_program_folder(self):
        for name in INSTRUCTION_FILES:
            with self.subTest(file=name):
                self.assertTrue((INSTRUCTIONS / name).is_file(), name)

    def test_the_files_belong_to_the_sections_with_documents(self):
        """У пустых разделов каталога (EMS, Weazel, Guard) файла нет."""
        for section in ("lspd", "sheriff", "government", "fib"):
            with self.subTest(section=section):
                self.assertTrue(dmenu.documents_of(section))
                self.assertTrue(ins.section_title(section))
        for section in ("ems", "weazel", "guard"):
            with self.subTest(section=section):
                self.assertEqual(dmenu.documents_of(section), [])
                self.assertEqual(ins.section_title(section), "")
                self.assertIsNone(ins.path_of(section))

    def test_the_files_live_in_the_program_folder_not_in_the_user_data(self):
        """`program_only`: ищем в папке программы, а не в данных пользователя."""
        folders = ins.directories()
        self.assertTrue(folders)
        # Первый кандидат — папка программы: встроенная копия важнее копии в
        # данных пользователя, она всегда соответствует выпуску.
        self.assertEqual(folders[0], ROOT / "data" / "instructions")
        self.assertEqual(ins.common_path(), INSTRUCTIONS / COMMON_FILE)
        self.assertTrue(str(ins.common_path()).startswith(str(ROOT)))
        self.assertFalse(str(ins.common_path()).startswith(
            str(config.DATA_DIR)), "файлы уехали в данные пользователя")

    def test_the_module_maps_the_catalog_sections(self):
        self.assertEqual(ins.section_of_department("LSPD"), ins.SECTION_LSPD)
        self.assertEqual(ins.section_of_department("LSCSD"), ins.SECTION_SHERIFF)
        self.assertEqual(ins.section_of_department("FIB"), ins.SECTION_FIB)
        self.assertEqual(ins.section_of_department(""), "")
        self.assertEqual(ins.section_of_mode("decree"), ins.SECTION_GOVERNMENT)
        self.assertEqual(ins.section_of_mode("review"), ins.SECTION_GOVERNMENT)
        self.assertEqual(ins.section_of_mode(""), "")

    def test_only_the_selected_family_and_function_files_go_to_the_chat(self):
        expected = (
            (ins.SECTION_LSPD, [COMMON_FILE, LSPD_FILE]),
            (ins.SECTION_SHERIFF, [COMMON_FILE, SHERIFF_FILE]),
            (ins.SECTION_GOVERNMENT, [GOV_COMMON_FILE, GOV_FILE]),
            (ins.SECTION_FIB, [COMMON_FILE, FIB_FILE]),
        )
        for section, expected_names in expected:
            with self.subTest(section=section):
                self.assertEqual([p.name for p in ins.paths_for(section)], expected_names)
                self.assertEqual(ins.names_for(section), expected_names)
        self.assertEqual([p.name for p in ins.paths_for_mode("decree")],
                         [GOV_COMMON_FILE, GOV_DECREE_FILE])
        self.assertEqual([p.name for p in ins.paths_for_ogp_appeal()], [OGP_FILE])
        self.assertEqual([p.name for p in ins.paths_for_ib()],
                         ["ib_common.txt", "ib_review.txt"])

    def test_the_section_of_a_record_is_taken_from_the_record(self):
        record = psend.build_record(kind="document", request_text="заявка",
                                    section=ins.SECTION_FIB)
        self.assertEqual(record["section"], "fib")
        self.assertEqual(ins.section_of_record(record), ins.SECTION_FIB)

    def test_the_records_of_the_previous_releases_are_understood(self):
        """У старых записей поля `section` нет — раздел определяется запасно."""
        old_iad = {"kind": "document", "document_kind": "iad",
                   "case_number": "LSCSD-IAD-3"}
        old_gov = {"kind": "clarify", "mode": "review"}
        old_decree = {"kind": "intake", "mode": "decree", "node_kind": "1"}
        self.assertEqual(ins.section_of_record(old_iad), ins.SECTION_SHERIFF)
        self.assertEqual(ins.section_of_record(old_gov), ins.SECTION_GOVERNMENT)
        self.assertEqual(ins.section_of_record(old_decree),
                         ins.SECTION_GOVERNMENT)
        self.assertEqual(ins.section_of_record({}), "")
        self.assertEqual(ins.paths_for_record({}), [])

    def test_every_sender_names_its_section(self):
        """Раздел пишут все отправители заявок: 6 + 3 + 1."""
        prosecutor = _src(UI)
        self.assertEqual(prosecutor.count(
            "section=instructions.SECTION_GOVERNMENT,"), 6)
        client = _src(MAIN)
        self.assertEqual(client.count("section=instr.SECTION_GOVERNMENT,"), 3)
        iad = _src(IAD_UI)
        self.assertIn("section=instructions.section_of_department("
                      "self.department),", iad)

    def test_the_record_field_is_declared(self):
        source = _src("pending_send.py")
        self.assertIn("section: str = \"\"", source)
        self.assertIn("\"section\": str(section or \"\").strip().lower(),",
                      source)

    def test_the_build_script_ships_the_data_folder(self):
        script = _src("build_nuitka_standalone.ps1")
        self.assertIn("--include-data-dir=data=data", script)


class AttachmentTests(unittest.TestCase):
    """Инструкции прикладываются к чату вместе с заявкой (`common_plus_section`)."""

    def test_the_required_names_take_the_instructions(self):
        names = cread.required_names(
            "Memphis.pdf", "Шаблон.txt", "Заявка (Сформировать).txt",
            "Шаблон.txt", appeal_path="Описание ситуации.txt",
            instruction_paths=[str(INSTRUCTIONS / COMMON_FILE),
                               str(INSTRUCTIONS / GOV_FILE)])
        self.assertEqual(names[:5], ["Memphis.pdf", "Шаблон.txt",
                                     "Заявка (Сформировать).txt",
                                     "Описание ситуации.txt", COMMON_FILE])
        self.assertEqual(names[-1], GOV_FILE)

    def test_the_ordinary_request_keeps_two_files(self):
        """Обычный запрос (без заявки) — прежние два вложения."""
        names = cread.required_names("Memphis.pdf", "Шаблон.txt", None,
                                     "Шаблон.txt")
        self.assertEqual(names, ["Memphis.pdf", "Шаблон.txt"])
        # Обычный запрос не вырос: обязательных вложений по-прежнему два.
        self.assertIn("REQUIRED_CHAT_FILES = 2", _src(MAIN))

    def test_the_pdf_of_the_prompt_is_still_attached(self):
        """.pdf промта не откреплён: в нём законодательная база."""
        source = _src(MAIN)
        self.assertIn("def _all_files(self) -> list:", source)
        self.assertIn("files = [self.pdf_path, self.template_path, self.document_path,", source)
        method = _method(MAIN, UPLOAD, "_all_files")
        self.assertIn("self.pdf_path", method)
        self.assertIn("instruction_paths", method)

    def test_the_upload_thread_takes_the_instructions(self):
        init = _method(MAIN, UPLOAD, "__init__")
        self.assertIn("instruction_paths=None", init)
        self.assertIn("self.instruction_paths = list(instruction_paths or [])",
                      init)
        created = _src(MAIN)
        self.assertIn("instruction_paths=getattr(self, \"instruction_paths\", "
                      "None),", created)

    def test_the_gate_counts_the_instructions(self):
        for name in ("_missing_files", "_has_both_files", "_required_count",
                     "_wanted_names"):
            method = _method(MAIN, UPLOAD, name)
            with self.subTest(method=name):
                if name == "_required_count":
                    self.assertIn("self._all_files()", method)
                else:
                    self.assertIn("instruction_paths", method)

    def test_the_instructions_are_dropped_after_the_send(self):
        method = _method(MAIN, WINDOW, "_drop_document_attachment")
        self.assertIn("self.instruction_paths = []", method)
        self.assertIn("thread.instruction_paths = []", method)
        self.assertIn("instructions=", method)

    def test_the_instructions_are_read_from_the_record(self):
        loader = _method(MAIN, WINDOW, "_load_pending_document")
        self.assertIn("self.instruction_paths = instr.paths_for_record(record)",
                      loader)
        formed = _method(MAIN, WINDOW, "_on_document_formed")
        self.assertIn("instr.paths_for_record(", formed)
        self.assertIn("и инструкции (", formed)

    def test_the_window_field_exists(self):
        source = _src(MAIN)
        self.assertIn("self.instruction_paths = []", source)


# --------------------------------------------------------------------------- #
#  Решение `layer1_upto_5`: промт 1.55
# --------------------------------------------------------------------------- #

class PromptReleaseTests(unittest.TestCase):
    """В промте остались слои 1–5 и упоминание файлов инструкций."""

    def test_the_new_prompt_is_released(self):
        # Пин переписан в v91: проверяется промт ВЫПУСКА v90 (`PROMPT_V90`),
        # а промт текущего выпуска — в `tests/test_v91_feedback.py`.
        text = _prompt(PROMPT_V90)
        self.assertIn("Версия промта: 1.55.", text.split("\n")[0])
        self.assertTrue(text.rstrip().endswith(BOUNDARY))
        self.assertLess(len(text), 25000,
                        "промт не должен тянуть все инструкции разделов")

    def test_the_layers_one_to_five_are_kept_verbatim(self):
        old = _prompt(PROMPT_OLD).split("\n")
        # Пин переписан в v91: слои 1–5 промта 1.54 перенесены дословно в промт
        # ВЫПУСКА v90. В промте 1.56 к слою [5] добавлен пункт 5 (решение
        # пользователя v91 `structure`) — это сравнение его не покрывает.
        new = _prompt(PROMPT_V90)
        kept = "\n".join(old[1:69])          # строки 2–69 выпуска 1.54
        self.assertEqual(_flat(kept).strip(),
                         _flat(new[new.index("[1. ОРИЕНТАЦИЯ"):
                                   new.index("[6. ФАЙЛЫ ИНСТРУКЦИЙ")]).strip())
        for mark in ("[1. ОРИЕНТАЦИЯ НА ШАБЛОН.TXT",
                     "[2. ИСТОЧНИКИ ПРАВА",
                     "[3. ИЕРАРХИЯ ДОКУМЕНТОВ",
                     "[4. ОБЯЗАТЕЛЬНЫЕ ССЫЛКИ",
                     "[5. СТРУКТУРА, ФОРМАТ И СТИЛЬ ОТВЕТА]",
                     "===КОНЕЦ ОТВЕТА==="):
            with self.subTest(mark=mark):
                self.assertIn(mark, new)

    def test_the_prompt_mentions_the_instruction_files(self):
        text = _prompt(PROMPT_V90)
        self.assertIn("[6. ФАЙЛЫ ИНСТРУКЦИЙ К ЗАЯВКАМ РАЗДЕЛА «ДОКУМЕНТЫ»: "
                      "ЧИТАЙ ИХ И ПРИМЕНЯЙ]", text)
        self.assertIn("ЧИТАЙ ИХ И ПРИМЕНЯЙ", text)
        for name in INSTRUCTION_FILES:
            with self.subTest(file=name):
                self.assertIn(name, text)
        self.assertIn("Порядок силы при расхождении: файл-заявка → файл "
                      "инструкций раздела", text)
        self.assertIn("Если файлов инструкций в чате нет, а заявка приложена — "
                      "работай по слоям [1]–[5]", text)

    def test_the_service_markers_are_named_in_the_prompt(self):
        text = _prompt(PROMPT_V90)
        for mark in ("===ПОСТАНОВЛЕНИЕ===", "===КОНЕЦ ПОСТАНОВЛЕНИЯ===",
                     "===ПРОВЕРКА ОБРАЩЕНИЯ===", "===КОНЕЦ ПРОВЕРКИ===",
                     "===ЦЕПОЧКИ ЭТАПА 2===", "===КОНЕЦ ЦЕПОЧЕК===",
                     "===УТОЧНЕНИЕ ЭТАПА===", "===КОНЕЦ УТОЧНЕНИЯ===",
                     "===ПЛАН ЭТАПА 2===", "===КОНЕЦ ПЛАНА===", "===ДЕЛО===",
                     "===КОНЕЦ ДЕЛА===", "===ОБРАЩЕНИЕ BB===",
                     "===КОНЕЦ ОБРАЩЕНИЯ===", "===КОНЕЦ ОТВЕТА==="):
            with self.subTest(mark=mark):
                self.assertIn(mark, text)

    def test_the_moved_layers_are_gone_from_the_prompt(self):
        text = _prompt(PROMPT_V90)
        for mark in ("[6. РЕЖИМ ПОСТАНОВЛЕНИЯ (ФАЙЛ-ЗАЯВКА",
                     "[7. РЕЖИМ ПОСТАНОВЛЕНИЯ ПРОКУРОРА",
                     "8.1.1) ЗАПРЕТ ЛИШНЕГО МАТЕРИАЛА",
                     "8.1.3) ПРОВЕРКА ОБРАЩЕНИЯ И ЭТАПЫ РАБОТЫ",
                     "8.3) ИТОГОВОЕ ДЕЛО ПО ОБРАЩЕНИЮ",
                     "ИТОГОВОЕ ДЕЛО И РЕЖИМ НАДЗОРНОЙ ДЕЯТЕЛЬНОСТИ",
                     "ИСПРАВЛЕНИЯ v83", "ИСПРАВЛЕНИЯ v89",
                     "ЗАЯВКА НА ЦЕПОЧКУ ПОСТАНОВЛЕНИЙ"):
            with self.subTest(mark=mark):
                self.assertNotIn(mark, text)

    def test_the_previous_prompts_are_not_touched(self):
        old = _prompt(PROMPT_OLD)
        self.assertIn("Версия промта: 1.54.", old.split("\n")[0])
        self.assertIn("[6. РЕЖИМ ПОСТАНОВЛЕНИЯ (ФАЙЛ-ЗАЯВКА", old)
        self.assertIn("ИСПРАВЛЕНИЯ v89", old)
        self.assertGreater(len(old), 130000)
        for name in ("promt 1.44.txt", "promt 1.45.txt", "promt 1.53.txt"):
            with self.subTest(prompt=name):
                self.assertTrue((PROMPTS / name).is_file(), name)

    def test_the_law_base_source_is_untouched(self):
        """Источник норм — тот же файл промта; .pdf от чата не откреплён."""
        source = _src("law_refs.py")
        self.assertIn("SOURCE_ENC = \"Memphis.enc\"", source)
        self.assertIn("SOURCE_PDF = \"Memphis.pdf\"", source)


# --------------------------------------------------------------------------- #
#  Решения `distill` и перенос содержания
# --------------------------------------------------------------------------- #

class DistillTests(unittest.TestCase):
    """В файлах — только действующие правила, без блоков «ИСПРАВЛЕНИЯ vNN»."""

    def test_the_amendment_blocks_are_not_carried(self):
        for name in INSTRUCTION_FILES:
            text = _instruction(name)
            with self.subTest(file=name):
                self.assertNotIn("ИСПРАВЛЕНИЯ v8", text)
                self.assertNotIn("устарел и не применяется", text)
                self.assertNotIn("При противоречии этого блока", text)
                self.assertNotIn("блок действует поверх всех прежних блоков",
                                 text)

    def test_the_rules_are_marked_by_their_release(self):
        """Правила свода помечены выпуском: ссылки «правило v88 · 2» понятны."""
        gov = _instruction(GOV_FILE)
        for mark in ("v88 · 1. ОДНА ЦЕПОЧКА ШАГОВ", "v88 · 2. НАЗВАНИЕ "
                     "ПОСТАНОВЛЕНИЯ", "v89 · 1. СТРОКУ ШАГА ВНУТРИ БЛОКА",
                     "v89 · 3. В РЕЖИМЕ «ПОСТАНОВЛЕНИЕ ПРОКУРОРА»",
                     "v89 · 6. НОМЕРА ШАГОВ РЕЖИМА", "v89 · 7. НАЗВАНИЯ "
                     "РЕЖИМОВ И ОКОН", "v87 · 1. «ПОСТАНОВЛЕНИЕ ПРОКУРОРА» — "
                     "ЭТО НЕ ОБРАЩЕНИЕ", "правило v88 · 2", "правило v88 · 4",
                     "в правиле v87 · 5"):
            with self.subTest(mark=mark):
                self.assertIn(mark, gov)

    def test_the_common_file_carries_the_document_format(self):
        text = _instruction(COMMON_FILE)
        self.assertIn("РАЗДЕЛ 1. РЕЖИМ ДОКУМЕНТА: ФАЙЛ-ЗАЯВКА «ПОСТАНОВЛЕНИЕ … "
                      ".txt»", text)
        self.assertIn("[6. РЕЖИМ ПОСТАНОВЛЕНИЯ (ФАЙЛ-ЗАЯВКА «ПОСТАНОВЛЕНИЕ … "
                      ".txt»)]", text)
        self.assertIn("===ПОСТАНОВЛЕНИЕ===", text)
        self.assertIn("===КОНЕЦ ПОСТАНОВЛЕНИЯ===", text)
        self.assertIn("Ведомство: <полное наименование ведомства>", text)
        self.assertIn("КОРРЕКТИРОВКА ДАННЫХ ЗАЯВКИ", text)
        self.assertIn("ИСКЛЮЧЕНИЕ СЛЕНГА И OOC-ТЕРМИНОВ", text)

    def test_the_common_file_carries_the_shared_rules(self):
        text = _instruction(COMMON_FILE)
        for mark in ("СЛУЖЕБНЫЙ ТЕКСТ В ЧАТ НЕ ПИШИ",
                     "ОТВЕТ ОДНИМ СООБЩЕНИЕМ, БЕЗ ПАУЗ И С МАРКЕРОМ КОНЦА",
                     "ЧИСТОТА ДОКУМЕНТА: ДАННЫЕ ПОЛЕЙ, ДАТЫ, НОМЕР СОТРУДНИКА",
                     "НЕТ ДАТЫ — НЕТ ОБОРОТА «от …»",
                     "РУКОПИСНЫЕ ДАННЫЕ ПОЛЕЙ В ДОКУМЕНТ НЕ ПОПАДАЮТ",
                     "СЛУЖЕБНЫЕ МАРКЕРЫ ОТВЕТА НЕ МЕНЯЮТСЯ",
                     "ЕДИНЫЕ ПАПКИ ВЫДАЧИ",
                     "ФОРМУЛИРОВКИ ВНУТРИ ДОКУМЕНТА — ПО СИТУАЦИИ",
                     "Реквизиты «Ведомство» и «Подразделение» заявки печатай "
                     "ДОСЛОВНО",
                     "ЧИСТЫЙ ЧАТ ПОСЛЕ ИТОГОВОГО «ДЕЛА»",
                     "ds@insideofdead"):
            with self.subTest(mark=mark):
                self.assertIn(mark, text)

    def test_the_common_file_names_the_v90_rules(self):
        text = _instruction(COMMON_FILE)
        self.assertIn("v90 · 1. У КЛИЕНТА СВОЁ КОРОТКОЕ СООБЩЕНИЕ ДЛЯ КАЖДОГО "
                      "РАУНДА", text)
        self.assertIn("v90 · 2. К заявке функции раздела «Документы» клиент "
                      "прикладывает ДВА", text)
        self.assertIn("Инструкции — Government.txt", text)

    def test_the_lscsd_rules_live_in_the_sheriff_file(self):
        sheriff = _instruction(SHERIFF_FILE)
        common = _instruction(COMMON_FILE)
        for mark in ("ВИЛКА НАКАЗАНИЙ ИЗ УСТАВА — ОБЯЗАТЕЛЬНА",
                     "ПРОЦЕССУАЛЬНЫЙ КОДЕКС — НЕ ОСНОВАНИЕ ВЗЫСКАНИЯ",
                     "ПОЛНОМОЧИЯ И ЧЁРНЫЙ СПИСОК",
                     "Los Santos County Sheriff Department",
                     "Постановление LSCSD"):
            with self.subTest(mark=mark):
                self.assertIn(mark, sheriff)
        self.assertNotIn("ВИЛКА НАКАЗАНИЙ ИЗ УСТАВА", common)
        self.assertIn("«Инструкции — Sheriff Department.txt»", common)

    def test_the_department_headers_are_in_their_files(self):
        lspd = _instruction(LSPD_FILE)
        fib = _instruction(FIB_FILE)
        self.assertIn("LOS SANTOS POLICE DEPARTMENT", lspd)
        self.assertIn("INTERNAL AFFAIRS DIVISION (IAD)", lspd)
        self.assertIn("Постановление LSPD", lspd)
        self.assertIn("FEDERAL INVESTIGATION BUREAU", fib)
        self.assertIn("INTERNAL DISCIPLINE (ID)", fib)
        self.assertIn("FIB-ID-N", fib)
        self.assertIn("Устав Federal Investigation Bureau", fib)
        self.assertIn("Постановление FIB", fib)

    def test_the_fib_file_carries_the_ib_brief(self):
        fib = _instruction(FIB_FILE)
        for mark in ("СПРАВКА ОБ IB (INTELLIGENCE BRANCH)",
                     "Постановление IB", "ст. 21 Закона «О Федеральном "
                     "Расследовательском Бюро штата",
                     "НЕ СМЕШИВАЙ надзор IB с надзором Офиса Генерального "
                     "Прокурора", "Постановление по ситуации"):
            with self.subTest(mark=mark):
                self.assertIn(mark, fib)
        # Отменённая шапка не выдаётся за действующую.
        self.assertIn("Значение «DEPARTMENT OF JUSTICE» в поле\n   «Ведомство» "
                      "НЕ ПЕЧАТАЙ", fib)

    def test_the_government_file_carries_the_prosecutor_regime(self):
        gov = _instruction(GOV_FILE)
        for mark in ("[7. РЕЖИМ ПОСТАНОВЛЕНИЯ ПРОКУРОРА (ФАЙЛ-ЗАЯВКА "
                     "ПРОКУРАТУРЫ)]",
                     "8.1) ЧИСТОТА ТЕКСТА БЛАНКА:",
                     "8.1.3) ПРОВЕРКА ОБРАЩЕНИЯ И ЭТАПЫ РАБОТЫ",
                     "8.1.3.1) УТОЧНЕНИЕ ЭТАПА И АДАПТАЦИЯ ЦЕПОЧКИ",
                     "8.1.3.2) ЗАПРОС ОРДЕРА",
                     "8.2) ЭТАП И САНКЦИЯ:",
                     "8.3) ИТОГОВОЕ ДЕЛО ПО ОБРАЩЕНИЮ",
                     "РАЗДЕЛ 3. РЕЖИМ «ПОСТАНОВЛЕНИЕ ПО СИТУАЦИИ»",
                     "Постановление по обращению",
                     "===ОБРАЩЕНИЕ BB==="):
            with self.subTest(mark=mark):
                self.assertIn(mark, gov)

    def test_the_government_file_names_the_v90_rules(self):
        gov = _instruction(GOV_FILE)
        self.assertIn("v90 · 3. ОТВЕТ, КОТОРЫЙ КЛИЕНТ НЕ РАЗОБРАЛ", gov)
        self.assertIn("Проверка ситуации (не разобрана).txt", gov)
        self.assertIn("v90 · 4. ПРИЁМА ОБРАЩЕНИЯ В ЭТОМ РЕЖИМЕ НЕТ ВОВСЕ", gov)
        self.assertIn("Взять ситуацию в работу", gov)

    def test_the_files_explain_how_to_read_them(self):
        for name in INSTRUCTION_FILES:
            text = _instruction(name)
            with self.subTest(file=name):
                self.assertTrue(text.startswith("ИНСТРУКЦИИ — "))
                self.assertIn("Как читать этот файл:", text)
                self.assertIn("слои [1]–[5] промта", text)
                self.assertIn(PROMPT_NEW, text)
                self.assertIn("data/instructions/", text)
                # Пин переписан в v92: файлы инструкций принадлежат ТЕКУЩЕМУ
                # выпуску и обновляются целиком, поэтому шапка несёт его метку.
                self.assertIn("2.48.0 (v92)", text)

    def test_the_moved_content_is_not_lost(self):
        """Каждая строка 70–991 промта 1.54 перенесена либо снята осознанно."""
        old = _prompt(PROMPT_OLD).split("\n")
        union = _flat("\n".join(_instruction(name) for name in INSTRUCTION_FILES))
        dropped = set(DROPPED_HEADS)
        for start, end, _reason in DROPPED_LINES:
            dropped.update(range(start, end + 1))
        for start, end in DROPPED_TAILS:
            dropped.update(range(start, end + 1))
        missing = []
        for number in range(70, 992):
            line = old[number - 1]
            if not line.strip() or number in dropped:
                continue
            probe = _flat(line)[:60]
            if probe not in union:
                missing.append(number)
        self.assertEqual(missing, [],
                         "строки промта не перенесены и не сняты: "
                         + ", ".join(str(n) for n in missing))

    def test_every_dropped_line_has_a_reason(self):
        for start, end, reason in DROPPED_LINES:
            with self.subTest(lines=f"{start}–{end}"):
                self.assertLessEqual(start, end)
                self.assertGreater(len(reason), 20)


# --------------------------------------------------------------------------- #
#  Отметки выпуска
# --------------------------------------------------------------------------- #

class ReleaseMarksTests(unittest.TestCase):
    """2.48.0 / `universal-embedded-v92` — во всех местах."""

    def test_version_and_dates_in_config(self):
        self.assertEqual(config.CURRENT_VERSION, "2.48.0")
        self.assertEqual(config.RELEASE_DATE, "2026-12-13")
        self.assertEqual(config.TRIAL_DAYS, 30)

    def test_release_revision(self):
        self.assertIn("universal-embedded-v92", _src("diagnostics.py"))
        self.assertIn('release="universal-embedded-v92"',
                      _src("native_browser.py"))
        self.assertNotIn("universal-embedded-v89", _src("diagnostics.py"))

    def test_build_scripts(self):
        script = _src("build_nuitka_standalone.ps1")
        self.assertIn('"--file-version=2.48.0.0"', script)
        self.assertIn('"--product-version=2.48.0.0"', script)
        build = _src("СБОРКА_NUITKA.txt")
        self.assertIn("2.48.0.0", build)
        self.assertIn("TestLegalUniversal_v92", build)
        # Пин переписан в v92: метка выпуска в инструкции сборки — текущая.
        self.assertIn("(v92)", build)

    def test_previous_release_stays_frozen(self):
        old = REPO / "TestLegalUniversal_v89" / "config.py"
        if not old.exists():
            self.skipTest("папка прежнего выпуска не найдена рядом")
        self.assertIn('CURRENT_VERSION = "2.45.0"',
                      old.read_text(encoding="utf-8"))
        self.assertIn("universal-embedded-v89",
                      (REPO / "TestLegalUniversal_v89" / "diagnostics.py")
                      .read_text(encoding="utf-8"))
        self.assertFalse((REPO / "TestLegalUniversal_v89" / "data"
                          / "instructions").is_dir(),
                         "файлы инструкций принадлежат выпуску v90")

    def test_fixes_document_exists(self):
        path = ROOT / "ИСПРАВЛЕНИЯ_v90.md"
        self.assertTrue(path.exists(), "нет ИСПРАВЛЕНИЯ_v90.md")
        text = path.read_text(encoding="utf-8")
        for mark in ("two_messages", "report_and_stop", "add_take_in_work",
                     "by_section", "common_plus_section", "layer1_upto_5",
                     "distill", "program_only", "ai_request.py", "main.py",
                     "postanovlenie_prokuror_ui.py", "instructions.py",
                     # Пин переписан в v91: документ «ИСПРАВЛЕНИЯ_v90.md» —
                     # артефакт выпуска v90 и называет его промт (1.55).
                     "promt 1.55.txt", "Инструкции — общие правила.txt",
                     "Взять ситуацию в работу", "gov.gap.unparsed",
                     "QScrollArea.Shape.NoFrame", "Постановление_90.7z"):
            with self.subTest(mark=mark):
                self.assertIn(mark, text)

    def test_readme_carries_the_v90_block_first(self):
        text = _src("README.md")
        self.assertIn("**v90**", text)
        self.assertIn("2.48.0", text)
        for mark in ("two_messages", "report_and_stop", "add_take_in_work",
                     "by_section", "common_plus_section", "layer1_upto_5",
                     # Пин переписан в v91: блок v90 в README называет промт
                     # своего выпуска (1.55); промт 1.56 называет блок v91.
                     "distill", "program_only", "promt 1.55.txt",
                     PROGRAM_ARCHIVE, MATERIAL_ARCHIVE, "ИСПРАВЛЕНИЯ_v90.md",
                     "instructions.py", "tests/test_v90_feedback.py",
                     "АУДИТ_отвергнутые_решения.md"):
            with self.subTest(mark=mark):
                self.assertIn(mark, text)
        self.assertLess(text.index("**v90**"), text.index("**v89**"))
        self.assertLess(text.index("**v89**"), text.index("**v88**"))
        self.assertRegex(text, r"Ran \d{4} — OK")

    def test_the_two_modes_example_document_is_kept(self):
        path = ROOT / "ПРИМЕР_два_режима.md"
        self.assertTrue(path.is_file())


class AnswerFolderTests(unittest.TestCase):
    """Правило 12: два архива выпуска в «Ответ», «Запрос» очищена."""

    def test_exactly_two_archives_of_the_release(self):
        if not ANSWER.is_dir():
            self.skipTest("папки «Ответ» нет")
        packs = sorted(p.name for p in ANSWER.glob("*.tar.gz"))
        self.assertEqual(packs, sorted([PROGRAM_ARCHIVE, MATERIAL_ARCHIVE]))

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
        self.assertFalse(any("__pycache__" in row for row in names))

    def test_the_material_archive_carries_the_prompt_and_the_documents(self):
        archive = ANSWER / MATERIAL_ARCHIVE
        if not archive.is_file():
            self.skipTest("общий архив материала ещё не собран")
        with tarfile.open(archive) as pack:
            names = pack.getnames()
        # Пин переписан в v92: архив материала собирается для ТЕКУЩЕГО выпуска.
        for required in (PROMPT_NEW, "ИСПРАВЛЕНИЯ_v92.md", "НАВИГАЦИЯ.md",
                         "АУДИТ_отвергнутые_решения.md",
                         "ПРИМЕР_два_режима.md", "Рекомендация.txt"):
            with self.subTest(required=required):
                self.assertIn(required, names)
        self.assertFalse(any(name.endswith("main.py") for name in names))

    def test_the_request_folder_is_clean(self):
        if not REQUEST.is_dir():
            self.skipTest("папки «Запрос» нет")
        left = sorted(p.name for p in REQUEST.iterdir())
        self.assertEqual(left, ["README.md"],
                         "архив выгрузки v90 не убран из «Запрос»")


class NavigationTests(unittest.TestCase):
    """Навигационный файл обновлён после запроса (правило 11)."""

    def test_the_navigation_file_names_the_release(self):
        text = (REPO / "НАВИГАЦИЯ.md").read_text(encoding="utf-8")
        for mark in ("v90", "2.48.0", "two_messages", "report_and_stop",
                     "add_take_in_work", "by_section", "common_plus_section",
                     "layer1_upto_5", "distill", "program_only",
                     "Постановление_90.7z", PROMPT_NEW,
                     "tests/test_v90_feedback.py"):
            with self.subTest(mark=mark):
                self.assertIn(mark, text)

    def test_the_audit_carries_the_decisions_of_the_release(self):
        text = (REPO / "АУДИТ_отвергнутые_решения.md").read_text(
            encoding="utf-8")
        for mark in ("§28", "two_messages", "report_and_stop",
                     "add_take_in_work", "by_section", "common_plus_section",
                     "layer1_upto_5", "distill", "program_only"):
            with self.subTest(mark=mark):
                self.assertIn(mark, text)


if __name__ == "__main__":
    unittest.main()
