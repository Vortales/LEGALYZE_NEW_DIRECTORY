"""test_v67_chains.py — блок цепочек из выгрузки «Постановлени_67.7z».

Что случилось (сеанс `20261128-224545-10052-7831a5`, Win10, выпуск
`universal-embedded-v67`): этап 1 отработал штатно — дело создано на тексте
обращения, заявка ушла одна, документ этапа 1 напечатан (2 PNG), факты
записаны. Но блок вариантов цепочки ИИ прислала СВОИМИ маркерами:

    КОНЕЦ ПРОВЕРКИ
    ЦЕПОЧКА ЭТАПА 2                      ← не «===ЦЕПОЧКИ ЭТАПА 2===»
    ВАРИАНТ A — Полная проверка …        ← не «===ЦЕПОЧКА A: название===»
    ЗАЧЕМ: …
    Об истребовании информации — …
    КОНЕЦ ЦЕПОЧКИ ЭТАПА 2                ← не «===КОНЕЦ ЦЕПОЧЕК===»
    РЕКОМЕНДАЦИИ …

Разбор дал ноль вариантов: `work_chains = []`, `work_plan = []`,
`node_state("2.1")["can_run"] = False` с подсказкой «варианты цепочки этапа 2
от ИИ не получены», `chain_progress = []`, а в журнале два раза
`gov.intake.incomplete … chains=0`. Содержание ответа при этом хорошее — после
приведения трёх маркеров к формату промта тот же текст даёт 2 цепочки
(A — 7 шагов, B — 5 шагов).

Попутные находки того же разбора:

* `_CHAIN_START_SOFT` не был привязан к началу строки и матчился ВНУТРИ строки
  «КОНЕЦ **ЦЕПОЧКИ ЭТАПА 2**»: `chains_present()` отвечала «блок есть», а телом
  блока становился текст ПОСЛЕ него — рекомендации;
* «Об отмене постановления» не распознавалось видом шага (`STEP_WORDS["cancel"]`
  знал только «отмене действия» и «отмене правового»), из-за чего папка подэтапа
  называлась по запасной метке;
* `strip_service_blocks()` резала блок цепочек таким же непривязанным маркером:
  на ответе из выгрузки (7268 знаков) оставалось 3727 — строки вариантов и
  шагов СОХРАНЯЛИСЬ в тексте документа, а «РЕКОМЕНДАЦИИ» и «===КОНЕЦ ОТВЕТА===»
  исчезали; будь документ ПОСЛЕ блока цепочек, он был бы стёрт целиком.

Решения пользователя по этому разбору: `both` (чинить парсер И вписать
дословные маркеры в заявку проверки И выпустить промт 1.39), `single_chain`
(без маркеров варианта собирать одну цепочку «A» из строк шагов), `fix`
(привязать мягкий маркер к строке), `extend_words` (расширить слова вида
«отмена»), `fix_all` (маркеры блока цепочек в `strip_service_blocks` — по
строке и в обоих написаниях, а при отсутствии маркера конца вырезать только
сам блок, до ближайшей границы, а не до конца текста).
"""

from __future__ import annotations

import unittest
from pathlib import Path

import gov_case as gc
import ogp_chain
import ogp_stages
import postanovlenie_prokuror_data as gdata

ROOT = Path(__file__).resolve().parent.parent

