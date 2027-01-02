"""dossier.py — итоговое «Дело» по обращению: DJA-номер, PNG и HTML (v72).

Основание — архив пользователя «По новым документам.7z»: образец итогового
документа дела `Копия DJA-15112026-DG.docx` (Department of Justice of the
state of Сан-Андреас, делопроизводство DJA-16112026DG-01, разделы I–VI,
включая «Материалы дела» со ссылками) и запрос ордера (см. `warrant_law`).
Решения пользователя: `after_stage3` (дело собирается после итогового
постановления этапа 3), `ai_like_now` (текст пишет ИИ по заявке, как
постановления), `system_browser` (читаемая страница дела — HTML-файл со
кликабельными ссылками, открывается системным браузером).

Ключевые элементы образца, которые живут и в нашем деле:

* номер делопроизводства `DJA-<ДДММГГГГ><инициалы прокурора>-<NN>`;
* «Дело направляется в: …» и нейтральная строка о лицах и статусах связанных производств;
* I. ОБЩИЕ СВЕДЕНИЯ (орган, должностное лицо, дата и время возбуждения);
* II. ПРЕАМБУЛА (от первого лица прокурора);
* III. УСТАНОВЛЕННЫЕ ОБСТОЯТЕЛЬСТВА (хронология с датами и временем) + правовая оценка
  и позиция по наказанию;
* IV. ПРАВОВАЯ ОЦЕНКА ДЕЙСТВИЙ (нормы и квалификация по ветвям);
* V. ИТОГОВЫЕ ПРОЦЕССУАЛЬНЫЕ РЕШЕНИЯ (по каждой связанной ветви отдельно);
* VI. ОБВИНИТЕЛЬНОЕ ЗАКЛЮЧЕНИЕ — только при сохранённом завершённом выданном
  акте, который прямо его утверждает, либо по уголовной ветви с явным флагом
  готовности к передаче; доказательства затем VII, иначе они остаются VI;
* раздел доказательств из ручной формы материалов;
* «Разработал / подпись / дата».

Оформление — НАШ стиль: бланк Офиса Генерального прокурора (герб, шапка,
выключка по ширине, колонтитул «стр. N из M»), а не вёрстка docx. В PNG
ссылки печатаются текстом (бумага не кликается), а рядом кладётся страница
`<номер>.html` (v78: имя — только номер делопроизводства,
`DJA-02122026JR-01.html`), где каждая ссылка раздела VI — `<a href>`: это и
есть «читаемая страница Дела, чтобы в ней можно было открывать ссылки».

v99: раздел «VI. МАТЕРИАЛЫ ДЕЛА» строится только из записей статической
формы, введённых пользователем. Адреса из ответа ИИ и иной памяти дела в этот
раздел не переносятся.
"""

from __future__ import annotations

import base64
import hashlib
import html
import re
from datetime import datetime
from pathlib import Path

import doc_render as render
import gov_modes as modes   # v87.1: режим окна — на уровне модуля (см. ниже)
import workflow_core
import gov_steps as gsteps   # v88 (`flat_chain`): сквозные номера шагов
import ogp_stages   # v86: раздел «УТОЧНЕНИЯ …» в заявке итогового дела
import production_registry

#: Границы блока дела в ответе ИИ (как `===УТОЧНЕНИЕ ЭТАПА===` у уточнения).
DOSSIER_START = "===ДЕЛО==="
DOSSIER_END = "===КОНЕЦ ДЕЛА==="

#: Квалификация и применимые нормы остаются отдельным полем ответа ИИ,
#: но печатаются подразделом IV, а не самостоятельной главой.
CHARGES_KEY = "charges"
CHARGES_TITLE = "КВАЛИФИКАЦИЯ И ПРИМЕНИМЫЕ НОРМЫ"
CHARGES_LABEL = CHARGES_TITLE + ":"

#: v80 (решение `ai_decides`): нужно ли «Дело», говорит ИИ в ответе последнего
#: постановления — строкой-признаком, а не догадкой клиента.
NEED_MARKER = "ИТОГОВОЕ ДЕЛО:"
AS_NEED_MARKER = "ОРДЕР AS:"
NEED_YES = ("нужно", "требуется", "да", "сформировать", "необходимо")
NEED_NO = ("не нужно", "не требуется", "нет", "не формировать")

#: Порог объёма материалов цепочки, выше которого «Дело» делится на части
#: (v80, решение `fixed_parts_by_size`). Части — разделами, а не страницами.
PART_THRESHOLD = 12000

#: Форма после предлога «по» в заголовке заявки «Дела» (v80): их ровно две,
#: склонять на месте не нужно. Ключ — режим окна (`gov_modes.normalize`).
REQUEST_CASE_DATIVE: dict = {"review": "ОБРАЩЕНИЮ", "decree": "ПОСТАНОВЛЕНИЮ"}

#: Порядок разделов ответа ИИ: метка → ключ поля.
SECTIONS: tuple = (
    ("Номер делопроизводства:", "number"),
    ("Дело направляется в:", "directed"),
    ("Дата дела:", "date"),
    ("Лица, в отношении которых ведутся производства:", "defendants"),
    ("Обвиняемые:", "defendants"),  # legacy response compatibility
    ("I. ОБЩИЕ СВЕДЕНИЯ:", "general"),
    ("II. ПРЕАМБУЛА:", "preamble"),
    ("III. УСТАНОВЛЕННЫЕ ОБСТОЯТЕЛЬСТВА:", "course"),
    ("III. ХОД РАССЛЕДОВАНИЯ:", "course"),
    ("IV. ПРАВОВАЯ ОЦЕНКА ДЕЙСТВИЙ:", "legal"),
    ("V. ИТОГОВЫЕ ПРОЦЕССУАЛЬНЫЕ РЕШЕНИЯ:", "decisions"),
    ("V. ОБВИНИТЕЛЬНОЕ ЗАКЛЮЧЕНИЕ:", "decisions"),  # legacy v114 alias
    ("VI. ОБВИНИТЕЛЬНОЕ ЗАКЛЮЧЕНИЕ:", "indictment"),
    ("VI. ОБВИНИТЕЛЬНОЕ ЗАКЛЮЧЕНИЕ", "indictment"),
    ("VII. ОБВИНИТЕЛЬНОЕ ЗАКЛЮЧЕНИЕ:", "indictment"),
    (CHARGES_LABEL, CHARGES_KEY),
    ("СТАТЬИ ОБВИНЕНИЯ:", CHARGES_KEY),  # legacy response compatibility
    ("VI. ДОКАЗАТЕЛЬСТВА:", "materials"),
    ("VII. ДОКАЗАТЕЛЬСТВА:", "materials"),
    ("VI. МАТЕРИАЛЫ ДЕЛА:", "materials"),  # v114 compatibility
    ("VII. МАТЕРИАЛЫ ДЕЛА:", "materials"),
    ("Разработал:", "author"),
)

#: Поля, приходящие от ИИ; решения и заключение — разные документы.
SECTION_KEYS: tuple = ("number", "directed", "date", "defendants", "general",
                       "preamble", "course", "legal", "decisions", "indictment",
                       CHARGES_KEY, "materials", "author", "materials_links")

#: Минимальная нейтральная часть; обвинительное заключение условно.
REQUIRED_SECTIONS: tuple = ("general", "preamble", "course", "legal",
                            "decisions")

SECTION_TITLES: dict = {
    "general": "I. ОБЩИЕ СВЕДЕНИЯ",
    "preamble": "II. ПРЕАМБУЛА",
    "course": "III. УСТАНОВЛЕННЫЕ ОБСТОЯТЕЛЬСТВА",
    "legal": "IV. ПРАВОВАЯ ОЦЕНКА ДЕЙСТВИЙ",
    "decisions": "V. ИТОГОВЫЕ ПРОЦЕССУАЛЬНЫЕ РЕШЕНИЯ",
    "indictment": "VI. ОБВИНИТЕЛЬНОЕ ЗАКЛЮЧЕНИЕ",
    CHARGES_KEY: CHARGES_TITLE,
    "materials": "VI. ДОКАЗАТЕЛЬСТВА",
}

#: Модель дела: главу VI заключения вставляет только разрешённая уголовная
#: ветвь; номер доказательств зависит от наличия этой главы.
SECTION_ORDER: tuple = ("general", "preamble", "course", "legal", "decisions",
                        "indictment")

#: v80 (пункт 3, решение `ai_gives`): ИИ присылает пару «текст-якорь + адрес»
#: маркером `[[текст-якорь|https://…]]`, а клиент подставляет её в текст. Так
#: ссылка стоит ВНУТРИ текста (и в «Материалах дела» тоже), а не голым адресом.
PAIR_START = "[["
PAIR_END = "]]"
PAIR_SEP = "|"
LINK_PAIR_RE = re.compile(
    r"\[\[\s*([^|\[\]]+?)\s*\|\s*(https?://[^\s\[\]|]+?)\s*\]\]",
    re.IGNORECASE)

#: v81 (`anchor_or_nothing`): пара с ЛЮБЫМ адресом, включая домен без схемы
#: (`[[видеозаписью заявителя|youtube.com]]`). Такой адрес ссылкой не считаем:
#: в тексте остаётся только якорь, без маркера и без выдуманного `https://`.
PAIR_ANY_RE = re.compile(
    r"\[\[\s*([^|\[\]]+?)\s*\|\s*([^\s\[\]|]+?)\s*\]\]",
    re.IGNORECASE)
_SCHEME_RE = re.compile(r"^https?://", re.IGNORECASE)

_LINK_RE = re.compile(r"https?://[^\s<>\"')\]]+", re.IGNORECASE)
_NUMBER_RE = re.compile(
    r"^DJA-\d{8}[A-ZА-ЯЁ]{1,4}-\d{2,}(?:-(?:УГ|УК|АД|К))?$", re.IGNORECASE)

#: v92 (пункты 4 и 20 «Обратная связь.docx» выгрузки «Постановление_92.7z»:
#: «не спрашивал ссылки на страницы … не приложил ссылку видеофиксаци», «нету
#: содержимого и нету ссылки на видеофиксацию»): прокурор отвечает адресом БЕЗ
#: схемы — «docossum.com/document/4cml0Y2bbQ5a…», «www.youtube.com/watch?v=…».
#: Прежний `_LINK_RE` такие адреса не видел, поэтому список ссылок дела
#: оставался пустым и раздел «VI. МАТЕРИАЛЫ ДЕЛА» печатался без `<a href>`.
#: Голый домен ищем строго: доменное имя с точкой и настоящим доменом верхнего
#: уровня (список ниже), не внутри другого адреса (отрицательный просмотр
#: назад) и не в служебных именах файлов — «case.json», «ИИ-поля.json»,
#: «0001-1 — Шаг 2 — стр. 1.png», «DJA-11122026JR-01.html» доменами не
#: считаются: их расширения в список не входят.
#: Правило v81 `anchor_or_nothing` при этом не тронуто: пара
#: «[[видеозаписью заявителя|youtube.com]]» ссылкой по-прежнему НЕ становится
#: и «https://» в тексте не выдумывается — схема добавляется только в СПИСОК
#: ссылок дела (`materials_links`), из которого HTML берёт `href`.
_LINK_TLD = ("ru", "рф", "com", "net", "org", "gov", "edu", "mil", "int",
             "info", "biz", "io", "su", "me", "tv", "app", "dev", "online",
             "site", "shop", "pro", "cloud", "live", "video", "photo")
_BARE_LINK_RE = re.compile(
    r"(?<![\w@./\\-])"
    r"((?:[a-z0-9а-яё](?:[a-z0-9а-яё-]{0,61}[a-z0-9а-яё])?\.)+"
    r"(?:" + "|".join(_LINK_TLD) + r"))"
    r"((?:/[^\s<>\"')\]|]*)?)",
    re.IGNORECASE)


def bare_links(text) -> list:
    """Адреса без схемы из текста: «docossum.com/x» → «https://docossum.com/x»."""
    found: list = []
    for match in _BARE_LINK_RE.finditer(str(text or "")):
        host = str(match.group(1) or "").strip().rstrip(".,;:")
        path = str(match.group(2) or "").strip().rstrip(".,;:")
        if not host:
            continue
        link = "https://" + host + path
        if link not in found:
            found.append(link)
    return found


def collect_links(*texts: str) -> list:
    """Ссылки из текстов дела (обращение, факты, ответы ИИ) без дублей.

    v92: вместе с полными адресами (`https://…`) собираются и голые домены
    прокурора — они приводятся к `https://`, поэтому одна и та же ссылка,
    написанная со схемой и без неё, в список попадает один раз.
    """
    seen: list = []
    for text in texts:
        source = str(text or "")
        for match in _LINK_RE.finditer(source):
            link = match.group(0).rstrip(".,;:")
            if link not in seen:
                seen.append(link)
        # v92: голый домен, которого в списке ещё нет (ни полным адресом, ни
        # другой записью того же домена).
        for link in bare_links(source):
            if link in seen:
                continue
            tail = link[len("https://"):]
            if any(str(item).rstrip("/") == link.rstrip("/")
                   or tail in str(item) for item in seen):
                continue
            seen.append(link)
    return seen


def link_pairs(text) -> list:
    """Пары «текст-якорь + адрес» из текста: [(якорь, адрес), …] (v80).

    Маркер пары — `[[текст-якорь|https://…]]`. Якорь обязателен: голый адрес
    внутри маркера смысла не имеет — он и так становится ссылкой.
    """
    pairs: list = []
    for match in LINK_PAIR_RE.finditer(str(text or "")):
        anchor = str(match.group(1) or "").strip()
        url = str(match.group(2) or "").strip().rstrip(".,;:")
        if anchor and url and (anchor, url) not in pairs:
            pairs.append((anchor, url))
    return pairs


def _bare_urls(text: str) -> list:
    """Куски текста без маркеров: голый адрес становится своим якорем."""
    out: list = []
    cursor = 0
    for match in _LINK_RE.finditer(str(text or "")):
        if match.start() > cursor:
            out.append((text[cursor:match.start()], None))
        link = match.group(0).rstrip(".,;:")
        out.append((link, link))
        cursor = match.end()
    out.append((text[cursor:], None))
    return out


def split_pairs(line: str) -> list:
    """Строка на куски: [(текст, адрес или None), …] (v80).

    Кусок с адресом — это текст-якорь: в HTML он станет `<a href>`, а в PNG
    напечатается якорем со сноской. Голые адреса без маркера тоже попадают в
    список (якорь равен адресу), поэтому прежние ответы ИИ остаются рабочими.
    """
    out: list = []
    cursor = 0
    text = str(line or "")
    for match in PAIR_ANY_RE.finditer(text):
        if match.start() > cursor:
            out.extend(_bare_urls(text[cursor:match.start()]))
        anchor = match.group(1).strip()
        url = match.group(2).strip().rstrip(".,;:")
        if _SCHEME_RE.match(url):
            out.append((anchor, url))
        elif anchor:
            # v81 (`anchor_or_nothing`): адреса нет — печатаем якорь текстом,
            # без маркера и без ссылки («либо гиперссылка, либо никак иначе»).
            out.append((anchor, None))
        cursor = match.end()
    if cursor < len(text):
        out.extend(_bare_urls(text[cursor:]))
    return [(chunk, url) for chunk, url in out
            if str(chunk or "").strip() or url]


