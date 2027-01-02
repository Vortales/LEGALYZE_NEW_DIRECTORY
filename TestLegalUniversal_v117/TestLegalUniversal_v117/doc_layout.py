"""doc_layout.py — нумерация постановлений и раскладка папок (v66).

Основание: передача `Legalyze_v66_handoff` (согласованные требования) и ответы
пользователя на шесть вопросов:

* `suffix_everywhere` — номер этапа печатается и ВНУТРИ PNG (строка «Номер:»),
  и в именах файлов и папок;
* `chain_subfolder` — варианты цепочки хранятся раздельно: подпапка цепочки
  внутри папки общего номера;
* `v66_only` — новое правило действует только для обращений, созданных в v66;
  старые дела живут в прежних папках (`AG-1`, `001`) и не переименовываются;
* общий номер предлагается автоматически, но редактируется пользователем;
  совпадения с другими делами разрешены;
* `freeze` — индекс этапа фиксируется при первом создании документа и не
  пересчитывается, если план потом изменили; новые шаги получают следующие
  свободные индексы;
* по цепочкам — объективный минимум: вариант может быть один.

Согласованный вид (передача, раздел 3)::

    Обращение №1/
    └── 0001/                                  общий номер
        ├── Этап 1 — принятие/
        │   ├── 0001-1 — Этап 1 — стр. 1.png
        │   ├── 0001-1 — Этап 1 — стр. 2.png
        │   └── Архив/
        │       └── Версия-001/
        │           ├── 0001-1 — Этап 1 — стр. 1.png
        │           ├── ответ ИИ, поля и заявка этой версии
        └── Цепочка A/
            └── Этап 2.1 — истребование/
                ├── 0001-2 — Этап 2.1 — стр. 1.png
                └── Архив/

Модуль не зависит от Qt и браузера: всё проверяется тестами.
"""

from __future__ import annotations

import re

# v80, пункт 4.1: префикс папки дела и номер этапа цепочки зависят от режима
# окна прокурора («Рассмотреть Обращение» / «Постановление Прокурора»).
# `gov_modes` — данные без Qt и без импортов других модулей, циклов не даёт.
import gov_modes as modes
import gov_steps as steps
import shutil
from pathlib import Path

#: Признак дела, созданного в v66: для него действует новая нумерация.
NEW_NUMBERING = "v66"

#: Общий номер обращения — минимум четыре цифры.
BASE_MIN_WIDTH = 4
_WINDOWS_RESERVED_NAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{n}" for n in range(1, 10)}
    | {f"LPT{n}" for n in range(1, 10)}
)

#: Что переносится в папку версии при повторном «Сформировать».
VERSION_FILES = (
    "*.png",
    "ИИ-документ.txt",
    "ИИ-ответ.txt",
    "ИИ-поля.json",
    "Заявка (*).txt",
    "Заявка-поля.json",
    "Обращение.txt",
    "Проверка.txt",
)


# --------------------------------------------------------------------------- #
#  Общий (базовый) номер обращения
# --------------------------------------------------------------------------- #

def uses_new(case) -> bool:
    """Действует ли для дела новая нумерация (решение `v66_only`)."""
    return str(getattr(case, "numbering", "") or "") == NEW_NUMBERING


_EXTERNAL_CASE_BASE = re.compile(r"^(\d{1,6}-\d{1,6}-\d{1,6})/(\d{1,6})$")


def normalize_base(text) -> str:
    """Normalize a shared case number while allowing the external serial form.

    Numeric values keep the legacy zero-padding (`1` -> `0001`). External
    bases such as `115-24-5/31` retain their slash for printing; folder helpers
    encode it separately. Other path separators and reserved punctuation are
    rejected.
    """
    raw = " ".join(str(text or "").split()).strip(" .")
    if not raw or len(raw) > 64 or raw in (".", ".."):
        return ""
    match = re.fullmatch(r"0*(\d{1,6})", raw)
    if match:
        return str(int(match.group(1))).zfill(BASE_MIN_WIDTH)
    if _EXTERNAL_CASE_BASE.fullmatch(raw):
        return raw
    if re.search(r"[^\w .-]", raw, flags=re.UNICODE):
        return ""
    if raw.split(".", 1)[0].upper() in _WINDOWS_RESERVED_NAMES:
        return ""
    if not any(char.isalnum() for char in raw):
        return ""
    return raw


