"""test_v62_ogp_stages.py — три этапа, три цепочки и два поля (v62).

Что проверяем (согласовано с пользователем перед разработкой):

1. Этап 1 — ровно три состояния: принятие / отказ / переадресация; отказ и
   переадресация закрывают дело, этапы 2 и 3 не наступают.
2. Этап 2 наступает только при принятии; ИИ присылает минимум три варианта
   цепочки; прогресс каждого варианта сохраняется при переключении.
3. Подэтапы идут строго по порядку; ручной порядок согласуется с ИИ, а
   выполненные подэтапы при этом не трогаются.
4. Главная кнопка называется по активному узлу: «Этап 1» → «Этап 2.1» →
   «Этап 2.2» → «Этап 3»; у каждого узла своя кнопка «Сформировать».
5. У узла два поля: поле 1 (ввод прокурора, правится) и поле 2 (ответ ИИ,
   только чтение). Правка поля 1 помечает ответ «устаревшим» и блокирует
   переход к следующему подэтапу.
6. Этап 3 без подэтапов: вид завершения выбирает ИИ по смыслу всех этапов.
7. В заявку к ИИ уходит память всей цепочки (обращение + этапы).
8. Старых вкладок «Постановление» и «Обстоятельства» больше нет, а общий блок
   реквизитов переверстан сеткой без наложений.
"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path

import gov_case as gc
import ogp_chain
import ogp_stages

ROOT = Path(__file__).resolve().parent.parent

CHAINS_ANSWER = """===ЦЕПОЧКИ ЭТАПА 2===
===ЦЕПОЧКА A: быстрый путь===
ЗАЧЕМ: доказательств достаточно, санкция сразу
1. Об истребовании видеофиксации — установить факт нарушения
2. О наложении штрафной санкции — привлечь к ответственности по ст. 28
===ЦЕПОЧКА B: полный путь===
ЗАЧЕМ: сначала уголовное дело, потом суд
1. О возбуждении уголовного дела по обращению — открыть производство
2. О вызове на допрос — получить объяснения сотрудника
3. О завершении уголовного дела и передаче его в окружной суд — передать дело
===ЦЕПОЧКА C: через проверку===
1. О проведении дополнительной проверки — собрать материалы
2. О наложении штрафной санкции — привлечь к ответственности
===КОНЕЦ ЦЕПОЧЕК==="""


def _case(state: str = ogp_chain.OUTCOME_ACCEPT) -> gc.GovCase:
    case = gc.GovCase(number="AG-9", appeal_raw="Обращение гражданина: нарушение.")
    case.outcome = state
    return case


def _case_with_chains() -> gc.GovCase:
    case = _case()
    case.apply_chains(ogp_stages.split_chains(CHAINS_ANSWER))
    return case


def _src(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


class ChainParseTests(unittest.TestCase):
    """Разбор блока «===ЦЕПОЧКИ ЭТАПА 2===»."""

    def test_three_variants_are_parsed(self):
        chains = ogp_stages.split_chains(CHAINS_ANSWER)
        self.assertEqual([chain["letter"] for chain in chains], ["A", "B", "C"])
        self.assertEqual(len(chains[1]["steps"]), 3)
        self.assertEqual(chains[0]["title"], "быстрый путь")
        self.assertIn("доказательств достаточно", chains[0]["why"])

    def test_steps_get_kind_and_why(self):
        chain = ogp_stages.split_chains(CHAINS_ANSWER)[1]
        self.assertEqual(chain["steps"][0]["kind"], "case")
        self.assertEqual(chain["steps"][1]["kind"], "interrogation")
        self.assertEqual(chain["steps"][2]["kind"], "court")
        self.assertIn("объяснения", chain["steps"][1]["why"])

    def test_numbers_are_renumbered_in_order(self):
        text = ("===ЦЕПОЧКИ ЭТАПА 2===\n===ЦЕПОЧКА A: тест===\n"
                "3. О вызове на допрос — раз\n1. Об истребовании информации — два\n"
                "===КОНЕЦ ЦЕПОЧЕК===")
        chain = ogp_stages.split_chains(text)[0]
        self.assertEqual([step["n"] for step in chain["steps"]], [1, 2])
        self.assertEqual(chain["steps"][0]["title"], "Об истребовании информации")

    def test_old_single_plan_becomes_variant_a(self):
        old = ("===ПЛАН ЭТАПА 2===\n1. О вызове на допрос — нужно\n"
               "===КОНЕЦ ПЛАНА===")
        chains = ogp_stages.split_chains(old)
        self.assertEqual(len(chains), 1)
        self.assertEqual(chains[0]["letter"], "A")
        self.assertEqual(len(chains[0]["steps"]), 1)

    def test_empty_text_gives_nothing(self):
        self.assertEqual(ogp_stages.split_chains(""), [])


class StageOneTests(unittest.TestCase):
    """Этап 1: три состояния и закрытие дела."""

    def test_only_three_states(self):
        self.assertEqual(len(ogp_stages.STAGE1_STATES), 3)
        self.assertEqual([ogp_stages.stage1_label(state)
                          for state in ogp_stages.STAGE1_STATES],
                         ["принятие", "отказ", "переадресация"])

    def test_refuse_and_redirect_close_the_case(self):
        self.assertTrue(ogp_stages.stage1_closes(ogp_stages.STATE_REFUSE))
        self.assertTrue(ogp_stages.stage1_closes(ogp_stages.STATE_REDIRECT))
        self.assertFalse(ogp_stages.stage1_closes(ogp_stages.STATE_ACCEPT))

    def test_old_five_outcomes_collapse(self):
        self.assertEqual(ogp_stages.stage1_from_outcome(ogp_chain.OUTCOME_DEFECTS),
                         ogp_stages.STATE_REFUSE)
        self.assertEqual(ogp_stages.stage1_from_outcome(ogp_chain.OUTCOME_STOP),
                         ogp_stages.STATE_REFUSE)
        self.assertEqual(ogp_stages.stage1_from_outcome(ogp_chain.OUTCOME_REDIRECT),
                         ogp_stages.STATE_REDIRECT)
        self.assertEqual(ogp_stages.stage1_from_outcome(ogp_chain.OUTCOME_ACCEPT),
                         ogp_stages.STATE_ACCEPT)

    def test_closed_case_has_no_stage_three(self):
        case = _case(ogp_chain.OUTCOME_REDIRECT)
        case.apply_chains(ogp_stages.split_chains(CHAINS_ANSWER))
        self.assertFalse(ogp_stages.node_state(case, "3")["can_run"])
        self.assertIn("не наступают", ogp_stages.node_state(case, "3")["hint"])
        # Пин переписан в v88 (`flat_chain`): «Этап 1» → «Шаг 1».
        self.assertEqual(ogp_stages.node_caption(case), "Шаг 1")


class ChainSwitchTests(unittest.TestCase):
    """Варианты цепочки и сохранение прогресса."""

    def test_three_chains_are_stored(self):
        case = _case_with_chains()
        self.assertEqual(len(case.work_chains), 3)
        self.assertEqual(case.work_letter, "A")
        self.assertEqual(len(case.work_plan), 2)

    def test_progress_survives_switching(self):
        case = _case_with_chains()
        case.set_work_node("2.1", answer="ПОСТАНОВИЛ: истребовать", done=True)
        case.set_work_node("2.2", input="оператор подтвердил запись")
        self.assertTrue(case.use_chain("B"))
        self.assertEqual(case.work_node("2.1"), {}, "в цепочке B прогресса нет")
        self.assertEqual(len(case.work_plan), 3)
        self.assertTrue(case.use_chain("A"))
        self.assertEqual(case.work_node("2.1")["answer"],
                         "ПОСТАНОВИЛ: истребовать")
        self.assertIn("оператор", case.work_node("2.2")["input"])

    def test_switch_keeps_plan_in_sync(self):
        case = _case_with_chains()
        case.use_chain("C")
        self.assertEqual([step["title"] for step in case.work_plan],
                         ["О проведении дополнительной проверки",
                          "О наложении штрафной санкции"])
        self.assertEqual(case.active_chain()["letter"], "C")

    def test_unknown_letter_is_ignored(self):
        case = _case_with_chains()
        self.assertFalse(case.use_chain("Z"))
        self.assertEqual(case.work_letter, "A")

    def test_progress_rows_show_all_chains(self):
        case = _case_with_chains()
        case.set_work_node("2.1", answer="ответ ИИ", done=True)
        rows = ogp_stages.chain_progress(case)
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["done"], 1)
        self.assertEqual(rows[1]["done"], 0)
        self.assertTrue(rows[0]["active"])


class CaptionTests(unittest.TestCase):
    """Подпись главной кнопки — активный узел."""

    def test_captions_follow_the_chain(self):
        # Пин переписан в v88 (решение пользователя `flat_chain`): окно
        # показывает одну плоскую цепочку — «Шаг 2», «Шаг 3», «Шаг 4 —
        # Завершение обращения» — вместо «Этап 2.1 / Этап 2.2 / Этап 3».
        case = _case_with_chains()
        self.assertEqual(ogp_stages.node_caption(case), "Шаг 2")
        case.set_work_node("2.1", answer="ответ", done=True)
        self.assertEqual(ogp_stages.node_caption(case), "Шаг 3")
        case.set_work_node("2.2", answer="ответ", done=True)
        self.assertEqual(ogp_stages.node_caption(case),
                         "Шаг 4 — Завершение обращения")

    def test_new_case_shows_stage_one(self):
        # Пин переписан в v88 (`flat_chain`): первый шаг рассмотрения
        # обращения — «Шаг 1» (решение по обращению).
        case = gc.GovCase(number="1", appeal_raw="текст")
        self.assertEqual(ogp_stages.node_caption(case), "Шаг 1")

    def test_empty_appeal_has_no_run(self):
        case = gc.GovCase(number="1")
        self.assertFalse(ogp_stages.node_state(case, "1")["can_run"])

    def test_save_captions(self):
        # Пин переписан в v88 (`flat_chain`): подпись формирования — «для Шага
        # N» в родительном падеже; служебный узел «3» без размера цепочки
        # печатается словом шага завершения обращения.
        self.assertEqual(ogp_stages.save_caption("1"),
                         "Сформировать постановление для Шага 1")
        self.assertEqual(ogp_stages.save_caption("2.3"),
                         "Сформировать постановление для Шага 4")
        self.assertEqual(ogp_stages.save_caption("3"),
                         "Сформировать постановление для шага завершения "
                         "обращения")

    def test_save_captions_follow_the_case(self):
        """v88 (`flat_chain`): подпись по делу знает размер цепочки."""
        case = _case_with_chains()
        self.assertEqual(ogp_stages.save_caption_for(case, "1"),
                         "Сформировать постановление для Шага 1")
        self.assertEqual(ogp_stages.save_caption_for(case, "2.1"),
                         "Сформировать постановление для Шага 2")
        self.assertEqual(ogp_stages.save_caption_for(case, "3"),
                         "Сформировать постановление для Шага 4")


class OrderTests(unittest.TestCase):
    """Строгий порядок и калибровка порядка ИИ."""

    def test_next_step_blocks_until_answer(self):
        case = _case_with_chains()
        self.assertEqual(case.next_work_step(), 1)
        state = ogp_stages.node_state(case, "2.2")
        self.assertFalse(state["can_run"])
        # Пин переписан в v88 (`flat_chain`): причина блокировки называет шаг
        # плоской цепочки, а не служебный узел «2.1».
        self.assertIn("«Шаг 2»", state["hint"])
        self.assertNotIn("2.1", state["hint"])

    def test_previous_step_needs_answer(self):
        case = _case_with_chains()
        case.set_work_node("2.1", done=True)      # ответа нет
        self.assertFalse(ogp_stages.node_state(case, "2.2")["can_run"])

    def test_stale_blocks_the_next_step(self):
        case = _case_with_chains()
        case.set_work_node("2.1", answer="ответ", done=True)
        self.assertTrue(ogp_stages.node_state(case, "2.2")["can_run"])
        case.set_node_input("2.1", "новые сведения")
        self.assertTrue(case.work_node("2.1")["stale"])
        self.assertFalse(ogp_stages.node_state(case, "2.2")["can_run"])

    def test_change_input_marks_answer_stale(self):
        case = _case_with_chains()
        case.set_work_node("2.1", answer="ответ ИИ", done=True)
        self.assertTrue(case.set_node_input("2.1", "другое"))
        self.assertTrue(case.work_node("2.1")["stale"])
        # возврат прежнего текста не снимает устаревание автоматически
        case.set_node_input("2.1", "ответ ИИ")
        self.assertTrue(case.work_node("2.1")["stale"])

    def test_custom_order_keeps_done_steps(self):
        case = _case_with_chains()
        case.set_work_node("2.1", answer="ответ", done=True)
        added = case.apply_new_order([
            {"title": "Об истребовании информации", "why": "нужны данные"},
            {"title": "О наложении штрафной санкции", "why": "санкция"},
        ])
        self.assertEqual(added, 2)
        self.assertEqual(case.work_plan[0]["title"],
                         "Об истребовании видеофиксации")
        self.assertEqual(case.work_plan[1]["title"], "Об истребовании информации")
        self.assertEqual(case.work_node("2.1")["answer"], "ответ")
        self.assertEqual(case.work_custom_order, [])

    def test_stage_three_needs_all_steps(self):
        case = _case_with_chains()
        self.assertFalse(ogp_stages.node_state(case, "3")["can_run"])
        case.set_work_node("2.1", answer="ответ", done=True)
        self.assertFalse(ogp_stages.node_state(case, "3")["can_run"])
        case.set_work_node("2.2", answer="ответ", done=True)
        self.assertTrue(ogp_stages.node_state(case, "3")["can_run"])


class VerdictTests(unittest.TestCase):
    def test_positive_and_negative(self):
        self.assertEqual(ogp_stages.verdict_of(
            "ПОСТАНОВИЛ:\n1. Истребовать видеофиксацию."), "positive")
        self.assertEqual(ogp_stages.verdict_of(
            "ПОСТАНОВИЛ:\n1. В удовлетворении требований отказать."), "negative")
        self.assertEqual(ogp_stages.verdict_of(""), "")


class ContextTests(unittest.TestCase):
    """Память цепочки в заявке к ИИ."""

    def test_context_has_all_stages(self):
        case = _case_with_chains()
        case.intake_basis = "ст. 14 Регламента"
        case.set_work_node("1", input="обращение целиком",
                           answer="===ПРОВЕРКА ОБРАЩЕНИЯ===\nСостояние: Принято")
        case.set_work_node("2.1", input="что было на записи",
                           answer="ПОСТАНОВИЛ: истребовать")
        text = ogp_stages.context_block(case, "2.2")
        # Пин переписан в v88 (`flat_chain`): память дела печатается шагами —
        # «ШАГ 1 — решение», «ШАГ 2 — название», «ВАРИАНТЫ ЦЕПОЧКИ ШАГОВ».
        self.assertIn("СВЕДЕНИЯ ПО ДЕЛУ (память предыдущих шагов):", text)
        self.assertIn("ШАГ 1 — решение: принятие", text)
        self.assertIn("ст. 14 Регламента", text)
        self.assertIn("ШАГ 2 — ", text)
        self.assertIn("ПОСТАНОВИЛ: истребовать", text)
        self.assertIn("ВАРИАНТЫ ЦЕПОЧКИ ШАГОВ:", text)

    def test_current_input_is_not_duplicated(self):
        case = _case_with_chains()
        case.set_work_node("2.1", answer="ответ", done=True)
        case.set_node_input("2.2", "текущий ввод прокурора")
        text = ogp_stages.context_block(case, "2.2")
        self.assertNotIn("текущий ввод прокурора", text)

    def test_node_request_contains_input_and_task(self):
        case = _case_with_chains()
        case.set_work_node("2.1", answer="ответ", done=True)
        case.set_node_input("2.2", "оператор подтвердил, что запись есть")
        text = gc.node_request(case, "2.2", "Прокурор X")
        # Пин переписан в v88 (`flat_chain`): узел «2.2» цепочки из двух шагов
        # — это «Шаг 3», а прежний «ПОДЭТАП 2.1» печатается как «ШАГ 2».
        self.assertIn("шаг 3", text.lower())
        self.assertIn("оператор подтвердил", text)
        self.assertIn("ШАГ 2 — ", text)
        self.assertIn("ЗАДАЧА", text)
        self.assertNotIn("текущий ввод", text)

    def test_stage_three_request_lets_ai_choose(self):
        case = _case_with_chains()
        text = gc.node_request(case, "3")
        self.assertIn("ИТОГОВОЕ решение", text)
        self.assertIn("Сам выбери вид завершения", text)

    def test_reorder_request_lists_custom_order(self):
        case = _case_with_chains()
        case.set_custom_order(["О наложении штрафной санкции",
                               "Об истребовании информации"])
        text = gc.reorder_request(case)
        self.assertIn("ПРОКУРОР ИЗМЕНИЛ ПОРЯДОК", text)
        self.assertIn("1. О наложении штрафной санкции", text)
        # Пин переписан в v88 (`flat_chain`): заявка говорит о шагах цепочки.
        self.assertIn("Выполненные шаги не меняй", text)


class PrettyAnswerTests(unittest.TestCase):
    """Поле 2 показывается как документ, а не как JSON."""

    def test_fields_go_in_document_order(self):
        class FakeDoc:
            def to_dict(self):
                return {"author_name": "Marcus Nomad", "doc_type": "О принятии",
                        "doc_number": "AG-4", "established": "Установлено …",
                        "resolved": "1. Принять к производству."}

        text = ogp_stages.pretty_answer(FakeDoc())
        self.assertTrue(text.startswith("Номер постановления: AG-4"))
        self.assertIn("Постановление вынес: Marcus Nomad", text)
        self.assertIn("УСТАНОВИЛ:", text)
        self.assertIn("ПОСТАНОВИЛ:", text)
        self.assertNotIn('"author_name"', text)

    def test_raw_answer_strips_service_markers(self):
        text = ogp_stages.pretty_answer(None, "===ПОСТАНОВЛЕНИЕ===\nПОСТАНОВИЛ: тест")
        self.assertNotIn("===", text)
        self.assertIn("ПОСТАНОВИЛ: тест", text)


class SerializeTests(unittest.TestCase):
    """Дело сохраняет и восстанавливает цепочки и узлы."""

    def test_round_trip(self):
        case = _case_with_chains()
        case.set_work_node("2.1", answer="ответ", done=True,
                           png="/tmp/AG-9/эт.2.1/page1.png")
        case.set_node_input("2.2", "ввод")
        restored = gc.GovCase.from_dict(case.to_dict())
        self.assertEqual(len(restored.work_chains), 3)
        self.assertEqual(restored.work_letter, "A")
        self.assertEqual(restored.work_node("2.1")["png"],
                         "/tmp/AG-9/эт.2.1/page1.png")
        self.assertEqual(restored.work_node("2.2")["input"], "ввод")

    def test_legacy_case_becomes_single_chain(self):
        legacy = {"number": "7", "appeal_raw": "текст",
                  "status": "in_progress", "outcome": "accept",
                  "work_plan": [{"n": 1, "title": "О вызове на допрос",
                                 "done": True, "doc_number": "AG-7"}]}
        case = gc.GovCase.from_dict(legacy)
        self.assertEqual(len(case.work_chains), 1)
        self.assertEqual(case.work_chains[0]["letter"], "A")
        self.assertEqual(case.work_node("2.1")["doc_number"], "AG-7")
        self.assertTrue(case.work_node("2.1")["done"])


class ImportGuardTests(unittest.TestCase):
    """v62.1–v62.2: незаметные пропуски имён роняют форму при открытии.

    Два краша подряд из логов пользователя:

    * `20261125-151551-4292-0d0c1d` — `NameError` в `_build_chain_tab`:
      использовался `ogp_stages`, но модуль не был импортирован;
    * `20261125-164215-20408-bec` — `NameError` в `_build_requisites`:
      использовался `QGridLayout`, которого не было в списке импортов
      `PyQt6.QtWidgets`.

    Оба случая синтаксически корректны, поэтому `py_compile` и проверки по
    тексту их не видели. Тест разбирает модули через `ast` и требует, чтобы
    КАЖДОЕ имя, которое читается (в том числе голое `QGridLayout()`), было
    импортировано или определено в файле.
    """

    FILES = ("postanovlenie_prokuror_ui.py", "main.py", "gov_case.py",
             "ogp_stages.py", "ogp_chain.py", "ogp_flow.py")

    #: Встроенные имена, которые Python подставляет сам.
    BUILTIN_EXTRA = ("__file__", "__name__", "__doc__", "__package__",
                     "__spec__", "__loader__", "__builtins__")

    @staticmethod
    def _available_names(tree):
        import builtins
        names = set(dir(builtins)) | set(ImportGuardTests.BUILTIN_EXTRA)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names |= {alias.asname or alias.name.split(".")[0]
                          for alias in node.names}
            elif isinstance(node, ast.ImportFrom):
                names |= {alias.asname or alias.name for alias in node.names}
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                                   ast.ClassDef)):
                names.add(node.name)
            elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
                names.add(node.id)
            elif isinstance(node, ast.arg):
                names.add(node.arg)
            elif isinstance(node, ast.ExceptHandler) and node.name:
                names.add(node.name)
            elif isinstance(node, ast.Global):
                names |= set(node.names)
        return names

    def test_every_used_name_is_defined(self):
        for name in self.FILES:
            tree = ast.parse(_src(name))
            available = self._available_names(tree)
            used = {node.id for node in ast.walk(tree)
                    if isinstance(node, ast.Name)
                    and isinstance(node.ctx, ast.Load)}
            missing = sorted(used - available)
            self.assertEqual(missing, [], f"{name}: имя не импортировано {missing}")

    def test_form_imports_stages_module(self):
        ui = _src("postanovlenie_prokuror_ui.py")
        self.assertIn("import ogp_stages", ui)
        # форма разбирает ответ ИИ через gdata (в v62 был вызов несуществующего pgov)
        self.assertNotIn("pgov.", ui)

    #: Атрибуты, которые форма наследует от QDialog: их не присваивают в коде.
    INHERITED = ("accept", "reject", "move", "resize", "width", "height",
                 "screen", "childAt", "frameGeometry", "geometry", "size",
                 "setMinimumSize", "setModal", "setStyleSheet", "update",
                 "setWindowFlags", "setWindowTitle", "setWindowIcon", "show",
                 "hide", "close", "setFocus", "setWindowOpacity", "raise",
                 "activateWindow")

    def test_no_references_to_missing_widgets(self):
        """v62.3: `self.cb_type` и `self.cb_stage` роняли «Новое обращение».

        Вкладка «Постановление» удалена в v62, комбобоксы этапа и вида
        решения форма больше не создаёт, а код на них ссылался — `py_compile`
        и проверка импортов такого не видят, потому что имя синтаксически
        корректно и падает только при вызове (лог
        `20261125-194436-20848-ebcda6`: `AttributeError` в `new_case` →
        `_fill_types`).

        Тест собирает все атрибуты `self.*`, которые форма где-либо создаёт
        или объявляет методом, и требует, чтобы читались только они.
        """
        tree = ast.parse(_src("postanovlenie_prokuror_ui.py"))
        known = set(self.INHERITED)
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                known.add(node.name)
            elif (isinstance(node, ast.Attribute)
                  and isinstance(node.ctx, ast.Store)
                  and isinstance(node.value, ast.Name)
                  and node.value.id == "self"):
                known.add(node.attr)
        # сигналы формы объявлены как атрибуты класса
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        known.add(target.id)
        missing = {}
        for node in ast.walk(tree):
            if (isinstance(node, ast.Attribute)
                    and isinstance(node.ctx, ast.Load)
                    and isinstance(node.value, ast.Name)
                    and node.value.id == "self"
                    and node.attr not in known):
                missing.setdefault(node.attr, []).append(node.lineno)
        self.assertEqual(missing, {}, f"self.* не создаётся нигде: {missing}")

    def test_new_case_does_not_touch_removed_combos(self):
        """`new_case` не должен обращаться к удалённым комбобоксам."""
        tree = ast.parse(_src("postanovlenie_prokuror_ui.py"))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "new_case":
                attrs = {n.attr for n in ast.walk(node)
                         if isinstance(n, ast.Attribute)
                         and isinstance(n.value, ast.Name)
                         and n.value.id == "self"}
                self.assertNotIn("cb_type", attrs)
                self.assertNotIn("cb_stage", attrs)
                break
        else:
            self.fail("new_case не найден")

    @staticmethod
    def _type_names(args):
        """Имена типов в декораторе/объявлении сигнала: (object, str, …)."""
        names = []
        for arg in args:
            names.append(getattr(arg, "id", getattr(arg, "attr", "?")))
        return tuple(names)

    def test_slot_signature_matches_signal(self):
        """v62.4: `connect()` падал с TypeError на несовпадении сигнатуры.

        Лог `20261125-202752-17212-a6ba4d`: «Новое обращение» → `TypeError` в
        `_open_postanovlenie_prokurora`, без единого кадра внутри формы. Значит
        упало само подключение сигнала: сигнал объявлен как
        `pyqtSignal(object, object, str)`, а слот в `main.py` — как
        `@pyqtSlot(object, str, object)`. Важно, что совпадать обязаны не
        только число аргументов, но и типы: у обоих вариантов их по три.
        """
        ui = ast.parse(_src("postanovlenie_prokuror_ui.py"))
        signals = {}
        for node in ast.walk(ui):
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
                func = node.value.func
                name = getattr(func, "id", getattr(func, "attr", ""))
                if name == "pyqtSignal":
                    for target in node.targets:
                        if isinstance(target, ast.Name):
                            signals[target.id] = self._type_names(node.value.args)
        # v64: сигнала локальной печати узла больше нет — «Сформировать»
        # отправляет заявку в чат, а PNG печатает ответ ИИ.
        # v65: единственная заявка формы уходит через чистый чат
        # (`restart_requested`); отдельного сигнала «в текущий диалог» нет —
        # на странице с историей клиент разбирал ответ прошлого шага.
        self.assertNotIn("print_node_document", signals)
        self.assertNotIn("send_in_chat", signals)
        self.assertIn("restart_requested", signals)

        main_tree = ast.parse(_src("main.py"))
        slots = {}
        for node in ast.walk(main_tree):
            if isinstance(node, ast.FunctionDef):
                for deco in node.decorator_list:
                    if isinstance(deco, ast.Call) and getattr(
                            deco.func, "id", "") == "pyqtSlot":
                        slots[node.name] = self._type_names(deco.args)
        checked = 0
        for node in ast.walk(main_tree):
            # dlg.<signal>.connect(self.<slot>)
            if not (isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "connect" and node.args):
                continue
            attr = node.func.value
            if not (isinstance(attr, ast.Attribute)
                    and isinstance(attr.value, ast.Name)
                    and attr.value.id == "dlg"):
                continue
            target = node.args[0]
            if not (isinstance(target, ast.Attribute)
                    and isinstance(target.value, ast.Name)
                    and target.value.id == "self"):
                continue
            signal, slot = attr.attr, target.attr
            if signal not in signals or slot not in slots:
                continue        # слот без декоратора: PyQt принимает любой callable
            checked += 1
            self.assertEqual(
                signals[signal], slots[slot],
                f"{signal} (сигнал) ↔ {slot} (слот): сигнатуры расходятся")
        self.assertGreater(checked, 0, "не нашлось ни одной пары сигнал→слот")

    def test_no_orphan_node_print_slot(self):
        """v64: слот локальной печати узла удалён вместе с сигналом.

        «Сформировать» отправляет заявку в чат, документ печатает
        `_apply_gov_answer` — второй путь печати был бы мертвым кодом и
        печатал бы PNG из служебного блока этапа 1 (выгрузка
        `этап-1 — принятие.7z`).
        """
        main = _src("main.py")
        ui = _src("postanovlenie_prokuror_ui.py")
        self.assertNotIn("_print_gov_node", main)
        self.assertNotIn("print_node_document", main)
        self.assertNotIn("print_node_document", ui)

    def test_qt_widgets_used_by_form_are_imported(self):
        """Каждый Q-класс из формы присутствует в импорте QtWidgets."""
        ui = _src("postanovlenie_prokuror_ui.py")
        head = ui[ui.index("from PyQt6.QtWidgets import"):
                  ui.index("import ai_request")]
        for widget in ("QGridLayout", "QComboBox", "QScrollArea", "QTabWidget",
                       "QListWidget", "QPlainTextEdit", "QLabel"):
            self.assertIn(widget, head, widget)


class FormSourceTests(unittest.TestCase):
    """Раскладка формы после v62."""


    def setUp(self):
        self.ui = _src("postanovlenie_prokuror_ui.py")

    def test_old_tabs_are_removed(self):
        self.assertNotIn('self.tabs.addTab(self._build_work_tab()', self.ui)
        self.assertNotIn('self.tabs.addTab(self._build_document_tab()', self.ui)
        # v80: название первой вкладки даёт режим окна (пункт 4.1).
        # Пин переписан в v89 (решение пользователя `window_names`): вкладка
        # цепочки переименована в «Цепочка шагов» — v88 (`flat_chain`) убрал
        # этапы, а первая вкладка зовётся по содержимому: «Обращение» или
        # «Ситуация».
        for tab in ("Цепочка шагов", "История"):
            self.assertIn(f'"{tab}")', self.ui)
        self.assertIn('modes.text(self.mode, "tab_case")', self.ui)

    def test_chain_tab_has_all_three_stages(self):
        block = self.ui[self.ui.index("def _build_chain_tab"):
                        self.ui.index("def _refresh_chain_view")]
        # v80, пункт 4.1: блоки всех трёх разделов строятся по-прежнему, а
        # показывает их режим окна (`_apply_mode_stages`): в постановлении
        # прокурора разделы решения по обращению и завершения скрыты. Пин
        # переписан в v88 (решение пользователя `flat_chain`): заголовки —
        # из единого источника `gov_steps.section_title` и говорят шагами.
        for kind in ("intake", "measure", "close"):
            self.assertIn(f'steps.section_title(self.mode, "{kind}")', block)
        self.assertNotIn("modes.stage_title(self.mode,", block)
        self.assertIn("_apply_mode_stages", block)
        profiles = _src("gov_modes.py")
        for marker in ("Этап 1. Решение по обращению",
                       "Этап 2. Цепочка постановлений по существу",
                       "Этап 3. Итог по обращению"):
            self.assertIn(marker, profiles)
        self.assertIn("ogp_stages.STAGE1_STATES", block)
        self.assertIn("_save_node_document", block)
        self.assertIn("Согласовать порядок", block)

    def test_each_stage_has_its_own_save_button(self):
        for name in ("stage1_save", "step_save", "stage3_save"):
            self.assertIn(f"self.{name} = QPushButton", self.ui)
        self.assertIn("save_caption", self.ui)

    def test_input_change_marks_answer_stale(self):
        block = self.ui[self.ui.index("def _on_facts_input_changed"):
                        self.ui.index("def _save_facts")]
        self.assertIn("set_node_input", block)

    def test_answer_field_is_read_only(self):
        self.assertIn("self.facts_answer.setReadOnly(True)", self.ui)

    def test_main_button_sends_node_not_print(self):
        """v67 (п.3): главная кнопка отправляет ЕДИНСТВЕННУЮ заявку узла.

        Решение пользователя `one_call`: «Этап N» сразу шлёт заявку «… —
        ДОКУМЕНТ», её ответ сохраняется в узел и из него же печатается PNG.
        Второго запроса (ответ узла + авто-заявка документа) больше нет.
        """
        block = self.ui[self.ui.index("def _run_main_action"):
                        self.ui.index("def _save_node_document")]
        self.assertIn("_send_node_document", block)
        self.assertNotIn("print_node_document", block)
        # Пин переписан в v88 (`flat_chain`): имя файла заявки — в нумерации
        # окна, а окно показывает плоскую цепочку шагов: в папке «Шаг 1 —
        # возбуждение УД» лежит «Заявка (Шаг 1).txt».
        self.assertIn("shown = steps.caption_by_case(self.case, kind)", block)
        self.assertIn('request_name=f"Заявка ({shown}).txt"', block)

    def test_requisites_use_grid(self):
        block = self.ui[self.ui.index("def _build_requisites"):
                        self.ui.index("def _refresh_main_action")]
        self.assertIn("QGridLayout", block)
        self.assertIn("Сохранение", block)
        # длинной строки про путь PNG больше нет
        self.assertNotIn("PNG сохраняется сюда", self.ui)

    def test_long_hints_are_removed(self):
        for text in ("Сначала вставьте текст обращения и нажмите",
                     "Эти блоки — данные для ИИ",
                     "Проверь ТОЛЬКО само обращение"):
            self.assertNotIn(text, self.ui)
        self.assertNotIn("нажмите «Этап 1»: ИИ решит", self.ui)

    def test_main_prints_node_png(self):
        """v64: PNG узла печатает ответ ИИ, а не локальная кнопка."""
        main = _src("main.py")
        self.assertIn("def _apply_gov_answer", main)
        self.assertIn("_doc_node_kind", main)
        # v65: заявка узла уходит через чистый чат.
        self.assertIn("dlg.restart_requested.connect", main)
        self.assertNotIn("def _on_send_in_chat", main)

    def test_prompt_133_exists(self):
        prompt = (ROOT.parent / "Для новой версии" / "Текущий промт"
                  / "promt 1.33.txt")
        self.assertTrue(prompt.exists(), "нужен новый файл промта 1.33")
        text = prompt.read_text(encoding="utf-8")
        self.assertIn("1.33", text.splitlines()[0])
        self.assertIn("ЦЕПОЧКИ ЭТАПА 2", text)


if __name__ == "__main__":
    unittest.main()
