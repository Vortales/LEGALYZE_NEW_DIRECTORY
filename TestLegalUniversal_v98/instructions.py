"""instructions.py — файлы инструкций по разделам каталога «Документы» (v90).

Поручение пользователя (запрос v90, дословно):

    «Повторить запрос, так же отдельным вопросом, в данный момент, все
    инструкции в promt 1.54.txt, внутри он очень засорен и всегда подгружает
    все инструкции, да же не в момент работы с „Документы“ вынеси для каждого
    раздела в „Документы“ свой отдельный файл с инструкциями, который будет
    прикрепляться в чат с ИИ, когда он выполняется, чтобы все время не
    отправлять все инструкции внутри promt 1.54.txt, данный файлы .txt создай
    в папке и экспортируй в чат с ИИ по кнопке вместе с заявками».

Решения пользователя этого выпуска (зафиксированы в §28
«АУДИТ_отвергнутые_решения.md»):

* `by_section` — файл инструкций у каждого раздела каталога «Документы», в
  котором есть документы: общий + LSPD + Sheriff Department + Government +
  FIB. У пустых разделов (EMS, Weazel News, San-Andreas National Guard)
  документов нет, поэтому и файла инструкций нет;
* `common_plus_section` — в чат уходят ДВА файла: «Инструкции — общие правила
  .txt» (формат ответа для любого документа «Документы») и «Инструкции —
  <раздел>.txt» (правила документа этого раздела);
* `layer1_upto_5` — в промте (`promt 1.56.txt`) остаются только слои с 1 по
  «[5. СТРУКТУРА, ФОРМАТ И СТИЛЬ ОТВЕТА]» и упоминание, что приложенные файлы
  инструкций надо читать; всё остальное перенесено в файлы инструкций;
* `distill` — в файлы перенесены только ДЕЙСТВУЮЩИЕ правила: блоки
  «ИСПРАВЛЕНИЯ vNN» не копировались, их содержание сведено в текущие правила,
  а отменённые формулировки не переносились вовсе;
* `program_only` — файлы лежат в папке программы (`data/instructions/`),
  правки пользователя не предполагаются: выпуск обновляет их целиком.

Правило вложений (уточнение пользователя): .pdf промта от чата НЕ
открепляется — в нём законодательная база; обычный запрос (не функция
«Документы») идёт с прежними двумя вложениями (.pdf промта и «Шаблон.txt»).
Инструкции добавляются только к заявке функции «Документы».

Модуль не зависит от Qt и браузера: всё проверяется тестами.
"""

from __future__ import annotations

from pathlib import Path

import config
import diagnostics as diag

#: Ключи разделов. Общий файл — не раздел каталога, но ключ у него свой:
#: по нему ищется путь и имя файла.
SECTION_COMMON = "common"
SECTION_LSPD = "lspd"
SECTION_SHERIFF = "sheriff"
SECTION_GOVERNMENT = "government"
SECTION_FIB = "fib"

#: Порядок разделов в справках и в журнале.
SECTIONS = (SECTION_LSPD, SECTION_SHERIFF, SECTION_GOVERNMENT, SECTION_FIB)

#: Подпись раздела в имени файла — как в каталоге «Документы»
#: (`documents_menu.ORGANIZATIONS`), но коротко: имя файла видно в чипах чата.
SECTION_TITLES = {
    SECTION_COMMON: "общие правила",
    SECTION_LSPD: "LSPD",
    SECTION_SHERIFF: "Sheriff Department",
    SECTION_GOVERNMENT: "Government",
    SECTION_FIB: "FIB",
}

#: Имя папки внутри программы (`program_only`).
DIR_NAME = "instructions"

#: Префикс имени файла инструкций.
FILE_PREFIX = "Инструкции — "

#: Ведомство бланка (`documents_menu.documents_of`) → раздел каталога.
DEPARTMENT_SECTIONS = {
    "LSPD": SECTION_LSPD,
    "LSCSD": SECTION_SHERIFF,
    "FIB": SECTION_FIB,
}

#: Режим окна прокурора (`gov_modes`) → раздел каталога: обе функции
#: («Постановление по обращению» и «Постановление по ситуации») и «Обращение в
#: ОГП» живут в разделе Government.
MODE_SECTIONS = {
    "decree": SECTION_GOVERNMENT,
    "review": SECTION_GOVERNMENT,
}

#: Начало номера документа IAD/ID → раздел (запасной путь для записей
#: отложенной отправки прежних выпусков, у которых поля `section` нет).
NUMBER_SECTIONS = (
    ("FIB-ID", SECTION_FIB),
    ("LSPD-IAD", SECTION_LSPD),
    ("LSCSD-IAD", SECTION_SHERIFF),
)


