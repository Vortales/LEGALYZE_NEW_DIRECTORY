"""tests/test_v70_feedback.py — выпуск 2.26.0 (`universal-embedded-v70`).

Обратная связь пользователя по выгрузке **`Постановление_69-2.7z`** (реальный
прогон v69: дело №1, заявитель Marcus Nomad, ID 85028, против сотрудника
LSCSD с ОПЗ № 2283 и сотрудника ОГП с удостоверением № 14278; прокурор
Jonathan Raine, 198632; сеанс `20261201-110852-9888-81663e`, 185 356 событий,
`release=universal-embedded-v69`).

Четыре пункта пользователя и пять решений (опрос 03.11.2026):

1. `remove` — слой 1 окна «Уточнение»: наименование вопроса + варианты ответа
   + поле своего ответа. Read-only поле «Ответ ИИ (текстом, только чтение)»
   убрано: полный текст ответа остаётся в файле «Уточнение N-2 (ИИ-ответ).txt».
2. `close_and_dedupe` — после выполнения этапа 3 главная кнопка называется
   «Закрыть обращение» и закрывает дело; отдельная кнопка с тем же действием
   внизу вкладки цепочки убрана.
3. `code_and_prompt` — тавтология «УСТАНОВИЛ: установлено, что …» срезается
   нормализацией поля `established` И правилом в `promt 1.42.txt`.
4. `all` — четыре находки агента приняты к исправлению: (a) ложное замечание
   самопроверки на промежуточных мерах этапа 2, (b) служебная фраза «Подэтап
   N … выполнен:» в пункте резолюции, (c) пустые реквизиты «В отношении» при
   составном значении, (d) `UnboundLocalError` в `browser_trace.audit_export`.
5. `narrow` — окна «Постановления» и «Уточнение» открывались узкими: ширина
   считается и от экрана, место выбирается справа/слева/по центру, а
   автомасштаб пересчитывается при изменении размера окна.

ГЛАВНЫЙ ДЕФЕКТ выгрузки (доказан прогоном кода v69 на файлах дела): эхо-фильтр
`extract_ai_answer` вырезал из ответа ИИ ровно две строки — `===УТОЧНЕНИЕ
ЭТАПА===` и `===КОНЕЦ УТОЧНЕНИЯ===`, потому что с v69 заявка уточнения
содержит дословный образец ответа вместе с маркерами, а нормализованная длина
маркера (21 знак) на один знак больше порога эха («длиннее 20 знаков»). Без
границ блока `parse_questions` давал 0, ответ уходил в «сведений достаточно»
(`gov.clarify.applied questions=0` ×5, `ui.gov.clarify.skip rounds=0` ×5), и
окно «Уточнение» показывало «Вопросов в этом раунде нет».

PyQt6 в окружении нет, поэтому UI-правки проверены по исходнику
(`ast.get_source_segment`), а чистые функции и константы — исполнением.
"""

from __future__ import annotations

import re
import textwrap
import unittest
from pathlib import Path

import ogp_chain
import ogp_stages
import postanovlenie_prokuror_data as gdata
from test_v68_adaptive import _case, _done_step, _method, _src
from test_v69_feedback import _load_ui_pure

ROOT = Path(__file__).resolve().parent.parent
PROMPTS = ROOT.parent / "Для новой версии" / "Текущий промт"

UI = "postanovlenie_prokuror_ui.py"
MAIN = "main.py"
DATA = "postanovlenie_prokuror_data.py"
STAGES = "ogp_stages.py"
CASE = "gov_case.py"


# --------------------------------------------------------------------------- #
#  Золотые образцы: реальные файлы выгрузки «Постановление_69-2.7z»
# --------------------------------------------------------------------------- #

#: Заявка уточнения 2.1-2 (фрагмент): с v69 она содержит дословный ОБРАЗЕЦ
#: ответа — вместе с маркерами блока. Именно эти строки эхо-фильтр v69 принял
#: за цитату заявки и вырезал из ответа ИИ.
REAL_CLARIFY_REQUEST = """ЗАЯВКА НА УТОЧНЕНИЕ ПО ОБРАЩЕНИЮ (этап 2.1, раунд 2.1-2) — ВОПРОСЫ ПРОКУРОРУ
Прокурор: Jonathan Raine

ЗАДАЧА: задай прокурору вопросы, без ответов на которые постановление подэтапа 2.1 из 4 — «Об истребовании видеофиксации» нельзя вынести верно и нельзя перейти к следующему подэтапу.
Документ в этом ответе НЕ нужен: постановление этого этапа уже вынесено (первый слой подэтапа). Нужны только вопросы.
ВОПРОСОВ: от одного до шести, каждый — про одно конкретное сведение (документ, дата, номер, лицо, полномочие, результат действия, норма). Не спрашивай про одно и то же дважды.
Если сведений достаточно и уточнять нечего — вопросов не задавай, а вместо блока напиши одну строку: «Сведений достаточно: уточнение не требуется».

ФОРМАТ ОТВЕТА — скопируй эти строки ПОСИМВОЛЬНО:
===УТОЧНЕНИЕ ЭТАПА===
1. <текст вопроса прокурору>? [тип: один вариант]
- <вариант ответа: юридическое последствие>
- <вариант ответа: юридическое последствие>
2. <текст вопроса прокурору>? [тип: свободный ответ]
===КОНЕЦ УТОЧНЕНИЯ===
===КОНЕЦ ОТВЕТА===

ПРАВИЛА БЛОКА:
1) заголовок и конец блока напечатай ТОЧНО строками из образца: три знака «=» с обеих сторон обязательны. Нельзя заменять «===» звёздочками или решётками, нельзя писать заголовок словами без «===».
2) метка «[тип: …]» — ровно одна из трёх: «один вариант», «несколько вариантов», «свободный ответ».
"""

