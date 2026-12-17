"""tests/test_v71_feedback.py — выпуск 2.27.0 (`universal-embedded-v71`).

Обратная связь пользователя по выгрузке **`Постановление_70.7z`** (реальный
прогон v70: дело №1, заявитель Marcus Nomad, ID-карта № 85028; прокурор
Jonathan Raine; основной сеанс `20261201-164437-3844-ff883f`, 334 875 событий
в трёх `diagnostic.jsonl`, `release=universal-embedded-v70`).

Три пункта пользователя и пять решений (опрос 03.11.2026):

1. `close_enough` — в окне «Уточнение» строка ИИ «Сведений достаточно:
   уточнение не требуется» не считается вопросом; окно закрывается само,
   статус формы «ИИ: сведений достаточно», раунд не расходуется.
   `wait_like_intake` — страница без тела ответа (эхо заявки, 1524 знака) не
   считается ответом: ждём ~8 опросов и сроки ожидания, иначе честный статус
   «Ответ не пришёл» с кнопками «Повторить отправку» / «Пропустить уточнение».
2. `tolerant_plus_sample_plus_retry` — блок плана этапа 2 без нумерации
   разбирается (номера ставятся по порядку строк), заявка адаптации несёт
   дословный образец блока, а при неприменившемся плане и живом поводе клиент
   ОДИН раз сам повторяет заявку.
3. `fix_bind` — неразрывная связка ограничена по длине: цепочка «частью 1
   статьи 15.1, частью 1 статьи 15.6, …» больше не склеивается в один кусок,
   и строка пункта «ПОСТАНОВИЛ» не обрывается на 844 px из 1354.
   `strip_established_date` — ведущая дата раздела «УСТАНОВИЛ» срезается, если
   она равна дате обращения из вводной части (сведения не теряются).

ГЛАВНЫЕ ДЕФЕКТЫ выгрузки (доказаны прогоном кода v70 на файлах дела):
`gov.clarify.applied questions=1 chars=1938` (констатация стала вопросом),
`questions=0 chars=1524` ×5 (эхо заявки принято за ответ),
`gov.adaptive.applied added=0 steps=0` (план без номеров не разобрался).

PyQt6 в окружении нет, поэтому правки `main.py` и окна проверены по исходнику
(`ast.get_source_segment`), а чистые функции — исполнением.
"""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

import doc_render as render
import gov_case as gc
import ogp_chain
import ogp_stages
import postanovlenie_prokuror_data as gdata
from test_v68_adaptive import _case, _done_step, _method, _src

ROOT = Path(__file__).resolve().parent.parent
PROMPTS = ROOT.parent / "Для новой версии" / "Текущий промт"

UI = "postanovlenie_prokuror_ui.py"
MAIN = "main.py"
DATA = "postanovlenie_prokuror_data.py"
CASE = "gov_case.py"
CHAIN = "ogp_chain.py"
RENDER = "doc_render.py"


# --------------------------------------------------------------------------- #
#  Золотые образцы: реальные файлы выгрузки «Постановление_70.7z»
# --------------------------------------------------------------------------- #

#: «Уточнение 2.2-5 (ИИ-ответ).txt», узел 2.2, раунд 4, 17:03. ИИ написал
#: констатацию ВНУТРИ блока — v70 сделал из неё вопрос `free` n=1.
REAL_ENOUGH_ANSWER = """===УТОЧНЕНИЕ ЭТАПА===
Сведений достаточно: уточнение не требуется
===КОНЕЦ УТОЧНЕНИЯ===
===КОНЕЦ ОТВЕТА===
"""

#: «Адаптация цепочки (ИИ-ответ).txt», 16:57:41. Заголовок БЕЗ «===», четыре
#: строки БЕЗ нумерации — `parse_plan` v70 вернул 0 шагов.
REAL_ADAPT_ANSWER = """ПЛАН ЭТАПА 2
Об истребовании видеофиксации — истребовать полные непрерывные видеозаписи \
процессуальных действий от 28.11.2026 у сотрудников № 2283, № 209571, \
прокурора № 14278 и с камер наблюдения допросной
Об истребовании информации — запросить кадровые данные, должности и сведения \
о медицинских справках и лицензиях сотрудников № 2283, № 209571, № 14278
О вызове на допрос — вызвать сотрудников № 2283, № 209571 и прокурора \
№ 14278 для дачи объяснений о причинах неполного предоставления видеозаписей
О возбуждении уголовного дела по обращению — возбудить уголовное дело по \
факту злоупотребления должностными полномочиями
КОНЕЦ ПЛАНА
===КОНЕЦ ОТВЕТА===
"""

#: «Уточнение 2.4-3 (ИИ-ответ).txt»: тот же блок плюс пятый шаг.
REAL_ADAPT_ANSWER_FIVE = REAL_ADAPT_ANSWER.replace(
    "КОНЕЦ ПЛАНА",
    "О составлении обвинительного заключения — подготовка дела к направлению "
    "в суд\nКОНЕЦ ПЛАНА")

