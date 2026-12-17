"""tests/test_v72_feedback.py — выпуск 2.28.0 (`universal-embedded-v72`).

Обратная связь пользователя по выгрузкам **`Постановление_72.7z`** (реальный
прогон v71: дело №1, сеанс `20261201-220310-8360-3030f0`) и
**`По новым документам.7z`** (образец запроса ордера AI №2165 и образец
итогового дела `Копия DJA-15112026-DG.docx`).

Решения пользователя (опросы 03.11.2026):

1. `finish_node` — «сведений достаточно» ЗАВЕРШАЕТ узел уточнения: повторная
   заявка того же раунда не уходит, главная кнопка получает следующую подпись.
2. `full_list` — справочник ордеров содержит ВСЕ девять видов статьи 6 Закона
   «О системе ордеров штата Сан-Андреас», а не только AI из образца.
3. `chain_kind` — запрос ордера это ВИД ШАГА цепочки этапа 2 (`warrant`), а не
   отдельный документ поверх цепочки.
4. `after_stage3` + `ai_like_now` — итоговое «Дело» собирается ПОСЛЕ этапа 3,
   текст пишет ИИ по заявке (как постановления), клиент печатает PNG в нашем
   бланке.
5. `system_browser` — читаемая страница дела это HTML-файл рядом с PNG,
   ссылки раздела VI в нём кликабельны, открывается системным браузером.

ГЛАВНЫЕ ДЕФЕКТЫ выгрузки 72 (доказаны прогоном кода v71 на файлах дела):
блок уточнения вырезался из ответа, когда рядом был блок плана
(`extract_ai_answer` резал голову по `===ПЛАН ЭТАПА 2===`); цикл «Этап 3-4
(уточнение)» — повторная отправка той же заявки через 27 с после enough;
сиротский раунд «3-2» с чужими ответами узла 2.3; `case.json` после прогона с
`work_step=1` и `work_adapt_pending=true` при трёх напечатанных этапах;
`gov.subject_name_dropped` ×6 из-за незакрытой скобки в «В отношении».

PyQt6 в окружении нет, поэтому правки окон и `main.py` проверены по
исходнику (`ast.get_source_segment`), а чистые функции — исполнением.
"""

from __future__ import annotations

import unittest
from pathlib import Path

import dossier
import gov_case as gc
import ogp_chain
import ogp_stages
import warrant_law
from postanovlenie_prokuror_data import is_subject_name
from test_v68_adaptive import _case, _done_step, _method, _src

ROOT = Path(__file__).resolve().parent.parent
PROMPTS = ROOT.parent / "Для новой версии" / "Текущий промт"

UI = "postanovlenie_prokuror_ui.py"
MAIN = "main.py"
DATA = "postanovlenie_prokuror_data.py"

#: Образец запроса ордера из архива «По новым документам.7z»: постановление
#: №2165, старший прокурор Andrei Arshavin, ордер AI в отношении Soulio Killua.
WARRANT_SAMPLE_TYPE = "О запросе ордера Access to Investigation (AI)"
WARRANT_SAMPLE_POINTS = [
    "Запросить у Генерального прокурора штата Сан-Андреас выдачу ордера "
    "Access to Investigation (AI) в отношении Soulio Killua для проведения "
    "досудебного расследования",
]
WARRANT_SAMPLE_FACTS = ("Soulio Killua обладает статусом неприкосновенности "
                        "по пункту «ж» части 1 статьи 2 Закона «Об обеспечении "
                        "неприкосновенности государственных служащих»")

