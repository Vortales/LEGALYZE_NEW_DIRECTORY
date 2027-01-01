"""ogp_appeal.py — «Документы → Обращение в ОГП» (v60).

Задача пользователя: «можешь еще сделать в Документы „Обращение в ОГП“, где я
описываю ситуацию и ситуацию в доказательствах, прилагаю необходимые ссылки и
т.д., отправляется всё ИИ и получаю в виде BB-кода готовое обращение».

Как устроено: оператор передаёт данные из анкеты в заявку, получает от ИИ
проект обращения между маркерами `===ОБРАЩЕНИЕ BB===` и
`===КОНЕЦ ОБРАЩЕНИЯ===`, затем проверяет его. Правовые требования, формат,
адресат и реквизиты нельзя считать установленными по шаблону этого модуля:
они должны подтверждаться нормативными PDF, фактически приложенными к текущему
делу. При пробеле/нечитаемом источнике нужно обозначить его, а не угадывать.

В модуле нет локальной проверки юридической полноты: код может передать текст,
но не подтверждает его соответствие закону или процедуре.
"""

from __future__ import annotations

import re

import law_refs   # v74: форма обращения — из файла базы, который уходит ИИ

#: Маркеры ответа ИИ с готовым обращением.
APPEAL_START = "===ОБРАЩЕНИЕ BB==="
APPEAL_END = "===КОНЕЦ ОБРАЩЕНИЯ==="

#: Категории/предметы обращения не кешируются: извлекай точный вариант из
#: нормативного PDF, приложенного к текущей заявке. Пустой список не предлагает
#: устаревающий или неподтверждённый перечень.
CATEGORIES: tuple = ()

#: Поля анкеты: ключ → (подпись, что подставляется из «Шаблон» или "").
FIELDS: dict = {
    "applicant": ("Заявитель (Имя Фамилия)", "Name"),
    "applicant_id": ("Номер ID-карты", "ID"),
    "phone": ("Телефон", "Phone"),
    "email": ("Электронная почта", "Email"),
    "discord": ("Discord (необязательно)", "Discord"),
    "representative": ("Представитель (Имя Фамилия, ID; необязательно)", ""),
    "category": ("Предмет обращения (по приложенному нормативному PDF)", ""),
    "offender": ("Нарушитель: Имя Фамилия", ""),
    "offender_id": ("Идентификационный знак (ОПЗ) нарушителя", ""),
    "offender_org": ("Организация нарушителя", ""),
    "date_time": ("Дата и время события (ДД.ММ.ГГГГ ЧЧ:ММ)", ""),
    "place": ("Место события", ""),
    "situation": ("Подробное описание ситуации", ""),
    "evidence": ("Доказательства: ссылки и тайм-коды", ""),
    "id_copy": ("Ссылка на копию ID-карты", ""),
    "contract": ("Ссылка на договор о представлении интересов (если есть)", ""),
    "authority": ("Ссылка на документ о полномочиях представителя (если есть)", ""),
    "demands": ("Что просите (необязательно — иначе ИИ выведет из ситуации)", ""),
}

#: Старый список полей, объявлявший реквизиты обязательными по норме,
#: намеренно удалён: юридические требования проверяются только по
#: нормативным PDF, фактически приложенным к текущему делу.

def subject_for(name: str, against_officer: bool = False) -> str:
    """A neutral draft label, not a claim about a legally prescribed title."""
    name = str(name or "").strip() or "[Имя Фамилия]"
    return f"Обращение — {name}"


def template_value(template: dict, field: str) -> str:
    """Постоянный реквизит из «Шаблон» (пусто — в шаблоне не заполнено)."""
    key = FIELDS.get(field, ("", ""))[1]
    if not key:
        return ""
    return str((template or {}).get(key, "") or "").strip()


def prefill(template: dict) -> dict:
    """Значения анкеты, которые можно взять из «Шаблон»."""
    result = {}
    for field in FIELDS:
        value = template_value(template, field)
        if value:
            result[field] = value
    return result


def missing_fields(values: dict) -> list:
    """Обязательные поля, которые пусты: [(ключ, подпись)].

    Замечание пользователя: «если в Шаблон не заполнено — то уже требовать
    вручную». Поэтому проверка одна и та же и для «Шаблон», и для анкеты.
    """
    required = ("applicant", "applicant_id", "phone", "email", "category",
                "offender_org", "date_time", "situation", "evidence")
    result = []
    for field in required:
        if not str((values or {}).get(field, "") or "").strip():
            result.append((field, FIELDS[field][0]))
    return result


def missing_contact_fields(values: dict) -> list:
    """Отдельно: телефон и почта — их пользователь просил тянуть из «Шаблон»."""
    result = []
    for field in ("phone", "email"):
        if not str((values or {}).get(field, "") or "").strip():
            result.append((field, FIELDS[field][0]))
    return result