#: «Этап 3 — итог/ИИ-поля.json», пункт 2 резолюции: на «0001-6 — Этап 3 —
#: стр. 2.png» строка с этой цепочкой оборвалась на 844 px из 1354.
REAL_POINT_TWO = (
    "Направить материалы возбужденного уголовного дела в отношении сотрудника "
    "Los Santos County Sheriff Department (LSCSD) с опознавательным знаком "
    "№ 2283 по обвинению в совершении преступлений, предусмотренных частью 1 "
    "статьи 15.1, частью 1 статьи 15.6, частью 1 статьи 16.10 Уголовного "
    "кодекса штата Сан-Андреас, и в отношении сотрудника Офиса Генерального "
    "прокурора с номером удостоверения № 14278 по обвинению в совершении "
    "преступлений, предусмотренных статьей 16.3, частью 1 статьи 15.6, частью "
    "1 статьи 16.10 Уголовного кодекса штата Сан-Андреас, в суд штата "
    "Сан-Андреас после утверждения обвинительного заключения в порядке статей "
    "76–78 Процессуального кодекса штата Сан-Андреас.")

#: «Этап 3 — итог/ИИ-поля.json»: `established` начинается той же датой, что
#: названа в вводной частью («…рассмотрев обращение гражданина Marcus Nomad
#: от 28.11.2026,») — дата печаталась дважды подряд.
REAL_ESTABLISHED = (
    "28.11.2026 в Офис Генерального прокурора штата Сан-Андреас поступило "
    "обращение гражданина Marcus Nomad (ID-карта № 85028) о проверке "
    "законности задержания сотрудника с опознавательным знаком № 209571.")


# --------------------------------------------------------------------------- #
#  1a. «Сведений достаточно» — не вопрос (решение `close_enough`)
# --------------------------------------------------------------------------- #

class EnoughIsNotAQuestionTests(unittest.TestCase):
    """Констатация ИИ разбирается как отказ от уточнения, а не как вопрос."""

    def test_real_answer_has_no_questions(self):
        self.assertEqual(ogp_chain.parse_questions(REAL_ENOUGH_ANSWER), [])

    def test_real_answer_declares_enough(self):
        self.assertTrue(ogp_chain.clarify_enough(REAL_ENOUGH_ANSWER))

    def test_only_exact_enough_line_is_recognised(self):
        self.assertTrue(ogp_chain.is_enough_line(
            "Сведений достаточно: уточнение не требуется"))
        for line in ("Сведений достаточно.",
                     "Сведений достаточно: уточнение не требуется.",
                     "Сведений достаточно: уточнение не требуется — все факты установлены",
                     "Дополнительные уточнения не требуются",
                     "Уточнений не требуется", "уточнение не нужно",
                     "- Сведений достаточно: уточнение не требуется",
                     "Информации для постановления достаточно"):
            self.assertFalse(ogp_chain.is_enough_line(line), line)

    def test_similar_lines_are_not_enough(self):
        for line in ("1. Сведений достаточно для вынесения постановления?",
                     "Достаточно ли сведений о дате события?",
                     "Однако сведений недостаточно для вывода по существу",
                     "Какой документ подтверждает полномочия?"):
            self.assertFalse(ogp_chain.is_enough_line(line), line)

    def test_explanation_after_enough_is_not_a_question(self):
        answer = (ogp_chain.CLARIFY_START + "\n"
                  "Сведений достаточно: уточнение не требуется\n"
                  "Все обстоятельства подтверждены ответами прокурора.\n"
                  + ogp_chain.CLARIFY_END)
        self.assertEqual(ogp_chain.parse_questions(answer), [])
        self.assertTrue(ogp_chain.clarify_enough(answer))

    def test_questions_win_over_a_late_enough_line(self):
        answer = (ogp_chain.CLARIFY_START + "\n"
                  "1. Какой документ подтверждает полномочия? "
                  "[тип: свободный ответ]\n"
                  "Сведений достаточно: уточнение не требуется\n"
                  + ogp_chain.CLARIFY_END)
        rows = ogp_chain.parse_questions(answer)
        self.assertEqual(len(rows), 1)
        self.assertFalse(ogp_chain.clarify_enough(answer))

    def test_question_after_exact_marker_still_requires_an_open_round(self):
        answer = (ogp_chain.CLARIFY_START + "\n"
                  "Сведений достаточно: уточнение не требуется\n"
                  "1. Какой документ подтверждает полномочия? "
                  "[тип: свободный ответ]\n" + ogp_chain.CLARIFY_END)
        self.assertEqual(len(ogp_chain.parse_questions(answer)), 1)
        self.assertFalse(ogp_chain.clarify_enough(answer))

    def test_near_match_does_not_close_but_is_not_parsed_as_a_question(self):
        answer = (ogp_chain.CLARIFY_START + "\n"
                  "Сведений достаточно. Все факты уже установлены.\n"
                  + ogp_chain.CLARIFY_END)
        self.assertEqual(ogp_chain.parse_questions(answer), [])
        self.assertFalse(ogp_chain.clarify_enough(answer))
        self.assertFalse(ogp_chain.clarify_enough(
            "Сведений достаточно: уточнение не требуется."))

    def test_enough_without_block_is_not_enough(self):
        self.assertFalse(ogp_chain.clarify_enough("Ответ ИИ ещё печатается."))
        self.assertFalse(ogp_chain.clarify_enough(""))

    def test_real_questions_of_other_rounds_are_untouched(self):
        """Раунды с настоящими вопросами разбираются как раньше (5 и 3)."""
        five = (ogp_chain.CLARIFY_START + "\n" + "\n".join(
            f"{i}. Вопрос {i} о сведении {i}? [тип: свободный ответ]"
            for i in range(1, 6)) + "\n" + ogp_chain.CLARIFY_END)
        self.assertEqual(len(ogp_chain.parse_questions(five)), 5)
        three = (ogp_chain.CLARIFY_START + "\n" + "\n".join(
            f"{i}. Вопрос {i}? [тип: один вариант]\n- Да\n- Нет"
            for i in range(1, 4)) + "\n" + ogp_chain.CLARIFY_END)
        rows = ogp_chain.parse_questions(three)
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["options"], ["Да", "Нет"])