#: Блок итогового дела в том виде, в котором его ждёт `dossier.parse_dossier`.
DOSSIER_SAMPLE = """шум страницы
===ДЕЛО===
Номер делопроизводства: DJA-03112026AA-01
Дело направляется в: Верховный суд штата Сан-Андреас
Дата дела: 03.11.2026
Обвиняемые: Soulio Killua (ID-карта № 36959)
I. ОБЩИЕ СВЕДЕНИЯ: Офис Генерального прокурора; старший прокурор Andrei Arshavin, удостоверение № 2165; возбуждено 03.11.2026 в 12:30.
II. ПРЕАМБУЛА: Мною выявлено обращение гражданина Arkasha Zelenov от 29.11.2026.
III. ХОД РАССЛЕДОВАНИЯ: 29.11.2026 18:04 — поступило обращение; 01.12.2026 19:06 — принято к производству.
Правовая оценка действий: ч. 1 ст. 15.1 УК Сан-Андреас.
Позиция ОГП по наказанию: 5 лет лишения свободы.
IV. ПРАВОВАЯ ОЦЕНКА ДЕЙСТВИЙ: проверены ч. 1 ст. 15.1 и ч. 2 ст. 16.10 УК.
V. ОБВИНИТЕЛЬНОЕ ЗАКЛЮЧЕНИЕ: Soulio Killua, ID 36959, Глава коллегии адвокатов. Первый эпизод — 29.11.2026 в 17:40.
VI. МАТЕРИАЛЫ ДЕЛА: Постановление о принятии: https://forum.majestic-rp.ru/threads/12345/
Видеофиксация: https://www.youtube.com/watch?v=abc123
Разработал: Старший прокурор ОГП СА Andrei Arshavin; 03.11.2026; подпись
===КОНЕЦ ДЕЛА===
хвост страницы"""


# --------------------------------------------------------------------------- #
#  Справочник ордеров (решение `full_list`)
# --------------------------------------------------------------------------- #