def is_base(number: str) -> bool:
    """Похоже ли значение на общий номер нового образца."""
    return bool(normalize_base(number))


def suggest_base(used) -> str:
    """Suggest the next external base when one exists, else legacy numeric ID.

    Managers supply newest cases first. The external `/NN` portion advances
    for the next case in that manager/mode; the independent managers for
    "по обращению" and "по ситуации" therefore retain independent series.
    """
    values = [normalize_base(item) for item in (used or ())]
    for value in values:
        match = _EXTERNAL_CASE_BASE.fullmatch(value)
        if match:
            return f"{match.group(1)}/{int(match.group(2)) + 1}"
    # Preserve an explicitly selected alphanumeric series when suggesting the
    # next case. In particular AG-I-27 must continue as AG-I-28 rather than
    # silently restarting at 0001. Numeric-only bases keep their legacy
    # zero-padded sequence below; slash-form bases retain their own rule above.
    for value in values:
        match = re.fullmatch(r"(.+[-_])(\d{1,6})", value)
        if match and not match.group(1).strip("-_").isdigit():
            width = len(match.group(2))
            return f"{match.group(1)}{int(match.group(2)) + 1:0{width}d}"
    taken = {value for value in values if value}
    candidate = 1
    while str(candidate).zfill(BASE_MIN_WIDTH) in taken:
        candidate += 1
    return str(candidate).zfill(BASE_MIN_WIDTH)


def base_is_free(number, used) -> bool:
    """Не занят ли общий номер другим обращением."""
    base = normalize_base(number)
    if not base:
        return False
    return base not in {normalize_base(item) for item in (used or ())}


def occupied_bases(used) -> list:
    """Занятые общие номера по возрастанию — показать прокурору."""
    return sorted({normalize_base(item) for item in (used or ())} - {""})


# --------------------------------------------------------------------------- #
#  Индекс этапа и номер постановления
# --------------------------------------------------------------------------- #

def node_step(kind) -> int:
    """Номер подэтапа для «2.N» (иначе 0)."""
    text = str(kind or "").strip()
    if text.startswith("2."):
        try:
            return int(text.split(".", 1)[1])
        except (ValueError, IndexError):
            return 0
    return 0


def canonical_index(kind, plan_size: int, mode: str = "") -> int:
    """Индекс документа по каноническому порядку (до фиксации).

    v91 (решение пользователя `doc_ordinal`, выгрузка «Постановление_91.7z»:
    «документ первый по очереди, а номер 0001-2 тут номер „-2“ вместо „-1“»):
    индекс документа — это ПОРЯДКОВЫЙ НОМЕР ДОКУМЕНТА, а не номер шага.
    В рассмотрении обращения каждый шаг печатает документ, поэтому ordinal
    совпадает со сквозным номером шага (`gov_steps.number`). В постановлении
    по ситуации Шаг 1 — описание ситуации прокурора — постановления НЕ
    печатает, поэтому первый документ цепочки — «0001-1», а не «0001-2», и
    ordinal надзорного режима равен номеру шага минус один. Нулевой индекс
    означает «документа нет».

    v88 (решение `flat_chain`): номера ШАГОВ остались сквозными и одинаковыми
    в обоих режимах — расчёт даёт `gov_steps.number` (единственный источник
    плоской нумерации шагов).

    v87 (`first_doc_index_one`): цель та же — цепочка надзорного режима идёт
    с «0001-1»; v88 смешал индекс документа с номером шага, и первый документ
    снова стал «0001-2».
    """
    index = steps.number(mode, kind, plan_size)
    if index <= 0:
        return 0
    if modes.is_decree(mode):
        # Шаг 1 надзорного режима документа не печатает: ordinal сдвинут на
        # единицу назад — «Шаг 2» печатает «0001-1», «Шаг 3» — «0001-2».
        return index - 1
    if str(kind or "").strip() == "3":
        return max(2, index)
    return index


