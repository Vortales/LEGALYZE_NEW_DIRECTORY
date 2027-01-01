"""gov_case.py — дело по обращению №X: состояния, этапы, артефакты (v42).

Замечания пользователя (v42), которые держит этот модуль:

* первое, что пишет прокурор по обращению, — принято оно или отказано. Для
  этого «Обращение» вставляется целиком и нажимается **«Проверка ИИ»**: ИИ
  читает текст и отвечает служебным блоком, из которого клиент берёт
  состояние;
* по результату проверки обращение получает состояние **«В процессе»**
  (принято) либо **«Отказано»**. Отказ не окончателен: прокурор может
  провести проверку заново или принять обращение вопреки ответу ИИ;
* работа идёт **этапами**. Два этапа («принятие» и «санкция») —
  минимальная цепочка, но законодательство и Регламент допускают
  дополнительные шаги: истребование материалов, повторная проверка,
  переадресация, рассмотрение жалобы на собственное постановление. Каждый
  этап — отдельный документ;
* **PNG разных этапов не должны затирать друг друга**: у файла каждого этапа
  своё имя («AG-1 — эт.1 принятие», «AG-1 — эт.2 санкция») и своя подпапка.

Модуль намеренно не зависит от Qt: всё проверяется обычными тестами.
"""

from __future__ import annotations

import json
import re
import shutil       # v92 (п.6, п.8): папка нереализованного шага удаляется
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

import doc_layout as dl
import gov_modes as modes
import gov_steps as steps   # v80: обращение / постановление прокурора
import law_refs             # v74: заявка ссылается на файл базы, который
                            # уходит ИИ; реквизиты норм называет ИИ
import ogp_chain
import ogp_flow
import ogp_stages
import postanovlenie_data as base
import postanovlenie_prokuror_data as gdata
import warrant_law           # v72: справочник ордеров для заявки шага цепочки

# --------------------------------------------------------------------------- #
#  Состояния обращения
# --------------------------------------------------------------------------- #

STATUS_NEW = "new"
STATUS_PRELIMINARY = "preliminary_review"
STATUS_IN_PROGRESS = "in_progress"
STATUS_REFUSED = "refused"
STATUS_CLOSED = "closed"

#: «Обращение №» в программе: новое → в процессе / отказано → завершено.
CASE_STATUS_LABELS: dict = {
    STATUS_NEW: "Новое",
    STATUS_PRELIMINARY: "Предварительная оценка",
    STATUS_IN_PROGRESS: "В процессе",
    STATUS_REFUSED: "Отказано",
    STATUS_CLOSED: "Завершено",
}

#: Цвет подписи состояния в форме.
CASE_STATUS_COLORS: dict = {
    STATUS_NEW: "#8f96bf",
    STATUS_PRELIMINARY: "#f59e0b",
    STATUS_IN_PROGRESS: "#34d399",
    STATUS_REFUSED: "#f59e0b",
    STATUS_CLOSED: "#7c83ff",
}


# --------------------------------------------------------------------------- #
#  Этапы
# --------------------------------------------------------------------------- #

#: Этап 1 — судьба самого обращения (принять / отказать / переадресовать).
STAGE_INTAKE = "intake"
#: Этап 2 — итоговое решение по существу (санкция).
STAGE_MEASURE = "measure"
#: Дополнительные шаги цепочки (зависят от материалов дела).
STAGE_ADDITIONAL = "additional"
STAGE_RECHECK = "recheck"
STAGE_REDIRECT = "redirect"
STAGE_APPEAL = "appeal"
#: Завершение производства по обращению.
STAGE_CLOSE = "close"

#: Минимальная цепочка: принять и постановить.
DEFAULT_STAGE_PLAN: tuple = (STAGE_INTAKE, STAGE_MEASURE)

#: Дополнительные этапы, которые прокурор может добавить в цепочку.
EXTRA_STAGES: tuple = (STAGE_ADDITIONAL, STAGE_RECHECK,
                       STAGE_REDIRECT, STAGE_APPEAL, STAGE_CLOSE)

#: Описание этапа: подпись, короткое имя для файлов, нужны ли обстоятельства,
#: что именно делает ИИ на этом этапе.
STAGE_META: dict = {
    STAGE_INTAKE: {
        "title": "Этап 1. Принять или отказать в принятии обращения",
        "short": "принятие",
        "needs_facts": False,
        "needs_facts_label": "",
        "guide": (
            "Проверь ТОЛЬКО само обращение и его форму по Регламенту подачи: "
            "установима ли личность заявителя, есть ли предмет обращения и "
            "описание события, дата и время, нарушитель, доказательства, "
            "подпись с расшифровкой. Вынеси одно решение: принять к "
            "собственному производству либо отказать в принятии с НОМЕРОМ "
            "конкретного основания; если обращение не нашего ведомства — "
            "переадресуй, если отозвано или утратило предмет — прекрати. "
            "Санкцию не назначай."
        ),
    },
    STAGE_MEASURE: {
        "title": "Этап 2. Итоговое решение — санкция по существу",
        "short": "санкция",
        "needs_facts": True,
        "needs_facts_label": "Обстоятельства прокурора",
        "guide": (
            "Оцени обращение вместе с «Обстоятельствами» прокурора: что видно "
            "на видеофиксации, доводы за и против, предложенное наказание и "
            "решение прокурора. Предложение прокурора рассмотри, но прими "
            "собственное решение по существу и обоснуй его нормой, "
            "устанавливающей ответственность."
        ),
    },
    STAGE_ADDITIONAL: {
        "title": "Доп. проверка: истребование материалов и объяснений",
        "short": "доп-проверка",
        "needs_facts": True,
        "needs_facts_label": "Что уже установлено и что нужно истребовать",
        "guide": (
            "Составь постановление о проведении дополнительной проверки: "
            "перечисли, какие материалы и объяснения истребуются, у кого и в "
            "какой срок; итоговую санкцию пока не назначай."
        ),
    },
    STAGE_RECHECK: {
        "title": "Повторная проверка обстоятельств",
        "short": "перепроверка",
        "needs_facts": True,
        "needs_facts_label": "Что проверить заново и почему",
        "guide": (
            "Проверь обстоятельства заново по новым материалам: сопоставь "
            "видеофиксацию, доводы за и против и ранее сделанные выводы. "
            "Прямо укажи, что подтвердилось, что опровергнуто и что осталось "
            "неустановленным."
        ),
    },
    STAGE_REDIRECT: {
        "title": "Переадресация / передача материалов",
        "short": "переадресация",
        "needs_facts": False,
        "needs_facts_label": "",
        "guide": (
            "Вынеси решение о переадресации обращения либо передаче "
            "материалов: укажи конкретный орган или подразделение-адресата и "
            "основание."
        ),
    },
    STAGE_APPEAL: {
        "title": "Рассмотрение жалобы на постановление",
        "short": "жалоба",
        "needs_facts": True,
        "needs_facts_label": "Доводы жалобы и что по ним установлено",
        "guide": (
            "Рассмотри жалобу на ранее вынесенное постановление: проверь "
            "доводы, оцени материалы и вынеси решение — оставить "
            "постановление без изменения, изменить его или отменить."
        ),
    },
    STAGE_CLOSE: {
        "title": "Завершение производства по обращению",
        "short": "завершение",
        "needs_facts": False,
        "needs_facts_label": "",
        "guide": (
            "Вынеси постановление о завершении производства по обращению: "
            "перечисли, что сделано по делу, и укажи итог."
        ),
    },
}


#: Узел цепочки («1», «2.1», «3», «эт.2.1») — НЕ вид этапа. v64: запись
#: отложенной отправки клала узел в `stage_kind`, и дальше
#: `stage_number("2.1")` давал 3, а `gov_stage_for_kind("2.1")` — «primary»:
#: документ подэтапа 2.1 уезжал в папку «этап-3 — санкция» с этапом 1 в полях.
_NODE_KIND = re.compile(r"^(?:эт\.)?(?:1|2\.\d{1,2}|3)$")


def _normalize_stage_kind(kind) -> str:
    """Узел цепочки приводится к виду этапа; виды этапов не меняются."""
    key = str(kind or "").strip()
    if _NODE_KIND.match(key):
        return stage_kind_for_node(key)
    return key


def stage_meta(kind: str) -> dict:
    """Описание этапа (для незнакомого вида — описание санкции)."""
    return STAGE_META.get(_normalize_stage_kind(kind), STAGE_META[STAGE_MEASURE])


def close_document_title(mode: str) -> str:
    """Distinct route-specific title for the final closing document."""
    if modes.is_ib(mode):
        return ("О завершении производства по обращению IB"
                if modes.is_ib_appeal(mode)
                else "О завершении производства по ситуации IB")
    return ("О завершении производства по ситуации" if modes.is_decree(mode)
            else "О завершении производства по обращению")


def stage_short(kind: str) -> str:
    """Короткое имя этапа для имён файлов."""
    return stage_meta(kind)["short"]


def stage_title(kind: str) -> str:
    return stage_meta(kind)["title"]


# --------------------------------------------------------------------------- #
#  Имена файлов этапов: PNG разных этапов не заменяют друг друга
# --------------------------------------------------------------------------- #

def doc_type_slug(doc_type: str, limit: int = 48) -> str:
    """Вид решения для имени файла: «отказе-в-принятии-обращения» (v49).

    Замечание пользователя: «этап 1 и этап 2 обязаны иметь ОДИН номер (напр.
    AG-1), но разные папки и индивидуальные метки по этапу и „Виду решения“».
    Поэтому в имя файла попадает и вид решения из ответа ИИ, но только в
    безопасном виде: без пробелов, кавычек, «№» и других спецсимволов.
    """
    text = str(doc_type or "").strip()
    if not text:
        return ""
    # «Об отказе в принятии обращения к рассмотрению» -> «отказе-в-принятии…»
    text = re.sub(r"^\s*(?:О|Об|От)\s+", "", text, flags=re.IGNORECASE)
    text = text.replace("«", "").replace("»", "").replace('"', "")
    text = text.lower()
    text = re.sub(r"[^\w\- ]", "", text)
    text = re.sub(r"\s+", "-", text).strip("-")
    text = re.sub(r"-{2,}", "-", text)
    if len(text) > limit:
        text = text[:limit].rstrip("-")
    return text


def stage_stem(number: str, stage_index: int, kind: str,
               doc_type: str = "", step_number: int = 0) -> str:
    """Имя файла документа этапа: «AG-1_Постановление_Этап_1_принятие…» (v49).

    История замечаний:

    * v42 — «раздели итоговые файлы .png для различных этапов, чтобы файл,
      полученный на 1 этапе, не заменялся файлами следующих этапов»;
    * v49 — «этап 1 и этап 2 обязаны иметь ОДИН номер (напр. `AG-1`), но разные
      папки и индивидуальные метки по этапу и „Виду решения“».

    Поэтому номер в имени один (`AG-1`), а различия дают метки этапа и вида
    решения: `AG-1_Постановление_Этап_1_принятие_Вид_отказе-в-принятии-обращения`.
    """
    safe = re.sub(r"[^\w\-. №]", "_", str(number or "").strip()) or "б-н"
    safe = safe.replace(" ", "-")
    # v60: у этапа 2 шагов несколько, и каждый — своё постановление.
    # Замечание пользователя: «2 этап это не 1 документ и не 1 шаг… может быть
    # как 1 шаговым так и много шаговым». Поэтому номер шага входит в имя:
    # «AG-1_Постановление_Этап_2.3_допрос_Вид_…».
    index = str(int(stage_index))
    label = stage_short(kind)
    if step_number:
        index = f"{index}.{int(step_number)}"
        # Метка шага по существу — по названию постановления («допрос»,
        # «истребование», «штраф»), а не общее «санкция»: по имени файла
        # должно быть видно, что это за документ.
        label = ogp_chain.step_short(ogp_chain.step_kind_from_text(doc_type)) \
            or "шаг"
    stem = f"{safe}_Постановление_Этап_{index}_{label}"
    slug = doc_type_slug(doc_type)
    if slug:
        stem = f"{stem}_Вид_{slug}"
    return stem


def node_step_label(case: "GovCase", kind, doc_type: str = "") -> str:
    """Подпись подэтапа для имени папки: «истребование», «вызов-на-допрос».

    v84 (находки 2 и 3 по выгрузке «Постановление_84.7z»):

    * план берётся ТЕКУЩИЙ (`current_plan`), а не только исходный `work_plan`:
      после пересборки плана (`gov.plan.adapted`) новый шаг живёт в адаптивном
      порядке, и подпись папки возвращалась пустой — папка получала имя из
      полного названия постановления («Этап 1.3 — привлечении-лица-в-
      качестве-обвиняемого») вместо короткой метки;
    * запасное имя строится в ИМЕНИТЕЛЬНОМ падеже
      (`ogp_chain.step_folder_word`): было «вызове-на-допрос» — из названия
      «О вызове на допрос» срезался только предлог.
    """
    step = dl.node_step(kind)
    if not step:
        text = str(kind or "").strip()
        if text == "3":
            return "итог"
        return "принятие"
    title = ""
    try:
        plans = [case.current_plan() or [], case.work_plan or []]
    except Exception:
        plans = [case.work_plan or []]
    for plan in plans:
        for item in plan:
            if int(item.get("n") or 0) != step:
                continue
            title = str(item.get("title") or item.get("kind") or "")
            if title:
                break
        if title:
            break
    if modes.is_decree(case.case_mode() if case is not None else ""):
        title = modes.decree_clean_title(title)
    short = ogp_chain.step_short(ogp_chain.step_kind_from_text(title))
    if short:
        return short
    fallback_title = title or doc_type
    if modes.is_decree(case.case_mode() if case is not None else ""):
        fallback_title = modes.decree_clean_title(fallback_title)
    return doc_type_slug(ogp_chain.step_folder_word(fallback_title))


def node_folder(root, case: "GovCase", kind, doc_type: str = "",
                create: bool = True, doc_number: str = "") -> Path:
    """Папка узла: v66 — новая схема, иначе прежняя «этап-N — label».

    Решение пользователя `v66_only`: новые правила действуют только для дел,
    созданных в v66. Старые дела остаются в своих папках (`AG-1`, `001`) — их
    нельзя переименовывать и переносить.
    """
    if case is not None and case.new_numbering():
        return case.stage_folder_v66(
            root, kind,
            step_label=node_step_label(case, kind, doc_type), create=create)
    stage_kind = stage_kind_for_node(str(kind or ""))
    step = dl.node_step(kind)
    if case is not None and modes.is_decree(case.case_mode()):
        doc_type = modes.decree_clean_title(doc_type)
    # Старое дело: папка постановления называется по номеру документа
    # (`AG-1`), как в v65, — ничего не переименовываем и не переносим.
    legacy = str(doc_number or "").strip() or getattr(case, "number", "") or ""
    return stage_folder(root, legacy,
                        case.stage_number(stage_kind) if case is not None else 1,
                        stage_kind,
                        case_number=getattr(case, "number", None),
                        step_number=step, doc_type=doc_type, create=create)


def ib_petition_folder(root, case: "GovCase", kind) -> Path:
    """Descriptive-only folder for the standalone IB→OGP petition.

    Keep it beside the chain's step folders, but do not use an ordinal or the
    official decree naming scheme for the petition itself.
    """
    step_title = "Ходатайство ОГП о передаче обращения в IB"
    step_folder = node_folder(root, case, kind, step_title, create=False)
    return step_folder.parent / "Ходатайства в ОГП по обращениям IB"


def node_folder_guess(root, case: "GovCase", kind, doc_number: str = ""):
    """Папка узла ДО разбора ответа ИИ (v67, находка 2).

    Сырой ответ сохраняется сразу — ещё до того, как из документа стало
    известно поле `doc_type` (по нему строится подпись папки: «Этап 2.1 —
    истребование»). Чтобы файл не уехал в другую папку, сначала ищем уже
    созданную папку этапа по её началу («Этап 2.1», «Этап 1», «Этап 3»), и
    только если её нет — создаём по обычным правилам `node_folder`.

    Для дел прежней нумерации (до v66) возвращает тот же путь, что и
    `node_folder`: их папки нельзя переименовывать и переносить.
    """
    folder = node_folder(root, case, kind, "", create=False,
                         doc_number=doc_number)
    if case is None or not case.new_numbering():
        return folder
    prefix = dl.stage_dir_name(kind, mode=(case.case_mode()
                                           if case is not None else ""),
                               plan_size=(len(case.current_plan() or [])
                                          if case is not None else 0))
    try:
        parent = folder.parent
        if parent.is_dir():
            for item in sorted(parent.iterdir()):
                name = item.name
                if not item.is_dir() or name == "Архив":
                    continue
                # v84 (находка 2): совпадение строгое — имя узла целиком или
                # имя узла с продолжением « — ». Прежнее `startswith(prefix)`
                # в надзорном режиме ловило папкой узла «1» («Этап 1») папки
                # цепочки («Этап 1.1 — допрос»).
                if name == prefix or name.startswith(prefix + " — "):
                    return item
    except OSError:
        pass
    return folder


def node_stem(case: "GovCase", kind, doc_number: str = "",
              doc_type: str = "") -> str:
    """Имя постановления без страниц: v66 — «0001-2 — Этап 2.1 — истребование»."""
    if case is not None and case.new_numbering():
        number = dl.normalize_base(case.doc_base)
        index = int((case.doc_index_table() or {}).get(str(kind)) or 0) or \
            dl.canonical_index(kind, len(case.current_plan() or []),
                               case.case_mode() if case is not None else "")
        # v83 (`file_stem_mode`): имя постановления печатается в нумерации
        # режима — «0001-2 — Этап 1.1» в постановлении прокурора.
        # v88 (решение `flat_chain`): имя постановления несёт сквозной номер
        # шага — «0001-2 — Шаг 2», а не «0001-2 — Этап 2.1».
        return dl.file_stem(
            dl.document_number(number, index), kind,
            node_step_label(case, kind, doc_type),
            mode=case.case_mode() if case is not None else "",
            plan_size=len(case.current_plan() or []),
            flat_index=steps.number_by_case(case, kind))
    stage_kind = stage_kind_for_node(str(kind or ""))
    if case is not None and modes.is_decree(case.case_mode()):
        doc_type = modes.decree_clean_title(doc_type)
    return stage_stem(doc_number or getattr(case, "number", ""),
                      case.stage_number(stage_kind) if case is not None else 1,
                      stage_kind, doc_type, step_number=dl.node_step(kind))


def node_doc_number(case: "GovCase", kind, fallback: str = "") -> str:
    """Номер постановления узла: v66 — «0001-2», иначе прежний номер формы."""
    if case is not None and case.new_numbering():
        number = case.doc_number_for(kind)
        if number:
            return number
    return str(fallback or "")


def stage_index_for(plan, kind: str) -> int:
    """Номер этапа для имени файла: место этапа в цепочке дела (v43).

    Замечание: «если обращение принято и я нажал Проверку ИИ, а затем
    Сформировать, этап по умолчанию сразу менялся с 1 на 2». Номер этапа не
    должен зависеть от того, сколько этапов уже выполнено: у каждого вида
    этапа своё постоянное место в цепочке. Поэтому «принятие» всегда этап 1,
    «санкция» — этап 2, а дополнительный этап получает следующий свободный
    номер.
    """
    kind = _normalize_stage_kind(kind)
    order = []
    for item in plan or ():
        name = item.get("kind") if isinstance(item, dict) else item
        if name and name not in order:
            order.append(name)
    if kind in order:
        return order.index(kind) + 1
    return len(order) + 1


def stage_folder(root, number: str, stage_index: int, kind: str,
                 case_number=None, step_number: int = 0,
                 doc_type: str = "", create: bool = True) -> Path:
    """Папка этапа постановления (v51/v53).

    v53: «AG-1» лежит внутри папки обращения — `postanovleniya/Обращение
    №1/AG-1/этап-1 — принятие`. Раньше папка постановления была прямо в корне,
    и по ней не было видно, к какому обращению она относится (замечание
    пользователя: «создавать папку „Обращение №_номер_обращения“ и в неё уже
    класть папки AG-1, AG-2 и т.д.»).
    """
    folder = base.doc_folder(Path(root), number, case_number)
    index = str(int(stage_index))
    label = stage_short(kind)
    if step_number:
        index = f"{index}.{int(step_number)}"
        label = ogp_chain.step_short(ogp_chain.step_kind_from_text(doc_type)) \
            or "шаг"
    target = folder / f"этап-{index} — {label}"
    if create:
        target.mkdir(parents=True, exist_ok=True)
    return target


# --------------------------------------------------------------------------- #
#  Проверка обращения: служебный блок «принято / отказано»
# --------------------------------------------------------------------------- #

#: Маркеры и состояния — в `postanovlenie_prokuror_data` (единый источник).
INTAKE_START = gdata.INTAKE_START
INTAKE_END = gdata.INTAKE_END
INTAKE_ACCEPTED = gdata.INTAKE_ACCEPTED
INTAKE_REFUSED = gdata.INTAKE_REFUSED
INTAKE_REDIRECTED = gdata.INTAKE_REDIRECTED
INTAKE_TERMINATED = gdata.INTAKE_TERMINATED
#: v60: «оставить без движения на 24 часа» — пятый исход этапа 1.
INTAKE_DEFECTS = gdata.INTAKE_DEFECTS

#: Что означает состояние обращения для «Обращения №» в программе.
INTAKE_STATUS_MAP: dict = {
    INTAKE_ACCEPTED: STATUS_IN_PROGRESS,
    INTAKE_REFUSED: STATUS_REFUSED,
    INTAKE_REDIRECTED: STATUS_CLOSED,
    INTAKE_TERMINATED: STATUS_CLOSED,
    # v60: недостатки формы не закрывают обращение — дело остаётся новым,
    # пока не истекут 24 часа или заявитель не исправит обращение.
    INTAKE_DEFECTS: STATUS_NEW,
}


def parse_intake_answer(text: str) -> dict:
    """Результат проверки ИИ + состояние дела (обёртка над данными).

    v64: в `raw` (а значит в `case.intake_answer` и в поле 2 «Ответ ИИ»)
    кладётся ЧИСТЫЙ ответ ИИ, а не весь текст страницы чата с эхом заявки,
    чипами вложений и элементами интерфейса — замечание пользователя по
    выгрузке `этап-1 — принятие.7z`: «в поле „Ответ ИИ (только чтение)“ каша,
    всё вперемешку». Разбор служебных строк при этом идёт по исходному тексту:
    он терпимее к мусору страницы.
    """
    raw = str(text or "")
    own_request = bool(re.search(
        r"^\s*ЗАЯВКА\s+НА\s+ПРОВЕРКУ\s+ОБРАЩЕНИЯ(?:\s|$)",
        raw, re.IGNORECASE | re.MULTILINE))
    if own_request and not gdata.has_intake_block(raw):
        # IB's first-step request itself contains the word «Принято» in its
        # workflow explanation. The permissive legacy state parser used to
        # classify that request as an accepted answer even though no service
        # marker was present. Never derive an outcome from our own request.
        return {"state": "", "status": "", "basis": "", "doc_type": "",
                "doc_type_raw": "", "todo": "", "confidence": "",
                "keywords": {}, "raw": raw, "ok": False}
    result = gdata.parse_intake_answer(raw)
    result["status"] = INTAKE_STATUS_MAP.get(result.get("state", ""), "")
    result["ok"] = bool(result.get("state") and result["status"])
    # v65: страница чата хранит все ответы диалога — берём последний блок
    # проверки обращения, а не первый ответ страницы.
    result["raw"] = (gdata.extract_ai_answer(text, want="intake")
                     or str(text or ""))
    return result


def intake_block_present(text: str) -> bool:
    return gdata.has_intake_block(text)


# --------------------------------------------------------------------------- #
#  Дело по обращению
# --------------------------------------------------------------------------- #

@dataclass
class GovCase:
    """Дело «Обращение №X»: обращения, состояние, этапы и работа прокурора."""

    #: Сквозной номер дела в программе («1», «2», …) — по нему открывается
    #: «Открыть обращение №X».
    number: str = ""
    #: v111: номер уголовного дела, автоматически закреплённый в общем реестре
    #: маршрутов; подтверждённый внешний реквизит хранится без нормализации.
    criminal_case_number: str = ""
    #: Links to separately persisted criminal/administrative production files.
    #: The source-case document sequence stays here; DJA belongs to each branch.
    production_refs: list = field(default_factory=list)
    #: Incoming motions received while an appeal/review is active; each has a
    #: mandatory, separately numbered response step in the shared source chain.
    incoming_petitions: list = field(default_factory=list)
    #: v80, пункт 4.1: режим дела — «review» (рассмотрение обращения, прежнее
    #: поведение) или «decree» (постановление прокурора по надзорной
    #: деятельности: обращение не подаётся, этапов решения по обращению и
    #: итога нет). Старые `case.json` поля не имеют — для них действует режим
    #: обращения (`GovCase.from_dict` оставляет значение по умолчанию).
    mode: str = modes.MODE_REVIEW
    #: Номер обращения с форума (если он там указан).
    appeal_number: str = ""
    #: Текст обращения целиком — ровно то, что скопировано с форума.
    appeal_raw: str = ""
    status: str = STATUS_NEW
    #: Основание, которое назвал ИИ («пункт 13 части 1 статьи 16 …»).
    intake_basis: str = ""
    #: Сырой ответ ИИ на проверку — чтобы прокурор мог перечитать решение.
    intake_answer: str = ""
    #: v64: «Вид решения» из ответа этапа 1 — по нему «Сформировать» просит ИИ
    #: вынести ДОКУМЕНТ этапа 1 («О принятии обращения к собственному
    #: производству» и т. п.).
    intake_doc_type: str = ""
    #: v64: блок «РЕКОМЕНДАЦИИ» из ответа этапа 1 — подсказка прокурору
    #: («Цепочка этапов»). В постановление и в контекст ИИ не попадает.
    recommendations: list = field(default_factory=list)
    #: Сколько раз обращение отправлялось на проверку ИИ (v43.4). Поле было
    #: «временным атрибутом»: `to_dict()` его не сохранял, в `case.json` его не
    #: было, и после перезапуска счётчик обнулялся.
    intake_checks: int = 0
    #: Пользователь запросил направление материала в IB: сначала повторно
    #: проверить оформление обращения и компетенцию IB, затем только выпускать
    #: документ и регистрировать передачу.
    redirect_check_pending: bool = False
    redirect_check_passed: bool = False
    #: Пользователь выбрал переадресацию; сначала должен пройти адаптивный
    #: раунд уточнения маршрута по обращению, до фиксации исхода этапа 1.
    redirect_clarify_pending: bool = False
    #: Предыдущий ответ первичной проверки остаётся до завершения preflight.
    redirect_check_previous: dict = field(default_factory=dict)
    #: a) что прокурор увидел на видеофиксации.
    facts_video: str = ""
    #: b) доводы за.
    facts_for: str = ""
    #: b) доводы против.
    facts_against: str = ""
    #: c) наказание, которое прокурор предлагает (ИИ рассматривает, но не обязан принять).
    proposal: str = ""
    #: d) решение прокурора от своего лица.
    own_decision: str = ""
    #: Наблюдения оператора, отдельно запрошенные до первичного шага.
    #: Это версия/наводка для проверки, не подтверждённый факт сама по себе.
    pre_step_observations: str = ""
    #: v56: что из блоков «Обстоятельства» записал САМ ИИ, ответив на
    #: «Сформировать». Замечание пользователя: «информация в данных
    #: Обстоятельства это то, что дается ИИ для анализа… все что я пишу в
    #: Обстоятельства сам и исправляю, попасть не должно». Поэтому:
    #:   * в PNG уходит только текст ИИ (не эти блоки);
    #:   * если пользователь поправил блок, в следующий запрос уходит ТОЛЬКО
    #:     его правка — текст, который туда записал ИИ, повторно не
    #:     отправляется (иначе ИИ пересказывал сам себя).
    ai_facts: dict = field(default_factory=dict)
    #: Этап, с которым прокурор работал последним (v43). По нему форма
    #: открывает дело: этап не «прыгает» на следующий сам по себе, пока
    #: прокурор сам его не сменит.
    stage_kind: str = ""
    #: Выполненные и запланированные этапы: [{kind, index, doc_number, png, done, when}].
    stages: list = field(default_factory=list)
    #: Реквизиты обращения, которые ИИ прислал ключевыми словами в ответ на
    #: «Проверку ИИ» (v49): заявитель, его ID, нарушитель, дата события, предмет
    #: и нормы. Источник — только ответ ИИ; локальные фильтры по тексту
    #: обращения больше не подставляют реквизиты (пользователь может
    #: переставить их местами, и порядок строк ломает любые регулярки).
    intake_fields: dict = field(default_factory=dict)
    #: v60: исход этапа 1 — один из пяти (`ogp_chain.OUTCOMES`): принято,
    #: отказ, недостатки, переадресация, прекращение. Отдельное поле нужно
    #: потому, что старое `status` знает только «в процессе / отказано», а
    #: блок-схема ОГП различает ещё оставление без движения на 24 часа,
    #: переадресацию и прекращение — и у каждого свой документ.
    outcome: str = ""
    #: v60: план этапа 2, который ИИ прислал вместе с «принято»:
    #: [{n, kind, title, why, done, doc_number, png, when, note}].
    work_plan: list = field(default_factory=list)
    #: v60: номер текущего шага этапа 2 (0 — ни один не открыт).
    work_step: int = 0
    #: v62: варианты цепочки этапа 2 из ответа ИИ (минимум три):
    #: [{letter, title, why, steps: [{n, kind, title, why}],
    #:   nodes: {"2.1": {input, answer, stale, done, png, when, verdict}}}].
    #: Пользователь: «пусть ИИ даёт минимум 3 цепочки… прогресс другой цепочки
    #: не сотрётся, если он захочет выбрать другую».
    work_chains: list = field(default_factory=list)
    #: v62: буква активного варианта цепочки («A», «B», «C»).
    work_letter: str = "A"
    #: v63: когда и почему обращение закрыто кнопкой «Закрыть обращение».
    closed_at: str = ""
    close_reason: str = ""
    #: v62: узлы вне цепочки этапа 2 — этап 1 и этап 3:
    #: {"1": {input, answer, stale, done, png, when, verdict}, "3": {…}}.
    work_nodes: dict = field(default_factory=dict)
    #: v62: ручной порядок цепочки, который ИИ должен согласовать. Пусто —
    #: порядок от ИИ. Список названий шагов в нужном прокурору порядке.
    work_custom_order: list = field(default_factory=list)
    #: v66: признак дела, созданного в v66, — для него действует новая
    #: нумерация постановлений. Решение пользователя `v66_only`: старые дела
    #: продолжают жить в прежних папках (`AG-1`, `001`) и НЕ
    #: переименовываются.
    numbering: str = ""
    #: v66: общий номер набора постановлений обращения — предлагается
    #: автоматически и правится прокурором вручную; совпадения допустимы.
    doc_base: str = ""
    #: v110: новые дела используют отдельную папку на документ с плоским
    #: номером (`0001-1`, `0001-2`); прежние case.json остаются на старой схеме.
    flat_stage_folders: bool = False
    #: v110: после HTML доступен отдельный финальный шаг определения/оформления AS.
    as_after_html: bool = False
    #: v66: зафиксированные индексы этапов {узел: индекс}. Этап 1 → 1,
    #: подэтап 2.1 → 2, 2.2 → 3, этап 3 → 4. Индекс выдаётся один раз и не
    #: пересчитывается, если план потом изменили (решение `freeze`).
    doc_index: dict = field(default_factory=dict)
    #: v68: дело создано в v68 — для него работает адаптивная цепочка этапа 2
    #: и раунды уточнения между подэтапами. Решение пользователя `new_only`:
    #: дела из прежних `case.json` этого поля не имеют и ведут себя ровно как
    #: в v67 (порядок подэтапов строгий, уточнений нет).
    adaptive: bool = False
    #: v68: остаток цепочки надо пересобрать — появился повод (решение
    #: пользователя `smart`): прокурор ответил на вопросы уточнения, изменил
    #: «Что стало известно» после ответа ИИ или ИИ дал по шагу отрицательный
    #: итог. Снимается, когда новый порядок от ИИ применён.
    work_adapt_pending: bool = False
    #: v72: итоговое «Дело» после этапа 3 (архив «По новым документам.7z»,
    #: решения пользователя `after_stage3` + `ai_like_now` + `system_browser`):
    #: {number, directed, date, defendants, general, preamble, course, legal,
    #:  indictment, materials, author, materials_links,
    #:  request, answer, png, html, folder, when, stale, retry}.
    #: Текст пишет ИИ по заявке `dossier_request` — как постановления, а клиент
    #: печатает PNG в нашем бланке и кладёт рядом `<номер>.html` (v78: имя
    #: страницы — только номер делопроизводства) со
    #: кликабельными ссылками раздела VI.
    dossier: dict = field(default_factory=dict)
    #: v72: журнал сборок дела (номер, дата, PNG, HTML) — по нему считается
    #: порядковый номер следующего дела (`DJA-…-01`, `-02`, …).
    dossier_history: list = field(default_factory=list)
    #: v86 (пункт 3 «Обратная связь.docx» из выгрузки «Постановление_86.7z»,
    #: решения пользователя `dossier_node_both`, `once_per_case_blocking`,
    #: `any_url_context`): раунд «Уточнение дела» на узле «Дела» — прямые
    #: ссылки на материалы дела, которые прокурор даёт сам:
    #: {asked, when, answered, lines, links, skipped, request}.
    #: Раунд поднимается ОДИН раз на дело и только когда ссылок нет ни в
    #: памяти дела, ни в ответах уточнений.
    #:
    #: Поля `direction` (раунд «Направление дела» v85) больше нет: пункт 2
    #: обратной связи 86 отменил его как отдельный раунд — те же вопросы ИИ
    #: задаёт в «Уточнении» ДО подэтапа, а ответы прокурора живут в памяти
    #: дела (решения `remove_all_harvest_from_clarify`, `memory_only`).
    dossier_links: dict = field(default_factory=dict)
    #: v86 (решение `migrate_to_memory`): служебные строки ответов прокурора,
    #: перенесённые из отменённого раунда «Направление дела» (v85) при загрузке
    #: старого `case.json`. В файл дела не пишутся — это вход для
    #: `remember_prosecutor_answers`.
    migrated_answers: list = field(default_factory=list)
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    source: str = "form"
    source_document: str = ""
    ib_route_status: str = "unknown"
    ib_route_answer: str = ""
    #: Последняя проверка регламента/компетенции IB для узла уточнения.
    #: Сохраняется до построения окна вопросов; ключевой узел защищает от
    #: повторного применения проверки к другому шагу.
    ib_preflight_node: str = ""
    ib_preflight_report: str = ""
    ib_preflight_regulation: str = ""
    ib_preflight_competence: str = ""
    ib_preflight_approval: str = ""
    transfer_document_number: str = ""
    transfer_case_number: str = ""
    ib_petition_issued: bool = False
    ib_petition_approved: bool = False
    ib_acceptance_requested: bool = False
    ib_petition_step_removed: bool = False

    # ------------------------------------------------- v66: нумерация этапов

    def new_numbering(self) -> bool:
        """Дело создано в v66 — действуют номера `0001` / `0001-N`."""
        return dl.uses_new(self)

    def has_issued_document(self) -> bool:
        """Номер базы уже использован документом и не должен меняться."""
        for row in self.stages or []:
            if isinstance(row, dict) and row.get("done") and (
                    row.get("doc_number") or row.get("png")):
                return True
        groups = [self.work_nodes or {}, self.work_chains or [],
                  self.work_plan or []]
        def contains_issued(value):
            if isinstance(value, dict):
                if value.get("done") and (value.get("doc_number") or value.get("png")):
                    return True
                return any(contains_issued(item) for item in value.values())
            if isinstance(value, (list, tuple)):
                return any(contains_issued(item) for item in value)
            return False
        return any(contains_issued(group) for group in groups)

    def ensure_doc_base(self, used=()) -> str:
        """Keep the editable shared case number; suggest one only when blank.

        The user may use a forum-wide ID and may intentionally reuse a number
        across cases. `used` is therefore consulted only for a first suggestion.
        """
        base = dl.normalize_base(self.doc_base)
        if base:
            self.doc_base = base
            return base
        base = dl.suggest_base(used)
        self.doc_base = base
        if not self.numbering:
            self.numbering = dl.NEW_NUMBERING
        return base

    def _release_deferred_as_number_reservations(self) -> set[str]:
        """Drop ordinal reservations for post-HTML AS steps not yet issued.

        A deferred AS query is not a numbered document. If its old chain node
        reserved (for example) ordinal 3, release that slot before numbering
        the final closure step so the sequence stays contiguous. Issued AS
        documents keep their frozen ordinal.
        """
        if not bool(getattr(self, "as_after_html", False)):
            return set()
        removed = set()
        for step in self.current_plan() or []:
            if not isinstance(step, dict):
                continue
            if not _is_post_dossier_as_step(
                    str(step.get("kind") or ""), str(step.get("title") or "")):
                continue
            try:
                n = int(step.get("n") or 0)
            except (TypeError, ValueError):
                continue
            if n <= 0:
                continue
            key = f"2.{n}"
            node = self.work_node(key) or {}
            issued = bool(
                node.get("done") and (node.get("doc_number") or node.get("png"))
                or step.get("done") and (step.get("doc_number") or step.get("png")))
            if not issued and key in (self.doc_index or {}):
                self.doc_index.pop(key, None)
                removed.add(key)
        if removed:
            self.touch()
        return removed

    def _deferred_as_node(self, key: str) -> bool:
        if not bool(getattr(self, "as_after_html", False)):
            return False
        key = str(key or "").strip()
        if key.casefold() == "as":
            return True
        parsed = ogp_stages.parse_node(key)
        if parsed.get("etap") != 2 or not parsed.get("step"):
            return False
        for step in self.current_plan() or []:
            try:
                matches = int(step.get("n") or 0) == int(parsed["step"])
            except (AttributeError, TypeError, ValueError):
                continue
            if matches:
                return _is_post_dossier_as_step(
                    str(step.get("kind") or ""), str(step.get("title") or ""))
        return False

    def _document_plan_size(self) -> int:
        """Numbered pre-dossier steps, excluding deferred, unissued AS actions."""
        size = 0
        for step in self.current_plan() or []:
            if not isinstance(step, dict):
                continue
            key = f"2.{int(step.get('n') or 0)}"
            if not self._deferred_as_node(key):
                size += 1
                continue
            node = self.work_node(key) or {}
            issued = bool(
                node.get("done") and (node.get("doc_number") or node.get("png"))
                or step.get("done") and (step.get("doc_number") or step.get("png")))
            if issued:
                size += 1
        return size

    def doc_number_for(self, kind) -> str:
        """Номер постановления узла: «0001-2» (индекс фиксируется в деле).

        Для дел старой нумерации возвращает пустую строку — там номер
        documents остаётся прежним (`AG-1`, значение из формы или ответа ИИ).
        """
        key = str(kind or "").strip()
        self._release_deferred_as_number_reservations()
        if self._deferred_as_node(key):
            return ""
        base = dl.normalize_base(self.doc_base)
        if not base:
            return ""
        if modes.is_ib_appeal(self.case_mode()):
            # The preliminary IB review and the OGP petition are not official
            # decrees. While transfer is unconfirmed every node is internal
            # except the standalone petition, which is rendered without a
            # number by main.py. Once transfer is confirmed, assign official
            # decree ordinals by the order in which they are first requested,
            # not by their positions in the chain. Existing frozen ordinals
            # remain stable.
            try:
                step_number = int(key.split(".", 1)[1]) if key.startswith("2.") else 0
            except (IndexError, ValueError):
                step_number = 0
            petition_node = bool(step_number and any(
                int(step.get("n") or 0) == step_number
                and self._ib_is_petition_step(step)
                for step in self.current_plan()))
            if petition_node or self.ib_route_status != IB_ROUTE_TRANSFERRED:
                self.doc_index.pop(key, None)
                return ""
            index = int(self.doc_index.get(key) or 0)
            if not index:
                used = {int(value) for value in (self.doc_index or {}).values()
                        if int(value or 0) > 0}
                index = 1
                while index in used:
                    index += 1
                self.doc_index[key] = index
            return dl.document_number(base, index)
        # v87 (`first_doc_index_one`): у проверки ситуации надзорного режима
        # своего постановления НЕТ — узел «1» не должен занимать первый
        # номер, иначе первое постановление цепочки печатается «0001-2»
        # (выгрузка 86: «0001-2 — Этап 1.1 — стр. 1.png», пользователь: «так
        # как принятие никакого нету, должен быть „-1“»). Номер занимает
        # только узел, который реально печатает документ: в надзорном режиме
        # цепочка идёт с «0001-1» (`doc_layout.canonical_index`).
        # Дело, которое уже начато, номеров НЕ теряет: зафиксированные в
        # `doc_index` индексы прежней нумерации остаются (решение `freeze`) —
        # напечатанные постановления не переименовываются.
        if modes.is_decree(getattr(self, "mode", "")) and key == "1":
            return ""
        index = int(self.doc_index.get(key) or 0)
        if not index:
            if self.production_refs:
                # Once independent production documents join the source's
                # shared stream, the next emitted document follows the last
                # frozen source/branch ordinal rather than a plan-position
                # estimate that could collide with a branch document.
                used = {int(value) for value in (self.doc_index or {}).values()
                        if int(value or 0) > 0}
                index = max(used, default=0) + 1
            else:
                index = dl.node_index(self.doc_index, key,
                                      plan_size=self._document_plan_size(),
                                      mode=self.case_mode())
            self.doc_index[key] = int(index)
        return dl.document_number(base, index)

    def allocate_linked_document_number(self, reference_key: str) -> str:
        """Allocate the next number from the source material's shared 0001-N series.

        Separate production documents use this same persisted index map as
        Government/IB documents, so their identifiers cannot collide with the
        source-chain outputs. The reference key makes retries idempotent.
        """
        key = "linked:" + _clean(reference_key)
        if key == "linked:":
            raise ValueError("linked document reference is required")
        base = self.ensure_doc_base()
        if not base:
            raise ValueError("source document base number is unavailable")
        existing = int((self.doc_index or {}).get(key) or 0)
        if existing <= 0:
            used = {int(value) for value in (self.doc_index or {}).values()
                    if int(value or 0) > 0}
            existing = max(used, default=0) + 1
            self.doc_index[key] = existing
            self.touch()
        return dl.document_number(base, existing)

    def doc_index_table(self) -> dict:
        """Копия зафиксированных индексов (для журнала и тестов)."""
        return dict(self.doc_index or {})

    # ------------------------------------------- v66: автозапрос постановления

    def auto_document_state(self, kind) -> str:
        """Состояние автоматического запроса постановления узла.

        Пусто — ещё не запрашивали; `requested` — заявка ушла (или в очереди);
        `done` — постановление узла получено; `failed` — не ушло, ждёт кнопки
        «Повторить отправку». Ровно один автоматический запрос на завершение
        узла (критерий 6 приёмки: без петель и дублей).
        """
        node = self.work_node(kind)
        return str(node.get("auto_document", "") or "")

    def set_auto_document(self, kind, state: str) -> dict:
        """Отметить состояние автозапроса в узле (сохраняется в `case.json`)."""
        return self.set_work_node(kind, auto_document=str(state or ""))

    def auto_document_due(self, kind) -> bool:
        """Нужен ли автоматический запрос постановления по этому узлу.

        Условия: узел завершён (ответ ИИ получен), автозапрос ещё не уходил и
        по узлу есть что выносить — для этапа 2 нужен план цепочки (цепочки
        клиент локально не выдумывает: если их нет, предлагается ручной повтор).
        """
        key = str(kind or "").strip()
        if not key:
            return False
        node = self.work_node(key)
        if not str(node.get("answer", "") or "").strip():
            return False
        if not node.get("done"):
            return False
        if self.auto_document_state(key) in ("requested", "done"):
            return False
        if key != "1":
            # v67 (п.3 обратной связи 66v, решение пользователя `one_call`):
            # по узлам 2.N и 3 постановление выносится ОДНИМ запросом — кнопка
            # «Этап N» сразу отправляет заявку «… (этап N) — ДОКУМЕНТ», и её
            # ответ печатает PNG. Второй, автоматический запрос по тому же узлу
            # больше не нужен: в выгрузке «Постановление_66v.7z» из-за него
            # каждый узел собирался дважды (12 `gov.rendered` на 6 узлов,
            # 15 снимков истории, «Версия-002» вместо «Версия-001»), а худший
            # ответ затирал лучший (узел 2.2: 1 страница вместо 2).
            # Автоматический запрос остаётся только у этапа 1: там сначала
            # идёт проверка обращения с цепочками, затем — документ
            # (согласовано: «для этапа 1 — как сейчас»).
            return False
        # v66 (критерий 5 приёмки): при отказе в принятии, переадресации и
        # прекращении постановление этапа 1 всё равно запрашивается, а этапы
        # 2 и 3 не открываются. С v67 автозапрос бывает только у этапа 1,
        # поэтому проверок на исход обращения и на план цепочки здесь больше
        # нет: они относились к узлам 2.N и 3.
        return True

    def stage_folder_v66(self, root, kind, step_label: str = "",
                         create: bool = True):
        """Папка этапа по правилам v66 (с подпапкой цепочки для этапа 2).

        v84 (находка 2 по выгрузке «Постановление_84.7z»): папка у узла ОДНА.
        Замечание: после пересборки плана рядом с «Этап 1.3 — вызове-на-
        допрос» (заявка и ответы уточнения) появилась «Этап 1.3 —
        привлечении-лица-в-качестве-обвиняемого» (PNG документа) — название
        шага сменилось, и узел получил вторую папку. Теперь, если папка этого
        узла уже есть, она и возвращается: материал узла лежит в одном месте, а
        смена названия шага не плодит сирот.
        """
        mode = self.case_mode()
        letter = self.work_letter if dl.node_step(kind) else ""
        folder_base = (self.doc_number_for(kind)
                       if self.flat_stage_folders else self.doc_base)
        folder_base = folder_base or self.doc_base
        folder = dl.stage_dir(
            root, self.number, folder_base, kind,
            letter=letter, step_label=step_label,
            create=False, mode=mode,
            plan_size=len(self.current_plan() or []),
            flat_index=(steps.number_by_case(self, kind)
                        if self.flat_stage_folders else 0))
        existing = self._node_folder_in_use(folder, kind, mode)
        if existing is not None and existing != folder:
            # v92 (п.6, п.17, решение `rename_delete`): название шага сменилось —
            # папка узла одна, но она ПЕРЕИМЕНОВЫВАЕТСЯ вместе с файлами
            # («Шаг 2 — видеофиксация» → «Шаг 2 — возбуждение УД»). В
            # выгрузке «Постановление_92.7z» прокурор отказался от
            # видеофиксации, внутри папки лежало постановление «О возбуждении
            # уголовного дела», а имя папки осталось прежним. Если
            # переименовать не вышло (новое имя занято, отказ файловой
            # системы), материал остаётся в прежней папке — правило v84.
            moved = rename_node_folder(existing, folder)
            if moved >= 0:
                fixed = self._rewrite_folder_paths(existing, folder)
                base.diag_event(
                    "gov.node_folder.renamed", case=str(self.number or ""),
                    node=str(kind or ""), folder=existing.name,
                    wanted=folder.name, files=int(moved), paths=int(fixed),
                    note="название шага сменилось — папка узла "
                         "переименована вместе с файлами")
            else:
                base.diag_event(
                    "gov.node_folder.reused", case=str(self.number or ""),
                    node=str(kind or ""), folder=existing.name,
                    wanted=folder.name,
                    note="название шага сменилось — папка узла одна, "
                         "переименовать не удалось")
                folder = existing
        if create:
            try:
                folder.mkdir(parents=True, exist_ok=True)
            except OSError:
                base.diag_event("gov.node_folder.mkdir_failed",
                                folder=str(folder))
        return folder

    def _node_folder_in_use(self, folder, kind, mode: str = ""):
        """Уже созданная папка ЭТОГО узла: «Этап 1.3 — …» (v84, находка 2).

        Ищет рядом с `folder` каталог того же узла с другим названием шага.
        Совпадение строгое: имя равно имени узла без подписи («Этап 1.3») или
        начинается с него и продолжения « — », поэтому «Этап 1» не ловит
        «Этап 1.1 — допрос».
        """
        try:
            prefix = dl.stage_dir_name(kind, "", mode=mode,
                                       plan_size=len(self.current_plan() or []))
            parent = folder.parent
            if not prefix or not parent.is_dir():
                return None
            for item in sorted(parent.iterdir(), key=lambda path: path.name):
                if not item.is_dir() or item == folder:
                    continue
                if item.name == prefix or item.name.startswith(prefix + " — "):
                    return item
        except OSError:
            base.diag_event("gov.node_folder.scan_failed",
                            parent=str(folder.parent))
        return None

    def _rewrite_folder_paths(self, old, new) -> int:
        """Папка узла переименована — записи дела смотрят на новое имя (v92).

        Путь к напечатанной странице .png хранится в деле дословно
        (`stages[].png`, `work_plan[].png`, `dossier.html`, `dossier.folder`,
        `dossier_history[].html`), поэтому после переименования папки шага
        прежний путь переставал находиться: окно «Постановления» теряло
        страницу, а архив версий не находил снимок. Возвращает число
        исправленных записей.
        """
        old_text = str(Path(old))
        new_text = str(Path(new))
        if not old_text or old_text == new_text:
            return 0

        count = 0

        def fixed(value):
            nonlocal count
            if isinstance(value, str):
                if value == old_text:
                    count += 1
                    return new_text
                if value.startswith(old_text + "\\") \
                        or value.startswith(old_text + "/"):
                    count += 1
                    return new_text + value[len(old_text):]
                return value
            if isinstance(value, dict):
                return {key: fixed(item) for key, item in value.items()}
            if isinstance(value, list):
                return [fixed(item) for item in value]
            return value

        for name in ("stages", "work_plan", "work_chains", "work_nodes",
                     "work_custom_order", "dossier", "dossier_history",
                     "doc_index"):
            current = getattr(self, name, None)
            if current is None:
                continue
            setattr(self, name, fixed(current))
        return count

    # ---------------------------------------------------- v62: узлы и цепочки

    def active_chain(self) -> dict:
        """Активный вариант цепочки этапа 2 ({} — цепочек ещё нет)."""
        for chain in self.work_chains or []:
            if str(chain.get("letter", "")) == self.work_letter:
                return chain
        if self.work_chains:
            return self.work_chains[0]
        return {}

    def use_chain(self, letter: str) -> bool:
        """Переключиться на другой вариант цепочки, не теряя прогресс (v62).

        Прогресс хранится ВНУТРИ варианта (`nodes`), поэтому переключение —
        это только смена активной буквы: вернувшись, прокурор увидит свои
        выполненные подэтапы.
        """
        letter = str(letter or "").strip().upper()[:1]
        for chain in self.work_chains or []:
            if str(chain.get("letter", "")) == letter:
                self.work_letter = letter
                self.work_plan = [dict(step) for step in chain.get("steps") or []]
                self.work_step = self.next_work_step() or 1
                self.touch()
                return True
        return False

    def _drop_intake_duplicate(self, chain_steps: list) -> list:
        """Удалить из плана повтор уже существующего первого шага.

        В режиме обращения ИИ иногда повторяет документ о принятии. В режиме
        ситуации ИИ может повторно включить «Описание ситуации», хотя оно уже
        является первым узлом общей цепочки и не должно становиться ещё одним
        постановлением. Удаляется только первый совпадающий пункт; дальнейшие
        реальные действия сохраняются и перенумеровываются подряд.
        """
        if not chain_steps:
            return chain_steps
        first = dict(chain_steps[0])
        first_title = _gov_title_key(first.get("title", ""))
        if modes.is_decree(getattr(self, "mode", "")):
            is_situation = bool(re.match(
                r"^(?:описание ситуации|ситуация прокурора)(?:\b|\s|$)",
                first_title, re.IGNORECASE))
            if not is_situation:
                return chain_steps
        else:
            own_key = _key(getattr(self, "intake_doc_type", "") or "")
            intake_decision_words = (
                "принятии обращения", "принятие обращения",
                "отказе в принятии обращения", "отказ в принятии обращения",
                "переадресации обращения", "переадресовать обращение",
            )
            duplicate = ((own_key and first_title == own_key)
                         or any(word in first_title
                                for word in intake_decision_words))
            if not duplicate:
                return chain_steps
        rest = [dict(step) for step in chain_steps[1:]]
        for index, step in enumerate(rest, start=1):
            step["n"] = index
        return rest

    def apply_chains(self, chains: list) -> int:
        """Сохраняет варианты цепочки из ответа ИИ, не теряя прогресс (v62).

        Если вариант с той же буквой уже был, у него сохраняются ответы ИИ и
        сформированные PNG по совпавшим названиям подэтапов.
        """
        prepared = []
        for raw in chains or []:
            letter = str(raw.get("letter", "") or "").upper()[:1]
            steps = []
            dossier_planned = False
            for index, step in enumerate(raw.get("steps") or [], start=1):
                title = _clean(step.get("title", ""))
                if not title:
                    continue
                kind = _clean(step.get("kind", "")) or \
                    ogp_chain.step_kind_from_text(title)
                if kind == "dossier":
                    # «Дело» — последний псевдоузел цепочки, а не документ
                    # действия. Его выполняет статическая форма итогового дела.
                    dossier_planned = True
                    continue
                if _is_post_dossier_as_step(kind, title):
                    # AS is evaluated only after the final HTML dossier, using
                    # the persisted criminal-branch evidence and the explicit
                    # post-dossier decision. Keeping it in this plan can deadlock
                    # completion or leave a stale pre-dossier "Step 3 — AS".
                    # Its presence does establish that the plan expected a final
                    # dossier; the client still asks the post-dossier AS gate.
                    dossier_planned = True
                    continue
                row = {"n": len(steps) + 1,
                       "kind": kind,
                       "title": title,
                       "activity": _clean(step.get("activity", "")),
                       "why": _clean(step.get("why", ""))}
                if step.get("mandatory_petition_response") and step.get("petition_id"):
                    row.update({"petition_id": step.get("petition_id"),
                                "mandatory_petition_response": True})
                if kind == "production_branch":
                    row["production_type"] = (_production_type_from_title(title)
                                               or step.get("production_type", ""))
                steps.append(row)
            # Первый узел ситуации/принятия уже рисуется общей цепочкой и не
            # должен повторно становиться обычным постановлением.
            steps = self._drop_intake_duplicate(steps)
            required_steps = [dict(item) for item in self.current_plan()
                              if ((item.get("mandatory_petition_response")
                                   and item.get("petition_id"))
                                  or (str(item.get("kind") or "")
                                      == "production_branch"
                                      and item.get("production_id")))]
            for required in required_steps:
                match = next((item for item in steps
                              if (_gov_title_key(item.get("title", ""))
                                  == _gov_title_key(required.get("title", ""))
                                  or (required.get("production_id")
                                      and item.get("production_id")
                                      == required.get("production_id")))), None)
                if match is not None:
                    for key in ("petition_id", "mandatory_petition_response",
                                "production_id", "production_type", "production_number"):
                        if required.get(key) not in (None, ""):
                            match[key] = required[key]
                    if required.get("kind") == "production_branch":
                        match["kind"] = "production_branch"
                    continue
                required["n"] = len(steps) + 1
                steps.append(required)
            if not steps and not dossier_planned:
                continue
            chain = {"letter": letter or ogp_stages.chain_letters(
                        len(prepared) + 1)[-1],
                     "title": _clean(raw.get("title", "")) or "порядок от ИИ",
                     "why": _clean(raw.get("why", "")),
                     "steps": steps,
                     "dossier_planned": bool(dossier_planned),
                     "nodes": {}}
            old_chain = {}
            for previous in self.work_chains or []:
                if str(previous.get("letter", "")) == chain["letter"]:
                    old_chain = previous
            chain["dossier_planned"] = bool(
                dossier_planned or old_chain.get("dossier_planned"))
            old_by_title = {}
            for node_key, node in (old_chain.get("nodes") or {}).items():
                number = int(str(node_key).split(".")[-1] or 0)
                for step in old_chain.get("steps") or []:
                    if int(step.get("n") or 0) == number:
                        old_by_title[_gov_title_key(step.get("title", ""))] = dict(node)
            for step in chain["steps"]:
                node = old_by_title.get(_gov_title_key(step.get("title", ""))) or {}
                if node:
                    chain["nodes"][f"2.{step['n']}"] = node
            prepared.append(chain)
        if prepared:
            prepared = self._with_adaptive_chain(prepared)
            self.work_chains = prepared
            letters = [str(chain.get("letter", "")) for chain in prepared]
            if self.work_letter not in letters:
                self.work_letter = letters[0]
            self.sync_ib_route_steps(add_when_pending=True)
            self.work_plan = [dict(step)
                              for step in self.active_chain().get("steps") or []]
            self.work_step = self.next_work_step() or 1
        self.touch()
        return len(prepared)


    @staticmethod
    def _ib_is_petition_step(step) -> bool:
        title = str((step or {}).get("title", "") or "").casefold().replace("ё", "е")
        return ("ходатайств" in title
                and any(word in title for word in ("огп", "передач", "переадрес")))

    def sync_ib_route_steps(self, *, add_when_pending: bool = False) -> None:
        """Keep the OGP petition as a flexible first step only while relevant."""
        if not modes.is_ib_appeal(self.case_mode()):
            return
        transferred = str(self.ib_route_status or "") == IB_ROUTE_TRANSFERRED
        pending = str(self.ib_route_status or "") == IB_ROUTE_PENDING
        for chain in self.work_chains or []:
            old_steps = [dict(step) for step in chain.get("steps") or []]
            old_nodes = dict(chain.get("nodes") or {})
            steps = [step for step in old_steps
                     if not (transferred and self._ib_is_petition_step(step))]
            if (pending and add_when_pending and not self.ib_petition_step_removed
                    and not any(self._ib_is_petition_step(step) for step in steps)):
                steps.insert(0, {
                    "n": 1,
                    "kind": "request",
                    "title": "Ходатайство ОГП о передаче обращения в IB",
                    "activity": "Подготовка ходатайства о передаче обращения",
                    "why": "Запросить переадресацию обращения для рассмотрения IB; ожидание ответа ОГП не блокирует дальнейшую работу по цепочке.",
                })
            by_title = {}
            for old in old_steps:
                old_number = int(old.get("n") or 0)
                node = old_nodes.get(f"2.{old_number}") or {}
                if node:
                    by_title[_gov_title_key(old.get("title", ""))] = node
            normalized = []
            nodes = {}
            for number, step in enumerate(steps, start=1):
                row = dict(step)
                row["n"] = number
                normalized.append(row)
                node = by_title.get(_gov_title_key(row.get("title", "")))
                if node:
                    nodes[f"2.{number}"] = node
            chain["steps"] = normalized
            chain["nodes"] = nodes
        if self.work_chains:
            active = self.active_chain()
            self.work_plan = [dict(step) for step in active.get("steps") or []]
            self.work_step = self.next_work_step() or (1 if self.work_plan else 0)
        elif self.work_plan:
            self.work_plan = [dict(step) for step in self.work_plan
                              if not (transferred and self._ib_is_petition_step(step))]
            for number, step in enumerate(self.work_plan, start=1):
                step["n"] = number
        self.touch()

    def ib_can_publish_document(self, kind: str) -> bool:
        """Before transfer only an active OGP petition may be issued."""
        if not modes.is_ib_appeal(self.case_mode()):
            return True
        if str(self.ib_route_status or "") == IB_ROUTE_TRANSFERRED:
            return True
        if not str(kind or "").startswith("2."):
            return False
        try:
            number = int(str(kind).split(".", 1)[1])
        except (TypeError, ValueError):
            return False
        return any(int(step.get("n") or 0) == number
                   and self._ib_is_petition_step(step)
                   for step in self.current_plan())

    def _with_adaptive_chain(self, chains: list) -> list:
        """Адаптивный вариант рядом с вариантами ИИ (v68, решение `from_first`).

        Пользователь: «добавить основную цепочку „Адаптивный вариант“, а
        существующие цепочки оставить как варианты на выбор». Вариант
        создаётся ОДИН раз — копией первой цепочки ИИ (нового блока в ответе
        этапа 1 не появляется: ИИ про него не спрашивают) — и дальше живёт
        своей жизнью: порядок пересобирается по сведениям, узлы хранят ответы
        и PNG. При повторной проверке обращения свой порядок и прогресс
        сохраняются, как у любого варианта (свойство v62).

        У дел прежних выпусков (`adaptive` не задан) ничего не добавляется —
        они работают точно как в v67 (решение пользователя `new_only`).
        """
        if not self.adaptive:
            return chains
        letter = ogp_stages.ADAPTIVE_LETTER
        rest = [chain for chain in chains if str(chain.get("letter", "")) != letter]
        own = ogp_stages.adaptive_chain(self)
        if own:
            # Свой вариант уже есть — он главнее заготовки: в нём может быть
            # пересобранный порядок и выполненные подэтапы.
            return [dict(own)] + rest
        seed = ogp_stages.adaptive_seed(rest)
        if not seed:
            return chains
        # Основная цепочка дела сразу становится активной: прокурор работает в
        # ней, а варианты ИИ остаются на выбор (переключение — `use_chain`).
        self.work_letter = letter
        return [seed] + rest

    def set_custom_order(self, titles) -> None:
        """Ручной порядок цепочки (v62) — его согласует ИИ."""
        self.work_custom_order = [modes.clean_document_title(_clean(title))
                                  for title in (titles or []) if _clean(title)]
        self.touch()

    def apply_new_order(self, steps: list) -> int:
        """Применяет согласованный ИИ порядок к оставшимся подэтапам (v62).

        Пользователь: «выполненные подэтапы не трогаются, ИИ пересобирает
        порядок невыполненных и адаптирует этап 3». Поэтому шаги, у которых
        уже есть ответ ИИ, остаются на своих местах и со своими узлами.
        """
        chain = self.active_chain()
        nodes = dict((chain.get("nodes") or {}))
        old_steps = [dict(step, title=modes.clean_document_title(
            step.get("title", ""))) for step in (self.work_plan or [])]
        old_node_by_title = {}
        old_title_by_node = {}
        for old_step in old_steps:
            old_number = int(old_step.get("n") or 0)
            old_node = nodes.get(f"2.{old_number}") or {}
            title_key = _gov_title_key(old_step.get("title", ""))
            kind_key = str(old_step.get("kind") or
                            ogp_chain.step_kind_from_text(old_step.get("title", "")))
            if title_key and old_node:
                old_node_by_title[(title_key, kind_key)] = dict(old_node)
                old_title_by_node[f"2.{old_number}"] = str(
                    old_step.get("title", "") or "")
        done_titles = []
        for number in range(1, len(old_steps) + 1):
            node = nodes.get(f"2.{number}") or {}
            if str(node.get("answer", "") or "").strip():
                for step in old_steps:
                    if int(step.get("n") or 0) == number:
                        done_titles.append(step)
        new_steps = []
        for index, step in enumerate(done_titles, start=1):
            # v68: состояние выполненного шага переносится вместе с ним. Раньше
            # новый шаг собирался только из «n/kind/title/why», поэтому после
            # пересборки порядка `work_plan` терял `done`, `doc_number`, `png`,
            # `when` и `verdict` — узлы при этом оставались целы (по ним и
            # считается прогресс), но заявка следующего подэтапа печатала уже
            # вынесенное постановление в строке «ОСТАЛОСЬ ПО ПЛАНУ» и ИИ
            # получал неверный остаток цепочки. Для v67 это редкий случай
            # (калибровка порядка — ручная), а в v68 пересборка обычное дело.
            new_steps.append({"n": index,
                              "kind": step.get("kind", ""),
                              "title": step.get("title", ""),
                              "activity": step.get("activity", ""),
                              "why": step.get("why", ""),
                              "done": bool(step.get("done")),
                              "doc_number": step.get("doc_number", ""),
                              "png": step.get("png", ""),
                              "when": step.get("when", ""),
                              "note": step.get("note", ""),
                              "verdict": step.get("verdict", ""),
                              "petition_id": step.get("petition_id", ""),
                              "mandatory_petition_response": bool(
                                  step.get("mandatory_petition_response")),
                              "production_id": step.get("production_id", ""),
                              "production_type": step.get("production_type", ""),
                              "production_number": step.get("production_number", "")})
        done_count = len(new_steps)
        dossier_planned = bool(chain.get("dossier_planned"))
        incoming_steps = []
        for raw in steps or []:
            title = modes.clean_document_title(_clean(raw.get("title", "")))
            if not title:
                continue
            kind = _clean(raw.get("kind", "")) or \
                ogp_chain.step_kind_from_text(title)
            if kind == "dossier":
                dossier_planned = True
                continue
            incoming = {"n": len(incoming_steps) + 1,
                        "kind": kind,
                        "title": title,
                        "activity": _clean(raw.get("activity", "")),
                        "why": _clean(raw.get("why", ""))}
            if raw.get("mandatory_petition_response") and raw.get("petition_id"):
                incoming.update({"petition_id": raw.get("petition_id"),
                                 "mandatory_petition_response": True})
            incoming_steps.append(incoming)
        # Required answers to received motions cannot disappear when the AI
        # adapts the unfinished plan. Keep their exact association and append
        # any omitted obligation after the proposed steps.
        incoming_titles = {_gov_title_key(item.get("title", ""))
                           for item in incoming_steps}
        for old in old_steps:
            title_key = _gov_title_key(old.get("title", ""))
            petition_required = bool(old.get("mandatory_petition_response")
                                     and old.get("petition_id"))
            branch_required = (str(old.get("kind") or "") == "production_branch"
                               and old.get("production_id"))
            if not (petition_required or branch_required):
                continue
            match = next((row for row in incoming_steps
                          if (_gov_title_key(row.get("title", "")) == title_key
                              or (branch_required and row.get("production_id")
                                  == old.get("production_id")))), None)
            preserved = ({"petition_id": old.get("petition_id"),
                          "mandatory_petition_response": True}
                         if petition_required else
                         {key: old.get(key) for key in
                          ("production_id", "production_type", "production_number")})
            if match is not None:
                match.update(preserved)
                if branch_required:
                    match["kind"] = "production_branch"
            elif not any(_same_step(row.get("title", ""), old.get("title", ""))
                         for row in new_steps):
                incoming_steps.append({"n": len(incoming_steps) + 1,
                                       "kind": old.get("kind", "request"),
                                       "title": old.get("title", ""),
                                       "activity": old.get("activity", ""),
                                       "why": old.get("why", ""), **preserved})
                incoming_titles.add(title_key)
        if incoming_steps:
            incoming_steps = self._drop_intake_duplicate(incoming_steps)
        for raw in incoming_steps:
            title = _clean(raw.get("title", ""))
            if not title or any(_same_step(step["title"], title)
                                for step in new_steps):
                continue
            row = {"n": len(new_steps) + 1,
                   "kind": _clean(raw.get("kind", "")) or
                           ogp_chain.step_kind_from_text(title),
                   "title": title,
                   "activity": _clean(raw.get("activity", "")),
                   "why": _clean(raw.get("why", ""))}
            if raw.get("mandatory_petition_response") and raw.get("petition_id"):
                row.update({"petition_id": raw.get("petition_id"),
                            "mandatory_petition_response": True})
            if str(row.get("kind") or "") == "production_branch":
                row.update({key: raw.get(key, "") for key in
                            ("production_id", "production_type", "production_number")})
                row["production_type"] = (row.get("production_type")
                                          or _production_type_from_title(title))
            new_steps.append(row)
        if not new_steps and not dossier_planned:
            return 0
        new_nodes = {}
        retained_titles = set()
        for step in new_steps:
            number = int(step.get("n") or 0)
            title_key = _gov_title_key(step.get("title", ""))
            kind_key = str(step.get("kind") or
                            ogp_chain.step_kind_from_text(step.get("title", "")))
            old_node = old_node_by_title.get((title_key, kind_key)) if title_key else None
            if old_node:
                # Reindexing the plan must not detach clarification rounds,
                # prosecutor answers, or other node state from an unchanged
                # step title. The old implementation retained only completed
                # nodes, silently dropping an in-progress clarification.
                new_nodes[f"2.{number}"] = dict(old_node)
                retained_titles.add(title_key)

        # Keep clarification data for removed/renamed steps in the chain's
        # history rather than deleting it. It is deliberately not attached to
        # a different step; the UI can explain that the plan changed.
        clarify_archive = [dict(item) for item in
                           (chain.get("clarify_archive") or [])
                           if isinstance(item, dict)]
        archived_keys = {(str(item.get("source_node") or ""),
                          _gov_title_key(item.get("source_title", "")),
                          str(item.get("clarify_signature") or ""))
                         for item in clarify_archive}
        for old_node_key, old_title in old_title_by_node.items():
            old_node = nodes.get(old_node_key) or {}
            clarify = old_node.get("clarify") or {}
            if not clarify or _gov_title_key(old_title) in retained_titles:
                continue
            signature = json.dumps(clarify, ensure_ascii=False, sort_keys=True)
            archive_key = (old_node_key, _gov_title_key(old_title), signature)
            if archive_key in archived_keys:
                continue
            clarify_archive.append({
                "source_node": old_node_key,
                "source_title": old_title,
                "clarify": dict(clarify),
                "clarify_signature": signature,
                "reason": "step_removed_or_renamed_by_plan_adaptation",
            })
            archived_keys.add(archive_key)
        if chain:
            chain["steps"] = new_steps
            chain["nodes"] = new_nodes
            chain["clarify_archive"] = clarify_archive
            chain["dossier_planned"] = bool(dossier_planned)
        self.work_plan = [dict(step) for step in new_steps]
        self.work_step = self.next_work_step() or 1
        self.work_custom_order = []
        # v68: этот же путь использует адаптивная пересборка остатка цепочки
        # (решение пользователя `smart`) — повод отмечен исчерпанным. Узлы
        # выполненных подэтапов сохраняются вместе со своими уточнениями.
        self.work_adapt_pending = False
        decree_plan_titles(self)      # v87 (`title_without_appeal`)
        self.touch()
        return len(new_steps) - done_count

    def work_node(self, kind) -> dict:
        """Узел цепочки: этап 1, подэтап 2.N или этап 3 (v62).

        Узлы этапа 2 живут внутри варианта цепочки, поэтому переключение
        варианта не стирает прогресс другого.
        """
        key = str(kind or "").strip()
        if key.startswith("эт."):
            key = key[3:]
        parsed = ogp_stages.parse_node(key)
        if not parsed["etap"]:
            return {}
        if parsed["etap"] == 1:
            return self.work_nodes.get("1") or {}
        if parsed["etap"] == 3:
            return self.work_nodes.get("3") or {}
        chain = self.active_chain()
        return (chain.get("nodes") or {}).get(f"2.{parsed['step']}") or {}

    def set_work_node(self, kind, **values) -> dict:
        """Записать узел (ввод прокурора, ответ ИИ, PNG, «устарело»)."""
        key = str(kind or "").strip()
        parsed = ogp_stages.parse_node(key)
        if not parsed["etap"]:
            return {}
        if parsed["etap"] in (1, 3):
            node = dict(self.work_nodes.get(str(parsed["etap"])) or {})
            node.update(values)
            self.work_nodes[str(parsed["etap"])] = node
        else:
            chain = self.active_chain()
            if not chain:
                return {}
            nodes = dict(chain.get("nodes") or {})
            node = dict(nodes.get(f"2.{parsed['step']}") or {})
            node.update(values)
            nodes[f"2.{parsed['step']}"] = node
            chain["nodes"] = nodes
            # Шаги цепочки повторяют состояние узла: остальной код (цепочка,
            # список обращений, подсчёт прогресса) продолжает работать по
            # `work_plan`, не зная про узлы (v62).
            for step in self.work_plan:
                if int(step.get("n") or 0) != parsed["step"]:
                    continue
                step["done"] = bool(node.get("done"))
                step["png"] = str(node.get("png", "") or "")
                step["doc_number"] = str(node.get("doc_number", "") or "")
                step["when"] = str(node.get("when", "") or "")
                step["verdict"] = str(node.get("verdict", "") or "")
                step["note"] = str(node.get("input", "") or "")
                chain["steps"] = [dict(item) for item in self.work_plan]
        if self.adaptive and \
                str(values.get("verdict", "") or "").strip().lower() == "negative":
            # v68 (решение пользователя `smart`): отрицательный итог шага
            # («нарушение не подтверждено») — повод пересобрать остаток
            # цепочки: прежний порядок рассчитывал на подтверждение.
            self.work_adapt_pending = True
        self.touch()
        return node

    def set_node_input(self, kind, text: str) -> bool:
        """Ввод прокурора (поле 1). Изменение после ответа ИИ → «устарело».

        Пользователь: «при изменении информации обязательно снова прогнать
        через ИИ» — поэтому старый ответ помечается устаревшим, а переход к
        следующему подэтапу блокируется до нового ответа.
        """
        node = self.work_node(kind)
        old = str(node.get("input", "") or "")
        new = str(text or "")
        if old == new:
            return False
        stale = bool(str(node.get("answer", "") or "").strip())
        self.set_work_node(kind, input=new, stale=stale)
        if stale and self.adaptive:
            # v68 (решение пользователя `smart`): новое «Что стало известно»
            # после ответа ИИ — повод пересобрать остаток цепочки. Отметка
            # снимается, когда новый порядок от ИИ применён. Требует ли повод
            # пересборки прямо сейчас, решает `ogp_stages.adaptive_reason`: он
            # учитывает, активен ли адаптивный вариант (в вариантах ИИ порядок
            # живёт по правилам v67 — только ручная калибровка).
            self.work_adapt_pending = True
            self.touch()
        return True

    def clear_node(self, kind) -> None:
        # v66: сбрасываем и признак автозапроса — по новому ответу узла
        # постановление запрашивается заново (критерий 12 приёмки: два повтора
        # не затирают друг друга, старый комплект уходит в «Архив/Версия-…»).
        values = {"input": "", "answer": "", "stale": False, "done": False,
                  "png": "", "when": "", "verdict": "", "auto_document": ""}
        if self.adaptive:
            # v68: узел пересобирается с нуля — его раунды уточнения сняты
            # (иначе вопросы относились бы к отменённому ответу ИИ). Пустой
            # словарь `clarify` для клиента означает «уточнений нет».
            values["clarify"] = {}
        self.set_work_node(kind, **values)

    # ------------------------------------------- v68: раунды уточнения узла
    #
    # Решение пользователя `separate`: ответы раундов живут в `node["clarify"]`
    # и НЕ попадают в поле «Что стало известно». Поэтому документ подэтапа не
    # помечается устаревшим, лишних запросов не появляется, а ИИ получает
    # вопросы и ответы собственным разделом заявки.

    def clarify_node(self, kind) -> dict:
        """Состояние уточнений узла: раунды, стоп-кран, последний ответ ИИ."""
        return ogp_stages.clarify_data(self, kind)

    def archived_clarification(self, kind) -> dict:
        """Последнее уточнение, не перенесённое в новый порядок цепочки."""
        key = str(kind or "").strip()
        chain = self.active_chain()
        for item in reversed(chain.get("clarify_archive") or []):
            if not isinstance(item, dict):
                continue
            if str(item.get("source_node") or "").strip() == key:
                return dict(item)
        return {}

    def apply_clarify_answer(self, kind, text: str, raw: str = "") -> dict:
        """Ответ ИИ на заявку уточнения — раунд с вопросами (или «достаточно»).

        Возвращает словарь нового раунда; пустой словарь означает, что вопросов
        в ответе нет. Тогда запоминаются время и текст ответа — их показывает
        окно «Уточнение» (решение пользователя `cap5`: при кривом блоке
        прокурор видит текст и выбирает «Повторить уточнение» или
        «Достаточно»).

        v69: два разных случая больше не смешиваются —
        * заголовка блока нет вовсе → ИИ считает сведения достаточными
          (`enough` / `enough_text`);
        * заголовок блока ЕСТЬ, а вопросов разобрать не удалось → кривой блок
          (`unparsed` / `unparsed_text`): окно говорит правду («ИИ ответил, но
          блок вопросов не разобрался»), а не зовёт нажать кнопку, которую
          прокурор уже нажал. Раунд в обоих случаях не расходуется.

        v70: добавлен `raw` — сырой текст страницы (он же сохраняется в файл
        «Уточнение N-2 (ИИ-ответ).txt»). Если в очищенном ответе вопроса не
        разобралось, а в сыром блок уточнения есть, вопросы берутся из сырого
        блока. Это страховка от любой потери служебных маркеров при очистке:
        в выгрузке «Постановление_69-2.7z» эхо-фильтр `extract_ai_answer`
        вырезал строки `===УТОЧНЕНИЕ ЭТАПА===` и `===КОНЕЦ УТОЧНЕНИЯ===`
        (они дословно есть в образце ответа внутри заявки), и все пять узлов
        ушли в «сведений достаточно» вместо раунда с вопросами.

        v71 (выгрузка «Постановление_70.7z», решение пользователя
        `close_enough`): ИИ ответил строкой «Сведений достаточно: уточнение не
        требуется. Все фактические обстоятельства … установлены …» ВНУТРИ блока
        — раньше такая строка становилась вопросом `free` n=1, и окно
        «Уточнение» показывало прокурору вопрос, которого ИИ не задавал. Теперь
        констатация вопросом не считается (`ogp_chain.is_enough_line`), случай
        помечается `enough` + `enough_ai` (а НЕ `unparsed` — блок-то
        разобрался), раунд не расходуется, а клиент сам закрывает окно
        «Уточнение» и пишет в статус «ИИ: сведений достаточно».
        """
        text = str(text or "").replace("\r\n", "\n").strip()
        raw_text = str(raw or "").replace("\r\n", "\n").strip()
        evidence_source = (raw_text if EVIDENCE_BLOCK_START in raw_text else text)
        has_evidence_block = EVIDENCE_BLOCK_START in evidence_source
        clean_source, evidence_rows, evidence_error = _extract_evidence_block(
            evidence_source)
        if has_evidence_block:
            if EVIDENCE_BLOCK_START in text:
                text, _ignored_rows, _ignored_error = _extract_evidence_block(text)
            elif EVIDENCE_BLOCK_START in raw_text:
                raw_text = clean_source
            if evidence_error:
                data = dict(self.clarify_node(kind))
                failed_at = datetime.now().strftime("%d.%m.%Y %H:%M")
                data.update({"unparsed": failed_at,
                             "unparsed_text": (evidence_error + "\n" + evidence_source)
                                              [:CLARIFY_ANSWER_CHARS],
                             "evidence_error": evidence_error})
                self.set_work_node(kind, clarify=data)
                return {"questions": [], "unparsed": True,
                        "evidence_error": evidence_error}
            data = dict(self.clarify_node(kind))
            stored_facts = [dict(row) for row in (data.get("evidence_facts") or [])
                            if isinstance(row, dict)]
            for fact in evidence_rows:
                signature = (fact.get("key"), fact.get("value"), fact.get("status"),
                             fact.get("source"))
                if not any((old.get("key"), old.get("value"), old.get("status"),
                            old.get("source")) == signature for old in stored_facts):
                    stored_facts.append(fact)
            data["evidence_facts"] = stored_facts[-100:]
            self.set_work_node(kind, clarify=data)
        raw = raw_text
        if not ogp_chain.parse_questions(text):
            block = ogp_chain.clarify_lines(raw_text)
            if block:
                # Границы блока возвращаются на место: без них
                # `questions_present`/`parse_questions` не считают ответ
                # блоком уточнения.
                rebuilt = "\n".join([ogp_chain.CLARIFY_START] + list(block)
                                    + [ogp_chain.CLARIFY_END])
                if ogp_chain.parse_questions(rebuilt):
                    text = rebuilt
        data = dict(self.clarify_node(kind))
        rows = [dict(row) for row in (data.get("rounds") or [])]
        questions = ogp_chain.parse_questions(text)
        parse_meta = {
            "clean_chars": len(str(text or "")),
            "raw_chars": len(str(raw or "")),
            "block_detected": bool(ogp_chain.questions_present(text)
                                    or ogp_chain.questions_present(raw)),
            "block_lines": len(ogp_chain.clarify_lines(text)),
            "parsed_questions": len(questions),
        }
        now = datetime.now().strftime("%d.%m.%Y %H:%M")
        data.pop("repeated_only", None)
        row: dict = {}
        # v94: повторы сравниваются по смысловым слотам и по ранее сохранённым
        # ответам всех узлов. Отвеченные формулировки удаляются из текущего
        # набора; если остались новые вопросы, показываются только они.
        try:
            all_prior_answers = self.prosecutor_answer_rows()
        except Exception:
            all_prior_answers = []
        fixed_default_questions = []
        if ib_petition_route_pending(self, kind):
            remaining_questions = []
            for question in questions:
                slots = ib_petition_default_slots(question)
                # Do not discard or rewrite a compound question that also asks
                # a separate registration/factual item: retain it whole so no
                # potentially mandatory fact is lost. Simple questions about
                # fixed petition metadata are suppressed below.
                question_text = str(question.get("text") or "").casefold()
                # The citizen's appeal has no registration number or attached
                # source document in this workflow. Never turn absent metadata
                # into an intake question; retain only genuinely separate facts.
                asks_absent_appeal_metadata = bool(re.search(
                    r"регистрационн\w*\s+номер|номер\s+(?:дела|обращен|заявлен)|"
                    r"ссылк\w*\s+(?:на\s+)?(?:тему|публикац)|"
                    r"(?:назван|наименован|заголовок).{0,40}(?:обращ|материал|ходатайств)|"
                    r"(?:обращ|материал|ходатайств).{0,40}(?:назван|наименован|заголовок)|"
                    r"реквизит\w*\s+(?:документ|основани)|"
                    r"основани\w*\s+(?:ходатайств|для\s+обращен)",
                    question_text))
                asks_other_required_fact = bool(re.search(
                    r"обязательн\w*\s+(?:реквизит|сведен)|"
                    r"фактическ\w*\s+(?:обстоятельств|сведен)",
                    question_text))
                asks_petition_authority = bool(re.search(
                    r"(?:норм|стать|закон|правов\w*\s+основан|основани).*"
                    r"(?:ходатайств|подач|направлен)|"
                    r"(?:ходатайств|подач|направлен).*"
                    r"(?:норм|стать|закон|правов\w*\s+основан|основани)",
                    question_text))
                if asks_petition_authority:
                    # Keep the question; this is not determined from a fixed
                    # client-side rule and needs current-source verification.
                    remaining_questions.append(question)
                    continue
                if asks_absent_appeal_metadata and not asks_other_required_fact:
                    continue
                if slots and not asks_other_required_fact:
                    fixed_default_questions.append({
                        "n": int(question.get("n") or 0),
                        "text": str(question.get("text") or ""),
                        "slots": sorted(slots),
                    })
                else:
                    remaining_questions.append(question)
            questions = remaining_questions
        partial_count = 0
        if questions:
            adjusted = []
            for question in questions:
                rewritten = question_missing_answered_slots(
                    question, rows, all_prior_answers)
                if rewritten is not question:
                    partial_count += 1
                adjusted.append(rewritten)
            questions = adjusted
        repeats = repeated_questions(questions, rows, all_prior_answers) \
            if questions else []
        answered_repeat_numbers = {int(number) for number, _text in repeats}
        original_count = len(questions)
        questions = [question for question in questions
                     if int(question.get("n") or 0) not in answered_repeat_numbers]
        if fixed_default_questions and questions:
            slots = sorted({slot for item in fixed_default_questions
                            for slot in item.get("slots", [])})
            data.update({"petition_defaults_slots": slots,
                         "petition_defaults_questions": fixed_default_questions,
                         "petition_defaults_text": ib_petition_defaults_text(self, kind)})
        if fixed_default_questions and not questions:
            slots = sorted({slot for item in fixed_default_questions
                            for slot in item.get("slots", [])})
            defaults_text = ib_petition_defaults_text(self, kind)
            note = ("Реквизиты первого ходатайства IB заполнены по условиям "
                    "задачи; повторное уточнение по ним не требуется. "
                    "Проверь проект ходатайства следующим действием.")
            data.update({"petition_defaults_only": now,
                         "petition_defaults_slots": slots,
                         "petition_defaults_questions": fixed_default_questions,
                         "petition_defaults_text": defaults_text,
                         "enough_text": note,
                         "enough_ai": False,
                         "rounds": rows,
                         "text": text[:CLARIFY_ANSWER_CHARS],
                         "when": now})
            # This response had no exact AI completion marker. Clear any
            # legacy/stale autoclose bit instead of carrying it forward.
            for key in ("closed", "closed_when", "closed_note"):
                data.pop(key, None)
            self.set_work_node(kind, clarify=data)
            base.diag_event("gov.clarify.petition_defaults_applied",
                            case=str(self.number or ""), node=str(kind or ""),
                            slots=slots, suppressed=len(fixed_default_questions))
            return {"questions": [], "petition_defaults_only": True,
                    "petition_defaults_slots": slots,
                    "petition_defaults_questions": fixed_default_questions}
        if original_count and not questions:
            note = ("ИИ повторил вопросы, на которые ответы уже сохранены; "
                    "повторные вопросы пропущены.")
            data.update({"repeated": now,
                         "repeated_text": (ogp_chain.clarify_body(text) or text)[:CLARIFY_ANSWER_CHARS],
                         "repeated_count": len(repeats),
                         "repeated_questions": [str(item[1]) for item in repeats][:8],
                         "repeated_only": True,
                         "enough_text": note,
                         "enough_ai": False,
                         "rounds": rows,
                         "text": text[:CLARIFY_ANSWER_CHARS],
                         "when": now})
            for key in ("closed", "closed_when", "closed_note"):
                data.pop(key, None)
            self.set_work_node(kind, clarify=data)
            base.diag_event("gov.clarify.repeats_suppressed",
                            case=str(self.number or ""), node=str(kind or ""),
                            count=int(len(repeats)), remaining=0)
            return {"questions": [], "repeated": True,
                    "repeated_count": len(repeats),
                    "repeated_questions": [str(item[1]) for item in repeats]}
        carried_answers = []
        if questions:
            for question in questions:
                previous = prior_question_answer(question, rows)
                if previous:
                    options = {str(item).strip() for item in
                               (question.get("options") or []) if str(item).strip()}
                    old_chosen = [str(item).strip() for item in
                                  (previous.get("chosen") or []) if str(item).strip()]
                    chosen = [item for item in old_chosen if item in options]
                    own = _clean(previous.get("own", ""))
                    invalid = [item for item in old_chosen if item not in options]
                    if invalid:
                        prior_text = _clean(previous.get("text", ""))
                        own = own or prior_text or "; ".join(invalid)
                    carried_answers.append({
                        "n": int(question.get("n") or 0),
                        "question": _clean(question.get("text", "")),
                        "chosen": chosen,
                        "own": own,
                        "text": _clean(previous.get("text", "")),
                    })
            row = {"n": len(rows) + 1,
                   "label": ogp_chain.clarify_round_label(kind, len(rows)),
                   "asked": now,
                   "questions": questions,
                   "ai_text": text[:CLARIFY_ANSWER_CHARS],
                   "answers": carried_answers,
                   "known": "",
                   "answered": "",
                   "repeated": bool(repeats),
                   "repeated_count": len(repeats),
                   "repeated_questions": [str(item[1]) for item in repeats][:8],
                   "partially_answered_count": int(partial_count),
                   "prefilled_count": len(carried_answers),
                   "defaults_suppressed": fixed_default_questions}
            rows.append(row)
            if repeats:
                data["repeated"] = now
                data["repeated_text"] = (ogp_chain.clarify_body(text) or text)[:CLARIFY_ANSWER_CHARS]
                data["repeated_count"] = len(repeats)
                data["repeated_questions"] = [str(item[1]) for item in repeats][:8]
            else:
                for key in ("repeated", "repeated_text", "repeated_count",
                            "repeated_questions"):
                    data.pop(key, None)
            if repeats:
                base.diag_event("gov.clarify.repeated", case=str(self.number or ""),
                                node=str(kind or ""), rounds=len(rows),
                                questions=len(questions), repeats=len(repeats),
                                prefilled=len(carried_answers))
            for key in ("enough", "enough_text", "enough_ai", "unparsed",
                        "unparsed_text", "unparsed_meta", "repeated_only",
                        "petition_defaults_only", "petition_defaults_slots",
                        "petition_defaults_questions", "petition_defaults_text"):
                data.pop(key, None)
            # v86 (п.4 «Обратная связь.docx», решение пользователя
            # `reopen_on_new_round`): «Вопросы появились, кнопка «Отправить
            # ответы» не активна». В выгрузке «Постановление_86.7z» узел 2.1
            # был закрыт стоп-краном v85 (`_clarify_close_after_send`,
            # 12:04:13 — «ответы отправлены — достаточно сведений»), а в
            # 12:04:32 ИИ прислал НОВЫЙ раунд `2.1-3` с тремя вопросами
            # (`gov.clarify.applied node=2.1 round=2 questions=3`). Признак
            # `closed` оставался, и `_refresh_clarify_buttons`
            # (`enough = bool(data.get("closed"))`) держал обе кнопки
            # «Отправить ответы» и «Повторить уточнение» неактивными: отвечать
            # было нечем. Новый раунд с вопросами — это новое уточнение,
            # поэтому закрытие снимается вместе со служебными отметками.
            reopened_from = str(data.get("closed_note") or "") if data.get(
                "closed") else ""
            for key in ("closed", "closed_when", "closed_note"):
                data.pop(key, None)
            if reopened_from:
                data["reopened"] = now
                data["reopened_from"] = reopened_from[:200]
                data["reopened_round"] = int(row.get("n") or 0)
        else:
            body = (ogp_chain.clarify_body(text) or text)[:CLARIFY_ANSWER_CHARS]
            if ogp_chain.clarify_enough(text):
                # v71: ИИ сам сказал, что сведений достаточно — это ответ, а не
                # кривой блок. Признак `enough_ai` отличает его от случая «блока
                # нет вовсе»: по нему клиент закрывает окно «Уточнение» сам.
                data["enough"] = now
                data["enough_text"] = body
                data["enough_ai"] = True
                data.pop("unparsed", None)
                data.pop("unparsed_text", None)
                data.pop("unparsed_meta", None)
                # v72 (выгрузка «Постановление_72.7z», решение пользователя
                # `finish_node`): констатация ИИ ЗАВЕРШАЕТ уточнения узла — так
                # же, как стоп-кран «Достаточно» (`close_clarify`). Без этого
                # `clarify_ready` оставался истинным, главная кнопка вечно
                # показывала «Этап 3-4 (уточнение)» и каждое нажатие отправляло
                # ту же заявку заново: в бою цикл повторился дважды подряд
                # (22:22:27 и 22:22:33, оба раза chars=38272), пока прокурор не
                # закрыл программу. Узел открывается снова только вместе с
                # `stale` (ввод прокурора изменился — документ надо переснять).
                data["closed"] = True
                data["closed_when"] = now
                data["closed_note"] = ("ИИ сообщил, что сведений достаточно "
                                       "(уточнения завершены)")
            elif ogp_chain.questions_present(text):
                # Заголовок блока в ответе есть, а вопросов разобрать не
                # удалось: это кривой блок, а не «сведений достаточно».
                data["unparsed"] = now
                data["unparsed_text"] = body
                data["unparsed_meta"] = parse_meta
                data["enough_ai"] = False
                data.pop("enough", None)
                data.pop("enough_text", None)
            else:
                data["enough"] = now
                data["enough_text"] = body
                data["enough_ai"] = False
                data.pop("unparsed", None)
                data.pop("unparsed_text", None)
                data.pop("unparsed_meta", None)
                # Empty/unmarked AI text is not a completion signal; remove
                # stale automatic-close metadata from earlier responses.
                for key in ("closed", "closed_when", "closed_note"):
                    data.pop(key, None)
        # v88 (решение `no_round_limit`): потолок раундов снят — прежний срез
        # `rows[:CLARIFY_MAX]` обрезал бы историю ответов прокурора.
        data["rounds"] = rows
        data["text"] = text[:CLARIFY_ANSWER_CHARS]
        data["when"] = now
        self.set_work_node(kind, clarify=data)
        return row

    def prosecutor_texts(self) -> list:
        """Собственные тексты прокурора дела (v81, `destination_checked`).

        Ввод подэтапов и ответы уточнений всех раундов — то, что прокурор
        написал САМ (в отличие от текстов ИИ): по ним клиент сверяет строку
        «Дело направляется в:» и ставит выбор прокурора при расхождении.
        """
        texts: list = []

        def add(value) -> None:
            value = str(value or "").strip()
            if value and value not in texts:
                texts.append(value)

        add(getattr(self, "own_decision", ""))
        nodes: dict = {}
        for key, node in (self.work_nodes or {}).items():
            nodes[str(key)] = node or {}
        for chain in self.work_chains or []:
            for key, node in (chain.get("nodes") or {}).items():
                nodes[f"2.{key}"] = node or {}
        for key in sorted(nodes):
            node = nodes[key]
            add(node.get("input"))
            clarify = node.get("clarify") or {}
            for row in clarify.get("rounds") or []:
                add(row.get("known"))
                for answer in row.get("answers") or []:
                    add(answer.get("text") or answer.get("own"))
        return texts

    def set_clarify_answers(self, kind, answers, known: str = "") -> dict:
        """Ответы прокурора на вопросы раунда + свободный ввод (слой 2 окна).

        Пишутся в последний раунд узла. Поле «Что стало известно» узла при
        этом НЕ меняется, поэтому документ подэтапа не устаревает.
        """
        data = dict(self.clarify_node(kind))
        rows = [dict(row) for row in (data.get("rounds") or [])]
        prepared = []
        for raw in answers or []:
            if not isinstance(raw, dict):
                continue
            chosen = [_clean(item) for item in (raw.get("chosen") or [])
                      if _clean(item)]
            own = _clean(raw.get("own", ""))
            text = _clean(raw.get("text", "")) or answer_line(chosen, own)
            prepared.append({"n": int(raw.get("n") or 0),
                             "question": _clean(raw.get("question", "")),
                             "chosen": chosen,
                             "own": own,
                             "text": text})
        if not rows:
            if not prepared and not _clean(known):
                return {}
            # v69: раунда с вопросами нет (блок ИИ не разобрался или ИИ
            # сообщил, что сведений достаточно), а прокурор ввёл сведения в
            # слое 2 окна — терять их нельзя: до этой правки такой ввод молча
            # пропадал, потому что писать было некуда. Заводим раунд без
            # вопросов; он уходит в заявку разделом «УТОЧНЕНИЯ ПОДЭТАПА» и
            # тратит один из пяти доступных раундов (`cap5`).
            rows = [{"n": 1,
                     "label": ogp_chain.clarify_round_label(kind, 0),
                     "asked": "",
                     "questions": [],
                     "ai_text": "",
                     "answers": [],
                     "known": "",
                     "answered": ""}]
        rows[-1]["answers"] = prepared
        rows[-1]["known"] = _clean(known)
        rows[-1]["answered"] = datetime.now().strftime("%d.%m.%Y %H:%M")
        data["rounds"] = rows
        for key in ("enough", "enough_text", "unparsed", "unparsed_text"):
            data.pop(key, None)
        self.set_work_node(kind, clarify=data)
        # v86 (п.2, решение `block_plus_field`): ответы прокурора сразу
        # дописываются служебными строками в память дела — «Решение
        # прокурора», чтобы ИИ видел их и в заявке «Дела».
        try:
            self.remember_prosecutor_answers()
        except Exception:
            pass
        if self.adaptive:
            # Решение пользователя `smart`: завершённый раунд уточнения — повод
            # пересобрать остаток цепочки (со следующим запросом к ИИ).
            self.work_adapt_pending = True
        self.touch()
        return rows[-1]

    def close_clarify(self, kind, note: str = "") -> None:
        """Стоп-кран: «Достаточно — действовать по имеющейся информации».

        Решение пользователя `cap5`: кнопка доступна всегда, в том числе на
        первом раунде, — уточнения не блокируют порядок этапа 2 (`optional`).
        """
        data = dict(self.clarify_node(kind))
        data["closed"] = True
        data["closed_when"] = datetime.now().strftime("%d.%m.%Y %H:%M")
        data["closed_note"] = _clean(note)
        self.set_work_node(kind, clarify=data)

    def clarify_round_label(self, kind) -> str:
        """Метка следующего раунда узла: «2.1-2», «2.1-3», «3-2»."""
        return ogp_chain.clarify_round_label(
            kind, len(ogp_stages.clarify_rounds(self, kind)))

    # ----------------------------------- v99: ручная форма материалов дела

    #: Исторический префикс сохранённых ответов; v99 исключает такие URL
    #: как источник раздела VI и требует ручную запись в статической форме.
    ANSWER_LINE_PREFIX = "Ответ прокурора"

    def operator_answer_prefix(self) -> str:
        """Метка ответа пользователя, используемая в памяти и заявках."""
        return ("Ответ сотрудника IB" if modes.is_ib(self.case_mode())
                else self.ANSWER_LINE_PREFIX)

    def set_dossier_links(self, **values) -> dict:
        """Сохранить ручные записи статической формы материалов v99.

        Значение `imported_from_clarify` оставлено только для безопасного
        распознавания старых сохранений; такие записи не закрывают gate формы.
        """
        row = dict(self.dossier_links or {})
        for key, value in (values or {}).items():
            if value is None:
                continue
            row[key] = value
        self.dossier_links = row
        self.touch()
        return row

    def dossier_links_answered(self) -> bool:
        """Ручная форма материалов сохранена или пользователь выбрал пропуск."""
        row = self.dossier_links or {}
        return bool(row.get("answered") or row.get("skipped"))

    def dossier_links_due(self) -> bool:
        """Нужна ли статическая форма материалов перед итоговым «Делом».

        v99: только запись ручной формы закрывает gate. URL из исходных
        сведений, ответов ИИ и уточнений не являются ответом формы.
        """
        row = self.dossier_links or {}
        return bool(row.get("imported_from_clarify")
                    or not (row.get("answered") or row.get("skipped")))

    def dossier_page_rows(self) -> list:
        """Ответ раунда «Дело-Уточнение» по страницам постановлений (v87, п.1).

        Каждая строка ответа — одна страница .png постановления и её прямой
        адрес. Строки складываются в документы: название постановления
        целиком, число страниц и первый адрес.
        """
        row = self.dossier_links or {}
        try:
            import dossier as _dossier
            return _dossier.document_page_rows(row.get("lines") or [])
        except Exception:
            return []

    def dossier_links_per_page_due(self) -> bool:
        """Нужен ли раунд «Дело-Уточнение» ради раскладки ПО СТРАНИЦАМ (v87).

        True, когда ответа по страницам постановлений ещё нет. Если прокурор
        уже расписал каждую страницу .png рядом с прямым адресом (или ответил
        «ссылок нет»), раунд больше не поднимается — «Дело» не блокируется.
        """
        row = self.dossier_links or {}
        if (not row.get("imported_from_clarify")
                and (row.get("answered") or row.get("skipped"))):
            return False
        return not self.dossier_page_rows()

    def dossier_links_lines(self) -> list:
        """Строки ссылок, которые дал прокурор (каждая — отдельная ссылка).

        v92 (п.4 и п.9 «Обратная связь.docx» выгрузки «Постановление_92.7z»:
        «не спрашивал ссылки на страницы (внутри 4 поля, когда страницы всего
        2)», «пишет 4 страницы «О возбуждении уголовного дела № 0001-1 – 4
        страница[1]» когда страницы всего 2»): строки возвращаются БЕЗ
        повторов. В выгрузке в `dossier_links["lines"]` лежали четыре строки —
        «1 страница» и «2 страница» по два раза, потому что страницы
        перечислялись и из папки шага, и из её архива версий
        («Архив/Версия-001»). Источник дублей закрыт (`png_page_rows` пропускает
        архив, `doc_layout.in_archive`), а здесь повторяющаяся строка
        отбрасывается ещё и у дел прежних выпусков, чей `case.json` уже
        записан с дублями.
        """
        row = self.dossier_links or {}
        kept: list = []
        for line in (row.get("lines") or []):
            text = str(line or "").strip()
            if text and text not in kept:
                kept.append(text)
        return kept

    # ---------------------- v86: ответы прокурора — в память дела (п.2, п.3)

    def prosecutor_answer_rows(self) -> list:
        """Ответы прокурора на уточнения всех узлов: (узел, раунд, вопрос, ответ).

        Решение пользователя `block_plus_field`: один и тот же ответ уходит
        ИИ разделом «УТОЧНЕНИЯ … (вопрос — ответ)» и дописывается служебной
        строкой в поле «Решение прокурора», чтобы память ответа дожила до
        «Дела» даже если поле перезапишет текст ИИ.
        """
        rows: list = []
        nodes: dict = {}
        for key, node in (self.work_nodes or {}).items():
            nodes[str(key)] = node or {}
        for chain in self.work_chains or []:
            for key, node in (chain.get("nodes") or {}).items():
                # ключ узла в варианте цепочки уже служебный («2.1»), поэтому
                # префикс добавляется только короткому номеру шага («1»).
                row_key = str(key)
                if not row_key.startswith("2."):
                    row_key = f"2.{row_key}"
                nodes.setdefault(row_key, node or {})
        for key in sorted(nodes, key=lambda item: [
                int(part) if str(part).isdigit() else 0
                for part in str(item).split(".")]):
            node = nodes[key]
            clarify = node.get("clarify") or {}
            for row in clarify.get("rounds") or []:
                for answer in row.get("answers") or []:
                    text = _clean(answer.get("text") or answer.get("own"))
                    if not text:
                        continue
                    rows.append({"node": str(key),
                                 "round": int(row.get("n") or 0),
                                 # v87.1, v88 (`flat_chain`): строка ответа
                                 # прокурора уходит в память дела, в раздел
                                 # «УТОЧНЕНИЯ ШАГОВ» заявок и в строки ссылок
                                 # итогового «Дела» — везде она говорит меткой
                                 # окна («1-2», «2-2»), а не служебной
                                 # («2.1-2») и не нумерацией режима («1.1-2»).
                                 "label": steps.shown_round_label(
                                     row.get("label"), self.case_mode(),
                                     steps.case_plan_size(self)),
                                 "n": int(answer.get("n") or 0),
                                 "question": _clean(answer.get("question")),
                                 "text": text})
        # v86 (п.3): ответ раунда «Уточнение дела» — те же ответы прокурора,
        # поэтому строки прямых ссылок живут и в памяти дела, и в разделе
        # «УТОЧНЕНИЯ …» заявки (решение `block_plus_field`).
        links_row = self.dossier_links or {}
        for line in links_row.get("lines") or []:
            text = _clean(line)
            if not text:
                continue
            # v88 (`links_per_page_after_step`): строки ссылок на страницы
            # .png — не раунд узла, поэтому узел помечен как итоговое «Дело»,
            # а метка раунда пуста.
            rows.append({"node": steps.DOSSIER_KIND, "round": 0, "label": "",
                         "n": 0, "links": True,
                         "question": "прямые ссылки на материалы",
                         "text": text})
        return rows

    def prosecutor_answer_lines(self) -> list:
        """Служебные строки ответов прокурора — по одной на ответ, без дублей.

        Формат (решение `marked_service_lines`, v88 пункт 5 блока промта):
        «Ответ прокурора (уточнение шага 2, раунд 2-2, вопрос 2): …».

        v88 (решение `flat_chain`): номер — сквозной номер шага, а метка раунда
        — в нумерации окна; служебный узел («2.1») в строку не попадает.
        """
        lines: list = []
        for row in self.prosecutor_answer_rows():
            node = str(row.get("node") or "")
            label = str(row.get("label") or "")
            if row.get("links"):
                # Прямые ссылки на страницы .png итогового «Дела» (v86 п.3,
                # v88 `links_per_page_after_step`).
                where = "ссылки на страницы итогового «Дела»"
            else:
                # Метка раунда в строке уже плоская: её приводит
                # `prosecutor_answer_rows` тем же правилом `gov_steps` — второй
                # проход по правилу ломал «2-2» в «1-2».
                index = steps.number_by_case(self, node)
                shown = label
                if index:
                    where = f"уточнение шага {index}"
                elif str(node) == "1" and modes.is_decree(self.case_mode()):
                    # v89 (`row_numbered`): узел «1» режима прокурора — Шаг 1,
                    # поэтому строка выше печатает «уточнение шага 1». Ветка
                    # осталась запасным путём для дел, у которых размер
                    # цепочки неизвестен (материал прежних выпусков).
                    where = ("уточнение "
                             + steps.SITUATION_WORD_GENITIVE.lower())
                elif node:
                    where = f"уточнение узла {node}"
                else:
                    where = "уточнение"
                if shown:
                    where += f", раунд {shown}"
            number = int(row.get("n") or 0)
            mark = f"{where}, вопрос {number}" if number else where
            line = f"{self.operator_answer_prefix()} ({mark}): {row.get('text')}"
            if line not in lines:
                lines.append(line)
        return lines

    def remember_prosecutor_answers(self) -> bool:
        """Дописать ответы прокурора в «Решение прокурора» (без дублей).

        Решение пользователя `dedupe_and_keep`: один ответ — одна строка, и
        строки не теряются, когда поле перезаписывает текст ИИ
        (`remember_ai_facts`): они вырезаются из старого значения и
        дописываются к новому.
        """
        lines = self.prosecutor_answer_lines()
        migrated = [_clean(row) for row in (self.migrated_answers or [])
                    if _clean(row)]
        if not lines and not migrated:
            return False
        current = _clean(getattr(self, "own_decision", ""))
        kept = [line for line in current.splitlines()
                if not line.strip().startswith(self.operator_answer_prefix())]
        base = "\n".join(part for part in kept if part.strip())
        wanted = list(lines)
        for line in migrated:
            if line not in wanted:
                wanted.append(line)
        body = base.strip()
        added = False
        for line in wanted:
            if line in (body or "").splitlines():
                continue
            body = f"{body}\n{line}" if body else line
            added = True
        if body != current:
            self.own_decision = body
            self.touch()
        return added

    def remember_ai_facts_with_answers(self, values: dict) -> None:
        """`remember_ai_facts` + сохранение служебных строк прокурора (v86).

        Вызывается ДО записи текста ИИ в поле дела: когда ИИ перезаписывает
        блок «Решение прокурора», служебные строки ответов прокурора
        вырезаются из прежнего значения и дописываются к новому — память
        ответов не теряется (решение пользователя `dedupe_and_keep`). Метод сам
        пишет `own_decision`, поэтому вызывающий берёт значение поля из дела.
        """
        prefix = self.operator_answer_prefix()
        current = _clean(getattr(self, "own_decision", ""))
        kept = [line.strip() for line in current.splitlines()
                if line.strip().startswith(prefix)]
        self.remember_ai_facts(values)
        fresh = _clean((values or {}).get("own_decision", ""))
        if not fresh:
            # ИИ блок «Решение прокурора» не перезаписывал — строки на месте.
            return
        body = fresh
        for line in kept:
            if line in body.splitlines():
                continue
            body = f"{body}\n{line}"
        if body != current:
            self.own_decision = body
            self.touch()

    # --------------------------------------------------------------- свойства

    def status_label(self) -> str:
        if (modes.is_ib_appeal(self.case_mode())
                and self.ib_route_status == IB_ROUTE_PENDING
                and self.status == STATUS_PRELIMINARY):
            return "Переадресация IB не подтверждена"
        if (modes.is_ib_appeal(self.case_mode())
                and self.ib_route_status == IB_ROUTE_TRANSFERRED
                and self.status == STATUS_PRELIMINARY):
            return "Маршрут IB подтверждён · предварительная оценка"
        return CASE_STATUS_LABELS.get(self.status, CASE_STATUS_LABELS[STATUS_NEW])

    def status_color(self) -> str:
        return CASE_STATUS_COLORS.get(self.status, "#8f96bf")

    def accepted(self) -> bool:
        """Обращение принято к производству (можно писать обстоятельства)."""
        return self.status == STATUS_IN_PROGRESS

    def refused(self) -> bool:
        return self.status == STATUS_REFUSED

    def can_measure(self) -> bool:
        """Этап санкции открыт только после принятия обращения.

        Требование пользователя: «второй этап подключается только если первый
        пройден и обращение принято».
        """
        return self.accepted() or self.status == STATUS_CLOSED and any(
            stage.get("kind") == STAGE_INTAKE and stage.get("accepted")
            for stage in self.stages)

    def prosecutor_facts(self) -> str:
        """ВСЁ содержимое блоков «Обстоятельства» одним текстом.

        v56: это НЕ текст документа. Блоки «Обстоятельства» — вход для ИИ
        (замечание пользователя: «информация в данных Обстоятельства это то,
        что дается ИИ для анализа»), поэтому в PNG они больше не печатаются.
        """
        return self._facts_text({key: _clean(getattr(self, key, ""))
                                 for key in self.FACTS_KEYS})

    @staticmethod
    def _facts_text(values: dict) -> str:
        """Собирает текст обстоятельств из четырёх частей формы.

        Порядок и подписи — как просил пользователь: видеофиксация, доводы за
        и против, предложенное наказание и решение прокурора. Пустые части не
        печатаются.
        """
        parts = []
        observations = _clean((values or {}).get("pre_step_observations", ""))
        if observations:
            parts.append("Наблюдения прокурора до шага 1 (требуют независимой проверки): "
                         + observations)
        video = _clean((values or {}).get("facts_video", ""))
        if video:
            parts.append(_sentence(video))
        arguments = []
        if _clean((values or {}).get("facts_for", "")):
            arguments.append("В пользу обращения: "
                             + _sentence(_clean(values["facts_for"])))
        if _clean((values or {}).get("facts_against", "")):
            arguments.append("Против обращения: "
                             + _sentence(_clean(values["facts_against"])))
        if arguments:
            parts.append(" ".join(arguments))
        if _clean((values or {}).get("proposal", "")):
            parts.append("Прокурор полагает возможным: "
                         + _sentence(_clean(values["proposal"])))
        if _clean((values or {}).get("own_decision", "")):
            parts.append("Решение прокурора: " + _sentence(_clean(values["own_decision"])))
        return "\n\n".join(parts)

    def has_facts(self) -> bool:
        return bool(self.prosecutor_facts().strip())

    # --------------------------------------------------- v56: обстоятельства

    #: Блоки вкладки «Обстоятельства» — это ВХОД для ИИ, а не текст документа.
    FACTS_KEYS = ("pre_step_observations", "facts_video", "facts_for",
                  "facts_against", "proposal", "own_decision")

    def own_facts(self) -> dict:
        """Только то, что в блоках написал человек (v56).

        Значение блока минус то, что в него ранее записал ИИ. Если
        пользователь ничего не правил — блок считается «не своим» и в заявку
        не попадает: ИИ не должен получать обратно собственный пересказ.
        """
        out = {}
        for key in self.FACTS_KEYS:
            current = _clean(getattr(self, key, ""))
            if not current:
                continue
            written = _clean((self.ai_facts or {}).get(key, ""))
            if written:
                if current == written:
                    continue              # ровно текст ИИ — это не правка
                rest = current.replace(written, " ").strip(" \n\t;,.—")
                current = _clean(rest)
                if not current:
                    continue
            out[key] = current
        return out

    def own_facts_text(self) -> str:
        """«Обстоятельства» прокурора для заявки — только правки человека."""
        return self._facts_text(self.own_facts())

    def remember_ai_facts(self, values: dict) -> None:
        """Запоминает, что в блоки записал ИИ (v56)."""
        self.ai_facts = {str(key): _clean(value)
                         for key, value in (values or {}).items() if _clean(value)}

    def clear_facts(self) -> None:
        """Очищает блоки обстоятельств и память о тексте ИИ (v56)."""
        for key in self.FACTS_KEYS:
            setattr(self, key, "")
        self.ai_facts = {}

    # ------------------------------------------------------------------ этапы

    def plan(self) -> list:
        """Запланированная цепочка этапов (v43).

        Порядок устойчив: сначала минимальная цепочка «принятие → санкция»
        (этапы 1 и 2), затем дополнительные этапы в том порядке, в каком их
        добавил прокурор. Иначе добавленная «повторная проверка» вставала
        между ними и меняла номера уже существующих этапов — а номера входят
        в имена PNG-файлов (v43).
        """
        added = [stage.get("kind") for stage in self.stages if stage.get("kind")]
        kinds = list(DEFAULT_STAGE_PLAN)
        for kind in added:
            if kind not in kinds:
                kinds.append(kind)
        return kinds

    def next_stage(self) -> dict:
        """Следующий невыполненный этап: {kind, index} (или пустой словарь)."""
        done = [stage for stage in self.stages if stage.get("done")]
        planned = self.plan()
        for kind in planned:
            if kind == STAGE_MEASURE and not self.accepted():
                # Санкцию не выносим, пока обращение не принято.
                return {}
            if kind not in [stage.get("kind") for stage in done]:
                return {"kind": kind, "index": len(self.stages) + 1}
        return {}

    def intake_checked(self) -> bool:
        """«Проверка ИИ» уже выполнена по этому обращению (v43).

        Замечание: «пока не сделана Проверка ИИ, кнопка Сформировать должна
        быть недоступна». Проверка считается выполненной, когда дело вышло из
        состояния «Новое» либо этап принятия уже отмечен.
        """
        if self.status != STATUS_NEW:
            return True
        stage = self.stage_by_kind(STAGE_INTAKE)
        return bool(stage.get("done") or stage.get("accepted"))

    def open_stage_kind(self) -> str:
        """Какой этап открывается по делу (v43).

        Приоритет — этап, с которым прокурор работал последним: после
        «Проверки ИИ» и «Сформировать» этап не должен меняться сам (замечание
        про «этап 1 превращался в этап 2»). Если выбора ещё не было — первый
        невыполненный этап цепочки.
        """
        if self.stage_kind and self.stage_kind in STAGE_META:
            return self.stage_kind
        next_stage = self.next_stage()
        if next_stage:
            return next_stage["kind"]
        done = [stage.get("kind") for stage in self.stages if stage.get("done")]
        for kind in self.plan():
            if kind not in done:
                return kind
        return self.plan()[0] if self.plan() else STAGE_INTAKE

    def stage_number(self, kind: str) -> int:
        """Номер этапа для файлов и папок (см. `stage_index_for`).

        v80 (`gov_modes`): в режиме постановления прокурора этапа решения по
        обращению нет, поэтому цепочка постановлений по существу нумеруется с
        единицы — «Этап 1.1», «Этап 1.2» (сдвиг на единицу вниз по пункту 4.1
        обратной связи). В режиме обращения нумерация прежняя.
        """
        index = stage_index_for(self.plan(), kind)
        if modes.is_decree(self.mode) \
                and _normalize_stage_kind(kind) == STAGE_MEASURE:
            return 1
        return index

    def case_mode(self) -> str:
        """Режим дела: «review» или «decree» (v80, пункт 4.1)."""
        return modes.normalize(getattr(self, "mode", ""))

    def add_stage(self, kind: str) -> None:
        """Добавляет этап в цепочку (если такого ещё нет)."""
        if kind not in STAGE_META:
            return
        if kind in [stage.get("kind") for stage in self.stages]:
            return
        self.stages.append({"kind": kind, "done": False, "doc_number": "",
                            "png": "", "when": "", "accepted": False})
        self.touch()

    def mark_stage(self, kind: str, doc_number: str = "", png: str = "",
                   accepted: bool = False) -> None:
        """Отмечает этап выполненным и запоминает артефакты."""
        for stage in self.stages:
            if stage.get("kind") == kind:
                stage.update({"done": True, "doc_number": doc_number,
                              "png": png, "when": datetime.now().strftime("%d.%m.%Y %H:%M"),
                              "accepted": accepted})
                self.touch()
                return
        self.stages.append({"kind": kind, "done": True, "doc_number": doc_number,
                            "png": png, "accepted": accepted,
                            "when": datetime.now().strftime("%d.%m.%Y %H:%M")})
        self.touch()

    def stage_by_kind(self, kind: str) -> dict:
        for stage in self.stages:
            if stage.get("kind") == kind:
                return stage
        return {}

    # -------------------------------------------------------------- состояние

    def apply_intake(self, result: dict, force_accept: bool = False) -> None:
        """Применяет результат проверки ИИ к состоянию дела (v42)."""
        result = result or {}
        state = result.get("state", "")
        if force_accept:
            # Прокурор не согласен с отказом ИИ: основание отказа сохраняем
            # (пригодится при разборе), но решение — за прокурором.
            self.status = STATUS_IN_PROGRESS
            ai_basis = _clean(result.get("basis", ""))
            self.intake_basis = (
                f"решение прокурора вопреки ответу ИИ ({ai_basis})"
                if ai_basis else "решение прокурора вопреки ответу ИИ")
            self.intake_answer = str(result.get("raw", "") or "")
            self.intake_doc_type = _clean(result.get("doc_type_raw", "")
                                          or result.get("doc_type", ""))
            self.set_recommendations(
                ogp_stages.split_recommendations(self.intake_answer))
            self.mark_stage(STAGE_INTAKE, accepted=True)
            self.touch()
            return
        status = result.get("status") or INTAKE_STATUS_MAP.get(state, "")
        if not status:
            return
        self.status = (STATUS_PRELIMINARY
                       if (modes.is_ib(self.case_mode())
                           and state == INTAKE_ACCEPTED)
                       else status)
        self.intake_basis = _clean(result.get("basis", ""))
        self.intake_answer = str(result.get("raw", "") or "")
        # v64: вид решения этапа 1 и рекомендации ИИ — из того же ответа.
        self.intake_doc_type = _clean(result.get("doc_type_raw", "")
                                      or result.get("doc_type", ""))
        self.set_recommendations(
            ogp_stages.split_recommendations(self.intake_answer))
        # v49: реквизиты обращения — из ключевых слов ответа ИИ, а не из
        # локального разбора текста обращения.
        self.apply_keywords(result.get("keywords") or {})
        if status == STATUS_IN_PROGRESS:
            self.mark_stage(STAGE_INTAKE, accepted=True)
        else:
            self.mark_stage(STAGE_INTAKE, accepted=False)
        self.touch()

    # ------------------------------------------------- v60: этап 1 и план шагов

    def set_outcome(self, outcome: str, *, manual_accept: bool = False) -> None:
        """Исход этапа 1 (v60): один из пяти, см. `ogp_chain.OUTCOMES`.

        Замечание пользователя: «1 этап (принятие/отклонение) — тут ИИ
        анализирует входящее обращение, от пользователя никакой уточняющей
        информации не поступает». Прокурор может принять решение вопреки ИИ —
        тогда исход всё равно записывается, но с пометкой в основании.
        """
        if outcome not in ogp_chain.OUTCOMES:
            return
        self.outcome = outcome
        if outcome == ogp_chain.OUTCOME_ACCEPT:
            # In IB appeal mode this is a workflow decision only. Route status
            # controls publication of formal documents, not navigation.
            self.status = (STATUS_PRELIMINARY
                           if modes.is_ib(self.case_mode()) and not manual_accept
                           else STATUS_IN_PROGRESS)
        elif outcome in (ogp_chain.OUTCOME_REFUSE, ogp_chain.OUTCOME_REDIRECT,
                         ogp_chain.OUTCOME_STOP):
            # Отказ, переадресация и прекращение закрывают дело по существу:
            # этапы 2 и 3 не наступают (ТЗ, п. 2.1).
            self.status = STATUS_REFUSED if outcome == ogp_chain.OUTCOME_REFUSE \
                else STATUS_CLOSED
        # «Оставить без движения» статус не меняет: обращение ещё живо, а на
        # первичное решение — принятие либо отказ — Устав ОГП даёт не более
        # 24 часов (v74: срок по статье 10.2 Устава, а не по «ч. 1 ст. 12
        # Регламента», которой в базе от 30.11.2026 нет; до принятия обращение
        # можно исправлять и дополнять). Реквизиты нормы в постановлении
        # называет ИИ — он читает базу из приложенного файла.
        self.touch()

    def apply_plan(self, steps: list) -> int:
        """План этапа 2 из ответа ИИ (v60). Возвращает число шагов.

        Уже выполненные шаги не теряются: при повторном ответе ИИ план
        ДОПОЛНЯЕТСЯ, а совпавшие по названию шаги сохраняют номер документа и
        PNG. Иначе повторная «Проверка ИИ» стирала бы сделанную работу.
        """
        done = {}
        for step in self.work_plan:
            if step.get("done"):
                done[_gov_title_key(step.get("title", ""))] = step
        plan = []
        deferred_as = False
        for raw in steps or []:
            title = modes.clean_document_title(_clean(raw.get("title", "")))
            if not title:
                continue
            kind = _clean(raw.get("kind", "")) or ogp_chain.step_kind_from_text(title)
            if _is_post_dossier_as_step(kind, title):
                deferred_as = True
                continue
            step = {
                "n": len(plan) + 1,
                "kind": kind,
                "title": title,
                "why": _clean(raw.get("why", "")),
                "done": False,
                "doc_number": "",
                "png": "",
                "when": "",
                "note": "",
                # v61: положительный/отрицательный итог ИИ по этому шагу.
                # Этап 3 открывается, только когда ВСЕ шаги дали
                # положительный ответ (замечание пользователя).
                "verdict": "",
            }
            previous = done.get(_gov_title_key(title))
            if previous:
                step.update({"done": True,
                             "doc_number": previous.get("doc_number", ""),
                             "png": previous.get("png", ""),
                             "when": previous.get("when", ""),
                             "note": previous.get("note", ""),
                             "verdict": previous.get("verdict", "")})
            plan.append(step)
        if plan or deferred_as:
            self.work_plan = plan
            if deferred_as:
                chain = self.active_chain()
                if chain:
                    chain["dossier_planned"] = True
                    chain["steps"] = [dict(step) for step in plan]
            if not self.work_step:
                self.work_step = self.next_work_step() or (1 if plan else 0)
            # v68: порядок пересобран — повод исчерпан (решение `smart`).
            self.work_adapt_pending = False
        decree_plan_titles(self)      # v87 (`title_without_appeal`)
        self.touch()
        return len(plan)

    def add_work_step(self, title: str, why: str = "") -> dict:
        """Прокурор добавляет свой шаг в цепочку (ТЗ: «вносить этапы самому»)."""
        title = modes.clean_document_title(_clean(title))
        if not title:
            return {}
        if modes.is_decree(getattr(self, "mode", "")):
            title = modes.decree_clean_title(title)   # v87
        step = {"n": len(self.work_plan) + 1,
                "kind": ogp_chain.step_kind_from_text(title),
                "title": title, "why": _clean(why), "done": False,
                "doc_number": "", "png": "", "when": "", "note": ""}
        self.work_plan.append(step)
        self.touch()
        return step

    def remove_work_step(self, number: int) -> bool:
        """Убирает шаг из активной цепочки (например, ходатайство IB)."""
        old_plan = [dict(step) for step in self.current_plan()]
        removed = next((step for step in old_plan
                        if int(step.get("n") or 0) == int(number)), None)
        if not removed:
            return False
        if modes.is_ib_appeal(self.case_mode()) and self._ib_is_petition_step(removed):
            self.ib_petition_step_removed = True
        rest = [step for step in old_plan
                if int(step.get("n") or 0) != int(number)]
        old_chain = self.active_chain() if self.work_chains else {}
        old_nodes = dict(old_chain.get("nodes") or {})
        by_title = {}
        for step in old_plan:
            node = old_nodes.get(f"2.{int(step.get('n') or 0)}") or {}
            if node:
                by_title[_gov_title_key(step.get("title", ""))] = node
        for index, step in enumerate(rest, start=1):
            step["n"] = index
        self.work_plan = rest
        if self.work_chains:
            old_chain["steps"] = [dict(step) for step in rest]
            old_chain["nodes"] = {
                f"2.{int(step['n'])}": by_title[_gov_title_key(step.get("title", ""))]
                for step in rest if _gov_title_key(step.get("title", "")) in by_title
            }
        if self.work_step > len(rest):
            self.work_step = len(rest)
        self.touch()
        return True

    def mark_work_step(self, number: int, doc_number: str = "", png: str = "",
                       note: str = "", verdict: str = "") -> None:
        """Завершить шаг, с документом или как формальное действие без него."""
        for step in self.work_plan:
            if step.get("n") == number:
                if step.get("mandatory_petition_response") and not _clean(doc_number):
                    raise ValueError("incoming petition requires a separately issued response")
                step.update({"done": True,
                             "doc_number": _clean(doc_number),
                             "png": png,
                             "note": _clean(note),
                             "verdict": _clean(verdict) or step.get("verdict", ""),
                             "when": datetime.now().strftime("%d.%m.%Y %H:%M")})
                if step.get("petition_id"):
                    petition = next((item for item in self.incoming_petitions
                                     if item.get("id") == step.get("petition_id")), None)
                    if petition is not None:
                        petition["status"] = "answered"
                        petition["response_document_number"] = _clean(doc_number)
                        petition["outcome"] = _clean(verdict)
                if self.work_chains:
                    active = self.active_chain()
                    for chain_step in active.get("steps") or []:
                        if int(chain_step.get("n") or 0) == int(number):
                            chain_step.update({"done": True,
                                               "doc_number": _clean(doc_number),
                                               "png": png,
                                               "note": _clean(note),
                                               "verdict": _clean(verdict) or chain_step.get("verdict", ""),
                                               "when": step["when"]})
                            break
                # Шаг выполнен — форма переходит к следующему невыполненному:
                # иначе «Сформировать» снова собирал бы уже вынесенное
                # постановление (замечание v60 о цепочке этапа 2).
                following = self.next_work_step()
                self.work_step = following or number
                self.touch()
                return

    def sync_work_state(self) -> dict:
        """v72: привести состояние дела в согласие с выполненными этапами.

        Дефект выгрузки «Постановление_72.7z» (`cases/1/case.json`): после
        прогона в деле остались `status="in_progress"`, `work_step=1` и
        `work_adapt_pending=true`, хотя постановления этапов 1, 2.1–2.3 и 3
        напечатаны, узлы помечены `done`, а цепочка целиком пройдена. Отсюда
        две беды: форма показывала «Этап 2.1» вместо пройденного шага, а
        живой повод пересборки держал заявку адаптации (`gov.plan.adapted`
        ×5 за один прогон).

        Правила синхронизации (консервативные — ничего не «доделывают» за
        прокурора):

        * `work_step` — первый непройденный шаг, а если таких нет — номер
          последнего выполненного (та же логика, что в `mark_work_step`);
        * `work_adapt_pending` снимается, когда остаток цепочки пуст
          (пересобирать нечего) и ни один узел не помечен «устарел»;
        * `status` меняется только если обращение уже закрыто кнопкой
          (`closed_at` заполнен), а состояние осталось «в процессе».

        Возвращает словарь изменённых полей `{поле: новое значение}` — его
        пишет в журнал клиент (`gov.state.synced`), чтобы правка состояния
        была видна в диагностике, а не происходила молча.
        """
        changed: dict = {}
        plan = self.current_plan()
        following = self.next_work_step()
        if plan:
            last_done = 0
            for step in plan:
                number = int(step.get("n") or 0)
                node = self.work_node(f"2.{number}") if self.work_chains else {}
                if (node or {}).get("done") or step.get("done"):
                    last_done = max(last_done, number)
            wanted = following or last_done or self.work_step
            if wanted and int(self.work_step or 0) != int(wanted):
                self.work_step = int(wanted)
                changed["work_step"] = self.work_step
        stale = any(bool((self.work_node(f"2.{int(step.get('n') or 0)}") or {})
                         .get("stale")) for step in plan)
        if bool(self.work_adapt_pending) and not following and not stale:
            self.work_adapt_pending = False
            changed["work_adapt_pending"] = False
        node3 = self.work_nodes.get("3") or {}
        if (self.status == STATUS_IN_PROGRESS and str(self.closed_at or "").strip()
                and bool(node3.get("done"))):
            self.status = STATUS_CLOSED
            changed["status"] = self.status
        if changed:
            self.touch()
        return changed

    def add_incoming_petition(self, *, text: str, petitioner: str = "",
                              attachments=None, received_at: str = "") -> dict:
        """Register a motion in an active appeal and append its mandatory answer step."""
        route_mode = self.case_mode()
        if route_mode not in (modes.MODE_REVIEW, modes.MODE_IB_REVIEW):
            raise ValueError("incoming motions are available only in Government/IB appeals")
        if self.status == STATUS_CLOSED or self.closed_at:
            raise ValueError("the appeal is already complete")
        body = str(text or "").strip()
        if not body:
            raise ValueError("incoming motion text is required")
        petition_id = uuid.uuid4().hex
        row = {
            "id": petition_id, "text": body,
            "petitioner": _clean(petitioner),
            "attachments": [str(item).strip() for item in (attachments or [])
                            if str(item).strip()],
            "received_at": _clean(received_at) or datetime.now().strftime("%d.%m.%Y %H:%M"),
            "status": "received", "response_document_number": "",
            "created_at": time.time(),
        }
        self.incoming_petitions.append(row)
        step = {"n": len(self.current_plan() or []) + 1,
                "kind": "request",
                "title": "Рассмотреть входящее ходатайство и дать отдельный ответ",
                "activity": "Подготовить обязательный ответ на входящее ходатайство",
                "why": "Ответить по существу; исход и форма определяются применимыми нормами.",
                "petition_id": petition_id,
                "mandatory_petition_response": True,
                "done": False, "doc_number": "", "png": "", "when": ""}
        if self.work_chains:
            chain = self.active_chain()
            chain_steps = [dict(item) for item in chain.get("steps") or []]
            step["n"] = len(chain_steps) + 1
            chain_steps.append(step)
            chain["steps"] = chain_steps
            self.work_plan = [dict(item) for item in chain_steps]
        else:
            self.work_plan = [dict(item) for item in (self.work_plan or [])]
            step["n"] = len(self.work_plan) + 1
            self.work_plan.append(step)
        self.work_step = int(step["n"])
        row["response_step"] = int(step["n"])
        self.touch()
        return dict(row)

    # ------------------------------------------------- v72: итоговое «Дело»

    def add_production_ref(self, production: dict) -> bool:
        """Link a separately stored production without merging its file history."""
        row = dict(production or {})
        production_id = _clean(row.get("production_id"))
        production_type = _clean(row.get("production_type"))
        production_number = _clean(row.get("production_number"))
        if not production_id or not production_type or not production_number:
            return False
        refs = [dict(item) for item in (self.production_refs or [])
                if isinstance(item, dict)]
        existing = next((item for item in refs
                         if _clean(item.get("production_id")) == production_id), None)
        is_new = existing is None
        if existing:
            existing.update(row)
        else:
            refs.append(row)
        self.production_refs = refs
        type_key = production_type.casefold()
        branch_name = ("административное" if type_key in {
            "administrative", "административное"} else "уголовное")
        plan = [dict(item) for item in self.current_plan()]
        proposed = next((item for item in plan
                         if item.get("kind") == "production_branch"
                         and not item.get("production_id")
                         and str(item.get("production_type") or "").casefold()
                             in {type_key, ""}), None)
        if is_new or proposed is not None:
            if proposed is not None:
                proposed.update({"production_id": production_id,
                                 "production_type": production_type,
                                 "production_number": production_number,
                                 "activity": f"Продолжить связанное {branch_name} "
                                             f"производство {production_number}"})
                selected_step = proposed
                plan = [dict(item) for item in plan]
            else:
                selected_step = {
                    "n": len(plan) + 1,
                    "kind": "production_branch",
                    "title": f"Отдельное {branch_name} производство",
                    "activity": f"Продолжить связанное {branch_name} производство "
                                f"{production_number}",
                    "why": "Самостоятельная ветвь связана с исходным документом; "
                           "её история и DJA-нумеруются отдельно.",
                    "production_id": production_id,
                    "production_type": production_type,
                    "production_number": production_number,
                    "done": False, "doc_number": "", "png": "", "when": "",
                }
                plan.append(selected_step)
            if self.work_chains:
                chain = self.active_chain()
                chain["steps"] = [dict(item) for item in plan]
                self.work_plan = [dict(item) for item in plan]
            else:
                self.work_plan = [dict(item) for item in plan]
            self.work_step = int(selected_step.get("n") or len(plan))
        self.touch()
        return True

    def production_reference(self, production_id: str = "") -> dict:
        """Resolve an explicitly selected branch, or a sole unambiguous link."""
        refs = [dict(item) for item in (self.production_refs or [])
                if isinstance(item, dict)]
        selected = _clean(production_id or (self.dossier or {}).get("production_id"))
        if selected:
            return next((row for row in refs
                         if _clean(row.get("production_id")) == selected), {})
        return refs[0] if len(refs) == 1 else {}

    def set_dossier(self, **values) -> dict:
        """Записать состояние итогового дела (заявка, ответ, PNG, HTML).

        `set_work_node` ОБЪЕДИНЯЕТ словарь — здесь то же правило: поля
        дописываются по мере готовности (`request` → `answer` → `png`/`html`),
        а не затираются целиком.
        """
        row = dict(self.dossier or {})
        for key, value in (values or {}).items():
            if value is None:
                continue
            row[key] = value
        self.dossier = row
        self.touch()
        return row

    def as_authority_preflight(self) -> dict:
        """Return a validated, explicit operator check for one AS action."""
        row = dict((self.dossier or {}).get("as_authority_check") or {})
        role = _clean(row.get("role"))
        authorized = row.get("authorized")
        recipient = _clean(row.get("recipient"))
        if not role or not isinstance(authorized, bool):
            return {}
        if not authorized and not recipient:
            return {}
        return {"role": role, "authorized": authorized,
                "recipient": recipient,
                "confirmed_at": _clean(row.get("confirmed_at"))}

    def record_as_authority_preflight(self, role: str, authorized: bool,
                                      recipient: str = "") -> bool:
        """Persist the user's role/power decision before sending any AS act."""
        role = _clean(role)
        recipient = _clean(recipient)
        if not role or not isinstance(authorized, bool):
            return False
        if not authorized and not recipient:
            return False
        self.set_dossier(as_authority_check={
            "role": role,
            "authorized": authorized,
            "recipient": recipient if not authorized else "",
            "confirmed_at": datetime.now().isoformat(timespec="seconds"),
        })
        return True

    def dossier_number(self) -> str:
        """Номер делопроизводства итогового дела (`DJA-16112026DG-01`)."""
        return str((self.dossier or {}).get("number", "") or "")

    def reserved_dossier_number(self) -> str:
        """Номер делопроизводства, НАЗНАЧЕННЫЙ делу заранее (v91).

        Решение пользователя `dja_number_registry`: свободный порядковый
        номер хранится и записывается в файлы. Номер назначается один раз —
        когда заявка итогового шага только готовится, — и с этой минуты он
        печатается во всех заявках этого шага (документ и раунды уточнения)
        и лежит в реестре `postanovleniya/dossier_numbers.json`. ИИ больше не
        спрашивает его у прокурора: в выгрузке «Постановление_91.7z» вопросы
        «Какой номер делопроизводства присваивается итоговому уголовному
        делу…» и «Какой точный регистрационный номер…» шли в раундах 3-2 и
        3-3, а прокурор отвечал «-01» и «Присвоить номер делопроизводства
        DJA-11122026MN-01».
        """
        row = self.dossier or {}
        return str(row.get("number", "") or row.get("reserved", "") or "")

    def dossier_printed(self) -> bool:
        """Дело напечатано: PNG собран и страница HTML лежит рядом."""
        row = self.dossier or {}
        return bool(str(row.get("html", "") or "").strip())

    def dossier_last_node(self) -> dict:
        """Последний выполненный документ общей цепочки (v106).

        Для новых цепочек завершение обращения — обычный шаг плана; его узел
        имеет приоритет над прежним служебным узлом «3». Старые дела без такого
        шага продолжают читать уже сохранённый узел «3».
        """
        plan = self.current_plan()
        planned_close = any(str(step.get("kind", "")) == "audp"
                            for step in plan)
        node3 = self.work_nodes.get("3") or {}
        if (not planned_close and node3.get("done") and not node3.get("stale")
                and str(node3.get("answer", "") or "").strip()):
            return node3
        last: dict = {}
        for step in plan:
            number = int(step.get("n") or 0)
            if not number:
                continue
            node = self.work_node(f"2.{number}") or {}
            if (node.get("done") and not node.get("stale")
                    and str(node.get("answer", "") or "").strip()):
                last = node
        if not plan:
            chain = self.active_chain()
            first = self.work_nodes.get("1") or {}
            if (chain.get("dossier_planned") and first.get("done")
                    and not first.get("stale")
                    and str(first.get("answer", "") or "").strip()):
                return first
        return last

    def dossier_due(self) -> bool:
        """Пора формировать «Дело» после завершения всех действий цепочки.

        В новых делах действует порядок v106: каждый шаг плана должен иметь
        действующий ответ и быть отмечен выполненным; «Дело» не открывается
        после случайно завершённого раннего шага. Старые дела с отдельным
        узлом «3» остаются читаемыми.
        """
        if str((self.dossier or {}).get("need", "") or "").strip() == "no":
            return False
        if self.dossier_printed():
            return False
        plan = self.current_plan()
        if plan:
            for step in plan:
                number = int(step.get("n") or 0)
                node = self.work_node(f"2.{number}") if number else {}
                if (not node or not node.get("done") or node.get("stale")
                        or not str(node.get("answer", "") or "").strip()):
                    return False
        return bool(self.dossier_last_node())

    def apply_as_decision(self, need: str, answer: str = "") -> bool:
        """Persist one AS decision and append its document step without drafting it."""
        value = str(need or "").strip().casefold()
        row = dict(self.dossier or {})
        if (value not in {"yes", "no"} or row.get("as_decision") == "done"
                or not self.as_after_html or not self.dossier_printed()):
            return False
        self.set_dossier(as_need=value, as_decision="done",
                         as_decision_answer=str(answer or ""))
        if value == "yes":
            self.ensure_as_step()
        return True

    def ensure_as_step(self) -> int:
        """Append the optional AS warrant after the HTML dossier, only for new cases."""
        if not self.as_after_html or not self.dossier_printed():
            return 0
        if str((self.dossier or {}).get("as_need", "") or "") != "yes":
            return 0
        chain = self.active_chain()
        if not chain and not self.work_chains:
            chain = {"steps": self.work_plan or [], "nodes": self.work_nodes}
        steps = list(chain.get("steps") or [])
        existing = next((step for step in steps
                         if str(step.get("kind", "")) == "as"), None)
        if existing:
            old_number = int(existing.get("n") or 0)
            existing_node = (self.work_node(f"2.{old_number}")
                             if old_number else {})
            # A legacy/adaptive plan may have placed AS before the final
            # dossier. Once the explicit post-HTML gate says it is required,
            # move an unfinished AS to the terminal position without losing
            # its node answers or creating skipped ordinals.
            if (old_number and old_number < len(steps)
                    and not existing.get("done")
                    and not (existing_node or {}).get("done")):
                node_by_title = {}
                for old_step in steps:
                    number = int(old_step.get("n") or 0)
                    node = (chain.get("nodes") or {}).get(f"2.{number}") or {}
                    if node:
                        node_by_title[_gov_title_key(old_step.get("title", ""))] = dict(node)
                moved = [dict(row) for row in steps if row is not existing
                         and int(row.get("n") or 0) != old_number]
                moved.append(dict(existing))
                for index, row in enumerate(moved, start=1):
                    row["n"] = index
                chain["steps"] = moved
                chain["nodes"] = {
                    f"2.{row['n']}": node_by_title[_gov_title_key(row.get("title", ""))]
                    for row in moved
                    if _gov_title_key(row.get("title", "")) in node_by_title
                }
                self.work_plan = [dict(row) for row in moved]
                self.work_step = len(moved)
                self.touch()
                return len(moved)
            return old_number
        number = len(steps) + 1
        step = {"n": number, "kind": "as", "title": "Ордер AS",
                "activity": "Подготовка и авторизация ордера AS",
                "why": "Уголовная ветка подтверждена; ордер оформляется после HTML-дела."}
        steps.append(step)
        chain["steps"] = steps
        chain.setdefault("nodes", {})
        self.work_plan = [dict(row) for row in steps]
        self.work_step = number
        self.touch()
        return number

    def dossier_retry_allowed(self) -> bool:
        """Повтор заявки дела ещё не исчерпан (один автоповтор, как у плана)."""
        return int((self.dossier or {}).get("retry") or 0) < 1

    def dossier_clarify_allowed(self) -> bool:
        """«Дело-уточнение» ещё не запрашивалось по этому делу (v80).

        Решение `auto_node_same_number`: уточнение — автоматический узел при
        нехватке разделов или прямых ссылок, номер дела тот же. Ровно один
        автозапрос на дело, чтобы не петлять на неполных материалах.
        """
        return int((self.dossier or {}).get("clarify") or 0) < 1

    def add_dossier_history(self, row: dict) -> list:
        """Журнал сборок дела: номер, дата, PNG, HTML (для `-01`, `-02`, …)."""
        prepared = {key: str((row or {}).get(key, "") or "")
                    for key in ("number", "when", "png", "html")}
        history = [item for item in (self.dossier_history or [])
                   if isinstance(item, dict)
                   and item.get("number") != prepared.get("number")]
        history.append(prepared)
        self.dossier_history = history
        self.touch()
        return history

    def current_plan(self) -> list:
        """Шаги активного варианта цепочки (v63).

        `work_plan` — копия шагов активного варианта. Копия нужна старому коду,
        но легко «отстаёт»: `apply_chains()` сохранил три варианта и выставил
        `work_letter`, а `work_plan` остался прежним. Тогда `next_work_step()`
        искал шаг в чужом плане и возвращал 0 — форма рисовала «этап 3» раньше
        времени. Здесь единственный источник истины — активный вариант.
        """
        chain = self.active_chain() if self.work_chains else {}
        steps = list(chain.get("steps") or [])
        if steps:
            return steps
        return list(self.work_plan or [])

    def next_work_step(self) -> int:
        """Номер первого невыполненного шага этапа 2 (0 — все сделаны).

        v62: шаг считается пройденным, только когда ИИ ответил по нему и поле
        1 не менялось после ответа — иначе прокурор обязан прогнать подэтап
        снова.
        """
        for step in self.current_plan():
            number = int(step.get("n") or 0)
            node = self.work_node(f"2.{number}") if self.work_chains else {}
            if node:
                if (modes.is_ib_appeal(self.case_mode())
                        and not ogp_stages.step_requires_document(step)
                        and step.get("done")):
                    continue
                if not str(node.get("answer", "") or "").strip() or node.get("stale"):
                    return number
                continue
            if not step.get("done"):
                return number
        return 0

    def work_done(self) -> bool:
        return bool(self.work_plan) and not self.next_work_step()

    def current_work_step(self) -> dict:
        """Шаг этапа 2, с которым работает прокурор (пусто — цепочки нет)."""
        for step in self.work_plan:
            if step.get("n") == self.work_step:
                return step
        number = self.next_work_step()
        for step in self.work_plan:
            if step.get("n") == number:
                return step
        return {}

    def etap3_ready(self) -> bool:
        """Этап 3: принятие + все шаги этапа 2 пройдены (ТЗ, п. 2.1).

        v61: замечание пользователя — «как только все подэтапы этапа 2
        пройдены и все сделали, ИИ дал положительный ответ, то мы уже можем
        закрывать обращение и переходить к этапу 3». Поэтому одного «шаг
        выполнен» мало: нужен положительный итог ИИ по каждому шагу.
        """
        if self.outcome != ogp_chain.OUTCOME_ACCEPT:
            return False
        if not self.work_done():
            return False
        return ogp_flow.all_steps_positive(self)

    def etaps_summary(self) -> list:
        """Короткая строка состояния цепочки для формы и списка обращений."""
        if not self.outcome:
            return ["этап 1: не решён"]
        rows = [f"этап 1: {ogp_chain.outcome_label(self.outcome).lower()}"]
        if self.outcome != ogp_chain.OUTCOME_ACCEPT:
            rows.append("этап 2 и 3: не наступают")
            return rows
        total = len(self.work_plan)
        if not total:
            rows.append("этап 2: план не получен")
            return rows
        done = sum(1 for step in self.work_plan if step.get("done"))
        rows.append(f"этап 2: шагов {done} из {total}")
        if self.etap3_ready():
            rows.append("этап 3: можно выносить итог")
        return rows

    def apply_keywords(self, keywords: dict) -> None:
        """Сохраняет реквизиты обращения, присланные ИИ (v49).

        Новые значения дополняют уже известные: повторная «Проверка ИИ» может
        уточнить заявителя или нарушителя, но не должна обнулять реквизиты,
        которые ИИ подтвердил в прошлый раз.
        """
        cleaned = {}
        for key, value in dict(keywords or {}).items():
            text = _clean(value)
            if text:
                cleaned[str(key)] = text
        if not cleaned:
            return
        stored = dict(getattr(self, "intake_fields", {}) or {})
        stored.update(cleaned)
        self.intake_fields = stored
        self.touch()

    def keyword(self, key: str) -> str:
        """Реквизит обращения из ответа ИИ (пусто — ИИ его не назвал)."""
        return _clean((getattr(self, "intake_fields", {}) or {}).get(key, ""))

    def set_stage_kind(self, kind: str) -> None:
        """Запоминает этап, выбранный прокурором (v43)."""
        if kind in STAGE_META:
            self.stage_kind = kind
            self.touch()

    def set_status(self, status: str) -> None:
        if status in CASE_STATUS_LABELS:
            self.status = status
            self.touch()

    def close_work(self, reason: str = "", when: str = "") -> bool:
        """Закрывает обращение как отработанное (v63).

        Пользователь: «по нажатию обращение закрывается и помечается как
        отработанное». Отличие от `STATUS_REFUSED`: это не отказ в принятии, а
        нормальное завершение работы по делу — этап 3 выполнен. Документы,
        PNG и ответы ИИ остаются в деле; меняется только состояние.
        """
        self.status = STATUS_CLOSED
        self.closed_at = str(when or "")
        self.close_reason = _clean(reason)
        node3 = self.work_node("3") if callable(getattr(self, "work_node", None)) else {}
        if node3:
            self.set_work_node("3", done=True)
        self.touch()
        return True

    def set_recommendations(self, rows) -> None:
        """Рекомендации ИИ прокурору (блок «РЕКОМЕНДАЦИИ» ответа этапа 1)."""
        prepared = []
        for row in rows or []:
            if isinstance(row, dict):
                text = _clean(row.get("text", ""))
                if text:
                    prepared.append({"n": len(prepared) + 1, "text": text})
            elif _clean(row):
                prepared.append({"n": len(prepared) + 1, "text": _clean(row)})
        self.recommendations = prepared
        self.touch()

    def is_used(self) -> bool:
        """Есть ли в деле содержание (v67, п.1 обратной связи 66v).

        Решение пользователя `no_save_until_used`: «дело пишется на диск только
        когда появился текст обращения или ушла первая заявка; „Новое
        обращение“ и открытие формы дают чистую форму БЕЗ записи».

        Пустым («фантомным») считается дело, у которого нет ни текста
        обращения, ни номера обращения с форума, ни узлов/цепочек/плана, ни
        выданного номера постановления, ни ответа ИИ и ни решения по обращению.
        В выгрузке «Постановление_66v.7z» такими были дела 1, 3 и 4
        (`appeal_raw=""`, `work_plan=[]`, `status="new"`): они заняли общие
        номера 0001/0003/0004, и настоящее обращение стало №2 с `doc_base=0002`
        вместо `0001`.
        """
        if str(self.appeal_raw or "").strip():
            return True
        if str(getattr(self, "appeal_number", "") or "").strip():
            return True
        if str(getattr(self, "intake_answer", "") or "").strip():
            return True
        if str(getattr(self, "outcome", "") or "").strip():
            return True
        for name in ("work_nodes", "work_chains", "work_plan", "doc_index",
                     "ai_facts"):
            if getattr(self, name, None):
                return True
        if str(getattr(self, "doc_base", "") or "").strip() and \
                str(getattr(self, "status", "") or "") != STATUS_NEW:
            return True
        return False

    def touch(self) -> None:
        self.updated_at = time.time()

    def human_updated(self) -> str:
        return datetime.fromtimestamp(self.updated_at or time.time()).strftime(
            "%d.%m.%Y %H:%M")

    # ---------------------------------------------------------------- сериализация

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict | None) -> "GovCase":
        data = data or {}
        allowed = {name for name in cls().__dict__}
        kwargs = {key: value for key, value in data.items() if key in allowed}
        case = cls(**kwargs)
        case.production_refs = [dict(row) for row in (data.get("production_refs") or [])
                                if isinstance(row, dict)]
        case.incoming_petitions = [dict(row) for row in
                                   (data.get("incoming_petitions") or [])
                                   if isinstance(row, dict)]
        case.stages = [dict(stage) for stage in (data.get("stages") or [])
                       if isinstance(stage, dict)]
        # v49: реквизиты из ответа ИИ читаются как словарь (старые case.json
        # этого поля не имеют — тогда он просто пустой).
        fields = data.get("intake_fields")
        case.intake_fields = dict(fields) if isinstance(fields, dict) else {}
        # v56: что в блоках «Обстоятельства» записал ИИ (старые дела этого
        # поля не имеют — тогда считается, что ИИ туда ничего не писал).
        ai_facts = data.get("ai_facts")
        case.ai_facts = dict(ai_facts) if isinstance(ai_facts, dict) else {}
        # v86 (п.2, решение `migrate_to_memory`): поля `direction` больше нет —
        # раунд «Направление дела» отменён. Ответы прокурора из старых
        # `case.json` переносятся в память дела служебными строками и больше
        # не читаются: адресат ищется в текстах памяти (правило v81).
        links = data.get("dossier_links")
        case.dossier_links = dict(links) if isinstance(links, dict) else {}
        direction = data.get("direction")
        case.migrated_answers = []
        if isinstance(direction, dict) and direction:
            case.migrated_answers = _migrated_direction_lines(direction)
            try:
                case.remember_prosecutor_answers()
            except Exception:
                case.migrated_answers = []
        # v66: зафиксированные индексы этапов (старые дела поля не имеют —
        # для них действует прежняя нумерация).
        index = data.get("doc_index")
        case.doc_index = {str(key): int(value)
                          for key, value in dict(index).items()
                          if str(key) and str(value or "").strip().isdigit()} \
            if isinstance(index, dict) else {}
        # v64: рекомендации ИИ (список словарей) — как `work_plan`.
        reco = data.get("recommendations")
        case.recommendations = [dict(row) for row in reco if isinstance(row, dict)] \
            if isinstance(reco, list) else []
        # v60: цепочка этапов и исход этапа 1. Старые дела (v59 и раньше)
        # этих полей не имеют: исход восстанавливается из статуса.
        plan = data.get("work_plan")
        case.work_plan = [dict(step) for step in plan if isinstance(step, dict)] \
            if isinstance(plan, list) else []
        # v62: варианты цепочки, узлы и ручной порядок.
        chains = data.get("work_chains")
        case.work_chains = []
        for chain in chains if isinstance(chains, list) else []:
            if not isinstance(chain, dict):
                continue
            prepared = dict(chain)
            prepared["steps"] = [dict(step) for step in chain.get("steps") or []
                                 if isinstance(step, dict)]
            nodes = chain.get("nodes")
            prepared["nodes"] = {str(k): dict(v) for k, v in nodes.items()
                                 if isinstance(v, dict)} \
                if isinstance(nodes, dict) else {}
            case.work_chains.append(prepared)
        nodes = data.get("work_nodes")
        case.work_nodes = {str(k): dict(v) for k, v in nodes.items()
                           if isinstance(v, dict)} \
            if isinstance(nodes, dict) else {}
        order = data.get("work_custom_order")
        case.work_custom_order = [str(item) for item in order] \
            if isinstance(order, list) else []
        # v68: признаки адаптивного дела. Старые `case.json` этих полей не
        # имеют — дело живёт по правилам v67 (решение пользователя `new_only`):
        # ни адаптивного варианта цепочки, ни раундов уточнения.
        case.adaptive = bool(data.get("adaptive"))
        case.work_adapt_pending = bool(data.get("work_adapt_pending"))
        # Старое дело (v60–v61): одного плана достаточно — он становится
        # единственным вариантом «A», а его шаги переносятся в узлы.
        if not case.work_chains and case.work_plan:
            legacy_nodes = {}
            for step in case.work_plan:
                number = int(step.get("n") or 0)
                if not number:
                    continue
                legacy_nodes[f"2.{number}"] = {
                    "input": str(step.get("note", "") or ""),
                    "answer": "",
                    "stale": False,
                    "done": bool(step.get("done")),
                    "png": str(step.get("png", "") or ""),
                    "doc_number": str(step.get("doc_number", "") or ""),
                    "when": str(step.get("when", "") or ""),
                    "verdict": str(step.get("verdict", "") or ""),
                }
            case.work_chains = [{"letter": "A", "title": "порядок от ИИ",
                                 "why": "",
                                 "steps": [dict(step) for step in case.work_plan],
                                 "nodes": legacy_nodes}]
            case.work_letter = "A"
        if case.work_chains:
            if case.work_letter not in [str(c.get("letter", ""))
                                        for c in case.work_chains]:
                case.work_letter = str(case.work_chains[0].get("letter", "A"))
        if not case.outcome:
            if case.status == STATUS_IN_PROGRESS:
                case.outcome = ogp_chain.OUTCOME_ACCEPT
            elif case.status == STATUS_REFUSED:
                case.outcome = ogp_chain.OUTCOME_REFUSE
        return case

    def label(self) -> str:
        """Строка списка: «№1 · Lordik Claw · В процессе»."""
        applicant = parse_applicant(self.appeal_raw)
        parts = [f"№{self.number or '—'}"]
        if applicant:
            parts.append(applicant)
        parts.append(self.status_label())
        return " · ".join(parts)


#: Подписи этапов для стартового окна: «✓ этап 1 принятие».
def stage_progress(case: "GovCase") -> str:
    """Сколько этапов пройдено и какой следующий (v43)."""
    done = [stage for stage in case.stages if stage.get("done")]
    total = len(case.plan())
    if not case.intake_checked():
        return "проверка ИИ не выполнена"
    if getattr(case, "outcome", "") and case.outcome != ogp_chain.OUTCOME_ACCEPT:
        return f"этап 1: {ogp_chain.outcome_label(case.outcome).lower()}"
    if getattr(case, "work_plan", None):
        total_steps = len(case.work_plan)
        done_steps = sum(1 for step in case.work_plan if step.get("done"))
        if done_steps < total_steps:
            return f"этап 2: шагов {done_steps} из {total_steps}"
    if len(done) >= total:
        return f"этапов {len(done)} из {total} — дело завершено"
    return (f"этапов {len(done)} из {total}, следующий — "
            f"{stage_title(case.open_stage_kind()).split('.')[0].strip()}")


def intake_summary(case: "GovCase") -> str:
    """Реквизиты обращения, названные ИИ: «заявитель X 34074; нарушитель Y».

    v67 (п.5 обратной связи 66v): в «Документы → Обращения» строка «№2
    заявитель не распознан» не обновлялась после «Этапа 1», хотя форма уже
    показывала «Реквизиты из ответа ИИ: заявитель Lorenzo Shroud 34074; …»
    (выгрузка «Постановление_66v.7z», `intake_fields` дела 2). Список брал
    заявителя из ТЕКСТА обращения, а ответ ИИ игнорировал. Формат тот же, что
    в форме (`_keyword_summary`), чтобы прокурор видел одни и те же слова.
    """
    fields = dict(getattr(case, "intake_fields", {}) or {})
    parts = []
    applicant = _clean(fields.get("applicant_name", ""))
    if applicant:
        ident = _clean(fields.get("applicant_id", ""))
        parts.append((f"заявитель {applicant} {ident}" if ident
                      else f"заявитель {applicant}"))
    subject = _clean(fields.get("subject_name", ""))
    if subject:
        department = _clean(fields.get("subject_department", ""))
        parts.append((f"нарушитель {subject} ({department})" if department
                      else f"нарушитель {subject}"))
    when = _clean(fields.get("event_date", "")) or _clean(fields.get("appeal_date", ""))
    if when:
        parts.append(f"событие {when}")
    return "; ".join(parts)


def case_row(case: "GovCase") -> dict:
    """Одна строка стартового окна «Обращения» (v43).

    Возвращает данные, а не виджеты: список обращений проверяется тестами, а
    форма только показывает готовые поля.

    v67 (п.5): заявитель и нарушитель берутся из полей ответа ИИ
    (`intake_fields`), а текст обращения — запасной вариант, пока «Этап 1» не
    выполнен. Раньше список всегда показывал «заявитель не распознан», если
    `parse_applicant` не нашёл имени в тексте обращения.
    """
    applicant = case.keyword("applicant_name") or parse_applicant(case.appeal_raw)
    subject = case.keyword("subject_name")
    requisites = intake_summary(case)
    number = f"№{case.number or '—'}"
    forum = f" (с форума {case.appeal_number})" if case.appeal_number else ""
    # v87 (`against_row`, решение пользователя): в надзорном режиме обращения
    # нет, поэтому «заявитель не распознан» в списке «Документ → Постановление
    # Прокурора» — артефакт. Строка говорит, В ОТНОШЕНИИ КОГО дело: лицо и его
    # номер берём из полей ответа ИИ; пока ИИ лицо не назвал — «в отношении
    # кого — не установлено».
    if modes.is_decree(getattr(case, "mode", "")):
        fields = dict(getattr(case, "intake_fields", {}) or {})
        who = _clean(fields.get("subject_name", "")) or subject
        dept = _clean(fields.get("subject_department", ""))
        ident = _clean(fields.get("subject_id", ""))
        tail = ", ".join(x for x in (dept, f"ОПЗ № {ident}" if ident else "")
                         if x)
        whom = f"{who} ({tail})" if who and tail else (who or "")
        title = (f"{number} · в отношении {whom}" if whom
                 else f"{number} · в отношении кого — не установлено")
        closed = bool(getattr(case, "closed_at", ""))
        return {
            "number": case.number,
            "title": title,
            "closed_at": getattr(case, "closed_at", ""),
            "closed": closed,
            "status": (f"{case.status_label()} · отработано {case.closed_at}"
                       if closed else case.status_label()),
            "status_key": case.status,
            "color": case.status_color(),
            "progress": stage_progress(case),
            "updated": case.human_updated(),
            "appeal_raw": case.appeal_raw,
            "applicant": applicant,
            "subject": subject,
            "requisites": requisites,
        }
    title = f"{number}{forum} · {applicant or 'заявитель не распознан'}"
    if subject and subject not in title:
        title = f"{title} · нарушитель {subject}"
    closed = bool(getattr(case, "closed_at", ""))
    return {
        "number": case.number,
        "title": title,
        "closed_at": getattr(case, "closed_at", ""),
        "closed": closed,
        "status": (f"{case.status_label()} · отработано {case.closed_at}"
                   if closed else case.status_label()),
        "status_key": case.status,
        "color": case.status_color(),
        "progress": stage_progress(case),
        "updated": case.human_updated(),
        "appeal_raw": case.appeal_raw,
        # v67 (п.5): реквизиты из ответа ИИ — отдельная строка списка.
        "applicant": applicant,
        "subject": subject,
        "requisites": requisites,
    }


def decree_plan_titles(case: "GovCase") -> None:
    """v87 (`title_without_appeal`): шаги цепочки надзорного режима хранятся
    без слова «обращение» — имена приходят от ИИ из общего промта и иначе
    печатаются в заголовках постановлений («О возбуждении уголовного дела по
    обращению» при том, что обращения в надзорном режиме нет)."""
    if not modes.is_decree(getattr(case, "mode", "")):
        return
    for step in case.work_plan or []:
        title = modes.decree_clean_title(step.get("title", ""))
        if title:
            step["title"] = title
    for chain in case.work_chains or []:
        for step in chain.get("steps") or []:
            title = modes.decree_clean_title(step.get("title", ""))
            if title:
                step["title"] = title


def case_rows(store) -> list:
    """Все дела для стартового окна, свежие сверху (v43)."""
    return [case_row(case) for case in store.items()]


def _clean(text) -> str:
    return " ".join(str(text or "").split())


def _extract_evidence_block(text: str) -> tuple[str, list[dict], str]:
    """Separate a machine-readable fact/status/source block from AI prose."""
    value = str(text or "").replace("\r\n", "\n")
    start = value.find(EVIDENCE_BLOCK_START)
    if start < 0:
        return value, [], ""
    end = value.find(EVIDENCE_BLOCK_END, start + len(EVIDENCE_BLOCK_START))
    if end < 0:
        return value[:start].rstrip(), [], "evidence_block_end_missing"
    payload_text = value[start + len(EVIDENCE_BLOCK_START):end].strip()
    remainder = value[end + len(EVIDENCE_BLOCK_END):]
    cleaned = (value[:start] + "\n" + remainder).strip()
    try:
        payload = json.loads(payload_text)
    except (TypeError, ValueError):
        return cleaned, [], "evidence_block_invalid_json"
    if not isinstance(payload, list):
        return cleaned, [], "evidence_block_must_be_array"
    rows = []
    for raw in payload:
        if not isinstance(raw, dict):
            return cleaned, [], "evidence_fact_must_be_object"
        fact = {"key": _clean(raw.get("key") or raw.get("fact")),
                "value": _clean(raw.get("value") or raw.get("fact")),
                "status": _clean(raw.get("status")).casefold(),
                "source": _clean(raw.get("source") or raw.get("source_ref"))}
        if not fact["key"] or not fact["value"] or fact["status"] not in EVIDENCE_STATUSES:
            return cleaned, [], "evidence_fact_fields_invalid"
        if fact["status"] == "confirmed" and not fact["source"]:
            return cleaned, [], "confirmed_fact_source_missing"
        rows.append(fact)
    return cleaned, rows, ""


def _key(text) -> str:
    return _clean(text).lower().strip(" .:;")


def _gov_title_key(text) -> str:
    """Comparison key for Government titles across prefixed legacy records."""
    return _key(modes.clean_document_title(text))


def _production_type_from_title(text) -> str:
    title = str(text or "").casefold()
    if "производств" not in title:
        return ""
    if "административ" in title:
        return "administrative"
    if "уголовн" in title:
        return "criminal"
    return ""


def _is_post_dossier_as_step(kind: str, title: str) -> bool:
    """AS is a post-dossier action, not a step that can block case completion."""
    normalized = re.sub(r"[^a-zа-яё0-9]+", " ",
                        f"{kind or ''} {title or ''}".casefold()).strip()
    if re.search(r"\b(as|арест|arrest and search)\b", normalized):
        return (str(kind or "").casefold() == "as"
                or "арест и обыск" in normalized
                or "arrest and search" in normalized
                or bool(re.search(r"\b(?:ордер|запрос|авторизац)\b.*\bas\b", normalized)))
    return str(kind or "").casefold() == "as"


def criminal_case_initiated(case: "GovCase") -> bool:
    """Only an issued start document in a linked criminal branch proves initiation."""
    if case is None:
        return False
    refs = [dict(row) for row in (getattr(case, "production_refs", []) or [])
            if isinstance(row, dict)
            and str(row.get("production_type") or "").casefold()
                in {"criminal", "уголовное"}]
    if not refs:
        return False
    try:
        import production_cases
        store = production_cases.ProductionCaseStore.for_application("criminal")
        for ref in refs:
            production_id = str(ref.get("production_id") or "").strip()
            branch = store.load(production_id) if production_id else None
            if (branch is None
                    or str(branch.source_case_id) != str(case.number)
                    or str(branch.production_type).casefold() != "criminal"):
                continue
            if any(str(row.get("kind") or "")
                   in {"start", "criminal_start", "ai_final"}
                   and str(row.get("status") or "") == "issued"
                   for row in (branch.documents or [])):
                return True
    except Exception:
        diag.exception("gov.criminal_initiation_check")
    return False


#: v92 (пункты 10 и 21 «Обратная связь.docx» выгрузки «Постановление_92.7z»:
#: «Как я и говорил, ИИ задает те же самые вопросы», «ИИ повторяет свои ранее
#: заданные вопросы»): ключ вопроса для сравнения раундов. Сравниваются только
#: буквы и цифры — оформление («**1.**», «•», знак вопроса, тире, переносы) и
#: регистр на совпадение не влияют, поэтому вопрос, заданный повторно другим
#: шрифтом или с другой пунктуацией, всё равно узнаётся как повтор.
_QUESTION_KEY_RE = re.compile(r"[^0-9a-zа-яё]+", re.IGNORECASE)


def question_key(text) -> str:
    """Ключ вопроса раунда для сравнения с вопросами прежних раундов.

    Номер вопроса в начале («2. Кто проводил видеофиксацию?» — так текст
    записан в `case.json` дел прежних выпусков) на ключ не влияет: он снимается
    тем же консервативным правилом, которым его снимает разбор блока
    (`ogp_chain.question_text`), поэтому один и тот же вопрос, записанный в двух
    раундах по-разному, сравнивается как равный. Номер статьи в начале вопроса
    («16.1.1 УК Сан-Андреас — применима?») номером вопроса не считается и в
    ключе остаётся.
    """
    return _QUESTION_KEY_RE.sub("", ogp_chain.question_text(text)).lower()


def asked_question_keys(rows) -> set:
    """Ключи вопросов, которые ИИ уже задавал прокурору в раундах узла."""
    keys: set = set()
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        for question in row.get("questions") or []:
            if not isinstance(question, dict):
                continue
            key = question_key(question.get("text"))
            if key:
                keys.add(key)
    return keys


def prior_question_answer(question, rows) -> dict:
    """Последний сохранённый ответ на тот же вопрос, если он есть.

    Сопоставляем нормализованный текст вопроса, а не его номер: номера в новых
    раундах начинаются заново. В старых делах вопрос мог отсутствовать в
    answer-row, поэтому номер связывается с формулировкой вопроса этого раунда.
    """
    target = question_key((question or {}).get("text"))
    if not target:
        return {}
    for round_row in reversed(list(rows or [])):
        if not isinstance(round_row, dict):
            continue
        by_number = {int(item.get("n") or 0): item
                     for item in (round_row.get("questions") or [])
                     if isinstance(item, dict)}
        answers = round_row.get("answers") or []
        for answer in reversed(answers):
            if not isinstance(answer, dict):
                continue
            old_question = str(answer.get("question") or "").strip()
            if not old_question:
                old_question = str((by_number.get(int(answer.get("n") or 0)) or {}).get("text") or "")
            if question_key(old_question) != target:
                continue
            if not any(str(answer.get(key) or "").strip()
                       for key in ("text", "own")) and not answer.get("chosen"):
                continue
            return dict(answer)
    return {}


_SEMANTIC_STOP_WORDS = frozenset((
    "в", "во", "на", "по", "для", "при", "из", "с", "со", "к", "у",
    "о", "об", "и", "или", "ли", "что", "как", "какой", "какая",
    "какое", "каком", "каких", "кто", "где", "когда", "укажите",
    "назовите", "точный", "точная", "точное", "конкретный", "именно",
    "следует", "нужно", "требуется", "является", "имеется", "сотрудник",
    "работник", "данный", "данное", "описанный", "указанный", "ваш",
    "ваша", "ваше", "штат", "штата", "сан", "андреас"))


def _semantic_question_signature(text) -> tuple[set, set]:
    """Крупные смысловые слоты + содержательные слова вопроса (v94).

    Это намеренно консервативнее «похожести вообще»: вопрос считается
    смысловым повтором, только если его информационные слоты уже входили в
    отвеченный вопрос. Например, «ведомство и отдел» и «орган и
    подразделение» приводятся к одной паре слотов; запрос «дата и время» не
    подавляется предыдущим ответом только о дате.
    """
    raw = ogp_chain.question_text(text).lower()
    slots: set = set()
    if re.search(r"ведомств|гос(?:ударственн)?\w*\s+орган|фракц|департамент|организац|структур", raw):
        slots.add("agency")
    if re.search(r"подразделен|отдел\w*|структурн\w*", raw):
        slots.add("unit")
    if re.search(r"служб\w*|работ\w*|состо\w*\s+на\s+службе|проход\w*\s+службу", raw):
        slots.add("employment")
    if re.search(r"зван\w*|должност\w*|ранг\w*|позици\w*", raw):
        slots.add("rank")
    if re.search(r"дат\w*|числ\w*|календар\w*|когда\s+произош\w*", raw):
        slots.add("event_date")
    if re.search(r"врем\w*|час\w*|когда\s+произош\w*", raw):
        slots.add("event_time")
    if re.search(r"мест\w*|адрес\w*|помещен\w*|территор\w*|где\s+произош\w*", raw):
        slots.add("event_place")
    if re.search(r"видеозапис\w*|видеофиксац\w*|видео", raw) and re.search(r"ссылк\w*|url|адрес", raw):
        slots.add("video_url")
    if re.search(r"ордер\w*|as\b", raw) and re.search(r"авториз|выдан|выдач|статус", raw):
        slots.add("warrant_status")

    normalized = raw
    aliases = (
        (r"(?:государственн\w*\s+)?(?:ведомств\w*|орган\w*|фракц\w*|департамент\w*|организац\w*|структур\w*)", " agency "),
        (r"(?:подразделен\w*|отдел\w*|структурн\w*)", " unit "),
        (r"(?:состо\w*\s+на\s+службе|проход\w*\s+службу|служ\w+|работ\w+)", " employment "),
        (r"(?:зван\w*|должност\w*|ранг\w*|позици\w*)", " rank "),
        (r"(?:дат\w*|числ\w*|календар\w*)", " eventdate "),
        (r"(?:врем\w*|час\w*)", " eventtime "),
        (r"(?:мест\w*|адрес\w*|помещен\w*|территор\w*)", " eventplace "),
        (r"(?:видеозапис\w*|видеофиксац\w*|видео)", " video "),
        (r"(?:ссылк\w*|url)", " url "),
    )
    for pattern, replacement in aliases:
        normalized = re.sub(pattern, replacement, normalized)
    tokens = set(re.findall(r"[0-9a-zа-яё]+", normalized, re.IGNORECASE))
    tokens = {token for token in tokens
              if token not in _SEMANTIC_STOP_WORDS and len(token) > 1}
    return slots, tokens


def semantically_same_question(question, previous_question) -> bool:
    """Консервативно сопоставить вопрос с перефразированным вопросом (v94)."""
    if question_key(question) and question_key(question) == question_key(previous_question):
        return True
    new_slots, new_tokens = _semantic_question_signature(question)
    old_slots, old_tokens = _semantic_question_signature(previous_question)
    if new_slots and old_slots:
        if not new_slots.issubset(old_slots):
            return False
        # Большая часть содержательных терминов должна совпадать; это не даёт
        # принять вопрос о другом человеке или ином шаге за повтор.
        return bool(new_tokens and old_tokens
                    and len(new_tokens & old_tokens) / len(new_tokens) >= (1 / 3))
    if not new_tokens or not old_tokens:
        return False
    return len(new_tokens & old_tokens) / len(new_tokens) >= 0.82


def _answer_covered_slots(question_text, answer_text) -> set:
    """Оценить, какие явно названные слоты покрывает сохранённый ответ."""
    slots, _tokens = _semantic_question_signature(question_text)
    answer = str(answer_text or "").lower()
    if not answer.strip():
        return set()
    if len(slots) <= 1:
        return set(slots)
    covered = set()
    if "event_date" in slots and re.search(
            r"\b\d{1,2}[./-]\d{1,2}(?:[./-]\d{2,4})?\b|"
            r"январ\w*|феврал\w*|март\w*|апрел\w*|ма\w*|июн\w*|"
            r"июл\w*|август\w*|сентябр\w*|октябр\w*|ноябр\w*|"
            r"декабр\w*|сегодня|вчера|позавчера", answer):
        covered.add("event_date")
    if "event_time" in slots and re.search(
            r"\b\d{1,2}:\d{2}\b|\b\d{1,2}\s*(?:час\w*|ч\.)|"
            r"утр\w*|дн[её]м|вечер\w*|ноч\w*", answer):
        covered.add("event_time")
    if "agency" in slots and re.search(
            r"\b[A-ZА-ЯЁ]{2,8}\b|департамент|ведомств|полици|"
            r"служб\w*\s+безопасности|организац", answer, re.IGNORECASE):
        covered.add("agency")
    if "unit" in slots and re.search(
            r"отдел\w*|подразделен\w*|дивизион\w*|управлен\w*|"
            r"\b(?:iad|cid|swat|unit|division)\b", answer, re.IGNORECASE):
        covered.add("unit")
    if "employment" in slots and re.search(
            r"служ\w*|работ\w*|состо\w*\s+на\s+службе|проход\w*\s+службу", answer):
        covered.add("employment")
    if "rank" in slots and re.search(
            r"зван\w*|должност\w*|ранг\w*|сержант|лейтенант|капитан|"
            r"инспектор|директор|начальник", answer):
        covered.add("rank")
    if "employment" in slots and "agency" in covered:
        covered.add("employment")
    # Некоторые ответы дают единое значение без словаря («LSPD, IAD»).
    # Акронимы принимаются как ведомство; подразделение/служба требуют
    # собственного маркера, чтобы не считать частичный ответ полным.
    return covered


def _answer_rows_with_questions(rows, prior_answers):
    """Yield saved answers paired with their original question text."""
    for round_row in reversed(list(rows or [])):
        if not isinstance(round_row, dict):
            continue
        by_number = {int(item.get("n") or 0): item
                     for item in (round_row.get("questions") or [])
                     if isinstance(item, dict)}
        for answer in reversed(round_row.get("answers") or []):
            if not isinstance(answer, dict):
                continue
            old_question = str(answer.get("question") or "").strip()
            if not old_question:
                old_question = str((by_number.get(int(answer.get("n") or 0)) or {}).get("text") or "")
            answer_text = str(answer.get("text") or answer.get("own") or "").strip()
            if not answer_text and answer.get("chosen"):
                answer_text = "; ".join(str(item) for item in answer.get("chosen") or [])
            if old_question and answer_text:
                yield old_question, answer_text, answer
    for answer in reversed(list(prior_answers or [])):
        if not isinstance(answer, dict):
            continue
        old_question = str(answer.get("question") or "").strip()
        answer_text = str(answer.get("text") or answer.get("own") or "").strip()
        if not answer_text and answer.get("chosen"):
            answer_text = "; ".join(str(item) for item in answer.get("chosen") or [])
        if old_question and answer_text:
            yield old_question, answer_text, answer


def question_missing_answered_slots(question, rows, prior_answers=None) -> dict:
    """Rewrite a compound query to ask only slots still missing (v94)."""
    text = str(question.get("text") or "")
    slots, _tokens = _semantic_question_signature(text)
    if len(slots) < 2:
        return question
    covered = set()
    for old_question, answer_text, _answer in _answer_rows_with_questions(
            rows, prior_answers):
        if not semantically_same_question(text, old_question):
            continue
        old_slots, _old_tokens = _semantic_question_signature(old_question)
        covered.update(_answer_covered_slots(old_question, answer_text) & slots)
    missing = slots - covered
    if not covered or not missing:
        return question
    labels = {
        "agency": "государственное ведомство или организацию",
        "unit": "подразделение или отдел",
        "employment": "факт службы или работы",
        "rank": "звание или должность",
        "event_date": "дату события",
        "event_time": "время события",
        "event_place": "место события",
        "video_url": "ссылку на видеоматериал",
        "warrant_status": "статус ордера AS",
    }
    missing_labels = [labels[slot] for slot in sorted(missing) if slot in labels]
    if not missing_labels:
        return question
    updated = dict(question)
    updated["text"] = ("Укажите только недостающие сведения: "
                       + " и ".join(missing_labels) + ".")
    updated["type"] = "free"
    updated["options"] = []
    return updated


def _is_vague_reference_answer(answer_text: str) -> bool:
    """A bare reference to prior context is not an answer to a detail query.

    In case 0001 from ``Постановление.7z``, the broad question about violations
    for two people was answered only ``Согласно описанию``. Semantic dedupe then
    hid the new person-specific questions. Preserve that answer in history, but
    never treat this kind of acknowledgement as resolving a later question.
    """
    text = re.sub(r"[^0-9a-zа-яё]+", " ", str(answer_text or "").casefold())
    text = re.sub(r"\s+", " ", text).strip()
    return bool(re.fullmatch(
        r"(?:(?:все|всё) )?(?:(?:подтвердилось|подтверждено|установлено) )?"
        r"(?:согласно|по) (?:описанию|вышеуказанному|сказанному|предыдущему ответу)"
        r"(?: дела)?",
        text,
    ))


def prior_semantic_question_answer(question, rows, prior_answers=None) -> dict:
    """Найти ответ на семантически тот же и полностью покрытый вопрос."""
    new_slots, _ = _semantic_question_signature(question.get("text", ""))
    for old_question, answer_text, answer in _answer_rows_with_questions(
            rows, prior_answers):
        if not semantically_same_question(question.get("text", ""), old_question):
            continue
        # Keep vague acknowledgements in chronology; they are not enough to
        # suppress a more specific follow-up question.
        if _is_vague_reference_answer(answer_text):
            continue
        old_slots, _ = _semantic_question_signature(old_question)
        covered = _answer_covered_slots(old_question, answer_text)
        if (new_slots and old_slots and new_slots.issubset(covered)) \
                or not new_slots or not old_slots:
            return dict(answer)
    return {}


def repeated_questions(questions, rows, prior_answers=None) -> list:
    """Вопросы с уже сохранённым ответом, включая смысловые перефразы."""
    found: list = []
    for question in questions or []:
        if not isinstance(question, dict):
            continue
        if prior_semantic_question_answer(question, rows, prior_answers):
            found.append((int(question.get("n") or 0),
                          _clean(question.get("text"))))
    return found


#: v89 (решение пользователя `drop_duplicate_first`): слова решения о принятии
#: обращения — по ним первый шаг цепочки узнаётся как дубль документа шага 1,
#: даже если ИИ назвал его не дословно как «Вид решения:» в служебном блоке.
INTAKE_DECISION_WORDS = "принятии обращения"


#: v71 (решение пользователя `tolerant_plus_sample_plus_retry`): пересборка
#: остатка цепочки стала срабатывать автоматически (терпимый `parse_plan`),
#: поэтому названия шагов из плана ИИ теперь сравниваются не только дословно.
#: Заявка требует сохранить названия выполненных подэтапов дословно, но ИИ
#: печатает их в другом падеже или с пояснением («Об истребовании информации
#: из отдела кадров» при выполненном «Об истребовании информации») — точное
#: сравнение добавило бы ДУБЛЬ шага, и прокурору пришлось бы выносить то же
#: постановление второй раз.
_STEP_STOPWORDS = frozenset((
    "о", "об", "и", "из", "по", "к", "во", "в", "на", "для", "как", "что",
    "его", "её", "ее", "с", "со", "без", "при", "до", "после", "уже", "также",
    "если", "это", "этот", "эта", "эти", "который", "которая", "более"))
_STEP_STEM = 6


def _step_stems(title) -> set:
    """Осмысленные основы слов названия шага (первые `_STEP_STEM` символов)."""
    stems = set()
    for word in re.split(r"[^0-9a-zA-Zа-яА-ЯёЁ]+", _gov_title_key(title)):
        if len(word) < 4 or word in _STEP_STOPWORDS:
            continue
        stems.add(word[:_STEP_STEM])
    return stems


def should_defer_plan_after_clarify(row, plan_present: bool) -> bool:
    """Не применять новый план поверх ещё не отвеченных вопросов раунда."""
    questions = row.get("questions") if isinstance(row, dict) else []
    return bool(plan_present and isinstance(questions, list) and questions)


def _same_step(one, two) -> bool:
    """Один и тот же шаг цепочки, даже если ИИ назвал его чуть иначе (v71).

    Дословное совпадение — как раньше. Дополнительно шаг считается тем же, если
    общих основ не меньше двух и они покрывают не меньше 60 % короткого
    названия: так «О возбуждении уголовного дела по обращению» и «О
    возбуждении уголовного дела по факту злоупотребления должностными
    полномочиями» — один шаг (три общие основы из четырёх), а «Об
    истребовании видеофиксации» и «Об истребовании информации» — разные (общая
    основа всего одна), как и «О получении ордера» и «О получении личного дела».
    """
    first, second = _gov_title_key(one), _gov_title_key(two)
    if not first or not second:
        return False
    if first == second:
        return True
    stems_one, stems_two = _step_stems(first), _step_stems(second)
    if len(stems_one) < 2 or len(stems_two) < 2:
        return False
    short = stems_one if len(stems_one) <= len(stems_two) else stems_two
    long = stems_two if short is stems_one else stems_one
    common = short & long
    return len(common) >= 2 and len(common) * 5 >= len(short) * 3


#: v68: сколько текста ответа ИИ хранится в раунде уточнения. Ответ короткий
#: (список вопросов), а `case.json` раздувать нельзя — дело и так несёт ответы
#: всех узлов.
CLARIFY_ANSWER_CHARS = 4000
EVIDENCE_BLOCK_START = "===ФАКТЫ_ИСТОЧНИКИ_JSON==="
EVIDENCE_BLOCK_END = "===КОНЕЦ_ФАКТОВ_ИСТОЧНИКОВ_JSON==="
EVIDENCE_STATUSES = frozenset({
    "reported", "confirmed", "unknown", "no_material", "declined",
    "no_response", "disputed", "refuted",
})


def evidence_facts_prompt_lines() -> list[str]:
    """Shared machine-readable fact/status/source contract for clarification prompts."""
    return [
        "ОБЯЗАТЕЛЬНО верни рядом с вопросами отдельный машинный блок "
        "существенных фактов в точном формате ниже. Для каждого факта "
        "укажи статус reported / confirmed / unknown / no_material / "
        "declined / no_response / disputed / refuted. Для confirmed "
        "обязательно укажи конкретный source (документ, файл, ссылка, "
        "страница, запись или тайм-код); одного слова «подтверждено» мало. "
        "Молчание не трактуй как ответ. Если существенных фактов пока "
        "нет, верни пустой JSON-массив.",
        EVIDENCE_BLOCK_START,
        "[{\"key\":\"краткий ключ\",\"value\":\"факт\","
        "\"status\":\"reported\",\"source\":\"источник или пусто\"}]",
        EVIDENCE_BLOCK_END,
    ]


def answer_line(chosen, own: str = "") -> str:
    """Строка ответа прокурора на вопрос раунда (v68).

    Из выбранных вариантов и своего текста (решение пользователя `ai_typed`:
    к вариантам всегда можно добавить свой ответ).
    """
    parts = [_clean(item) for item in (chosen or []) if _clean(item)]
    text = _clean(own)
    if text:
        parts.append(text if not parts else "свой ответ: " + text)
    return "; ".join(parts)


def _sentence(text: str) -> str:
    """Закрывает предложение точкой, чтобы части не склеивались (v42)."""
    body = str(text or "").strip()
    if not body:
        return ""
    return body if body[-1] in ".!?…" else body + "."


def _rmtree_if_empty(folder) -> int:
    """Убирает каталог, если он пуст (в том числе пустыми подкаталогами).

    v67 (находка 4, одобрена пользователем): вместе с фантомным делом удаляется
    и его папка «Обращение №N» — но ТОЛЬКО если в ней ничего нет. Папка
    «Обращение №1» из выгрузки «Постановление_66v.7z» не пуста (в ней лежит
    дело прежней версии `AG-1`), поэтому такой каталог остаётся нетронутым.
    Возвращает число удалённых каталогов.
    """
    folder = Path(folder)
    if not folder.is_dir():
        return 0
    removed = 0
    for path in sorted(folder.rglob("*"), key=lambda item: len(item.parts),
                       reverse=True):
        try:
            if path.is_dir() and not any(path.iterdir()):
                path.rmdir()
                removed += 1
        except OSError:
            continue
    try:
        if folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()
            removed += 1
    except OSError:
        pass
    return removed


def parse_applicant(appeal_raw: str) -> str:
    """Имя заявителя из обращения — для подписи в списке дел."""
    try:
        import postanovlenie_prokuror_data as gdata
        parsed = gdata.parse_appeal_text(str(appeal_raw or ""))
        name = (parsed.get("applicant_name") or "").strip()
        if name:
            return name
    except Exception:
        pass
    match = re.search(r"Данные о заявителе:?\s*([А-ЯЁA-Z][\w\-]+(?:\s+[А-ЯЁA-Z][\w\-]+)+)",
                      str(appeal_raw or ""), re.IGNORECASE)
    return match.group(1) if match else ""


# --------------------------------------------------------------------------- #
#  Хранилище дел
# --------------------------------------------------------------------------- #

class GovCaseStore:
    """Папка дел: `postanovleniya/cases/<номер>/case.json` (v42).

    v80, пункт 4.1: у постановлений прокурора СВОЁ хранилище —
    `postanovleniya/cases_decree/<номер>/case.json`, поэтому номера дел и
    папки обращений и постановлений не пересекаются («создать необходимые
    файлы для заявок»).
    """

    def __init__(self, root, mode: str = "", *, create_root: bool = True):
        self.mode = modes.normalize(mode)
        self.root = Path(root) / modes.cases_dir(self.mode)
        if create_root:
            self.root.mkdir(parents=True, exist_ok=True)

    def folder(self, number: str) -> Path:
        safe = re.sub(r"[^\w\-.]", "_", str(number or "").strip()) or "без-номера"
        return self.root / safe

    def path(self, number: str) -> Path:
        return self.folder(number) / "case.json"

    # ------------------------------------------------------------------ запись

    def wrapper_name(self) -> str:
        """Точное имя корневой папки выбранного ведомственного маршрута.

        Новые корни различают Government/ОГП и IB, но имя каждого корня
        сохраняет полный пункт маршрута плюс ведомство. Старые корни и данные
        не переименовываются; обход старых схем выполняют legacy helpers.
        """
        return modes.folder_name(self.mode)

    def legacy_folder_name(self, number: str) -> str:
        """Прежнее имя папки дела: «Обращение №1» / «Постановление прокурора №1».

        v84 (`old_folders` = leave): по нему находится материал прежних
        выпусков — он не переносится и не переименовывается.
        """
        if modes.is_decree(self.mode):
            return base.legacy_decree_folder_name(number)
        return base.legacy_appeal_folder_name(number)

    def appeal_folder(self, number: str) -> Path:
        """Создать корневую папку документов именно текущего профиля.

        С версии с ведомственными профилями имя не выводится из общего
        «обращение/ситуация»: IB имеет отдельные каталоги для обоих режимов.
        Номер дела хранится уровнем ниже в `doc_layout.case_dir`; параметр
        `number` оставлен для совместимости вызовов.
        """
        folder = self.root.parent / self.wrapper_name()
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def save(self, case: GovCase, force: bool = False) -> Path | None:
        """Пишет дело на диск. Пустое дело НЕ сохраняется (v67, п.1).

        Решение пользователя `no_save_until_used`: «дело пишется на диск только
        когда появился текст обращения или ушла первая заявка; „Новое
        обращение“ и открытие формы дают чистую форму БЕЗ записи».

        Раньше форма сохраняла чистое дело сразу (`new_case()` →
        `self.cases.save(...)`), и каждое открытие формы заводило «фантом»:
        в выгрузке «Постановление_66v.7z» это дела 1, 3 и 4 с пустым
        `appeal_raw`, занявшие общие номера 0001/0003/0004, из-за чего
        настоящее обращение получило «0002-X» вместо «0001-X».

        `force=True` — сохранить в любом случае (служебные сценарии и тесты).
        Возвращает путь к `case.json` или `None`, если запись пропущена.
        """
        if not case.number:
            case.number = self.next_number()
        case.touch()
        if not force and not case.is_used():
            base.diag_event("gov.case_not_saved_empty",
                            number=str(case.number or ""))
            return None
        # v53: папка обращения появляется вместе с делом, а не при печати PNG.
        # v67 (находка 4): только вместе с НАСТОЯЩИМ делом — пустые папки
        # «Обращение №3», «Обращение №4» в выгрузке появились именно отсюда.
        try:
            self.appeal_folder(case.number)
        except Exception:
            pass
        path = self.path(case.number)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(case.to_dict(), ensure_ascii=False, indent=2),
                        encoding="utf-8")
        return path

    def purge_empty(self) -> list:
        """Убирает «фантомные» дела, которые уже успели появиться (v67, п.1).

        Решение пользователя: «уже лежащие пустые дела (`appeal_raw` пуст, узлов
        нет) удаляются при старте вместе с их пустыми папками; номер и
        `doc_base=0001` достаются первому настоящему обращению».

        Удаляется запись `cases/<номер>/case.json`, её пустая папка и ПУСТАЯ
        папка «Обращение №<номер>». Если в папке обращения что-то лежит
        (например, дело прежней версии `AG-1` в «Обращение №1») — она остаётся.
        Возвращает список удалённых номеров.
        """
        removed = []
        for case in self.items():
            try:
                if case.is_used():
                    continue
            except Exception:
                continue
            number = str(case.number or "").strip()
            if not number:
                continue
            path = self.path(number)
            try:
                if path.is_file():
                    path.unlink()
            except OSError:
                base.diag_event("gov.case_purge_failed", number=number)
                continue
            _rmtree_if_empty(self.folder(number))
            # Удаляются только пустые папки текущего и ранее использовавшихся
            # корней именно этого режима. Содержимое и непустые старые каталоги
            # остаются на месте; корни другого ведомства не трогаются.
            parent = self.root.parent
            doc_base = str(getattr(case, "doc_base", "") or "").strip()
            folders = 0
            if doc_base:
                folders += _rmtree_if_empty(
                    parent / self.wrapper_name() / dl._safe(doc_base, "б-н"))
                if self.mode == modes.MODE_REVIEW:
                    old_wrappers = ("Постановление по обращению", "Обращение")
                elif self.mode == modes.MODE_DECREE:
                    old_wrappers = ("Постановление по ситуации",
                                    "Постановление прокурора")
                else:
                    old_wrappers = ()
                for old_wrapper in old_wrappers:
                    if old_wrapper != self.wrapper_name():
                        folders += _rmtree_if_empty(
                            parent / old_wrapper / dl._safe(doc_base, "б-н"))
            folders += _rmtree_if_empty(
                parent / self.legacy_folder_name(number))
            removed.append(number)
            base.diag_event("gov.case_purged", number=number,
                            doc_base=str(case.doc_base or ""),
                            appeal_folders=folders)
        return removed

    def merge_save(self, number: str, **values) -> GovCase | None:
        """Обновить ОТДЕЛЬНЫЕ поля дела, не затирая остальные (v66).

        Пункт 6 диагноза по выгрузке `Постановление_65v.7z`: у клиента две копии
        `GovCase` — своя в форме и свежая в `main._apply_gov_answer`. Форма
        сохраняла свою (устаревшую) копию, и из `case.json` пропадали
        `doc_number`, `png` и ответ узла, которые только что записал main.

        Поэтому поля, которые форма знает лучше всех (блоки «Обстоятельства»,
        ввод прокурора), пишутся не целым объектом, а поверх последней записи на
        диске: словарь-значение (`ai_facts`, `doc_index`) объединяется,
        остальные поля заменяются.
        """
        case = self.load(str(number or ""))
        if case is None:
            return None
        for key, value in dict(values or {}).items():
            if not hasattr(case, key):
                continue
            current = getattr(case, key)
            if isinstance(current, dict) and isinstance(value, dict):
                merged = dict(current)
                merged.update(value)
                setattr(case, key, merged)
            elif isinstance(current, list) and isinstance(value, list):
                setattr(case, key, list(value))
            else:
                setattr(case, key, value)
        case.touch()
        self.save(case)
        return case

    def load(self, number: str) -> GovCase | None:
        path = self.path(number)
        if not path.exists():
            return None
        try:
            return GovCase.from_dict(json.loads(path.read_text(encoding="utf-8")))
        except Exception:
            return None

    def delete(self, number: str) -> bool:
        path = self.path(number)
        try:
            path.unlink()
            return True
        except Exception:
            return False

    def find(self, number) -> GovCase | None:
        """Дело по номеру или `None`, если номер пустой/некорректный (v43.4).

        `load()` вызывают из обработчиков ответа ИИ, где номер приходит из
        записи отложенной отправки. Пустое значение раньше превращалось в
        папку «без-номера», а любое исключение при чтении уходило в
        `sys.excepthook` и выглядело как «ошибка после ответа ИИ».
        """
        text = str(number or "").strip()
        if not text:
            return None
        try:
            return self.load(text)
        except Exception:
            return None

    def items(self) -> list:
        """Все дела, свежие сверху."""
        cases = []
        for path in sorted(self.root.glob("*/case.json")):
            try:
                cases.append(GovCase.from_dict(
                    json.loads(path.read_text(encoding="utf-8"))))
            except Exception:
                continue
        cases.sort(key=lambda case: case.updated_at, reverse=True)
        return cases

    def labels(self) -> list:
        return [case.label() for case in self.items()]

    def next_number(self) -> str:
        """Следующий номер дела: максимальный + 1 (по всем делам)."""
        top = 0
        for case in self.items():
            match = re.search(r"\d+", str(case.number or ""))
            if match:
                top = max(top, int(match.group(0)))
        for path in self.root.glob("*"):
            match = re.fullmatch(r"(\d+)", path.name)
            if match:
                top = max(top, int(match.group(1)))
        return str(top + 1)

    #: v91 (решение пользователя `dja_number_registry`): реестр порядковых
    #: номеров итоговых дел лежит РЯДОМ с папками дел обоих режимов —
    #: `postanovleniya/dossier_numbers.json`, — потому что Government-раздел
    #: общий для обращения и ситуации. v108.3 хранит независимые суффиксы по
    #: инициалам в одном реестре: одинаковые инициалы продолжаются между
    #: маршрутами, разные инициалы используют отдельные последовательности.
    DOSSIER_REGISTRY = "dossier_numbers.json"

    def dossier_registry_path(self) -> Path:
        """Файл реестра порядковых номеров дел раздела Government (v91)."""
        return self.root.parent / self.DOSSIER_REGISTRY

    def read_dossier_registry(self) -> dict:
        """Назначенные суффиксы по ключу (инициалы, порядковый номер).

        Читает и старую схему, где ключом был только суффикс. Если в старой
        записи нет полного DJA-номера, запись сохраняется под пустыми
        инициалами и временно считается занятой для всех прокуроров.
        """
        path = self.dossier_registry_path()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return {}
        rows = raw.get("номера") if isinstance(raw, dict) else None
        out: dict = {}
        for row in rows or []:
            if not isinstance(row, dict):
                continue
            try:
                seq = int(row.get("seq") or 0)
            except (TypeError, ValueError):
                continue
            if seq <= 0:
                continue
            import dossier as _dossier
            initials = (str(row.get("initials") or "").strip().upper()
                        or _dossier.initials_from_dossier_number(
                            row.get("number", "")))
            out[(initials, seq)] = row
        return out

    def reserve_dossier_seq(self, seq: int, number: str = "",
                            case_number: str = "", initials: str = "") -> dict:
        """Зарезервировать порядковый суффикс в пространстве инициалов."""
        seq = int(seq or 0)
        if seq <= 0:
            return {}
        import dossier as _dossier
        initials = (str(initials or "").strip().upper()
                    or _dossier.initials_from_dossier_number(number))
        key = (initials, seq)
        rows = self.read_dossier_registry()
        row = dict(rows.get(key) or {})
        row.update({"seq": seq, "initials": initials,
                    "number": str(number or row.get("number") or ""),
                    "case": str(case_number or row.get("case") or ""),
                    "mode": str(self.mode or ""),
                    "when": datetime.now().strftime("%d.%m.%Y %H:%M")})
        rows[key] = row
        path = self.dossier_registry_path()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            ordered = [rows[k] for k in sorted(rows, key=lambda item: (item[0], item[1]))]
            path.write_text(json.dumps({"номера": ordered}, ensure_ascii=False,
                                       indent=2), encoding="utf-8")
        except Exception:
            return row
        return row

    def release_dossier_seq(self, seq: int, initials: str = "") -> bool:
        """Освободить резерв; без инициалов удаляет только однозначное совпадение."""
        import dossier as _dossier
        rows = self.read_dossier_registry()
        seq = int(seq or 0)
        initials = str(initials or "").strip().upper()
        keys = [(key_initials, key_seq) for key_initials, key_seq in rows
                if key_seq == seq and (not initials or key_initials == initials)]
        if not initials and len(keys) != 1:
            return False
        if not keys:
            return False
        released = set(keys)
        for key in keys:
            rows.pop(key, None)
        # Удалить и незавершённый резерв из case.json. Иначе устаревшее поле
        # dossier.reserved продолжало бы занимать номер после снятия записи
        # реестра и номер не возвращался бы в список свободных.
        for case in self.items():
            memory = dict(getattr(case, "dossier", None) or {})
            number = str(memory.get("reserved") or memory.get("number") or "")
            owner = _dossier.initials_from_dossier_number(number)
            seq_value = _dossier.seq_of(number)
            if (seq_value and (owner, seq_value) in released
                    and not any(str((row or {}).get("number") or "") == number
                                for row in (getattr(case, "dossier_history", None) or []))):
                memory["reserved"] = ""
                memory["reserved_seq"] = 0
                memory["number"] = ""
                case.dossier = memory
                self.save(case)
        path = self.dossier_registry_path()
        try:
            path.write_text(json.dumps(
                {"номера": [rows[key] for key in sorted(
                    rows, key=lambda item: (item[0], item[1]))]},
                ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            return False
        return True

    def used_dossier_seqs(self, exclude: str = "", initials: str = "") -> set:
        """Занятые суффиксы для инициалов в общем реестре двух режимов.

        История старых дел фильтруется по инициалам из полного DJA-номера.
        Legacy-запись без распознаваемого номера безопасно считается общей.
        """
        import dossier as _dossier
        initials = str(initials or "").strip().upper()
        registry = self.read_dossier_registry()
        used = {seq for (owner, seq) in registry
                if not initials or not owner or owner == initials}
        for case in self.items():
            for row in (getattr(case, "dossier_history", None) or []):
                if isinstance(row, dict):
                    number = str(row.get("number") or "")
                    owner = _dossier.initials_from_dossier_number(number)
                    seq = _dossier.seq_of(number)
                    if seq and (not initials or not owner or owner == initials):
                        used.add(seq)
            if str(case.number or "") == str(exclude or ""):
                continue
            memory = getattr(case, "dossier", None) or {}
            number = str(memory.get("number") or memory.get("reserved") or "")
            owner = _dossier.initials_from_dossier_number(number)
            seq = _dossier.seq_of(number)
            if seq and (not initials or not owner or owner == initials):
                used.add(seq)
        return used

    def reserve_criminal_case_number_if_needed(
            self, case: "GovCase", confirmed: str = "") -> str:
        """Reserve only when source facts or the active plan indicate a criminal case."""
        import criminal_case_numbers
        answers = [str(getattr(case, "intake_answer", "") or ""),
                   str(getattr(case, "appeal_raw", "") or "")]
        answers.extend(str((node or {}).get("answer") or "")
                       for node in (getattr(case, "work_nodes", {}) or {}).values())
        for chain in getattr(case, "work_chains", []) or []:
            answers.extend(str((node or {}).get("answer") or "")
                           for node in (chain.get("nodes") or {}).values())
        confirmed = (str(confirmed or "").strip()
                     or str(getattr(case, "criminal_case_number", "") or "").strip()
                     or criminal_case_numbers.confirmed_from_text(*answers))
        criminal_action = any(
            str((step or {}).get("kind") or "").casefold()
            in {"case", "warrant", "as", "criminal"}
            or bool(re.search(
                r"уголовн\w*\s+дел", " ".join(str((step or {}).get(key) or "")
                                                for key in ("title", "activity", "why")),
                re.IGNORECASE))
            for step in (case.current_plan() or []))
        if not criminal_action and not confirmed:
            return ""
        return self.reserve_criminal_case_number(case, confirmed=confirmed)

    def reserve_criminal_case_number(self, case: "GovCase", confirmed: str = "") -> str:
        """Reserve an exact criminal-file number once across route stores."""
        import criminal_case_numbers
        answers = [str(getattr(case, "intake_answer", "") or ""),
                   str(getattr(case, "appeal_raw", "") or "")]
        answers.extend(str((node or {}).get("answer") or "")
                       for node in (getattr(case, "work_nodes", {}) or {}).values())
        for chain in getattr(case, "work_chains", []) or []:
            answers.extend(str((node or {}).get("answer") or "")
                           for node in (chain.get("nodes") or {}).values())
        confirmed = (str(confirmed or "").strip()
                     or str(getattr(case, "criminal_case_number", "") or "").strip()
                     or criminal_case_numbers.confirmed_from_text(*answers))
        number = criminal_case_numbers.reserve(
            criminal_case_numbers.registry_root(),
            route=str(getattr(case, "mode", self.mode) or self.mode),
            case_id=str(getattr(case, "number", "") or ""), confirmed=confirmed)
        case.criminal_case_number = number
        self.save(case, force=True)
        return number

    def reserve_dossier_number(self, case: "GovCase", prosecutor: str = "",
                               production_types=None) -> str:
        """Reserve one classified final DJA for the complete source matter.

        Linked branches retain their independent branch numbers. The single
        final dossier is marked ``-АД`` or ``-УК`` for one verified type and
        ``-К`` for both; printed historical dossiers retain their identifier.
        """
        if case is None:
            raise ValueError("a source case is required to reserve the final DJA")
        dossier_memory = dict(getattr(case, "dossier", None) or {})
        old_number = str(dossier_memory.get("number")
                         or dossier_memory.get("reserved") or "").strip()
        import dossier as _dossier
        import production_registry as _production_registry
        kind = _dossier.final_dossier_kind(production_types)
        if old_number:
            # A printed file is immutable. Before printing, retain its reserved
            # date/sequence while updating the tail, unless that exact number
            # is already held by a branch record.
            if case.dossier_printed() or case.dossier_history:
                return old_number
            tagged = _dossier.retag_dossier_number(old_number, kind)
            if tagged and not _production_registry.number_in_use(tagged):
                if tagged == old_number:
                    return old_number
                case.set_dossier(number=tagged, reserved=tagged, production_id="")
                self.save(case, force=True)
                return tagged

        initials = _dossier.prosecutor_initials(prosecutor)
        seq = self.next_dossier_seq(exclude=str(case.number or ""),
                                    initials=initials)
        moment = datetime.now()
        # Final suffixes intentionally share the human-readable ``-АД`` tail
        # with administrative branch IDs. Skip an exact branch collision so
        # the one final dossier keeps its own unique DJA identifier.
        used_final = self.used_dossier_seqs(
            exclude=str(case.number or ""), initials=initials)
        while True:
            number = _dossier.make_dossier_number(
                prosecutor, when=moment, seq=seq, production_type=kind)
            if (seq not in used_final
                    and not _production_registry.number_in_use(number)):
                break
            seq += 1
        self.reserve_dossier_seq(seq, number=number,
                                 case_number=str(case.number or ""),
                                 initials=initials)
        case.set_dossier(number=number, reserved=number, production_id="")
        self.save(case, force=True)
        return number

    def next_dossier_seq(self, exclude: str = "", initials: str = "") -> int:
        """ПЕРВЫЙ СВОБОДНЫЙ суффикс итогового дела для инициалов (v108.3).

        Решение пользователя v91 `dja_number_registry` (выгрузка
        «Постановление_91.7z»): «Если в Документ -> Goverment нету дел, то с 1,
        если дела уже есть то с первого свободного номера, этот свободный
        порядковый номер хранить где-то и записывать в файлы». Дел нет — 1;
        заняты 1 и 2 — 3; заняты 1 и 3 — 2. Память свободного номера — файл
        реестра `postanovleniya/dossier_numbers.json` (`read_dossier_registry`,
        `reserve_dossier_seq`).

        Прежний порядок (v78, решение `global_seq`) брал МАКСИМУМ по журналу и
        прибавлял единицу; правило «счётчик живёт в общем журнале дел и не
        сбрасывается по новому обращению» сохранено — изменился только способ
        взять следующее число. Прежний порядок
        (`len(case.dossier_history) + 1`) считал дела внутри ОДНОГО обращения,
        поэтому у каждого нового обращения первое дело снова получало «-01».
        """
        import dossier as _dossier
        return int(_dossier.free_seq(
            self.used_dossier_seqs(exclude, initials=initials)))

    def find_by_appeal(self, appeal_number: str) -> GovCase | None:
        """Дело по номеру обращения с форума (если такой уже заведён)."""
        target = _key(appeal_number)
        if not target:
            return None
        for case in self.items():
            if _key(case.appeal_number) == target:
                return case
        return None

    def open_or_create(self, appeal_raw: str = "") -> GovCase:
        """Открывает дело по тексту обращения или заводит новое.

        Одно и то же обращение, вставленное повторно, не создаёт второе дело:
        ищем по совпадению текста (без пробелов и регистра).
        """
        text = str(appeal_raw or "").strip()
        if text:
            flat = _key(text)
            for case in self.items():
                if flat and _key(case.appeal_raw) == flat:
                    case.appeal_raw = text
                    return case
        case = GovCase(number=self.next_number(), appeal_raw=text)
        # v66: новое обращение сразу получает общий номер набора постановлений
        # («0001», «0002», …) и признак новой нумерации. Решение пользователя
        # `v66_only`: для дел, созданных до v66, правила не меняются.
        case.numbering = dl.NEW_NUMBERING
        case.flat_stage_folders = True
        case.as_after_html = True
        # v68: новое обращение — адаптивное дело: у него будет основная
        # цепочка «Адаптивный вариант» и раунды уточнения между подэтапами.
        # Решение пользователя `new_only`: дела из прежних `case.json` признака
        # не имеют и работают точно как в v67.
        case.adaptive = True
        case.ensure_doc_base(self.used_doc_bases(exclude=case.number))
        self.save(case)
        return case

    def used_doc_bases(self, exclude: str = "") -> list:
        """Existing base numbers shared by Government/IB within each mode family.

        Review/appeal routes share one external `/NN` sequence, and situation
        routes share another. The existing case ID remains route-local; only
        the printable doc_base registry crosses Government and IB. Legacy
        records are returned untouched and manual duplicates remain allowed.
        """
        if modes.is_decree(self.mode):
            related_modes = (modes.MODE_DECREE, modes.MODE_IB_SITUATION)
        else:
            related_modes = (modes.MODE_REVIEW, modes.MODE_IB_REVIEW)
        skip = str(exclude or "").strip()
        result = []
        data_root = self.root.parent
        for route in related_modes:
            # This is a read-only cross-mode scan. Constructing the related
            # store must not create an empty sibling folder merely to inspect
            # its existing records (notably cases_ib_review).
            manager = (self if route == self.mode else
                       GovCaseStore(data_root, route, create_root=False))
            for case in manager.items():
                if (route == self.mode and skip
                        and str(case.number or "") == skip):
                    continue
                value = str(case.doc_base or "").strip()
                if value:
                    result.append(value)
        return result


# --------------------------------------------------------------------------- #
#  Заявка для ИИ на проверку обращения
# --------------------------------------------------------------------------- #

#: v86 (п.2, решение `remove_all_harvest_from_clarify`): отдельного раунда
#: «Направление дела» и его блока в заявке больше нет. Смысл раунда переехал в
#: «Уточнение» ДО подэтапа: в 1.1 «О возбуждении…» ИИ спрашивает, нужно ли
#: истребовать материалы, в 1.2 «Об истребовании…» — куда направить дело, а
#: ответ «не нужно» становится поводом адаптации цепочки (`reason_for_adaptation`)
#: — подэтап из остатка исключает ИИ. Ответы прокурора живут в памяти дела
#: (`prosecutor_answer_lines`) и уходят в заявку разделом «УТОЧНЕНИЯ …».
MIGRATED_DIRECTION_PREFIX = "Ответ прокурора (направление дела"

#: Ключи отменённого раунда v85 — русскими словами: строка памяти дела
#: читается прокурором и уходит в заявку, поэтому латинские ключи не печатаем.
MIGRATED_DIRECTION_LABELS: dict = {
    "destination": "адресат дела",
    "court": "передача дела в суд",
    "interrogation": "вызов на допрос",
    "information": "истребование информации",
}


def _migrated_direction_lines(direction: dict) -> list:
    """Ответы отменённого раунда v85 — служебными строками памяти дела (v86).

    Решение пользователя `migrate_to_memory`: адресат и следующие шаги из
    старого `case.json` переносятся в память дела, чтобы сверка адресата
    (правило v81 `destination_checked`) продолжала работать и на делах,
    начатых до v86.
    """
    lines: list = []
    answers = {}
    raw = (direction or {}).get("answers")
    if isinstance(raw, dict):
        answers = raw
    for key, value in answers.items():
        text = _clean(value if isinstance(value, str)
                      else (value or {}).get("text") if isinstance(value, dict)
                      else "")
        if not text:
            continue
        label = MIGRATED_DIRECTION_LABELS.get(_clean(key).lower(), _clean(key))
        lines.append(f"{MIGRATED_DIRECTION_PREFIX}, {label}): {text}")
    destination = _clean((direction or {}).get("destination"))
    if destination:
        lines.append(f"{MIGRATED_DIRECTION_PREFIX}, адресат): {destination}")
    return lines


#: v86 (п.3, решение `any_url_context`): прямая ссылка — адрес http/https.
#: Тот же шаблон, что в `dossier._LINK_RE`: модуль дела не импортирует
#: `dossier` (тот импортирует `ogp_stages`), поэтому правило продублировано.
DOSSIER_LINK_RE = re.compile(r"https?://[^\s<>\"')\]]+", re.IGNORECASE)

#: v86 (п.3, решение `clarify_file_in_folder`): файл раунда «Уточнение дела»
#: кладётся в папку итогового дела ОБЕИХ режимов («Дело — итог по обращению»
#: и «Дело — итог по постановлению») — рядом с `DJA-….html`, чтобы прокурор
#: видел, какие адреса он дал и что ушло в заявку.
DOSSIER_LINKS_FILE = "Уточнение дела.txt"

#: Вопрос раунда — дословно, как его видит прокурор в окне «Уточнение дела».
DOSSIER_LINKS_QUESTION = (
    "Дайте ПРЯМЫЕ ссылки на материалы дела: каждая — полным адресом, "
    "начиная с «https://» (или «http://»), по одной на строку. Рядом с адресом "
    "назовите материал («Видеозапись задержания: https://…»). Адреса "
    "необходимы все, какие есть: без них раздел «VI. МАТЕРИАЛЫ ДЕЛА» "
    "итогового дела собирается без гиперссылок.")


#: v87 (пункт 1 «Обратная связь.docx», решение пользователя `per_page`):
#: название постановления берётся из напечатанного документа — в
#: «ИИ-документ.txt» оно идёт строкой после «ПОСТАНОВЛЕНИЕ № 0001-1»
#: («О принятии обращения к собственному производству»).
DOC_HEAD_RE = re.compile(
    r"^\s*(ПОСТАНОВЛЕНИЕ|ПРИКАЗ|ПРЕДСТАВЛЕНИЕ|ТРЕБОВАНИЕ)\s*№?\s*"
    r"[0-9A-Za-zА-Яа-я._-]*\s*$", re.IGNORECASE)
DOC_DATE_RE = re.compile(r"\d{2}\.\d{2}\.\d{4}")
#: Файлы узла, в которых напечатан документ (первый найденный даёт название).
DOC_TEXT_NAMES = ("ИИ-документ.txt", "Постановление (ИИ-документ).txt")


def document_title_from_text(text: str) -> str:
    """Название постановления из текста документа (v87, п.1).

    Берётся первая содержательная строка после «ПОСТАНОВЛЕНИЕ № …»: строки
    бланка («STATE OF САН-АНДРЕАС»), пустые и строка «Лос-Сантос, 08.12.2026»
    пропускаются. Пустой ответ — заголовка в тексте нет.
    """
    lines = [str(line).strip() for line in str(text or "").splitlines()]
    for index, line in enumerate(lines):
        if not DOC_HEAD_RE.match(line):
            continue
        for candidate in lines[index + 1:index + 8]:
            if not candidate:
                continue
            if DOC_DATE_RE.search(candidate):
                continue
            if len(candidate) < 4:
                continue
            return candidate.strip(" .,;")
        break
    return ""


def folder_document_title(folder) -> str:
    """Название постановления, напечатанного в папке узла (v87, п.1)."""
    for name in DOC_TEXT_NAMES:
        path = Path(folder) / name
        try:
            if not path.exists():
                continue
            title = document_title_from_text(
                path.read_text(encoding="utf-8", errors="ignore"))
        except Exception:
            continue
        if title:
            return title
    return ""


#: v87 (пункт 1 «Обратная связь.docx», решение пользователя `per_page`):
#: страница постановления в имени файла — «0001-2 — Этап 2.1 — стр. 1.png»
#: (программа печатает страницы именно так). Номер документа («0001-2») —
#: первое слово имени: по нему находится название постановления из плана.
PNG_PAGE_RE = re.compile(
    r"^(?P<stem>.+?)\s*[—–-]\s*(?:стр\.|страниц\w*)\s*(?P<page>\d+)\s*$",
    re.IGNORECASE)
PNG_DOC_NUMBER_RE = re.compile(
    r"^(?P<number>[0-9A-Za-zА-Яа-я]+(?:-[0-9A-Za-zА-Яа-я]+)*)")


def _natural_key(value) -> tuple:
    """Ключ естественной сортировки: «0001-2» раньше «0001-10»."""
    parts = re.split(r"(\d+)", str(value or ""))
    return tuple(int(part) if part.isdigit() else part.lower()
                 for part in parts if part != "")


#: v88 (решение `links_per_page_after_step`): строка адреса страницы в данных
#: дела — та же форма, что и в раунде «Дело-Уточнение» выпуска v87:
#: «Название постановления — 1 страница: https://…».
STEP_LINK_RE = re.compile(r"^(?P<label>.+?\s—\s\d+\sстраница)\s*[:=]?\s*(?P<link>\S*)$")


def case_png_root(case: "GovCase"):
    """Папка дела в корне документов — откуда берутся страницы .png (v88).

    Заявка раунда не знает путь, который выбрал прокурор в окне: папка дела
    строится от корня документов (`appeal_folder` различает режимы сам), а
    `png_page_rows` дополнительно фильтрует страницы обёрткой режима и общим
    номером дела, поэтому чужие постановления в раздел не попадают.
    """
    try:
        return case.appeal_folder(str(getattr(case, "number", "") or ""))
    except Exception:
        return None


def step_link_rows(root, case: "GovCase", kind) -> list:
    """Страницы .png ПРЕДЫДУЩЕГО шага и их прямые адреса (v88).

    Решение пользователя `links_per_page_after_step`: прямые ссылки на
    постановление собираются ПО СТРАНИЦАМ сразу после шага — в раунде, который
    открывается первым нажатием на следующий шаг. Строки даёт
    `png_page_rows` (страницы .png этого дела), а адреса берутся из данных дела
    (`dossier_links`), если прокурор их уже дал: повторно один и тот же адрес не
    спрашивается.

    Каждая строка: `label` («О возбуждении уголовного дела — 1 страница»),
    `title`, `number`, `page`, `pages`, `link` (адрес или пустая строка).
    """
    previous = ogp_stages.previous_kind(case, kind)
    if not previous:
        return []
    try:
        rows = png_page_rows(root, case, str(getattr(case, "doc_base", "") or ""))
    except Exception:
        return []
    number = node_doc_number(case, previous)
    given = step_link_lines(case, previous)
    out = []
    for row in rows:
        if number and str(row.get("number") or "") != str(number):
            continue
        label = str(row.get("label") or "")
        out.append({
            "label": label,
            "title": str(row.get("title") or ""),
            "number": str(row.get("number") or ""),
            "page": int(row.get("page") or 1),
            "pages": int(row.get("pages") or 1),
            "link": str(given.get(label) or ""),
        })
    return out


def step_link_lines(case: "GovCase", kind) -> dict:
    """Адреса страниц постановления шага, которые прокурор уже дал: {строка: адрес}.

    Хранение одно на дело (`dossier_links`), поэтому раздел «VI. МАТЕРИАЛЫ
    ДЕЛА» итогового «Дела» берёт адреса оттуда же и нового вопроса не задаёт
    (решение `links_per_page_after_step`).
    """
    row = getattr(case, "dossier_links", None) or {}
    out: dict = {}
    for line in (row.get("lines") or []):
        text = _clean(line)
        if not text:
            continue
        match = STEP_LINK_RE.match(text)
        if match and match.group("link"):
            out[match.group("label").strip()] = match.group("link").strip()
    return out


def step_link_section(case: "GovCase", kind) -> list:
    """Раздел заявки: ссылки на страницы постановления предыдущего шага (v88)."""
    previous = ogp_stages.previous_kind(case, kind)
    if not previous or previous == "1" and _decree(case):
        return []
    given = step_link_lines(case, previous)
    if not given:
        return []
    index = steps.number_by_case(case, previous)
    title = steps.step_title(case, previous)
    lines = [f"ССЫЛКИ НА ПОСТАНОВЛЕНИЕ {steps.caption_of(index).upper()}"
             f"{f' — «{title}»' if title else ''} (ПО СТРАНИЦАМ) — "
             "прокурор дал адреса, они хранятся в деле:"]
    lines.extend(f"  {label}: {link}" for label, link in sorted(given.items()))
    lines.append("Эти адреса клиент сам вставит в «VI. МАТЕРИАЛЫ ДЕЛА» "
                 "итогового «Дела»: повторно спрашивать о них не нужно и свои "
                 "адреса не подставляй.")
    return lines


def remember_step_links(case: "GovCase", rows) -> dict:
    """Записать адреса страниц шага в данные дела (v88).

    `rows` — строки окна раунда: [{"label": «… — 1 страница», "link": "https://…"}].
    Пустые адреса не пишутся, дубли строки не размножаются, а прежние строки
    других постановлений остаются: раздел «VI. МАТЕРИАЛЫ ДЕЛА» собирается по
    всем страницам дела.
    """
    kept: list = []
    seen: set = set()
    for raw in (getattr(case, "dossier_links", None) or {}).get("lines") or []:
        text = _clean(raw)
        if text and text not in seen:
            seen.add(text)
            kept.append(text)
    links = [str(item).strip() for item in
             ((getattr(case, "dossier_links", None) or {}).get("links") or [])
             if str(item or "").strip()]
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        label = _clean(row.get("label"))
        link = _clean(row.get("link"))
        if not label or not link:
            continue
        line = f"{label}: {link}"
        if line in seen:
            continue
        seen.add(line)
        kept.append(line)
        if link not in links:
            links.append(link)
    return case.set_dossier_links(lines=kept, links=links)


#: v92 (пункты 6, 8, 17 и 19 «Обратная связь.docx» выгрузки «Постановление_92.7z»,
#: решение пользователя `rename_delete`): «Папка «Шаг 2 — видеофиксация» я
#: отказался от видеофиксации – внутри лежит постановление «О возбуждении
#: уголовного дела», изменяй название шага, удаляй если шаг не был реализован»
#: и «Папка «Шаг 3 — итог» без постановления, пустая … когда отказался от шага
#: и произошла адаптация цепочки, папка сломалась». Папка узла по-прежнему
#: ОДНА (v84, находка 2), но при смене названия шага она переименовывается
#: вместе с файлами, а папка шага, который так и не вынесен, удаляется.
#: Признак папки шага — «Шаг N» в имени: дела прежних выпусков лежат в папках
#: «Этап …» и не трогаются (v88, решение `no_legacy_cases`).
STEP_DIR_RE = re.compile(r"^Шаг\s+(\d+)", re.IGNORECASE)
#: Документ шага — напечатанная страница .png или страница дела .html. Снимки
#: в «Архив/Версия-NNN» тоже считаются: шаг был реализован, папка остаётся.
STEP_DOCUMENT_GLOBS = ("*.png", "*.html")
#: Имя папки цепочки шагов («Цепочка Z»): пустеет — убирается следом за шагами.
CHAIN_DIR_WORD = "Цепочка"


def rename_node_folder(old, new) -> int:
    """Переименовать папку узла вместе с файлами: число файлов, -1 — не вышло.

    Не удалось — значит папка с новым именем уже существует или отказала
    файловая система: материал узла остаётся на прежнем месте (правило v84).
    """
    try:
        source, target = Path(old), Path(new)
        if not source.is_dir() or target.exists():
            return -1
        files = sum(1 for item in source.rglob("*") if item.is_file())
        target.parent.mkdir(parents=True, exist_ok=True)
        source.rename(target)
        return files
    except OSError:
        return -1


def step_folder_has_document(folder) -> bool:
    """В папке шага есть напечатанный документ (.png или .html)."""
    try:
        path = Path(folder)
        if not path.is_dir():
            return False
        return any(next(path.rglob(pattern), None) is not None
                   for pattern in STEP_DOCUMENT_GLOBS)
    except OSError:
        return False


def unrealized_step_folders(case_dir) -> list:
    """Папки шагов дела без документа: [(номер шага, папка)] по возрастанию."""
    found: list = []
    try:
        root = Path(case_dir)
        if not root.is_dir():
            return []
        for item in sorted(root.rglob("*"), key=lambda entry: str(entry)):
            if not item.is_dir():
                continue
            match = STEP_DIR_RE.match(item.name)
            if not match:
                continue
            if step_folder_has_document(item):
                continue
            found.append((int(match.group(1)), item))
    except OSError:
        return []
    return found


def drop_unrealized_step_folders(case_dir, chain_size: int = 0,
                                 reason: str = "", case: str = "") -> list:
    """Удалить папки нереализованных шагов (v92, п.6, п.8, п.17, п.19).

    `chain_size` — число шагов текущей цепочки в сквозной нумерации. Больше
    нуля — удаляются только папки шагов с номером БОЛЬШЕ `chain_size`: шаг
    выпал из цепочки при адаптации, документ в нём появиться уже не может.
    Ноль — дело собрано целиком: удаляется любая папка шага без документа
    (прокурор от шага отказался или шаг не выносился).

    Возвращает список удалённых папок: {'name', 'step', 'files'}. Пустая
    папка цепочки («Цепочка Z») убирается следом за своими шагами.
    """
    dropped: list = []
    for number, folder in unrealized_step_folders(case_dir):
        if chain_size and number <= int(chain_size):
            continue
        try:
            files = sum(1 for item in folder.rglob("*") if item.is_file())
            shutil.rmtree(folder)
        except OSError:
            base.diag_event("gov.step_folder.drop_failed", case=str(case or ""),
                            folder=str(folder))
            continue
        dropped.append({"name": folder.name, "step": int(number),
                        "files": int(files)})
        base.diag_event("gov.step_folder.dropped", case=str(case or ""),
                        folder=folder.name, step=int(number), files=int(files),
                        reason=str(reason or ""))
        parent = folder.parent
        try:
            if parent.name.startswith(CHAIN_DIR_WORD) and parent.is_dir() \
                    and not any(parent.iterdir()):
                parent.rmdir()
                base.diag_event("gov.chain_folder.dropped",
                                case=str(case or ""), folder=parent.name)
        except OSError:
            pass
    return dropped


def png_page_rows(root, case: "GovCase" = None, doc_base: str = "") -> list:
    """Страницы .png постановлений дела ПО ПОРЯДКУ (v87, п.1).

    Раунд «Дело-Уточнение» спрашивает прямой адрес у КАЖДОЙ страницы .png,
    поэтому строки окна — это страницы, а не документы. Каждая строка:

    * `file` — имя страницы в папке («0001-2 — Этап 2.1 — стр. 1»);
    * `title` — название постановления целиком (из плана шагов по номеру
      документа, иначе имя файла);
    * `page`, `pages` — номер страницы и число страниц постановления;
    * `label` — строка ответа раунда: «О возбуждении уголовного дела —
      1 страница» (по ней `dossier.document_page_rows` складывает страницы
      обратно в документы).

    Страницы итогового дела (DJA-…) не берутся: раунд спрашивает адреса
    постановлений, из которых дело состоит. Порядок — по номеру документа и
    странице, как просил прокурор («программа располагает их ПО ПОРЯДКУ»).

    `doc_base` — общий номер дела («0001»): в папке документов лежат
    постановления разных дел и ведомств («Постановление FIB/FIB-ID-1.png»),
    а строки окна относятся только к этому делу, поэтому берутся страницы,
    имя которых начинается с номера дела («0001-1 — Этап 1 — стр. 1»).
    Пустой `doc_base` — фильтр не применяется (старые дела без общего
    номера).
    """
    try:
        paths = list(Path(root).rglob("*.png"))
    except Exception:
        return []
    mode = str(getattr(case, "mode", "") or "") if case is not None else ""
    wanted_base = str(doc_base or "").strip()
    if not wanted_base and case is not None:
        wanted_base = str(getattr(case, "doc_base", "") or "")
    # Одинаковый номер дела может существовать в нескольких ведомствах.
    # Новые пути фильтруются по точному профилю; для Government оставлены
    # точные старые имена корней ради чтения существующих материалов. Не
    # использовать общий prefix «Постановление по обращению»: он смешал бы
    # ОГП и IB после добавления ведомственных суффиксов.
    try:
        normalized_mode = modes.normalize(mode)
        current_wrapper = modes.folder_name(normalized_mode)
        legacy_prefixes = ()
        if normalized_mode == modes.MODE_IB_REVIEW:
            wrapper_names = (current_wrapper, "Постановление по обращению IB")
        elif normalized_mode == modes.MODE_IB_SITUATION:
            wrapper_names = (current_wrapper,)
        elif modes.is_decree(normalized_mode):
            wrapper_names = (current_wrapper, base.decree_folder_name(),
                             "Постановление по ситуации",
                             "Постановление прокурора")
            legacy_prefixes = ("Постановление прокурора №",)
        else:
            wrapper_names = (current_wrapper, base.appeal_folder_name(),
                             "Постановление по обращению", "Обращение")
            legacy_prefixes = ("Обращение №",)
    except Exception:
        wrapper_names = ()
        legacy_prefixes = ()
    groups: dict = {}
    order: list = []
    for path in paths:
        name = path.name
        # v92 (п.4, п.9, п.20, решение `current_only`): страницы из архива
        # («Архив/Версия-001») не считаются — они повторяют имена действующих
        # .png, и строки окна «Уточнение дела» расходились с числом
        # напечатанных страниц (4 строки при 2 страницах).
        if dl.in_archive(path):
            continue
        # Имя страницы без расширения. Переменная НЕ называется `base`:
        # `base` в этом модуле — `postanovlenie_data` (имена папок режима).
        file_base = name[:-4] if name.lower().endswith(".png") else name
        file_base = file_base.strip()
        if not file_base or file_base.upper().startswith("DJA"):
            continue
        if wanted_base and not (
                file_base.lower().startswith(wanted_base.lower() + "-")
                or file_base.lower() == wanted_base.lower()):
            continue
        if wrapper_names and not any(
                str(part) in wrapper_names
                or any(str(part).startswith(prefix) for prefix in legacy_prefixes)
                for part in path.parts[:-1]):
            continue
        match = PNG_PAGE_RE.match(file_base)
        if match:
            stem = match.group("stem").strip(" —–-")
            page = int(match.group("page") or 1)
        else:
            stem = file_base
            page = 1
        number_match = PNG_DOC_NUMBER_RE.match(stem)
        number = number_match.group("number") if number_match else ""
        # Документы разных узлов не смешиваются: группа — это папка узла и
        # имя постановления без номера страницы.
        key = f"{path.parent}|{stem.lower()}"
        row = groups.get(key)
        if row is None:
            title = ""
            try:
                title = folder_document_title(path.parent)
            except Exception:
                title = ""
            if not title and case is not None and number:
                try:
                    title = plan_title_by_number(case, number)
                except Exception:
                    title = ""
            title = (title or stem).strip()
            if modes.is_decree(mode):
                # v87 (`supervision_preamble`): в надзорном режиме слова
                # «обращение»/«гражданин» не печатаются — в том числе в
                # названиях постановлений раздела «VI. МАТЕРИАЛЫ ДЕЛА».
                title = modes.decree_clean_title(title) or title
            row = {"file": stem, "number": number, "title": title,
                   "pages": page}
            groups[key] = row
            order.append(row)
        else:
            row["pages"] = max(int(row.get("pages") or 1), page)
    out: list = []
    for row in sorted(order, key=lambda item: (
            _natural_key(item.get("number") or item.get("file")),
            str(item.get("file") or "").lower())):
        title = str(row.get("title") or row.get("file") or "").strip()
        doc_number = str(row.get("number") or "").strip()
        pages = max(int(row.get("pages") or 1), 1)
        # v91 (решение `link_and_fix`): метка страницы несёт НОМЕР
        # постановления — «О возбуждении уголовного дела № 0001-2 —
        # 1 страница». В выгрузке «Постановление_91.7z» окно показало четыре
        # строки «О возбуждении уголовного дела — 1/2 страница» ДВАЖДЫ: у
        # постановлений 0001-2 и 0001-3 было одно название (оба документа
        # назывались «О возбуждении уголовного дела»), и `document_page_rows`
        # сложил их в ОДИН материал о четырёх страницах, а раздел «VI.
        # МАТЕРИАЛЫ ДЕЛА» напечатал оба названия — «О возбуждении уголовного
        # дела – 1…4 страница» и «Постановление о возбуждении уголовного дела
        # № 0001-2 – 1…2 страница». С номером в метке строки раунда не
        # дублируются и название материала одно.
        material = (f"{title} № {doc_number}"
                    if doc_number and doc_number.lower() not in title.lower()
                    else title)
        for page in range(1, pages + 1):
            out.append({
                "file": f"{row['file']} — стр. {page}" if pages > 1
                        else str(row.get("file") or ""),
                "title": title,
                "number": doc_number,
                "material": material,
                "page": page,
                "pages": pages,
                "label": f"{material} — {page} страница",
            })
    return out


def plan_title_by_number(case: "GovCase", doc_number: str) -> str:
    """Название постановления по номеру документа («0001-2») (v87, п.1).

    Раунд «Дело-Уточнение» показывает прокурору страницы .png, а в раздел
    «VI. МАТЕРИАЛЫ ДЕЛА» идёт НАЗВАНИЕ постановления целиком — оно берётся из
    плана шагов (`current_plan`, затем `work_plan`) по номеру документа,
    который напечатан в имени страницы. Пустая строка — номер в плане не
    найден (тогда подпись остаётся именем файла).
    """
    wanted = str(doc_number or "").strip().lower()
    if not wanted or case is None:
        return ""
    try:
        plans = [case.current_plan() or [], case.work_plan or []]
    except Exception:
        plans = [getattr(case, "work_plan", None) or []]
    for plan in plans:
        for item in plan or []:
            if not isinstance(item, dict):
                continue
            number = str(item.get("doc_number") or "").strip().lower()
            if number != wanted:
                continue
            title = str(item.get("title") or item.get("kind") or "").strip()
            if title:
                return title
    return ""


def parse_page_answer_row(line: str) -> tuple:
    """Строка ответа «Дело-Уточнение»: (страница .png, адрес) (v87, п.1).

    Прокурор пишет «0001-1 — Этап 1 — стр. 1: https://…». Адрес может
    отсутствовать — тогда вторая часть пустая, а страница остаётся строкой
    раздела «VI. МАТЕРИАЛЫ ДЕЛА» без гиперссылки.
    """
    try:
        import dossier as _dossier
        match = _dossier.PER_PAGE_LINE_RE.match(str(line or "").strip())
    except Exception:
        return "", ""
    if not match:
        return "", ""
    return match.group("name").strip(), match.group("url").rstrip(".,;:")


def parse_dossier_links(text: str) -> tuple:
    """Разбор ответа раунда «Уточнение дела»: (строки, ссылки) (v86, п.3).

    Прокурор пишет по одной ссылке на строку и может назвать материал рядом с
    адресом. Строки уходят в заявку дословно (ИИ видит подпись материала), а
    адреса отдельно попадают в раздел «VI. МАТЕРИАЛЫ ДЕЛА» и в сверку
    самопроверки. Пустые строки не берутся, дубли адреса не размножаются.
    """
    lines: list = []
    links: list = []
    for raw in str(text or "").splitlines():
        row = _clean(raw)
        if not row:
            continue
        lines.append(row)
        for match in DOSSIER_LINK_RE.finditer(row):
            link = match.group(0).rstrip(".,;:")
            if link and link not in links:
                links.append(link)
    return lines, links


def dossier_links_text(case, mode: str = "") -> str:
    """Содержимое «Уточнение дела.txt»: вопрос клиента и ответ прокурора (v86).

    Файл пишется в папку итогового дела после ответа раунда (и после «Ссылок
    нет» — тогда в нём честно записано, что адресов прокурор не дал, а раздел
    «VI. МАТЕРИАЛЫ ДЕЛА» останется текстом).
    """
    try:
        caption = modes.case_caption(mode, getattr(case, "number", ""))
    except Exception:
        caption = f"Дело №{getattr(case, 'number', '')}"
    row = getattr(case, "dossier_links", None) or {}
    lines = [str(line).strip() for line in (row.get("lines") or [])
             if str(line or "").strip()]
    links = [str(link).strip() for link in (row.get("links") or [])
             if str(link or "").strip()]
    out = [f"УТОЧНЕНИЕ ДЕЛА — {caption}",
           f"Когда задан: {str(row.get('asked') or '').strip()}",
           f"Когда отвечен: {str(row.get('answered') or '').strip()}",
           "",
           "ВОПРОС КЛИЕНТА:",
           DOSSIER_LINKS_QUESTION,
           "",
           "ОТВЕТ ПРОКУРОРА (дословно):"]
    out.extend(f"  {line}" for line in lines) if lines else \
        out.append("  (ответа нет)")
    out += ["",
            "ПРЯМЫЕ ССЫЛКИ (уходят в раздел «VI. МАТЕРИАЛЫ ДЕЛА»):"]
    out.extend(f"  {link}" for link in links) if links else \
        out.append("  (ссылок нет — раздел останется текстом)")
    if row.get("skipped"):
        out += ["", "Прокурор ответил: прямых ссылок нет."]
    out += ["",
            "Служебный файл клиента: в заявку ИИ эти строки не печатаются —",
            "в заявку уходят сами ссылки разделом «ССЫЛКИ, КОТОРЫЕ НАДО",
            "ПОМЕСТИТЬ В РАЗДЕЛ «VI. МАТЕРИАЛЫ ДЕЛА»»."]
    return "\n".join(out) + "\n"


def gap_request(case: GovCase, prosecutor: str = "",
                round2: bool = False) -> str:
    """v81 (`no_intake_gap_round`): первый запрос режима постановления.

    Обращения нет и приём не ведется: прокурор — свидетель ситуации. Первый
    шаг — проверка полноты описания: есть явные пробелы — ИИ возвращает
    ТОЛЬКО блок вопросов прокурору (раунд 1 уточнений узла «1»); пробелов
    нет или ответы уже приложены (`round2`) — ТОЛЬКО блок цепочек
    постановлений. Никаких «Принято/Отказано», «Заявитель» и постановления
    о принятии: служебные маркеры приёма в ответе запрещены словами заявки.
    """
    ib_mode = modes.is_ib(case.case_mode())
    actor_label = modes.operator_role(case.case_mode(), "label")
    actor_gen = modes.operator_role(case.case_mode(), "genitive")
    actor_dat = modes.operator_role(case.case_mode(), "dative")
    head = (("ЗАЯВКА IB НА АДАПТАЦИЮ ЦЕПОЧКИ ПО СИТУАЦИИ (раунд 2)" if round2 else
             "ЗАЯВКА IB НА ПЕРВИЧНУЮ ОЦЕНКУ СИТУАЦИИ (раунд 1)") if ib_mode else
            ("ЗАЯВКА НА ЦЕПОЧКУ ПОСТАНОВЛЕНИЙ ПО ОПИСАНИЮ СИТУАЦИИ "
             "(надзорная деятельность, раунд 2)" if round2 else
             "ЗАЯВКА НА ПРОВЕРКУ ПОЛНОТЫ ОПИСАНИЯ СИТУАЦИИ "
             "(надзорная деятельность, раунд 1)"))
    lines = [
        head,
        "",
        actor_label + ": " + str(prosecutor or ""),
        "",
        ("IB самостоятельно выявил ситуацию: не оформляй входящее обращение, "
         "не создавай ходатайство ОГП и не передавай материалы в ОГП."
         if ib_mode else
         "Прокурор сам описал ситуацию в рамках надзорной деятельности: он "
         "свидетель, а не заявитель. Обращение гражданина НЕ принимается и НЕ "
         "проверяется на приемлемость: в ответе запрещены служебная строка "
         "состояния со словом-решением, слова о принятии или об отказе в "
         "приёме, реквизиты заявителя и даты обращения, а также постановление "
         "о принятии к производству."),
        "",
    ]
    if round2:
        lines.append(f"ВОПРОСЫ ПРОВЕРКИ ПОЛНОТЫ И ОТВЕТЫ {actor_gen.upper()} "
                     "(раунд 1 закрыт):")
        node = case.work_node("1") if hasattr(case, "work_node") else {}
        rounds = ((node or {}).get("clarify") or {}).get("rounds") or []
        printed = False
        for row in rounds:
            for answer in row.get("answers") or []:
                lines.append(f"  {int(answer.get('n') or 0)}) "
                             f"{answer.get('question') or ''} — "
                             f"{answer.get('text') or ''}")
                printed = True
            if str(row.get("known") or "").strip():
                lines.append("  Известно дополнительно: "
                             + str(row["known"]).strip())
                printed = True
        if not printed:
            lines.append(f"  {actor_label} остановил уточнения: сведений "
                         "достаточно.")
        lines += [
            "",
            f"Пробелы описания закрыты ответами {actor_gen}. Новых вопросов НЕ "
            "задавай и проверку полноты не повторяй: верни ТОЛЬКО блок "
            "вариантов цепочки постановлений.",
            "",
        ]
    else:
        lines += [
            "ПЕРВЫЙ ШАГ — ПРОВЕРКА ПОЛНОТЫ ОПИСАНИЯ: кто и в отношении кого "
            "действовал, где и когда произошло событие, что именно сделано, "
            "чем подтверждается. Если есть явные пробелы или неточности — "
            f"верни ТОЛЬКО блок вопросов {actor_dat} (от одного до шести, "
            "каждый — про одно сведение) между маркерами ===УТОЧНЕНИЕ "
            "ЭТАПА=== и ===КОНЕЦ УТОЧНЕНИЯ===; цепочки в таком ответе не "
            "печатай.",
            "Если пробелов нет — верни ТОЛЬКО блок вариантов цепочки "
            "постановлений между маркерами ===ЦЕПОЧКИ ЭТАПА 2=== и "
            "===КОНЕЦ ЦЕПОЧЕК===.",
            "",
        ]
        lines.append(
            "Если ты вернул блок уточняющих вопросов, обязательно добавь рядом "
            "машинный блок существенных фактов в точном формате ниже. Если "
            "ответ содержит только цепочки, JSON-блок не добавляй.")
        lines.extend(evidence_facts_prompt_lines())
    lines += [
        ("Блок вариантов цепочки напечатай строго этими маркерами: "
         "===ЦЕПОЧКИ ЭТАПА 2===, затем по варианту — строка "
         "===ЦЕПОЧКА A: <короткое название пути, 2-5 слов>===, строка "
         "«ЗАЧЕМ: <чем этот путь лучше остальных и чем рискует>» и "
         "нумерованные шаги постановлений; конец — ===КОНЕЦ ЦЕПОЧЕК===. "
         + ("Предложи столько вариантов, сколько объективно обосновано — от одного; "
            "каждый шаг должен быть действием Intelligence Branch с его целью."
            if ib_mode else
            "Предложи столько вариантов, сколько объективно обосновано — от одного; "
            "шаг цепочки — постановление прокурора с его целью.")),
        "",
        "НОРМЫ — В ПРИЛОЖЁННОМ ФАЙЛЕ: законодательная база штата во вложении; "
        "номера норм называй только по нему, не по памяти.",
        "ОПИСАНИЕ СИТУАЦИИ — во вложении «Описание ситуации.txt»: читай его, "
        "сам текст в ответ не пересказывай.",
        "Ответь одним сообщением без вступлений и без описания вложений; "
        "маркер окончания ответа печатай один раз и последним.",
    ]
    # v86 (п.2): блока «Направление дела» в заявке больше нет — ответы
    # прокурора живут в памяти дела и уходят разделом «УТОЧНЕНИЯ …».
    if ib_mode:
        lines.extend([
            "",
            "FIB / INTELLIGENCE BRANCH — САМОСТОЯТЕЛЬНОЕ ВЫЯВЛЕНИЕ СИТУАЦИИ.",
            "ОГП-ходатайство, направление материалов в ОГП и проверка входящего "
            "обращения здесь не применяются. IB самостоятельно анализирует "
            "полноту описания, собственную компетенцию и допустимые процессуальные "
            "действия; при нехватке фактов задай вопросы в блоке уточнения.",
            "Предложи последовательный адаптивный план действий IB по существу, "
            "включая только шаги, обоснованные фактами и проверенной правовой базой. "
            "После каждого ответа/уточнения оцени, нужно ли изменить оставшийся план.",
            "Кнопка пользователя «Отказать» закрывает дело без отдельного "
            "отказного постановления.",
        ])
    return "\n".join(lines)


IB_ROUTE_UNKNOWN = "unknown"
IB_ROUTE_TRANSFERRED = "ogp_transferred"
IB_ROUTE_PENDING = "ogp_pending"


def ib_pending_route_result(case, result: dict) -> dict:
    """Keep a pending IB petition route from inheriting Government closure.

    Government's `Переадресовано` label means that the matter leaves that
    Government workflow. For IB review it can be a model's shorthand for a
    not-yet-approved petition. The explicit pending IB route wins: continue
    functionally as preliminary work while preserving the original response
    in `raw` and never claiming official acceptance or transfer.
    """
    value = dict(result or {})
    if (modes.is_ib_appeal(getattr(case, "mode", ""))
            and str(getattr(case, "ib_route_status", "") or "") == IB_ROUTE_PENDING
            and value.get("state") == INTAKE_REDIRECTED):
        value["state"] = INTAKE_ACCEPTED
        value["status"] = ""
        value["basis"] = (str(value.get("basis") or "").strip()
                          + " Функциональная предварительная работа IB "
                          "продолжается; переадресация ОГП не подтверждена.").strip()
    return value


def parse_ib_route_status(text: str) -> str:
    """Read only the explicit route declaration returned after the user's answer."""
    matches = list(re.finditer(
        r"^\s*Маршрут материала IB\s*:\s*(ОФИЦИАЛЬНО ПЕРЕДАН|"
        r"ПЕРЕДАЧА НЕ ПОДТВЕРЖДЕНА|НЕ УСТАНОВЛЕН)\s*$",
        str(text or "").replace("\r\n", "\n"), re.IGNORECASE | re.MULTILINE))
    if not matches:
        return IB_ROUTE_UNKNOWN
    value = re.sub(r"\s+", " ", matches[-1].group(1).strip()).casefold()
    if value == "официально передан":
        return IB_ROUTE_TRANSFERRED
    if value == "передача не подтверждена":
        return IB_ROUTE_PENDING
    return IB_ROUTE_UNKNOWN


def parse_ib_route_answer(text: str) -> str:
    matches = list(re.finditer(
        r"^\s*Ответ сотрудника IB о маршруте\s*:\s*(.+?)\s*$",
        str(text or "").replace("\r\n", "\n"), re.IGNORECASE | re.MULTILINE))
    return _clean(matches[-1].group(1)) if matches else ""


def ib_redirect_assessment_confirmed(text: str) -> bool:
    """Require an explicit positive legal conclusion and a PDF citation."""
    value = str(text or "")
    status = re.search(
        r"^\s*Переадресация\s+IB\s*:\s*ПОДТВЕРЖДЕНА\b",
        value, re.IGNORECASE | re.MULTILINE)
    source = re.search(
        r"^\s*Основание\s+переадресации\s*:\s*(.+?)\s*$",
        value, re.IGNORECASE | re.MULTILINE)
    if not status or not source:
        return False
    evidence = source.group(1).strip().lower()
    if not evidence or evidence.startswith("<") or "не установлено" in evidence:
        return False
    return bool(re.search(
        r"\b(?:стать[яи]|ст\.?|част[ьяи]|ч\.?|пункт|п\.?|глава|раздел|стр\.?|страниц[а-я]*)"
        r"\s*(?:№\s*)?(?:\d+(?:[.]\d+)*|[IVX]+)\b",
        evidence))


IB_CLARIFY_PREFLIGHT_START = "===ПРОВЕРКА РЕГЛАМЕНТА И КОМПЕТЕНЦИИ IB==="
IB_CLARIFY_PREFLIGHT_END = "===КОНЕЦ ПРОВЕРКИ IB==="


def ib_clarify_preflight_answer_complete(text: str) -> bool:
    """The explicit IB block terminator closes this service answer immediately."""
    value = str(text or "").replace("\r\n", "\n")
    start = value.find(IB_CLARIFY_PREFLIGHT_START)
    end = value.find(IB_CLARIFY_PREFLIGHT_END, start + 1) if start >= 0 else -1
    return start >= 0 and end > start


def parse_ib_clarify_preflight(text: str, phase: str = "") -> dict:
    """Parse one explicit IB preflight stage; absent evidence is never approval."""
    phase = str(phase or "").strip().lower()
    value = str(text or "").replace("\r\n", "\n")
    start = value.find(IB_CLARIFY_PREFLIGHT_START)
    end = value.find(IB_CLARIFY_PREFLIGHT_END, start + 1) if start >= 0 else -1
    if start < 0 or end < 0:
        return {}
    block = value[start:end + len(IB_CLARIFY_PREFLIGHT_END)]

    def field(label: str) -> str:
        match = re.search(r"^\s*" + re.escape(label) + r"\s*:\s*(.+?)\s*$",
                          block, re.IGNORECASE | re.MULTILINE)
        return re.sub(r"\s+", " ", match.group(1).strip().casefold()) if match else ""

    def has_citation(evidence: str) -> bool:
        return bool(re.search(
            r"\b(?:стать[яи]|ст\.?|пункт|п\.|глава|стр\.?|страниц[а-я]*)(?=\s|$|№)",
            evidence))

    if phase == "regulation":
        key, label = "regulation", "Статус регламента"
        allowed = {"подтверждён": "confirmed", "подтвержден": "confirmed",
                   "не подтверждён": "not_confirmed",
                   "не подтвержден": "not_confirmed",
                   "не установлен": "unknown",
                   "не установлено": "unknown"}
        evidence = (field("Источник и применимое содержание")
                    or field("Источник и требование процедуры"))
        status = allowed.get(field(label), "")
        if not status or not evidence or evidence.startswith("<"):
            return {}
        if status == "confirmed" and (
                any(marker in evidence for marker in
                    ("не найден", "не установлено", "не указано"))
                or not has_citation(evidence)):
            return {}
        return {"phase": phase, key: status, "report": block}
    if phase == "competence":
        key, label = "competence", "Статус компетенции IB"
        allowed = {"подтверждена": "confirmed",
                   "не подтверждена": "not_confirmed",
                   "не установлена": "unknown",
                   "не установлено": "unknown"}
        approval_values = {
            "не требуется": "not_required",
            "не требуются": "not_required",
            "подтверждено": "approved",
            "подтверждены": "approved",
            "не подтверждено": "not_confirmed",
            "не подтверждены": "not_confirmed",
            "не установлено": "unknown",
            "не установлены": "unknown",
        }
        status = allowed.get(field(label), "")
        approval = approval_values.get(field("Статус обязательных согласований"), "")
        evidence = (field("Источник и содержание нормы")
                    or field("Основание, обязательные согласования и прямо разрешённые варианты"))
        if not status or not approval or not evidence or evidence.startswith("<"):
            return {}
        if status == "confirmed" and (
                any(marker in evidence for marker in
                    ("не установлено", "не указано", "не найдено"))
                or not has_citation(evidence)):
            return {}
        if approval in ("approved", "not_required") and not has_citation(evidence):
            return {}
        if approval == "approved" and any(
                marker in evidence for marker in
                ("не подтверждены", "не подтверждено", "не установлены")):
            return {}
        return {"phase": phase, key: status, "approval": approval,
                "report": block}
    return {}


def ib_clarify_preflight_complete(case, kind: str) -> bool:
    """Has this IB node received both ordered legal/competence assessments?"""
    return bool(
        modes.is_ib(getattr(case, "mode", ""))
        and str(getattr(case, "ib_preflight_node", "") or "").strip()
        == str(kind or "").strip()
        and str(getattr(case, "ib_preflight_report", "") or "").strip()
        and str(getattr(case, "ib_preflight_regulation", "") or "").strip()
        and str(getattr(case, "ib_preflight_competence", "") or "").strip()
        and str(getattr(case, "ib_preflight_approval", "") or "").strip())


def ib_clarify_preflight_authorized(case, kind: str) -> bool:
    """Whether the screening explicitly confirmed every preflight condition.

    This is a reporting predicate, not a gate for opening clarification. Each
    later legal action must still be supported by the applicable source.
    """
    return bool(
        ib_clarify_preflight_complete(case, kind)
        and str(getattr(case, "ib_preflight_regulation", "") or "") == "confirmed"
        and str(getattr(case, "ib_preflight_competence", "") or "") == "confirmed"
        and str(getattr(case, "ib_preflight_approval", "") or "")
            in ("approved", "not_required"))


def ib_preflight_status_label(value: str) -> str:
    """Plain-language status shown to the operator after the two-part check."""
    return {
        "confirmed": "Подтверждено нормативным PDF текущего дела",
        "not_confirmed": "По PDF не подтверждено",
        "unknown": "Не установлено по PDF; требуется источник/проверка",
        "approved": "Согласование подтверждено",
        "not_required": "Согласование не требуется",
        "not_approved": "Согласование не подтверждено",
    }.get(str(value or "").strip().lower(), "Статус не распознан")


def ib_clarify_preflight_summary(case) -> str:
    """Readable overview: regulation and competence are separate findings."""
    return "\n".join((
        "ПРЕДВАРИТЕЛЬНАЯ ПРОВЕРКА ОБРАЩЕНИЯ IB",
        "Регламент: " + ib_preflight_status_label(
            getattr(case, "ib_preflight_regulation", "")),
        "Компетенция IB: " + ib_preflight_status_label(
            getattr(case, "ib_preflight_competence", "")),
        "Согласования: " + ib_preflight_status_label(
            getattr(case, "ib_preflight_approval", "")),
        "\nСледом откроется «Уточнение» для фиксации маршрута материала. "
        "Результат проверки сам по себе не подтверждает передачу и не "
        "разрешает действие, для которого в применимом законе нет основания.",
    ))


def classify_ib_route_answer(question: str, answer: str) -> tuple[str, str]:
    """Classify an explicit answer to the first, single IB route question.

    The route is separate from competency: a recorded transfer is not proof
    that every subsequent action is authorized. Unknown/ambiguous answers stay
    unknown rather than being guessed.
    """
    q = re.sub(r"\s+", " ", str(question or "").casefold().replace("ё", "е"))
    a = re.sub(r"\s+", " ", str(answer or "").casefold().replace("ё", "е"))
    if not a or not any(marker in q for marker in ("перед", "маршрут", "переадрес", "огп")):
        return IB_ROUTE_UNKNOWN, ""
    negative = bool(re.search(
        r"(?:\bне\b.{0,50}\b(?:передач|переадресац)\w*|"
        r"\bнет\b.{0,50}\b(?:передач|переадресац)\w*|"
        r"\bпередач\w*\s+(?:еще\s+)?(?:не\s+)?(?:было|состоялась|оформлена|нет))", a))
    positive = bool(re.search(
        r"(?:(?:уже\s+)?официальн\w*\s+(?:уже\s+)?(?:перед(?:ан|ал|али|ала|ано|аны)\w*|переадресован\w*)|"
        r"передач\w*\s+(?:уже\s+)?(?:оформлен\w*|состоял\w*)|"
        r"материал\w*\s+уже\s+(?:передан\w*|поступил\w*)|"
        r"огп\b.{0,100}(?:одобрил|одобрено|согласовал).{0,100}(?:передал|переадресовал|передач)|"
        r"ходатайств\w*.{0,100}(?:одобрено|одобрен\w*).{0,100}(?:переадресован|передан|передач))", a))
    if positive and not negative:
        return IB_ROUTE_TRANSFERRED, str(answer or "").strip()
    if negative:
        return IB_ROUTE_PENDING, str(answer or "").strip()
    yes = bool(re.fullmatch(r"(?:да|да[,.! ]*(?:переадресовано|передано|одобрено)?)[.! ]*", a))
    no = bool(re.fullmatch(r"(?:нет|нет[,.! ]*(?:еще|пока)?[.! ]*|еще не|пока не)[.! ]*", a))
    if yes:
        return IB_ROUTE_TRANSFERRED, str(answer or "").strip()
    if no:
        return IB_ROUTE_PENDING, str(answer or "").strip()
    return IB_ROUTE_UNKNOWN, ""


def ib_route_from_clarify_answers(answers, known: str = "") -> tuple[str, str]:
    """Extract the route only from an explicit answer to a route question."""
    for row in answers or []:
        if not isinstance(row, dict):
            continue
        status, answer = classify_ib_route_answer(
            row.get("question", ""),
            "; ".join(str(x) for x in (row.get("chosen") or []) if str(x).strip())
            or str(row.get("own") or row.get("text") or ""))
        if status != IB_ROUTE_UNKNOWN:
            return status, answer
    # Free-text note may answer the route question, but only if it explicitly
    # says whether the transfer happened.
    return classify_ib_route_answer("статус маршрута передачи из ОГП в IB", known)


def ib_petition_route_pending(case, kind="1") -> bool:
    """True only for an IB appeal's first-step request awaiting OGP transfer."""
    if not modes.is_ib_appeal(case.case_mode()) or str(kind) != "1":
        return False
    status = str(getattr(case, "ib_route_status", IB_ROUTE_UNKNOWN) or "")
    if status == IB_ROUTE_TRANSFERRED:
        return False
    if status == IB_ROUTE_PENDING:
        return True
    node = case.clarify_node(kind) if hasattr(case, "clarify_node") else {}
    answers = [answer for round_row in (node.get("rounds") or [])
               if isinstance(round_row, dict)
               for answer in (round_row.get("answers") or [])
               if isinstance(answer, dict)]
    route, _answer = ib_route_from_clarify_answers(
        answers, str(getattr(case, "ib_route_answer", "") or ""))
    return route == IB_ROUTE_PENDING


def ib_clarify_has_unanswered_questions(case, kind="1") -> bool:
    """IB appeal step 1 has questions in its latest round not answered yet."""
    if not modes.is_ib_appeal(case.case_mode()) or str(kind) != "1":
        return False
    rounds = ogp_stages.clarify_rounds(case, kind)
    if not rounds:
        return False
    latest = rounds[-1]
    return bool(latest.get("questions")) and not str(
        latest.get("answered") or "").strip()


def ib_petition_default_slots(question) -> set[str]:
    """Fields fixed for an IB→OGP petition; these are not clarification facts."""
    text = str((question or {}).get("text") if isinstance(question, dict)
               else question or "").casefold().replace("ё", "е")
    slots: set[str] = set()
    # Only the outgoing document date is fixed; event/appeal dates remain facts.
    has_date = bool(re.search(
        r"(?<![а-яё])дат[а-яё]*(?![а-яё])|(?<![а-яё])числ[а-яё]*(?![а-яё])|"
        r"(?<![а-яё])календарн[а-яё]*(?![а-яё])", text))
    outgoing_document = bool(re.search(
        r"ходатайств|исходящ|документ|составлен|подготов\w*|оформ\w*|"
        r"направлен|запрос", text))
    date_word = r"(?<![а-яё])дат[а-яё]*(?![а-яё])"
    event_term = r"(?:событи|происшеств|обращен|преступлен|нарушен)[а-яё]*"
    event_date = bool(re.search(
        date_word + r".{0,35}" + event_term + r"|" + event_term
        + r".{0,35}" + date_word, text))
    if has_date and outgoing_document and not event_date:
        slots.add("document_date")
    return slots


def ib_petition_defaults_text(case, kind="1") -> str:
    """Known defaults for a pending OGP petition; date refreshes per request."""
    if not ib_petition_route_pending(case, kind):
        return ""
    current_date = datetime.now().strftime("%d.%m.%Y")
    return "\n".join((
        "ИЗВЕСТНЫЕ ДАННЫЕ ЗАЯВКИ (не заменяют нормативный источник):",
        f"Дата формирования: {current_date}; используй её только если поле документа требует текущую дату.",
        "Разрешение руководства FIB/IB учитывай только как внутренний факт, если он уже записан в памяти дела; оно не подтверждает внешнее правовое полномочие.",
        "Наименование материала, адресата, номер и остальные реквизиты установи по фактически приложенному нормативному PDF и текущей заявке. Не выдумывай название, номер, ссылку или должностное лицо; если PDF/данные не дают ответа, укажи пробел и запроси источник/проверку.",
        "Подготовка проекта документа не означает, что ОГП его одобрило или выполнило передачу; статус указывай только по прямому подтверждению.",
    ))


def ib_clarify_preflight_request(case: GovCase, kind: str, phase: str,
                                employee: str = "") -> str:
    """Build one ordered, read-only IB assessment request for a single phase."""
    if (not modes.is_ib(case.case_mode())
            or phase not in ("regulation", "competence")):
        return ""
    actor_label = modes.operator_role(case.case_mode(), "label")
    step_number = steps.number_by_case(case, kind)
    step_title = steps.step_title(case, kind) or _shown(case, kind)
    activity = steps.step_activity(case, kind)
    plan_row = next((row for row in case.current_plan() or []
                     if str(row.get("n") or "") == str(step_number)), {})
    if phase == "regulation":
        stage_title = "ЭТАП 1 — ТОЛЬКО ПРОВЕРКА РЕГЛАМЕНТА"
        instructions_text = (
            "Исследуй нормативные PDF, фактически приложенные к текущему делу, "
            "и определи, какие из них регулируют следующее действие. Укажи "
            "точные реквизиты/страницу и содержание только из найденного текста. "
            "Не выводи требования, ограничения, полномочия или согласования из "
            "памяти, старых примеров, инструкций либо имени файла. Не делай вывод "
            "о компетенции IB: это отдельная тема. Статус «ПОДТВЕРЖДЁН» ставь "
            "только если текст PDF прямо подтверждает вывод; «НЕ ПОДТВЕРЖДЁН» — "
            "если текст ему противоречит; «НЕ УСТАНОВЛЕН» — если PDF отсутствует, "
            "нечитаем или не разрешает вопрос. Для последнего случая укажи, какой "
            "источник или проверка нужны; не угадывай норму/трактовку.")
        status_line = "Статус регламента: ПОДТВЕРЖДЁН | НЕ ПОДТВЕРЖДЁН | НЕ УСТАНОВЛЕН"
        evidence_line = "Источник и применимое содержание: <точные реквизиты/страница и что прямо подтверждено; либо пробел/нужный источник>"
        competence_line = "На этом этапе компетенцию IB НЕ оценивать."
        approval_line = "Установленное регламентом обязательное согласование: <требуется / не требуется / не установлено>"
    else:
        stage_title = "ЭТАП 2 — ТОЛЬКО ПРОВЕРКА КОМПЕТЕНЦИИ И СОГЛАСОВАНИЙ"
        instructions_text = (
            "Только после предыдущей проверки исследуй фактически приложенные "
            "нормативные PDF и установи, что они прямо говорят о компетенции, "
            "полномочиях, субъекте/предмете, условиях, процедуре, согласованиях "
            "и участии других органов. Не выводи наличие компетенции только из "
            "маршрута передачи, названия подразделения или общей задачи; не "
            "смешивай предметную компетенцию с полномочием на конкретное действие. "
            "Статус «ПОДТВЕРЖДЕНА» ставь только при прямом подтверждении PDF; "
            "«НЕ ПОДТВЕРЖДЕНА» — при прямом противоречии/запрете; «НЕ УСТАНОВЛЕНА» "
            "— если источник отсутствует, нечитаем или не разрешает вопрос. "
            "Укажи реквизиты и фрагмент PDF либо конкретный пробел; не угадывай "
            "правовую трактовку или полномочие.")
        status_line = "Статус компетенции IB: ПОДТВЕРЖДЕНА | НЕ ПОДТВЕРЖДЕНА | НЕ УСТАНОВЛЕНА"
        evidence_line = "Источник и содержание нормы: <точные реквизиты/страница и что прямо подтверждено; либо пробел/нужный источник>"
        approval_line = "Статус обязательных согласований: НЕ ТРЕБУЮТСЯ | ПОДТВЕРЖДЕНЫ | НЕ ПОДТВЕРЖДЕНЫ | НЕ УСТАНОВЛЕНЫ"
        competence_line = (
            "РЕЗУЛЬТАТ ПРЕДЫДУЩЕГО ЭТАПА (не меняй и не повышай его статус):\n"
            + str(getattr(case, "ib_preflight_report", "") or "")
            + "\nРезультат предварительной проверки — информирование перед окном "
              "«Уточнение», а не блокировка самого уточнения. Он не подтверждает "
              "маршрут. После уточнения предлагай только действия, прямо "
              "разрешённые применимым законом; неподтверждённое полномочие не "
              "обходи и не подменяй фактом передачи.")
    lines = [
        f"ЗАЯВКА IB — ПРЕДВАРИТЕЛЬНЫЙ ФИЛЬТР ПЕРЕД УТОЧНЕНИЕМ — {steps.caption_by_case(case, kind)}",
        f"{actor_label}: {employee}" if employee else "",
        "",
        stage_title,
        instructions_text,
        "",
        "Никаких следственных действий, возбуждения/принятия дела, запросов "
        "доказательств, допросов, ордеров или ходатайств не оформляй. Не "
        "задавай вопросы сотруднику и не печатай план цепочки. Ходатайство, "
        "передачу или иной вариант нельзя предлагать, если прямая правовая "
        "опора и компетенция не подтверждены приложенной базой.",
        competence_line,
        "",
        "ФОРМАТ — один блок, строго с этими строками:",
        IB_CLARIFY_PREFLIGHT_START,
        status_line,
        evidence_line,
        approval_line,
        IB_CLARIFY_PREFLIGHT_END,
        "",
        "Факты ниже — только факты дела, не источник права. Источник права — "
        "исключительно приложенная актуальная PDF-база.",
        str(case.appeal_raw or "").strip(),
        "",
        f"ТЕКУЩИЙ ШАГ: {step_number}. {step_title}",
        f"ДЕЙСТВИЕ ИЗ ПЛАНА: {activity or plan_row.get('activity', '') or step_title}",
        f"ОБОСНОВАНИЕ ИЗ ПЛАНА: {plan_row.get('why', '')}",
        "",
        "УЖЕ ЗАФИКСИРОВАННЫЕ РЕШЕНИЯ И МАРШРУТ (не стирай и не "
        "переинтерпретируй как доказательство компетенции):",
        f"Исход/статус обращения: {getattr(case, 'outcome', '')} / {getattr(case, 'status', '')}",
        f"Маршрут IB: {getattr(case, 'ib_route_status', IB_ROUTE_UNKNOWN)}; "
        f"ответ сотрудника: {getattr(case, 'ib_route_answer', '')}",
        f"Ходатайство о собственном производстве: подано={bool(getattr(case, 'ib_petition_issued', False))}; "
        f"одобрено={bool(getattr(case, 'ib_petition_approved', False))}",
        f"Реквизиты передачи: документ={getattr(case, 'transfer_document_number', '')}; "
        f"дело={getattr(case, 'transfer_case_number', '')}",
        f"Источник дела: {getattr(case, 'source', '')}; документ источника: "
        f"{getattr(case, 'source_document', '')}",
        ogp_stages.context_block(case, kind),
    ]
    if modes.is_ib_appeal(case.case_mode()):
        lines.extend(["", "МАРШРУТ IB ИЗ ДЕЛА:",
                      f"Статус: {getattr(case, 'ib_route_status', IB_ROUTE_UNKNOWN)}",
                      f"Ответ сотрудника: {getattr(case, 'ib_route_answer', '')}"])
    return "\n".join(line for line in lines if line is not None).rstrip() + "\n"


def intake_request(case: GovCase, prosecutor: str = "",
                   mode: str = "", round2: bool = False,
                   redirect_check: bool = False) -> str:
    """Текст запроса в чат: «проверь обращение и скажи, принято или отказано».

    Формат ответа задан жёстко: клиент читает служебный блок, а не
    рассуждения. Всё остальное ИИ пишет по промту.

    v80 (пункт 4.1): в режиме постановления прокурора обращения гражданина
    нет — прокурор описал ситуацию сам, поэтому заявка говорит о полноте
    описания ситуации. Служебные маркеры блоков ответа не меняются: их читает
    разбор клиента в обоих режимах.
    """
    mode = mode or case.case_mode()
    # v87.1 (`gmodes_unbound_fix` распространён на все модули продукта):
    # локальный импорт убран — модульный `gov_modes as modes` уже есть.
    if modes.is_decree(mode):
        # v81 (`no_intake_gap_round`): приёма обращения в надзорном режиме
        # больше нет — заявка проверки полноты и цепочки.
        return gap_request(case, prosecutor, round2=round2)
    # v87.1 (работа над ошибками): ниже — язык рассмотрения обращения.
    # IB review использует отдельные критерии компетенции и не должен
    # наследовать формулировку Government о принятии в ОГП.
    ib_appeal = modes.is_ib_appeal(mode) and not redirect_check
    operator_role = modes.operator_role(mode, "genitive")
    pre_step_observations = str(getattr(case, "pre_step_observations", "") or "").strip()
    lines = [
        # v88 (решение `flat_chain`): первый шаг рассмотрения обращения —
        # решение по обращению, поэтому шапка говорит «Шаг 1».
        f"ЗАЯВКА НА ПРОВЕРКУ ОБРАЩЕНИЯ ({steps.caption_of(1).upper()})",
        "",
        f"НАБЛЮДЕНИЯ {operator_role.upper()} ДО ШАГА 1:",
        pre_step_observations or "не предоставлены; отдельно не додумывай",
        "Считай эти наблюдения исходными версиями, а не подтверждёнными "
        "фактами: независимо проверь их по материалам и PDF, различай "
        "подтверждённое, сообщённое и неизвестное. Не приписывай наблюдения "
        "заявителю и не подменяй ими содержание доказательств.",
        "",
        ("Проведи только предварительную проверку обращения для Intelligence "
         "Branch: установи подтверждённый маршрут материала, проверь его "
         "оформление и оцени компетенцию IB по изложенным фактам. Эта проверка "
         "не является принятием к производству. Не применяй Регламент ОГП как "
         "основание решения. Санкцию не назначай, уголовное дело не возбуждай."
         if ib_appeal else
         "Проверь обращение по Регламенту подачи обращений и скажи, "
         "принимается оно к производству Офиса Генерального прокурора или в "
         "принятии отказывается. Оценивай ТОЛЬКО само обращение и его форму: "
         "личность заявителя, предмет обращения, описание события, дата и "
         "время, нарушитель, доказательства, подпись и расшифровка. Санкцию не "
         "назначай, уголовное дело не возбуждай."),
        "",
        # v44: варианты решения перечислены БЕЗ шаблона «Состояние: …».
        # Раньше строка «Если есть основание для отказа — состояние «Отказано»»
        # заставляла разбор считать СВОЮ заявку ответом ИИ с отказом.
        ("Установи только, какие сведения о форме, маршруте и компетенции IB "
         "уже подтверждены, что остаётся неизвестным и какие законные следующие "
         "действия возможны. Не выдавай предварительную проверку за принятие "
         "к производству; не отказывай без конкретного основания из PDF. Если "
         "недостаёт фактов или правового критерия, запроси уточнение."
         if ib_appeal else
         "Реши, подлежит ли обращение принятию по форме и Регламенту, и "
         "укажи решение служебной строкой (см. ниже). Если вопрос не нашего "
         "ведомства — укажи адресата. Если обращение отозвано или утратило "
         "предмет — так и укажи."),
        "",
        # v44: в заявке НЕТ служебных маркеров ответа. Раньше описание
        # формата печаталось теми же строками, что и настоящий ответ
        # («===ПРОВЕРКА ОБРАЩЕНИЯ===», «Состояние: Принято или Отказано»,
        # «===КОНЕЦ ПРОВЕРКИ===»), и клиент принимал СВОЮ заявку за ответ ИИ:
        # разбор возвращал «Отказано» с основанием «норма Регламента с номером
        # статьи…». Теперь формат описан словами, без маркеров.
        # v44: НИ ОДНОЙ строки-маркера ответа в заявке быть не должно —
        # иначе клиент принимает свою заявку за готовый ответ ИИ.
        "Ответь строго служебными блоками, без вступлений и без описания "
        "вложений. Начни ответ маркером проверки обращения (он задан в "
        "промте), затем строки «Состояние:», «Основание:», «Вид решения:», "
        "«Что проверить:», затем маркер окончания проверки. Если обращение "
        "принято — следом напечатай блоки вариантов цепочки этапа 2 и блок "
        "рекомендаций, и ТОЛЬКО В САМОМ КОНЦЕ — маркер окончания ответа. "
        "Маркер окончания ответа печатай один раз и последним: всё, что "
        "напечатано после него, клиент отбрасывает.",
        # v62 (замечание пользователя): состояний этапа 1 ровно три, и этого
        # достаточно: «недостатки» и «прекращение» из прежней схемы не
        # открывают работу, поэтому для нас это отказ.
        f"В служебной строке состояния укажи ровно одно слово-решение: "
        f"{INTAKE_ACCEPTED}, {INTAKE_REFUSED} или {INTAKE_REDIRECTED}.",
        # v74: «статьи 16» и «статьи 19» Регламента подачи обращений в базе от
        # 30.11.2026 нет — Регламент переиздан. Номеров норм в заявке клиент
        # больше не печатает вовсе: база внутри файла, который уходит ИИ, и
        # реквизиты называет ИИ, прочитав его (см. `law_refs.law_source_note()`:
        # имя вложения — из выбранного промта, а не зашитое «ЗБ.pdf»).
        (f"Используй {INTAKE_ACCEPTED}, {INTAKE_REFUSED} или "
         f"{INTAKE_REDIRECTED} только как техническое значение поля состояния, "
         "а не как самостоятельное правовое основание. Определи применимое "
         "решение/статус по материалам и нормативным PDF, фактически приложенным "
         "к текущему маршруту. Не переноси полномочия, условия или перечень "
         "решений из памяти/инструкции/примера. Если PDF отсутствует, нечитабелен "
         "или не подтверждает вывод, укажи пробел и запроси источник/проверку; "
         "не выдавай неподтверждённый статус за установленный."),
        ("В строке «Основание:» укажи точную норму и страницу/место в PDF, "
         "если их можно достоверно определить. Различай регистрацию "
         "поступившего материала, процессуальный статус и разрешение каждого "
         "последующего действия. Если PDF отсутствует или не подтверждает "
         "вывод, явно укажи пробел, не выдумывая основание."),
        # v74: реквизиты норм приходят из приложенного файла базы. Без блока ИИ
        # v74: источник норм — приложенный файл базы (`ЗБ.pdf`, который
        # клиент делает из `основной источник комплекта` и отправляет ИИ как вложение). Клиент
        # базу НЕ разбирает (решение пользователя: «этот файл отправляется ИИ,
        # ничего из него разбирать не нужно, главное сослаться, что нормы
        # написаны в приложенном файле»), поэтому строка ссылается на сам файл и
        # задаёт СМЫСЛ того, что в нём найти, — якорь `intake_short`: форма
        # обращения, сроки, четыре решения, основания отказа, обжалование.
        # Номера норм называет ИИ, прочитав файл.
        #
        # ДВА ограничения на формулировки (оба закрыты тестами v44):
        # 1. словосочетание «проверка обращения» писать НЕЛЬЗЯ — `has_intake_block`
        #    убирает пробелы и дефисы, и «форма и проверка обращения»
        #    превращается в маркер ответа «ПРОВЕРКА ОБРАЩЕНИЯ»;
        # 2. блок печатается ОДНОЙ строкой и со словом «этап 1» в именительном
        #    падеже — тогда `_is_state_menu` признаёт строку описанием формата.
        #    Напиши «для этапа 1» или разбей на строки «отказ: …»,
        #    «прекращение: …» — и `parse_intake_answer` прочитает собственную
        #    заявку как ответ ИИ «Отказано». `law_refs.law_source_note()` начинается
        #    с «НОРМЫ — В ПРИЛОЖЁННОМ ФАЙЛЕ (этап 1):» — маркер на месте.
        ("Проверь только нормативные PDF, фактически приложенные к текущему "
         "маршруту IB. По ним установи применимые требования, предметную "
         "компетенцию, полномочия и процедуру; не используй инструкцию как "
         "источник права и не выдумывай реквизиты. Если PDF отсутствует или "
         "нужное положение в нём не найдено — явно укажи пробел и запроси "
         "источник/проверку."
         if ib_appeal else
         law_refs.law_source_note() + " Найти: "
         + law_refs.request_anchor("intake_short") + "."),
        # v49: реквизиты обращения определяет ИИ — он же присылает их
        # ключевыми словами, и клиент подставляет их в форму постановления.
        # Строка задана без двоеточий, чтобы собственная заявка не выглядела
        # готовым ответом (v44): значения приходят только от ИИ.
        "Дополнительно к служебным строкам перечисли реквизиты обращения "
        "ключевыми словами по одному в строке — заявитель, ID заявителя, "
        "представитель заявителя, нарушитель, удостоверение нарушителя, "
        "организация нарушителя, дата и время события, предмет обращения, "
        "дата обращения. Значения бери только из текста обращения.",
        "",
        # v60: ТЗ — «ИИ в зависимости от ситуации анализирует, что необходимо
        # сделать по описанному… выстроить цепочку действий сразу». Поэтому
        # вместе с решением «Принято» ИИ присылает план этапа 2: конкретные
        # постановления по порядку. Клиент показывает их списком в GUI.
        # v62 (замечание пользователя): «пусть ИИ даёт минимум 3 цепочки,
        # которые предлагаются пользователю на выбор».
        # v66 (решение пользователя): не «минимум три», а ОБЪЕКТИВНЫЙ минимум —
        # «если ситуация предвещает 1-2 ситуации или 3-4 и далее, то пусть так
        # и будет. Незачем ограничиваться 3 цепочками. Может быть будет всего
        # 1 цепочка».
        ("ЕСЛИ обращение принято IB к собственному производству — предложи "
         "варианты последовательности действий только в пределах полномочий, "
         "оснований и процедуры, подтверждённых PDF текущего маршрута IB. "
         "Не добавляй действие только потому, что оно встречалось в инструкции, "
         "прошлом деле или примере; не выдумывай альтернативы ради количества."
         if ib_appeal else
         "ЕСЛИ текущая заявка предусматривает план — предложи варианты "
         "последовательности действий, которые прямо разрешены и обоснованы "
         "фактически приложенными нормативными PDF. Не используй заранее "
         "заданный каталог мер и не считай действие доступным без подтверждения "
         "его вида, полномочия, основания и процедуры. Не выдумывай варианты "
         "ради количества и не исключай подтверждённые варианты. Сохраняй "
         "буквенные обозначения цепочек и поля формата заявки."),
        # v67 (выгрузка «Постановлени_67.7z», решение пользователя `both`):
        # заявка говорила «точные маркеры заданы в промте», и ИИ напечатала
        # блок своими заголовками — «ЦЕПОЧКА ЭТАПА 2» / «ВАРИАНТ A — …» /
        # «КОНЕЦ ЦЕПОЧКИ ЭТАПА 2». Разбор дал ноль вариантов (`work_chains=[]`,
        # `gov.intake.incomplete chains=0`), этап 2 не открылся. Поэтому
        # маркеры приводятся в заявке ДОСЛОВНО — строку за строкой, с
        # требованием скопировать их посимвольно и не подменять своими словами.
        "Блок вариантов напечатай строго этими маркерами. Скопируй каждую "
        "строку ПОСИМВОЛЬНО: ровно три «=» по краям, двоеточие после буквы, "
        "никаких своих заголовков — слова «вариант», «цепочка этапа» в "
        "маркерах не пиши:",
        "===ЦЕПОЧКИ ЭТАПА 2===",
        "===ЦЕПОЧКА A: <короткое название пути, 2-5 слов>===",
        "ЗАЧЕМ: <чем этот путь лучше остальных и чем рискует>",
        "1. <Название постановления> — <вид деятельности> — ЗАЧЕМ: <зачем "
        "нужен этот шаг>",
        "2. <Название постановления> — <вид деятельности> — ЗАЧЕМ: <зачем "
        "нужен этот шаг>",
        "===ЦЕПОЧКА B: <короткое название пути>===",
        "ЗАЧЕМ: <то же по второму пути>",
        "1. <Название постановления> — <вид деятельности> — ЗАЧЕМ: <зачем "
        "нужен этот шаг>",
        "===КОНЕЦ ЦЕПОЧЕК===",
        "Между маркерами — только строки варианта: буква и название в "
        "«===ЦЕПОЧКА A: …===», строка «ЗАЧЕМ:», затем по одному постановлению "
        "в строке: номер, название постановления, через тире — вид "
        "деятельности и «ЗАЧЕМ:» зачем этот шаг нужен. Комментариев, "
        "пояснений и пустых строк с текстом "
        "внутри блока не добавляй. Если обращение не принято (отказ или "
        "переадресация) — блоков цепочек не печатай.",
    ]
    if redirect_check:
        lines.extend([
            "",
            "ПРОВЕРКА ПЕРЕД ПЕРЕАДРЕСАЦИЕЙ В INTELLIGENCE BRANCH.",
            "Пока не создавай постановление о переадресации и не передавай материал. "
            "Установи условия и порядок такой передачи только из нормативных PDF, "
            "фактически приложенных к текущему делу. Проверь каждый найденный "
            "критерий по тексту PDF и фактам; не вводи закрытый список критериев "
            "и не считай полномочие подтверждённым по памяти. Если PDF отсутствует, "
            "нечитаем или критерий не установлен, обозначь пробел и не выдавай "
            "неподтверждённую передачу за состоявшуюся.",
            "Сохрани предусмотренные интерфейсом строки «Форма обращения: …» и "
            "«Компетенция IB: …» как поля отчёта; положительное значение ставь "
            "только если это прямо подтверждено текущим PDF. Дополнительно выведи "
            "одну строку «Переадресация IB: ПОДТВЕРЖДЕНА | НЕ ПОДТВЕРЖДЕНА | "
            "НЕ УСТАНОВЛЕНА» и одну строку «Основание переадресации: …» с "
            "точной ссылкой/страницей из приложенного PDF или пояснением пробела. "
            "Положительный статус без такого основания запрещён. Не выводи "
            "официальный статус передачи из предположения; заверши ответ маркером окончания.",
        ])
    elif modes.is_ib_appeal(mode):
        lines.extend([
            "",
            "МАРШРУТ FIB / INTELLIGENCE BRANCH — это отдельная рабочая цепочка IB, не маршрут ОГП.",
            "Предварительная оценка регламента и компетенции сохранена ниже; "
            "она не заменяет фактический статус маршрута или проверку полномочий. "
            "Не указывай, что ОГП одобрило/переадресовало материал, без прямого "
            "подтверждения. До подтверждения факта передачи не оформляй документы "
            "как исходящие от IB. Подтверждение передачи открывает только "
            "соответствующий интерфейсный шаг и не доказывает правовое основание "
            "каждого последующего действия; проверяй его отдельно по текущему PDF.",
            "Каждый следующий документ/шаг должен иметь отдельное основание и "
            "порядок в приложенном PDF. Если норма прямо исключает компетенцию IB "
            "или запрещает действие, не обходи запрет: останови именно это "
            "действие и укажи подтверждённый законом дальнейший вариант.",
            "Если переадресация не подтверждена, не добавляй автоматически "
            "ходатайство о передаче. Предлагай его только если нормативный PDF "
            "текущего дела прямо подтверждает право, основание и процедуру подачи; "
            "иначе отметь пробел и запроси источник/проверку. Не утверждай, что "
            "ОГП уже одобрило передачу. Не спрашивай повторно о внутреннем "
            "разрешении руководства FIB/IB, если эта проверка уже пройдена как "
            "факт; не подменяй им законное полномочие.",
            "В ответе укажи ровно одну строку маршрута: «Маршрут материала IB: "
            "ОФИЦИАЛЬНО ПЕРЕДАН», если пользователь подтвердил оформленную "
            "передачу; «Маршрут материала IB: ПЕРЕДАЧА НЕ ПОДТВЕРЖДЕНА», если "
            "передачи нет; либо «Маршрут материала IB: НЕ УСТАНОВЛЕН», если "
            "ответ неясен. Следующей строкой укажи «Ответ сотрудника IB о "
            "маршруте: <кратко и без искажения передай ответ пользователя>». "
            "Не выводи официальный статус из предположения. Решение о входной "
            "регистрации материала, принятии к производству и возбуждении дела — "
            "разные статусы.",
            "При состоянии «Отказано» блоки цепочек не печатай. По решению "
            "пользователя кнопкой «Отказать» дело закрывается без отдельного "
            "отказного постановления.",
        ])
    if prosecutor:
        lines.insert(2, f"{modes.operator_role(case.case_mode(), 'label')}: {prosecutor}")
        lines.insert(3, "")
    if case.appeal_number:
        lines.insert(2, f"Номер обращения: {case.appeal_number}")
    # v50 (замечание пользователя): «текст обращения экспортируй в файл
    # „Обращение.txt" и экспортируй его в ИИ, минимум текста в поле запроса».
    # Сам текст обращения в заявку больше НЕ попадает — он приходит отдельным
    # вложением (ai_request.APPEAL_FILE_NAME), а здесь остаётся только ссылка
    # на файл и напоминание формата.
    lines.append("")
    # v87.1: ветка «Описание ситуации.txt» здесь была мёртвой — вложение
    # надзорного режима описывает `gap_request`, куда режим уходит раньше.
    lines.append(("ОБРАЩЕНИЕ — во вложении «Обращение.txt» (текст целиком); "
                  "оцени его по процедуре и компетенции IB."
                  if ib_appeal else
                  "ОБРАЩЕНИЕ ГРАЖДАНИНА — во вложении «Обращение.txt» "
                  "(текст целиком, форма ОГП)."))
    lines.append("Читай обращение из этого файла, служебный блок проверки "
                 "верни по формату промта.")
    if modes.is_ib_appeal(mode) and case.ib_route_status != IB_ROUTE_UNKNOWN:
        route_label = ("ОФИЦИАЛЬНО ПЕРЕДАНО (подтверждено ответом сотрудника IB)"
                       if case.ib_route_status == IB_ROUTE_TRANSFERRED else
                       "ПЕРЕДАЧА НЕ ПОДТВЕРЖДЕНА; запрос/ходатайство ещё не означает "
                       "что передача состоялась")
        lines.append("Зафиксированный ответ о маршруте материала: " + route_label
                     + (". Ответ сотрудника: " + str(case.ib_route_answer or "").strip()
                        if case.ib_route_answer else "."))
        if case.ib_route_status == IB_ROUTE_TRANSFERRED:
            lines.append("Переадресация подтверждена сотрудником IB: не создавай "
                         "повторное ходатайство и не требуй приложенного файла. "
                         "Продолжай цепочку с отдельной проверкой полномочия на "
                         "каждое действие.")
    if (modes.is_ib_appeal(mode)
            and ib_clarify_preflight_complete(case, "1")):
        lines.extend([
            "",
            "РЕЗУЛЬТАТ ПРЕДВАРИТЕЛЬНОЙ ПРОВЕРКИ (информация, не повторяй и "
            "не меняй без новой нормы):",
            "Регламент: " + ib_preflight_status_label(case.ib_preflight_regulation),
            "Компетенция IB: " + ib_preflight_status_label(case.ib_preflight_competence),
            "Обязательные согласования: " + ib_preflight_status_label(case.ib_preflight_approval),
            str(case.ib_preflight_report or ""),
            "Дальнейшие действия оценивай отдельно по приложенному PDF; "
            "отрицательный/неизвестный предварительный статус не отменяет "
            "фиксацию официально поступившего материала, но не разрешает действие "
            "без конкретного правового основания.",
        ])
    transfer_source = str(getattr(case, "source", "") or "").strip().lower()
    transfer_path = Path(str(getattr(case, "source_document", "") or ""))
    transfer_verified = (transfer_source in ("government_transfer", "ogp_transferred")
                         and transfer_path.is_file())
    if (modes.is_ib_appeal(mode) and not transfer_verified
            and case.ib_route_status == IB_ROUTE_UNKNOWN):
        lines += [
            "",
            "ПЕРВЫЙ ОТВЕТ ОБЯЗАТЕЛЬНО — только уточнение маршрута, без "
            "служебного блока проверки и без плана. Спроси сотрудника IB "
            "дословно: «ОГП одобрило ходатайство и переадресовало обращение "
            "в IB?» Достаточно прямого ответа сотрудника; не требуй отдельный "
            "файл или его реквизиты. Остановись и дождись ответа. Если ответ "
            "«да», продолжай без ходатайства; если «нет», добавь ходатайство "
            "первым изменяемым шагом, но не блокируй остальную цепочку. Не "
            "спрашивай о внутреннем разрешении руководства — оно считается "
            "полученным.",
        ]
    if modes.is_ib_appeal(mode) and transfer_verified:
        lines.append("Материал поступил по документально подтверждённой "
                     "официальной передаче. Это только входной маршрут: "
                     "поступление материала не означает принятия к производству "
                     "или возбуждения дела; не создавай повторное ходатайство о "
                     "передаче. Каждое дальнейшее действие требует отдельного "
                     "основания из приложенного PDF.")
        transfer_path = Path(str(getattr(case, "source_document", "") or ""))
        try:
            transfer_text = transfer_path.read_text(encoding="utf-8") if transfer_path.is_file() else ""
        except Exception:
            transfer_text = ""
        if transfer_text:
            lines += ["", "ТЕКСТ ДОКУМЕНТА ПЕРЕДАЧИ (для проверки реквизитов):",
                      transfer_text, "КОНЕЦ ДОКУМЕНТА ПЕРЕДАЧИ."]
    # v86 (п.2): как и в заявке цепочки, блока «Направление дела» здесь
    # больше нет (решение `remove_all_harvest_from_clarify`).
    return "\n".join(lines).rstrip() + "\n"



def stage1_redirect_action(case: GovCase) -> str:
    """Return ``clarify``, ``answer``, or ``commit`` for the redirect button."""
    if case is None:
        return "clarify"
    if not bool(getattr(case, "redirect_clarify_pending", False)):
        # Older cases may predate the adaptive clarification flag. Opt this
        # route decision into the existing round store rather than leaving the
        # requested clarification unpersisted.
        case.adaptive = True
        case.redirect_clarify_pending = True
        return "clarify"
    if ogp_stages.clarify_open_round(case, "1"):
        return "answer"
    data = case.clarify_node("1")
    enough_ai = bool(data.get("enough_ai"))
    has_completed_clarification = (
        bool(ogp_stages.clarify_rounds(case, "1"))
        and ogp_stages.clarify_closed(case, "1")) or enough_ai
    if not has_completed_clarification:
        return "clarify"
    case.redirect_clarify_pending = False
    return "commit"


def seed_document_author_fields(doc, defaults: dict, mode="") -> None:
    """Fill missing signature fields from the active template before a request snapshot.

    Automatic stage-one document requests do not necessarily have a form
    document as their base. Seed only absent values (and the model's generic
    role placeholder) so an existing user-edited signature remains intact.
    """
    if doc is None or not isinstance(defaults, dict):
        return
    role_placeholder = modes.operator_role(mode, "label")
    for field in ("author_name", "author_rank", "author_id"):
        value = _clean(defaults.get(field, ""))
        current = _clean(doc.get(field, ""))
        if value and (not current or
                      (field == "author_rank" and current == role_placeholder)):
            doc.set(field, value)


def node_request(case: GovCase, kind, prosecutor: str = "") -> str:
    """Заявка в ИИ по конкретному узлу: этап 1, подэтап 2.N или этап 3 (v62).

    Пользователь: «чтобы ИИ помнила, что она до этого отвечала… работая на
    этапе 2.3, в ИИ внутри документа (.txt) отсылается информация из поля
    „Обращение", ответ по „Этап 1", ответ по „Этап 2.1", „Этап 2.2"». Поэтому
    в заявку идёт весь `ogp_stages.context_block`, а под ним — задача узла и
    поле 1 (что стало известно).
    """
    parsed = ogp_stages.parse_node(kind)
    etap, step = parsed["etap"], parsed["step"]
    node = case.work_node(kind)
    user_input = str(node.get("input", "") or "").strip()
    lines: list = []
    if etap == 1:
        # v87.1 (дефект 13): режим передаётся явно — без него заявка
        # проверки ситуации надзорного режима печаталась языком
        # рассмотрения обращения (`intake_request` уходит в `gap_request`
        # только по явному режиму).
        return intake_request(case, prosecutor, case.case_mode())
    if (etap == 2 and modes.is_ib_appeal(case.case_mode())
            and not ogp_stages.step_requires_document(
                next((row for row in case.current_plan()
                      if int(row.get("n") or 0) == step), {}))):
        return ""
    # v87 (`request_first_line_decree`, решение пользователя `new_line`):
    # первая строка заявки — в языке режима: в надзорном режиме обращения нет,
    # поэтому «ЗАЯВКА НА ПОСТАНОВЛЕНИЕ ПРОКУРОРА (этап 1.1)», а номер этапа —
    # как в окне. Промт 1.52 знает эту строку как синоним обработчика
    # документа надзорного режима.
    # v88 (решение `flat_chain`): первая строка заявки называет ШАГ, а не этап.
    if modes.is_ib(case.case_mode()):
        lines.append(f"ЗАЯВКА НА ПОСТАНОВЛЕНИЕ IB "
                     f"({_step_word(case, kind).upper()})")
    elif modes.is_decree(case.case_mode()):
        lines.append(f"ЗАЯВКА НА ПОСТАНОВЛЕНИЕ ПРОКУРОРА "
                     f"({_step_word(case, kind).upper()})")
    else:
        lines.append("ЗАЯВКА НА ПОСТАНОВЛЕНИЕ ПО ОБРАЩЕНИЮ "
                     f"({_step_word(case, kind).upper()})")
    lines.extend(_number_lines(case, kind))
    lines.extend(criminal_case_number_lines(case))
    lines.extend(dossier_number_lines(case, kind))
    if prosecutor:
        lines.append(f"{modes.operator_role(case.case_mode(), 'label')}: {prosecutor}")
    lines.append("")
    lines.append(ogp_stages.context_block(case, kind))
    if etap == 2:
        current = {}
        for item in case.work_plan or []:
            if int(item.get("n") or 0) == step:
                current = item
                break
        total = len(case.work_plan or [])
        petition_step = bool(
            modes.is_ib_appeal(case.case_mode()) and current
            and GovCase._ib_is_petition_step(current))
        route_confirmed = str(case.ib_route_status or "") == IB_ROUTE_TRANSFERRED
        if petition_step:
            lines.append("ЗАДАЧА: подготовь только ходатайство ОГП о передаче "
                         "обращения в IB как отдельный шаг цепочки. Это не "
                         "постановление IB и не подтверждение состоявшейся передачи.")
        elif modes.is_ib_appeal(case.case_mode()) and not route_confirmed:
            lines.append(f"ЗАДАЧА: обработай шаг «{current.get('title', '')}» "
                         "только как внутреннюю работу по цепочке; постановление "
                         "не формируй и не выдавай.")
        else:
            lines.append(f"ЗАДАЧА: вынеси постановление {_step_word(case, f'2.{step}')} "
                         f"цепочки из {total} шагов — «{current.get('title', '')}».")
        if (modes.is_ib_appeal(case.case_mode()) and step == 1
                and "собственному производству" in str(current.get("title", "")).lower()):
            lines.append("Это постановление о принятии обращения к собственному "
                         "производству IB. Оно следует после одобрения ходатайства; "
                         "ходатайство и проверку не повторяй.")
        elif modes.is_ib(case.case_mode()):
            lines.append("Это самостоятельное действие Intelligence Branch. "
                         "Адаптируй документ и оставшиеся шаги только к компетенции "
                         "и процессам IB; не используй передачу в ОГП.")
        # v88 (решение `ai_named_steps`): вид деятельности шага называет ИИ —
        # клиент возвращает его в заявке дословно, как получил в плане.
        activity = str(current.get("activity", "") or "").strip()
        if activity:
            lines.append(f"ВИД ДЕЯТЕЛЬНОСТИ НА ЭТОМ ШАГЕ: {activity}")
        if current.get("why"):
            lines.append(f"ЗАЧЕМ ЭТОТ ШАГ: {current.get('why')}")
        lines.append(f"ВАРИАНТ ЦЕПОЧКИ: {case.work_letter} — "
                     f"{case.active_chain().get('title', '')}")
        if user_input:
            lines.append("")
            lines.append(f"ЧТО СТАЛО ИЗВЕСТНО (ввод {modes.operator_role(case.case_mode(), 'genitive')}, учти обязательно):")
            lines.append(user_input)
        lines.append("")
        # v91 (`service_line`): прежняя строка «В резолюции однозначно скажи,
        # выполнен ли шаг (истребовать / вызвать / установлено / подтверждено)
        # или нет…» уводила служебную фразу в ПЕРВЫЙ пункт резолюции
        # постановления (выгрузка «Постановление_91.7z», шаг 2). Итог шага
        # теперь печатается служебным блоком после постановления.
        lines.append("Вынеси РОВНО этот документ и не подменяй его "
                     + ("иным постановлением или итоговым решением по делу."
                        if _decree(case) else
                        "итоговым решением по обращению."))
        lines.extend(_facts_lines(case, stage_meta(STAGE_MEASURE)))
    elif _decree(case):
        criminal_started = criminal_case_initiated(case)
        lines.append("ЗАДАЧА: прими ИТОГОВОЕ решение по существу надзорных "
                     f"материалов — это «{steps.row_label(case, '3')}».")
        if criminal_started:
            scope = ("Связанная уголовная ветвь содержит отдельное выданное "
                     "постановление о возбуждении. Не прекращай эту ветвь в "
                     "документе по надзорным материалам без самостоятельного "
                     "основания, компетенции и отдельного решения.")
        else:
            scope = ("Не прекращай уголовное дело и не считай его возбужденным: "
                     "упомянутый или зарезервированный номер, в том числе из "
                     "плана либо обращения ОГП, не доказывает возбуждение; "
                     "выданного постановления о возбуждении в связанной ветви нет.")
        lines.append("Заверши только надзорную проверку. " + scope + " "
                     "Обоснуй итог нормой из приложенного PDF.")
    else:
        criminal_started = criminal_case_initiated(case)
        lines.append("ЗАДАЧА: прими ИТОГОВОЕ решение по обращению — это "
                     f"«{steps.row_label(case, '3')}».")
        scope = "Закрой только производство по обращению и прокурорскую проверку. "
        if criminal_started:
            scope += ("Связанная уголовная ветвь имеет отдельно выданное "
                      "постановление о возбуждении; не прекращай её в документе "
                      "по обращению без самостоятельного основания, компетенции "
                      "и отдельного решения.")
        else:
            scope += ("Не упоминай прекращение уголовного дела и не считай его "
                      "возбужденным: упомянутый или зарезервированный номер, в "
                      "том числе из плана либо обращения ОГП, не доказывает "
                      "возбуждение; выданного постановления о возбуждении в "
                      "связанной ветви нет.")
        lines.append(scope + " Обоснуй итог материалами и нормой из PDF.")
        if user_input:
            lines.append("")
            lines.append("ЧТО ДОБАВИЛ ПРОКУРОР (учти обязательно):")
            lines.append(user_input)
    # v91 (`service_line`): итог шага — служебным блоком ПОСЛЕ постановления;
    # на последнем шаге по существу в нём же строка нужности итогового «Дела».
    # Узлу описания ситуации (`etap == 1`) блок не запрашивается: его ответ —
    # служебный блок проверки, а не постановление.
    if etap != 1:
        lines.extend(step_outcome_lines(case, kind, last=etap != 2))
    lines.extend(_facts_lines(case, stage_meta(STAGE_CLOSE)))
    lines.append("")
    lines.append(doc_placeholder())
    return "\n".join(lines).rstrip() + "\n"


def criminal_case_number_lines(case: GovCase) -> list:
    """Tell every document/clarification request the registered criminal number."""
    number = _clean(getattr(case, "criminal_case_number", ""))
    if not number:
        return []
    return ["НОМЕР ДЛЯ МАРШРУТА/ДОКУМЕНТА (зарезервирован или указан в "
            f"материалах): {number}. Используй его дословно, если документ "
            "действительно требует реквизит; не спрашивай номер повторно и не "
            "назначай другой. Само наличие этого номера НЕ доказывает, что "
            "уголовное дело фактически возбуждено или существует."]


def _number_lines(case: GovCase, kind) -> list:
    """Строка номера постановления для заявки узла (v66, критерий 15).

    Приёмка v66: «один и тот же номер постановления используется в форме,
    в заявке, в PNG, в данных дела и в именах файлов и папок». Клиент номер
    назначает сам (`GovCase.doc_number_for`) и передаёт его ИИ — иначе ИИ
    вписывает в поле «Номер» свой вариант («1», «001», «AG-1»), и комплект
    дела расходится с формой. Для дел старой нумерации строки нет.
    """
    number = node_doc_number(case, kind)
    if not number:
        return []
    return [f"НОМЕР ПОСТАНОВЛЕНИЯ: {number} — назначен клиентом; впиши его в "
            "поле «Номер» дословно, свой вариант не придумывай."]


#: v91 (решение пользователя `dja_number_registry`): узлы, которым клиент
#: заранее назначает номер делопроизводства итогового дела. В постановлении по
#: ситуации узел «3» — это и итог, и «Дело»; в рассмотрении обращения «Дело» —
#: отдельный узел.
DOSSIER_NUMBER_KINDS = (steps.CLOSE_KIND, steps.DOSSIER_KIND,
                        steps.DOSSIER_WORD, "4")


def dossier_number_lines(case: GovCase, kind) -> list:
    """Строка назначенного номера делопроизводства для заявок итога (v91).

    Замечание пользователя по выгрузке «Постановление_91.7z»: «постоянно
    спрашивает номер дела, он складывается от текущей даты, инициалов и
    следующего свободного номера, можно ли как-то помнить свободный номер?»
    Клиент номер считает сам (`GovCaseStore.reserve_dossier_number`, реестр
    `postanovleniya/dossier_numbers.json`) и называет его ИИ в заявке, поэтому
    вопросов «Какой номер делопроизводства присваивается итоговому уголовному
    делу…» в раундах уточнения больше нет. Пустой список — номер ещё не
    назначен или узел не итоговый.
    """
    if case is None or str(kind or "").strip() not in DOSSIER_NUMBER_KINDS:
        return []
    number = _clean(case.reserved_dossier_number())
    if not number:
        return []
    return [f"НОМЕР ДЕЛОПРОИЗВОДСТВА ИТОГОВОГО ДЕЛА: {number} — назначен "
            "клиентом; впиши его в поле «Номер делопроизводства» дословно, "
            "свой вариант не придумывай и номер у прокурора НЕ спрашивай: "
            "номер складывается из даты дела, инициалов прокурора и первого "
            "свободного порядкового номера, а считает его клиент."]


def reserve_dossier_number_for(store, case: GovCase, kind,
                               prosecutor: str = "") -> str:
    """Назначить делу номер делопроизводства ПЕРЕД заявкой итога (v91).

    Решение пользователя `dja_number_registry`. Вызывается там, где заявка
    итогового узла только строится (`node_request`, `node_document_request`,
    `clarify_request` идут следом), поэтому номер попадает и в заявку
    документа, и в заявки раундов уточнения, и в реестр. Для прочих узлов и
    без хранилища возвращает пустую строку — заявка печатается как прежде.
    """
    if store is None or case is None:
        return ""
    if str(kind or "").strip() not in DOSSIER_NUMBER_KINDS:
        return ""
    try:
        import production_cases
        kinds = production_cases.final_dossier_types(case)
    except Exception:
        kinds = set()
    try:
        return str(store.reserve_dossier_number(
            case, prosecutor, production_types=kinds) or "")
    except Exception:
        return ""


def _facts_lines(case: GovCase, meta: dict) -> list:
    """Блоки «Обстоятельства» прокурора для заявки (v66).

    Обнаружено при разборе v66: с v64 эти строки печатала только
    `gov_case.stage_request`, которая перестала вызываться (форма отправляет
    `node_request` и `node_document_request`). В результате правки прокурора в
    блоках «Что видно на видеофиксации», «Доводы за / против», «Предлагаемое
    наказание» и «Решение прокурора» до ИИ НЕ ДОХОДИЛИ, хотя по решению v56
    именно они — вход для анализа.

    Правило v56 сохранено: в заявку идут ТОЛЬКО правки человека
    (`case.own_facts_text()`), текст, который в эти блоки записал сам ИИ,
    обратно ему не отправляется.
    """
    if not meta.get("needs_facts"):
        return []
    facts = case.own_facts_text()
    if not facts:
        return []
    label = _clean(meta.get("needs_facts_label")) or "Обстоятельства прокурора"
    return ["", f"ОБСТОЯТЕЛЬСТВА ПРОКУРОРА ({label}) — учти обязательно:",
            facts]


# --------------------------------------------------------------------------- #
#  v83 (пункт 5 «Дополнение.txt», решение пользователя `decree_wording` =
#  gui_and_request): формулировки заявок в языке режима
# --------------------------------------------------------------------------- #
#
# В постановлении прокурора нет обращения, нет этапа решения по обращению и нет
# этапа итога: цепочка постановлений по существу показана как «Этап 1», а её
# подэтапы — «1.1», «1.2», … (пункт 4.1 обратной связи v80, `gov_modes
# .node_display`). Заявка, которая уходила ИИ из этого окна, говорила обратное:
# «подэтап 2.1 из 4», «остаток цепочки этапа 2», «итоговым решением по
# обращению», «служебного блока проверки обращения» — выгрузка
# «Запрос/20261208-021840-3672-e1044d.7z», файл «Заявка (постановление
# этапа).txt».
#
# ПЕРВУЮ строку заявки v87 тоже перевёл на язык режима: промт определяет, что
# прислал клиент, по шапке, поэтому о новых шапках он предупреждён блоком v87
# (промт 1.52, пункт 1). Шапки v87:
#
# v88 (решение пользователя `flat_chain`) перевёл шапки на плоскую нумерацию
# шагов: слова «этап 2» и «этап 3» как номер шага в заявках больше не
# печатаются. Шапки v88:
#
# * «ЗАЯВКА НА ПРОВЕРКУ ОБРАЩЕНИЯ (ШАГ 1)» — рассмотрение обращения;
# * «ЗАЯВКА НА ПОСТАНОВЛЕНИЕ ПО ОБРАЩЕНИЮ (ШАГ 2) — ДОКУМЕНТ» — рассмотрение
#   обращения, документ шага;
# * «ЗАЯВКА НА ПОСТАНОВЛЕНИЕ ПРОКУРОРА (ШАГ 1) — ДОКУМЕНТ» — надзорный режим:
#   слова «по обращению» нет, первый шаг называет ИИ по описанию ситуации
#   (решение `ai_names_first_step_decree`);
# * «ЗАЯВКА НА УТОЧНЕНИЕ ШАГА N — ВОПРОСЫ ПРОКУРОРУ (раунд N-2)» — раунд
#   вопросов между шагами: в нём и результат предыдущего шага, и сведения для
#   этого шага и дальнейших (решения `in_next_step_round` и
#   `one_round_before_and_after`, пункт 4 блока v88 промта 1.53);
# * «ЗАЯВКА НА УТОЧНЕНИЕ ШАГА 1 — ВОПРОСЫ ПРОКУРОРУ ПЕРЕД ПЕРВЫМ
#   ПОСТАНОВЛЕНИЕМ» (в надзорном режиме — «… УТОЧНЕНИЕ ОПИСАНИЯ СИТУАЦИИ …») —
#   раунд о недостающих сведениях (v87 пункт 2, v88 `flat_chain`);
# * «ЗАЯВКА НА АДАПТАЦИЮ ЦЕПОЧКИ ШАГОВ (адаптивный вариант)», «ЗАЯВКА НА
#   КАЛИБРОВКУ ЦЕПОЧКИ ШАГОВ» — служебные заявки одной цепочки (решение
#   `keep_chain_variants`: варианты с буквами остаются).


def _decree(case) -> bool:
    """Дело надзорного режима (постановление прокурора)?"""
    return modes.is_decree(case.case_mode() if case is not None else "")


def _shown(case, kind) -> str:
    """Шаг в нумерации окна: «2.1» → «Шаг 2» (v88, решение `flat_chain`).

    Служебный узел дела остаётся «2.N» — меняется только печать. v89 (решение
    `row_numbered`): номер шага есть у всех узлов, включая узел «1» режима
    прокурора («Шаг 1 — Описание ситуации»), поэтому печать словом осталась
    запасным путём для материала прежних выпусков без размера цепочки.
    """
    caption = steps.caption_by_case(case, kind)
    if caption:
        return caption
    if _decree(case) and str(kind or "").strip() in ("1", "2"):
        return steps.SITUATION_WORD
    return ogp_stages.shown_kind(case, kind)


def _step_word(case, kind) -> str:
    """Шаг строчными для текста заявки: «шаг 2», «описание ситуации»."""
    text = _shown(case, kind)
    if text.startswith(steps.STEP_WORD):
        return text.replace(steps.STEP_WORD, "шаг", 1)
    return text.lower()


def _chain_of(case) -> str:
    """Родительный падеж: «цепочки шагов» (v88, решение `flat_chain`).

    Одной цепочкой идут оба режима: в постановлении прокурора она начинается с
    шага, который ИИ назвал по описанию ситуации, а в рассмотрении обращения —
    после шага 1 (решение по обращению).
    """
    return "цепочки шагов"


def _final_word(case) -> str:
    """Чем заканчивается работа по делу: «итоговое дело» (v88).

    Последний шаг цепочки в обоих режимах — формирование «Дела», а в
    рассмотрении обращения перед ним идёт предпоследний шаг — завершение
    обращения (решения `flat_chain` и `ai_decides_final_step`).
    """
    return "итоговое дело"


def _check_word(case) -> str:
    """Служебный блок проверки: «проверки обращения» / «проверки ситуации»."""
    return "проверки ситуации" if _decree(case) else "проверки обращения"


def _chains_of(case) -> str:
    """«цепочки шагов» — список служебных блоков заявки (v88)."""
    return "цепочки шагов"


def _variants_of(case) -> str:
    """«цепочек-вариантов шагов» (v88, решение `keep_chain_variants`).

    Варианты цепочки с буквами остаются: прокурор выбирает вариант, а шаги
    внутри него нумеруются сквозной нумерацией окна.
    """
    return "цепочек-вариантов шагов"


def _plan_header(case) -> str:
    """Заголовок раздела текущего порядка шагов в заявке (v88)."""
    return "ТЕКУЩИЙ ПОРЯДОК ЦЕПОЧКИ ШАГОВ"


def _plan_rows(case, plan_steps, done: bool) -> str:
    """«УЖЕ ВЫНЕСЕНО ПО ДЕЛУ» / «ОСТАЛОСЬ ПО ПЛАНУ» в нумерации окна (v88).

    Аргумент переименован с `steps` на `plan_steps`: `steps` в этом модуле —
    модуль плоской нумерации `gov_steps`, и затенение имени путало чтение.
    """
    rows = [f"{_shown(case, '2.' + str(int(step.get('n') or 0)))}) "
            f"{steps.clean_title(case.case_mode(), step.get('title', ''))}"
            for step in (plan_steps or [])
            if bool(step.get("done")) is bool(done)]
    return "; ".join(rows)


def node_document_request(case: GovCase, kind, prosecutor: str = "") -> str:
    """Заявка кнопки «Сформировать»: ДОКУМЕНТ по узлу (v64).

    Решение пользователя по выгрузке `этап-1 — принятие.7z`: «по нажатию
    „Сформировать“ ДЛЯ ВСЕХ ЭТАПОВ данные отправляются в ИИ и по ответу ты уже
    формируешь .png постановление… находясь на „Этап 2.2 — Об истребовании“
    при нажатии „Сформировать“ в чат с ИИ должна попасть информация из полей
    „Что стало известно“ + „Ответ ИИ“ от Этап 1, Этап 2.1, Этап 2.2».

    Отличия от `node_request` (кнопка этапа — решение ИИ по узлу):

    * на этапе 1 ответом был служебный блок, а не документ, поэтому «Вид
      документа» здесь называется явно — из «Вид решения:» ответа этапа 1;
    * в контекст идут ОТВЕТЫ ИИ, очищенные от мусора страницы чата
      (`ogp_stages.answer_for_context`): без цепочек и рекомендаций, которые
      заявка и так печатает отдельными строками;
    * ответ требуется ОДНИМ блоком постановления: служебные блоки ИИ уже
      присылал, повторять их не нужно (иначе они уезжают в «УСТАНОВИЛ»).

    Весь текст уходит вложением .txt, в поле запроса печатается короткая
    реплика (`ai_request.document_message`) — «прямой текст по минимуму».
    """
    parsed = ogp_stages.parse_node(kind)
    etap, step = parsed["etap"], parsed["step"]
    current_step = next((item for item in case.current_plan()
                         if int(item.get("n") or 0) == step), {}) if etap == 2 else {}
    is_as_step = bool(etap == 2 and str(current_step.get("kind") or "") == "as")
    as_authority = case.as_authority_preflight() if is_as_step else {}
    if is_as_step and not as_authority:
        raise ValueError("AS document requires an explicit role/authority preflight")
    if (etap == 2 and modes.is_ib_appeal(case.case_mode())
            and current_step and not ogp_stages.step_requires_document(current_step)):
        return ""
    petition_step = bool(modes.is_ib_appeal(case.case_mode())
                         and current_step and GovCase._ib_is_petition_step(current_step))
    node = case.work_node(kind)
    user_input = str(node.get("input", "") or "").strip()
    stage_kind = _normalize_stage_kind("measure" if etap == 2 else
                                       ("intake" if etap == 1 else "close"))
    # v88 (решение `flat_chain`): номер шага в шапке заявки — сквозной.
    decree = modes.is_decree(case.case_mode())
    label = _step_word(case, kind).upper()
    step_kind = ""          # v74: по нему берётся смысловой якорь нормы
    lines: list = [
        ("ЗАЯВКА НА ХОДАТАЙСТВО ОГП О ПЕРЕДАЧЕ ОБРАЩЕНИЯ В IB — ДОКУМЕНТ"
         if petition_step else
         (f"ЗАЯВКА НА ПОСТАНОВЛЕНИЕ IB ({label}) — ДОКУМЕНТ"
         if modes.is_ib(case.case_mode()) else
         (f"ЗАЯВКА НА ПОСТАНОВЛЕНИЕ ПРОКУРОРА ({label}) — ДОКУМЕНТ"
          if decree else
          f"ЗАЯВКА НА ПОСТАНОВЛЕНИЕ ПО ОБРАЩЕНИЮ ({label}) — ДОКУМЕНТ"))),
    ]
    if is_as_step:
        lines.extend(["", "ПРОВЕРКА ПОЛНОМОЧИЙ ПО AS:",
                      f"Заявленная роль оператора: {as_authority['role']}."])
        if as_authority["authorized"]:
            lines.append(
                "Оператор явно подтвердил личные полномочия авторизовать ордер. "
                "Подготовь акт авторизации ордера AS в пределах применимого "
                "права; не утверждай, что ордер фактически выдан/исполнен, "
                "если это отдельно не подтверждено материалами дела.")
        else:
            lines.append(
                "Оператор подтвердил отсутствие личных полномочий. Подготовь "
                f"только адресный запрос авторизации для: {as_authority['recipient']}. "
                "Не оформляй акт авторизации/выдачи ордера и не утверждай, что "
                "ордер одобрен, выдан или исполнен.")
    lines.extend(_number_lines(case, kind))
    lines.extend(criminal_case_number_lines(case))
    lines.extend(dossier_number_lines(case, kind))
    if prosecutor:
        lines.append(f"{modes.operator_role(case.case_mode(), 'label')}: {prosecutor}")
    lines.append("")
    lines.append(ogp_stages.context_block(case, kind))
    if modes.is_ib_appeal(case.case_mode()):
        route_label = {
            IB_ROUTE_TRANSFERRED: "официальная передача ОГП подтверждена ответом сотрудника IB",
            IB_ROUTE_PENDING: "официальная передача не подтверждена; запрос не считать состоявшейся передачей",
        }.get(case.ib_route_status, "статус передачи не установлен")
        lines.append("МАРШРУТ МАТЕРИАЛА IB: " + route_label + ". "
                     "Не повторяй запрос о передаче при подтверждённой передаче.")
        if case.ib_route_answer:
            lines.append("ОТВЕТ СОТРУДНИКА IB О МАРШРУТЕ: " + case.ib_route_answer)
        route_confirmed = case.ib_route_status == IB_ROUTE_TRANSFERRED
        route_pending = case.ib_route_status == IB_ROUTE_PENDING
        if not route_confirmed and not petition_step and route_pending:
            lines.append("ПЕРЕАДРЕСАЦИЯ НЕ ПОДТВЕРЖДЕНА СОТРУДНИКОМ IB. Можно "
                         "пройти цепочку функционально, но не формируй и не "
                         "сохраняй постановление IB даже как черновик. Верни "
                         "только внутренний результат шага, необходимые вопросы "
                         "и/или адаптацию плана; не используй поля постановления "
                         "и не создавай документ.")
        elif not route_confirmed and not petition_step:
            lines.append("СТАТУС ПЕРЕАДРЕСАЦИИ НЕ УСТАНОВЛЕН. Спроси сотрудника "
                         "IB только о том, одобрило ли ОГП ходатайство и "
                         "переадресовало ли обращение; не создавай документ или план.")
        elif petition_step and not route_confirmed:
            lines.append("Текущий шаг — отдельное ходатайство IB в ОГП о передаче "
                         "обращения; это не постановление IB и не документ ОГП. "
                         "Подготовь самостоятельный текст ходатайства по обращению "
                         "гражданина. Не используй структуру/поля/заголовок "
                         "постановления и не пиши «ПОСТАНОВИЛ». Не спрашивай, какая "
                         "норма разрешает подачу, и не блокируй текст из-за "
                         "отсутствия отдельной нормы о подаче; не выдумывай нормы "
                         "и не утверждай, что ОГП уже одобрило или выполнило "
                         "передачу. Верни только текст ходатайства внутри точных "
                         "маркеров ===IB-ЗАПРОС ОГП=== и "
                         "===КОНЕЦ IB-ЗАПРОСА ОГП===; после закрывающего маркера "
                         "не добавляй цепочку или пояснения.")
        else:
            lines.append("Переадресация подтверждена ответом сотрудника IB; "
                         "отдельный файл не требуется. Сформируй запрошенное "
                         "постановление для текущего шага в пределах компетенции "
                         "и полномочий IB.")
        lines.append("Внутреннее разрешение руководства FIB/IB считается "
                     "полученным; не спрашивай и не запрашивай его подтверждение.")
    if etap == 1:
        doc_type = _clean(getattr(case, "intake_doc_type", "")) or \
            gdata.auto_type_for(gdata.GOV_STAGE_PRIMARY)
        if decree:
            # v87.1 (дефект 13): вид решения и заглушка «Определит ИИ по
            # обращению» — в языке режима. Чистится только ПЕЧАТЬ строки:
            # `doc_type` дела остаётся каноническим, поэтому `gov_stage` и
            # `is_auto_type` видят прежнее значение (АУДИТ §25.2).
            doc_type = modes.decree_swap_text(doc_type).strip(" .,;") or doc_type
        else:
            lines.append(f"ЗАДАЧА: вынеси постановление этапа 1 — «{doc_type}».")
        lines.append(
            "Это только первичная оценка материала IB, маршрута, формы и "
            "компетенции. Не объявляй материал принятым к производству, не "
            "возбуждай дело и не назначай санкцию без отдельного основания и "
            "решения, подтверждённых актуальной базой."
            if modes.is_ib(case.case_mode()) else
            ("Это ПЕРВИЧНОЕ решение по делу: только принятие дела к "
             "собственному производству, отказ в принятии дела к рассмотрению, "
             "переадресация дела по подведомственности или прекращение "
             "производства. Санкцию не назначай, уголовное дело не возбуждай, "
             "штраф не выписывай."
             if decree else
             "Это ПЕРВИЧНОЕ решение по обращению: только принятие к "
             "производству, отказ в принятии, переадресация или "
             "прекращение. Санкцию не назначай, уголовное дело не "
             "возбуждай, штраф не выписывай."))
        if case.intake_basis:
            lines.append(f"ОСНОВАНИЕ ЭТАПА 1 (из {_check_word(case)}): "
                         f"{case.intake_basis}")
    elif etap == 2:
        current = {}
        for item in case.work_plan or []:
            if int(item.get("n") or 0) == step:
                current = item
                break
        total = len(case.work_plan or [])
        current_title = (close_document_title(case.case_mode())
                         if str(current.get("kind") or "") == "audp"
                         else str(current.get("title", "") or ""))
        lines.append(f"ЗАДАЧА: вынеси постановление {_step_word(case, f'2.{step}')} "
                     f"цепочки из {total} шагов — «{current_title}».")
        if (modes.is_ib_appeal(case.case_mode()) and step == 1
                and "собственному производству" in
                    str(current.get("title", "")).casefold()):
            lines.append("Это постановление о принятии обращения к собственному "
                         "производству IB. Оно следует после одобрения ходатайства; "
                         "ходатайство и проверку не повторяй.")
        elif modes.is_ib(case.case_mode()):
            lines.append("Это самостоятельное действие Intelligence Branch. "
                         "Учитывай компетенцию IB и адаптируй оставшуюся цепочку.")
        # v88 (решение `ai_named_steps`): вид деятельности шага называет ИИ —
        # клиент возвращает его в заявке дословно, как получил в плане.
        activity = str(current.get("activity", "") or "").strip()
        if activity:
            lines.append(f"ВИД ДЕЯТЕЛЬНОСТИ НА ЭТОМ ШАГЕ: {activity}")
        if current.get("why"):
            lines.append(f"ЗАЧЕМ ЭТОТ ШАГ: {current.get('why')}")
        node_evidence = [dict(item) for item in
                         (case.clarify_node(f"2.{step}").get("evidence_facts") or [])
                         if isinstance(item, dict)]
        if node_evidence:
            lines.append("СТАТУСЫ И ИСТОЧНИКИ ФАКТОВ ИЗ УТОЧНЕНИЙ ЭТОГО ШАГА:")
            for fact in node_evidence:
                lines.append(f"- {fact.get('value', '')} | статус: "
                             f"{fact.get('status', '')} | источник: "
                             f"{fact.get('source') or 'не указан'}")
        if current.get("mandatory_petition_response") and current.get("petition_id"):
            petition = next((row for row in case.incoming_petitions
                             if row.get("id") == current.get("petition_id")), {})
            lines.extend([
                "ОБЯЗАТЕЛЬНЫЙ ОТДЕЛЬНЫЙ ОТВЕТ НА ВХОДЯЩЕЕ ХОДАТАЙСТВО.",
                "Исход должен быть одним из обоснованных вариантов: удовлетворить "
                "полностью, удовлетворить частично или отказать. Не пропускай шаг "
                "и не подменяй ответ общим итогом обращения.",
                "Форма и название ответа выбираются по применимой норме; не считай "
                "постановление обязательным, если закон требует другую форму.",
                "Текст ходатайства: " + str(petition.get("text") or ""),
                "Податель: " + str(petition.get("petitioner") or "не указан"),
                "Приложения: " + "; ".join(petition.get("attachments") or []),
            ])
        if str(current.get("kind", "")) == "as":
            lines.append("Это отдельный закрывающий документ после сохранённого HTML-дела. "
                         "Подготовь именно ордер AS; название документа должно "
                         "дословно совпасть с названием шага «Ордер AS». Прочитай "
                         "актуальный нормативный PDF и проверь полномочия автора "
                         "и адресата именно на запрашиваемое действие. До оформления "
                         "прямо уточни у прокурора его текущую должность/роль и "
                         "подтверждение, уполномочен ли он сам авторизовать этот AS. "
                         "Если уполномочен — подготовь форму авторизации; если нет — "
                         "оформи запрос компетентному лицу, указанному прокурором, "
                         "с сохранением его имени дословно. Используй назначенный "
                         "клиентом номер документа/шага; не изобретай номер и не "
                         "переспрашивай его. Не подставляй прямые ссылки на законы "
                         "из этой инструкции. Если ответ о должности или полномочии "
                         "не получен/неясен — не оформляй ордер и не отмечай шаг "
                         "выполненным.")
        # v72 (решения пользователя `chain_kind` + `full_list`): шаг цепочки
        # «запрос ордера» получает справочник ВСЕХ девяти видов статьи 6 Закона
        # «О системе ордеров» — вид ордера ИИ выбирает только из него, а
        # адресат запроса — только из круга лиц, которые вправе авторизовать
        # этот вид. Без справочника ИИ знал один образец (AI из выгрузки) и
        # не мог сделать запрос AS, о котором спрашивал пользователь.
        step_kind = str(current.get("kind") or "").strip().lower()
        step_title = str(current.get("title") or "").lower()
        if ((step_kind == "warrant" or "ордер" in step_title)
                and not (case.as_after_html and step_kind == "as")):
            lines.append("")
            lines.append(warrant_law.warrant_request_block())
        lines.append(f"ВАРИАНТ ЦЕПОЧКИ: {case.work_letter} — "
                     f"{case.active_chain().get('title', '')}")
        done = _plan_rows(case, case.work_plan, True)
        if done:
            lines.append("УЖЕ ВЫНЕСЕНО ПО ДЕЛУ: " + done)
        rest = _plan_rows(case, case.work_plan, False)
        if rest:
            lines.append("ОСТАЛОСЬ ПО ПЛАНУ: " + rest)
        # v91 (`service_line`): итог шага — служебным блоком после
        # постановления, а не фразой в резолюции (см. `step_outcome_lines`).
        if petition_step:
            lines.append("Подготовь только ходатайство по этому шагу; не "
                         "оформляй его как постановление IB и не утверждай, "
                         "что ОГП уже одобрило или исполнило переадресацию.")
        elif not (modes.is_ib_appeal(case.case_mode())
                  and case.ib_route_status != IB_ROUTE_TRANSFERRED):
            lines.append("Вынеси РОВНО этот документ и не подменяй его "
                         + ("иным постановлением или итоговым решением по делу."
                            if _decree(case) else
                            "итоговым решением по обращению."))
            is_final_substantive = bool(
                (etap == 2 and step == len(case.current_plan() or [])
                 and modes.is_decree(case.case_mode()))
                or (etap == 3 and not modes.is_decree(case.case_mode())))
            lines.extend(step_outcome_lines(
                case, kind, last=(etap == 3),
                decide_as=False))
        # v68 (решение пользователя `smart`): остаток адаптивной цепочки
        # пересобирается автоматически ТОЛЬКО при поводе — тогда задание на
        # пересборку едет вместе с этой заявкой, отдельного круга переписки не
        # нужно. Без повода блок плана не запрашивается: порядок этапа 2
        # остаётся прежним (как в v67), а пересобрать его можно кнопкой
        # «Адаптировать цепочку».
        reason = ogp_stages.adaptive_reason(case)
        # A petition is a standalone marked letter: its machine contract in
        # ib_common forbids any trailing plan/explanation. Keep the pending
        # adaptive reason in case state so the next separate request can rebuild
        # the remaining chain without contaminating the petition response.
        if reason and not petition_step:
            lines.append("АДАПТАЦИЯ ЦЕПОЧКИ (повод: " + reason + "). Сначала "
                         "верни постановление этого шага, а затем — если по "
                         f"сведениям дела остаток {_chain_of(case)} нужно "
                         f"изменить — блок нового порядка {_chain_of(case)} "
                         "(маркеры из промта, как при калибровке порядка). "
                         "Выполненные шаги не трогай и сохрани их названия "
                         "дословно первыми шагами. Если порядок менять не "
                         "нужно — блока плана не добавляй.")
    elif decree:
        lines.append("ЗАДАЧА: вынеси отдельное завершающее постановление по "
                     f"ситуации с названием «{close_document_title(case.case_mode())}». "
                     "Оно не заменяет ходатайства, ордер или итоговое HTML-дело.")
        if etap == 3:
            if criminal_case_initiated(case):
                lines.append("В связанной уголовной ветви есть отдельно выданное "
                             "постановление о возбуждении; не прекращай эту "
                             "ветвь данным документом без самостоятельного "
                             "основания, компетенции и отдельного решения.")
            else:
                lines.append("Заверши только надзорную проверку. Не прекращай "
                             "уголовное дело и не считай его возбужденным: "
                             "номер, зарезервированный в плане или указанный "
                             "в обращении ОГП, не доказывает возбуждение; "
                             "выданного постановления о возбуждении в связанной "
                             "ветви нет.")
    else:
        lines.append("ЗАДАЧА: вынеси отдельное завершающее постановление по "
                     f"маршруту с названием «{close_document_title(case.case_mode())}». "
                     "Оно не заменяет постановление о результатах/направлении "
                     "и не подменяет итоговое HTML-дело.")
        if etap == 3:
            scope = "Закрой только производство по обращению и прокурорскую проверку. "
            if criminal_case_initiated(case):
                scope += ("Связанное уголовное дело имеет отдельно выданное "
                          "постановление о возбуждении; не прекращай его этим "
                          "документом без самостоятельного основания, компетенции "
                          "и отдельного решения.")
            else:
                scope += ("Не упоминай прекращение уголовного дела: номер, "
                          "зарезервированный в плане или указанный в обращении "
                          "ОГП, не доказывает возбуждение; выданного постановления "
                          "о возбуждении в связанной ветви нет.")
            lines.append(scope)
    if etap == 3:
        # AS need is intentionally assessed only after the HTML dossier exists.
        lines.extend(step_outcome_lines(
            case, kind, last=True,
            decide_as=False))
    elif (etap == 2 and modes.is_decree(case.case_mode())
          and step == len(case.current_plan() or [])):
        lines.extend(step_outcome_lines(
            case, kind, decide_as=False))
    if user_input:
        lines.append("")
        lines.append(f"ЧТО СТАЛО ИЗВЕСТНО (ввод {modes.operator_role(case.case_mode(), 'genitive')}, учти обязательно):")
        lines.append(user_input)
    lines.extend(_facts_lines(case, stage_meta(
        _normalize_stage_kind("measure" if etap == 2 else
                              ("intake" if etap == 1 else "close")))))
    # v74: нормы лежат внутри файла промта, который уходит ИИ вложением, —
    # клиент их не разбирает. Поэтому заявка узла говорит, ЧТО найти в базе
    # (смысловой якорь по виду шага), и требует назвать реквизиты дословно из
    # файла. Номера статей здесь не печатаются: их знает только база.
    lines.append("")
    basis = law_refs.node_basis(step_kind, etap)
    if modes.is_decree(case.case_mode()):
        # v87 (`request_first_line_decree`): якорь поиска базы в надзорном
        # режиме без «по обращению» — прежний якорь уводил ИИ в нормы
        # рассмотрения обращений.
        basis = modes.decree_swap_text(basis).strip()
    lines.append(basis)
    lines.append("")
    internal_ib_appeal = (modes.is_ib_appeal(case.case_mode())
                          and case.ib_route_status != IB_ROUTE_TRANSFERRED
                          and not petition_step)
    if petition_step:
        lines.append("Ответь одним полным текстом ходатайства в официальном "
                     "стиле; не используй бланк постановления IB, не добавляй "
                     "неподтверждённые реквизиты и не утверждай, что ОГП уже "
                     "одобрило или исполнило переадресацию.")
    elif internal_ib_appeal:
        if case.ib_route_status == IB_ROUTE_PENDING and etap == 1:
            lines.extend([
                "Ответь только внутренней оценкой материала и планом работы; "
                "никаких полей постановления и черновиков. Используй сведения "
                "обращения, уже данный ответ о маршруте и применимую базу.",
                "План верни дословно в этой структуре (ходатайство ОГП не включай: "
                "клиент добавит его отдельным изменяемым шагом):",
                "===ЦЕПОЧКИ ЭТАПА 2===",
                "===ЦЕПОЧКА A: <короткое название пути>===",
                "ЗАЧЕМ: <цель и отличие этого пути>",
                "1. <название шага> — <вид деятельности> — ЗАЧЕМ: <цель шага>",
                "===КОНЕЦ ЦЕПОЧЕК===",
                "Если для плана не хватает фактов, верни только требуемый блок "
                "вопросов. Не выдумывай правовые реквизиты.",
            ])
        else:
            lines.append("Ответь только внутренним результатом этого шага и "
                         "вопросами/адаптацией, если они нужны. Не формируй "
                         "постановление, не печатай его поля и не сохраняй его "
                         "содержание как черновик. Если меняется остаток цепочки, "
                         "используй согласованный формат блока нового плана.")
    else:
        lines.append("Ответь ОДНИМ блоком постановления: поля документа, "
                     "мотивировочная часть и резолюция с нумерованными пунктами. "
                     f"Служебные блоки ({_check_word(case)}, {_chains_of(case)}, "
                     f"рекомендации {modes.operator_role(case.case_mode(), 'dative')}) уже получены "
                     "ранее — в этом ответе их повторять не нужно.")
        lines.append("")
        lines.append(doc_placeholder())
    return "\n".join(lines).rstrip() + "\n"


#: v91 (решение пользователя `service_line`): строки заявки об итоге шага.
#: Итог печатается служебным блоком ПОСЛЕ блока постановления — по образцу
#: «===ПРОВЕРКА ОБРАЩЕНИЯ===», — а в резолюции остаются только правовые пункты.
#: Клиент разбирает блок сам (`pgov.strip_service_blocks`,
#: `pgov.is_step_service_line`) и в текст постановления его не подставляет.
STEP_OUTCOME_HEAD = "ИТОГ ШАГА напечатай служебным блоком ПОСЛЕ блока " \
    "постановления — так же, как печатается блок проверки: строка " \
    f"«{gdata.STEP_OUTCOME_START}», затем ОДНА строка «Шаг выполнен: …» " \
    "(что сделано по этому шагу — истребовано, вызван на допрос, установлено, " \
    "подтверждено — или почему нет: отказано, не установлено, прекращено)"
STEP_OUTCOME_NEED = ", затем строка «ИТОГОВОЕ ДЕЛО: нужно» или «ИТОГОВОЕ ДЕЛО: " \
    "не нужно» (нужно ли собрать итоговое дело)"
STEP_OUTCOME_AS = ", затем отдельные строки «УГОЛОВНОЕ ДЕЛО: подтверждено» либо " \
    "«УГОЛОВНОЕ ДЕЛО: не подтверждено» и «ОРДЕР AS: нужно» либо «ОРДЕР AS: " \
    "не нужно». Решение принимай только по материалам, ответам на уточнения и " \
    "действующей базе «ЗБ.pdf». При отсутствии подтверждённого уголовного дела " \
    "AS не нужен. Проверь полномочия и действие по прямо указанной должности " \
    "в «ЗБ.pdf»; если должность не указана явно — запроси уточнение и не " \
    "подтверждай AS. Не вставляй в инструкцию прямые ссылки на законы."
STEP_OUTCOME_TAIL = f", затем строка «{gdata.STEP_OUTCOME_END}»."
STEP_OUTCOME_POINTS = "В резолюции постановления — только правовые пункты по " \
    "существу: служебных строк об итогах шага, о «Деле» и о работе программы " \
    "в ней нет."


def step_outcome_lines(case: GovCase, kind, last: bool = False,
                       decide_as: bool = False) -> list:
    """Строки заявки: итог шага — служебным блоком вне постановления (v91).

    Замечание пользователя по выгрузке «Постановление_91.7z»: «в тексте
    постановления есть пункт „1. Шаг выполнен: возбудить уголовное дело…“ —
    зачем в постановлении отсылка к функционалу программы». Причина — прежняя
    заявка сама просила фразу в резолюции: «В резолюции однозначно скажи,
    выполнен ли шаг или нет: по этой фразе клиент определит итог шага». На
    последнем шаге к этой фразе приклеивались подпись прокурора и строка
    «ИТОГОВОЕ ДЕЛО: нужно» — пункт 5 постановления 0001-3.

    `last` — последний шаг по существу: в его блоке печатается и строка
    нужности итогового «Дела» (её читает `dossier.dossier_needed_from_answer`).
    """
    head = STEP_OUTCOME_HEAD + (STEP_OUTCOME_NEED if last else "")
    lines = ["", head + STEP_OUTCOME_TAIL, STEP_OUTCOME_POINTS]
    if decide_as:
        lines.append(STEP_OUTCOME_AS)
    return lines


def doc_placeholder() -> str:
    """Напоминание о формате документа (маркеры заданы в промте).

    v66: в тексте заявки НЕ ДОЛЖНО быть строк-маркеров ответа. Правило v44 —
    «ни одной строки-маркера ответа в заявке, иначе клиент принимает свою
    заявку за готовый ответ ИИ»: прежняя формулировка называла «УСТАНОВИЛ» и
    «ПОСТАНОВИЛ», а по ним `postanovlenie_data.is_own_request` отличает ответ
    от заявки (пункт 2). Поэтому разделы документа описаны словами.
    """
    return ("Поля документа заполни по делу; мотивировочную часть начни с "
            "установленных по делу фактов, резолюцию — с нумерованных пунктов; "
            "ответ заверши служебным маркером окончания ответа из промта.")


def separate_document_rule() -> str:
    """Отдельный документ — отдельный шаг цепочки, его печатают в .png (v92).

    Пункты 3 и 14 «Обратная связь.docx» выгрузки «Постановление_92.7z»:
    «После «Шаг 2 – О возбуждении уголовного дела…» в уточнение спрашивал и
    предлагал ордер «AS» но шаг с ордером так и не появился», «ИИ не предлагает
    в «Шаг x - …» в данном случае, после возбуждения уголовного дела, сделать
    ордера, его сделать в виде .png документа».

    Предложение документа в тексте вопроса шагом не становится: у вопроса нет
    узла, поэтому заявка документа не уходит и .png не печатается. Правило
    печатается во всех заявках, которые пересобирают остаток цепочки
    (`clarify_request` с поводом адаптации, `reorder_request`,
    `adaptive_request`), — дословно одним текстом.
    """
    return ("Каждое самостоятельное процессуальное действие (включая ордер "
            "Arrest and Search, «AS», протокол, требование, запрос и "
            "постановление) предлагай отдельным шагом с названием документа; "
            "не заменяй отдельный документ упоминанием внутри постороннего "
            "шага. Исключение: уголовное и административное производства "
            "допустимо оформить одним смешанным постановлением, только если "
            "приложенные к делу нормативные PDF подтверждают такую форму и "
            "материалы позволяют принять оба решения. Тогда предложи один "
            "шаг/один документ, явно раздели правовую оценку и резолютивные "
            "решения по каждой ветви и сохрани их отдельные реквизиты/учёт; "
            "не объединяй иные документы, самостоятельные действия или "
            "несвязанные эпизоды. Не предполагай допустимость объединения по "
            "одному названию дела: при недостатке правового основания запроси "
            "уточнение или источник. Отдельный документ шага клиент печатает "
            "отдельной заявкой; шаг без документа не предлагай.")


def reorder_request(case: GovCase, prosecutor: str = "") -> str:
    """Заявка «согласовать новый порядок» цепочки этапа 2 (v62).

    Пользователь: «если я вношу ручные изменения в порядок шагов, то ИИ
    калибрует дальнейший порядок и адаптирует его». Выполненные шаги не
    трогаются — ИИ пересобирает только оставшиеся и подстраивает последний шаг
    (в рассмотрении обращения — предпоследний, завершение обращения).
    """
    # v88 (решения `flat_chain` и `keep_chain_variants`): шапка одна на оба
    # режима — калибруется остаток одной цепочки шагов.
    lines = ["ЗАЯВКА НА КАЛИБРОВКУ ЦЕПОЧКИ ШАГОВ"]
    if prosecutor:
        lines.append(f"{modes.operator_role(case.case_mode(), 'label')}: {prosecutor}")
    lines.append("")
    lines.append(ogp_stages.context_block(case, ""))
    lines.append("ПРОКУРОР ИЗМЕНИЛ ПОРЯДОК ЦЕПОЧКИ. Предложенный им порядок:")
    order = list(case.work_custom_order or [])
    if not order:
        order = [str(step.get("title", "")) for step in case.work_plan or []]
    for index, title in enumerate(order, start=1):
        lines.append(f"  {index}. {title}")
    lines.append("")
    lines.append("Выполненные шаги не меняй — они уже закрыты "
                 "постановлениями. Пересобери оставшийся порядок так, чтобы он "
                 f"был законным и рабочим, и подстрой под него {_final_word(case)}. "
                 "Верни новый порядок отдельным блоком (маркеры заданы в "
                 "промте): название шага, через тире — вид деятельности и "
                 "«ЗАЧЕМ:» зачем этот шаг нужен.")
    # v92 (п.3, п.14): отдельный документ (ордер «AS», протокол, требование) —
    # отдельный шаг цепочки, его документ клиент печатает в .png.
    lines.append("")
    lines.append(separate_document_rule())
    return "\n".join(lines).rstrip() + "\n"


#: v87 (пункт 2 «Обратная связь.docx», решение пользователя `yes_missing`):
#: в «0001-1 — Этап 1 — стр. 1.png» вводная напечатала «рассмотрев обращение
#: гражданина Levi Killas от не указана», а в постановлении этапа 2.1 дата была
#: («от 06.12.2026») — разнобой между этапами недопустим. Поэтому ПЕРЕД этапом
#: 1 поднимается раунд «Этап 1-Уточнение»: ИИ анализирует сведения и спрашивает
#: у прокурора только то, чего не хватает.
MISSING_VALUE_RE = re.compile(
    r"не\s+указ|не\s+установ|не\s+задан|не\s+извест|нет\s+дат",
    re.IGNORECASE)


def missing_requisites(case: GovCase, mode: str = "") -> list:
    """Чего не хватает перед первым постановлением (v87, п.2).

    Список понятных прокурору названий недостающих сведений: дата обращения
    (в надзорном режиме — дата и время события) и заявитель (в надзорном
    режиме — в отношении кого). Пустой список — всё на месте, раунд
    «Этап 1-Уточнение» не поднимается. Значения вида «не указана» считаются
    отсутствующими: именно из-за них в документе печаталось «от не указана».
    """
    fields = dict(getattr(case, "intake_fields", None) or {})
    mode = modes.normalize(mode or getattr(case, "mode", "") or "")
    decree = modes.is_decree(mode)

    def blank(value) -> bool:
        text = str(value or "").strip()
        return not text or bool(MISSING_VALUE_RE.search(text))

    missing: list = []
    if blank(fields.get("appeal_date") or fields.get("filed_date")):
        missing.append(
            "дата и время события — когда произошло описанное событие"
            if decree else
            "дата обращения — когда обращение подано в Офис (день, месяц, год)")
    if decree:
        if blank(fields.get("subject_name")):
            missing.append(
                "в отношении кого — должность, имя и ведомство лица, чьи "
                "действия проверяются")
    elif blank(fields.get("applicant_name")):
        missing.append("заявитель — фамилия и имя подавшего обращение")
    return missing


def intake_clarify_due(case: GovCase, mode: str = "") -> bool:
    """Поднимать ли раунд «Этап 1-Уточнение» (v87, п.2).

    Раунд живёт ПЕРЕД первым постановлением, поэтому он поднимается только
    когда: проверка обращения (в надзорном режиме — проверка ситуации) уже
    отвечена, документов дела ещё нет, прокурор не отвечал на вопросы узла 1
    и не закрывал их стоп-краном, и недостающие сведения действительно есть.
    """
    mode = modes.normalize(mode or getattr(case, "mode", "") or "")
    if not str(getattr(case, "intake_answer", "") or "").strip():
        return False
    for row in (getattr(case, "stages", None) or []):
        if isinstance(row, dict) and str(row.get("doc_number") or "").strip():
            # Документ уже напечатан — раунд опоздал.
            return False
    try:
        import ogp_stages as _stages
        if _stages.clarify_closed(case, "1"):
            return False
        # Раунд по узлу 1 уже был (в надзорном режиме это проверка полноты
        # описания, v81 `one_round_before_chain`) — новый слой поверх него не
        # поднимается, чтобы не спорить с прежним ходом цепочки.
        if _stages.clarify_rounds(case, "1"):
            return False
    except Exception:
        return False
    return bool(missing_requisites(case, mode))


def intake_clarify_label(case: GovCase, mode: str = "") -> str:
    """Подпись раунда перед первым постановлением (v87 п.2, v88 `flat_chain`).

    В рассмотрении обращения это раунд ПЕРВОГО ШАГА («Шаг 1-Уточнение»): он
    спрашивает недостающие реквизиты обращения. В постановлении прокурора шага
    принятия обращения нет, поэтому раунд зовётся по описанию ситуации
    (решение `ai_names_first_step_decree`).
    """
    mode = mode or getattr(case, "mode", "") or ""
    if modes.is_decree(mode):
        return f"{steps.SITUATION_WORD}-Уточнение"
    return f"{steps.caption_of(1)}-Уточнение"


def intake_clarify_request_name(case: GovCase, mode: str = "") -> str:
    """Имя файла заявки раунда: «Этап 1-Уточнение.txt» (v87, п.2)."""
    return intake_clarify_label(case, mode) + ".txt"


def intake_clarify_request(case: GovCase, mode: str = "",
                           prosecutor: str = "") -> str:
    """Заявка раунда «Этап 1-Уточнение»: вопросы о недостающем (v87, п.2).

    Отличия от `clarify_request` (раунд ПОСЛЕ документа подэтапа):

    * документ ещё НЕ вынесен — поэтому «постановление этого этапа уже
      вынесено» здесь не пишется, а печатать документ в ответе запрещено;
    * клиент сам называет, чего не хватает (`missing_requisites`), и просит ИИ
      спросить именно об этом — иначе дата обращения оставалась «не указана»
      в одном постановлении и появлялась в другом;
    * ответы прокурора уходят в память дела и повторяются во всех
      постановлениях дела дословно.
    """
    mode = modes.normalize(mode or getattr(case, "mode", "") or "")
    actor_dat = modes.operator_role(mode, "dative")
    actor_gen = modes.operator_role(mode, "genitive")
    actor_acc = modes.operator_role(mode, "accusative")
    actor_nom = modes.operator_role(mode, "nominative")
    missing = missing_requisites(case, mode)
    # v87.1 (работа над ошибками): «в память Постановление» — падежная
    # ошибка (профиль режима даёт именительный падеж), а «дата обращения» в
    # надзорном режиме — чужой реквизит: там дата и время события.
    date_word = ("дата и время события" if modes.is_decree(mode)
                 else "дата обращения")
    # v88 (пункт 4 блока промта): шапка раунда — «ЗАЯВКА НА УТОЧНЕНИЕ ШАГА N —
    # ВОПРОСЫ ПРОКУРОРУ». У первого постановления это «Шаг 1», а в постановлении
    # прокурора шага принятия нет: раунд зовётся по описанию ситуации
    # (решение `ai_names_first_step_decree`).
    head_word = (steps.caption_genitive_of(1).upper()
                 if not modes.is_decree(mode) else
                 steps.SITUATION_WORD_GENITIVE.upper())
    lines: list = [
        f"ЗАЯВКА НА УТОЧНЕНИЕ {head_word} — ВОПРОСЫ {actor_dat.upper()} ПЕРЕД ПЕРВЫМ "
        "ПОСТАНОВЛЕНИЕМ",
    ]
    if prosecutor:
        lines.append(f"{modes.operator_role(case.case_mode(), 'label')}: {prosecutor}")
    lines += [
        "",
        f"ЗАДАЧА: посмотри сведения по делу и задай {actor_dat} вопросы только о "
        "том, чего не хватает, чтобы первое постановление этого дела было "
        "вынесено верно и чтобы ОДИНАКОВЫЕ сведения повторились во всех "
        "постановлениях дела дословно.",
        "",
    ]
    if missing:
        lines.append("ЧЕГО НЕ ХВАТАЕТ (нашёл клиент — спроси об этом):")
        lines.extend(f"  - {item}" for item in missing)
        lines.append("")
    lines += [
        "Документ в этом ответе НЕ нужен: постановление ещё не выносится. "
        f"Нужны только вопросы {actor_dat}.",
        "ВОПРОСОВ: от одного до шести, каждый — про одно конкретное сведение "
        "(дата, лицо, номер, документ, место, результат действия). Не "
        "спрашивай то, что уже есть в сведениях по делу.",
        "Если сведений достаточно и уточнять нечего — вопросов не задавай, а "
        "вместо блока напиши одну строку: «Сведений достаточно: уточнение не "
        "требуется».",
        "",
        "ФОРМАТ ОТВЕТА — скопируй эти строки ПОСИМВОЛЬНО:",
        ogp_chain.CLARIFY_START,
        f"1. <текст вопроса {actor_dat}>? [тип: один вариант]",
        "- <вариант ответа: юридическое последствие>",
        "- <вариант ответа: другое юридическое последствие>",
        f"2. <текст вопроса {actor_dat}>? [тип: несколько вариантов]",
        "- <вариант ответа>",
        "- <вариант ответа>",
        f"3. <текст вопроса {actor_dat}>? [тип: свободный ответ]",
        ogp_chain.CLARIFY_END,
        "",
        "ТРЕБОВАНИЯ К БЛОКУ ВОПРОСОВ:",
        "1) заголовок и конец блока напечатай ТОЧНО строками из образца: три "
        "знака «=» с обеих сторон обязательны. Нельзя заменять «===» "
        "звёздочками или решётками и нельзя писать заголовок словами без «===» "
        f"— иначе клиент не найдёт блок, и {actor_nom} увидит пустое окно "
        "«Уточнение»;",
        "2) каждый вопрос — отдельной НУМЕРОВАННОЙ строкой («1.», «2.», …), а "
        "после вопроса в квадратных скобках тип: один вариант / несколько "
        "вариантов / свободный ответ;",
        "3) варианты ответа — строками через дефис под своим вопросом;",
        f"4) ответов за {actor_acc} не придумывай, постановление не печатай и "
        "служебных пометок клиента не повторяй.",
        "",
        f"Ответы {actor_gen} уйдут в память дела и будут повторены во всех "
        f"постановлениях дела дословно: {date_word} появится в каждом "
        f"документе одинаково, а если {actor_nom} дату не дал — оборот «от …» не "
        "печатается нигде.",
    ]
    lines.extend(evidence_facts_prompt_lines())
    return "\n".join(lines)


def clarify_request(case: GovCase, kind, prosecutor: str = "",
                    purpose: str = "") -> str:
    """Заявка раунда уточнения: «ЗАЯВКА НА УТОЧНЕНИЕ ШАГА 2 …» (v68, v88).

    Обратная связь по выгрузке «Постановление_68.7z»: прокурору между
    подэтапами нужен слой вопросов — «ИИ формирует вопросы, возможно с
    вариантами ответа и рукописным вводом», и по ответам цепочка меняется.

    Правила, которые здесь соблюдены:

    * один узел — одна заявка — один ответ (стоящее требование v67);
    * v69 (решение пользователя `both`): образец блока вопросов вписан в
      заявку ДОСЛОВНО, вместе с маркерами «===УТОЧНЕНИЕ ЭТАПА===» и
      «===КОНЕЦ УТОЧНЕНИЯ===». Так же в v67 поступили с заявкой этапа 1:
      отсылка к промту привела к тому, что ИИ напечатал заголовки без «===»,
      вопросы без нумерации и варианты без дефиса, разбор дал ноль вопросов и
      окно «Уточнение» осталось пустым (`gov.clarify.applied questions=0`).
      Разбор с v69 понимает оба написания, но формат по-прежнему задан
      дословно;
    * документ в этом ответе не нужен: первый слой подэтапа («2.N-1») уже
      сформирован, а уточнение — слой второй;
    * вопросы и ответы прошлых раундов уходят разделом «УТОЧНЕНИЯ ПОДЭТАПА
      (вопрос — ответ)» из памяти дела и НЕ подменяют поле «Что стало
      известно» (решение пользователя `separate`);
    * новый порядок этапа 2 ИИ возвращает тем же блоком плана, который клиент
      уже умеет читать: одним ответом приходят и вопросы, и адаптация
      (согласовано с пользователем — экономия круга переписки);
    * пересборка запрашивается ТОЛЬКО при поводе (решение `smart`).
    """
    parsed = ogp_stages.parse_node(kind)
    etap = parsed["etap"]
    node = case.work_node(kind)
    plan = case.current_plan() or []
    rounds = len(ogp_stages.clarify_rounds(case, kind))
    actor_dat = modes.operator_role(case.case_mode(), "dative")
    actor_gen = modes.operator_role(case.case_mode(), "genitive")
    actor_acc = modes.operator_role(case.case_mode(), "accusative")
    actor_nom = modes.operator_role(case.case_mode(), "nominative")
    summary_head = (f"УТОЧНЕНИЯ ШАГОВ (вопрос — ответ {actor_gen})"
                    if modes.is_ib(case.case_mode())
                    else ogp_stages.CLARIFY_SUMMARY_HEAD)
    shown_label = clarify_shown_label(kind, rounds, case.case_mode(),
                                      len(plan))
    # v88 (решение `flat_chain`): раунд привязан к ШАГУ, а не к этапу.
    index = steps.number_by_case(case, kind)
    # v89 (выгрузка «Постановление_89.7z»): узел «1» режима прокурора —
    # «Шаг 1 — Описание ситуации» (решение пользователя `row_numbered`).
    # Постановления он не печатает и предыдущего шага у него нет, поэтому
    # тексты ниже идут своей веткой: о полноте описания, а не о результате
    # предыдущего шага.
    situation = (not ogp_stages.previous_kind(case, kind)
                 and modes.is_decree(case.case_mode()))
    ib_initial = modes.is_ib_appeal(case.case_mode()) and str(kind) == "1"
    ib_transfer_source = str(getattr(case, "source", "") or "").strip().lower()
    ib_transfer_path = Path(str(getattr(case, "source_document", "") or ""))
    ib_transfer_verified = (ib_transfer_source in ("government_transfer", "ogp_transferred")
                            and ib_transfer_path.is_file())
    ib_route_question_due = bool(
        ib_initial and not ib_transfer_verified
        and str(getattr(case, "ib_route_status", IB_ROUTE_UNKNOWN) or "")
            == IB_ROUTE_UNKNOWN)
    where = steps.caption_of(index) or _shown(case, kind)
    title = steps.step_title(case, kind)
    # В ветке описания ситуации задача говорит про само описание, а не про
    # «Шаг 1 — «Описание ситуации»»: так фраза читается без спора о роде.
    where_situation = title or steps.SITUATION_WORD
    # v89: у описания ситуации подпись узла и название шага — одно и то же
    # слово, поэтому «Описание ситуации — «Описание ситуации»» не печатается.
    if title and str(title).strip() != str(where).strip():
        where += f" — «{title}»"
    previous = ogp_stages.previous_kind(case, kind)
    previous_index = steps.number_by_case(case, previous) if previous else 0
    previous_label = (steps.caption_of(previous_index)
                      if previous_index else steps.SITUATION_WORD)
    previous_title = steps.step_title(case, previous) if previous else ""
    # v88 (пункт 4 блока промта): шапка заявки — «ЗАЯВКА НА УТОЧНЕНИЕ ШАГА N —
    # ВОПРОСЫ ПРОКУРОРУ». Служебный узел («2.1») и метка раунда прежнего вида
    # («этап 2.1-2») в ней больше не печатаются.
    # v89: запасное слово — РОДИТЕЛЬНЫЙ падеж («Описания ситуации»). Шапка
    # «ЗАЯВКА НА УТОЧНЕНИЕ ОПИСАНИЕ СИТУАЦИИ» из выгрузки — та же падежная
    # ошибка, которую v87.1 исправил в `intake_clarify_request`: профиль режима
    # даёт именительный падеж, а после слова «уточнение» нужен родительный.
    genitive = (steps.SITUATION_WORD_GENITIVE if situation
                else (steps.caption_genitive_of(index)
                      or steps.SITUATION_WORD_GENITIVE))
    lines: list = [
        f"ЗАЯВКА НА УТОЧНЕНИЕ {genitive.upper()} — ВОПРОСЫ {actor_dat.upper()} "
        f"(раунд {shown_label})",
    ]
    # v108.3: реквизит постановления шага уже назначен формой и должен
    # передаваться в каждый раунд уточнения так же, как в заявку документа.
    # Иначе модель повторно спрашивает номер, хотя пользователь уже видит его
    # в поле «Реквизиты постановления / Номер».
    lines.extend(_number_lines(case, kind))
    lines.extend(criminal_case_number_lines(case))
    # v91 (`dja_number_registry`): номер делопроизводства итогового дела ИИ
    # знает из заявки, поэтому не спрашивает его у прокурора в раундах
    # уточнения итога.
    lines.extend(dossier_number_lines(case, kind))
    if prosecutor:
        lines.append(f"{modes.operator_role(case.case_mode(), 'label')}: {prosecutor}")
    saved_evidence = [dict(item) for item in
                      (case.clarify_node(kind).get("evidence_facts") or [])
                      if isinstance(item, dict)]
    if saved_evidence:
        lines.append("СОХРАНЁННЫЕ СТАТУСЫ СУЩЕСТВЕННЫХ ФАКТОВ ЭТОГО УЗЛА:")
        for fact in saved_evidence:
            lines.append(f"- факт: {fact.get('value', '')}; статус: "
                         f"{fact.get('status', '')}; источник: "
                         f"{fact.get('source') or 'не указан'}")
    lines.append("")
    purpose = str(purpose or "").strip().lower()
    if purpose == "redirect" and not situation and not ib_initial:
        lines.append(
            f"ЗАДАЧА: адаптивно уточни, какой орган или подразделение "
            f"компетентно рассмотреть это обращение и какие факты определяют "
            f"подведомственность. Используй полный текст обращения, ответы "
            f"предыдущих проверок и сохранённые ответы прокурора. Не считай "
            f"выбор кнопки доказательством компетенции и не называй адресата "
            f"без основания. Задавай только конкретные недостающие вопросы; "
            f"если сведений достаточно, сообщи, что уточнение завершено, и "
            f"назови установленный маршрут с основанием. Не выноси постановление "
            f"и не фиксируй исход дела в этом ответе.")
    elif situation:
        # v89: постановление этого узла не выносится — описание ситуации
        # документом не оформляется, поэтому «нельзя вынести верно» здесь
        # звучало как задача на несуществующий документ.
        lines.append(f"ЗАДАЧА: один раунд уточнения перед первым постановлением. "
                     f"Задай {actor_dat} вопросы, без ответов на которые "
                     f"{where_situation} нельзя считать полным и нельзя "
                     f"правильно определить дальнейший порядок "
                     f"{_chain_of(case)}.")
    elif ib_initial and ib_route_question_due:
        lines.append(
            "ЗАДАЧА: задай один короткий вопрос только о том, подтвердил ли "
            "ОГП ходатайство и переадресовал ли обращение в IB. Достаточно "
            "прямого ответа сотрудника IB; не требуй отдельный файл или его "
            "реквизиты. Не спрашивай в этом раунде о норме, согласовании или "
            "решении по существу. Не предлагай план до фиксации ответа.")
    elif ib_initial:
        if ib_petition_route_pending(case, kind):
            lines.append(
                "ЗАДАЧА: маршрут уже указан в памяти дела; не спрашивай его "
                "повторно. До подготовки ходатайства проверь фактически "
                "приложенные нормативные PDF на полномочие, основание, адресата "
                "и порядок подачи. Если источник/положение отсутствует, нечитаем "
                "или не подтверждает подачу, не составляй юридический вывод и "
                "запроси источник/проверку. Не выдумывай реквизиты и не утверждай, "
                "что ОГП уже согласовало или выполнило передачу. Спрашивай только "
                "о необходимых фактах обращения, отсутствующих в сохранённых ответах.")
        else:
            lines.append(
                "ЗАДАЧА: маршрут уже указан в памяти дела. Не спрашивай его "
                "повторно. Если материал официально передан, учитывай его как "
                "поступивший в IB и продолжай цепочку только действиями, для "
                "которых приложенная база подтверждает правовое основание. "
                "Задавай только короткие вопросы о конкретных фактах, которых "
                "ещё нет в ответах и которые необходимы для следующего шага.")
    else:
        lines.append(f"ЗАДАЧА: один раунд уточнения между шагами цепочки. Задай "
                     f"{actor_dat} вопросы, без ответов на которые {where} нельзя "
                     f"вынести верно и нельзя правильно определить дальнейший "
                     f"порядок {_chain_of(case)}.")
    lines.extend([
        "ПРИ ПЕРЕСЕЧЕНИИ ВИДОВ ПРОИЗВОДСТВА ИЛИ НЕСКОЛЬКИХ СОСТАВОВ:",
        "Не предполагай по одному названию или общему описанию, какой вид "
        "ответственности, число производств/документов, очередность или "
        "последствия предусмотрены. Установи классификацию, основания, "
        "компетенцию, связь эпизодов и требуемый порядок только по нормативным "
        "PDF, фактически приложенным к текущему делу. Не объединяй и не "
        "разделяй ветви на основании статической схемы. Если PDF не разрешает "
        "вопрос или его не хватает, обозначь пробел и запроси источник/проверку.",
        "Открывай отдельную ветвь только если применимые PDF подтверждают её "
        "допустимость и необходимое основание, а уполномоченный сотрудник дал "
        "требуемое подтверждение. Не считай молчание согласием и не выдумывай "
        "правовую квалификацию или порядок.",
    ])
    if situation:
        # v89: по описанию ситуации постановление не выносится вовсе.
        lines.append("Документ в этом ответе НЕ нужен: по описанию ситуации "
                     "постановление не выносится — раунд идёт ПЕРЕД первым "
                     "постановлением цепочки (решение `clarify_on_step_press`). "
                     "Нужны только вопросы.")
    elif ib_initial:
        lines.append("Документ в этом ответе НЕ нужен: это отдельный раунд "
                     "уточнения до выбора законного следующего действия.")
    else:
        lines.append("Документ в этом ответе НЕ нужен: постановление этого шага "
                     "ещё не вынесено — раунд идёт ПЕРЕД ним (решение "
                     "`clarify_on_step_press`). Нужны только вопросы.")
    if ib_initial and ib_petition_route_pending(case, kind):
        lines.extend(["", ib_petition_defaults_text(case, kind),
                      "Не считай внутреннее согласование доказательством "
                      "внешнего полномочия. Не пропускай вопрос о факте, "
                      "который не подтверждён сохранённым ответом; используй "
                      "только подтверждённые сведения текущей заявки."])
    if (modes.is_ib(case.case_mode())
            and ib_clarify_preflight_complete(case, kind)):
        regulation = str(case.ib_preflight_regulation or "")
        competence = str(case.ib_preflight_competence or "")
        approval = str(case.ib_preflight_approval or "")
        lines.extend([
            "",
            "ПРЕДВАРИТЕЛЬНЫЙ ФИЛЬТР IB УЖЕ ВЫПОЛНЕН ПЕРЕД ЭТИМ ОКНОМ:",
            f"Регламент: {regulation}.",
            f"Компетенция IB: {competence}.",
            f"Обязательные согласования: {approval}.",
            "Полные отчёты двух проверок приложены ниже. Они информируют "
            "сотрудника, но не закрывают окно «Уточнение» и не устанавливают "
            "маршрут передачи. Официальная передача означает, что материал "
            "поступил в IB, но сама по себе не доказывает полномочие на каждое "
            "последующее действие. Продолжай только теми шагами, для которых "
            "приложенная база прямо подтверждает основание и порядок.",
            ("При отсутствии передачи не готовь и не отправляй ходатайство, "
             "пока нормативный PDF текущего дела прямо не подтвердит полномочие, "
             "адресата, основание и процедуру его подачи. Если такого PDF/положения "
             "нет или оно неясно, отметь, что подача не установлена, и запроси "
             "источник/проверку. Не выдумывай нормы или реквизиты и не утверждай, "
             "что ОГП уже одобрило или выполнило передачу. Для иных действий "
             "проверяй основания отдельно."
             if ib_petition_route_pending(case, kind) else
             "Если маршрут не подтверждён, не формируй постановление IB и не "
             "предполагай полномочие подать ходатайство. Для дальнейших действий "
             "проверь основания по нормативным PDF текущего дела; при пробеле "
             "укажи, что требуется источник/проверка."),
            "Учитывай прямые ответы сотрудника IB и запреты текущей заявки: "
            "известный факт не спрашивай повторно, а запрещённое действие не "
            "превращай в вариант ответа.",
            "ОТЧЁТ ПРЕДВАРИТЕЛЬНОЙ ПРОВЕРКИ:",
            str(case.ib_preflight_report or ""),
        ])
    # v88 (решение `in_next_step_round`, пункт 4 блока промта): раунд содержит
    # обе части — «после шага N-1» и «до шага N» — одним окном и одним блоком
    # вопросов со сквозной нумерацией.
    lines.append("")
    if situation:
        # v89: прежний блок печатал «ЧТО ДАЛ ПРЕДЫДУЩИЙ ШАГ: Описание
        # ситуации» для узла, у которого предыдущего шага НЕТ, и следом
        # противоречил сам себе — «отдельного постановления у предыдущего шага
        # нет» и «спроси, исполнено ли постановление предыдущего шага».
        lines.append("ПРЕДЫДУЩЕГО ШАГА НЕТ: это первый раунд дела — опираться "
                     "ещё не на что, постановлений по делу не вынесено.")
        lines.append("  Спроси то, чего не хватает в описании: кто и в "
                     "отношении кого действовал, где и когда произошло "
                     "событие, что именно сделано и чем подтверждается.")
    elif ib_initial:
        lines.append("ПРЕДЫДУЩЕГО ШАГА ПО ЦЕПОЧКЕ НЕТ. Это первичное "
                     "уточнение маршрута, а не проверка исполнения документа.")
        if ib_route_question_due:
            lines.append("  Спроси только: «ОГП уже официально передал материал "
                         "в IB или передачи ещё нет и сотрудник IB хочет "
                         "ходатайствовать о ней?»")
        else:
            route_text = ("официальная передача ОГП в IB подтверждена"
                          if ib_transfer_verified or case.ib_route_status == IB_ROUTE_TRANSFERRED
                          else "официальная передача не подтверждена")
            lines.append("  Уже зафиксировано: " + route_text + ". Не задавай "
                         "повторный вопрос о передаче; переходи только к "
                         "недостающим сведениям для следующего законного шага.")
            if str(getattr(case, "ib_route_answer", "") or "").strip():
                lines.append("  Сохранённый ответ сотрудника о маршруте: "
                             + str(case.ib_route_answer).strip())
    else:
        lines.append(f"ЧТО ДАЛ ПРЕДЫДУЩИЙ ШАГ (спроси об этом, если ответа "
                     f"нет): {previous_label}" +
                     (f" — «{previous_title}»" if previous_title else "") + ".")
        previous_node = case.work_node(previous) if previous else {}
        previous_answer = (ogp_stages.answer_for_context(case, previous)
                           if previous else "")
        if previous_answer:
            lines.append("  Ответ ИИ по предыдущему шагу (кратко, из памяти "
                         "дела):")
            for row in str(previous_answer).splitlines()[:12]:
                lines.append("    " + row)
        elif previous_node.get("answer"):
            lines.append("  Ответ ИИ по предыдущему шагу есть в памяти дела.")
        else:
            lines.append("  Отдельного постановления у предыдущего шага нет — "
                         f"спроси {actor_acc} о том, что по нему установлено.")
        lines.append("  Спроси: исполнено ли постановление предыдущего шага, "
                     "что получено в результате и как это меняет остаток "
                     "цепочки.")
    lines.append("")
    if ib_initial and ib_route_question_due:
        lines.append("ЧЕГО НЕ ХВАТАЕТ: только факта маршрута — состоялась ли "
                     "официальная передача или IB хочет ходатайствовать о ней.")
        lines.append("  Не запрашивай реквизиты документа, если сотрудник выбрал, "
                     "что передачи ещё не было.")
    elif ib_initial:
        lines.append("МАРШРУТ УЖЕ ЗАФИКСИРОВАН. Не спрашивай его повторно и не "
                     "запрашивай реквизиты несуществующего документа. Уточняй "
                     "только один действительно недостающий факт, без которого "
                     "нельзя выбрать следующий законный шаг.")
    else:
        lines.append(f"ЧЕГО НЕ ХВАТАЕТ ДЛЯ {genitive.upper()} И ДАЛЬНЕЙШИХ ШАГОВ:")
        missing = missing_requisites(case, case.case_mode())
        if missing:
            lines.extend(f"  - {item}" for item in missing)
        activity = steps.step_activity(case, kind)
        if activity:
            lines.append(f"  Вид деятельности на этом шаге (по твоему плану): "
                         f"{activity} — спроси сведения, нужные именно для неё.")
        lines.append("  Спроси сведения, нужные для этого шага и для дальнейших "
                     "шагов цепочки: документ, дата, номер, лицо, полномочие, "
                     "результат действия, норма.")
    lines.append("")
    if situation:
        # v89: у первого раунда дела предыдущего шага нет — просить «сначала
        # вопросы о результате предыдущего шага» было не о чем.
        lines.append("Верни ОДИН блок вопросов о сведениях, которых не хватает "
                     "в описании ситуации и которые нужны для первого "
                     "постановления и для дальнейших шагов. Нумерация вопросов "
                     "— одна сквозная.")
    elif ib_initial and ib_route_question_due:
        lines.append("Верни только один короткий вопрос о маршруте IB с двумя "
                     "вариантами: официальная передача уже оформлена / передачи "
                     "нет, сотрудник хочет ходатайствовать. Не спрашивай другие "
                     "сведения в этом раунде.")
    elif ib_initial:
        lines.append("Маршрут уже сохранён в деле. Не спрашивай о нём повторно; "
                     "переходи только к конкретному недостающему факту для "
                     "следующего законного шага. Если правового основания для "
                     "ходатайства или действия нет в PDF, зафиксируй это и "
                     "остановись без нового цикла уточнений.")
    else:
        lines.append("Верни ОДИН блок вопросов: сначала вопросы о результате "
                     "предыдущего шага и его следствии, затем вопросы о "
                     "сведениях для этого шага и дальнейших. Нумерация "
                     "вопросов — одна сквозная, без разделения на два блока.")
    # v88 (решение `links_per_page_after_step`, пункт 6 блока промта): прямые
    # адреса страниц .png постановления ПРЕДЫДУЩЕГО шага прокурор даёт в этом же
    # раунде — строка на страницу. Раздел печатается, когда страницы .png уже
    # есть, а адреса ещё не даны; данные уходят в дело и в «VI. МАТЕРИАЛЫ ДЕЛА»
    # итогового «Дела» без нового вопроса.
    if previous and previous_index and not modes.is_decree(case.case_mode()):
        # v94: в режиме прокурора ссылки на постановления и видео вводятся
        # только в форме итогового шага «Дело», а не вопросами раундов.
        link_rows = step_link_rows(case_png_root(case), case, kind)
        if link_rows:
            lines.append("")
            lines.append(f"ССЫЛКИ НА ПОСТАНОВЛЕНИЕ {steps.caption_of(previous_index).upper()} "
                         f"(ПО СТРАНИЦАМ) — {actor_nom} вводит адрес каждой "
                         "страницы .png этого постановления в том же окне "
                         "раунда:")
            for row in link_rows:
                lines.append(f"  {row['label']}: "
                             f"{row['link'] or '(адрес ещё не введён)'}")
            lines.append("Ответ на этот раздел печатай служебными строками "
                         f"«Ссылка шага {previous_index}, страница K: АДРЕС» — "
                         "по одной строке на страницу, адрес дословно, без "
                         "сокращений. Эти адреса клиент записывает в файл дела "
                         "и сам вставляет в «VI. МАТЕРИАЛЫ ДЕЛА» итогового "
                         "«Дела» (формат раздела — как в пункте 5 блока v87), "
                         "поэтому в заявке «Дела» они придут готовыми "
                         "строками: повторно спрашивать о них не нужно и свои "
                         "адреса не подставляй.")
    if rounds:
        # v88 (решение `no_round_limit`): лимита раундов нет.
        lines.append(f"Это раунд {rounds + 1} (лимита раундов нет). Вопросы "
                     f"прошлых раундов и ответы {actor_gen} на них — в разделе "
                     "«УТОЧНЕНИЯ ШАГОВ» ниже. Новых вопросов задавай только "
                     "столько, сколько действительно нужно; не переспрашивай "
                     f"то, на что {actor_nom} уже ответил.")
    lines.append("ВОПРОСОВ: от одного до шести, каждый — про одно конкретное "
                 "сведение (документ, дата, номер, лицо, полномочие, результат "
                 "действия, норма). Не спрашивай то, что уже есть в сведениях "
                 "по делу.")
    lines.extend(evidence_facts_prompt_lines())
    # Every transition gets one explicit, node-scoped check on whether more
    # action is needed. Keep it out of the initial route/intake question and do
    # not repeat a gate already asked in this node's saved clarification rounds.
    prior_gate = False
    for round_row in ogp_stages.clarify_rounds(case, kind):
        for question in round_row.get("questions") or []:
            value = (question.get("text", "") if isinstance(question, dict)
                     else str(question or ""))
            if re.search(r"нужны ли (?:ещё |дополнительные )?(?:дальнейшие |следующие )?шаги после результата",
                         str(value), re.IGNORECASE):
                prior_gate = True
                break
        if prior_gate:
            break
    completion_answer = ""
    for round_row in ogp_stages.clarify_rounds(case, kind):
        for answer in round_row.get("answers") or []:
            if not isinstance(answer, dict):
                continue
            answer_text = str(answer.get("text") or "").strip()
            if re.search(
                    r"(?:сведений|информации|данных)\s+достаточно.{0,120}"
                    r"(?:заверш|закрыт|оконч)|"
                    r"(?:заверш|закрыт|оконч).{0,120}"
                    r"(?:сведений|информации|данных)\s+достаточно",
                    answer_text, re.IGNORECASE | re.DOTALL):
                completion_answer = answer_text
                break
        if completion_answer:
            break
    if completion_answer:
        lines.append(
            "ПРЯМОЕ РЕШЕНИЕ О ЗАВЕРШЕНИИ УЖЕ СОХРАНЕНО В ПРЕДЫДУЩЕМ "
            f"ОТВЕТЕ {actor_gen.upper()}: «{completion_answer}». Это "
            "окончательный выбор о завершении после указанного результата. "
            "Не задавай снова, в том числе другими словами, нужно ли завершать, "
            "направлять обращение на завершение или продолжать эту же цепочку. "
            "Выполни выбранное завершение; не утверждай, что отдельные "
            "неотвеченные действия (например, передача или уведомление) уже "
            "выполнены — при необходимости укажи их фактический статус. "
            "Отступить от этого решения можно только при наличии новых "
            "существенных сведений, появившихся после ответа прокурора.")
    if previous and not prior_gate:
        gate_after = previous_title or previous_label
        lines.append(
            "ОБЯЗАТЕЛЬНЫЙ КОНТРОЛЬ ПЕРЕХОДА: включи в этот же нумерованный "
            "блок отдельный вопрос прокурору: «Нужны ли дальнейшие шаги после "
            f"результата «{gate_after}», или сведений достаточно для завершения?». "
            "Не подменяй его вопросом о номере дела. Если этот вопрос уже есть "
            "в сохранённых уточнениях узла, не повторяй его.")
    elif previous and prior_gate:
        lines.append("Контрольный вопрос о дальнейших шагах по этому переходу уже "
                     "задан в истории узла; не задавай его повторно.")
    lines.append("ПЕРЕД СОЗДАНИЕМ КАЖДОГО ВОПРОСА сверь его с назначенными выше "
                 "реквизитами постановления и дела, заполненными полями и всеми "
                 f"ответами {actor_gen}. Номер, уже назначенный клиентом, не "
                 "переспрашивай; ранее зарегистрированный номер дела используй "
                 "из памяти без повторного запроса.")
    lines.append(f"Если {actor_nom} уже сообщил квалификацию или выбрал её, сохрани "
                 "это решение дословно и используй дальше. Не пересматривай и "
                 "не задавай общий повторный вопрос о квалификации; спрашивай "
                 "только о новом конкретном факте, которого действительно нет "
                 "в памяти и который необходим для текущего шага.")
    lines.append("Запрос ордера и его авторизация — разные действия. Если запрос "
                 "планом уже предусмотрен к передаче старшему вместе с уголовным "
                 "делом, не предлагай ещё одно итоговое дело ради запроса или "
                 "закрытия и не спрашивай заново, нужен ли уже запланированный "
                 "комплект.")
    lines.append("Если сведений достаточно и уточнять нечего — вопросов не "
                 "задавай, а вместо блока напиши одну строку: «Сведений "
                 "достаточно: уточнение не требуется».")
    lines.append("")
    # v69 (решение пользователя `both`): образец блока — ДОСЛОВНО, маркерами
    # из промта. Отсылка «маркеры заданы в промте» в v68 привела к ответу
    # «УТОЧНЕНИЕ ЭТАПА / вопрос без номера / варианты без дефиса / КОНЕЦ
    # УТОЧНЕНИЯ», который клиент не разобрал (ноль вопросов, пустое окно).
    lines.append("ФОРМАТ ОТВЕТА — скопируй эти строки ПОСИМВОЛЬНО:")
    lines.append(ogp_chain.CLARIFY_START)
    lines.append(f"1. <текст вопроса {actor_dat}>? [тип: один вариант]")
    lines.append("- <вариант ответа: юридическое последствие>")
    lines.append("- <вариант ответа: другое юридическое последствие>")
    lines.append(f"2. <текст вопроса {actor_dat}>? [тип: несколько вариантов]")
    lines.append("- <вариант ответа>")
    lines.append("- <вариант ответа>")
    lines.append(f"3. <текст вопроса {actor_dat}>? [тип: свободный ответ]")
    lines.append(ogp_chain.CLARIFY_END)
    lines.append("")
    lines.append("ТРЕБОВАНИЯ К БЛОКУ ВОПРОСОВ:")
    if ib_route_question_due:
        lines.append("ПЕРВЫЙ ВОПРОС IB — ровно один, простыми словами: "
                     "«Материал уже официально передан ОГП в IB или передачи "
                     "ещё нет и сотрудник IB хочет ходатайствовать о ней?»")
        lines.append("Варианты ровно два: «Да, ОГП уже официально передал "
                     "материал в IB (есть оформленный документ)» и «Нет, "
                     "передачи ещё нет; сотрудник IB хочет ходатайствовать о "
                     "передаче». Не спрашивай реквизиты, пока не выбран первый "
                     "вариант. Не добавляй к этому вопросу норму, компетенцию, "
                     "согласование или выбор дальнейшего процессуального "
                     "действия.")
    lines.append("1) заголовок и конец блока напечатай ТОЧНО строками из "
                 "образца: три знака «=» с обеих сторон обязательны. Нельзя "
                 "заменять «===» звёздочками или решётками, нельзя писать "
                 "заголовок словами без «===» и нельзя добавлять в него номер "
                 f"шага — иначе клиент не найдёт блок, и {actor_nom} увидит "
                 "пустое окно «Уточнение»;")
    lines.append("2) каждый вопрос — отдельной НУМЕРОВАННОЙ строкой («1.», "
                 "«2.», «3.» … номера подряд, без пропусков), весь вопрос — в "
                 "одной строке, без переносов;")
    lines.append("3) в конце строки вопроса в квадратных скобках тип: «[тип: "
                 "один вариант]», «[тип: несколько вариантов]» или «[тип: "
                 "свободный ответ]»;")
    lines.append("4) варианты ответа — отдельными строками через дефис под "
                 "своим вопросом: не меньше двух для «один вариант» и для "
                 "«несколько вариантов», ни одного для «свободный ответ»;")
    lines.append(f"5) варианты формулируй так, чтобы {actor_nom} выбирал между "
                 "юридическими последствиями, а не между словами;")
    lines.append("6) между заголовком блока и его концом не печатай ничего "
                 "кроме вопросов и их вариантов: ни постановления, ни "
                 f"служебного блока {_check_word(case)}, ни "
                 f"{_variants_of(case)}, ни рекомендаций {actor_dat}.")
    # v92 (пункты 10 и 21 «Обратная связь.docx» выгрузки
    # «Постановление_92.7z»: «Как я и говорил, ИИ задает те же самые вопросы»,
    # «ИИ повторяет свои ранее заданные вопросы»; пункт 2: «Дважды не распознал
    # вопросы из «Уточнение» и заставил дважды нажать «Повторить….»»): в
    # выгрузке узел «3» поднял пять раундов (3-2…3-6), и в каждом ИИ
    # возвращал те же вопросы — прокурор отвечал на них заново, раунд
    # переоткрывался (`gov.clarify.reopened` × 8), а шаг так и не закрылся.
    # Правило дословно: вопрос, на который прокурор уже ответил, считается
    # закрытым; раунд закрыт — он не открывается снова; новый раунд спрашивает
    # только то, чего в ответах ещё нет.
    lines.append("7) вопросы прошлых раундов НЕ повторяй: раздел "
                 f"«{summary_head}» ниже — это уже "
                 f"полученные ответы {actor_gen}, они закрыты и повторному "
                 "вопросу не подлежат. В новом раунде спрашивай ТОЛЬКО то, "
                 "чего в этих ответах нет и без чего шаг нельзя вынести. "
                 "Если нового не осталось — блока вопросов не печатай, а "
                 "напиши одну строку: «Сведений достаточно: уточнение не "
                 "требуется». Закрытый раунд не открывай заново и не "
                 "переспрашивай то же самое другими словами. Сверяй смысл "
                 "вопроса со всеми уже заполненными ответами и фактами дела, "
                 "а не только с точным текстом прежнего вопроса; если ответ "
                 "покрывает факт, повторный вопрос не задавай.")
    if modes.is_decree(case.case_mode()):
        mode_name = ("режиме IB" if modes.is_ib(case.case_mode())
                     else "режиме постановления прокурора")
        lines.append(f"В {mode_name} НЕ спрашивай в "
                     "«Уточнении» прямые URL на видео, страницы постановлений, "
                     "материалы или запрос AS: для них есть поля в форме "
                     "последнего шага «Дело». НИКОГДА не спрашивай, выдан или "
                     "авторизован ли ордер AS. Поле формы «Дело» принимает "
                     "ссылку только на документ запроса о выдаче AS.")
    reason = ogp_stages.adaptive_reason(case)
    if reason and etap == 2:
        lines.append("")
        lines.append("АДАПТАЦИЯ ЦЕПОЧКИ (повод: " + reason + "). Оцени, нужно "
                     f"ли по этим сведениям изменить ОСТАТОК {_chain_of(case)}. "
                     "Если нужно — после блока вопросов верни новый порядок "
                     f"{_chain_of(case)} тем же блоком плана, что и при "
                     "калибровке порядка (маркеры из промта): выполненные "
                     "шаги не трогай и сохрани их названия дословно "
                     "первыми шагами, дальше — только то, что действительно "
                     "нужно по установленным обстоятельствам. Если порядок "
                     "менять не нужно — блока плана не добавляй.")
        # v92 (пункты 3 и 14 «Обратная связь.docx»: «в уточнение спрашивал и
        # предлагал ордер «AS» но шаг с ордером так и не появился», «ИИ не
        # предлагает в «Шаг x - …» … сделать ордера, его сделать в виде .png
        # документа»): предложение отдельного документа в тексте вопроса
        # шагом не становится — у шага нет узла, поэтому документ не
        # запрашивается и .png не печатается. Правило одно на все заявки
        # пересборки остатка цепочки (`separate_document_rule`).
        lines.append(separate_document_rule())
    else:
        lines.append("")
        lines.append(f"Порядок {_chain_of(case)} в этом ответе не меняй: "
                     f"блока плана не нужно (пересборку {actor_nom} запросит "
                     "отдельной кнопкой, когда она понадобится).")
    lines.append("")
    lines.append(ogp_stages.context_block(case, kind))
    if etap == 2:
        done = _plan_rows(case, plan, True)
        if done:
            lines.append("УЖЕ ВЫНЕСЕНО ПО ДЕЛУ: " + done)
        rest = _plan_rows(case, plan, False)
        if rest:
            lines.append("ОСТАЛОСЬ ПО ПЛАНУ: " + rest)
    user_input = str(node.get("input", "") or "").strip()
    if user_input:
        lines.append("")
        lines.append(f"ЧТО СТАЛО ИЗВЕСТНО (ввод {modes.operator_role(case.case_mode(), 'genitive')}, учти обязательно):")
        lines.append(user_input)
    lines.extend(_facts_lines(case, stage_meta(
        _normalize_stage_kind("measure" if etap == 2 else "close"))))
    lines.append("")
    lines.append(f"Постановлений, служебного блока {_check_word(case)}, "
                 f"{_variants_of(case)} и рекомендаций "
                 f"{actor_dat} в этом ответе не нужно — только блок вопросов (и, "
                 f"если есть повод, блок нового порядка {_chain_of(case)}).")
    return "\n".join(lines).rstrip() + "\n"


def adaptive_request(case: GovCase, prosecutor: str = "") -> str:
    """Заявка кнопки «Адаптировать цепочку» (v68, решение пользователя `smart`).

    Без повода остаток цепочки автоматически не пересобирается — тогда
    пересборку прокурор запрашивает этой кнопкой явно. Ответ ИИ — только блок
    плана цепочки: он применяется тем же путём, что и согласованный порядок
    (`GovCase.apply_new_order`), поэтому выполненные шаги не теряются.
    """
    chain = case.active_chain()
    # v87.1 (работа над ошибками): шапка заявки говорила «ЦЕПОЧКИ ЭТАПА 2» в
    # обоих режимах, хотя тело той же заявки — в нумерации окна (`_chain_of`,
    # `_plan_header`, `_plan_rows`). В надзорном режиме этапа 2 нет: цепочка
    # постановлений по существу показана как «Этап 1».
    # v88 (решения `flat_chain` и `keep_chain_variants`): адаптивный вариант
    # цепочки остаётся («Цепочка Z»), а шаги внутри него нумеруются сквозной
    # нумерацией окна, поэтому шапка одна на оба режима.
    lines = ["ЗАЯВКА НА АДАПТАЦИЮ ЦЕПОЧКИ ШАГОВ (адаптивный вариант)"]
    if prosecutor:
        lines.append(f"{modes.operator_role(case.case_mode(), 'label')}: {prosecutor}")
    lines.append("")
    lines.append(ogp_stages.context_block(case, ""))
    lines.append(f"{_plan_header(case)} (вариант "
                 f"{case.work_letter} — {chain.get('title', '')}):")
    for step in case.current_plan() or []:
        number = int(step.get("n") or 0)
        node = case.work_node(f"2.{number}")
        mark = "выполнен" if node.get("done") else "не выполнен"
        rounds = len(ogp_stages.clarify_rounds(case, f"2.{number}"))
        extra = f", раундов уточнения: {rounds}" if rounds else ""
        lines.append(f"  {number}. {step.get('title', '')} — {mark}{extra}")
    lines.append("")
    reason = ogp_stages.adaptive_reason(case)
    if reason:
        lines.append("ПОВОД ПЕРЕСОБРАТЬ ОСТАТОК: " + reason)
        lines.append("")
    lines.append(f"ЗАДАЧА: по сведениям дела пересобери ОСТАТОК "
                 f"{_chain_of(case)} так, чтобы он был законным и рабочим. "
                 "Выполненные шаги не меняй — они уже закрыты "
                 "постановлениями: сохрани их названия дословно первыми "
                 "шагами. Дальше оставь только то, что действительно нужно по "
                 "установленным обстоятельствам: лишний шаг убери, "
                 f"недостающий добавь, {_final_word(case)} подстрой под новый "
                 "порядок.")
    # v92 (п.3, п.14): недостающий отдельный документ (ордер «AS», протокол,
    # требование) добавляется ОТДЕЛЬНЫМ шагом — его печатают в .png.
    lines.append("")
    lines.append(separate_document_rule())
    lines.append(f"Ответь ТОЛЬКО блоком плана {_chain_of(case)} (маркеры из "
                 "промта, как при калибровке порядка): нумерованные строки "
                 "«название шага — вид деятельности — ЗАЧЕМ: зачем он нужен». "
                 "Постановлений, "
                 f"служебного блока {_check_word(case)}, цепочек-вариантов и "
                 "рекомендаций в этом ответе не нужно.")
    # v71 (решение пользователя `tolerant_plus_sample_plus_retry`): в выгрузке
    # «Постановление_70.7z» единственная заявка адаптации получила ответ с
    # заголовком «ПЛАН ЭТАПА 2» БЕЗ «===» и четырьмя строками БЕЗ нумерации
    # («Об истребовании информации из отдела кадров — подтвердить статус …»).
    # Разбор стал терпимым (`ogp_chain.parse_plan` нумерует строки сам), но
    # заявка по-прежнему требует маркеры и номера дословно и показывает образец
    # ПОСИМВОЛЬНО — как это сделано в заявке уточнения.
    lines.append("")
    lines.append("ФОРМАТ ОТВЕТА — скопируй эти строки ПОСИМВОЛЬНО:")
    lines.append(ogp_chain.PLAN_START)
    # v88 (пункт 2 блока промта, решение `ai_named_steps`): строка плана несёт
    # номер, НАЗВАНИЕ постановления, ВИД ДЕЯТЕЛЬНОСТИ (после «—») и «ЗАЧЕМ:».
    lines.append("1. <название шага дословно из текущего порядка> — <вид "
                 "деятельности> — ЗАЧЕМ: <зачем этот шаг нужен>")
    lines.append("2. <название следующего шага> — <вид деятельности> — ЗАЧЕМ: "
                 "<зачем этот шаг нужен>")
    lines.append("3. <название нового шага, если он появился по новым "
                 "сведениям> — <вид деятельности> — ЗАЧЕМ: <зачем он нужен>")
    lines.append(ogp_chain.PLAN_END)
    lines.append("")
    lines.append("ТРЕБОВАНИЯ К БЛОКУ ПЛАНА:")
    lines.append("1) заголовок и конец блока напечатай ТОЧНО строками из "
                 "образца: три знака «=» с обеих сторон обязательны;")
    lines.append("2) каждый шаг — отдельной НУМЕРОВАННОЙ строкой («1.», «2.», "
                 "«3.» … номера подряд, без пропусков), весь шаг — в одной "
                 "строке, без переносов;")
    lines.append("3) выполненные шаги идут первыми, их названия — дословно "
                 f"из раздела «{_plan_header(case)}» выше;")
    lines.append("4) ничего, кроме этого блока, в ответе не печатай.")
    return "\n".join(lines).rstrip() + "\n"


def clarify_shown_label(kind, rounds: int, mode: str = "",
                        plan_size: int = 0) -> str:
    """Метка раунда уточнения в нумерации окна: «2.1-2» → «2-2» (v88).

    Хранение не меняется: внутри дела раунд по-прежнему привязан к служебному
    узлу «2.1», а прокурор видит сквозной номер шага. Правило одно на все места
    печати (решение v87.1 `one_round_label`, перенесено на плоскую нумерацию
    решением v88 `one_round_before_and_after`).
    """
    return steps.shown_round_label(
        ogp_chain.clarify_round_label(kind, rounds), mode, plan_size)


def clarify_request_name(kind, rounds: int, mode: str = "",
                         plan_size: int = 0) -> str:
    """Имя файла заявки уточнения в папке этапа: «Уточнение 1.1-2.txt».

    Решение пользователя `separate`: раунд сохраняется рядом с документом
    подэтапа, чтобы в папке «Этап 1.1 — истребование» была видна вся работа по
    узлу: постановление (первый слой) и уточнения (второй и дальше).

    v84 (находка 1 по выгрузке «Постановление_84.7z»): метка в имени файла — в
    нумерации РЕЖИМА. Замечание: папка и PNG говорили «Этап 1.1», а файл рядом
    назывался «Уточнение 2.1-2.txt» — служебный номер узла («2.1») просачивался
    в имя, которое видит прокурор.
    """
    return f"Уточнение {clarify_shown_label(kind, rounds, mode, plan_size)}.txt"


def stage_artifacts(root, case: GovCase, kind: str, stage_index: int,
                    doc, answer_text: str, step_number: int = 0) -> dict:
    """Складывает ответ ИИ этапа: текст, поля и PNG — в свою папку (v42).

    PNG печатается вызывающим кодом (здесь нет Pillow-рендера), но имена
    файлов и папка этапа определяются здесь — так их видят и форма, и main.
    """
    if not step_number and kind == STAGE_MEASURE:
        step_number = int(case.current_work_step().get("n") or 0)
    folder = stage_folder(root, doc.get("doc_number") or case.number,
                          stage_index, kind, case_number=case.number,
                          step_number=step_number,
                          doc_type=doc.get("doc_type"))
    written = {}
    stem = stage_stem(doc.get("doc_number") or case.number, stage_index, kind,
                      doc.get("doc_type"), step_number=step_number)
    raw = str(answer_text or "")
    if raw.strip():
        path = folder / "ИИ-ответ.txt"
        path.write_text(raw.replace("\r\n", "\n"), encoding="utf-8")
        written["answer"] = path
    path = folder / "ИИ-поля.json"
    path.write_text(json.dumps(doc.to_dict(), ensure_ascii=False, indent=2),
                    encoding="utf-8")
    written["fields"] = path
    path = folder / "ИИ-документ.txt"
    path.write_text(doc.to_document_txt(), encoding="utf-8")
    written["document"] = path
    path = folder / "Этап.txt"
    path.write_text(
        f"Этап: {stage_index}. {stage_title(kind)}\n"
        f"Обращение №: {case.number}\n"
        f"Состояние: {case.status_label()}\n"
        f"Документ: {stem}\n",
        encoding="utf-8")
    written["stage"] = path
    written["stem"] = stem
    written["folder"] = folder
    return written


# ------------------------------------------------------------------ v43.2 ---
#  Формирование документа по делу со статусом «Отказано».
#
#  Замечание: «если обращение имеет статус "Отказано", сформировать .png
#  постановление всё равно нужно». До этой правки форма открывала такое дело
#  сразу на этапе 2 («санкция»), а `_form` требовал «Сначала примите обращение
#  (этап 1)» и «Обстоятельства» — то есть отказ в принятии вообще нельзя было
#  оформить постановлением. Документ об отказе — это ПЕРВИЧНОЕ решение
#  (этап 1), его и должно печатать PNG.

#: Этап документа (вкладка «Постановление») ↔ вид этапа дела (v49).
#: Два значения `gdata.GOV_STAGE_*` — это «Вид решения», а не «этап»; этап
#: дела один и тот же, поэтому связь задаётся явно, а не «угадывается» по
#: названию документа.
GOV_STAGE_TO_KIND: dict = {
    gdata.GOV_STAGE_PRIMARY: STAGE_INTAKE,
    gdata.GOV_STAGE_FINAL: STAGE_MEASURE,
}

#: Обратное соответствие: вид этапа дела → этап документа.
KIND_TO_GOV_STAGE: dict = {
    STAGE_INTAKE: gdata.GOV_STAGE_PRIMARY,
    STAGE_REDIRECT: gdata.GOV_STAGE_PRIMARY,
    STAGE_MEASURE: gdata.GOV_STAGE_FINAL,
    STAGE_ADDITIONAL: gdata.GOV_STAGE_FINAL,
    STAGE_RECHECK: gdata.GOV_STAGE_FINAL,
    STAGE_APPEAL: gdata.GOV_STAGE_FINAL,
    STAGE_CLOSE: gdata.GOV_STAGE_FINAL,
}


def stage_kind_for_gov_stage(stage: str) -> str:
    """Вид этапа дела по этапу документа («1. Первичное решение» → принятие)."""
    return GOV_STAGE_TO_KIND.get(str(stage or ""), STAGE_INTAKE)


def gov_stage_for_kind(kind: str) -> str:
    """Этап документа по виду этапа дела (v49).

    v64: принимает и узел цепочки («2.1») — иначе подэтап этапа 2 получал
    `doc_stage = primary` (этап 1) и неверный «Вид документа» по умолчанию.
    """
    return KIND_TO_GOV_STAGE.get(_normalize_stage_kind(kind),
                                 gdata.GOV_STAGE_PRIMARY)


def stage_kind_for_node(node: str) -> str:
    """Вид этапа дела по узлу цепочки: «1» / «2.N» / «3» (v62.3).

    В v62 вкладки «Постановление» с комбобоксом этапа нет — этап берётся из
    узла, который прокурор ведёт в «Цепочке этапов». Узел этапа 1 — первичное
    решение по обращению, любой подэтап 2.N — санкция по существу, узел 3 —
    итог по обращению.
    """
    key = str(node or "").strip()
    if key.startswith("эт."):
        key = key[3:]
    if not key:
        return STAGE_INTAKE
    if key == "1":
        return STAGE_INTAKE
    if key == "3":
        return STAGE_CLOSE
    if key.startswith("2"):
        return STAGE_MEASURE
    return STAGE_INTAKE


def primary_stage_kind(case: "GovCase") -> str:
    """Этап для печати документа об отказе: всегда этап первичного решения."""
    if case is not None and case.refused() and not case.accepted():
        return STAGE_INTAKE
    return case.open_stage_kind() if case is not None else STAGE_INTAKE


def stage_block_reason(case: "GovCase", kind: str) -> str:
    """Почему этот этап нельзя печатать по состоянию дела (пусто — можно).

    Единственный запрет — санкция без принятого обращения. Для отказа в
    принятии этап 1 разрешён: именно им и оформляется отказ.
    """
    if kind == STAGE_MEASURE and not case.can_measure():
        return "Санкцию можно оформить только после принятия обращения (этап 1)"
    return ""


def stage_is_ready(case: "GovCase", kind: str, reason: str) -> bool:
    """Доступен ли этап в списке (v43.2: отказ не блокирует этап 1)."""
    if reason:
        return False
    return bool(stage_meta(kind)) and (
        kind != STAGE_MEASURE or case.can_measure())


def dossier_form_state(row: dict | None, pages: list | None = None) -> dict:
    """Восстановить статическую форму материалов из сохранённых ручных данных.

    `source_label` — постоянный ключ страницы PNG, `caption` — её редактируемый
    текст гиперссылки. Это разделение сохраняет соответствие при повторном
    открытии формы, даже если пользователь изменил подпись.
    """
    row = row if isinstance(row, dict) else {}
    pages = pages or []
    imported = bool(row.get("imported_from_clarify"))
    page_answers, page_captions = {}, {}
    video_caption, video_url = "", ""
    material_pairs = []
    page_labels = {str(page.get("label") or page.get("file") or "").strip()
                   for page in pages if isinstance(page, dict)}
    if not imported:
        for record in row.get("page_rows") or []:
            if not isinstance(record, dict):
                continue
            key = str(record.get("source_label") or "").strip()
            url = str(record.get("url") or "").strip()
            if key and url:
                page_answers[key] = url
                page_captions[key] = str(record.get("caption") or key)
        video_record = row.get("video_material") or {}
        if isinstance(video_record, dict):
            video_caption = str(video_record.get("caption") or "").strip()
            video_url = str(video_record.get("url") or "").strip()
    known_urls = set(page_answers.values()) | ({video_url} if video_url else set())
    if not imported:
        for raw in row.get("lines") or []:
            name, url = parse_page_answer_row(str(raw or ""))
            if not name or not url or url in known_urls:
                continue
            if name in page_labels:
                page_answers[name] = url
                page_captions[name] = name
            elif name.casefold().startswith(("видеозапись", "видеофиксация")) \
                    and not video_url:
                video_caption, video_url = name, url
            else:
                material_pairs.append((name, url))
    return {"page_answers": page_answers, "page_captions": page_captions,
            "video_caption": video_caption, "video_url": video_url,
            "material_pairs": material_pairs}
