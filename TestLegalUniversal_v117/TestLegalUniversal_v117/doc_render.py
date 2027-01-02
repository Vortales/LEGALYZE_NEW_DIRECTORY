"""doc_render.py — постановление в PNG формата A4 (v27).

Что здесь важно (и почему именно так):

* **A4 при 200 dpi** = 1654×2339 px. Это «полноценный документ», который
  можно распечатать, а не картинка «на глазок».
* **Шапка**: герб по центру, дата и номер справа, название ведомства и
  подразделения по центру, заголовок документа — как в примерах IAD.
* **Водяной знак** — очень бледный герб по центру текста: он не мешает
  читать и печатать документ.
* **Многостраничность**: текст постановляющей части разбивается на страницы
  по реальной высоте строк; на каждой странице повторяется колонтитул
  «стр. N из M». Подписи и печать — только на последней странице.
* **Реквизиты внизу**: печать слева, подпись (инициал + фамилия «красивым»
  шрифтом) и должность справа.

Шрифты документа: основной текст использует PT Serif, а подпись — встроенный
рукописный Marck Script. Гарнитуры приложения входят в поставляемые ресурсы.
"""

from __future__ import annotations

import random
import re
import sys
from contextvars import ContextVar
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

#: A4 при 200 dpi.
DPI = 200
PAGE_W = int(8.27 * DPI)   # 1654
PAGE_H = int(11.69 * DPI)  # 2339
_PAGE_HEIGHT_OVERRIDE = ContextVar("doc_render_page_height", default=None)


def current_page_height() -> int:
    """Current renderer canvas height (A4 normally, tall in continuous mode)."""
    value = _PAGE_HEIGHT_OVERRIDE.get()
    return int(value) if value else PAGE_H


MARGIN_X = 150
MARGIN_TOP = 120
MARGIN_BOTTOM = 150

#: v34 (замечание «печать налезала на текст»): печать бланка Прокурора/ОГП —
#: половина прежних 330 px (165 px). Так было в v34–v81.
#: Прежний размер печати бланка IAD (v79, решение `iad_240`) — от него v82
#: считает единый размер: 240 px ≈ 30 мм при 200 dpi.
IAD_STAMP_SIZE_V79 = 240
#: v82 (пункт 3 «Обратная связь.docx», решение `stamp_uniform_264`): «все
#: stamp_x.png приведи к единому размеру как в LSCSD в „Постановление IAD и ID“
#: и увеличь на 10% размер» — один размер печати на всех бланках постановлений:
#: 240 px (LSCSD в IAD) + 10% = 264 px. Страницы «Дела» не трогаем.
STAMP_SIZE_STEP = 1.10
STAMP_UNIFORM_SIZE = int(round(IAD_STAMP_SIZE_V79 * STAMP_SIZE_STEP))   # 264 px
GOV_STAMP_SIZE = STAMP_UNIFORM_SIZE
IAD_STAMP_SIZE = STAMP_UNIFORM_SIZE
#: Сдвиг печати IAD: «капельку вправо» и «немного вверх» (v79).
IAD_STAMP_SHIFT_X = 40
IAD_STAMP_SHIFT_UP = 20
#: Запас до колонтитула («стр. N из M» рисуется на `PAGE_H - 84`): печать не
#: должна его накрывать (v79, с v82 — на обоих бланках).
FOOTER_CLEARANCE = 100
#: Ниже прежних 165 px печать не уменьшается даже впритык к тексту (v79):
#: минимум v34–v81 сохранён, чтобы единый размер 264 px не вытеснял текст.
MIN_IAD_STAMP_SIZE = 330 // 2                  # 165 px
#: v82 (решение `stamp_random_tilt`): печать поворачивается на несколько
#: градусов влево/вправо «для правдоподобности» — предел наклона, градусы.
STAMP_TILT_MAX = 4.0

INK = (24, 26, 32)
MUTED = (90, 96, 108)
LINE = (170, 176, 188)
ACCENT = (18, 38, 84)

CANCEL = ImageFont.Layout.RAQM if hasattr(ImageFont, "Layout") else None

#: A bundled handwritten face is used for signatures; Marck Script supports
#: both Latin and Cyrillic names and is shipped with this version.
SCRIPT_FONT_NAMES = ("MarckScript-Regular.ttf", "Caveat-Regular.ttf")

#: All document text roles use the bundled PT Serif faces. Do not substitute
#: system fonts: typography must remain identical on supported machines.
SERIF_REGULAR = ("PTSerif-Regular.ttf",)
SERIF_BOLD = ("PTSerif-Bold.ttf",)
SERIF_ITALIC = ("PTSerif-Italic.ttf",)
SANS_NAMES = ("PTSerif-Regular.ttf",)


def _first_existing(candidates) -> Path | None:
    for path in candidates:
        try:
            if path and Path(path).is_file():
                return Path(path)
        except Exception:
            continue
    return None


class Fonts:
    """Набор шрифтов документа с безопасным фоллбэком."""

    def __init__(self, base_dir: Path | None = None, bold=None, data_dirs=None):
        base = Path(base_dir) if base_dir else Path(__file__).resolve().parent
        data = base / "data"
        # Папки со шрифтами: `data/fonts` рядом с программой и в штатных местах
        # приложения (см. `_resource_dirs`) + системные шрифты Windows.
        font_dirs = []
        for folder in list(data_dirs or []) + [data, base]:
            candidate = Path(folder) / "fonts"
            font_dirs.append(candidate)
            font_dirs.append(Path(folder))
        fonts_dir = data / "fonts"
        system = Path("/usr/share/fonts/truetype/dejavu")
        win = Path("C:/Windows/Fonts")

        def pick(names, extra_dirs, fallback):
            paths = []
            for folder in extra_dirs:
                for name in names:
                    paths.append(Path(folder) / name)
            found = _first_existing(paths)
            return found or fallback

        dirs = tuple(font_dirs) + (data, fonts_dir, system, win)
        sans = pick(SANS_NAMES, dirs, None)
        regular = pick(SERIF_REGULAR, dirs, sans)
        bold = pick(SERIF_BOLD, dirs, regular)
        italic = pick(SERIF_ITALIC, dirs, regular)
        self.body_path = regular or sans
        self.bold_path = bold or self.body_path
        self.italic_path = italic or self.body_path
        self.sans_path = sans or regular
        script = pick(SCRIPT_FONT_NAMES, tuple(font_dirs) + (fonts_dir, data, system, win), None)
        self.script_is_handwritten = script is not None
        self.script_path = script or self.italic_path
        self._cache: dict = {}

    def get(self, size: int, kind: str = "body"):
        """kind: body | bold | italic | sans | script."""
        path = {
            "body": self.body_path,
            "bold": self.bold_path,
            "italic": self.italic_path,
            "sans": self.sans_path,
            "script": self.script_path,
        }.get(kind, self.body_path)
        key = (str(path), int(size))
        if key not in self._cache:
            try:
                self._cache[key] = ImageFont.truetype(str(path), int(size))
            except Exception:
                self._cache[key] = ImageFont.load_default()
        return self._cache[key]


# --------------------------------------------------------------------------- #
#  v57: русская типографика — неразрывные связки и красная строка
# --------------------------------------------------------------------------- #
# Источник правил — «Рекомендация.txt» в корне репозитория:
#   * короткие служебные слова (предлоги, союзы, частицы), инициалы,
#     сокращения («г.», «стр.», «№», «§»), числа с единицами не должны
#     оставаться в конце строки в одиночестве;
#   * частицы «бы/б/ли/ль/же/ж», тире и «и т. д.» наоборот не отрываются от
#     ПРЕДЫДУЩЕГО слова;
#   * отступ (красная строка) — только в начале абзаца, 1,25 см;
#   * если из-за связки строка становится «жидкой», правилом можно пренебречь.

NB = "\u00a0"            # неразрывный пробел
BREAK_SOFT = "\u200b"    # здесь переносить МОЖНО (мягкая связка)
BREAK_HARD = "\u200c"    # здесь переносить можно только ради плотности

# Вариант красной строки (ВЫБРАН вариант «all» — решение пользователя v57:
# «Сделай вариант 2 „all“ — отступ у ВСЕХ абзацев»):
#   "all"       — отступ у всех абзацев основного текста (ВЫБРАН);
#   "gost"      — по ГОСТ: первый абзац после заголовка без отступа;
#   "with_gaps" — отступ у всех + отбивка между абзацами.
# Значения «all»/«with_gaps» оставлены для сравнения: см.
# «Примеры_v57_красная_строка.png».
RED_LINE_VARIANT = "all"
# Вариант неразрывных связок:
#   "always"    — связки не рвутся никогда (выбор v57);
#   "mixed"     — «жёсткие» (инициалы, «№», числа, тире) не рвутся, предлоги
#                 могут уехать ради плотности строки (ВЫБРАН в v67);
#   "exception" — ради плотности рвётся любая связка.
# v67: пользователь решил внедрить «Рекомендация.txt» ПОЛНОСТЬЮ, а в ней есть
# «Главное исключение»: «если строка при переносе короткого слова становится
# слишком „жидкой“ … правилом допускается пренебречь ради сохранения ровной
# плотности текста». Вариант «mixed» применяет это исключение только к мягким
# связкам (предлоги/союзы/частицы) и никогда не рвёт жёсткие («А. С. Пушкин»,
# «№ 5», «100 руб.», «2026 г.», тире). Сравнение — «Примеры_v57_связки_узкая_
# колонка.png».
BIND_VARIANT = "mixed"