def inline_html(line: str) -> str:
    """Строка в HTML: текст экранирован, ссылки — `<a href>` ВНУТРИ текста.

    v80 (пункт 3): «не чистую ссылку, а ссылку в тексте» — подписью ссылки
    идёт текст-якорь из пары ИИ, адрес остаётся в `href`.
    """
    out: list = []
    for chunk, url in split_pairs(line):
        if url:
            out.append(
                '<a href="' + html.escape(url, quote=True) + '" target="_blank" '
                'rel="noopener">' + html.escape(str(chunk)) + "</a>")
        else:
            out.append(html.escape(str(chunk)))
    return "".join(out)


def inline_plain(line: str, marks: dict) -> str:
    """Строка для PNG: якорь остаётся в тексте, адрес — сноской `[N]`.

    Бумага не кликается, поэтому полный адрес печатается один раз — в списке
    сносок после раздела «VI. МАТЕРИАЛЫ ДЕЛА» (`link_notes`) под тем же
    номером.
    """
    out: list = []
    for chunk, url in split_pairs(line):
        text = str(chunk or "")
        if not url:
            out.append(text)
            continue
        # Номер сноски общий для текста и для списка адресов.
        number = marks.setdefault(url, len(marks) + 1)
        out.append(text + " [" + str(number) + "]")
    return "".join(out)


def link_notes(marks: dict) -> list:
    """Строки сносок «[N] адрес» по порядку появления ссылок в тексте (v80)."""
    rows = sorted(((number, url) for url, number in marks.items()),
                  key=lambda row: row[0])
    return ["[" + str(number) + "] " + url for number, url in rows]


def dossier_links(fields: dict) -> list:
    """Все адреса «Дела»: пары в тексте разделов + раздел «Материалы» (v80)."""
    seen: list = []
    keys = list(SECTION_ORDER) + [CHARGES_KEY, "materials"]
    for key in keys:
        for _anchor, url in link_pairs(str((fields or {}).get(key, "") or "")):
            if url not in seen:
                seen.append(url)
    for url in collect_links(str((fields or {}).get("materials", "") or "")):
        if url not in seen:
            seen.append(url)
    return seen


#: Короткая строка-подзаголовок из образца: «Объективная сторона:»,
#: «3.4. Проверка показаний:» (наполнение `CF-IB-1002.pdf`).
SUBSECTION_MAX = 72
#: v80: двоеточие на конце обязательно — строка с точкой («Выражена в
#: превышении полномочий.») это предложение, а не подзаголовок.
_SUBSECTION_RE = re.compile(
    r"^(?:\d{1,2}(?:\.\d{1,2})?[).]?\s*)?[A-ZА-ЯЁ][^.:;\n]*:$")


def is_subsection(line) -> bool:
    """Похожа ли строка на подзаголовок раздела, а не на предложение (v80).

    Подзаголовок короткий, начинается с заглавной буквы или с номера пункта
    образца («3.4.») и заканчивается двоеточием или точкой; признаков
    предложения (запятая, тире, вторая точка) в нём нет. Так наполнение
    образца ложится в наш бланк: подразделы печатаются подзаголовками.
    """
    text = str(line or "").strip()
    if not text or len(text) > SUBSECTION_MAX or not text.endswith(":"):
        return False
    if not _SUBSECTION_RE.match(text):
        return False
    body = re.sub(r"^\d{1,2}(?:\.\d{1,2})?[).]?\s*", "", text).rstrip(":")
    # Предложение с запятыми, тире или второй точкой — не подзаголовок.
    if "," in body or "—" in body or "." in body:
        return False
    return bool(body)


def subsection_title(line) -> str:
    """Подзаголовок без завершающего двоеточия или точки (v80)."""
    return str(line or "").strip().rstrip(":.").strip()


def as_needed_from_answer(text) -> str:
    """Require explicit criminal confirmation and an exact AS decision marker."""
    criminal = ""
    warrant = ""
    for line in str(text or "").splitlines():
        match = re.fullmatch(
            r"\s*УГОЛОВНОЕ\s+ДЕЛО\s*:\s*(подтверждено|не подтверждено)\s*[.!]?\s*",
            line, re.IGNORECASE)
        if match:
            criminal = ("yes" if match.group(1).casefold() == "подтверждено"
                        else "no")
            continue
        match = re.fullmatch(
            r"\s*ОРДЕР\s+AS\s*:\s*(нужно|не нужно)\s*[.!]?\s*",
            line, re.IGNORECASE)
        if match:
            warrant = "yes" if match.group(1).casefold() == "нужно" else "no"
    if criminal == "no" or warrant == "no":
        return "no"
    if criminal == "yes" and warrant == "yes":
        return "yes"
    return ""


def dossier_needed_from_answer(text) -> str:
    """Нужно ли итоговое «Дело» — по ответу ИИ (v80, решение `ai_decides`).

    ИИ печатает строку «ИТОГОВОЕ ДЕЛО: нужно» (или «не нужно») в ответе
    последнего постановления — при наличии уголовной ответственности или иной
    необходимости. Пустая строка — признака нет, тогда остаётся прежняя
    логика (дело собирается после последнего постановления, как в v72–v79).
    """
    def _classify(tail: str) -> str:
        tail = tail.strip().lower().rstrip(".!")
        if not tail:
            return ""
        for word in NEED_NO:
            if tail.startswith(word):
                return "no"
        for word in NEED_YES:
            if word in tail:
                return "yes"
        return ""

    for line in str(text or "").splitlines():
        stripped = line.strip()
        if not stripped.upper().startswith(NEED_MARKER):
            continue
        verdict = _classify(stripped[len(NEED_MARKER):])
        if verdict:
            return verdict
    # v87 (`drop_marker_inline`): маркер мог прийти не отдельной строкой, а
    # хвостом строки пункта — тогда префиксный поиск его не видел.
    match = re.search(r"ИТОГОВОЕ\s+ДЕЛО:\s*([^\n.!]*)", str(text or ""),
                      re.IGNORECASE)
    if match:
        return _classify(match.group(1))
    return ""


def parse_dossier(text: str) -> dict:
    """Разбор блока `===ДЕЛО=== … ===КОНЕЦ ДЕЛА===` в словарь полей.

    Пустой словарь — блока нет или в нём ни одного раздела: заявка уходит
    повторно, а прокурор видит честный статус (как у кривого блока уточнения).
    Разделы многострочные: строки до следующей метки принадлежат текущему.
    """
    raw = str(text or "").replace("\r\n", "\n")
    start = raw.find(DOSSIER_START)
    if start < 0:
        return {}
    tail = raw[start + len(DOSSIER_START):]
    end = tail.find(DOSSIER_END)
    body = tail[:end] if end >= 0 else tail
    fields: dict = {key: "" for _label, key in SECTIONS}
    current = ""
    buffer: list = []
    for line in body.splitlines():
        stripped = line.strip()
        label = next((item for item in SECTIONS
                      if stripped.upper().startswith(item[0].upper())), None)
        if label:
            if current:
                fields[current] = "\n".join(buffer).strip()
            current = label[1]
            rest = stripped[len(label[0]):].strip()
            buffer = [rest] if rest else []
            continue
        if current:
            buffer.append(line.rstrip())
    if current:
        fields[current] = "\n".join(buffer).strip()
    if not any(fields.values()):
        return {}
    fields["materials_links"] = collect_links(fields.get("materials", ""))
    return normalize_dossier_fields(fields)


def normalize_dossier_fields(fields: dict | None) -> dict:
    """Keep saved v114 dossiers neutral after the VI field is repurposed.

    Before v115, the internal ``indictment`` key stored chapter V process
    decisions. New data stores those in ``decisions`` and reserves
    ``indictment`` for the conditional criminal document. A legacy dict without
    ``decisions`` is therefore migrated in memory, never re-labelled as an
    indictment.
    """
    result = dict(fields or {})
    if "decisions" not in result:
        result["decisions"] = str(result.get("indictment", "") or "")
        result["indictment"] = ""
    result.setdefault("indictment", "")
    result.setdefault("charges", "")
    return result


def materials_title(fields: dict | None) -> str:
    """Number evidence after the optional criminal conclusion, without gaps."""
    normalized = normalize_dossier_fields(fields)
    has_indictment = bool(str(normalized.get("indictment", "") or "").strip())
    return "VII. ДОКАЗАТЕЛЬСТВА" if has_indictment else "VI. ДОКАЗАТЕЛЬСТВА"


def _section_body(fields: dict, key: str) -> str:
    text = str(fields.get(key, "") or "").strip()
    if key == "legal":
        charges = str(fields.get(CHARGES_KEY, "") or "").strip()
        if charges:
            text = (text + "\n\n" if text else "") + CHARGES_TITLE + ":\n" + charges
    return text


def manual_material_rows(case) -> list:
    """Материалы главы «Доказательства» только из ручной формы «Уточнение дела».

    Строка формы имеет вид «подпись: https://…». История уточнений и ответы
    ИИ сюда не обходятся. Записи, импортированные в старых версиях из истории
    ИИ (`imported_from_clarify`), не считаются подтверждёнными материалами.
    """
    row = getattr(case, "dossier_links", None) or {}
    if row.get("imported_from_clarify") or row.get("skipped"):
        return []
    out: list = []
    seen_rows: set = set()
    for raw in row.get("lines") or []:
        line = str(raw or "").strip()
        if not line:
            continue
        urls = [match.group(0).rstrip(".,;:") for match in _LINK_RE.finditer(line)]
        if len(urls) != 1:
            continue
        url = urls[0]
        caption = line[:line.find(url)].strip().rstrip(" :—–-")
        material = f"{caption}: {url}"
        # Один адрес может намеренно сопровождать разные страницы/материалы.
        # Убираем только повтор одной и той же пары подпись+адрес, а не все
        # следующие записи с таким же href.
        if not caption or not url or material in seen_rows:
            continue
        seen_rows.add(material)
        out.append(material)
    return out


def manual_materials_text(case) -> str:
    """Доказательства — строго пользовательские строки формы для HTML-ссылок."""
    return "\n".join(manual_material_rows(case))


def strip_ai_urls(fields: dict) -> dict:
    """Удалить URL, которые ИИ мог вставить в текст полей итогового дела.

    Ссылки в главе доказательств не берутся из ответа: далее поле целиком
    заменяется ручными строками формы. В остальных полях сохраняются
    подписи маркеров-якорей, а адреса удаляются.
    """
    if not isinstance(fields, dict):
        return fields
    for key, value in list(fields.items()):
        if key == "materials_links" or not isinstance(value, str):
            continue
        text = LINK_PAIR_RE.sub(lambda match: match.group(1).strip(), value)
        text = _LINK_RE.sub("", text)
        text = re.sub(r"[ \t]{2,}", " ", text)
        text = re.sub(r"[ \t]+([,.;:])", r"\1", text)
        fields[key] = text
    fields["materials_links"] = []
    return fields


def dossier_number_ok(number: str) -> bool:
    """Номер делопроизводства похож на образец (`DJA-16112026DG-01`)."""
    return bool(_NUMBER_RE.match(str(number or "").strip()))


#: v91 (решение пользователя `dja_number_registry`, выгрузка
#: «Постановление_91.7z»: «он складывается от текущей даты, инициалов и
#: следующего свободного номера, можно ли как-то помнить свободный номер?»):
#: хвост номера делопроизводства — это ПОРЯДКОВЫЙ номер дела в разделе
#: каталога «Документы → Government» («DJA-11122026MN-01» → 1).
_SEQ_TAIL_RE = re.compile(r"-(\d{1,4})(?:-(?:УГ|УК|АД|К))?\s*$", re.IGNORECASE)


def seq_of(number: str) -> int:
    """Порядковый номер дела из хвоста `DJA-…-NN`; 0 — хвоста нет."""
    match = _SEQ_TAIL_RE.search(str(number or "").strip())
    return int(match.group(1)) if match else 0


def free_seq(used) -> int:
    """Первый свободный порядковый номер дела (v91, `dja_number_registry`).

    Замечание пользователя: «Если в Документ -> Goverment нету дел, то с 1,
    если дела уже есть то с первого свободного номера». Прежний порядок
    (v78, `global_seq`) брал максимум по журналу и прибавлял единицу: номер
    освобождённый (дело пересобрано, прежний номер снят) не возвращался в
    оборот, а пропуск в журнале рос навсегда. Здесь берётся МЕНЬШЕЕ
    свободное положительное число: дел нет — 1, заняты 1 и 2 — 3, заняты
    1 и 3 — 2.
    """
    taken = {int(value) for value in (used or ()) if int(value or 0) > 0}
    seq = 1
    while seq in taken:
        seq += 1
    return seq


#: Строка «Постановление вынес: Jonathan Raine» в напечатанном постановлении.
_AUTHOR_LINE_RE = re.compile(
    r"(?:Постановление\s+вынес|Прокурор)\s*[:—-]\s*"
    # Пробелы — только внутри строки: `\s` перевалил бы через перевод строки и
    # захватил следующее поле ответа («Постановление вынес: Jonathan Raine\n
    # Должность: …» дало бы «Jonathan Raine Должность», а инициалы — «JRD»).
    r"([A-ZА-ЯЁ][\w'’\-]*(?:[ \t]+[A-ZА-ЯЁ][\w'’\-]*)+)",
    re.IGNORECASE | re.UNICODE)

#: Слова-заголовки полей бланка: имя прокурора на них заканчивается.
_FIELD_WORD_RE = re.compile(
    r"\b(должность|дата|номер|вид|заголовок|удостоверение|звание|отдел"
    r"|нарушен\w*|основание|обстоятельства|доказательства|постановил"
    r"|копия|подпись|в\s+отношении)\b", re.IGNORECASE)