#: Структура ответа из выгрузки «Постановлени_67.7z» (тексты сокращены,
#: маркеры, регистр и отсутствие «===» — как в сеансе).
AI_MARKERS_ANSWER = """ПРОВЕРКА ОБРАЩЕНИЯ
Состояние: Принято
Основание: статья 19, часть 2 Регламента — обращение принято к производству
Вид решения: О принятии обращения к собственному производству
Что проверить: личности, должности и полномочия сотрудников
КОНЕЦ ПРОВЕРКИ
ЦЕПОЧКА ЭТАПА 2
ВАРИАНТ A — Полная проверка с истребованием материалов, допросами и решениями
ЗАЧЕМ: Позволяет установить все обстоятельства дела, включая статус заявителя
Об истребовании информации — установить личности, должности и отделы сотрудников
Об истребовании видеофиксации — истребовать полные непрерывные видеозаписи
О возбуждении уголовного дела — возбудить дело по факту должностных преступлений
О вызове на допрос — вызвать на допрос сотрудника для получения объяснений
Об отмене постановления — инициировать отмену незаконного решения прокурора
О привлечении к ответственности — привлечь виновных либо передать обвинительное заключение в суд
ВАРИАНТ B — Ускоренная проверка по имеющимся и истребованным видеозаписям
ЗАЧЕМ: Позволяет оперативно разрешить обращение без проведения допросов
Об истребовании видеофиксации — истребовать полные видеозаписи процессуальных действий
Об истребовании информации — запросить кадровые данные и журнал вызовов
О возбуждении уголовного дела — возбудить производство при подтверждении признаков
Об отмене постановления — направить материалы для отмены решения прокурора
О передаче дела в суд — направить материалы уголовного дела в суд
КОНЕЦ ЦЕПОЧКИ ЭТАПА 2
РЕКОМЕНДАЦИИ
Немедленно истребовать и зафиксировать видеозаписи у сотрудников
Обратить особое внимание на статус сотрудника № 209571
КОНЕЦ РЕКОМЕНДАЦИЙ
===КОНЕЦ ОТВЕТА==="""

#: Тот же ответ, но маркерами промта 1.38/1.39 — прежний формат не ломается.
PROMPT_MARKERS_ANSWER = """===КОНЕЦ ПРОВЕРКИ===
===ЦЕПОЧКИ ЭТАПА 2===
===ЦЕПОЧКА A: Полная проверка===
ЗАЧЕМ: установит все обстоятельства дела
1. Об истребовании информации — установить личности сотрудников
2. Об отмене постановления — отменить незаконное решение прокурора
===ЦЕПОЧКА B: Ускоренная проверка===
ЗАЧЕМ: разрешит обращение по видеозаписям
1. Об истребовании видеофиксации — истребовать записи задержания
===КОНЕЦ ЦЕПОЧЕК===
===РЕКОМЕНДАЦИИ===
1. Проверить базу сотрудников — это даст состав нарушения
===КОНЕЦ РЕКОМЕНДАЦИЙ===
===КОНЕЦ ОТВЕТА==="""

#: Шаги есть, а маркеров вариантов нет вовсе (решение `single_chain`).
LOOSE_ANSWER = """ПРОВЕРКА ОБРАЩЕНИЯ
Состояние: Принято
Что проверить:
Личности, должности и полномочия сотрудников
Наличие видеозаписей задержания
КОНЕЦ ПРОВЕРКИ
Об истребовании информации — установить личности сотрудников
Об истребовании видеофиксации — истребовать записи задержания
О возбуждении уголовного дела — возбудить производство по факту
РЕКОМЕНДАЦИИ
Обратить особое внимание на статус сотрудника — это важно для иммунитета
Немедленно истребовать записи — исключит их утрату
КОНЕЦ РЕКОМЕНДАЦИЙ
===КОНЕЦ ОТВЕТА==="""


# --------------------------------------------------------------------------- #
#  Причина: маркеры ИИ («ВАРИАНТ A — …», «КОНЕЦ ЦЕПОЧКИ ЭТАПА 2»)
# --------------------------------------------------------------------------- #

