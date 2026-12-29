"""ogp_stages.py — три этапа обращения и цепочки-варианты этапа 2 (v62).

Замечание пользователя (v62): «Цепочка этапов» должна полностью заменить
старую вкладку «Постановление»; этапов три, кнопка одна и она называет
текущий узел («Этап 1» → «Этап 2.1» → «Этап 2.2» → «Этап 3»), а .png
печатает отдельная кнопка «Сформировать» у каждого этапа/подэтапа.

Согласованное ТЗ (ответы пользователя на вопросы перед разработкой):

1. **Этап 1** — ровно три состояния: принятие / отказ / переадресация.
   Отказ и переадресация для нас равны: обращение ушло, дело закрыто,
   этапы 2 и 3 не наступают.
2. **Этап 2** наступает только при принятии. ИИ присылает **минимум три
   цепочки** (варианта порядка постановлений), у каждой свой прогресс; активна
   одна, переключаться можно в любой момент, прогресс других не стирается.
   Внутри цепочки подэтапы 2.1, 2.2, … идут строго по порядку.
3. **Этап 3** — без подэтапов: ИИ по смыслу обращения, ответа этапа 1 и всех
   пройденных подэтапов САМ выбирает вид завершения (суд, завершение
   производства, санкция, прекращение). Прокурор может поправить и
   пересобрать.
4. У каждого узла два поля: **поле 1** — что ввёл прокурор (правится), **поле
   2** — ответ ИИ (только чтение). Если поле 1 изменилось после ответа, поле 2
   помечается «устарело» и дальше по цепочке идти нельзя.
5. У каждого узла своя кнопка «Сформировать» и индикатор «PNG сформирован».

Модуль не зависит от Qt: раскладку, подписи кнопок и состояние цепочки
проверяют обычные тесты.
"""

from __future__ import annotations

import re

#: v64: разбор служебных блоков ответа ИИ (проверка обращения, цепочки,
#: рекомендации) живёт в модуле данных прокуратуры; цикла нет — он
#: `ogp_stages` не импортирует.
import postanovlenie_prokuror_data as gdata
import ogp_chain
#: v82 (пункт 6 «Обратная связь.docx»): подписи кнопок и метки раундов
#: читаются в нумерации РЕЖИМА — у постановления прокурора нет этапа
#: обращения, поэтому его цепочка по существу показывается как «Этап 1.N».
#: Цикла нет: `gov_modes` не импортирует ничего из пакетов правительства.
import ai_request      # v83: имя вложения заявки по режиму
import gov_modes as modes
import gov_steps as steps

# --------------------------------------------------------------------------- #
#  Этапы
# --------------------------------------------------------------------------- #

ETAP_1 = 1
ETAP_2 = 2
ETAP_3 = 3

#: Сколько вариантов цепочки ИИ присылает на этапе 1.
#: v66 (решение пользователя): не «минимум три», а объективный минимум — один
#: вариант тоже ответ. Верхняя граница поднята с 5 до 8, чтобы «3-4 и далее»
#: не обрезалось, а буквы A…H покрывали любой разумный ответ.
MIN_CHAINS = 1
MAX_CHAINS = 8
MAX_STEPS = 12

#: Состояния этапа 1 (v62: три, а не пять).
STATE_ACCEPT = ogp_chain.OUTCOME_ACCEPT       # «accept»
STATE_REFUSE = ogp_chain.OUTCOME_REFUSE       # «refuse»
STATE_REDIRECT = ogp_chain.OUTCOME_REDIRECT   # «redirect»

#: Порядок кнопок этапа 1 в форме.
STAGE1_STATES: tuple = (STATE_ACCEPT, STATE_REFUSE, STATE_REDIRECT)

STAGE1_LABELS: dict = {
    STATE_ACCEPT: "принятие",
    STATE_REFUSE: "отказ",
    STATE_REDIRECT: "переадресация",
}

#: Короткое пояснение к каждому состоянию этапа 1.
STAGE1_HINTS: dict = {
    STATE_ACCEPT: "обращение по форме и нашего ведомства — открывается этап 2",
    # v74: «статьи 16 Регламента» в базе от 30.11.2026 нет — основания отказа
    # описаны частями 7–8 статьи 8 Закона об ОГП и пунктом 1 главы III
    # Регламента подачи обращений. Номеров в подсказке нет: реквизиты называет
    # ИИ, прочитав приложенный файл базы.
    STATE_REFUSE: "основание отказа по Закону об ОГП и Регламенту с номером "
                  "нормы — дело закрыто",
    STATE_REDIRECT: "вопрос чужого органа — обращение ушло, дело закрыто",
}

#: Состояния, которые закрывают дело для нас.
CLOSING_STATES: tuple = (STATE_REFUSE, STATE_REDIRECT)


def stage1_label(state: str) -> str:
    "Подпись состояния этапа 1."
    return STAGE1_LABELS.get(state, "решение")


def stage1_closes(state: str) -> bool:
    "Закрывает ли это состояние дело для нас (этапы 2 и 3 не наступают)."
    return str(state or "") in CLOSING_STATES


def stage1_from_outcome(outcome: str) -> str:
    """Старый пятиисходный ответ ИИ (v60–v61) → три состояния v62.

    «Недостатки» и «прекращение» из прежней блок-схемы для нас означают, что
    обращение не пошло в работу: недостатки — заявитель не устранил форму,
    прекращение — обращение отозвано. Оба сводятся к отказу, чтобы старые
    дела открывались в новой форме без потери решения.
    """
    outcome = str(outcome or "")
    if outcome == ogp_chain.OUTCOME_ACCEPT:
        return STATE_ACCEPT
    if outcome == ogp_chain.OUTCOME_REDIRECT:
        return STATE_REDIRECT
    if outcome in (ogp_chain.OUTCOME_REFUSE, ogp_chain.OUTCOME_DEFECTS,
                   ogp_chain.OUTCOME_STOP):
        return STATE_REFUSE
    return ""


# --------------------------------------------------------------------------- #
#  Цепочки этапа 2
# --------------------------------------------------------------------------- #

CHAIN_START = "===ЦЕПОЧКИ ЭТАПА 2==="
CHAIN_END = "===КОНЕЦ ЦЕПОЧЕК==="
#: v92 (пункты 10 и 21 «Обратная связь.docx» выгрузки «Постановление_92.7z»:
#: «ИИ задает те же самые вопросы»): заголовок раздела с уже полученными
#: ответами прокурора вынесен константой, чтобы заявка раунда называла его
#: ДОСЛОВНО тем же именем, которым раздел печатается в заявке и в памяти дела
#: (`clarify_summary`). Правило «вопросы прошлых раундов не повторяй» ссылается
#: на раздел по имени — если имена разойдутся, ИИ правило не найдёт.
CLARIFY_SUMMARY_HEAD = "УТОЧНЕНИЯ ШАГОВ (вопрос — ответ прокурора)"
#: v63: те же маркеры без «===» и в любом регистре. ИИ часто отвечает
#: «ЦЕПОЧКИ ЭТАПА 2» отдельной строкой, а клиент искал строку с «===».
#: v67 (выгрузка «Постановлени_67.7z», сеанс 20261128-224545-10052-7831a5):
#: ИИ ответил «ЦЕПОЧКА ЭТАПА 2» (единственное число, без «===») и
#: «КОНЕЦ ЦЕПОЧКИ ЭТАПА 2» — блок не разобрался, `work_chains=[]`, этап 2 не
#: открылся. Поэтому маркер ищем ПО СТРОКЕ ЦЕЛИКОМ и в обоих числах, плюс
#: заголовок «ВАРИАНТЫ ЦЕПОЧКИ ЭТАПА 2». Привязка к строке обязательна:
#: прежний поиск находил «ЦЕПОЧКИ ЭТАПА 2» ВНУТРИ строки «КОНЕЦ ЦЕПОЧКИ
#: ЭТАПА 2», `chains_present()` сообщал «блок есть», а телом блока становился
#: текст ПОСЛЕ него — рекомендации (в журнале `gov.intake.incomplete chains=0`).
_CHAIN_START_SOFT = re.compile(
    r"^[=*_\s]*(?:ВАРИАНТЫ?\s+)?ЦЕПОЧК[ИИА]\s+ЭТАПА\s*2[=*_\s]*$",
    re.I | re.M)
_CHAIN_END_SOFT = re.compile(
    r"^[=*_\s]*КОНЕЦ\s+(?:ЦЕПОЧЕК|ЦЕПОЧК[ИА](?:\s+ЭТАПА\s*2)?|ВАРИАНТОВ)"
    r"[=*_\s]*$", re.I | re.M)

#: Мягкий маркер конца блока проверки обращения (v67): «КОНЕЦ ПРОВЕРКИ»
#: отдельной строкой, с «===» или без.
_INTAKE_END_LINE = re.compile(r"^[=*_\s]*КОНЕЦ\s+ПРОВЕРКИ[=*_\s]*$",
                              re.I | re.M)

#: Заголовок блока рекомендаций отдельной строкой (v67): «РЕКОМЕНДАЦИИ»,
#: «===РЕКОМЕНДАЦИИ===», «РЕКОМЕНДАЦИИ ПРОКУРОРУ». Граница нужна, когда ИИ не
#: поставил маркер конца цепочек: иначе пункты рекомендаций становились шагами.
_RECO_HEAD_LINE = re.compile(
    r"^[=*_\s]*РЕКОМЕНДАЦИИ(?:\s+ПРОКУРОРУ)?[=*_\s:]*$", re.I | re.M)

#: Сколько шагов нужно, чтобы собрать цепочку без маркеров вариантов (v67).
MIN_LOOSE_STEPS = 2


def _plain_markers(text: str) -> str:
    """Убирает markdown-обёртки вокруг маркеров цепочек (v63).

    ИИ иногда отвечает «**ЦЕПОЧКА A: …**» или «### ЦЕПОЧКИ ЭТАПА 2» — тогда
    `_CHAIN_LINE` не срабатывал, и цепочек в форме не появлялось.
    """
    lines = []
    for line in str(text or "").splitlines():
        stripped = line.strip()
        stripped = re.sub(r"^#{1,6}\s*", "", stripped)
        stripped = stripped.replace("**", "").replace("__", "").strip()
        lines.append(stripped)
    return "\n".join(lines)
#: Маркер одной цепочки внутри блока: «===ЦЕПОЧКА A: название===».
#: v67: ИИ пишет и «ВАРИАНТ A — Полная проверка с истребованием материалов…»
#: (выгрузка «Постановлени_67.7z»), поэтому принимаем оба слова, разделители
#: «:», «.», «-», «—», «–» и кавычки вокруг буквы. Буква не должна сливаться
#: со словом: «ВАРИАНТЫ ЦЕПОЧКИ ЭТАПА 2» — заголовок блока, а не вариант
#: (иначе появлялся бы фантомный вариант «Ы»).
_CHAIN_LINE = re.compile(
    r"^\s*=*\s*(?:ЦЕПОЧКА|ВАРИАНТ|ПУТЬ)(?![А-ЯЁа-яё])\s*[«\"\']?\s*"
    r"([A-ZА-ЯЁ0-9]{1,2})\s*[»\"\']?\s*(?:[:.\-—–]\s*(.*?))?\s*=*\s*$",
    re.I)
#: Строка шага: «1. О вызове …», «Шаг 2 — …», а также (v63) шаг БЕЗ номера —
#: «Об истребовании информации — запросить …». Выгрузка `Постановление.7z`:
#: ИИ прислал три цепочки без маркеров и без номеров шагов, и клиент не видел
#: ни одной цепочки, хотя блок с ними был в ответе.
_STEP_LINE = re.compile(r"^\s*(?:шаг\s*)?(\d{1,2})\s*(?:[.)]|[-—–])\s*(.+)$", re.I)
_STEP_NO_NUMBER = re.compile(
    r"^\s*(?:О|Об)\s+[А-ЯЁA-Zа-яёa-z][^—–]{4,90}\s[—–-]\s*(.+)$")
#: Plain-text extraction from the browser can drop HTML ordered-list numbers.
#: Inside a clearly delimited chain, accept full document-action lines even
#: when the chat's plain-text export drops ordered-list numbers. Covers both
#: infinitive forms ("Вынести постановление о …", "Составить обвинительное …")
#: and the AI's nominal forms ("Вынесение постановления о …",
#: "Составление обвинительного заключения"). Outside the block, the stricter
#: loose-chain rules remain unchanged.
_STEP_UNNUMBERED_DOCUMENT = re.compile(
    r"^\s*(?:(?:Вынести|Вынесение)\s+постановлен(?:ие|ия)\s+"
    r"(?:о|об|по|для|на)\b|"
    r"(?:Постановление\s+(?:о|об|по|для|на)\b)|"
    r"(?:(?:Составить|Сформировать)\s+(?:итоговое|обвинительное)\b|"
    r"(?:Составление|Формирование)\s+(?:итогового|обвинительного)\b|"
    r"(?:Составление|Формирование)\s+(?:постановления|заключения|дела)\b))",
    re.IGNORECASE)
#: v89 (выгрузка «Постановление_89.7z», решение пользователя
#: `inside_block_loose`): ИИ прислал шаги цепочки БЕЗ номеров и не с предлога
#: «О/Об», а полным названием постановления — «Постановление о принятии
#: обращения к собственному производству — принятие обращения к рассмотрению —
#: ЗАЧЕМ: официальное начало прокурорской проверки по факту жалобы». Строгий
#: разбор не принял ни одной строки: `split_chains` вернул ноль вариантов, в
#: журнал ушло `gov.intake.incomplete chains=0`, дело сохранилось с
#: `work_chains=[]` — и цепочка шагов не открылась вовсе (пункт 2 «Обратная
#: связь.docx»: «логика „Рассмотреть Обращение“ … не дает цепочку»).
#: Внутри блока цепочек строка с тире принимается шагом: заголовок варианта
#: (`_CHAIN_LINE`), «ЗАЧЕМ:» (`_WHY_LINE`) и «НАЗВАНИЕ:» (`_TITLE_LINE`)
#: отсеяны ДО этой проверки, а комментарии внутри блока заявка запрещает.
#: Вне блока (`_loose_chains`, маркеров вариантов нет) правило прежнее —
#: строгое: там рядом текст проверки обращения и рекомендаций, и терпимость
#: приняла бы их строки за шаги.
_STEP_LOOSE = re.compile(
    r"^\s*([А-ЯЁA-Zа-яёa-z0-9«][^—–\n]{5,150}?)\s[—–-]\s*(.+)$")