#: Страница чата с ответом ИИ (фрагмент реального «Уточнение 2.1-2
#: (ИИ-ответ).txt», 4486 знаков в выгрузке): эхо чата, чипы вложений, блок из
#: вопросов и рваные хвосты интерфейса. Три вопроса вместо пяти — разбор от
#: количества не зависит.
REAL_CLARIFY_SAVED = """Чат в режиме ИИ: Сформируй постановление Прокурора. Исходные данные — во вложениях: «Уточнение 2.1-2.txt» (заявка: этап, вид решения, обстоятельства) и «Обращение.txt» (текст обращения гражданина).
Вы отправили 4 файлов и сделали запрос "Сформируй постановление Прокурора. Исходные данные — во вложениях."
Memphis.pdf
PDF
Шаблон.txt
File
Уточнение 2.1-2.txt
File
Обращение.txt
File
Ответ в режиме ИИ, исходные файлы: 4 файлов
===УТОЧНЕНИЕ ЭТАПА===
Предоставлена ли истребованная полная видеофиксация за период с 21:00 по 21:45 28.11.2026 всеми указанными должностными лицами? [тип: один вариант]
Видеофиксация предоставлена в полном объёме всеми лицами (переход к исследованию доказательств)
Видеофиксация предоставлена частично, отдельными участниками (фиксация неполноты материалов и переход к истребованию сведений)
Видеофиксация не предоставлена ни одним из должностных лиц по истечении 24 часов (фиксация уклонения от исполнения требований по ст. 16.10 УК)
Установлены ли по имеющимся записям и материалам точные имена, фамилии и должности сотрудника LSCSD № 2283, сотрудника № 209571 и прокурора № 14278? [тип: один вариант]
Личности и должности всех указанных лиц установлены (дальнейший запрос анкетных данных не требуется)
Личности и должности установлены частично, требуются уточнения через кадровые реестры
Личности и должности не установлены, требуется истребование информации у руководства ведомств
Какое решение принимал и доводил ли его до сведения сотрудника № 209571 ранее вызывавшийся на первоначальное задержание прокурор? [тип: один вариант]
Ранее вызванный прокурор признал задержание незаконным / дал указание об освобождении (отсутствие состава ст. 15.6 ч. 1 УК у № 209571)
Ранее вызванный прокурор не выносил решения об освобождении, сотрудник № 209571 отпустил задержанного самостоятельно без решения прокурора
Факт прибытия и вынесения решения ранее вызванным прокурором по имеющимся материалам не подтверждён
===КОНЕЦ УТОЧНЕНИЯ===
===КОНЕЦ ОТВЕТА===
Перейти к предыдущему запросу
Mem
phis.pdf
Ша
блон.txt
"""

#: Значение поля `established` из реального «ИИ-поля.json» этапа 1: начинается
#: со строчного «установлено, что», а внутри раздела слово «установлено»
#: встречается ещё раз — его терять нельзя.
REAL_ESTABLISHED = (
    "установлено, что 28.11.2026 в Офис Генерального прокурора штата "
    "Сан-Андреас поступило обращение гражданина Marcus Nomad (ID-карта "
    "№ 85028) о проведении проверки законности действий сотрудника Los "
    "Santos County Sheriff Department с опознавательным знаком № 2283 и "
    "сотрудника Офиса Генерального прокурора с номером удостоверения "
    "№ 14278. При предварительном изучении обращения установлено, что "
    "личность заявителя, его контактные данные, предмет и обстоятельства "
    "обращения определены."
)

#: Пункт 1 резолюции постановления 0001-3 (подэтап 2.2) — служебная фраза ИИ.
REAL_META_POINT = (
    "Подэтап 2.2 прокурорской проверки выполнен: истребовать у руководства "
    "Los Santos County Sheriff Department и кадровой службы Офиса "
    "Генерального прокурора штата Сан-Андреас сведения о сотрудниках."
)

#: Реквизиты нарушителей из реального `intake_fields` дела №1: обращение
#: против ДВУХ лиц, поэтому значения составные (через «;»).
REAL_SUBJECT = "Сотрудник LSCSD с ОПЗ № 2283; сотрудник ОГП с удостоверением № 14278"
REAL_SUBJECT_ID = "2283; 14278"
REAL_SUBJECT_DEPT = ("Los Santos County Sheriff Department; Офис Генерального "
                     "прокурора штата Сан-Андреас")

#: Геометрия боевого сеанса (`main.geometry`, `env.contract`): форма — окно
#: встроенного браузера 453 × 735 px у правого края экрана 2560 × 1440.
FORM_RECT = (2091, 332, 453, 735)
SCREEN_RECT = (0, 0, 2560, 1400)
#: Лист постановления: А4 при 200 dpi (все 14 PNG выгрузки такого размера).
PAGE_W, PAGE_H = 1654, 2338


# --------------------------------------------------------------------------- #
#  1. ГЛАВНЫЙ ДЕФЕКТ: эхо-фильтр съедал маркеры блока уточнения
# --------------------------------------------------------------------------- #

class FormatMarkerTests(unittest.TestCase):
    """`is_format_marker`: служебная граница блока — не эхо заявки."""

    MARKERS = (
        ogp_chain.CLARIFY_START, ogp_chain.CLARIFY_END,
        ogp_chain.PLAN_START, ogp_chain.PLAN_END,
        ogp_stages.CHAIN_END,
        "===КОНЕЦ ОТВЕТА===", "===ПРОВЕРКА ОБРАЩЕНИЯ===",
        "===КОНЕЦ ПРОВЕРКИ===", "===ЦЕПОЧКИ ЭТАПА 2===",
        "=== КОНЕЦ УТОЧНЕНИЯ ===", "**===КОНЕЦ ПЛАНА===**",
    )
    CONTENT = (
        "Установлено, что 28.11.2026 поступило обращение гражданина",
        "1. Истребовать материалы видеофиксации у руководства LSCSD",
        "Сведений достаточно: уточнение не требуется",
        "В отношении: Сотрудник LSCSD с ОПЗ № 2283",
        "- Видеофиксация предоставлена в полном объёме всеми лицами",
    )

    def test_markers_are_recognised(self):
        for marker in self.MARKERS:
            self.assertTrue(gdata.is_format_marker(marker), marker)

    def test_content_lines_are_not_markers(self):
        for line in self.CONTENT:
            self.assertFalse(gdata.is_format_marker(line), line)

    def test_marker_length_is_above_the_echo_threshold(self):
        # Причина дефекта: 21 знак при пороге «длиннее 20 знаков».
        for marker in (ogp_chain.CLARIFY_START, ogp_chain.CLARIFY_END):
            self.assertGreater(len(gdata._norm_line(marker)), 20)

    def test_markers_are_not_in_the_echo_set(self):
        echo = gdata._request_echo(REAL_CLARIFY_REQUEST)
        self.assertTrue(echo)                       # заявка всё ещё фильтруется
        for marker in (ogp_chain.CLARIFY_START, ogp_chain.CLARIFY_END):
            self.assertNotIn(gdata._norm_line(marker), echo)
            self.assertFalse(gdata._is_request_echo_line(marker, echo))

    def test_long_request_lines_are_still_echo(self):
        echo = gdata._request_echo(REAL_CLARIFY_REQUEST)
        line = ("ЗАДАЧА: задай прокурору вопросы, без ответов на которые "
                "постановление подэтапа 2.1 из 4 — «Об истребовании "
                "видеофиксации» нельзя вынести верно и нельзя перейти к "
                "следующему подэтапу.")
        self.assertIn(gdata._norm_line(line), echo)