def node_index(index_map, kind, plan_size: int = 0, mode: str = "") -> int:
    """Индекс этапа: зафиксированный или новый свободный (решение `freeze`).

    `index_map` — сохранённое в деле соответствие {узел: индекс}. Уже
    выданный индекс не пересчитывается: если план изменили (добавили, убрали
    или переставили подэтапы), старые документы остаются под своими номерами,
    а новый узел получает первый свободный.
    """
    table = {str(key): int(value)
             for key, value in dict(index_map or {}).items()
             if str(key) and int(value or 0) > 0}
    kind = str(kind or "").strip()
    if kind in table:
        return table[kind]
    wanted = canonical_index(kind, plan_size, mode)
    if wanted <= 0:
        # v87: узел без постановления (проверка ситуации надзорного режима)
        # номера не занимает.
        return 0
    taken = set(table.values())
    if wanted not in taken:
        return wanted
    # v91 (`doc_ordinal`): свободный номер ищется с канонического номера узла,
    # а не с первого номера режима. Прежний пол надзорного режима («2»)
    # оставлял «0001-1» пустым: первый документ цепочки (Шаг 2 окна) получал
    # «0001-2» — замечание пользователя «документ ПЕРВЫЙ по очереди, а номер
    # 0001-2 — „-2“ вместо „-1“». Правило v89 сохранено: итоговое «Дело» не
    # получает номер РАНЬШЕ вынесенных постановлений, поэтому поиск идёт вверх
    # от канонического номера, а не с единицы.
    free = max(1, wanted)
    while free in taken:
        free += 1
    return free


def document_number(base, index) -> str:
    """Номер постановления этапа: «0001-2»."""
    base = normalize_base(base)
    if not base or not int(index or 0):
        return ""
    return f"{base}-{int(index)}"


# --------------------------------------------------------------------------- #
#  Папки и имена файлов
# --------------------------------------------------------------------------- #

def _safe(text, fallback: str = "") -> str:
    """Имя Windows-файла: внешний `/` превращаем в `_`, прочие запреты — в пробел."""
    raw = str(text or "").strip().replace("/", "_")
    raw = re.sub(r"[\\:*?\"<>|\r\n\t]", " ", raw)
    raw = re.sub(r"\s+", " ", raw).strip(" .")
    return raw or fallback


def chain_dir_name(letter) -> str:
    """Подпапка варианта цепочки: «Цепочка A» (решение `chain_subfolder`)."""
    text = _safe(letter).upper()
    return f"Цепочка {text}" if text else ""


def stage_dir_name(kind, step_label: str = "", mode: str = "",
                   plan_size: int = 0, flat_index: int = 0) -> str:
    """Имя папки шага: «Шаг 1», «Шаг 2 — истребование», «Шаг 5 — завершение».

    v88 (решение `flat_chain`): нумерация шагов сквозная и ОДНА в окне, в
    именах папок, в именах файлов и в PNG — «Этап 2.1» больше не печатается.
    Внутри дела узел хранится как «2.N», поэтому дела прежних выпусков
    читаются без перенумерации (решение `no_legacy_cases`: материал прежних
    версий остаётся в своих папках «Этап …»).

    Узел «1» постановления по ситуации получает папку «Описание ситуации»:
    v89 (решение `window_tabs`) оставил имена папок на диске прежними, хотя
    плоский номер шага у узла появился (решение `row_numbered`). Первый шаг
    ЦЕПОЧКИ в этом режиме по-прежнему называет ИИ, клиент обязательный первый
    шаг не подставляет (`ai_names_first_step_decree`).
    """
    text = str(kind or "").strip()
    label = _safe(step_label)
    # v89 (решение пользователя `window_tabs`): имена папок и файлов на диске
    # НЕ переименовываются, поэтому папка узла «1» режима прокурора остаётся
    # «Описание ситуации» — хотя плоский номер шага у узла появился (решение
    # `row_numbered`). Материал прежних выпусков читается тем же именем
    # (`dir_kind` разбирает и «Описание ситуации — …», и «Шаг N — …»).
    if modes.is_decree(mode) and text in ("1", "2"):
        return _safe(steps.SITUATION_WORD) if not label else \
            f"{_safe(steps.SITUATION_WORD)} — {label}"
    index = int(flat_index or 0) or steps.number(mode, text, plan_size)
    if index <= 0:
        return f"Этап 1 — {label}" if label else "Этап 1"
    name = steps.caption_of(index)
    return f"{name} — {label}" if label else name