#: Маркер списка, который ИИ ставит перед шагом («- Постановление о …»).
_STEP_BULLET = re.compile(r"^[-*•·]\s*")
#: Минимальная длина названия шага, принятого без номера (v63, v89).
MIN_LOOSE_TITLE = 6
_TITLE_LINE = re.compile(r"^\s*(?:НАЗВАНИЕ|ПОДХОД|СУТЬ)\s*:\s*(.+)$", re.I)
_WHY_LINE = re.compile(r"^\s*(?:ЗАЧЕМ|ПОЧЕМУ|ВЫГОДА)\s*:\s*(.+)$", re.I)


def chain_letters(count: int = MIN_CHAINS) -> list:
    """Буквы вариантов цепочки: A, B, C …"""
    base = "ABCDEFGH"
    return list(base[:max(1, min(int(count or MIN_CHAINS), MAX_CHAINS))])


def _chains_body(body: str) -> str:
    """Граница тела блока цепочек: маркер конца или начало рекомендаций (v67).

    ИИ не всегда печатает «===КОНЕЦ ЦЕПОЧЕК===» (в выгрузке
    «Постановлени_67.7z» было «КОНЕЦ ЦЕПОЧКИ ЭТАПА 2»), а без границы в блок
    попадали пункты рекомендаций: «Обратить особое внимание на статус …»
    распознавалось как шаг последней цепочки.
    """
    text = str(body or "")
    cut = len(text)
    for regex in (_CHAIN_END_SOFT, _RECO_HEAD_LINE):
        found = regex.search(text)
        if found is not None:
            cut = min(cut, found.start())
    return text[:cut]


def _step_from_line(stripped: str, next_n: int,
                    in_block: bool = False) -> dict | None:
    """Шаг цепочки из одной строки (v63: с номером и без номера).

    «1. О вызове на допрос — …», «Шаг 2 — …», «Об истребовании информации — …».
    `next_n` — номер по порядку для строки без номера (`_renumber` всё равно
    перенумерует шаги внутри цепочки).

    `in_block` (v89, решение `inside_block_loose`) — строка прочитана МЕЖДУ
    маркерами варианта цепочки: тогда шагом считается и строка без номера с
    любым названием («Постановление о вызове на допрос — вызов сотрудника —
    ЗАЧЕМ: …»), а не только начинающаяся с «О»/«Об».
    """
    step = _STEP_LINE.match(stripped)
    if step:
        title, activity, why = steps.split_step_body(step.group(2))
        title = modes.clean_document_title(title)
        return {
            "n": int(step.group(1)),
            "kind": ogp_chain.step_kind_from_text(title) or
                    ogp_chain.step_kind_from_text(why),
            "title": title,
            "activity": activity,
            "why": why,
        }
    if _STEP_NO_NUMBER.match(stripped):
        # Название оставляем как у ИИ («Об истребовании видеофиксации»):
        # именно оно печатается в подписи подэтапа и в имени PNG.
        title, activity, why = steps.split_step_body(stripped)
        title = modes.clean_document_title(title)
        if len(title) >= 6:
            return {
                "n": next_n,
                "kind": ogp_chain.step_kind_from_text(title) or
                        ogp_chain.step_kind_from_text(why),
                "title": title,
                "activity": activity,
                "why": why,
            }
    if in_block:
        # v89 (`inside_block_loose`): внутри блока варианта шагом считается
        # любая строка с тире, у которой название не короче порога.
        body = _STEP_BULLET.sub("", stripped)
        if _STEP_LOOSE.match(body):
            title, activity, why = steps.split_step_body(body)
            title = modes.clean_document_title(title)
            if len(title) >= MIN_LOOSE_TITLE:
                return {
                    "n": next_n,
                    "kind": ogp_chain.step_kind_from_text(title) or
                            ogp_chain.step_kind_from_text(why),
                    "title": title,
                    "activity": activity,
                    "why": why,
                }
        # The app's browser plain-text view can omit the visible numbering of
        # an ordered list while retaining each full document action as its own
        # line. Normalize only these unnumbered document lines to the same
        # numbered parser used above; do not loosen parsing outside a chain.
        if _STEP_UNNUMBERED_DOCUMENT.match(body):
            return _step_from_line(f"{next_n}. {body}", next_n)
    return None


def _loose_chains(raw: str) -> list:
    """Один вариант «A» из строк шагов, когда маркеров вариантов нет (v67).

    Решение пользователя по выгрузке «Постановлени_67.7z» (`single_chain`):
    этап 2 не должен блокироваться навсегда, если ИИ прислал шаги без
    заголовков вариантов. Смотрим только ту часть ответа, которая идёт ПОСЛЕ
    блока проверки обращения и ДО блока рекомендаций: в самой проверке тоже
    бывают списки («Что проверить:»), а рекомендации — не шаги.
    """
    body = str(raw or "")
    start = _INTAKE_END_LINE.search(body)
    if start is not None:
        body = body[start.end():]
    end = _RECO_HEAD_LINE.search(body)
    if end is not None:
        body = body[:end.start()]
    steps: list = []
    for line in body.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        step = _step_from_line(stripped, len(steps) + 1)
        if step is not None:
            steps.append(step)
    if len(steps) < MIN_LOOSE_STEPS:
        return []
    return _renumber([{
        "letter": "A",
        "title": "порядок от ИИ",
        "why": "",
        "steps": steps,
    }])


def split_chains(text: str) -> list:
    """Разбирает блок «===ЦЕПОЧКИ ЭТАПА 2===» на варианты.

    Возвращает список ``{letter, title, why, steps:[{n, kind, title, why}]}``.
    Если блока нет, но есть старый одиночный план (``===ПЛАН ЭТАПА 2===``),
    он превращается в единственный вариант «A» — старые ответы ИИ и старые
    дела продолжают работать.
    """
    raw = str(text or "")
    # v63: ИИ не всегда ставит «===» вокруг маркеров и не всегда нумерует
    # шаги. Убираем разметку и разбираем блок по «мягкому» заголовку.
    raw = _plain_markers(raw)
    start_rx = _CHAIN_START_SOFT.search(raw)
    chains: list = []
    if start_rx is not None:
        body = _chains_body(raw[start_rx.end():])
        current = None
        for line in body.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            marker = _CHAIN_LINE.match(stripped)
            if marker:
                current = {
                    "letter": marker.group(1).upper()[:1],
                    "title": (marker.group(2) or "").strip(" .:—-"),
                    "why": "",
                    "steps": [],
                }
                chains.append(current)
                continue
            if current is None:
                continue
            title_line = _TITLE_LINE.match(stripped)
            if title_line:
                current["title"] = title_line.group(1).strip(" .")
                continue
            why_line = _WHY_LINE.match(stripped)
            if why_line:
                current["why"] = why_line.group(1).strip(" .")
                continue
            step = _step_from_line(stripped, len(current["steps"]) + 1,
                                   in_block=True)
            if step is not None:
                current["steps"].append(step)
    for chain in chains:
        chain["steps"].sort(key=lambda item: item["n"])
    chains = [chain for chain in chains if chain["steps"]]
    if chains:
        return _renumber(chains)
    single = ogp_chain.parse_plan(raw)
    if single:
        return [{
            "letter": "A",
            "title": "порядок от ИИ",
            "why": "",
            "steps": [{"n": step.get("n"), "kind": step.get("kind", ""),
                       "title": step.get("title", ""),
                       "why": step.get("why", "")} for step in single],
        }]
    # v67 (`single_chain`): маркеров нет вовсе, но шаги в ответе есть.
    return _loose_chains(raw)


def _split_step_body(body: str) -> tuple:
    """Название шага и пояснение «зачем» (прежняя пара).

    v88 (решение `ai_named_steps`): строка плана ИИ несёт ещё и ВИД
    ДЕЯТЕЛЬНОСТИ — целиком её разбирает `gov_steps.split_step_body` (он же
    `ogp_chain.split_step_body`), а здесь остаётся прежняя пара для вызовов,
    которым вид деятельности не нужен.
    """
    title, _activity, why = steps.split_step_body(body)
    return title, why


def _renumber(chains: list) -> list:
    "Подэтапы нумеруются подряд 1..N внутри каждой цепочки."
    for chain in chains:
        chain["steps"] = [
            dict(step, n=index)
            for index, step in enumerate(chain["steps"], start=1)
        ][:MAX_STEPS]
    return chains[:MAX_CHAINS]


def chains_present(text: str) -> bool:
    """Есть ли в ответе блок вариантов цепочки (v62, v63 — без «===», v67 — по строке).

    v67: маркер ищется ПО СТРОКЕ ЦЕЛИКОМ. Прежний поиск находил «ЦЕПОЧКИ
    ЭТАПА 2» внутри строки «КОНЕЦ ЦЕПОЧКИ ЭТАПА 2» и сообщал, что блок
    цепочек есть, когда разбор давал ноль вариантов.
    """
    raw = _plain_markers(str(text or ""))
    if CHAIN_START in raw or _CHAIN_START_SOFT.search(raw):
        return True
    if ogp_chain.plan_present(raw):
        return True
    return any(_CHAIN_LINE.match(line.strip()) for line in raw.splitlines())


#: Маркеры блока рекомендаций прокурору (промт 1.34, п.8.1.3). Блок служебный:
#: в постановление он не идёт, а показывается прокурору подсказкой в «Цепочке
#: этапов» (решение пользователя по выгрузке `этап-1 — принятие.7z`).
_RECO_START_SOFT = re.compile(r"=*\s*РЕКОМЕНДАЦИИ\s*=*", re.I)
_RECO_END_SOFT = re.compile(r"=*\s*КОНЕЦ\s+РЕКОМЕНДАЦИЙ\s*=*", re.I)


def split_recommendations(text: str) -> list:
    """Пункты блока «РЕКОМЕНДАЦИИ» из ответа этапа 1 (v64).

    Возвращает список строк ``{n, text}`` — что сделать прокурору до первого
    постановления этапа 2, на что посмотреть в доказательствах и чем дело
    скорее всего закончится. Пустой список, если блока нет.
    """
    raw = _plain_markers(str(text or ""))
    start = _RECO_START_SOFT.search(raw)
    if start is None:
        return []
    body = raw[start.end():]
    end = _RECO_END_SOFT.search(body)
    if end is not None:
        body = body[:end.start()]
    rows: list = []
    for line in body.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        step = _STEP_LINE.match(stripped)
        if step:
            rows.append({"n": len(rows) + 1, "text": step.group(2).strip(" .")})
            continue
        bullet = re.match(r"^\s*(?:[-*•]|\d{1,2}[.)])\s*(.+)$", stripped)
        rows.append({"n": len(rows) + 1,
                     "text": (bullet.group(1) if bullet else stripped).strip(" .")})
    return rows[:MAX_STEPS]


def answer_for_context(case, kind) -> str:
    """Ответ узла, который можно показать ИИ как память дела (v64).

    В узле «1» лежит служебный ответ этапа 1: блок проверки, варианты цепочки
    и рекомендации. Цепочки заявка печатает отдельно (`chain_progress`), а
    рекомендации — подсказка прокурору, ИИ они не нужны. Поэтому от этапа 1 в
    контекст идёт только блок «ПРОВЕРКА ОБРАЩЕНИЯ … КОНЕЦ ПРОВЕРКИ».
    """
    answer = str(case.work_node(kind).get("answer", "") or "").strip()
    if not answer:
        return ""
    if str(kind) == "1":
        start = gdata._INTAKE_BLOCK_START.search(answer)
        if start is not None:
            body = answer[start.start():]
            end = gdata._INTAKE_BLOCK_END.search(body)
            if end is not None:
                body = body[:end.end()]
            return body.strip()
    # v86 (п.1 обратной связи, решение `same_number_names`): один номер
    # сотрудника разными названиями второй раз не печатаем — строка
    # «Удостоверение: 1000» убирается, если «В отношении: … (ID-карта № 1000)»
    # уже назвала его выше. Память дела остаётся дословной во всём остальном.
    return gdata.drop_repeated_id_label_lines(
        gdata.strip_service_blocks(answer)).strip()


# --------------------------------------------------------------------------- #
#  Подписи узлов и кнопок
# --------------------------------------------------------------------------- #

def step_label(letter: str, number: int) -> str:
    """Метка подэтапа этапа 2: «2.1».

    Буква варианта цепочки в подпись кнопки не входит: пользователь просил
    ровно «Этап 2.1», «Этап 2.2», а вариант виден в «Цепочке этапов».
    """
    return f"2.{int(number)}"


#: v70 (решение пользователя `close_and_dedupe`): подпись главной кнопки после
#: выполнения этапа 3. Пользователь: «после выполнения этапа 3 кнопка „Этап 3“
#: может становиться „Закрыть обращение“». Отдельная кнопка «Закрыть
#: обращение» внизу формы при этом убрана — действие одно, и живёт оно на
#: главной кнопке.
# v87 (`close_after_dossier`, решение пользователя `plain_close`): по
# окончанию дела главная кнопка называется одним словом «Закрыть» в обоих
# режимах — прежде «Закрыть обращение» / «Закрыть постановление».
CLOSE_CAPTION = "Закрыть"

#: v83 (пункт 5 «Дополнение.txt», решение пользователя `decree_wording`):
#: в постановлении прокурора обращения нет — закрывают дело режима
#: («Постановление №1»). Основание то же, что у решения v82 `decree_titles`:
#: «данная тема самостоятельна». Константа `CLOSE_CAPTION` не меняется: её
#: сверяют пины v63/v70/v76 по рассмотрению обращения, а надпись выбирает
#: `close_caption(case)`.
CLOSE_CAPTION_DECREE = "Закрыть"


def close_caption(case) -> str:
    """Надпись закрытия дела: «Закрыть обращение» / «Закрыть постановление»."""
    return (CLOSE_CAPTION_DECREE if modes.is_decree(getattr(case, "mode", ""))
            else CLOSE_CAPTION)

#: v76 (решение пользователя `stage4_manual`): «Дело» — ЧЕТВЁРТЫЙ этап.
#: Пользователь: «сделать „Дело“ 4-м этапом с кнопкой „Закрыть обращение“ на
#: нём, а кнопку, появляющуюся по завершении 3-го этапа, назвать „Дело“».
#: Основание — выгрузка «Постановление_76.7z»: заявка «Дела» уходила фоном
#: сразу после этапа 3 (16:05:06) и была затёрта заявкой уточнения этапа 3
#: (16:05:10), а обращение закрылось в 16:06:14 без дела. Свой этап и своя
#: кнопка убирают гонку: прокурор сам решает, когда слать «Дело».
DOSSIER_CAPTION = "Дело"


def stage3_done(case) -> bool:
    """Этап 3 выполнен: итоговое постановление собрано (v70).

    Признак — узел «3» отмечен выполненным (`done`) либо его документ собран
    (`auto_document == "done"`). До документа этапа 3 главная кнопка
    остаётся «Этап 3»: закрывать обращение вместо вынесения итога было бы
    подменой порядка (один этап — одна заявка — один ответ).
    """
    getter = getattr(case, "work_node", None)
    if not callable(getter):
        return False
    try:
        node = getter("3") or {}
    except Exception:
        return False
    if not isinstance(node, dict):
        return False
    if bool(node.get("done")):
        return True
    return str(node.get("auto_document") or "") == "done"


