"""postanovlenie_data.py — данные постановления и разбор ответа ИИ (v27).

Задача новой версии: пользователь заполняет форму, программа формирует
структурированный .txt, прикрепляет его в чат, ИИ отвечает строго в рамках
постановления и помечает ответ триггером. Этот модуль отвечает за три вещи:

1. Модель данных постановления (`Postanovlenie`) — единый словарь полей,
   который понимают и форма, и .txt, и рендер в PNG.
2. Сериализация в .txt «как документ» и обратно (для истории и правок).
3. Разбор ответа ИИ по триггерам: `===ПОСТАНОВЛЕНИЕ===`, `===КОНЕЦ ОТВЕТА===`,
   поля `Ключ: значение`, нумерованные пункты постановляющей части.

Модуль намеренно не зависит от PyQt: его можно проверять автотестами и
переиспользовать в консольных инструментах.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path

# --------------------------------------------------------------------------- #
#  Триггеры. Их имена — часть контракта с промтом (см. ПРОМТ_ПОСТАНОВЛЕНИЯ.md)
# --------------------------------------------------------------------------- #

TRIGGER_DOC_START = "===ПОСТАНОВЛЕНИЕ==="
TRIGGER_DOC_END = "===КОНЕЦ ПОСТАНОВЛЕНИЯ==="

#: v87 (`drop_marker_inline`): маркер итогового дела в ответе ИИ — «ИТОГОВОЕ
#: ДЕЛО: нужно» / «ИТОГОВОЕ ДЕЛО: не нужно». Ищет и отдельную строку, и
#: приклеенный к концу пункта хвост: в выгрузке «Постановление_86.7z» ИИ
#: дописал маркер после «КОНЕЦ ПОСТАНОВЛЕНИЯ», разбор завёл его СЕДЬМЫМ
#: пунктом ПОСТАНОВИЛ, и он напечатался в «0001-4 — Этап 3 — стр. 3.png»
#: («…законом «О судебной системе штата Сан-Андреас». ИТОГОВОЕ ДЕЛО: нужно»).
NEED_MARK_RE = re.compile(r"ИТОГОВОЕ\s+ДЕЛО:\s*(?:нужно|не нужно)\s*[.!]?",
                          re.IGNORECASE)
TRIGGER_ANSWER_END = "===КОНЕЦ ОТВЕТА==="
#: Имя вложенного файла, по которому промт понимает «это заявка на постановление».
DOC_MARKER_NAME = "ПОСТАНОВЛЕНИЕ"
DOC_MARKER_SUFFIX = ".txt"

#: Поля шаблона (Шаблон.txt) — используются для автозаполнения формы.
TEMPLATE_FIELDS = ("Name", "ID", "Fraction", "Rang", "Department", "JobTitle")

#: Единый список полей постановления: (ключ, подпись в форме, подпись в .txt).
DOC_FIELDS: tuple[tuple[str, str, str], ...] = (
    ("vedomstvo", "Ведомство", "Ведомство"),
    ("podrazdelenie", "Подразделение", "Подразделение"),
    ("doc_type", "Вид документа", "Вид документа"),
    ("doc_title", "Заголовок документа", "Заголовок"),
    ("doc_number", "Номер документа", "Номер"),
    ("doc_date", "Дата документа", "Дата"),
    ("author_name", "Кто выносит (И. Фамилия)", "Постановление вынес"),
    ("author_rank", "Звание / должность", "Должность"),
    ("subject_name", "Кому (И. Фамилия)", "В отношении"),
    ("subject_id", "Удостоверение №", "Удостоверение"),
    ("subject_rank", "Звание сотрудника", "Звание сотрудника"),
    ("subject_department", "Отдел сотрудника", "Отдел сотрудника"),
    ("violation_act", "Нарушенный акт", "Нарушенный акт"),
    ("violation_clause", "Пункт / статья / часть", "Пункт нарушения"),
    # v33: нормативное основание шире одного устава — процессуальные нормы,
    # УК, иные акты «в части касающейся».
    ("legal_basis", "Нормативное основание", "Нормативное основание"),
    ("penalty", "Взыскание", "Взыскание"),
    ("situation", "Обстоятельства", "Обстоятельства"),
    # v33 (замечание): строки «Доказательства» в бланке больше нет.
    ("extra", "Дополнительно", "Дополнительно"),
)

FIELD_LABELS = {key: label for key, _form, label in DOC_FIELDS}
FORM_LABELS = {key: form for key, form, _label in DOC_FIELDS}

#: Виды постановлений, которые форма умеет собирать уже сейчас.
#: Универсальность на будущее: сюда добавляются жалобы/иски/обращения.
DOC_TYPES = (
    "Постановление о выдаче дисциплинарного взыскания",
    "Постановление о снятии дисциплинарного взыскания",
    "Постановление о проведении внутренней проверки",
    "Постановление об отстранении от службы",
)

#: Виды взысканий. v78: это ЗАПАСНОЙ список для проверки и разбора, а не
#: источник нормы. Перечень взысканий и вилку по пунктам задаёт устав
#: ведомства в слое 3 файла базы (`основной источник комплекта` → `ЗБ.pdf`): локальный
#: снимок устава `data/reestr/` из продукта удалён по решению пользователя
#: («Удали data/reestr, устав есть в .pdf файле как для LSPD так и для
#: LSCSD»), а в форме IAD список больше не предлагается — вид взыскания
#: определяет ИИ по уставу своего ведомства (решение `ai_only`).
PENALTIES = (
    "предупреждение",
    "устный выговор",
    "строгий выговор",
    "переаттестация",
    "понижение",
    "увольнение",
)

#: Родительный падеж для формулировки «в виде …» (документ пишется по-русски,
#: поэтому «в виде строгого выговора», а не «в виде строгий выговор»).
PENALTY_GENITIVE = {
    "предупреждение": "предупреждения",
    "устный выговор": "устного выговора",
    "строгий выговор": "строгого выговора",
    "переаттестация": "переаттестации",
    "понижение": "понижения",
    "увольнение": "увольнения",
}

#: Начала формулировок нарушения, которые в постановлении идут в родительном
#: падеже: «в связи с нарушением пункта 19) части 1 статьи «а»».
_CLAUSE_GENITIVE = (
    ("пункт ", "пункта "),
    ("часть ", "части "),
    ("статья ", "статьи "),
    ("статьи ", "статьи "),
    ("подпункт ", "подпункта "),
    ("раздел ", "раздела "),
)


def penalty_instrumental(penalty: str) -> str:
    """«строгий выговор» -> «строгого выговора» (для фразы «в виде …»).

    Возвращает "" для пустых значений и для «заглушек» вида «дисциплинарное
    взыскание»: в документе нельзя писать «взыскание в виде дисциплинарного
    взыскания» — нужен конкретный вид из перечня п. 4.1 Устава LSCSD.
    """
    text = _clean(penalty).lower().strip(" .")
    if not text:
        return ""
    if text in PENALTY_GENITIVE:
        return PENALTY_GENITIVE[text]
    for nominative, genitive in PENALTY_GENITIVE.items():
        if text.startswith(nominative):
            return genitive + text[len(nominative):]
    # «дисциплинарное взыскание», «взыскание», «наказание» — не вид взыскания
    if "взыскани" in text or "наказани" in text:
        return ""
    return _clean(penalty)


#: v33: ориентиры тяжести (Устав LSCSD, гл. III–IV). Нужны, чтобы взыскание
#: не сводилось к «строгому выговору» там, где проступок легче или тяжелее.
#: Ключ — вид взыскания, значение — слова-признаки проступка.
PENALTY_HINTS = (
    ("предупреждение",
     ("опоздал", "опоздание", "незначительн", "впервые", "мелк", "небрежн",
      "незначительный", "устное замечание", "формальн")),
    ("устный выговор",
     ("нарушил форму одежды", "дресс-код", "дресс код", "не выполнил приказ",
      "пререкани", "грубость", "халатн")),
    ("строгий выговор",
     ("систематическ", "повторн", "грубое нарушение", "оскорбл", "неуважени",
      "субординац", "отказ выполнять приказ")),
    ("переаттестация",
     ("несоответств", "квалификац", "профпригодн", "не сдал", "аттестац")),
    ("понижение",
     ("превышение полномочий", "халатность", "сокрытие", "фальсификац",
      "злоупотребл")),
    ("увольнение",
     ("тяжк", "особо тяжк", "преступлен", "коррупц", "взятк", "применение силы",
      "незаконное задержание", "угроз")),
)


def suggest_penalty(situation: str) -> str:
    """Подсказывает вид взыскания по описанию проступка (v33).

    Пользователь просил не ограничиваться выговорами: если обстоятельства
    описывают тяжёлый проступок — ориентир на увольнение/понижение, если
    незначительный — предупреждение. Это лишь ОРИЕНТИР для ИИ и для формы:
    окончательное решение всё равно за ИИ (он видит устав), а пользователь
    может выбрать любое взыскание из перечня п. 4.1.
    """
    text = _clean(situation).lower()
    if not text:
        return ""
    best, best_score = "", 0
    for penalty, markers in PENALTY_HINTS:
        score = sum(1 for marker in markers if marker in text)
        if score > best_score:
            best, best_score = penalty, score
    return best


#: Слова, которыми в уставе обозначены виды взысканий (для разбора перечня
#: «[ Строгий выговор / Понижение / Увольнение ]»).
_PENALTY_CANON = (
    ("строгий выговор", "строгий выговор"),
    ("устный выговор", "устный выговор"),
    ("переаттестац", "переаттестация"),
    ("предупрежд", "предупреждение"),
    ("понижен", "понижение"),
    ("увольнен", "увольнение"),
)


def parse_allowed_penalties(text: str) -> list:
    """Перечень допустимых взысканий из пункта устава: «… [ A / B / C ]».

    Устав LSCSD у каждого пункта главы VIII прямо указывает вилку наказаний,
    например «8.1 … [ Строгий выговор / Понижение / Увольнение ]». Именно по
    этой вилке и нужно проверять применимость взыскания (замечание анализа).
    """
    raw = str(text or "")
    if "[" not in raw or "]" not in raw:
        return []
    inside = raw[raw.index("[") + 1: raw.rindex("]")].lower()
    allowed = []
    for marker, canon in _PENALTY_CANON:
        if marker in inside and canon not in allowed:
            allowed.append(canon)
    return allowed


def _clause_numbers(clause: str) -> list:
    """Номера пунктов устава из строки: «пункты 8.1 и 8.24» -> [8.1, 8.24]."""
    return re.findall(r"\b(\d{1,2}\.\d{1,2})\b", str(clause or ""))


def allowed_penalties_for(clause: str, regulation) -> list:
    """Какие взыскания допускает устав за указанные пункты (пересечение)."""
    if regulation is None:
        return []
    numbers = _clause_numbers(clause)
    if not numbers:
        return []
    allowed_per_clause = []
    for number in numbers:
        for text in getattr(regulation, "articles", {}).values():
            if str(text).strip().startswith(number):
                allowed = parse_allowed_penalties(text)
                if allowed:
                    allowed_per_clause.append(set(allowed))
                break
    if not allowed_per_clause:
        return []
    common = set.intersection(*allowed_per_clause)
    # Порядок — как в уставе (п. 4.1): от мягкого к строгому.
    return [name for name in ("предупреждение", "устный выговор", "строгий выговор",
                              "переаттестация", "понижение", "увольнение")
            if name in common]


def normalize_penalty(penalty: str) -> str:
    """Приводит взыскание к виду из перечня п. 4.1 Устава LSCSD.

    Понимает падежи и вольные формулировки: «строгого выговора» -> «строгий
    выговор», «устный» -> «устный выговор». Неизвестное значение не
    выдумывает — возвращает пустую строку, и тогда пункт строится без него.
    """
    text = _clean(penalty).lower().strip(" .")
    if not text or "взыскани" in text or "наказани" in text:
        return ""
    for nominative, genitive in PENALTY_GENITIVE.items():
        if text in (nominative, genitive) or text.startswith(nominative):
            return nominative
    if text.startswith("строг"):
        return "строгий выговор"
    if text.startswith("устн"):
        return "устный выговор"
    if text.startswith("выговор"):
        return "строгий выговор"
    if text.startswith("уволь"):
        return "увольнение"
    if text.startswith("пониж"):
        return "понижение"
    if text.startswith("переаттест"):
        return "переаттестация"
    if text.startswith("предупрежд"):
        return "предупреждение"
    return ""


def clean_position(rank: str) -> str:
    """Оставляет только должность внутри фракции.

    Замечание: «Куратор отдела IAD (Assistent sheriff), Сенатор» — в документе
    должна быть только должность во фракции, без внешних статусов (Сенатор,
    Губернатор, Адвокат и т. п.).
    """
    text = _clean(rank)
    if not text:
        return ""
    # Отрезаем «, Сенатор», «; Губернатор» и т. п. после запятой, если это
    # не часть названия должности в скобках.
    depth = 0
    cut = len(text)
    for index, char in enumerate(text):
        if char == "(":
            depth += 1
        elif char == ")":
            depth = max(0, depth - 1)
        elif char in ",;" and depth == 0:
            cut = index
            break
    head = text[:cut].strip()
    if not head:
        return text
    return head


def normalize_clause(clause: str, act: str = "") -> str:
    """Убирает дублирование слова «устав», когда акт назван отдельно.

    Пользователь может написать в пункте «пункт 3.1 устава», а в акте —
    «Внутреннего устава Los Santos County Sheriff Department». В документе
    это давало «…нарушением пункта 3.1 устава Внутреннего устава …».
    """
    text = _clean(clause)
    if not text:
        return ""
    if "устав" in _clean(act).lower():
        text = re.sub(r"\s*,?\s*устава?\s*$", "", text, flags=re.IGNORECASE)
    return text.strip(" ,")


_VAGUE_CLAUSE = re.compile(
    r"^(по обстоятельствам|согласно обстоятельствам|по уставу|по заявке|"
    r"по указанным обстоятельствам|не указан|не установлен)",
    re.IGNORECASE,
)


#: Прилагательные перед названием акта: «Уголовный кодекс» -> «Уголовного кодекса».
_ADJ_GENITIVE = (
    ("ый ", "ого "), ("ий ", "его "), ("ой ", "ого "), ("ый", "ого"),
)


def act_genitive(act: str) -> str:
    """«Устав Los Santos» -> «Устава Los Santos» (после «нарушением …»)."""
    text = _clean(act)
    if not text:
        return ""
    low = text.lower()
    for nominative, genitive in (("устав ", "Устава "), ("кодекс ", "Кодекса "),
                                 ("закон ", "Закона "), ("регламент ", "Регламента ")):
        if low.startswith(nominative):
            return genitive + text[len(nominative):]
    # v38: ИИ присылает «Уголовный кодекс штата Сан-Андреас» — после
    # «образуют нарушение …» нужен родительный падеж («Уголовного кодекса»).
    words = text.split()
    if len(words) > 1:
        for index, word in enumerate(words[:-1]):
            if word.lower() in ("кодекс", "устав", "закон", "регламент"):
                head = words[index].lower()
                genitive = {"кодекс": "кодекса", "устав": "устава",
                            "закон": "закона", "регламент": "регламента"}[head]
                if words[index][:1].isupper():
                    genitive = genitive[:1].upper() + genitive[1:]
                before = words[:index]
                if before:
                    adjective = before[-1]
                    for nominative, ending in _ADJ_GENITIVE:
                        if adjective.lower().endswith(nominative):
                            before[-1] = adjective[:-len(nominative)] + ending
                            break
                words[index] = genitive
                return " ".join(before + words[index:])
    return text


def shorten_clause(clause: str) -> str:
    """«Пункт 8.5 Устава LSCSD — нарушение дресс-кода» -> «пункт 8.5».

    В выгрузке v37 ИИ прислал пункт вместе с расшифровкой и сокращением
    устава («Устава LSCSD»), а рядом печаталось полное название акта —
    получалось «… своего отдела Устава Los Santos County Sheriff Department».
    Пояснение сохраняем в скобках, название акта оставляем отдельному полю.
    """
    text = _clean(clause)
    if not text:
        return ""
    # «пункт 19) части 1 статьи а» — это не «пункт 19.», а ссылка на статью:
    # такие формулировки оставляем как есть.
    if re.search(r"\d\s*\)", text) or "части" in text.lower() or "стать" in text.lower():
        return text
    found = re.match(r"(?:пункт[аы]?\s*|ст\.?\s*|стать[яи]\s*)?(\d+(?:\.\d+)+)",
                     text, re.IGNORECASE)
    if not found:
        return text
    tail = text[found.end():].lstrip(" )—-,")
    # Расшифровку оставляем, только если она поясняет суть пункта, а не
    # повторяет название устава или акта.
    tail = re.sub(r"^(устава?|закона?|кодекса?)\b[^-—]*", "", tail,
                  flags=re.IGNORECASE).strip(" —-,")
    if len(tail) < 4 or re.fullmatch(r"(устава?|закона?|кодекса?)", tail, re.IGNORECASE):
        return f"пункт {found.group(1)}"
    return f"пункт {found.group(1)} ({tail.strip(' .')})"


def is_vague_clause(clause: str) -> bool:
    """Пункт/статья — заглушка вида «по обстоятельствам, указанным в заявке»."""
    return bool(_VAGUE_CLAUSE.match(_clean(clause)))


#: Разделители перечисления норм в поле «Пункт нарушения».
_CLAUSE_SPLIT = re.compile(r"\s*;\s*|,\s*(?=(?:часть|част[аи]|статья|статьи|"
                           r"пункт|пункта|ст\.|ч\.|п\.)\s)", re.IGNORECASE)


def clause_genitive(clause: str) -> str:
    """«пункт 19) части 1 статьи а» -> «пункта 19) части 1 статьи а»."""
    text = _clean(clause)
    # v38: ИИ перечисляет нормы через запятую — «части 2 статьи 12.8, часть 2
    # статьи 15.1». Падеж нужен КАЖДОЙ части, иначе в документе остаётся
    # «образуют нарушение: части 2 статьи 12.8, часть 2 статьи 15.1».
    pieces = [piece for piece in _CLAUSE_SPLIT.split(text) if piece.strip()]
    if len(pieces) > 1:
        return ", ".join(clause_genitive(piece) for piece in pieces)
    low = text.lower()
    for nominative, genitive in _CLAUSE_GENITIVE:
        if low.startswith(nominative):
            return genitive + text[len(nominative):]
    # v37: ИИ прислал «нарушением 8.5 Устав …» — без слова «пункт» фраза
    # читается как ошибка. Голый номер устава получает нужный падеж.
    if re.match(r"^\d+(\.\d+)+", text):
        return f"пункта {text}"
    return text

#: Поля, которые разрешено оставлять пустыми: их подбирает ИИ по обстоятельствам
#: (замечание v27: «вся информация будет браться из Обстоятельств»).
OPTIONAL_GUESSED_FIELDS = (
    "violation_act", "violation_clause", "legal_basis", "penalty",
    "subject_rank", "subject_department", "extra",
)

#: Ведомство по умолчанию — то, для которого в папке лежат герб и печать.
DEFAULT_VEDOMSTVO = "LOS SANTOS COUNTY SHERIFF'S DEPARTMENT"
DEFAULT_PODRAZDELENIE = "INTERNAL AFFAIRS DIVISION"
DEFAULT_STATE = "STATE OF SAN ANDREAS"


# --------------------------------------------------------------------------- #
#  Ведомства окна «Постановление IAD» (v78)
# --------------------------------------------------------------------------- #
#
# Решение пользователя по выгрузке «Постановление_78.7z»: «Нужно сделать
# переключатель ведомств внутри постановление IAD, но учесть что номера у
# ведомств должны быть разные и независимые» (`fully_separate`: у каждого
# ведомства своя история, свои папки и свой счётчик номеров;
# `separate_wrapper`: папки-обёртки «Постановление LSCSD №N» и «Постановление
# LSPD №N» раздельные).
#
# Название устава берётся из СЛОЯ 3 файла базы (`основной источник комплекта` → `ЗБ.pdf`),
# а не из инструкции: название определяется по слою 3 общей базы комплекта,
# да же если в инструкции в 1 слое по другому, то пишем так как написано в
# 3 слое». В `promt 1.45.txt` (соответствие фракций и актов) слой 3 называет
# акты так: LSCSD — «Устав Los Santos County Sheriff Department», LSPD —
# «Устав Департамента полиции Лос-Сантос». Саму базу клиент не разбирает
# (решение v74), поэтому название здесь — строка для бланка и заявки, а норму
# и вилку взысканий по нему называет ИИ.

DEPARTMENT_LSCSD = "LSCSD"
DEPARTMENT_LSPD = "LSPD"
#: v81 (`fib_id_stamp`): у FIB свой аналог IAD — «Постановление ID»
#: (Internal Discipline, по тексту печати).
DEPARTMENT_FIB = "FIB"


@dataclass(frozen=True)
class Department:
    """Реквизиты одного ведомства окна «Постановление IAD» (v78).

    Состав полей бланка у ведомств одинаковый (решение пользователя
    `lspd_iad`), различаются только шапка, подразделение, префикс номера,
    название устава, папки/история и герб с печатью.
    """

    #: Ключ ведомства — пишется в снимок истории (`Postanovlenie.department`).
    key: str
    #: Подпись в переключателе окна.
    label: str
    #: Шапка документа: «Ведомство».
    vedomstvo: str
    #: «Подразделение».
    podrazdelenie: str
    #: Префикс номера документа: «LSCSD-IAD-1», «LSPD-IAD-1».
    prefix: str
    #: Название устава ведомства — как в слое 3 базы.
    charter: str
    #: Папка истории (`postanovleniya/history/<kind>`): у ведомств своя.
    history_kind: str
    #: Папка-обёртка выдачи ПРЕЖНИХ выпусков: «Постановление LSCSD №1».
    #: v84 (`single_wrapper`): не используется для записи — только чтобы
    #: находить материал старых выдач (решение `old_folders` = leave).
    folder_prefix: str
    #: v84 (пункт 1 «Обратная свзяь.docx»): ЕДИНАЯ папка ведомства —
    #: «Постановление LSCSD», внутри неё папки документов («LSCSD-IAD-1»,
    #: «LSCSD-IAD-2»). Замечание пользователя: «зачем это, нужно сделать
    #: единую „Постановление FIB“ и в ней уже „FIB-ID-1“, „FIB-ID-2“ и так
    #: аналогично ко всем папкам».
    folder_name: str
    #: Имена герба: сначала файл пользователя, затем встроенный в `data/`.
    coat_names: tuple
    #: Имена печати: тот же порядок.
    stamp_names: tuple
    #: Подсказка кнопки в меню «Документы».
    tooltip: str


#: Профиль LSCSD — прежние реквизиты окна «Постановление IAD» (v28–v77).
DEPARTMENT_LSCSD_PROFILE = Department(
    key=DEPARTMENT_LSCSD,
    label="LSCSD — Los Santos County Sheriff's Department",
    vedomstvo=DEFAULT_VEDOMSTVO,
    podrazdelenie=DEFAULT_PODRAZDELENIE,
    prefix="LSCSD-IAD",
    charter="Устав Los Santos County Sheriff Department",
    history_kind="iad",
    folder_prefix="Постановление LSCSD №",
    folder_name="Постановление LSCSD",
    coat_names=("gerb_lscsd.png", "gerb.png", "postanovleniya/gerb.png"),
    stamp_names=("stamp_lscsd.png", "pechat.png", "stamp.png",
                 "postanovleniya/pechat.png"),
    tooltip="Постановление Internal Affairs Division (LSCSD)",
)

#: Профиль LSPD — добавлен в v78 (решение пользователя `lspd_iad`).
#: Герб и печать: встроенные копии `data/gerb_lspd.png` и `data/stamp_lspd.png`
#: (сделаны из файлов пользователя `LSPD_Coat of arms.png` и `LSPD_Stamp.png`)
#: и поиск этих исходных имён в папке программы и в `data/` — файл пользователя
#: приоритетнее встроенного (решение `both_ways`).
DEPARTMENT_LSPD_PROFILE = Department(
    key=DEPARTMENT_LSPD,
    label="LSPD — Los Santos Police Department",
    vedomstvo="LOS SANTOS POLICE DEPARTMENT",
    podrazdelenie="INTERNAL AFFAIRS DIVISION (IAD)",
    prefix="LSPD-IAD",
    charter="Устав Департамента полиции Лос-Сантос",
    history_kind="iad_lspd",
    folder_prefix="Постановление LSPD №",
    folder_name="Постановление LSPD",
    coat_names=("LSPD_Coat of arms.png", "gerb_lspd.png",
                "postanovleniya/gerb_lspd.png"),
    stamp_names=("LSPD_Stamp.png", "stamp_lspd.png",
                 "postanovleniya/stamp_lspd.png"),
    tooltip="Постановление Internal Affairs Division (LSPD)",
)

#: Профиль FIB — добавлен в v81 (решение `fib_id_stamp`): аналог IAD для
#: Федерального бюро расследований. Номер документа «FIB-ID-N», папка выдачи
#: «Постановление FIB №N», история своя, герб и печать — файлы пользователя
#: `gerb_id.png` и `stamp_id.png` (печать пришла webp и конвертирована).
#:
#: v83 (пункт 1 «Обратная связь.docx», решение `fib_vedomstvo`): в шапке
#: документа печатается НАЗВАНИЕ ВЕДОМСТВА — «FEDERAL INVESTIGATION BUREAU»,
#: как у соседей печатается название фракции («LOS SANTOS POLICE DEPARTMENT»,
#: «Los Santos County Sheriff Department»). Замечание пользователя: «В
#: „Постановления IAD и ID“, а именно „FIB-ID-1“, корректно будет „Federal
#: Investigation Bureau“, а не „Department Of Justice“… тут аналогично, будет
#: FIB». Прежнее значение «DEPARTMENT OF JUSTICE» (решение v81 по тексту
#: печати `stamp_id`) из шапки убрано целиком (решение `fib_doj`); текст на
#: самой печати — файл пользователя, клиент его не перерисовывает.
#: Подразделение осталось прежним — «INTERNAL DISCIPLINE (ID)».
DEPARTMENT_FIB_PROFILE = Department(
    key=DEPARTMENT_FIB,
    label="FIB — Federal Investigation Bureau",
    vedomstvo="FEDERAL INVESTIGATION BUREAU",
    podrazdelenie="INTERNAL DISCIPLINE (ID)",
    prefix="FIB-ID",
    charter="Устав Federal Investigation Bureau",
    history_kind="iad_fib",
    folder_prefix="Постановление FIB №",
    folder_name="Постановление FIB",
    coat_names=("gerb_id.png", "postanovleniya/gerb_id.png"),
    stamp_names=("stamp_id.png", "stamp_id.webp",
                 "postanovleniya/stamp_id.png"),
    tooltip="Постановление Internal Discipline (FIB)",
)

#: Ведомства в порядке переключателя окна.
DEPARTMENTS: tuple = (DEPARTMENT_LSCSD_PROFILE, DEPARTMENT_LSPD_PROFILE,
                      DEPARTMENT_FIB_PROFILE)

#: Ведомство по умолчанию: прежнее окно открывалось для LSCSD.
DEFAULT_DEPARTMENT = DEPARTMENT_LSCSD


def department(key) -> Department:
    """Профиль ведомства по ключу; неизвестный ключ — LSCSD (v78)."""
    wanted = _clean(key).upper().replace(" ", "").replace("-", "")
    for profile in DEPARTMENTS:
        if profile.key == wanted:
            return profile
    return DEPARTMENT_LSCSD_PROFILE


def department_keys() -> tuple:
    """Ключи ведомств окна «Постановление IAD» (v78)."""
    return tuple(profile.key for profile in DEPARTMENTS)


def department_labels() -> tuple:
    """Подписи ведомств для переключателя окна (v78)."""
    return tuple(profile.label for profile in DEPARTMENTS)


def department_by_label(label) -> Department:
    """Профиль ведомства по подписи переключателя (v78)."""
    wanted = _clean(label)
    for profile in DEPARTMENTS:
        if profile.label == wanted:
            return profile
    return department(wanted.split("—")[0] if "—" in wanted else wanted)


def department_header_value(key: str, value: str, department_key=DEFAULT_DEPARTMENT) -> str:
    """Editable header value, falling back to the selected profile when blank.

    `Fraction` and `Department` in `Шаблон.txt` select the character/section;
    they are not the editable document-header fields. The header starts from
    the department profile, accepts a user override, and resets to that profile
    value if the user clears the field.
    """
    if key not in ("vedomstvo", "podrazdelenie"):
        raise ValueError(f"unsupported department header field: {key}")
    return _clean(value) or str(getattr(department(department_key), key) or "")


def charter_title(key) -> str:
    """Название устава ведомства — как в слое 3 файла базы (v78)."""
    return department(key).charter


def doc_prefix_for(key) -> str:
    """Префикс номера документа ведомства: «LSCSD-IAD», «LSPD-IAD» (v78)."""
    return department(key).prefix


def history_kind_for(key) -> str:
    """Папка истории ведомства: «iad», «iad_lspd» (v78)."""
    return department(key).history_kind


#: Признаки LSPD в названии фракции из «Шаблон» (v78).
_LSPD_WORDS = ("lspd", "police department", "департамент полиции",
               "полиция лос-сантос", "полиции лос-сантос")


def department_of_fraction(text) -> str:
    """Ведомство по названию фракции из «Шаблон»: «LSPD» → LSPD (v78).

    Окно «Постановление IAD» открывается для того ведомства, в котором служит
    активный персонаж, а переключатель остаётся доступным: у пользователя
    может быть несколько персонажей (шериф и полицейский).
    """
    low = _clean(text).lower()
    if any(word in low for word in _LSPD_WORDS):
        return DEPARTMENT_LSPD
    return DEPARTMENT_LSCSD


#: Псевдоним профиля ведомства для мест, где имя `department` занято
#: параметром (`DocumentHistory.__init__`, `check_document`) — v78.
department_profile = department


#: Номер удостоверения внутри ФИО: «#131485», «№ 131485», а также отдельное
#: число из 4+ цифр в конце («Marcus Nomad 85028»). Двузначные ранги и т. п.
#: не трогаем, чтобы не испортить имя.
_ID_IN_NAME = re.compile(r"(?:#|№)?\s*\b\d{4,}\b")


def split_subject(name: str, ident: str) -> tuple:
    """Разделяет «ФИО» и «удостоверение», если ИИ перепутал их местами.

    Реальный случай: в поле «В отношении» пришло «Aliya», а в «Удостоверение»
    — «Nomad». В документе это давало «сотруднику Aliya с номером удостоверения
    #Nomad». Правило: номер удостоверения — только цифры; всё буквенное,
    попавшее в это поле, — часть фамилии.
    """
    name = _clean(name)
    ident = _clean(ident).lstrip("#").strip()
    letters_in_id = re.findall(r"[^\d#\s][^#]*", ident)
    if letters_in_id and not re.search(r"\d{3,}", ident):
        tail = " ".join(part.strip() for part in letters_in_id if part.strip())
        if tail and tail.lower() not in name.lower():
            name = f"{name} {tail}".strip()
        ident = ""
    elif ident and not re.fullmatch(r"\d+", ident):
        # «№123456», «уд. 123456» и прочее — оставляем только цифры
        digits = re.sub(r"\D", "", ident)
        ident = digits
    found = _ID_IN_NAME.search(name)
    if found and not ident:
        ident = re.sub(r"\D", "", found.group(0))
    name = _ID_IN_NAME.sub("", name).strip(" ,;-")
    return name, ident


def _strip_author_rank_suffix(full_name: str, rank: str) -> str:
    """Remove a duplicated trailing job title from a name, but keep the name."""
    name = _clean(full_name)
    title = clean_position(rank)
    if not name or not title or len(name) <= len(title):
        return name
    suffix = name[-len(title):]
    prefix = name[:-len(title)]
    if suffix.casefold() != title.casefold():
        return name
    if not prefix or prefix[-1].isalnum() or len(prefix.strip(" ,;|—–-").split()) < 2:
        return name
    return prefix.rstrip(" ,;|—–-").strip()


def initials_signature(full_name: str) -> str:
    """«Kirill Goldens» -> «K. Goldens» (подпись как в примерах IAD)."""
    parts = [p for p in str(full_name or "").replace(".", " ").split() if p]
    if not parts:
        return ""
    if len(parts) == 1:
        return parts[0][:1].upper() + parts[0][1:]
    surname = parts[-1]
    return f"{parts[0][0].upper()}. {surname[:1].upper() + surname[1:]}"


def today_ru() -> str:
    return datetime.now().strftime("%d.%m.%Y")


#: v79 (п.3 обратной связи «Постановление_79.7z», решения пользователя
#: `on_global` и `both_explicit`): чекбокс «Юридическая доводка формулировок»
#: в окне «Постановление IAD». Включён — ИИ приводит надписи к корректным по
#: уставу и нормам; выключен — текст пользователя уходит дословно.
#:
#: Область действия — ВСЕ данные без исключений и отклонений (формулировка
#: пользователя: «Все данные без исключений, без отклонений и только с
#: корректировкой падежа, орфографии, наименования и тд.»), но правки только
#: грамматические: падеж, орфография, пунктуация и наименования должностей,
#: подразделений, ведомств и актов. Факты, ФИО, номера удостоверений, даты,
#: нормы и вид взыскания ИИ не переписывает. Строка пишется в заявку В ОБА
#: состояниях (решение `both_explicit`) — молчание ИИ понял бы как разрешение
#: править всё что угодно.
LEGAL_POLISH_ON = (
    "Все данные перенеси без исключений и отклонений; исправляй только падеж, "
    "орфографию, пунктуацию и наименования должностей, подразделений, ведомств "
    "и актов — факты, ФИО, номера удостоверений, даты, нормы и взыскания не "
    "меняй.")
LEGAL_POLISH_OFF = ("Все данные перенеси дословно, как написано, ничего не "
                    "правь.")

#: v86 (пункт 1 «Обратная связь.docx» из выгрузки «Постановление_86.7z»,
#: решение пользователя `same_number_names`): «статик = ID карта =
#: удостоверение № = номер ОПЗ» — ОДИН номер сотрудника, названный разными
#: словами. Подсказка общая для всех форм: номер вводится один раз, в документ
#: и в заявку печатается один раз (`drop_repeated_id_label_lines`).
ID_SAME_NUMBER_HINT = (
    "Номер один на все названия: ОПЗ (опознавательный знак), ID-карта "
    "(статик) и удостоверение № — это одно и то же число. Достаточно ввести "
    "его один раз; в документ и в заявку оно попадёт один раз.")

#: Значения-заглушки, которые ИИ пишет вместо данных.
_PLACEHOLDERS = {
    "не указано", "не указан", "не указана", "не указаны", "нет данных",
    "неизвестно", "n/a", "нет", "-", "—", "отсутствует", "не установлено",
}


def _clean(value) -> str:
    text = str(value if value is not None else "").strip()
    if text.lower().strip(" .") in _PLACEHOLDERS:
        return ""
    return text


@dataclass
class Postanovlenie:
    """Одно постановление: поля формы + служебная история."""

    #: v56: печатать ли в PNG строку «Основание: …». Сами нормы остаются в
    #: полях документа и в «ИИ-документ.txt»; в бланк их больше не выводят
    #: (замечание п.2 по выгрузке «Постановление»).
    PNG_SHOW_BASIS = False

    #: v78: шапка и подразделение берутся из профиля ведомства, если их не
    #: назвал пользователь или ИИ (`__post_init__`). Пустое значение по
    #: умолчанию — чтобы документ LSPD не получал шапку шерифа.
    vedomstvo: str = ""
    podrazdelenie: str = ""
    doc_type: str = DOC_TYPES[0]
    doc_title: str = ""
    doc_number: str = ""
    doc_date: str = field(default_factory=today_ru)
    author_name: str = ""
    author_rank: str = ""
    subject_name: str = ""
    subject_id: str = ""
    subject_rank: str = ""
    subject_department: str = ""
    violation_act: str = ""
    violation_clause: str = ""
    legal_basis: str = ""       # v33: УК / процессуальный кодекс / иные акты
    penalty: str = ""
    situation: str = ""
    #: v87 (`ai_only_documents`): текст раздела «УСТАНОВИЛ» из ответа ИИ.
    #: Рукописные «Обстоятельства» в документ НЕ печатаются: правило
    #: пользователя — «все данные проходят через ИИ, никакие рукописные данные
    #: в полях не попадают ни в .png ни в .html, только из ответа ИИ».
    established: str = ""
    #: v56: что в «Обстоятельства» записал сам ИИ после «Сформировать».
    #: Блок обстоятельств — вход для ИИ (пользователь: «всё, что я пишу в
    #: Обстоятельства сам и исправляю, попасть не должно»), поэтому при
    #: повторной отправке в чат уходит только правка человека, а не текст ИИ
    #: повторно.
    ai_facts: dict = field(default_factory=dict)
    #: Оставлено для чтения старых файлов; в бланк не печатается (v33).
    evidence: str = ""
    extra: str = ""
    #: Пункты постановляющей части. Если пусто — собираются автоматически.
    points: list = field(default_factory=list)
    #: Служебное: откуда взято (форма / ответ ИИ), когда создано.
    created_at: float = field(default_factory=time.time)
    source: str = "form"
    #: v78: ведомство окна «Постановление IAD» (`LSCSD` / `LSPD`). По нему
    #: история, папки и номера остаются независимыми (решение пользователя
    #: `fully_separate`): запись без ключа считается LSCSD — так прежние
    #: снимки истории не теряются после обновления.
    department: str = DEFAULT_DEPARTMENT

    def __post_init__(self) -> None:
        """Единые правила применяются сразу при создании, а не «где-то потом».

        Иначе объект, собранный из формы/истории/ответа ИИ напрямую через
        конструктор, обходил бы чистку ФИО, должности и взыскания — именно так
        в v28 в документ попадали «Aliya» / «#Nomad», «Сенатор» и «взыскание в
        виде дисциплинарного взыскания».
        """
        self.subject_name, self.subject_id = split_subject(self.subject_name, self.subject_id)
        self.author_rank = clean_position(self.author_rank)
        cleaned_penalty = normalize_penalty(self.penalty)
        if cleaned_penalty:
            self.penalty = cleaned_penalty
        elif _clean(self.penalty).lower().strip(" .") in ("взыскание", "дисциплинарное взыскание",
                                                          "наказание"):
            self.penalty = ""
        self.doc_type = _clean(self.doc_type) or DOC_TYPES[0]
        # v78: ведомство нормализуется сразу — история и папки выбираются по
        # нему, поэтому «lspd», «LSPD-IAD» и пустое значение должны давать
        # один и тот же ключ.
        self.department = department(self.department).key
        # v78: реквизиты шапки — из профиля ведомства (у LSCSD прежние).
        profile = department(self.department)
        if not _clean(self.vedomstvo):
            self.vedomstvo = profile.vedomstvo
        if not _clean(self.podrazdelenie):
            self.podrazdelenie = profile.podrazdelenie

    # ------------------------------------------------------------------ утиль

    def get(self, key: str, default: str = "") -> str:
        value = _clean(getattr(self, key, default))
        if key == "author_rank":
            return clean_position(value)
        if key == "penalty":
            return normalize_penalty(value)
        return value

    def set(self, key: str, value) -> None:
        if not hasattr(self, key):
            return
        if key in ("subject_name", "subject_id"):
            # Правило одно на весь документ: ФИО — буквы, удостоверение — цифры.
            other = self.subject_id if key == "subject_name" else self.subject_name
            name, ident = split_subject(
                value if key == "subject_name" else self.subject_name,
                value if key == "subject_id" else other,
            )
            self.subject_name, self.subject_id = name, ident
            return
        if key == "author_rank":
            value = clean_position(value)
        elif key == "penalty":
            value = normalize_penalty(value)
        setattr(self, key, value)

    def clean_copy(self) -> "Postanovlenie":
        """Копия с уже применёнными правилами ФИО/должности/взыскания."""
        clone = Postanovlenie.from_dict(self.to_dict())
        clone.subject_name, clone.subject_id = split_subject(self.subject_name, self.subject_id)
        clone.author_rank = clean_position(self.author_rank)
        clone.penalty = normalize_penalty(self.penalty) or self.penalty
        return clone

    def signature(self) -> str:
        """Подпись «И. Фамилия» из поля «кто выносит»."""
        return initials_signature(self.author_name)

    def title(self) -> str:
        return self.doc_title or self.doc_type

    def document_title(self) -> str:
        """Полный заголовок для бланка.

        ИИ часто присылает «Заголовок: о выдаче дисциплинарного взыскания»
        (без слова «Постановление»), и на бланке получалось просто
        «о выдаче дисциплинарного взыскания». Если вида документа нет в
        заголовке — подставляем его.
        """
        title = self.title().strip()
        doc_type = self.get("doc_type").strip()
        if not title:
            return doc_type
        low_title = title.lower()
        prefix = doc_type.split()[0] if doc_type else "Постановление"
        if prefix.lower() not in low_title:
            # «Снятие дисциплинарного взыскания» -> «Постановление о снятии…»
            head = title[:1].lower() + title[1:]
            if head.startswith(("о ", "об ")):
                return f"{prefix} {head}"
            # Падеж меняем у ПЕРВОГО слова: «Снятие …» -> «о снятии …»,
            # «Проведение …» -> «о проведении …», «Отстранение …» -> «об отстранении …».
            first, _, rest = head.partition(" ")
            for ending, replacement in (("ание", "ании"), ("ение", "ении"),
                                        ("тие", "тии"), ("ие", "ии")):
                if first.endswith(ending):
                    first = first[: -len(ending)] + replacement
                    break
            joiner = "об " if first[:1] in "аоэиуыеёюя" else "о "
            return f"{prefix} {joiner}{first}{(' ' + rest) if rest else ''}"
        if title[:1].islower():
            return title[:1].upper() + title[1:]
        return title

    def missing_fields(self) -> list:
        """Обязательные поля, без которых документ не имеет смысла."""
        # v28: нарушение/взыскание определяет ИИ («по желанию для уточнения»),
        # поэтому обязательными остались только реквизиты и предмет документа.
        required = (
            "doc_number", "doc_date", "author_name", "author_rank",
            "subject_name", "subject_id",
        )
        return [FORM_LABELS[k] for k in required if not self.get(k)]

    def auto_number(self, existing: list | None = None, prefix: str = "LSCSD-IAD") -> str:
        """Номер вида LSCSD-IAD-140: следующий после максимального в истории.

        v78: номера ведомств независимые (решение пользователя
        `fully_separate`), поэтому номера ДРУГОГО ведомства в подсчёте не
        участвуют: «LSPD-IAD-9» не сдвигает номер LSCSD и наоборот.
        """
        wanted = _clean(prefix).upper().rstrip("-")
        others = tuple(f"{doc_prefix_for(key).upper()}-" for key in department_keys()
                       if doc_prefix_for(key).upper() != wanted)
        top = 0
        for item in existing or []:
            text = _clean(item).upper()
            if others and text.startswith(others):
                continue
            m = re.search(r"(\d+)\s*$", text)
            if m:
                top = max(top, int(m.group(1)))
        return f"{prefix}-{top + 1}"

    def kind(self) -> str:
        """Machine action category; the printed title cannot choose a route."""
        # `doc_title` is a free printed heading from AI. Only the stable form
        # action (`doc_type`) may select the generated resolution fallback.
        text = self.get("doc_type").lower()
        if "снят" in text:
            return "removal"
        if "проверк" in text:
            return "inspection"
        if "отстран" in text:
            return "suspension"
        return "penalty"

    def _violation_phrase(self) -> str:
        """«нарушением пункта 8.5 Устава …» без заглушек «по обстоятельствам»."""
        clause = self.get("violation_clause")
        act = self.get("violation_act")
        clean_clause = "" if is_vague_clause(clause) else clause
        if clean_clause and act:
            return f"{clause_genitive(clean_clause)} {act_genitive(act)}"
        if clean_clause:
            return clause_genitive(clean_clause)
        if act:
            return f"требований {act_genitive(act)}"
        return ""

    def decision_points(self) -> list:
        """Постановляющая часть. Если ИИ не дал пунктов — собираем по Уставу."""
        points = [p for p in (self.points or []) if _clean(p)]
        if points:
            fixed = [_clean(p) for p in points]
            fixed = [p for p in fixed if not _signature_point_only(p, self)]
            return self._align_points(fixed)
        subject = self.get("subject_name") or "сотруднику"
        subject_id = self.get("subject_id")
        who = f"{subject} с номером удостоверения #{subject_id}" if subject_id else subject
        if self.kind() == "removal":
            # Снятие: и первый пункт, и весь документ говорят одно и то же.
            penalty_gen = penalty_instrumental(self.get("penalty"))
            done = (f"Снять с сотрудника {who} ранее наложенное дисциплинарное "
                    f"взыскание в виде {penalty_gen}."
                    if penalty_gen else
                    f"Снять с сотрудника {who} ранее наложенное дисциплинарное взыскание.")
            return [
                done,
                "Настоящее постановление вступает в силу с момента его подписания.",
                "Ответственность за доведение настоящего постановления до сотрудника, а также "
                "контроль за исполнением настоящего документа оставляю за собой.",
            ]
        reference = self._violation_phrase()
        because = f", в связи с нарушением {reference}" if reference else ""
        penalty = penalty_instrumental(self.get("penalty"))
        # Конкретный вид взыскания обязателен: «в виде дисциплинарного
        # взыскания» — это не наказание, а его отсутствие (замечание v28).
        measure = f"дисциплинарное взыскание в виде {penalty}" if penalty \
            else "дисциплинарное взыскание"
        result = [
            f"Назначить сотруднику {who} {measure}{because}.",
            "Настоящее постановление вступает в силу с момента его подписания и подлежит "
            "исполнению в течение 24 часов с момента назначения.",
            "Ответственность за доведение настоящего постановления до сотрудника, а также "
            "контроль за исполнением настоящего документа оставляю за собой.",
        ]
        return result

    def _align_points(self, points: list) -> list:
        """Согласует пункты с видом документа.

        Реальный случай из замечаний: документ называется «о снятии
        дисциплинарного взыскания», а первый пункт — «Назначить … взыскание».
        Правим только противоречие первого пункта, остальные не трогаем.
        """
        kind = self.kind()
        penalty = self.get("penalty")
        penalty_gen = penalty_instrumental(penalty)
        first = points[0]
        low = first.lower()
        if kind == "removal" and ("назначить" in low or "наложить" in low):
            subject = self.get("subject_name")
            who = f"{subject} с номером удостоверения #{self.get('subject_id')}" \
                if self.get("subject_id") else subject
            points[0] = (f"Снять с сотрудника {who} ранее наложенное дисциплинарное "
                         f"взыскание в виде {penalty_gen}." if penalty
                         else f"Снять с сотрудника {who} ранее наложенное "
                              "дисциплинарное взыскание.")
            return points
        if kind == "penalty" and "снять" in low and penalty_gen:
            points[0] = re.sub(r"в виде [^.]+", f"в виде {penalty_gen}", first)
        if kind == "inspection" and ("назначить" in low or "снять" in low):
            points[0] = ("Назначить проведение внутренней проверки по изложенным "
                         "обстоятельствам.")
        if kind == "suspension" and ("назначить" in low or "снять" in low):
            points[0] = "Отстранить сотрудника от исполнения служебных обязанностей до окончания проверки."
        return points

    def preamble(self) -> str:
        """Вводная часть — ровно как в примерах IAD."""
        dept = self.get("vedomstvo") or DEFAULT_VEDOMSTVO
        name = self.get("author_name")
        rank = self.get("author_rank")
        podr = self.get("podrazdelenie") or DEFAULT_PODRAZDELENIE
        who = f"{dept} {name}".strip()
        # Если должность уже содержит подразделение («Начальник отдела
        # внутренних расследований»), не повторяем «отдела INTERNAL AFFAIRS
        # DIVISION» — фраза становится бессмысленной.
        low_rank = rank.lower()
        if not rank:
            position = f"отдела {podr}"
        elif "отдел" in low_rank or "division" in low_rank or "дивизион" in low_rank:
            position = ""
        else:
            position = f"отдела {podr}"
        position = f", занимающий должность {rank} {position}".rstrip() if position \
            else f", занимающий должность {rank}"
        # Резолюцию открывает отдельный заголовок «ПОСТАНОВИЛ:»; вводная
        # часть заканчивается реальными источниками полномочий и не ссылается
        # на несуществующий общий «настоящий кодекс».
        return (
            f"Я, сотрудник {who}{position}, "
            "в рамках своих полномочий, предоставленных мне внутренним уставом и иными "
            "нормативно-правовыми актами."
        )

    # ------------------------------------------------------- сериализация

    def to_dict(self) -> dict:
        data = asdict(self)
        data["points"] = list(self.points or [])
        return data

    @classmethod
    def from_dict(cls, data: dict | None) -> "Postanovlenie":
        data = data or {}
        allowed = {key for key, _f, _l in DOC_FIELDS} | {
            "points", "created_at", "source", "ai_facts", "department",
        }
        kwargs = {k: v for k, v in data.items() if k in allowed}
        doc = cls(**kwargs)
        doc.points = [_clean(p) for p in (data.get("points") or []) if _clean(p)]
        # v56: память «что в обстоятельства записал ИИ» (старые файлы её не
        # имеют — тогда считается, что ИИ туда ничего не писал).
        stored = data.get("ai_facts")
        doc.ai_facts = ({str(k): str(v) for k, v in stored.items()}
                        if isinstance(stored, dict) else {})
        return doc

    #: .txt, который прикрепляется в чат: машиночитаемый блок + читаемый вид.
    def to_chat_txt(self, legal_polish: bool = True) -> str:
        """Текст заявки, который уходит в чат.

        v30.3 (причина замечания «в PNG данные конструктора»): раньше заявка
        начиналась словом «ПОСТАНОВЛЕНИЕ» и заканчивалась «===КОНЕЦ ОТВЕТА===».
        Для клиента это выглядело как готовый ответ ИИ: он читал из чата СВОЁ
        же сообщение и печатал из него PNG. Теперь заявка — обычная просьба,
        без триггеров и без служебных пометок («сырые слова пользователя»,
        «определить по обстоятельствам»).
        """
        lines = ["ЗАЯВКА НА ПОСТАНОВЛЕНИЕ"]
        lines.append("Данные для подготовки документа:")
        # v56: обстоятельства — вход для ИИ. В заявку уходит только то, что
        # написал человек: текст, записанный сюда ИИ после прошлого
        # «Сформировать», повторно не отправляется.
        own_situation = self.own_situation()
        for key, _form, label in DOC_FIELDS:
            value = own_situation if key == "situation" else self.get(key)
            if key == "situation" and value:
                lines.append(f"{label}: {value}")
            elif value:
                lines.append(f"{label}: {value}")
            elif key in OPTIONAL_GUESSED_FIELDS:
                # v28: если пользователь не заполнил нарушение/взыскание/звание,
                # ИИ должен определить их сам по обстоятельствам (промт 1.12).
                lines.append(f"{label}: нет данных — определи сам")
        if self.get("penalty") or self.get("violation_clause"):
            # Подсказка для ИИ: он всё равно перепишет пункты официально.
            lines.append("")
            lines.append("Предлагаемые пункты (перепиши официально):")
            for i, point in enumerate(self.decision_points(), 1):
                lines.append(f"{i}. {point}")
        lines.append("")
        # v78 (решение пользователя `name_in_request`): заявка называет устав
        # СВОЕГО ведомства — у окна теперь два ведомства (LSCSD и LSPD), а
        # норма и вилка взысканий берутся из приложенного файла базы
        # (`ЗБ.pdf`, слой 3), а не из примеров инструкции. Название акта —
        # как в слое 3: «Устав Департамента полиции Лос-Сантос» для LSPD.
        charter = charter_title(self.department)
        if charter:
            lines.append(f"Норму и вилку взысканий возьми из приложенной "
                         f"законодательной базы: «{charter}». Пункты и виды "
                         "взысканий пиши дословно по этому акту.")
            lines.append("")
        # v79 (решение `both_explicit`): строка юридической доводки — явная в
        # обоих состояниях чекбокса. Значение глобальное (`config.json`,
        # `legal_polish`), действует для обоих ведомств окна IAD.
        lines.append(LEGAL_POLISH_ON if legal_polish else LEGAL_POLISH_OFF)
        lines.append("")
        # Контракт ответа совпадает с ключами парсера: раньше модель нередко
        # возвращала только цельный документ, и автоматический разбор видел
        # ноль именованных полей. «Подпись» содержит только ФИО; должность —
        # самостоятельное поле. Поле «Обстоятельства» становится разделом
        # «УСТАНОВИЛ» в PNG и располагается перед резолюцией.
        lines.append("Ответ сформируй строго в машинно-разбираемом формате и "
                     "используй маркеры, точно заданные в присоединённой инструкции.")
        lines.append("Каждое предусмотренное заявкой поле выведи отдельной строкой "
                     "`Ключ: значение`, не меняя ключ и не сливая соседние поля. "
                     "Используй точные ключи заявки, в том числе «Подпись» только "
                     "для ФИО, «Должность» отдельно и «Обстоятельства» для "
                     "установленных по материалам фактов. Не выводи пустые поля.")
        lines.append("После полей выведи точный заголовок резолютивной части из "
                     "инструкции, затем каждое решение отдельной нумерованной "
                     "строкой. Не дублируй подпись в пунктах. Заверши ответ "
                     "предусмотренными инструкцией маркерами.")
        lines.append("Содержимое полей должно сохранить факты, реквизиты и смысл заявки; "
                     "не добавляй комментарии, описание вложений или текст вне маркеров.")
        return "\n".join(lines) + "\n"

    def basis_text(self) -> str:
        """«Основание: …» — все применимые нормы, а не только устав (v33).

        Замечание: в бланке был только Устав LSCSD. Теперь сюда попадают и
        нормы Уголовного кодекса, процессуального кодекса и других актов
        («в части касающейся»), если ИИ их указал в «Нормативном основании».
        """
        parts = []
        raw_clause = self.get("violation_clause")
        clause = ("" if is_vague_clause(raw_clause)
                  else normalize_clause(raw_clause, self.get("violation_act")))
        clause = shorten_clause(clause)
        if clause and self.get("violation_act"):
            parts.append(f"{clause} {act_genitive(self.get('violation_act'))}".strip())
        elif clause:
            parts.append(clause)
        elif self.get("violation_act"):
            parts.append(self.get("violation_act"))
        basis = _clean(self.get("legal_basis"))
        if basis and basis.lower() not in " ".join(parts).lower():
            parts.append(basis)
        # Убираем дубли, сохраняя порядок: устав мог быть назван дважды.
        unique = []
        for part in parts:
            part = part.strip(" ;,")
            if part and part.lower() not in [u.lower() for u in unique]:
                unique.append(part)
        return "; ".join(unique)

    # ----------------------------------------------- v56: обстоятельства

    def facts_text(self) -> str:
        """v87 (`ai_only_documents`): «УСТАНОВИЛ» бланка IAD/ID.

        Возвращает только текст из ответа ИИ (`established`): рукописное поле
        «Обстоятельства» в документ не попадает и остаётся исходными данными
        заявки. Пустая строка — раздела «УСТАНОВИЛ» в бланке нет.
        """
        return strip_ai_missing_info_sentences(
            strip_ai_status_lines(_clean(self.get("established"))))

    def own_situation(self) -> str:
        """Только то, что в «Обстоятельства» написал человек (v56)."""
        current = _clean(self.get("situation"))
        written = _clean((self.ai_facts or {}).get("situation", ""))
        if not current:
            return ""
        if not written:
            return current
        if current == written:
            return ""
        rest = current.replace(written, " ").lstrip(" \n\t;,.—")
        return _clean(rest.rstrip())

    def remember_ai_facts(self, values: dict) -> None:
        """Запоминает текст, который в «Обстоятельства» записал ИИ (v56)."""
        self.ai_facts = {str(key): _clean(value)
                         for key, value in (values or {}).items() if _clean(value)}

    def clear_facts(self) -> None:
        """Очищает «Обстоятельства» и память о тексте ИИ (v56)."""
        self.situation = ""
        self.ai_facts = {}

    def to_document_txt(self) -> str:
        """Готовый бланк словами — ровно то, что печатается в PNG.

        Порядок блоков повторяет `doc_render.render_document()`: шапка,
        заголовок, вводная часть, «УСТАНОВИЛ» (если ответ ИИ содержит факты),
        «ПОСТАНОВИЛ», основания и подпись. Нужен для проверки документа до
        печати: `ИИ-документ.txt` следует тому же порядку, что и PNG.
        """
        lines = [
            (self.get("vedomstvo") or "LOS SANTOS COUNTY SHERIFF DEPARTMENT").upper(),
            (self.get("podrazdelenie") or "").upper(),
            "",
            self.document_title(),
            "",
        ]
        if self.get("doc_date"):
            lines.append(f"Дата: {self.get('doc_date')}")
        if self.get("doc_number"):
            lines.append(f"№ {self.get('doc_number')}")
        lines.append("")
        lines.append(self.preamble())
        lines.append("")
        # Все виды постановления показывают установленные ИИ факты перед
        # резолюцией; для IAD/ID исходные рукописные данные формы по-прежнему
        # не выводятся — только текст, извлечённый из ответа модели.
        established = self.facts_text()
        if established:
            lines.append("УСТАНОВИЛ:")
            lines.append("")
            lines.append(established)
            lines.append("")
        lines.append("ПОСТАНОВИЛ:")
        lines.append("")
        for i, point in enumerate(self.decision_points(), 1):
            lines.append(f"{i}. {point}")
        lines.append("")
        facts = []
        basis = self.basis_text()
        if basis:
            facts.append("Основание: " + basis)
        # v87: рукописные «Обстоятельства:» и «Дополнительно:» в документ не
        # печатаются вовсе (правило «только из ответа ИИ»).
        lines.extend(facts)
        lines.append("")
        if self.get("author_name"):
            lines.append(f"Подпись: {self.get('author_name')}")
            if self.get("author_rank"):
                lines.append(f"Должность: {self.get('author_rank')}")
        return "\n".join(lines).strip() + "\n"

    def chat_txt_name(self) -> str:
        num = self.get("doc_number") or "б-н"
        return f"{DOC_MARKER_NAME} {num}{DOC_MARKER_SUFFIX}"

    #: Снимок для истории: полный, чтобы можно было открыть и поправить.
    def history_payload(self) -> dict:
        data = self.to_dict()
        data["created_at"] = time.time()
        data["human_created"] = datetime.fromtimestamp(self.created_at).strftime(
            "%d.%m.%Y %H:%M"
        )
        return data


# --------------------------------------------------------------------------- #
#  Разбор ответа ИИ
# --------------------------------------------------------------------------- #

_ALIASES = {
    "номер": "doc_number",
    "№": "doc_number",
    "номер документа": "doc_number",
    "дата": "doc_date",
    "дата документа": "doc_date",
    "постановление вынес": "author_name",
    "подпись": "author_name",
    "вынес": "author_name",
    "должность": "author_rank",
    "звание": "author_rank",
    "в отношении": "subject_name",
    "сотрудник": "subject_name",
    "кому": "subject_name",
    "удостоверение": "subject_id",
    "удостоверение №": "subject_id",
    "id": "subject_id",
    "звание сотрудника": "subject_rank",
    "отдел сотрудника": "subject_department",
    "нарушенный акт": "violation_act",
    "акт": "violation_act",
    "пункт нарушения": "violation_clause",
    "пункт": "violation_clause",
    "статья": "violation_clause",
    "взыскание": "penalty",
    # v30: одно и то же поле в чате и в документе называется «Обстоятельства»,
    # но старые ответы ИИ («Ситуация») и вольные формулировки тоже понимаем.
    "обстоятельства": "situation",
    "обстоятельства дела": "situation",
    "ситуация": "situation",
    "ситуация / фабула": "situation",
    "фабула": "situation",
    "примечание": "extra",
    "примечания": "extra",
    # v33: нормативное основание — УК, процессуальный кодекс, иные акты.
    "нормативное основание": "legal_basis",
    "нормативное обоснование": "legal_basis",
    "правовое основание": "legal_basis",
    "правовое обоснование": "legal_basis",
    "основание": "legal_basis",
    "нормы": "legal_basis",
    "применимые нормы": "legal_basis",
    "статьи ук": "legal_basis",
    "нормы ук": "legal_basis",
    "нормы упк": "legal_basis",
    # «Доказательства» больше не печатаем, но старые ответы читаем без ошибок.
    "доказательства": "evidence",
    "дополнительно": "extra",
    "ведомство": "vedomstvo",
    "подразделение": "podrazdelenie",
    "вид документа": "doc_type",
    "заголовок": "doc_title",
}

_NUMBERED = re.compile(r"^\s*(?:п(?:ункт)?\s*)?(\d{1,2})[.)]\s+(.*)$")
_BULLET = re.compile(r"^\s*[-•*—]\s+(.*)$")

#: Строки интерфейса сервиса, которые попадают в текст вместе с ответом
#: (чипы вложений, кнопки «перейти», статусы «Режим ИИ обрабатывает…»).
#: Без этой чистки они уезжали в «Дополнительно» готового постановления —
#: ровно то, что видно в замечаниях к v27.
_UI_NOISE = re.compile(
    r"(перейти к (основному контенту|предыдущему запросу)"
    r"|справка по использованию специальных возможностей"
    r"|all items removed from input context"
    r"|режим ии обрабатывает"
    r"|^(pdf|file|файл|txt|png|docx)$"
    r"|^[^:]{1,80}\.(pdf|txt|png|jpe?g|docx|doc|json)$"
    r"|^шаблон\.txt$"
    r"|^заявка \(отправлено в$"
    r"|^ответ от режима ии"
    r"|^ответ в режиме ии"
    r"|^(mem|phis\.pdf|ша|блон\.txt)$"
    r"|^показать больше$|^копировать$|^поделиться$|^нравится$)",
    re.IGNORECASE,
)

#: Метаданные интерфейса, попавшие в поля ответа в пользовательском архиве
#: v102 («Чат в режиме ИИ» / «Ответ режима ИИ на следующие входные данные»).
_AI_STATUS_LINE = re.compile(
    r"^\s*(?:чат в режиме ии\b|ответ режима ии на следующие входные данные\b|"
    r"ответ в режиме ии,? исходные файлы\b)",
    re.IGNORECASE,
)

#: Не юридический факт, а служебная оговорка ИИ о незаполненных полях заявки.
#: В v102 она оказалась отдельным предложением в «УСТАНОВИЛ» на FIB-ID-1.png.
_AI_MISSING_INFO_SENTENCE = re.compile(
    r"(?:сведения|данные)\s+о\s+[^.!?]{1,180}?\s+"
    r"(?:в\s+(?:заявке|материалах(?:\s+дела)?)\s+)?"
    r"(?:не\s+(?:представлены|указаны|предоставлены)|отсутствуют)"
    r"[^.!?]*[.!?]?",
    re.IGNORECASE,
)


def strip_ai_status_lines(text: str) -> str:
    """Убирает UI-подписи режима ИИ, ошибочно включённые в значение поля."""
    return "\n".join(line for line in str(text or "").splitlines()
                      if not _AI_STATUS_LINE.match(line.strip())).strip()


def strip_ai_missing_info_sentences(text: str) -> str:
    """Убирает только отдельные оговорки ИИ о пропущенных данных заявки."""
    cleaned = _AI_MISSING_INFO_SENTENCE.sub(" ", str(text or ""))
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r"\s+([,;:.!?])", r"\1", cleaned)
    return re.sub(r"\s{2,}", " ", cleaned).strip()


#: Служебные фразы нашего же сообщения в чате (v37).
#:
#: Реальная ситуация: веб-клиент ИИ отдал в ответе ВЕСЬ текст чата, включая
#: наше сообщение «Сформировано постановление… НИ В КАКОМ РАЗДЕЛЕ не
#: используй внеигровые термины: «IC», «OOC»…». Этот текст ушёл в
#: «Обстоятельства» документа и в PNG, а проверка справедливо нашла там «IC».
#: Теперь строки-инструкции не считаются содержанием документа.
_CHAT_INSTRUCTION = re.compile(
    r"(сформировано постановление, файл заявки приложен"
    r"|работай только с текстом заявки"
    r"|не описывай изображения и вложения"
    r"|ответь строго по формату промта"
    r"|ни в каком разделе .{0,40}не используй внеигровые"
    r"|вместо «?без весомых ic причин»?"
    r"|вы отправили \d+ файл"
    r"|ответ в режиме ии, исходные файлы"
    r"|исходный запрос:"
    r"|прикрепил|приложен файл заявки"
    # v46 (выгрузка Постановление_46v): ИИ вставил в «УСТАНОВИЛ» наш промт
    # целиком — от «Обращение уже рассмотрено…» до «ЭТАП 1 — ПЕРВИЧНОЕ
    # РЕШЕНИЕ…» и цитаты заявки. Это не текст документа.
    r"|обращение уже рассмотрено"
    r"|оформи это решение постановлением"
    r"|основание отказа \(по проверке обращения\)"
    r"|ответ ии по проверке обращения"
    r"|заявка на постановление прокурора"
    r"|данные для подготовки документа"
    r"|этап 1 — первичное решение"
    r"|обращение гражданина \(текст целиком"
    r"|оценивай только само обращение"
    r"|санкцию не назначай"
    r"|не назначай санкцию|не возбуждай уголовное дело"
    r"|определит ии по обстоятельствам)",
    re.IGNORECASE,
)

#: Строка целиком — служебная инструкция (начинается с повелительного глагола).
_CHAT_INSTRUCTION_START = re.compile(
    r"^(работай|ответь|не описывай|не разбирай|не пиши|используй|укажи|"
    r"перепиши|сформируй|подготовь|выбери|составь|выведи)\b",
    re.IGNORECASE,
)


def is_chat_instruction(line: str) -> bool:
    """Строка — инструкция из нашего сообщения в чате, а не текст документа."""
    text = _clean(line)
    if not text:
        return False
    if _CHAT_INSTRUCTION.search(text):
        return True
    return bool(_CHAT_INSTRUCTION_START.match(text))


def scrub_chat_text(text: str) -> str:
    """Убирает из ответа ИИ служебные строки чата (v37)."""
    kept = []
    for line in str(text or "").splitlines():
        if is_chat_instruction(line):
            continue
        kept.append(line)
    return "\n".join(kept)


def is_ui_noise(line: str) -> bool:
    """Строка — мусор интерфейса, а не часть постановления."""
    text = _clean(line)
    if not text:
        return True
    if len(text) <= 2:
        return True
    if is_chat_instruction(text):
        return True
    # v37: сначала явные признаки интерфейса («PDF», «File», «Заявка.txt») —
    # раньше проверка обрывков имени вложения срабатывала раньше и отвечала
    # «не мусор», из-за чего эти строки попадали в «Обстоятельства».
    if _UI_NOISE.search(text):
        return True
    # «Ша / блон.txt» — перенос имени вложения, «Мем / фис.pdf» и т. п.
    if re.fullmatch(r"[А-Яа-яЁёA-Za-z]{1,6}", text) and len(text) <= 6:
        return bool(re.search(r"[а-яё]{2,}", text)) and _looks_like_fragment(text)
    return False


def _looks_like_fragment(text: str) -> bool:
    """Короткий обрывок без пробелов рядом с именем файла — мусор чата."""
    return text.lower() in {"ша", "мем", "блон", "фи", "фис", "чат", "заяв", "заявк"}


_MD_WRAP = re.compile(r"^[\s>*_`#>\-•·\d.)\]]+")


def diag_event(name: str, **fields) -> None:
    """Событие в лог, если диагностика доступна (рендер работает и без неё)."""
    try:
        import diagnostics as _diag
        _diag.event(name, **fields)
    except Exception:
        pass


def strip_markdown(value: str) -> str:
    """Убирает markdown-разметку из значения, сохраняя текст.

    ИИ любит отвечать «- **Обстоятельства:** текст», «`#131485`», «*важно*».
    В документе звёздочки и обратные кавычки не нужны.
    """
    text = str(value or "")
    text = text.replace("**", "").replace("__", "").replace("`", "")
    text = re.sub(r"(?<![\w])[*_](?=\S)|(?<=\S)[*_](?![\w])", "", text)
    # Срезаем только «маркеры списка» и кавычки, НЕ трогая цифры и «#»:
    # «#131485» — это номер удостоверения, «3.1» — пункт устава.
    text = re.sub(r"^[\s>*_`•·\-—]+", "", text)
    text = text.replace("\u00a0", " ")
    return re.sub(r"[ \t]+", " ", text).strip()


def _normalize_key(raw: str) -> str:
    """Ключ поля из строки ответа, устойчивый к markdown.

    Реальный случай: ИИ прислал «- **Обстоятельства:** текст» — звёздочки не
    давали распознать поле, строка уходила в «свободный текст», и в документе
    появлялась подпись рендера вместо значения поля. Теперь разметка снимается
    до сравнения с алиасами.
    """
    key = _clean(raw).lower()
    key = key.replace("**", "").replace("__", "").replace("`", "")
    key = key.replace("«", "").replace("»", "").replace('"', "")
    key = re.sub(r"^[\s>*_`#>\-•·\d.)\]]+", "", key)
    key = key.replace("\u00a0", " ").rstrip(":").strip(" .")
    key = re.sub(r"\s+", " ", key)
    if key in _ALIASES:
        return _ALIASES[key]
    for label_key, form_label in FORM_LABELS.items():
        if key == form_label.lower():
            return label_key
    for field_key, _f, label in DOC_FIELDS:
        if key == label.lower():
            return field_key
    return ""


#: Признаки того, что ИИ вместо документа описывает изображение.
#: Реальный случай: клиент приложил .png постановления, ИИ ответил «На
#: изображении представлен официальный бланк…», и этот разбор уезжал в
#: «Обстоятельства» готового документа. Такой текст документом не считается.
_DESCRIPTION_MARKERS = (
    "на изображении", "на картинке", "на скриншоте", "на предоставленном изображении",
    "изображении представлен", "представлен официальный бланк", "вот подробный разбор",
    "разбор всего, что находится", "шапка документа", "основной текст постановления",
    "подпись и водяные знаки", "нижний левый угол", "нижний правый угол",
    "вероятно, для ролевого", "gta v rp", "samp", "водяной знак (герб",
)
#: Строки-«рубрики» описания: «📑 Шапка документа», «**✍️ Основной текст**».
_SECTION_HEADING = re.compile(
    r"^[\s>*_`#•·📑✍️🖋️📄🔹▪✅❌\-]*(шапка|основной текст|постановляющая часть|"
    r"подпись|водяные знаки|фотер|подвал|реквизиты|логотип|примечание|"
    r"исходящие данные|вводная часть)[^\n]{0,40}$",
    re.IGNORECASE,
)


def is_section_heading(line: str) -> bool:
    """Строка-рубрика описания картинки («📑 Шапка документа»), а не поле.

    Проверяем до ключей: если слева от двоеточия стоит известное имя поля
    («Примечание», «Обстоятельства»), это поле, а не заголовок раздела.
    """
    text = _clean(line)
    if not text:
        return False
    if ":" in text:
        head = _normalize_key(text.split(":", 1)[0])
        if head:
            return False
    return bool(_SECTION_HEADING.match(text)) and len(text) <= 60


def looks_like_image_description(text: str) -> bool:
    """Ответ ИИ — описание бланка на картинке, а не сам документ."""
    raw = str(text or "").lower()
    if not raw.strip():
        return False
    hits = sum(1 for marker in _DESCRIPTION_MARKERS if marker in raw)
    if hits >= 2:
        return True
    # одиночный сильный признак + отсутствие полей документа
    if hits >= 1 and not re.search(r"^\s*[*_`>-]*\s*(номер|дата|в отношении)\s*[:：]",
                                   raw, re.MULTILINE):
        return True
    return False


def count_document_fields(text: str) -> int:
    """Сколько НАСТОЯЩИХ полей постановления распознаёт парсер.

    v32: главный признак документа. Наше собственное сообщение в чате
    («…ответь одним блоком от ===ПОСТАНОВЛЕНИЕ=== до ===КОНЕЦ
    ПОСТАНОВЛЕНИЯ===…») содержит маркеры, но НИ ОДНОГО поля — именно на этом
    клиент ошибался: находил «блок», решал, что ответ готов, и выдавал
    «Бланк не сформирован», так и не дождавшись настоящего ответа ИИ.

    Считаем теми же ключами, что и разбор, — лишней логики не добавляем.
    """
    found = {key for key, _form, _label in DOC_FIELDS}
    count = 0
    for raw_line in str(text or "").splitlines():
        line = strip_markdown(raw_line.strip())
        if ":" not in line:
            continue
        key = _normalize_key(line.split(":", 1)[0])
        if key in found and strip_markdown(line.split(":", 1)[1]).strip():
            count += 1
    return count


def looks_like_document(text: str) -> bool:
    """Текст — постановление ИИ, а не служебная фраза про маркеры."""
    return count_document_fields(text) >= 2


def has_document_trigger(text: str) -> bool:
    """Есть ли в тексте НАСТОЯЩИЙ маркер постановления.

    v30.3: раньше проверялось вхождение слова «ПОСТАНОВЛЕНИЕ» в любом месте
    текста — под это подходила и сама заявка («ЗАЯВКА НА ПОСТАНОВЛЕНИЕ»,
    «Вид документа: Постановление …»), и обычная правовая формулировка.
    Поэтому заявка принималась за ответ ИИ, и PNG собирался из конструктора.

    Теперь нужен явный маркер: `===ПОСТАНОВЛЕНИЕ===` / `===КОНЕЦ
    ПОСТАНОВЛЕНИЯ===` — либо строка, начинающаяся с `ПОСТАНОВЛЕНИЕ` И
    содержащая двоеточие-поля. Просто слово в тексте не считается.
    """
    raw = str(text or "")
    # Пробелы, `*` и обратные кавычки вокруг маркера не важны:
    # «=== ПОСТАНОВЛЕНИЕ ===», «**===ПОСТАНОВЛЕНИЕ===**».
    compact = re.sub(r"[\s`*]+", "", raw.upper())
    if "===ПОСТАНОВЛЕНИЕ===" in compact or "КОНЕЦПОСТАНОВЛЕНИЯ" in compact:
        return True
    # Строка-маркер: «ПОСТАНОВЛЕНИЕ» как ЗАГОЛОВОК, а не «Постановление вынес: …».
    # Поэтому смотрим только на первое слово строки и не берём «вынес/вступает».
    for line in raw.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        # Только когда «ПОСТАНОВЛЕНИЕ» стоит отдельным заголовком:
        # «ПОСТАНОВЛЕНИЕ», «ПОСТАНОВЛЕНИЕ: …», но НЕ «Постановление вынес: …».
        if re.match(r"^ПОСТАНОВЛЕНИЕ(\s*[:.]|\s*$)", line.upper()):
            return True
    return False


def has_answer_end(text: str) -> bool:
    compact = re.sub(r"[\s=*/\-_]+", "", str(text or "").upper())
    return "КОНЕЦОТВЕТА" in compact


def strip_triggers(text: str) -> str:
    out = str(text or "")
    for trigger in (TRIGGER_ANSWER_END, TRIGGER_DOC_START, TRIGGER_DOC_END):
        out = out.replace(trigger, "")
    return out.strip()


#: Служебные фразы, которые есть ТОЛЬКО в нашей заявке (ИИ их не пишет).
#:
#: v45.1: «заявка на постановление» отсюда УБРАНА. Ответ ИИ часто начинается с
#: цитаты заявки («… ЗАЯВКА НА ПОСТАНОВЛЕНИЕ ПРОКУРОРА … Данные для подготовки
#: документа …»), и такая примета отбрасывала настоящий ответ целиком: в чате
#: документ есть, а PNG не печатается. Теперь для заявки на постановление
#: работает _DOC_REQUEST_HEAD ниже.
_REQUEST_ONLY_MARKS = (
    "нет данных — определи сам",
    "предлагаемые пункты (перепиши официально)",
)

#: Начало заявки на проверку обращения. Это НЕ признак «свой текст»: ответ
#: ИИ часто цитирует постановку задачи (в чате он виден вместе с вложениями —
#: `**ЗБ.pdf** … ЗАЯВКА НА ПРОВЕРКУ ОБРАЩЕНИЯ (этап 1) … ПРОВЕРКА
#: ОБРАЩЕНИЯ Состояние: Отказано`), и в v44.1 такой ответ целиком отбрасывался.
#: Поэтому фраза используется только как «наша заявка начинается здесь»:
#: заявкой считается текст, который НАЧИНАЕТСЯ с неё и почти сразу кончается.
#: v88 (решение `flat_chain`): шапка говорит «(Шаг 1)». Прежняя шапка
#: «(этап 1)» оставлена рядом: по ней распознаются заявки и сохранённые файлы
#: дел прежних выпусков (решение `no_legacy_cases`: старые дела не
#: переносим, но клиент их читает и не падает).
_INTAKE_REQUEST_HEAD = "заявка на проверку обращения (шаг"
_INTAKE_REQUEST_HEAD_LEGACY = "заявка на проверку обращения (этап"

#: v74: заявка этапа 1 несёт ещё и ссылку на приложенный файл базы
#: (`law_refs.law_source_note()`) со смысловым якорем `intake_short`, поэтому
#: подросла примерно до 4600 знаков и в прежний лимит 4000 не помещалась —
#: собственная заявка снова
#: читалась как ответ ИИ. Лимит поднят до 6000, но с защитой по содержимому:
#: текст не считается своей заявкой, если в нём есть заполненная служебная
#: строка состояния или маркер конца проверки. В нашей заявке их не бывает
#: (правило v44 — ни одного маркера ответа), а в ответе ИИ они есть всегда.
_INTAKE_REQUEST_LIMIT = 6000

#: Начало заявки на постановление. Тоже НЕ признак «свой текст»: ответ ИИ
#: начинается с цитаты заявки, а документ идёт после неё.
_DOC_REQUEST_HEAD = "заявка на постановление прокурора"

#: Настоящий заголовок заявки на постановление (в файле заявки и в цитате
#: ответа): «ЗАЯВКА НА ПОСТАНОВЛЕНИЕ ПРОКУРОРА / Данные для подготовки
#: документа:». Второй строки в ответе ИИ нет — по ней и различаем.
_DOC_REQUEST_BODY = "данные для подготовки документа"

#: v66: заголовок заявки УЗЛА (`gov_case.node_request` и
#: `node_document_request`): «ЗАЯВКА НА ПОСТАНОВЛЕНИЕ ПО ОБРАЩЕНИЮ (этап 2.1)»,
#: «… (этап 1) — ДОКУМЕНТ». Ответ ИИ так не начинается, а прежние приметы
#: («заявка на постановление прокурора» + «данные для подготовки документа»)
#: его не ловили: собственная заявка узла не распознавалась без второго
#: аргумента. Готовый документ в тексте проверяется РАНЬШЕ (пункт 2), поэтому
#: цитата заявки внутри ответа ИИ ответом и остаётся.
#: v88 (`flat_chain`): «(ШАГ 2)» вместо «(этап 2.1)»; прежняя шапка — рядом.
_NODE_REQUEST_HEAD = "заявка на постановление по обращению (шаг"
_NODE_REQUEST_HEAD_LEGACY = "заявка на постановление по обращению (этап"

#: v87 (пункт 4 «Обратная связь.docx», решение `supervision_preamble`): режим
#: «Постановление Прокурора» — это НЕ обращение, поэтому его заявка начинается
#: строкой «ЗАЯВКА НА ПОСТАНОВЛЕНИЕ ПРОКУРОРА (ЭТАП 1.1) [— ДОКУМЕНТ]» (номер
#: как в окне — `gov_modes.node_display`). Прежняя шапка оставлена рядом: по
#: ней распознаются заявки дел прежних выпусков и сохранённые файлы.
#: v88 (`flat_chain`): «(ШАГ 1)» вместо «(ЭТАП 1.1)»; прежняя шапка — рядом.
_NODE_REQUEST_HEAD_DECREE = "заявка на постановление прокурора (шаг"
_NODE_REQUEST_HEAD_DECREE_LEGACY = "заявка на постановление прокурора (этап"

#: v88: шапка заявки раунда уточнения шага — «ЗАЯВКА НА УТОЧНЕНИЕ ШАГА 2 —
#: ВОПРОСЫ ПРОКУРОРУ». Прежние шапки v87 («…УТОЧНЕНИЕ ПО ОБРАЩЕНИЮ…»,
#: «…УТОЧНЕНИЕ ПОСТАНОВЛЕНИЯ ПРОКУРОРА (этап 1.1, раунд 1.1-2)…») оставлены:
#: по ним распознаются сохранённые файлы дел прежних выпусков.
_CLARIFY_REQUEST_HEADS = (
    "заявка на уточнение шага",
    "заявка на уточнение описания ситуации",
    "заявка на уточнение по обращению",
    "заявка на уточнение постановления прокурора",
    "заявка на этап 1-уточнение",
    "заявка на шаг 1-уточнение",
)


#: Служебная строка состояния в ответе на проверку обращения. ИИ пишет её
#: и как «Состояние: Отказано», и как «**Состояние:** Отказать».
_INTAKE_STATE_RE = re.compile(
    r"состояни\w*\s*[:\-–—]\s*(принят|отказ|переадрес|прекращ)")


def _flat(text: str) -> str:
    return " ".join(str(text or "").split())


def is_own_request(text: str, request_text: str = "") -> bool:
    """Текст — это НАША ЖЕ заявка в чате, а не ответ ИИ.

    v30.3 (главная причина замечания): заявка начинается словом
    «ПОСТАНОВЛЕНИЕ» и заканчивается «===КОНЕЦ ОТВЕТА===», поэтому она
    выглядит для клиента как готовый ответ ИИ. Клиент опрашивал страницу и на
    первых опросах читал СВОЁ сообщение — из него собирался PNG (данные
    конструктора), а настоящий ответ ИИ приходил позже и только перезаписывал
    `ИИ-ответ.txt`. Отсюда и расхождение: файл верный, PNG — нет.

    v45.1: ответ ИИ обычно ЦИТИРУЕТ заявку (в чате он виден вместе с ней), а
    иногда ещё и содержит строку «Состояние: Отказано» из прошлой проверки.
    Поэтому порядок проверок — от самых надёжных признаков к слабым:

    1. текст совпадает с заявкой — это заявка;
    2. в тексте есть готовый документ («УСТАНОВИЛ», «ПОСТАНОВИЛ», «КОНЕЦ
       ПОСТАНОВЛЕНИЯ») — это ОТВЕТ, даже если он цитирует заявку;
    3. заявка целиком внутри текста — решает остаток: есть документ → ответ,
       остались только имена вложений → заявка;
    4. текст начинается как заявка на постановление (заголовок + «Данные для
       подготовки документа») — заявка;
    5. блок проверки обращения — ответ;
    6. служебные пометки заявки — заявка.
    """
    flat = _flat(text)
    if not flat:
        return False
    low = flat.lower()
    request = _flat(request_text)
    if request and flat == request:
        return True
    # 2. Готовый документ в тексте — это ответ ИИ.
    if _has_document_body(low):
        return False
    # 3. Заявка внутри текста.
    if request and request in flat:
        rest = flat.replace(request, " ", 1).strip().lower()
        if _has_document_body(rest):
            return False
        if len(rest) <= 600 or len(request) * 100 >= len(flat) * 80:
            return True
        return False
    # 4. Текст начинается как наша заявка на постановление.
    if _DOC_REQUEST_HEAD in low and _DOC_REQUEST_BODY in low:
        return True
    # v66: заявка узла цепочки (этап 1, 2.N, 3) — тоже свой текст.
    # v87: шапок две — «…ПО ОБРАЩЕНИЮ (ЭТАП…» и надзорная «…ПРОКУРОРА (ЭТАП…»
    # (в названии надзорной заявки слова «по обращению» нет).
    if any(head in low for head in (
            _NODE_REQUEST_HEAD, _NODE_REQUEST_HEAD_LEGACY,
            _NODE_REQUEST_HEAD_DECREE, _NODE_REQUEST_HEAD_DECREE_LEGACY,
            *_CLARIFY_REQUEST_HEADS)):
        return True
    # v60: заявка этапа 1 подросла (пять исходов + требование плана шагов
    # этапа 2), поэтому прежний лимит в 2000 символов её больше не покрывал —
    # и собственная заявка принималась за ответ ИИ. Лимит поднят до 4000:
    # ответ ИИ с документом всё равно отсекается раньше (пункт 2), а текст
    # короче 4000 символов документом быть не может.
    # v74: лимит — `_INTAKE_REQUEST_LIMIT` (6000) плюс проверка, что в тексте
    # нет заполненной строки состояния и маркера конца проверки.
    if (_INTAKE_REQUEST_HEAD in low or _INTAKE_REQUEST_HEAD_LEGACY in low) \
            and not _INTAKE_STATE_RE.search(low) \
            and "конец проверки" not in low \
            and len(low) <= len(_INTAKE_REQUEST_HEAD) + _INTAKE_REQUEST_LIMIT:
        return True
    # 5. Блок проверки обращения или её служебная строка — ответ.
    if _has_ai_answer_inside(low):
        return False
    # 6. Служебные пометки заявки.
    if sum(1 for mark in _REQUEST_ONLY_MARKS if mark in low) >= 1:
        return True
    return False


#: Приметы ГОТОВОГО документа в ответе ИИ. Их нет в нашей заявке: она просит
#: «оформи постановлением», но самого документа не содержит.
_DOC_BODY_MARKS = ("установил", "постановил", "конец постановления",
                   "===конец ответа===", "===постановление===")


def _has_document_body(low: str) -> bool:
    """В тексте есть САМ документ, а не просьба его оформить (v45.1).

    Наша заявка просит «оформи это решение постановлением», но слов
    «УСТАНОВИЛ» / «ПОСТАНОВИЛ» / «КОНЕЦ ПОСТАНОВЛЕНИЯ» не содержит — они есть
    только в ответе ИИ.
    """
    for mark in _DOC_BODY_MARKS:
        if mark in low:
            return True
    return False


def _has_ai_answer_inside(low: str) -> bool:
    """В тексте есть признаки ОТВЕТА ИИ (а не только наша заявка).

    Нужно, чтобы отличить наше сообщение от ответа, который цитирует заявку.
    """
    if _INTAKE_STATE_RE.search(low):
        return True
    # Блок проверки обращения в ответе — это строка-заголовок и маркеры.
    if re.search(r"(===+\s*)?проверка\s+обращения\s*(===+)?", low):
        return True
    for trigger in (TRIGGER_DOC_START, "===ПОСТАНОВЛЕНИЕ==", TRIGGER_DOC_END,
                    "===КОНЕЦ ПОСТАНОВЛЕНИЯ"):
        if trigger.lower().replace(" ", "") in low.replace(" ", ""):
            return True
    # v45.1: ответ содержит сам документ («УСТАНОВИЛ», «ПОСТАНОВИЛ», «КОНЕЦ
    # ПОСТАНОВЛЕНИЯ»). Наша заявка эти слова не печатает — только просит
    # оформить постановление. Без этой проверки ответ, который цитирует
    # заявку, считался «своей заявкой» (в чате документ есть, PNG нет).
    if any(mark in low for mark in _DOC_BODY_MARKS):
        return True
    if re.search(r"(===+\s*)?постановление\s*(===+)?\s*\n", low):
        return True
    return False


#: Заголовок документа в ответе: «ПОСТАНОВЛЕНИЕ» отдельной строкой, за которым
#: идут его реквизиты. Именно с него начинается документ, если ответ сначала
#: цитирует заявку.
#: Реквизиты, которые идут сразу после заголовка документа. Порядок у ИИ
#: бывает любой, поэтому проверяем весь набор.
_DOC_HEADING_FIELDS = ("ведомство:", "подразделение:", "номер:", "дата:",
                       "вид документа:", "вид решения:", "заявитель:")

_DOC_HEADING_RE = re.compile(
    r"^[\s>*_#`•·]*(?:===+\s*)?ПОСТАНОВЛЕНИЕ\s*(?:===+)?[\s*_`]*$", re.MULTILINE)


def _document_body_start(raw: str) -> int:
    """Позиция начала документа в ответе ИИ (0 — не нашли).

    Нужна, когда ответ начинается с цитаты нашей заявки: «ЗАЯВКА НА
    ПОСТАНОВЛЕНИЕ ПРОКУРОРА … Данные для подготовки документа …» и только
    потом идёт сам документ. Без этого цитата попадала в разбор как поля
    документа (в «ПОСТАНОВИЛ» оказывались пункты обращения).
    """
    best = 0
    for match in _DOC_HEADING_RE.finditer(raw):
        pos = match.start()
        tail = raw[pos:pos + 400].lower()
        # v46: реквизиты документа идут в разном порядке. В ответе из
        # Постановление_46v после заголовка сразу «Номер:», «Дата:»,
        # «Вид документа:» — без «Ведомство:», и документ не находился вовсе:
        # в разбор уходила цитата заявки (в «УСТАНОВИЛ» — инструкции ИИ).
        if any(mark in tail for mark in _DOC_HEADING_FIELDS):
            if pos > best:
                best = pos
    return best


def extract_document_block(text: str) -> str:
    """Вырезает из ответа ИИ только блок постановления.

    Реальная ситуация: ИИ пишет «На изображении представлен официальный
    документ…» и уже ПОСЛЕ этого выдаёт `===ПОСТАНОВЛЕНИЕ=== …`. Раньше
    детектор описания срабатывал на весь текст и документ отбрасывался —
    в PNG уходили данные формы, а не то, что ответил ИИ. Теперь описание до
    блока и после него просто не участвует в разборе.
    """
    raw = str(text or "")
    # v32: маркер маркером, но если настоящих полей в тексте нет — это не
    # документ, а служебная фраза («…ответь одним блоком от ===ПОСТАНОВЛЕНИЕ===
    # до ===КОНЕЦ ПОСТАНОВЛЕНИЯ===…»). Такой текст блоком не считается.
    if not looks_like_document(raw):
        return ""
    # v37: в ответ может попасть весь чат вместе с нашими инструкциями
    raw = scrub_chat_text(raw)
    upper = raw.upper()
    start = -1
    for marker in (TRIGGER_DOC_START, "===ПОСТАНОВЛЕНИЕ=="):
        pos = upper.find(marker.upper())
        if pos >= 0:
            start = pos
            break
    if start < 0:
        if not has_document_trigger(raw):
            return ""
        start = 0
        # v45.1: ответ ИИ иногда цитирует заявку ЦЕЛИКОМ, а сам документ идёт
        # ПОСЛЕ. Тогда блоком считаем не цитату, а документ: режем по
        # заголовку «ПОСТАНОВЛЕНИЕ», за которым идут реквизиты.
        body = _document_body_start(raw)
        if body > 0:
            start = body
    block = raw[start:]
    for end_marker in (TRIGGER_DOC_END, "===КОНЕЦ ПОСТАНОВЛЕНИЯ==="):
        end = block.find(end_marker)
        if end >= 0:
            return block[:end + len(end_marker)]
    # конец блока мог не прийти (обрезанный ответ) — режем по «КОНЕЦ ОТВЕТА»
    end = block.find(TRIGGER_ANSWER_END)
    return block[:end] if end >= 0 else block


def _signature_point_only(point: str, doc: Postanovlenie) -> bool:
    """True only when a numbered resolution point repeats the footer signature."""
    def normalized(value: str) -> str:
        return re.sub(r"[^0-9a-zа-яё]+", " ", str(value or "").casefold()).strip()

    name = normalized(doc.get("author_name"))
    rank = normalized(doc.get("author_rank"))
    point_norm = normalized(point)
    if not point_norm:
        return False
    # Some AI responses put the footer's name and title on separate unnumbered
    # lines; the parser can mistake each for a resolution point. Drop either
    # standalone signature fragment as well as the combined footer signature.
    signature_parts = {part for part in (name, rank) if part}
    if point_norm in signature_parts:
        return True
    if not name or not rank:
        return False
    signatures = {normalized(f"{doc.get('author_name')} {doc.get('author_rank')}"),
                  normalized(f"{doc.get('author_rank')} {doc.get('author_name')}"),
                  normalized(f"{doc.get('author_name')}, {doc.get('author_rank')}")}
    return point_norm in signatures


def parse_ai_answer(answer_text: str, base: Postanovlenie | None = None) -> Postanovlenie | None:
    """Достаёт поля постановления из ответа ИИ (триггерная логика).

    Понимает оба вида ответа, которые допускает промт:
    * структурированный — строки «Ключ: значение» и нумерованные пункты;
    * свободный — тогда просто сохраняется как обстоятельства.

    Возвращает `None`, если ответ не похож на постановление.
    """
    text = str(answer_text or "")
    if not text.strip():
        return None

    # v30.3: наша собственная заявка — не документ. Её служебные пометки
    # однозначно указывают на конструктор, а не на ответ ИИ.
    if is_own_request(text):
        diag_event("postanovlenie.answer_is_own_request")
        return None

    # v30.1: работаем только с блоком постановления, если он есть в ответе.
    block = extract_document_block(text)
    if block.strip("= \n\tПОСТАНОВЛЕНИЕКОНЕЦ"):
        text = block
    elif looks_like_image_description(text):
        # Блока нет, а пришло описание картинки — это не документ: базовый
        # вариант (данные формы) остаётся как есть, чтобы в PNG не попал пересказ.
        diag_event("postanovlenie.answer_is_image_description")
        return None

    text = scrub_chat_text(text)
    # v54: ссылки сервиса «[cite: 2]», хвост чата после «===КОНЕЦ ОТВЕТА===»
    # («Ваш файл», «Page 18», «Показать все») и реплики ИИ «Я могу составить…»
    # — не текст постановления. Чистим ДО разбора, иначе они уезжают в поля,
    # а оттуда в PNG (выгрузка «Постановление 54 версия»).
    text = clean_document_text(text)

    doc = Postanovlenie.from_dict((base or Postanovlenie()).to_dict())
    doc.source = "ai"
    doc.created_at = time.time()

    inside = False
    saw_marker = False
    saw_content = False          # ИИ дал что-то кроме номера и даты
    points: list = []
    free_lines: list = []
    # v36 (замечание): ИИ присылал строку «Постановляющая часть: 1. … 2. …»
    # ОДНОЙ строкой. Ключ не совпадал ни с одним полем, и вся резолюция уезжала
    # в «Обстоятельства» — поэтому в бланке не было приказа, а обстоятельства
    # дублировали сами себя. Теперь такая строка разбирается на пункты.
    in_points = False
    # v87 (`ai_only_documents`): раздел «УСТАНОВИЛ» ответа ИИ собирается в
    # поле `established`, а служебные строки («Город:», «Основание вводной
    # части:») выбрасываются: раньше они оседали в «Обстоятельства» и
    # печатались в PNG блоком рукописных данных (выгрузка 86, FIB-ID-1.png).
    in_established = False
    established_parts: list = []
    ai_situation = ""

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        # v87 (`drop_marker_inline`): маркер итогового дела — не текст
        # документа: снимаем и отдельную строку, и приклеенный хвост пункта.
        line = NEED_MARK_RE.sub("", line).strip()
        if not line:
            continue
        # v37: «Постановляющая часть:» — это рубрика резолюции, но
        # is_section_heading() принимала её за заголовок описания картинки и
        # выбрасывала строку. Из-за этого in_points не включался, и все пункты
        # приказа уезжали в «Обстоятельства» (выгрузка LSCSD-IAD-1).
        heading_plain = strip_markdown(line)
        heading_key = heading_plain.split(":", 1)[0].strip(" .").lower()
        if heading_key.startswith(("установил", "установила", "установлено")):
            # v87: начало раздела «УСТАНОВИЛ» — текст идёт в `established`.
            in_established = True
            rest = heading_plain.split(":", 1)[1].strip() if ":" in heading_plain else ""
            if rest:
                established_parts.append(strip_markdown(rest))
            continue
        if heading_key.startswith(("постановляющая", "резолютивная", "постановил",
                                   "решил")):
            in_points = True
            in_established = False
            rest = heading_plain.split(":", 1)[1].strip() if ":" in heading_plain else ""
            for chunk in re.split(r"(?:^|\s)(?=\d{1,2}[.)]\s)", rest):
                body = strip_markdown(re.sub(r"^\d{1,2}[.)]\s*", "", chunk.strip()))
                if body:
                    points.append(body)
                    saw_content = True
            continue
        if is_ui_noise(line) or is_section_heading(line) or _AI_STATUS_LINE.match(line):
            continue
        compact = re.sub(r"[\s=*/\-_]+", "", line.upper())
        # v37: маркер — это строка «ПОСТАНОВЛЕНИЕ» целиком. Раньше под условие
        # попадало любое начало с этого слова, и поле «Постановление вынес:
        # Marcus Nomad» съедалось как маркер — в документе не было подписанта.
        if (compact.startswith("ПОСТАНОВЛЕНИЕ") and ":" not in line
                and len(compact) <= len("ПОСТАНОВЛЕНИЕ") + 6):
            inside = True
            saw_marker = True
            continue
        if "КОНЕЦПОСТАНОВЛЕНИЯ" in compact:
            inside = False
            continue
        if "КОНЕЦОТВЕТА" in compact:
            continue
        # v87 (`ai_only_documents`): служебные строки ответа ИИ — не данные
        # бланка IAD/ID: полей «город» и «основание вводной части» у него нет,
        # а в PNG они печатались рукописным блоком.
        if heading_key in ("город", "основание вводной части",
                           "основания вводной части", "нормы вводной части"):
            continue
        if in_established:
            # внутри «УСТАНОВИЛ» строка с известным ключом поля заканчивает
            # раздел (ИИ после фактов мог перейти к реквизитам).
            if ":" in line and _normalize_key(line.split(":", 1)[0]):
                in_established = False
            else:
                established_parts.append(strip_markdown(line))
                continue

        if ":" in line:
            raw_key, raw_value = line.split(":", 1)
            key = _normalize_key(raw_key)
            value = strip_markdown(raw_value)
            heading = _clean(raw_key).lower().replace("**", "").strip(" .")
            # «Постановляющая часть: …» / «Резолютивная часть: …»
            if not key and heading.startswith(("постановляющая", "резолютивная",
                                               "постановил", "решил")):
                in_points = True
                value = value.strip()
                if value:
                    # внутри строки может быть сразу несколько пунктов «1. … 2. …»
                    for chunk in re.split(r"(?:^|\s)(?=\d{1,2}[.)]\s)", value):
                        body = strip_markdown(re.sub(r"^\d{1,2}[.)]\s*", "", chunk.strip()))
                        if body:
                            points.append(body)
                            saw_content = True
                continue
            if key and value:
                # v37: в значение мог попасть весь чат вместе с инструкцией.
                # Чистим ТОЛЬКО инструкции: значение поля («Примечание: Mem»)
                # трогать нельзя, даже если оно похоже на обрывок имени файла.
                value = "\n".join(
                    chunk for chunk in scrub_chat_text(value).splitlines()
                    if not is_chat_instruction(chunk)
                    and not _AI_STATUS_LINE.match(chunk.strip())).strip()
                value = strip_ai_status_lines(value)
                if not value:
                    continue
                doc.set(key, value)
                if key == "situation":
                    ai_situation = value
                if key not in ("doc_number", "doc_date"):
                    saw_content = True
                    in_points = False
                continue

        numbered = _NUMBERED.match(line)
        if numbered:
            body = strip_markdown(numbered.group(2))
            if body:
                points.append(body)
                saw_content = True
                continue
        bullet = _BULLET.match(line)
        if bullet and strip_markdown(bullet.group(1)):
            points.append(strip_markdown(bullet.group(1)))
            saw_content = True
            continue
        plain = strip_markdown(line)
        if plain:
            low_plain = plain.lower().strip(" .:")
            if low_plain.startswith(("постановляющая часть", "резолютивная часть")):
                in_points = True
                rest = re.sub(r"^[^:]*:\s*", "", plain).strip()
                if rest:
                    for chunk in re.split(r"(?:^|\s)(?=\d{1,2}[.)]\s)", rest):
                        body = strip_markdown(re.sub(r"^\d{1,2}[.)]\s*", "", chunk.strip()))
                        if body:
                            points.append(body)
                            saw_content = True
                continue
            if in_points:
                for chunk in re.split(r"(?:^|\s)(?=\d{1,2}[.)]\s)", plain):
                    body = strip_markdown(re.sub(r"^\d{1,2}[.)]\s*", "", chunk.strip()))
                    if body:
                        points.append(body)
                        saw_content = True
                continue
            free_lines.append(plain)
            saw_content = True

    # Имя и должность — самостоятельные реквизиты. Если модель ошибочно
    # повторила должность в поле подписи, убираем только точный конечный дубль.
    doc.author_name = _strip_author_rank_suffix(doc.get("author_name"),
                                                doc.get("author_rank"))

    # «УСТАНОВИЛ» — приоритетный источник текста фактов. Если ответ использует
    # контрактное поле «Обстоятельства:», оно также является данными ответа
    # ИИ и попадает в тот же раздел (рукописные данные формы сюда не копируются).
    if established_parts:
        doc.established = strip_ai_missing_info_sentences(
            clean_document_text(_clean(" ".join(established_parts))))
    elif ai_situation:
        doc.established = strip_ai_missing_info_sentences(
            clean_document_text(_clean(ai_situation)))
    if points:
        cleaned_points = [strip_ai_missing_info_sentences(clean_document_text(point))
                          for point in points]
        doc.points = [p for p in cleaned_points
                      if p.strip() and not _signature_point_only(p, doc)]
    # Неразобранный текст — это содержание документа (обстоятельства), а не
    # «дополнительно»: в v27 мусор интерфейса попадал именно в «Дополнительно».
    if free_lines:
        joined = clean_document_text("\n".join(free_lines)).strip()
        if not doc.get("situation"):
            doc.situation = joined
        elif joined and joined not in doc.get("situation"):
            doc.situation = (doc.get("situation") + "\n" + joined).strip()
    # v54: «ПОСТАНОВЛЕНИЕ INTERNAL AFFAIRS DIVISION / УСТАНОВИЛ:» и сырая
    # фраза заявителя перед официальным текстом — это не обстоятельства.
    if doc.get("situation"):
        doc.situation = strip_ai_status_lines(
            strip_inner_headings(doc.get("situation")))
        doc.situation = strip_raw_before_ustanovil(doc.situation).strip()
    if doc.get("extra"):
        doc.extra = strip_ai_status_lines(clean_document_text(doc.get("extra")))

    if not saw_marker and not (doc.get("subject_name") or doc.get("penalty") or doc.points):
        return None
    # v31: документ считается разобранным, только если ИИ дал СОДЕРЖАНИЕ.
    # Одного «Номер:» (или «Номер» + «Дата») мало: раньше этого хватало, и
    # печатался бланк из конструктора, хотя ИИ фактически ничего не прислал.
    if not saw_content:
        diag_event("postanovlenie.answer_without_content", chars=len(text))
        return None
    if not doc.get("doc_date"):
        doc.doc_date = today_ru()
    if not doc.get("doc_type"):
        doc.doc_type = DOC_TYPES[0]
    # Header organization/subdivision are user-editable form fields, not output
    # fields for AI to rewrite. Preserve the request values (profile defaults
    # when blank; exact custom text otherwise) when a form base is supplied.
    if base is not None:
        for key in ("vedomstvo", "podrazdelenie"):
            doc.set(key, department_header_value(
                key, base.get(key), getattr(base, "department", DEFAULT_DEPARTMENT)))
    return doc


# --------------------------------------------------------------------------- #
#  Сохранение результатов в папку postanovleniya
# --------------------------------------------------------------------------- #

#: Имена файлов одной выдачи (по номеру документа).
#: История имени папки обращения (v53): «при создании обращения необходимо
#: создавать папку „Обращение №_номер_обращения“ и в неё уже класть папки
#: AG-1, AG-2 и т.д. Чтобы было понятно».
#:
#: v84 (пункт 1 «Обратная свзяь.docx», решение пользователя `single_wrapper`):
#: Обёртка ОГП различает маршрутные папки ведомств: «Постановление по
#: обращению ОГП/0001». Старые корни «Постановление по обращению» и
#: «Обращение №1» остаются только для чтения; существующие материалы не
#: переносятся и не переименовываются.
APPEAL_FOLDER_NAME = "Делопроизводство по обращению ОГП"
APPEAL_FOLDER_PREFIX = "Обращение №"


def appeal_folder_name(case_number=None) -> str:
    """Имя общей папки обращений: «Обращение» (v84, `single_wrapper`).

    Номер дела в имя папки больше не входит: дела различает подпапка общего
    номера (`doc_base`), которую строит `doc_layout.case_dir`. Параметр
    оставлен ради совместимости вызовов.
    """
    return APPEAL_FOLDER_NAME


def legacy_appeal_folder_name(case_number) -> str:
    """Прежнее имя папки обращения: «Обращение №1» (v53–v83)."""
    number = _clean(case_number) or "без-номера"
    safe = re.sub(r"[^\w\-. №]", "_", number)[:60].strip()
    if safe.startswith(APPEAL_FOLDER_PREFIX) or safe.startswith("Обращение"):
        return safe
    return f"{APPEAL_FOLDER_PREFIX}{safe}"


#: Нынешний корень Government-ситуации различает ведомство: «Постановление
#: по ситуации ОГП/0001». Старый корень «Постановление прокурора» читается
#: без перемещения или переименования уже существующих материалов.
DECREE_FOLDER_NAME = "Делопроизводство по ситуации ОГП"
DECREE_FOLDER_PREFIX = "Постановление прокурора №"


def decree_folder_name(case_number=None) -> str:
    """Имя общей папки дел прокурора: «Постановление прокурора» (v84).

    Решение пользователя `single_wrapper`: обёртка одна, дело различает
    подпапка общего номера («Постановление прокурора/0001/Цепочка Z/Этап 1.1
    — …»). Прежнее имя — `legacy_decree_folder_name`.
    """
    return DECREE_FOLDER_NAME


def legacy_decree_folder_name(case_number) -> str:
    """Прежнее имя папки дела прокурора: «Постановление прокурора №1» (v80)."""
    number = _clean(case_number) or "без-номера"
    safe = re.sub(r"[^\w\-. №]", "_", number)[:60].strip()
    if safe.startswith(DECREE_FOLDER_PREFIX) or safe.startswith("Постановление"):
        return safe
    return f"{DECREE_FOLDER_PREFIX}{safe}"


def decree_folder(root, case_number) -> Path:
    """Папка дела прокурора: `postanovleniya/Постановление прокурора №1/`.

    v80, пункт 4.1 обратной связи: надзорная деятельность прокурора — своя
    цепочка, обращение не подаётся, поэтому и папка своя (рядом с папками
    обращений, но с другим именем и своим счётчиком номеров).
    """
    folder = Path(root) / decree_folder_name(case_number)
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def appeal_folder(root, case_number) -> Path:
    """Папка обращения: `postanovleniya/Обращение №1/` (v53).

    Внутри неё лежат папки этапов («AG-1», «AG-2» — см.
    `gov_case.stage_folder`), чтобы было видно, к какому обращению относится
    постановление.
    """
    folder = Path(root) / appeal_folder_name(case_number)
    folder.mkdir(parents=True, exist_ok=True)
    return folder


#: Префикс папки постановления IAD (v54). Замечание пользователя: «Имеется
#: папка „Обращение №“ под постановления прокурора, нужно сделать аналогично,
#: но теперь под IAD, под названием „Постановление №“, и внутри уже будут,
#: например, „LSCSD-IAD-1“».
#:
#: v78: обёртка стала ведомственной — «Постановление LSCSD №1» и
#: «Постановление LSPD №1» (решение пользователя `separate_wrapper`: «обёртки
#: раздельные по ведомствам», потому что номера у ведомств независимые и
#: «Постановление №1» у LSCSD и у LSPD оказались бы одной папкой). Константа
#: оставлена для чтения старых путей: папки прежних версий продолжают лежать
#: как «Постановление №N».
IAD_FOLDER_PREFIX = "Постановление №"

#: Номер постановления ведомства: «LSCSD-IAD-1», «LSPD-IAD-14», «FIB-ID-1»,
#: а также прежнее «IAD-7» без ведомственной части.
#:
#: v82 (пункт 2 «Обратная связь.docx», решение `fib_wrapper`): замечание
#: «папка „FIB-ID-1“ не имеет своей папки формата „Постановление FIB №X“».
#: Причина — средняя часть номера была зашита одним словом IAD: номер FIB
#: (префикс профиля «FIB-ID») не распознавался, `is_iad_number` давал False и
#: `doc_folder` оставлял папку плоской, а `department_of_number` падал в LSCSD
#: (проверено на выгрузке: «FIB-ID-1» лежал в корне выдачи). Теперь средняя
#: часть берётся из префиксов профилей ведомств: новое ведомство со своим
#: префиксом получает ведомственную обёртку без правки регулярки.
def _iad_infixes() -> tuple:
    """Средние части номеров постановлений — из префиксов профилей ведомств.

    «LSCSD-IAD» → «IAD», «FIB-ID» → «ID». Порядок — как в `DEPARTMENTS`,
    «IAD» остаётся в наборе даже без профиля (старые номера «IAD-7»).
    """
    found = []
    for profile in DEPARTMENTS:
        prefix = str(getattr(profile, "prefix", "") or "").upper().strip()
        key = str(getattr(profile, "key", "") or "").upper().strip()
        if not prefix or not key or not prefix.startswith(key):
            continue
        infix = prefix[len(key):].strip().strip("-").strip()
        if infix and infix not in found:
            found.append(infix)
    if "IAD" not in found:
        found.append("IAD")
    return tuple(found)


_IAD_INFIXES = _iad_infixes()
_IAD_NUMBER = re.compile(
    r"^(?:([A-Z]{2,6})[-\s]*)?(?:" + "|".join(_IAD_INFIXES)
    + r")[-\s]*(\d{1,4})$", re.IGNORECASE)


def is_iad_number(number) -> bool:
    """Номер документа — постановление IAD («LSCSD-IAD-1»)."""
    return bool(_IAD_NUMBER.match(_clean(number)))


def iad_folder_number(number) -> str:
    """Номер папки-обёртки из номера документа (v54).

    «LSCSD-IAD-1» → «1», «LSPD-IAD-14» → «14». Если номер не распознан,
    возвращается пустая строка: папка тогда остаётся плоской.
    """
    found = _IAD_NUMBER.match(_clean(number))
    return found.group(2) if found else ""


def department_of_number(number) -> str:
    """Ведомство по номеру документа: «LSPD-IAD-7» → «LSPD» (v78).

    Номер без ведомственной части («IAD-7») считается LSCSD: так работали
    прежние версии окна, и прежние папки с такими номерами остаются на месте.
    """
    found = _IAD_NUMBER.match(_clean(number))
    if not found:
        return DEFAULT_DEPARTMENT
    return department(found.group(1) or "").key


def normalize_doc_number(value) -> str:
    """Номер документа к сравнению: «№ LSCSD-IAD-1 » → «LSCSD-IAD-1» (v79).

    ИИ пишет номер то с «№», то с лишними пробелами, то в другом регистре.
    Для стража «ответ на эту заявку» (решение пользователя `keep_strict`)
    номер приводится к одному виду, иначе расхождение выглядело бы чужим
    документом там, где его нет.
    """
    text = _clean(value).upper().replace("№", " ")
    # Пробел, дефис и тире — не часть номера: «LSCSD-IAD-1», «lscsd iad 1» и
    # «LSCSD—IAD—1» считаются одним номером, иначе страж принял бы свой же
    # ответ за чужой из-за оформления.
    return re.sub(r"[\s\u00a0\-\u2013\u2014]+", "", text)


def answer_department(number, vedomstvo="") -> str:
    """Ведомство ОТВЕТА ИИ: по префиксу номера, иначе по шапке «Ведомство».

    `Postanovlenie.department` в разобранном ответе наследуется от заявки
    (`parse_ai_answer` делает `from_dict(base.to_dict())`), поэтому о том,
    какое ведомство ИИ назвал САМ, говорят только его собственные строки —
    «Номер: LSPD-IAD-1» и «Ведомство: LOS SANTOS POLICE DEPARTMENT» (v79).
    Пустая строка — ответ своего ведомства не назвал.
    """
    found = _IAD_NUMBER.match(_clean(number))
    if found and _clean(found.group(1)):
        return department(found.group(1)).key
    text = _clean(vedomstvo).upper()
    if not text:
        return ""
    for profile in DEPARTMENTS:
        if profile.vedomstvo.upper() == text:
            return profile.key
    for profile in DEPARTMENTS:
        head = profile.vedomstvo.upper()
        if head and (head in text or text in head):
            return profile.key
    return ""


def answer_mismatch(answer, request) -> str:
    """Ответ ИИ не на эту заявку: причина расхождения (пусто — совпало) (v79).

    Замечание пользователя по выгрузке «Постановление_79.7z»: «В Постановление
    LSCSD №1 создалась папка LSPD-IAD-1 и почему-то в ней файлы для LSCSD».
    Опрос подхватил ответ на ПРЕДЫДУЩУЮ заявку (LSPD-IAD-1), оставшийся в чате:
    номер и ведомство в нём чужие, а заявка была на LSCSD-IAD-1.

    Решение пользователя `keep_strict`: сверяются И ведомство, И номер; при
    расхождении документ не сохраняется и не печатается, а ожидание ответа на
    свою заявку продолжается. `answer` — разбор текста БЕЗ базовой заявки
    (`parse_ai_answer(text)`), иначе ведомство и номер достались бы от формы и
    расхождение стало бы невидно.
    """
    if answer is None or request is None:
        return ""
    want_department = department(getattr(request, "department", "")).key
    got_department = answer_department(answer.get("doc_number"),
                                       answer.get("vedomstvo"))
    if got_department and got_department != want_department:
        return (f"ведомство {department(got_department).vedomstvo} вместо "
                f"{department(want_department).vedomstvo}")
    want_number = normalize_doc_number(request.get("doc_number"))
    got_number = normalize_doc_number(answer.get("doc_number"))
    if want_number and got_number and got_number != want_number:
        return f"номер {got_number} вместо {want_number}"
    return ""


def restore_user_rekvizites(answer, request) -> list:
    """Сохраняет поля «Ведомство»/«Подразделение» из формы (v104).

    Источник — реквизиты формы: профильные значения по умолчанию либо точный
    текст, который пользователь вписал. Шаблон персонажа выбирает фракцию и
    предоставляет данные подписанта, но не задаёт текст этих полей. Поэтому
    ответ ИИ не может переименовать ни стандартную шапку, ни ручную настройку.

    Возвращает список кортежей `(поле, было в ответе, напечатано, восстановлено)`;
    пустой список означает, что ответ уже совпадал с заявкой.
    """
    changes: list = []
    if answer is None or request is None:
        return changes
    # Переменная названа `key`, а не `field`: имя `field` в модуле занято
    # импортом `from dataclasses import field` (pyflakes: shadowed import).
    for key in ("vedomstvo", "podrazdelenie"):
        wanted = department_header_value(
            key, request.get(key), getattr(request, "department", DEFAULT_DEPARTMENT))
        got = _clean(answer.get(key))
        if not wanted or got == wanted:
            continue
        answer.set(key, wanted)
        changes.append((key, got, wanted, True))
    return changes


def folder_department(number, fallback: str = "") -> str:
    """Ведомство папки выдачи: из префикса номера, иначе `fallback` (v79).

    Причина замечания «папка LSPD-IAD-1 внутри „Постановление LSCSD №1“»:
    путь выдачи считался из ДВУХ источников — обёртка по `doc.department`
    (из формы), а имя внутренней папки и PNG по `doc_number` (из ответа ИИ).
    Теперь оба источника один: ведомство берётся из префикса номера, а если
    префикса нет — из ведомства заявки.
    """
    found = _IAD_NUMBER.match(_clean(number))
    if found and _clean(found.group(1)):
        return department(found.group(1)).key
    return department(fallback).key


def iad_folder_name(number, department_key: str = "") -> str:
    """Имя ЕДИНОЙ папки ведомства: «Постановление LSCSD» (v78, v84).

    Ведомство берётся из параметра, а если он пуст — из самого номера, поэтому
    старые вызовы `iad_folder_name("LSPD-IAD-7")` дают ведомственную обёртку.

    v84 (пункт 1 «Обратная свзяь.docx», решение `single_wrapper`): номер
    документа из имени обёртки убран — «Постановление FIB» одна на все выдачи
    ведомства, а внутри неё папки документов («FIB-ID-1», «FIB-ID-2»). Прежнее
    имя «Постановление FIB №1» — `legacy_iad_folder_name` (материал прежних
    выдач не переносится, решение `old_folders` = leave).
    """
    profile = department(department_key or department_of_number(number))
    return profile.folder_name


def legacy_iad_folder_name(number, department_key: str = "") -> str:
    """Прежнее имя папки ведомства: «Постановление LSCSD №1» (v78–v83)."""
    index = iad_folder_number(number)
    profile = department(department_key or department_of_number(number))
    return f"{profile.folder_prefix}{index or 'без-номера'}"


def iad_folder(root, number, department_key: str = "") -> Path:
    """Папка постановления IAD: `postanovleniya/Постановление LSCSD №1/` (v78).

    Внутри лежит папка самого документа («LSCSD-IAD-1») с заявкой, ответом
    ИИ и PNG — так же, как у Прокурора документы лежат внутри «Обращение №N».
    У каждого ведомства обёртка своя (решение `separate_wrapper`).
    """
    folder = Path(root) / iad_folder_name(number, department_key)
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def doc_folder(root, number: str = "", case_number=None,
               department_key: str = "") -> Path:
    """Папка одной выдачи ПОСТАНОВЛЕНИЯ: `postanovleniya/Обращение №1/AG-1/` (v53).

    v53: раньше папка с номером постановления (`AG-1`) лежала прямо в корне, и
    по ней нельзя было понять, к какому обращению относится документ. Теперь
    она вложена в папку обращения «Обращение №N».

    v54: у постановления IAD своя папка-обёртка «Постановление №N» — по аналогии
    с «Обращение №N» у Прокурора: «Постановление №1/LSCSD-IAD-1/». Номер
    обёртки берётся из номера документа (`_iad_folder_number`).

    v78: обёртка ведомственная — «Постановление LSCSD №1/LSCSD-IAD-1/» и
    «Постановление LSPD №1/LSPD-IAD-1/». Ведомство берётся из параметра, а
    если он пуст — из номера документа.

    Если номер обращения не передан и номер документа не вида «LSCSD-IAD-N»,
    папка остаётся плоской — так работают старые вызовы.
    """
    parent = Path(root)
    if case_number:
        parent = appeal_folder(root, case_number)
    elif is_iad_number(number):
        parent = iad_folder(root, number, department_key)
    safe = re.sub(r"[^\w\-. №]", "_", _clean(number) or "без-номера")[:60]
    folder = parent / safe.strip()
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def copy_pngs_into(folder, paths) -> list:
    """Кладёт копии готовых PNG в папку выдачи (рядом с заявкой и ответом ИИ)."""
    import shutil
    folder = Path(folder)
    copied = []
    for path in paths or []:
        try:
            target = folder / Path(path).name
            if Path(path).resolve() != target.resolve():
                shutil.copy2(path, target)
            copied.append(target)
        except Exception:
            continue
    return copied


def save_ai_answer(root, doc: Postanovlenie, answer_text: str) -> list:
    """Складывает в папку выдачи то, что ответил ИИ.

    * `ИИ-ответ.txt` — ровно тот текст, который пришёл в чат (as is, с
      markdown) — чтобы всегда можно было понять, откуда взялся документ;
    * `ИИ-поля.json` — разобранные поля (что именно клиент принял к сведению);
    * `ИИ-документ.txt` — РОВНО тот бланк, который печатается в PNG.
    """
    # v79: ведомство папки — из префикса номера ответа, иначе из заявки:
    # обёртка и внутренняя папка обязаны совпадать (`folder_department`).
    folder = doc_folder(root, doc.get("doc_number"),
                        department_key=folder_department(
                            doc.get("doc_number"),
                            getattr(doc, "department", "")))
    written = []
    raw = str(answer_text or "")
    if raw.strip():
        path = folder / "ИИ-ответ.txt"
        path.write_text(raw.replace("\r\n", "\n"), encoding="utf-8")
        written.append(path)
    fields = doc.to_dict()
    # v105: для ID/IAD в JSON «Обстоятельства» должны совпадать с текстом,
    # который уже напечатан в PNG и ИИ-документ.txt. Исходное значение формы
    # остаётся в объекте/истории; меняется только копия полей архива ответа.
    number = str(doc.get("doc_number") or "").upper()
    if re.search(r"-(?:IAD|ID)-", number):
        fields["situation"] = doc.facts_text()
    payload = {
        "когда": datetime.now().strftime("%d.%m.%Y %H:%M:%S"),
        "источник": doc.source,
        "поля": fields,
    }
    path = folder / "ИИ-поля.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    written.append(path)
    path = folder / "ИИ-документ.txt"
    path.write_text(doc.to_document_txt(), encoding="utf-8")
    written.append(path)
    return written



# --------------------------------------------------------------------------- #
#  Юридическая проверка постановления (v34)
# --------------------------------------------------------------------------- #

#: Процессуальные кодексы — их нормы НЕ являются материальным основанием
#: дисциплинарного взыскания (замечание анализа: «часть 1 статьи 16
#: Процессуального кодекса» регламентирует задержание, а не проступок).
_PROCEDURAL_MARKS = ("процессуальн", "упк", "проц. кодекс")

#: Материальные кодексы: ссылаться можно, обосновывать ими дисциплинарное
#: взыскание — нет (ст. 8.24 устава нарушение НПА штата — самостоятельный
#: дисциплинарный проступок сотрудника).
_MATERIAL_CODE_MARKS = ("уголовн", "ук ", "ук\u00a0", "коап", "административн")

#: Ограничение полномочий из п. 4.4 устава: понижение — только Шериф,
#: его заместители и Ассистент Шерифа.
_RANK_LIMITS = (
    ("понижение", ("шериф", "заместител", "ассистент шерифа", "ундершериф")),
)


def split_basis(basis: str) -> tuple:
    """Делит «Нормативное основание» на устав и прочие акты.

    Возвращает (`уставная часть`, `прочие акты`). Нужно, чтобы процессуальные
    нормы не попадали в обоснование взыскания.
    """
    charter, others = [], []
    for part in re.split(r"[;\n]+", str(basis or "")):
        part = part.strip(" .,")
        if not part:
            continue
        low = part.lower()
        if "устав" in low or "lscsd" in low:
            charter.append(part)
        else:
            others.append(part)
    return "; ".join(charter), "; ".join(others)


def procedural_parts(basis: str) -> list:
    """Куски основания со ссылкой на процессуальный кодекс."""
    result = []
    for part in re.split(r"[;\n]+", str(basis or "")):
        low = part.lower()
        if any(mark in low for mark in _PROCEDURAL_MARKS):
            result.append(part.strip(" .,"))
    return [p for p in result if p]


#: Признаки внеигровой (OOC) речи в официальном документе (v36, промт 1.19 п. 19).
#:
#: Замечание: в постановление попало «при отсутствии на то весомых IC причин».
#: «IC», «OOC», «РП», «отыгран», «администрация сервера» — это язык игроков, а
#: не штата Сан-Андреас. В бланке их быть не может: там официальный язык права.
OOC_MARKERS: tuple[tuple[str, str], ...] = (
    ("IC", "в отсутствие законных и фактических оснований"),
    ("OOC", ""),
    ("RP", ""),
    ("РП", ""),
    ("нон-РП", ""),
    ("non-RP", ""),
    ("отыгр", ""),
    ("не отыграл", ""),
    ("функционал", ""),
    ("по правилам сервера", ""),
    ("правила сервера", ""),
    ("администрация сервера", ""),
    ("админ", ""),
    ("бан ", ""),
    ("варн", ""),
    ("персонаж игрока", ""),
    ("игровой персонаж", ""),
)

#: Готовые формулировки для типовых внеигровых оборотов.
_OOC_REWRITES: tuple[tuple[str, str], ...] = (
    # «в соответствии с IC информацией» → «на основании материалов проверки»
    (r"в\s+соответствии\s+с\s+IC[-\s]*информаци\w*", "на основании материалов проверки"),
    (r"согласно\s+IC[-\s]*информаци\w*", "согласно материалам проверки"),
    (r"по\s+IC[-\s]*информаци\w*", "по материалам проверки"),
    (r"IC[-\s]*информаци\w*", "материалам проверки"),
    # «при отсутствии на то весомых IC причин» → официальная формула целиком
    (r"(?:при\s+отсутствии|без|не\s+имея)\s+(?:на\s+то\s+)?(?:весомых\s+|"
     r"достаточных\s+|законных\s+)?IC[-\s]*причин\w*",
     "в отсутствие законных и фактических оснований"),
    (r"(?:при\s+отсутствии|без)\s+(?:на\s+то\s+)?(?:весомых|достаточных)\s+причин\w*",
     "в отсутствие законных и фактических оснований"),
    (r"IC[-\s]*причин\w*", "законных и фактических оснований"),
    (r"IC[-\s]*основани\w*", "законных оснований"),
    # v54 (выгрузка AG-2): «законных IC-требований» — дефисный оборот, общее
    # правило подставляло в него «в рамках служебной деятельности» и получалось
    # «законных в рамках служебной деятельности-требований».
    (r"IC[-\s]*(требовани\w*|норм\w*|правил\w*|предписани\w*)", r"\1"),
    (r"IC-(?=[А-Яа-яЁё])", ""),
    # одиночные термины
    (r"(?<![A-Za-zА-Яа-яЁё])IC(?![A-Za-zА-Яа-яЁё])", "в рамках служебной деятельности"),
    (r"(?<![A-Za-zА-Яа-яЁё])OOC(?![A-Za-zА-Яа-яЁё])", ""),
    (r"(?<![A-Za-zА-Яа-яЁё])(?:RP|РП)(?![A-Za-zА-Яа-яЁё])", ""),
)

#: Русские слова, внутри которых «IC»/«RP» — не термин (латиница в кириллице
#: не встречается, поэтому проверяем только границы слова).
def ooc_terms(text: str) -> list:
    """Находит внеигровые термины в тексте. Возвращает список найденных."""
    found: list = []
    low = " " + str(text or "").lower() + " "
    for marker, _replacement in OOC_MARKERS:
        needle = marker.lower().strip()
        if not needle:
            continue
        if re.search(r"(?<![a-zа-яё0-9])" + re.escape(needle) + r"(?![a-zа-яё0-9])", low):
            label = marker.strip()
            if label.lower() not in [f.lower() for f in found]:
                found.append(label)
    return found


def sanitize_ooc(text: str) -> str:
    """Переписывает внеигровые обороты официальным языком (правка документа).

    Ничего не выдумывает: заменяет только типовые конструкции на юридические
    формулы («без весомых IC причин» → «в отсутствие законных и фактических
    оснований»). Если оборот не распознан, его надо править вручную — об этом
    сообщит `check_document`.
    """
    result = str(text or "")
    for pattern, replacement in _OOC_REWRITES:
        result = re.sub(pattern, replacement, result, flags=re.IGNORECASE)
    result = re.sub(r"\s{2,}", " ", result)
    result = re.sub(r"\s+([,.;:])", r"\1", result)
    return result.strip()


# --------------------------------------------------------------------------- #
#  Чистка ответа ИИ (v54)
# --------------------------------------------------------------------------- #
#
# Три вещи, которые ИИ пишет «от себя» и которых в документе быть не должно:
#
# 1. `[cite: 2]`, `[cite: 2, 3]` — ссылки на приложенный .pdf. Это пометки
#    веб-сервиса, а не текст постановления: в PNG они печатались прямо посреди
#    «УСТАНОВИЛ» («…чья действия обжалуются [cite: 2].»).
# 2. Чат-хвост после `===КОНЕЦ ОТВЕТА===`: «Ваш файл · Доступно только вам»,
#    «Page 18», «Показать все», «ИИ может ошибаться. Проверяйте его ответы.»
#    Хвост уезжал в «УСТАНОВИЛ» и печатался отдельным абзацем.
# 3. Предложения помощи и вопросы к пользователю: «Я могу продолжить работу
#    по этому делу», «Я могу составить для вас исковое заявление… Напишите,
#    если вам требуется шаблон…», «Что именно мы делаем на следующем шаге?»
#    В постановлении это лишний текст, а в резолюции — целый пункт «4.».
#
# Чистка нужна на уровне РАЗБОРА (текст документа), а не только в промте:
# промт ИИ выполняет не всегда, а бланк печатается из его ответа.

#: Ссылка на приложенный файл: «[cite: 2]», «[cite: 2, 3]», «[cite:2-4]».
#: Скобка необязательна: сервис иногда отдаёт «cite: 2» без неё.
_CITE_MARK = re.compile(
    r"[ \t]*[\[(]?\s*(?<![A-Za-zА-Яа-яЁё])cite\s*:\s*\d{1,3}"
    r"(?:\s*[,;–-]\s*\d{1,3})*\s*[\])]?",
    re.IGNORECASE,
)

#: Строки интерфейса сервиса, которые приезжают вместе с ответом (v54).
#: Выгрузка: «Ваш файл», «·», «Доступно только вам», «Page 18», «Показать все».
_CHAT_UI_LINE = re.compile(
    r"^(?:"
    r"ваш файл|доступно только вам|показать все|показать больше|скрыть|"
    r"страница \d+|page \d+(?: of \d+)?|"
    r"\d+ файл(?:а|ов)?|"
    r"ии может ошибаться\.?\s*проверяйте его ответы\.?|"
    r"проверяйте (?:его )?ответы\.?|"
    r"·"
    r")$",
    re.IGNORECASE,
)

#: Начало служебной части чата: всё, что после этой строки, документом не
#: является. Режем по строке ЦЕЛИКОМ, чтобы «===КОНЕЦ ОТВЕТА===» сработал в
#: любом написании («КОНЕЦ ОТВЕТА», «===КОНЕЦ ОТВЕТА ===»). Если маркер стоит
#: последней строкой без закрывающих «===» — тоже конец ответа.
_ANSWER_END_LINE = re.compile(
    r"^[\s=*`\-—]*КОНЕЦ\s*ОТВЕТА[\s=*`\-—]*$",
    re.IGNORECASE,
)

#: Предложения помощи и вопросы к пользователю (v54). В документе их нет:
#: «они засоряют ответ» (замечание к выгрузке). Ловим по началу предложения.
_CHAT_OFFER = re.compile(
    r"(?:я\s+могу\s+(?:продолжить|составить|подготовить|сформировать|"
    r"предложить|помочь|разработать|написать|предоставить)"
    r"|могу\s+(?:продолжить|составить|подготовить|сформировать|предложить|"
    r"помочь|разработать|написать)"
    r"|напишите,?\s+если\s+(?:вам\s+)?(?:требуется|нужн|понадоб)"
    r"|если\s+(?:вам\s+)?(?:требуется|нужн|понадоб)\w*[^.!?]{0,60}"
    r"(?:шаблон|консультаци|документ|помощ)"
    r"|что\s+(?:именно\s+)?(?:мы|нам)\s+(?:делаем|делать|сделать)\s+"
    r"(?:на\s+следующем|дальше|теперь)"
    r"|какой\s+документ\s+(?:мы\s+)?(?:сформируем|составим|подготовим)"
    r"|дайте\s+знать|сообщите,?\s+если|обращайтесь)",
    re.IGNORECASE,
)

#: Обрывки предложения-предложения помощи, которые остаются, если резать по
#: глаголу: «…инциденту. Напишите, если вам требуется шаблон документа или
#: дополнительная консультация по статьям законов.»
_CHAT_OFFER_TAIL = re.compile(
    r"^(?:дополнительн\w+\s+консультаци\w*|консультаци\w+\s+по\s+статьям"
    r"[^.!?]*|по\s+статьям\s+закон\w+[^.!?]*|шаблон\w*\s+документ\w*[^.!?]*)",
    re.IGNORECASE,
)

#: Строка интерфейса сервиса, приехавшая в текст вместе с ответом: «Ваш файл
#: · Доступно только вам», «Page 18», «Показать все», «Перейти к предыдущему
#: запросу». Такая строка может стоять ПОСРЕДИ абзаца — тогда она вырезается
#: из строки, а не выбрасывает её целиком.
_UI_INSIDE = re.compile(
    r"(?:ваш\s+файл\s*[·.]?\s*(?:доступно\s+только\s+вам)?"
    r"|доступно\s+только\s+вам"
    r"|\bpage\s+\d+(?:\s+of\s+\d+)?\b"
    r"|показать\s+все"
    r"|перейти\s+к\s+(?:предыдущему\s+запросу|основному\s+контенту)"
    r"|ии\s+может\s+ошибаться\.?\s*проверяйте\s+его\s+ответы\.?)",
    re.IGNORECASE,
)


def strip_ui_noise_inside(text: str) -> str:
    """Вырезает из строки служебные обороты интерфейса (v54)."""
    raw = str(text or "")
    if not raw.strip():
        return raw
    cleaned = _UI_INSIDE.sub(" ", raw)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r"\s+([.,;:])", r"\1", cleaned)
    return cleaned.strip()


#: Служебные обороты, которые ИИ берёт из интерфейса: «Установлено, что LSPD
#: удо не видел (ID-Card, удостоверение № 25013, 150066.» — это ответ на вопрос
#: «видели ли удо», а не факт дела.
_PLACEHOLDER_SENTENCE = re.compile(
    r"(?:удо\s+не\s+видел|не\s+видел\w*\s+удо|удостоверени\w+\s+не\s+предъяв\w*)",
    re.IGNORECASE,
)


def strip_citations(text: str) -> str:
    """Убирает из текста ссылки сервиса «[cite: 2]» (v54)."""
    raw = str(text or "")
    if "cite" not in raw.lower():
        return raw
    cleaned = _CITE_MARK.sub("", raw)
    # После вырезания остаются «двойные» пробелы и пробел перед точкой.
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r"\s+([.,;:!?])", r"\1", cleaned)
    cleaned = re.sub(r"\(\s*\)", "", cleaned)
    return cleaned


def has_citations(text: str) -> bool:
    """В тексте есть ссылки сервиса «[cite: N]»."""
    return bool(_CITE_MARK.search(str(text or "")))


def cut_chat_tail(text: str) -> str:
    """Отрезает всё, что приехало в чат после «===КОНЕЦ ОТВЕТА===» (v54).

    Выгрузка AG-1: после маркера окончания ответа в тот же текст попал
    интерфейс сервиса — «ИИ может ошибаться. Проверяйте его ответы.», «Ваш
    файл · Доступно только вам», «Page 18», «Показать все». Этот хвост
    попадал в «УСТАНОВИЛ» и печатался в PNG отдельным абзацем.

    Если маркера нет, из текста всё равно выбрасываются отдельные строки
    интерфейса (`_CHAT_UI_LINE`): они не являются содержанием документа.
    """
    raw = str(text or "")
    if not raw.strip():
        return raw
    kept: list = []
    for line in raw.splitlines():
        if _ANSWER_END_LINE.match(line.strip()):
            break                     # конец ответа — дальше только чат
        kept.append(line)
    body = "\n".join(kept)
    if not body.strip():
        body = raw
    lines = [line for line in body.splitlines()
             if not _CHAT_UI_LINE.match(line.strip())]
    return "\n".join(lines)


def strip_chat_offers(text: str) -> str:
    """Убирает из текста предложения помощи и вопросы к пользователю (v54).

    Замечание по выгрузке: в пункт 4 «ПОСТАНОВИЛ» попал ответ ИИ на реплику
    пользователя — «Jonathan Raine Я могу составить для вас исковое заявление
    в суд или официальное обращение по данному инциденту. Напишите, если вам
    требуется шаблон документа или дополнительная консультация по статьям
    законов.» Это не решение прокурора, а реплика чата.

    Режем по предложениям: остаются только те, где нет оборота помощи.
    """
    raw = str(text or "")
    if not raw.strip():
        return raw
    out: list = []
    for line in raw.splitlines():
        if not line.strip():
            out.append(line)
            continue
        kept = []
        # Оборот интерфейса («ИИ может ошибаться. Проверяйте его ответы.»)
        # может занимать целое предложение — убираем его ДО деления на фразы.
        line = _UI_INSIDE.sub(" ", line)
        for sentence in re.split(r"(?<=[.!?…])\s+", line.strip()):
            body = sentence.strip()
            if not body:
                continue
            if _CHAT_OFFER.search(body):
                continue
            if kept and _CHAT_OFFER_TAIL.match(body):
                continue
            kept.append(body)
        if kept:
            out.append(" ".join(kept))
    return "\n".join(out)


def strip_placeholder_sentences(text: str) -> str:
    """Убирает «Установлено, что … удо не видел …» — ответ на анкету (v54).

    Выгрузка AG-2: «Установлено, что LSPD удо не видел (ID-Card,
    удостоверение № 25013, 150066.» — в «УСТАНОВИЛ» это оборванный пересказ
    ответа заявителя на вопрос «видели ли удостоверение», а не факт дела.
    """
    raw = str(text or "")
    if not raw.strip():
        return raw
    out: list = []
    for line in raw.splitlines():
        if not line.strip():
            out.append(line)
            continue
        kept = [s for s in re.split(r"(?<=[.!?…])\s+", line.strip())
                if s.strip() and not _PLACEHOLDER_SENTENCE.search(s)]
        if kept:
            out.append(" ".join(kept))
    return "\n".join(out)


#: Внутренний заголовок самого документа, попавший в текст (v54).
#: Выгрузка IAD: в «Обстоятельства» приехал кусок бланка —
#: «ПОСТАНОВЛЕНИЕ INTERNAL AFFAIRS DIVISION» и «УСТАНОВИЛ:», а ниже снова
#: пошёл текст по существу. В PNG «Обстоятельства» обрывались, и внутренний
#: блок печатался отдельной строкой посреди абзаца.
_INNER_DOC_HEADER = re.compile(
    # «ПОСТАНОВЛЕНИЕ INTERNAL AFFAIRS DIVISION» — название подразделения
    # капсом, без номера: это шапка, а не маркер начала документа.
    r"^постановлени\w*\s+[a-zа-яё][a-zа-яё\s\-]{3,}$"
    r"|^(?:установил|постановил|определил|решил|обстоятельства|"
    r"постановляющая часть|резолютивная часть)\s*:?\s*$",
    re.IGNORECASE,
)


def strip_inner_headings(text: str) -> str:
    """Убирает из текста внутренние заголовки бланка (v54).

    «ПОСТАНОВЛЕНИЕ INTERNAL AFFAIRS DIVISION» и «УСТАНОВИЛ:» — это шапка и
    рубрика того самого документа, который печатается. В значении поля
    («Обстоятельства») они не нужны: строка «УСТАНОВИЛ:» посреди абзаца
    выглядит как обрыв документа.
    """
    raw = str(text or "")
    if not raw.strip():
        return raw
    kept = [line for line in raw.splitlines()
            if not _INNER_DOC_HEADER.match(line.strip())]
    return "\n".join(kept)


#: Строка-рубрика «УСТАНОВИЛ:» внутри значения поля.
_INNER_USTANOVIL_LINE = re.compile(r"^\s*установил\s*:?\s*$", re.IGNORECASE)


def strip_raw_before_ustanovil(text: str) -> str:
    """Оставляет только официальный текст после рубрики «УСТАНОВИЛ:» (v54).

    Выгрузка IAD: в «Обстоятельства» попали и сырая фраза заявителя
    («Данный сотрудник открыл огонь на поражение по своим сотрудникам без
    причины»), и следом сам раздел документа («10 ноября 2026 года в
    отношении сотрудника … было инициировано дисциплинарное производство…»).
    В бланке это два почти одинаковых абзаца подряд, а сырая фраза ещё и с
    разговорным «без причины».

    Если после рубрики идёт содержательный текст — он и есть обстоятельства.
    """
    raw = str(text or "")
    if not raw.strip():
        return raw
    lines = raw.splitlines()
    for index, line in enumerate(lines):
        if _INNER_USTANOVIL_LINE.match(line):
            tail = "\n".join(lines[index + 1:]).strip()
            if len(tail.split()) > 15:      # это полноценный абзац, а не обрывок
                return tail
    return raw


def clean_document_text(text: str) -> str:
    """Полная чистка текста документа от «части чата» (v54).

    Один вход для всех полей: ссылки сервиса, хвост после конца ответа,
    предложения помощи, заглушки анкеты. Промт это тоже запрещает, но промт
    ИИ выполняет не всегда, а бланк печатается из его ответа.
    """
    result = str(text or "")
    if not result.strip():
        return result
    result = cut_chat_tail(result)
    result = strip_citations(result)
    result = strip_chat_offers(result)
    result = strip_placeholder_sentences(result)
    result = strip_ui_noise_inside(result)
    result = re.sub(r"[ \t]{2,}", " ", result)
    return result.strip()


def leaked_chat_text(doc) -> str:
    """Возвращает служебную строку чата, попавшую в текст документа (v37)."""
    for label, value in (("Обстоятельства", doc.get("situation")),
                         ("Постановляющая часть", " ".join(getattr(doc, "points", []) or [])),
                         ("Нормативное основание", doc.get("legal_basis")),
                         ("Дополнительно", doc.get("extra"))):
        for line in str(value or "").splitlines():
            if is_chat_instruction(line):
                return f"{label}: «{line.strip()[:120]}…»"
    return ""


def check_ooc(doc: "Postanovlenie") -> list:
    """Замечания «в документе внеигровая лексика» (v36)."""
    issues: list = []
    for label, value in (("Обстоятельства", doc.get("situation")),
                         ("Постановляющая часть", " ".join(doc.points or [])),
                         ("Нормативное основание", doc.get("legal_basis")),
                         ("Дополнительно", doc.get("extra"))):
        found = ooc_terms(value)
        if found:
            issues.append(
                f"{label}: внеигровые термины ({', '.join(found)}) — в официальном "
                "документе их быть не должно. Замените на правовые формулировки: "
                "«в отсутствие законных и фактических оснований», «при отсутствии "
                "надлежащих правовых оснований».")
    return issues


def check_document(doc: "Postanovlenie", regulation=None,
                   department_key: str = "") -> list:
    """Проверяет постановление. Возвращает список замечаний.

    Каждое замечание — готовый текст для человека. Пустой список = замечаний
    нет. Именно эти замечания сохраняются в `Проверка.txt` и показываются
    в клиенте, чтобы документ не уходил с юридической ошибкой.

    Проверяется то, что реально нашлось в присланном анализе:
    * вилка взысканий из устава (п. 4.1 и перечни «[ … ]» у пунктов);
    * смешение процессуальных и материальных норм;
    * ограничения по должности (п. 4.4 — понижение только Шериф/заместители/
      Ассистент Шерифа);
    * «чёрный список» — только по п. 4.5 (3 строгих выговора или
      несдача переаттестации);
    * пункты устава, которые не удалось найти в базе.

    v78: проверка знает ведомство (`department_key`, а если он пуст —
    `doc.department`). Замечания, которые ссылаются на КОНКРЕТНЫЕ пункты
    Устава LSCSD (4.1, 4.4, 4.5, 8.6), для других ведомств не печатаются:
    нумерация пунктов у каждого устава своя, а источник нормы — слой 3 файла
    базы, который клиент не разбирает (решение пользователя: «Удали
    data/reestr, устав есть в .pdf файле как для LSPD так и для LSCSD»).
    Общие проверки (процессуальные нормы, заглушка вместо пункта, служебный
    текст чата, внеигровая лексика) остаются для всех ведомств.
    """
    issues: list = []
    profile = department_profile(department_key
                                 or getattr(doc, "department", "") or "")
    lscsd = profile.key == DEPARTMENT_LSCSD
    basis = doc.get("legal_basis")
    clause = doc.get("violation_clause")

    # 1. Вилка наказаний по уставу.
    allowed = allowed_penalties_for(clause, regulation)
    penalty = normalize_penalty(doc.get("penalty")) or doc.get("penalty")
    if allowed and penalty and penalty not in allowed:
        issues.append(
            f"Взыскание «{penalty}» не предусмотрено за указанные пункты. "
            f"Устав допускает: {', '.join(allowed)}.")

    # 2. Процессуальные нормы не обосновывают дисциплинарное взыскание.
    procedural = procedural_parts(basis)
    if procedural:
        issues.append(
            "Процессуальный кодекс не может быть основанием дисциплинарного "
            "взыскания — он регулирует порядок, а не составы проступков. "
            "Уберите из основания: " + "; ".join(procedural) + ".")

    # 3. Ограничения по должности (п. 4.4 устава).
    #    v78: правило сформулировано по Уставу LSCSD (Шериф, его заместители,
    #    Ассистент Шерифа) — у других ведомств свои полномочия и свои пункты,
    #    поэтому для них проверка не печатается.
    rank = (doc.get("author_rank") or "").lower()
    if lscsd and penalty in ("понижение", "увольнение") and rank:
        for limited, words in _RANK_LIMITS:
            if penalty == limited and not any(word in rank for word in words):
                issues.append(
                    f"«{penalty.capitalize()}» по п. 4.4 устава назначают только "
                    "Шериф, его заместители и Ассистент Шерифа. Укажите это "
                    "в документе или выберите взыскание в рамках полномочий.")

    # 4. Чёрный список — только по п. 4.5 (пункт Устава LSCSD, v78).
    black_list = "черн" in (str(doc.get("penalty")) + str(doc.get("extra"))).lower()
    if lscsd and black_list and not re.search(r"\b4\.5\b", str(basis) + str(clause)):
        issues.append(
            "Занесение в чёрный список устав предусматривает только по п. 4.5 "
            "(3 строгих выговора или несдача переаттестации). Укажите это "
            "основание или уберите чёрный список.")

    # 5. Взыскание с «дополнительными» словами, которых нет в уставе (v37).
    #    В выгрузке было «устный выговор с занесением в личное дело» — устав
    #    такого вида взыскания не знает (п. 4.1), есть только устный выговор.
    #    v78: само правило общее (промт 1.45, п. 14 — не добавлять к названию
    #    взыскания слов, которых нет в уставе), а пункт устава называется
    #    только для LSCSD.
    extra_penalty = re.search(r"с\s+занесением\s+в\s+личное\s+дело",
                              " ".join([str(doc.get("penalty"))]
                                       + list(doc.decision_points())).lower())
    if extra_penalty:
        if lscsd:
            issues.append(
                "Взыскание указано с добавлением «с занесением в личное дело», "
                "а устав (п. 4.1) такого вида не предусматривает: есть только "
                "устный выговор и строгий выговор. Оставьте формулировку устава.")
        else:
            issues.append(
                "Взыскание указано с добавлением «с занесением в личное дело». "
                f"«{profile.charter}» знает только те виды взысканий, которые "
                "названы в нём дословно, — оставьте формулировку устава "
                "(точный пункт назовёт ИИ по приложенной базе).")

    # 6. Пункт устава — заглушка вместо номера.
    if clause and is_vague_clause(clause):
        issues.append(
            "Нарушенный пункт устава не указан («по обстоятельствам, указанным "
            "в заявке»). Постановление должно ссылаться на конкретный пункт "
            "главы VIII — иначе взыскание назначено без состава проступка.")

    # 7. Кодекс этики — это п. 8.6 устава, а не отдельный акт.
    #    v78: для LSCSD пункт назван дословно (он проверен по уставу), для
    #    других ведомств — только суть: нормы этики живут в уставе ведомства,
    #    а точный пункт берётся из приложенной базы.
    if "этическ" in basis.lower():
        if lscsd:
            if not re.search(r"\b8\.6\b", str(clause)):
                issues.append(
                    "Кодекс этики и служебного поведения — это пункт 8.6 Устава "
                    "LSCSD. Ссылку «Этический кодекс штата» замените на «пункт "
                    "8.6 Устава Los Santos County Sheriff Department».")
        elif not re.search(r"\bэтик", str(clause), re.IGNORECASE):
            issues.append(
                "Кодекс этики и служебного поведения — не отдельный акт, а "
                f"часть устава ведомства («{profile.charter}»). Ссылку "
                "«Этический кодекс штата» замените пунктом этого устава: "
                "точный пункт назовёт ИИ по приложенной базе.")

    # 8. Служебный текст чата попал в документ (v37).
    leaked = leaked_chat_text(doc)
    if leaked:
        issues.append(
            "В текст документа попала служебная инструкция из чата: " + leaked +
            " Её нужно удалить — в постановлении должен быть только текст решения.")

    # 9. Внеигровая лексика (IC/OOC) — промт 1.19 п. 19.
    issues.extend(check_ooc(doc))

    # 10. Пункты устава, которые не найдены в базе.
    if regulation is not None and clause:
        for number in _clause_numbers(clause):
            found = any(str(text).strip().startswith(number)
                        for text in getattr(regulation, "articles", {}).values())
            if not found:
                issues.append(f"Пункт {number} в уставе не найден — проверьте номер.")

    return issues


# --------------------------------------------------------------------------- #
#  История сформированных постановлений
# --------------------------------------------------------------------------- #

#: Виды постановлений в истории (v41). Раньше и IAD, и Прокурор писали в одну
#: папку `postanovleniya/`, из-за чего:
#: * список истории перемешивался — в форме IAD показывались постановления
#:   Прокурора, а «Загрузить в форму» падал (документ собирался моделью IAD);
#: * нумерация была общей: создав IAD-постановление, прокурор получал номер
#:   «вторым», хотя нумерация у ведомств своя (AG-1, LSCSD-IAD-1).
HISTORY_KIND_IAD = "iad"
HISTORY_KIND_GOV = "gov"
#: v78: у LSPD своя папка истории — `postanovleniya/history/iad_lspd/`. Номера,
#: список в окне и папки выдач у ведомств независимые (решение пользователя
#: `fully_separate`), поэтому и записи лежат раздельно.
HISTORY_KIND_IAD_LSPD = "iad_lspd"


class DocumentHistory:
    """История постановлений: JSON-файлы в папке `postanovleniya`.

    Требование задачи: «вызвать старое заполнение шаблона и внести правки».
    Поэтому каждая запись — полный снимок полей, а не только имя файла.

    v41: у каждого вида постановлений СВОЯ папка и СВОЙ загрузчик:
    `postanovleniya/history/iad/*.json` и `postanovleniya/history/gov/*.json`.
    Старые записи из корня папки подхватываются только теми формами, чей
    загрузчик может их разобрать.

    v78: у окна «Постановление IAD» два ведомства, и у каждого своя история
    (`department="LSCSD"` / `"LSPD"`): свой список в окне, свой счётчик
    номеров, свои папки выдач. Записи прежних версий ведомства не имеют и
    считаются LSCSD — история пользователя после обновления не теряется.
    """

    #: Вид истории по умолчанию. Подкласс перекрывает через `KIND` (v41).
    KIND = HISTORY_KIND_IAD

    def __init__(self, folder: Path, kind: str = "", department: str = ""):
        # `kind` экземпляра не должен перебивать KIND подкласса: иначе
        # GovHistory писал бы в папку IAD (ошибка ловилась тестами v41).
        # v78: ведомство задаёт свою папку истории, если вид не назван явно.
        self.department = department_profile(department).key if department else ""
        self.kind = kind or (history_kind_for(self.department)
                             if self.department else type(self).KIND)
        root = Path(folder)
        # Новые записи — в подпапке вида; корень читаем только как «старые».
        self.legacy_folder = root
        self.folder = root / "history" / self.kind
        self.folder.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------ загрузчик

    def _parse(self, data: dict):
        """Собирает документ из снимка истории. Переопределяется в v41."""
        return Postanovlenie.from_dict(data)

    #: Поля, которые пишет только модель Прокурора (v41). Запись с ними —
    #: постановление Прокурора, форме IAD она не показывается.
    GOV_ONLY_KEYS = ("doc_stage", "prosecutor_facts", "appeal_raw",
                     "prosecutor_rank", "appeal_subject")

    def _belongs(self, data: dict) -> bool:
        """Запись относится к этому виду истории (v41).

        История IAD принимает всё, кроме постановлений Прокурора: они лежат в
        своей папке, но старые записи могли остаться в корне. Без этой
        проверки форма IAD собирала бы из них документ IAD.
        """
        if not isinstance(data, dict):
            return False
        # Признак только по полям: номер «AG-1» может стоять и в бланке IAD
        # (так бывало в тестах и старых выгрузках), поля «вида решения» —
        # только у Прокурора.
        if any(key in data for key in self.GOV_ONLY_KEYS):
            return False
        return self._department_matches(data)

    def _department_matches(self, data: dict) -> bool:
        """Запись того же ведомства, что и эта история (v78).

        У окна «Постановление IAD» два ведомства с независимыми номерами и
        папками, поэтому список LSPD не показывает постановления LSCSD и
        наоборот. Запись без ключа ведомства (снимки v41–v77) считается
        LSCSD — прежняя история остаётся видимой тому ведомству, к которому
        она и относилась.
        """
        if not self.department:
            return True
        return department_profile(data.get("department") or "").key == self.department

    def _path(self, stamp: float, folder: Path | None = None) -> Path:
        name = datetime.fromtimestamp(stamp).strftime("%Y%m%d-%H%M%S")
        path = Path(folder or self.folder) / f"{name}.json"
        n = 1
        while path.exists():
            path = self.folder / f"{name}-{n}.json"
            n += 1
        return path

    #: v51: папка «черновиков» истории. Снимок формы, сделанный по кнопке
    #: «Сформировать» ДО ответа ИИ, живёт здесь. Как только приходит ответ,
    #: запись переезжает в обычную историю и черновик исчезает — в списке
    #: остаётся ровно одна строка на документ.
    DRAFT_FOLDER = "_draft"

    def save(self, doc: Postanovlenie, draft: bool = False) -> Path:
        """Пишет снимок документа в историю (v51: с черновиками).

        Замечание пользователя (п.4): «Во вкладке „История“, „Постановление
        Обращение №“ записи дублируются — всегда 2 одинаковые». Причина: на
        один этап историю писали ДВАЖДЫ — форма по «Сформировать» (вид решения
        ещё «Определит ИИ …») и разбор ответа ИИ (`main.py`). Ключ дедупликации
        в `items()` — весь снимок, а `created_at` переписывается заново, поэтому
        два файла никогда не совпадали и обе строки показывались.

        Теперь снимок формы пишется как ЧЕРНОВИК (`draft=True`), а `items()`
        его не показывает. Ответ ИИ вызывает `replace()`, который черновик
        удаляет.
        """
        folder = self.drafts_folder if draft else self.folder
        folder.mkdir(parents=True, exist_ok=True)
        path = self._path(doc.created_at or time.time(), folder)
        path.write_text(
            json.dumps(doc.history_payload(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return path

    @property
    def drafts_folder(self) -> Path:
        """Папка черновиков истории (v51)."""
        return self.folder / self.DRAFT_FOLDER

    def replace(self, doc: Postanovlenie) -> Path:
        """Ответ ИИ заменил черновик этой заявки — одна запись (v51, п.4).

        Удаляем ВСЕ черновики вида (их не должно быть больше одного, но битый
        прошлый прогон мог оставить несколько) и пишем единственный снимок в
        обычную историю.
        """
        self.clear_drafts()
        return self.save(doc)

    def clear_drafts(self) -> int:
        """Убирает черновики истории. Возвращает число удалённых файлов."""
        removed = 0
        try:
            paths = sorted(self.drafts_folder.glob("*.json"))
        except Exception:
            return 0
        for path in paths:
            try:
                path.unlink()
                removed += 1
            except Exception:
                diag_event("history.draft_delete_failed", path=str(path))
        if removed:
            diag_event("history.drafts_cleared", count=removed)
        return removed

    def items(self) -> list:
        """Свежие записи первыми: [(path, dump, документ)].

        v41: читаются своя папка вида и (для совместимости) старый корень.
        Одна и та же запись не показывается дважды: если снимок лежит и в
        старом корне, и в подпапке вида (или сохранён дважды без изменений),
        остаётся один — самый свежий файл.
        """
        seen: dict = {}
        order: list = []
        candidates = []
        for path in sorted(self.folder.glob("*.json")):
            # v51: черновики («Сформировать» без ответа ИИ) в списке не видны —
            # иначе на каждый этап было две одинаковые строки (п.4).
            if path.parent == self.drafts_folder:
                continue
            candidates.append(path)
        for path in sorted(self.legacy_folder.glob("*.json")):
            # Корень остаётся «старым» хранилищем: подхватываем только то,
            # что этот вид истории умеет разобрать.
            candidates.append(path)
        for path in candidates:
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if not isinstance(data, dict) or not self._belongs(data):
                continue
            try:
                doc = self._parse(data)
            except Exception:
                continue
            if doc is None:
                continue
            # v51 (замечание п.4): ключ — ДОКУМЕНТ, а не путь к файлу.
            # Раньше в ключ входило имя файла и `created_at`, который
            # переписывался при каждом сохранении, поэтому один и тот же
            # документ, записанный дважды, давал две одинаковые строки.
            # Теперь сравнивается содержимое без служебного времени, а из
            # совпавших файлов остаётся самый свежий.
            key = self._record_key(data, doc)
            old_path = seen.get(key)
            if old_path is not None:
                try:
                    if old_path.stat().st_mtime >= path.stat().st_mtime:
                        continue
                    order = [(k, p, d, o) for k, p, d, o in order if k != key]
                except Exception:
                    continue
            seen[key] = path
            order.append((key, path, data, doc))
        return [(path, data, doc) for _key, path, data, doc in order]

    @staticmethod
    def _record_key(data: dict, doc) -> str:
        """Подпись записи истории: документ без служебного времени (v51)."""
        payload = {k: v for k, v in (data or {}).items()
                   if k not in ("created_at", "human_created")}
        try:
            body = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        except Exception:
            body = str(payload)
        return body

    def labels(self) -> list:
        """Подписи записей истории: «дата · номер · нарушитель» (v41).

        v51 (замечание п.4) закрыт на уровне записей: на один документ в
        истории остаётся ОДНА строка (`save(draft=True)` в форме и `replace()`
        по ответу ИИ), поэтому «две одинаковые строки» больше не появляются.
        Формат подписи прежний — по нему пользователь и искал записи.
        """
        labels = []
        for _path, data, doc in self.items():
            created = _clean(data.get("human_created")) or "—"
            num = doc.get("doc_number") or "без номера"
            who = doc.get("subject_name") or "—"
            labels.append(f"{created} · {num} · {who}")
        return labels

    def used_numbers(self) -> list:
        """Номера этого вида постановлений (v41).

        Замечание: «создаю постановление для IAD, и если делаю постановление
        Прокурора следующим, то номер уже второй». Проверка идёт по своим
        номерам: у Прокурора AG-1…, у IAD LSCSD-IAD-1…, они не пересекаются.
        """
        # Повторы допустимы (две редакции одного документа): `auto_number`
        # берёт максимум, поэтому важен только состав своих номеров.
        numbers = []
        for _p, _d, doc in self.items():
            number = doc.get("doc_number")
            if number:
                numbers.append(number)
        return numbers

    def load_index(self, index: int):
        items = self.items()
        if 0 <= index < len(items):
            return items[index][2]
        return None

    # ------------------------------------------------------------ удаление (v38)
    #
    # Замечание: «в «История» добавь возможность удалять «Постановления»».
    # Удаляем ИМЕННО запись истории (json-снимок полей). Папку документа
    # (<номер>/ с PNG и текстами) не трогаем — там готовый бланк, который
    # пользователь мог уже отправить; в диалоге это прямо сказано.

    def path_at(self, index: int) -> Path | None:
        items = self.items()
        if 0 <= index < len(items):
            return items[index][0]
        return None

    def label_at(self, index: int) -> str:
        labels = self.labels()
        if 0 <= index < len(labels):
            return labels[index]
        return ""

    def delete_index(self, index: int) -> bool:
        """Удаляет запись истории по индексу в списке (свежие первыми)."""
        path = self.path_at(index)
        if path is None:
            return False
        try:
            path.unlink()
        except Exception:
            diag_event("history.delete_failed", path=str(path))
            return False
        diag_event("history.deleted", path=str(path))
        return True

    def delete_all(self) -> int:
        """Очищает историю целиком. Возвращает число удалённых записей."""
        removed = 0
        for path in sorted(self.folder.glob("*.json")):
            try:
                path.unlink()
                removed += 1
            except Exception:
                diag_event("history.delete_failed", path=str(path))
        diag_event("history.cleared", removed=removed)
        return removed


# --------------------------------------------------------------------------- #
#  Правила ведомства: подстановка реквизитов и проверка по Уставу
# --------------------------------------------------------------------------- #

class Regulation:
    """Правила конкретного ведомства (пока IAD/LSCSD, дальше — универсально).

    Читает выгруженный JSON законодательной базы (data/reestr/*.json) и умеет
    подставить реквизиты вроде «пункт 19) части 1 статьи а» и проверить,
    что такой пункт в уставе действительно есть.
    """

    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else None
        self.title = ""
        self.sections: list = []
        self.articles: dict = {}
        if self.path and self.path.exists():
            self._load(self.path)

    def _load(self, path: Path) -> None:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return
        self.title = _clean(data.get("title"))
        self.sections = data.get("sections") or []
        for section in self.sections:
            text = _clean(section.get("text"))
            n = section.get("n")
            if text:
                self.articles[str(n)] = text

    def clause_text(self, clause: str, act_words: str = "") -> str:
        """Ищет пункт устава по строке вида «19) части 1 статьи а».

        Возвращает точный фрагмент текста устава, если он найден, иначе "".
        Нужно для того, чтобы в постановлении была дословная норма, а не
        пересказ ИИ.
        """
        needle = _clean(clause)
        if not needle:
            return ""

        # Формат LSCSD: пункт устава — «3.1», «4.1», «10.6». Ищем дословно по
        # началу текста раздела: в уставе нет деления на статьи и части,
        # поэтому прежний шаблон «пункт 19) части 1 статьи а» тут не работает.
        dotted = re.search(r"\b(\d{1,2}\.\d{1,2})\b", needle)
        if dotted:
            number = dotted.group(1)
            for text in self.articles.values():
                if text.strip().startswith(number):
                    return text[:600]
            return ""

        item = re.search(r"(\d+)\s*\)", needle)
        article = re.search(r"статьи?\s*([0-9A-Za-zА-Яа-я]+)", needle, re.IGNORECASE)
        if not item and not article:
            return ""
        want_item = item.group(1) if item else ""
        want_article = article.group(1).lower() if article else ""
        for text in self.articles.values():
            low = text.lower()
            if want_item and f"{want_item})" not in low:
                continue
            if want_article and f"статья {want_article}" not in low and f"статьи {want_article}" not in low:
                continue
            return text[:600]
        return ""

    def penalties(self) -> list:
        """Перечень взысканий из гл. IV (п. 4.1) устава, если он есть."""
        for text in self.articles.values():
            low = text.lower()
            if "4.1" in text and "взыскан" in low:
                inside = text.split(":", 1)[-1]
                inside = re.sub(r"нажмите.*", " ", inside, flags=re.IGNORECASE)
                inside = inside.replace("\n", " ")
                parts = re.split(r"[/,;]|\sи\s", inside)
                clean = []
                for part in parts:
                    item = _clean(part).strip(". \"'")
                    item = re.sub(r"^(цитата|перечень)[:\s]*", "", item, flags=re.IGNORECASE)
                    if item and len(item) < 40 and item.lower() not in {c.lower() for c in clean}:
                        clean.append(item)
                if clean:
                    return clean
        return list(PENALTIES)


def default_regulation_path(base_dir: Path) -> Path | None:
    """Путь к локальному снимку устава, если пользователь его положил (v78).

    В продукте папки `data/reestr` больше НЕТ: решение пользователя — «Удали
    data/reestr, устав есть в .pdf файле как для LSPD так и для LSCSD». Уставы
    ведомств лежат в слое 3 файла базы (`основной источник комплекта` → `ЗБ.pdf`), который
    прикладывается к каждой заявке, а норму по нему называет ИИ. Клиент базу не
    разбирает (решение v74), поэтому функция обычно возвращает `None`, и окно
    IAD работает без локальной копии устава: подсказка у поля пункта становится
    нейтральной, а проверка пунктов по уставу не выполняется.

    Возврат пути возможен только тогда, когда пользователь САМ положил JSON
    устава в `data/reestr/` — прежний порядок чтения сохранён, чтобы чужая
    копия устава не пропадала зря.
    """
    folder = Path(base_dir) / "reestr"
    if not folder.is_dir():
        return None
    for path in sorted(folder.glob("*.json")):
        return path
    return None