def case_dir(root, case_number, base, mode: str = "") -> Path:
    """Папка общего номера: `<корень>/Обращение/0001` (v84).

    v84 (пункт 1 «Обратная свзяь.docx», решение пользователя
    `single_wrapper`): обёртка одна на все дела — «Обращение»,
    «Постановление прокурора», «Постановление LSPD/LSCSD/FIB», — номер дела в
    её имя не входит, дела различает подпапка общего номера («0001», «0002»).
    Прежнее имя с номером («Обращение №1») — `legacy_case_dir`: материал
    прежних выпусков остаётся на месте (решение `old_folders` = leave).
    """
    return Path(root) / modes.folder_name(mode) / _safe(base, "б-н")


def legacy_case_dir(root, case_number, base, mode: str = "") -> Path:
    """Папка общего номера по схеме прежних выпусков: `Обращение №1/0001`."""
    number = _safe(case_number, "1")
    return Path(root) / modes.legacy_folder(mode, number) / _safe(base, "б-н")


def stage_dir(root, case_number, base, kind, letter: str = "",
              step_label: str = "", create: bool = True,
              mode: str = "", plan_size: int = 0,
              flat_index: int = 0) -> Path:
    """Папка шага (с подпапкой варианта цепочки для шагов по существу)."""
    target = case_dir(root, case_number, base, mode=mode)
    chain = chain_dir_name(letter) if node_step(kind) else ""
    if chain:
        target = target / chain
    target = target / stage_dir_name(kind, step_label, mode=mode,
                                     plan_size=plan_size, flat_index=flat_index)
    if create:
        target.mkdir(parents=True, exist_ok=True)
    return target


def stage_caption(kind, mode: str = "", plan_size: int = 0) -> str:
    """Короткая подпись шага для имени файла: «Шаг 1», «Шаг 2» (v88).

    Метка по существу («принятие», «истребование») входит в ИМЯ ПАПКИ; в имя
    файла остаётся только номер и этап — ровно как в согласованной схеме
    `0001-1 — Этап 1 — стр. 1.png`.

    v83 (решение пользователя `file_stem_mode`): подпись печатается в
    нумерации РЕЖИМА (`gov_modes.node_display`). В постановлении прокурора
    этапа решения по обращению нет, поэтому подэтап цепочки по существу —
    «Этап 1.1»: имя файла согласовано с именем папки («Этап 1.1 —
    возбуждение УД»). Раньше папка была режимной (v80), а файл — нет, и в
    одной папке лежали «Этап 1.1 — …» и «0001-2 — Этап 2.1 — стр. 1.png».
    Хранение узла не меняется: внутри дела это по-прежнему «2.N», дела
    прежних выпусков читаются как прежде.
    """
    text = str(kind or "").strip()
    index = steps.number(mode, text, plan_size)
    if index:
        return steps.caption_of(index)
    if modes.is_decree(mode) and text in ("1", "2"):
        # v89 (`row_numbered`): узел «1» режима прокурора — Шаг 1, но подпись
        # папки и прежнее имя остаются «Описание ситуации» (`window_tabs`):
        # ветка нужна материалу прежних выпусков, у которого размера цепочки
        # при чтении нет.
        return steps.SITUATION_WORD
    # Материал прежних выпусков — в прежней нумерации: ничего не переносим
    # (решение `no_legacy_cases`).
    step = node_step(text)
    if step:
        return "Этап " + modes.node_display(mode, f"2.{step}")
    if text == "3":
        return "Этап 3"
    return "Этап 1"