def stage1_done(case) -> bool:
    """Постановление этапа 1 напечатано (узел «1» собран) — v76.

    Нужно для исходов «Отказано» и «Переадресовано»: этапов 2 и 3 при них не
    бывает, итоговое дело не собирается вовсе, поэтому главная кнопка зовёт
    «Закрыть обращение» сразу после документа этапа 1 (решение пользователя
    `button_after_stage1`). Признак тот же, что у `stage3_done`.
    """
    getter = getattr(case, "work_node", None)
    if not callable(getter):
        return False
    try:
        node = getter("1") or {}
    except Exception:
        return False
    if not isinstance(node, dict):
        return False
    if bool(node.get("done")):
        return True
    return str(node.get("auto_document") or "") == "done"


def dossier_printed(case) -> bool:
    """Итоговое дело напечатано: PNG собран и страница HTML лежит рядом (v76).

    Обёртка над `case.dossier_printed()`: у дел прежних выпусков и у тестовых
    заглушек метода может не быть — тогда дело считается ненапечатанным, и
    главная кнопка зовёт «Дело» (а не закрывает обращение).
    """
    getter = getattr(case, "dossier_printed", None)
    if not callable(getter):
        return False
    try:
        return bool(getter())
    except Exception:
        return False


def dossier_step(case) -> bool:
    """Главный шаг — итоговое «Дело» после всех постановлений по существу.

    В режиме рассмотрения обращения последним документом остаётся узел «3».
    В постановлении прокурора отдельного узла «3» нет: его цепочка состоит из
    узлов «2.N», и готовность итогового шага определяется `case.dossier_due()`.
    v94: прежняя проверка `stage3_done()` искала несуществующий узел «3»,
    поэтому клик по последнему шагу попадал в уточнение «Дела», адаптировал
    цепочку и не отправлял заявку HTML.
    """
    if modes.is_decree(getattr(case, "mode", "")):
        getter = getattr(case, "dossier_due", None)
        try:
            return bool(callable(getter) and getter()
                        and not dossier_printed(case))
        except Exception:
            return False
    return stage3_done(case) and not dossier_printed(case)


def close_blocked(case) -> str:
    """Почему обращение нельзя закрыть (v76, решение пользователя `warn_block`).

    Пользователь: «пока дело не сформировано не закрывать обращение».
    Исключение одно (решение `always_except_refuse`) — итоги этапа 1
    «Отказано» и «Переадресовано»: при них этапов 2 и 3 не бывает, итоговое
    дело не собирается вовсе, и такое обращение закрывается сразу после
    постановления этапа 1. Возвращает текст причины; пустая строка означает,
    что закрывать можно.
    """
    state = stage1_from_outcome(str(getattr(case, "outcome", "") or ""))
    if state and stage1_closes(state):
        return ""
    if dossier_printed(case):
        return ""
    # v83 (`decree_node_gate`): в постановлении прокурора этапа 3 нет, поэтому
    # прежняя причина «этап 3 не пройден» была недостижимой правдой и запирала
    # закрытие дела навсегда. Здесь закрытие разрешено, когда итоговое дело
    # напечатано либо ИИ сказал, что оно не нужно (v80 `ai_decides`: строка
    # «ИТОГОВОЕ ДЕЛО: не нужно» в ответе последнего постановления).
    if modes.is_decree(getattr(case, "mode", "")):
        if dossier_skipped(case):
            return ""
        # v87.1, v88 (`flat_chain`): «Дело» — ПОСЛЕДНИЙ шаг цепочки, а не
        # «четвёртый этап»: в плоской нумерации его номер считает `gov_steps`.
        return "итоговое дело не собрано (последний шаг «Дело»)"
    if not stage3_done(case):
        return ("предпоследний шаг (завершение обращения) не пройден — "
                "итоговое дело не собрано")
    return "итоговое дело не собрано (последний шаг «Дело»)"


def node_caption(case) -> str:
    """Подпись главной кнопки: «Шаг 1» / «Шаг 2» / «Шаг 5 — Завершение обращения».

    v88 (решение `flat_chain`): кнопка одна и называется по активному ШАГУ
    плоской цепочки — «Этап 1», «Этап 2.1», «Этап 3» больше не печатаются.
    Прежнее требование пользователя («кнопка … это по сути одна и та же,
    меняется её название и привязка») сохранено: меняется название и привязка
    к шагу.
    """
    if not str(getattr(case, "appeal_raw", "") or "").strip():
        return first_caption(case)
    # v82 (пункт 6 «Обратная связь.docx», решение `decree_flow`): у режима
    # постановления прокурора этапа обращения нет — решения о приёме и поля
    # `outcome` у дела не бывает. Прежняя ветка «нет состояния → Этап 1»
    # держала кнопку на «Этап 1» навсегда: в выгрузке
    # «Тестирование Постановление Прокурора» цепочка получена
    # (`gov.gap.chains count=2`), «Уточнение» отвечено, а подпись не менялась
    # и дальше не происходило ничего. Здесь режим считает шаги по цепочке.
    if modes.is_decree(getattr(case, "mode", "")):
        return decree_caption(case)
    state = str(getattr(case, "outcome", "") or "")
    if not state:
        return first_caption(case)
    if stage1_closes(state):
        # v76 (решение пользователя `button_after_stage1`): отказ и
        # переадресация закрывают обращение — этапов 2 и 3 не бывает, «Дело»
        # не собирается. Как только постановление этапа 1 напечатано, главная
        # кнопка закрывает обращение (раньше она оставалась «Этап 1» и была
        # выключена, то есть закрыть такое обращение было нечем).
        if stage1_done(case):
            return CLOSE_CAPTION
        return first_caption(case)
    if not _plan(case):
        # v66: обращение принято, а вариантов цепочки нет. Повторный запрос
        # цепочки — это заявка первого шага, поэтому подпись остаётся «Шаг 1».
        return first_caption(case)
    number = int(case.next_work_step() or 0)
    if number:
        active_step = next((step for step in _plan(case)
                            if int(step.get("n") or 0) == number), {})
        if str(active_step.get("kind", "")) == "as":
            return f"{steps.caption_by_case(case, f'2.{number}')} — Ордер AS"
        return steps.caption_by_case(case, f"2.{number}")
    # Все шаги цепочки пройдены — предпоследний шаг (завершение обращения).
    if stage3_done(case):
        # v76 (решения пользователя `stage4_manual` и `warn_block`): итог
        # вынесен — главная кнопка зовёт ЧЕТВЁРТЫЙ этап «Дело», и только после
        # напечатанного дела (PNG + страница HTML) она закрывает обращение.
        # В v70–v75 здесь сразу было «Закрыть обращение», а «Дело» уходило
        # фоном: в выгрузке «Постановление_76.7z» его затёрла заявка уточнения
        # этапа 3, и обращение закрылось без дела.
        if not dossier_printed(case):
            return dossier_caption(case)
        # v70 (решение пользователя `close_and_dedupe`): итог вынесен —
        # главная кнопка закрывает обращение.
        return CLOSE_CAPTION
    return steps.row_label(case, "3") or steps.caption_by_case(case, "3")


def first_caption(case) -> str:
    """Подпись первого шага плоской цепочки (v88, решение `flat_chain`).

    В рассмотрении обращения первый шаг — решение по обращению (принятие,
    отказ или переадресация), поэтому кнопка называется «Шаг 1». В
    постановлении прокурора первый шаг (v89, решение пользователя
    `row_numbered`) — описание ситуации: цепочку и её шаги называет ИИ
    (решение `ai_names_first_step_decree`), а до получения цепочки кнопка
    зовётся по своему узлу — «Описание ситуации» (`CHAIN_CAPTION`).
    """
    if modes.is_decree(getattr(case, "mode", "")):
        return CHAIN_CAPTION
    return steps.caption_of(1)


#: v88 (`ai_names_first_step_decree`): подпись кнопки до получения цепочки в
#: постановлении прокурора — клиент обязательный первый шаг цепочки не
#: подставляет. v89 (решение пользователя `first_button_caption`): кнопка
#: называется по узлу — «Описание ситуации», как в рассмотрении обращения она
#: называется по своему узлу («Шаг 1»). Слово «цепочка» из подписи ушло:
#: цепочка появляется после ответа ИИ, а не по нажатию.
CHAIN_CAPTION = steps.SITUATION_WORD


def dossier_caption(case) -> str:
    """Подпись последнего шага: «Шаг 6 — Дело» (решение `ai_decides_final_step`)."""
    label = steps.row_label(case, steps.DOSSIER_KIND)
    return label or DOSSIER_CAPTION


def decree_caption(case) -> str:
    """Подпись главной кнопки режима постановления прокурора (v82, v88).

    v88 (решение `flat_chain`): «Шаг 1», «Шаг 2»… по шагам цепочки — внутри
    дела это узлы «2.1», «2.2», а плоский номер считает `gov_steps`. После
    последнего шага — «Дело» (решение `ai_decides_final_step`), а когда дело
    напечатано — закрытие. Пока цепочки нет, кнопка зовёт «Цепочка шагов»:
    первый шаг и его название определяет ИИ по описанию ситуации.
    """
    if not _plan(case):
        return CHAIN_CAPTION
    number = int(case.next_work_step() or 0)
    if number:
        active_step = next((step for step in _plan(case)
                            if int(step.get("n") or 0) == number), {})
        if str(active_step.get("kind", "")) == "as":
            return f"{steps.caption_by_case(case, f'2.{number}')} — Ордер AS"
        return steps.caption_by_case(case, f"2.{number}")
    try:
        due = bool(case.dossier_due())
    except Exception:
        due = False
    return dossier_caption(case) if due else close_caption(case)


def shown_clarify_label(case, label) -> str:
    """Метка раунда уточнения в нумерации окна: «2.1-2» → «2-2» (v88).

    Хранение не меняется: внутри дела раунд по-прежнему привязан к служебному
    узлу «2.1», а прокурор видит сквозной номер шага. Правило одно на все места
    печати (решение v87.1 `one_round_label`, перенесено на плоскую нумерацию
    решением v88 `one_round_before_and_after`).
    """
    return steps.shown_round_label(label, getattr(case, "mode", ""),
                                   steps.plan_size(case))


def save_caption(stage) -> str:
    """Подпись формирования: «Сформировать постановление для Шага 2» (v88).

    Аргумент — подпись шага («Шаг 2») либо служебный узел прежних вызовов
    («1», «2.1», «3»): для узла без размера цепочки печатается плоский номер
    там, где он вычислим, и слово шага иначе.
    """
    kind = str(stage or "").strip()
    if kind.startswith(steps.STEP_WORD):
        tail = kind[len(steps.STEP_WORD):].strip()
        return f"Сформировать постановление для {steps.STEP_WORD_GENITIVE} {tail}"
    if kind.startswith(steps.SITUATION_WORD):
        return f"Сформировать постановление для {kind.lower()}"
    if kind == "1":
        return f"Сформировать постановление для {steps.caption_genitive_of(1)}"
    if kind == "3":
        return "Сформировать постановление для шага завершения обращения"
    if kind.startswith("2."):
        index = steps.number(modes.MODE_REVIEW, kind, 0)
        return f"Сформировать постановление для " \
            f"{steps.caption_genitive_of(index)}"
    return f"Сформировать постановление для {kind}" if kind else ""


def save_caption_for(case, kind) -> str:
    """Подпись формирования по делу: «Сформировать постановление для Шага 2»."""
    index = steps.number_by_case(case, kind)
    if index:
        return f"Сформировать постановление для " \
            f"{steps.caption_genitive_of(index)}"
    return save_caption(kind)


def save_ready(stage) -> bool:
    """Можно ли печатать постановление по этому узлу (нужен ответ ИИ)."""
    return bool(str(stage or "").strip(" ."))


# --------------------------------------------------------------------------- #
#  Узел цепочки: индексы вида «1», «2.1», «3»
# --------------------------------------------------------------------------- #

def preferred_plan_selection(selected_kind, available_kinds, active_kind) -> str:
    """Keep a valid user-selected plan row across a view refresh.

    The active workflow node may advance after a document is rebuilt. That
    must not steal the visible selection from the row the prosecutor chose.
    If a chain change removed the row, select the new active node instead.
    """
    selected = str(selected_kind or "").strip()
    available = {str(kind or "").strip() for kind in (available_kinds or [])}
    if selected and selected in available:
        return selected
    active = str(active_kind or "").strip()
    return active if active in available else ""


def selected_document_node(selected_kind, fallback_step=0) -> str:
    """Return the selected plan row's node, falling back to the active step.

    Flat-chain display indices are not the same as the ``2.N`` plan index.
    Prefer the selected row's canonical node so the «Сформировать» action
    cannot drift to a different document when saved UI state is stale.
    """
    selected = str(selected_kind or "").strip()
    if re.fullmatch(r"2\.\d{1,2}", selected):
        return selected
    try:
        number = int(fallback_step or 0)
    except (TypeError, ValueError):
        number = 0
    return f"2.{number}" if number > 0 else ""


def parse_node(kind) -> dict:
    """«2.3» → {etap: 2, letter: '', step: 3}; «3» → {etap: 3, step: 0}."""
    text = str(kind or "").strip().strip("эт. ").replace(",", ".")
    match = re.match(r"^([123])(?:\.(\d{1,2}))?$", text)
    if not match:
        return {"etap": 0, "letter": "", "step": 0}
    etap = int(match.group(1))
    step = int(match.group(2) or 0)
    if etap != ETAP_2:
        step = 0
    return {"etap": etap, "letter": "", "step": step}


def node_folder(base: str, kind) -> str:
    """Имя подпапки узла: «эт.1», «эт.2.3», «эт.3» (v62).

    ``base`` — папка обращения; к ней добавляется подпапка узла и, если у
    прокурора несколько вариантов цепочки, буква варианта («эт.A-2.1»).
    """
    parsed = parse_node(kind)
    if not parsed["etap"]:
        return str(base)
    if parsed["etap"] == ETAP_2 and parsed["step"]:
        name = f"эт.{parsed['step'] and '2.' + str(parsed['step'])}"
    elif parsed["etap"] == ETAP_1:
        name = "эт.1"
    else:
        name = "эт.3"
    suffix = f" ({base})" if base else ""
    return name + suffix


# --------------------------------------------------------------------------- #
#  Состояние узлов для интерфейса
# --------------------------------------------------------------------------- #