# v59: выравнивание по ширине. Раньше пробел разрешалось тянуть максимум в
# 2.6 раза, поэтому на строках с малым числом пробелов правый край оставался
# «рваным» (в AG-2 — 9 строк из 22, худший недобор 122 px). Теперь строка
# доходит до поля, а чтобы не появлялись «дыры», перед растяжкой слова
# перекидываются из следующей строки (`_rebalance`).
JUSTIFY_LAST_LINE = False     # последняя строка абзаца — по левому краю
SPACE_STRETCH_LIMIT = 3.2     # выше этого пробел не тянем — перекидываем слово
SPACE_HARD_LIMIT = 4.5        # абсолютный максимум, если перекинуть нечего

# v67 (решение пользователя по «Рекомендация.txt»: «уменьшение табуляции …
# только для красной строки, сами блоки „ПОСТАНОВИЛ“, „УСТАНОВИЛ“ НЕ ТРОГАЙ.
# Например с 1,25 см уменьшить до 1,15 см»): связный текст (вводная часть и
# раздел «УСТАНОВИЛ») печатается с абзацным отступом 1,15 см, а нумерованные
# пункты постановляющей части остаются 1,25 см (ГОСТ) — их отступ не менялся.
RED_LINE_CM = 1.15
RED_LINE_PX = int(round(RED_LINE_CM / 2.54 * DPI))              # 1,15 см ≈ 91 px
RED_LINE_POINTS_CM = 1.25
RED_LINE_POINTS_PX = int(round(RED_LINE_POINTS_CM / 2.54 * DPI))  # 1,25 см ≈ 98 px
# Насколько «жидкой» должна быть строка, чтобы связку разрешили порвать.
DENSITY_FILL_MIN = 0.78

# v71 (замечание пользователя по выгрузке «Постановление_70.7z», п.3, решение
# `fix_bind`): потолок длины неразрывного куска в символах. Цепочка ссылок
# «частью 1 статьи 15.1, частью 1 статьи 15.6, частью 1 статьи 16.10
# Уголовного кодекса…» склеивалась правилами связок в ОДИН кусок (~74 знака,
# ~700 px): перенос не мог его ни растянуть, ни безопасно порвать, и строка
# пункта 2 обрывалась на 844 px из 1354 — тот самый «рваный» край без
# выравнивания на «0001-6 — Этап 3 — стр. 2.png». Кусок длиннее потолка
# режется на звенья по границам связок (`_split_long_chunk`).
BIND_CHUNK_MAX_CHARS = 48

# Предлоги и союзы из 1–2 букв: «в кино», «и ночь», частицы «не»/«ни».
SHORT_WORDS = {
    "в", "к", "о", "с", "у", "а", "и",
    "во", "до", "за", "из", "ко", "на", "об", "от", "по", "со",
    "но", "да", "ни", "то", "же", "бы", "не",
}
# Сокращения, которые не отрываются от следующего слова: «стр. 15», «№ 5».
SHORT_ABBR = {
    "г.", "гг.", "стр.", "рис.", "№", "п.", "пп.", "т.", "д.", "к.", "§",
    "ст.", "ч.", "пункт", "пункта", "пунктом", "статья", "статьи", "статьей",
    "глава", "главы", "главой", "часть", "части", "частью",
}
# Частицы ПОСЛЕ слова остаются на строке со словом перед ними.
POSTFIX_PARTICLES = {"бы", "б", "ли", "ль", "же", "ж"}


def _is_number(token: str) -> bool:
    clean = token.replace(",", "").replace(".", "").replace("-", "")
    return bool(clean) and clean.isdigit()


def _is_initials(token: str) -> bool:
    """«А.», «А.С.» — инициалы перед фамилией."""
    if not token.endswith("."):
        return False
    core = token.replace(".", "")
    return 1 <= len(core) <= 2 and core.isalpha() and core.upper() == core


def _ends_enumeration(token: str) -> bool:
    """Слово закрывает звено перечисления: кончается запятой/точкой с запятой.

    v71 (решение пользователя `fix_bind`): после запятой неразрывная связка не
    держится. Запятая — естественное место переноса, а склейка «через запятую»
    превращала перечисление статей в один длинный кусок, который строка не
    могла принять целиком (рваный край в блоке «ПОСТАНОВИЛ»). Числа с запятой
    ВНУТРИ («15,1») не затрагиваются: проверяется только последний символ.
    """
    return str(token or "").rstrip("»\"')").endswith((",", ";"))


def _bind_flags(words: list) -> tuple:
    """Возвращает (glue, hard) для пробелов между словами (v57).

    `glue[i]` — пробел между `words[i]` и `words[i+1]` рвать нельзя;
    `hard[i]` — связку нельзя рвать даже ради плотности строки.
    """
    count = max(len(words) - 1, 0)
    glue = [False] * count
    hard = [False] * count
    for index, word in enumerate(words):
        low = word.lower().strip(",;:«»\"'()")
        prev_low = words[index - 1].lower().strip(",;:«»\"'()") if index else ""
        last = index >= len(words) - 1
        # 1. Предлог/союз/частица перед словом — мягкая связка: «в кино».
        if low in SHORT_WORDS and not last:
            glue[index] = True
        # 2. Сокращение перед цифрой или словом — жёсткая: «стр. 15», «№ 5».
        # Исключение: хвост перечисления «и т. д.», «и т. п.» — он уже склеен
        # с «т.», а следующее слово притягивать не должен.
        tail = low in ("д.", "п.", "др.", "пр.") and prev_low in ("т.", "и")
        if low in SHORT_ABBR and not last and not tail:
            glue[index] = hard[index] = True
        # 3. Инициалы: «А. С. Пушкин» — цепочка до фамилии.
        if _is_initials(word) and not last:
            glue[index] = hard[index] = True
        # 4. Число перед словом/значком: «100 руб.», «50 %», «2026 г.».
        if _is_number(word) and not last:
            glue[index] = hard[index] = True
        # 5. Частица после слова: «сделал бы» — держим со словом слева.
        if low in POSTFIX_PARTICLES and index > 0:
            glue[index - 1] = hard[index - 1] = True
        # 6. Тире остаётся на строке с предыдущим словом, новую строку с него
        #    не начинаем: «Москва — столица».
        if word in ("—", "–", "-") and index > 0:
            glue[index - 1] = hard[index - 1] = True
            if not last:
                glue[index] = hard[index] = True
        # 7. «и т. д.», «и т. п.», «и др.», «и пр.» — одним куском.
        if low in ("д.", "п.", "др.", "пр.") and prev_low == "т.":
            glue[index - 1] = hard[index - 1] = True
        if low == "т." and prev_low == "и":
            glue[index - 1] = hard[index - 1] = True
    # 8. v71 (решение пользователя `fix_bind`): запятая/точка с запятой
    #    закрывают звено перечисления — связка ПОСЛЕ такого слова не держится.
    #    Иначе «…предусмотренных частью 1 статьи 15.1, частью 1 статьи 15.6,
    #    частью 1 статьи 16.10 Уголовного кодекса…» склеивалось в один кусок
    #    (правила 2 и 4: «частью» ∈ SHORT_ABBR, «15.1,» — число), перенос не
    #    мог его ни растянуть, ни порвать, и строка обрывалась на 844 px из
    #    1354 («0001-6 — Этап 3 — стр. 2.png»).
    for index in range(count):
        if _ends_enumeration(words[index]):
            glue[index] = False
            hard[index] = False
    return glue, hard


def _bind_chunks(paragraph: str) -> list:
    """Делит абзац на куски, которые НЕЛЬЗЯ разрывать (v57).

    Возвращает список `[текст, можно_ли_порвать_ради_плотности]`. Внутри куска
    части склеены неразрывным пробелом, поэтому строка всегда переносится
    целиком: «в кино», «№ 301», «А. С. Пушкин», «100 руб.».
    """
    words = str(paragraph or "").split()
    if not words:
        return []
    glue, hard = _bind_flags(words)
    chunks: list = []
    for index, word in enumerate(words):
        if index and glue[index - 1]:
            # v67: внутри куска помечаем, КАКАЯ это связка. «Рекомендация.txt»
            # внедряется полностью, и её «Главное исключение» разрешает порвать
            # связку ради плотности строки — но только МЯГКУЮ (предлог/союз/
            # частица). Жёсткие (инициалы, «№», числа с единицами, тире,
            # частицы после слова) не рвутся никогда. Маркеры нулевой ширины,
            # `_chunk_text` их убирает, поэтому на измерение и печать они не
            # влияют — ими пользуется только `_soft_split`.
            mark = BREAK_HARD if hard[index - 1] else BREAK_SOFT
            chunks[-1][0] = f"{chunks[-1][0]}{NB}{mark}{word}"
            # связка жёсткая, если её нельзя рвать ради плотности
            chunks[-1][1] = not hard[index - 1]
        else:
            chunks.append([word, False])
    if BIND_CHUNK_MAX_CHARS:
        capped: list = []
        for chunk in chunks:
            capped.extend(_split_long_chunk(chunk))
        chunks = capped
    return chunks


#: Разделители внутри куска (пробел, неразрывный пробел, маркеры связок).
SEPARATORS = " " + NB + BREAK_SOFT + BREAK_HARD