def case_memory_texts(case) -> list:
    """Тексты памяти дела: обращение, факты по этапам, решение прокурора (v78).

    Отдельная функция, потому что этот набор нужен и заявке дела, и
    самопроверке, и подстановке ссылок: ссылки прокурора живут именно здесь.
    """
    texts = []
    for name in ("appeal_raw", "facts_video", "facts_against", "facts_for",
                 "own_decision"):
        value = str(getattr(case, name, "") or "")
        if value.strip():
            texts.append(value)
    # v78: ответы этапов — напечатанные постановления дела. В них стоят и имя
    # прокурора («Постановление вынес: …»), и ссылки, которые ИИ мог назвать.
    for row in getattr(case, "work_nodes", []) or []:
        if isinstance(row, dict) and str(row.get("answer") or "").strip():
            texts.append(str(row.get("answer")))
    for chain in getattr(case, "work_chains", []) or []:
        if not isinstance(chain, dict):
            continue
        nodes = chain.get("nodes") or {}
        values = nodes.values() if isinstance(nodes, dict) else nodes
        for node in values:
            if isinstance(node, dict) and str(node.get("answer") or "").strip():
                texts.append(str(node.get("answer")))
    # v86 (п.3, решение `any_url_context`): ответы прокурора на уточнения —
    # тоже память дела. В выгрузке «Постановление_86.7z» прямая ссылка
    # «https://youtu.be/88HVoEYULf8» лежала в
    # `work_chains.0.nodes.2.1.clarify.rounds.0.answers.1.own`, а раздел
    # «VI. МАТЕРИАЛЫ ДЕЛА» собрался без ссылок: прежний обход брал только
    # `answer` узлов и пять полей формы.
    getter = getattr(case, "prosecutor_answer_rows", None)
    if callable(getter):
        try:
            for row in getter():
                value = str((row or {}).get("text") or "").strip()
                if value:
                    texts.append(value)
        except Exception:
            pass
    # Ответ раунда «Уточнение дела» (прямые ссылки, которые дал прокурор).
    try:
        for line in (getattr(case, "dossier_links", None) or {}).get("lines") or []:
            value = str(line or "").strip()
            if value:
                texts.append(value)
    except Exception:
        pass
    return texts


def clarify_answer_link_rows(case) -> list:
    """Ссылки из ответов прокурора на уточнения: (ссылка, строка-контекст).

    v86 (п.3, решение `any_url_context`): любой http/https адрес из ответов
    прокурора во ВСЕХ раундах «Уточнения» — без дублей и вместе со строкой, в
    которой он стоит (по ней клиент отличает две ссылки одного домена, а ИИ
    понимает, к какому материалу адрес относится).
    """
    rows: list = []
    seen: set = set()
    getter = getattr(case, "prosecutor_answer_rows", None)
    if not callable(getter):
        return rows
    try:
        answers = getter()
    except Exception:
        return rows
    for row in answers:
        text = str((row or {}).get("text") or "")
        if not text.strip():
            continue
        where = str((row or {}).get("label") or (row or {}).get("node") or "")
        question = str((row or {}).get("question") or "").strip()
        context = f"Уточнение {where}: {question} — {text}" if question else text
        for match in _LINK_RE.finditer(text):
            link = match.group(0).rstrip(".,;:")
            if link in seen:
                continue
            seen.add(link)
            rows.append((link, context))
    return rows


def memory_links(case) -> list:
    """Ссылки прокурора из памяти дела — без дублей, в порядке появления (v78)."""
    return collect_links(*case_memory_texts(case))


def memory_link_rows(case) -> list:
    """Ссылки памяти дела вместе со строкой, в которой они стоят: (ссылка, строка).

    Строка-контекст нужна, чтобы отличить две ссылки одного домена: в
    выгрузке «Постановление_78.7z» в разделе «VI. МАТЕРИАЛЫ ДЕЛА» было две
    строки «Видеозапись № 1 … youtube.com» и «Видеозапись № 2 … youtube.com»,
    а в обращении — «Видеозапись № 1: открыть запись. https://www.youtube.com/
    watch?v=DGFMUYgu6_g» и «Видеозапись № 2: … watch?v=DuOUcd8pPyY». Без
    контекста клиент не знал бы, какую из двух ссылок подставлять.
    """
    rows: list = []
    seen: set = set()
    for text in case_memory_texts(case):
        for line in str(text or "").splitlines():
            for match in _LINK_RE.finditer(line):
                link = match.group(0).rstrip(".,;:")
                if link in seen:
                    continue
                seen.add(link)
                rows.append((link, line.strip()))
    return rows


def _link_host(link: str) -> str:
    """Домен ссылки без схемы и «www.»: «https://www.youtube.com/x» → «youtube.com»."""
    text = re.sub(r"^https?://", "", str(link or "").strip(), flags=re.IGNORECASE)
    host = text.split("/", 1)[0].split("?", 1)[0].lower()
    return host[4:] if host.startswith("www.") else host


def _domain_key(value: str) -> str:
    """Домен для сравнения БЕЗ поддомена: «i.imgur.com» → «imgur.com» (v91).

    Решение пользователя `link_and_fix` по выгрузке «Постановление_91.7z»:
    «голый домен заменяется полным адресом из памяти дела (по совпадению
    домена)». Прокурор дал адрес «https://i.imgur.com/1K7Kq74.jpeg», а ИИ
    напечатал подпись «Фотофиксация удостоверения и опознавательного знака
    сотрудника: imgur.com» — прежнее сравнение `host in строке` поддомен не
    ловило, и строка оставалась в HTML текстом без ссылки.
    """
    host = _link_host(value)
    parts = [part for part in host.split(".") if part]
    if len(parts) > 2:
        return ".".join(parts[-2:]).lower()
    return host.lower()


def _words(text: str) -> set:
    """Значимые слова строки (для сравнения подписи ИИ и строки обращения)."""
    return {word for word in re.split(r"[^\w№]+", str(text or "").lower())
            if len(word) > 1}


def restore_material_links(fields: dict, case) -> int:
    """Подставляет полные ссылки прокурора в раздел «VI. МАТЕРИАЛЫ ДЕЛА» (v78).

    Замечание пользователя: «внутри Дело-DJA-…html нет действующих ссылок на
    материалы в „МАТЕРИАЛЫ ДЕЛА“, которые должны быть кликабельны. И обязаны
    предоставляться прокурором». Решение `restore_links`: строки ИИ остаются с
    его подписями, но голый домен («skrinshoter.ru», «youtube.com») заменяется
    полной ссылкой прокурора из обращения, видеофиксации, доводов или решения.
    Тогда в HTML ссылка становится кликабельной (`_html_with_links` печатает
    `<a href>` только для полного адреса), а в PNG печатается полный адрес
    текстом — бумага не кликается.

    Ссылка выбирается по домену, а среди нескольких ссылок одного домена — по
    совпадению слов подписи ИИ и строки памяти дела (см. `memory_link_rows`).
    Каждая ссылка подставляется один раз: две строки «youtube.com» получают две
    разные записи, а не одну и ту же.

    Возвращает число подставленных ссылок.
    """
    materials = str((fields or {}).get("materials", "") or "")
    if not materials.strip() or case is None:
        return 0
    rows = memory_link_rows(case)
    if not rows:
        return 0
    used: set = set()
    restored = 0
    dropped = 0
    lines_out: list = []
    for line in materials.splitlines():
        original = line
        stripped = line.strip()
        if not stripped or _LINK_RE.search(stripped):
            # Полная ссылка уже на месте — строку не трогаем.
            lines_out.append(original)
            if _LINK_RE.search(stripped):
                for match in _LINK_RE.finditer(stripped):
                    used.add(match.group(0).rstrip(".,;:"))
            continue
        # v91 (`link_and_fix`): голый домен строки — «imgur.com» в подписи
        # «Фотофиксация …: imgur.com». С ним сравниваются домены ссылок памяти
        # дела, поэтому адрес с поддоменом («https://i.imgur.com/…») находится.
        bare = CAPTION_HOST_RE.match(stripped)
        bare_key = _domain_key(bare.group("host")) if bare else ""
        candidates = []
        for index, (link, context) in enumerate(rows):
            if link in used:
                continue
            host = _link_host(link)
            if not host:
                continue
            if host not in stripped.lower() and not (
                    bare_key and bare_key == _domain_key(host)):
                continue
            score = len(_words(stripped) & _words(context))
            candidates.append((score, -index, link))
        if not candidates:
            # v91 (`link_and_fix`): полного адреса в памяти дела нет — домен
            # убирается из подписи. Строка «Фотофиксация …: imgur.com»
            # печаталась в HTML как адрес, который не открывается; подпись
            # материала остаётся, а несуществующего адреса в ней нет.
            if bare:
                lines_out.append(bare.group("caption").strip())
                dropped += 1
            else:
                lines_out.append(original)
            continue
        candidates.sort(reverse=True)
        link = candidates[0][2]
        host = _link_host(link)
        # Подставляется ТОТ текст, который стоит в строке: домен без поддомена
        # («imgur.com») заменяется полным адресом («https://i.imgur.com/…»).
        target = (bare.group("host")
                  if bare and bare_key == _domain_key(host) else host)
        pattern = re.compile(re.escape(target), re.IGNORECASE)
        new_line, count = pattern.subn(link, original, count=1)
        if count:
            used.add(link)
            restored += 1
            lines_out.append(new_line)
        else:
            lines_out.append(original)
    if restored or dropped:
        fields["materials"] = "\n".join(lines_out).strip()
        fields["materials_links"] = collect_links(fields["materials"])
    return restored


def complete_material_links(fields: dict, case) -> dict:
    """Раздел VI содержит каждую ссылку памяти дела ровно один раз (v93).

    Сначала убираются повторы одинакового полного URL в уже собранных строках,
    затем в конец VI добавляются отсутствующие ссылки из памяти дела. Это
    страховка от ответа ИИ с короткими доменами, неполным набором материалов
    или повтором одной страницы; подписи ИИ и постраничные строки сохраняются.
    Возвращает количество добавленных строк и снятых дубликатов.
    """
    if not isinstance(fields, dict) or case is None:
        return {"added": 0, "deduplicated": 0}
    raw_lines = [line.strip() for line in
                 str(fields.get("materials", "") or "").splitlines()
                 if line.strip()]
    lines: list = []
    seen: set = set()
    deduplicated = 0
    for line in raw_lines:
        found = [match.group(0).rstrip(".,;:")
                 for match in _LINK_RE.finditer(line)]
        if found and all(link in seen for link in found):
            deduplicated += len(found)
            continue
        duplicate_count = 0
        def keep_first(match):
            nonlocal duplicate_count
            raw = match.group(0)
            link = raw.rstrip(".,;:")
            suffix = raw[len(link):]
            if link in seen:
                duplicate_count += 1
                return suffix
            seen.add(link)
            return raw
        line = _LINK_RE.sub(keep_first, line)
        deduplicated += duplicate_count
        line = re.sub(r"\s{2,}", " ", line).strip(" \t—-:,;.")
        if line:
            lines.append(line)

    added = 0
    try:
        memory_rows = memory_link_rows(case)
    except Exception:
        memory_rows = []
    for link, _context in memory_rows:
        link = str(link or "").strip().rstrip(".,;:")
        if not link or link in seen:
            continue
        seen.add(link)
        added += 1
        lines.append(f"Материал дела (прямая ссылка {added}): {link}")
    fields["materials"] = "\n".join(lines).strip()
    fields["materials_links"] = collect_links(fields["materials"])
    return {"added": added, "deduplicated": deduplicated}


def prosecutor_from_case(case) -> str:
    """Имя прокурора из напечатанных постановлений дела (v78).

    Решение пользователя `template_first`: инициалы в номере дела берутся из
    имени прокурора, а имя известно из постановлений, которые уже напечатаны по
    этому обращению — в их бланке стоит строка «Постановление вынес: Jonathan
    Raine». В выгрузке «Постановление_78.7z» реквизиты этапа 1 имени не
    содержали (`intake_fields` без `author_name`), и номер дела получался с
    запасными инициалами «OGP» вместо «JR».
    """
    if case is None:
        return ""
    for text in case_memory_texts(case):
        for match in _AUTHOR_LINE_RE.finditer(text):
            name = re.sub(r"\s+", " ", str(match.group(1) or ""))
            # Если ИИ написал поля в одну строку, имя обрывается по заголовку
            # следующего поля: «Jonathan Raine Должность: Прокурор …» → имя.
            name = _FIELD_WORD_RE.split(name)[0].strip(" .,;:")
            # «Прокурор штата Сан-Андреас Jonathan Raine» — в группу попадает
            # только имя, а не должность: проверка на два слова это отсекает.
            if len(name.split()) >= 2 and not re.search(
                    r"штата|прокурор|сан-андреас|офис|удостоверение", name, re.IGNORECASE):
                return name
    return ""


def decree_against(case) -> str:
    """Лицо надзорного режима: «Major Donald Mythic (LSPD, ОПЗ № 1000)».

    v87.1 (работа над ошибками, `against_row`): в надзорном режиме обращения и
    заявителя нет, поэтому строка заявки итогового «Дела» говорит, В ОТНОШЕНИИ
    КОГО дело. Данные — те же, что у строки списка «Документ → Постановление
    Прокурора» (`gov_case.case_row`): лицо, подразделение и номер сотрудника
    из полей ответа ИИ. Один номер сотрудника печатается один раз.
    """
    if case is None:
        return ""
    fields = dict(getattr(case, "intake_fields", {}) or {})
    who = str(fields.get("subject_name", "") or "").strip()
    if not who:
        keyword = getattr(case, "keyword", None)
        if callable(keyword):
            try:
                who = str(keyword("subject_name") or "").strip()
            except Exception:
                who = ""
    dept = str(fields.get("subject_department", "") or "").strip()
    ident = str(fields.get("subject_id", "") or "").strip()
    tail = ", ".join(part for part in
                     (dept, f"ОПЗ № {ident}" if ident else "") if part)
    return f"{who} ({tail})" if who and tail else who


def case_applicant(case) -> str:
    """Заявитель обращения (v78).

    Прежняя строка `case.get("applicant_name") if hasattr(case, "get") else ""`
    всегда давала пустое значение: у дела прокурора (`gov_case.GovCase`) метода
    `get` нет, поэтому в заявке дела печаталось «Заявитель: » без имени.
    """
    if case is None:
        return ""
    getter = getattr(case, "get", None)
    if callable(getter):
        try:
            value = str(getter("applicant_name") or "").strip()
            if value:
                return value
        except Exception:
            pass
    try:
        value = str(case.keyword("applicant_name") or "").strip()
    except Exception:
        value = ""
    if value:
        return value
    try:
        import gov_case as gcase
        return str(gcase.parse_applicant(getattr(case, "appeal_raw", "")) or "").strip()
    except Exception:
        return ""


def append_production_summary(fields: dict, summary: str) -> dict:
    """Ensure verified linked branch records are present in the rendered file."""
    result = dict(fields or {})
    summary = str(summary or "").strip()
    if not summary:
        return result
    heading = "СВЯЗАННЫЕ ПРОИЗВОДСТВА — СОХРАНЁННЫЕ ЗАПИСИ:"
    course = str(result.get("course", "") or "").strip()
    if heading not in course:
        result["course"] = (course + "\n\n" if course else "") + heading + "\n" + summary
    return result