def _plan(case) -> list:
    """Шаги активного варианта цепочки (v63).

    `case.work_plan` — копия шагов активного варианта, и она легко отстаёт:
    после `apply_chains()` буква уже новая, а копия — от прошлого варианта.
    Поэтому ядро всегда спрашивает `case.current_plan()` (он находит вариант
    по букве и подстраховывается копией). `hasattr` нужен для старых тестовых
    заглушек, у которых есть только `work_plan`.
    """
    getter = getattr(case, "current_plan", None)
    if callable(getter):
        return list(getter() or [])
    return list(getattr(case, "work_plan", None) or [])


def shown_kind(case, kind) -> str:
    """Узел в нумерации окна: «2.1» → «Шаг 2» (v88, решение `flat_chain`).

    Окно показывает ОДНУ плоскую цепочку шагов в обоих режимах, поэтому
    подсказки, заявки и подписи говорят номером шага, а внутри дела узел
    остаётся служебным «2.N» (решение `no_legacy_cases`: переноса старых дел
    нет, но падать клиент не обязан).

    Прежнее правило v83 `decree_wording` — нумерация режима, где «2.1» у
    постановления прокурора печаталось как «1.1» (`gov_modes.node_display`) —
    в v88 отменено решением пользователя `flat_chain`.
    """
    return steps.caption_by_case(case, kind) or str(kind or "")


def dossier_skipped(case) -> bool:
    """ИИ сказал, что итоговое дело не нужно: «ИТОГОВОЕ ДЕЛО: не нужно» (v80).

    v83: в постановлении прокурора этапа итога по обращению нет, поэтому
    признак «не нужно» — единственное основание закрыть дело без «Дела»
    (`close_blocked`, `close_reason`).
    """
    row = getattr(case, "dossier", None) or {}
    if not isinstance(row, dict):
        return False
    return str(row.get("need", "") or "").strip().lower() == "no"


def step_requires_document(step: dict) -> bool:
    """Whether a chain step produces a formal document.

    IB can contain procedural/formal actions that are completed without an
    order. Recognize explicit no-document wording from the plan so the UI can
    complete that step locally instead of asking the model to draft an order.
    Ordinary steps remain document-producing by default.
    """
    row = step if isinstance(step, dict) else {}
    kind = str(row.get("kind", "") or "").casefold()
    text = " ".join(str(row.get(key, "") or "")
                     for key in ("title", "activity", "why")).casefold()
    text = text.replace("ё", "е")
    no_document = bool(re.search(
        r"(?:формальн\w*\s+(?:шаг|действи)|без\s+(?:оформлени\w*\s+)?"
        r"(?:постановлени\w*|документ\w*)|постановлени\w*\s+не\s+"
        r"(?:выносится|оформляется|требуется)|документ\w*\s+не\s+"
        r"(?:нужен|требуется|оформляется))", text))
    return kind not in {"formal", "no_document", "administrative_no_document"} and not no_document


def node_state(case, kind) -> dict:
    """Что известно про узел: ответ ИИ, поле прокурора, PNG, устаревание.

    Возвращает ``{etap, step, answer, input, stale, png, done, caption,
    save_caption, can_run, can_save, hint}``. Интерфейс только рисует это.
    """
    parsed = parse_node(kind)
    etap, step = parsed["etap"], parsed["step"]
    node = case.work_node(kind) if etap else {}
    answer = str(node.get("answer", "") or "")
    user_input = str(node.get("input", "") or "")
    stale = bool(node.get("stale"))
    # v83 (пункт 5 «Дополнение.txt», решение пользователя `decree_node_gate`
    # = strict): у постановления прокурора этапа решения по обращению НЕТ —
    # `outcome` пустое всегда, поэтому прежний страж «нет решения этапа 1 →
    # can_run=False, подсказка «Сначала выполните этап 1»» гасил ВСЮ цепочку
    # по существу. В выгрузке
    # «Запрос/20261208-021840-3672-e1044d.7z» (дело «Постановление №1»,
    # цепочка Z из 4 шагов) прокурор ответил на «Уточнение», клиент сам
    # отправил заявку первого постановления (`gov.auto_document.decree_first
    # node=2.1 shown=1.1`, документ 0001-2 собран), а кнопка встала на
    # «Этап 1.1» и больше не нажималась: `node_state` для узлов 2.1–2.4
    # возвращал `can_run=False`. Вторая задвижка того же дефекта —
    # `_refresh_save_indicators` («нет этапа 1 → «Сформировать» выключить»).
    # Здесь надзорный режим идёт по цепочке: стража этапа 1 нет, а строгий
    # порядок подэтапов (правило v67, `_blocked_reason`) сохранён.
    decree = modes.is_decree(getattr(case, "mode", ""))
    stage1 = "" if decree else stage1_from_outcome(getattr(case, "outcome", ""))
    state = {
        "kind": _norm_kind(etap, step),
        "etap": etap,
        "step": step,
        "answer": answer,
        "input": user_input,
        "stale": stale,
        "png": str(node.get("png", "") or ""),
        "done": bool(node.get("done")),
        "caption": node_caption(case) if etap else "",
        # v87.1: подписи из `node_state` читаются окном, поэтому номер узла и
        # метка раунда — в нумерации режима (`shown_kind`,
        # `modes.shown_round_label`), а не в служебной («2.1», «2.1-2»).
        "save_caption": (save_caption_for(case, _norm_kind(etap, step))
                         if etap else ""),
        "can_run": False,
        "can_save": False,
        "hint": "",
        #: v68: слой уточнения этого узла (решения `optional`, `stage2_3`,
        #: `cap5`). У дел прежних выпусков всё пусто — порядок v67 не меняется.
        "clarify": {
            "ready": clarify_ready(case, _norm_kind(etap, step)) if etap else False,
            "rounds": len(clarify_rounds(case, _norm_kind(etap, step))),
            "closed": clarify_closed(case, _norm_kind(etap, step)),
            "label": (shown_clarify_label(
                case, clarify_label(case, _norm_kind(etap, step)))
                if etap else ""),
            "open": bool(clarify_open_round(case, _norm_kind(etap, step))),
            #: v69: ИИ прислал заголовок блока уточнения, а вопросы разобрать
            #: не удалось. Окно в этом состоянии говорит правду и предлагает
            #: «Повторить уточнение» / «Достаточно», а не зовёт нажать главную
            #: кнопку, которую прокурор уже нажал.
            "unparsed": bool(clarify_data(
                case, _norm_kind(etap, step)).get("unparsed")),
            "target": clarify_target(case),
        },
    }
    if not etap:
        state["hint"] = "Неизвестный шаг."
        return state
    if etap == ETAP_1:
        # v63: кнопка «Этап 1» доступна сразу после вставки текста обращения.
        # Раньше `can_run` считался по делу, а дело заполнялось только по
        # сигналу поля — при быстрой вставке кнопка оставалась выключенной
        # (п.1 выгрузки `Постановление.7z`). Повторная проверка разрешена
        # всегда, когда текст обращения есть.
        state["can_run"] = bool(str(case.appeal_raw or "").strip())
        state["can_save"] = bool(answer and (stage1 or decree))
        # v88 (`flat_chain`): первый шаг — «Шаг 1» в обоих режимах.
        first = steps.caption_of(1)
        state["hint"] = (
            f"Опишите ситуацию, которую прокурор установил сам, и нажмите "
            f"главную кнопку: ИИ оценит полноту описания и назовёт цепочку "
            f"шагов, включая {first.lower()}." if decree else
            f"Вставьте текст обращения и нажмите «{first}»: ИИ решит "
            "судьбу обращения и предложит варианты цепочки шагов.")
        return state
    if not decree and not stage1:
        state["hint"] = f"Сначала выполните {steps.caption_of(1).lower()}."
        return state
    if not decree and stage1_closes(stage1):
        state["hint"] = (f"{steps.caption_of(1)} завершён: "
                         f"{stage1_label(stage1)} — дальнейшие шаги не "
                         "наступают.")
        return state
    if etap == ETAP_2:
        # v88 (`flat_chain`): номер шага в подсказках — сквозной («Шаг 2» в
        # обоих режимах), а первое нажатие на кнопку шага открывает раунд
        # уточнения (решение `clarify_on_step_press`).
        shown = shown_kind(case, f"2.{step}")
        if not _plan(case):
            # v66: причину блокировки не прячем и предлагаем ручной повтор.
            state["hint"] = (
                "Ситуация описана, но варианты цепочки шагов от ИИ не "
                "получены — цепочка не открывается. Запросите их повторно: "
                f"кнопка «{steps.caption_of(1)}». Локально цепочки не "
                "выдумываются."
                if decree else
                "Обращение принято, но варианты цепочки шагов от ИИ не "
                "получены — цепочка не открывается. Запросите их повторно: "
                f"кнопка «{steps.caption_of(1)}» (или «Проверить ещё раз»). "
                "Локально цепочки не выдумываются.")
            return state
        step_info = _step_by_number(case, step)
        if not step_info:
            state["hint"] = f"«{shown}» не найден в выбранной цепочке."
            return state
        blocked = _blocked_reason(case, step)
        document_required = not (
            modes.is_ib_appeal(getattr(case, "mode", ""))
            and not step_requires_document(step_info))
        state["document_required"] = document_required
        state["can_run"] = not blocked
        state["can_save"] = (bool(answer) and not step_info.get("needs_rerun", False)
                             if document_required else False)
        state["hint"] = blocked or (
            f"«{shown}»: " + (
                "это формальный шаг без постановления. Нажмите кнопку, чтобы "
                "отметить его выполненным; заявка документа не отправляется."
                if not document_required else
                "введите, что стало известно, и нажмите кнопку: первое "
                "нажатие откроет раунд уточнения, следующее отправит "
                "заявку постановления."))
        return state
    # Этап 3
    if decree:
        # v83 (`decree_node_gate`), v88 (`flat_chain`,
        # `ai_decides_final_step`): шага итога по обращению в надзорном режиме
        # нет — служебный узел «3» здесь и есть ПОСЛЕДНИЙ шаг цепочки «Дело»,
        # а после напечатанного дела постановление закрывается.
        state["hint"] = ("В постановлении прокурора шага завершения обращения "
                         "нет: последний шаг цепочки — итоговое «Дело», а "
                         "затем постановление закрывается.")
        return state
    state["can_run"] = _stage3_allowed(case)
    state["can_save"] = bool(answer)
    close_step = (steps.caption_by_case(case, "3")
                  or "Шаг завершения обращения")
    state["hint"] = ("ИИ сам выберет вид завершения по смыслу всех шагов — "
                     f"нажмите «{close_step}», чтобы получить решение.")
    return state


def _norm_kind(etap: int, step: int) -> str:
    if not etap:
        return ""
    if etap == ETAP_2 and step:
        return f"2.{step}"
    return str(etap)


def _step_by_number(case, number: int) -> dict:
    for step in _plan(case):
        if int(step.get("n") or 0) == int(number or 0):
            return step
    return {}


def _previous_numbers(case, number: int) -> list:
    return [int(step.get("n") or 0) for step in _plan(case)
            if int(step.get("n") or 0) < int(number or 0)]


def _blocked_reason(case, number: int) -> str:
    """Почему нельзя отправить подэтап в ИИ (пусто — можно).

    v83 (`decree_node_gate` = strict): порядок шагов остаётся строгим и в
    надзорном режиме — «Шаг 2» открывается после ответа ИИ по «Шагу 1» и
    отметки «выполнен». Номера в причине блокировки печатаются в нумерации
    окна (`shown_kind`), чтобы прокурор не искал служебный «подэтап 2.1»,
    которого на экране нет (v88, `flat_chain`).
    """
    for prev in _previous_numbers(case, number):
        prev_shown = shown_kind(case, f"2.{prev}")
        prev_genitive = (steps.caption_genitive_of(
            steps.number_by_case(case, f"2.{prev}")) or prev_shown)
        node = case.work_node(f"2.{prev}")
        previous_step = _step_by_number(case, prev)
        if (modes.is_ib_appeal(getattr(case, "mode", ""))
                and previous_step and not step_requires_document(previous_step)
                and previous_step.get("done")):
            continue
        if not str(node.get("answer", "") or "").strip():
            return (f"Сначала пройдите «{prev_shown}»: шаги идут "
                    "строго по порядку.")
        if node.get("stale"):
            return (f"Поле 1 «{prev_genitive}» изменено после ответа ИИ — "
                    f"прогоните «{prev_shown}» снова.")
        if not node.get("done"):
            return f"«{prev_shown}» ещё не отмечен выполненным."
    return ""


def _stage3_allowed(case) -> bool:
    """Этап 3 доступен, когда пройдены все подэтапы активной цепочки."""
    if not _plan(case):
        return False
    if not case.work_done():
        return False
    return not any(case.work_node(f"2.{int(step.get('n') or 0)}").get("stale")
                   for step in _plan(case))


def close_reason(case) -> str:
    """Что мешает закрыть обращение (v63, решение пользователя).

    Пользователь: «нажать можно в любой момент, но при незакрытых шагах —
    вопрос „шаги 2.2, 2.3 не вынесены, закрыть всё равно?“». Возвращает текст
    для этого вопроса; пустая строка — закрывать можно без предупреждений.
    """
    decree = modes.is_decree(getattr(case, "mode", ""))
    stage1 = "" if decree else stage1_from_outcome(getattr(case, "outcome", ""))
    # v88 (`flat_chain`): вопрос закрытия говорит сквозными номерами шагов
    # одной цепочки — в обоих режимах.
    if not decree and not stage1:
        return f"{steps.caption_of(1).lower()} не выполнен"
    if stage1_closes(stage1):
        return f"{steps.caption_of(1).lower()} — " + stage1_label(stage1).lower()
    plan = _plan(case)
    if not plan:
        return "цепочка шагов не получена"
    pending = [int(step.get("n") or 0) for step in plan
               if not _node_answered(case, int(step.get("n") or 0))]
    if pending:
        numbers = [steps.number_by_case(case, f"2.{n}") for n in pending]
        listed = ", ".join(str(n) for n in numbers if n)
        # v88 (`flat_chain`): один невынесенный шаг — «шаг 3 не вынесен»,
        # несколько — «шаги 2, 3 не вынесены».
        if len(numbers) == 1:
            return f"шаг {listed} не вынесен"
        return f"шаги {listed} не вынесены"
    return ""


def _node_answered(case, number: int) -> bool:
    """Шаг отработан: есть ответ ИИ или IB формальный шаг отмечен без документа."""
    step = _step_by_number(case, number)
    if (modes.is_ib_appeal(getattr(case, "mode", ""))
            and step and not step_requires_document(step) and step.get("done")):
        return True
    node = case.work_node("2." + str(int(number or 0)))
    return bool(str(node.get("answer", "") or "").strip()) and not node.get("stale")