def _split_long_chunk(chunk) -> list:
    """Режет слишком длинную неразрывную связку на звенья (v71).

    Решение пользователя `fix_bind`: потолок `BIND_CHUNK_MAX_CHARS`. Разрез
    делается только по границам связок (неразрывный пробел) и только безопасно —
    теми же правилами, что и `_soft_split`: служебное слово (предлог, «№»,
    инициал) не остаётся последним в звене, а новое звено не начинается с
    элемента, привязанного к предыдущему слову (тире, частица, инициал).
    Точка разреза — ПОСЛЕДНЯЯ безопасная граница, которая укладывается в
    потолок: звенья остаются максимально длинными, плотность строки не страдает.
    Если безопасной границы нет, кусок возвращается как есть (текст в этом
    случае режется по словам защитой в `_wrap_rows` — как и раньше).
    """
    text = _chunk_raw(chunk)
    if len(_chunk_text(chunk)) <= BIND_CHUNK_MAX_CHARS:
        return [chunk]
    pieces: list = []
    while NB in text and len(_chunk_text(text)) > BIND_CHUNK_MAX_CHARS:
        best = -1
        for position in [i for i, char in enumerate(text) if char == NB]:
            head_raw = text[:position]
            if len(_chunk_text(head_raw)) > BIND_CHUNK_MAX_CHARS:
                break
            tail_raw = text[position + 1:].lstrip(SEPARATORS)
            head_words = _chunk_text(head_raw).split()
            tail_words = _chunk_text(tail_raw).split()
            if not head_words or not tail_words:
                continue
            if _is_dangling_tail_word(head_words[-1]):
                continue
            if _is_bad_row_start(tail_words[0]):
                continue
            best = position
        if best < 0:
            break
        pieces.append([text[:best], bool(chunk[1]) if len(chunk) > 1 else False])
        text = text[best + 1:].lstrip(SEPARATORS)
    if text:
        pieces.append([text, bool(chunk[1]) if len(chunk) > 1 else False])
    return pieces or [chunk]


def _chunk_raw(chunk) -> str:
    """Текст куска КАК ЕСТЬ — с неразрывными пробелами и маркерами связок."""
    return str(chunk[0]) if isinstance(chunk, (list, tuple)) else str(chunk)


def _first_word_end(raw: str) -> int:
    """Длина первого слова в тексте куска (до пробела/маркера)."""
    for index, char in enumerate(raw):
        if char in SEPARATORS:
            return index
    return len(raw)


def _is_dangling_tail_word(word: str) -> bool:
    """Слово нельзя оставлять ПОСЛЕДНИМ в строке (служебное/инициал)."""
    if not word:
        return False
    low = word.lower().strip(",;:«»\"'()")
    return low in SHORT_WORDS or low in SHORT_ABBR or _is_initials(word)


def _is_bad_row_start(word: str) -> bool:
    """С этого слова строка начинаться не должна (привязано к ПРЕДЫДУЩЕМУ).

    По «Рекомендация.txt» к предыдущему слову привязаны тире («Москва —
    столица») и частицы после слова («сделал бы», «вряд ли», «все же»), а
    инициалы — друг к другу и к фамилии. Всё остальное начинать строку может:
    «№ 5», «ст. 12», «п. 2.11», «100 руб.» остаются вместе со СВОИМ словом,
    поэтому перенос всей связки на новую строку правило не нарушает.
    """
    if not word:
        return False
    if word in ("—", "–", "-"):
        return True
    low = word.lower().strip(",;:«»\"'()")
    return low in POSTFIX_PARTICLES or _is_initials(word)


def _soft_split(chunk) -> tuple:
    """Делит кусок по ПЕРВОЙ «чистой» мягкой связке: (голова, хвост).

    v67: исключение из «Рекомендация.txt» («слишком „жидкая“ строка») можно
    применять только там, где связка мягкая. Поэтому:

    * жёсткие связки (тире, «№ 5», «А. С. Пушкин», «100 руб.», «сделал бы»)
      не рвутся никогда — иначе новая строка начиналась бы с тире;
    * служебное слово не остаётся в конце строки: если голова кончается
      предлогом/союзом/сокращением, забираем вместе с ним следующее слово
      (поведение v59: «к» + «обращению»);
    * хвост не начинается с элемента, привязанного к предыдущему слову.

    Возвращает ("", ""), если безопасно порвать негде. Маркеры внутри частей
    сохраняются, поэтому хвост можно делить ещё раз.
    """
    text = _chunk_raw(chunk)
    if BREAK_SOFT not in text:
        return "", ""
    positions = [index for index, char in enumerate(text) if char == BREAK_SOFT]
    for position in positions:
        head_raw = text[:position]
        tail_raw = text[position + 1:].lstrip(SEPARATORS)
        head_words = _chunk_text(head_raw).split()
        tail_words = _chunk_text(tail_raw).split()
        if not head_words or not tail_words:
            continue
        if _is_dangling_tail_word(head_words[-1]):
            # служебное слово уезжает на новую строку вместе со своим словом
            if len(tail_words) < 2:
                continue
            end = _first_word_end(tail_raw)
            moved, rest = tail_raw[:end], tail_raw[end:].lstrip(SEPARATORS)
            if not moved or not rest:
                continue
            head_raw = f"{head_raw}{NB}{moved}"
            tail_raw = rest
            head_words = _chunk_text(head_raw).split()
            tail_words = _chunk_text(tail_raw).split()
            if not tail_words or _is_dangling_tail_word(head_words[-1]):
                continue
        if _is_bad_row_start(tail_words[0]):
            continue
        return head_raw, tail_raw
    return "", ""


def _hard_split(chunk) -> tuple:
    """Крайний случай: строка осталась «жидкой», а мягких связок в куске нет.

    «Рекомендация.txt», «Главное исключение»: «если строка при переносе
    короткого слова становится слишком „жидкой“ (между словами появляются
    огромные дыры, особенно при выравнивании по ширине), правилом допускается
    пренебречь ради сохранения ровной плотности текста».

    Применяется только в `_rebalance`, когда строка иначе не доходит до правого
    поля, и только безопасно: служебное слово не остаётся в конце строки, а
    новая строка не начинается с тире, частицы после слова или инициала. Тире
    при этом уходит наверх вместе со своим словом («Москва —» | «столица»), как
    того же требует рекомендация.
    """
    words = _chunk_text(chunk).split()
    for index in range(1, len(words)):
        head_words, tail_words = words[:index], words[index:]
        if _is_dangling_tail_word(head_words[-1]):
            continue
        if _is_bad_row_start(tail_words[0]):
            continue
        return " ".join(head_words), " ".join(tail_words)
    return "", ""


def _chunk_text(chunk) -> str:
    """Текст куска без служебных маркеров (кусок — пара [текст, рвать_можно])."""
    text = str(chunk[0]) if isinstance(chunk, (list, tuple)) else str(chunk)
    return text.replace(NB, " ").replace(BREAK_SOFT, "").replace(BREAK_HARD, "")


def _row_text(row: list) -> str:
    """Строка для измерения/рисования: куски через обычный пробел."""
    return " ".join(_chunk_text(chunk) for chunk in row)


def _wrap_rows(draw, text: str, font, max_width: int,
               first_width: int | None = None) -> list:
    """Перенос по словам с учётом реальной ширины строки.

    v57: строка режется не по пробелам, а по «кускам» `_bind_words` —
    предлог уезжает на новую строку вместе со словом, «№» — с номером,
    инициалы — с фамилией. Затем (вариант `BIND_VARIANT`) слишком «жидкая»
    строка забирает первое слово следующей, то есть связка рвётся ради
    плотности — как разрешает «Рекомендация.txt».
    """
    lines: list = []
    for paragraph in str(text or "").split("\n"):
        chunks = _bind_chunks(paragraph)
        if not chunks:
            lines.append("")
            continue
        rows: list = []          # каждая строка — список кусков
        current: list = []
        for chunk in chunks:
            # v57: САМАЯ первая строка абзаца короче на красную строку —
            # лимит действует, пока не начата вторая строка (`not rows`).
            limit = first_width if (first_width and not rows) else max_width
            # Защита: связка из 3–4 слов может оказаться шире строки. Тогда
            # кусок всё равно режется по пробелам — иначе текст уехал бы за
            # поля (в рекомендации это «жидкая строка», а не вылет за край).
            parts = [chunk]
            if draw.textlength(_chunk_text(chunk), font=font) > limit:
                parts = [[word, False] for word in _chunk_text(chunk).split()]
            for part in parts:
                probe = _row_text(current + [part])
                if not current or draw.textlength(probe, font=font) <= limit:
                    current.append(part)
                else:
                    rows.append(current)
                    current = [part]
        rows.append(current)
        if len(rows) > 1:
            if BIND_VARIANT != "always":
                rows = _fix_density(draw, rows, font, max_width)
            # v59: снимаем «рваный» правый край — слова перекидываются между
            # строками до того, как пробелы начнут растягиваться.
            rows = _rebalance(draw, rows, font, max_width, first_width=first_width)
        lines.extend([row for row in rows if row])
    return lines


def _fix_density(draw, rows: list, font, max_width: int) -> list:
    """Разрешает «жидким» строкам забрать начало следующей (v57).

    Правило из «Рекомендация.txt»: если из-за неразрывной связки строка стала
    слишком разреженной, связкой можно пренебречь ради ровной плотности.
    Работает только когда это реально нужно (`BIND_VARIANT`) и только если
    строка после переноса всё ещё влезает в ширину абзаца.
    """
    if BIND_VARIANT == "always":
        return rows
    for index in range(len(rows) - 1):
        row, nxt = rows[index], rows[index + 1]
        while nxt:
            width = draw.textlength(_row_text(row), font=font)
            if width >= max_width * DENSITY_FILL_MIN:
                break
            if BIND_VARIANT == "exception":
                # самый мягкий режим: рвётся любая связка (по первому пробелу)
                head, _, tail = _chunk_text(nxt[0]).partition(" ")
            elif nxt[0][1] or BREAK_SOFT in _chunk_raw(nxt[0]):
                head, tail = _soft_split(nxt[0])
            else:
                head = tail = ""
            if not head or not tail:
                break
            probe = _row_text(row + [[head, False]])
            if draw.textlength(probe, font=font) > max_width:
                break
            row.append([head, False])
            nxt[0] = [tail, False]
    return [row for row in rows if row]