def section_title(section: str) -> str:
    """Подпись раздела («Government», «LSPD», …); пусто — раздел неизвестен."""
    return SECTION_TITLES.get(str(section or "").strip().lower(), "")


def file_name(section: str) -> str:
    """Имя файла инструкций раздела: «Инструкции — Government.txt»."""
    title = section_title(section)
    if not title:
        return ""
    return f"{FILE_PREFIX}{title}.txt"


def common_name() -> str:
    """Имя общего файла: «Инструкции — общие правила.txt»."""
    return file_name(SECTION_COMMON)


def directories() -> list:
    """Папки, в которых программа ищет свои файлы инструкций (`program_only`).

    Первая — папка программы (встроенные ресурсы сборки: `BUNDLE_DATA_DIR`,
    затем папка рядом с модулем), вторая — папка данных приложения. Файлы
    принадлежат выпуску и обновляются целиком, поэтому встроенная копия
    важнее: она всегда соответствует версии программы.
    """
    out = []
    for base in (getattr(config, "BUNDLE_DATA_DIR", None),
                 Path(__file__).resolve().parent / "data",
                 getattr(config, "DATA_DIR", None),
                 getattr(config, "RESOURCE_DIR", None)):
        try:
            if not base:
                continue
            folder = Path(base) / DIR_NAME
            if str(folder) not in [str(p) for p in out]:
                out.append(folder)
        except Exception:
            diag.exception("instructions.directories")
    return out


def path_of(section: str):
    """Путь к существующему файлу инструкций раздела или None."""
    name = file_name(section)
    if not name:
        return None
    for folder in directories():
        try:
            candidate = Path(folder) / name
            if candidate.is_file():
                return candidate
        except Exception:
            diag.exception("instructions.path_of")
    return None


def common_path():
    """Путь к общему файлу инструкций или None."""
    return path_of(SECTION_COMMON)


def paths_for(section: str) -> list:
    """ДВА файла к заявке раздела: общий + раздел (`common_plus_section`).

    Возвращаются только существующие пути: если выпуск собран без файлов
    инструкций, заявка уходит с прежними вложениями (промт и «Шаблон.txt»), а
    отсутствие видно в журнале (`instructions.missing`).
    """
    section = str(section or "").strip().lower()
    out = []
    for key in (SECTION_COMMON, section):
        if not key:
            continue
        found = path_of(key)
        if found is not None and str(found) not in [str(p) for p in out]:
            out.append(found)
    return out


def names_for(section: str) -> list:
    """Имена файлов инструкций раздела (для журнала и строки состояния)."""
    return [Path(p).name for p in paths_for(section)]


def section_of_department(department: str) -> str:
    """Раздел каталога по ведомству бланка (LSPD / LSCSD / FIB)."""
    key = str(department or "").strip().upper()
    return DEPARTMENT_SECTIONS.get(key, "")


def section_of_mode(mode: str) -> str:
    """Раздел каталога по режиму окна прокурора (`decree` / `review`)."""
    return MODE_SECTIONS.get(str(mode or "").strip().lower(), "")


def section_of_number(number: str) -> str:
    """Раздел по началу номера документа («FIB-ID-1», «LSCSD-IAD-2»)."""
    text = str(number or "").strip().upper()
    for prefix, section in NUMBER_SECTIONS:
        if text.startswith(prefix):
            return section
    return ""


def section_of_record(record) -> str:
    """Раздел инструкций записи отложенной отправки.

    Поле `section` пишет форма, которая собрала заявку (v90). У записей
    прежних выпусков поля нет — тогда раздел определяется по режиму окна, а
    у бланков IAD/ID — по ведомству в номере документа.
    """
    record = record or {}
    section = str(record.get("section") or "").strip().lower()
    if section_title(section):
        return section
    section = section_of_mode(record.get("mode"))
    if section:
        return section
    if str(record.get("document_kind") or "") == "iad":
        return (section_of_number(record.get("case_number"))
                or section_of_number(record.get("doc_type")))
    return ""


def paths_for_record(record) -> list:
    """Файлы инструкций к заявке из записи отложенной отправки."""
    section = section_of_record(record)
    paths = paths_for(section) if section else []
    if section and not paths:
        diag.event("instructions.missing", section=section)
    elif paths:
        diag.event("instructions.attached", section=section,
                   files=", ".join(Path(p).name for p in paths))
    return paths


def available(section: str = "") -> bool:
    """Есть ли в программе файл инструкций раздела (и общий файл)."""
    return bool(paths_for(section))


def note(section: str = "") -> str:
    """Короткая подпись для подсказок: какие инструкции уйдут в чат."""
    names = names_for(section) if section else []
    if not names:
        return ""
    return "К заявке прикладываются инструкции: " + ", ".join(f"«{n}»"
                                                              for n in names)
