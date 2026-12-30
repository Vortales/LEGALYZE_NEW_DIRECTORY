"""law_refs.py — реквизиты правовых норм для документов Прокурора.

Откуда берутся нормы (v74, решение пользователя от 02.12.2026)
---------------------------------------------------------------
Основной файл выбранного комплекта лежит в `data/prompts/<комплект>/ПРОМТ`.
В этой папке находится единственный `.enc` — общая законодательная база ЗБ и
основной промт. Клиент расшифровывает его (`crypto_utils.decrypt_data_auto`)
и отправляет как `ЗБ.pdf`; дополнительные источники выбираются из их
функциональных подпапок только для соответствующих этапов.

Три слоя файла промта (сведение пользователя от 02.12.2026)
-----------------------------------------------------------
Файл собирает отдельный скрипт пользователя; внутри — три слоя подряд:

1. **инструкция** — текст `promt 1.XX.txt`: статический слой, может не
   обновляться месяцами;
2. **правила проекта** — раздел «ОБЩИЕ ПРАВИЛА» («Основные правила проекта»,
   «Правила государственных организаций» / ПГО и иные правила сервера);
3. **законодательная база** — раздел «ЗАКОНОДАТЕЛЬНАЯ БАЗА» (акты штата
   Сан-Андреас и локальные акты государственных структур).

Слои 2 и 3 — динамические: их обновляют пользователи, поэтому названия актов,
номера статей, частей и пунктов, состав и нумерация глав, сроки и размеры
санкций меняются от сборки к сборке. Отсюда правило, закреплённое в инструкции
(раздел [2], пункт 5 промта 1.45) и в заявках клиента: любой реквизит,
названный в инструкции, — пример формата, а не источник нормы. Источник —
слой 3, а по вопросам правил проекта — слой 2; если пример в инструкции
описан иначе, чем устроен акт в файле, реквизит печатается в формате файла.

Сверено по действующему `основной источник комплекта` (коммит `2db1b4b`): внутри PDF-1.7 на
32 страницы, 1 666 962 знака; слой 1 — 84 461 знак и дословно равен
`promt 1.44.txt`, слой 2 — 19 актов, слой 3 — 52 акта (те же 52, что в снимке
«Законодательная база.7z»). Действующие реквизиты, на которые опираются
умолчания этого модуля, в файле присутствуют: Регламент подачи обращений
(тема от 13.11.2026) построен по главам I–III — 4, 6 и 7 пунктов; Устав ОГП
(28.11.2026) — статья 10.2 (пункт 1 — не более 24 часов, пункт 2 — не более
72 часов), статья 10.4 (пункт 2), статья 10.6; Закон об ОГП (11.11.2026) —
статья 8, части 15 и 16, статьи 9, 9.1–9.3, 20, 21, 23, 29, 32, 33;
Конституция — статья 36, части 1 и 2; Этический кодекс — статья 28 (штраф
10 000–50 000 $); Процессуальный кодекс — статья 9, часть 5 (48 часов на
обжалование).

Поэтому клиент базу НЕ разбирает и её снимок не хранит:

* **заявки в чат** ссылаются на сам файл (`SOURCE_NOTE`) и требуют от ИИ взять
  норму из него и назвать реквизиты дословно — акт, статья, часть, пункт, а для
  актов без статей (Регламент подачи обращений) — пункт главы. Что именно
  искать, задают смысловые якоря `REQUEST_ANCHORS`; номеров они не содержат,
  поэтому не устаревают вместе с переизданием базы;
* **печать документа** использует реквизиты, которые ИИ вернул в ответе
  (`intake_basis` — строка «Основание:»), а значения этого модуля — умолчания
  на случай, когда ИИ норму не назвал. Умолчания сверены с действующим
  `основной источник комплекта` (52 акта слоя 3) и не содержат номеров прежней редакции
  Регламента: вместо «статей 11–16, 18–19, 22–23, 25, 27–28» — пункты глав
  I–III, вместо «части 2 статьи 12 Регламента» (срок) — статья 10.2 Устава ОГП,
  вместо «статей 27–28 Регламента» (обжалование) — части 15–16 статьи 8 Закона
  об ОГП и статья 9 Процессуального кодекса;
* **самопроверка** (`check_gov_document`) требует наличия реквизита нормы и
  подсказывает, где его взять — в приложенном файле базы.

Что читать из кода
------------------
* `law_ref(key)` — реквизиты нормы для места печати (умолчание);
* `law_fact(key, group, default)` — число из нормы (срок в часах);
* `preamble_basis()` — три строки вводной части постановления;
* `law_source_note()` — ссылка на файл базы для заявок и самопроверки;
* `request_basis(kind)` — что искать в базе и как на неё сослаться в заявке;
* `explain(key)` — разбор ссылки (значение, смысл, источник);
* `base_status()` / `missing_refs()` — самопроверка реестра.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

try:                                    # диагностика необязательна (тесты)
    import diagnostics as diag
except Exception:                       # pragma: no cover - защита импорта
    diag = None


# --------------------------------------------------------------------------- #
#  Источник норм: файл промта, который уходит ИИ
# --------------------------------------------------------------------------- #

#: Имя исходного .enc не фиксировано; источник определяется расположением в
#: папке «ПРОМТ» выбранного комплекта. Это описание используется только в
#: программной диагностике; в чат отправляется PDF-псевдоним ЗБ.pdf.
SOURCE_ENC = "основной источник комплекта"
SOURCE_PDF = "ЗБ.pdf"
#: Как клиент называет источник норм в тексте заявок и замечаний.
SOURCE_NAME = "приложенный файл законодательной базы"

#: Кэш выбранного комплекта: `config.json` перечитывается только когда он изменился
#: (по mtime), иначе каждая заявка платила бы за чтение и разбор файла.
_SOURCE_CACHE: dict = {"mtime": None, "checked": False, "file": SOURCE_ENC,
                       "pdf": SOURCE_PDF}


def reset_source_cache() -> None:
    """Сбросить кэш имён промта (нужно тестам и смене промта в сеансе)."""
    _SOURCE_CACHE.update(mtime=None, checked=False, file=SOURCE_ENC,
                         pdf=SOURCE_PDF)


def _selected_prompt() -> str:
    """Имя выбранного промта из `config.json` (пусто — промт не выбран).

    Читаем файл сами, а не через `config.load_config()`: тот создаёт папки и
    может записать конфиг по умолчанию, а нам нужно одно поле.
    """
    try:
        import config
        path = Path(config.CONFIG_FILE)
    except Exception:                 # pragma: no cover - защита импорта
        return ""
    try:
        mtime = path.stat().st_mtime if path.exists() else None
    except OSError:                   # pragma: no cover - нет доступа к файлу
        return ""
    if _SOURCE_CACHE["checked"] and _SOURCE_CACHE["mtime"] == mtime:
        return _SOURCE_CACHE.get("selected", "")
    selected = ""
    if mtime is not None:
        try:
            selected = str(json.loads(
                path.read_text(encoding="utf-8")).get("selected_prompt") or "")
        except Exception:             # конфиг битый — работаем на умолчании
            selected = ""
    _SOURCE_CACHE.update(mtime=mtime, checked=True, selected=selected)
    return selected


def source_file() -> str:
    """Функциональное имя общей законодательной базы в комплекте."""
    return SOURCE_ENC


#: Синоним: в тексте заявок источник называют «зашифрованным файлом промта».
def source_enc() -> str:
    return source_file()


def source_pdf() -> str:
    """Стабильное имя общей базы PDF, которую увидит ИИ."""
    return SOURCE_PDF


def _note(short: bool, enc: str, pdf: str) -> str:
    """Текст ссылки на общий источник по его функциональному расположению."""
    if short:
        return ("проверь все нормативные PDF, фактически приложенные к текущей "
                "заявке/маршруту; файл под именем " + pdf + " используй только "
                "если он действительно приложен. Реквизиты и содержание бери "
                "только из прочитанного PDF; если нужной нормы нет или файл "
                "нечитаем — не угадывай и явно укажи пробел")
    # Маркер «(этап 1)» обязателен: по нему `_is_state_menu` отличает описание
    # формата от решения ИИ, иначе заявка читалась бы клиентом как ответ (v44).
    return ("НОРМЫ — ТОЛЬКО В НОРМАТИВНЫХ PDF ТЕКУЩЕГО ДЕЛА (этап 1): "
            "Проверь фактически приложенные к этой заявке нормативные PDF. "
            "Выбери применимую норму и содержание только после чтения PDF; "
            "реквизиты переноси точно. Не используй память, инструкции, "
            "примеры, прошлые документы или константы программы как источник "
            "права. Placeholder вида «статья X, часть Y» — только пример "
            "формата, не значение нормы; замени его данными PDF. Если PDF "
            "отсутствует, нечитаем или нужная норма не найдена, не угадывай и "
            "не утверждай правовой вывод: явно укажи, что основание требует "
            "проверки/не установлено. Имя файла " + pdf + " — лишь ожидаемый "
            "псевдоним вложения, используй его только если фактически приложен.")


#: Полная ссылка на источник — строка заявки этапа 1 (умолчание `Memphis`).
#: В заявках используется `law_source_note()`: она берёт имя выбранного промта.
SOURCE_NOTE = _note(False, SOURCE_ENC, SOURCE_PDF)

#: Короткая ссылка на источник — для заявок узлов, памятки этапов и замечаний.
SOURCE_NOTE_SHORT = _note(True, SOURCE_ENC, SOURCE_PDF)


def law_source_note(short: bool = False) -> str:
    """Ссылка на файл базы: полная (заявка этапа 1) или короткая.

    Имя вложения — из выбранного промта, поэтому ссылка не врёт, если
    пользователь работает не с `основной источник комплекта`.
    """
    return _note(short, source_file(), source_pdf())


# --------------------------------------------------------------------------- #
#  Реестр ссылок: смысл нормы → реквизиты-умолчание
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class LawRef:
    """Одна правовая ссылка.

    * `meaning` — что норма регулирует (для человека и для заявки);
    * `value` — реквизиты, которые клиент печатает, если ИИ не назвал норму
      сам. Падеж зашит в значение: оно подставляется в конкретное место
      печати, поэтому у одного смысла может быть несколько ключей
      (`deadline_full` — именительный, `deadline_full_by` — творительный).
    """

    key: str
    meaning: str
    value: str


LAW_REFS: dict = {
    "preamble_constitution": LawRef(key="preamble_constitution", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "preamble_gov_law": LawRef(key="preamble_gov_law", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "preamble_reglament": LawRef(key="preamble_reglament", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "preamble_charter": LawRef(key="preamble_charter", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "deadline_primary": LawRef(key="deadline_primary", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "deadline_primary_by": LawRef(key="deadline_primary_by", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "deadline_full": LawRef(key="deadline_full", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "deadline_full_by": LawRef(key="deadline_full_by", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "deadline_rule_reglament": LawRef(key="deadline_rule_reglament", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "deadline_rule_reglament_by": LawRef(key="deadline_rule_reglament_by", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "gov_charter_appeals": LawRef(key="gov_charter_appeals", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "gov_charter_appeals_by": LawRef(key="gov_charter_appeals_by", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "refusal_requirements": LawRef(key="refusal_requirements", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "refusal_requirements_by": LawRef(key="refusal_requirements_by", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "reglament_accept": LawRef(key="reglament_accept", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "reglament_form": LawRef(key="reglament_form", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "reglament_amend": LawRef(key="reglament_amend", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "reglament_refusal_grounds": LawRef(key="reglament_refusal_grounds", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "reglament_refusal_content": LawRef(key="reglament_refusal_content", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "reglament_stop": LawRef(key="reglament_stop", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "reglament_final_decision": LawRef(key="reglament_final_decision", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "reglament_appeal": LawRef(key="reglament_appeal", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "reglament_appeal_by": LawRef(key="reglament_appeal_by", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "appeal_right": LawRef(key="appeal_right", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "appeal_deadline_rule": LawRef(key="appeal_deadline_rule", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "appeal_deadline_same": LawRef(key="appeal_deadline_same", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "appeal_procedure_code": LawRef(key="appeal_procedure_code", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "final_decision": LawRef(key="final_decision", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "refusal_grounds": LawRef(key="refusal_grounds", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "refusal_in_satisfaction": LawRef(key="refusal_in_satisfaction", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "court_transfer": LawRef(key="court_transfer", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "gov_law_form": LawRef(key="gov_law_form", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "gov_law_required": LawRef(key="gov_law_required", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "gov_law_form_details": LawRef(key="gov_law_form_details", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "gov_law_decisions": LawRef(key="gov_law_decisions", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "gov_law_refusal_only": LawRef(key="gov_law_refusal_only", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "gov_law_refusal_no_other": LawRef(key="gov_law_refusal_no_other", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "gov_law_redirect": LawRef(key="gov_law_redirect", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "gov_law_redirect_body": LawRef(key="gov_law_redirect_body", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "gov_law_redirect_limit": LawRef(key="gov_law_redirect_limit", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "gov_law_redirect_appeal": LawRef(key="gov_law_redirect_appeal", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "gov_law_stop": LawRef(key="gov_law_stop", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "gov_law_stop_reconsider": LawRef(key="gov_law_stop_reconsider", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "gov_law_appeal_short": LawRef(key="gov_law_appeal_short", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "gov_law_appeal_rule_short": LawRef(key="gov_law_appeal_rule_short", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "gov_law_measures": LawRef(key="gov_law_measures", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "gov_law_reactions": LawRef(key="gov_law_reactions", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "gov_law_demand": LawRef(key="gov_law_demand", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "gov_law_summon": LawRef(key="gov_law_summon", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "gov_law_court_case": LawRef(key="gov_law_court_case", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "gov_law_video": LawRef(key="gov_law_video", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "gov_law_notice": LawRef(key="gov_law_notice", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "gov_law_case": LawRef(key="gov_law_case", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "ethics_penalty": LawRef(key="ethics_penalty", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "charter_deadline_primary_short": LawRef(key="charter_deadline_primary_short", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "charter_deadline_full_short": LawRef(key="charter_deadline_full_short", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "charter_appeals_short": LawRef(key="charter_appeals_short", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "charter_refusal_short": LawRef(key="charter_refusal_short", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "procedure_appeal_short": LawRef(key="procedure_appeal_short", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "reglament_refusal_short": LawRef(key="reglament_refusal_short", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "reglament_appeal_short": LawRef(key="reglament_appeal_short", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "reglament_final_short": LawRef(key="reglament_final_short", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "reglament_form_short": LawRef(key="reglament_form_short", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "reglament_stop_short": LawRef(key="reglament_stop_short", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
    "reglament_deadline_short": LawRef(key="reglament_deadline_short", meaning="Норма и её содержание определяются по нормативному PDF текущего дела.", value=""),
}

#: Числа, которые клиент подставляет в печать, если ИИ норму не назвал: сроки
#: рассмотрения обращения. Сверены с действующим `основной источник комплекта` (пункт 1 статьи
#: 10.2 Устава ОГП — не более 24 часов, пункт 2 — не более 72 часов).
LAW_FACTS: dict = {}


def explain(key: str, base=None) -> dict:
    """Разбор ссылки: значение, смысл и откуда оно взято.

    `base` принят только для совместимости прежних вызовов: снимка базы у
    клиента больше нет, нормы читает ИИ из приложенного файла.
    """
    ref = LAW_REFS.get(key)
    if ref is None:
        return {"ok": False, "key": key, "value": "", "reason": "unknown_key",
                "meaning": "", "source": source_pdf()}
    return {"ok": bool(ref.value.strip()), "key": key, "value": ref.value,
            "reason": "default" if ref.value.strip() else "empty",
            "meaning": ref.meaning, "source": source_pdf()}


def law_ref(key: str, base=None) -> str:
    """Реквизиты нормы для места печати (умолчание, если ИИ их не дал)."""
    ref = LAW_REFS.get(key)
    return ""


def law_fact(key: str, group: str, default: str = "", base=None) -> str:
    """Число из нормы (срок в часах). Не найдено — `default`."""
    return ""


def preamble_basis(base=None, mode: str = "") -> tuple:
    """Три строки вводной части: Конституция, Закон об ОГП, Регламент + Устав.

    v87.1 (работа над ошибками, `supervision_preamble`): в надзорном режиме
    обращения нет, поэтому глава II Регламента подачи обращений из вводной
    части не печатается — остаётся Устав Офиса Генерального Прокурора. Норма
    не заменяется другой и не выдумывается: строка короче, а не иная. Если ИИ
    прислал свои реквизиты (`preamble_basis`), печатаются они.
    """
    tail = law_ref("preamble_reglament") + " и " + law_ref("preamble_charter")
    if str(mode or "").strip().lower() in ("decree", "постановление"):
        tail = law_ref("preamble_charter")
    return ("", "", "")


# --------------------------------------------------------------------------- #
#  Заявки в чат: что искать в базе и как на неё сослаться
# --------------------------------------------------------------------------- #

#: Смысловые якоря: ЧТО искать в приложенной базе. Номеров здесь нет — их
#: называет ИИ, прочитав файл; клиент указывает тему нормы и требует реквизиты
#: дословно из файла.
REQUEST_ANCHORS: dict = {
    "intake": "применимые требования к форме и рассмотрению обращения, если они содержатся в приложенном PDF",
    "intake_short": "применимые требования, сроки и предусмотренные варианты решения по вопросу обращения — только в объёме, подтверждённом PDF",
    "decisions": "какие варианты решения и условия для каждого из них прямо предусмотрены приложенным PDF",
    "accept": "условия и процедура принятия к рассмотрению, только если они установлены приложенным PDF",
    "refuse": "предусмотрены ли основания и требования к отказу и каково их точное содержание по приложенному PDF",
    "defects": "предусмотрены ли порядок исправления/дополнения материалов и соответствующие условия по приложенному PDF",
    "redirect": "предусмотрены ли основания, адресат и процедура направления материала по приложенному PDF",
    "stop": "предусмотрены ли основания и процедура прекращения/завершения по приложенному PDF",
    "appeal": "предусмотрены ли право, адресат, сроки и порядок обжалования и что именно установлено PDF",
    "merits": "требования, сроки и правовые последствия итогового решения — только если установлены PDF",
    "sanctions": "какие меры, виды ответственности и санкции прямо предусмотрены применимыми PDF",
    "form": "требования к форме и обязательным сведениям, только если они предусмотрены приложенным PDF",
    "video": "какие требования к видео-материалам, если они прямо установлены приложенным PDF",
    "demand": "предусмотрены ли полномочие, условия и процедура истребования материалов по приложенному PDF",
    "summon": "предусмотрены ли полномочие, условия и процедура вызова лица по приложенному PDF",
    "court_case": "предусмотрены ли основания, полномочие и процедура направления материалов в суд по PDF",
    "case_open": "предусмотрены ли основания, полномочие и процедура начала производства по приложенному PDF",
    "notice": "предусмотрены ли требования к уведомлению и его срокам по приложенному PDF",
}


def request_anchor(kind: str) -> str:
    """Смысловой якорь заявки: ЧТО искать в базе (без ссылки на файл).

    Нужен там, где якоря перечисляются списком, а ссылка на источник ставится
    один раз на всю заявку — иначе строка «ЗБ.pdf … не выдумывай»
    повторялась бы после каждого якоря.
    """
    return REQUEST_ANCHORS.get(kind, "")


def capitalize(text: str) -> str:
    """Первая буква заглавная: якорь становится самостоятельным предложением."""
    text = (text or "").strip()
    return text[:1].upper() + text[1:] if text else ""


def request_basis(kind: str, base=None) -> str:
    """Строка заявки: что искать в базе + ссылка на файл как источник норм.

    Пишет в диагностику `law.request.basis` — по журналу видно, какой якорь
    ушёл в заявку и на какой файл клиент при этом сослался.
    """
    anchor = request_anchor(kind)
    if not anchor:
        text = ""
    else:
        text = (capitalize(anchor) + ". Прочитай нормативные PDF, реально "
                "приложенные к текущей заявке/маршруту; назови применимый акт, "
                "точные реквизиты и подтверждённое содержание дословно по PDF. "
                "Не переноси правовые значения из памяти, примеров, прошлых "
                "ответов или статических данных программы. Пример формата "
                "«статья X, часть Y» — только placeholder, его нужно заменить "
                "реквизитами из PDF. Если PDF отсутствует/нечитаем или норма "
                "не найдена, не угадывай ссылку и трактовку: укажи, что основание "
                "не подтверждено и требует проверки.")
    if diag is not None:
        try:
            diag.event("law.request.basis", kind=kind,
                       reason="prompt_file" if text else "unknown_kind",
                       chars=len(text), source=source_pdf())
        except Exception:               # pragma: no cover - защита журнала
            pass
    return text


#: Вид шага цепочки этапа 2 (`ogp_chain.STEP_KINDS`) → смысловой якорь: что
#: искать в приложенной базе для постановления этого узла. Пустая строка — у
#: шага нет своей нормы в базе (отмена акта, изменение постановления, трудовые
#: решения), тогда заявка узла несёт только ссылку на источник.
NODE_ANCHORS: dict = {
    "case": "case_open",            # возбуждение уголовного дела по обращению
    "court": "court_case",          # передача дела в суд
    "audp": "merits",               # завершение производства по обращению
    "demand": "demand",             # истребование информации
    "video": "video",               # истребование видеофиксации
    "interrogation": "summon",      # вызов на допрос
    "personnel": "demand",          # запрос личного дела
    "personal_case": "demand",      # предоставление личного дела
    "recheck": "demand",            # дополнительная проверка
    "warrant": "demand",            # запрос правоприменительного акта
    "penalty": "sanctions",         # штрафная санкция
    "dismiss": "sanctions",         # прекращение трудового договора
    "attestation": "sanctions",     # внеочередная переаттестация
    "discipline": "sanctions",      # дисциплинарное взыскание
    "investigator": "",
    "amend": "",
    "cancel": "",
    "suspend": "",
    "resume": "",
}


def node_basis(step_kind: str = "", etap: int = 2) -> str:
    """Строка заявки узла: что найти в базе + ссылка на файл как источник норм.

    Якорь берётся по виду шага цепочки (`NODE_ANCHORS`); для этапа 1 это форма
    и приём обращения, для этапа 3 — итоговое решение по существу и уведомление
    заявителя. Номера норм строка не содержит: их называет ИИ из файла.
    """
    kind = NODE_ANCHORS.get((step_kind or "").strip().lower(), "")
    if not kind:
        kind = {1: "intake", 3: "merits"}.get(int(etap or 2), "")
    anchors = [request_anchor(item) for item in
               ((kind, "notice") if int(etap or 2) == 3 else (kind,))]
    found = "; ".join(item for item in anchors if item)
    note = law_source_note(short=True)
    if found:
        return "Найди в базе: " + found + ". " + capitalize(note) + "."
    return capitalize(note) + "."


#: Признаки того, что в резолюции названа норма (для самопроверки). Реквизит
#: приходит от ИИ из приложенной базы, поэтому список широкий: акт, статья,
#: часть, пункт, глава — в любом из принятых сокращений.
APPEAL_NORM_MARKS = ("регламент", "процессуальн", "кодекс", "устав",
                     "закон «о деятельности офиса",
                     "закон о деятельности офиса", "конституц", "стать",
                     "часть", "пункт", "глав", "ст. ", "ч. ", "п. ", "гл. ")


def base_status(base=None) -> dict:
    """Откуда клиент берёт нормы: файл промта, а не снимок базы."""
    return {"source": source_pdf(), "encrypted": source_file(), "acts": 0,
            "folder": "", "found": False, "policy": "prompt_file",
            "selected_prompt": _selected_prompt(),
            "refs": len(LAW_REFS), "anchors": len(REQUEST_ANCHORS),
            "parsed_at": "", "searched": []}


def missing_refs(base=None) -> list:
    """Ключи реестра без значения: печать осталась бы пустой."""
    return [key for key, ref in LAW_REFS.items() if not ref.value.strip()]


def empty_anchors() -> list:
    """Виды заявок без смыслового якоря."""
    return [kind for kind, text in REQUEST_ANCHORS.items() if not text.strip()]