class WarrantLawTests(unittest.TestCase):

    def test_all_nine_kinds_of_article_six(self):
        self.assertEqual(
            sorted(warrant_law.WARRANT_TYPES),
            ["AC", "AI", "AR", "AS", "DT", "ML", "RI", "SE", "SI"])
        parts = []
        for code, info in warrant_law.WARRANT_TYPES.items():
            for key in ("name", "purpose", "authors", "authors_text",
                        "executors"):
                self.assertTrue(str(info.get(key, "")).strip(),
                                f"{code}: пусто поле {key}")
            parts.append(info["part"])
        self.assertEqual(sorted(parts), list(range(1, 10)))

    def test_code_is_read_from_title_brackets_and_bare_word(self):
        self.assertEqual(warrant_law.warrant_code_of(WARRANT_SAMPLE_TYPE), "AI")
        self.assertEqual(warrant_law.warrant_code_of(
            "О запросе ордера Arrest and Search (AS)"), "AS")
        self.assertEqual(warrant_law.warrant_code_of(
            "запросить ордер AS в отношении лица"), "AS")
        self.assertEqual(warrant_law.warrant_code_of(
            "О запросе ордера Removal of Immunity"), "RI")
        self.assertEqual(warrant_law.warrant_code_of("О вызове на допрос"), "")

    def test_author_circle_follows_article_six(self):
        # AS вправе авторизовать и старший прокурор (ч. 4 ст. 6) — этим видом
        # интересовался пользователь отдельно («а ордер AS учитывается?»).
        self.assertTrue(warrant_law.warrant_author_ok(
            "AS", "старшего прокурора Офиса Генерального прокурора"))
        self.assertTrue(warrant_law.warrant_author_ok(
            "AI", "Генерального прокурора штата Сан-Андреас"))
        self.assertTrue(warrant_law.warrant_author_ok(
            "AI", "комитета Сената по этике"))
        # Военное положение — только Губернатор: Вице-Губернатор не подходит.
        self.assertTrue(warrant_law.warrant_author_ok("ML", "Губернатора штата"))
        self.assertFalse(warrant_law.warrant_author_ok(
            "ML", "Вице-Губернатора штата"))
        # Постороннее лицо не входит ни в один круг.
        self.assertFalse(warrant_law.warrant_author_ok(
            "AI", "Главы коллегии адвокатов"))

    def test_sample_request_passes_the_self_check(self):
        self.assertEqual(warrant_law.check_warrant_document(
            WARRANT_SAMPLE_TYPE, WARRANT_SAMPLE_POINTS, WARRANT_SAMPLE_FACTS),
            [])

    def test_foreign_addressee_and_missing_code_are_flagged(self):
        issues = warrant_law.check_warrant_document(
            "О запросе ордера Access to Cordon (AC)",
            ["Запросить у Губернатора штата выдачу ордера AC"], "")
        self.assertTrue(any("не входит в круг лиц" in issue for issue in issues))
        issues = warrant_law.check_warrant_document(
            "О запросе правоприменительного акта", ["Запросить у суда ордер"], "")
        self.assertTrue(any("Вид ордера не распознан" in issue
                            for issue in issues))
        # Губернаторский вид в прокурорском запросе — замечание, не запрет.
        issues = warrant_law.check_warrant_document(
            "О запросе ордера State of Emergency (SE)",
            ["Запросить у Губернатора штата выдачу ордера SE"], "")
        self.assertTrue(any("компетенция Губернатора" in issue
                            for issue in issues))

    def test_warrant_is_a_chain_step_kind(self):
        self.assertIn("warrant", ogp_chain.STEP_KINDS)
        self.assertEqual(ogp_chain.step_kind_from_text(
            "О запросе ордера Access to Investigation"), "warrant")

    def test_request_of_a_warrant_step_carries_the_full_list(self):
        case = _case()
        case.work_chains = [{
            "letter": "Z", "title": "цепочка", "why": "",
            "steps": [{"n": 1, "kind": "warrant",
                       "title": "О запросе ордера", "why": "нужен ордер"}],
            "nodes": {}}]
        case.work_plan = [dict(step) for step in case.work_chains[0]["steps"]]
        case.set_work_node("2.1", input="ввод", answer="ответ ИИ")
        request = gc.node_document_request(case, "2.1", "Andrei Arshavin")
        self.assertIn("ВИДЫ ОРДЕРОВ", request)
        for code in ("AR", "AC", "DT", "AS", "AI", "ML", "SE", "SI", "RI"):
            self.assertIn(f"  {code} — ", request)
        # Обычный обеспечительный шаг справочник НЕ получает.
        case.work_chains[0]["steps"][0].update(
            kind="measure", title="Об истребовании информации")
        case.work_plan = [dict(step) for step in case.work_chains[0]["steps"]]
        self.assertNotIn("ВИДЫ ОРДЕРОВ",
                         gc.node_document_request(case, "2.1", "X"))

    def test_document_self_check_uses_the_warrant_law(self):
        self.assertIn("warrant_law.check_warrant_document", _src(DATA))


# --------------------------------------------------------------------------- #
#  Итоговое «Дело» после этапа 3 (решения `after_stage3`, `ai_like_now`,
#  `system_browser`)
# --------------------------------------------------------------------------- #