def _issued_chain_indictment(case) -> bool:
    """Check for a completed, rendered source-chain act approving an indictment.

    A reserved criminal number or a planned step title is not evidence. The
    legacy Government workflow is sufficient only when the saved completed
    node contains the actual formal act and its rendered document artifact.
    """
    if case is None or modes.is_ib(getattr(case, "mode", "")) \
            or modes.is_decree(getattr(case, "mode", "")):
        return False
    get_plan = getattr(case, "current_plan", None)
    try:
        plan = get_plan() if callable(get_plan) else (getattr(case, "work_plan", []) or [])
    except Exception:
        return False
    get_node = getattr(case, "work_node", None)
    for step in plan or []:
        if not isinstance(step, dict):
            continue
        try:
            number = int(step.get("n") or 0)
        except (TypeError, ValueError):
            continue
        if number < 1 or not bool(step.get("done")) or step.get("stale"):
            continue
        try:
            node = get_node(f"2.{number}") if callable(get_node) else {}
        except Exception:
            node = {}
        if not isinstance(node, dict):
            node = {}
        if not bool(node.get("done", step.get("done"))) or node.get("stale", step.get("stale")):
            continue
        body = str(node.get("answer") or step.get("answer") or "")
        folded = body.casefold()
        if ("постановление" not in folded
                or "уголовного дела" not in folded
                or "обвинительного заключения" not in folded):
            continue
        artifact = str(node.get("png") or step.get("png") or "").strip()
        document_number = str(node.get("doc_number") or step.get("doc_number") or "").strip()
        # The normal issue path marks a step done only after rendering; demand
        # a recorded artifact path or document number, never the plan alone.
        if artifact or document_number:
            return True
    return False


def indictment_section_required(case) -> bool:
    """Whether the final dossier must carry its separate indictment section."""
    if case is None:
        return False
    try:
        import production_cases
        if production_cases.final_dossier_indictment_ready(case):
            return True
    except Exception:
        pass
    return _issued_chain_indictment(case)


def _indictment_is_required(case) -> bool:
    return indictment_section_required(case)


def check_dossier(fields: dict, case=None) -> list:
    """Check the neutral core and, when gated, the criminal conclusion."""
    fields = normalize_dossier_fields(fields)
    notes: list = []
    number = str((fields or {}).get("number", "") or "").strip()
    if not number:
        notes.append("Номер делопроизводства пуст: в образце он вида "
                     "«DJA-16112026DG-01» (дата дела, инициалы прокурора, "
                     "порядковый номер).")
    elif not dossier_number_ok(number):
        notes.append(f"Номер делопроизводства «{number}» не похож на образец "
                     "«DJA-16112026DG-01».")
    required = list(REQUIRED_SECTIONS)
    if _indictment_is_required(case):
        required.append("indictment")
    missing = [SECTION_TITLES[key] for key in required
               if not str(fields.get(key, "") or "").strip()]
    if missing:
        notes.append("В деле не заполнены разделы: " + ", ".join(missing)
                     + ". Проверьте полноту перед передачей дела.")
    if not str((fields or {}).get("defendants", "") or "").strip():
        notes.append("Строка «Лица, в отношении которых ведутся производства» пуста: "
                     "из дела не видно, в отношении кого оно собрано.")
    links = list((fields or {}).get("materials_links") or [])
    if case is not None:
        # v99: проверяем только записи, сохранённые в ручной форме. Ссылки из
        # памяти, ответов ИИ и прочих уточнений не являются источником VI.
        manual_urls = collect_links(manual_materials_text(case))
        lost = [link for link in manual_urls if link not in links]
        if lost:
            notes.append("Ссылки из статической формы не попали в раздел "
                         f"«{materials_title(fields)}»: " + ", ".join(lost[:6]))
        material_row = getattr(case, "dossier_links", None) or {}
        explicitly_empty = bool(material_row.get("skipped"))
    else:
        explicitly_empty = False
    if (not links and not str((fields or {}).get("materials", "") or "").strip()
            and not explicitly_empty):
        notes.append(f"Раздел «{materials_title(fields)}» пуст: внесите материалы "
                     "в статическую форму или отметьте, что материалов нет.")
    return notes


#: Части большого «Дела» (v80, решение `fixed_parts_by_size`): разделы
#: делятся на три заявки, чтобы ИИ не обрезал текст на длинном деле, а клиент
#: в конце собирает одно единое «Дело». Служебные строки (номер, адресат,
#: дата, лица/статусы) идут только в первую часть.
PART_SECTIONS: tuple = (
    ("general", "preamble", "course"),
    ("legal", "decisions", "indictment", CHARGES_KEY),
    ("materials", "author"),
)

#: Заголовки частей в заявке — прокурор видит, что именно запрашивается.
PART_TITLES: tuple = (
    "часть 1 из 3: общие сведения, преамбула и ход расследования",
    "часть 2 из 3: правовая оценка, процессуальные решения и нормы",
    "часть 3 из 3: материалы дела и подпись",
)

#: v85 (п.2 «Обратная связь.docx», решение пользователя `fix_count_and_node`):
#: содержимое части БЕЗ числа частей. Подпись собирается по фактическому
#: `parts`, поэтому заявка, запись отложенной отправки и имя файла на диске
#: говорят одно и то же. Прежняя `PART_TITLES` печатала «из 3» всегда: в
#: выгрузке «Постановление_85.7z» дело делилось на две части, заявка и очередь
#: говорили «часть 1 из 3» / «часть 2 из 3», а на диск легли «Заявка (дело,
#: часть 1 из 2).txt» и «часть 2 из 2» — прокурор видел три разных счёта и не
#: понимал, дошло ли дело до конца.
PART_TITLE_BODIES: tuple = (
    "общие сведения, преамбула и ход расследования",
    "правовая оценка, процессуальные решения и нормы",
    "материалы дела и подпись",
)


def case_material_volume(case) -> int:
    """Объём материалов цепочки в знаках: им меряется деление «Дела» (v80)."""
    total = 0
    for text in case_memory_texts(case):
        total += len(str(text or ""))
    for link in memory_links(case):
        total += len(link)
    return total


