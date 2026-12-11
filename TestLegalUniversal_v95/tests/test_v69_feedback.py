"""tests/test_v69_feedback.py — выпуск 2.25.0 (`universal-embedded-v69`).

Обратная связь пользователя по выгрузке **`Обратная свзять по 68 версии.7z`**
(дело Mekyla Barbosov, ID 15902, против Генерального прокурора штата San
Andreas; прокурор Jonathan Raine, 198632) и одна находка агента, принятая
пользователем. Шесть решений пользователя (опрос 03.11.2026):

1. `send_banner` — окно «Уточнение» открывается при отправке заявки с плашкой
   «Заявка отправлена в HH:MM:SS — ждём ответ ИИ…»; «Отправить ответы» и
   «Повторить уточнение» заблокированы до ответа, «Достаточно» (`cap5`)
   доступна всегда; по ответу плашка сменяется вопросами.
2. `both` — терпимый разбор блока вопросов (мягкие заголовки, вопросы без
   нумерации, варианты без дефиса) И дословный образец блока в заявку
   «Уточнение 2.N-2.txt» + новый `promt 1.41.txt`.
3. `wide_one_row` — окно «Постановления»: ширина `max(1500, 1.2 × форма)` в
   пределах экрана, список 260–300 px, кнопки в один ряд.
4. `fit_width` — страница при открытии по ширине области просмотра
   (вертикальная прокрутка); «По размеру» = «страница целиком» (v67); «−/+» и
   колесо как сейчас.
5. `current_stage` — перечитывать папку при каждом открытии окна и при смене
   обращения; выбранным показывать документ ТЕКУЩЕГО подэтапа/этапа, иначе
   последний напечатанный.
6. `allow_position` — «В отношении» принимает должность/орган (до 8 слов, без
   признаков анкеты); должность/отдел/ID стираются только когда поле
   действительно пустое или анкетное.

PyQt6 в окружении нет, поэтому UI-правки проверены по исходнику
(`ast.get_source_segment`), а чистые функции (`fit_width_scale`,
`fit_page_scale`, `is_subject_name`) — исполнением: их текст извлекается из
исходника и выполняется в отдельном пространстве имён вместе с константами.
"""

from __future__ import annotations

import ast
import re
import time
import unittest
from pathlib import Path

import gov_case as gc
import ogp_chain
import ogp_stages
import postanovlenie_prokuror_data as gdata
from test_v68_adaptive import (
    CLARIFY_ANSWER, GOVERNOR_NOTES, STAGE1_ANSWER, _case, _done_step, _method,
    _src,
)

ROOT = Path(__file__).resolve().parent.parent
PROMPTS = ROOT.parent / "Для новой версии" / "Текущий промт"

UI = "postanovlenie_prokuror_ui.py"
MAIN = "main.py"


# --------------------------------------------------------------------------- #
#  Золотой образец: реальный ответ ИИ из выгрузки «Обратная свзять по 68 версии.7z»
# --------------------------------------------------------------------------- #

