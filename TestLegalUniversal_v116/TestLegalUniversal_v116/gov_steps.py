# -*- coding: utf-8 -*-
"""gov_steps.py — ОДНА плоская цепочка шагов вместо «Этап 1 / Этап 2 / Этап 3» (v88).

Замечание пользователя (запрос v88): «Убрать ненужные осложнения в модели
этапов. Должна быть единая цепочка шагов: окно „Цепочка этапов“ показывает всю
последовательность шагов, а не „Этап 1“, „Этап 2.1“, „Этап 3“».

Принятые решения выпуска (записаны в «АУДИТ_отвергнутые_решения.md», §26):

* `flat_chain` — нумерация шагов СКВОЗНАЯ: «Шаг 1», «Шаг 2», «Шаг 3» … Она одна
  в окне, в именах папок, в именах файлов и в PNG. Общий номер дела («0001-N»)
  остаётся одним на всё дело (правило v66) и совпадает с номером шага: документ
  шага N получает номер «0001-N»;
* `ai_named_steps` — названия постановлений, вид деятельности, порядок шагов и
  формулировки внутри называет ИИ, клиент печатает их дословно. Список видов
  шагов `ogp_chain.STEP_KINDS` остаётся запасным путём (если ИИ не прислал
  название) и словарём коротких имён папок;
* `ai_names_first_step_decree` — в режиме «Постановление Прокурора» клиент
  обязательный первый шаг НЕ подставляет: первый шаг, его название и вид
  деятельности называет ИИ по описанию ситуации;
* `links_per_page_after_step` — прямые ссылки на страницы .png постановления
  шага собираются в раунде, который открывается первым нажатием на следующий
  шаг, и пишутся в данные дела;
* `ai_decides_final_step` — последний шаг «Дело» поднимает ИИ строкой
  «ИТОГОВОЕ ДЕЛО: нужно» в ответе последнего шага по существу.

Порядок шагов (тот же запрос пользователя):

«Рассмотреть Обращение»
    Шаг 1                — решение по обращению: принятие / отклонение /
                           переадресация (служебный узел «1»);
    Шаг 2 … Шаг N+1      — шаги по существу, цепочку определяет ИИ по смыслу и
                           в рамках полномочий сотрудника ОГП (узлы «2.1» …);
    Шаг N+2              — завершение обращения (предпоследний шаг, узел «3»);
    Шаг N+3              — формирование «Дела» (последний шаг).

«Постановление по ситуации» (прежнее «Постановление Прокурора»)
    Шаг 1                — описание ситуации прокурором (служебный узел «1»):
                           постановления НЕ печатает, но номер шага имеет
                           (решение v89 `row_numbered`);
    Шаг 2 … Шаг N+1      — та же цепочка по существу, но БЕЗ шага принятия
                           обращения и БЕЗ шага его завершения; первый шаг
                           цепочки называет ИИ (`ai_names_first_step_decree`);
    Шаг N+2              — формирование «Дела».

v89 (решение пользователя `row_numbered`): узел «1» режима прокурора получил
сквозной номер — «Шаг 1 — Описание ситуации», поэтому нумерация обоих режимов
стала одинаковой: узел «1» — Шаг 1, узлы «2.1»…«2.N» — Шаги 2…N+1, «Дело» —
последний шаг. Решение v88 `ai_names_first_step_decree` действует в части
содержания: клиент обязательный ПЕРВЫЙ ШАГ ЦЕПОЧКИ по-прежнему не подставляет,
его название и вид деятельности называет ИИ по описанию ситуации.

Служебные узлы дела («1», «2.N», «3») НЕ переименованы: хранение прежнее, дела
прежних выпусков читаются без перенумерации (решение `no_legacy_cases`: старые
дела не переносим, но клиент не падает). Плоский номер шага считается здесь и
только здесь.

Модуль чистый (без Qt и без импорта `gov_case`/`ogp_stages`), чтобы его
проверяли тесты без запуска интерфейса.
"""