class DossierTests(unittest.TestCase):

    def test_block_is_parsed_and_page_noise_is_dropped(self):
        fields = dossier.parse_dossier(DOSSIER_SAMPLE)
        self.assertEqual(fields["number"], "DJA-03112026AA-01")
        self.assertIn("Верховный суд", fields["directed"])
        self.assertIn("Правовая оценка действий", fields["course"])
        self.assertEqual(fields["materials_links"],
                         ["https://forum.majestic-rp.ru/threads/12345/",
                          "https://www.youtube.com/watch?v=abc123"])
        self.assertEqual(dossier.parse_dossier("страница без блока"), {})

    def test_dossier_number_follows_the_sample(self):
        number = dossier.make_dossier_number("Don Gold")
        self.assertTrue(dossier.dossier_number_ok(number))
        self.assertTrue(number.startswith("DJA-"))
        self.assertTrue(number.endswith("DG-01"))
        self.assertFalse(dossier.dossier_number_ok("Дело-1"))

    def test_png_pages_and_html_page_with_clickable_links(self):
        fields = dossier.parse_dossier(DOSSIER_SAMPLE)
        pages = dossier.render_dossier_png(fields)
        self.assertTrue(pages)
        for page in pages:
            self.assertEqual(page.size, (1654, 2338))
        html = dossier.dossier_html(fields, "1")
        self.assertIn(
            '<a href="https://forum.majestic-rp.ru/threads/12345/"', html)
        self.assertIn("VI. МАТЕРИАЛЫ ДЕЛА", html)
        self.assertIn("I. ОБЩИЕ СВЕДЕНИЯ", html)
        # В PNG ссылка напечатана текстом, в HTML — кликабельна.
        self.assertIn("https://forum.majestic-rp.ru", html)

    def test_self_check_notices_missing_sections_and_lost_links(self):
        fields = dossier.parse_dossier(DOSSIER_SAMPLE)
        self.assertEqual(dossier.check_dossier(fields), [])
        poor = dict(fields, legal="", indictment="")
        notes = dossier.check_dossier(poor)
        self.assertTrue(any("не заполнены разделы" in note for note in notes))
        case = _case()
        case.facts_video = "смотрел https://yapx.ru/album/lost"
        notes = dossier.check_dossier(fields, case)
        self.assertTrue(any("https://yapx.ru/album/lost" in note
                            for note in notes))

    def test_case_lifecycle_dossier_due_after_stage_three(self):
        case = _case()
        case.set_work_node("3", input="ввод", answer="итог", done=True)
        self.assertTrue(case.dossier_due())
        case.set_dossier(png="x/Дело — стр. 1.png", html="x/Дело-DJA-1.html")
        self.assertFalse(case.dossier_due())
        self.assertTrue(case.dossier_printed())
        case.add_dossier_history({"number": "DJA-03112026AA-01", "when": "w",
                                  "png": "p", "html": "h"})
        self.assertEqual(len(case.dossier_history), 1)
        # Узел «устарел» — дело не собирается: сначала новый ответ этапа 3.
        case.set_dossier(png="", html="")
        case.set_work_node("3", stale=True)
        self.assertFalse(case.dossier_due())

    def test_request_carries_case_memory_and_the_block_sample(self):
        case = _case()
        case.appeal_raw = "Обращение гражданина о нарушении.\nhttps://a.b/c"
        case.facts_video = "видео: https://d.e/f"
        request = dossier.dossier_request(case, "Andrei Arshavin")
        self.assertIn("ЗАЯВКА НА ИТОГОВОЕ ДЕЛО ПО ОБРАЩЕНИЮ", request)
        self.assertIn(dossier.DOSSIER_START, request)
        self.assertIn(dossier.DOSSIER_END, request)
        self.assertIn("VI. МАТЕРИАЛЫ ДЕЛА:", request)
        self.assertIn("https://a.b/c", request)
        self.assertIn("https://d.e/f", request)

    def test_client_wiring_of_the_dossier_mode(self):
        main = _src(MAIN)
        apply_body = _method(main, "_apply_gov_dossier")
        self.assertIn("dossier.parse_dossier", apply_body)
        # v82 (`dossier_html_only`): дело собирается только в HTML — печати
        # страниц в PNG в обработчике больше нет.
        self.assertNotIn("dossier.render_dossier_png(fields", apply_body)
        self.assertIn("dossier.dossier_html", apply_body)
        self.assertIn("_open_dossier_page", apply_body)
        self.assertIn("check_dossier", apply_body)
        request_body = _method(main, "_gov_dossier_request")
        self.assertIn('kind="dossier"', request_body)
        self.assertIn("dossier.dossier_request", request_body)
        dispatch = _method(main, "_apply_document_answer")
        self.assertIn('if mode == "dossier":', dispatch)
        self.assertIn("self._apply_gov_dossier(text)", dispatch)
        # v76 (решение пользователя `stage4_manual`): автозапроса «Дела» сразу
        # после печати постановления этапа 3 БОЛЬШЕ НЕТ — заявку отправляет
        # главная кнопка четвёртого этапа «Дело». Основание — выгрузка
        # «Постановление_76.7z»: автозаявка легла в слот в 16:05:06, а в
        # 16:05:10 её затёрла заявка уточнения этапа 3.
        render_body = _method(main, "_apply_gov_answer")
        self.assertNotIn("self._gov_dossier_request(case", render_body)
        self.assertIn("stage4_manual", render_body)

    def test_form_has_the_dossier_buttons(self):
        ui = _src(UI)
        self.assertIn("docs_dossier_btn", ui)
        self.assertIn("docs_dossier_build_btn", ui)
        self.assertIn("dossier_requested = pyqtSignal(object)", ui)
        self.assertIn("_open_dossier_page", ui)


