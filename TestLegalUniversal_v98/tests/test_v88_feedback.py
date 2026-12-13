# -*- coding: utf-8 -*-
"""Пины выпуска v88 (2.44.0, `universal-embedded-v88`) — ОДНА цепочка шагов.

Основание — замечание пользователя (запрос v88): «Убрать ненужные осложнения в
модели этапов. Должна быть единая цепочка шагов: окно „Цепочка этапов“
показывает всю последовательность шагов, а не „Этап 1“, „Этап 2.1“, „Этап 3“»,
и два раунда уточнений в чате (10 вопросов, 15 решений):

* `flat_chain` — сквозная нумерация «Шаг N» одна в окне, в папках, в именах
  файлов и в .png; номер документа «0001-N» совпадает с номером шага;
* `ai_named_steps`, `free_doc_type_field` — названия шагов, вид деятельности и
  порядок называет ИИ, клиент печатает дословно;
* `keep_chain_variants` — варианты цепочки с буквами («Цепочка Z») остаются;
* `ai_names_first_step_decree` — в надзорном режиме первый шаг называет ИИ, а
  узел «1» — описание ситуации (номера шага не имеет);
* `clarify_on_step_press`, `one_button`, `in_next_step_round` — раунд
  уточнения открывается ПЕРВЫМ нажатием на кнопку шага, отдельной кнопки
  «Уточнение…» нет;
* `no_round_limit`, `unlimited_with_brake` — потолка раундов нет, стоп-кран
  «Достаточно…» у прокурора остаётся;
* `links_per_page_after_step` — ссылки на страницы .png шага собираются в
  раунде, который открывается следующим шагом;
* `ai_decides_final_step` — последний шаг «Дело» поднимает ИИ строкой
  «ИТОГОВОЕ ДЕЛО: нужно»;
* `auto_form` — после «Сведений достаточно» клиент сам отправляет заявку
  постановления шага;
* `no_legacy_cases` — дела прежних выпусков не переносим, но клиент читает
  прежние папки и не падает;
* `one_round_before_and_after` — хранение метки раунда прежнее («2.1-2»),
  печать — плоская («2-2» / «1-2»).

Проверки источников — текстовые (`ast.parse` + поиск по тексту), поведенческие
— по чистым функциям `gov_steps`, `gov_case`, `ogp_stages`, `doc_layout`,
`dossier` и `postanovlenie_data`.
"""
import ast
import pathlib
import re
import tarfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
REPO = ROOT.parent
PROMPTS = REPO / "Для новой версии" / "Текущий промт"
ANSWER = REPO / "Ответ"
REQUEST = REPO / "Запрос"

import config  # noqa: E402
import doc_layout as dl  # noqa: E402
import dossier  # noqa: E402
import gov_case as gcase  # noqa: E402
import gov_modes as gmodes  # noqa: E402
import gov_steps as steps  # noqa: E402
import ogp_chain as chain  # noqa: E402
import ogp_stages as stages  # noqa: E402
import postanovlenie_data as pdata  # noqa: E402

PROSECUTOR = "Jonathan Raine"
SUBJECT = "Donald Mythic"
ROUND_LINK = "https://youtu.be/88HVoEYULf8"
PAGE_LINK = "https://forum.ls/t/2188"

PROGRAM_ARCHIVE = "TestLegalUniversal_v92_полная_версия.tar.gz"
MATERIAL_ARCHIVE = "Документы_выпуска_v92.tar.gz"
BOUNDARY = "Далее правила проекта и нормативная база:"

#: Цепочка из трёх шагов по существу — та же в обоих режимах.
CHAINS = [{"letter": "Z", "title": "Полное уголовное преследование",
           "steps": [{"n": 1, "title": "О возбуждении уголовного дела"},
                     {"n": 2, "title": "Об истребовании видеофиксации"},
                     {"n": 3, "title": "О передаче дела в суд"}]}]

#: Служебные маркеры ответа ИИ: промт задаёт их дословно, в v88 они НЕ
#: переименованы (решение «перенумерация служебных маркеров» отклонена).
SERVICE_MARKERS = ("===ЦЕПОЧКИ ЭТАПА 2===", "===КОНЕЦ ЦЕПОЧЕК===",
                   "===ПЛАН ЭТАПА 2===", "===КОНЕЦ ПЛАНА===",
                   "===УТОЧНЕНИЕ ЭТАПА===", "===КОНЕЦ УТОЧНЕНИЯ===")