from __future__ import annotations

import re

import gov_modes as modes
import ogp_chain

#: Слово нумерации окна: «Шаг 1», «Шаг 2» … (решение `flat_chain`).
STEP_WORD = "Шаг"
#: Родительный падеж слова шага — для подписей («для Шага 2»).
STEP_WORD_GENITIVE = "Шага"
#: Дательный падеж слова шага — для текста заявок («Ответ ИИ по шагу 1»).
STEP_WORD_DATIVE = "Шагу"
#: Последний шаг цепочки — формирование «Дела» (решение `ai_decides_final_step`).
DOSSIER_WORD = "Дело"
#: Служебный признак шага «Дело» в плоской цепочке: узла дела у него нет,
#: поэтому в окне и в заявках он идёт под этим ключом.
DOSSIER_KIND = "dossier"
#: Шаг завершения обращения (служебный узел «3») — предпоследний шаг цепочки
#: рассмотрения обращения. В постановлении прокурора этого шага нет.
CLOSE_KIND = "3"
#: Запасное название шага 1 рассмотрения обращения: решение по обращению.
INTAKE_FALLBACK = "Решение по обращению"
#: Запасное название предпоследнего шага: завершение обращения.
CLOSE_FALLBACK = "Завершение обращения"
#: Узел «1» постановления прокурора — описание ситуации, а НЕ шаг цепочки
#: (решение `ai_names_first_step_decree`): первый шаг называет ИИ.
SITUATION_WORD = "Описание ситуации"

#: Родительный падеж для шапок заявок: «ЗАЯВКА НА УТОЧНЕНИЕ ОПИСАНИЯ
#: СИТУАЦИИ — ВОПРОСЫ ПРОКУРОРУ …» (v88, пункт 4 блока промта 1.53).
SITUATION_WORD_GENITIVE = "Описания ситуации"

#: Разбор строки плана ИИ живёт в `ogp_chain.split_step_body` (там же
#: `parse_plan`): `gov_steps` импортирует `ogp_chain`, обратный импорт был бы
#: циклическим. Здесь имя оставлено — его пользуют окно и пины v88.
ACTIVITY_MARKS = ogp_chain.ACTIVITY_MARKS
WHY_MARKS = ogp_chain.WHY_MARKS
split_step_body = ogp_chain.split_step_body


# --------------------------------------------------------------------------- #
#  Размер цепочки и плоский номер шага
# --------------------------------------------------------------------------- #

def plan_size(case) -> int:
    """Шагов в активной цепочке ИИ (0 — цепочки нет).

    Источник истины — `case.current_plan()` (активный вариант цепочки), как в
    `ogp_stages._plan`: копия `work_plan` отстаёт после пересборки порядка.
    """
    getter = getattr(case, "current_plan", None)
    if callable(getter):
        try:
            return len(list(getter() or []))
        except Exception:
            return len(list(getattr(case, "work_plan", None) or []))
    return len(list(getattr(case, "work_plan", None) or []))


def case_plan_size(case) -> int:
    """Размер цепочки дела (то же, что `plan_size`, читается по делу)."""
    return plan_size(case)


def _step_of(kind) -> int:
    """Номер шага цепочки из служебного узла «2.N» (0 — не узел цепочки)."""
    text = str(kind or "").strip()
    if text.startswith("2."):
        try:
            return int(text.split(".", 1)[1])
        except (ValueError, IndexError):
            return 0
    return 0


