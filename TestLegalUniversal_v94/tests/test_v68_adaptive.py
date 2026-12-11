"""test_v68_adaptive.py — адаптивная цепочка этапа 2 и раунды уточнения.

Что случилось (выгрузка «Постановление_68.7z», дело Jonny Zakonov, ID 55454,
против вице-губернатора Qwikus Killa, StaticID 11736). Этап 1 отработал штатно:
обращение принято, ИИ прислал три варианта цепочки этапа 2 (A — «Полное
расследование через ордер AI», 5 шагов; B — «Прокурорское реагирование без
уголовного преследования», 2 шага; C — «Прекращение при подтверждении
законности», 2 шага). Прокурор прошёл «2.1 Об истребовании информации», а затем
в окне «Обстоятельства», в поле «Что стало известно (ввод прокурора)», ввёл
ОФИЦИАЛЬНЫЕ ПОЯСНЕНИЯ вице-губернатора (1637 знаков): основанием внесения
заявителя в чёрный список Правительства были ордера AS №200 от 19.11.2026,
№132 и №128, и эти пояснения подтверждают законность внесения, а не
устанавливают вину.

Пояснения до ИИ дошли — они напечатаны в заявке «Заявка (Этап 2.2).txt»
разделом «ЧТО СТАЛО ИЗВЕСТНО (ввод прокурора, учти обязательно):», и ИИ
сослался на них в мотивировке. Но вынес он РОВНО «О получении ордера Access to
Investigation», потому что заявка требовала документ заданного подэтапа
(«ЗАДАЧА: вынеси постановление по подэтапу 2.2 из 5»), а порядок этапа 2 в
клиенте пересобирается только вручную («Согласовать порядок» → блок
«===ПЛАН ЭТАПА 2===»). В деле `work_custom_order = []` — калибровка ни разу не
запускалась, поэтому цепочка A дошла до «2.5 О передаче материала в суд»:
законность подтверждена пояснениями, а дело всё равно ведётся к суду.

Недостаток не функциональный, а логический: этап 2 статичен. v68 добавляет два
слоя, которые это исправляют.

Решения пользователя, по которым написаны эти тесты:

* `from_first` — начальный план «Адаптивного варианта» = копия первой цепочки
  ИИ; нового блока в ответе этапа 1 не появляется;
* `smart` — остаток цепочки пересобирается автоматически ТОЛЬКО при поводе
  (изменено «Что стало известно», вердикт шага отрицательный, завершён раунд
  уточнения); без повода — кнопка «Адаптировать цепочку»;
* `optional` — раунды уточнения не блокируют переход к следующему подэтапу,
  порядок и блокировки v67 не меняются, подпись главной кнопки становится
  «Этап 2.N-2 (уточнение)»;
* `stage2_3` — окно уточнения работает на подэтапах 2.N и на этапе 3; этап 1 —
  по-прежнему;
* `separate` — ответы раунда живут в `node["clarify"]` и уходят разделом
  «УТОЧНЕНИЯ ПОДЭТАПА (вопрос — ответ)»; поле «Что стало известно» не
  меняется, поэтому документ подэтапа не устаревает; раунд сохраняется в папке
  подэтапа файлом «Уточнение 2.N-2.txt»;
* `ai_typed` — тип вопроса задаёт ИИ (один вариант / несколько / свободный
  ответ), а при кривом типе клиент подстраховывается одиночным выбором;
* `new_only` — адаптивный вариант только у дел, созданных в v68; старые
  `case.json` работают точно как в v67;
* `cap5` — потолок 5 раундов на узел, «Достаточно — действовать по имеющейся
  информации» доступна всегда, а при неразобранном блоке прокурор видит текст
  ответа и кнопки «Повторить уточнение» / «Достаточно».

Промт — `promt 1.40.txt` (создан рядом с 1.39, сам 1.39 не менялся).
"""

from __future__ import annotations

import ast
import json
import tempfile
import unittest
from pathlib import Path

import gov_case as gc
import ogp_chain
import ogp_stages

ROOT = Path(__file__).resolve().parent.parent
PROMPTS = ROOT.parent / "Для новой версии" / "Текущий промт"