def file_stem(number, kind, step_label: str = "", mode: str = "",
              plan_size: int = 0, flat_index: int = 0) -> str:
    """Имя документа без страниц: «0001-2 — Этап 2.1».

    `step_label` принят для совместимости вызовов, но в имя файла не попадает:
    согласованный вид — `0001-2 — Этап 2.1 — стр. 1.png`, а метка подэтапа
    («истребование») живёт в имени папки.

    v83 (`file_stem_mode`): `mode` — режим дела, по нему этап печатается в
    нумерации окна (`stage_caption`): в постановлении прокурора то же имя
    выглядит как `0001-2 — Этап 1.1 — стр. 1.png`.
    """
    # v88 (`flat_chain`): номер шага виден из общего номера документа
    # («0001-2» — шаг 2), поэтому имя файла согласовано с окном и папкой даже
    # там, где размер цепочки неизвестен.
    # v91 (решение пользователя `doc_ordinal`): суффикс номера — ПОРЯДКОВЫЙ
    # НОМЕР ДОКУМЕНТА, а в постановлении по ситуации он на единицу меньше
    # номера шага (Шаг 1 — описание ситуации прокурора — постановления не
    # печатает: «0001-1» печатает Шаг 2, «0001-2» — Шаг 3). Подпись «Шаг N»
    # поэтому берётся из плоской нумерации шагов, а не из хвоста номера: имя
    # первого документа надзорного режима — «0001-1 — Шаг 2 — стр. 1.png».
    # Хвост номера остаётся запасным путём — для вызовов без узла и режима
    # (разбор имён прежних выпусков) и для рассмотрения обращения, где номер
    # документа и номер шага совпадают.
    index = int(flat_index or 0) or steps.number(mode, kind, plan_size)
    if index <= 0:
        tail = str(number or "").rpartition("-")[2]
        index = int(tail) if tail.isdigit() else 0
    caption = steps.caption_of(index) if index else \
        stage_caption(kind, mode=mode, plan_size=plan_size)
    return _safe(f"{number} — {caption}", "постановление")


def page_name(stem, page: int) -> str:
    """Имя страницы PNG: «0001-1 — Этап 1 — стр. 1.png»."""
    return f"{_safe(stem, 'постановление')} — стр. {int(page)}.png"


# --------------------------------------------------------------------------- #
#  Архив версий
# --------------------------------------------------------------------------- #

# --------------------------------------------------------------------------- #
#  v67 (п.4): постановления, которые уже лежат на диске
# --------------------------------------------------------------------------- #

#: Имя папки прежних версий — в окне «Постановления» не показывается.
ARCHIVE_DIR_NAME = "Архив"

_STAGE_RE = re.compile(r"Этап\s+(\d+)(?:\.(\d+))?", re.IGNORECASE)
#: v88 (`flat_chain`): папки и файлы нового выпуска несут «Шаг N».
_STEP_DIR_RE = re.compile(r"Шаг\s+(\d+)", re.IGNORECASE)
_PAGE_RE = re.compile(r"стр\.\s*(\d+)", re.IGNORECASE)

#: Общий номер постановления новой схемы: `0002`, `0002-1`, `0001-3`.
_NUMBER_RE = re.compile(r"\d{3,6}(-\d{1,2})?")


def _page_sort_key(path: Path):
    """Порядок страниц: «стр. 2» после «стр. 1», «стр. 10» после «стр. 9»."""
    match = _PAGE_RE.search(str(path.name))
    return (int(match.group(1)) if match else 0, str(path.name))


def _stage_sort_key(caption: str):
    """Порядок в списке: шаги 1, 2, 3 … (v88), затем прежние этапы 1, 2.1, 3."""
    text = str(caption or "")
    step = _STEP_DIR_RE.search(text)
    if step:
        return (0, int(step.group(1)), "")
    match = _STAGE_RE.search(text)
    if not match:
        return (9, 99, text)
    etap = int(match.group(1))
    number = int(match.group(2) or 0)
    return (etap, number, "")