class EnoughClosesTheWindowTests(unittest.TestCase):
    """Дело и клиент: признак `enough_ai`, окно закрывается само."""

    def _case_with_answer(self):
        case = _case()
        _done_step(case, 1)
        row = case.apply_clarify_answer("2.1", REAL_ENOUGH_ANSWER,
                                        raw=REAL_ENOUGH_ANSWER)
        return case, row

    def test_round_is_not_spent(self):
        case, row = self._case_with_answer()
        self.assertEqual(row, {})
        self.assertEqual(ogp_stages.clarify_rounds(case, "2.1"), [])

    def test_node_carries_the_ai_enough_flag(self):
        case, _row = self._case_with_answer()
        data = case.clarify_node("2.1")
        self.assertTrue(data.get("enough_ai"))
        self.assertTrue(data.get("enough"))
        self.assertIn("Сведений достаточно", str(data.get("enough_text")))
        self.assertNotIn("unparsed", data)

    def test_broken_block_is_still_unparsed(self):
        """Заголовок блока есть, а тела нет — это кривой блок, не «достаточно»."""
        case = _case()
        _done_step(case, 1)
        case.apply_clarify_answer("2.1", ogp_chain.CLARIFY_START + "\n"
                                  + ogp_chain.CLARIFY_END)
        data = case.clarify_node("2.1")
        self.assertTrue(data.get("unparsed"))
        self.assertFalse(data.get("enough_ai"))

    def test_questions_clear_the_flag(self):
        case = _case()
        _done_step(case, 1)
        case.apply_clarify_answer("2.1", REAL_ENOUGH_ANSWER)
        case.apply_clarify_answer("2.1", ogp_chain.CLARIFY_START + "\n"
                                  "1. Какой документ? [тип: свободный ответ]\n"
                                  + ogp_chain.CLARIFY_END)
        data = case.clarify_node("2.1")
        self.assertNotIn("enough_ai", data)
        self.assertEqual(len(data.get("rounds") or []), 1)

    def test_ui_has_the_auto_close_method(self):
        source = _src(UI)
        body = _method(source, "close_clarify_window")
        self.assertTrue(body)
        self.assertIn("window.hide()", body)
        self.assertIn("ui.gov.clarify.auto_closed", body)
        # Стоп-кран прокурора не подменяется: раунды узла не закрываются.
        self.assertNotIn("close_clarify(", body)

    def test_client_closes_the_window_and_reports(self):
        body = _method(_src(MAIN), "_apply_gov_clarify")
        self.assertIn("enough_ai", body)
        self.assertIn("close_clarify_window", body)
        self.assertIn("gov.clarify.enough", body)
        self.assertIn("сведений достаточно", body.lower())


# --------------------------------------------------------------------------- #
#  1b. Эхо заявки — не ответ (решение `wait_like_intake`)
# --------------------------------------------------------------------------- #