def negative_steps(case) -> list:
    """Шаги цепочки, по которым ИИ ответил отрицательно (itogi для этапа 3)."""
    rows = []
    for step in _plan(case):
        number = int(step.get("n") or 0)
        answer = str(case.work_node("2." + str(number)).get("answer", "") or "")
        if answer and verdict_of(answer) == "negative":
            rows.append(number)
    return rows


def chain_rows(case, kinds: tuple = ()) -> list:
    """ОДНА плоская цепочка шагов для окна «Цепочка этапов» (v88).

    Решение пользователя `flat_chain`: окно показывает всю последовательность
    шагов — «Шаг 1», «Шаг 2», «Шаг 3» … — без деления на «Этап 1 / Этап 2.1 /
    Этап 3». Названия шагов и вид деятельности печатаются дословно из ответа
    ИИ (решение `ai_named_steps`).

    Строка цепочки — словарь:

    * `kind` — служебный узел дела («1», «2.N», «3», `dossier`);
    * `index` — сквозной номер шага (0 — не шаг: описание ситуации);
    * `caption` — «Шаг 2»;
    * `title` — название постановления от ИИ;
    * `activity` — вид деятельности от ИИ;
    * `row` — строка окна: «Шаг 2 — О возбуждении уголовного дела»;
    * `press` — что делает ПЕРВОЕ нажатие на кнопку шага: `clarify` (раунд
      уточнения, решение `clarify_on_step_press`), `situation` (ход узла «1»
      режима прокурора — две заявки проверки полноты описания, v89) или `form`
      (заявка
      постановления, решение `one_button`); у последнего шага — `dossier`;
    * `state` — отметки строки (ответ ИИ, PNG, раунды, устаревание);
    * `enabled` — доступна ли кнопка шага;
    * `done` — шаг пройден (документ вынесен).

    Последний шаг «Дело» поднимает ИИ (решение `ai_decides_final_step`):
    строка появляется, когда в ответе последнего шага по существу была строка
    «ИТОГОВОЕ ДЕЛО: нужно» (`case.dossier_due()`) или дело уже напечатано.
    """
    rows: list = []
    mode = getattr(case, "mode", "")
    decree = modes.is_decree(mode)
    plan = _plan(case)
    state1 = "" if decree else stage1_from_outcome(getattr(case, "outcome", ""))
    closes = bool(state1) and stage1_closes(state1)
    only = tuple(str(item) for item in (kinds or ()))

    def wanted(kind) -> bool:
        return not only or str(kind) in only

    # Шаг 1. В рассмотрении обращения это решение по обращению: принятие,
    # отказ или переадресация. В постановлении по ситуации — описание ситуации
    # прокурором (v89, решение пользователя `row_numbered`: строка узла «1»
    # видна в списке, как в рассмотрении обращения; постановления этот шаг не
    # печатает, а первый шаг ЦЕПОЧКИ ПО СУЩЕСТВУ по-прежнему называет ИИ —
    # решение v88 `ai_names_first_step_decree`).
    if wanted("1"):
        node = _node_of(case, "1")
        if decree:
            rows.append(_situation_row(case, node))
        else:
            rows.append(_row(case, "1", node, {
                "title": steps.step_title(case, "1"),
                "note": "принятие / отказ / переадресация",
            }))
    as_steps = [step for step in plan if str(step.get("kind", "")) == "as"]
    for step in plan:
        if str(step.get("kind", "")) == "as":
            continue
        number = int(step.get("n") or 0)
        if not number:
            continue
        kind = f"2.{number}"
        if not wanted(kind):
            continue
        node = _node_of(case, kind)
        rows.append(_row(case, kind, node, {"step": step}))
    # Если завершающий документ уже включён в план как обычный шаг, не
    # добавляем вторую копию через отдельный служебный узел «3».
    has_planned_close = any(
        str(step.get("kind", "")) == "audp" for step in plan)
    if not decree and plan and not closes and not has_planned_close and wanted("3"):
        node = _node_of(case, "3")
        rows.append(_row(case, "3", node, {
            "title": steps.step_title(case, "3"),
            "note": "предпоследний шаг",
        }))
    # Последний шаг — формирование «Дела».
    try:
        printed = bool(dossier_printed(case))
    except Exception:
        printed = False
    try:
        due = bool(case.dossier_due())
    except Exception:
        due = False
    try:
        active_chain = case.active_chain() if callable(
            getattr(case, "active_chain", None)) else {}
    except Exception:
        active_chain = {}
    dossier_planned = bool(active_chain.get("dossier_planned"))
    if (due or printed or dossier_planned) and wanted(steps.DOSSIER_KIND):
        index = steps.number_by_case(case, steps.DOSSIER_KIND)
        rows.append({
            "kind": steps.DOSSIER_KIND,
            "index": index,
            "caption": steps.caption_of(index),
            "title": steps.DOSSIER_WORD,
            "activity": "",
            "row": steps.row_label(case, steps.DOSSIER_KIND),
            "press": "dossier",
            "state": (["страница .html с разделами I–VI"] +
                      (["после завершения шагов цепочки"]
                       if dossier_planned and not due and not printed else []) +
                      (["напечатано"] if printed else [])),
            "enabled": bool(due and not printed),
            "done": printed,
        })
    # HTML is presented before the optional AS warrant, although AS is an
    # ordinary final plan node with its own dynamically assigned flat number.
    for step in as_steps:
        number = int(step.get("n") or 0)
        if not number:
            continue
        kind = f"2.{number}"
        if not wanted(kind):
            continue
        node = _node_of(case, kind)
        rows.append(_row(case, kind, node, {"step": step}))
    return rows


def _situation_row(case, node: dict) -> dict:
    """Строка «Шаг 1 — Описание ситуации» режима прокурора (v89).

    Решение пользователя `row_numbered` по запросу v89: узел «1» постановления
    по ситуации виден в списке цепочки первым шагом — так же, как «Шаг 1» виден
    в рассмотрении обращения. Постановление по нему НЕ выносится: ход узла это
    две заявки `gov_case.gap_request` — раунд 1 возвращает вопросы прокурору о
    полноте описания, раунд 2 после ответов возвращает варианты цепочки
    постановлений (решение v81 `one_round_before_chain`, восстановлено в v89
    решением `gap_flow_back`). Шаг пройден, когда цепочка получена.
    """
    chains = list(getattr(case, "work_chains", None) or [])
    answered = bool(str(node.get("answer", "") or "").strip())
    rounds = len(clarify_rounds(case, "1"))
    actor_nom = modes.operator_role(getattr(case, "mode", ""), "nominative")
    state = [f"постановления не печатает: {actor_nom} описывает ситуацию"]
    if rounds:
        state.append(f"уточнение: {rounds} раунд" +
                     (" (достаточно)" if clarify_closed(case, "1") else ""))
    if chains:
        state.append("цепочка получена")
    elif answered:
        state.append("ответ ИИ получен — вариантов цепочки в нём не было")
    if clarify_open_round(case, "1"):
        state.append("вопросы ИИ получены — ответьте на них")
    index = steps.number_by_case(case, "1")
    title = steps.step_title(case, "1") or steps.SITUATION_WORD
    return {
        "kind": "1",
        "index": index,
        "caption": steps.caption_of(index) or steps.SITUATION_WORD,
        "title": title,
        "activity": "",
        "row": steps.row_label(case, "1") or title,
        "press": "situation",
        "state": state,
        "enabled": True,
        "done": bool(chains),
        "answered": answered,
    }


def _row(case, kind, node: dict, extra: dict = None) -> dict:
    """Строка плоской цепочки по служебному узлу (`chain_rows`)."""
    extra = dict(extra or {})
    mode = getattr(case, "mode", "")
    index = steps.number_by_case(case, kind)
    step = extra.get("step") or {}
    title = str(step.get("title") or "") or steps.step_title(case, kind)
    title = steps.clean_title(mode, title)
    activity = steps.clean_title(mode, str(step.get("activity") or "")) or \
        steps.step_activity(case, kind)
    answered = bool(str(node.get("answer", "") or "").strip())
    formal_done = bool(
        modes.is_ib_appeal(mode) and step
        and not step_requires_document(step) and step.get("done"))
    rounds = len(clarify_rounds(case, kind))
    ready = clarify_ready(case, kind)
    open_round = bool(clarify_open_round(case, kind))
    state: list = []
    if extra.get("note"):
        state.append(str(extra["note"]))
    if activity:
        state.append(f"вид деятельности: {activity}")
    if node.get("png"):
        state.append("PNG сформирован")
    elif answered:
        state.append("ответ ИИ получен, PNG не сформирован")
    if formal_done:
        state.append("формальный шаг выполнен без документа")
    if node.get("stale"):
        state.append("ввод изменён — прогоните снова")
    if rounds:
        state.append(f"уточнение: {rounds} раунд" +
                     (" (достаточно)" if clarify_closed(case, kind) else ""))
    if open_round:
        state.append("вопросы ИИ получены — ответьте на них")
    press = "form"
    if (ready or open_round) and not answered:
        press = "clarify"
    return {
        "kind": kind,
        "index": index,
        "caption": steps.caption_of(index) or steps.SITUATION_WORD,
        "title": title,
        "activity": activity,
        "row": steps.row_label(case, kind) or title,
        "press": press,
        "state": state,
        "enabled": bool(state) or True,
        "done": bool(formal_done or (answered and node.get("done"))),
        "answered": answered,
    }


def close_panel_visible(case) -> bool:
    """Показать прежнюю форму узла 3 только для совместимости старых дел.

    В новой цепочке завершение — обычный шаг плана, поэтому отдельная панель
    этапа 3 скрыта. В режиме ситуации такой панели нет вовсе.
    """
    if modes.is_decree(getattr(case, "mode", "")):
        return False
    plan = _plan(case)
    if any(str(step.get("kind", "")) in {"audp", "court"} for step in plan):
        return False
    legacy_node = (getattr(case, "work_nodes", {}) or {}).get("3") or {}
    return bool(plan or legacy_node)


def chain_progress(case) -> list:
    """Прогресс всех вариантов цепочки: [{letter, title, done, total, active}]."""
    rows = []
    active = str(getattr(case, "work_letter", "") or "")
    for chain in case.work_chains or []:
        steps = chain.get("steps") or []
        done = 0
        for index, _step in enumerate(steps, start=1):
            node = (chain.get("nodes") or {}).get(f"2.{index}") or {}
            if str(node.get("answer", "") or "").strip():
                done += 1
        rows.append({
            "letter": str(chain.get("letter", "")),
            "title": str(chain.get("title", "")),
            "why": str(chain.get("why", "")),
            "done": done,
            "total": len(steps),
            "active": str(chain.get("letter", "")) == active,
        })
    return rows


def overall_badge(case) -> str:
    """Короткая строка состояния для заголовка окна.

    v83 (`decree_wording`): в постановлении прокурора прежняя строка «этап 1:
    не решён» была вечной — решения о приёме обращения в этом режиме не
    бывает, а цепочка по существу сама называется «Этап 1».
    """
    decree = modes.is_decree(getattr(case, "mode", ""))
    state = "" if decree else stage1_from_outcome(getattr(case, "outcome", ""))
    # v88 (решение `flat_chain`): строка состояния говорит о ШАГАХ одной
    # цепочки, а не об «этапе 1 / этапе 2 / этапе 3».
    if decree and not _plan(case):
        return "цепочка шагов не получена"
    if not state and not decree:
        return "шаг 1: не решён"
    if stage1_closes(state):
        return f"шаг 1: {stage1_label(state)} · дело закрыто"
    if not _plan(case):
        return "шаг 1: принятие · цепочка шагов не получена"
    number = int(case.next_work_step() or 0)
    total = len(_plan(case))
    if number:
        letter = getattr(case, "work_letter", "A")
        chain = "адаптивная цепочка" if adaptive_active(case) else \
            f"цепочка {letter}"
        index = steps.number(getattr(case, "mode", ""), f"2.{number}", total)
        # v89 (решение `row_numbered`): в постановлении по ситуации шагов до
        # «Дела» на один больше прежнего — «Шаг 1» (описание ситуации) плюс
        # цепочка ИИ; в рассмотрении обращения их на два больше (принятие и
        # завершение обращения).
        badge = (f"{steps.caption_of(index)} из {total + (1 if decree else 2)}"
                 f" ({chain})")
        # v68: слой уточнения виден в заголовке — прокурор понимает, что
        # главный шаг сейчас не документ следующего подэтапа, а вопросы ИИ.
        target = clarify_target(case)
        if target:
            badge += " · уточнение " + shown_clarify_label(
                case, clarify_label(case, target))
        return badge
    # v76 (решение пользователя `badge_only`): четвёртый этап виден в
    # заголовке цепочки — «Дело» живёт там же, где этапы 1–3.
    if decree:
        # v83, v88: после последнего шага — «Дело» (последний шаг цепочки), а
        # когда оно напечатано или ИИ сказал «не нужно» — закрытие.
        # v88 (`flat_chain`, `ai_decides_final_step`): значок последнего шага
        # один на оба режима — «последний шаг: итоговое дело».
        if dossier_printed(case):
            return "последний шаг: итоговое дело собрано"
        try:
            due = bool(case.dossier_due())
        except Exception:
            due = False
        if due:
            return "последний шаг: итоговое дело"
        return "цепочка шагов пройдена"
    if stage3_done(case):
        if dossier_printed(case):
            return "последний шаг: итоговое дело собрано"
        return "последний шаг: итоговое дело"
    return "предпоследний шаг: завершение обращения"


# --------------------------------------------------------------------------- #
#  v68: адаптивный вариант цепочки и раунды уточнения между подэтапами
# --------------------------------------------------------------------------- #
#
# Обратная связь по выгрузке «Постановление_68.7z» (дело Jonny Zakonov против
# вице-губернатора Qwikus Killa): после «2.1 Об истребовании информации» клиент
# жёстко шёл к «2.2 О получении ордера Access to Investigation», хотя прокурор
# ввёл в «Что стало известно» ОФИЦИАЛЬНЫЕ ПОЯСНЕНИЯ вице-губернатора (ордера
# AS №200 от 19.11.2026, №132, №128 — они и были основанием внесения в чёрный
# список). Пояснения до ИИ доходили и в мотивировке он на них ссылался, но
# решение обязано было остаться документом ЗАДАННОГО подэтапа, поэтому цепочка
# не менялась и дело неизбежно дошло до передачи в суд.
#
# v68 добавляет два слоя, которые этого не позволяли:
#
# * **адаптивный вариант цепочки** — основная цепочка дела; стартует копией
#   первого варианта ИИ (решение пользователя `from_first`) и пересобирает
#   остаток по новым сведениям;
# * **раунды уточнения** — после документа подэтапа («2.1-1») прокурор может
#   запросить у ИИ вопросы («2.1-2», «2.1-3», …), ответить на них и тем самым
#   повлиять на дальнейший порядок этапа 2.
#
# Решения пользователя, которые здесь реализованы: `from_first`, `smart`,
# `optional`, `stage2_3`, `separate`, `ai_typed`, `new_only`, `cap5`.
# Модуль по-прежнему не зависит от Qt.