class AiMarkersTests(unittest.TestCase):
    """Ответ из выгрузки разбирается в два варианта, этап 2 открывается."""

    def test_two_chains_are_parsed(self):
        chains = ogp_stages.split_chains(AI_MARKERS_ANSWER)
        self.assertEqual(len(chains), 2)
        self.assertEqual([chain["letter"] for chain in chains], ["A", "B"])

    def test_chain_titles_come_from_the_variant_line(self):
        chains = ogp_stages.split_chains(AI_MARKERS_ANSWER)
        self.assertTrue(chains[0]["title"].startswith("Полная проверка"))
        self.assertTrue(chains[1]["title"].startswith("Ускоренная проверка"))

    def test_why_line_is_kept(self):
        chains = ogp_stages.split_chains(AI_MARKERS_ANSWER)
        self.assertIn("все обстоятельства", chains[0]["why"])
        self.assertIn("без проведения допросов", chains[1]["why"])

    def test_steps_are_numbered_by_order(self):
        chains = ogp_stages.split_chains(AI_MARKERS_ANSWER)
        self.assertEqual([step["n"] for step in chains[0]["steps"]],
                         [1, 2, 3, 4, 5, 6])
        self.assertEqual([step["n"] for step in chains[1]["steps"]],
                         [1, 2, 3, 4, 5])

    def test_step_kinds_are_recognised(self):
        chains = ogp_stages.split_chains(AI_MARKERS_ANSWER)
        self.assertEqual([step["kind"] for step in chains[0]["steps"]],
                         ["demand", "video", "case", "interrogation",
                          "cancel", "court"])
        self.assertEqual([step["kind"] for step in chains[1]["steps"]],
                         ["video", "demand", "case", "cancel", "court"])

    def test_step_why_is_split_from_the_title(self):
        chains = ogp_stages.split_chains(AI_MARKERS_ANSWER)
        first = chains[0]["steps"][0]
        self.assertEqual(first["title"], "Об истребовании информации")
        self.assertTrue(first["why"].startswith("установить личности"))

    def test_recommendations_are_not_swallowed_as_steps(self):
        chains = ogp_stages.split_chains(AI_MARKERS_ANSWER)
        titles = [step["title"] for chain in chains for step in chain["steps"]]
        for title in titles:
            self.assertNotIn("Обратить особое внимание", title)
            self.assertNotIn("Немедленно истребовать и зафиксировать", title)
        self.assertEqual(len(chains[1]["steps"]), 5)

    def test_recommendations_are_still_split(self):
        items = ogp_stages.split_recommendations(AI_MARKERS_ANSWER)
        self.assertEqual(len(items), 2)
        self.assertIn("Обратить особое внимание", items[1]["text"])
        self.assertIn("Немедленно истребовать", items[0]["text"])

    def test_chains_present_sees_the_ai_block(self):
        self.assertTrue(ogp_stages.chains_present(AI_MARKERS_ANSWER))

    def test_case_opens_stage_two(self):
        """Главная проверка разбора: `node_state("2.1")["can_run"]`."""
        case = gc.GovCase(number="1")
        case.appeal_raw = "Прошу проверить законность задержания."
        case.status = gc.STATUS_IN_PROGRESS
        case.set_outcome(ogp_chain.OUTCOME_ACCEPT)
        case.intake_answer = AI_MARKERS_ANSWER
        applied = case.apply_chains(ogp_stages.split_chains(AI_MARKERS_ANSWER))
        self.assertEqual(applied, 2)
        state = ogp_stages.node_state(case, "2.1")
        self.assertTrue(state["can_run"], state["hint"])
        self.assertNotIn("не получены", state["hint"])
        self.assertEqual(case.work_letter, "A")
        self.assertEqual(len(case.work_plan), 6)
        progress = ogp_stages.chain_progress(case)
        self.assertEqual([row["letter"] for row in progress], ["A", "B"])
        self.assertEqual(progress[0]["total"], 6)
        self.assertEqual(progress[1]["total"], 5)


# --------------------------------------------------------------------------- #
#  Регрессия: формат промта (===ЦЕПОЧКИ ЭТАПА 2=== / ===ЦЕПОЧКА A: …===)
# --------------------------------------------------------------------------- #