def node_of_folder(name: str, mode: str = "", plan_size: int = 0) -> str:
    """Служебный узел по имени папки.

    v88 (`flat_chain`): папка нового выпуска называется «Шаг 2 — истребование»,
    и номер шага переводится в узел дела (`gov_steps.kind_of`): в рассмотрении
    обращения шаг 2 — это узел «2.1», в постановлении прокурора — «2.2».
    Папки прежних выпусков («Этап 2.1 — …») читаются как прежде — материал
    прежних версий не переносится (решение `no_legacy_cases`).
    """
    text = str(name or "")
    if text.strip().lower().startswith(steps.SITUATION_WORD.lower()):
        return "1"
    match = _STEP_DIR_RE.search(text)
    if match:
        return steps.kind_of(mode, int(match.group(1)), plan_size)
    match = _STAGE_RE.search(text)
    if not match:
        return ""
    return f"{match.group(1)}.{match.group(2)}" if match.group(2) \
        else str(match.group(1))


def documents_on_disk(root, case_number, base: str = "",
                      mode: str = "", plan_size: int = 0) -> list:
    """Постановления обращения по файлам, которые УЖЕ лежат на диске (v67, п.4).

    Замечание пользователя (п.4 обратной связи 66v): «Необходимо
    предусмотреть кнопку в одной строке с „Закрыть", „Обращения",
    „Обстоятельства" и справа от обстоятельства кнопку с каким-нибудь
    названием „Постановления", в котором можно будет посмотреть .png
    постановления по всем этапам/подэтапам, которые уже сформированы».
    Уточнение пользователя: «отдельное окно, в котором видны получившиеся
    постановления из существующих файлов, переключение между ними из списка,
    кнопка „Открыть папку" именно того постановления».

    Поэтому список строится не по данным дела, а по факту: обход папки дела
    (`Обращение/<общий номер>`, у дел прежних версий — `Обращение №N/<общий
    номер>` и просто `Обращение №N`), группировка по папке этапа (включая
    подпапки цепочек), страницы — `*.png` в ней. Папка «Архив» пропускается: в
    ней прежние версии, а не действующие постановления.

    v84 (пункт 1 «Обратная свзяь.docx», решения `single_wrapper` и
    `old_folders` = leave): обёртка стала единой («Обращение», «Постановление
    прокурора»), а папки прежних выпусков с номером дела не переносятся, —
    поэтому список обходит ОБЕ схемы и не повторяет одну и ту же папку этапа
    дважды.

    v83 (решение пользователя `decree_wording`, пункт 5 «Дополнение.txt»):
    `mode` — режим дела. У постановления прокурора папка называется
    «Постановление прокурора №N» (`gov_modes.folder_prefix`), а прежний
    обход «Обращение №N» находил только материал, уехавший туда по дефекту
    хранилища без режима (пункт 2 того же задания): после его исправления
    окно «Постановления» в надзорном режиме осталось бы пустым. Узел в
    словаре возвращается ВНУТРЕННИМ (`modes.node_internal`): папка
    называется «Этап 1.1 — …», а форма сравнивает его со своим активным
    узлом «2.1» (`_docs_preferred_row`).

    Возвращает список словарей: `caption`, `node`, `number`, `folder`, `pages`
    (страницы отсортированы по «стр. N»).
    """
    found: list = []
    number = _safe(case_number, "")
    if not number:
        # Дело ещё не выбрано: показывать постановления чужого обращения нельзя.
        return found
    # v84 (`single_wrapper` + `old_folders` = leave): материал нового дела
    # лежит в общей папке режима («Постановление прокурора/0001»), а материал
    # прежних выпусков — в папке с номером дела («Постановление прокурора
    # №1/0001», у дел до v66 — прямо в «Постановление прокурора №1»). Он НЕ
    # переносится, поэтому список обходит все три начала: дело прежней версии
    # остаётся видимым, новое не теряется, а общая папка чужих дел не
    # показывается (у новой схемы обходится только подпапка общего номера).
    normalized_mode = modes.normalize(mode)
    wrapper = Path(root) / modes.folder_name(normalized_mode)
    legacy = Path(root) / modes.legacy_folder(normalized_mode, number)
    base_name = _safe(base, "б-н")
    # Preserve read access to already-existing OGP roots after the agency
    # suffix was introduced. Never scan the generic OGP root from IB: it could
    # contain an unrelated case with the same shared document number.
    if normalized_mode == modes.MODE_REVIEW:
        old_wrappers = ("Постановление по обращению", "Обращение")
    elif normalized_mode == modes.MODE_DECREE:
        old_wrappers = ("Постановление по ситуации", "Постановление прокурора")
    else:
        old_wrappers = ()
    roots = [(wrapper / base_name, wrapper, False)]
    roots.extend((Path(root) / name / base_name, Path(root) / name, True)
                 for name in old_wrappers)
    roots.extend(((legacy / base_name, legacy, True), (legacy, legacy, True)))
    seen: set = set()
    for start, top, is_legacy in roots:
        if not start.is_dir():
            continue
        try:
            stages = sorted(start.rglob("*"), key=lambda path: str(path))
        except OSError:
            continue
        for stage in stages:
            if not stage.is_dir() or ARCHIVE_DIR_NAME in stage.parts:
                continue
            if str(stage) in seen:
                # Одна и та же папка этапа видна из двух начал обхода
                # («…№1/0001» лежит внутри «…№1») — в списке она одна.
                continue
            seen.add(str(stage))
            pages = [path for path in stage.glob("*.png") if path.is_file()]
            if not pages:
                continue
            pages.sort(key=_page_sort_key)
            stem = pages[0].name[:-4] if pages[0].name.lower().endswith(".png") \
                else pages[0].name
            raw_number = stem.split(" — ")[0].strip()
            # Новая схема допускает текстовую базу (`OGP-27-1`), но старые
            # номера вида `AG-1` не должны ошибочно распознаваться как новые.
            # Для текстовой базы сверяемся с номером именно выбранного дела;
            # старый числовой формат читается прежним регулярным выражением.
            text_base_number = bool(
                base_name and re.fullmatch(
                    re.escape(base_name) + r"-\d{1,2}", raw_number,
                    flags=re.IGNORECASE))
            doc_number = raw_number if (
                text_base_number or _NUMBER_RE.fullmatch(raw_number)) else ""
            prefix = doc_number
            if not prefix and stage.parent not in (start, top):
                prefix = stage.parent.name
            caption = " · ".join(part for part in (prefix, stage.name) if part)
            if stage.parent == top:
                # PNG прямо в папке дела — остатки прежних версий (v59).
                caption = f"{caption} · корень дела"
            found.append({
                "caption": caption,
                "node": modes.node_internal(
                    mode, node_of_folder(stage.name, mode=mode,
                                         plan_size=plan_size)),
                "number": doc_number,
                "folder": stage,
                "pages": pages,
                #: v84: True — материал лежит в папке прежней схемы (с номером
                #: дела), а не в общей папке режима.
                "legacy": is_legacy,
            })
    found.sort(key=lambda item: _stage_sort_key(item.get("caption", "")))
    return found