#: Буква адаптивного варианта. ИИ присылает варианты A…H (`MAX_CHAINS = 8`),
#: поэтому «Z» зарезервирована за клиентом и с ответом ИИ не пересекается.
ADAPTIVE_LETTER = "Z"
ADAPTIVE_TITLE = "Адаптивный вариант"
#: v80, пункт 5 обратной связи: подпись варианта видна прокурору в списке
#: цепочек, поэтому из неё убраны номер версии и внутренние термины
#: («первый вариант ИИ», «пересобирает остаток»). Смысл сохранён: цепочка
#: продолжается с учётом того, что стало известно по ходу.
ADAPTIVE_WHY = (
    "Основная цепочка: идёт по первому варианту и дополняет оставшиеся шаги "
    "сведениями, которые стали известны по ходу — ответы на уточнения, новые "
    "обстоятельства, отрицательный итог шага.")

#: v88 (решение пользователя `no_round_limit`): потолка раундов НЕТ. Прежнее
#: решение `cap5` (пять раундов на узел) снято — вопросы идут, пока ИИ не
#: ответит «Сведений достаточно: уточнение не требуется». Стоп-кран прокурора
#: (`CLARIFY_ENOUGH`, решение v85 `unlimited_with_brake`) при этом остаётся.
#: Ноль — «лимита нет»; сравнение `len(rounds) >= CLARIFY_MAX` больше не
#: используется, а прежние вызовы берут `clarify_limit_text`.
CLARIFY_MAX = 0
#: Стоп-кран: прокурор прекращает уточнения и идёт дальше по цепочке.
CLARIFY_ENOUGH = "Достаточно — действовать по имеющейся информации"


def clarify_limit_text(rounds: int) -> str:
    """Строка о числе раундов для окна и заявок (v88, решение `no_round_limit`).

    Прежнее «пройдено 2 из 5» заменено честным «пройдено 2, лимита нет»:
    раунды идут, пока ИИ не ответит «Сведений достаточно: уточнение не
    требуется».
    """
    count = max(int(rounds or 0), 0)
    return (f"пройдено раундов: {count} — лимита нет, вопросы идут, пока "
            "сведений действительно достаточно")


def adaptive_enabled(case) -> bool:
    """Дело создано в v68 — для него работают адаптация и уточнения.

    Решение пользователя `new_only`: дела, открытые из прежних `case.json`,
    ведут себя ровно как в v67 (ни адаптивного варианта, ни раундов
    уточнения). Признак ставится при создании дела и хранится в деле.
    """
    return bool(getattr(case, "adaptive", False))


def adaptive_chain(case) -> dict:
    """Адаптивный вариант цепочки ({} — его в деле нет)."""
    for chain in getattr(case, "work_chains", None) or []:
        if str(chain.get("letter", "")) == ADAPTIVE_LETTER:
            return chain
    return {}


def adaptive_available(case) -> bool:
    """Адаптивный вариант есть в деле и его можно выбрать."""
    return adaptive_enabled(case) and bool(adaptive_chain(case))


def adaptive_active(case) -> bool:
    """Прокурор работает именно в адаптивном варианте."""
    return (adaptive_available(case) and
            str(getattr(case, "work_letter", "") or "") == ADAPTIVE_LETTER)


def adaptive_seed(chains: list) -> dict:
    """Заготовка адаптивного варианта — копия ПЕРВОЙ цепочки ИИ.

    Решение пользователя `from_first`: «начальный план „Адаптивного варианта“ =
    копия первой цепочки ИИ (нового блока в ответе этапа 1 НЕ добавлять)».
    Поэтому ИИ про четвёртый вариант не спрашивают — клиент делает его сам из
    первого присланного порядка. Узлы копируются тоже: на этапе 1 они ещё
    пусты, а при повторной проверке обращения прогресс не теряется.
    """
    source = {}
    for chain in chains or []:
        if isinstance(chain, dict) and chain.get("steps"):
            source = chain
            break
    steps = []
    for step in source.get("steps") or []:
        title = str(step.get("title", "") or "").strip()
        if not title:
            continue
        steps.append({"n": len(steps) + 1,
                      "kind": str(step.get("kind", "") or ""),
                      "title": title,
                      "activity": str(step.get("activity", "") or ""),
                      "why": str(step.get("why", "") or "")})
    if not steps:
        return {}
    return {"letter": ADAPTIVE_LETTER, "title": ADAPTIVE_TITLE,
            "why": ADAPTIVE_WHY, "steps": steps,
            "dossier_planned": bool(source.get("dossier_planned")),
            "nodes": dict(source.get("nodes") or {})}


def adaptive_reason(case) -> str:
    """Повод пересобрать остаток цепочки (решение пользователя `smart`).

    Автоматическая пересборка бывает ТОЛЬКО по поводу: прокурор ответил на
    вопросы уточнения, изменил «Что стало известно» после ответа ИИ или ИИ
    дал по шагу отрицательный итог. Без повода порядок не трогается —
    пересобрать его можно вручную кнопкой «Адаптировать цепочку».
    """
    if not adaptive_active(case):
        return ""
    actor_nom = modes.operator_role(getattr(case, "mode", ""), "nominative")
    if not bool(getattr(case, "work_adapt_pending", False)):
        return ""
    reasons: list = []
    for step in _plan(case):
        number = int(step.get("n") or 0)
        node = case.work_node(f"2.{number}")
        if node.get("stale"):
            where = steps.caption_of(steps.number_by_case(case, f"2.{number}"))
            reasons.append(f"«Что стало известно» по шагу "
                           f"{where or f'2.{number}'} изменено после ответа ИИ")
            continue
        if not node.get("done"):
            continue
        # Итог шага: сначала сохранённый вердикт (его клиент снял с ответа ИИ),
        # затем — пересчёт по тексту, если вердикт не записан.
        verdict = str(node.get("verdict", "") or "").strip().lower()
        if not verdict:
            verdict = verdict_of(str(node.get("answer", "") or ""))
        if verdict == "negative":
            where = steps.caption_of(steps.number_by_case(case, f"2.{number}"))
            reasons.append(f"итог шага {where or f'2.{number}'} — отрицательный "
                           "(нарушение не подтверждено)")
    # v86 (п.2 обратной связи, решение `reason_for_adaptation`): ИИ спрашивает
    # о следующем шаге в «Уточнении» ДО подэтапа (промт 1.51), а отказ
    # прокурора — повод исключить подэтап из остатка цепочки.
    for kind in ("1",) + tuple(
            f"2.{int(step.get('n') or 0)}" for step in _plan(case)):
        declined = declined_next_step(case, kind)
        if declined:
            # v88 (решение `flat_chain`): повод называется шагом цепочки.
            # v88 (`flat_chain`): повод называет шаг в родительном падеже —
            # «в уточнении Шага 2».
            index = steps.number_by_case(case, kind)
            where = (steps.caption_genitive_of(index)
                     or steps.caption_by_case(case, kind)
                     or steps.SITUATION_WORD)
            reasons.append(f"{actor_nom} отклонил следующий шаг в уточнении "
                           f"{where} («{declined}») — шаг из остатка "
                           "цепочки исключается")
    if _clarify_answered_any(case):
        # v87.1 (работа над ошибками), v88 (`flat_chain`): порядок один на оба
        # режима — цепочка шагов.
        reasons.append(f"{actor_nom} ответил на вопросы уточнения — новые сведения "
                       "ещё не учтены в порядке цепочки шагов")
    if not reasons:
        reasons.append("по делу получены новые сведения")
    return "; ".join(reasons)


def adaptive_due(case) -> bool:
    """Остаток цепочки пересобирается автоматически (есть повод)."""
    return bool(adaptive_reason(case))


#: v86 (п.2 «Обратная связь.docx», решение пользователя
#: `reason_for_adaptation`): отказ прокурора от следующего шага. Пункт 2:
#: «если следующим подэтапом идет об истребовании информации, то до этого
#: подэтапа уточни, нужно ли это делать или нет, аналогично и с судом …
#: то есть уточнять до, а не после». Вопрос задаёт ИИ в «Уточнении» ДО
#: подэтапа (правило промта 1.51), а клиент читает ответ прокурора: отказ —
#: повод пересобрать остаток цепочки без этого подэтапа.
DECLINE_MARKS = ("не нужно", "не надо", "не требуется", "нет нужды",
                 "не необходимо", "нецелесообразно", "не истребовать",
                 "не истребовывать", "не направлять", "не вызывать",
                 "не передавать", "не проводить", "не производить",
                 "отклонить", "отклоняю", "отказать")


def declined_next_step(case, kind) -> str:
    """Отказ прокурора от следующего шага в последнем раунде узла (v86, п.2).

    Возвращает дословную фразу ответа, в которой стоит отказ (пусто — отказа
    нет): она уходит в повод адаптации, чтобы ИИ видел, ЧТО именно отклонено,
    и не предлагал тот же подэтап заново. Смотрим только последний раунд узла:
    прежние ответы уже учтены в порядке цепочки.
    """
    rows = clarify_rounds(case, kind)
    if not rows:
        return ""
    answers = rows[-1].get("answers")
    answers = [dict(item) for item in answers if isinstance(item, dict)] \
        if isinstance(answers, list) else []
    for answer in answers:
        text = str(answer.get("text", "") or "").strip()
        if not text:
            continue
        low = text.lower()
        if not any(mark in low for mark in DECLINE_MARKS):
            continue
        for piece in re.split(r"[.;!?\n]", text):
            row = piece.strip()
            if row and any(mark in row.lower() for mark in DECLINE_MARKS):
                return _short(row, 120)
        return _short(text, 120)
    return ""


def _clarify_answered_any(case) -> bool:
    """Хотя бы по одному узлу прокурор уже ответил на вопросы уточнения."""
    for step in _plan(case):
        if clarify_rounds(case, f"2.{int(step.get('n') or 0)}"):
            return True
    return bool(clarify_rounds(case, "3"))


# --- раунды уточнения ------------------------------------------------------- #

def clarify_data(case, kind) -> dict:
    """Состояние уточнений узла: `node["clarify"]` (решение `separate`).

    У дел прежних выпусков (`adaptive` не задан) уточнений не бывает — для них
    сразу пустой словарь: ни обращения к узлу, ни риска для тестовых заглушек.
    """
    if not adaptive_enabled(case):
        return {}
    parsed = parse_node(kind)
    if not parsed["etap"]:
        return {}
    getter = getattr(case, "work_node", None)
    if not callable(getter):
        return {}
    data = (getter(kind) or {}).get("clarify")
    return dict(data) if isinstance(data, dict) else {}


def clarify_rounds(case, kind) -> list:
    """Раунды уточнения узла: [{'n', 'label', 'asked', 'questions', …}]."""
    rows = clarify_data(case, kind).get("rounds")
    if not isinstance(rows, list):
        return []
    return [dict(row) for row in rows if isinstance(row, dict)]


def clarify_closed(case, kind) -> bool:
    """Прокурор нажал «Достаточно» — уточнения по узлу закончены."""
    return bool(clarify_data(case, kind).get("closed"))


def clarify_unparsed(case, kind) -> str:
    """Время ответа ИИ, в котором блок вопросов не разобрался (пусто — всё в порядке).

    v69, выгрузка «Обратная свзять по 68 версии.7z»: ИИ напечатал заголовки
    «УТОЧНЕНИЕ ЭТАПА» и «КОНЕЦ УТОЧНЕНИЯ» без «===», вопросы без нумерации и
    варианты без дефиса. Разбор стал терпимым (решение пользователя `both`), но
    отличить «кривой блок» от «ИИ считает сведения достаточными» окно обязано:
    иначе прокурор видит призыв нажать кнопку, которую он уже нажал.
    """
    return str(clarify_data(case, kind).get("unparsed", "") or "")


def clarify_unparsed_text(case, kind) -> str:
    """Текст неразобранного ответа ИИ — окно показывает его прокурору."""
    return str(clarify_data(case, kind).get("unparsed_text", "") or "")


def clarify_open_round(case, kind) -> dict:
    """Раунд, по которому вопросы получены, а ответы ещё не отправлены."""
    for row in reversed(clarify_rounds(case, kind)):
        if row.get("questions") and not row.get("answers"):
            return row
    return {}


def previous_kind(case, kind) -> str:
    """Служебный узел ПРЕДЫДУЩЕГО шага цепочки (v88, решение `in_next_step_round`).

    Раунд первого нажатия на «Шаг N» содержит две части: «что дал шаг N-1» и
    «чего не хватает для шага N». Поэтому каждому шагу нужен его предыдущий:

    * рассмотрение обращения: «2.1» ← «1» (решение по обращению), «2.N» ←
      «2.N-1», «3» ← последний шаг цепочки;
    * постановление прокурора: «2.1» ← «1» (описание ситуации, шага у него
      нет), «2.N» ← «2.N-1», «3»/«Дело» ← последний шаг цепочки.
    """
    text = str(kind or "").strip()
    if text in (steps.DOSSIER_KIND, steps.DOSSIER_WORD):
        text = "3"
    parsed = parse_node(text)
    if parsed["etap"] == ETAP_2 and parsed["step"]:
        step = int(parsed["step"])
        return "1" if step <= 1 else f"2.{step - 1}"
    if parsed["etap"] == ETAP_3 or text == "3":
        plan = _plan(case)
        return f"2.{len(plan)}" if plan else "1"
    return ""


def previous_answered(case, kind) -> bool:
    """Предыдущий шаг отработан: по его документу можно спросить результат."""
    previous = previous_kind(case, kind)
    if not previous:
        # Первый шаг постановления прокурора: предыдущего шага нет — нужна
        # только описанная прокурором ситуация и полученная цепочка.
        if modes.is_decree(getattr(case, "mode", "")):
            return bool(str(getattr(case, "appeal_raw", "") or "").strip()) \
                and bool(_plan(case))
        return False
    if previous == "1" and modes.is_decree(getattr(case, "mode", "")):
        # Узел «1» надзорного режима постановления не печатает: предыдущий шаг
        # считается отработанным, когда цепочка шагов получена от ИИ.
        return bool(_plan(case))
    node = _node_of(case, previous)
    return bool(str(node.get("answer", "") or "").strip())


def _node_of(case, kind) -> dict:
    """Узел дела (пустой словарь, если дела или узла нет)."""
    getter = getattr(case, "work_node", None)
    if not callable(getter):
        return {}
    try:
        node = getter(kind) or {}
    except Exception:
        return {}
    return dict(node) if isinstance(node, dict) else {}