class ExtractKeepsClarifyBlockTests(unittest.TestCase):
    """`extract_ai_answer` на реальных заявке и ответе выгрузки 69-2."""

    def test_markers_survive_the_echo_filter(self):
        answer = gdata.extract_ai_answer(REAL_CLARIFY_SAVED,
                                         REAL_CLARIFY_REQUEST)
        self.assertIn(ogp_chain.CLARIFY_START, answer)
        self.assertIn(ogp_chain.CLARIFY_END, answer)
        self.assertIn("===КОНЕЦ ОТВЕТА===", answer)

    def test_questions_are_parsed_from_the_real_answer(self):
        answer = gdata.extract_ai_answer(REAL_CLARIFY_SAVED,
                                         REAL_CLARIFY_REQUEST)
        self.assertTrue(ogp_chain.questions_present(answer))
        rows = ogp_chain.parse_questions(answer)
        self.assertEqual(len(rows), 3)
        self.assertEqual([row["type"] for row in rows],
                         [ogp_chain.QUESTION_SINGLE] * 3)
        self.assertEqual(len(rows[0]["options"]), 3)
        self.assertIn("видеофиксация", rows[0]["text"].lower())

    def test_chat_junk_is_still_dropped(self):
        answer = gdata.extract_ai_answer(REAL_CLARIFY_SAVED,
                                         REAL_CLARIFY_REQUEST)
        for junk in ("Memphis.pdf", "Вы отправили 4 файлов",
                     "Перейти к предыдущему запросу"):
            self.assertNotIn(junk, answer)

    def test_without_the_request_the_block_was_intact(self):
        # Контроль: без заявки-образца маркеры не вырезались и в v69 — поэтому
        # дефект видели только на боевом прогоне, где заявка передаётся.
        answer = gdata.extract_ai_answer(REAL_CLARIFY_SAVED, "")
        self.assertIn(ogp_chain.CLARIFY_START, answer)
        self.assertEqual(len(ogp_chain.parse_questions(answer)), 3)


class ClarifyRoundFromRealAnswerTests(unittest.TestCase):
    """Ответ уточнения становится раундом с вопросами, а не «достаточно»."""

    def test_round_is_created_with_questions(self):
        case = _case(adaptive=True)
        _done_step(case, 1, title="Об истребовании видеофиксации")
        answer = gdata.extract_ai_answer(REAL_CLARIFY_SAVED,
                                         REAL_CLARIFY_REQUEST)
        row = case.apply_clarify_answer("2.1", answer, raw=REAL_CLARIFY_SAVED)
        self.assertEqual(len(row.get("questions") or []), 3)
        self.assertEqual(row.get("n"), 1)
        data = ogp_stages.clarify_data(case, "2.1")
        self.assertEqual(len(data.get("rounds") or []), 1)
        self.assertFalse(data.get("enough"))
        self.assertFalse(data.get("unparsed"))

    def test_raw_fallback_restores_a_lost_block(self):
        # Страховка v70: если очистка всё же потеряла границы блока, вопросы
        # разбираются из сырого текста страницы (он же — «ИИ-ответ.txt»).
        answer = gdata.extract_ai_answer(REAL_CLARIFY_SAVED,
                                         REAL_CLARIFY_REQUEST)
        broken = "\n".join(line for line in answer.splitlines()
                           if "===" not in line)
        self.assertEqual(ogp_chain.parse_questions(broken), [])
        case = _case(adaptive=True)
        _done_step(case, 1, title="Об истребовании видеофиксации")
        row = case.apply_clarify_answer("2.1", broken, raw=REAL_CLARIFY_SAVED)
        self.assertEqual(len(row.get("questions") or []), 3)
        self.assertIn(ogp_chain.CLARIFY_START, str(row.get("ai_text", "")))

    def test_without_raw_the_old_behaviour_is_kept(self):
        # `new_only`: вызов без `raw` (v67–v69) ведёт себя как раньше.
        answer = gdata.extract_ai_answer(REAL_CLARIFY_SAVED,
                                         REAL_CLARIFY_REQUEST)
        broken = "\n".join(line for line in answer.splitlines()
                           if "===" not in line)
        case = _case(adaptive=True)
        _done_step(case, 1, title="Об истребовании видеофиксации")
        row = case.apply_clarify_answer("2.1", broken)
        self.assertEqual(row, {})
        data = ogp_stages.clarify_data(case, "2.1")
        self.assertTrue(data.get("enough"))

    def test_enough_answer_still_closes_the_round(self):
        enough = ("Сведений достаточно: уточнение не требуется.\n"
                  "===КОНЕЦ ОТВЕТА===")
        case = _case(adaptive=True)
        _done_step(case, 1, title="Об истребовании видеофиксации")
        row = case.apply_clarify_answer("2.1", enough, raw=enough)
        self.assertEqual(row, {})
        data = ogp_stages.clarify_data(case, "2.1")
        self.assertTrue(data.get("enough"))
        self.assertFalse(data.get("unparsed"))

    def test_main_passes_the_raw_page_text(self):
        block = _method(_src(MAIN), "_apply_gov_clarify")
        self.assertIn("raw=saved_text", block)
        self.assertIn("raw_used", block)
        self.assertIn('diag.event("gov.clarify.applied"', block)

    def test_apply_clarify_answer_accepts_raw(self):
        body = _method(_src(CASE), "apply_clarify_answer")
        self.assertIn('def apply_clarify_answer(self, kind, text: str, raw: str = "")',
                      body)
        self.assertIn("ogp_chain.clarify_lines(raw_text)", body)
        self.assertIn("ogp_chain.CLARIFY_START", body)


# --------------------------------------------------------------------------- #
#  2. Пункт 1, решение `remove`: слой 1 — вопросы, а не дамп ответа
# --------------------------------------------------------------------------- #