def _src(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def _flat(text: str) -> str:
    """Текст с одним пробелом вместо переводов строк (промт переносит строки)."""
    return re.sub(r"\s+", " ", text)


def _code(source: str) -> str:
    """Текст без строк-комментариев: пин смотрит на код, а не на заметки."""
    return "\n".join(line for line in source.splitlines()
                     if not line.strip().startswith("#"))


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


def _case(mode: str) -> gcase.GovCase:
    """Дело режима `mode` с цепочкой из трёх шагов по существу."""
    decree = mode == "decree"
    case = gcase.GovCase(
        number="1",
        appeal_raw=("Ситуация, установленная прокурором самостоятельно: "
                    "07.12.2026 в 16:00 выявлен факт нарушения "
                    "законодательства сотрудником LSPD." if decree else
                    "ОБРАЩЕНИЕ от Levi Killas: прошу провести проверку в "
                    "отношении сотрудника LSPD Donald Mythic (ОПЗ № 1000) по "
                    "факту нарушения законодательства 07.12.2026 в 16:00."))
    case.mode = gmodes.MODE_DECREE if decree else gmodes.MODE_REVIEW
    case.numbering = dl.NEW_NUMBERING
    case.doc_base = "0001"
    case.adaptive = True
    case.apply_chains(CHAINS)
    if decree:
        case.intake_fields = {"subject_name": SUBJECT,
                              "subject_department": "LSPD",
                              "subject_id": "1000",
                              "situation_date": "07.12.2026 в 16:00"}
    else:
        case.outcome = stages.STATE_ACCEPT
        case.intake_fields = {"applicant_name": "Levi Killas",
                              "subject_name": SUBJECT,
                              "appeal_date": "06.12.2026"}
    return case


def _answered(mode: str) -> gcase.GovCase:
    """Дело с двумя отвеченными раундами и ссылкой на страницу .png."""
    case = _case(mode)
    case.apply_clarify_answer("1", "Не хватает даты и времени события")
    case.set_clarify_answers("1", [
        {"n": 1, "question": "Дата и время события?", "chosen": [],
         "own": "07.12.2026 в 16:00", "text": ""}])
    case.set_work_node("2.1", answer="Постановление шага вынесено",
                       input="Стало известно по шагу 1", done=True)
    case.apply_clarify_answer("2.1", "Сведений недостаточно")
    case.set_clarify_answers("2.1", [
        {"n": 1, "question": "Кто присутствовал при нарушении?",
         "chosen": ["Адвокат"], "own": "", "text": ""},
        {"n": 2, "question": "Есть ли видеозапись?", "chosen": [],
         "own": f"Да, {ROUND_LINK}", "text": ""}])
    case.set_work_node("2.2", answer="Постановление шага вынесено",
                       input="Стало известно по шагу 2", done=True)
    case.set_dossier_links(asked="08.12.2026 14:00",
                           answered="08.12.2026 14:05",
                           lines=[f"О возбуждении уголовного дела — 1 "
                                  f"страница: {PAGE_LINK}"],
                           links=[PAGE_LINK])
    return case


# --------------------------------------------------------------------------- #
#  Решение `flat_chain`: сквозная нумерация шагов
# --------------------------------------------------------------------------- #

class FlatNumberingTests(unittest.TestCase):
    """«Шаг N» — одна нумерация на оба режима (решение `flat_chain`)."""

    def test_the_review_order_is_intake_chain_close_dossier(self):
        # Шаг 1 — решение по обращению, шаги 2…4 — цепочка ИИ, шаг 5 —
        # завершение обращения, шаг 6 — «Дело».
        self.assertEqual(
            [steps.number("review", kind, 3)
             for kind in ("1", "2.1", "2.2", "2.3", "3", steps.DOSSIER_KIND)],
            [1, 2, 3, 4, 5, 6])

    def test_the_decree_order_is_chain_and_dossier(self):
        # В режиме прокурора шага принятия обращения и шага его завершения
        # нет: узел «1» — описание ситуации, узел «3» — «Дело».
        # Пин переписан в v89 (решение пользователя `row_numbered`): узел
        # «1» режима прокурора — «Шаг 1 — Описание ситуации», поэтому цепочка
        # ИИ идёт Шагами 2…N+1, а «Дело» — Шаг N+2.
        self.assertEqual(steps.number("decree", "1", 3), 1)
        self.assertEqual(
            [steps.number("decree", kind, 3)
             for kind in ("2.1", "2.2", "2.3", "3", steps.DOSSIER_KIND)],
            [2, 3, 4, 5, 5])

    def test_the_caption_is_the_flat_step(self):
        self.assertEqual(steps.caption("review", "2.1", 3), "Шаг 2")
        # Пин переписан в v89 (решение пользователя `row_numbered`): узел
        # «1» режима прокурора — «Шаг 1 — Описание ситуации», поэтому цепочка
        # ИИ идёт Шагами 2…N+1, а «Дело» — Шаг N+2.
        self.assertEqual(steps.caption("decree", "2.1", 3), "Шаг 2")
        self.assertEqual(steps.caption("review", "3", 3), "Шаг 5")
        self.assertEqual(steps.caption("review", steps.DOSSIER_KIND, 3),
                         "Шаг 6")
        self.assertEqual(steps.caption("decree", steps.DOSSIER_KIND, 3),
                         "Шаг 5")
        # v89 (`row_numbered`): узел «1» режима прокурора — Шаг 1.
        self.assertEqual(steps.caption("decree", "1", 3), "Шаг 1")

    def test_the_cases_of_the_step_word(self):
        self.assertEqual(steps.caption_of(2), "Шаг 2")
        self.assertEqual(steps.caption_genitive_of(2), "Шага 2")
        self.assertEqual(steps.caption_dative_of(2), "Шагу 2")

    def test_the_kind_is_found_by_the_flat_number(self):
        self.assertEqual(
            [steps.kind_of("review", index, 3) for index in range(1, 7)],
            ["1", "2.1", "2.2", "2.3", "3", steps.DOSSIER_KIND])
        # Пин переписан в v89 (`row_numbered`): перевод один на оба режима —
        # «Шаг 1» — узел «1», «Шаг 2» — узел «2.1», «Шаг 5» — узел «3» («Дело»).
        self.assertEqual(
            [steps.kind_of("decree", index, 3) for index in range(1, 6)],
            ["1", "2.1", "2.2", "2.3", "3"])
        # Номера 0 узел не имеет; номер за пределами цепочки приводит к
        # последнему служебному узлу (чтение материала с диском терпимо к
        # лишнему номеру).
        self.assertEqual(steps.kind_of("review", 0, 3), "")
        self.assertEqual(steps.kind_of("decree", 9, 3), "3")

    def test_the_service_numbers_of_the_mode(self):
        self.assertEqual(steps.dossier_number("review", 3), 6)
        # Пин переписан в v89 (решение пользователя `row_numbered`): узел
        # «1» режима прокурора — «Шаг 1 — Описание ситуации», поэтому цепочка
        # ИИ идёт Шагами 2…N+1, а «Дело» — Шаг N+2.
        self.assertEqual(steps.dossier_number("decree", 3), 5)
        self.assertEqual(steps.close_number("review", 3), 5)
        # В режиме прокурора узел «3» — это последний шаг «Дело», поэтому
        # отдельного шага завершения обращения у него нет.
        self.assertEqual(steps.close_number("decree", 3), 5)
        self.assertEqual(steps.last_step_number("review", 3), 4)
        # v89 (`row_numbered`): правило одно на оба режима — цепочка из N шагов
        # даёт Шаги 2…N+1.
        self.assertEqual(steps.last_step_number("decree", 3), 4)

    def test_the_case_gives_the_number_without_the_mode_argument(self):
        # Пин переписан в v89 (`row_numbered`): узел «2.1» — Шаг 2 в обоих
        # режимах.
        for mode, expected in (("review", 2), ("decree", 2)):
            case = _case(mode)
            with self.subTest(mode=mode):
                self.assertEqual(steps.number_by_case(case, "2.1"), expected)
                self.assertEqual(steps.caption_by_case(case, "2.1"),
                                 f"Шаг {expected}")
                self.assertEqual(steps.plan_size(case), 3)
                self.assertEqual(steps.case_plan_size(case), 3)
                self.assertEqual(steps.mode_of(case), mode)

    def test_the_window_list_is_one_flat_chain(self):
        for mode, expected in (("review", [
                "Шаг 1 — Решение по обращению",
                "Шаг 2 — О возбуждении уголовного дела",
                "Шаг 3 — Об истребовании видеофиксации",
                "Шаг 4 — О передаче дела в суд",
                "Шаг 5 — Завершение обращения"]),
                               ("decree", [
                # Пин переписан в v89 (`row_numbered`): строка узла «1» видна
                # в списке, как «Шаг 1» виден в рассмотрении обращения.
                "Шаг 1 — Описание ситуации",
                "Шаг 2 — О возбуждении уголовного дела",
                "Шаг 3 — Об истребовании видеофиксации",
                "Шаг 4 — О передаче дела в суд"])):
            case = _case(mode)
            with self.subTest(mode=mode):
                rows = stages.chain_rows(case)
                self.assertEqual([row["row"] for row in rows], expected)
                self.assertEqual([row["index"] for row in rows],
                                 list(range(1, len(expected) + 1)))
                for row in rows:
                    self.assertNotRegex(row["row"], r"[Ээ]тап|[Пп]одэтап")

    def test_the_dossier_row_appears_when_the_ai_raises_it(self):
        # Решение `ai_decides_final_step`: строка последнего шага «Дело»
        # появляется, когда ИИ поднял его строкой «ИТОГОВОЕ ДЕЛО: нужно» в
        # ответе последнего шага по существу (или дело уже напечатано).
        case = _case("review")
        self.assertNotIn(steps.DOSSIER_KIND,
                         [row["kind"] for row in stages.chain_rows(case)])
        case.set_work_node("3", answer="ИТОГОВОЕ решение по обращению.\n"
                                       "ИТОГОВОЕ ДЕЛО: нужно", done=True)
        rows = stages.chain_rows(case)
        self.assertEqual(rows[-1]["kind"], steps.DOSSIER_KIND)
        self.assertEqual(rows[-1]["row"], "Шаг 6 — Дело")
        self.assertEqual(rows[-1]["index"], 6)
        self.assertEqual(rows[-1]["press"], "dossier")

    def test_the_badge_counts_flat_steps(self):
        self.assertEqual(stages.overall_badge(_answered("review")),
                         "Шаг 4 из 5 (адаптивная цепочка) · уточнение 4-2")
        # Пин переписан в v89 (`row_numbered`): шагов до «Дела» в режиме
        # прокурора четыре — «Шаг 1» (описание ситуации) и цепочка ИИ из трёх.
        self.assertEqual(stages.overall_badge(_answered("decree")),
                         "Шаг 4 из 4 (адаптивная цепочка) · уточнение 4-2")

    def test_the_main_button_is_named_by_the_next_step(self):
        self.assertEqual(stages.node_caption(_answered("review")), "Шаг 4")
        # Пин переписан в v89 (решение пользователя `row_numbered`): узел
        # «1» режима прокурора — «Шаг 1 — Описание ситуации», поэтому цепочка
        # ИИ идёт Шагами 2…N+1, а «Дело» — Шаг N+2.
        self.assertEqual(stages.node_caption(_answered("decree")), "Шаг 4")

    def test_the_document_number_matches_the_step_number(self):
        # «0001-N»: N — сквозной номер шага (правило v66 сохранено).
        self.assertEqual(gcase.node_doc_number(_case("review"), "2.2"),
                         "0001-3")
        # Пин переписан в v89 (`row_numbered`): номер документа совпадает со
        # сквозным номером шага, а он в режиме прокурора сдвинулся на единицу.
        # Пин переписан в v91 (решение пользователя `doc_ordinal`): в
        # рассмотрении обращения номер документа и номер шага по-прежнему одно
        # число, а в постановлении по ситуации суффикс — порядковый номер
        # документа (Шаг 1 постановления не печатает): Шаг 3 — «0001-2»,
        # Шаг 5 — «0001-4».
        self.assertEqual(gcase.node_doc_number(_case("decree"), "2.2"),
                         "0001-2")
        self.assertEqual(gcase.node_doc_number(_case("review"), "3"), "0001-5")
        self.assertEqual(gcase.node_doc_number(_case("decree"), "3"), "0001-4")


class StepWordingsTests(unittest.TestCase):
    """Подписи шага: название от ИИ, вид деятельности, папка, раздел окна."""

    def test_the_row_label_carries_the_ai_title_verbatim(self):
        case = _case("review")
        self.assertEqual(steps.row_label(case, "2.1"),
                         "Шаг 2 — О возбуждении уголовного дела")
        self.assertEqual(steps.step_title(case, "2.1"),
                         "О возбуждении уголовного дела")

    def test_the_free_doc_type_field_replaces_the_short_kind(self):
        # Решение `free_doc_type_field`: вид документа — свободный текст ИИ, а
        # не словарь клиента; словарь `ogp_chain.STEP_KINDS` — запасной путь.
        case = _case("review")
        case.set_work_node("3", doc_type="О прекращении производства по "
                                         "обращению в связи с отзывом")
        self.assertEqual(steps.node_doc_type(case, "3"),
                         "О прекращении производства по обращению в связи с "
                         "отзывом")
        self.assertEqual(steps.step_title(case, "3"),
                         "О прекращении производства по обращению в связи с "
                         "отзывом")
        intake = _case("review")
        intake.intake_doc_type = "О принятии обращения к собственному " \
                                 "производству"
        self.assertEqual(steps.step_title(intake, "1"),
                         "О принятии обращения к собственному производству")
        # Названия шагов цепочки — дословно из плана ИИ.
        self.assertEqual(steps.step_title(case, "2.2"),
                         "Об истребовании видеофиксации")

    def test_the_fallback_kind_is_kept_for_the_folder_name(self):
        case = _case("review")
        self.assertEqual(steps.folder_word(case, "2.1"), "возбуждение УД")
        self.assertTrue(chain.STEP_KINDS, "список видов шагов удалён")

    def test_the_activity_line_is_the_ai_wording(self):
        case = _case("review")
        case.work_chains[0]["steps"][0]["activity"] = \
            "надзор за соблюдением законов"
        self.assertEqual(steps.step_activity(case, "2.1"),
                         "надзор за соблюдением законов")
        self.assertEqual(steps.activity_line(case, "2.1"),
                         "Вид деятельности: надзор за соблюдением законов")
        # Вид деятельности — свободный текст ИИ: словаря клиента на него нет.
        self.assertEqual(steps.activity_line(_case("review"), "2.2"), "")

    def test_the_section_titles_speak_steps(self):
        # Заголовки разделов вкладки «Цепочка этапов» (v88): шаг, а не этап.
        self.assertEqual(steps.section_title("review", "intake"),
                         "Шаг 1. Решение по обращению")
        self.assertEqual(steps.section_title("review", "measure"),
                         "Цепочка шагов по существу")
        self.assertEqual(steps.section_title("review", "close"),
                         "Предпоследний шаг. Завершение обращения")
        self.assertEqual(steps.section_title("review", steps.DOSSIER_KIND),
                         "Последний шаг. Дело")
        self.assertEqual(steps.section_title("decree", "measure"),
                         "Цепочка шагов по существу")
        self.assertEqual(steps.section_title("decree", "intake"), "")
        self.assertEqual(steps.section_title("decree", "close"), "")
        # Пин переписан в v89 (`row_numbered`): раздел узла «1» режима
        # прокурора несёт номер шага, как раздел «Шаг 1. Решение по обращению».
        self.assertEqual(steps.section_title("decree", "1"),
                         "Шаг 1. " + steps.SITUATION_WORD)

    def test_the_window_sections_use_the_flat_titles(self):
        ui = _src("postanovlenie_prokuror_ui.py")
        for kind in ("intake", "measure", "close"):
            self.assertIn(f'steps.section_title(self.mode, "{kind}")', ui)
        self.assertNotIn("modes.stage_title(self.mode,", ui)
        # Подсказки списка шагов и адаптации не говорят «подэтап» и «этап 2».
        self.assertIn("Шаги активной цепочки. Шаги идут строго по порядку", ui)
        self.assertIn("остаток адаптивной цепочки шагов", ui)
        self.assertNotIn("Подэтапы активной цепочки", ui)

    def test_the_step_hints_name_the_flat_step(self):
        case = _case("review")
        state = stages.node_state(case, "2.1")
        self.assertIn("«Шаг 2»: введите, что стало известно, и нажмите "
                      "«Шаг 2»", state["hint"])
        self.assertIn("первое нажатие откроет раунд уточнения", state["hint"])
        blocked = stages.node_state(case, "2.2")["hint"]
        self.assertEqual(blocked, "Сначала пройдите «Шаг 2»: шаги идут строго "
                                  "по порядку.")

    def test_the_save_caption_names_the_flat_step(self):
        self.assertEqual(stages.save_caption_for(_case("review"), "2.1"),
                         "Сформировать постановление для Шага 2")
        # Пин переписан в v89 (решение пользователя `row_numbered`): узел
        # «1» режима прокурора — «Шаг 1 — Описание ситуации», поэтому цепочка
        # ИИ идёт Шагами 2…N+1, а «Дело» — Шаг N+2.
        self.assertEqual(stages.save_caption_for(_case("decree"), "2.1"),
                         "Сформировать постановление для Шага 2")
        self.assertEqual(stages.save_caption_for(_case("review"), "3"),
                         "Сформировать постановление для Шага 5")


class DecreeFirstStepTests(unittest.TestCase):
    """`ai_names_first_step_decree`: первый шаг надзорного режима называет ИИ."""

    def test_the_situation_node_is_the_first_step(self):
        # Пин переписан в v89 (решение пользователя `row_numbered`): узел «1»
        # режима прокурора получил сквозной номер — «Шаг 1 — Описание
        # ситуации». Решение v88 `ai_names_first_step_decree` действует в
        # части содержания: первый шаг ЦЕПОЧКИ ПО СУЩЕСТВУ по-прежнему
        # называет ИИ, а постановление по Шагу 1 не печатается.
        case = _case("decree")
        self.assertEqual(steps.number_by_case(case, "1"), 1)
        self.assertEqual(steps.caption_by_case(case, "1"), "Шаг 1")
        self.assertEqual(steps.row_label(case, "1"),
                         "Шаг 1 — " + steps.SITUATION_WORD)
        self.assertEqual(stages.shown_kind(case, "1"), "Шаг 1")
        self.assertEqual(steps.section_title("decree", "1"),
                         "Шаг 1. Описание ситуации")
        rows = [row["kind"] for row in stages.chain_rows(case)]
        self.assertEqual(rows[:1], ["1"])
        self.assertEqual(stages.chain_rows(case)[0]["press"], "situation")

    def test_the_intake_request_of_the_mode(self):
        self.assertEqual(
            gcase.intake_request(_case("review"), PROSECUTOR, "review")
            .splitlines()[0],
            "ЗАЯВКА НА ПРОВЕРКУ ОБРАЩЕНИЯ (ШАГ 1)")
        self.assertEqual(
            gcase.intake_request(_case("decree"), PROSECUTOR, "decree")
            .splitlines()[0],
            "ЗАЯВКА НА ПРОВЕРКУ ПОЛНОТЫ ОПИСАНИЯ СИТУАЦИИ (надзорная "
            "деятельность, раунд 1)")

    def test_the_chain_request_asks_the_ai_to_name_the_first_step(self):
        decree = gcase.intake_request(_case("decree"), PROSECUTOR, "decree")
        self.assertIn("ПЕРВЫЙ ШАГ — ПРОВЕРКА ПОЛНОТЫ ОПИСАНИЯ", decree)
        review = gcase.intake_request(_case("review"), PROSECUTOR, "review")
        self.assertIn("от одного до десяти шагов", review)
        self.assertIn("1. <Название постановления>", review)
        # Подсказка окна собрана из двух строк источника — сверяем обе части.
        ui = _src("postanovlenie_prokuror_ui.py")
        self.assertIn("назовёт цепочку шагов, включая ", ui)
        self.assertIn("первый шаг (решение `ai_names_first_step_decree`)", ui)

    def test_the_situation_round_is_named_by_the_mode(self):
        case = _case("decree")
        self.assertEqual(gcase.intake_clarify_label(case, "decree"),
                         "Описание ситуации-Уточнение")
        self.assertEqual(
            gcase.intake_clarify_request(case, "decree", PROSECUTOR)
            .splitlines()[0],
            "ЗАЯВКА НА УТОЧНЕНИЕ ОПИСАНИЯ СИТУАЦИИ — ВОПРОСЫ ПРОКУРОРУ ПЕРЕД "
            "ПЕРВЫМ ПОСТАНОВЛЕНИЕМ")
        review = _case("review")
        self.assertEqual(gcase.intake_clarify_label(review, "review"),
                         "Шаг 1-Уточнение")
        self.assertEqual(
            gcase.intake_clarify_request(review, "review", PROSECUTOR)
            .splitlines()[0],
            "ЗАЯВКА НА УТОЧНЕНИЕ ШАГА 1 — ВОПРОСЫ ПРОКУРОРУ ПЕРЕД ПЕРВЫМ "
            "ПОСТАНОВЛЕНИЕМ")

    def test_the_answer_line_of_the_situation_round(self):
        # Пин переписан в v89 (`row_numbered`): узел «1» режима прокурора —
        # Шаг 1, поэтому строка памяти дела говорит «уточнение шага 1», как в
        # рассмотрении обращения.
        lines = _answered("decree").prosecutor_answer_lines()
        self.assertEqual(lines[0],
                         "Ответ прокурора (уточнение шага 1, "
                         "раунд 1-2, вопрос 1): 07.12.2026 в 16:00")
        self.assertEqual(lines[1], "Ответ прокурора (уточнение шага 2, "
                                   "раунд 2-2, вопрос 1): Адвокат")


# --------------------------------------------------------------------------- #
#  Раунд уточнения: одно нажатие, один блок вопросов, лимита нет
# --------------------------------------------------------------------------- #

class ClarifyRoundTests(unittest.TestCase):
    """`clarify_on_step_press`, `one_button`, `in_next_step_round`."""

    def test_the_round_of_the_next_step_is_open(self):
        case = _answered("review")
        self.assertEqual(stages.clarify_target(case), "2.3")
        self.assertFalse(stages.clarify_ready(case, "2.1"))
        self.assertTrue(stages.clarify_ready(case, "2.3"))

    def test_the_round_caption_and_the_hint_speak_the_flat_step(self):
        self.assertEqual(stages.clarify_caption(_answered("review")),
                         "Шаг 4 — уточнение (раунд 4-2)")
        # Пин переписан в v89 (решение пользователя `row_numbered`): узел
        # «1» режима прокурора — «Шаг 1 — Описание ситуации», поэтому цепочка
        # ИИ идёт Шагами 2…N+1, а «Дело» — Шаг N+2.
        self.assertEqual(stages.clarify_caption(_answered("decree")),
                         "Шаг 4 — уточнение (раунд 4-2)")
        hint = stages.clarify_hint(_answered("review"))
        self.assertTrue(hint.startswith("Раунд 4-2 перед «Шаг 4 — О передаче "
                                        "дела в суд»"), hint)
        self.assertIn("одним блоком", hint)
        self.assertIn("порядок цепочки шагов продолжится", hint)

    def test_the_request_has_one_block_of_questions(self):
        text = gcase.clarify_request(_answered("review"), "2.3", PROSECUTOR)
        self.assertEqual(text.splitlines()[0],
                         "ЗАЯВКА НА УТОЧНЕНИЕ ШАГА 4 — ВОПРОСЫ ПРОКУРОРУ "
                         "(раунд 4-2)")
        self.assertIn("ЧТО ДАЛ ПРЕДЫДУЩИЙ ШАГ", text)
        self.assertIn("ЧЕГО НЕ ХВАТАЕТ ДЛЯ ШАГА 4 И ДАЛЬНЕЙШИХ ШАГОВ:", text)
        self.assertIn("Документ в этом ответе НЕ нужен: постановление этого "
                      "шага ещё не вынесено — раунд идёт ПЕРЕД ним", text)
        self.assertEqual(text.count("===УТОЧНЕНИЕ ЭТАПА==="), 1)

    def test_the_round_label_is_stored_by_the_node_and_printed_flat(self):
        # Решение `one_round_before_and_after`: хранение прежнее, печать —
        # плоская.
        case = _answered("review")
        self.assertEqual([str(row.get("label")) for row in
                          stages.clarify_rounds(case, "2.1")], ["2.1-2"])
        self.assertEqual(steps.round_label("review", "2.1", 1, 3), "2-3")
        # Пин переписан в v89 (`row_numbered`): метка раунда одна на оба
        # режима — узел «1» даёт «1-2», узел «2.1» даёт «2-2».
        self.assertEqual(steps.round_label("decree", "2.1", 1, 3), "2-3")
        self.assertEqual(steps.round_label("decree", "1", 0, 3), "1-2")
        self.assertEqual(steps.round_label("decree", "1", 1, 3), "1-3")
        self.assertEqual(steps.shown_round_label("2.1-2", "review", 3), "2-2")
        self.assertEqual(steps.shown_round_label("2.1-2", "decree", 3), "2-2")
        self.assertEqual(stages.shown_clarify_label(case, "2.1-2"), "2-2")

    def test_the_round_file_names_are_flat(self):
        self.assertEqual(gcase.clarify_request_name("2.1", 1, "review", 3),
                         "Уточнение 2-3.txt")
        # Пин переписан в v89 (`row_numbered`): имена файлов раунда — в той же
        # плоской нумерации, что и в рассмотрении обращения.
        self.assertEqual(gcase.clarify_request_name("2.1", 1, "decree", 3),
                         "Уточнение 2-3.txt")
        self.assertEqual(gcase.clarify_request_name("2.3", 0, "decree", 3),
                         "Уточнение 4-2.txt")
        self.assertEqual(gcase.intake_clarify_request_name(
            _case("review"), "review"), "Шаг 1-Уточнение.txt")
        self.assertEqual(gcase.intake_clarify_request_name(
            _case("decree"), "decree"), "Описание ситуации-Уточнение.txt")

    def test_there_is_no_round_limit_but_the_brake_stays(self):
        # Решения `no_round_limit` и `unlimited_with_brake`.
        self.assertEqual(stages.CLARIFY_MAX, 0)
        self.assertEqual(stages.CLARIFY_ENOUGH,
                         "Достаточно — действовать по имеющейся информации")
        self.assertEqual(
            stages.clarify_limit_text(2),
            "пройдено раундов: 2 — лимита нет, вопросы идут, пока сведений "
            "действительно достаточно")
        code = _code(_src("ogp_stages.py"))
        self.assertNotIn("len(rounds) >= CLARIFY_MAX", code)
        self.assertIn("Пропустить уточнение",
                      _src("postanovlenie_prokuror_ui.py"))

    def test_the_step_button_is_one(self):
        # Решение `one_button`: отдельной кнопки «Уточнение…» в строке шага
        # нет — раунд открывает первое нажатие на кнопку шага.
        ui = _src("postanovlenie_prokuror_ui.py")
        self.assertNotIn('QPushButton("Уточнение…")', ui)
        self.assertIn("`clarify_on_step_press` и `one_button`", ui)
        self.assertIn("Первое нажатие на «", ui)
        rows = {row["kind"]: row for row in stages.chain_rows(_answered("review"))}
        # Шаг с открытым раундом — «2.3»: первое нажатие открывает уточнение.
        self.assertEqual(rows["2.3"]["press"], "clarify")
        # Пройденный шаг печатает документ, последний — собирает «Дело».
        self.assertEqual(rows["2.1"]["press"], "form")
        self.assertEqual(rows[steps.DOSSIER_KIND]["press"], "dossier")

    def test_the_links_of_the_step_pages_are_asked_in_the_next_round(self):
        # Решение `links_per_page_after_step`: строки страниц .png шага
        # собираются в раунде, открытом следующим шагом. Раздел печатается,
        # когда страницы .png уже лежат в папке дела.
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            for folder, number, title, count in (
                    ("Шаг 2 — возбуждение УД", "0001-2",
                     "О возбуждении уголовного дела", 2),
                    ("Шаг 3 — видеофиксация", "0001-3",
                     "Об истребовании видеофиксации", 1)):
                stage = root / "Обращение" / "0001" / folder
                stage.mkdir(parents=True)
                for page in range(1, count + 1):
                    (stage / dl.page_name(f"{number} — {folder.split(' — ')[1]}"
                                          .replace(folder.split(" — ")[1],
                                                   "Шаг " + folder[4]), page)
                     ).write_bytes(b"")
                (stage / "ИИ-документ.txt").write_text(
                    f"ПОСТАНОВЛЕНИЕ № {number}\n{title}\n", encoding="utf-8")
            case = _answered("review")
            rows = gcase.step_link_rows(root, case, "2.3")
            # Пин переписан в v91 (`link_and_fix`): метка страницы несёт номер
            # постановления — строки раунда не дублируются у постановлений с
            # одинаковым названием.
            self.assertEqual([row["label"] for row in rows],
                             ["Об истребовании видеофиксации № 0001-3 — "
                              "1 страница"])
            self.assertEqual([row["number"] for row in rows], ["0001-3"])
        source = _code(_func("gov_case.py", "clarify_request"))
        self.assertIn("ССЫЛКИ НА ПОСТАНОВЛЕНИЕ", source)
        self.assertIn("step_link_rows(case_png_root(case), case, kind)", source)
        rows = _answered("review").prosecutor_answer_rows()
        link_rows = [row for row in rows if row.get("links")]
        self.assertTrue(link_rows)
        self.assertEqual({row["node"] for row in link_rows},
                         {steps.DOSSIER_KIND})
        self.assertEqual({row["label"] for row in link_rows}, {""})

    def test_the_memory_section_is_one_for_the_whole_case(self):
        summary = stages.clarify_summary(_answered("review"), "2.1")
        self.assertIn("УТОЧНЕНИЯ ШАГОВ (вопрос — ответ прокурора):", summary)
        self.assertIn("уточнение шага 2 · раунд 1 · 2-2", summary)
        lines = stages.clarify_context_lines(_answered("review"))
        self.assertEqual(sum(1 for line in lines
                             if line.startswith("УТОЧНЕНИЯ ШАГОВ")), 1)
        decree = stages.clarify_context_lines(_answered("decree"))
        self.assertIn("УТОЧНЕНИЯ ПРОВЕРКИ СИТУАЦИИ (вопрос — ответ "
                      "прокурора):", decree[0])
        self.assertEqual(sum(1 for line in decree
                             if line.startswith("УТОЧНЕНИЯ ШАГОВ")), 1)

    def test_the_auto_form_sends_the_document_itself(self):
        # Решение `auto_form`: после «Сведений достаточно» клиент сам
        # отправляет заявку постановления шага.
        main = _src("main.py")
        self.assertIn("`auto_form`", main)
        self.assertIn("self._auto_document_request(", main)
        self.assertIn("заявка постановления", main)


# --------------------------------------------------------------------------- #
#  Последний шаг и закрытие дела
# --------------------------------------------------------------------------- #

class FinalStepTests(unittest.TestCase):
    """`ai_decides_final_step`: «Дело» — последний шаг цепочки."""

    def test_the_dossier_step_is_the_last_one(self):
        case = _answered("review")
        case.set_work_node("3", answer="ИТОГОВОЕ решение по обращению.\n"
                                       "ИТОГОВОЕ ДЕЛО: нужно", done=True)
        self.assertTrue(stages.dossier_step(case))
        self.assertEqual(steps.number_by_case(case, steps.DOSSIER_KIND), 6)
        self.assertEqual(stages.dossier_caption(case), "Шаг 6 — Дело")
        decree = _answered("decree")
        decree.set_work_node("2.3", answer="Постановление вынесено.\n"
                                           "ИТОГОВОЕ ДЕЛО: нужно", done=True)
        # Пин переписан в v89 (решение пользователя `row_numbered`): узел
        # «1» режима прокурора — «Шаг 1 — Описание ситуации», поэтому цепочка
        # ИИ идёт Шагами 2…N+1, а «Дело» — Шаг N+2.
        self.assertEqual(stages.dossier_caption(decree), "Шаг 5 — Дело")

    def test_the_close_is_blocked_until_the_last_step(self):
        self.assertEqual(stages.close_blocked(_answered("decree")),
                         "итоговое дело не собрано (последний шаг «Дело»)")
        self.assertEqual(
            stages.close_blocked(_answered("review")),
            "предпоследний шаг (завершение обращения) не пройден — итоговое "
            "дело не собрано")

    def test_the_close_reason_counts_the_flat_steps(self):
        self.assertEqual(stages.close_reason(_answered("review")),
                         "шаг 4 не вынесен")
        # Пин переписан в v89 (решение пользователя `row_numbered`): узел
        # «1» режима прокурора — «Шаг 1 — Описание ситуации», поэтому цепочка
        # ИИ идёт Шагами 2…N+1, а «Дело» — Шаг N+2.
        self.assertEqual(stages.close_reason(_answered("decree")),
                         "шаг 4 не вынесен")
        case = _case("review")
        self.assertIn("не вынесены", stages.close_reason(case))

    def test_the_final_request_lets_the_ai_choose_the_kind(self):
        review = gcase.node_document_request(_answered("review"), "3",
                                             PROSECUTOR)
        self.assertIn("ЗАЯВКА НА ПОСТАНОВЛЕНИЕ ПО ОБРАЩЕНИЮ (ШАГ 5) — "
                      "ДОКУМЕНТ", review)
        self.assertIn("Вид завершения выбери сам по смыслу", review)
        decree = gcase.node_document_request(_answered("decree"), "3",
                                             PROSECUTOR)
        # Пин переписан в v89 (решение пользователя `row_numbered`): узел
        # «1» режима прокурора — «Шаг 1 — Описание ситуации», поэтому цепочка
        # ИИ идёт Шагами 2…N+1, а «Дело» — Шаг N+2.
        self.assertIn("ЗАЯВКА НА ПОСТАНОВЛЕНИЕ ПРОКУРОРА (ШАГ 5) — ДОКУМЕНТ",
                      decree)
        self.assertIn("всех пройденных шагов цепочки", decree)

    def test_the_adaptation_reason_names_the_chain_of_steps(self):
        for mode in ("review", "decree"):
            reason = stages.adaptive_reason(_answered(mode))
            self.assertIn("ещё не учтены в порядке цепочки шагов", reason)
            self.assertNotIn("этапа 2", reason)

    def test_the_chain_requests_are_one_for_both_modes(self):
        for mode in ("review", "decree"):
            case = _answered(mode)
            with self.subTest(mode=mode):
                self.assertEqual(
                    gcase.adaptive_request(case, PROSECUTOR).splitlines()[0],
                    "ЗАЯВКА НА АДАПТАЦИЮ ЦЕПОЧКИ ШАГОВ (адаптивный вариант)")
                self.assertEqual(
                    gcase.reorder_request(case, PROSECUTOR).splitlines()[0],
                    "ЗАЯВКА НА КАЛИБРОВКУ ЦЕПОЧКИ ШАГОВ")
        # Решение `keep_chain_variants`: варианты цепочки с буквами остались.
        self.assertIn("ВАРИАНТЫ ЦЕПОЧКИ ШАГОВ:",
                      gcase.adaptive_request(_answered("review"), PROSECUTOR))


class ChainVariantTests(unittest.TestCase):
    """`keep_chain_variants`: варианты цепочки ИИ с буквами сохранены."""

    def test_the_variants_survive_the_flat_chain(self):
        case = _case("review")
        self.assertEqual([row["letter"] for row in
                          stages.chain_progress(case)], ["Z"])
        self.assertEqual(case.work_letter, "Z")
        self.assertEqual(len(case.current_plan()), 3)
        self.assertEqual(stages.chain_letters(3)[:3], ["A", "B", "C"])

    def test_the_variant_picker_stays_in_the_window(self):
        ui = _src("postanovlenie_prokuror_ui.py")
        self.assertIn("self.chain_pick", ui)
        self.assertIn("Варианты цепочки от ИИ", ui)


# --------------------------------------------------------------------------- #
#  Папки, имена файлов и страницы .png
# --------------------------------------------------------------------------- #

class FolderAndFileTests(unittest.TestCase):
    """`flat_chain` в раскладке папок и `no_legacy_cases` на диске."""

    def test_the_folder_is_named_by_the_flat_step(self):
        self.assertEqual(dl.stage_dir_name("2.1", "возбуждение УД",
                                           mode="review"),
                         "Шаг 2 — возбуждение УД")
        # Пин переписан в v89 (решение пользователя `row_numbered`): узел
        # «1» режима прокурора — «Шаг 1 — Описание ситуации», поэтому цепочка
        # ИИ идёт Шагами 2…N+1, а «Дело» — Шаг N+2.
        self.assertEqual(dl.stage_dir_name("2.1", "возбуждение УД",
                                           mode="decree"),
                         "Шаг 2 — возбуждение УД")
        self.assertEqual(dl.stage_caption("3", "review", 3), "Шаг 5")
        self.assertEqual(dl.stage_caption(steps.DOSSIER_KIND, "review", 3),
                         "Шаг 6")

    def test_the_document_stem_and_the_page_name(self):
        self.assertEqual(dl.file_stem("0001-2", "2.1", "", mode="review"),
                         "0001-2 — Шаг 2")
        # Пин переписан в v91 (решение пользователя `doc_ordinal`): суффикс
        # номера — порядковый номер ДОКУМЕНТА, а подпись «Шаг N» берётся из
        # плоской нумерации шагов. В постановлении по ситуации документ
        # «0001-1» печатает Шаг 2 (Шаг 1 — описание ситуации прокурора,
        # постановления у него нет), поэтому имя — «0001-1 — Шаг 2».
        self.assertEqual(dl.file_stem("0001-1", "2.1", "", mode="decree"),
                         "0001-1 — Шаг 2")
        self.assertEqual(dl.page_name("0001-1 — Шаг 1", 1),
                         "0001-1 — Шаг 1 — стр. 1.png")

    def test_the_old_folders_are_still_read(self):
        # Решение `no_legacy_cases`: переноса старых дел нет, но папки
        # прежних выпусков читаются — клиент не падает.
        self.assertEqual(dl.node_of_folder("Шаг 2 — истребование", "review",
                                           3), "2.1")
        # Пин переписан в v89 (`row_numbered`): «Шаг 1» в режиме прокурора —
        # узел «1» (описание ситуации), а цепочка ИИ читается с «Шага 2».
        # Материал v88, где «Шаг 1» был первым шагом цепочки, не переносится
        # (решение `no_legacy_cases`): дела прежних выпусков остаются в своих
        # папках, новые шаги пишутся в новой нумерации.
        self.assertEqual(dl.node_of_folder("Шаг 1 — возбуждение УД", "decree",
                                           3), "1")
        self.assertEqual(dl.node_of_folder("Шаг 2 — возбуждение УД", "decree",
                                           3), "2.1")
        self.assertEqual(dl.node_of_folder("Описание ситуации — принятие",
                                           "decree", 3), "1")
        self.assertEqual(dl.node_of_folder("Этап 2.1 — истребование", "review",
                                           3), "2.1")

    def test_the_request_file_is_named_by_the_flat_step(self):
        ui = _src("postanovlenie_prokuror_ui.py")
        self.assertIn('f"Заявка ({shown}).txt"', ui)
        self.assertIn("steps.caption_by_case(self.case, kind)", ui)
        self.assertNotIn('f"Заявка (Этап', ui)


# --------------------------------------------------------------------------- #
#  Память дела и заявка итогового «Дела»
# --------------------------------------------------------------------------- #

class MemoryTests(unittest.TestCase):
    """Память дела и заявка «Дела» говорят шагами."""

    def test_the_context_block_explains_the_flat_numbers(self):
        block = stages.context_block(_answered("decree"), "2.2")
        self.assertIn("НОМЕРА ШАГОВ В ЭТОЙ ЗАЯВКЕ — сквозные", block)
        self.assertIn("СВЕДЕНИЯ ПО ДЕЛУ (память предыдущих шагов):", block)
        self.assertIn("ВАРИАНТЫ ЦЕПОЧКИ ШАГОВ:", block)
        self.assertIn("служебной нумерации клиента («2.1», «2.2») и слов "
                      "«этап 2», «этап 3» в заявке и в ответе нет", block)

    def test_the_dossier_request_lists_the_flat_order(self):
        # Пин переписан в v89 (`row_numbered`): порядок цепочки в заявке
        # «Дела» печатается сквозными номерами, а они в режиме прокурора
        # начинаются с Шага 2 (Шаг 1 — описание ситуации).
        for mode, first in (("decree", "Шаг 2) О возбуждении уголовного дела "
                                       "[выполнен]"),
                            ("review", "Шаг 2) О возбуждении уголовного дела "
                                       "[выполнен]")):
            text = dossier.dossier_request(_answered(mode), PROSECUTOR,
                                           "DJA-1", mode=mode)
            with self.subTest(mode=mode):
                self.assertIn("ПОРЯДОК ЦЕПОЧКИ ШАГОВ:", text)
                self.assertIn(first, text)
                self.assertIn("ЧТО СТАЛО ИЗВЕСТНО ПО ШАГАМ (память дела):",
                              text)
                self.assertNotIn("ПОРЯДОК ЭТАПА 2:", text)
                self.assertNotIn("ПОРЯДОК ЦЕПОЧКИ ПОСТАНОВЛЕНИЙ ПО СУЩЕСТВУ",
                                 text)
                self.assertEqual(
                    text.count("УТОЧНЕНИЯ ШАГОВ (вопрос — ответ прокурора):"),
                    1)

    def test_the_answer_lines_carry_the_flat_step_and_round(self):
        lines = _answered("review").prosecutor_answer_lines()
        self.assertIn("Ответ прокурора (уточнение шага 1, раунд 1-2, "
                      "вопрос 1): 07.12.2026 в 16:00", lines)
        self.assertIn(f"Ответ прокурора (уточнение шага 2, раунд 2-2, "
                      f"вопрос 2): Да, {ROUND_LINK}", lines)
        self.assertIn("Ответ прокурора (ссылки на страницы итогового «Дела»): "
                      f"О возбуждении уголовного дела — 1 страница: "
                      f"{PAGE_LINK}", lines)

    def test_the_link_context_carries_the_flat_round_label(self):
        rows = dossier.clarify_answer_link_rows(_answered("decree"))
        self.assertTrue(rows)
        self.assertEqual(rows[0][0], ROUND_LINK)
        # Пин переписан в v89 (`row_numbered`): метка раунда узла «2.1» одна
        # в обоих режимах — «2-2».
        self.assertIn("Уточнение 2-2: Есть ли видеозапись?", rows[0][1])
        review = dossier.clarify_answer_link_rows(_answered("review"))
        self.assertIn("Уточнение 2-2: Есть ли видеозапись?", review[0][1])


# --------------------------------------------------------------------------- #
#  Шапки заявок: новые и прежние (история)
# --------------------------------------------------------------------------- #

class RequestHeadTests(unittest.TestCase):
    """Шапки заявок v88 распознаются, прежние оставлены синонимами."""

    HEADS = (
        "ЗАЯВКА НА ПРОВЕРКУ ОБРАЩЕНИЯ (ШАГ 1)",
        "ЗАЯВКА НА ПОСТАНОВЛЕНИЕ ПРОКУРОРА (ШАГ 1) — ДОКУМЕНТ",
        "ЗАЯВКА НА ПОСТАНОВЛЕНИЕ ПО ОБРАЩЕНИЮ (ШАГ 3) — ДОКУМЕНТ",
        "ЗАЯВКА НА УТОЧНЕНИЕ ШАГА 2 — ВОПРОСЫ ПРОКУРОРУ (раунд 2-2)",
        "ЗАЯВКА НА УТОЧНЕНИЕ ШАГА 1 — ВОПРОСЫ ПРОКУРОРУ ПЕРЕД ПЕРВЫМ "
        "ПОСТАНОВЛЕНИЕМ",
        "ЗАЯВКА НА УТОЧНЕНИЕ ОПИСАНИЯ СИТУАЦИИ — ВОПРОСЫ ПРОКУРОРУ ПЕРЕД "
        "ПЕРВЫМ ПОСТАНОВЛЕНИЕМ",
    )

    LEGACY = (
        "ЗАЯВКА НА ПОСТАНОВЛЕНИЕ ПРОКУРОРА (этап 1.1) — ДОКУМЕНТ",
        "ЗАЯВКА НА ЭТАП 1-УТОЧНЕНИЕ — ВОПРОСЫ ПРОКУРОРУ ПЕРЕД ПЕРВЫМ "
        "ПОСТАНОВЛЕНИЕМ",
        "ЗАЯВКА НА ПРОВЕРКУ ОБРАЩЕНИЯ (этап 1)",
    )

    def test_the_new_heads_are_recognised(self):
        for head in self.HEADS:
            with self.subTest(head=head[:40]):
                self.assertTrue(pdata.is_own_request(head))

    def test_the_legacy_heads_are_still_recognised(self):
        for head in self.LEGACY:
            with self.subTest(head=head[:40]):
                self.assertTrue(pdata.is_own_request(head))

    def test_the_chain_requests_are_not_documents(self):
        for head in ("ЗАЯВКА НА АДАПТАЦИЮ ЦЕПОЧКИ ШАГОВ (адаптивный вариант)",
                     "ЗАЯВКА НА КАЛИБРОВКУ ЦЕПОЧКИ ШАГОВ",
                     "ЗАЯВКА НА ПРОВЕРКУ ПОЛНОТЫ ОПИСАНИЯ СИТУАЦИИ "
                     "(надзорная деятельность, раунд 1)"):
            with self.subTest(head=head[:40]):
                self.assertFalse(pdata.is_own_request(head))

    def test_the_head_synonyms_live_in_the_data_module(self):
        source = _src("postanovlenie_data.py")
        self.assertIn("_LEGACY", source)
        self.assertIn("_CLARIFY_REQUEST_HEADS", source)
        self.assertIn("заявка на уточнение шага", source)
        self.assertIn("заявка на уточнение описания ситуации", source)
        self.assertIn("заявка на постановление прокурора (шаг", source)
        self.assertIn("заявка на постановление по обращению (шаг", source)
        self.assertIn("заявка на проверку обращения (шаг", source)

    def test_the_node_request_names_the_step_and_the_rest_of_the_chain(self):
        decree = gcase.node_document_request(_answered("decree"), "2.2",
                                             PROSECUTOR)
        # Пин переписан в v89 (`row_numbered`): узел «2.2» режима прокурора —
        # Шаг 3, остаток и пройденное печатаются в той же нумерации.
        self.assertIn("ЗАДАЧА: вынеси постановление шаг 3 цепочки из 3 шагов — "
                      "«Об истребовании видеофиксации».", decree)
        self.assertIn("ОСТАЛОСЬ ПО ПЛАНУ: Шаг 4) О передаче дела в суд", decree)
        self.assertIn("УЖЕ ВЫНЕСЕНО ПО ДЕЛУ: Шаг 2) О возбуждении уголовного "
                      "дела", decree)
        review = gcase.node_document_request(_answered("review"), "2.2",
                                             PROSECUTOR)
        self.assertIn("ЗАДАЧА: вынеси постановление шаг 3 цепочки из 3 шагов",
                      review)


# --------------------------------------------------------------------------- #
#  Слова «этап» и «подэтап» не остаются в том, что видит пользователь
# --------------------------------------------------------------------------- #

class NoStageWordsTests(unittest.TestCase):
    """Окно, заявки и память дела не говорят «Этап 1 / Этап 2.1 / Этап 3»."""

    def test_the_service_markers_are_untouched(self):
        # Маркеры заданы промтом и читаются разбором клиента: в v88 они НЕ
        # переименованы (перенумерация служебных маркеров отклонена).
        for marker in SERVICE_MARKERS:
            with self.subTest(marker=marker):
                found = [name for name in ("ogp_chain.py", "gov_case.py",
                                           "ogp_stages.py")
                         if marker in _src(name)]
                self.assertTrue(found, f"маркер {marker} не найден в разборе")
        self.assertIn("===ПЛАН ЭТАПА 2===", _src("ogp_chain.py"))
        self.assertIn("===ЦЕПОЧКИ ЭТАПА 2===", _src("gov_case.py"))

    def test_the_requests_have_no_stage_numbering(self):
        case = _answered("review")
        texts = [gcase.clarify_request(case, "2.3", PROSECUTOR),
                 gcase.node_document_request(case, "2.2", PROSECUTOR),
                 gcase.adaptive_request(case, PROSECUTOR),
                 gcase.reorder_request(case, PROSECUTOR),
                 stages.context_block(case, "2.2")]
        for text in texts:
            for marker in SERVICE_MARKERS:
                text = text.replace(marker, " ")
            with self.subTest(text=text.splitlines()[0][:40]):
                self.assertNotRegex(text, r"этап\s*2(?!\s*===)")
                self.assertNotRegex(text, r"этап\s*3")
                self.assertNotRegex(text, r"подэтап")

    def test_the_mode_profile_stays_for_service_needs(self):
        # Профиль режима не удалён: он хранит состав разделов и служебные
        # названия, а заголовки окна даёт `gov_steps.section_title`.
        profiles = _src("gov_modes.py")
        self.assertIn("Этап 1. Решение по обращению", profiles)
        self.assertIn("Этап 2. Цепочка постановлений по существу", profiles)
        self.assertEqual(gmodes.stage_title(gmodes.MODE_DECREE, "measure"),
                         "Этап 1. Цепочка постановлений по существу")

    def test_the_window_list_keeps_three_numbers_per_row(self):
        # Служебный узел, сквозной номер шага и номер шага цепочки ИИ: строка
        # списка хранит все три, а потребители прежних выпусков берут номер
        # шага цепочки из `UserRole + 2` (иначе «2.1» падало в `int(...)`).
        ui = _src("postanovlenie_prokuror_ui.py")
        self.assertIn("item.setData(Qt.ItemDataRole.UserRole, kind)", ui)
        self.assertIn("item.setData(Qt.ItemDataRole.UserRole + 1, number)", ui)
        self.assertIn("item.setData(Qt.ItemDataRole.UserRole + 2, "
                      "plan_number)", ui)
        for name in ("_select_plan_row", "_on_plan_selected", "_remove_step",
                     "_move_step"):
            self.assertIn("Qt.ItemDataRole.UserRole + 2",
                          _code(_func("postanovlenie_prokuror_ui.py", name))
                          if name.startswith("_select") or
                          name.startswith("_on") else
                          _method("postanovlenie_prokuror_ui.py",
                                  "PostanovlenieProkuroraDialog", name))

    def test_the_gov_steps_module_is_pure(self):
        source = _src("gov_steps.py")
        self.assertNotIn("import gov_case", source)
        self.assertNotIn("import ogp_stages", source)
        self.assertNotIn("PySide6", source)
        self.assertIn("import gov_modes as modes", source)
        self.assertIn("import ogp_chain", source)


def _method(filename: str, cls_name: str, name: str) -> str:
    source = _src(filename)
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ClassDef) and node.name == cls_name:
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                        and item.name == name:
                    return ast.get_source_segment(source, item) or ""
    raise AssertionError(f"метод {cls_name}.{name} не найден в {filename}")