class PromptMarkersTests(unittest.TestCase):
    """Точные маркеры промта разбираются как раньше."""

    def test_prompt_block_is_parsed(self):
        chains = ogp_stages.split_chains(PROMPT_MARKERS_ANSWER)
        self.assertEqual([chain["letter"] for chain in chains], ["A", "B"])
        self.assertEqual(chains[0]["title"], "Полная проверка")
        self.assertEqual(chains[0]["why"], "установит все обстоятельства дела")
        self.assertEqual([step["n"] for step in chains[0]["steps"]], [1, 2])
        self.assertEqual([step["kind"] for step in chains[0]["steps"]],
                         ["demand", "cancel"])

    def test_prompt_block_ends_at_the_end_marker(self):
        chains = ogp_stages.split_chains(PROMPT_MARKERS_ANSWER)
        titles = [step["title"] for chain in chains for step in chain["steps"]]
        self.assertNotIn("Проверить базу сотрудников", titles)

    def test_recommendations_are_split(self):
        items = ogp_stages.split_recommendations(PROMPT_MARKERS_ANSWER)
        self.assertEqual(len(items), 1)
        self.assertIn("Проверить базу", items[0]["text"])


# --------------------------------------------------------------------------- #
#  Ответ «Постановление по ситуации»: HTML потерял номера списка
# --------------------------------------------------------------------------- #

class UnnumberedDocumentActionTests(unittest.TestCase):
    """Цепочки без цифр распознаются и сохраняются после извлечения ответа."""

    ANSWER = """===ЦЕПОЧКИ ЭТАПА 2===
===ЦЕПОЧКА A: Возбуждение дела и расследование===
ЗАЧЕМ: собрать доказательную базу и передать обвинительное заключение.
Вынесение постановления о возбуждении уголовного дела и принятии его к производству в отношении сотрудника.
Вынесение постановления об истребовании полной видеофиксации с боди-камеры за период инцидента.
Вынесение постановления о вызове сотрудника на допрос.
Вынесение постановления о признании заявителя потерпевшим и вызове на допрос.
Составление обвинительного заключения, его утверждение руководством и направление материалов в ОГП.
===ЦЕПОЧКА B: Ускоренное производство===
ЗАЧЕМ: опереться на имеющуюся видеофиксацию.
Вынесение постановления о возбуждении уголовного дела и принятии его к производству.
Вынесение постановления о вызове сотрудника на допрос с истребованием видеофиксации.
Составление обвинительного заключения, согласование материалов и направление дела в ОГП.
===КОНЕЦ ЦЕПОЧЕК===
===КОНЕЦ ОТВЕТА==="""

    def test_full_answer_extraction_parse_and_case_application(self):
        # Повторяем маршрут `_apply_gov_gap`: extract_ai_answer(..., want="intake"),
        # split_chains(), затем сохранение вариантов в GovCase.
        answer = gdata.extract_ai_answer(self.ANSWER, want="intake")
        chains = ogp_stages.split_chains(answer)
        self.assertEqual([chain["letter"] for chain in chains], ["A", "B"])
        self.assertEqual([len(chain["steps"]) for chain in chains], [5, 3])
        self.assertTrue(all(step["title"] for chain in chains
                            for step in chain["steps"]))

        case = gc.GovCase(number="1")
        self.assertEqual(case.apply_chains(chains), 2)
        self.assertEqual(len(case.work_chains), 2)
        self.assertEqual(len(case.work_plan), 5)

    def test_unrelated_prose_is_not_accepted_as_document_step(self):
        text = ("===ЦЕПОЧКИ ЭТАПА 2===\n===ЦЕПОЧКА A: Вариант===\n"
                "Обстоятельства ситуации требуют внимательной проверки.\n"
                "===КОНЕЦ ЦЕПОЧЕК===")
        self.assertEqual(ogp_stages.split_chains(text), [])