class EchoPageIsNotAnAnswerTests(unittest.TestCase):
    """Страница без тела ответа ждёт дольше и не уходит в дело как «0 вопросов»."""

    def test_settle_threshold_is_raised(self):
        # v85 (п.2 «Обратная связь.docx», решение пользователя
        # `retry_plus_reason`): порог поднят с 8 до 12 опросов (~30 с). На
        # длинном «Деле» ИИ печатает разделы с паузами, и текст «оседал» между
        # ними раньше, чем ответ допечатывался, — заявка признавалась
        # отвеченной, а разбор не находил тела ответа.
        self.assertRegex(_src(MAIN), r"SERVICE_SETTLE_POLLS = 12")

    def test_answer_settled_takes_the_threshold(self):
        body = _method(_src(MAIN), "_answer_settled")
        self.assertIn("def _answer_settled(self, text, need: int = 3)", body)
        self.assertIn("count >= max(1, int(need))", body)

    def test_service_answer_requires_a_body(self):
        body = _method(_src(MAIN), "_gov_service_answer")
        self.assertIn("SERVICE_SETTLE_POLLS", body)
        self.assertIn("gov.service.no_answer_body", body)
        self.assertIn("extract_ai_answer", body)
        # Без тела ответа разбор не продолжается — ждём сроки наблюдения.
        self.assertLess(body.index("gov.service.no_answer_body"),
                        body.index("_service_handled_text = text"))

    def test_timeout_status_is_honest_per_mode(self):
        body = _method(_src(MAIN), "_poll_document_answer")
        self.assertIn('if mode == "clarify":', body)
        self.assertIn("Ответ ИИ на уточнение не пришёл", body)
        self.assertIn("Повторить отправку", body)
        self.assertIn("Пропустить уточнение", body)
        self.assertIn('elif mode == "adaptive":', body)
        self.assertIn("Ответ ИИ на адаптацию цепочки не пришёл", body)
        # При отсутствии ответа статус не утверждает, что сведений достаточно:
        # проверяем сами строки статуса, а не комментарии метода.
        statuses = re.findall(r'_set_status\("([^"]+)"', body)
        self.assertTrue(statuses)
        for text in statuses:
            self.assertNotIn("сведений достаточно", text.lower())

    def test_echo_page_really_yields_no_answer(self):
        """Эхо заявки (страница без ответа) не даёт ни вопросов, ни плана.

        В бою такая страница давала ровно 1524 знака текста и
        `gov.clarify.applied questions=0` пять раз подряд: `_answer_settled`
        принимал её за ответ через 3 опроса. Чистое эхо отсекает
        `is_own_request`, а «эхо + хром страницы» не даёт тела ответа — его и
        ищет новая проверка в `_gov_service_answer`.
        """
        request = gc.clarify_request(_case(), "2.1", "Jonathan Raine")
        self.assertTrue(gdata.is_own_request(request, request))
        page = request + "\nПерейти к предыдущему запросу\nMem\nphis.pdf\n"
        self.assertTrue(gdata.is_own_request(page, request))
        # Настоящий ответ после той же заявки остаётся и узнаётся. Страница
        # собрана как боевая: текст заявки, служебный заголовок ответа ИИ
        # («Ответ в режиме ИИ…») и сам ответ — по этому заголовку страница
        # режется на участки, и участок с заявкой в ответ не попадает.
        cleaned = gdata.extract_ai_answer(
            request + "\nОтвет в режиме ИИ, исходные файлы: 4 файлов, "
            "исходный запрос: \"заявка\"\n" + REAL_ENOUGH_ANSWER, request)
        self.assertTrue(cleaned.strip())
        self.assertTrue(ogp_chain.clarify_enough(cleaned))
        self.assertEqual(ogp_chain.parse_questions(cleaned), [])


# --------------------------------------------------------------------------- #
#  2. План этапа 2 без нумерации (решение `tolerant_plus_sample_plus_retry`)
# --------------------------------------------------------------------------- #