def _wrap(draw, text: str, font, max_width: int, first_width: int | None = None) -> list:
    """Строки абзаца как текст (для проверок и простых мест)."""
    return [_row_text(row) for row in
            _wrap_rows(draw, text, font, max_width, first_width=first_width)]


def _rebalance(draw, rows: list, font, max_width: int,
               first_width: int | None = None) -> list:
    """Выравнивает строки абзаца по плотности (v59).

    Задача: строка должна доходить до правого поля, но пробелы не должны
    превращаться в «дыры». Поэтому перед растяжкой считаем, во сколько раз
    придётся увеличить пробел. Если больше `SPACE_STRETCH_LIMIT` — забираем
    слово из следующей строки; если пробел пришлось бы наоборот сжимать —
    отдаём последнее слово вперёд.

    v59: у ПЕРВОЙ строки абзаца ширина меньше на красную строку. Без этого она
    наполнялась до полной ширины, при отрисовке места не хватало, и пробелы
    «схлопывались» («ГражданинLordikClaw…»).

    Работает только с готовыми строками: слова заново не переносятся, поэтому
    красная строка и отступы не меняются.
    """
    rows = [list(row) for row in (rows or [])]
    if not rows:
        return rows
    natural = draw.textlength(" ", font=font) or 1

    def row_width(row) -> float:
        return draw.textlength(_row_text(row), font=font)

    for index in range(len(rows) - 1):
        row, nxt = rows[index], rows[index + 1]
        limit = first_width if (first_width and index == 0) else max_width
        # 1. Строка «жидкая» — забираем слова из следующей, пока не станет
        #    плотной и пока влезает в ширину. v59: переносим только ЦЕЛЫЕ
        #    куски — иначе отрывался предлог от своего слова
        #    («заявления от гражданина и приложенных к» + «обращению»).
        for _ in range(3):
            words = _row_text(row).split()
            if len(words) < 2 or not nxt:
                break
            need = (limit - row_width(row)) / (len(words) - 1)
            if need <= natural * SPACE_STRETCH_LIMIT:
                break
            piece = nxt[0]
            if row_width(row + [piece]) > limit:
                # Крайний случай: целый кусок не влезает, а строка осталась бы
                # «жидкой». v67: кусок делится ТОЛЬКО по мягкой связке и только
                # так, чтобы служебное слово не осталось в конце строки, а новая
                # строка не началась с тире/«№»/инициала (`_soft_split`). Раньше
                # здесь был разрез по первому пробелу с ручной поправкой на
                # предлог — он мог начать строку с тире («— и было записано»).
                head, tail = _soft_split(piece)
                if not head or not tail:
                    # «Главное исключение» рекомендации: ровная плотность важнее
                    # связки, но рвём безопасно (`_hard_split`).
                    head, tail = _hard_split(piece)
                if not head or not tail:
                    break
                if row_width(row + [[head, False]]) > limit:
                    break
                row.append([head, False])
                nxt[0] = [tail, False]
                continue
            row.append(piece)
            nxt.pop(0)
        # 2. Обратный случай: пробел пришлось бы сжимать сильнее нормы —
        #    отдаём последнее слово в следующую строку.
        for _ in range(2):
            words = _row_text(row).split()
            if len(words) < 3:
                break
            need = (limit - row_width(row)) / (len(words) - 1)
            if need >= natural * 0.55:
                break
            tail_word = row.pop()
            if row_width([tail_word] + nxt) > max_width:
                row.append(tail_word)
                break
            nxt.insert(0, tail_word)
    return [row for row in rows if row]


def draw_rows(draw, rows: list, font, x: int, y: int, max_width: int,
              line_h: int, fill=None, first_indent: int = 0,
              justify_last: bool = False) -> int:
    """Рисует готовые строки-ряды с выравниванием ПО ШИРИНЕ (v57).

    Ряды уже нарезаны с учётом неразрывных связок и красной строки, поэтому
    здесь НЕ происходит повторный перенос — только раскладка пробелов.
    Первая строка ряда сдвинута на `first_indent` и короче на столько же.
    Возвращает новое значение `y`.
    """
    fill = fill or INK
    for index, row in enumerate(rows):
        text_line = _row_text(row)
        words = text_line.split()
        shift = first_indent if index == 0 else 0
        line_x = x + shift
        line_width = max_width - shift
        last_line = index == len(rows) - 1
        if not words:
            y += line_h
            continue
        if last_line and not justify_last:
            draw.text((line_x, y), text_line, font=font, fill=fill, anchor="la")
            y += line_h
            continue
        if len(words) == 1:
            draw.text((line_x, y), words[0], font=font, fill=fill, anchor="la")
            y += line_h
            continue
        words_width = sum(draw.textlength(word, font=font) for word in words)
        natural = draw.textlength(" ", font=font) or 1
        space = (line_width - words_width) / (len(words) - 1)
        # v59: строки уже перебалансированы (`_rebalance`), поэтому здесь
        # пробел тянется ровно до поля. Потолок оставлен только как страховка
        # от совсем уж «дырявой» строки.
        space = min(space, natural * SPACE_HARD_LIMIT)
        cursor = float(line_x)
        for word_index, word in enumerate(words):
            draw.text((cursor, y), word, font=font, fill=fill, anchor="la")
            cursor += draw.textlength(word, font=font)
            if word_index < len(words) - 1:
                cursor += space
        y += line_h
    return y


def draw_justified(draw, text: str, font, x: int, y: int, max_width: int,
                   line_h: int, fill=None, justify_last: bool = False,
                   first_indent: int = 0) -> int:
    """Рисует текст с выравниванием ПО ШИРИНЕ (как в документе Word).

    v33 (замечание): текст в бланке был выровнен по левому краю — строки
    заканчивались «лесенкой». Теперь каждая строка абзаца, кроме последней,
    растягивается до ширины абзаца за счёт межсловных пробелов.

    Реализация: для каждой строки считаем «лишнее» место и раздаём его
    пробелам. Слова рисуются по одному, поэтому ширина строки получается
    ровно `max_width` без искажения самих слов.

    Возвращает новое значение `y` (низ последней строки).
    """
    fill = fill or INK
    lines = _wrap(draw, text, font, max_width, first_width=max_width - first_indent)
    for index, line in enumerate(lines):
        words = line.split()
        last_line = index == len(lines) - 1
        # v57: первая строка сдвинута вправо на красную строку и короче.
        shift = first_indent if index == 0 else 0
        line_x = x + shift
        line_width = max_width - shift
        if not words:
            y += line_h
            continue
        if last_line and not justify_last:
            # последняя строка абзаца остаётся как есть — иначе «рваный» край
            draw.text((line_x, y), line, font=font, fill=fill, anchor="la")
            y += line_h
            continue
        if len(words) == 1:
            draw.text((line_x, y), words[0], font=font, fill=fill, anchor="la")
            y += line_h
            continue
        words_width = sum(draw.textlength(word, font=font) for word in words)
        gap_total = line_width - words_width
        space = gap_total / (len(words) - 1)
        natural = draw.textlength(" ", font=font) or 1
        # v59: до поля, с той же страховкой, что и в `draw_rows`.
        space = min(space, natural * SPACE_HARD_LIMIT)
        space = max(space, natural * 0.6)
        cursor = float(line_x)
        for word_index, word in enumerate(words):
            draw.text((cursor, y), word, font=font, fill=fill, anchor="la")
            cursor += draw.textlength(word, font=font)
            if word_index < len(words) - 1:
                cursor += space
        y += line_h
    return y


def _background_color(image: Image.Image) -> tuple:
    """Цвет фона по углам картинки (гербы сданы на «почти белом», не на #FFF)."""
    rgba = image.convert("RGBA")
    width, height = rgba.size
    points = [(2, 2), (width - 3, 2), (2, height - 3), (width - 3, height - 3)]
    samples = [rgba.getpixel(p) for p in points if 0 <= p[0] < width and 0 <= p[1] < height]
    if not samples:
        return (255, 255, 255, 255)
    return max(samples, key=lambda s: sum(s[:3]))


def _knock_out_background(image: Image.Image, tolerance: int = 42) -> Image.Image:
    """Делает фон PNG прозрачным по цвету углов.

    Герб и печать приходят на «почти белом» фоне (не ровно #FFFFFF) — на
    бланке это давало белый/серый квадрат вокруг эмблемы. Убираем только
    пиксели, близкие к цвету фона; линии и цвета герба остаются как есть.
    """
    rgba = image.convert("RGBA")
    base_r, base_g, base_b, _ = _background_color(rgba)
    pixels = rgba.load()
    width, height = rgba.size
    tol2 = tolerance * tolerance
    for y in range(height):
        for x in range(width):
            r, g, b, a = pixels[x, y]
            if not a:
                continue
            dr_, dg, db = r - base_r, g - base_g, b - base_b
            if dr_ * dr_ + dg * dg + db * db <= tol2:
                pixels[x, y] = (base_r, base_g, base_b, 0)
    return rgba


def _trim(image: Image.Image, padding: int = 4) -> Image.Image:
    """Обрезает прозрачные поля вокруг рисунка (гербы сданы с большим полем)."""
    bbox = image.split()[-1].getbbox()
    if not bbox:
        return image
    left, top, right, bottom = bbox
    left = max(0, left - padding)
    top = max(0, top - padding)
    right = min(image.width, right + padding)
    bottom = min(image.height, bottom + padding)
    return image.crop((left, top, right, bottom))