# --------------------------------------------------------------------------- #
#  Промт выпуска
# --------------------------------------------------------------------------- #

class PromptReleaseTests(unittest.TestCase):
    """Выпущен `promt 1.53.txt`; прежние промты не тронуты."""

    def test_the_new_prompt_is_a_copy_with_the_v88_block(self):
        old, new = _prompt("promt 1.52.txt"), _prompt("promt 1.53.txt")
        self.assertIn("Версия промта: 1.53.", new.splitlines()[0])
        cut_old = old.rindex(BOUNDARY)
        cut_new = new.rindex(BOUNDARY)
        body_old = old[:cut_old].replace("Версия промта: 1.52.",
                                         "Версия промта: 1.53.", 1)
        self.assertEqual(new[:cut_new][:len(body_old.rstrip("\n"))],
                         body_old.rstrip("\n"))
        self.assertIn("ИСПРАВЛЕНИЯ v88", new)
        self.assertLess(new.index("ИСПРАВЛЕНИЯ v88"), cut_new)
        self.assertLess(new.index("ИСПРАВЛЕНИЯ v87"),
                        new.index("ИСПРАВЛЕНИЯ v88"))
        self.assertEqual(new.count(BOUNDARY), old.count(BOUNDARY))

    def test_the_v88_block_names_the_new_request_heads(self):
        new = _flat(_prompt("promt 1.53.txt"))
        for mark in ("ЗАЯВКА НА ПРОВЕРКУ ОБРАЩЕНИЯ (ШАГ 1)",
                     "ЗАЯВКА НА ПОСТАНОВЛЕНИЕ ПО ОБРАЩЕНИЮ (ШАГ N)",
                     "ЗАЯВКА НА ПОСТАНОВЛЕНИЕ ПРОКУРОРА (ШАГ N)",
                     "ЗАЯВКА НА УТОЧНЕНИЕ ШАГА N",
                     "ЗАЯВКА НА УТОЧНЕНИЕ ОПИСАНИЯ СИТУАЦИИ",
                     "ЗАЯВКА НА АДАПТАЦИЮ ЦЕПОЧКИ ШАГОВ",
                     "ЗАЯВКА НА КАЛИБРОВКУ ЦЕПОЧКИ ШАГОВ",
                     "ЧТО ДАЛ ПРЕДЫДУЩИЙ ШАГ",
                     "УТОЧНЕНИЯ ШАГОВ (вопрос — ответ прокурора)",
                     "ССЫЛКИ НА ПОСТАНОВЛЕНИЕ ШАГА",
                     "ИТОГОВОЕ ДЕЛО: нужно"):
            with self.subTest(mark=mark[:40]):
                self.assertIn(mark, new)

    def test_the_v88_block_keeps_the_service_markers(self):
        new = _prompt("promt 1.53.txt")
        for marker in SERVICE_MARKERS:
            with self.subTest(marker=marker):
                self.assertIn(marker, new)

    def test_previous_prompts_are_untouched(self):
        for name in ("promt 1.51.txt", "promt 1.52.txt"):
            text = _prompt(name)
            self.assertNotIn("ИСПРАВЛЕНИЯ v88", text)
            self.assertNotIn("Версия промта: 1.53.", text)