class PlanWithoutNumbersTests(unittest.TestCase):
    """Терпимый разбор блока плана: номера ставятся по порядку строк."""

    def test_real_adaptive_answer_is_parsed(self):
        steps = ogp_chain.parse_plan(REAL_ADAPT_ANSWER)
        self.assertEqual([step["n"] for step in steps], [1, 2, 3, 4])
        self.assertEqual([step["kind"] for step in steps],
                         ["video", "demand", "interrogation", "case"])
        self.assertEqual(steps[0]["title"], "Об истребовании видеофиксации")
        self.assertTrue(steps[0]["why"].startswith("истребовать"))

    def test_five_step_variant_is_parsed(self):
        steps = ogp_chain.parse_plan(REAL_ADAPT_ANSWER_FIVE)
        self.assertEqual([step["n"] for step in steps], [1, 2, 3, 4, 5])
        self.assertEqual(steps[4]["title"], "О составлении обвинительного "
                                            "заключения")

    def test_numbered_plan_is_unchanged(self):
        text = (ogp_chain.PLAN_START + "\n"
                "1. Об истребовании информации — запросить сведения\n"
                "2. О вызове на допрос — получить объяснения\n"
                + ogp_chain.PLAN_END)
        steps = ogp_chain.parse_plan(text)
        self.assertEqual([step["n"] for step in steps], [1, 2])
        self.assertEqual(steps[1]["kind"], "interrogation")

    def test_literal_markers_still_win(self):
        text = (ogp_chain.PLAN_START + "\n"
                "Об истребовании информации — запросить сведения\n"
                + ogp_chain.PLAN_END)
        steps = ogp_chain.parse_plan(text)
        self.assertEqual(len(steps), 1)
        self.assertEqual(steps[0]["n"], 1)

    def test_service_lines_are_not_steps(self):
        text = (ogp_chain.PLAN_START + "\n"
                "ЗАДАЧА: по сведениям дела пересобери остаток цепочки\n"
                "ПОВОД ПЕРЕСОБРАТЬ ОСТАТОК: прокурор сообщил новые сведения\n"
                "Ответь ТОЛЬКО блоком плана этапа 2 — без постановлений\n"
                "Об истребовании информации — запросить сведения\n"
                + ogp_chain.PLAN_END)
        steps = ogp_chain.parse_plan(text)
        self.assertEqual([step["title"] for step in steps],
                         ["Об истребовании информации"])

    def test_plain_sentences_are_not_steps(self):
        text = ("ПЛАН ЭТАПА 2\n"
                "Пересмотреть подход к проверке обращения гражданина.\n"
                "КОНЕЦ ПЛАНА\n")
        self.assertEqual(ogp_chain.parse_plan(text), [])

    def test_block_absent_means_no_plan(self):
        self.assertEqual(ogp_chain.parse_plan("ПОСТАНОВИЛ: Об истребовании "
                                              "информации."), [])
        self.assertFalse(ogp_chain.plan_present("Ответ без блока плана."))


class AdaptiveRequestSampleTests(unittest.TestCase):
    """Заявка адаптации несёт дословный образец блока плана."""

    def setUp(self):
        self.case = _case()
        _done_step(self.case, 1)
        self.request = gc.adaptive_request(self.case, "Marcus Nomad")

    def test_sample_markers_are_literal(self):
        self.assertIn(ogp_chain.PLAN_START, self.request)
        self.assertIn(ogp_chain.PLAN_END, self.request)

    def test_sample_lines_are_numbered(self):
        # Пин переписан в v88 (пункт 2 блока промта 1.53, решение
        # `ai_named_steps`): строка плана несёт название шага, вид деятельности
        # и «ЗАЧЕМ:», а не «название подэтапа — зачем».
        self.assertIn("1. <название шага дословно из текущего порядка> — "
                      "<вид деятельности> — ЗАЧЕМ:", self.request)
        self.assertIn("2. <название следующего шага> — <вид деятельности> — "
                      "ЗАЧЕМ:", self.request)
        self.assertIn("3. <название нового шага", self.request)

    def test_requirements_are_spelled_out(self):
        self.assertIn("ФОРМАТ ОТВЕТА — скопируй эти строки ПОСИМВОЛЬНО:",
                      self.request)
        self.assertIn("ТРЕБОВАНИЯ К БЛОКУ ПЛАНА:", self.request)
        self.assertIn("три знака «=» с обеих сторон обязательны", self.request)
        self.assertIn("каждый шаг — отдельной НУМЕРОВАННОЙ строкой",
                      self.request)
        # Пин переписан в v88 (`flat_chain`): порядок один на оба режима.
        self.assertIn("дословно из раздела «ТЕКУЩИЙ ПОРЯДОК ЦЕПОЧКИ ШАГОВ»",
                      self.request)

    def test_other_answer_markers_are_still_absent(self):
        for marker in (ogp_chain.CLARIFY_START, ogp_chain.CLARIFY_END,
                       "===ПОСТАНОВЛЕНИЕ===", "===КОНЕЦ ОТВЕТА==="):
            self.assertNotIn(marker, self.request)