class ClarifyLayerOneTests(unittest.TestCase):
    """Слой 1: наименование вопроса + варианты + поле своего ответа."""

    def test_readonly_answer_field_is_gone(self):
        source = _src(UI)
        # Поля и его подписи в окне больше нет (упоминания остались только в
        # комментариях, объясняющих решение `remove`).
        self.assertNotIn("self.clarify_answer", source)
        self.assertNotIn('self._label("Ответ ИИ (текстом, только чтение)"',
                         source)
        self.assertNotIn('_text_area("", 90)', source)
        build = _method(source, "_build_clarify_window")
        self.assertNotIn("setReadOnly(True)", build)
        refresh = _method(source, "_refresh_clarify_window")
        self.assertNotIn("setPlainText(text)", refresh)

    def test_questions_area_got_the_freed_space(self):
        build = _method(_src(UI), "_build_clarify_window")
        self.assertIn("layout.addWidget(scroll, 4)", build)
        self.assertIn("clarify_questions_box", build)
        self.assertIn("Слой 1. Вопросы ИИ и ответы прокурора", build)

    def test_every_question_has_options_and_own_field(self):
        rows = _method(_src(UI), "_build_question_rows")
        # v73: оба типа выбора («один вариант» и «несколько вариантов»)
        # строятся галочками — QRadioButton не умеет переносить текст варианта
        # по ширине окна, а вызов setWordWrap у него отсутствовал и ронял окно
        # (дефект выгрузки «Постановление_73.7z»). Единственный выбор
        # гарантирует эксклюзивная QButtonGroup.
        self.assertNotIn("QRadioButton(option)", rows)
        # v75: строку варианта строит помощник `_option_box` — пустая
        # галочка-индикатор плюс подпись QLabel с переносом (у кнопок
        # setWordWrap не существует, вызов ронял окно с AttributeError).
        helper = _method(_src(UI), "_option_box")
        self.assertTrue(helper)
        self.assertEqual(rows.count("self._option_box("), 2)
        self.assertIn("QLabel(option)", helper)
        self.assertIn('QCheckBox("")', helper)
        self.assertIn("picker.setExclusive(True)", rows)
        self.assertIn("QLineEdit()", rows)
        self.assertIn("Свой ответ (можно вместе с выбранным вариантом)", rows)
        self.assertIn("Свободный ответ прокурора", rows)
        # v72: наименование вопроса — отдельная подпись с переносом по ширине
        # окна (заголовок QGroupBox не переносился и обрезал длинные вопросы);
        # заголовок группы — только номер.
        self.assertIn('QGroupBox(f"Вопрос {number}")', rows)
        self.assertIn("question_label = QLabel(text)", rows)
        self.assertIn("question_label.setWordWrap(True)", rows)
        # v75: перенос текста варианта делает подпись QLabel в `_option_box`
        # (галочка — пустой индикатор, у кнопок setWordWrap не существует).
        self.assertIn("label.setWordWrap(True)", helper)

    def test_notes_point_to_the_answer_file(self):
        source = _src(UI)
        # Подписи больше не обещают «текст ответа ниже»: поля под вопросами нет.
        for name in ("_clarify_empty_note", "_clarify_status_text",
                     "_build_question_rows"):
            body = _method(source, name).lower()
            self.assertNotIn("текст ответа ниже", body)
            self.assertNotIn("текст ответа ии ниже", body)
        note = _method(source, "_clarify_answer_file_note")
        self.assertIn("(ИИ-ответ).txt", note)
        self.assertIn("ogp_stages.clarify_label", note)
        for name in ("_clarify_empty_note", "_clarify_status_text"):
            self.assertIn("_clarify_answer_file_note", _method(source, name))

    def test_layer_two_is_kept(self):
        build = _method(_src(UI), "_build_clarify_window")
        self.assertIn("Слой 2. Что стало известно (ввод прокурора)", build)
        self.assertIn("clarify_known", build)


# --------------------------------------------------------------------------- #
#  3. Пункт 2, решение `close_and_dedupe`: «Этап 3» → «Закрыть обращение»
# --------------------------------------------------------------------------- #

class Stage3CloseButtonTests(unittest.TestCase):
    """После документа этапа 3 — «Дело», а уже затем закрытие обращения (v76)."""

    def _stage3_case(self):
        case = _case(adaptive=True)
        for step in list(case.current_plan()):
            _done_step(case, int(step.get("n") or 0),
                       title=str(step.get("title", "")))
        return case

    def test_caption_is_close_after_stage3(self):
        case = self._stage3_case()
        # Пин переписан в v88 (решение `flat_chain`): узел «3» цепочки из
        # пяти шагов — предпоследний «Шаг 7 — Завершение обращения».
        self.assertEqual(case.next_work_step(), 0)
        self.assertEqual(ogp_stages.node_caption(case),
                         "Шаг 7 — Завершение обращения")
        self.assertFalse(ogp_stages.stage3_done(case))
        case.set_work_node("3", answer="ПОСТАНОВЛЕНИЕ\nНомер: 0001-6",
                           done=True, doc_number="0001-6",
                           when="01.12.2026 12:05")
        self.assertTrue(ogp_stages.stage3_done(case))
        # v76 (решения пользователя `stage4_manual` и `warn_block`): после
        # этапа 3 главная кнопка зовёт ЧЕТВЁРТЫЙ этап «Дело», и только после
        # напечатанного дела (PNG + страница HTML) — «Закрыть обращение». В
        # v70–v75 здесь сразу было «Закрыть обращение», а «Дело» уходило фоном:
        # в выгрузке «Постановление_76.7z» его затёрла заявка уточнения этапа 3
        # (16:05:10), и обращение закрылось в 16:06:14 без дела.
        self.assertEqual(ogp_stages.node_caption(case),
                         ogp_stages.dossier_caption(case))
        self.assertEqual(ogp_stages.DOSSIER_CAPTION, "Дело")
        self.assertEqual(ogp_stages.node_caption(case), "Шаг 8 — Дело")
        self.assertEqual(ogp_stages.close_blocked(case),
                         "итоговое дело не собрано (последний шаг «Дело»)")
        case.set_dossier(png="C:/x/Дело-1.png", html="C:/x/Дело-1.html")
        self.assertTrue(ogp_stages.dossier_printed(case))
        self.assertEqual(ogp_stages.node_caption(case),
                         ogp_stages.CLOSE_CAPTION)
        self.assertEqual(ogp_stages.close_blocked(case), "")
        # v87 (`plain_close`): «Закрыть» одним словом (оба режима).
        self.assertEqual(ogp_stages.CLOSE_CAPTION, "Закрыть")

    def test_auto_document_alone_is_enough(self):
        case = self._stage3_case()
        case.set_work_node("3", auto_document="done")
        self.assertTrue(ogp_stages.stage3_done(case))

    def test_caption_before_stage3_is_untouched(self):
        # Пин переписан в v88 (`flat_chain`): первый шаг цепочки — «Шаг 2».
        case = _case(adaptive=True)
        self.assertEqual(ogp_stages.node_caption(case), "Шаг 2")
        _done_step(case, 1, title="Об истребовании видеофиксации")
        self.assertNotEqual(ogp_stages.node_caption(case),
                            ogp_stages.CLOSE_CAPTION)

    def test_no_second_close_button_in_the_form(self):
        self.assertNotIn('QPushButton("Закрыть обращение")', _src(UI))
        self.assertNotIn("close_case_btn", _src(UI))

    def test_main_action_closes_the_case(self):
        body = _method(_src(UI), "_run_main_action")
        # v83 (решение пользователя `decree_wording`, пункт 5
        # «Дополнение.txt»): прежнее правило «в теле стоит
        # `ogp_stages.CLOSE_CAPTION`» отменено — надпись закрытия выбирает
        # режим (`close_caption(case)`), чтобы в постановлении прокурора
        # кнопка не звала закрыть обращение, которого в этом режиме нет.
        close_now = "ogp_stages.close_caption(self.case)"
        self.assertIn(close_now, body)
        self.assertIn("self._close_case_requested()", body)
        # Закрытие проверяется ДО отправки заявки документа: иначе итог
        # отправлялся бы повторно (в выгрузке 0001-6 собран дважды).
        self.assertLess(body.index(close_now),
                        body.index("_send_node_document"))
        self.assertLess(body.index("self._close_case_requested()"),
                        body.index("_send_node_document"))

    def test_button_is_enabled_for_closing(self):
        body = _method(_src(UI), "_refresh_main_action")
        # v83 (`decree_wording`): сравнение идёт с надписью режима.
        self.assertIn("caption == ogp_stages.close_caption(self.case)", body)
        self.assertIn("bool(clarify) or closing", body)

    def test_closed_case_does_not_ask_again(self):
        body = _method(_src(UI), "_run_main_action")
        self.assertIn('"closed"', body)
        self.assertIn("уже закрыто", body)