# --------------------------------------------------------------------------- #
#  Отметки выпуска, документы и архивы
# --------------------------------------------------------------------------- #

class ReleaseMarksTests(unittest.TestCase):
    """2.44.0 / `universal-embedded-v88` — во всех местах."""

    def test_version_and_dates_in_config(self):
        self.assertEqual(config.CURRENT_VERSION, "2.48.0")
        self.assertEqual(config.RELEASE_DATE, "2026-12-13")
        self.assertEqual(config.TRIAL_DAYS, 30)

    def test_release_revision(self):
        self.assertIn("universal-embedded-v92", _src("diagnostics.py"))
        self.assertIn('release="universal-embedded-v92"',
                      _src("native_browser.py"))
        self.assertNotIn("universal-embedded-v87", _src("diagnostics.py"))

    def test_build_scripts(self):
        script = _src("build_nuitka_standalone.ps1")
        self.assertIn('"--file-version=2.48.0.0"', script)
        self.assertIn('"--product-version=2.48.0.0"', script)
        build = _src("СБОРКА_NUITKA.txt")
        self.assertIn("2.48.0.0", build)
        self.assertIn("TestLegalUniversal_v92", build)

    def test_previous_release_stays_frozen(self):
        old = REPO / "TestLegalUniversal_v87" / "config.py"
        if not old.exists():
            self.skipTest("папка прежнего выпуска не найдена рядом")
        self.assertIn('CURRENT_VERSION = "2.43.0"',
                      old.read_text(encoding="utf-8"))
        self.assertIn("universal-embedded-v87",
                      (REPO / "TestLegalUniversal_v87" / "diagnostics.py")
                      .read_text(encoding="utf-8"))

    def test_fixes_document_exists(self):
        path = ROOT / "ИСПРАВЛЕНИЯ_v88.md"
        self.assertTrue(path.exists(), "нет ИСПРАВЛЕНИЯ_v88.md")
        text = path.read_text(encoding="utf-8")
        for mark in ("flat_chain", "ai_named_steps", "free_doc_type_field",
                     "keep_chain_variants", "ai_names_first_step_decree",
                     "links_per_page_after_step", "ai_decides_final_step",
                     "no_legacy_cases", "clarify_on_step_press",
                     "no_round_limit", "unlimited_with_brake",
                     "in_next_step_round", "auto_form", "one_button",
                     "one_round_before_and_after", "gov_steps.py",
                     "promt 1.53.txt", "Шаг 1", "Описание ситуации",
                     "ПОРЯДОК ЦЕПОЧКИ ШАГОВ", "УТОЧНЕНИЯ ШАГОВ"):
            with self.subTest(mark=mark):
                self.assertIn(mark, text)

    def test_readme_carries_the_v88_block_first(self):
        text = _src("README.md")
        self.assertIn("**v88**", text)
        self.assertIn("2.48.0", text)
        for mark in ("flat_chain", "ai_named_steps", "ai_decides_final_step",
                     "no_round_limit", "one_button", "auto_form",
                     "promt 1.53.txt", PROGRAM_ARCHIVE, MATERIAL_ARCHIVE,
                     "ИСПРАВЛЕНИЯ_v88.md", "gov_steps.py",
                     "АУДИТ_отвергнутые_решения.md", "tests/test_v88_feedback.py"):
            with self.subTest(mark=mark):
                self.assertIn(mark, text)
        # блок нового выпуска — первый, блоки прежних сохранены
        self.assertLess(text.index("**v88**"), text.index("**v87**"))
        self.assertLess(text.index("**v87**"), text.index("**v86**"))
        self.assertRegex(text, r"Ran \d{4} — OK")

    def test_navigation_carries_the_release(self):
        path = REPO / "НАВИГАЦИЯ.md"
        if not path.is_file():
            self.skipTest("нет НАВИГАЦИЯ.md")
        text = path.read_text(encoding="utf-8")
        self.assertIn("### 5.19 Итоги выпуска v88", text)
        self.assertIn("v88 = 2902", text)
        self.assertIn("gov_steps.section_title", text)
        self.assertIn("flat_chain", text)

    def test_the_audit_carries_section_26(self):
        path = REPO / "АУДИТ_отвергнутые_решения.md"
        if not path.is_file():
            self.skipTest("нет АУДИТ_отвергнутые_решения.md")
        text = path.read_text(encoding="utf-8")
        self.assertIn("## 26. Решения выпуска v88", text)
        for mark in ("### 26.1 `flat_chain`", "### 26.2 `ai_named_steps`",
                     "### 26.5 `no_round_limit`",
                     "### 26.8 `ai_decides_final_step`",
                     "### 26.11 Отклонённые варианты"):
            with self.subTest(mark=mark):
                self.assertIn(mark, text)

    def test_the_request_folder_is_clean(self):
        if not REQUEST.is_dir():
            self.skipTest("папки «Запрос» нет")
        left = sorted(path.name for path in REQUEST.iterdir()
                      if path.name != "README.md")
        self.assertEqual(left, [])