class AdaptiveRetryTests(unittest.TestCase):
    """Не применился план при живом поводе — один автоповтор заявки."""

    def test_retry_method_exists_and_is_single(self):
        body = _method(_src(MAIN), "_gov_adaptive_retry")
        self.assertTrue(body)
        self.assertIn("work_adapt_pending", body)
        self.assertIn("_gov_adaptive_retry_of", body)
        self.assertIn("psend.rearm", body)
        self.assertIn("_on_pending_send_restart", body)
        self.assertIn("gov.adaptive.retry", body)
        self.assertIn("повтор 1 из 1", body)

    def test_retry_is_called_before_the_record_is_dropped(self):
        body = _method(_src(MAIN), "_apply_gov_adaptive")
        self.assertIn("_gov_adaptive_retry", body)
        self.assertLess(body.index("_gov_adaptive_retry"),
                        body.index("_pending_answer_received"))

    def test_fresh_request_resets_the_retry_mark(self):
        body = _method(_src(MAIN), "_on_pending_send_restart")
        self.assertIn('_gov_adaptive_retry_of = None', body)
        self.assertIn('restarts', body)

    def test_same_step_tolerates_case_and_wording(self):
        self.assertTrue(gc._same_step("Об истребовании информации",
                                      "Об истребовании информации"))
        self.assertTrue(gc._same_step(
            "О возбуждении уголовного дела по обращению",
            "О возбуждении уголовного дела по факту злоупотребления "
            "должностными полномочиями"))
        self.assertFalse(gc._same_step("Об истребовании видеофиксации",
                                       "Об истребовании информации"))
        self.assertFalse(gc._same_step("О вызове на допрос",
                                       "О передаче материала в суд"))

    def test_rebuilt_order_does_not_duplicate_done_steps(self):
        case = _case()
        _done_step(case, 1)
        before = [step["title"] for step in case.current_plan()]
        added = case.apply_new_order(ogp_chain.parse_plan(
            REAL_ADAPT_ANSWER_FIVE))
        titles = [step["title"] for step in case.current_plan()]
        # Выполненный подэтап остался первым и НЕ задвоен: ИИ назвал его
        # вторым шагом («Об истребовании информации»), а `_same_step` узнал в
        # нём тот же шаг.
        self.assertEqual(titles[0], before[0])
        self.assertEqual(len(titles), len(set(titles)))
        self.assertEqual(titles.count("Об истребовании информации"), 1)
        self.assertEqual(added, 4)
        self.assertIn("О составлении обвинительного заключения", titles)
        self.assertFalse(case.work_adapt_pending)


# --------------------------------------------------------------------------- #
#  3a. Рваная строка в блоке «ПОСТАНОВИЛ» (решение `fix_bind`)
# --------------------------------------------------------------------------- #

class RaggedLineTests(unittest.TestCase):
    """Неразрывная связка ограничена: строка доходит до правого поля."""

    @classmethod
    def setUpClass(cls):
        from PIL import ImageDraw
        cls.assets = render.DocAssets(ROOT).for_gov()
        cls.image = render._new_page(cls.assets)
        cls.draw = ImageDraw.Draw(cls.image)
        cls.font = cls.assets.fonts.get(28, "body")
        cls.max_width = render.PAGE_W - 2 * render.MARGIN_X
        cls.first_width = cls.max_width - render.RED_LINE_POINTS_PX

    def rows(self, text):
        return render._wrap_rows(self.draw, text, self.font, self.max_width,
                                 first_width=self.first_width)

    def test_comma_closes_the_link(self):
        self.assertTrue(render._ends_enumeration("15.1,"))
        self.assertTrue(render._ends_enumeration("кодекса;"))
        self.assertFalse(render._ends_enumeration("15,1"))
        self.assertFalse(render._ends_enumeration("статьи"))
        words = ["частью", "1", "статьи", "15.1,", "частью", "1"]
        glue, hard = render._bind_flags(words)
        self.assertTrue(glue[0] and hard[0])       # «частью 1» — связка
        self.assertTrue(glue[1])                   # «1 статьи» — связка
        self.assertTrue(glue[2])                   # «статьи 15.1,» — связка
        # После «15.1,» связки нет: перечисление можно переносить по запятой.
        self.assertFalse(glue[3])
        self.assertFalse(hard[3])
        self.assertTrue(glue[4])                   # «частью 1» снова связка

    def test_long_chain_is_split_into_links(self):
        chunks = render._bind_chunks(
            "предусмотренных частью 1 статьи 15.1, частью 1 статьи 15.6, "
            "частью 1 статьи 16.10 Уголовного кодекса штата Сан-Андреас")
        for chunk in chunks:
            self.assertLessEqual(len(render._chunk_text(chunk)),
                                 render.BIND_CHUNK_MAX_CHARS)

    def test_cap_splits_even_a_chain_without_commas(self):
        text = ("пунктом 1 части 2 статьи 15.1 Кодекса штата Сан-Андреас "
                "в редакции закона о службе")
        chunks = render._bind_chunks(text)
        for chunk in chunks:
            self.assertLessEqual(len(render._chunk_text(chunk)),
                                 render.BIND_CHUNK_MAX_CHARS)
        self.assertEqual(" ".join(render._chunk_text(c) for c in chunks),
                         " ".join(text.split()))

    def test_short_binds_are_untouched(self):
        for text in ("А. С. Пушкин", "№ 0001-2", "100 руб.", "Москва — столица",
                     "стр. 15", "и т. д."):
            chunks = render._bind_chunks(text)
            self.assertEqual(len(chunks), 1, text)
            self.assertEqual(render._chunk_text(chunks[0]), text)

    def test_real_point_two_has_no_ragged_row(self):
        rows = self.rows("2. " + REAL_POINT_TWO)
        self.assertGreater(len(rows), 3)
        for number, row in enumerate(rows[:-1]):
            limit = self.first_width if number == 0 else self.max_width
            width = self.draw.textlength(render._row_text(row), font=self.font)
            self.assertGreaterEqual(
                width, limit * render.DENSITY_FILL_MIN,
                f"строка {number}: {int(width)} из {limit} — "
                f"«…{render._row_text(row)[-60:]}»")

    def test_text_is_not_lost(self):
        rows = self.rows("2. " + REAL_POINT_TWO)
        joined = " ".join(" ".join(render._row_text(row).split())
                          for row in rows)
        self.assertEqual(joined, " ".join(("2. " + REAL_POINT_TWO).split()))

    def test_all_six_documents_render_without_ragged_rows(self):
        """Контрольный рендер шести постановлений выгрузки (решение `fix_bind`).

        Золотые образцы — файлы «ИИ-поля.json» дела №1: этап 1, подэтапы
        2.1–2.4 и этап 3. До правки пункт 2 постановления 0001-6 обрывался на
        844 px из 1354; рваных строк не должно быть ни в одном документе.
        """
        fields = [_fields("Этап 1 — принятие"), _fields("Этап 2.1 — видеофиксация"),
                  _fields("Этап 2.2 — истребование"), _fields("Этап 2.3 — допрос"),
                  _fields("Этап 2.4 — возбуждение УД"), _fields("Этап 3 — итог")]
        fields = [data for data in fields if data is not None]
        if not fields:
            # Золотые образцы — выгрузка дела из /tmp: песочница её не хранит,
            # поэтому на чистой машине тест пропускается, а не падает.
            self.skipTest("нет выгрузки «ИИ-поля.json» (папка /tmp очищена)")
        checked = 0
        for data in fields:
            doc = gdata.PostanovlenieProkurora.from_dict(data)
            for index, point in enumerate(doc.decision_points(), start=1):
                text = f"{index}. {point}"
                rows = self.rows(text)
                for number, row in enumerate(rows[:-1]):
                    limit = self.first_width if number == 0 else self.max_width
                    width = self.draw.textlength(render._row_text(row),
                                                 font=self.font)
                    self.assertGreaterEqual(width, limit * 0.62,
                                            f"{data.get('doc_number')} п.{index} "
                                            f"строка {number}: {int(width)}")
                checked += 1
        self.assertGreaterEqual(checked, 4)