#: Блок уточнения ровно так, как его напечатал ИИ в выгрузке 68: заголовки БЕЗ
#: «===», четыре вопроса БЕЗ нумерации, метка «[тип: …]» в конце строки
#: вопроса, варианты БЕЗ дефиса, затем «===КОНЕЦ ОТВЕТА===» и хвосты эха чата
#: («Перейти к предыдущему запросу», имена вложений). Разбор v68 на таком
#: ответе давал ноль вопросов, и окно «Уточнение» оставалось пустым.
REAL_CLARIFY_ANSWER = """УТОЧНЕНИЕ ЭТАПА
Какой результат получен из электронного архива и документооборота Офиса Генерального прокурора по постановлению № 0001-2 об истребовании действующей редакции Устава ОГП? [тип: один вариант]
Подтверждена новая действующая редакция Устава ОГП от 28.11.2026 (Постановление № 489), в которой должность Старшего прокурора закреплена в ст. 2.1, а должность Советника Генерального прокурора и подпункт «у» ст. 3.6 отсутствуют
Подтверждено, что продолжает действовать оспариваемая заявителем редакция Устава ОГП без должности Старшего прокурора и с подпунктом «у» статьи 3.6
Истребованные документы в установленный 24-часовой срок не представлены
Имеются ли в системе документооборота ОГП приказы или постановления Генерального прокурора о делегировании Советникам Генерального прокурора полномочий по ограничению прокурорского надзора в порядке части 6 статьи 18 Закона «О деятельности офиса Генерального прокурора штата San-Andreas»? [тип: один вариант]
Нет, такие акты отсутствуют, поскольку должность Советника Генерального прокурора в действующей системе ОГП не предусмотрена
Нет, делегирование оформлено не было, Советники действовали исключительно на основании текста прежнего Устава
Да, имеется официальный распорядительный акт Генерального прокурора о делегировании указанных полномочий
Установлены ли в ходе проверки признаки должностного правонарушения со стороны Генерального прокурора при утверждении оспариваемой редакции Устава, требующие инициирования расследования через получение ордера Access to Investigation (AI) в порядке пункта «а» части 1 статьи 7 Закона «О системе ордеров штата San-Andreas»? [тип: один вариант]
Нет, выявленные заявителем противоречия устранены принятием новой редакции Устава от 28.11.2026, основания для расследования в отношении Генерального прокурора отсутствуют
Да, имеются признаки нарушения законодательства при утверждении акта, требуется получение ордера AI у Губернатора, Вице-Губернатора или Верховного Суда
Требуется дополнительный опрос (допрос) должностных лиц ОГП для установления обстоятельств утверждения редакции
Укажите реквизиты нормативного правового акта (номер, дату и подписанта), которым утверждена фактически действующая на момент проверки редакция Устава ОГП, если они отличаются от Постановления Генерального прокурора Pravik Killaz № 489 от 28.11.2026 [тип: свободный ответ]
КОНЕЦ УТОЧНЕНИЯ
===КОНЕЦ ОТВЕТА===
Перейти к предыдущему запросу
Memphis.pdf
Шаблон.txt
"""


# --------------------------------------------------------------------------- #
#  Исполнение чистых функций UI без импорта PyQt6
# --------------------------------------------------------------------------- #

def _load_ui_pure(*names) -> dict:
    """Выполняет константы и чистые функции из UI-исходника без PyQt6.

    Модуль `postanovlenie_prokuror_ui` импортирует PyQt6 на верхнем уровне,
    поэтому импортировать его в окружении нельзя. Но `fit_width_scale`,
    `fit_page_scale` и константы `DOCS_*` / `CLARIFY_*` от PyQt6 не зависят:
    извлекаем их текст из AST и выполняем в чистом пространстве имён.
    """
    source = _src(UI)
    tree = ast.parse(source)
    wanted_funcs = set(names)
    ns: dict = {}
    pieces: list = []
    for node in tree.body:
        if isinstance(node, ast.Assign):
            targets = [t.id for t in node.targets if isinstance(t, ast.Name)]
            if any(name.startswith(("DOCS_", "CLARIFY_")) for name in targets):
                pieces.append(ast.get_source_segment(source, node))
        elif isinstance(node, ast.FunctionDef) and node.name in wanted_funcs:
            pieces.append(ast.get_source_segment(source, node))
    exec("\n\n".join(piece for piece in pieces if piece), ns)  # noqa: S102
    missing = [name for name in names if name not in ns]
    if missing:
        raise AssertionError(f"в UI-исходнике нет: {missing}")
    return ns


# --------------------------------------------------------------------------- #
#  1. Терпимый разбор блока (решение `both`, часть «разбор»)
# --------------------------------------------------------------------------- #