# --------------------------------------------------------------------------- #
#  4. Пункт 4, решение `code_and_prompt`: «УСТАНОВИЛ: установлено, что …»
# --------------------------------------------------------------------------- #

class EstablishedTautologyTests(unittest.TestCase):
    """После заголовка «УСТАНОВИЛ:» не должно быть слова «установлено»."""

    LEADINS = (
        "установлено, что 28.11.2026 поступило обращение",
        "Установлено: 28.11.2026 поступило обращение",
        "установлено, 28.11.2026 поступило обращение",
        "Установлено, что в производстве Офиса находится обращение",
        "в ходе проверки установлено, что 28.11.2026 поступило обращение",
        "В ходе производства установлено: 28.11.2026 поступило обращение",
    )

    def test_leadin_is_stripped_and_capitalised(self):
        for value in self.LEADINS:
            result = gdata.strip_established_leadin(value)
            self.assertFalse(result.lower().startswith("установлено"), value)
            self.assertFalse(result.lower().startswith("в ходе"), value)
            # Первая буква — заглавная; раздел может начинаться и с даты.
            self.assertFalse(result[:1].islower(), result)
            self.assertIn("28.11.2026" if "28.11" in value else "Офиса",
                          result)

    def test_real_field_value_is_cleaned(self):
        result = gdata.clean_established(REAL_ESTABLISHED)
        self.assertTrue(result.startswith("28.11.2026 в Офис"), result[:60])
        self.assertNotIn("УСТАНОВИЛ", result)
        # Слово «установлено» ВНУТРИ раздела сохраняется.
        self.assertIn("При предварительном изучении обращения установлено, что",
                      result)

    def test_text_without_leadin_is_untouched(self):
        plain = "28.11.2026 в Офис Генерального прокурора поступило обращение."
        self.assertEqual(gdata.strip_established_leadin(plain), plain)

    def test_leadin_only_value_is_not_emptied(self):
        self.assertEqual(gdata.strip_established_leadin("установлено").strip(),
                         "установлено")

    def test_clean_established_calls_the_strip(self):
        body = _method(_src(DATA), "clean_established")
        self.assertIn("strip_established_leadin", body)

    def test_prompt_forbids_the_leadin(self):
        text = (PROMPTS / "promt 1.42.txt").read_text(encoding="utf-8")
        self.assertIn("Версия промта: 1.42.", text)
        self.assertIn("НЕ начинается со слов «установлено, что»", text)
        self.assertIn("УСТАНОВИЛ: установлено, что", text)


# --------------------------------------------------------------------------- #
#  5. Находка (a): самопроверка не требует санкцию у промежуточных мер
# --------------------------------------------------------------------------- #

class MeasureSelfCheckTests(unittest.TestCase):
    """«Вид решения — итоговое» больше не печатается на мерах этапа 2."""

    ISSUE = "Вид решения — итоговое (этап 2)"

    def _doc(self, **extra):
        payload = {
            "doc_number": "0001-2",
            "doc_date": "28.11.2026",
            "appeal_date": "28.11.2026",
            "applicant_name": "Marcus Nomad",
            "author_name": "Jonathan Raine",
            "author_rank": "Прокурор штата Сан-Андреас",
            "author_id": "198632",
            "case_number": "1",
        }
        payload.update(extra)
        return gdata.PostanovlenieProkurora.from_dict(payload)

    def test_measure_documents_are_not_flagged(self):
        for doc_type, point in (
                ("Об истребовании видеофиксации",
                 "Истребовать у сотрудника LSCSD полную видеофиксацию."),
                ("Об истребовании информации",
                 "Истребовать у руководства сведения о сотрудниках."),
                ("О вызове на допрос", "Вызвать на допрос сотрудника № 209571.")):
            doc = self._doc(doc_stage="final", case_stage_kind="measure",
                            doc_type=doc_type, points=[point])
            issues = gdata.check_gov_document(doc)
            self.assertFalse(any(self.ISSUE in issue for issue in issues),
                             (doc_type, issues))

    def test_measure_is_recognised_by_doc_type_alone(self):
        # У дел прежних выпусков `case_stage_kind` может не быть.
        doc = self._doc(doc_stage="final", doc_type="Об истребовании информации",
                        points=["Истребовать сведения о сотрудниках."])
        issues = gdata.check_gov_document(doc)
        self.assertFalse(any(self.ISSUE in issue for issue in issues), issues)

    def test_final_document_is_still_checked(self):
        doc = self._doc(doc_stage="final", case_stage_kind="close",
                        doc_type="О завершении проверки по обращению",
                        points=["Принять обращение гражданина к рассмотрению."])
        issues = gdata.check_gov_document(doc)
        self.assertTrue(any(self.ISSUE in issue for issue in issues), issues)

    def test_measure_doc_type_pattern(self):
        for doc_type in ("Об истребовании видеофиксации",
                         "Об истребовании информации", "О вызове на допрос",
                         "О продлении проверки", "О назначении проверки"):
            self.assertTrue(gdata._MEASURE_DOC_TYPE.search(doc_type), doc_type)
        for doc_type in ("О завершении проверки по обращении и передаче "
                         "материалов в уголовное производство",
                         "О привлечении к административной ответственности",
                         "О возбуждении уголовного дела по обращению"):
            self.assertFalse(gdata._MEASURE_DOC_TYPE.search(doc_type), doc_type)