# --------------------------------------------------------------------------- #
#  Находка: мягкий маркер привязан к строке (`fix`)
# --------------------------------------------------------------------------- #

class LineAnchorTests(unittest.TestCase):
    """«КОНЕЦ ЦЕПОЧКИ ЭТАПА 2» больше не принимается за начало блока."""

    def test_end_marker_alone_is_not_a_block(self):
        text = ("Состояние: Принято\nКОНЕЦ ПРОВЕРКИ\n"
                "КОНЕЦ ЦЕПОЧКИ ЭТАПА 2\nРЕКОМЕНДАЦИИ\n1. Сделать что-то")
        self.assertFalse(ogp_stages.chains_present(text))
        self.assertEqual(ogp_stages.split_chains(text), [])

    def test_soft_start_marker_matches_a_whole_line(self):
        self.assertIsNotNone(
            ogp_stages._CHAIN_START_SOFT.search("ЦЕПОЧКИ ЭТАПА 2\nЦЕПОЧКА A: путь"))
        self.assertIsNotNone(
            ogp_stages._CHAIN_START_SOFT.search("===ЦЕПОЧКИ ЭТАПА 2==="))
        self.assertIsNotNone(
            ogp_stages._CHAIN_START_SOFT.search("**ЦЕПОЧКА ЭТАПА 2**"))
        self.assertIsNone(
            ogp_stages._CHAIN_START_SOFT.search("КОНЕЦ ЦЕПОЧКИ ЭТАПА 2"))
        self.assertIsNone(
            ogp_stages._CHAIN_START_SOFT.search("это не ЦЕПОЧКИ ЭТАПА 2 вовсе"))

    def test_variants_header_is_not_a_chain_letter(self):
        """«ВАРИАНТЫ ЦЕПОЧКИ ЭТАПА 2» — заголовок блока, а не вариант «Ы»."""
        text = ("ВАРИАНТЫ ЦЕПОЧКИ ЭТАПА 2:\n"
                "===ЦЕПОЧКИ ЭТАПА 2===\n===ЦЕПОЧКА A: путь===\n"
                "1. Об истребовании информации — запросить данные\n"
                "2. О вызове на допрос — вызвать сотрудника\n"
                "===КОНЕЦ ЦЕПОЧЕК===")
        chains = ogp_stages.split_chains(text)
        self.assertEqual([chain["letter"] for chain in chains], ["A"])

    def test_end_soft_marker_accepts_both_spellings(self):
        for text in ("===КОНЕЦ ЦЕПОЧЕК===", "КОНЕЦ ЦЕПОЧЕК",
                     "КОНЕЦ ЦЕПОЧКИ ЭТАПА 2", "**КОНЕЦ ЦЕПОЧЕК**",
                     "КОНЕЦ ВАРИАНТОВ"):
            self.assertIsNotNone(ogp_stages._CHAIN_END_SOFT.search(text), text)
        self.assertIsNone(
            ogp_stages._CHAIN_END_SOFT.search("КОНЕЦ РЕКОМЕНДАЦИЙ"))


# --------------------------------------------------------------------------- #
#  Решение `single_chain`: одна цепочка «A» из строк шагов
# --------------------------------------------------------------------------- #