class AnswerFolderTests(unittest.TestCase):
    """Правило 12: в «Ответ» — ровно два архива выпуска v88."""

    def test_programme_archive_lies_in_the_answer_folder(self):
        archive = ANSWER / PROGRAM_ARCHIVE
        if not archive.is_file():
            self.skipTest("архив выпуска ещё не собран")
        with tarfile.open(archive) as pack:
            names = pack.getnames()
        prefix = "TestLegalUniversal_v92/"
        for required in ("ИСПРАВЛЕНИЯ_v88.md", "README.md", "config.py",
                         "main.py", "gov_case.py", "gov_steps.py",
                         "dossier.py", "ogp_stages.py", "doc_layout.py",
                         "tests/test_v88_feedback.py",
                         "ПРИМЕР_два_режима.md",
                         "ЛОГИКА_НАДЗОРНОГО_РЕЖИМА.md", "АНАЛИЗ_IB.md"):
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
        # Пин переписан в v89, поднят в v90 (правило 12): общий архив
        # материала собирается для ТЕКУЩЕГО выпуска — в v90 это
        # `promt 1.56.txt` и `ИСПРАВЛЕНИЯ_v91.md`, архив v89 из «Ответ»
        # удалён.
        for required in ("promt 1.56.txt", "ИСПРАВЛЕНИЯ_v92.md",
                         "НАВИГАЦИЯ.md", "АУДИТ_отвергнутые_решения.md",
                         "Рекомендация.txt"):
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