def load_asset(path: Path | None) -> Image.Image | None:
    """Герб/печать с прозрачным фоном и без лишних полей."""
    if not path or not Path(path).is_file():
        return None
    try:
        image = Image.open(path).convert("RGBA")
    except Exception:
        return None
    return _trim(_knock_out_background(image))


def _paste_logo(page: Image.Image, path: Path | None, size: int, center_x: int, top: int,
                opacity: float = 1.0, tilt: float | None = None) -> int:
    """Вставляет герб/печать с сохранением пропорций. Возвращает нижнюю границу.

    v82 (`stamp_random_tilt`): `tilt` — поворот в градусах против часовой
    стрелки. Поворачивается только печать (её вызывает `_draw_footer` с углом
    из `stamp_tilt`); герб и водяной знак идут без `tilt` и печатаются ровно,
    как прежде. Полотно после поворота становится шире, поэтому картинка
    центрируется по `center_x` и по прежней верхней границе — место печати на
    листе не «уезжает» от подписи и колонтитула.
    """
    stamp = load_asset(path)
    if stamp is None:
        return top
    ratio = size / max(1, stamp.width)
    stamp = stamp.resize((size, max(1, int(stamp.height * ratio))), Image.LANCZOS)
    if opacity < 1.0:
        alpha = stamp.split()[-1].point(lambda a: int(a * opacity))
        stamp.putalpha(alpha)
    bottom = top + stamp.height
    layer = stamp
    if tilt:
        layer = stamp.rotate(float(tilt), resample=Image.BICUBIC, expand=True)
    page.alpha_composite(layer, (center_x - layer.width // 2,
                                 top - (layer.height - stamp.height) // 2))
    return bottom


def _watermark(page: Image.Image, path: Path | None, opacity: float = 0.10,
               center_y: int | None = None) -> None:
    """Бледный герб-«водяной знак» по центру листа.

    Полупрозрачность считается от «темноты» пикселя: белые части герба
    (и его фон) полностью прозрачны, поэтому на бланке не появляется
    серый прямоугольник — видна только сама эмблема. Для непрерывного PNG
    `center_y` задаётся по уже рассчитанной высоте финального холста, а не
    по увеличенному резервному полотну для предварительной раскладки.
    """
    logo = load_asset(path)
    if logo is None:
        return
    size = int(PAGE_W * 0.58)
    ratio = size / max(1, logo.width)
    logo = logo.resize((size, max(1, int(logo.height * ratio))), Image.LANCZOS)

    # Берём непрозрачные пиксели эмблемы: чем темнее пиксель, тем заметнее
    # водяной знак. Фон уже вырезан, поэтому прямоугольника не будет.
    luminance = logo.convert("L")
    mask = logo.split()[-1]
    alpha = Image.composite(
        luminance.point(lambda value: int((255 - value) / 255 * 255 * 1.1 * opacity)),
        Image.new("L", logo.size, 0),
        mask.point(lambda value: 255 if value > 24 else 0),
    )
    watermark = Image.new("RGBA", logo.size, (70, 78, 96, 255))
    watermark.putalpha(alpha)
    target_center_y = (current_page_height() // 2 if center_y is None
                       else int(center_y))
    page.alpha_composite(
        watermark,
        ((PAGE_W - logo.width) // 2,
         target_center_y - logo.height // 2),
    )


def _resource_dirs() -> tuple:
    """Все места, где могут лежать `data/gerb_lscsd.png`, `data/fonts/*.ttf`.

    Важно: рабочая папка приложения (`APP_DIR`) — это `%APPDATA%\\Legalyze`,
    а ресурсы едут вместе с программой. Из-за этого в v28 герб, печать и
    рукописный шрифт не находились, хотя в v27 подхватывались из папки
    рядом с `main.py`. Перебираем оба варианта и не зависим от того, как
    запущено приложение (скрипт, exe, Nuitka).
    """
    dirs = []
    try:
        import config as _cfg
        dirs.extend([Path(_cfg.DATA_DIR), Path(getattr(_cfg, "BUNDLE_DATA_DIR", ""))])
    except Exception:
        pass
    module_dir = Path(__file__).resolve().parent
    dirs.extend([module_dir / "data", module_dir])
    # рядом с исполняемым файлом (сборка standalone кладёт data/ туда)
    try:
        dirs.append(Path(sys.executable).resolve().parent / "data")
    except Exception:
        pass
    seen, result = set(), []
    for folder in dirs:
        try:
            key = str(folder)
        except Exception:
            continue
        if key and key not in seen and folder.is_dir():
            seen.add(key)
            result.append(folder)
    return tuple(result)


class DocAssets:
    """Реквизиты бланка: герб, печать, подписи, шрифты."""

    def __init__(self, base_dir: Path | None = None, coat: Path | None = None,
                 stamp: Path | None = None):
        base = Path(base_dir) if base_dir else Path(__file__).resolve().parent
        # Папки данных: сначала переданная явно, затем штатные места приложения.
        data_dirs = []
        for folder in [base / "data", base] + list(_resource_dirs()):
            if folder not in data_dirs:
                data_dirs.append(folder)

        self.folder = data_dirs[0] / "postanovleniya"
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
        except Exception:
            diag_silent()

        def find(names):
            candidates = []
            for folder in data_dirs:
                for name in names:
                    candidates.append(folder / name)
            return _first_existing(candidates)

        def find_grouped(groups):
            """Первая найденная группа имён побеждает (v78).

            Нужна, чтобы файл ПОЛЬЗОВАТЕЛЯ был приоритетнее встроенного:
            группы перебираются по порядку, а внутри группы — все папки
            данных. Простой `find([имя пользователя, встроенное имя])` так не
            умеет: он обошёл бы сначала всю папку `data/` и вернул встроенный
            герб, не дойдя до файла пользователя в папке программы.
            """
            for names in groups:
                found = find(names)
                if found:
                    return found
            return None

        self.coat = Path(coat) if coat else find(
            ["gerb_lscsd.png", "gerb.png", "postanovleniya/gerb.png"])
        self.stamp = Path(stamp) if stamp else find(
            ["stamp_lscsd.png", "pechat.png", "stamp.png", "postanovleniya/pechat.png"])
        # v38: у Офиса Генерального прокурора свой герб и своя печать. Раньше
        # на бланке постановления Прокурора стояли герб и печать LSCSD
        # (выгрузки «Постановление_3»), и шапка спорила с «OFFICE OF THE
        # ATTORNEY GENERAL».
        self.coat_gov = find(["gerb_gov.png", "postanovleniya/gerb_gov.png"])
        self.stamp_gov = find(["stamp_gov.png", "stamp_gov_gov.png",
                               "postanovleniya/stamp_gov.png"])
        # v78: у LSPD свои герб и печать (решение пользователя `both_ways`).
        # Ищем и исходные имена файлов пользователя («LSPD_Coat of arms.png»,
        # «LSPD_Stamp.png» — он клал их рядом с программой), и встроенные копии
        # в `data/` (`gerb_lspd.png`, `stamp_lspd.png`, сделаны из тех же
        # файлов). Файл пользователя приоритетнее встроенного.
        self.coat_lspd = find_grouped([
            ["LSPD_Coat of arms.png", "LSPD_coat_of_arms.png",
             "postanovleniya/LSPD_Coat of arms.png"],
            ["gerb_lspd.png", "postanovleniya/gerb_lspd.png"],
        ])
        self.stamp_lspd = find_grouped([
            ["LSPD_Stamp.png", "postanovleniya/LSPD_Stamp.png"],
            ["stamp_lspd.png", "postanovleniya/stamp_lspd.png"],
        ])

        # ID и Intelligence Branch — разные подразделения с разными активами.
        # Ветвь FIB отдела ID сохраняет собственные gerb_id/stamp_id из data/.
        self.coat_id = find_grouped([
            ["gerb_id.png", "postanovleniya/gerb_id.png"],
        ])
        self.stamp_id = find_grouped([
            ["stamp_id.png", "postanovleniya/stamp_id.png"],
            ["stamp_id.webp", "postanovleniya/stamp_id.webp"],
        ])
        # Совместимость для старых внутренних вызовов `for_department("FIB")`:
        # этот профиль означает FIB-ID, а не Intelligence Branch.
        self.coat_fib = self.coat_id
        self.stamp_fib = self.stamp_id

        # IB artwork ships inside this version's data/ directory, so a complete
        # repository download or standalone build has no dependency on a sibling
        # root-level `/IB` folder. No ID artwork is used as a fallback.
        self.coat_ib = find_grouped([
            ["gerb_ib.png", "postanovleniya/gerb_ib.png"],
        ])
        self.stamp_ib = find_grouped([
            ["stamp_ib.png", "postanovleniya/stamp_ib.png"],
        ])
        self.fonts = Fonts(base, data_dirs=data_dirs)

    def for_gov(self) -> "DocAssets":
        """Копия реквизитов с гербом и печатью Офиса Генерального прокурора."""
        clone = DocAssets.__new__(DocAssets)
        clone.__dict__.update(self.__dict__)
        if self.coat_gov and Path(self.coat_gov).is_file():
            clone.coat = Path(self.coat_gov)
        if self.stamp_gov and Path(self.stamp_gov).is_file():
            clone.stamp = Path(self.stamp_gov)
        return clone

    def for_id(self) -> "DocAssets":
        """FIB Internal Discipline (ID) assets; never use for Intelligence Branch."""
        clone = DocAssets.__new__(DocAssets)
        clone.__dict__.update(self.__dict__)
        clone.coat = (Path(self.coat_id) if self.coat_id and
                      Path(self.coat_id).is_file() else None)
        clone.stamp = (Path(self.stamp_id) if self.stamp_id and
                       Path(self.stamp_id).is_file() else None)
        return clone

    def for_ib(self) -> "DocAssets":
        """Intelligence Branch assets bundled in this version's `data/` folder.

        Missing IB files intentionally do not fall back to FIB-ID, Government,
        LSPD or LSCSD artwork; missing assets remain visible in `describe()`.
        """
        clone = DocAssets.__new__(DocAssets)
        clone.__dict__.update(self.__dict__)
        clone.coat = (Path(self.coat_ib) if self.coat_ib and
                      Path(self.coat_ib).is_file() else None)
        clone.stamp = (Path(self.stamp_ib) if self.stamp_ib and
                       Path(self.stamp_ib).is_file() else None)
        return clone

    def for_department(self, key) -> "DocAssets":
        """Select department artwork; FIB here means its ID department.

        Intelligence Branch must call `for_ib()` explicitly because its
        separate artwork lives in this version's `data/`. LSPD uses its own
        files; LSCSD keeps the default artwork.
        """
        try:
            import postanovlenie_data as _pdata
            profile = _pdata.department_profile(key)
            is_lspd = profile.key == _pdata.DEPARTMENT_LSPD
            is_fib = profile.key == getattr(_pdata, "DEPARTMENT_FIB", "")
        except Exception:
            return self
        if is_fib:
            return self.for_id()
        if not is_lspd:
            return self
        clone = DocAssets.__new__(DocAssets)
        clone.__dict__.update(self.__dict__)
        if self.coat_lspd and Path(self.coat_lspd).is_file():
            clone.coat = Path(self.coat_lspd)
        if self.stamp_lspd and Path(self.stamp_lspd).is_file():
            clone.stamp = Path(self.stamp_lspd)
        return clone

    def describe(self) -> dict:
        return {
            "gerb": str(self.coat) if self.coat and Path(self.coat).is_file() else "",
            "pechat": str(self.stamp) if self.stamp and Path(self.stamp).is_file() else "",
            "shrift_podpisi": str(self.fonts.script_path or ""),
            # v78: герб и печать LSPD видны в журнале — по ним понятно, что
            # нашлось у ведомства в переключателе окна «Постановление IAD».
            "gerb_lspd": (str(self.coat_lspd)
                          if getattr(self, "coat_lspd", None)
                          and Path(self.coat_lspd).is_file() else ""),
            "pechat_lspd": (str(self.stamp_lspd)
                            if getattr(self, "stamp_lspd", None)
                            and Path(self.stamp_lspd).is_file() else ""),
            "gerb_id": (str(self.coat_id) if self.coat_id and
                        Path(self.coat_id).is_file() else ""),
            "pechat_id": (str(self.stamp_id) if self.stamp_id and
                          Path(self.stamp_id).is_file() else ""),
            "gerb_ib": (str(self.coat_ib) if self.coat_ib and
                        Path(self.coat_ib).is_file() else ""),
            "pechat_ib": (str(self.stamp_ib) if self.stamp_ib and
                          Path(self.stamp_ib).is_file() else ""),
        }


def diag_silent() -> None:
    """Диагностика не должна ломать рендер: модуль работает и без неё."""
    try:
        import diagnostics as _diag
        _diag.exception("doc_render.postanovleniya_dir")
    except Exception:
        pass


def _new_page(assets: DocAssets,
              watermark_center_y: int | None = None) -> Image.Image:
    page = Image.new("RGBA", (PAGE_W, current_page_height()), (255, 255, 255, 255))
    _watermark(page, assets.coat, center_y=watermark_center_y)
    return page


def _printed_document_title(doc) -> str:
    """Печатный заголовок без повторения общего типа документа.

    В шапке уже есть строка «ПОСТАНОВЛЕНИЕ № …», поэтому свободное название
    «Постановление о …» выводим как содержательный заголовок «О …».
    """
    title = str(doc.document_title() or "").strip()
    if title.casefold() == "постановление ib":
        return title
    cleaned = re.sub(r"^постановление\s+", "", title, count=1,
                     flags=re.IGNORECASE).strip()
    if cleaned != title and cleaned:
        cleaned = cleaned[:1].upper() + cleaned[1:]
    return cleaned


def _draw_header(page: Image.Image, draw, doc, assets: DocAssets) -> int:
    """Шапка бланка. Возвращает Y, с которого начинается текст."""
    center = PAGE_W // 2
    y = MARGIN_TOP

    # Герб по центру (первое, что видно на бланке).
    logo_bottom = _paste_logo(page, assets.coat, 260, center, y)
    if logo_bottom > y:
        y = logo_bottom + 18
    else:
        y += 8

    # Ведомство и подразделение.
    f_dept = assets.fonts.get(32, "bold")
    for text in (doc.get("vedomstvo"), doc.get("podrazdelenie"), doc.get("state")):
        if not text:
            continue
        draw.text((center, y), text.upper(), font=f_dept, fill=ACCENT, anchor="ma")
        y += 42

    # v36: бланк Прокурора — «ПОСТАНОВЛЕНИЕ № N» по центру и «город, дата»
    # под ним, как в примерах Офиса Генерального прокурора.
    government = hasattr(doc, "number_line") and callable(getattr(doc, "number_line"))
    if government:
        f_num = assets.fonts.get(30, "bold")
        draw.text((center, y), doc.number_line(), font=f_num, fill=INK, anchor="ma")
        y += 44
        city_line = ", ".join(x for x in (doc.get("city"), doc.get("doc_date")) if x)
        if city_line:
            f_small_city = assets.fonts.get(24, "body")
            draw.text((center, y), city_line, font=f_small_city, fill=MUTED, anchor="ma")
            y += 34
        y += 6
        draw.line((MARGIN_X, y, PAGE_W - MARGIN_X, y), fill=LINE, width=2)
        y += 40

    # Дата и номер справа.
    f_small = assets.fonts.get(26, "body")
    y += 6
    right = PAGE_W - MARGIN_X
    if government:
        pass                       # номер и дата уже напечатаны по центру
    elif doc.get("doc_date"):
        draw.text((right, y), f"Дата: {doc.get('doc_date')}", font=f_small, fill=MUTED, anchor="ra")
        y += 34
    if not government and doc.get("doc_number"):
        draw.text((right, y), f"№ {doc.get('doc_number')}", font=f_small, fill=MUTED, anchor="ra")
        y += 34

    # Линия под шапкой.
    y += 10
    draw.line((MARGIN_X, y, PAGE_W - MARGIN_X, y), fill=LINE, width=2)
    y += 44

    # Заголовок документа: жирный, по центру — главный акцент бланка.
    f_title = assets.fonts.get(40, "bold")
    for _n, line in enumerate(_wrap(draw, _printed_document_title(doc), f_title, PAGE_W - 2 * MARGIN_X)):
        draw.text((center, y), line, font=f_title, fill=INK, anchor="ma")
        y += 52
    y += 28
    return y


def _compact_point_indent_for_date(draw, text: str, font, width: int,
                                   indent: int) -> int:
    """Keep a date attached to the preceding credential when the indent alone
    would push it to a new line. Other numbered points keep the established
    first-line indent.
    """
    rows = _wrap_rows(draw, text, font, width, first_width=max(1, width - indent))
    if len(rows) < 2:
        return indent
    first, second = (_row_text(rows[0]), _row_text(rows[1]))
    credential_at_end = re.search(
        r"\((?:[^)]*(?:ID\s*[- ]?карта|удостоверени|№)[^)]*)\)\s*$",
        first, re.IGNORECASE)
    next_line_starts_date = re.match(
        r"от\s+\d{1,2}\.\d{1,2}\.\d{2,4}\b", second, re.IGNORECASE)
    if not (credential_at_end and next_line_starts_date):
        return indent
    compact_rows = _wrap_rows(draw, text, font, width)
    compact_first = _row_text(compact_rows[0]) if compact_rows else ""
    if re.search(r"\)\s+от\s+\d{1,2}\.\d{1,2}\.\d{2,4}\b",
                 compact_first, re.IGNORECASE):
        return 0
    return indent


def _draw_signature(page: Image.Image, text: str, font, right: int, baseline_y: int,
                    handwritten: bool) -> None:
    """Рисует подпись у правого края.

    Настоящий рукописный шрифт (Caveat / Great Vibes / Marck Script) можно
    просто положить .ttf в `data/fonts` — код найдёт его сам и рисовать будет
    без наклона. Если такого шрифта нет, подпись слегка наклоняется, чтобы
    не выглядела машинописной строкой.
    """
    if not text:
        return
    probe = Image.new("RGBA", (10, 10))
    bbox = ImageDraw.Draw(probe).textbbox((0, 0), text, font=font)
    width = max(1, bbox[2] - bbox[0]) + 24
    height = max(1, bbox[3] - bbox[1]) + 32
    layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    ImageDraw.Draw(layer).text(
        (12 - bbox[0], 12 - bbox[1]), text, font=font, fill=ACCENT)
    if not handwritten:
        layer = layer.rotate(3.5, resample=Image.BICUBIC, expand=True)
    page.alpha_composite(layer, (max(0, right - layer.width), max(0, baseline_y)))


def stamp_geometry(text_bottom, government: bool = False) -> tuple:
    """Куда и какого размера положить печать на последней странице (v82).

    Возвращает `(stamp_size, stamp_top, stamp_center_x)`.

    v79: бланк IAD — 240 px, сдвинут «капельку вправо» (`IAD_STAMP_SHIFT_X`) и
    «немного вверх» (`IAD_STAMP_SHIFT_UP`); бланк Прокурора/ОГП оставался в
    геометрии v34–v78 (165 px, без сдвигов).

    v82 (пункт 3 «Обратная связь.docx», решение `stamp_uniform_264`): «все
    stamp_x.png приведи к единому размеру как в LSCSD в „Постановление IAD и
    ID“ и увеличь на 10% размер» — ОБА бланка постановлений печатаются одним
    размером 264 px (240 + 10%). Страницы «Дела» не трогаем: у «Дела» своя
    печать в HTML (`.sign .stamp`), и её размер задан в CSS.

    Вместе с единым размером на бланк Прокурора/ОГП распространены прежние
    ограничения v34/v79 — они приоритетнее размера: печать НЕ поднимается выше
    последней строки текста (`text_bottom + 8`, замечание v34 «налезала на
    текст») и НЕ накрывает колонтитул «стр. N из M». Если места впритык,
    печать уменьшается до доступной высоты, но не ниже прежних 165 px — то есть
    бланк не становится хуже v78 даже на короткой странице.
    """
    stamp_size = GOV_STAMP_SIZE if government else IAD_STAMP_SIZE
    page_height = current_page_height()
    bottom = page_height - MARGIN_BOTTOM
    safe_top = int(text_bottom or 0) + 8
    stamp_top = bottom - stamp_size - 30
    if not government:
        stamp_top -= IAD_STAMP_SHIFT_UP
    # не поднимаемся выше safe-линии текста
    stamp_top = max(stamp_top, safe_top)
    available = page_height - FOOTER_CLEARANCE - stamp_top
    if available < stamp_size:
        stamp_size = max(MIN_IAD_STAMP_SIZE, int(available))
    # v35 (замечание): печать чуть правее — ближе к центру левой части,
    # чтобы не прилипала к полю и не спорила с подписью.
    stamp_center_x = MARGIN_X + stamp_size // 2 + 70
    if not government:
        stamp_center_x += IAD_STAMP_SHIFT_X
    return stamp_size, stamp_top, stamp_center_x


def stamp_tilt() -> float:
    """Угол поворота печати (v82, решение `stamp_random_tilt`).

    Замечание пользователя: «Все „stamp_X.png“ относительно итогового .png
    постановления поворачивай на несколько градусов влево/вправо для
    правдоподобности». Угол выбирается заново при КАЖДОЙ печати документа в
    пределах ±`STAMP_TILT_MAX` градусов: повторная печать той же заявки даёт
    чуть иной наклон. Герб, водяной знак и страницы «Дела» не наклоняются.
    """
    return round(random.uniform(-STAMP_TILT_MAX, STAMP_TILT_MAX), 2)


def _draw_footer(page: Image.Image, draw, doc, assets: DocAssets, page_no: int, total: int,
                 last: bool) -> None:
    """Подписи, печать и колонтитул. Подписи — только на последней странице."""
    page_height = current_page_height()
    bottom = page_height - MARGIN_BOTTOM
    # v36: бланк Прокурора подписывает прокурор — рядом с должностью печатаем
    # номер удостоверения (так в примерах Офиса Генерального прокурора).
    government = hasattr(doc, "number_line") and callable(getattr(doc, "number_line"))

    if last:
        # Печать слева. Геометрия — в `stamp_geometry`: там же история
        # замечаний (v34 «налезала на текст», v35 «чуть правее», v79 «печать
        # мала» — 240 px, v82 — единые 264 px на обоих бланках).
        # v82 (`stamp_random_tilt`): печать поворачивается на несколько
        # градусов — угол выбирается заново при каждой печати документа.
        if assets.stamp and Path(assets.stamp).is_file():
            stamp_size, stamp_top, stamp_center_x = stamp_geometry(
                getattr(doc, "_text_bottom", 0), government)
            _paste_logo(page, assets.stamp, stamp_size, stamp_center_x,
                        stamp_top, opacity=0.92, tilt=stamp_tilt())

        # Подпись справа: рукописный шрифт + должность под ней.
        f_script = assets.fonts.get(104, "script")
        f_role = assets.fonts.get(26, "body")
        right = PAGE_W - MARGIN_X
        sign = doc.signature() or "—"
        _draw_signature(page, sign, f_script, right, bottom - 190,
                        assets.fonts.script_is_handwritten)
        draw.line((right - 460, bottom - 80, right, bottom - 80), fill=LINE, width=2)
        role = doc.get("author_rank")
        ident = doc.get("author_id") if government else ""
        if ident:
            role = f"{role}, удостоверение № {ident}" if role else f"Удостоверение № {ident}"
        draw.text((right, bottom - 66), role, font=f_role, fill=MUTED, anchor="ra")

    f_foot = assets.fonts.get(22, "sans")
    foot_y = current_page_height() - 84
    draw.text((PAGE_W // 2, foot_y), f"стр. {page_no} из {total}",
              font=f_foot, fill=MUTED, anchor="ma")
    draw.text((MARGIN_X, foot_y), doc.get("vedomstvo", "")[:60],
              font=f_foot, fill=MUTED, anchor="la")


def _draw_continuous_footer(page, draw, doc, assets: DocAssets) -> int:
    """Place the seal and signature immediately after the flowing text.

    Unlike the A4 footer, this has no page counter, footer rule, or reserved
    bottom-of-sheet block; the returned crop boundary follows the signature.
    """
    government = callable(getattr(doc, "number_line", None))
    text_bottom = int(getattr(doc, "_text_bottom", 0) or 0)
    footer_top = text_bottom + 28
    stamp_size = GOV_STAMP_SIZE if government else IAD_STAMP_SIZE
    stamp_center = MARGIN_X + stamp_size // 2 + 70
    if not government:
        stamp_center += IAD_STAMP_SHIFT_X
    if assets.stamp and Path(assets.stamp).is_file():
        _paste_logo(page, assets.stamp, stamp_size, stamp_center, footer_top,
                    opacity=0.92, tilt=stamp_tilt())

    f_script = assets.fonts.get(104, "script")
    f_role = assets.fonts.get(26, "body")
    right = PAGE_W - MARGIN_X
    _draw_signature(page, doc.signature() or "—", f_script, right,
                    footer_top + 12, assets.fonts.script_is_handwritten)
    line_y = footer_top + 152
    draw.line((right - 460, line_y, right, line_y), fill=LINE, width=2)
    role = str(doc.get("author_rank") or "")
    ident = doc.get("author_id") if government else ""
    if ident:
        role = f"{role}, удостоверение № {ident}" if role else f"Удостоверение № {ident}"
    if role:
        draw.text((right, line_y + 14), role, font=f_role, fill=MUTED, anchor="ra")
    return max(footer_top + stamp_size, line_y + 56) + 48


def _render_document_layout(doc, assets: DocAssets, *, continuous: bool = False,
                            watermark_center_y: int | None = None) -> list:
    """Render the decree layout using the active page-height context."""
    # Прокурорский бланк определяется собственным полем нумерации.
    # `facts_text()` есть и у IAD/ID: с v87 оно содержит раздел «УСТАНОВИЛ»
    # и не является признаком Офиса Генерального прокурора.
    government = callable(getattr(doc, "number_line", None))
    if government:
        # A Government-shaped document class is also used by the legacy IB
        # appeal workflow. Its explicit workflow mode, not the shared class,
        # selects heraldry: IB must never be reset to Government artwork here.
        mode = str(getattr(doc, "gov_mode", "") or "")
        try:
            import gov_modes as _workflow_modes
            selector = "for_ib" if _workflow_modes.is_ib(mode) else "for_gov"
        except Exception:
            selector = "for_gov"
        select = getattr(assets, selector, None)
        if callable(select):
            assets = select()
    pages: list = []
    page = _new_page(assets, watermark_center_y)
    draw = ImageDraw.Draw(page)
    y = _draw_header(page, draw, doc, assets)

    max_width = PAGE_W - 2 * MARGIN_X
    # v39: нижняя граница текста. Раньше здесь вычиталось ещё 260 px «под
    # подписи», но запас считался от `MARGIN_BOTTOM` — а колонтитул «стр. N из M»
    # рисуется на `PAGE_H - 84`, то есть ВЫШЕ этой границы почти на 70 px.
    # Из-за этого последняя строка абзаца наезжала на колонтитул (видно на
    # выгрузке AG-2). Теперь граница — над колонтитулом с честным зазором.
    page_height = current_page_height()
    limit = page_height - MARGIN_BOTTOM - 120

    f_body = assets.fonts.get(28, "body")
    f_head = assets.fonts.get(30, "body")
    line_h = 44

    def ensure(height: int) -> None:
        """Перенос на новую страницу, если блок не помещается."""
        nonlocal page, draw, y
        # v39: подпись и печать занимают нижние ~210 px последней страницы, но
        # занимать их «заранее» на каждой странице нельзя — иначе теряется
        # четверть листа. Держим текст в границах `limit`, а если на последней
        # странице он всё-таки дошёл до зоны подписи — поднимаем подпись/печать
        # не выше `_text_bottom` (это уже сделано в _draw_footer).
        if y + height <= limit:
            return
        if continuous:
            raise ValueError(
                "Документ не помещается в предел непрерывного PNG; "
                "увеличьте высоту документа или выберите отдельные страницы."
            )
        pages.append(page)
        page = _new_page(assets)
        draw = ImageDraw.Draw(page)
        y = MARGIN_TOP
        draw.text((PAGE_W // 2, y), _printed_document_title(doc).upper(),
                  font=assets.fonts.get(24, "bold"), fill=MUTED, anchor="ma")
        draw.line((MARGIN_X, y + 42, PAGE_W - MARGIN_X, y + 42), fill=LINE, width=1)
        y += 78

    def para(text: str, font=None, indent: int = 0, gap: int = 10,
             justify: bool = True, red_line: bool | None = None,
             red_line_px: int | None = None) -> None:
        """Абзац документа. v33: по умолчанию выравнивание по ширине.

        v57: красная строка (абзацный отступ 1,25 см) — по «Рекомендация.txt».
        `red_line=None` — решает вариант `RED_LINE_VARIANT`. Выбран «all»:
        отступ у ВСЕХ абзацев основного текста. В режиме «gost» первый абзац
        после заголовка печатался бы без отступа.

        v67: `red_line_px` задаёт СВОЙ размер отступа. По умолчанию берётся
        `RED_LINE_PX` (1,15 см — решение пользователя v67), а нумерованные
        пункты «ПОСТАНОВИЛ» печатаются с прежним отступом 1,25 см
        (`RED_LINE_POINTS_PX`) — эти блоки пользователь просил не трогать.
        """
        nonlocal y
        font = font or f_body
        first_indent = 0
        if red_line is None:
            red_line = RED_LINE_VARIANT in ("all", "with_gaps")
        if red_line:
            first_indent = RED_LINE_PX if red_line_px is None else red_line_px
        width = max_width - indent
        if not justify:
            for line in _wrap(draw, text, font, width - first_indent):
                ensure(line_h)
                if line:
                    draw.text((MARGIN_X + indent, y), line, font=font, fill=INK,
                              anchor="la")
                y += line_h
            y += gap
            return
        # v39: перенос страницы ВНУТРИ абзаца. Раньше здесь стоял цикл
        # `for line in _wrap(...): ensure(line_h)`, но `y` внутри цикла не
        # менялся — `ensure` всегда пропускал, и длинный абзац «УСТАНОВИЛ»
        # дорисовывался поверх колонтитула (выгрузка AG-2). Теперь режем абзац
        # на столько строк, сколько влезает до `limit`, и переносим остаток.
        # v57: строки считаются ЗАРАНЕЕ (с учётом связок и красной строки), а
        # потом рисуются как есть — повторного переноса нет, иначе первая
        # строка с отступом рисовалась бы без пробелов.
        rows = _wrap_rows(draw, text, font, width, first_width=width - first_indent)
        printed = 0
        while printed < len(rows):
            room = int((limit - y) // line_h)
            if room <= 0:
                ensure(10 ** 6)          # принудительный новый лист
                room = int((limit - y) // line_h)
                if room <= 0:
                    break
            chunk = rows[printed:printed + room]
            printed += len(chunk)
            # v57: красная строка есть только у ПЕРВОЙ части абзаца; при
            # переносе на следующий лист остаток печатается без отступа.
            hang = first_indent if printed - len(chunk) == 0 else 0
            y = draw_rows(draw, chunk, font, MARGIN_X + indent, y, width, line_h,
                          INK, first_indent=hang)
            if printed < len(rows):
                ensure(10 ** 6)          # остаток абзаца — на следующий лист
        # «with_gaps» — отступ плюс отбивка; «gost»/«all» — только отступ,
        # пустой строки между абзацами не добавляем (по «Рекомендация.txt»).
        y += gap if RED_LINE_VARIANT == "with_gaps" else max(6, gap - 4)

    # Вводная часть. v57: в режиме «gost» первый абзац после заголовка
    # печатается БЕЗ красной строки (исключение из «Рекомендация.txt»);
    # в выбранном режиме «all» отступ есть у ВСЕХ абзацев (решение v57).
    para(doc.preamble(), gap=22, red_line=RED_LINE_VARIANT != "gost")

    # Раздел «УСТАНОВИЛ» с подтверждёнными фактами предшествует резолюции
    # для всех видов постановлений. IAD/ID получает только факты из ответа ИИ.
    def section(title: str) -> None:
        """Ключевое слово раздела — по центру листа (v37).

        Замечание: «сделай ключевые слова на подобии "УСТАНОВИЛ" "ПОСТАНОВИЛ"
        по средине». Раньше они прижимались к левому полю и терялись в тексте;
        теперь это отдельная строка по центру, с отбивкой сверху и снизу.
        """
        nonlocal y
        ensure(84)
        y += 14
        draw.text((PAGE_W // 2, y), title, font=f_head, fill=ACCENT, anchor="ma")
        y += 58

    facts = doc.facts_text() if callable(getattr(doc, "facts_text", None)) else ""
    basis = doc.basis_text() if callable(getattr(doc, "basis_text", None)) else ""
    if government and (facts or basis or hasattr(doc, "prosecutor_facts")):
        section("УСТАНОВИЛ:")
        if facts:
            para(facts, gap=20, red_line=RED_LINE_VARIANT != "gost")
        elif not basis:
            para("Обстоятельства обращения требуют проверки на предмет "
                 "наличия либо отсутствия признаков нарушения "
                 "законодательства штата Сан-Андреас.", gap=20)
        if basis:
            para("Правовая оценка и основание: " + basis,
                 gap=20, red_line=RED_LINE_VARIANT != "gost")
    elif not government and (facts or basis):
        section("УСТАНОВИЛ:")
        if facts:
            para(facts, gap=20, red_line=RED_LINE_VARIANT != "gost")
        if basis:
            para("Правовая оценка и основание: " + basis,
                 gap=20, red_line=RED_LINE_VARIANT != "gost")

    # Постановляющая часть.
    section("ПОСТАНОВИЛ:")
    for i, point in enumerate(doc.decision_points(), 1):
        # В редком случае длинная строка с реквизитами заявителя заканчивается
        # скобкой ID-карты, а следующий ряд начинается с даты. Если дата влезает
        # только при снятии красной строки, экономим отступ именно для этого
        # пункта; остальные пункты сохраняют принятые 1,25 см.
        point_text = f"{i}. {point}"
        point_indent = _compact_point_indent_for_date(
            draw, point_text, f_body, max_width, RED_LINE_POINTS_PX)
        para(point_text, indent=0, gap=14, red_line_px=point_indent)

    # v116: правовая оценка уже включена в мотивировочный раздел «УСТАНОВИЛ»;
    # не дублируем её после резолютивной части.
    # Исходное поле формы `situation` и `extra` не печатаются: выводятся только
    # очищенные факты, полученные из ответа ИИ.

    # v34: запоминаем, где закончился текст — печать и подпись не должны
    # на него наезжать.
    try:
        page._text_bottom = y            # type: ignore[attr-defined]
        doc._text_bottom = y             # type: ignore[attr-defined]
    except Exception:
        pass
    if continuous:
        cropped_height = _draw_continuous_footer(page, draw, doc, assets)
        cropped = page.crop((0, 0, PAGE_W, min(page_height, cropped_height)))
        page.close()
        return [cropped]

    pages.append(page)
    total = len(pages)
    for index, page_item in enumerate(pages, 1):
        draw_item = ImageDraw.Draw(page_item)
        _draw_footer(page_item, draw_item, doc, assets, index, total, index == total)
    return pages


def render_document(doc, assets: DocAssets | None = None,
                    continuous: bool | None = None) -> list:
    """Render A4 pages by default, or reflow the document onto one tall canvas.

    Continuous mode first measures the normal page count, then renders the
    body once on a taller canvas. It never assembles separate A4 sheets, so
    inner page counters, repeated page headings, and page-break gaps disappear.
    """
    assets = assets or DocAssets()
    if continuous is None:
        import png_output
        continuous = png_output.continuous_png_enabled()
    if not continuous:
        return _render_document_layout(doc, assets, continuous=False)

    measured_pages = _render_document_layout(doc, assets, continuous=False)
    page_count = max(1, len(measured_pages))
    for sheet in measured_pages:
        try:
            sheet.close()
        except Exception:
            pass
    # Height is derived from actual pagination and grows with the document.
    # No application-side maximum truncates a continuous document.
    page_height = page_count * PAGE_H + 600
    token = _PAGE_HEIGHT_OVERRIDE.set(page_height)
    try:
        # The measured page count reserves extra canvas height for the flowing
        # footer, but the final continuous PNG is cropped to actual content.
        # Center on that final crop, not the larger temporary canvas, otherwise
        # the watermark drifts down on documents that reflow substantially.
        provisional = _render_document_layout(doc, assets, continuous=True)
        try:
            watermark_center_y = (provisional[0].height // 2
                                  if provisional else page_height // 2)
        finally:
            for page in provisional:
                try:
                    page.close()
                except Exception:
                    pass
        result = _render_document_layout(
            doc, assets, continuous=True,
            watermark_center_y=watermark_center_y)
    finally:
        _PAGE_HEIGHT_OVERRIDE.reset(token)
    return result


def save_pages(pages: list, target_dir: Path, stem: str,
               numbered: bool = False, mode: str | None = None) -> list:
    """Save renderer output using per-page or continuous PNG naming."""
    import png_output
    suffix = " — стр. {page}.png" if numbered else " — стр.{page}.png"
    return png_output.save_page_images(
        pages, target_dir, stem, dpi=(DPI, DPI), numbered=numbered,
        mode=mode, page_suffix=suffix)


def render_to_png(doc, target_dir: Path, stem: str, assets: DocAssets | None = None,
                  numbered: bool = False) -> list:
    import png_output
    mode = png_output.configured_png_mode()
    pages = render_document(
        doc, assets, continuous=(mode == png_output.PNG_MODE_CONTINUOUS))
    return save_pages(pages, target_dir, stem, numbered=numbered, mode=mode)