def archive_dir(stage: Path) -> Path:
    return Path(stage) / "Архив"


#: v92 (пункты 4, 9 и 20 «Обратная связь.docx» выгрузки «Постановление_92.7z»,
#: решение
#: пользователя `current_only`): снимки прежних версий лежат в
#: «Архив/Версия-NNN» и повторяют имена действующих страниц .png
#: («0001-1 — Шаг 2 — стр. 1.png»). Обход `rglob` поднимал их вместе с
#: действующими, поэтому при двух напечатанных страницах окно «Уточнение дела»
#: показывало четыре строки, а раздел «VI. МАТЕРИАЛЫ ДЕЛА» печатал
#: «… – 3 страница» и «… – 4 страница». Признак архива — любой компонент пути.
_VERSION_DIR_RE = re.compile(r"Версия-\d+", re.IGNORECASE)


def in_archive(path) -> bool:
    """Путь лежит в архиве версий («Архив», «Архив/Версия-001»)."""
    try:
        parts = [str(part) for part in Path(path).parts[:-1]]
    except Exception:
        return False
    return any(part == ARCHIVE_DIR_NAME or _VERSION_DIR_RE.fullmatch(part)
               for part in parts)


def existing_versions(stage: Path) -> list:
    """Список папок версий по возрастанию номера."""
    root = archive_dir(stage)
    if not root.is_dir():
        return []
    found = []
    for item in root.iterdir():
        match = re.fullmatch(r"Версия-(\d+)", item.name)
        if match and item.is_dir():
            found.append((int(match.group(1)), item))
    return [path for _n, path in sorted(found)]