# --------------------------------------------------------------------------- #
#  6. Находка (b): служебная фраза «Подэтап N … выполнен:»
# --------------------------------------------------------------------------- #

class StageMetaPointTests(unittest.TestCase):
    """Пункт резолюции начинается с решения, а не с отчёта о подэтапе."""

    def test_real_meta_points_are_cleaned(self):
        real = (
            REAL_META_POINT,
            "Подэтап 2.3 прокурорской проверки выполнен: вызвать на допрос "
            "(для дачи показаний и объяснений) в здание Капитолия штата "
            "Сан-Андреас сотрудника № 209571.",
            "Подэтап 2.4 прокурорского производства выполнен: возбудить "
            "уголовное дело по обращению гражданина Marcus Nomad от 28.11.2026.",
        )
        for point in real:
            result = gdata.strip_stage_meta_leadin(point)
            self.assertNotIn("выполнен:", result)
            self.assertTrue(result[:1].isupper(), result)
        self.assertTrue(gdata.strip_stage_meta_leadin(real[0]).startswith(
            "Истребовать у руководства"))
        self.assertTrue(gdata.strip_stage_meta_leadin(real[1]).startswith(
            "Вызвать на допрос"))
        self.assertTrue(gdata.strip_stage_meta_leadin(real[2]).startswith(
            "Возбудить уголовное дело"))

    def test_ordinary_points_are_untouched(self):
        for point in ("Истребовать у руководства LSCSD материалы видеофиксации.",
                      "Признать сотрудника виновным и назначить строгий выговор.",
                      "Подэтап 2.1 прокурорской проверки выполнен.",
                      "Настоящее постановление вступает в законную силу с "
                      "момента его вынесения."):
            self.assertEqual(gdata.strip_stage_meta_leadin(point), point)

    def test_signature_points_apply_the_strip(self):
        cleaned = gdata.strip_signature_points([REAL_META_POINT])
        self.assertEqual(len(cleaned), 1)
        self.assertTrue(cleaned[0].startswith("Истребовать у руководства"))

    def test_prompt_forbids_the_meta_phrase(self):
        text = (PROMPTS / "promt 1.42.txt").read_text(encoding="utf-8")
        self.assertIn("НЕ начинай служебными словами о ходе работы", text)
        self.assertIn("Подэтап 2.2 прокурорской проверки выполнен", text)


# --------------------------------------------------------------------------- #
#  7. Находка (c): составное «В отношении» (обращение против нескольких лиц)
# --------------------------------------------------------------------------- #