def number(mode, kind, size: int = 0) -> int:
    """Плоский номер шага: узел «1» → 1, узел «2.N» → N+1 (v89).

    Нумерация ОДНА на оба режима (решение v89 `row_numbered`): узел «1» —
    Шаг 1, узлы «2.1»…«2.N» — Шаги 2…N+1. Разница только в хвосте цепочки:
    в рассмотрении обращения узел «3» — Шаг N+2 («Завершение обращения») и
    «Дело» — Шаг N+3, а в постановлении по ситуации шага завершения нет,
    поэтому узел «3» и «Дело» — Шаг N+2.

    0 означает «это не шаг цепочки» (пустой узел).
    """
    text = str(kind or "").strip()
    if text.startswith("эт."):
        text = text[3:].strip()
    size = max(0, int(size or 0))
    decree = modes.is_decree(mode)
    if not text or text == "0":
        return 0
    if text == DOSSIER_KIND or text == DOSSIER_WORD or text == "4":
        return size + 2 if decree else size + 3
    if text == CLOSE_KIND:
        # В постановлении по ситуации шага завершения обращения нет: узел «3»
        # этого режима — последний шаг, «Дело» (`ai_decides_final_step`).
        return size + 2
    # v89 (`row_numbered`): узел «1» — Шаг 1 в обоих режимах. В постановлении
    # по ситуации это «Шаг 1 — Описание ситуации».
    if text in ("1", "2"):
        return 1
    step = _step_of(text)
    if step:
        return step + 1
    return 0


def kind_of(mode, index, size: int = 0) -> str:
    """Обратный перевод: плоский номер шага → служебный узел дела.

    Нужен для чтения материала с диска (имена папок и файлов несут номер шага —
    решение `flat_chain`). v89 (`row_numbered`): перевод один на оба режима —
    «Шаг 1» — узел «1», «Шаг 2» — узел «2.1», «Шаг N+1» — узел «2.N». Различие
    только в хвосте: в рассмотрении обращения «Шаг N+2» — узел «3» (завершение)
    и «Шаг N+3» — «Дело», а в постановлении по ситуации «Шаг N+2» — узел «3»,
    он же «Дело».
    """
    index = int(index or 0)
    if index <= 0:
        return ""
    size = max(0, int(size or 0))
    if modes.is_decree(mode):
        if index == 1:
            return "1"
        if size and index >= size + 2:
            return CLOSE_KIND
        return f"2.{index - 1}"
    if index == 1:
        return "1"
    if size and index == size + 3:
        return DOSSIER_KIND
    if size and index == size + 2:
        return CLOSE_KIND
    if size and index > size + 1:
        return CLOSE_KIND
    return f"2.{index - 1}"


def number_by_case(case, kind) -> int:
    """Плоский номер шага по делу: режим и размер цепочки берутся из дела.

    В новой цепочке обращения завершающий документ входит в план как обычный
    шаг, поэтому «Дело» идёт сразу следом (N+2), без зарезервированного места
    под прежний отдельный узел «3». Старые цепочки сохраняют прежнюю нумерацию.
    """
    mode = mode_of(case)
    text = str(kind or "").strip()
    getter = getattr(case, "current_plan", None)
    try:
        plan = list(getter() or []) if callable(getter) else list(
            getattr(case, "work_plan", None) or [])
    except Exception:
        plan = list(getattr(case, "work_plan", None) or [])
    substantive = [step for step in plan if str(step.get("kind", "")) != "as"]
    has_as = len(substantive) != len(plan)
    size = len(substantive) if has_as else len(plan)
    if text.startswith("2."):
        try:
            step_number = int(text.split(".", 1)[1])
            step = next((row for row in plan
                         if int(row.get("n") or 0) == step_number), {})
            if str(step.get("kind", "")) == "as":
                # The optional AS order follows the HTML dossier by one step.
                return number_by_case(case, DOSSIER_KIND) + 1
        except (TypeError, ValueError):
            pass
    if text in (DOSSIER_KIND, DOSSIER_WORD, "4") and has_as:
        size_before_as = len(substantive)
        if modes.is_decree(mode) or any(
                str(step.get("kind", "")) == "audp" for step in substantive):
            return size_before_as + 2
        return size_before_as + 3
    if text in (DOSSIER_KIND, DOSSIER_WORD, "4") and not modes.is_decree(mode):
        getter = getattr(case, "current_plan", None)
        try:
            plan = list(getter() or []) if callable(getter) else list(
                getattr(case, "work_plan", None) or [])
        except Exception:
            plan = list(getattr(case, "work_plan", None) or [])
        if any(str(step.get("kind", "")) == "audp" for step in plan):
            return size + 2
    return number(mode, kind, size)