def _fields(stage_folder: str):
    """«ИИ-поля.json» этапа из выгрузки, если песочница ещё хранит /tmp."""
    path = (Path("/tmp/ps70/Постановление/Обращение №1/0001") / stage_folder
            / "ИИ-поля.json")
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


# --------------------------------------------------------------------------- #
#  3b. Двойная дата обращения (решение `strip_established_date`)
# --------------------------------------------------------------------------- #

class EstablishedDateTests(unittest.TestCase):
    """Ведущая дата «УСТАНОВИЛ» срезается, если равна дате обращения."""

    def test_numeric_date_is_stripped(self):
        out = gdata.strip_leading_appeal_date(REAL_ESTABLISHED, "28.11.2026")
        self.assertTrue(out.startswith("В Офис Генерального прокурора"))
        self.assertNotIn("28.11.2026", out.split(".", 1)[0])

    def test_spelled_date_is_stripped(self):
        out = gdata.strip_leading_appeal_date(
            "28 ноября 2026 года в Офис Генерального прокурора поступило "
            "обращение гражданина.", "28.11.2026")
        self.assertTrue(out.startswith("В Офис Генерального прокурора"))

    def test_other_date_is_kept(self):
        text = ("30.11.2026 сотрудник не предоставил видеозапись "
                "процессуального действия.")
        self.assertEqual(gdata.strip_leading_appeal_date(text, "28.11.2026"),
                         text)

    def test_no_date_means_no_change(self):
        text = "В Офис Генерального прокурора поступило обращение гражданина."
        self.assertEqual(gdata.strip_leading_appeal_date(text, "28.11.2026"),
                         text)
        self.assertEqual(gdata.strip_leading_appeal_date(text, ""), text)

    def test_only_the_leading_date_is_touched(self):
        text = ("28.11.2026 поступило обращение; 30.11.2026 сотрудник "
                "задержан без оснований.")
        out = gdata.strip_leading_appeal_date(text, "28.11.2026")
        self.assertIn("30.11.2026", out)

    def test_date_only_text_is_kept(self):
        self.assertEqual(gdata.strip_leading_appeal_date("28.11.2026",
                                                         "28.11.2026"),
                         "28.11.2026")

    def test_facts_text_of_the_real_document_has_no_double_date(self):
        data = _fields("Этап 3 — итог")
        if data is None:
            self.skipTest("выгрузка /tmp/ps70 недоступна в этой песочнице")
        doc = gdata.PostanovlenieProkurora.from_dict(data)
        facts = doc.facts_text()
        self.assertTrue(facts.startswith("В Офис Генерального прокурора"),
                        facts[:80])
        self.assertEqual(facts.count("28.11.2026 в Офис"), 0)

    def test_facts_text_uses_the_helper(self):
        body = _method(_src(DATA), "facts_text")
        self.assertIn("strip_leading_appeal_date", body)
        self.assertIn('self.get("appeal_date")', body)