class CompositeSubjectTests(unittest.TestCase):
    """Перечисление лиц через «;» — законное значение поля «В отношении»."""

    POSITIONS = (
        "Генеральный прокурор штата San Andreas",
        "Вице-губернатор штата San Andreas",
        "Департамент полиции Лос-Сантоса",
        "Шериф округа Блэйн",
        "Сотрудник LSCSD с ОПЗ № 2283",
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

    def test_real_composite_value_is_accepted(self):
        self.assertTrue(gdata.is_subject_name(REAL_SUBJECT))

    def test_positions_and_names_are_still_accepted(self):
        for value in self.POSITIONS + self.NAMES:
            self.assertTrue(gdata.is_subject_name(value), value)

    def test_anketa_is_still_dropped(self):
        for value in self.ANKETA:
            self.assertFalse(gdata.is_subject_name(value), value)

    def test_one_bad_part_spoils_the_whole_value(self):
        self.assertFalse(gdata.is_subject_name(
            "Сотрудник LSCSD с ОПЗ № 2283; удо не видел (ID-Card"))

    def test_qualifier_alone_is_not_a_subject(self):
        self.assertFalse(gdata.is_subject_name("с удостоверением № 14278"))

    def test_drop_placeholders_keeps_the_requisites(self):
        doc = gdata.PostanovlenieProkurora.from_dict({
            "subject_name": REAL_SUBJECT,
            "subject_id": REAL_SUBJECT_ID,
            "subject_department": REAL_SUBJECT_DEPT,
            "doc_number": "0001-1",
        })
        gdata.drop_placeholders(doc)
        self.assertEqual(doc.get("subject_name"), REAL_SUBJECT)
        self.assertEqual(doc.get("subject_id"), REAL_SUBJECT_ID)
        self.assertEqual(doc.get("subject_department"), REAL_SUBJECT_DEPT)

    def test_requisites_enumerate_every_person(self):
        doc = gdata.PostanovlenieProkurora.from_dict({
            "subject_name": REAL_SUBJECT,
            "subject_id": REAL_SUBJECT_ID,
            "subject_department": REAL_SUBJECT_DEPT,
        })
        phrase = gdata.subject_requisites(doc)
        self.assertIn("в отношении:", phrase)
        # Каждое лицо — со своим ведомством; опознаватель уже назван в самом
        # значении («с ОПЗ № 2283», «с удостоверением № 14278») и дважды не
        # печатается.
        self.assertIn("Los Santos County Sheriff Department — Сотрудник LSCSD "
                      "с ОПЗ № 2283", phrase)
        self.assertIn("Офис Генерального прокурора штата Сан-Андреас — "
                      "сотрудник ОГП с удостоверением № 14278", phrase)
        self.assertEqual(phrase.count(";"), 1)
        self.assertTrue(phrase.endswith("."))

    def test_requisites_add_missing_identifiers(self):
        doc = gdata.PostanovlenieProkurora.from_dict({
            "subject_name": "Иванов Иван; Петров Пётр",
            "subject_id": "2283; 14278",
            "subject_department": "LSCSD; Офис Генерального прокурора",
        })
        phrase = gdata.subject_requisites(doc)
        self.assertIn("LSCSD — Иванов Иван, удостоверение № 2283", phrase)
        self.assertIn("Офис Генерального прокурора — Петров Пётр, "
                      "удостоверение № 14278", phrase)

    def test_single_subject_phrase_is_unchanged(self):
        doc = gdata.PostanovlenieProkurora.from_dict({
            "subject_name": "Генеральный прокурор штата San Andreas",
            "subject_id": "14278",
            "subject_department": "Офис Генерального прокурора",
        })
        phrase = gdata.subject_requisites(doc)
        self.assertTrue(phrase.startswith("Установлено, что "), phrase)
        self.assertIn("удостоверение № 14278", phrase)

    def test_no_second_enumeration_when_persons_are_named(self):
        # ИИ назвал тех же лиц развёрнуто: номера 2283 и 14278 в тексте есть.
        doc = gdata.PostanovlenieProkurora.from_dict({
            "subject_name": REAL_SUBJECT,
            "subject_id": REAL_SUBJECT_ID,
            "subject_department": REAL_SUBJECT_DEPT,
        })
        text = ("28.11.2026 поступило обращение о проверке законности "
                "действий сотрудника Los Santos County Sheriff Department с "
                "опознавательным знаком № 2283 и сотрудника Офиса "
                "Генерального прокурора с номером удостоверения № 14278.")
        self.assertEqual(gdata.append_subject_requisites(text, doc), text)

    def test_requisites_are_appended_when_missing(self):
        doc = gdata.PostanovlenieProkurora.from_dict({
            "subject_name": REAL_SUBJECT,
            "subject_id": REAL_SUBJECT_ID,
            "subject_department": REAL_SUBJECT_DEPT,
        })
        text = "28.11.2026 поступило обращение гражданина Marcus Nomad."
        result = gdata.append_subject_requisites(text, doc)
        self.assertIn("в отношении:", result)
        self.assertIn("2283", result)


# --------------------------------------------------------------------------- #
#  8. Находка (d): `UnboundLocalError` в `browser_trace.audit_export`
# --------------------------------------------------------------------------- #

class AuditExportTests(unittest.TestCase):
    """Аудит экспорта не падает, когда страница недоступна."""

    def setUp(self):
        import browser_trace
        self.bt = browser_trace

    class DeadPage:
        """CDP-соединение сброшено (errno 10054) — как в конце сеанса."""

        def eval(self, *args, **kwargs):
            raise ConnectionResetError(10054, "Соединение сброшено")

    def test_page_none_does_not_raise(self):
        record = self.bt.audit_export(None, "final", paths=[])
        self.assertEqual(record.get("verdict"), "page_unavailable")

    def test_dead_page_does_not_raise(self):
        record = self.bt.audit_export(self.DeadPage(), "final", paths=[])
        self.assertEqual(record.get("verdict"), "page_unavailable")

    def test_attached_files_are_still_confirmed(self):
        class Page:
            def eval(self, *args, **kwargs):
                return {"value": {"file_inputs": 0, "inputs_with_files": 0,
                                  "chips": 2,
                                  "chip_names": ["Обращение.txt", "Заявка.txt"]}}
        record = self.bt.audit_export(Page(), "final", paths=[])
        self.assertEqual(record.get("verdict"), "confirmed_attached")

    def test_page_values_are_declared_before_the_branch(self):
        body = _method(_src("browser_trace.py"), "audit_export")
        self.assertLess(body.index("inputs = 0"),
                        body.index("if isinstance(page_data, dict):"))
        self.assertLess(body.index("names = []"),
                        body.index("if isinstance(page_data, dict):"))


# --------------------------------------------------------------------------- #
#  9. Решение `narrow`: ширина окон и автомасштаб по ширине
# --------------------------------------------------------------------------- #

class _Rect:
    def __init__(self, x, y, w, h):
        self.x, self.y, self.w, self.h = x, y, w, h

    def left(self):
        return self.x

    def top(self):
        return self.y

    def right(self):
        return self.x + self.w

    def bottom(self):
        return self.y + self.h

    def width(self):
        return self.w

    def height(self):
        return self.h


class _Screen:
    def __init__(self, rect):
        self._rect = rect

    def availableGeometry(self):                       # noqa: N802 (имя Qt)
        return self._rect


class _FormStub:
    """Замена формы: только то, что читает `_side_window_rect`."""

    def __init__(self, form, screen):
        self._form = _Rect(*form)
        self._screen = _Screen(_Rect(*screen)) if screen else None

    def frameGeometry(self):                           # noqa: N802 (имя Qt)
        return self._form

    def screen(self):
        return self._screen


def _side_window_rect(form, screen, wanted_w, wanted_h, min_w):
    """Исполняет `_side_window_rect` из исходника UI без PyQt6."""
    source = textwrap.dedent(_method(_src(UI), "_side_window_rect"))
    namespace: dict = {}
    exec(source, namespace)                            # noqa: S102
    return namespace["_side_window_rect"](
        _FormStub(form, screen), wanted_w, wanted_h, min_w)


class WindowGeometryTests(unittest.TestCase):
    """Окна ставятся рядом с формой и держат расчётную ширину."""

    def setUp(self):
        self.ns = _load_ui_pure("fit_width_scale")

    def test_screen_factors_exist(self):
        self.assertAlmostEqual(self.ns["DOCS_WINDOW_SCREEN_FACTOR"], 0.6)
        self.assertAlmostEqual(self.ns["CLARIFY_WINDOW_SCREEN_FACTOR"], 0.66)
        self.assertEqual(self.ns["DOCS_WINDOW_MIN_WIDTH"], 1500)
        self.assertEqual(self.ns["CLARIFY_WINDOW_MIN_WIDTH"], 780)

    def test_docs_window_is_wide_when_the_form_hugs_the_right_edge(self):
        # Боевая геометрия выгрузки: справа от формы 4 px.
        wanted = max(self.ns["DOCS_WINDOW_MIN_WIDTH"],
                     int(FORM_RECT[2] * self.ns["DOCS_WINDOW_WIDTH_FACTOR"]),
                     int(SCREEN_RECT[2] * self.ns["DOCS_WINDOW_SCREEN_FACTOR"]))
        left, top, width, height = _side_window_rect(
            FORM_RECT, SCREEN_RECT, wanted, 735,
            self.ns["DOCS_WINDOW_MIN_WIDTH"])
        self.assertGreaterEqual(width, 1500)
        self.assertLessEqual(left + width, FORM_RECT[0])   # слева от формы
        self.assertGreaterEqual(left, 0)
        self.assertGreater(height, 600)

    def test_clarify_window_is_wide_too(self):
        wanted = max(self.ns["CLARIFY_WINDOW_MIN_WIDTH"],
                     int(FORM_RECT[2] * self.ns["CLARIFY_WINDOW_WIDTH_FACTOR"]),
                     int(SCREEN_RECT[2]
                         * self.ns["CLARIFY_WINDOW_SCREEN_FACTOR"]))
        left, _top, width, _height = _side_window_rect(
            FORM_RECT, SCREEN_RECT, wanted, 735,
            self.ns["CLARIFY_WINDOW_MIN_WIDTH"])
        self.assertGreaterEqual(width, 1600)
        self.assertLessEqual(left + width, FORM_RECT[0])

    def test_right_side_is_preferred_when_there_is_room(self):
        form = (100, 200, 453, 735)
        left, _top, width, _height = _side_window_rect(
            form, SCREEN_RECT, 1536, 735, 1500)
        self.assertEqual(left, form[0] + form[2] + 12)
        self.assertLessEqual(left + width, SCREEN_RECT[2])

    def test_centre_when_neither_side_fits(self):
        form = (1000, 200, 453, 735)
        left, _top, width, _height = _side_window_rect(
            form, SCREEN_RECT, 2400, 735, 1500)
        self.assertLessEqual(width, SCREEN_RECT[2] - 24)
        self.assertGreaterEqual(left, 0)
        self.assertLessEqual(left + width, SCREEN_RECT[2])

    def test_small_screen_caps_the_width(self):
        left, _top, width, _height = _side_window_rect(
            (0, 0, 400, 700), (0, 0, 1366, 768), 1536, 735, 1500)
        self.assertLessEqual(width, 1366 - 24)
        self.assertGreaterEqual(left, 0)

    def test_page_is_readable_at_the_new_width(self):
        wanted = max(self.ns["DOCS_WINDOW_MIN_WIDTH"],
                     int(SCREEN_RECT[2] * self.ns["DOCS_WINDOW_SCREEN_FACTOR"]))
        _left, _top, width, _height = _side_window_rect(
            FORM_RECT, SCREEN_RECT, wanted, 735,
            self.ns["DOCS_WINDOW_MIN_WIDTH"])
        # Список постановлений + отступ + полоса прокрутки.
        view_w = width - self.ns["DOCS_LIST_MAX_WIDTH"] \
            - self.ns["DOCS_VIEW_PADDING"] - 20
        zoom = self.ns["fit_width_scale"](PAGE_W, view_w)
        self.assertGreaterEqual(zoom, 0.6)
        # Для сравнения: прежний запасной путь давал окно 900 px и 34 %.
        old_view_w = 900 - self.ns["DOCS_LIST_MAX_WIDTH"] \
            - self.ns["DOCS_VIEW_PADDING"] - 20
        self.assertLess(self.ns["fit_width_scale"](PAGE_W, old_view_w), 0.4)

    def test_placement_uses_the_helper_and_logs_geometry(self):
        source = _src(UI)
        docs = _method(source, "_place_docs_window")
        for mark in ("DOCS_WINDOW_SCREEN_FACTOR", "_side_window_rect",
                     'diag.event("ui.gov.docs_geometry"'):
            self.assertIn(mark, docs)
        clarify = _method(source, "_place_clarify_window")
        for mark in ("CLARIFY_WINDOW_SCREEN_FACTOR", "_side_window_rect",
                     'diag.event("ui.gov.clarify_geometry"'):
            self.assertIn(mark, clarify)

    def test_zoom_is_refit_on_resize(self):
        source = _src(UI)
        events = _method(source, "eventFilter")
        self.assertIn("QEvent.Type.Resize", events)
        self.assertIn("_docs_refit_on_resize", events)
        refit = _method(source, "_docs_refit_on_resize")
        self.assertIn('getattr(self, "_docs_zoom", 0.0)', refit)
        self.assertIn("QTimer.singleShot(0, self._docs_refit_now)", refit)

    def test_page_event_carries_the_viewport_size(self):
        show = _method(_src(UI), "_show_doc_page")
        self.assertIn('diag.event("ui.gov.docs_page"', show)
        self.assertIn("view_w=", show)
        self.assertIn("image_w=", show)


# --------------------------------------------------------------------------- #
#  10. Выпуск 2.26.0, промт 1.42, README и changelog
# --------------------------------------------------------------------------- #

class ReleaseTests(unittest.TestCase):
    """Отметки выпуска в ЭТОЙ папке: 2.36.0 / `universal-embedded-v88`.

    v71: сторожевые проверки версии подняты до текущего выпуска (папка одна,
    номер только растёт); метки самого v70 (2.26.0, промт 1.42) ниже остаются
    в силе — они сверяются с `ИСПРАВЛЕНИЯ_v70.md` и историей README.
    """

    def test_version_is_bumped(self):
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

    def test_prompt_1_42_exists_and_keeps_the_markers(self):
        path = PROMPTS / "promt 1.42.txt"
        self.assertTrue(path.is_file())
        text = path.read_text(encoding="utf-8")
        self.assertIn("Версия промта: 1.42.", text)
        for marker in (ogp_chain.CLARIFY_START, ogp_chain.CLARIFY_END,
                       ogp_chain.PLAN_START, ogp_chain.PLAN_END):
            self.assertIn(marker, text)

    def test_changelog_describes_v70(self):
        notes = (ROOT / "ИСПРАВЛЕНИЯ_v70.md").read_text(encoding="utf-8")
        for mark in ("Постановление_69-2.7z", "remove", "close_and_dedupe",
                     "code_and_prompt", "narrow", "2.26.0", "promt 1.42.txt",
                     "test_v70_feedback.py", "Marcus Nomad", "эхо-фильтр",
                     "===УТОЧНЕНИЕ ЭТАПА===", "stage3_done",
                     "gov.subject_name_dropped", "audit_export"):
            self.assertIn(mark, notes, mark)

    def test_readme_documents_v70(self):
        readme = _src("README.md")
        for mark in ("2.26.0", "universal-embedded-v70", "promt 1.42.txt",
                     "test_v70_feedback.py", "Постановление_69-2.7z",
                     "remove", "close_and_dedupe", "narrow"):
            self.assertIn(mark, readme, mark)
        # v71: заголовок README описывает ТЕКУЩИЙ выпуск (теперь v71), поэтому
        # здесь проверяется только место раздела v70 в истории — после v71 и
        # до v69.
        self.assertLess(readme.index("**v71**"), readme.index("**v70**"))
        self.assertLess(readme.index("**v70**"), readme.index("**v69**"))

    def test_no_cjk_in_the_new_files(self):
        rx = re.compile(r"[\u4e00-\u9fff\u3040-\u30ff]")
        for name in ("tests/test_v70_feedback.py", "ИСПРАВЛЕНИЯ_v70.md",
                     "README.md", UI, DATA, STAGES, CASE, "browser_trace.py"):
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertEqual(rx.findall(text), [], name)


if __name__ == "__main__":
    unittest.main()