class LooseChainTests(unittest.TestCase):
    """Маркеров варианта нет — этап 2 всё равно не блокируется."""

    def test_steps_after_the_intake_block_make_chain_a(self):
        chains = ogp_stages.split_chains(LOOSE_ANSWER)
        self.assertEqual(len(chains), 1)
        self.assertEqual(chains[0]["letter"], "A")
        self.assertEqual([step["n"] for step in chains[0]["steps"]], [1, 2, 3])
        self.assertEqual([step["kind"] for step in chains[0]["steps"]],
                         ["demand", "video", "case"])

    def test_intake_check_lines_are_not_steps(self):
        chains = ogp_stages.split_chains(LOOSE_ANSWER)
        titles = [step["title"] for step in chains[0]["steps"]]
        self.assertNotIn("Личности, должности и полномочия сотрудников", titles)
        self.assertNotIn("Наличие видеозаписей задержания", titles)

    def test_recommendations_are_not_steps(self):
        chains = ogp_stages.split_chains(LOOSE_ANSWER)
        titles = [step["title"] for step in chains[0]["steps"]]
        for title in titles:
            self.assertNotIn("Обратить особое внимание", title)

    def test_one_step_is_not_a_chain(self):
        """Одна строка шага — ещё не план: не выдумываем цепочку."""
        text = ("Состояние: Принято\n===КОНЕЦ ПРОВЕРКИ===\n"
                "Об истребовании информации — запросить данные\n"
                "===КОНЕЦ ОТВЕТА===")
        self.assertEqual(ogp_stages.split_chains(text), [])

    def test_text_without_steps_gives_no_chain(self):
        self.assertEqual(ogp_stages.split_chains("просто текст без цепочек"), [])
        self.assertEqual(ogp_stages.split_chains(""), [])

    def test_case_opens_stage_two_from_loose_chain(self):
        case = gc.GovCase(number="1")
        case.appeal_raw = "Прошу проверить законность задержания."
        case.status = gc.STATUS_IN_PROGRESS
        case.set_outcome(ogp_chain.OUTCOME_ACCEPT)
        case.intake_answer = LOOSE_ANSWER
        self.assertEqual(
            case.apply_chains(ogp_stages.split_chains(LOOSE_ANSWER)), 1)
        self.assertTrue(ogp_stages.node_state(case, "2.1")["can_run"])
        self.assertEqual(len(case.work_plan), 3)


# --------------------------------------------------------------------------- #
#  Находка: «Об отмене постановления» (`extend_words`)
# --------------------------------------------------------------------------- #

class CancelKindTests(unittest.TestCase):
    """Вид шага «отмена» распознаётся по трём формулировкам."""

    def test_cancel_words(self):
        for text in ("Об отмене постановления",
                     "Об отмене действия правового акта",
                     "Отменить постановление прокурора",
                     "Отмена постановления о привлечении к ответственности"):
            self.assertEqual(ogp_chain.step_kind_from_text(text), "cancel", text)

    def test_other_kinds_are_not_shadowed(self):
        self.assertEqual(
            ogp_chain.step_kind_from_text("Об отмене приостановления трудового "
                                          "договора"), "suspend")
        self.assertEqual(
            ogp_chain.step_kind_from_text("Об истребовании информации"), "demand")
        self.assertEqual(
            ogp_chain.step_kind_from_text("О передаче дела в суд"), "court")

    def test_folder_label_uses_the_kind(self):
        case = gc.GovCase(number="1")
        case.status = gc.STATUS_IN_PROGRESS
        case.set_outcome(ogp_chain.OUTCOME_ACCEPT)
        case.apply_chains(ogp_stages.split_chains(PROMPT_MARKERS_ANSWER))
        self.assertEqual(gc.node_step_label(case, "2.2"), "отмена акта")


# --------------------------------------------------------------------------- #
#  Находка: `strip_service_blocks` (`fix_all`)
# --------------------------------------------------------------------------- #