def _src(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def _method(source: str, name: str) -> str:
    """Тело метода/функции из исходника (PyQt6 в окружении нет)."""
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                and node.name == name:
            return ast.get_source_segment(source, node) or ""
    return ""


#: Ответ этапа 1 из выгрузки: три варианта цепочки (тексты шагов сокращены до
#: канонических названий, маркеры — дословно как в «Проверка обращения.txt»).
STAGE1_ANSWER = """===ПРОВЕРКА ОБРАЩЕНИЯ===
Состояние: Принято
Основание: п. 1 ст. 16 Регламента ОГП
Вид решения: О принятии обращения к производству
Что проверить: истребовать материалы Правительства, решить вопрос об ордере
===КОНЕЦ ПРОВЕРКИ===

===ЦЕПОЧКИ ЭТАПА 2===
===ЦЕПОЧКА A: Полное расследование через ордер AI===
ЗАЧЕМ: позволяет установить факт нарушения и довести дело до суда
1. Об истребовании информации — получить материалы Правительства
2. О получении ордера Access to Investigation — доступ к защищённым данным
3. О возбуждении уголовного дела — при подтверждении состава нарушения
4. О вызове на допрос — получить показания вице-губернатора
5. О передаче материала в суд — предать суду
===ЦЕПОЧКА B: Прокурорское реагирование без уголовного преследования===
ЗАЧЕМ: быстрее, но без уголовного дела
1. Об истребовании информации — получить материалы
2. О мерах прокурорского реагирования — устранить нарушение
===ЦЕПОЧКА C: Прекращение при подтверждении законности===
ЗАЧЕМ: если законность внесения подтвердится
1. Об истребовании информации — получить материалы
2. Об отказе в удовлетворении обращения — законность подтверждена
===КОНЕЦ ЦЕПОЧЕК===

===РЕКОМЕНДАЦИИ===
1. Истребовать материалы Правительства — без них выводы недоказуемы
===КОНЕЦ РЕКОМЕНДАЦИЙ===
===КОНЕЦ ОТВЕТА===
"""

#: Ответ ИИ на заявку уточнения: три вопроса трёх типов + блок нового порядка.
CLARIFY_ANSWER = """===УТОЧНЕНИЕ ЭТАПА===
1. Получено ли официальное пояснение Правительства по факту внесения заявителя в список? [тип: один вариант]
- Да, пояснение подтверждает законность внесения
- Да, пояснение законность внесения не подтверждает
- Нет, пояснения не поступало
2. Какие документы названы основанием внесения в список? [тип: несколько вариантов]
- Ордер AS №200 от 19.11.2026
- Решение комиссии №132
- Решение комиссии №128
3. Укажите номер и дату иска заявителя в Окружной суд. [тип: свободный ответ]
===КОНЕЦ УТОЧНЕНИЯ===

===ПЛАН ЭТАПА 2===
1. Об истребовании информации — материалы получены, подэтап вынесен
2. Об отказе в удовлетворении обращения — законность внесения подтверждена пояснениями
===КОНЕЦ ПЛАНА===
===КОНЕЦ ОТВЕТА===
"""

#: Пояснения вице-губернатора из выгрузки (сокращено) — то, что ввёл прокурор.
GOVERNOR_NOTES = (
    "ОФИЦИАЛЬНЫЕ ПОЯСНЕНИЯ вице-губернатора Qwikus Killa: основанием внесения "
    "Jonny Zakonov (ID 55454) в чёрный список Правительства послужили ордера "
    "AS №200 от 19.11.2026, №132 и №128; внесение произведено в пределах "
    "полномочий и не рассматривается как установление вины.")

#: Маркеры ответа, которых НЕ ДОЛЖНО быть в тексте заявки (правило v44: «ни
#: одной строки-маркера ответа в заявке, иначе клиент принимает свою заявку за
#: готовый ответ ИИ»).
ANSWER_MARKERS = (
    "===УТОЧНЕНИЕ ЭТАПА===", "===КОНЕЦ УТОЧНЕНИЯ===",
    "===ПЛАН ЭТАПА 2===", "===КОНЕЦ ПЛАНА===",
    "===ПОСТАНОВЛЕНИЕ===", "===КОНЕЦ ПОСТАНОВЛЕНИЯ===",
    "===ЦЕПОЧКИ ЭТАПА 2===", "===КОНЕЦ ЦЕПОЧЕК===",
    "===КОНЕЦ ОТВЕТА===",
)


def _case(adaptive: bool = True) -> gc.GovCase:
    """Дело v68 после этапа 1: три варианта ИИ + адаптивный."""
    case = gc.GovCase(number="1", appeal_raw=(
        "Заявитель Jonny Zakonov, ID 55454: 17.11.2026 внесён в чёрный список "
        "Правительства по п. «ж» ч. 1 ст. 20 ТК СА, не уведомлён. Просит "
        "истребовать материалы, решить вопрос об ордере Access to Investigation "
        "и оценить действия по ч. 1 ст. 15.1 и 15.1.1 УК."), adaptive=adaptive)
    case.outcome = ogp_chain.OUTCOME_ACCEPT
    case.numbering = "v66"
    case.doc_base = "0001"
    case.apply_chains(ogp_stages.split_chains(STAGE1_ANSWER))
    case.set_work_node("1", answer=STAGE1_ANSWER, done=True, verdict="positive",
                       when="17.11.2026 18:00")
    return case


def _done_step(case: gc.GovCase, number: int, verdict: str = "positive",
               title: str = "") -> None:
    """Подэтап вынесен: ответ ИИ, PNG, номер постановления (как в клиенте)."""
    step = {}
    for item in case.current_plan():
        if int(item.get("n") or 0) == number:
            step = item
            break
    case.set_work_node(f"2.{number}",
                       answer=f"ПОСТАНОВИЛ: {title or step.get('title', '')}. "
                              "Подэтап выполнен.",
                       done=True, stale=False, verdict=verdict,
                       doc_number=f"0001-{number + 1}", png=f"стр. {number}.png",
                       when="17.11.2026 19:00")
    case.mark_work_step(number, doc_number=f"0001-{number + 1}",
                        png=f"стр. {number}.png", verdict=verdict)


# --------------------------------------------------------------------------- #
#  Разбор блока уточнения
# --------------------------------------------------------------------------- #

class ClarifyParseTests(unittest.TestCase):
    """`ogp_chain.parse_questions` — блок вопросов из ответа ИИ."""

    def test_parses_three_typed_questions(self):
        rows = ogp_chain.parse_questions(CLARIFY_ANSWER)
        self.assertEqual([row["n"] for row in rows], [1, 2, 3])
        self.assertEqual([row["type"] for row in rows],
                         [ogp_chain.QUESTION_SINGLE, ogp_chain.QUESTION_MULTI,
                          ogp_chain.QUESTION_FREE])
        self.assertEqual(len(rows[0]["options"]), 3)
        self.assertEqual(rows[1]["options"][0], "Ордер AS №200 от 19.11.2026")
        self.assertEqual(rows[2]["options"], [])
        # Метка типа в текст вопроса не попадает.
        self.assertNotIn("[тип:", rows[0]["text"])
        self.assertIn("официальное пояснение", rows[0]["text"])

    def test_no_markers_means_no_questions(self):
        self.assertEqual(ogp_chain.parse_questions("Обычный текст ответа"), [])
        self.assertFalse(ogp_chain.questions_present("Обычный текст"))
        self.assertTrue(ogp_chain.questions_present(CLARIFY_ANSWER))

    def test_type_marker_is_read_case_and_space_insensitive(self):
        for mark, expected in (("[тип: один вариант]", ogp_chain.QUESTION_SINGLE),
                               ("[тип: несколько вариантов]", ogp_chain.QUESTION_MULTI),
                               ("[тип: свободный ответ]", ogp_chain.QUESTION_FREE),
                               ("[тип:один_вариант]", ogp_chain.QUESTION_SINGLE),
                               ("(type: MULTI)", ogp_chain.QUESTION_MULTI),
                               ("[тип: Free]", ogp_chain.QUESTION_FREE)):
            text = ("===УТОЧНЕНИЕ ЭТАПА===\n"
                    f"1. Вопрос прокурору {mark}\n- Первый\n- Второй\n"
                    "===КОНЕЦ УТОЧНЕНИЯ===\n")
            rows = ogp_chain.parse_questions(text)
            self.assertEqual(rows[0]["type"], expected, mark)

    def test_bad_type_falls_back_to_single_choice(self):
        """Решение `ai_typed`: кривой тип при вариантах — одиночный выбор."""
        text = ("===УТОЧНЕНИЕ ЭТАПА===\n"
                "1. Вопрос с непонятной меткой [тип: какой-то]\n"
                "- Первый\n- Второй\n"
                "===КОНЕЦ УТОЧНЕНИЯ===\n")
        self.assertEqual(ogp_chain.parse_questions(text)[0]["type"],
                         ogp_chain.QUESTION_SINGLE)

    def test_choice_without_options_becomes_free_answer(self):
        """Тип «один вариант» без вариантов — свободный ответ: выбирать нечего."""
        text = ("===УТОЧНЕНИЕ ЭТАПА===\n"
                "1. Укажите номер ордера [тип: один вариант]\n"
                "===КОНЕЦ УТОЧНЕНИЯ===\n")
        self.assertEqual(ogp_chain.parse_questions(text)[0]["type"],
                         ogp_chain.QUESTION_FREE)

    def test_missing_type_with_options_is_single(self):
        text = ("===УТОЧНЕНИЕ ЭТАПА===\n1. Вопрос без метки типа\n"
                "- Да\n- Нет\n===КОНЕЦ УТОЧНЕНИЯ===\n")
        self.assertEqual(ogp_chain.parse_questions(text)[0]["type"],
                         ogp_chain.QUESTION_SINGLE)

    def test_tolerates_layout_noise(self):
        """Перенос строки вопроса, «Вопрос 1 —», звёздочки и описка в нумерации."""
        text = (
            "===УТОЧНЕНИЕ ЭТАПА===\n"
            "Вопрос 1 — Получено ли пояснение\n"
            "  Правительства по факту внесения? [тип: один вариант]\n"
            "* Да, получено\n"
            "• Нет, не получено\n"
            "2. Какие документы названы основанием? [тип: несколько вариантов]\n"
            "5. Ордер AS №200\n"          # описка нумерации → вариант ответа
            "- Решение комиссии №132\n"
            "===КОНЕЦ УТОЧНЕНИЯ===\n")
        rows = ogp_chain.parse_questions(text)
        self.assertEqual([row["n"] for row in rows], [1, 2])
        self.assertIn("Правительства по факту внесения?", rows[0]["text"])
        self.assertEqual(rows[0]["options"], ["Да, получено", "Нет, не получено"])
        self.assertEqual(rows[1]["options"],
                         ["Ордер AS №200", "Решение комиссии №132"])

    def test_round_labels(self):
        """Первый слой — документ («2.N-1»), уточнения нумеруются со второго."""
        self.assertEqual(ogp_chain.clarify_round_label("2.1", 0), "2.1-2")
        self.assertEqual(ogp_chain.clarify_round_label("2.1", 1), "2.1-3")
        self.assertEqual(ogp_chain.clarify_round_label("2.4", 3), "2.4-5")
        self.assertEqual(ogp_chain.clarify_round_label("3", 0), "3-2")

    def test_plan_block_is_still_readable(self):
        """Один ответ — и вопросы, и новый порядок (экономия круга переписки)."""
        steps = ogp_chain.parse_plan(CLARIFY_ANSWER)
        self.assertTrue(ogp_chain.plan_present(CLARIFY_ANSWER))
        self.assertEqual([step["n"] for step in steps], [1, 2])
        self.assertEqual(steps[1]["title"], "Об отказе в удовлетворении обращения")


# --------------------------------------------------------------------------- #
#  Адаптивный вариант цепочки (решение `from_first`)
# --------------------------------------------------------------------------- #

class AdaptiveChainTests(unittest.TestCase):

    def test_adaptive_variant_is_added_from_the_first_chain(self):
        case = _case()
        letters = [str(chain.get("letter")) for chain in case.work_chains]
        self.assertEqual(letters, [ogp_stages.ADAPTIVE_LETTER, "A", "B", "C"])
        adaptive = ogp_stages.adaptive_chain(case)
        self.assertEqual(adaptive.get("title"), ogp_stages.ADAPTIVE_TITLE)
        # План — копия ПЕРВОЙ цепочки ИИ (вариант A, 5 шагов).
        first = [chain for chain in case.work_chains
                 if str(chain.get("letter")) == "A"][0]
        self.assertEqual([step["title"] for step in adaptive["steps"]],
                         [step["title"] for step in first["steps"]])
        self.assertEqual([step["n"] for step in adaptive["steps"]], [1, 2, 3, 4, 5])

    def test_adaptive_variant_is_the_working_chain(self):
        case = _case()
        self.assertEqual(case.work_letter, ogp_stages.ADAPTIVE_LETTER)
        self.assertTrue(ogp_stages.adaptive_active(case))
        self.assertTrue(ogp_stages.adaptive_available(case))
        self.assertEqual(len(case.current_plan()), 5)
        self.assertIn("адаптивная цепочка", ogp_stages.overall_badge(case))

    def test_ai_variants_remain_selectable_and_keep_progress(self):
        case = _case()
        _done_step(case, 1)
        self.assertTrue(case.use_chain("B"))
        self.assertEqual(case.work_letter, "B")
        self.assertEqual(len(case.current_plan()), 2)
        self.assertFalse(ogp_stages.adaptive_active(case))
        self.assertTrue(case.use_chain(ogp_stages.ADAPTIVE_LETTER))
        # Прогресс адаптивного варианта не стёрся переключением (свойство v62).
        self.assertTrue(case.work_node("2.1").get("answer"))
        self.assertEqual(case.work_node("2.1").get("doc_number"), "0001-2")

    def test_recheck_keeps_the_adapted_chain(self):
        """Повторная проверка обращения не возвращает заготовку вместо порядка."""
        case = _case()
        _done_step(case, 1)
        case.apply_new_order([
            {"title": "Об истребовании информации", "why": "вынесено"},
            {"title": "Об отказе в удовлетворении обращения", "why": "законность"},
        ])
        before = [step["title"] for step in case.current_plan()]
        case.apply_chains(ogp_stages.split_chains(STAGE1_ANSWER))
        self.assertEqual([step["title"] for step in case.current_plan()], before)
        self.assertEqual(case.work_letter, ogp_stages.ADAPTIVE_LETTER)
        # Варианты ИИ при этом пересохранены, их прогресс не тронут.
        letters = [str(chain.get("letter")) for chain in case.work_chains]
        self.assertEqual(letters, [ogp_stages.ADAPTIVE_LETTER, "A", "B", "C"])

    def test_old_case_has_no_adaptive_variant(self):
        """Решение `new_only`: дело из прежнего `case.json` живёт как в v67."""
        case = _case(adaptive=False)
        letters = [str(chain.get("letter")) for chain in case.work_chains]
        self.assertEqual(letters, ["A", "B", "C"])
        self.assertEqual(case.work_letter, "A")
        self.assertFalse(ogp_stages.adaptive_available(case))
        self.assertFalse(ogp_stages.adaptive_active(case))
        self.assertEqual(case.current_plan()[1]["title"],
                         "О получении ордера Access to Investigation")

    def test_store_marks_new_case_adaptive(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = gc.GovCaseStore(Path(tmp))
            case = store.open_or_create("Обращение гражданина о внесении в список")
            self.assertTrue(case.adaptive)
            self.assertTrue(case.new_numbering())
            self.assertEqual(case.doc_base, "0001")
            loaded = store.load(str(case.number))
            self.assertTrue(loaded.adaptive)

    def test_legacy_case_json_stays_non_adaptive(self):
        """v67 `case.json`: поля `adaptive` нет — поведение прежнее."""
        data = json.loads(json.dumps(gc.GovCase(number="3", appeal_raw="текст").to_dict()))
        data.pop("adaptive", None)
        data.pop("work_adapt_pending", None)
        case = gc.GovCase.from_dict(data)
        self.assertFalse(case.adaptive)
        self.assertFalse(case.work_adapt_pending)


# --------------------------------------------------------------------------- #
#  Слои подэтапа и раунды уточнения (решения `optional`, `stage2_3`, `cap5`)
# --------------------------------------------------------------------------- #

class ClarifyLayerTests(unittest.TestCase):

    def test_clarify_round_opens_before_the_document(self):
        """Пин переписан в v88 (решение пользователя `clarify_on_step_press`).

        Прежнее правило v68 («уточнение ПОСЛЕ документа подэтапа») снято:
        раунд открывается ПЕРВЫМ нажатием на «Шаг N — название от ИИ», то есть
        ДО постановления этого шага.
        """
        case = _case()
        self.assertEqual(ogp_stages.clarify_target(case), "2.1")
        self.assertEqual(ogp_stages.clarify_caption(case),
                         "Шаг 2 — уточнение (раунд 2-2)")
        self.assertTrue(ogp_stages.clarify_ready(case, "2.1"))
        # Главная кнопка зовёт шаг, раунд которого открыт.
        self.assertEqual(ogp_stages.node_caption(case), "Шаг 2")

    def test_clarify_layer_moves_to_the_next_step(self):
        """Пин переписан в v88 (`in_next_step_round`, `flat_chain`).

        Документ шага вынесен — раунд этого шага пройден, открыт раунд
        СЛЕДУЮЩЕГО шага: в нём и результат предыдущего, и сведения для этого.
        """
        case = _case()
        _done_step(case, 1)
        self.assertFalse(ogp_stages.clarify_ready(case, "2.1"))
        self.assertEqual(ogp_stages.clarify_target(case), "2.2")
        self.assertEqual(ogp_stages.clarify_caption(case),
                         "Шаг 3 — уточнение (раунд 3-2)")
        self.assertTrue(ogp_stages.clarify_ready(case, "2.2"))
        self.assertIn("3-2", ogp_stages.clarify_hint(case))
        state = ogp_stages.node_state(case, "2.2")
        self.assertTrue(state["clarify"]["ready"])
        self.assertEqual(state["clarify"]["label"], "3-2")
        self.assertEqual(state["clarify"]["target"], "2.2")
        # Предыдущий шаг раунда назван в подсказке и в заявке.
        self.assertEqual(ogp_stages.previous_kind(case, "2.2"), "2.1")
        request = gc.clarify_request(case, "2.2")
        self.assertIn("ЧТО ДАЛ ПРЕДЫДУЩИЙ ШАГ", request)
        self.assertIn("Шаг 2", request)
        self.assertIn("ЧЕГО НЕ ХВАТАЕТ ДЛЯ ШАГА 3 И ДАЛЬНЕЙШИХ ШАГОВ", request)

    def test_clarify_does_not_block_the_chain_order(self):
        """Решение `optional`: порядок и блокировки v67 не меняются.

        Пин переписан в v88 (`flat_chain`, `in_next_step_round`): раунд живёт
        на следующем шаге, а подписи — в плоской нумерации.
        """
        case = _case()
        _done_step(case, 1)
        self.assertEqual(case.next_work_step(), 2)
        self.assertTrue(ogp_stages.node_state(case, "2.2")["can_run"])
        self.assertFalse(ogp_stages.node_state(case, "2.3")["can_run"])
        self.assertEqual(ogp_stages.node_caption(case), "Шаг 3")
        case.apply_clarify_answer("2.2", CLARIFY_ANSWER.split("===ПЛАН")[0])
        self.assertEqual(case.next_work_step(), 2)
        self.assertTrue(ogp_stages.node_state(case, "2.2")["can_run"])
        self.assertTrue(ogp_stages.node_state(case, "2.1")["done"])
        self.assertFalse(ogp_stages.node_state(case, "2.1")["stale"])

    def test_stage_one_never_gets_a_clarify_round(self):
        case = _case()
        self.assertFalse(ogp_stages.clarify_ready(case, "1"))
        case.set_work_node("1", answer=STAGE1_ANSWER, done=True)
        self.assertFalse(ogp_stages.clarify_ready(case, "1"))

    def test_stage_three_gets_a_clarify_round(self):
        """Решение `stage2_3`: раунд работает и на последнем шаге цепочки.

        Пин переписан в v88 (`flat_chain`, `clarify_on_step_press`): узел «3»
        цепочки из пяти шагов — предпоследний «Шаг 7», а раунд открывается ДО
        его постановления.
        """
        case = _case()
        for number in range(1, len(case.current_plan()) + 1):
            _done_step(case, number)
        self.assertEqual(ogp_stages.clarify_target(case), "3")
        self.assertEqual(ogp_stages.clarify_caption(case),
                         "Шаг 7 — уточнение (раунд 7-2)")
        self.assertTrue(ogp_stages.clarify_ready(case, "3"))
        # Документ шага вынесен — раунд по нему закрыт.
        case.set_work_node("3", answer="ПОСТАНОВИЛ: передать материал в суд.",
                           done=True, verdict="positive")
        self.assertFalse(ogp_stages.clarify_ready(case, "3"))

    def test_rounds_have_no_limit(self):
        """Пин переписан в v88 (решение пользователя `no_round_limit`).

        Прежнее решение `cap5` (потолок пять раундов на узел) снято: вопросы
        идут, пока ИИ не ответит «Сведений достаточно: уточнение не
        требуется». Стоп-кран прокурора при этом остаётся (решение v85
        `unlimited_with_brake`).
        """
        case = _case()
        self.assertEqual(ogp_stages.CLARIFY_MAX, 0)
        self.assertIn("лимита нет", ogp_stages.clarify_limit_text(3))
        base = CLARIFY_ANSWER.split("===ПЛАН")[0]
        for index in range(7):
            # Пин переписан в v92 (решение пользователя `no_repeated_round`,
            # п.10 и п.21 «Обратная связь.docx» выгрузки «Постановление_92.7z»:
            # «ИИ повторяет свои ранее заданные вопросы»). Лимита раундов нет
            # (решение v88 `no_round_limit` в силе — семь кругов ниже), но
            # раунд, все вопросы которого прокурору уже задавались, больше не
            # заводится: в каждом круге свои тексты вопросов.
            block = base.replace("[тип:", f"(раунд {index + 1}) [тип:")
            self.assertTrue(ogp_stages.clarify_ready(case, "2.1"), index)
            row = case.apply_clarify_answer("2.1", block)
            self.assertEqual(row["n"], index + 1)
            # Хранение служебное («2.1-2»), печать окна — плоская («2-2»).
            self.assertEqual(row["label"], f"2.1-{index + 2}")
            self.assertEqual(
                ogp_stages.shown_clarify_label(case, row["label"]),
                f"2-{index + 2}")
            case.set_clarify_answers("2.1", [{"n": 1, "chosen": ["Нет"], "own": ""}])
        self.assertEqual(len(ogp_stages.clarify_rounds(case, "2.1")), 7)
        self.assertTrue(ogp_stages.clarify_ready(case, "2.1"))
        self.assertEqual(ogp_stages.clarify_target(case), "2.1")

    def test_enough_closes_the_layer_and_returns_the_v67_flow(self):
        # Пин переписан в v88 (`no_round_limit`, `flat_chain`, пункт 5 блока
        # промта): стоп-кран закрывает раунды шага, а ответы уходят в память
        # дела разделом «УТОЧНЕНИЯ ШАГОВ (вопрос — ответ прокурора)».
        case = _case()
        case.apply_clarify_answer("2.1", CLARIFY_ANSWER.split("===ПЛАН")[0])
        case.close_clarify("2.1")
        self.assertTrue(ogp_stages.clarify_closed(case, "2.1"))
        self.assertFalse(ogp_stages.clarify_ready(case, "2.1"))
        self.assertEqual(ogp_stages.clarify_target(case), "")
        self.assertEqual(ogp_stages.clarify_caption(case), "")
        self.assertEqual(ogp_stages.node_caption(case), "Шаг 2")
        self.assertIn("УТОЧНЕНИЯ ШАГОВ (вопрос — ответ прокурора):",
                      ogp_stages.context_block(case, "2.1"))
        self.assertIn("уточнение шага 2", ogp_stages.context_block(case, "2.1"))

    def test_answer_without_questions_is_recorded_as_enough(self):
        """Кривой блок: текст ответа сохранён, вопросов нет.

        Пин переписан в v88 (`clarify_on_step_press`): раунд живёт ДО
        документа шага, поэтому `_done_step` здесь не нужен.
        """
        case = _case()
        row = case.apply_clarify_answer(
            "2.1", "Сведений достаточно: уточнение не требуется. Пояснения "
                   "вице-губернатора подтверждают законность внесения.")
        self.assertEqual(row, {})
        data = ogp_stages.clarify_data(case, "2.1")
        self.assertTrue(data.get("enough"))
        self.assertIn("Сведений достаточно", str(data.get("enough_text")))
        # Раунд не израсходован: можно повторить уточнение.
        self.assertTrue(ogp_stages.clarify_ready(case, "2.1"))
        self.assertEqual(ogp_stages.clarify_open_round(case, "2.1"), {})

    def test_stale_input_reopens_the_clarify_round(self):
        """Пин переписан в v88 (`clarify_on_step_press`, `in_next_step_round`).

        Прежнее правило («устаревший ввод прячет слой уточнения — сначала
        прогнать подэтап») снято: раунд идёт ДО документа шага, поэтому новый
        ввод прокурора попадает именно в раунд этого шага. Если документ уже
        вынесен и ввод изменился (`stale`), раунд шага открывается снова —
        постановление придётся переснять.
        """
        case = _case()
        self.assertTrue(ogp_stages.clarify_ready(case, "2.1"))
        case.set_node_input("2.1", "новые сведения прокурора")
        self.assertTrue(ogp_stages.clarify_ready(case, "2.1"))
        self.assertEqual(ogp_stages.clarify_target(case), "2.1")
        _done_step(case, 1)
        self.assertFalse(ogp_stages.clarify_ready(case, "2.1"))
        case.set_node_input("2.1", "сведения изменились после постановления")
        self.assertTrue(case.work_node("2.1")["stale"])
        self.assertTrue(ogp_stages.clarify_ready(case, "2.1"))


# --------------------------------------------------------------------------- #
#  Хранение ответов раунда (решение `separate`)
# --------------------------------------------------------------------------- #

class ClarifyStorageTests(unittest.TestCase):

    def test_answers_live_in_the_node_and_do_not_touch_the_input(self):
        case = _case()
        _done_step(case, 1)
        case.apply_clarify_answer("2.1", CLARIFY_ANSWER)
        before = dict(case.work_node("2.1"))
        row = case.set_clarify_answers("2.1", [
            {"n": 1, "question": "Получено ли официальное пояснение?",
             "chosen": ["Да, пояснение подтверждает законность внесения"],
             "own": ""},
            {"n": 2, "question": "Какие документы названы основанием?",
             "chosen": ["Ордер AS №200 от 19.11.2026", "Решение комиссии №132"],
             "own": ""},
            {"n": 3, "question": "Номер и дата иска",
             "chosen": [], "own": "иск № 345 от 25.11.2026"},
        ], known=GOVERNOR_NOTES)
        node = case.work_node("2.1")
        self.assertEqual(row["label"], "2.1-2")
        self.assertTrue(row["answered"])
        self.assertEqual(len(row["answers"]), 3)
        self.assertEqual(row["answers"][2]["text"], "иск № 345 от 25.11.2026")
        self.assertEqual(row["known"], GOVERNOR_NOTES)
        # Поле «Что стало известно» узла НЕ изменилось → документ не устарел.
        self.assertEqual(node.get("input"), before.get("input"))
        self.assertFalse(node.get("stale"))
        self.assertTrue(node.get("done"))
        self.assertEqual(node.get("doc_number"), before.get("doc_number"))

    def test_answers_reach_the_request_as_a_separate_section(self):
        case = _case()
        _done_step(case, 1)
        case.apply_clarify_answer("2.1", CLARIFY_ANSWER)
        case.set_clarify_answers("2.1", [
            {"n": 1, "question": "Получено ли официальное пояснение?",
             "chosen": ["Да, пояснение подтверждает законность внесения"],
             "own": ""},
            {"n": 2, "question": "Какие документы названы основанием?",
             "chosen": ["Ордер AS №200 от 19.11.2026", "Решение комиссии №132"],
             "own": ""},
        ], known=GOVERNOR_NOTES)
        request = gc.clarify_request(case, "2.1", "Marcus Nomad")
        # Пин переписан в v88 (пункт 5 блока промта 1.53): раздел ответов
        # прокурора называется «УТОЧНЕНИЯ ШАГОВ (вопрос — ответ прокурора)»,
        # а строка раунда несёт сквозной номер шага.
        self.assertIn("УТОЧНЕНИЯ ШАГОВ (вопрос — ответ прокурора):", request)
        self.assertIn("уточнение шага 2 · раунд 1 · 2-2", request)
        self.assertIn("Ответ прокурора: Да, пояснение подтверждает законность "
                      "внесения", request)
        self.assertIn("Что стало известно (ввод прокурора):", request)
        self.assertIn("ОФИЦИАЛЬНЫЕ ПОЯСНЕНИЯ вице-губернатора", request)
        # Документ следующего шага видит те же сведения.
        document = gc.node_document_request(case, "2.2", "Marcus Nomad")
        self.assertIn("УТОЧНЕНИЯ ШАГОВ (вопрос — ответ прокурора):", document)
        self.assertIn("Да, пояснение подтверждает законность внесения", document)
        self.assertIn("ордера AS №200 от 19.11.2026", document)

    def test_request_file_name_and_header(self):
        case = _case()
        _done_step(case, 1)
        # Пин переписан в v88 (`flat_chain`, `one_round_before_and_after`):
        # метка раунда в имени файла — плоская («2-2»), а узел «3» цепочки из
        # пяти шагов — «Шаг 7», поэтому размер цепочки обязателен.
        self.assertEqual(gc.clarify_request_name("2.1", 0), "Уточнение 2-2.txt")
        self.assertEqual(gc.clarify_request_name("2.1", 1), "Уточнение 2-3.txt")
        self.assertEqual(gc.clarify_request_name("3", 0, "review", 5),
                         "Уточнение 7-2.txt")
        request = gc.clarify_request(case, "2.1", "Marcus Nomad")
        # Пункт 4 блока v88 промта 1.53: шапка заявки раунда.
        self.assertIn("ЗАЯВКА НА УТОЧНЕНИЕ ШАГА 2 — ВОПРОСЫ ПРОКУРОРУ "
                      "(раунд 2-2)", request)
        self.assertIn("Прокурор: Marcus Nomad", request)
        self.assertIn("СВЕДЕНИЯ ПО ДЕЛУ (память предыдущих шагов):", request)
        self.assertIn("Документ в этом ответе НЕ нужен", request)
        self.assertIn("Верни ОДИН блок вопросов", request)

    def test_rounds_survive_save_and_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = gc.GovCaseStore(Path(tmp))
            case = _case()
            _done_step(case, 1)
            case.apply_clarify_answer("2.1", CLARIFY_ANSWER)
            case.set_clarify_answers("2.1", [
                {"n": 1, "question": "Пояснение?", "chosen": ["Да"], "own": ""},
            ], known=GOVERNOR_NOTES)
            case.close_clarify("2.1")
            store.save(case)
            loaded = gc.GovCase.from_dict(json.loads(
                store.path(case.number).read_text(encoding="utf-8")))
            rounds = ogp_stages.clarify_rounds(loaded, "2.1")
            self.assertEqual(len(rounds), 1)
            self.assertEqual(rounds[0]["label"], "2.1-2")
            self.assertEqual(rounds[0]["answers"][0]["chosen"], ["Да"])
            self.assertEqual(rounds[0]["known"], GOVERNOR_NOTES)
            self.assertTrue(ogp_stages.clarify_closed(loaded, "2.1"))
            self.assertTrue(loaded.adaptive)
            self.assertEqual(loaded.work_letter, ogp_stages.ADAPTIVE_LETTER)

    def test_clearing_the_node_drops_its_rounds(self):
        case = _case()
        _done_step(case, 1)
        case.apply_clarify_answer("2.1", CLARIFY_ANSWER)
        self.assertEqual(len(ogp_stages.clarify_rounds(case, "2.1")), 1)
        case.clear_node("2.1")
        self.assertEqual(ogp_stages.clarify_rounds(case, "2.1"), [])
        self.assertFalse(case.work_node("2.1").get("answer"))


# --------------------------------------------------------------------------- #
#  Адаптация остатка цепочки (решение `smart`)
# --------------------------------------------------------------------------- #

class AdaptiveRebuildTests(unittest.TestCase):

    def test_no_reason_means_no_rebuild_instruction(self):
        case = _case()
        _done_step(case, 1)
        self.assertEqual(ogp_stages.adaptive_reason(case), "")
        self.assertFalse(ogp_stages.adaptive_due(case))
        self.assertNotIn("АДАПТАЦИЯ ЦЕПОЧКИ", gc.clarify_request(case, "2.1"))
        self.assertNotIn("АДАПТАЦИЯ ЦЕПОЧКИ",
                         gc.node_document_request(case, "2.2", "Marcus Nomad"))
        # Без повода заявка раунда прямо запрещает менять порядок.
        # Пин переписан в v88 (`flat_chain`): порядок — у цепочки шагов.
        self.assertIn("Порядок цепочки шагов в этом ответе не меняй",
                      gc.clarify_request(case, "2.1"))

    def test_clarify_answers_are_a_reason(self):
        case = _case()
        _done_step(case, 1)
        case.apply_clarify_answer("2.1", CLARIFY_ANSWER)
        self.assertFalse(case.work_adapt_pending)
        case.set_clarify_answers("2.1", [
            {"n": 1, "question": "Пояснение?",
             "chosen": ["Да, пояснение подтверждает законность внесения"],
             "own": ""},
        ], known=GOVERNOR_NOTES)
        self.assertTrue(case.work_adapt_pending)
        reason = ogp_stages.adaptive_reason(case)
        self.assertIn("ответил на вопросы уточнения", reason)
        self.assertTrue(ogp_stages.adaptive_due(case))
        request = gc.clarify_request(case, "2.1", "Marcus Nomad")
        self.assertIn("АДАПТАЦИЯ ЦЕПОЧКИ (повод:", request)
        # Пин переписан в v88 (`flat_chain`): пересобирается остаток цепочки
        # шагов, а не «этапа 2».
        self.assertIn("выполненные шаги не трогай", request)
        self.assertIn("в порядке цепочки шагов", reason)
        # Заявка документа следующего шага несёт то же задание.
        self.assertIn("АДАПТАЦИЯ ЦЕПОЧКИ (повод:",
                      gc.node_document_request(case, "2.2", "Marcus Nomad"))

    def test_changed_input_is_a_reason(self):
        case = _case()
        _done_step(case, 1)
        case.set_node_input("2.1", GOVERNOR_NOTES)
        self.assertTrue(case.work_adapt_pending)
        self.assertIn("изменено после ответа ИИ", ogp_stages.adaptive_reason(case))

    def test_negative_verdict_is_a_reason(self):
        case = _case()
        _done_step(case, 1, verdict="negative")
        self.assertTrue(case.work_adapt_pending)
        self.assertIn("отрицательный", ogp_stages.adaptive_reason(case))

    def test_reason_only_in_the_adaptive_variant(self):
        """В вариантах ИИ (A, B, C) порядок живёт по правилам v67."""
        case = _case()
        case.use_chain("A")
        _done_step(case, 1)
        case.set_node_input("2.1", GOVERNOR_NOTES)
        self.assertTrue(case.work_adapt_pending)
        self.assertEqual(ogp_stages.adaptive_reason(case), "")
        self.assertFalse(ogp_stages.adaptive_due(case))
        self.assertNotIn("АДАПТАЦИЯ ЦЕПОЧКИ",
                         gc.node_document_request(case, "2.2", "Marcus Nomad"))

    def test_old_case_never_gets_a_rebuild_instruction(self):
        case = _case(adaptive=False)
        _done_step(case, 1)
        case.set_node_input("2.1", GOVERNOR_NOTES)
        self.assertFalse(case.work_adapt_pending)
        self.assertEqual(ogp_stages.adaptive_reason(case), "")
        self.assertNotIn("АДАПТАЦИЯ ЦЕПОЧКИ",
                         gc.node_document_request(case, "2.2", "Marcus Nomad"))

    def test_plan_from_the_answer_rebuilds_the_rest(self):
        case = _case()
        _done_step(case, 1)
        case.apply_clarify_answer("2.1", CLARIFY_ANSWER)
        case.set_clarify_answers("2.1", [
            {"n": 1, "question": "Пояснение?",
             "chosen": ["Да, пояснение подтверждает законность внесения"],
             "own": ""},
        ], known=GOVERNOR_NOTES)
        added = case.apply_new_order(ogp_chain.parse_plan(CLARIFY_ANSWER))
        plan = case.current_plan()
        self.assertEqual(added, 1)
        self.assertEqual([step["title"] for step in plan],
                         ["Об истребовании информации",
                          "Об отказе в удовлетворении обращения"])
        # Повод исчерпан: следующий запрос плана не требует.
        self.assertFalse(case.work_adapt_pending)
        self.assertEqual(ogp_stages.adaptive_reason(case), "")
        # Выполненный подэтап сохранил узел, номер постановления и PNG.
        node = case.work_node("2.1")
        self.assertTrue(node.get("answer"))
        self.assertEqual(node.get("doc_number"), "0001-2")
        self.assertTrue(node.get("done"))
        self.assertTrue(plan[0]["done"])
        self.assertEqual(plan[0]["doc_number"], "0001-2")
        # Раунд уточнения тоже остался в узле.
        self.assertEqual(len(ogp_stages.clarify_rounds(case, "2.1")), 1)
        # Дальше клиент идёт к новому подэтапу 2.2, а не к суду.
        self.assertEqual(case.next_work_step(), 2)
        request = gc.node_document_request(case, "2.2", "Marcus Nomad")
        self.assertIn("«Об отказе в удовлетворении обращения»", request)
        # Пин переписан в v88 (`flat_chain`): строки порядка — шаги цепочки.
        self.assertIn("УЖЕ ВЫНЕСЕНО ПО ДЕЛУ: Шаг 2) Об истребовании информации",
                      request)
        self.assertIn("ОСТАЛОСЬ ПО ПЛАНУ: Шаг 3) Об отказе в удовлетворении "
                      "обращения", request)

    def test_manual_adaptation_request(self):
        case = _case()
        _done_step(case, 1)
        request = gc.adaptive_request(case, "Marcus Nomad")
        # Пин переписан в v88 (`flat_chain`, `keep_chain_variants`): одна
        # цепочка шагов — одна шапка адаптации на оба режима.
        self.assertIn("ЗАЯВКА НА АДАПТАЦИЮ ЦЕПОЧКИ ШАГОВ (адаптивный вариант)",
                      request)
        self.assertIn("ТЕКУЩИЙ ПОРЯДОК ЦЕПОЧКИ ШАГОВ", request)
        self.assertIn("выполнен", request)
        self.assertIn("Ответь ТОЛЬКО блоком плана цепочки шагов", request)
        self.assertIn("СВЕДЕНИЯ ПО ДЕЛУ", request)
        # v71 (решение пользователя `tolerant_plus_sample_plus_retry`): заявка
        # адаптации несёт ДОСЛОВНЫЙ образец блока плана — те же два маркера,
        # что и промт. В выгрузке «Постановление_70.7z» ИИ ответил заголовком
        # «ПЛАН ЭТАПА 2» без «===» и строками без нумерации, строгий разбор не
        # увидел план (`gov.adaptive.applied added=0 steps=0`), и цепочка не
        # пересобралась. Остальные маркеры в заявке по-прежнему запрещены.
        plan_sample = (ogp_chain.PLAN_START, ogp_chain.PLAN_END)
        for marker in ANSWER_MARKERS:
            if marker in plan_sample:
                continue
            self.assertNotIn(marker, request)
        self.assertIn(ogp_chain.PLAN_START, request)
        self.assertIn(ogp_chain.PLAN_END, request)
        # Пин переписан в v88 (пункт 2 блока промта, `ai_named_steps`):
        # строка плана несёт название, вид деятельности и «ЗАЧЕМ:».
        self.assertIn("1. <название шага дословно из текущего порядка> — "
                      "<вид деятельности> — ЗАЧЕМ:", request)

    def test_no_answer_markers_in_any_request(self):
        """Правило v44: заявка не содержит строк-маркеров ответа."""
        case = _case()
        _done_step(case, 1)
        case.apply_clarify_answer("2.1", CLARIFY_ANSWER)
        case.set_clarify_answers("2.1", [
            {"n": 1, "question": "Пояснение?", "chosen": ["Да"], "own": ""},
        ], known=GOVERNOR_NOTES)
        # Заявка этапа 1 здесь не проверяется: в v67 (решение пользователя
        # `both`) дословные маркеры блока цепочек вписаны в неё намеренно —
        # иначе ИИ печатал блок своими заголовками и этап 2 не открывался.
        # v69 (то же решение `both`): заявка уточнения теперь содержит
        # ДОСЛОВНЫЙ образец блока вопросов — маркеры «===УТОЧНЕНИЕ ЭТАПА===» и
        # «===КОНЕЦ УТОЧНЕНИЯ===». В выгрузке «Обратная свзять по 68 версии.7z»
        # ИИ напечатал заголовки без «===», вопросы без нумерации и варианты
        # без дефиса, клиент не разобрал блок, и окно «Уточнение» осталось
        # пустым. Поэтому для заявки уточнения эти два маркера разрешены, а
        # остальные (постановление, план, цепочки, «КОНЕЦ ОТВЕТА») — по-прежнему
        # запрещены: документ и новый порядок в этом ответе не нужны.
        # v71 (решение пользователя `tolerant_plus_sample_plus_retry`): заявка
        # адаптации тоже несёт дословный образец СВОЕГО блока — маркеры плана
        # этапа 2. В выгрузке «Постановление_70.7z» ответ адаптации пришёл без
        # «===» и без нумерации, и план не применился.
        requests = {
            "уточнение": gc.clarify_request(case, "2.1", "Marcus Nomad"),
            "документ": gc.node_document_request(case, "2.2", "Marcus Nomad"),
            "адаптация": gc.adaptive_request(case, "Marcus Nomad"),
        }
        clarify_sample = (ogp_chain.CLARIFY_START, ogp_chain.CLARIFY_END)
        plan_sample = (ogp_chain.PLAN_START, ogp_chain.PLAN_END)
        allowed_by_name = {"уточнение": clarify_sample, "адаптация": plan_sample}
        for name, text in requests.items():
            allowed = allowed_by_name.get(name, ())
            for marker in ANSWER_MARKERS:
                if marker in allowed:
                    continue
                self.assertNotIn(marker, text, f"{name}: {marker}")
        # Образец блока в заявке уточнения — дословно те же маркеры, что и в
        # промте: клиент ищет блок именно по ним.
        clarify = requests["уточнение"]
        self.assertIn(ogp_chain.CLARIFY_START, clarify)
        self.assertIn(ogp_chain.CLARIFY_END, clarify)
        self.assertIn("[тип: один вариант]", clarify)
        self.assertIn("[тип: несколько вариантов]", clarify)
        self.assertIn("[тип: свободный ответ]", clarify)


# --------------------------------------------------------------------------- #
#  Разбор выгрузки: сценарий, который v67 вёл к суду
# --------------------------------------------------------------------------- #

class ReportedCaseTests(unittest.TestCase):
    """Дело из «Постановление_68.7z» проходит по новому сценарию."""

    def test_governor_notes_change_the_chain(self):
        # Пин переписан в v88 (решения `flat_chain`, `clarify_on_step_press`,
        # `in_next_step_round`): раунд живёт на СЛЕДУЮЩЕМ шаге, а подписи — в
        # плоской нумерации («Шаг 3 — уточнение (раунд 3-2)»).
        case = _case()
        # 1. Постановление первого шага цепочки вынесено («Об истребовании
        #    информации», узел «2.1» — «Шаг 2»).
        _done_step(case, 1, title="Об истребовании информации")
        self.assertEqual(ogp_stages.node_caption(case), "Шаг 3")
        self.assertEqual(ogp_stages.clarify_caption(case),
                         "Шаг 3 — уточнение (раунд 3-2)")
        # 2. Раунд шага 3 (узел «2.2»): прокурор отвечает на вопросы.
        case.apply_clarify_answer("2.2", CLARIFY_ANSWER)
        case.set_clarify_answers("2.2", [
            {"n": 1, "question": "Получено ли официальное пояснение?",
             "chosen": ["Да, пояснение подтверждает законность внесения"],
             "own": ""},
            {"n": 2, "question": "Какие документы названы основанием?",
             "chosen": ["Ордер AS №200 от 19.11.2026", "Решение комиссии №132",
                        "Решение комиссии №128"],
             "own": ""},
            {"n": 3, "question": "Номер и дата иска",
             "chosen": [], "own": "иск № 345 от 25.11.2026"},
        ], known=GOVERNOR_NOTES)
        # 3. Тем же ответом ИИ пересобрал остаток цепочки.
        case.apply_new_order(ogp_chain.parse_plan(CLARIFY_ANSWER))
        titles = [step["title"] for step in case.current_plan()]
        self.assertNotIn("О получении ордера Access to Investigation", titles)
        self.assertNotIn("О возбуждении уголовного дела", titles)
        self.assertNotIn("О передаче материала в суд", titles)
        self.assertEqual(titles[-1], "Об отказе в удовлетворении обращения")
        # 4. Прокурор останавливает уточнения и выносит новый шаг 3.
        case.close_clarify("2.2")
        self.assertEqual(ogp_stages.node_caption(case), "Шаг 3")
        request = gc.node_document_request(case, "2.2", "Marcus Nomad")
        self.assertIn("ЗАДАЧА: вынеси постановление шаг 3 цепочки из 2 шагов — "
                      "«Об отказе в удовлетворении обращения»", request)
        self.assertIn("Ордер AS №200 от 19.11.2026", request)
        # 5. После него открыт предпоследний шаг — отказ, а не передача в суд.
        _done_step(case, 2, title="Об отказе в удовлетворении обращения")
        self.assertEqual(case.next_work_step(), 0)
        self.assertTrue(ogp_stages.node_state(case, "3")["can_run"])
        self.assertEqual(ogp_stages.node_caption(case),
                         "Шаг 4 — Завершение обращения")

    def test_the_same_case_without_adaptive_behaves_as_v67(self):
        """То же дело в прежнем выпуске: порядок не меняется (решение `new_only`)."""
        case = _case(adaptive=False)
        _done_step(case, 1, title="Об истребовании информации")
        self.assertEqual(ogp_stages.clarify_target(case), "")
        # Пин переписан в v88 (`flat_chain`): подпись — «Шаг 3», а раздел
        # ответов прокурора называется «УТОЧНЕНИЯ ШАГОВ».
        self.assertEqual(ogp_stages.node_caption(case), "Шаг 3")
        request = gc.node_document_request(case, "2.2", "Marcus Nomad")
        self.assertIn("О получении ордера Access to Investigation", request)
        self.assertNotIn("УТОЧНЕНИЯ ШАГОВ", request)
        self.assertNotIn("АДАПТАЦИЯ ЦЕПОЧКИ", request)


# --------------------------------------------------------------------------- #
#  Проводка клиента и формы (PyQt6 в тестовом окружении нет — проверка по коду)
# --------------------------------------------------------------------------- #

class ClientWiringTests(unittest.TestCase):

    def test_main_handles_the_two_service_modes(self):
        main = _src("main.py")
        resume = _method(main, "_resume_pending_send")
        # v72: к двум служебным видам заявки добавился третий — «dossier»
        # (итоговое «Дело» после этапа 3): режим ожидания и разбор у него свои.
        self.assertIn('record_kind in ("clarify", "adaptive",\n'
                      '                                                     "dossier")',
                      resume)
        dispatch = _method(main, "_apply_document_answer")
        self.assertIn('if mode == "clarify":', dispatch)
        self.assertIn("self._apply_gov_clarify(text)", dispatch)
        self.assertIn('if mode == "adaptive":', dispatch)
        self.assertIn("self._apply_gov_adaptive(text)", dispatch)
        self.assertIn('if mode == "dossier":', dispatch)
        self.assertIn("self._apply_gov_dossier(text)", dispatch)
        # Служебный ответ разбирается РАНЬШЕ документа: полей постановления в
        # нём нет, и опрос не должен ждать блок документа.
        self.assertLess(dispatch.index('if mode == "clarify":'),
                        dispatch.index("if mode == \"intake\":"))

    def test_clarify_answer_is_applied_without_a_document(self):
        main = _src("main.py")
        body = _method(main, "_apply_gov_clarify")
        self.assertIn("apply_clarify_answer", body)
        self.assertIn("_apply_plan_from_answer", body)
        self.assertIn("_pending_answer_received", body)
        self.assertIn("clarify_request_name", body)
        self.assertIn("(ИИ-ответ).txt", body)
        self.assertIn("show_clarify", body)
        # Ни печати PNG, ни расхода номера постановления.
        self.assertNotIn("render_document", body)
        self.assertNotIn("mark_work_step", body)
        self.assertNotIn("set_work_node", body)

    def test_plan_is_applied_only_for_the_adaptive_chain(self):
        main = _src("main.py")
        body = _method(main, "_apply_plan_from_answer")
        self.assertIn("ogp_stages.adaptive_active(case)", body)
        self.assertIn("ogp_chain.plan_present(text)", body)
        self.assertIn("apply_new_order", body)
        # Документ подэтапа тоже может принести новый порядок (решение `smart`).
        answer = _method(main, "_apply_gov_answer")
        self.assertIn("_apply_plan_from_answer", answer)

    def test_service_requests_never_touch_document_numbering(self):
        main = _src("main.py")
        folder = _method(main, "_gov_raw_answer_folder")
        self.assertIn('"__adapt__"', folder)
        auto = _method(main, "_auto_document_request")
        self.assertIn('"__adapt__"', auto)

    def test_form_sends_the_clarify_request_as_one_clean_chat_message(self):
        ui = _src("postanovlenie_prokuror_ui.py")
        body = _method(ui, "_send_clarify_request")
        self.assertIn("clarify_ready", body)
        self.assertIn("cases.clarify_request(", body)
        self.assertIn("cases.clarify_request_name(", body)
        self.assertIn('kind="clarify"', body)
        # v76 (решение пользователя `queue_fix`): заявка уточнения идёт через
        # очередь (`enqueue`), а не прямой записью поверх активного слота.
        self.assertIn("pending_send.enqueue", body)
        self.assertNotIn("pending_send.save", body)
        self.assertIn("self.restart_requested.emit", body)
        self.assertIn("ai_request.write_appeal_file", body)
        # Ответы окна попадают в дело ДО заявки — они уходят этим же запросом.
        self.assertLess(body.index("_collect_clarify_answers"),
                        body.index("cases.clarify_request("))

    def test_form_has_the_adaptive_buttons(self):
        ui = _src("postanovlenie_prokuror_ui.py")
        for name in ("_send_adaptive_request", "_skip_clarify",
                     "_build_clarify_window", "_refresh_clarify_window",
                     "_collect_clarify_answers", "_clarify_send_answers",
                     "_clarify_retry", "_clarify_enough", "show_clarify",
                     "_refresh_clarify_state"):
            self.assertIn(f"def {name}", ui, name)
        build = _method(ui, "_build_chain_tab") or ui
        self.assertIn("Уточнение…", ui)
        self.assertIn("Пропустить уточнение", ui)
        self.assertIn("Адаптировать цепочку", ui)
        adaptive = _method(ui, "_send_adaptive_request")
        self.assertIn('kind="adaptive"', adaptive)
        self.assertIn('stage_kind="__adapt__"', adaptive)

    def test_clarify_window_has_both_layers_and_the_stop_valve(self):
        ui = _src("postanovlenie_prokuror_ui.py")
        window = _method(ui, "_build_clarify_window")
        self.assertIn("Слой 1. Вопросы ИИ и ответы прокурора", window)
        self.assertIn("Слой 2. Что стало известно (ввод прокурора)", window)
        self.assertIn("Отправить ответы", window)
        self.assertIn("Повторить уточнение", window)
        self.assertIn("ogp_stages.CLARIFY_ENOUGH", window)
        # Немодальное окно — по образцу «Обстоятельств».
        self.assertIn("Qt.WindowType.Window", window)
        self.assertNotIn("setModal(True)", window)
        rows = _method(ui, "_build_question_rows")
        # v73: одиночный выбор — эксклюзивная QButtonGroup из галочек, а не
        # QRadioButton: у радиокнопки нет setWordWrap, и её вызов (v72) ронял
        # окно «Уточнение» с AttributeError на шаге «Уточнение 2.1-2».
        self.assertNotIn("QRadioButton(", rows)
        # v75: галочку-индикатор строит помощник `_option_box`, а текст
        # варианта переносит подпись QLabel (у кнопок setWordWrap нет).
        helper = _method(ui, "_option_box")
        self.assertTrue(helper)
        self.assertEqual(rows.count("self._option_box("), 2)
        self.assertIn("QCheckBox", helper)
        self.assertIn("QLabel(option)", helper)
        self.assertIn("setWordWrap(True)", helper)
        self.assertNotIn("QRadioButton(", helper)
        self.assertIn("picker.setExclusive(True)", rows)
        self.assertIn("QLineEdit", rows)
        self.assertIn("ogp_chain.QUESTION_MULTI", rows)

    def test_stop_valve_is_always_available(self):
        """Решение `cap5`: «Достаточно» есть и на первом раунде.

        v69: доступность кнопок переехала из `_refresh_clarify_window` в
        отдельный `_refresh_clarify_buttons` (решение `send_banner`: кнопки
        пересчитываются и при печати в слое 2, и при снятии плашки ожидания).
        Стоп-кран по-прежнему доступен всегда, когда узел задан и уточнение не
        закрыто, — даже пока заявка в полёте.
        """
        ui = _src("postanovlenie_prokuror_ui.py")
        buttons = _method(ui, "_refresh_clarify_buttons")
        self.assertIn(
            "self.clarify_enough_btn.setEnabled(bool(kind) and not enough)",
            buttons)
        refresh = _method(ui, "_refresh_clarify_window")
        self.assertIn("self._refresh_clarify_buttons(", refresh)
        self.assertEqual(ogp_stages.CLARIFY_ENOUGH,
                         "Достаточно — действовать по имеющейся информации")

    def test_main_button_offers_the_clarify_layer(self):
        ui = _src("postanovlenie_prokuror_ui.py")
        refresh = _method(ui, "_refresh_main_action")
        self.assertIn("ogp_stages.clarify_target(self.case)", refresh)
        self.assertIn("ogp_stages.clarify_caption(self.case)", refresh)
        self.assertIn('bool(node.get("can_run"))', refresh)
        run = _method(ui, "_run_main_action")
        self.assertIn("self._send_clarify_request(clarify)", run)
        # Уточнение не блокирует: стоп-кран есть прямо в цепочке этапов.
        skip = _method(ui, "_skip_clarify")
        self.assertIn("close_clarify", skip)
        self.assertIn("_collect_clarify_answers", skip)

    def test_typing_in_the_clarify_window_defers_refresh(self):
        ui = _src("postanovlenie_prokuror_ui.py")
        self.assertIn('"clarify_window"', _method(ui, "_typing_now"))
        self.assertIn("_refresh_clarify_window", _method(ui, "_apply_deferred_sync"))
        window = _method(ui, "_refresh_clarify_window")
        self.assertIn("self._ui_busy()", window)
        self.assertIn("_defer_sync", window)


# --------------------------------------------------------------------------- #
#  Промт 1.40 и выпуск (в v69 — 2.25.0)
# --------------------------------------------------------------------------- #

class PromptAndReleaseTests(unittest.TestCase):

    def test_prompt_140_exists_next_to_139(self):
        new = PROMPTS / "promt 1.40.txt"
        old = PROMPTS / "promt 1.39.txt"
        self.assertTrue(new.is_file(), str(new))
        self.assertTrue(old.is_file(), str(old))
        text = new.read_text(encoding="utf-8")
        self.assertIn("Версия промта: 1.40.", text)
        # 1.39 не менялся: раздела уточнения в нём нет.
        self.assertNotIn("===УТОЧНЕНИЕ ЭТАПА===", old.read_text(encoding="utf-8"))
        self.assertIn("Версия промта: 1.39.", old.read_text(encoding="utf-8"))

    def test_prompt_140_describes_the_clarify_block(self):
        text = (PROMPTS / "promt 1.40.txt").read_text(encoding="utf-8")
        for mark in ("8.1.3.1) УТОЧНЕНИЕ ЭТАПА И АДАПТАЦИЯ ЦЕПОЧКИ",
                     "===УТОЧНЕНИЕ ЭТАПА===", "===КОНЕЦ УТОЧНЕНИЯ===",
                     "[тип: один вариант]", "[тип: несколько вариантов]",
                     "[тип: свободный ответ]",
                     "от одного до шести",
                     "не больше пяти раундов",
                     "Сведений достаточно: уточнение не требуется"):
            self.assertIn(mark, text)

    def test_prompt_140_describes_adaptation(self):
        text = (PROMPTS / "promt 1.40.txt").read_text(encoding="utf-8")
        for mark in ("===ПЛАН ЭТАПА 2===", "===КОНЕЦ ПЛАНА===",
                     "АДАПТАЦИЯ ЦЕПОЧКИ ТЕМ ЖЕ ОТВЕТОМ",
                     "АДАПТИВНЫЙ ВАРИАНТ ЦЕПОЧКИ",
                     "ЗАЯВКА НА АДАПТАЦИЮ ЦЕПОЧКИ ЭТАПА 2 (адаптивный вариант)",
                     "четвёртый вариант «Z» или «Адаптивный» печатать НЕ нужно",
                     "Access to Investigation"):
            self.assertIn(mark, text)
        # Правило «один этап — одна заявка — один ответ» сохранено и дополнено.
        self.assertIn("ОДИН ЭТАП ИЛИ ПОДЭТАП — ОДНА ЗАЯВКА И ОДИН ТВОЙ ОТВЕТ",
                      text)
        self.assertIn("ДВЕ СЛУЖЕБНЫЕ ЗАЯВКИ v68 документа не требуют", text)

    def test_client_markers_match_the_prompt(self):
        text = (PROMPTS / "promt 1.40.txt").read_text(encoding="utf-8")
        self.assertIn(ogp_chain.CLARIFY_START, text)
        self.assertIn(ogp_chain.CLARIFY_END, text)
        self.assertIn(ogp_chain.PLAN_START, text)
        self.assertIn(ogp_chain.PLAN_END, text)

    def test_version_is_bumped(self):
        self.assertIn('CURRENT_VERSION = "2.48.0"', _src("config.py"))
        self.assertIn("universal-embedded-v92", _src("diagnostics.py"))
        self.assertIn('release="universal-embedded-v92"', _src("native_browser.py"))
        script = _src("build_nuitka_standalone.ps1")
        self.assertIn('"--file-version=2.48.0.0"', script)
        self.assertIn('"--product-version=2.48.0.0"', script)
        build = _src("СБОРКА_NUITKA.txt")
        self.assertIn("2.48.0.0", build)
        self.assertIn("TestLegalUniversal_v92", build)

    def test_changelog_and_readme_describe_v68(self):
        notes = (ROOT / "ИСПРАВЛЕНИЯ_v68.md").read_text(encoding="utf-8")
        for mark in ("Постановление_68.7z", "from_first", "smart", "optional",
                     "stage2_3", "separate", "ai_typed", "new_only", "cap5",
                     "promt 1.40.txt", "2.24.0", "test_v68_adaptive.py",
                     "Адаптивный вариант", "Уточнение 2.1-2.txt"):
            self.assertIn(mark, notes, mark)
        readme = _src("README.md")
        for mark in ("2.24.0", "universal-embedded-v68", "promt 1.40.txt",
                     "test_v68_adaptive.py", "Адаптивный вариант"):
            self.assertIn(mark, readme, mark)


if __name__ == "__main__":
    unittest.main()