def parts_for_volume(volume: int) -> int:
    """Сколько частей у «Дела» такого объёма (v80, `fixed_parts_by_size`)."""
    if volume <= PART_THRESHOLD:
        return 1
    return min(3, 1 + (volume // PART_THRESHOLD))


def part_keys(part: int, parts: int) -> tuple:
    """Ключи разделов запрошенной части (v80)."""
    if parts <= 1 or part <= 1:
        return SECTION_ORDER
    index = min(part - 1, len(PART_SECTIONS) - 1)
    return PART_SECTIONS[index]


def part_title(part: int, parts: int) -> str:
    """Подпись части для заявки и для статуса (v80; v85 — честное число).

    При `parts == 3` подпись дословно равна прежней строке из `PART_TITLES`,
    поэтому заявки трёхчастного дела не изменились. При двух частях подпись
    больше не врёт про «из 3» (решение `fix_count_and_node`).
    """
    part = max(1, int(part or 1))
    parts = max(0, int(parts or 0))
    if parts <= 1:
        return ""
    index = min(part, len(PART_TITLE_BODIES)) - 1
    title = f"часть {part} из {parts}: " + PART_TITLE_BODIES[index]
    if parts == len(PART_TITLES):
        # Три части — прежний дословный заголовок (пины v80 на текст заявки).
        legacy = PART_TITLES[index]
        if legacy.startswith(f"часть {part} из {parts}:"):
            return legacy
    return title


def parts_note(part: int, parts: int) -> str:
    """Строка статуса «Части дела: N из M» (v85, решение `fix_count_and_node`).

    Прокурор видит один счёт частей — тот же, что в заявке, в записи
    отложенной отправки и в именах файлов папки дела.
    """
    part = max(1, int(part or 1))
    parts = max(1, int(parts or 1))
    if parts <= 1:
        return "Части дела: дело собирается одной заявкой"
    return f"Части дела: {part} из {parts}"


#: v81 (`destination_checked`): куда направляется дело решает выбор прокурора
#: в уточнениях («…направление его Генеральному прокурору или его
#: заместителю…»); клиент сверяет строку ИИ «Дело направляется в:» и при
#: расхождении ставит значение прокурора, предупреждая отметкой журнала.
DESTINATION_RULES: tuple = (
    (("генеральн",), "Офис Генерального прокурора штата Сан-Андреас"),
    (("окружн", "суд"), "Окружной Суд штата Сан-Андреас"),
)


def destination_of(text: str) -> str:
    """Канонический адресат по тексту (строка ИИ или выбор прокурора)."""
    low = str(text or "").lower()
    for keywords, canonical in DESTINATION_RULES:
        if all(word in low for word in keywords):
            return canonical
    return ""


def destination_from_texts(*texts: str) -> str:
    """Первый распознанный выбор прокурора из его собственных текстов."""
    for text in texts or ():
        choice = destination_of(text)
        if choice:
            return choice
    return ""


def merge_dossier_fields(target: dict, extra: dict) -> dict:
    """Слияние частей «Дела» в одно (v80, `fixed_parts_by_size`).

    Не пустое поле новой части побеждает; «Материалы дела» дополняются
    строками без дублей, служебные строки (номер, адресат, дата, лица/статусы)
    берутся из первой части. Ссылки пересчитываются после слияния.
    """
    merged = normalize_dossier_fields(target)
    extra = normalize_dossier_fields(extra)
    for key, value in (extra or {}).items():
        value = str(value or "").strip()
        if not value or key == "materials_links":
            continue
        current = str(merged.get(key, "") or "").strip()
        if key == "materials" and current:
            rows = [row.strip() for row in current.split("\n") if row.strip()]
            for row in (row.strip() for row in value.split("\n") if row.strip()):
                if row not in rows:
                    rows.append(row)
            merged[key] = "\n".join(rows)
        elif not current or key in SECTION_ORDER + (CHARGES_KEY,):
            merged[key] = value
    merged["materials_links"] = collect_links(merged.get("materials", ""))
    return merged


def prosecutor_initials(prosecutor: str) -> str:
    """Нормализованные инициалы прокурора, используемые в номере DJA."""
    words = [w for w in re.split(r"\s+", str(prosecutor or "").strip()) if w]
    letters = "".join(w[0] for w in words[:2]).upper() or "OGP"
    return re.sub(r"[^A-ZА-ЯЁ]", "", letters) or "OGP"


_DJA_NUMBER_PARTS_RE = re.compile(
    r"^DJA-(\d{8})([A-ZА-ЯЁ]{1,4})-(\d{1,4})(?:-(УГ|УК|АД|К))?$",
    re.IGNORECASE)


FINAL_DOSSIER_SUFFIX = {
    production_registry.ADMINISTRATIVE: "АД",
    production_registry.CRIMINAL: "УК",
    "complex": "К",
}


def final_dossier_kind(production_types) -> str:
    """Classification of the one final dossier from its verified branch types."""
    kinds = {production_registry.normalize_type(value)
             for value in (production_types or ()) if str(value or "").strip()}
    if (production_registry.ADMINISTRATIVE in kinds
            and production_registry.CRIMINAL in kinds):
        return "complex"
    if production_registry.ADMINISTRATIVE in kinds:
        return production_registry.ADMINISTRATIVE
    if production_registry.CRIMINAL in kinds:
        return production_registry.CRIMINAL
    return ""


def dossier_type_from_number(number: str) -> str:
    """Return administrative/criminal/complex from a final DJA type tail."""
    match = _DJA_NUMBER_PARTS_RE.match(str(number or "").strip())
    if not match:
        return ""
    suffix = str(match.group(4) or "").upper()
    if suffix == "АД":
        return production_registry.ADMINISTRATIVE
    if suffix in {"УГ", "УК"}:
        return production_registry.CRIMINAL
    if suffix == "К":
        return "complex"
    return ""


def retag_dossier_number(number: str, production_type: str = "") -> str:
    """Keep a reserved date/sequence while updating its classification suffix."""
    match = _DJA_NUMBER_PARTS_RE.match(str(number or "").strip())
    if not match:
        return ""
    date, initials, sequence = match.group(1, 2, 3)
    kind = str(production_type or "").strip().casefold()
    if kind in {"", "none", "untyped"}:
        suffix = ""
    else:
        kind = production_registry.normalize_type(kind) if kind != "complex" else kind
        suffix = FINAL_DOSSIER_SUFFIX[kind]
    return f"DJA-{date}{initials.upper()}-{int(sequence):02d}" + (
        "-" + suffix if suffix else "")


def initials_from_dossier_number(number: str) -> str:
    """Инициалы из DJA-номера, включая типовые хвосты нового формата."""
    match = _DJA_NUMBER_PARTS_RE.match(str(number or "").strip())
    return match.group(2).upper() if match else ""


def make_dossier_number(prosecutor: str, when=None, seq: int = 1,
                        production_type: str = "") -> str:
    """Build a DJA number for a branch or one classified final source dossier.

    Final dossiers use ``-АД`` or ``-УК`` for one verified branch, ``-К`` for
    both, and no suffix if no administrative/criminal branch is linked.
    Branch-production numbers remain managed by ``production_registry`` and
    retain their independent ``-АД``/``-УГ`` suffixes.
    """
    moment = when or datetime.now()
    letters = prosecutor_initials(prosecutor)
    number = f"DJA-{moment.strftime('%d%m%Y')}{letters}-{int(seq):02d}"
    kind = str(production_type or "").strip().casefold()
    if kind:
        if kind == "complex":
            suffix = FINAL_DOSSIER_SUFFIX["complex"]
        else:
            normalized = production_registry.normalize_type(kind)
            suffix = FINAL_DOSSIER_SUFFIX[normalized]
        number += "-" + suffix
    return number


def destination_lines(case, choice: str = "", selector_label: str = "прокурора") -> list:
    """Строка выбора уполномоченного составителя: адресат итогового дела (v81).

    v86 (п.2, решение `remove_all_harvest_from_clarify`): раунда «Направление
    дела» больше нет, поэтому строка одна — прежняя (её сверяет клиент в
    `_apply_gov_dossier`, её пины v81). Адресат ищется в текстах памяти дела
    (`destination_from_texts`), куда с v86 попадают и ответы оператора на
    уточнения — в том числе перенесённые из старого раунда v85.
    """
    choice = str(choice or "").strip()
    if not choice:
        # Government's destination is the OGP unless a prosecutor clarification
        # explicitly establishes another recipient. Independent IB files keep
        # their own routing rules and must not inherit the Government default.
        if modes.is_ib(getattr(case, "mode", "")):
            return []
        choice = "Офис Генерального прокурора штата Сан-Андреас"
    return [(f"ДЕЛО НАПРАВЛЯЕТСЯ В (выбор {selector_label} — повторите дословно): "
             + choice)]


def dossier_request(case, prosecutor: str, number: str = "",
                    part: int = 0, parts: int = 1, mode: str = "",
                    production_context: str = "",
                    criminal_indictment_ready: bool = False) -> str:
    """Заявка на итоговое «Дело»: память дела + дословный образец блока (v72).

    v78: номер делопроизводства передаёт клиент (`number`) — он считается
    СКВОЗНОЙ нумерацией по общему журналу дел (решение пользователя
    `global_seq`), а не по истории одного обращения. Если номер не передан,
    заявка считает его сама, как прежде.

    v80 (пункты 3 и 4.1): `mode` — режим окна (`gov_modes`) — в постановлении
    прокурора дело собирается по описанию ситуации, а не по обращению;
    `part`/`parts` — части большого дела (`fixed_parts_by_size`): каждая
    заявка просит свои разделы, номер делопроизводства у частей один.
    """
    stages = []
    for row in getattr(case, "stages", []) or []:
        if not isinstance(row, dict):
            continue
        stages.append(f"  шаг {row.get('kind')}: документ "
                      f"№ {row.get('doc_number') or '—'}"
                      + (f", {row.get('when')}" if row.get("when") else ""))
    # v88 (решение пользователя `flat_chain`): строки порядка печатаются
    # СКВОЗНЫМИ номерами шагов одной цепочки («Шаг 2) О возбуждении…»), а не
    # служебной нумерацией «2.1» и не нумерацией режима.
    chain_steps = [step for step in (getattr(case, "work_plan", []) or [])
                   if isinstance(step, dict)]
    step_mode = modes.normalize(mode or getattr(case, "mode", "") or "")
    plan = []
    for step in chain_steps:
        # v91 (выгрузка «Постановление_91.7z», решение пользователя
        # `dja_number_registry`): переменная цикла НЕ называется `number`.
        # Прежнее имя перезаписывало параметр функции номером шага, поэтому
        # заявка печатала «(делопроизводство 1)» и «Номер делопроизводства: 1»
        # вместо назначенного клиентом `DJA-11122026MN-01`
        # (`gov.dossier.queued number=DJA-11122026MN-01`). Номера в заявке не
        # было — и ИИ спрашивал его у прокурора в каждом раунде уточнения
        # («Какой номер делопроизводства присваивается итоговому уголовному
        # делу…», «Какой точный регистрационный номер…»): прокурор отвечал
        # «-01» и «Присвоить номер делопроизводства DJA-11122026MN-01».
        step_n = int(step.get("n") or 0)
        caption = gsteps.caption_of(
            gsteps.number(step_mode, f"2.{step_n}", len(chain_steps)))
        plan.append(f"  {caption or f'шаг {step_n}'}) {step.get('title')}"
                    + (" [выполнен]" if step.get("done") else ""))
    # v99: прямые ссылки не передаются модели как материал для вывода.
    # Доказательства после ответа формируются из `manual_material_rows(case)`.
    link_rows = []
    # v81 (`destination_checked`): собственный выбор прокурора, куда
    # направляется дело, едет в заявку отдельной строкой — ИИ повторяет его
    # в метке «Дело направляется в:», а клиент сверяет и правит при расхождении.
    getter = getattr(case, "prosecutor_texts", None)
    # v86 (п.2): раунд «Направление дела» отменён — адресат ищется только по
    # собственным текстам прокурора (v81, `destination_checked`), куда теперь
    # входят и ответы на уточнения всех раундов.
    choice = destination_from_texts(*(getter() if callable(getter) else []))
    number = str(number or "").strip()
    if not number:
        raise ValueError("final HTML dossier requires its production DJA number")
    if not dossier_number_ok(number):
        raise ValueError("final HTML dossier received an invalid production DJA number")
    # v87.1 (`gmodes_unbound_fix` распространён на все модули продукта):
    # локальный `import gov_modes as modes` делал имя локальным во всей
    # функции — любая строка выше импорта падала с UnboundLocalError.
    mode_key = modes.normalize(mode)
    decree = modes.is_decree(mode_key)
    ib_mode = modes.is_ib(mode_key)
    responsible_label = "Сотрудник IB" if ib_mode else "Прокурор"
    author_hint = ("должность и имя сотрудника IB" if ib_mode
                   else "должность и имя прокурора")
    first_person_hint = ("уполномоченного составителя IB (не называй его прокурором "
                         "без подтверждения)" if ib_mode
                         else "прокурора")
    dative = REQUEST_CASE_DATIVE.get(mode_key, REQUEST_CASE_DATIVE["review"])
    section_keys = part_keys(part, parts)
    criminal_indictment_ready = bool(criminal_indictment_ready)
    section_keys = tuple(key for key in section_keys
                         if key != "indictment" or criminal_indictment_ready)
    all_requested_sections = tuple(
        key for key in SECTION_ORDER
        if key != "indictment" or criminal_indictment_ready)
    evidence_title = ("VII. ДОКАЗАТЕЛЬСТВА" if criminal_indictment_ready
                      else "VI. ДОКАЗАТЕЛЬСТВА")
    title_note = part_title(part, parts)
    source_label = ("ОПИСАНИЕ СИТУАЦИИ:" if decree else
                    "ОБРАЩЕНИЕ IB:" if ib_mode else "ТЕКСТ ОБРАЩЕНИЯ:")
    parts = [
        f"ЗАЯВКА НА ИТОГОВОЕ ДЕЛО ПО {dative} № {case.number} "
        f"(делопроизводство {number}) — ДЕЛО"
        + (f" ({title_note})" if title_note else ""),
        "",
        responsible_label + ": " + str(prosecutor or ""),
        # v87.1 (работа над ошибками, `supervision_preamble`): в надзорном
        # режиме заявителя нет — строка «Заявитель: не указан» в заявке
        # итогового «Дела» говорила языком рассмотрения обращения. Вместо неё
        # печатаем, в отношении кого дело.
        (("В отношении: " + (decree_against(case) or "не установлено"))
         if decree else
         ("Заявитель: " + (case_applicant(case) or "не указан"))),
        "",
        source_label,
        str(getattr(case, "appeal_raw", "") or "").strip(),
        "",
        "ЧТО СТАЛО ИЗВЕСТНО ПО ШАГАМ (память дела):",
        "Видеофиксация и материалы: "
        + str(getattr(case, "facts_video", "") or "").strip(),
        "Доводы против: " + str(getattr(case, "facts_against", "") or "").strip(),
        "Доводы за: " + str(getattr(case, "facts_for", "") or "").strip(),
        "Решение " + responsible_label.casefold() + ": "
        + str(getattr(case, "own_decision", "") or "").strip(),
        ] + destination_lines(case, choice, responsible_label.casefold()) + [
        "",
        "СВОДКА СВЯЗАННЫХ ПРОИЗВОДСТВ:",
        str(production_context or "Связанные уголовные/административные производства: не зарегистрированы."),
        ("УСЛОВИЕ ГЛАВЫ VI: " +
         ("обвинительное заключение разрешено только по подтверждённой "
          "завершённой уголовной ветви, готовой к направлению, либо по "
          "сохранённому выданному акту, прямо утверждающему это заключение."
          if criminal_indictment_ready else
          "не формировать обвинительное заключение: нет подтверждённой "
          "готовой уголовной ветви или выданного акта об утверждении.")),
        "",
        "ВЫНЕСЕННЫЕ ПОСТАНОВЛЕНИЯ:",
        "\n".join(stages) or "  (нет)",
        # v87.1, v88 (`flat_chain`): порядок один на оба режима — цепочка
        # шагов.
        "ПОРЯДОК ЦЕПОЧКИ ШАГОВ:",
        "\n".join(plan) or "  (нет)",
        "",
        # v88 (пункт 5 блока промта 1.53): шапку раздела печатает сама память
        # дела (`clarify_context_lines`) — у уточнений одного шага шапка
        # «УТОЧНЕНИЯ ШАГОВ …», у раунда описания ситуации надзорного режима —
        # «УТОЧНЕНИЯ ПРОВЕРКИ СИТУАЦИИ …». Вторая шапка здесь дублировала её.
        "\n".join(ogp_stages.clarify_context_lines(case))
        or "УТОЧНЕНИЯ ШАГОВ (вопрос — ответ прокурора):\n  (уточнений не было)",
        "",
        "ПРЯМЫЕ URL НЕ ВЫВОДИ. Раздел доказательств сформирует клиент только "
        "из записей статической формы материалов, внесённых вручную. "
        "Не выдумывай, не копируй и не перечисляй URL из обращения, памяти "
        "дела, уточнений или источников.",
        "",
        "ЗАДАЧА: собери итоговое дело по "
        + ("описанной ситуации" if decree else "обращению")
        + (" — " + title_note if title_note else "")
        + ". Ответь ОДНИМ блоком "
        f"между маркерами {DOSSIER_START} и {DOSSIER_END} (маркеры — отдельными "
        "строками, тремя знаками «=»). Внутри блока — только метки и текст, "
        "без пояснений и без других блоков:",
        DOSSIER_START,
        f"Номер делопроизводства: {number}",
        "Дело направляется в: <орган или должностное лицо, куда передаётся "
        "дело>",
        "Дата дела: <ДД.ММ.ГГГГ>",
        "Лица, в отношении которых ведутся производства: <имя/идентификатор и подтверждённый статус; различай участников уголовной и административной ветвей>",
        "I. ОБЩИЕ СВЕДЕНИЯ: <орган, возбудивший делопроизводство; "
        "должностное лицо с номером удостоверения; дата и время возбуждения>",
        "II. ПРЕАМБУЛА: <от первого лица " + first_person_hint + ": где и при каких "
        "обстоятельствах выявлены признаки нарушения, что установлено "
        "непосредственно и по материалам>",
        "III. УСТАНОВЛЕННЫЕ ОБСТОЯТЕЛЬСТВА: <хронология строками «<дата, время> — "
        "<событие, постановление, результат>»; затем при необходимости "
        "«Правовая оценка действий:» и «Позиция по мере наказания/обвинения:» "
        "только если она подтверждена материалами и полномочиями режима>",
        "IV. ПРАВОВАЯ ОЦЕНКА ДЕЙСТВИЙ: <раздельно по ветвям; установленные "
        "обстоятельства и правовая оценка>",
        "V. ИТОГОВЫЕ ПРОЦЕССУАЛЬНЫЕ РЕШЕНИЯ: <по каждой связанной ветви укажи "
        "её тип, номер, подтверждённый статус и предусмотренный итог; не "
        "называй лицо обвиняемым в административной ветви>",
        CHARGES_LABEL + " <раздельно по ветвям: проверенная квалификация и "
        "применимые нормы; этот блок будет напечатан подразделом IV, не "
        "отдельной главой>",
        *(["VI. ОБВИНИТЕЛЬНОЕ ЗАКЛЮЧЕНИЕ: <отдельный документ только по "
           "подтверждённой уголовной ветви; в начале блок «УТВЕРЖДАЮ» и поля "
           "подписи/даты; далее обвиняемый, квалификация, фактические "
           "обстоятельства и позиция обвинения — только по материалам и "
           "приложенной нормативной базе. Не заполняй неизвестные реквизиты.>"]
          if criminal_indictment_ready else []),
        f"{evidence_title}: <оставь пустым; доказательства сформирует клиент "
        "только из ручных записей формы материалов>",
        "Разработал: <" + author_hint + "; дата; подпись>",
        DOSSIER_END,
        "",
        "ТРЕБОВАНИЯ: итоговое дело — сводный документ. Раздел V всегда содержит "
        "только процессуальные решения. Отдельное обвинительное заключение "
        + ("включай в VI только если в памяти есть либо подтверждённая "
           "сохранённая уголовная ветвь, завершённая и подготовленная к "
           "направлению, либо завершённый шаг цепочки с выданным и "
           "сохранённым постановлением, в тексте которого прямо утверждено "
           "обвинительное заключение; одного номера или названия шага "
           "недостаточно. Не добавляй этот раздел административной ветви."
           if criminal_indictment_ready else
           "не включай: в сохранённых данных нет ни подтверждённой "
           "готовности уголовной ветви к направлению, ни выданного акта "
           "об утверждении обвинительного заключения.")
        + " Для административного производства не создавай протокол или иной "
        "аналог обвинительного заключения в итоговом деле. 1) Сохраняй "
        "уголовную и административную ветви раздельно: используй их собственные "
        "номера, факты, нормы, документы и статусы; не смешивай участников и "
        "не выводи виновность из регистрации/связи; неизвестное оставляй "
        "неизвестным; 2) номер делопроизводства НЕ меняй; 3) даты и номера "
        "постановлений бери из памяти дела; 4) квалификацию и нормы показывай "
        "подразделом IV; 5) вне блока дела ничего не печатай.",
        "6) прямые URL, домены и маркеры ссылок не выводи ни в одном поле. "
        "Раздел доказательств формирует клиент только по материалам, внесённым "
        "вручную в статическую форму.",
        # v80 (пункт 3): наполнение подразделами, как в образцах дела.
        "7) подразделы III–V пиши строками с двоеточием и только когда они "
        "уместны по виду производства; не заполняй уголовные подпункты "
        "автоматически для административной ветви;",
        "8) все юридические реквизиты бери только из нормативных PDF, "
        "фактически приложенных к текущему делу, включая дополнительные PDF. "
        "Если PDF подтверждает пункт, часть и статью, укажи их в порядке "
        "«пункт, часть, статья, точное название акта»; отсутствующие уровни "
        "не добавляй, номера из памяти и прежних документов не переноси.",
        # v80 (решение `ai_decides`): ИИ говорит, нужно ли «Дело», в ответе
        # ПОСЛЕДНЕГО постановления, а не в заявке. Здесь признак не нужен.
    ]
    if section_keys != all_requested_sections:
        parts.extend([
            "",
            "ЧАСТЬ ДЕЛА: напечатай ТОЛЬКО эти разделы блока — "
            + ", ".join(SECTION_TITLES[key] for key in section_keys
                        if key in SECTION_TITLES)
            + "; остальные разделы придут в других частях, номер "
              "делопроизводства у всех частей один.",
        ])
    return "\n".join(parts)


#: Замечания, из-за которых «Дело» уточняется автоматически (v80,
#: решение `auto_node_same_number`): не хватает разделов или ссылок.
CLARIFY_WORDS = ("не заполнены разделы", "не попали в раздел",
                 "Раздел «VI. ДОКАЗАТЕЛЬСТВА» пуст",
                 "Раздел «VII. ДОКАЗАТЕЛЬСТВА» пуст",
                 "Раздел «VI. МАТЕРИАЛЫ ДЕЛА» пуст", "СТАТЬИ ОБВИНЕНИЯ")


def dossier_clarify_due(notes) -> bool:
    """Нужно ли «Дело-уточнение» по замечаниям самопроверки (v80)."""
    return any(any(word in note for word in CLARIFY_WORDS)
               for note in notes or [])


def dossier_clarify_request(case, fields: dict, notes, number: str,
                            mode: str = "") -> str:
    """Заявка «Дело-уточнение»: прямые ссылки и недостающие материалы (v80).

    Номер делопроизводства тот же, что у напечатанного «Дела» (решение
    `auto_node_same_number`): уточнение не открывает новое дело, а дополняет
    прежнее — HTML и PNG пересобираются из нового ответа.
    """
    # v87.1 (`gmodes_unbound_fix` распространён на все модули продукта).
    decree = modes.is_decree(mode)
    case_caption = modes.case_caption(mode, case.number)
    criminal_indictment_ready = _indictment_is_required(case)
    lost = []
    for note in notes or []:
        if "не попали в раздел" in note:
            tail = note.rsplit(": ", 1)[-1]
            lost.extend(item.strip() for item in tail.split(", ") if item)
    lines = [
        f"ЗАЯВКА НА УТОЧНЕНИЕ ДЕЛА {number} — ДЕЛО-УТОЧНЕНИЕ",
        "",
        "Дело уже напечатано, но самопроверка нашла пробелы. Верни блок дела "
        f"{DOSSIER_START} … {DOSSIER_END} ЦЕЛИКОМ, с тем же номером "
        "делопроизводства, дополнив его тем, чего не хватает:",
        ("Сохраняй VI «Обвинительное заключение» и блок «УТВЕРЖДАЮ», если "
         "сохранён выданный акт, прямо утверждающий заключение, либо "
         "подтверждённая уголовная ветвь готова к направлению; неизвестные "
         "реквизиты не выдумывай."
         if criminal_indictment_ready else
         "Не добавляй обвинительное заключение: подтверждённого выданного "
         "акта или готовой уголовной ветви нет. Для административной ветви "
         "не создавай протокол."),
        "Раздел V остаётся итоговыми процессуальными решениями; доказательства "
        "нумеруй VI без заключения и VII при его наличии.",
        "",
    ]
    for note in notes or []:
        lines.append("• " + note)
    lines += [
        "",
        "ЧТО ИСПРАВИТЬ:",
        "1) ПРЯМЫЕ ссылки: каждый материал дай ПОЛНЫМ адресом, начиная с "
        "https://, — без сокращений и без голого домена; подпись строки "
        "станет текстом ссылки в документе;",
        "2) недостающие разделы заполнить по памяти дела и постановлениям — "
        "даты и номера бери оттуда, нормы подтверждай по нормативным PDF, "
        "фактически приложенным к делу, включая дополнительные; не выдумывай;",
        "2а) в каждой ссылке указывай только имеющиеся в PDF реквизиты в "
        "порядке «пункт, часть, статья, точное название акта»;",
        "3) в тексте разделов ссылки оборачивай парой "
        f"{PAIR_START}текст-якорь{PAIR_SEP}адрес{PAIR_END};",
    ]
    if lost:
        lines += ["", "ССЫЛКИ, КОТОРЫЕ НАДО ВЕРНУТЬ В ДЕЛО:"]
        lines += ["• " + link for link in lost[:12]]
    memory = memory_links(case)
    if memory:
        lines += ["", "ССЫЛКИ ИЗ ПАМЯТИ ДЕЛА (не переноси URL в раздел "
                      "доказательств без записи в ручной форме):"]
        lines += ["• " + link for link in memory[:12]]
    lines += [
        "",
        f"Номер делопроизводства: {number}",
        f"Дело: {case_caption}" + (" по описанию ситуации" if decree
                                   else ""),
        "Разделы и их порядок — как в прежнем деле; номер НЕ меняй; вне блока "
        "дела ничего не печатай.",
    ]
    return "\n".join(lines) + "\n"


def _next_seq(case) -> int:
    """Порядковый номер дела в году: сколько дел уже собрано по делу-обращению."""
    return int(len((getattr(case, "dossier_history", None) or [])) + 1)


# --------------------------------------------------------------------------- #
#  PNG: наш бланк, содержимое — разделы дела
# --------------------------------------------------------------------------- #

def render_dossier_png(fields: dict, assets=None) -> list:
    """Страницы дела PNG (A4 200 dpi) в стиле бланка ОГП (v72)."""
    fields = normalize_dossier_fields(fields)
    assets = assets or render.DocAssets()
    if hasattr(assets, "for_gov"):
        assets = assets.for_gov()
    pages: list = []
    page = render._new_page(assets)
    from PIL import ImageDraw
    draw = ImageDraw.Draw(page)
    center = render.PAGE_W // 2
    y = render.MARGIN_TOP
    logo_bottom = render._paste_logo(page, assets.coat, 260, center, y)
    y = (logo_bottom + 18) if logo_bottom > y else y + 8
    f_dept = assets.fonts.get(32, "bold")
    for line in ("ШТАТ САН-АНДРЕАС", "OFFICE OF THE ATTORNEY GENERAL"):
        draw.text((center, y), line, font=f_dept, fill=render.ACCENT,
                  anchor="ma")
        y += 42
    f_num = assets.fonts.get(30, "bold")
    draw.text((center, y), f"ДЕЛО № {fields.get('number', '')}",
              font=f_num, fill=render.INK, anchor="ma")
    y += 44
    city = ", ".join(x for x in ("г. Лос-Сантос", fields.get("date", "")) if x)
    if city:
        draw.text((center, y), city, font=assets.fonts.get(24, "body"),
                  fill=render.MUTED, anchor="ma")
        y += 34
    y += 6
    draw.line((render.MARGIN_X, y, render.PAGE_W - render.MARGIN_X, y),
              fill=render.LINE, width=2)
    y += 40
    f_title = assets.fonts.get(40, "bold")
    title = "О ПРОВЕРКЕ ОБРАЩЕНИЯ И ПЕРЕДАЧЕ МАТЕРИАЛОВ В УГОЛОВНОЕ ПРОИЗВОДСТВО"
    for line in render._wrap(draw, title, f_title,
                             render.PAGE_W - 2 * render.MARGIN_X):
        draw.text((center, y), line, font=f_title, fill=render.INK, anchor="ma")
        y += 52
    y += 28

    max_width = render.PAGE_W - 2 * render.MARGIN_X
    limit = render.PAGE_H - render.MARGIN_BOTTOM - 120
    f_body = assets.fonts.get(28, "body")
    f_head = assets.fonts.get(30, "bold")
    line_h = 44

    def ensure(height: int) -> None:
        nonlocal page, draw, y
        if y + height <= limit:
            return
        pages.append(page)
        page = render._new_page(assets)
        draw = ImageDraw.Draw(page)
        y = render.MARGIN_TOP
        draw.text((center, y), f"ДЕЛО № {fields.get('number', '')}",
                  font=assets.fonts.get(24, "bold"), fill=render.MUTED,
                  anchor="ma")
        draw.line((render.MARGIN_X, y + 42, render.PAGE_W - render.MARGIN_X,
                   y + 42), fill=render.LINE, width=1)
        y += 66

    def paragraph(text: str, gap: int = 20) -> None:
        nonlocal y
        text = str(text or "").strip()
        if not text:
            return
        for piece in text.split("\n"):
            piece = piece.strip()
            if not piece:
                continue
            # `draw_justified` сам режет строки и тянет их до правого поля —
            # тот же приём, что в бланке постановления (`para` в
            # `render_document`), поэтому дело выглядит как наши документы.
            height = len(render._wrap(draw, piece, f_body, max_width)) * line_h
            ensure(height)
            y = render.draw_justified(draw, piece, f_body, render.MARGIN_X, y,
                                      max_width, line_h)
        y += gap

    def heading(text: str) -> None:
        nonlocal y
        ensure(60)
        draw.text((render.MARGIN_X, y), text, font=f_head, fill=render.ACCENT,
                  anchor="la")
        y += 52

    def subheading(text: str) -> None:
        """Подзаголовок подраздела (v80): наполнение образца — наш бланк."""
        nonlocal y
        ensure(48)
        y += 6
        draw.text((render.MARGIN_X, y), text, font=f_head, fill=render.INK,
                  anchor="la")
        y += 44

    for label, key in (("Дело направляется в", "directed"),
                       ("Лица, в отношении которых ведутся производства", "defendants")):
        value = str(fields.get(key, "") or "").strip()
        if value:
            paragraph(f"{label}: {value}", gap=10)
    # Главы печатаются по SECTION_ORDER; квалификация — внутри IV,
    # заключение — условно в VI, доказательства — в VI или VII.
    marks: dict = {}

    def section_body(text: str) -> None:
        for piece in str(text or "").split("\n"):
            piece = piece.strip()
            if not piece:
                continue
            if is_subsection(piece):
                subheading(subsection_title(piece))
            else:
                paragraph(inline_plain(piece, marks))

    for key in SECTION_ORDER:
        text = _section_body(fields, key)
        if text:
            heading(SECTION_TITLES[key])
            section_body(text)
    materials = str(fields.get("materials", "") or "").strip()
    if materials:
        heading(materials_title(fields))
        for piece in clean_material_rows(materials):
            paragraph(materials_line_plain(piece, marks), gap=8)
        if marks:
            # Сноски: те же номера, что в тексте разделов. Печать страниц дела
            # в PNG продуктом больше не вызывается (v82, решение
            # `dossier_html_only`): прокурор видит только HTML, а в HTML блок
            # «Адреса материалов по сноскам текста:» удалён полностью (v87,
            # пункт 1 обратной связи). Здесь список сохранён — его проверяют
            # пины прежних выпусков.
            paragraph("Адреса материалов по сноскам:", gap=6)
            for note in link_notes(marks):
                paragraph(note, gap=4)
    author = str(fields.get("author", "") or "").strip()
    if author:
        ensure(120)
        y += 10
        paragraph(author, gap=0)
        # v81 (`sign_from_ai`): линия подписи с самой подписью из ответа ИИ.
        _first, sign = signature_parts(author)
        ensure(120)
        y += 26
        if sign:
            draw.text((render.MARGIN_X, y), sign,
                      font=assets.fonts.get(34, "script"), fill=render.INK,
                      anchor="la")
        y += 44
        draw.line((render.MARGIN_X, y, render.MARGIN_X + 360, y),
                  fill=render.INK, width=2)
        draw.text((render.MARGIN_X, y + 8), "подпись",
                  font=assets.fonts.get(20, "body"), fill=render.MUTED,
                  anchor="la")
        y += 40

    pages.append(page)
    total = len(pages)
    for index, sheet in enumerate(pages, 1):
        sheet_draw = ImageDraw.Draw(sheet)
        sheet_draw.text(
            (render.PAGE_W - render.MARGIN_X, render.PAGE_H - 84),
            f"стр. {index} из {total}", font=assets.fonts.get(22, "body"),
            fill=render.MUTED, anchor="ra")
        sheet_draw.text(
            (render.MARGIN_X, render.PAGE_H - 84),
            f"Дело № {fields.get('number', '')}",
            font=assets.fonts.get(22, "body"), fill=render.MUTED, anchor="la")
    return pages


def save_dossier_pages(pages: list, folder: Path, stem: str) -> list:
    """PNG дела в папку: `Дело — стр. 1.png`, `Дело — стр. 2.png`…"""
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for index, page in enumerate(pages, 1):
        path = folder / f"{stem} — стр. {index}.png"
        page.save(path, format="PNG")
        paths.append(path)
    return paths


# --------------------------------------------------------------------------- #
#  HTML: читаемая страница дела со кликабельными ссылками
# --------------------------------------------------------------------------- #

#: Герб и печать Офиса Генерального прокурора вшиваются в страницу data-URI:
#: «Дело» открывается системным браузером из папки дела, где нет `data/`.
_IMAGE_CACHE: dict = {}

#: Высота картинки в пикселях страницы: герб показывается размером 92 px,
#: печать — 132 px, поэтому 260 px хватает и для экрана, и для печати. Без
#: уменьшения страница «Дела» весила 2,7 МБ (гербы в `data/` — большие PNG).
IMAGE_MAX_PX = 260
_FONT_DATA_CACHE: dict = {}


def _font_data_uri(kind: str = "regular") -> str:
    """Return an embedded PT Serif font; HTML dossiers remain offline-safe."""
    kind = str(kind or "regular").casefold()
    if kind in _FONT_DATA_CACHE:
        return _FONT_DATA_CACHE[kind]
    uri = ""
    try:
        fonts = render.DocAssets().fonts
        attr = {"regular": "body_path", "bold": "bold_path",
                "italic": "italic_path"}.get(kind, "body_path")
        path = Path(getattr(fonts, attr, "") or "")
        if path.is_file():
            uri = "data:font/ttf;base64," + base64.b64encode(
                path.read_bytes()).decode("ascii")
    except Exception:
        uri = ""
    _FONT_DATA_CACHE[kind] = uri
    return uri


def _image_data_uri(names: tuple, attribute: str = "", mode: str = "",
                    max_px: int = IMAGE_MAX_PX) -> str:
    """Картинка бланка как `data:image/png;base64,…` (v80).

    `names` — имена файла в папках данных, `attribute` — поле реквизитов
    бланка (`coat`, `stamp`), если картинку надо взять уже выбранной для ОГП.
    Пустая строка — картинки нет: страница печатается без неё, а не падает.
    """
    key = str(mode or "") + ":" + (attribute or "|".join(names))
    if key in _IMAGE_CACHE:
        return _IMAGE_CACHE[key]
    path = None
    try:
        assets = render.DocAssets()
        if attribute:
            assets = workflow_core.select_assets(assets, mode)
            path = getattr(assets, attribute, None)
        else:
            for folder in render._resource_dirs():
                for name in names:
                    candidate = Path(folder) / name
                    if candidate.is_file():
                        path = candidate
                        break
                if path:
                    break
    except Exception:
        path = None
    uri = ""
    try:
        if path and Path(path).is_file():
            data = _shrink_png(Path(path), max_px)
            if data:
                uri = "data:image/png;base64," + base64.b64encode(
                    data).decode("ascii")
    except Exception:
        uri = ""
    _IMAGE_CACHE[key] = uri
    return uri


def _shrink_png(path: Path, max_px: int) -> bytes:
    """Байты картинки, уменьшенной до `max_px` по большей стороне (v80).

    Без Pillow (его может не быть в сборке) возвращаются исходные байты —
    страница останется с гербом, просто тяжелее.
    """
    raw = path.read_bytes()
    try:
        import io

        from PIL import Image
        image = Image.open(io.BytesIO(raw))
        if max(image.size) <= max_px:
            return raw
        image = image.convert("RGBA")
        image.thumbnail((max_px, max_px), Image.LANCZOS)
        buffer = io.BytesIO()
        image.save(buffer, format="PNG", optimize=True)
        return buffer.getvalue()
    except Exception:
        return raw


def coat_data_uri(mode: str = "") -> str:
    """Heraldic asset for the selected Government/IB dossier mode."""
    names = (("gerb_ib.png", "postanovleniya/gerb_ib.png") if modes.is_ib(mode)
             else ("gerb_gov.png", "postanovleniya/gerb_gov.png"))
    return _image_data_uri(names, attribute="coat", mode=mode)


def stamp_data_uri(mode: str = "") -> str:
    """Seal asset for the selected Government/IB dossier mode."""
    names = (("stamp_ib.png", "postanovleniya/stamp_ib.png") if modes.is_ib(mode)
             else ("stamp_gov.png", "postanovleniya/stamp_gov.png"))
    return _image_data_uri(names, attribute="stamp", mode=mode)


def _pt_serif_css() -> list[str]:
    """Embed the application's PT Serif faces for a consistent offline page."""
    rules = []
    for kind, weight, style in (("regular", 400, "normal"),
                               ("bold", 700, "normal"),
                               ("italic", 400, "italic")):
        uri = _font_data_uri(kind)
        if uri:
            rules.append(
                '@font-face { font-family: "PT Serif Embedded"; '
                f'src: url("{uri}") format("truetype"); '
                f"font-weight: {weight}; font-style: {style}; font-display: swap; }}")
    return rules


def signature_parts(author: str) -> tuple:
    """Первая строка реквизитов и подпись из неё (v81, `sign_from_ai`).

    Ответ ИИ даёт строку «должность/имя; дата; подпись». Третий элемент
    выводится отдельно в графе подписи, а не повторяется рядом с датой.
    """
    first = ""
    if str(author or "").strip():
        first = str(author).splitlines()[0].strip()
    bits = [bit.strip() for bit in first.split(";")]
    sign = bits[2] if len(bits) > 2 else ""
    return first, sign


def signature_requisites(author: str) -> str:
    """Return author/date requisites without repeating the handwritten sign."""
    first, sign = signature_parts(author)
    if not sign:
        return first
    bits = [bit.strip() for bit in first.split(";")]
    return "; ".join(bits[:-1]).strip()


def signature_hash(fields: dict) -> str:
    """Отпечаток страницы дела: SHA-256 содержимого разделов (v80).

    В образце `DJR-011226-TK-11` блок электронной подписи несёт отпечаток
    документа — у нас он считается из самого дела, поэтому меняется вместе с
    текстом и подтверждает, что страница не правилась после печати.
    """
    fields = normalize_dossier_fields(fields)
    parts = [str(fields.get("number", "") or "")]
    for key in SECTION_ORDER:
        parts.append(str(fields.get(key, "") or ""))
    parts.append(str(fields.get(CHARGES_KEY, "") or ""))
    parts.append(str(fields.get("materials", "") or ""))
    parts.append(str(fields.get("author", "") or ""))
    digest = hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()
    return digest[:32].upper()


def dossier_html(fields: dict, case_number: str = "", mode: str = "") -> str:
    """Страница «Дела» в стиле наших постановлений (v80, пункт 3).

    Оформление — НАШЕ: бланк Офиса Генерального прокурора (герб, шапка,
    двойная линейка, выключка по ширине, колонтитул, блок подписи и печати),
    а не вёрстка образца. Квалификация печатается подразделом IV; нейтральные
    решения всегда остаются в V; подтверждённое уголовное заключение — в VI.
    Доказательства нумеруются VI без заключения или VII с ним.

    Гиперссылки раздела доказательств формируются только из ручных записей
    формы «Уточнение дела». URL из текста ответа ИИ перед рендером удаляются.

    `mode` — режим окна (`gov_modes`): в постановлении прокурора дело
    собрано по описанию ситуации, а не по обращению, поэтому в шапке нет
    строки «обращение № …».
    """
    fields = normalize_dossier_fields(fields)
    esc = html.escape
    number = str(fields.get("number", "") or "").strip()
    date = str(fields.get("date", "") or "").strip()
    # Подпись дела в шапке — из режима (`gov_modes`): «Обращение №1» в
    # рассмотрении обращения и «Постановление №1» в постановлении прокурора.
    case_caption = ""
    if str(case_number or "").strip():
        # v87.1 (`gmodes_unbound_fix` распространён на все модули продукта).
        case_caption = modes.case_caption(mode, case_number)
    marks: dict = {}
    parts = [
        "<!DOCTYPE html>",
        '<html lang="ru">',
        "<head>",
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>Дело № {esc(number)}"
        + (f" — {esc(case_caption)}" if case_caption else "")
        + "</title>",
        "<style>",
        ":root { --ink: #181a20; --muted: #5a606c; --line: #aab0bc; "
        "--accent: #12265c; --paper: #ffffff; }",
        *_pt_serif_css(),
        "body { margin: 0; padding: 2em 1em; background: #eceef3; "
        "font-family: 'PT Serif Embedded', serif; color: var(--ink); "
        "line-height: 1.6; }",
        ".sheet { max-width: 52em; margin: 0 auto; background: var(--paper); "
        "border: 1px solid var(--line); border-top: 6px solid var(--accent); "
        "box-shadow: 0 12px 34px rgba(18, 38, 84, .14); padding: 2.4em 3em "
        "2em; }",
        "header { text-align: center; padding-bottom: 1.1em; "
        "border-bottom: 3px double var(--accent); }",
        "header .coat { height: 92px; margin-bottom: .5em; }",
        "header .dept { color: var(--accent); font-weight: 700; "
        "letter-spacing: .09em; font-size: .95em; }",
        "h1 { font-size: 1.5em; margin: .5em 0 .2em; letter-spacing: .02em; }",
        ".meta { color: var(--muted); font-size: .95em; }",
        ".kv { margin: 1.1em 0; padding: .55em .9em; background: #fafbfd; "
        "border: 1px solid var(--line); border-left: 4px solid var(--accent); "
        "text-align: left; }",
        "h2 { color: var(--accent); font-size: 1.12em; letter-spacing: .05em; "
        "margin: 1.9em 0 .5em; padding-bottom: .25em; "
        "border-bottom: 1px solid var(--line); }",
        "h3 { color: var(--accent); font-size: 1em; margin: 1.15em 0 .25em; }",
        "p { text-align: justify; margin: .5em 0; }",
        "ul.materials { list-style: none; padding-left: 0; margin: .6em 0; "
        "counter-reset: material; }",
        "ul.materials li { margin: 0; padding: .45em .2em .45em 2.2em; "
        "text-indent: -2.2em; border-bottom: 1px dotted var(--line); "
        "counter-reset: subpage; }",
        "ul.materials li::before { counter-increment: material; "
        "content: counter(material) \". \"; color: var(--accent); "
        "font-weight: 700; }",
        # v87 (пункт 1 «Обратная связь.docx», решение `per_page`): страницы
        # постановления печатаются подпунктами «N.M» — «О возбуждении
        # уголовного дела – 1 страница», «… – 2 страница».
        "ul.materials li.sub { padding-left: 3.4em; text-indent: -3.4em; "
        "counter-reset: none; }",
        "ul.materials li.sub::before { counter-increment: subpage; "
        "content: counter(material) \".\" counter(subpage) \" \"; }",
        "a { color: #0b4ea2; text-decoration: underline; "
        "text-decoration-thickness: 1px; text-underline-offset: 2px; }",
        "a:hover { color: var(--accent); }",
        "sup.note { color: var(--muted); font-size: .76em; margin-left: .12em; }",
        ".notes { margin-top: 1em; padding-top: .6em; "
        "border-top: 1px dashed var(--line); color: var(--muted); "
        "font-size: .9em; }",
        ".notes div { margin: .2em 0; word-break: break-all; }",
        ".sign { display: flex; justify-content: space-between; "
        "align-items: flex-end; gap: 2em; margin-top: 2.4em; "
        "padding-top: 1em; border-top: 1px solid var(--line); }",
        ".sign .author { flex: 1 1 auto; }",
        ".sign .author div { margin: .2em 0; }",
        ".sign .pen { margin-top: 1.1em; border-bottom: 1px solid var(--ink); "
        "font-family: 'PT Serif Embedded', serif; font-style: italic; "
        "font-size: 1.12em; line-height: 1.5; "
        "min-width: 13em; height: 1.6em; }",
        ".sign .pen + .hint { color: var(--muted); font-size: .82em; }",
        ".sign .stamp { width: 132px; opacity: .92; }",
        ".esign { margin-top: 1.4em; padding: .7em .95em; background: #fafbfd; "
        "border: 1px solid var(--line); font-family: 'PT Serif Embedded', serif; "
        "font-size: .84em; color: var(--muted); word-break: break-all; }",
        ".esign b { color: var(--ink); }",
        "footer { display: flex; justify-content: space-between; gap: 1em; "
        "margin-top: 1.8em; padding-top: .7em; border-top: 1px solid "
        "var(--line); color: var(--muted); font-size: .88em; }",
        "@media print { body { background: #fff; padding: 0; } "
        ".sheet { border: none; box-shadow: none; max-width: none; "
        "padding: 0; } a { color: var(--ink); } }",
        "</style>",
        "</head>",
        "<body>",
        '<div class="sheet">',
        "<header>",
    ]
    ib_mode = modes.is_ib(mode)
    coat = coat_data_uri(mode)
    if coat:
        parts.append(f'<img class="coat" src="{coat}" alt="'
                     f'{"Герб FIB / Intelligence Branch" if ib_mode else "Герб Офиса"}">')
    parts += [
        ('<div class="dept">FEDERAL BUREAU OF INVESTIGATION<br>'
         "INTELLIGENCE BRANCH</div>" if ib_mode else
         '<div class="dept">ШТАТ САН-АНДРЕАС<br>'
         "OFFICE OF THE ATTORNEY GENERAL</div>"),
        f"<h1>ДЕЛО № {esc(number)}</h1>",
        '<div class="meta">'
        + esc(" · ".join(x for x in ("г. Лос-Сантос", date, case_caption) if x))
        + "</div>",
        "</header>",
    ]
    for label, key in (("Дело направляется в", "directed"),
                       ("Лица, в отношении которых ведутся производства", "defendants")):
        value = str(fields.get(key, "") or "").strip()
        if value:
            parts.append(f'<p class="kv"><strong>{label}:</strong> '
                         f"{inline_html(value)}</p>")
    for key in SECTION_ORDER:
        text = _section_body(fields, key)
        if not text:
            continue
        parts.append(f"<h2>{esc(SECTION_TITLES[key])}</h2>")
        for piece in text.split("\n"):
            piece = piece.strip()
            if not piece:
                continue
            if is_subsection(piece):
                parts.append(f"<h3>{esc(subsection_title(piece))}</h3>")
            else:
                parts.append(f"<p>{inline_plain_html(piece, marks)}</p>")
    materials = str(fields.get("materials", "") or "").strip()
    if materials:
        parts.append(f"<h2>{esc(materials_title(fields))}</h2>")
        parts.append('<ul class="materials">')
        for piece in clean_material_rows(materials):
            # v87 (`per_page`): страница постановления — подпункт «N.M».
            klass = ' class="sub"' if is_page_subitem(piece) else ""
            parts.append(f"<li{klass}>{materials_line_html(piece, marks)}</li>")
        parts.append("</ul>")
    # v87 (пункт 1 «Обратная связь.docx»): блок «Адреса материалов по
    # сноскам текста:» удалён полностью — по требованию прокурора список
    # полных адресов в конце страницы дела больше не печатается. Гиперссылки
    # остаются в главе доказательств и в строках разделов:
    # адрес живёт в `href`, а текст ссылки — это название материала.
    author = str(fields.get("author", "") or "").strip()
    stamp = stamp_data_uri(mode)
    parts.append('<div class="sign">')
    parts.append('<div class="author">')
    if author:
        for index, line in enumerate(author.split("\n")):
            line = line.strip()
            if index == 0:
                line = signature_requisites(author)
            if line:
                parts.append(f"<div>{esc(line)}</div>")
    parts.append(f'<div class="pen">{esc(signature_parts(author)[1])}</div>')
    parts.append('<div class="hint">подпись</div>')
    parts.append("</div>")
    if stamp:
        parts.append(f'<img class="stamp" src="{stamp}" alt="Печать Офиса">')
    parts.append("</div>")
    parts.append(
        '<div class="esign">'
        f"<div><b>Электронная подпись документа</b></div>"
        f"<div>Владелец: {esc(signature_requisites(author)) if author else 'Офис Генерального прокурора'}</div>"
        f"<div>Документ: Дело № {esc(number)}</div>"
        f"<div>Отпечаток: {esc(signature_hash(fields))}</div>"
        f"<div>Дата: {esc(date)}</div>"
        "</div>")
    parts.append(
        "<footer>"
        f"<span>Дело № {esc(number)}</span>"
        f"<span>{esc(date)}</span>"
        "</footer>")
    parts += ["</div>", "</body>", "</html>"]
    return "\n".join(parts)


def inline_plain_html(line: str, marks: dict) -> str:
    """Строка раздела в HTML: якоря — ссылки, адреса помечены сноской (v80).

    Отличие от `inline_html`: адрес каждой пары попадает в общий список
    `marks`, поэтому после разделов печатаются сноски «[N] адрес» — тот же
    приём, что в PNG (`inline_plain`), и читатель страницы видит полный адрес,
    не теряя ссылку в тексте.
    """
    out: list = []
    for chunk, url in split_pairs(line):
        if url:
            # The HTML dossier has no printed URL footnote block (removed in
            # v87); keep the direct link on its caption without an unexplained
            # [N] marker. The destination remains available in the href.
            out.append(
                '<a href="' + html.escape(url, quote=True) + '" target="_blank" '
                'rel="noopener">' + html.escape(str(chunk)) + "</a>")
        else:
            out.append(html.escape(str(chunk)))
    return "".join(out)


#: Строка «VI. МАТЕРИАЛЫ ДЕЛА» из образца: «Постановление о принятии к
#: производству: https://forum.ls/t/2188» — подпись до адреса и есть текст
#: ссылки (v80, пункт 3: «не чистую ссылку, а ссылку в тексте»).
CAPTION_LINK_RE = re.compile(
    r"^(?P<caption>.+):\s*(?P<url>https?://[^\s]+)\s*$",
    re.IGNORECASE)


#: v81 (`anchor_or_nothing`): строка «Подпись: домен» БЕЗ схемы — не ссылка,
#: но домен нужен, чтобы узнать дубль материала, уже данного полной ссылкой.
CAPTION_HOST_RE = re.compile(
    r"^(?P<caption>[^:]{3,90}):\s*(?P<host>[A-Za-z0-9][A-Za-z0-9.-]*"
    r"\.[A-Za-z]{2,})(?:/[^\s]*)?\s*$")


def _domain(url: str) -> str:
    """Домен адреса без схемы, `www.` и пути: `youtube.com/watch…` -> то же."""
    bare = re.sub(r"^https?://", "", str(url or "").strip(), flags=re.IGNORECASE)
    bare = re.sub(r"^www\.", "", bare, flags=re.IGNORECASE)
    return bare.split("/")[0].strip().lower()


def _row_link(row: str) -> tuple:
    """Адрес строки материалов: (домен, есть полная ссылка)."""
    for _anchor, url in link_pairs(row):
        return _domain(url), True
    match = CAPTION_LINK_RE.match(str(row or "").strip())
    if match:
        return _domain(match.group("url")), True
    match = _LINK_RE.search(str(row or ""))
    if match:
        return _domain(match.group(0)), True
    for pair in PAIR_ANY_RE.finditer(str(row or "")):
        return _domain(pair.group(2)), bool(_SCHEME_RE.match(pair.group(2)))
    match = CAPTION_HOST_RE.match(str(row or "").strip())
    if match:
        return _domain(match.group("host")), False
    return "", False


#: v87 (пункт 1 «Обратная связь.docx», решение пользователя `per_page`):
#: раздел «VI. МАТЕРИАЛЫ ДЕЛА» печатается ПО СТРАНИЦАМ постановлений. Строка
#: раунда «Дело-Уточнение» описывает одну страницу .png (её имя видно в строке
#: окна), а прямой адрес прокурора становится ссылкой на весь документ:
#: «О принятии обращения к собственному производству», а многостраничный —
#: ещё и подпунктами «… – 1 страница», «… – 2 страница».
PER_PAGE_TITLE_RE = re.compile(
    r"(?P<title>[^\n]+?)\s*[—–-]\s*(?P<pages>\d+)\s*страниц\w*\s*$",
    re.IGNORECASE)
PER_PAGE_LINE_RE = re.compile(
    r"(?P<name>[^\n:]+)\s*:\s*(?P<url>https?://[^\s]+)", re.IGNORECASE)
#: Строка-подпункт «О возбуждении уголовного дела – 1 страница»: название
#: постановления целиком и номер страницы. Именно такие строки печатаются в
#: разделе «VI. МАТЕРИАЛЫ ДЕЛА» подпунктами «N.M» (класс `sub` в HTML).
#: v91 (решение `link_and_fix`): подпункт страницы печатается ГИПЕРССЫЛКОЙ на
#: адрес документа, поэтому строка несёт и адрес — «О возбуждении уголовного
#: дела № 0001-2 – 1 страница: https://…». Хвост необязателен: строки прежних
#: дел и строки без адреса остаются подпунктами.
PER_PAGE_SUB_RE = re.compile(
    r"^(?P<title>.+?)\s*[–—-]\s*(?P<page>\d+)\s*страниц\w*"
    r"(?:\s*:\s*(?P<url>https?://\S+))?\s*$", re.IGNORECASE)

#: Длинная подпись страницы из пользовательской формы содержит ещё имя
#: локального PNG: «Название — 1 страница · файл: 0001-1 — Шаг 2 — стр. 1».
#: Для HTML-ссылки показываем короткий номер страницы, а не имя файла.
MATERIAL_PAGE_CAPTION_RE = re.compile(
    r"^(?P<title>.+?)\s*[—–-]\s*(?P<page>\d+)\s*"
    r"(?:страниц\w*|стр\.?)"
    r"(?:\s*[·•]\s*файл\s*:\s*.*)?\s*$", re.IGNORECASE)


def is_page_subitem(line: str) -> bool:
    """Строка «… – 1 страница» — подпункт страниц постановления (v87, п.1)."""
    return bool(PER_PAGE_SUB_RE.match(str(line or "").strip()))


def document_page_rows(lines) -> list:
    """Разбор строк раунда «Дело-Уточнение»: страница -> документ (v87, п.1).

    Прокурор отвечает на вопрос окна, где каждая строка — одна страница .png
    постановления (имя файла видно в самой строке), и пишет рядом прямой адрес.
    Здесь строки разбираются на документы: имя страницы теряет хвост
    «— N страница»/«— N стр.», страницы одного постановления складываются
    вместе и остаются в том порядке, в каком их дал прокурор. Адрес берётся
    первый найденный у страниц документа — он и есть ссылка всего
    постановления. Строки без адреса остаются документами без ссылки (в
    разделе «VI. МАТЕРИАЛЫ ДЕЛА» они печатаются текстом).
    """
    docs: list = []
    index: dict = {}
    # v92 (пункты 4, 9 и 20 «Обратная связь.docx» выгрузки «Постановление_92.7z»,
    # решение пользователя `current_only`): «… пишет 4 страницы «О возбуждении
    # уголовного дела № 0001-1 – 4 страница[1]» когда страницы всего 2».
    # Строки раунда шли парами («1 страница», «2 страница» — дважды: окно
    # показывало страницы из архива версий), и каждая строка добавляла
    # документу страницу. Теперь страница считается один раз: повтор строки
    # с тем же номером страницы (или дословно той же строки без номера)
    # страниц документу не добавляет.
    seen_pages: dict = {}
    for raw in (lines or []):
        line = str(raw or "").strip()
        if not line:
            continue
        match = PER_PAGE_LINE_RE.match(line)
        url = ""
        name = line
        if match:
            url = match.group("url").rstrip(".,;:")
            name = match.group("name").strip()
        page_match = PER_PAGE_TITLE_RE.search(name)
        if page_match:
            title = page_match.group("title").strip()
        else:
            # Страницы в имени нет (одна страница, прокурор не назвал её) —
            # название документа остаётся дословно строкой прокурора.
            title = name.strip().rstrip(".,;:")
        title = title or name.strip()
        key = title.lower()
        row = index.get(key)
        if row is None:
            row = {"title": title, "url": "", "pages": 0}
            index[key] = row
            seen_pages[key] = set()
            docs.append(row)
        page_no = str(page_match.group("pages") or "").strip() \
            if page_match else ""
        marker = page_no or name.strip().lower()
        if marker not in seen_pages[key]:
            seen_pages[key].add(marker)
            row["pages"] += 1
        if url and not row["url"]:
            row["url"] = url
    return docs


def _page_label_key(value: str) -> str:
    """Нормализовать подпись страницы для точного восстановления URL."""
    text = str(value or "").casefold().replace("ё", "е")
    text = text.replace("—", "-").replace("–", "-")
    text = re.sub(r"\s+", " ", text)
    return re.sub(r"[^\w№]+", " ", text, flags=re.UNICODE).strip()


def dossier_links_from_history(case, page_labels) -> dict:
    """Извлечь подписанные URL страниц/видео из уже сохранённых ответов.

    Ответ на уточнение может уже содержать все страницы и видео. v94 проверял
    только ответ, целиком начинающийся с `https://`; многострочный список из
    «Ответ прокурора» не переносился в поля, и форма просила те же адреса ещё
    раз. Возвращаем только URL, привязанные явной подписью страницы; непонятные
    адреса не приписываем произвольному документу.
    """
    labels = {_page_label_key(label): str(label).strip()
              for label in (page_labels or []) if str(label or "").strip()}
    result = {"page_answers": {}, "video_url": "", "other_lines": []}
    sources = []
    links_row = getattr(case, "dossier_links", None) or {}
    sources.extend((str(line or ""), "") for line in (links_row.get("lines") or []))
    getter = getattr(case, "prosecutor_answer_rows", None)
    if callable(getter):
        try:
            sources.extend((str((answer or {}).get("text") or ""),
                            str((answer or {}).get("question") or ""))
                           for answer in getter())
        except Exception:
            pass

    seen_other = set()
    for body, question in sources:
        for raw in body.splitlines() or [body]:
            line = str(raw or "").strip()
            if not line:
                continue
            match = PER_PAGE_LINE_RE.match(line)
            if match:
                name = match.group("name").strip()
                url = match.group("url").rstrip(".,;:")
                key = _page_label_key(name)
                if key in labels and url:
                    result["page_answers"][labels[key]] = url
                    continue
            urls = [m.group(0).rstrip(".,;:") for m in _LINK_RE.finditer(line)]
            context = (question + " " + line).casefold()
            if urls and any(token in context for token in
                            ("видео", "видеозап", "видеофиксац", "bodycam", "body camera")):
                result["video_url"] = result["video_url"] or urls[0]
                continue
            if line not in seen_other:
                seen_other.add(line)
                result["other_lines"].append(line)
    return result


def per_page_material_lines(case) -> list:
    """Строки «VI. МАТЕРИАЛЫ ДЕЛА» с адресом именно своей страницы.

    В v94 документ сворачивался в одну запись с первым URL, после чего этот
    URL повторно ставился у всех подпунктов. На примере двух постановлений по
    две страницы адрес страницы 2 ордера мог оказаться у страницы 2 другого
    документа. Теперь многостраничные документы выводятся заголовком без URL,
    а каждый подпункт получает адрес из соответствующей строки прокурора.
    Если адреса страниц в старом деле одинаковы, сохраняется прежнее
    представление «общая ссылка документа + подпункты» для совместимости.
    """
    row = getattr(case, "dossier_links", None) or {}
    source_lines = [str(value or "").strip()
                    for value in (row.get("lines") or []) if str(value or "").strip()]
    docs = document_page_rows(source_lines)
    page_urls: dict = {}
    page_numbers: dict = {}
    document_urls: dict = {}
    for raw in source_lines:
        match = PER_PAGE_LINE_RE.match(raw)
        name = match.group("name").strip() if match else raw
        url = match.group("url").rstrip(".,;:") if match else ""
        page_match = PER_PAGE_TITLE_RE.search(name)
        if not page_match:
            if url:
                document_urls.setdefault(name.lower(), url)
            continue
        title = page_match.group("title").strip()
        page_no = int(page_match.group("pages"))
        key = title.lower()
        page_numbers.setdefault(key, set()).add(page_no)
        if url:
            page_urls.setdefault(key, {})[page_no] = url

    out: list = []
    for doc in docs:
        title = str(doc.get("title") or "").strip()
        if not title:
            continue
        key = title.lower()
        pages = int(doc.get("pages") or 0)
        urls_by_page = page_urls.get(key, {})
        unique_page_urls = {url for url in urls_by_page.values() if url}
        known_page_numbers = page_numbers.get(key) or set()
        incomplete_page_map = bool(urls_by_page) and set(urls_by_page) != set(known_page_numbers)
        doc_url = (str(doc.get("url") or "").strip()
                   or document_urls.get(key, ""))
        if pages > 1 and (len(unique_page_urls) > 1 or incomplete_page_map):
            # URL каждой страницы самостоятельный: общий заголовок не должен
            # присваивать адресу первой страницы всему документу.
            out.append(title)
            page_list = sorted(page_numbers.get(key) or range(1, pages + 1))
            for page in page_list:
                sub = f"{title} – {page} страница"
                url = str(urls_by_page.get(page) or "").strip()
                out.append(f"{sub}: {url}" if url else sub)
        else:
            # Для старых дел и публикаций, где весь документ имеет один URL,
            # сохраняем общую ссылку, а гиперссылки страниц ведём на неё.
            out.append(f"{title}: {doc_url}" if doc_url else title)
            if pages > 1:
                page_list = sorted(page_numbers.get(key) or range(1, pages + 1))
                for page in page_list:
                    sub = f"{title} – {page} страница"
                    url = str(urls_by_page.get(page) or doc_url).strip()
                    out.append(f"{sub}: {url}" if url else sub)
    # Видео и другие прямые ссылки из формы/ответа прокурора тоже являются
    # первичными материалами: включаем их с исходной подписью, а не полагаемся
    # на то, что ИИ повторно перенесёт URL в раздел VI.
    for raw in source_lines:
        match = PER_PAGE_LINE_RE.match(raw)
        name = match.group("name").strip() if match else raw
        if PER_PAGE_TITLE_RE.search(name):
            continue
        if collect_links(raw) and raw not in out:
            out.append(raw)
    return out


def apply_per_page_materials(fields: dict, case) -> int:
    """Подставить в раздел «Материалы дела» строки по страницам (v87, п.1).

    Возвращает число добавленных строк; 0 — когда ответа раунда
    «Дело-Уточнение» нет и раздел остаётся как его собрал ИИ.
    """
    try:
        rows = per_page_material_lines(case)
    except Exception:
        return 0
    if not rows:
        return 0
    materials = str((fields or {}).get("materials", "") or "").strip()
    kept = [line.strip() for line in materials.split("\n") if line.strip()]
    def title_key(value: str) -> str:
        text = str(value or "").casefold().replace("ё", "е")
        text = text.replace("—", "-").replace("–", "-")
        return re.sub(r"\s+", " ", text).strip(" .-:")

    titles = {title_key(row.split(":", 1)[0]) for row in rows}
    # Строки ИИ о тех же постановлениях не дублируются: раздел печатает их
    # по страницам, как просил прокурор. В старых ответах дефис/тире менялись.
    rest = []
    for line in kept:
        match = PER_PAGE_LINE_RE.match(line)
        head = match.group("name").strip() if match else line.split(":", 1)[0]
        if title_key(head) not in titles:
            rest.append(line)
    fields["materials"] = "\n".join(rows + rest).strip()
    fields["materials_links"] = collect_links(fields["materials"])
    return len(rows)


def clean_material_rows(materials: str) -> list:
    """Строки «VI. МАТЕРИАЛЫ ДЕЛА» без дублей по домену (v81).

    Полные ссылки принимаются все; строка с голым доменом убирается, если
    материал того же домена уже принят полной ссылкой (или ранее строкой),
    иначе остаётся текстом без ссылки. Строки без адреса не трогаем.
    """
    full: set = set()
    for row in str(materials or "").split("\n"):
        row = row.strip()
        if not row:
            continue
        domain, is_full = _row_link(row)
        if domain and is_full:
            full.add(domain)
    rows: list = []
    taken: set = set(full)
    for row in str(materials or "").split("\n"):
        row = row.strip()
        if not row:
            continue
        domain, is_full = _row_link(row)
        if domain and not is_full and domain in taken:
            # v81: дубль материала, уже данного полной ссылкой (замечание:
            # «далее идут дубликаты 3. и 4. с skrinshoter.ru и youtube.com»).
            continue
        if domain:
            taken.add(domain)
        rows.append(row)
    return rows


def materials_line_html(line: str, marks: dict) -> str:
    """Строка «Материалов дела» в HTML: подпись — текст ссылки (v80).

    Три случая: пара ИИ `[[якорь|адрес]]` печатается как есть; строка
    «Подпись: адрес» становится ссылкой с текстом подписи (адрес уходит в
    сноску и в `href`); прочее — как в разделах (`inline_plain_html`).
    """
    text = str(line or "").strip()
    match = CAPTION_LINK_RE.match(text)
    if match and not link_pairs(text):
        url = match.group("url").rstrip(".,;:")
        caption = match.group("caption").strip()
        page = MATERIAL_PAGE_CAPTION_RE.match(caption)
        if page:
            title = page.group("title").strip().rstrip("—–-").strip()
            # Markers in the source caption are formatting delimiters, not
            # title text. The link title itself is rendered in <strong> below.
            title = title.replace("**", "").replace("++", "")
            page_number = page.group("page").strip()
            href = html.escape(url, quote=True)
            return (
                '<a href="' + href + '" target="_blank" rel="noopener">'
                '<strong>' + html.escape(title + " —") + '</strong></a> '
                '<a href="' + href + '" target="_blank" rel="noopener">'
                '<strong>стр. ' + html.escape(page_number) + '</strong></a>')
        return ('<a href="' + html.escape(url, quote=True) + '" target="_blank" '
                'rel="noopener">' + html.escape(caption) + "</a>")
    return inline_plain_html(text, marks)


def materials_line_plain(line: str, marks: dict) -> str:
    """Та же строка для PNG: подпись остаётся, адрес — сноской `[N]`."""
    text = str(line or "").strip()
    match = CAPTION_LINK_RE.match(text)
    if match and not link_pairs(text):
        url = match.group("url").rstrip(".,;:")
        number = marks.setdefault(url, len(marks) + 1)
        return match.group("caption").strip() + " [" + str(number) + "]"
    return inline_plain(text, marks)


def _html_with_links(line: str) -> str:
    """Прежний помощник v72: текст с экранированием и кликабельными ссылками.

    Оставлен как обёртка над `inline_html` — его зовут прежние проверки и
    разбор дел v72–v79, где ссылки пришли без текста-якоря.
    """
    return inline_html(line)