def clarify_ready(case, kind) -> bool:
    """Можно ли открыть раунд уточнения ПЕРЕД постановлением этого шага (v88).

    Решения пользователя v88:

    * `clarify_on_step_press` — раунд привязан к шагу и открывается ПЕРВЫМ
      нажатием на «Шаг N — название от ИИ»; отдельной кнопки «Уточнение» нет;
    * `in_next_step_round` — раунд между шагами ОДИН: в нём вопросы о результате
      предыдущего шага и о сведениях, нужных для этого шага и дальнейших;
    * `no_round_limit` — лимита раундов нет: вопросы идут, пока ИИ не ответит
      «Сведений достаточно: уточнение не требуется»;
    * `unlimited_with_brake` — стоп-кран «Достаточно» у прокурора остаётся.

    Прежнее правило v68 («уточнение ПОСЛЕ документа подэтапа») заменено: часть
    «после шага N-1» входит в раунд шага N, поэтому раунд открывается, пока
    документ шага ещё НЕ вынесен.
    """
    if not adaptive_enabled(case):
        return False
    text = str(kind or "").strip()
    # Первый шаг: в рассмотрении обращения — недостающие реквизиты перед первым
    # постановлением (v87, `yes_missing`), в постановлении прокурора — полнота
    # описания ситуации (v83, `decree_context`).
    if text == "1":
        if modes.is_decree(getattr(case, "mode", "")):
            if _plan(case):
                return False
            return bool(str(getattr(case, "appeal_raw", "") or "").strip()) \
                and not clarify_closed(case, "1")
        return _intake_clarify_due(case)
    parsed = parse_node(text)
    if parsed["etap"] != ETAP_2 and parsed["etap"] != ETAP_3:
        return False
    if parsed["etap"] == ETAP_2 and not parsed["step"]:
        return False
    if not previous_answered(case, text):
        return False
    node = _node_of(case, text)
    # Документ шага уже вынесен и ввод прокурора не менялся — раунд этого шага
    # пройден, о результате спросит раунд следующего шага.
    if str(node.get("answer", "") or "").strip() and not node.get("stale"):
        return False
    # Стоп-кран «Достаточно» (решение `unlimited_with_brake`): раунды закрыты,
    # пока ввод прокурора не изменился.
    if clarify_closed(case, text) and not node.get("stale"):
        return False
    # v88 (`no_round_limit`): лимита в пять раундов больше нет.
    return True


def clarify_blocked_pending(case, kind) -> bool:
    """Ответ ИИ без блока вопросов ещё не закрыт решением прокурора (v72).

    Выгрузка «Постановление_72.7z»: ответ пришёл без блока уточнения и без
    констатации «сведений достаточно» (или блок не разобрался) — окно честно
    показывает текст и кнопки «Повторить уточнение» / «Достаточно», а главная
    кнопка НЕ должна снова слать ту же заявку: прокурор уже нажал её один раз
    и ждёт решения по ответу, а не нового круга. Пока ответ «висит» слоем,
    главная кнопка идёт дальше по цепочке (уточнения не блокируют порядок —
    решение `optional`), а повтор или стоп-кран живут в окне.
    """
    data = clarify_data(case, kind)
    if clarify_open_round(case, kind):
        return False
    if str(data.get("unparsed", "") or ""):
        return True
    if str(data.get("enough", "") or "") and not data.get("enough_ai"):
        return True
    return False


def _intake_clarify_due(case) -> bool:
    """Раунд «Этап 1-Уточнение» сейчас нужен (v87, п.2, решение `yes_missing`).

    Правила живёт в `gov_case` (там же память дела и разобранные сведения
    обращения); импорт локальный — `gov_case` сам импортирует этот модуль.
    """
    try:
        import gov_case as _cases
        return bool(_cases.intake_clarify_due(case))
    except Exception:
        return False


def _intake_clarify_label(case) -> str:
    """Подпись раунда перед первым постановлением: «Этап 1-Уточнение»."""
    try:
        import gov_case as _cases
        return _cases.intake_clarify_label(case)
    except Exception:
        return "Этап 1-Уточнение"


def clarify_target(case) -> str:
    """Шаг, раунд которого сейчас открыт: «1», «2.N», «3» или '' (v88).

    Раунд привязан к СЛЕДУЮЩЕМУ шагу, а не к последнему вынесенному (решение
    `in_next_step_round`): первое нажатие на «Шаг N» открывает окно с вопросами
    «что дал шаг N-1» и «чего не хватает для шага N».
    """
    if not adaptive_enabled(case):
        return ""
    # v87 (`yes_missing`): раунд перед первым постановлением — недостающие
    # сведения обращения (в постановлении прокурора — описание ситуации).
    if _intake_clarify_due(case):
        return "1"
    decree = modes.is_decree(getattr(case, "mode", ""))
    if decree and not _plan(case) \
            and str(getattr(case, "appeal_raw", "") or "").strip() \
            and not clarify_closed(case, "1"):
        return "1"
    if not decree:
        state = stage1_from_outcome(getattr(case, "outcome", ""))
        if not state or stage1_closes(state):
            return ""
    plan = _plan(case)
    if not plan:
        return ""
    number = int(case.next_work_step() or 0)
    if number:
        kind = f"2.{number}"
        if clarify_blocked_pending(case, kind):
            return ""
        return kind if clarify_ready(case, kind) else ""
    # Все шаги цепочки пройдены. В режиме прокурора следующий главный шаг —
    # «Дело», а не раунд «Уточнение-Дело»: ссылки и запрос AS вносятся в поля
    # формы самого шага. Уточнение последнего постановления (узел «3») остаётся
    # только в режиме рассмотрения обращения.
    if decree and dossier_step(case):
        return ""
    # В рассмотрении обращения открыт раунд предпоследнего шага (завершение).
    kind = "3"
    if clarify_blocked_pending(case, kind):
        return ""
    return kind if clarify_ready(case, kind) else ""


def clarify_label(case, kind) -> str:
    """Метка следующего раунда: «2.1-2», «2.1-3», «3-2»."""
    return ogp_chain.clarify_round_label(kind, len(clarify_rounds(case, kind)))


def clarify_current_label(case, kind, waiting: dict | None = None) -> str:
    """Метка раунда, который сейчас показан/ожидается, а не следующего.

    `clarify_label` намеренно считает следующий номер для новой заявки. В
    карточке вопросов нужно показывать метку сохранённого последнего раунда;
    пока заявка в полёте — метку именно этой отправленной заявки.
    """
    label = str((waiting or {}).get("label") or "").strip()
    rounds = clarify_rounds(case, kind)
    if not label and rounds:
        label = str(rounds[-1].get("label") or "").strip()
        if not label:
            label = ogp_chain.clarify_round_label(kind, len(rounds) - 1)
    if not label:
        label = clarify_label(case, kind)
    return shown_clarify_label(case, label)


def clarify_caption(case) -> str:
    """Подпись главной кнопки на раунде уточнения: «Шаг 2 — уточнение» (v88).

    Решение `clarify_on_step_press`: раунд открывается первым нажатием на шаг,
    поэтому подпись кнопки шага и есть подпись раунда — отдельной кнопки
    «Уточнение» в окне нет.
    """
    kind = clarify_target(case)
    if not kind:
        return ""
    if str(kind) == "1":
        # v87 (`yes_missing`): раунд перед первым постановлением (в надзорном
        # режиме — полнота описания ситуации) подписи раунда «N-2» не имеет.
        return _intake_clarify_label(case)
    label = shown_clarify_label(case, clarify_label(case, kind))
    return f"{steps.caption_by_case(case, kind)} — уточнение (раунд {label})"


def clarify_hint(case) -> str:
    """Подсказка к раунду уточнения шага (v88).

    Раунд ОДИН на промежуток между шагами и содержит две части (решение
    `in_next_step_round`): результат предыдущего шага и сведения для этого шага
    и дальнейших. Лимита раундов нет (решение `no_round_limit`), стоп-кран
    «Достаточно» у прокурора остаётся (решение `unlimited_with_brake`).
    """
    kind = clarify_target(case)
    if not kind:
        return ""
    label = shown_clarify_label(case, clarify_label(case, kind))
    rounds = len(clarify_rounds(case, kind))
    index = steps.number_by_case(case, kind)
    actor_nom = modes.operator_role(getattr(case, "mode", ""), "nominative")
    where = (steps.row_label(case, kind) if index
             else _intake_clarify_label(case))
    previous = previous_kind(case, kind)
    parts = [f"Раунд {label} перед «{where}»: ИИ задаст вопросы одним блоком — "
             "сначала о результате предыдущего шага и его следствии, затем о "
             "сведениях, нужных для этого шага и дальнейших."]
    if previous and index:
        parts.append(f"Предыдущий шаг: {steps.row_label(case, previous) or previous}.")
    if clarify_open_round(case, kind):
        parts = [f"Раунд {label}: вопросы ИИ получены — ответьте на них в окне "
                 "«Уточнение» и отправьте ответы."]
    parts.append(f"Раундов пройдено: {rounds}. Лимита нет — вопросы идут, пока "
                 "ИИ не ответит «Сведений достаточно: уточнение не требуется».")
    parts.append(f"Здесь же {actor_nom} даёт прямые ссылки на страницы .png "
                 "постановления предыдущего шага: они пишутся в дело и в "
                 "«VI. МАТЕРИАЛЫ ДЕЛА» итогового «Дела» (решение "
                 "`links_per_page_after_step`).")
    parts.append("Стоп-кран «Достаточно» закрывает раунды этого шага: порядок "
                 "цепочки шагов продолжится по имеющимся сведениям.")
    if adaptive_due(case):
        parts.append("Есть повод пересобрать остаток цепочки — ИИ получит это "
                     "задание вместе с заявкой (" + adaptive_reason(case) + ").")
    return " ".join(parts)


def clarify_summary(case, kind, head: bool = True) -> str:
    """«УТОЧНЕНИЯ ШАГОВ (вопрос — ответ прокурора)» для заявки и памяти дела.

    Решение пользователя v68 `separate`: ответы раундов живут отдельно от поля
    «Что стало известно», поэтому документ шага не устаревает, а ИИ видит их
    собственным разделом заявки.

    v88 (пункт 5 блока промта 1.53): раздел называется «УТОЧНЕНИЯ ШАГОВ
    (вопрос — ответ прокурора)», а номер — сквозной номер шага. ИИ читает эти
    строки как факты дела дословно и повторяет сведения одинаково во всех
    постановлениях дела.
    """
    rows = clarify_rounds(case, kind)
    if not rows:
        return ""
    actor_gen = modes.operator_role(getattr(case, "mode", ""), "genitive")
    actor_label = modes.operator_role(getattr(case, "mode", ""), "label")
    parsed = parse_node(kind)
    # v83 (`decree_context`): раунд полноты описания ситуации живёт в узле «1»
    # (v81 `one_round_before_chain`) — в надзорном режиме шага у него нет
    # (решение v88 `ai_names_first_step_decree`).
    if parsed["etap"] == ETAP_1 and modes.is_decree(getattr(case, "mode", "")):
        head_word = "ПРОВЕРКИ СИТУАЦИИ"
    else:
        head_word = "ШАГОВ"
    # v88 (`flat_chain`): заголовок раздела один на всю память дела — его
    # печатает первый блок (`head=True`), остальные блоки идут без повтора.
    # v92: заголовок собирается из той же константы, которой на него ссылается
    # правило заявки «вопросы прошлых раундов НЕ повторяй» (`CLARIFY_SUMMARY_HEAD`).
    if modes.is_ib(getattr(case, "mode", "")):
        actor_label = f"УТОЧНЕНИЯ {head_word} (вопрос — ответ {actor_gen})"
    else:
        actor_label = CLARIFY_SUMMARY_HEAD.replace("ШАГОВ", head_word)
    head_line = actor_label + ":"
    lines = ([head_line] if head else [])
    index = steps.number_by_case(case, kind)
    seen_qas = set()
    for row in rows:
        # v87.1 (работа над ошибками), v88 (`one_round_before_and_after`):
        # метка раунда — в нумерации окна («2-2»), а не служебной («2.1-2»).
        label = steps.shown_round_label(
            str(row.get("label", "") or "").strip(),
            getattr(case, "mode", ""), steps.plan_size(case))
        when = str(row.get("asked", "") or "").strip()
        where = (f"уточнение шага {index}" if index else "уточнение")
        head_bits = [bit for bit in (where, f"раунд {row.get('n')}", label,
                                     when) if bit]
        lines.append("  " + " · ".join(head_bits) + ":")
        answers = row.get("answers")
        answers = [dict(item) for item in answers if isinstance(item, dict)] \
            if isinstance(answers, list) else []
        by_number = {int(item.get("n") or 0): item for item in answers}
        asked = set()
        for question in row.get("questions") or []:
            if not isinstance(question, dict):
                continue
            number = int(question.get("n") or 0)
            asked.add(number)
            text = str(question.get("text", "") or "").strip()
            answer = by_number.get(number) or {}
            reply = str(answer.get("text", "") or "").strip() or "— без ответа"
            # Repeated rounds can contain the same exact Q&A block more than
            # once. Keep the source history intact, but emit an identical
            # normalized question+answer only once in the working prompt.
            pair_key = tuple(re.sub(r"[\W_]+", " ", value.lower()).strip()
                             for value in (text, reply))
            if pair_key in seen_qas:
                continue
            seen_qas.add(pair_key)
            lines.append(f"    {number}) {text}")
            lines.append(f"       Ответ {actor_gen}: {reply}")
        # v86 (п.3 обратной связи, решение `block_plus_field`): ответ прокурора
        # обязан дойти до ИИ и тогда, когда вопрос раунда не разобрался (v69:
        # раунд без вопросов заводится по вводу прокурора) — иначе строка ответа
        # терялась, а вместе с ней и прямая ссылка на материал дела.
        for number in sorted(by_number):
            if number in asked:
                continue
            answer = by_number[number]
            reply = str(answer.get("text", "") or "").strip()
            if not reply:
                continue
            question = str(answer.get("question", "") or "").strip()
            pair_key = tuple(re.sub(r"[\W_]+", " ", value.lower()).strip()
                             for value in (question, reply))
            if pair_key in seen_qas:
                continue
            seen_qas.add(pair_key)
            head = f"    {number}) {question}" if question else f"    {number})"
            lines.append(head)
            lines.append(f"       Ответ {actor_gen}: {reply}")
        known = str(row.get("known", "") or "").strip()
        if known:
            lines.append(f"    Что стало известно (ввод {actor_gen}): " +
                         _short(known))
        if not row.get("answers") and not known:
            lines.append(f"    (вопросы заданы, ответы {actor_gen} ещё не даны)")
    data = clarify_data(case, kind)
    if data.get("closed"):
        lines.append(f"  {actor_label} остановил уточнения: {CLARIFY_ENOUGH}"
                     f" ({str(data.get('closed_when', '') or '')}).")
    return "\n".join(lines)