class ClarifyParseV69Tests(unittest.TestCase):
    """Разбор отвечает на реальный блок из выгрузки 68 (решение `both`)."""

    def test_real_answer_parses_four_questions(self):
        questions = ogp_chain.parse_questions(REAL_CLARIFY_ANSWER)
        self.assertEqual(len(questions), 4)
        self.assertEqual([q["type"] for q in questions],
                         ["single", "single", "single", "free"])
        self.assertEqual([len(q["options"]) for q in questions], [3, 3, 3, 0])

    def test_real_answer_is_present_and_closed(self):
        self.assertTrue(ogp_chain.questions_present(REAL_CLARIFY_ANSWER))
        self.assertTrue(ogp_chain.clarify_end_present(REAL_CLARIFY_ANSWER))
        self.assertTrue(ogp_chain.clarify_lines(REAL_CLARIFY_ANSWER))

    def test_bare_headers_without_equals_are_found(self):
        # Заголовки без «===» — ровно то, что напечатал ИИ в выгрузке 68.
        self.assertNotIn("===", REAL_CLARIFY_ANSWER.split("===КОНЕЦ ОТВЕТА===")[0])
        body = ogp_chain.clarify_lines(REAL_CLARIFY_ANSWER)
        self.assertTrue(any("архива" in line for line in body))

    def test_unnumbered_questions_are_split(self):
        # Вопросы без нумерации: новый вопрос начинается со строки с «[тип: …]».
        # Метка типа в текст вопроса не попадает. Первые три — вопросы со «?»,
        # четвёртый — свободный ответ, сформулированный повелительно («Укажите
        # реквизиты …»), поэтому «?» в конце у него нет.
        questions = ogp_chain.parse_questions(REAL_CLARIFY_ANSWER)
        for question in questions:
            self.assertNotIn("[тип:", question["text"])
            self.assertTrue(question["text"].strip())
        for question in questions[:3]:
            self.assertTrue(question["text"].rstrip().endswith("?"),
                            question["text"][-40:])
        self.assertIn("Укажите реквизиты", questions[3]["text"])

    def test_options_without_dash_are_collected(self):
        # Варианты напечатаны обычными строками, без дефиса.
        first = ogp_chain.parse_questions(REAL_CLARIFY_ANSWER)[0]
        self.assertEqual(len(first["options"]), 3)
        self.assertTrue(any("28.11.2026" in option for option in first["options"]))

    def test_echo_tails_are_cut_from_the_block(self):
        # Хвосты эха чата не должны попасть ни в вопросы, ни в варианты.
        questions = ogp_chain.parse_questions(REAL_CLARIFY_ANSWER)
        blob = " ".join(
            [q["text"] for q in questions]
            + [option for q in questions for option in q["options"]])
        for tail in ("Перейти к предыдущему запросу", "Memphis.pdf",
                     "Шаблон.txt"):
            self.assertNotIn(tail, blob)

    def test_strict_markers_still_parse(self):
        # Образец v68 (с «===» и нумерацией) по-прежнему разбирается.
        questions = ogp_chain.parse_questions(CLARIFY_ANSWER)
        self.assertEqual(len(questions), 3)
        self.assertEqual([q["type"] for q in questions],
                         ["single", "multi", "free"])

    def test_declared_type_reads_the_mark(self):
        self.assertEqual(ogp_chain.declared_type("Вопрос? [тип: один вариант]"),
                         ogp_chain.QUESTION_SINGLE)
        self.assertEqual(
            ogp_chain.declared_type("Вопрос? [тип: несколько вариантов]"),
            ogp_chain.QUESTION_MULTI)
        self.assertEqual(
            ogp_chain.declared_type("Вопрос? [тип: свободный ответ]"),
            ogp_chain.QUESTION_FREE)

    def test_plan_soft_headers_parse(self):
        # Блок плана с «голыми» заголовками тоже разбирается (решение `both`).
        bare = ("ПЛАН ЭТАПА 2\n"
                "1. Об истребовании информации — материалы получены\n"
                "2. Об отказе в удовлетворении обращения — законность подтверждена\n"
                "КОНЕЦ ПЛАНА\n===КОНЕЦ ОТВЕТА===")
        self.assertTrue(ogp_chain.plan_present(bare))
        self.assertTrue(ogp_chain.plan_end_present(bare))
        steps = ogp_chain.parse_plan(bare)
        self.assertEqual(len(steps), 2)

    def test_empty_block_is_present_but_unparsed(self):
        # Заголовок есть, тела нет: блок «присутствует», но вопросов ноль —
        # это кривой блок, а не «сведений достаточно».
        broken = "===УТОЧНЕНИЕ ЭТАПА===\n===КОНЕЦ УТОЧНЕНИЯ===\n===КОНЕЦ ОТВЕТА==="
        self.assertTrue(ogp_chain.questions_present(broken))
        self.assertEqual(ogp_chain.parse_questions(broken), [])

    def test_enough_line_has_no_block(self):
        enough = ("Сведений достаточно: уточнение не требуется. Всё есть в деле.\n"
                  "===КОНЕЦ ОТВЕТА===")
        self.assertFalse(ogp_chain.questions_present(enough))
        self.assertEqual(ogp_chain.parse_questions(enough), [])


# --------------------------------------------------------------------------- #
#  2. Дословный образец блока в заявке (решение `both`, часть «образец»)
# --------------------------------------------------------------------------- #