# --------------------------------------------------------------------------- #
#  Заявка для ИИ
# --------------------------------------------------------------------------- #

def _header() -> str:
    """Request a draft without asserting any fixed legal form."""
    return ("Задача — подготовить проект текста обращения. Определи форму, "
            "реквизиты, адресата и процедурные требования только по "
            "нормативным PDF, фактически приложенным к текущему делу. "
            "Приведи проверяемые реквизиты/страницы. Если PDF отсутствует, "
            "нечитаем или не разрешает вопрос, укажи, что установлено не всё, "
            "и запроси источник/проверку; не дополняй пробел памятью, шаблоном "
            "или предположением.\n"
            + law_refs.request_basis("form") + "\n")


def build_request(values: dict, subject: str = "", notes: str = "") -> str:
    """Текст заявки в чат с ИИ: анкета + правила формы.

    Возвращает готовую строку для отправки. Пустые необязательные поля в
    заявку не попадают вовсе: пустой пункт формы — брак документа.
    """
    values = values or {}
    # Шапка собирается при каждом вызове: имя вложения берётся из выбранного
    # промта (`config.json` → `selected_prompt`), а его можно сменить в сеансе.
    lines = [_header()]

    if subject:
        lines.append("Черновое название темы (не подтверждение формата): "
                     f"{subject}. Сверь требуемую тему с нормативным PDF.\n")

    lines.append("Данные от заявителя (это вход для тебя, в текст дословно не "
                 "переносится — перепиши официальным языком):")
    for field, (label, _src) in FIELDS.items():
        value = str(values.get(field, "") or "").strip()
        if not value:
            continue
        lines.append(f"- {label}: {value}")

    lines.append("")
    lines.append("Составь проект по требованиям, которые прямо подтверждаются "
                 "нормативными PDF, фактически приложенными к текущему делу. "
                 "Не считай примеры, подсказки, сохранённые шаблоны или этот "
                 "список полей источником права.")
    lines.append("Используй относящиеся к делу сведения анкеты; не добавляй "
                 "утверждений, фактов, обязательных приложений, заверений, "
                 "сроков, адресата или реквизитов без подтверждения PDF/данными.")
    lines.append("Если PDF не устанавливает требование или источник отсутствует, "
                 "не заполняй его догадкой: отметь пробел и перечисли, что "
                 "требуется для проверки.")
    lines.append("Отдельно укажи источник, точные реквизиты и страницы каждого "
                 "правового вывода, если они читаемы в PDF.")
    lines.append("Текст выдай в BB-коде, без добавления правовых утверждений, "
                 "не подтверждённых приложенной базой.")
    lines.append("")
    lines.append("Ответ выдай ровно в таком виде:")
    lines.append(APPEAL_START)
    lines.append("<готовый текст обращения в BB-коде: [B], [I], [U], [CENTER], "
                 "[LIST], [URL], [SPOILER]>")
    lines.append(APPEAL_END)
    lines.append("После маркера — одна строка «Чего не хватает:» с перечнем "
                 "недостающих реквизитов (или «нет»).")
    if notes:
        lines.append("")
        lines.append(f"Дополнительно от оператора: {notes}")
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
#  Разбор ответа ИИ
# --------------------------------------------------------------------------- #

def extract_appeal(text: str) -> str:
    """Готовое обращение из ответа ИИ (между маркерами). Пусто — маркеров нет."""
    raw = str(text or "")
    start = raw.find(APPEAL_START)
    if start < 0:
        return ""
    body = raw[start + len(APPEAL_START):]
    end = body.find(APPEAL_END)
    if end >= 0:
        body = body[:end]
    return body.strip("\n")


def extract_notes(text: str) -> str:
    """Строка «Чего не хватает: …» из ответа ИИ (пусто — её нет)."""
    match = re.search(r"Чего\s+не\s+хватает\s*:\s*(.+)", str(text or ""), re.I)
    return match.group(1).strip() if match else ""


def check_form(appeal: str) -> list:
    """Legacy API: does not decide legal sufficiency from a static checklist.

    Callers must direct the operator to compare the draft against the actual
    normative PDFs attached to the current case. An empty list here is not a
    finding that the appeal is legally complete or compliant.
    """
    return []


def docx_name(values: dict, date: str = "") -> str:
    """Имя файла обращения: «Обращение в ОГП — Max Ferstapaninov 15.11.2026.txt»."""
    name = str((values or {}).get("applicant", "") or "").strip() or "Заявитель"
    safe = re.sub(r"[^\w\s.\-—]", "", name).strip().replace(" ", " ")
    tail = f" {date}" if date else ""
    return f"Обращение в ОГП — {safe}{tail}.txt"