def mode_of(case) -> str:
    """Режим дела (пустое дело — режим рассмотрения)."""
    return str(getattr(case, "mode", "") or "")


#: Заголовки разделов вкладки «Цепочка этапов» (v88, решение `flat_chain`):
#: раздел говорит о ШАГАХ, а не об «Этапе 1 / Этапе 2 / Этапе 3». Номера в
#: заголовке нет — состав цепочки называет ИИ и он меняется по ходу дела, а
#: номер каждого шага printed в его собственной строке списка.
SECTION_TITLES_REVIEW: dict = {
    "intake": "Шаг 1. Решение по обращению",
    "measure": "Цепочка шагов по существу",
    "close": "Предпоследний шаг. Завершение обращения",
    DOSSIER_KIND: "Последний шаг. Дело",
}
SECTION_TITLES_DECREE: dict = {
    # v89 (`row_numbered`): узел «1» режима прокурора — Шаг 1 цепочки,
    # постановления он не печатает. Первый шаг ЦЕПОЧКИ ПО СУЩЕСТВУ по-прежнему
    # называет ИИ (`ai_names_first_step_decree`).
    "1": f"{STEP_WORD} 1. {SITUATION_WORD}",
    "measure": "Цепочка шагов по существу",
    "close": "",
    DOSSIER_KIND: "Последний шаг. Дело",
}


def section_title(mode, kind: str) -> str:
    """Заголовок раздела вкладки «Цепочка этапов» (v88, `flat_chain`).

    Прежние заголовки «Этап 1. Решение по обращению», «Этап 2. Цепочка
    постановлений по существу», «Этап 3. Итог по обращению» делили одну
    последовательность на три счёта — пользователь просил одну цепочку шагов.
    Профиль режима (`gov_modes.stage_title`) сохранён для служебных нужд.
    """
    titles = (SECTION_TITLES_DECREE if modes.is_decree(mode)
              else SECTION_TITLES_REVIEW)
    return str(titles.get(str(kind), "") or "")


def caption_of(index) -> str:
    """«Шаг 2» по номеру (пустая строка, если номера нет)."""
    index = int(index or 0)
    return f"{STEP_WORD} {index}" if index > 0 else ""


def caption_genitive_of(index) -> str:
    """«Шага 2» — родительный падеж для подписей кнопок и заявок."""
    index = int(index or 0)
    return f"{STEP_WORD_GENITIVE} {index}" if index > 0 else ""


def caption_dative_of(index) -> str:
    """«Шагу 2» — дательный падеж для текста заявок и памяти дела."""
    index = int(index or 0)
    return f"{STEP_WORD_DATIVE} {index}" if index > 0 else ""


def caption_genitive(mode, kind, size: int = 0) -> str:
    """«Шага 2» по режиму, узлу и размеру цепочки."""
    return caption_genitive_of(number(mode, kind, size))


def caption(mode, kind, size: int = 0) -> str:
    """Подпись шага: «Шаг 2» (решение `flat_chain`)."""
    return caption_of(number(mode, kind, size))


def caption_by_case(case, kind) -> str:
    """Подпись шага по делу: «Шаг 2»."""
    return caption_of(number_by_case(case, kind))


def dossier_number(mode, size: int = 0) -> int:
    """Номер последнего шага — «Дела» (решение `ai_decides_final_step`)."""
    return number(mode, DOSSIER_KIND, size)


def close_number(mode, size: int = 0) -> int:
    """Номер предпоследнего шага — завершения обращения (0 в постановлении)."""
    return number(mode, CLOSE_KIND, size)


