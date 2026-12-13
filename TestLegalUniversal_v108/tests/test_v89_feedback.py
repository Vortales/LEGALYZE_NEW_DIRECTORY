# -*- coding: utf-8 -*-
"""Пины выпуска v89 (2.45.0, `universal-embedded-v89`) — режим прокурора.

Основание — архив пользователя `Запрос/Постановление_89.7z`: «Обратная
связь.docx» (один пункт) и выгрузка обоих режимов (`cases_decree/1`,
`cases/1…3`, сессия `20261210-222508-5836-fc85cb`, Windows 10.0.19045,
Python 3.12.6). Отзыв дословно: «В Постановление Прокурора нажал на
„Уточнение-Описание Ситуации“, вопросы в „Уточнение“ не появились. Почему
логика „Рассмотреть Обращение“ и „Постановление Прокурора“ сломалась и не
дает цепочку.»

Падений кода в выгрузке нет: цепочка не появлялась из-за пяти расхождений
логики, каждое закрыто своим решением пользователя (три раунда уточнений,
11 решений, и поручение после них — всего 12 решений):

* `inside_block_loose` — строка шага внутри блока цепочек читается свободно:
  нумеровать шаги в ответе ИИ не обязательно;
* `node_from_record` — узел раунда берётся из записи отправки, а не из поля
  ответа: вопросы больше не ложатся в пустой узел;
* `gap_flow_back` — в режиме прокурора нажатие на шаг «Описание ситуации»
  возвращает ход узла «1» (две заявки проверки полноты), а не общую заявку
  раунда, которая запрещала ИИ присылать цепочку;
* `drop_duplicate_first` — первый шаг цепочки, повторяющий постановление
  шага 1, снимается клиентом;
* `situation_wording` — заявка раунда узла без предыдущего шага говорит
  «ПРЕДЫДУЩЕГО ШАГА НЕТ» и не спрашивает о результате прошлого шага;
* `clarify_chat_message` — короткое сообщение чата называет тот блок ответа,
  который просит заявка;
* `decree_first_rounds` = two — у описания ситуации два хода: вопросы и
  цепочки;
* `row_numbered` — нумерация шагов СКВОЗНАЯ и симметричная в обоих режимах:
  узел «1» режима прокурора — «Шаг 1 — Описание ситуации», поэтому узел «2.N»
  — «Шаг N+1», узел «3» — «Шаг N+2», итоговое дело — «Шаг N+2» (в рассмотрении
  обращения — «Шаг N+3»);
* `mode_names` = d — каталог «Документы»: «Постановление по обращению» и
  «Постановление по ситуации» (слово «надзор» определителем функции НЕ
  служит: сотрудник ОГП действует не только в рамках надзора);
* `window_names` = accept — «Ситуация №1», «Ситуации», «Новая ситуация»,
  вкладка «Ситуация», «Описание ситуации (вставить целиком)», вкладка
  «Цепочка шагов» в обоих режимах, первая кнопка — «Описание ситуации»;
* `rename_scope` = window_tabs — переименованы каталог и то, что видно в
  окне; папки, имена файлов на диске, служебные узлы и маркеры ответа ИИ
  НЕ переименованы;
* `ib_placeholder` — поручение пользователя после решений выпуска: в раздел
  FIB каталога «Документы» добавлен документ «Постановление по ситуации»
  (у Intelligence Branch своё уголовное производство в рамках полномочий
  ФРБ, ст. 21.1–21.5 закона «О ФРБ», разбор — «АНАЛИЗ_IB.md»); функции
  «Постановление IB» пока нет, поэтому действие показывает подпись-заглушку
  `documents_menu.IB_NOTE`, а не окно прокурора.

Проверки источников — текстовые (`ast.parse` + поиск по тексту),
поведенческие — по чистым функциям `gov_steps`, `gov_case`, `ogp_stages`,
`doc_layout`, `pending_send`, `ai_request` и `documents_menu`.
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
SAMPLES = ROOT / "tests" / "samples_v89"

import ai_request  # noqa: E402
import config  # noqa: E402
import doc_layout as dl  # noqa: E402
import documents_menu as dmenu  # noqa: E402
import gov_case as gcase  # noqa: E402
import gov_modes as modes  # noqa: E402
import gov_steps as steps  # noqa: E402
import ogp_stages as stages  # noqa: E402
import pending_send as psend  # noqa: E402

UI = "postanovlenie_prokuror_ui.py"
DIALOG = "PostanovlenieProkuroraDialog"
PROSECUTOR = "Jonathan Raine"

PROGRAM_ARCHIVE = "TestLegalUniversal_v92_полная_версия.tar.gz"
MATERIAL_ARCHIVE = "Документы_выпуска_v92.tar.gz"
BOUNDARY = "Далее правила проекта и нормативная база:"

#: Отзыв пользователя — дословно (копия «Обратная связь.docx» выгрузки).
FEEDBACK = ("В Постановление Прокурора нажал на «Уточнение-Описание "
            "Ситуации», вопросы в «Уточнение» не появились.\n"
            "Почему логика «Рассмотреть Обращение» и «Постановление Прокурора» "
            "сломалась и не дает цепочку.")

#: Цепочка из трёх шагов по существу — та же в обоих режимах.
CHAINS = [{"letter": "Z", "title": "Полное уголовное преследование",
           "steps": [{"n": 1, "title": "О возбуждении уголовного дела"},
                     {"n": 2, "title": "Об истребовании видеофиксации"},
                     {"n": 3, "title": "О передаче дела в суд"}]}]

SITUATION = ("Я проводя надзорную деятельность, увидел как сотрудник LSPD "
             "Donald Mythic 1000 не предоставил видеофиксацию адвокату")

#: Служебные маркеры ответа ИИ: промт задаёт их дословно, в v89 они НЕ
#: переименованы (решение `rename_scope` = window_tabs).
SERVICE_MARKERS = ("===ЦЕПОЧКИ ЭТАПА 2===", "===КОНЕЦ ЦЕПОЧЕК===",
                   "===ПЛАН ЭТАПА 2===", "===КОНЕЦ ПЛАНА===",
                   "===УТОЧНЕНИЕ ЭТАПА===", "===КОНЕЦ УТОЧНЕНИЯ===")


def _src(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def _code(source: str) -> str:
    """Текст без строк-комментариев: пин смотрит на код, а не на заметки."""
    return "\n".join(line for line in source.splitlines()
                     if not line.strip().startswith("#"))


def _flat(text: str) -> str:
    """Текст с одним пробелом вместо переводов строк (промт переносит)."""
    return re.sub(r"\s+", " ", text)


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


def _case(mode: str, chains: bool = True) -> gcase.GovCase:
    """Дело режима `mode` с цепочкой из трёх шагов по существу."""
    case = gcase.GovCase(number="1", mode=mode, adaptive=True,
                         appeal_raw=SITUATION if modes.is_decree(mode)
                         else "Обращение гражданина")
    case.numbering = dl.NEW_NUMBERING
    case.doc_base = "0001"
    if not modes.is_decree(mode):
        case.outcome = stages.STATE_ACCEPT
    if chains:
        case.apply_chains(CHAINS)
    return case


def _walk(case, upto: int) -> None:
    """Отметить узлы «2.1» … «2.upto» вынесенными."""
    for step in range(1, upto + 1):
        case.set_work_node(f"2.{step}",
                           answer=f"Постановление шага {step} вынесено",
                           input=f"Стало известно по шагу {step}",
                           done=True)


# --------------------------------------------------------------------------- #
#  Материал выгрузки
# --------------------------------------------------------------------------- #

class UnloadingSampleTests(unittest.TestCase):
    """Материал «Постановление_89.7z» разобран и лежит в `tests/samples_v89`."""

    def test_the_samples_of_the_unloading_are_kept(self):
        for name in ("обратная_связь.txt",
                     "ответ_этап1_цепочки_без_номеров.txt",
                     "ответ_уточнение_без_номеров.txt",
                     "заявка_уточнение_описание_ситуации.txt",
                     "дело_decree.json",
                     "журнал_gov_событий.txt"):
            with self.subTest(sample=name):
                self.assertTrue((SAMPLES / name).is_file(), name)

    def test_the_feedback_is_kept_verbatim(self):
        text = _sample("обратная_связь.txt")
        self.assertIn("вопросы в «Уточнение» не появились", text)
        self.assertIn("не дает цепочку", text)
        self.assertEqual(_flat(FEEDBACK), _flat(text).strip()[:len(_flat(FEEDBACK))])

    def test_the_decree_case_of_the_unloading_is_kept(self):
        # Так и выглядело дело пользователя: цепочки нет, план пуст.
        case = json.loads(_sample("дело_decree.json"))
        self.assertEqual(case["mode"], "decree")
        self.assertEqual(case["work_chains"], [])
        self.assertEqual(case["work_plan"], [])
        self.assertEqual(case["doc_base"], "0001")
        self.assertTrue(case["adaptive"])

    def test_the_journal_shows_the_empty_node(self):
        # Дефект узла: раунд узла «1» записан с пустым узлом и меткой «-2».
        journal = _sample("журнал_gov_событий.txt")
        self.assertIn('event="gov.clarify.applied" node="" round=1 label="-2"',
                      journal)
        self.assertIn('event="ui.gov.clarify.autoclose" node="1"', journal)
        self.assertIn('event="gov.intake.incomplete"', journal)


# --------------------------------------------------------------------------- #
#  Пункт 1: строка шага внутри блока цепочек читается свободно
# --------------------------------------------------------------------------- #

class LooseChainParsingTests(unittest.TestCase):
    """`inside_block_loose`: шаги без номеров разбираются."""

    def test_the_unnumbered_answer_of_the_unloading_is_parsed(self):
        variants = stages.split_chains(
            _sample("ответ_этап1_цепочки_без_номеров.txt"))
        self.assertEqual(len(variants), 2)
        titles = [step["title"] for step in variants[0]["steps"]]
        self.assertEqual(len(titles), 5)
        self.assertIn("Постановление о возбуждении уголовного дела", titles)
        self.assertIn("Постановление о передаче дела в суд", titles)

    def test_the_constants_of_the_loose_reading(self):
        # Два шага — минимум варианта, шесть знаков — минимум названия.
        self.assertEqual(stages.MIN_LOOSE_STEPS, 2)
        self.assertEqual(stages.MIN_LOOSE_TITLE, 6)

    def test_the_loose_line_is_read_inside_the_block(self):
        step = stages._step_from_line(
            "Постановление о вызове на допрос — вызов сотрудника — "
            "ЗАЧЕМ: получить показания", 4, in_block=True)
        self.assertIsNotNone(step)
        self.assertEqual(step["n"], 4)
        self.assertEqual(step["title"], "Постановление о вызове на допрос")

    def test_the_same_line_is_not_a_step_outside_the_block(self):
        # Вне блока вариант не открывается: прежняя строгость сохранена.
        self.assertIsNone(stages._step_from_line(
            "Постановление о вызове на допрос — вызов сотрудника", 4))

    def test_the_bullet_marker_is_optional(self):
        for line in ("- Постановление о вызове на допрос — вызов сотрудника",
                     "* Постановление о вызове на допрос — вызов сотрудника",
                     "Постановление о вызове на допрос — вызов сотрудника"):
            with self.subTest(line=line[:4]):
                self.assertIsNotNone(
                    stages._step_from_line(line, 2, in_block=True))

    def test_a_line_without_a_dash_is_not_a_step(self):
        self.assertIsNone(stages._step_from_line(
            "просто строка без разделителя", 2, in_block=True))

    def test_a_short_title_is_not_a_step(self):
        self.assertIsNone(stages._step_from_line("Да — нет", 2, in_block=True))

    def test_the_service_marker_is_not_a_step(self):
        for marker in SERVICE_MARKERS:
            with self.subTest(marker=marker):
                self.assertIsNone(
                    stages._step_from_line(marker, 2, in_block=True))

    def test_the_numbered_answer_still_parses(self):
        text = ("===ЦЕПОЧКИ ЭТАПА 2===\n"
                "ВАРИАНТ 1 — Полный порядок\n"
                "1. О возбуждении уголовного дела — возбуждение дела\n"
                "2. Об истребовании видеофиксации — запрос записи\n"
                "===КОНЕЦ ЦЕПОЧЕК===\n")
        variants = stages.split_chains(text)
        self.assertEqual(len(variants), 1)
        self.assertEqual([step["n"] for step in variants[0]["steps"]], [1, 2])

    def test_one_loose_line_is_not_a_chain_outside_the_block(self):
        # `MIN_LOOSE_STEPS` (v67, `single_chain`): вне блока маркеров из одной
        # свободной строки цепочка не собирается — иначе в шаги попадал бы
        # любой текст ответа.
        self.assertEqual(stages.split_chains(
            "О вызове на допрос — вызов сотрудника"), [])
        variants = stages.split_chains(
            "О вызове на допрос — вызов сотрудника\n"
            "О передаче дела в суд — направление материалов")
        self.assertEqual(len(variants), 1)
        self.assertEqual([step["n"] for step in variants[0]["steps"]], [1, 2])

    def test_the_case_takes_the_unnumbered_chain(self):
        variants = stages.split_chains(
            _sample("ответ_этап1_цепочки_без_номеров.txt"))
        case = _case("decree", chains=False)
        case.apply_chains(variants)
        plan = case.current_plan()
        self.assertEqual(len(plan), 5)
        self.assertEqual(stages.node_caption(case), "Шаг 2")


# --------------------------------------------------------------------------- #
#  Пункт 2: узел раунда берётся из записи отправки
# --------------------------------------------------------------------------- #

class PendingNodeTests(unittest.TestCase):
    """`node_from_record`: вопросы не ложатся в пустой узел."""

    def test_the_intake_record_gives_the_first_node(self):
        self.assertEqual(psend.record_node({"kind": "intake", "node_kind": ""}),
                         "1")

    def test_the_record_node_prefers_its_own_node(self):
        self.assertEqual(psend.record_node({"node_kind": "2.2"}), "2.2")
        self.assertEqual(psend.record_node({"stage_kind": "2.1"}), "2.1")

    def test_the_stage_intake_without_a_kind_is_not_a_node(self):
        # Прежнее поведение сохранено: `stage_kind="intake"` узла не даёт.
        self.assertEqual(psend.record_node({"stage_kind": "intake"}), "")

    def test_the_form_reads_the_node_from_the_record(self):
        body = _code(_method("main.py", "MainWindow", "_load_pending_fields"))
        self.assertIn("psend.record_node(record)", body)

    def test_the_round_label_never_goes_negative(self):
        # Выгрузка: файл ответа раунда назывался «Уточнение -2 (ИИ-ответ).txt»
        # — метка строилась из пустого узла. Узел «1» режима прокурора даёт
        # «1-2», узел «2.1» — «2-2».
        self.assertEqual(steps.shown_round_label("1-2", "decree", 3), "1-2")
        self.assertEqual(steps.shown_round_label("2.1-2", "decree", 3), "2-2")


# --------------------------------------------------------------------------- #
#  Пункт 3: ход узла «Описание ситуации» возвращается на место
# --------------------------------------------------------------------------- #

class DecreeSituationFlowTests(unittest.TestCase):
    """`gap_flow_back` и `decree_first_rounds` = two."""

    def test_the_step_press_goes_back_to_the_situation_flow(self):
        body = _code(_method(UI, DIALOG, "_send_clarify_request"))
        self.assertIn('if modes.is_decree(self.mode) and kind == "1":', body)
        self.assertIn("self._decree_situation_answered()", body)
        self.assertIn("self._send_gap_chains_request()", body)
        self.assertIn("self._intake_check()", body)

    def test_the_situation_round_is_answered_by_the_rounds_of_the_node(self):
        body = _code(_method(UI, DIALOG, "_decree_situation_answered"))
        self.assertIn('self.case.clarify_node("1")', body)
        self.assertIn('ogp_stages.clarify_rounds(self.case, "1")', body)
        self.assertIn('node.get("closed")', body)

    def test_the_intake_check_takes_the_text_from_the_case(self):
        # Нажатие приходит с вкладки цепочки, где поля описания нет.
        body = _code(_method(UI, DIALOG, "_intake_check"))
        self.assertIn('raw = str(self.case.appeal_raw or "").strip()', body)
        self.assertIn("modes.is_decree(self.mode)", body)

    def test_the_situation_has_two_requests(self):
        case = _case("decree", chains=False)
        first = gcase.gap_request(case, PROSECUTOR).splitlines()[0]
        second = gcase.gap_request(case, PROSECUTOR,
                                   round2=True).splitlines()[0]
        self.assertEqual(first, "ЗАЯВКА НА ПРОВЕРКУ ПОЛНОТЫ ОПИСАНИЯ "
                                "СИТУАЦИИ (надзорная деятельность, раунд 1)")
        self.assertEqual(second, "ЗАЯВКА НА ЦЕПОЧКУ ПОСТАНОВЛЕНИЙ ПО "
                                 "ОПИСАНИЮ СИТУАЦИИ (надзорная деятельность, "
                                 "раунд 2)")

    def test_the_first_request_asks_only_questions(self):
        text = gcase.gap_request(_case("decree", chains=False), PROSECUTOR)
        self.assertIn("ТОЛЬКО блок вопросов", _flat(text))
        self.assertNotIn("===ПЛАН ЭТАПА 2===", text)

    def test_the_second_request_prints_the_answers_of_the_first(self):
        case = _case("decree", chains=False)
        case.set_clarify_answers("1", [{"n": 1, "text": "07.12.2026 16:00"}],
                                 known="Отказ был грубым")
        text = gcase.gap_request(case, PROSECUTOR, round2=True)
        self.assertIn("ВОПРОСЫ ПРОВЕРКИ ПОЛНОТЫ И ОТВЕТЫ ПРОКУРОРА", text)
        self.assertIn("07.12.2026 16:00", text)

    def test_the_intake_request_of_the_mode_is_the_first_round(self):
        head = gcase.intake_request(_case("decree", chains=False),
                                    PROSECUTOR, mode="decree").splitlines()[0]
        self.assertEqual(head, gcase.gap_request(
            _case("decree", chains=False), PROSECUTOR).splitlines()[0])

    def test_the_situation_row_is_first_in_the_chain_list(self):
        # `row_numbered`: узел «1» виден в списке цепочки первым шагом.
        rows = stages.chain_rows(_case("decree"))
        self.assertEqual(rows[0]["kind"], "1")
        self.assertEqual(rows[0]["index"], 1)
        self.assertEqual(rows[0]["caption"], "Шаг 1")
        self.assertEqual(rows[0]["press"], "situation")
        self.assertEqual(rows[0]["row"], "Шаг 1 — Описание ситуации")

    def test_the_situation_row_is_done_when_the_chain_arrives(self):
        case = _case("decree", chains=False)
        self.assertFalse(stages.chain_rows(case)[0]["done"])
        case.apply_chains(CHAINS)
        self.assertTrue(stages.chain_rows(case)[0]["done"])


# --------------------------------------------------------------------------- #
#  Пункт 4: цепочка не повторяет документ шага 1
# --------------------------------------------------------------------------- #

class IntakeDuplicateTests(unittest.TestCase):
    """`drop_duplicate_first`: дубль постановления шага 1 снимается."""

    def test_the_words_of_the_intake_decision(self):
        self.assertEqual(gcase.INTAKE_DECISION_WORDS, "принятии обращения")

    def test_the_duplicate_first_step_is_dropped(self):
        case = _case("review", chains=False)
        case.intake_doc_type = "О принятии обращения к собственному производству"
        case.apply_chains([{"title": "Вариант 1",
                            "steps": [{"n": 1, "title": "Постановление о "
                                                      "принятии обращения к "
                                                      "собственному "
                                                      "производству"},
                                     {"n": 2, "title": "Об истребовании "
                                                      "видеофиксации"}]}])
        plan = case.current_plan()
        self.assertEqual(len(plan), 1)
        self.assertIn("истребовании", plan[0]["title"])

    def test_the_rest_of_the_chain_is_renumbered(self):
        case = _case("review", chains=False)
        case.intake_doc_type = "О принятии обращения к производству"
        case.apply_chains([{"title": "Вариант 1",
                            "steps": [{"n": 1, "title": "О принятии обращения "
                                                      "к производству"},
                                     {"n": 2, "title": "О вызове на допрос"},
                                     {"n": 3, "title": "О передаче дела в "
                                                      "суд"}]}])
        self.assertEqual([step["n"] for step in case.current_plan()], [1, 2])

    def test_the_accepted_case_drops_the_duplicate_by_the_words(self):
        # `intake_doc_type` пуст, но обращение принято — дубль узнаётся по
        # словам решения о принятии.
        case = _case("review", chains=False)
        case.apply_chains([{"title": "Вариант 1",
                            "steps": [{"n": 1, "title": "О принятии обращения "
                                                      "к собственному "
                                                      "производству"},
                                     {"n": 2, "title": "О вызове на допрос"}]}])
        self.assertEqual(len(case.current_plan()), 1)

    def test_the_decree_chain_is_never_shortened(self):
        # В режиме прокурора шага принятия обращения нет: первый шаг цепочки
        # дублем не бывает (решение `ai_names_first_step_decree`).
        case = _case("decree", chains=False)
        case.apply_chains([{"title": "Вариант 1",
                            "steps": [{"n": 1, "title": "О принятии обращения "
                                                      "к производству"},
                                     {"n": 2, "title": "О вызове на допрос"}]}])
        self.assertEqual(len(case.current_plan()), 2)

    def test_the_drop_is_called_from_apply_chains(self):
        body = _code(_method("gov_case.py", "GovCase", "apply_chains"))
        self.assertIn("self._drop_intake_duplicate(steps)", body)


# --------------------------------------------------------------------------- #
#  Пункт 5: заявка раунда узла без предыдущего шага
# --------------------------------------------------------------------------- #

class SituationWordingTests(unittest.TestCase):
    """`situation_wording`: «ПРЕДЫДУЩЕГО ШАГА НЕТ»."""

    def test_the_request_of_the_situation_node_says_there_is_no_previous(self):
        text = gcase.clarify_request(_case("decree", chains=False), "1",
                                     PROSECUTOR)
        self.assertIn("ПРЕДЫДУЩЕГО ШАГА НЕТ", text)
        self.assertNotIn("ЧТО ДАЛ ПРЕДЫДУЩИЙ ШАГ", text)

    def test_the_head_of_the_situation_round(self):
        head = gcase.clarify_request(_case("decree", chains=False), "1",
                                     PROSECUTOR).splitlines()[0]
        self.assertTrue(head.startswith(
            "ЗАЯВКА НА УТОЧНЕНИЕ ОПИСАНИЯ СИТУАЦИИ — ВОПРОСЫ ПРОКУРОРУ"), head)
        self.assertIn("(раунд 1-2)", head)

    def test_the_task_speaks_about_the_description(self):
        text = _flat(gcase.clarify_request(_case("decree", chains=False), "1",
                                           PROSECUTOR))
        self.assertIn("чего не хватает в описании", text)
        self.assertIn("Документ в этом ответе НЕ нужен", text)
        self.assertIn("по описанию ситуации постановление не выносится", text)

    def test_the_section_title_of_the_first_step(self):
        self.assertEqual(steps.section_title("decree", "1"),
                         "Шаг 1. Описание ситуации")

    def test_the_round_between_steps_keeps_the_previous_step(self):
        text = gcase.clarify_request(_case("decree"), "2.2", PROSECUTOR)
        self.assertIn("ЧТО ДАЛ ПРЕДЫДУЩИЙ ШАГ", text)
        self.assertNotIn("ПРЕДЫДУЩЕГО ШАГА НЕТ", text)

    def test_the_review_first_round_keeps_its_own_wording(self):
        text = gcase.clarify_request(_case("review"), "1", PROSECUTOR)
        self.assertIn("ЗАЯВКА НА УТОЧНЕНИЕ ШАГА 1", text.splitlines()[0])


# --------------------------------------------------------------------------- #
#  Пункт 6: короткое сообщение чата называет нужный блок
# --------------------------------------------------------------------------- #

class ChatMessageTests(unittest.TestCase):
    """`clarify_chat_message`: сообщение и заявка согласованы."""

    def test_the_clarify_message_asks_for_the_questions_block(self):
        text = ai_request.clarify_message("Уточнение 1-2.txt",
                                          "Описание ситуации.txt",
                                          mode="decree")
        self.assertIn("Задай вопросы прокурору", text)
        self.assertIn("Постановление в этом ответе не нужно", text)
        self.assertIn("один блок вопросов прокурору", text)
        self.assertIn("«Уточнение 1-2.txt»", text)

    def test_the_clarify_message_names_the_mode_file(self):
        decree = ai_request.clarify_message("Уточнение 2-2.txt",
                                            "Описание ситуации.txt",
                                            mode="decree")
        review = ai_request.clarify_message("Уточнение 2-2.txt",
                                            "Обращение.txt", mode="review")
        self.assertIn("описание ситуации прокурора", decree)
        self.assertIn("текст обращения гражданина", review)

    def test_the_plan_message_asks_for_the_order_block(self):
        text = ai_request.plan_message("Заявка.txt", "Описание ситуации.txt",
                                       mode="decree")
        self.assertIn("Пересобери порядок цепочки шагов", text)
        self.assertIn("Постановлений в этом ответе не нужно", text)

    def test_the_document_message_still_asks_for_a_document(self):
        text = ai_request.document_message("Заявка.txt", mode="decree")
        self.assertIn("описание ситуации прокурора", text)

    def test_the_messages_do_not_contradict_the_requests(self):
        # Заявка — источник формата: сообщение не просит того, чего заявка
        # запрещает.
        message = ai_request.clarify_message("Уточнение 1-2.txt",
                                             "Описание ситуации.txt",
                                             mode="decree")
        self.assertIn("по формату заявки", message)


# --------------------------------------------------------------------------- #
#  Решение `row_numbered`: сквозная и симметричная нумерация
# --------------------------------------------------------------------------- #

class RowNumberedTests(unittest.TestCase):
    """Один перевод «узел ↔ номер шага» на оба режима."""

    def test_the_numbers_of_the_decree_mode(self):
        for size in (1, 2, 3, 4):
            with self.subTest(steps=size):
                self.assertEqual(steps.number("decree", "1", size), 1)
                self.assertEqual(steps.number("decree", "2.1", size), 2)
                self.assertEqual(steps.number("decree", "2.2", size), 3)
                self.assertEqual(steps.number("decree", "3", size), size + 2)
                self.assertEqual(steps.number("decree", "dossier", size),
                                 size + 2)
                self.assertEqual(steps.last_step_number("decree", size),
                                 size + 1)

    def test_the_numbers_of_the_review_mode(self):
        for size in (1, 2, 3, 4):
            with self.subTest(steps=size):
                self.assertEqual(steps.number("review", "1", size), 1)
                self.assertEqual(steps.number("review", "2.1", size), 2)
                self.assertEqual(steps.number("review", "3", size), size + 2)
                self.assertEqual(steps.number("review", "dossier", size),
                                 size + 3)
                self.assertEqual(steps.last_step_number("review", size),
                                 size + 1)

    def test_the_modes_differ_only_in_the_last_step(self):
        # Симметрия: узлы «1» и «2.N» дают один номер в обоих режимах.
        for size in (2, 3):
            for kind in ("1", "2.1", "2.2", "3"):
                with self.subTest(size=size, kind=kind):
                    self.assertEqual(steps.number("decree", kind, size),
                                     steps.number("review", kind, size))

    def test_the_reverse_translation_is_one_for_both_modes(self):
        for size in (3, 4):
            with self.subTest(steps=size):
                self.assertEqual(steps.kind_of("decree", 1, size), "1")
                self.assertEqual(steps.kind_of("review", 1, size), "1")
                self.assertEqual(steps.kind_of("decree", 2, size), "2.1")
                self.assertEqual(steps.kind_of("review", 2, size), "2.1")
                self.assertEqual(steps.kind_of("decree", size + 2, size), "3")
                self.assertEqual(steps.kind_of("review", size + 2, size), "3")
                self.assertEqual(steps.kind_of("decree", 99, size), "3")
        # Лишний номер шага попадает в последний служебный узел.
        self.assertEqual(steps.kind_of("decree", 5, 4), "2.4")
        self.assertEqual(steps.kind_of("decree", 6, 4), "3")

    def test_the_captions_of_the_decree_chain(self):
        case = _case("decree")
        self.assertEqual(stages.node_caption(case), "Шаг 2")
        for step, caption in ((1, "Шаг 3"), (2, "Шаг 4")):
            _walk(case, step)
            self.assertEqual(stages.node_caption(case), caption)

    def test_the_dossier_is_the_last_step_of_the_decree(self):
        case = _case("decree")
        _walk(case, 3)
        self.assertEqual(stages.node_caption(case), "Шаг 5 — Дело")
        self.assertEqual(stages.dossier_caption(case), "Шаг 5 — Дело")

    def test_the_badge_speaks_the_same_numbering(self):
        # v89 (`row_numbered`): значок считает шаг по сквозному номеру, а
        # всего шагов до «Дела» в постановлении по ситуации на один больше
        # цепочки (описание ситуации), в рассмотрении обращения — на два
        # (принятие и завершение обращения).
        case = _case("decree")
        self.assertEqual(stages.overall_badge(case),
                         "Шаг 2 из 4 (адаптивная цепочка) · уточнение 2-2")
        review = _case("review")
        self.assertEqual(stages.overall_badge(review),
                         "Шаг 2 из 5 (адаптивная цепочка)")
        # Раунд шага 2 в рассмотрении обращения открывается после ответа по
        # шагу 1 (решение v88 `in_next_step_round`).
        review.set_work_node("1", answer="===ПРОВЕРКА ОБРАЩЕНИЯ===\n"
                                         "Состояние: Принято", done=True)
        self.assertEqual(stages.overall_badge(review),
                         "Шаг 2 из 5 (адаптивная цепочка) · уточнение 2-2")

    def test_the_round_labels_are_one_for_both_modes(self):
        self.assertEqual(steps.shown_round_label("2.1-2", "decree", 3), "2-2")
        self.assertEqual(steps.shown_round_label("2.1-2", "review", 3), "2-2")
        self.assertEqual(steps.shown_round_label("2.1-3", "decree", 3), "2-3")
        self.assertEqual(gcase.clarify_shown_label("2.1", 0, "decree", 3),
                         "2-2")
        self.assertEqual(gcase.clarify_request_name("1", 0, "decree", 3),
                         "Уточнение 1-2.txt")

    def test_the_clarify_layer_walks_the_same_steps(self):
        case = _case("decree")
        self.assertEqual(stages.clarify_target(case), "2.1")
        self.assertEqual(stages.clarify_caption(case),
                         "Шаг 2 — уточнение (раунд 2-2)")
        case.set_work_node("2.1", answer="Постановление вынесено", done=True)
        self.assertEqual(stages.clarify_target(case), "2.2")
        self.assertEqual(stages.clarify_caption(case),
                         "Шаг 3 — уточнение (раунд 3-2)")

    def test_the_document_numbers_follow_the_step_numbers(self):
        case = _case("decree")
        # Пин переписан в v91 (решение пользователя `doc_ordinal`): номера
        # ШАГОВ остались сквозными (Шаг 2, Шаг 3, Шаг 5), а суффикс номера
        # документа — его порядковый номер в деле: Шаг 1 (описание ситуации)
        # постановления не печатает, поэтому цепочка идёт с «0001-1».
        self.assertEqual(case.doc_number_for("1"), "")
        self.assertEqual(case.doc_number_for("2.1"), "0001-1")
        self.assertEqual(case.doc_number_for("2.2"), "0001-2")
        self.assertEqual(case.doc_number_for("3"), "0001-4")
        self.assertEqual(steps.caption_by_case(case, "2.1"), "Шаг 2")
        self.assertEqual(steps.caption_by_case(case, "3"), "Шаг 5")

    def test_the_free_index_never_goes_below_the_mode_first(self):
        # Итоговое дело не может получить «0001-1» раньше вынесенных
        # постановлений: свободный номер ищется с первого номера режима.
        self.assertEqual(dl.node_index({"2.1": 2, "2.2": 3}, "3",
                                       plan_size=1, mode="decree"), 4)
        self.assertEqual(dl.node_index({"1": 1, "2.1": 2}, "3",
                                       plan_size=1, mode="review"), 3)

    def test_the_request_heads_speak_the_same_numbering(self):
        case = _case("decree")
        self.assertEqual(
            gcase.node_document_request(case, "2.1", PROSECUTOR)
            .splitlines()[0],
            "ЗАЯВКА НА ПОСТАНОВЛЕНИЕ ПРОКУРОРА (ШАГ 2) — ДОКУМЕНТ")
        self.assertEqual(
            gcase.node_document_request(case, "2.2", PROSECUTOR)
            .splitlines()[0],
            "ЗАЯВКА НА ПОСТАНОВЛЕНИЕ ПРОКУРОРА (ШАГ 3) — ДОКУМЕНТ")
        review = _case("review")
        self.assertIn("(ШАГ 2)",
                      gcase.node_document_request(review, "2.1",
                                                  PROSECUTOR).splitlines()[0])

    def test_the_memory_lines_speak_the_same_numbering(self):
        case = _case("decree")
        _walk(case, 1)
        block = stages.context_block(case, "2.2")
        self.assertIn("ШАГ 2 — О возбуждении уголовного дела (выполнен)",
                      block)
        self.assertIn("как в окне «Постановление по ситуации»", block)

    def test_the_chain_list_is_symmetric(self):
        decree = stages.chain_rows(_case("decree"))
        review = stages.chain_rows(_case("review"))
        self.assertEqual([row["index"] for row in decree], [1, 2, 3, 4])
        self.assertEqual([row["index"] for row in review], [1, 2, 3, 4, 5])
        # Строки цепочки ИИ совпадают дословно: различие режимов — только в
        # первом шаге (описание ситуации / решение по обращению) и в шаге
        # завершения обращения, которого у прокурора нет.
        self.assertEqual([row["row"] for row in decree][1:],
                         [row["row"] for row in review][1:4])
        self.assertEqual(decree[0]["row"], "Шаг 1 — Описание ситуации")
        self.assertEqual(review[0]["row"], "Шаг 1 — Решение по обращению")
        self.assertEqual(review[-1]["row"], "Шаг 5 — Завершение обращения")

    def test_the_close_question_counts_the_same_steps(self):
        case = _case("decree")
        _walk(case, 1)
        self.assertEqual(stages.close_reason(case), "шаги 3, 4 не вынесены")


# --------------------------------------------------------------------------- #
#  Решение `mode_names`: каталог «Документы»
# --------------------------------------------------------------------------- #

class ModeNamesTests(unittest.TestCase):
    """«Постановление по обращению» и «Постановление по ситуации»."""

    def _government(self):
        for org in dmenu.organizations():
            if org["key"] == "government":
                return org
        raise AssertionError("раздела Government нет")

    def test_the_catalog_names_say_what_the_document_is_about(self):
        labels = [doc["label"] for doc in self._government()["documents"]]
        self.assertIn("Постановление по обращению", labels)
        self.assertIn("Постановление по ситуации", labels)
        self.assertIn("Обращение в ОГП", labels)

    def test_the_old_names_are_gone_from_the_catalog(self):
        labels = [doc["label"] for doc in self._government()["documents"]]
        self.assertNotIn("Постановление Прокурора", labels)
        self.assertNotIn("Рассмотреть Обращение", labels)

    def test_the_action_keys_are_untouched(self):
        actions = [doc["action"] for doc in self._government()["documents"]]
        self.assertIn(dmenu.ACTION_REVIEW_APPEAL, actions)
        self.assertIn(dmenu.ACTION_PROSECUTOR_DECREE, actions)
        self.assertEqual(dmenu.ACTION_REVIEW_APPEAL, "review_appeal")
        self.assertEqual(dmenu.ACTION_PROSECUTOR_DECREE, "prosecutor_decree")

    def test_the_tooltips_explain_the_difference(self):
        docs = {doc["action"]: doc for doc in self._government()["documents"]}
        self.assertIn("подаёт сотрудник",
                      docs[dmenu.ACTION_REVIEW_APPEAL]["tooltip"])
        self.assertIn("Прокурор сам описывает ситуацию",
                      docs[dmenu.ACTION_PROSECUTOR_DECREE]["tooltip"])
        self.assertIn("Обращения в этом режиме нет",
                      docs[dmenu.ACTION_PROSECUTOR_DECREE]["tooltip"])

    def test_the_window_titles_follow_the_catalog(self):
        self.assertEqual(modes.text("review", "window_title"),
                         "Документы — Постановление по обращению")
        self.assertEqual(modes.text("decree", "window_title"),
                         "Документы — Постановление по ситуации")

    def test_no_supervision_word_names_a_document(self):
        # Решение пользователя: слово «надзор» определителем функции НЕ
        # служит — сотрудник ОГП/ГП действует не только в рамках надзора.
        for org in dmenu.organizations():
            for doc in org["documents"]:
                with self.subTest(label=doc["label"]):
                    self.assertNotIn("адзор", doc["label"])
        self.assertNotIn("Надзорное постановление", _src("documents_menu.py"))
        self.assertNotIn("Надзорное постановление", _src("gov_modes.py"))


# --------------------------------------------------------------------------- #
#  Поручение пользователя `ib_placeholder`: документ «Постановление по
#  ситуации» в разделе FIB
# --------------------------------------------------------------------------- #

class IbPlaceholderTests(unittest.TestCase):
    """Место в каталоге FIB занято, функции «Постановление IB» пока нет."""

    def _fib_docs(self):
        return dmenu.documents_of("fib")

    def _doc(self, action):
        for doc in self._fib_docs():
            if doc["action"] == action:
                return doc
        raise AssertionError(f"документа {action} нет в разделе FIB")

    def test_the_fib_section_carries_the_situation_document(self):
        self.assertEqual([doc["label"] for doc in self._fib_docs()],
                         ["Постановление ID", "Постановление по ситуации"])
        self.assertEqual(self._doc(dmenu.ACTION_IB_DECREE)["action"],
                         "ib_decree")

    def test_the_action_is_its_own_and_does_not_reuse_the_prosecutor(self):
        # Ключ действия свой: документ FIB НЕ открывает режим прокурора — у IB
        # своё производство (ст. 21.1–21.5 закона «О ФРБ»), свой подписант и
        # свой бланк, они появятся вместе с функцией.
        self.assertNotEqual(dmenu.ACTION_IB_DECREE,
                            dmenu.ACTION_PROSECUTOR_DECREE)
        self.assertNotEqual(dmenu.ACTION_IB_DECREE,
                            dmenu.ACTION_REVIEW_APPEAL)
        actions = [doc["action"] for doc in self._fib_docs()]
        self.assertNotIn(dmenu.ACTION_PROSECUTOR_DECREE, actions)
        self.assertNotIn(dmenu.ACTION_REVIEW_APPEAL, actions)

    def test_the_tooltip_names_the_ib_powers_and_the_analysis(self):
        tooltip = self._doc(dmenu.ACTION_IB_DECREE)["tooltip"]
        for mark in ("Intelligence Branch", "21.1", "21.5",
                     "Федеральном Расследовательском Бюро", "АНАЛИЗ_IB.md",
                     "готовится"):
            with self.subTest(mark=mark):
                self.assertIn(mark, tooltip)

    def test_the_note_says_the_function_is_being_prepared(self):
        note = dmenu.IB_NOTE
        self.assertIn("Функция «Постановление IB» готовится", note)
        self.assertIn("АНАЛИЗ_IB.md", note)
        self.assertIn("21.1", note)
        self.assertIn("своё производство, а не прокурорское", note)
        self.assertGreater(len(note), 200)   # подпись объясняет, а не отшивает

    def test_the_placeholder_branch_shows_the_note_and_no_window(self):
        body = _func("main.py", "_open_document_action")
        branch = body.split("dmenu.ACTION_IB_DECREE:", 1)[1].split("elif", 1)[0]
        self.assertIn("dmenu.IB_NOTE", branch)
        self.assertIn("QMessageBox.information", branch)
        self.assertIn("documents.ib_placeholder", branch)
        self.assertNotIn("_open_postanovlenie_prokurora", branch)
        self.assertNotIn("_open_postanovlenie(", branch)

    def test_no_ib_mode_or_storage_is_added_by_the_placeholder(self):
        self.assertEqual(sorted(modes.PROFILES), ["decree", "review"])
        self.assertFalse(hasattr(modes, "MODE_IB"))
        self.assertNotIn("cases_ib", _src("gov_modes.py"))

    def test_the_department_is_not_bound_yet(self):
        # Ведомство жёстко привязано к разделу только у «Постановление IAD»/
        # «Постановление ID» (решение v81 `two_histories`): у заглушки
        # ведомства нет — его привяжет реализация функции.
        self.assertEqual(self._doc(dmenu.ACTION_IB_DECREE)["department"], "")
        self.assertEqual(
            dmenu.department_for_action("fib", dmenu.ACTION_IB_DECREE), "")
        self.assertEqual(dmenu.department_for_action("fib", dmenu.ACTION_IAD),
                         "FIB")
        self.assertEqual(dmenu.organization_of_department("FIB"), "fib")

    def test_the_catalog_shape_is_untouched(self):
        keys = [org["key"] for org in dmenu.organizations()]
        self.assertEqual(keys, ["lspd", "ems", "sheriff", "government",
                                "weazel", "fib", "guard"])
        self.assertEqual([doc["label"]
                          for doc in dmenu.documents_of("government")],
                         ["Постановление по обращению",
                          "Постановление по ситуации", "Обращение в ОГП"])
        for key in ("ems", "weazel", "guard"):
            self.assertEqual(dmenu.documents_of(key), [])
        self.assertFalse(dmenu.needs_divider("fib"))

    def test_no_supervision_word_names_the_new_document(self):
        # Слово «надзор» определителем функции не служит (решение `mode_names`)
        # — в том числе в новом документе FIB и в его подписи.
        doc = self._doc(dmenu.ACTION_IB_DECREE)
        for text in (doc["label"], doc["tooltip"], dmenu.IB_NOTE):
            with self.subTest(text=text[:24]):
                self.assertNotIn("адзор", text)

    def test_the_release_documents_carry_the_decision(self):
        fixes = (ROOT / "ИСПРАВЛЕНИЯ_v89.md").read_text(encoding="utf-8")
        self.assertIn("ib_placeholder", fixes)
        self.assertIn("Постановление IB", fixes)
        navigation = (REPO / "НАВИГАЦИЯ.md").read_text(encoding="utf-8")
        self.assertIn("ib_placeholder", navigation)


# --------------------------------------------------------------------------- #
#  Решение `window_names`: слова окна
# --------------------------------------------------------------------------- #

class WindowNamesTests(unittest.TestCase):
    """Список «Ситуации», вкладка «Ситуация», «Цепочка шагов»."""

    def test_the_case_words_follow_the_mode(self):
        self.assertEqual(modes.case_ref("decree", 1), "Ситуация №1")
        self.assertEqual(modes.case_ref("review", 1), "Обращение №1")
        self.assertEqual(modes.case_caption("decree", "1"), "Ситуация №1")

    def test_the_list_and_the_button_of_the_decree_mode(self):
        self.assertEqual(modes.text("decree", "cases_window_title"),
                         "Ситуации")
        self.assertEqual(modes.text("decree", "new_case_button"),
                         "Новая ситуация")
        self.assertEqual(modes.text("review", "cases_window_title"),
                         "Обращения")
        self.assertEqual(modes.text("review", "new_case_button"),
                         "Новое обращение")

    def test_the_first_tab_speaks_the_content(self):
        self.assertEqual(modes.text("decree", "tab_case"), "Ситуация")
        self.assertEqual(modes.text("review", "tab_case"), "Обращение")
        self.assertIn('self.tabs.addTab(self._build_appeal_tab(),',
                      _src(UI))
        self.assertIn('modes.text(self.mode, "tab_case")', _src(UI))

    def test_the_input_field_says_paste_the_whole_text(self):
        self.assertEqual(modes.text("decree", "situation_label"),
                         "Описание ситуации (вставить целиком)")
        self.assertEqual(modes.text("review", "situation_label"),
                         "Обращение (вставить целиком)")

    def test_the_notes_of_the_case_list(self):
        self.assertEqual(modes.text("decree", "case_delete_note"),
                         "Удалить выбранную ситуацию из списка дел")
        self.assertEqual(modes.text("review", "case_delete_note"),
                         "Удалить выбранное обращение из списка дел")
        self.assertEqual(modes.text("decree", "case_closed_note"),
                         "Ситуация уже закрыта как отработанная {closed_at}")
        self.assertIn("Ситуаций пока нет", modes.text("decree", "empty_note"))
        self.assertIn("цепочку шагов", modes.text("decree", "empty_note"))

    def test_the_chain_tab_is_named_the_same_in_both_modes(self):
        self.assertIn('self.tabs.addTab(self._build_chain_tab(), '
                      '"Цепочка шагов")', _src(UI))
        self.assertNotIn('"Цепочка этапов")', _src(UI))

    def test_the_first_button_of_the_decree_mode(self):
        self.assertEqual(stages.CHAIN_CAPTION, "Описание ситуации")
        self.assertEqual(stages.first_caption(_case("decree", chains=False)),
                         "Описание ситуации")
        self.assertEqual(stages.first_caption(_case("review", chains=False)),
                         "Шаг 1")

    def test_the_situation_row_is_marked_active(self):
        # Список шагов отмечает строку узла «1» как ту, что ждёт действия
        # прокурора, и даёт ей свою подсказку (постановления по шагу нет).
        body = _code(_method(UI, DIALOG, "_refresh_plan_list"))
        self.assertIn('active = str(row.get("press") or "") in ("clarify", '
                      '"situation")', body)
        self.assertIn('if str(row.get("press") or "") == "situation":', body)
        self.assertIn("прокурор описывает ", body)

    def test_the_status_lines_speak_the_new_names(self):
        source = _src("main.py")
        self.assertIn("Постановление по ситуации", source)
        self.assertIn("Постановление по обращению", source)


# --------------------------------------------------------------------------- #
#  Решение `rename_scope`: диск и служба не переименованы
# --------------------------------------------------------------------------- #

class RenameScopeTests(unittest.TestCase):
    """Папки, имена файлов, узлы и маркеры — прежние."""

    def test_the_service_nodes_are_untouched(self):
        case = _case("decree")
        for kind in ("1", "2.1", "2.2", "2.3", "3"):
            with self.subTest(kind=kind):
                self.assertTrue(hasattr(case, "work_node"))
                self.assertIsInstance(case.work_node(kind), dict)

    def test_the_service_markers_are_untouched(self):
        for filename in ("ogp_stages.py", "gov_case.py", "ogp_chain.py"):
            source = _src(filename)
            for marker in SERVICE_MARKERS:
                if marker in source:
                    with self.subTest(file=filename, marker=marker):
                        self.assertIn(marker, source)
        self.assertIn("===ЦЕПОЧКИ ЭТАПА 2===",
                      _sample("ответ_этап1_цепочки_без_номеров.txt"))

    def test_the_case_folders_on_disk_are_untouched(self):
        self.assertEqual(modes.text("decree", "cases_dir"), "cases_decree")
        self.assertEqual(modes.text("review", "cases_dir"), "cases")
        self.assertEqual(modes.folder_name("decree"),
                         "Постановление по ситуации")
        self.assertEqual(modes.folder_name("review"),
                         "Постановление по обращению")

    def test_the_step_folders_carry_the_step_number(self):
        self.assertEqual(dl.stage_dir_name("2.1", "возбуждение УД",
                                           mode="decree"),
                         "Шаг 2 — возбуждение УД")
        self.assertEqual(dl.stage_dir_name("2.1", "возбуждение УД"),
                         "Шаг 2 — возбуждение УД")

    def test_the_situation_folder_has_no_number(self):
        # Имя папки узла «1» на диске прежнее: выпуск не переименовывает то,
        # что уже лежит у пользователя.
        self.assertEqual(dl.stage_dir_name("1", "принятие", mode="decree"),
                         "Описание ситуации — принятие")
        self.assertNotIn("Шаг 1",
                         dl.stage_dir_name("1", "принятие", mode="decree"))

    def test_the_old_folders_are_still_read(self):
        self.assertEqual(dl.node_of_folder("Шаг 2 — возбуждение УД", "decree"),
                         "2.1")
        self.assertEqual(dl.node_of_folder("Описание ситуации — принятие",
                                           "decree"), "1")
        self.assertEqual(dl.node_of_folder("Этап 2.1 — истребование",
                                           "decree"), "2.1")

    def test_the_file_names_follow_the_document_number(self):
        self.assertEqual(dl.file_stem("0001-2", "2.1", "", mode="decree"),
                         "0001-2 — Шаг 2")
        # Пин переписан в v91 (решение пользователя `doc_ordinal`): имя файла
        # идёт за НОМЕРОМ документа — первый документ цепочки надзорного режима
        # «0001-1», а подпись шага осталась сквозной («Шаг 2»).
        self.assertEqual(gcase.node_stem(_case("decree"), "2.1"),
                         "0001-1 — Шаг 2")

    def test_the_chat_file_names_are_untouched(self):
        # Имя файла в чате — не подпись окна: `rename_scope` его не трогает.
        self.assertIn("Постановление Прокурора",
                      _src("postanovlenie_prokuror_data.py"))


# --------------------------------------------------------------------------- #
#  Промт выпуска
# --------------------------------------------------------------------------- #

class PromptReleaseTests(unittest.TestCase):
    """Выпущен `promt 1.54.txt`; прежние промты не тронуты."""

    def test_the_new_prompt_is_a_copy_with_the_v89_block(self):
        old, new = _prompt("promt 1.53.txt"), _prompt("promt 1.54.txt")
        self.assertIn("Версия промта: 1.54.", new.splitlines()[0])
        cut_old, cut_new = old.rindex(BOUNDARY), new.rindex(BOUNDARY)
        body_old = old[:cut_old].replace("Версия промта: 1.53.",
                                         "Версия промта: 1.54.", 1)
        self.assertEqual(new[:cut_new][:len(body_old.rstrip("\n"))],
                         body_old.rstrip("\n"))
        self.assertIn("ИСПРАВЛЕНИЯ v89", new)
        self.assertLess(new.index("ИСПРАВЛЕНИЯ v89"), cut_new)
        self.assertLess(new.index("ИСПРАВЛЕНИЯ v88"),
                        new.index("ИСПРАВЛЕНИЯ v89"))
        self.assertEqual(new.count(BOUNDARY), old.count(BOUNDARY))

    def test_the_v89_block_names_the_fixes(self):
        new = _flat(_prompt("promt 1.54.txt"))
        block = new[new.index("ИСПРАВЛЕНИЯ v89"):]
        for mark in ("СТРОКУ ШАГА ВНУТРИ БЛОКА ЦЕПОЧЕК КЛИЕНТ ЧИТАЕТ СВОБОДНО",
                     "ЦЕПОЧКА НЕ ПОВТОРЯЕТ ДОКУМЕНТ ШАГА 1",
                     "ДВА ХОДА",
                     "У ОПИСАНИЯ СИТУАЦИИ НЕТ ПРЕДЫДУЩЕГО ШАГА",
                     "КОРОТКОЕ СООБЩЕНИЕ В ЧАТЕ НАЗЫВАЕТ ТОЛЬКО НУЖНЫЙ БЛОК",
                     "НОМЕРА ШАГОВ РЕЖИМА «ПОСТАНОВЛЕНИЕ ПРОКУРОРА» — "
                     "СКВОЗНЫЕ",
                     "НАЗВАНИЯ РЕЖИМОВ И ОКОН"):
            with self.subTest(mark=mark[:40]):
                self.assertIn(mark, block)

    def test_the_v89_block_names_the_new_words(self):
        block = _flat(_prompt("promt 1.54.txt"))
        block = block[block.index("ИСПРАВЛЕНИЯ v89"):]
        for mark in ("Постановление по обращению", "Постановление по ситуации",
                     "Ситуация №1", "Новая ситуация", "Цепочка шагов",
                     "Описание ситуации (вставить целиком)", "0001-2",
                     "2-2", "1-2"):
            with self.subTest(mark=mark):
                self.assertIn(mark, block)

    def test_the_v89_block_keeps_the_service_markers(self):
        new = _prompt("promt 1.54.txt")
        for marker in SERVICE_MARKERS:
            with self.subTest(marker=marker):
                self.assertIn(marker, new)

    def test_previous_prompts_are_untouched(self):
        for name in ("promt 1.52.txt", "promt 1.53.txt"):
            text = _prompt(name)
            self.assertNotIn("ИСПРАВЛЕНИЯ v89", text)
            self.assertNotIn("Версия промта: 1.54.", text)


# --------------------------------------------------------------------------- #
#  Отметки выпуска, документы и архивы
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
        self.assertNotIn("universal-embedded-v88", _src("diagnostics.py"))

    def test_build_scripts(self):
        script = _src("build_nuitka_standalone.ps1")
        self.assertIn('"--file-version=2.48.0.0"', script)
        self.assertIn('"--product-version=2.48.0.0"', script)
        build = _src("СБОРКА_NUITKA.txt")
        self.assertIn("2.48.0.0", build)
        self.assertIn("TestLegalUniversal_v92", build)

    def test_previous_release_stays_frozen(self):
        old = REPO / "TestLegalUniversal_v88" / "config.py"
        if not old.exists():
            self.skipTest("папка прежнего выпуска не найдена рядом")
        self.assertIn('CURRENT_VERSION = "2.44.0"',
                      old.read_text(encoding="utf-8"))
        self.assertIn("universal-embedded-v88",
                      (REPO / "TestLegalUniversal_v88" / "diagnostics.py")
                      .read_text(encoding="utf-8"))

    def test_fixes_document_exists(self):
        path = ROOT / "ИСПРАВЛЕНИЯ_v89.md"
        self.assertTrue(path.exists(), "нет ИСПРАВЛЕНИЯ_v89.md")
        text = path.read_text(encoding="utf-8")
        for mark in ("inside_block_loose", "node_from_record", "gap_flow_back",
                     "drop_duplicate_first", "situation_wording",
                     "clarify_chat_message", "decree_first_rounds",
                     "row_numbered", "mode_names", "window_names",
                     "rename_scope", "promt 1.54.txt", "gov_steps.py",
                     "Шаг 1 — Описание ситуации", "Постановление по ситуации",
                     "Постановление по обращению", "Цепочка шагов"):
            with self.subTest(mark=mark):
                self.assertIn(mark, text)

    def test_the_example_document_is_updated(self):
        path = ROOT / "ПРИМЕР_два_режима.md"
        self.assertTrue(path.exists(), "нет ПРИМЕР_два_режима.md")
        text = path.read_text(encoding="utf-8")
        for mark in ("v89", "Шаг 1 — Описание ситуации", "Ситуация №1",
                     "Постановление по ситуации", "0001-2"):
            with self.subTest(mark=mark):
                self.assertIn(mark, text)

    def test_readme_carries_the_v89_block_first(self):
        text = _src("README.md")
        self.assertIn("**v89**", text)
        self.assertIn("2.48.0", text)
        for mark in ("row_numbered", "mode_names", "window_names",
                     "rename_scope", "gap_flow_back", "inside_block_loose",
                     "promt 1.54.txt", PROGRAM_ARCHIVE, MATERIAL_ARCHIVE,
                     "ИСПРАВЛЕНИЯ_v89.md", "tests/test_v89_feedback.py",
                     "АУДИТ_отвергнутые_решения.md",
                     "Постановление по ситуации"):
            with self.subTest(mark=mark):
                self.assertIn(mark, text)
        # блок нового выпуска — первый, блоки прежних сохранены
        self.assertLess(text.index("**v89**"), text.index("**v88**"))
        self.assertLess(text.index("**v88**"), text.index("**v87**"))
        self.assertRegex(text, r"Ran \d{4} — OK")

    def test_navigation_carries_the_release(self):
        path = REPO / "НАВИГАЦИЯ.md"
        if not path.is_file():
            self.skipTest("нет НАВИГАЦИЯ.md")
        text = path.read_text(encoding="utf-8")
        self.assertIn("### 5.20 Итоги выпуска v89", text)
        self.assertIn("row_numbered", text)
        self.assertIn("Постановление по ситуации", text)

    def test_the_audit_carries_section_27(self):
        path = REPO / "АУДИТ_отвергнутые_решения.md"
        if not path.is_file():
            self.skipTest("нет АУДИТ_отвергнутые_решения.md")
        text = path.read_text(encoding="utf-8")
        self.assertIn("## 27. Решения выпуска v89", text)
        for mark in ("### 27.1 `inside_block_loose`",
                     "### 27.7 `row_numbered`",
                     "### 27.8 `mode_names`",
                     "### 27.11 `ib_placeholder`",
                     "### 27.12 Отклонённые варианты"):
            with self.subTest(mark=mark):
                self.assertIn(mark, text)

    def test_the_request_folder_is_clean(self):
        if not REQUEST.is_dir():
            self.skipTest("папки «Запрос» нет")
        left = sorted(path.name for path in REQUEST.iterdir()
                      if path.name != "README.md")
        self.assertEqual(left, [])
        text = (REQUEST / "README.md").read_text(encoding="utf-8")
        self.assertIn("v89", text)
        self.assertIn("Постановление_89.7z", text)


class AnswerFolderTests(unittest.TestCase):
    """Правило 12: в «Ответ» — ровно два архива выпуска v89."""

    def test_programme_archive_lies_in_the_answer_folder(self):
        archive = ANSWER / PROGRAM_ARCHIVE
        if not archive.is_file():
            self.skipTest("архив выпуска ещё не собран")
        with tarfile.open(archive) as pack:
            names = pack.getnames()
        prefix = "TestLegalUniversal_v92/"
        for required in ("ИСПРАВЛЕНИЯ_v89.md", "README.md", "config.py",
                         "main.py", "gov_case.py", "gov_steps.py",
                         "gov_modes.py", "documents_menu.py", "ogp_stages.py",
                         "doc_layout.py", "tests/test_v89_feedback.py",
                         "tests/samples_v89/обратная_связь.txt",
                         "ПРИМЕР_два_режима.md", "АНАЛИЗ_IB.md"):
            with self.subTest(required=required):
                self.assertIn(prefix + required, names)
        self.assertFalse(any("data/law_base" in name for name in names))
        self.assertFalse(any(name.endswith("__pycache__") for name in names))

    def test_material_archive_carries_the_prompt_and_the_documents(self):
        archive = ANSWER / MATERIAL_ARCHIVE
        if not archive.is_file():
            self.skipTest("общий архив материала ещё не собран")
        with tarfile.open(archive) as pack:
            names = pack.getnames()
        # Пин поднят в v90 (правило 12): архив материала — для ТЕКУЩЕГО
        # выпуска, в v91 это `promt 1.56.txt` и `ИСПРАВЛЕНИЯ_v91.md`.
        for required in ("promt 1.56.txt", "ИСПРАВЛЕНИЯ_v92.md",
                         "НАВИГАЦИЯ.md", "АУДИТ_отвергнутые_решения.md",
                         "ПРИМЕР_два_режима.md", "Рекомендация.txt"):
            with self.subTest(required=required):
                self.assertIn(required, names)
        self.assertFalse(any(name.endswith("main.py") for name in names))

    def test_exactly_two_archives_of_the_release(self):
        if not ANSWER.is_dir():
            self.skipTest("папки «Ответ» нет")
        archives = sorted(path.name for path in ANSWER.iterdir()
                          if path.suffix == ".gz")
        if not archives:
            self.skipTest("архивы выпуска ещё не собраны")
        self.assertEqual(archives, sorted([PROGRAM_ARCHIVE, MATERIAL_ARCHIVE]))


if __name__ == "__main__":
    unittest.main()