class StripServiceBlocksTests(unittest.TestCase):
    """Блок цепочек не течёт в «УСТАНОВИЛ» и не уносит текст документа."""

    def test_ai_chain_block_is_cut_whole(self):
        """Ответ из выгрузки: весь служебный текст вырезан, строки цепочек — тоже."""
        cleaned = gdata.strip_service_blocks(
            gdata.clean_document_text(AI_MARKERS_ANSWER))
        self.assertEqual(cleaned, "")

    def test_chain_lines_do_not_survive(self):
        cleaned = gdata.strip_service_blocks(AI_MARKERS_ANSWER)
        for mark in ("ЦЕПОЧКА ЭТАПА 2", "ВАРИАНТ A", "ВАРИАНТ B", "ЗАЧЕМ:",
                     "Об истребовании информации", "О передаче дела в суд",
                     "РЕКОМЕНДАЦИИ", "Обратить особое внимание"):
            self.assertNotIn(mark, cleaned, mark)

    def test_prompt_chain_block_is_cut(self):
        cleaned = gdata.strip_service_blocks(PROMPT_MARKERS_ANSWER)
        self.assertNotIn("ЦЕПОЧКА A", cleaned)
        self.assertNotIn("Об истребовании информации", cleaned)
        self.assertNotIn("Проверить базу", cleaned)

    def test_end_marker_inside_a_line_is_not_a_block_start(self):
        """«КОНЕЦ ЦЕПОЧКИ ЭТАПА 2» — конец блока, а не его начало."""
        text = ("Состояние: Принято\nКОНЕЦ ПРОВЕРКИ\n"
                "КОНЕЦ ЦЕПОЧКИ ЭТАПА 2\nПОСТАНОВИЛ:\n1. Принять обращение.")
        cleaned = gdata.strip_service_blocks(text)
        self.assertIn("1. Принять обращение.", cleaned)

    def test_document_after_the_chain_block_survives(self):
        """Маркера конца нет, а документ стоит ПОСЛЕ блока — он не стирается."""
        text = ("ПОСТАНОВЛЕНИЕ\nУСТАНОВИЛ:\nЦЕПОЧКИ ЭТАПА 2\n"
                "ЦЕПОЧКА A: путь\n"
                "1. Об истребовании информации — запросить данные\n"
                "ПОСТАНОВИЛ:\n1. Принять обращение к собственному производству.")
        cleaned = gdata.strip_service_blocks(text)
        self.assertIn("ПОСТАНОВИЛ:", cleaned)
        self.assertIn("Принять обращение к собственному производству.", cleaned)
        self.assertNotIn("ЦЕПОЧКА A: путь", cleaned)
        self.assertNotIn("Об истребовании информации", cleaned)

    def test_missing_end_marker_cuts_up_to_the_recommendations(self):
        text = ("===ЦЕПОЧКИ ЭТАПА 2===\n===ЦЕПОЧКА A: путь===\n"
                "1. Об истребовании информации — запросить данные\n"
                "===РЕКОМЕНДАЦИИ===\n1. Проверить базу — даст состав\n"
                "===КОНЕЦ РЕКОМЕНДАЦИЙ===\n===КОНЕЦ ОТВЕТА===")
        cleaned = gdata.strip_service_blocks(text)
        self.assertNotIn("ЦЕПОЧКА A", cleaned)
        self.assertNotIn("Об истребовании информации", cleaned)
        self.assertNotIn("Проверить базу", cleaned)

    def test_unterminated_block_without_boundaries_is_cut_to_the_end(self):
        """Границ нет вовсе — поведение v63/v64: незакрытый блок режется до конца.

        На этом держится защита от перетекания цепочек в «УСТАНОВИЛ»
        (`tests/samples_v63/испорченный_установил_этап1.txt`: блок без маркера
        конца, схлопнутый в одну строку). Документ при этом не страдает —
        «ПОСТАНОВИЛ:» и «УСТАНОВИЛ:» сами являются границами.
        """
        text = "УСТАНОВИЛ:\nЦЕПОЧКИ ЭТАПА 2\nСотрудник задержан 28.11.2026."
        cleaned = gdata.strip_service_blocks(text)
        self.assertNotIn("ЦЕПОЧКИ ЭТАПА 2", cleaned)
        self.assertNotIn("Сотрудник задержан", cleaned)


# --------------------------------------------------------------------------- #
#  Решение `both`: дословные маркеры в заявке проверки и промт 1.39
# --------------------------------------------------------------------------- #