def clarify_context_lines(case) -> list:
    """Уточнения всех узлов — для памяти дела (`context_block`).

    v83 (`decree_context` = full): раунд по узлу «1» тоже память дела — в
    постановлении прокурора это вопросы полноты описания ситуации и ответы
    прокурора на них (v81 `one_round_before_chain`). В выгрузке
    «Запрос/20261208-021840-3672-e1044d.7z» прокурор ответил на три вопроса
    раунда 1-2, а в заявку следующего постановления они не попали: прежний
    обход начинался с подэтапов цепочки. В рассмотрении обращения раундов у
    узла «1» не бывает, поэтому там ничего не добавляется.
    """
    if not adaptive_enabled(case):
        return []
    lines = []
    # Раунд узла «1» печатается своей шапкой: в постановлении прокурора это
    # «УТОЧНЕНИЯ ПРОВЕРКИ СИТУАЦИИ …», в рассмотрении обращения раундов у
    # узла «1» обычно нет (там реквизиты спрашивает `intake_clarify_request`).
    block = clarify_summary(case, "1")
    # v88 (`flat_chain`): шапка «УТОЧНЕНИЯ ШАГОВ (вопрос — ответ прокурора):»
    # печатается ОДИН раз, а дальше идут строки раундов всех шагов цепочки.
    # В постановлении прокурора узел «1» печатает СВОЮ шапку («…ПРОВЕРКИ
    # СИТУАЦИИ…»), поэтому шапка шагов после него ещё не напечатана.
    printed_head = False
    if block:
        lines.append(block)
        lines.append("")
        printed_head = not modes.is_decree(getattr(case, "mode", ""))
    kinds = [f"2.{int(step.get('n') or 0)}" for step in _plan(case)] + ["3"]
    for kind in kinds:
        if not clarify_rounds(case, kind):
            continue
        block = clarify_summary(case, kind, head=not printed_head)
        printed_head = True
        if block:
            lines.append(block)
            lines.append("")
    return lines


# --------------------------------------------------------------------------- #
#  Итог шага по ответу ИИ
# --------------------------------------------------------------------------- #

NEGATIVE_MARKS = ("отказать", "отказано", "не подлежит", "не подтвержд",
                  "недостаточно", "прекратить", "прекращено", "не установлен",
                  "не выявлено")
POSITIVE_MARKS = ("признать виновн", "привлечь к ответственности",
                  "назначить штраф", "возбудить уголовное дело",
                  "удовлетворить", "истребовать", "вызвать на допрос",
                  "приостановить", "внести изменения", "установлено",
                  "подтверждено", "предать суду", "передать в суд")


def verdict_of(text: str) -> str:
    """Итог узла по резолютивной части ответа ИИ: positive / negative / пусто."""
    low = str(text or "").lower()
    if not low.strip():
        return ""
    marker = low.rfind("постановил")
    body = low[marker:] if marker >= 0 else low
    negative = any(mark in body for mark in NEGATIVE_MARKS)
    positive = any(mark in body for mark in POSITIVE_MARKS)
    if negative and not positive:
        return "negative"
    if positive:
        return "positive"
    if negative:
        return "negative"
    return ""


# --------------------------------------------------------------------------- #
#  Контекст для ИИ: память всей цепочки
# --------------------------------------------------------------------------- #

INPUT_PREVIEW = 600


def _short(text: str, limit: int = INPUT_PREVIEW) -> str:
    text = str(text or "").strip()
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + " …"


def context_block(case, current: str = "") -> str:
    """Связный контекст дела для заявки в ИИ (v62).

    Пользователь: «работая на этапе 2.3, в ИИ внутри документа (.txt)
    отсылается информация из поля „Обращение“, ответ по „Этап 1“, ответ по
    „Этап 2.1“, „Этап 2.2"» — то есть ИИ должен помнить всю цепочку.
    Поле 1 текущего узла идёт целиком, пройденных — сокращённо, поле 2
    (ответ ИИ) — целиком: это вывод, на который он опирается.

    v83 (пункт 5 «Дополнение.txt», решение пользователя `decree_context` =
    full): «Печатать всю память дела как в „Рассмотреть Обращение“». Раньше
    раздел обрывался на тексте обращения, если не было решения этапа 1
    (`state != STATE_ACCEPT`), а в постановлении прокурора его не бывает:
    в заявке первого постановления из выгрузки
    «Запрос/20261208-021840-3672-e1044d.7z» в «СВЕДЕНИЯХ ПО ДЕЛУ» был только
    текст ситуации — ни вариантов цепочки, ни ответов прежних постановлений,
    ни раундов уточнения. Со второго постановления ИИ терял память дела.
    Формулировки раздела — в языке режима (`decree_wording`), первая строка
    заявки при этом остаётся дословной: её разбирает промт.
    """
    decree = modes.is_decree(getattr(case, "mode", ""))
    ib_mode = modes.is_ib(getattr(case, "mode", ""))
    actor_gen = modes.operator_role(getattr(case, "mode", ""), "genitive")
    actor_ins = modes.operator_role(getattr(case, "mode", ""), "instrumental")
    actor_label = modes.operator_role(getattr(case, "mode", ""), "label")
    # v88 (решение `flat_chain`): память дела — по ШАГАМ одной цепочки.
    lines = ["СВЕДЕНИЯ ПО ДЕЛУ (память предыдущих шагов):", ""]
    raw = str(case.appeal_raw or "").strip()
    if raw:
        situation_header = (
            ("СИТУАЦИЯ, ВЫЯВЛЕННАЯ СОТРУДНИКОМ IB (текст целиком — во вложении "
             f"«{ai_request.file_name_for(modes.MODE_DECREE)}»):")
            if ib_mode else
            ("СИТУАЦИЯ, УСТАНОВЛЕННАЯ ПРОКУРОРОМ (текст целиком — во вложении "
             f"«{ai_request.file_name_for(modes.MODE_DECREE)}»):"))
        lines.append(situation_header if decree else
                     "ОБРАЩЕНИЕ (текст целиком — во вложении «Обращение.txt»):")
        lines.append(_short(raw, 1200))
        lines.append("")
    state = "" if decree else stage1_from_outcome(getattr(case, "outcome", ""))
    node1 = case.work_node("1")
    if state:
        lines.append(f"{steps.caption_of(1).upper()} — решение: "
                     f"{stage1_label(state)}")
        if case.intake_basis:
            lines.append(f"Основание: {case.intake_basis}")
        if node1.get("input"):
            lines.append(f"Что ввёл {actor_gen}: {_short(node1['input'])}")
        # v64: в контекст идёт только служебный блок этапа 1 — без цепочек
        # (они напечатаны ниже отдельными строками) и без рекомендаций (это
        # подсказка прокурору, ИИ она не нужна).
        answer1 = answer_for_context(case, "1")
        if answer1:
            lines.append(f"Ответ ИИ по {steps.caption_dative_of(1).lower()}:")
            lines.append(answer1)
        lines.append("")
    if decree:
        # v83: нумерация раздела — как в окне «Постановление Прокурора».
        # v87.1 (работа над ошибками): прежнее «первая строка заявки остаётся
        # в служебной нумерации клиента» устарело — с v87 первая строка заявки
        # надзорного режима печатается в нумерации окна («ЗАЯВКА НА
        # ПОСТАНОВЛЕНИЕ ПРОКУРОРА (этап 1.1) — ДОКУМЕНТ»), и противоречие
        # сбивало ИИ («этап 2.1» при задании про подэтап 1.1).
        # v89 (решение пользователя `row_numbered`): узел «1» этого режима —
        # «Шаг 1 — Описание ситуации», поэтому цепочка ИИ идёт Шагами 2…N+1, а
        # «Дело» — Шаг N+2. Нумерация окна и заявки теперь одна в обоих
        # функциях окна «Документы».
        lines.append("НОМЕРА ШАГОВ В ЭТОЙ ЗАЯВКЕ — сквозные, как в окне "
                     "«Постановление по ситуации»: «Шаг 1» — описание ситуации "
                     f"{actor_ins} (постановления по этому шагу нет), «Шаг 2», "
                     "«Шаг 3», … — твои постановления по существу, а последний "
                     "шаг — «Дело». Шага принятия обращения и шага завершения "
                     "обращения в этом режиме нет: сотрудник действует в "
                     "рамках своих полномочий, а цепочку и её первый шаг "
                     "назвал ты по описанию ситуации. Первая строка заявки, "
                     "метки раундов уточнения и названия постановлений — в "
                     "этой же нумерации шагов; служебной нумерации клиента "
                     "(«2.1», «2.2») и слов «этап 2», «этап 3» в заявке и в "
                     "ответе нет.")
        lines.append("")
    elif state != STATE_ACCEPT:
        return "\n".join(lines).rstrip() + "\n"
    chains = chain_progress(case)
    if chains:
        # v88 (`keep_chain_variants`): варианты цепочки с буквами остаются —
        # прокурор выбирает вариант, а шаги внутри нумеруются сквозной
        # нумерацией окна.
        lines.append("ВАРИАНТЫ ЦЕПОЧКИ ШАГОВ:")
        for row in chains:
            mark = "◀ активная" if row["active"] else ""
            note = (" — адаптивный вариант: пересобирается по новым сведениям"
                    if str(row["letter"]) == ADAPTIVE_LETTER else "")
            lines.append(f"  {row['letter']}) {row['title']} — пройдено "
                         f"{row['done']} из {row['total']}{note} {mark}".rstrip())
        lines.append("")
    for step in _plan(case):
        number = int(step.get("n") or 0)
        node = case.work_node(f"2.{number}")
        answer = answer_for_context(case, f"2.{number}")
        user_input = str(node.get("input", "") or "").strip()
        if not answer and not user_input:
            continue
        # v88 (`flat_chain`, `ai_named_steps`): шаг — в сквозной нумерации,
        # название постановления и вид деятельности — дословно из ответа ИИ.
        lines.append(f"{steps.caption_by_case(case, f'2.{number}').upper()} — "
                     f"{steps.step_title(case, f'2.{number}')}"
                     f"{' (выполнен)' if node.get('done') else ''}")
        activity = steps.step_activity(case, f"2.{number}")
        if activity:
            lines.append(f"  Вид деятельности: {activity}")
        # Поле 1 текущего узла отдельно и целиком печатает заявка (node_request),
        # поэтому в контексте его не дублируем.
        if user_input and f"2.{number}" != str(current):
            lines.append("  Что стало известно: " + _short(user_input))
        if node.get("stale"):
            lines.append(f"  ВНИМАНИЕ: ввод {actor_gen} изменён после ответа ИИ.")
        if answer:
            lines.append("  Ответ ИИ:")
            for line in answer.splitlines():
                lines.append("    " + line)
        lines.append("")
    node3 = case.work_node("3")
    if not decree and (node3.get("input") or node3.get("answer")):
        lines.append(f"{steps.caption_by_case(case, '3').upper()} — "
                     f"{steps.step_title(case, '3')}")
        if node3.get("input"):
            lines.append(f"  Что ввёл {actor_gen}: " + str(node3["input"]).strip())
        answer3 = answer_for_context(case, "3")
        if answer3:
            lines.append("  Ответ ИИ:")
            for line in answer3.splitlines():
                lines.append("    " + line)
        lines.append("")
    # v68 (решение пользователя `separate`): ответы раундов уточнения идут
    # отдельным разделом — они НЕ заменяют поле «Что стало известно», поэтому
    # документ подэтапа не устаревает, а ИИ получает и вопросы, и ответы.
    for block in clarify_context_lines(case):
        lines.append(block)
    reason = adaptive_reason(case)
    if reason:
        lines.append("ПОВОД ПЕРЕСОБРАТЬ ОСТАТОК ЦЕПОЧКИ (адаптивный вариант): "
                     + reason)
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


# --------------------------------------------------------------------------- #
#  Человеческий вид поля 2 (ответ ИИ) — как в документе
# --------------------------------------------------------------------------- #

#: Поля документа в порядке постановления.
DOC_FIELDS: tuple = (
    ("doc_number", "Номер постановления"),
    ("doc_date", "Дата"),
    ("doc_type", "Вид документа"),
    ("author_name", "Постановление вынес"),
    ("author_rank", "Должность"),
    ("author_id", "Удостоверение прокурора"),
    ("city", "Город"),
    ("applicant", "Заявитель"),
    ("applicant_id", "ID заявителя"),
    ("appeal_date", "Дата обращения"),
    ("subject", "Предмет обращения"),
    ("offender", "В отношении"),
    ("offender_id", "Удостоверение"),
    ("offender_department", "Отдел сотрудника"),
    ("event_datetime", "Дата и время события"),
    ("event_place", "Место события"),
    ("evidence", "Доказательства"),
    ("violation_act", "Нарушенный акт"),
    ("violation_clause", "Пункт нарушения"),
    ("legal_basis", "Нормативное основание"),
    ("penalty", "Взыскание"),
)


def pretty_answer(doc, raw: str = "") -> str:
    """Ответ ИИ «по-человечески»: шапка документа, УСТАНОВИЛ, ПОСТАНОВИЛ.

    Пользователь: «сделай, чтобы пользователь не мог менять информацию в поле
    2, а только смотреть, располагай информацию в поле 2 в понятном виде без
    `"author_name": "Marcus Nomad"`, а как она должна стоять в документе».
    """
    lines: list = []
    values = {}
    if doc is not None:
        try:
            values = doc.to_dict()
        except Exception:
            values = {}
    for key, label in DOC_FIELDS:
        value = str(values.get(key, "") or "").strip()
        if value:
            lines.append(f"{label}: {value}")
    established = str(values.get("established", "") or "").strip()
    resolved = str(values.get("resolved", "") or "").strip()
    if established:
        lines.append("")
        lines.append("УСТАНОВИЛ:")
        lines.append(established)
    if resolved:
        lines.append("")
        lines.append("ПОСТАНОВИЛ:")
        lines.append(resolved)
    if lines:
        return "\n".join(lines)
    # Документ не разобран — показываем сам ответ ИИ без технических пометок.
    text = str(raw or "")
    for junk in ("===ПОСТАНОВЛЕНИЕ===", "===КОНЕЦ ПОСТАНОВЛЕНИЯ===",
                 "===КОНЕЦ ОТВЕТА==="):
        text = text.replace(junk, "")
    # v86 (п.1): тот же номер под другим названием второй раз не печатаем.
    return gdata.drop_repeated_id_label_lines(text).strip()