def last_step_number(mode, size: int = 0) -> int:
    """Номер последнего шага по существу (до «Дела»).

    v89 (`row_numbered`): правило одно на оба режима — цепочка ИИ из N шагов
    даёт Шаги 2…N+1, поэтому последний шаг по существу есть N+1.
    """
    size = max(0, int(size or 0))
    return size + 1 if size else 1


# --------------------------------------------------------------------------- #
#  Название шага и вид деятельности — от ИИ (решение `ai_named_steps`)
# --------------------------------------------------------------------------- #

def plan_step(case, kind) -> dict:
    """Шаг плана ИИ по служебному узлу «2.N» ({} — шага нет)."""
    step = _step_of(kind)
    if not step:
        return {}
    getter = getattr(case, "current_plan", None)
    plans = []
    if callable(getter):
        try:
            plans.append(list(getter() or []))
        except Exception:
            plans.append([])
    plans.append(list(getattr(case, "work_plan", None) or []))
    for plan in plans:
        for item in plan:
            if not isinstance(item, dict):
                continue
            try:
                if int(item.get("n") or 0) == step:
                    return dict(item)
            except (TypeError, ValueError):
                continue
    return {}


def clean_title(mode, value) -> str:
    """Название шага в языке режима (в постановлении прокурора — без «обращения»).

    Клиент печатает название ИИ дословно (решение `ai_named_steps`), поэтому
    правится только язык режима: в постановлении прокурора обращения нет
    (`gov_modes.decree_clean_title`, правило v87 `title_without_appeal`).
    """
    text = re.sub(r"\s+", " ", str(value or "")).strip(" .,;:")
    if not text:
        return ""
    text = modes.clean_document_title(text)
    if modes.is_decree(mode):
        return modes.decree_clean_title(text)
    return text


def step_title(case, kind, doc_type: str = "") -> str:
    """Название шага: постановление, которое выносится на этом шаге.

    Источник — ответ ИИ (название из плана цепочки или вид решения узла),
    клиент своё название не подставляет (решения `ai_named_steps` и
    `free_doc_type_field`). Запасной путь — короткий вид шага из
    `ogp_chain.STEP_KINDS`, если ИИ названия не прислал.
    """
    mode = mode_of(case)
    text = str(kind or "").strip()
    if text == DOSSIER_KIND or text == DOSSIER_WORD:
        return DOSSIER_WORD
    if text == CLOSE_KIND:
        # v88 (решения `flat_chain` и `ai_decides_final_step`): в
        # постановлении прокурора шага «завершение обращения» нет — служебный
        # узел «3» в этом режиме и есть ПОСЛЕДНИЙ шаг цепочки «Дело»
        # (номер size+1, тот же, что у узла «dossier»).
        if modes.is_decree(mode):
            return DOSSIER_WORD
        own = clean_title(mode, node_doc_type(case, CLOSE_KIND))
        return own or CLOSE_FALLBACK
    if text in ("1", "2"):
        if modes.is_decree(mode):
            return SITUATION_WORD
        own = clean_title(mode, str(getattr(case, "intake_doc_type", "") or "")
                          or node_doc_type(case, "1"))
        return own or INTAKE_FALLBACK
    step = plan_step(case, text)
    own = clean_title(mode, step.get("title") or "")
    if own:
        return own
    fallback = clean_title(mode, doc_type or "")
    if fallback:
        return fallback
    # Запасной путь (решение `ai_named_steps`): ИИ названия не прислал —
    # название берётся из словаря видов шагов `ogp_chain.STEP_KINDS`, а не
    # выдумывается клиентом.
    kind_word = str(step.get("kind") or "")
    if kind_word:
        return clean_title(mode, ogp_chain.step_title(kind_word))
    recognized = ogp_chain.step_kind_from_text(fallback or kind_word)
    if recognized:
        return clean_title(mode, ogp_chain.step_title(recognized))
    return clean_title(mode, fallback) or (
        SITUATION_WORD if modes.is_decree(mode) else INTAKE_FALLBACK)