class ClarifyRequestSampleTests(unittest.TestCase):
    """Заявка уточнения несёт образец блока дословно (как заявка этапа 1 в v67)."""

    def setUp(self):
        self.case = _case()
        _done_step(self.case, 1, title="Об истребовании информации")
        self.request = gc.clarify_request(self.case, "2.1", "Marcus Nomad")

    def test_request_contains_the_verbatim_sample(self):
        self.assertIn(ogp_chain.CLARIFY_START, self.request)
        self.assertIn(ogp_chain.CLARIFY_END, self.request)
        self.assertIn("[тип: один вариант]", self.request)
        self.assertIn("[тип: несколько вариантов]", self.request)
        self.assertIn("[тип: свободный ответ]", self.request)
        self.assertIn("ФОРМАТ ОТВЕТА — скопируй эти строки ПОСИМВОЛЬНО:",
                      self.request)

    def test_request_lists_the_block_requirements(self):
        self.assertIn("ТРЕБОВАНИЯ К БЛОКУ ВОПРОСОВ:", self.request)
        # Шесть пунктов: «===» обязательны, нумерация, тип в конце строки,
        # варианты через дефис, юридические последствия, ничего лишнего.
        for mark in ("три знака «=»", "НУМЕРОВАННОЙ строкой",
                     "в конце строки вопроса", "через дефис",
                     "юридическими последствиями", "ничего кроме вопросов"):
            self.assertIn(mark, self.request)

    def test_request_enough_line_is_worded_as_in_prompt(self):
        self.assertIn("Сведений достаточно: уточнение не требуется",
                      self.request)

    def test_only_clarify_markers_leak_into_the_request(self):
        # Правило v44: заявка не содержит маркеров ответа. Исключение v69 —
        # дословный образец блока уточнения (два его маркера). Маркеров
        # постановления, плана, цепочек и «КОНЕЦ ОТВЕТА» в заявке нет.
        forbidden = (
            ogp_chain.PLAN_START, ogp_chain.PLAN_END,
            "===ПОСТАНОВЛЕНИЕ===", "===КОНЕЦ ПОСТАНОВЛЕНИЯ===",
            "===ЦЕПОЧКИ ЭТАПА 2===", "===КОНЕЦ ЦЕПОЧЕК===",
            "===КОНЕЦ ОТВЕТА===",
        )
        for marker in forbidden:
            self.assertNotIn(marker, self.request)


# --------------------------------------------------------------------------- #
#  3. Плашка ожидания и честные подписи (решение `send_banner`)
# --------------------------------------------------------------------------- #