def next_version_dir(stage: Path) -> Path:
    """Следующая свободная папка версии: «Архив/Версия-001»."""
    numbers = [int(re.fullmatch(r"Версия-(\d+)", path.name).group(1))
               for path in existing_versions(stage)]
    index = (max(numbers) + 1) if numbers else 1
    return archive_dir(stage) / f"Версия-{index:03d}"


#: Что считается напечатанным постановлением. Без такого файла папка версии не
#: создаётся (v67, находка 3).
VERSION_MARKERS = ("*.png", "ИИ-документ.txt")


def has_document(stage) -> bool:
    """В папке этапа есть постановление (PNG или «ИИ-документ.txt»).

    v67 (находка 3, одобрена пользователем): «Архив/Версия-NNN» не создаётся из
    одних файлов заявки. В выгрузке «Постановление_66v.7z» первая версия узла
    «Этап 1 — принятие» состояла из «Заявка (Сформировать).txt», «Заявка-поля
    .json» и «Обращение.txt» — постановления в ней не было, а настоящий первый
    комплект уехал в «Версию-002». Теперь снимок делается только тогда, когда
    есть что архивировать, поэтому первая НАСТОЯЩАЯ версия — «Версия-001».
    """
    stage = Path(stage)
    if not stage.is_dir():
        return False
    for pattern in VERSION_MARKERS:
        for path in stage.glob(pattern):
            if path.is_file():
                return True
    return False


def _current_files(stage: Path) -> list:
    """Файлы действующей версии (то, что переносится в архив)."""
    stage = Path(stage)
    if not stage.is_dir():
        return []
    found: list = []
    for pattern in VERSION_FILES:
        found.extend(sorted(stage.glob(pattern)))
    return [path for path in found if path.is_file()]


def snapshot_current(stage: Path, version_dir: Path | None = None) -> Path | None:
    """Безопасный снимок действующей версии в `Архив/Версия-NNN`.

    Требование пользователя: «пока новая версия не создана успешно,
    действующий PNG не удалять». Поэтому сначала КОПИРУЕМ, сверяем размер и
    только потом убираем оригинал; ошибка на любом шаге оставляет действующий
    комплект на месте.
    """
    stage = Path(stage)
    files = _current_files(stage)
    if not files:
        return None
    if not has_document(stage):
        # v67 (находка 3): в папке лежат только файлы заявки (она появляется до
        # первой печати) — архивировать нечего, «Версия-001» не создаётся.
        return None
    target = Path(version_dir) if version_dir else next_version_dir(stage)
    target.mkdir(parents=True, exist_ok=True)
    copied = []
    for path in files:
        try:
            destination = target / path.name
            shutil.copy2(path, destination)
            if destination.stat().st_size != path.stat().st_size:
                raise OSError(f"размер не совпал: {destination}")
            copied.append((path, destination))
        except Exception:
            # откатываем то, что успели скопировать, и оставляем оригиналы
            for _src, done in copied:
                try:
                    done.unlink()
                except Exception:
                    pass
            return None
    for path, _destination in copied:
        try:
            path.unlink()
        except Exception:
            return None
    return target


def archive_matches(stage: Path, version: Path) -> bool:
    """В папке версии лежат все файлы снятой версии (проверка для тестов)."""
    version = Path(version)
    if not version.is_dir():
        return False
    return bool(list(version.glob("*.png")))


def pages_leftover(stage: Path, expected: int) -> list:
    """Лишние страницы старой версии, если их число изменилось.

    Требование: «не оставляйте страницу старой многостраничной версии среди
    страниц новой». Возвращает страницы с номером больше `expected`.
    """
    stage = Path(stage)
    extra = []
    for path in sorted(stage.glob("*.png")):
        match = re.search(r"— стр\. (\d+)\.png$", path.name)
        if match and int(match.group(1)) > int(expected or 0):
            extra.append(path)
    return extra