# --------------------------------------------------------------------------- #
#  Цикл «Этап 3-4 (уточнение)» и окно ожидания (решение `finish_node`)
# --------------------------------------------------------------------------- #

class ClarifyCycleTests(unittest.TestCase):

    def test_enough_finishes_the_node(self):
        # Пин переписан в v88 (решение `clarify_on_step_press`): раунд шага
        # открыт ДО его постановления, поэтому «Сведений достаточно» приходит
        # по шагу, документ которого ещё не вынесен (`_done_step` здесь лишний —
        # он закрывал бы раунд этого шага).
        case = _case()
        self.assertTrue(ogp_stages.clarify_ready(case, "2.1"))
        case.apply_clarify_answer(
            "2.1", "===УТОЧНЕНИЕ ЭТАПА===\nСведений достаточно: уточнение не "
                   "требуется.\n===КОНЕЦ УТОЧНЕНИЯ===")
        data = ogp_stages.clarify_data(case, "2.1")
        self.assertTrue(data.get("closed"))
        self.assertTrue(data.get("enough_ai"))
        # Узел закрыт: новый раунд не доступен и главной кнопкой не станет.
        self.assertFalse(ogp_stages.clarify_ready(case, "2.1"))
        self.assertNotEqual(ogp_stages.clarify_target(case), "2.1")

    def test_main_button_does_not_resend_a_waiting_round(self):
        body = _method(_src(UI), "_run_main_action")
        self.assertIn("self._clarify_waiting_for(clarify)", body)
        self.assertIn("уже отправлена", body)

    def test_clarify_window_shows_animated_wait(self):
        build = _method(_src(UI), "_build_clarify_window")
        self.assertIn("QProgressBar", build)
        self.assertIn("clarify_wait_bar", build)
        self.assertIn("_clarify_wait_timer", build)
        ui = _src(UI)
        self.assertIn("def _sync_clarify_wait_ui", ui)
        self.assertIn("def _tick_clarify_wait", ui)
        refresh = _method(_src(UI), "_refresh_clarify_window")
        self.assertIn("_sync_clarify_wait_ui", refresh)

    def test_answers_are_taken_only_from_the_shown_node(self):
        body = _method(_src(UI), "_send_clarify_request")
        self.assertIn('getattr(self, "_clarify_node", "") or ""', body)
        self.assertIn("self._collect_clarify_answers(kind)", body)

    def test_question_text_wraps_to_the_window_width(self):
        body = _method(_src(UI), "_build_question_rows")
        self.assertIn("setWordWrap(True)", body)
        self.assertIn("question_label", body)
        self.assertIn('f"Вопрос {number}"', body)


# --------------------------------------------------------------------------- #
#  Дефекты разбора выгрузки 72
# --------------------------------------------------------------------------- #