class SendBannerTests(unittest.TestCase):
    """Окно «Уточнение» не пустое до ответа и не зовёт нажать нажатую кнопку."""

    def test_send_marks_waiting_before_showing(self):
        body = _method(_src(UI), "_send_clarify_request")
        self.assertIn("_clarify_waiting", body)
        self.assertIn('"sent_at"', body)
        # Плашка ставится ДО показа окна.
        self.assertLess(body.index("_clarify_waiting ="),
                        body.index("show_clarify("))

    def test_waiting_helper_has_a_timeout(self):
        helper = _method(_src(UI), "_clarify_waiting_for")
        self.assertIn("CLARIFY_WAIT_TIMEOUT", helper)
        self.assertIn("_clarify_waiting = {}", helper)
        ns = _load_ui_pure()
        self.assertGreater(ns["CLARIFY_WAIT_TIMEOUT"], 0)

    def test_buttons_locked_while_waiting(self):
        buttons = _method(_src(UI), "_refresh_clarify_buttons")
        # «Отправить ответы» и «Повторить» ждут ответа, стоп-кран — нет.
        self.assertIn("not waiting", buttons)
        self.assertIn("self.clarify_send_btn.setEnabled(", buttons)
        self.assertIn("self.clarify_retry_btn.setEnabled(", buttons)
        self.assertIn(
            "self.clarify_enough_btn.setEnabled(bool(kind) and not enough)",
            buttons)
        self.assertNotIn("not waiting", buttons.split("clarify_enough_btn")[1])

    def test_note_clarify_answer_clears_the_banner(self):
        note = _method(_src(UI), "note_clarify_answer")
        self.assertIn("_clarify_waiting = {}", note)
        self.assertIn("_refresh_clarify_window", note)
        # main снимает плашку до перерисовки окна.
        clarify = _method(_src(MAIN), "_apply_gov_clarify")
        self.assertIn("note_clarify_answer", clarify)
        self.assertLess(clarify.index("note_clarify_answer"),
                        clarify.index("apply_clarify_answer"))

    def test_empty_note_covers_four_cases(self):
        note = _method(_src(UI), "_clarify_empty_note")
        for mark in ("waiting", "unparsed", "enough",
                     "Вопросов пока нет"):
            self.assertIn(mark, note)

    def test_status_text_covers_waiting_and_unparsed(self):
        status = _method(_src(UI), "_clarify_status_text")
        self.assertIn("waiting", status)
        self.assertIn("unparsed", status)
        self.assertIn("ждём ответ ии", status.lower())

    def test_head_shows_the_waiting_banner(self):
        refresh = _method(_src(UI), "_refresh_clarify_window")
        self.assertIn("waiting", refresh)
        # Строка заголовка собрана f-конкатенацией, поэтому проверяем хвост.
        self.assertIn("ждём ответ ии", refresh.lower())

    def test_apply_clarify_answer_splits_unparsed_and_enough(self):
        broken = "===УТОЧНЕНИЕ ЭТАПА===\n===КОНЕЦ УТОЧНЕНИЯ===\n===КОНЕЦ ОТВЕТА==="
        enough = "Сведений достаточно: уточнение не требуется.\n===КОНЕЦ ОТВЕТА==="
        good = ("===УТОЧНЕНИЕ ЭТАПА===\n"
                "1. Пояснение получено? [тип: один вариант]\n- Да\n- Нет\n"
                "===КОНЕЦ УТОЧНЕНИЯ===\n===КОНЕЦ ОТВЕТА===")

        case = _case()
        _done_step(case, 1, title="Об истребовании информации")
        case.apply_clarify_answer("2.1", good)
        data = ogp_stages.clarify_data(case, "2.1")
        self.assertEqual(len(ogp_stages.clarify_rounds(case, "2.1")), 1)
        self.assertNotIn("unparsed", data)
        self.assertNotIn("enough", data)

        case2 = _case()
        _done_step(case2, 1, title="Об истребовании информации")
        case2.apply_clarify_answer("2.1", enough)
        data2 = ogp_stages.clarify_data(case2, "2.1")
        self.assertEqual(len(ogp_stages.clarify_rounds(case2, "2.1")), 0)
        self.assertTrue(data2.get("enough"))
        self.assertFalse(ogp_stages.clarify_unparsed(case2, "2.1"))

        case3 = _case()
        _done_step(case3, 1, title="Об истребовании информации")
        case3.apply_clarify_answer("2.1", broken)
        data3 = ogp_stages.clarify_data(case3, "2.1")
        self.assertEqual(len(ogp_stages.clarify_rounds(case3, "2.1")), 0)
        self.assertTrue(ogp_stages.clarify_unparsed(case3, "2.1"))
        self.assertTrue(ogp_stages.clarify_unparsed_text(case3, "2.1"))
        self.assertNotIn("enough", data3)
        self.assertTrue(ogp_stages.node_state(case3, "2.1")
                        ["clarify"]["unparsed"])

    def test_set_clarify_answers_keeps_free_input_without_rounds(self):
        # Свободный ввод прокурора не теряется, когда раунда с вопросами нет.
        case = _case()
        _done_step(case, 1, title="Об истребовании информации")
        case.apply_clarify_answer(
            "2.1", "Сведений достаточно: уточнение не требуется.")
        self.assertEqual(len(ogp_stages.clarify_rounds(case, "2.1")), 0)
        result = case.set_clarify_answers("2.1", [], known=GOVERNOR_NOTES)
        rounds = ogp_stages.clarify_rounds(case, "2.1")
        self.assertTrue(result)
        self.assertEqual(len(rounds), 1)
        self.assertEqual(rounds[0]["known"], GOVERNOR_NOTES)
        # Пометка «достаточно» снята — прокурор ввёл сведения.
        self.assertFalse(ogp_stages.clarify_data(case, "2.1").get("enough"))

    def test_set_clarify_answers_empty_without_rounds_is_noop(self):
        case = _case()
        _done_step(case, 1, title="Об истребовании информации")
        case.apply_clarify_answer(
            "2.1", "Сведений достаточно: уточнение не требуется.")
        self.assertFalse(case.set_clarify_answers("2.1", [], known=""))
        self.assertEqual(len(ogp_stages.clarify_rounds(case, "2.1")), 0)

    def test_main_reports_the_unparsed_block(self):
        clarify = _method(_src(MAIN), "_apply_gov_clarify")
        self.assertIn("clarify_unparsed", clarify)
        self.assertIn("gov.clarify.unparsed", clarify)
        self.assertIn("блок вопросов не разобрался", clarify)

    def test_stop_valve_shares_the_answers_row(self):
        """v85 (п.3): стоп-кран — в ОДНОМ ряду с кнопкой ответа на вопросы.

        Прежний пин v69 требовал для стоп-крана отдельного ряда `stop` на всю
        ширину окна: в v68 три кнопки в ряду обрезали подпись при ширине окна
        620 px. Пункт 3 «Обратная связь.docx» из выгрузки
        «Постановление_85.7z» (решение пользователя `silent_after_send`)
        вернул стоп-кран в ряд кнопок — с v70 окно не уже
        CLARIFY_WINDOW_MIN_WIDTH (780 px), а подпись растягивает ряд
        (`addWidget(..., 1)`), поэтому обрезания нет.
        """
        build = _method(_src(UI), "_build_clarify_window")
        self.assertIn("QHBoxLayout()", build)
        self.assertIn("clarify_enough_btn", build)
        self.assertIn("buttons.addWidget(self.clarify_enough_btn, 1)", build)
        self.assertNotIn("stop = QHBoxLayout()", build)
        self.assertNotIn("stop.addWidget", build)
        # Порядок ряда: «Отправить ответы» → «Достаточно…» → «Повторить».
        send = build.index("buttons.addWidget(self.clarify_send_btn)")
        enough = build.index("buttons.addWidget(self.clarify_enough_btn, 1)")
        retry = build.index("buttons.addWidget(self.clarify_retry_btn)")
        self.assertLess(send, enough)
        self.assertLess(enough, retry)

    def test_clarify_window_is_wide_enough(self):
        place = _method(_src(UI), "_place_clarify_window")
        self.assertIn("CLARIFY_WINDOW_MIN_WIDTH", place)
        self.assertIn("CLARIFY_WINDOW_WIDTH_FACTOR", place)
        ns = _load_ui_pure()
        self.assertGreaterEqual(ns["CLARIFY_WINDOW_MIN_WIDTH"], 780)