# --------------------------------------------------------------------------- #
#  Промт 1.43, выпуск 2.27.0, changelog и README
# --------------------------------------------------------------------------- #

class Prompt143Tests(unittest.TestCase):
    """Промт 1.43: те же правила, что и код v71."""

    def setUp(self):
        self.path = PROMPTS / "promt 1.43.txt"
        self.assertTrue(self.path.is_file())
        self.text = self.path.read_text(encoding="utf-8")

    def test_version_marker(self):
        self.assertIn("Версия промта: 1.43.", self.text)

    def test_service_markers_are_kept(self):
        for marker in (ogp_chain.CLARIFY_START, ogp_chain.CLARIFY_END,
                       ogp_chain.PLAN_START, ogp_chain.PLAN_END):
            self.assertIn(marker, self.text)

    def test_enough_rule(self):
        self.assertIn("Сведений достаточно: уточнение не требуется", self.text)
        self.assertIn("БЕЗ номера вопроса", self.text)
        self.assertIn("сам закрывает окно «Уточнение»", self.text)

    def test_plan_rule(self):
        self.assertIn("МАРКЕРЫ И НУМЕРАЦИЯ ОБЯЗАТЕЛЬНЫ", self.text)
        self.assertIn("номера ставит сам по порядку строк", self.text)

    def test_established_date_rule(self):
        self.assertIn("НЕ начинается датой обращения", self.text)
        self.assertIn("Постановление_70.7z", self.text)

    def test_no_cjk(self):
        self.assertEqual(re.findall(r"[\u4e00-\u9fff\u3040-\u30ff]", self.text),
                         [])


class ReleaseV71Tests(unittest.TestCase):
    """Отметки выпуска в ЭТОЙ папке: 2.27.0 / `universal-embedded-v71`."""

    def test_version_is_bumped(self):
        # v78: папка несёт выпуск 2.35.0 / `universal-embedded-v79`; прежние
        # метки v71 остаются только в истории (README, changelog).
        self.assertIn('CURRENT_VERSION = "2.48.0"', _src("config.py"))
        self.assertIn("universal-embedded-v92", _src("diagnostics.py"))
        self.assertIn('release="universal-embedded-v92"',
                      _src("native_browser.py"))
        build = _src("СБОРКА_NUITKA.txt")
        self.assertIn("2.48.0.0", build)
        self.assertIn("TestLegalUniversal_v92", build)
        script = _src("build_nuitka_standalone.ps1")
        self.assertIn('"--file-version=2.48.0.0"', script)
        self.assertIn('"--product-version=2.48.0.0"', script)

    def test_changelog_describes_v71(self):
        notes = (ROOT / "ИСПРАВЛЕНИЯ_v71.md").read_text(encoding="utf-8")
        for mark in ("Постановление_70.7z", "close_enough", "wait_like_intake",
                     "tolerant_plus_sample_plus_retry", "fix_bind",
                     "strip_established_date", "2.27.0", "promt 1.43.txt",
                     "test_v71_feedback.py", "Marcus Nomad", "1524",
                     "844", "===ПЛАН ЭТАПА 2===", "Сведений достаточно",
                     "gov.adaptive.retry", "BIND_CHUNK_MAX_CHARS"):
            self.assertIn(mark, notes, mark)

    def test_readme_documents_v71(self):
        readme = _src("README.md")
        for mark in ("2.27.0", "universal-embedded-v71", "promt 1.43.txt",
                     "test_v71_feedback.py", "Постановление_70.7z",
                     "close_enough", "wait_like_intake", "fix_bind"):
            self.assertIn(mark, readme, mark)
        # v72: заголовок README описывает ТЕКУЩИЙ выпуск (теперь v72), поэтому
        # здесь проверяется только место раздела v71 в истории — после v72 и
        # до v70.
        self.assertLess(readme.index("**v72**"), readme.index("**v71**"))
        self.assertLess(readme.index("**v71**"), readme.index("**v70**"))

    def test_no_cjk_in_the_new_files(self):
        rx = re.compile(r"[\u4e00-\u9fff\u3040-\u30ff]")
        for name in ("tests/test_v71_feedback.py", "ИСПРАВЛЕНИЯ_v71.md",
                     "README.md", UI, MAIN, DATA, CASE, CHAIN, RENDER):
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertEqual(rx.findall(text), [], name)


if __name__ == "__main__":
    unittest.main()