class RequestMarkerTests(unittest.TestCase):
    """Заявка больше не отправляет ИИ «за маркерами» в промт."""

    def setUp(self):
        case = gc.GovCase(number="1")
        case.appeal_number = "1"
        self.request = gc.intake_request(case, prosecutor="Marcus Nomad")

    def test_markers_are_written_verbatim(self):
        self.assertIn("===ЦЕПОЧКИ ЭТАПА 2===", self.request)
        self.assertIn("===ЦЕПОЧКА A: <короткое название пути, 2-5 слов>===",
                      self.request)
        self.assertIn("===ЦЕПОЧКА B: <короткое название пути>===", self.request)
        self.assertIn("===КОНЕЦ ЦЕПОЧЕК===", self.request)
        self.assertIn("ЗАЧЕМ: <чем этот путь лучше остальных и чем рискует>",
                      self.request)

    def test_copy_character_by_character_is_required(self):
        self.assertIn("ПОСИМВОЛЬНО", self.request)
        self.assertIn("никаких своих заголовков", self.request)

    def test_variant_word_is_forbidden_in_markers(self):
        self.assertIn("слова «вариант», «цепочка этапа» в маркерах не пиши",
                      self.request)

    def test_reference_to_the_prompt_is_gone(self):
        self.assertNotIn("точные маркеры заданы в промте", self.request)

    def test_marker_lines_are_own_lines(self):
        lines = self.request.splitlines()
        self.assertIn("===ЦЕПОЧКИ ЭТАПА 2===", lines)
        self.assertIn("===КОНЕЦ ЦЕПОЧЕК===", lines)
        self.assertLess(lines.index("===ЦЕПОЧКИ ЭТАПА 2==="),
                        lines.index("===ЦЕПОЧКА A: <короткое название пути, "
                                    "2-5 слов>==="))
        self.assertLess(lines.index("===ЦЕПОЧКА B: <короткое название пути>==="),
                        lines.index("===КОНЕЦ ЦЕПОЧЕК==="))

    def test_refusal_still_has_no_chain_block(self):
        self.assertIn("Если обращение не принято (отказ или переадресация) — "
                      "блоков цепочек не печатай", self.request)


class PromptFileTests(unittest.TestCase):
    """Промт 1.39 выпущен рядом с 1.38; 1.38 остаётся в репозитории."""

    PROMPTS = ROOT.parent / "Для новой версии" / "Текущий промт"

    def test_prompt_139_exists(self):
        self.assertTrue((self.PROMPTS / "promt 1.39.txt").is_file())
        self.assertTrue((self.PROMPTS / "promt 1.38.txt").is_file())

    def test_prompt_139_is_versioned(self):
        text = (self.PROMPTS / "promt 1.39.txt").read_text(encoding="utf-8")
        self.assertIn("Версия промта: 1.39.", text)
        self.assertNotIn("Версия промта: 1.38.", text)

    def test_prompt_139_requires_verbatim_markers(self):
        text = (self.PROMPTS / "promt 1.39.txt").read_text(encoding="utf-8")
        self.assertIn("МАРКЕРЫ БЛОКА ЦЕПОЧЕК — ПОСИМВОЛЬНО", text)
        self.assertIn("Постановлени_67", text)
        self.assertIn("Слово «ВАРИАНТ» в заголовке цепочки НЕ пиши", text)
        self.assertIn("МАРКЕРЫ ПЕЧАТАЙ ДОСЛОВНО (v67)", text)

    def test_prompt_138_is_untouched(self):
        text = (self.PROMPTS / "promt 1.38.txt").read_text(encoding="utf-8")
        self.assertIn("Версия промта: 1.38.", text)
        self.assertNotIn("МАРКЕРЫ БЛОКА ЦЕПОЧЕК — ПОСИМВОЛЬНО", text)

    def test_prompts_are_not_shipped_with_the_release(self):
        self.assertFalse(list(ROOT.glob("promt*.txt")))


if __name__ == "__main__":
    unittest.main()