# --------------------------------------------------------------------------- #
#  4. Окно «Постановления»: ширина, масштаб, перечитывание (`wide_one_row`,
#     `fit_width`, `current_stage`)
# --------------------------------------------------------------------------- #

class DocsWindowTests(unittest.TestCase):

    def test_fit_width_scale_fills_the_viewport(self):
        ns = _load_ui_pure("fit_width_scale", "fit_page_scale")
        fit_width = ns["fit_width_scale"]
        fit_page = ns["fit_page_scale"]
        # А4 при 200 dpi = 1654 × 2339 px; область просмотра ~1400 px.
        width_zoom = fit_width(1654, 1400)
        self.assertAlmostEqual(width_zoom, 1400 / 1654, places=6)
        self.assertGreater(width_zoom, 0.8)
        # Для сравнения: «страница целиком» (v67) давала ~0.30 — текст не
        # прочитать (журнал выгрузки 68: percent=26/32).
        page_zoom = fit_page(1654, 2339, 1400, 700)
        self.assertLess(page_zoom, 0.35)
        self.assertGreater(width_zoom, page_zoom * 2)

    def test_fit_width_scale_clamps_and_guards(self):
        ns = _load_ui_pure("fit_width_scale")
        fit_width = ns["fit_width_scale"]
        self.assertEqual(fit_width(0, 1000), 1.0)
        self.assertEqual(fit_width(1000, 0), 1.0)
        # Не крупнее 100 % и не мельче DOCS_MIN_ZOOM.
        self.assertLessEqual(fit_width(500, 5000), ns["DOCS_MAX_FIT_ZOOM"])
        self.assertGreaterEqual(fit_width(100000, 100), ns["DOCS_MIN_ZOOM"])

    def test_default_fit_mode_is_width(self):
        # `__init__` в модуле несколько, поэтому ищем по всему исходнику.
        self.assertIn("self._docs_fit_mode = DOCS_FIT_WIDTH", _src(UI))

    def test_fit_zoom_branches_on_mode(self):
        zoom = _method(_src(UI), "_docs_fit_zoom")
        self.assertIn("DOCS_FIT_PAGE", zoom)
        self.assertIn("fit_width_scale(", zoom)
        self.assertIn("fit_page_scale(", zoom)

    def test_zoom_buttons_switch_modes(self):
        ui = _src(UI)
        self.assertIn("По ширине", ui)
        self.assertIn("По размеру", ui)
        self.assertIn("def _docs_zoom_fit_width", ui)
        reset = _method(ui, "_docs_zoom_reset")
        self.assertIn("DOCS_FIT_PAGE", reset)
        fitw = _method(ui, "_docs_zoom_fit_width")
        self.assertIn("DOCS_FIT_WIDTH", fitw)

    def test_window_is_wide_with_one_row_of_buttons(self):
        ui = _src(UI)
        ns = _load_ui_pure()
        self.assertEqual(ns["DOCS_WINDOW_MIN_WIDTH"], 1500)
        self.assertAlmostEqual(ns["DOCS_WINDOW_WIDTH_FACTOR"], 1.2)
        place = _method(ui, "_place_docs_window")
        self.assertIn("DOCS_WINDOW_MIN_WIDTH", place)
        self.assertIn("DOCS_WINDOW_WIDTH_FACTOR", place)

    def test_list_width_narrowed(self):
        ns = _load_ui_pure()
        self.assertEqual(ns["DOCS_LIST_MIN_WIDTH"], 260)
        self.assertEqual(ns["DOCS_LIST_MAX_WIDTH"], 300)
        build = _method(_src(UI), "_build_docs_window")
        self.assertIn("DOCS_LIST_MIN_WIDTH", build)
        self.assertIn("DOCS_LIST_MAX_WIDTH", build)

    def test_toggle_shows_window_before_refresh(self):
        toggle = _method(_src(UI), "_toggle_docs_window")
        # v69: сначала show(), потом force-refresh — иначе список пустой.
        # Ищем настоящий вызов (`self._refresh…`), а не упоминание в докстринге.
        self.assertLess(toggle.index("window.show()"),
                        toggle.index("self._refresh_docs_window(force=True)"))
        self.assertIn("self._place_docs_window()", toggle)

    def test_refresh_force_runs_before_show(self):
        refresh = _method(_src(UI), "_refresh_docs_window")
        # Guard «окно не видно» больше не отменяет принудительное обновление.
        self.assertIn("if not force and not window.isVisible()", refresh)

    def test_preferred_row_is_the_current_stage(self):
        row = _method(_src(UI), "_docs_preferred_row")
        self.assertIn("_active_node_kind", row)
        self.assertIn("clarify_target", row)
        # Иначе — последний напечатанный (список отсортирован по этапам).
        self.assertIn("len(items) - 1", row)

    def test_page_info_is_short_so_buttons_fit(self):
        show = _method(_src(UI), "_show_doc_page")
        self.assertIn('f"стр. {index + 1} из {len(pages)}"', show)
        self.assertIn("setToolTip", show)