class ExtractionDefectTests(unittest.TestCase):

    def test_clarify_block_survives_next_to_a_plan_block(self):
        from postanovlenie_prokuror_data import extract_ai_answer
        text = ("Ответ ИИ.\n===ПЛАН ЭТАПА 2===\n1. Об истребовании — зачем\n"
                "===КОНЕЦ ПЛАНА===\n===УТОЧНЕНИЕ ЭТАПА 2.3===\n"
                "1. Получено ли пояснение? [документ]\n- Да\n- Нет\n"
                "===КОНЕЦ УТОЧНЕНИЯ===\n===КОНЕЦ ОТВЕТА===")
        answer = extract_ai_answer(text)
        # Главное: вопросы уточнения доходят до окна даже рядом с блоком
        # плана (в выгрузке 72 они терялись, `questions=0 chars=625`).
        self.assertIn("УТОЧНЕНИЕ ЭТАПА 2.3", answer)
        self.assertIn("Получено ли пояснение?", answer)

    def test_unclosed_bracket_no_longer_drops_the_whole_subject(self):
        value = ("Rostik Skyborn; неизвестный сотрудник Правительства "
                 "(адвокат")
        self.assertTrue(is_subject_name(value))
        # Сбалансированная скобка по-прежнему признак анкеты (правило v70).
        self.assertFalse(is_subject_name(
            "Генеральный прокурор (исполняющий обязанности)"))

    def test_case_state_is_synced_with_finished_stages(self):
        case = _case()
        case.work_chains = [{
            "letter": "Z", "title": "цепочка", "why": "",
            "steps": [{"n": 1, "kind": "measure", "title": "а", "why": ""},
                      {"n": 2, "kind": "measure", "title": "б", "why": ""},
                      {"n": 3, "kind": "measure", "title": "в", "why": ""}],
            "nodes": {}}]
        case.work_plan = [dict(step) for step in case.work_chains[0]["steps"]]
        for number in (1, 2, 3):
            case.set_work_node(f"2.{number}", input="в", answer="о", done=True,
                               verdict="positive")
        # То, что осталось в case.json выгрузки 72:
        case.work_step = 1
        case.work_adapt_pending = True
        changed = case.sync_work_state()
        self.assertEqual(changed.get("work_step"), 3)
        self.assertFalse(case.work_adapt_pending)
        # «Устаревший» узел держит повод пересборки — синхронизация его не ест.
        case.set_work_node("2.2", stale=True)
        case.work_adapt_pending = True
        changed = case.sync_work_state()
        self.assertTrue(case.work_adapt_pending)
        self.assertEqual(changed.get("work_step"), 2)


# --------------------------------------------------------------------------- #
#  Промт 1.44, changelog и README выпуска
# --------------------------------------------------------------------------- #

class ReleaseArtifactsTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.prompt = (PROMPTS / "promt 1.44.txt").read_text(encoding="utf-8")

    def test_prompt_version_and_previous_file_untouched(self):
        self.assertIn("Версия промта: 1.44.", self.prompt)
        old = (PROMPTS / "promt 1.43.txt").read_text(encoding="utf-8")
        self.assertIn("Версия промта: 1.43.", old)
        self.assertNotIn("8.1.3.2) ЗАПРОС ОРДЕРА", old)

    def test_prompt_lists_all_nine_warrant_kinds(self):
        self.assertIn("8.1.3.2) ЗАПРОС ОРДЕРА", self.prompt)
        for code, info in warrant_law.WARRANT_TYPES.items():
            self.assertIn(f"{code} — {info['name']}", self.prompt)
        self.assertIn("Запросить у <лицо> выдачу ордера", self.prompt)

    def test_prompt_describes_the_dossier_block(self):
        self.assertIn("8.3) ИТОГОВОЕ ДЕЛО ПО ОБРАЩЕНИЮ", self.prompt)
        self.assertIn("===ДЕЛО===", self.prompt)
        self.assertIn("===КОНЕЦ ДЕЛА===", self.prompt)
        self.assertIn("VI. МАТЕРИАЛЫ ДЕЛА:", self.prompt)

    def test_changelog_and_readme_section_exist(self):
        notes = (ROOT / "ИСПРАВЛЕНИЯ_v72.md").read_text(encoding="utf-8")
        self.assertIn("2.28.0", notes)
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("**v72**", readme)
        self.assertLess(readme.index("**v72**"), readme.index("**v71**"))


if __name__ == "__main__":
    unittest.main()