def node_doc_type(case, kind) -> str:
    """Вид решения, который ИИ назвал для узла (хранится в узле дела)."""
    getter = getattr(case, "work_node", None)
    if not callable(getter):
        return ""
    try:
        node = getter(kind) or {}
    except Exception:
        return ""
    if not isinstance(node, dict):
        return ""
    return str(node.get("doc_type") or node.get("type") or "")


def step_activity(case, kind) -> str:
    """Вид деятельности шага — что фактически делает сотрудник (решение
    `ai_named_steps`). Печатается дословно, как прислал ИИ."""
    step = plan_step(case, kind)
    text = re.sub(r"\s+", " ", str(step.get("activity") or "")).strip(" .,;:")
    if text:
        return clean_title(mode_of(case), text)
    return ""


def row_label(case, kind, doc_type: str = "") -> str:
    """Строка цепочки в окне: «Шаг 2 — О возбуждении уголовного дела»."""
    index = number_by_case(case, kind)
    title = step_title(case, kind, doc_type)
    if not index:
        return title
    return f"{caption_of(index)} — {title}" if title else caption_of(index)


def activity_line(case, kind) -> str:
    """Строка вида деятельности: «Вид деятельности: надзорная проверка»."""
    activity = step_activity(case, kind)
    return f"Вид деятельности: {activity}" if activity else ""


def folder_word(case, kind, doc_type: str = "") -> str:
    """Короткое имя шага для папки: «возбуждение-УД», «истребование».

    Метка по существу строится из названия, которое дал ИИ (решение
    `ai_named_steps`): сначала короткий вид шага по словарю
    `ogp_chain.STEP_WORDS`, затем — имя из названия постановления.
    """
    title = step_title(case, kind, doc_type)
    kind_word = str(plan_step(case, kind).get("kind") or "")
    short = ogp_chain.step_short(kind_word) or \
        ogp_chain.step_short(ogp_chain.step_kind_from_text(title))
    if short:
        return short
    return ogp_chain.step_folder_word(title)


# --------------------------------------------------------------------------- #
#  Метка раунда уточнения в плоской нумерации (решение `one_round_label`)
# --------------------------------------------------------------------------- #

def round_label(mode, kind, rounds: int, size: int = 0) -> str:
    """Метка раунда в нумерации окна: «2-2» (шаг 2, второй раунд).

    Хранение служебное и не меняется (`ogp_chain.clarify_round_label` пишет
    «2.1-2»): одна метка печатается во всех местах (решение v87.1
    `one_round_label`, перенесённое на плоскую нумерацию решением v88
    `one_round_before_and_after`). Первый слой шага — сам документ («N-1»),
    поэтому раунды вопросов нумеруются со второго.
    """
    index = number(mode, kind, size)
    tail = max(0, int(rounds or 0)) + 2
    if not index:
        # v89 (`row_numbered`): узла без номера шага больше нет — ветка
        # осталась запасным путём (пустой узел), метка печатается словом
        # режима.
        return f"{SITUATION_WORD}-{tail}"
    return f"{index}-{tail}"


def shown_round_label(label, mode, size: int = 0) -> str:
    """Служебная метка раунда («2.1-2») → метка окна («2-2»).

    Правило одно на все места печати (решение v87.1 `one_round_label`): подпись
    кнопки, имя файла заявки, заголовок заявки, раздел «УТОЧНЕНИЯ …» заявок и
    памяти дела, служебные строки ответов прокурора и строки ссылок.
    """
    text = str(label or "").strip()
    if not text or "-" not in text:
        return text
    node, _, tail = text.partition("-")
    index = number(mode, node, size)
    if not index:
        return text
    return f"{index}-{tail}"