# --------------------------------------------------------------------------- #
#  5. «В отношении» принимает должность и орган (`allow_position`)
# --------------------------------------------------------------------------- #

class AllowPositionTests(unittest.TestCase):

    POSITIONS = (
        "Генеральный прокурор штата San Andreas",
        "Вице-губернатор штата San Andreas",
        "Департамент полиции Лос-Сантоса",
        "Министр здравоохранения штата San Andreas",
        "Управление внутренних дел штата",
        "Федеральное бюро расследований",
        "Шериф округа Блэйн",
    )
    NAMES = ("Johnny Doe", "Mekyla Barbosov", "Президент", "Губернатор")
    ANKETA = (
        "удостоверение ID-Card №7977901",
        "не указан — не указан",
        "удо не видел (ID-Card",
        "Генеральный прокурор (исполняющий обязанности)",
        "не установлен",
        "Прокурор — Генеральный",
        "ID-Card 12345",
        "удостоверение прокурора",
    )

    def test_positions_are_valid_subjects(self):
        for value in self.POSITIONS:
            self.assertTrue(gdata.is_subject_name(value), value)

    def test_names_are_still_valid(self):
        for value in self.NAMES:
            self.assertTrue(gdata.is_subject_name(value), value)

    def test_anketa_is_dropped(self):
        for value in self.ANKETA:
            self.assertFalse(gdata.is_subject_name(value), value)

    def test_position_subject_helper(self):
        self.assertTrue(gdata.is_position_subject(
            "Генеральный прокурор штата San Andreas"))
        self.assertTrue(gdata.is_position_subject(
            "Департамент полиции Лос-Сантоса"))
        self.assertFalse(gdata.is_position_subject("Johnny Doe"))

    def test_hyphen_inside_a_word_is_allowed(self):
        # Дефис внутри слова («Вице-губернатор», «Лос-Сантоса») — не признак
        # анкеты, а отдельное тире-разделитель — признак.
        self.assertTrue(gdata.is_subject_name(
            "Вице-губернатор штата San Andreas"))
        self.assertFalse(gdata.is_subject_name("Прокурор — Генеральный"))

    def test_word_limit_is_eight(self):
        eight = "Генеральный прокурор штата San Andreas и его аппарат"
        self.assertEqual(len(eight.split()), 8)
        self.assertTrue(gdata.is_subject_name(eight))
        nine = eight + " округов"
        self.assertEqual(len(nine.split()), 9)
        self.assertFalse(gdata.is_subject_name(nine))

    def test_drop_placeholders_keeps_department_for_a_position(self):
        # Отдел/должность/ID стираются, только когда «В отношении» пустое или
        # анкетное — при должности они остаются.
        drop = _method(_src("postanovlenie_prokuror_data.py"),
                       "drop_placeholders")
        self.assertIn("if not is_subject_name(", drop)
        self.assertNotIn('if not (doc.get("subject_name") or "").strip()', drop)


# --------------------------------------------------------------------------- #
#  6. Выпуск 2.25.0, промт 1.41, README и changelog
# --------------------------------------------------------------------------- #

class ReleaseV69Tests(unittest.TestCase):

    def test_prompt_141_exists_next_to_untouched_140(self):
        new = PROMPTS / "promt 1.41.txt"
        old = PROMPTS / "promt 1.40.txt"
        self.assertTrue(new.is_file(), str(new))
        self.assertTrue(old.is_file(), str(old))
        self.assertIn("Версия промта: 1.41.", new.read_text(encoding="utf-8"))
        self.assertIn("Версия промта: 1.40.", old.read_text(encoding="utf-8"))

    def test_prompt_141_describes_v69(self):
        text = (PROMPTS / "promt 1.41.txt").read_text(encoding="utf-8")
        self.assertIn("8.1.3.1) УТОЧНЕНИЕ ЭТАПА И АДАПТАЦИЯ ЦЕПОЧКИ (v68–v69",
                      text)
        self.assertIn("ФОРМАТ ОТВЕТА — скопируй эти строки ПОСИМВОЛЬНО", text)
        # allow_position: должность/орган — законное значение «В отношении».
        self.assertIn("Генеральный прокурор штата San Andreas", text)
        self.assertIn("Департамент полиции Лос-Сантоса", text)
        # Маркеры клиента совпадают с промтом.
        for marker in (ogp_chain.CLARIFY_START, ogp_chain.CLARIFY_END,
                       ogp_chain.PLAN_START, ogp_chain.PLAN_END):
            self.assertIn(marker, text)

    def test_version_is_bumped(self):
        self.assertIn('CURRENT_VERSION = "2.48.0"', _src("config.py"))
        self.assertIn("universal-embedded-v92", _src("diagnostics.py"))
        self.assertIn('release="universal-embedded-v92"',
                      _src("native_browser.py"))
        script = _src("build_nuitka_standalone.ps1")
        self.assertIn('"--file-version=2.48.0.0"', script)
        self.assertIn('"--product-version=2.48.0.0"', script)
        build = _src("СБОРКА_NUITKA.txt")
        self.assertIn("2.48.0.0", build)
        self.assertIn("TestLegalUniversal_v92", build)

    def test_changelog_and_readme_describe_v69(self):
        notes = (ROOT / "ИСПРАВЛЕНИЯ_v69.md").read_text(encoding="utf-8")
        for mark in ("Обратная свзять по 68 версии.7z", "send_banner", "both",
                     "wide_one_row", "fit_width", "current_stage",
                     "allow_position", "promt 1.41.txt", "2.25.0",
                     "test_v69_feedback.py", "Mekyla Barbosov"):
            self.assertIn(mark, notes, mark)
        readme = _src("README.md")
        for mark in ("2.25.0", "universal-embedded-v69", "promt 1.41.txt",
                     "test_v69_feedback.py", "send_banner", "allow_position"):
            self.assertIn(mark, readme, mark)


if __name__ == "__main__":
    unittest.main()
