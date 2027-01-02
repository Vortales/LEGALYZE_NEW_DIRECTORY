"""gov_modes.py — два режима окна прокурора: «Обращение» и «Постановление» (v80).

Пункт 4 обратной связи по выгрузке «Постановление_80.7z»
(«Обратная связь.docx»): в разделе Government теперь ДВА документа
прокурора.

1. **«Постановление по обращению**» (до v89 — «Рассмотреть Обращение», до v80
   — «Постановление Прокурора»):
   обращение подаёт сотрудник, прокурор проходит три этапа (решение по
   обращению → цепочка постановлений по существу → итог) и формирует
   «Дело». Функционал тот же, изменилось только название документа.
2. **«Постановление по ситуации»** (до v89 — «Постановление Прокурора»,
   пункт 4.1 обратной связи v80) — прокурор сам описывает ситуацию:
   прокурор САМ описывает ситуацию (обращения нет), сам выносит
   постановления и сам образует «Дело». Пример пользователя —
   `DJA-261126-TI-02`: прокурор присутствовал на задержании и вынес
   постановление, образовав дело.

Различия режимов собраны здесь, в данных без Qt, чтобы их проверяли тесты
без запуска интерфейса:

* названия вкладок, кнопок, полей и заголовков окон;
* состав этапов: в режиме постановления НЕТ этапа «Решение по обращению»
  и НЕТ этапа «Итог по обращению» — вся ситуация реализуется в цепочке
  постановлений по существу;
* нумерация этапов: цепочка по существу показывается как «Этап 1»
  (решение пользователя — сдвинуть последующие этапы на единицу вниз,
  название этапа не менять);
* свои папки и свой счётчик номеров: обращения и постановления прокурора
  не пересекаются («создать необходимые файлы для заявок»).

Названия вкладок «Цепочка этапов» и «История» в обоих режимах одинаковы —
пользователь просил их не менять.
"""

from __future__ import annotations

import re   # v87 (`title_without_appeal`): чистилка формулировок надзорного режима

import workflow_core as _workflow_core

# --------------------------------------------------------------------------- #
#  Режимы
# --------------------------------------------------------------------------- #

#: Рассмотрение обращения сотрудника (прежнее «Постановление Прокурора»).
MODE_REVIEW = "review"
#: Постановление прокурора по надзорной деятельности (пункт 4.1).
MODE_DECREE = "decree"
MODE_IB_REVIEW = "ib_review"
MODE_IB_SITUATION = "ib_situation"
IB_MODES = (MODE_IB_REVIEW, MODE_IB_SITUATION)

#: Виды этапов дела (`gov_case.STAGE_META`), которые видит каждый режим.
#: В режиме постановления этап обращения (`intake`) и итог (`close`) убраны:
#: ситуация реализуется в цепочке постановлений по существу (`measure`).
STAGES_REVIEW: tuple = ("intake", "measure", "close")
STAGES_DECREE: tuple = ("measure",)

#: Заголовки этапов — ЕДИНЫЙ источник (v80).
#:
#: Раньше названия жили в двух местах и расходились: `ogp_chain.ETAP_TITLES`
#: («Этап 1. Судьба обращения», «Этап 2. Работа по существу») и подписи на
#: вкладке «Цепочка этапов» («Этап 1. Решение по обращению», «Этап 2. Цепочка
#: постановлений по существу»). Пользователь в обратной связи цитирует вариант
#: вкладки — он и взят за основной, а `ogp_chain.ETAP_TITLES` оставлен для
#: служебных нужд.
STAGE_TITLES_REVIEW: dict = {
    "intake": "Этап 1. Решение по обращению",
    "measure": "Этап 2. Цепочка постановлений по существу",
    "close": "Этап 3. Итог по обращению",
}
STAGE_TITLES_DECREE: dict = {
    # Сдвиг нумерации: этап обращения убран, поэтому цепочка постановлений
    # по существу — «Этап 1». Название этапа не изменилось.
    "measure": "Этап 1. Цепочка постановлений по существу",
}

#: Номер этапа для имён файлов и папок (`gov_case.stage_stem`,
#: `doc_layout.stage_dir_name`).
STAGE_NUMBERS_REVIEW: dict = {"intake": 1, "measure": 2, "close": 3}
STAGE_NUMBERS_DECREE: dict = {"measure": 1}

PROFILES: dict = {
    MODE_REVIEW: {
        "key": MODE_REVIEW,
        #: Заголовок окна формы.
        # v89 (решение пользователя `mode_names`): имя функции говорит, ПО
        # ЧЕМУ выносится постановление, — по обращению. Прежнее «Рассмотреть
        # Обращение» было глаголом среди существительных каталога и спорило с
        # «Обращение в ОГП» (там обращение составляют, здесь — рассматривают).
        "window_title": "Документы — Делопроизводство по обращению",
        #: Название документа в окне «Документы».
        "document_label": "Делопроизводство по обращению",
        #: Как зовётся дело: «Обращение №1».
        "case_word": "Обращение",
        "case_word_plural": "Обращения",
        "case_word_accusative": "обращение",
        "case_word_genitive": "обращения",
        #: Кнопка нового дела в стартовом списке.
        "new_case_button": "Новое обращение",
        #: Стартовый список дел.
        "cases_window_title": "Обращения",
        #: Вкладка с текстом обращения (названия «Цепочка этапов» и
        #: «История» не меняются — просьба пользователя).
        "tab_case": "Обращение",
        "case_field_label": "Обращение №",
        #: Подпись большого поля ввода.
        "situation_label": "Обращение (вставить целиком)",
        "situation_placeholder": "Вставьте текст обращения целиком",
        #: Заголовок окна документа этапа: «Обращение №1» (v84,
        #: `case_title` = drop_prefix_both — общего слова «Постановление»
        #: перед ссылкой на дело больше нет).
        "document_window": "{case_ref}",
        #: Подпись дела на вкладке и в списках.
        "case_caption": "{case_word} №{number}",
        #: Папки и счётчик номеров.
        "cases_dir": "cases",
        #: v84 (пункт 1 «Обратная свзяь.docx», решение `single_wrapper`):
        #: папка-обёртка ОДНА на все дела — «Обращение», а дело различает
        #: подпапка общего номера («Обращение/0001», «Обращение/0002»).
        #: Замечание пользователя: «идёт нумерация „Постановление FIB №1“,
        #: „Постановление FIB №1“ и в ней ещё нумерация „FIB-ID-1“,
        #: „FIB-ID-2“, зачем это, нужно сделать единую „Постановление FIB“ и
        #: в ней уже „FIB-ID-1“, „FIB-ID-2“ и так аналогично ко всем папкам».
        "folder_name": "Делопроизводство по обращению ОГП",
        #: Прежнее имя папки дела — «Обращение №1». Оно осталось только для
        #: обхода материала прежних выпусков (решение `old_folders` = leave:
        #: ничего не переносим и не переименовываем).
        "folder_prefix": "Обращение №",
        #: Этапы режима.
        "stages": STAGES_REVIEW,
        "stage_titles": STAGE_TITLES_REVIEW,
        "stage_numbers": STAGE_NUMBERS_REVIEW,
        #: Подсказка пустого стартового списка.
        "empty_note": ("Обращений пока нет. Нажмите «Новое обращение»: "
                       "вставьте текст обращения и пройдите цепочку шагов."),
        #: v89 (`window_names`): фразы списка дел берутся из профиля, потому
        #: что слово дела в режимах разного рода — «обращение» (средний) и
        #: «ситуация» (женский).
        "case_delete_note": "Удалить выбранное обращение из списка дел",
        "case_closed_note": ("Обращение уже закрыто как отработанное "
                             "{closed_at}"),
        "intake_action_label": "Вернуться на шаг 1",
        "intake_action_tooltip": "Повторно проверить обращение и вернуться к первому шагу.",
        "recheck_action_label": "Проверить ещё раз",
        "recheck_action_tooltip": "Повторно отправить ИИ проверку обращения.",
        "manual_accept_available": True,
    },
    MODE_DECREE: {
        "key": MODE_DECREE,
        # v89 (решение пользователя `mode_names`): имя функции говорит, ПО
        # ЧЕМУ выносится постановление, — по ситуации, которую прокурор
        # описал сам. Прежнее «Постановление Прокурора» не отличало режим:
        # постановления прокурора выносит и «Постановление по обращению».
        # Слово «надзор» в имя не вошло по замечанию пользователя: сотрудник
        # ОГП или ГП действует в рамках своих полномочий и не обязательно
        # только ведёт надзор (решение v88 `ai_names_first_step_decree`).
        "window_title": "Документы — Делопроизводство по ситуации",
        "document_label": "Делопроизводство по ситуации",
        #: v89 (решение пользователя `window_names`): дело режима — ситуация,
        #: которую прокурор описал сам: «Ситуация №1». Прежнее «Постановление
        #: №1» спорило с постановлениями шагов («0001-1», «0001-2» …) — два
        #: разных смысла одного слова рядом.
        "case_word": "Ситуация",
        "case_word_plural": "Ситуации",
        "case_word_accusative": "ситуацию",
        "case_word_genitive": "ситуации",
        "new_case_button": "Новая ситуация",
        "cases_window_title": "Ситуации",
        #: Начальная вкладка — «Ситуация»: в ней описание ситуации, а не
        #: постановление (v89, `window_names`).
        "tab_case": "Ситуация",
        "case_field_label": "Ситуация №",
        #: Вместо «Обращение (вставить целиком)» — описание ситуации.
        "situation_label": "Описание ситуации (вставить целиком)",
        "situation_placeholder": ("Опишите ситуацию, которую прокурор "
                                  "установил сам: место, время, участники, "
                                  "что произошло и чем подтверждается"),
        #: Вкладка документа — «Постановление №1» (v84: ссылка на дело,
        #: собранная `case_ref`, — без удвоения слова «Постановление»).
        "document_window": "{case_ref}",
        "case_caption": "{case_word} №{number}",
        #: Свои папки и свой счётчик: номера постановлений прокурора не
        #: пересекаются с номерами обращений.
        "cases_dir": "cases_decree",
        #: Папка новых дел совпадает с пунктом меню; существующие папки
        #: остаются на прежнем месте, без переноса или переименования.
        "folder_name": "Делопроизводство по ситуации ОГП",
        #: Прежнее имя — «Постановление прокурора №1»: только для обхода
        #: материала прежних выпусков (`old_folders` = leave).
        "folder_prefix": "Постановление прокурора №",
        "stages": STAGES_DECREE,
        "stage_titles": STAGE_TITLES_DECREE,
        "stage_numbers": STAGE_NUMBERS_DECREE,
        "empty_note": ("Ситуаций пока нет. Нажмите «Новая ситуация»: опишите "
                       "ситуацию, которую прокурор установил сам, и пройдите "
                       "цепочку шагов — постановления по существу и итоговое "
                       "«Дело»."),
        #: v89 (`window_names`): фраза согласована с родом слова дела.
        "case_delete_note": "Удалить выбранную ситуацию из списка дел",
        "case_closed_note": ("Ситуация уже закрыта как отработанная "
                             "{closed_at}"),
        "intake_action_label": "Проверить полноту ситуации",
        "intake_action_tooltip": "Повторно проверить описание ситуации и её полноту.",
        "recheck_action_label": "Повторить проверку ситуации",
        "recheck_action_tooltip": "Повторно отправить ИИ описание ситуации на проверку.",
        "manual_accept_available": False,
    },
}

# IB uses the Government workflow/case model, but has its own state/numbering.
# Pending OGP referrals produce a standalone petition, not a decree; later
# post-transfer IB work still uses the ordinary decree chain.
_IB_REVIEW_PROFILE = dict(PROFILES[MODE_REVIEW])
_IB_REVIEW_PROFILE.update({
    "key": MODE_IB_REVIEW,
    "window_title": "Документы — FIB — Делопроизводство по обращению",
    "document_label": "Делопроизводство по обращению",
    "case_word": "Обращение IB",
    "case_word_plural": "Обращения IB",
    "case_word_accusative": "обращение IB",
    "case_word_genitive": "обращения IB",
    "new_case_button": "Новое обращение IB",
    "cases_window_title": "Обращения IB",
    "tab_case": "Обращение",
    "case_field_label": "Обращение IB №",
    "situation_placeholder": ("Вставьте полный исходный текст обращения, "
                               "поступившего для рассмотрения в Intelligence Branch"),
    "folder_name": "Ходатайства в ОГП по обращениям IB",
    "folder_prefix": "Обращение IB №",
    "cases_dir": "cases_ib_review",
    "empty_note": ("Обращений IB пока нет. Вставьте полное обращение, "
                   "проверьте форму и компетенцию IB и пройдите цепочку шагов."),
    "intake_action_label": "Повторить оценку IB",
    "intake_action_tooltip": ("Повторно проверить регламент и компетенцию IB, "
                               "затем уточнить отдельный статус передачи ОГП."),
    "recheck_action_label": "Проверить IB ещё раз",
    "recheck_action_tooltip": ("Повторить предварительную проверку IB. Это не "
                                "означает, что ОГП передало материал или IB "
                                "принял его к производству."),
    "manual_accept_available": False,
})
PROFILES[MODE_IB_REVIEW] = _IB_REVIEW_PROFILE

_IB_SITUATION_PROFILE = dict(PROFILES[MODE_DECREE])
_IB_SITUATION_PROFILE.update({
    "key": MODE_IB_SITUATION,
    "window_title": "Документы — FIB — Делопроизводство по ситуации IB",
    "document_label": "Делопроизводство по ситуации IB",
    "case_word": "Ситуация IB",
    "case_word_plural": "Ситуации IB",
    "case_word_accusative": "ситуацию IB",
    "case_word_genitive": "ситуации IB",
    "new_case_button": "Новая ситуация IB",
    "cases_window_title": "Ситуации IB",
    "tab_case": "Ситуация",
    "case_field_label": "Ситуация IB №",
    "folder_name": "Делопроизводство по ситуации IB",
    "folder_prefix": "Ситуация IB №",
    "cases_dir": "cases_ib_situation",
    "situation_placeholder": ("Опишите ситуацию, самостоятельно выявленную "
                               "сотрудником Intelligence Branch (IB): место, "
                               "время, участники, событие и подтверждающие сведения"),
    "empty_note": ("Ситуаций IB пока нет. Опишите сведения, выявленные "
                   "самостоятельно, и пройдите цепочку шагов."),
    "intake_action_label": "Проверить полноту ситуации IB",
    "intake_action_tooltip": "Проверить сведения самостоятельно выявленной ситуации IB.",
    "recheck_action_label": "Повторить проверку ситуации IB",
    "recheck_action_tooltip": "Повторно оценить полноту описания ситуации IB.",
    "manual_accept_available": False,
})
PROFILES[MODE_IB_SITUATION] = _IB_SITUATION_PROFILE

# Register mode metadata in the neutral core while preserving each legacy
# profile dictionary as the source of department-specific interface/business
# wording. Storage folders, stage layouts, instructions, and art families remain
# explicitly separated by profile.
_workflow_core.register_profiles(
    PROFILES,
    ib_modes=IB_MODES,
    situation_modes=(MODE_DECREE, MODE_IB_SITUATION),
)


#: Режим по умолчанию — прежний (рассмотрение обращения).
DEFAULT_MODE = MODE_REVIEW


#: v87 (`title_without_appeal`, решение пользователя: «„Постановление
#: Прокурора“ это не обращение»): ИИ называет шаги цепочки именами режима
#: рассмотрения («О возбуждении уголовного дела по обращению», «О принятии
#: обращения к собственному производству»), и они уезжают в заголовки PNG и
#: в заявки надзорного режима (выгрузка 86: «0001-2 — Этап 1.1 — стр. 1.png»).
#: Замены только формулировок: смысл и порядок шагов не меняются.
DECREE_TITLE_SWAPS = (
    ("по обращению", ""),
    ("обращения к собственному производству",
     "дела к собственному производству"),
    ("производства по обращению", "производства по делу"),
    ("обращение гражданина", "материалы надзорной деятельности"),
    ("обращения", "дела"),
    ("обращение", "дело"),
)


#: v87.1 (работа над ошибками, дефект 13 `mode_split_requests`): смысловые
#: якоря базы (`law_refs.REQUEST_ANCHORS`) написаны языком рассмотрения
#: обращения и называют «заявителя». В надзорном режиме заявителя нет — есть
#: лицо, в отношении которого ведётся надзорная деятельность, а реквизиты и
#: нормы называет ИИ из приложенного файла базы. Поэтому якорь становится
#: КОРОЧЕ, а не иным: клиент не выдумывает норму и не подменяет её текст
#: (тот же принцип, что и во вводной части — АУДИТ §25.3).
DECREE_ANCHOR_SWAPS = (
    ("обязательные сведения заявителя", "обязательные сведения по делу"),
    ("сведения, которые указывает заявитель", "сведения по делу"),
    ("уведомление заявителя", "уведомление"),
)


def shown_round_label(label, mode: str = "") -> str:
    """Метка раунда уточнения в нумерации окна: «2.1-2» → «1.1-2» (v87.1).

    Хранение не меняется: внутри дела раунд по-прежнему привязан к служебному
    узлу «2.1» (`ogp_chain.clarify_round_label`). Общая функция нужна потому,
    что метку печатают пять мест — подпись кнопки, имя файла заявки, заголовок
    заявки уточнения, раздел «УТОЧНЕНИЯ …» заявок и памяти дела, служебные
    строки ответов прокурора и строки ссылок заявки итогового «Дела». До v87.1
    каждое место считало метку само: заголовок заявки говорил «раунд 1.1-2», а
    раздел «УТОЧНЕНИЯ ПОДЭТАПА 1.1» той же заявки — «раунд 1 · 2.1-2».
    """
    text = str(label or "")
    if not is_decree(mode) or "-" not in text:
        return text
    node, _, tail = text.partition("-")
    return f"{node_display(mode, node)}-{tail}"


def decree_swap_text(value) -> str:
    """Замены «обращение → дело» без обрезки краёв строки (v87).

    v87.1 (работа над ошибками, дефект 13 `mode_split_requests`): к заменам
    названия добавлены замены смысловых якорей базы — «заявитель» в надзорном
    режиме не появляется (см. `DECREE_ANCHOR_SWAPS`).
    """
    out = str(value or "")
    for old, new in DECREE_TITLE_SWAPS + DECREE_ANCHOR_SWAPS:
        out = re.sub(re.escape(old), new, out, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", out)


#: v91 (выгрузка «Постановление_91.7z», дефект шага 3): запасной заголовок
#: итогового постановления надзорного режима. Название такого постановления
#: выбирает ИИ («Вид завершения выбери сам по смыслу дела и всех пройденных
#: шагов цепочки»), а канон `GOV_FINAL_TYPES` описывает решения по обращению:
#: без запасного заголовка пустой или служебный вид решения печатался как
#: «О возбуждении уголовного дела» — так постановление 0001-3 о завершении
#: расследования вышло с чужим названием.
DECREE_FINAL_TITLE = "Итоговое решение по существу дела"


def clean_document_title(value) -> str:
    """Название темы документа без повторного «Постановление о/об …».

    В бланке уже есть отдельная шапка «ПОСТАНОВЛЕНИЕ № …». Поэтому
    тематическая строка должна начинаться с «О …» / «Об …», а не повторять
    вид документа. Остальные названия (например, «Постановление по ситуации»)
    этой нормализацией не затрагиваются.
    """
    out = re.sub(r"\s+", " ", str(value or "")).strip()
    removed_prefix = bool(re.match(r"^Постановление\s+(?=о\b|об\b)", out,
                                   flags=re.IGNORECASE))
    out = re.sub(r"^Постановление\s+(?=о\b|об\b)", "", out,
                 flags=re.IGNORECASE)
    out = out.strip(" .,;")
    if removed_prefix and out:
        out = out[0].upper() + out[1:]
    return out


def decree_clean_title(value) -> str:
    """Название шага/вида решения надзорного режима без «обращения» и дубля."""
    out = clean_document_title(value)
    if not out:
        return ""
    return clean_document_title(decree_swap_text(out)).strip(" .,;")


def normalize(mode: str) -> str:
    """Привести режим к известному: пустое/незнакомое → `review`."""
    return _workflow_core.normalize_mode(mode, DEFAULT_MODE)


def profile(mode) -> dict:
    """Профиль режима: формулировки, состав этапов, папки."""
    return PROFILES[normalize(mode)]


def is_decree(mode) -> bool:
    """Режим без входящего обращения: Government-decree или IB-ситуация."""
    return normalize(mode) in (MODE_DECREE, MODE_IB_SITUATION)


def is_ib(mode) -> bool:
    """Определяет домен IB через нейтральный реестр; бизнес-правила не смешивает."""
    return _workflow_core.is_ib_mode(normalize(mode))


def is_ib_appeal(mode) -> bool:
    return normalize(mode) == MODE_IB_REVIEW


def operator_role(mode, form: str = "nominative") -> str:
    """Пользовательский субъект дела в нужном падеже.

    IB-заявки и подписи относятся к сотруднику IB, а не к прокурору; в обоих
    Government-режимах сохраняется прежняя роль прокурора.
    """
    if is_ib(mode):
        forms = {
            "label": "Сотрудник IB",
            "nominative": "сотрудник IB",
            "genitive": "сотрудника IB",
            "dative": "сотруднику IB",
            "accusative": "сотрудника IB",
            "instrumental": "сотрудником IB",
        }
    else:
        forms = {
            "label": "Прокурор",
            "nominative": "прокурор",
            "genitive": "прокурора",
            "dative": "прокурору",
            "accusative": "прокурора",
            "instrumental": "прокурором",
        }
    return forms.get(str(form or "nominative"), forms["nominative"])


def gap_unparsed_reason(mode) -> str:
    """Статус разбора первичного ответа по ситуации в терминах режима."""
    actor = operator_role(mode, "dative")
    if is_ib(mode):
        return (f"в ответе нет ни блока вопросов {actor}, ни распознаваемых "
                "вариантов цепочки шагов")
    return (f"в ответе нет ни блока вопросов {actor}, ни вариантов "
            "цепочки постановлений")


def text(mode, key: str, default: str = "") -> str:
    """Строка профиля по ключу."""
    return str(profile(mode).get(key, default))


def stages_of(mode) -> tuple:
    """Виды этапов, которые видит режим."""
    return tuple(profile(mode)["stages"])


def stage_visible(mode, kind: str) -> bool:
    """Показывать ли блок этапа на вкладке «Цепочка этапов»."""
    return str(kind) in stages_of(mode)


def stage_title(mode, kind: str) -> str:
    """Заголовок этапа: «Этап 1. Цепочка постановлений по существу»."""
    titles = profile(mode)["stage_titles"]
    return str(titles.get(str(kind), ""))


def stage_number(mode, kind: str) -> int:
    """Номер этапа для подписей, имён файлов и папок (0 — этапа нет)."""
    numbers = profile(mode)["stage_numbers"]
    return int(numbers.get(str(kind), 0))


def node_display(mode, node) -> str:
    """Узел цепочки так, как его видит пользователь.

    Внутри дела подэтапы цепочки по существу хранятся как «2.1», «2.2» —
    это место этапа в цепочке обращения (v62). В режиме постановления
    этапа обращения нет, поэтому тот же узел показывается как «1.1», «1.2»
    (сдвиг нумерации по пункту 4.1 обратной связи). Хранение не меняется:
    старые дела читаются как прежде.
    """
    key = str(node or "").strip()
    if not is_decree(mode) or not key:
        return key
    if key.startswith("эт."):
        key = key[3:].strip()
    if key == "2":
        return "1"
    if key.startswith("2."):
        return "1." + key[2:]
    return key


def node_internal(mode, shown) -> str:
    """Обратный перевод: «1.1» в режиме постановления → узел дела «2.1»."""
    key = str(shown or "").strip()
    if not is_decree(mode) or not key:
        return key
    if key == "1":
        return "2"
    if key.startswith("1."):
        return "2." + key[2:]
    return key


def case_ref(mode, number) -> str:
    """Ссылка на дело в подписях: «Обращение №1» / «Ситуация №1».

    v89 (решение пользователя `window_names`): дело режима прокурора —
    описанная им ситуация. Прежнее «Постановление №1» спорило с
    постановлениями шагов («0001-2», «0001-3» …).
    """
    word = text(mode, "case_word")
    return f"{word} №{number}"


def document_window_title(mode, number, caption: str = "") -> str:
    """Заголовок окна документа этапа.

    v84 (`case_title` = drop_prefix_both): общего слова «Постановление» перед
    ссылкой на дело нет ни в одном режиме. Замечание пользователя: «почему окно
    по нажатие „новое обращение“ в „Постановление Прокурора“ называется
    „Постановление Постановление №1“». v89 (`window_names`): заголовки —
    «Обращение №1» и «Ситуация №1».
    """
    template = text(mode, "document_window")
    return template.format(case_ref=case_ref(mode, number), number=number,
                           caption=caption)


def case_caption(mode, number) -> str:
    """Подпись дела: «Обращение №1» / «Ситуация №1» (v89, `window_names`)."""
    template = text(mode, "case_caption")
    return template.format(case_word=text(mode, "case_word"), number=number)


def folder_name(mode) -> str:
    """Имя общей папки режима: «Обращение» / «Постановление прокурора».

    v84 (решение пользователя `single_wrapper`): обёртка одна на все дела,
    номер дела в её имя не входит — дела различает подпапка общего номера
    («0001», «0002»), а внутри неё папки цепочек и этапов.
    """
    return text(mode, "folder_name")


def folder_prefix(mode) -> str:
    """Префикс папки дела ПРЕЖНИХ выпусков: «Обращение №», «…прокурора №».

    v84: сам по себе не используется для записи — только чтобы найти материал
    старых дел (`legacy_case_dir`, `documents_on_disk`) и сообщить о нём
    событием `gov.case_legacy_folder`.
    """
    return text(mode, "folder_prefix")


def legacy_folder(mode, number) -> str:
    """Имя папки дела прежних выпусков: «Обращение №1» (v84)."""
    return f"{folder_prefix(mode)}{number}"


def cases_dir(mode) -> str:
    """Имя подпапки с делами режима — у обращений и постановлений свои."""
    return text(mode, "cases_dir")


def history_kind(mode) -> str:
    """Отдельный раздел истории/счётчика для каждого маршрута.

    Старый `history/gov` не приписывается Government review: прежние записи
    не имеют надёжного mode-поля и могут смешивать оба процесса ОГП.
    """
    normalized = normalize(mode)
    return f"gov_{normalized}"


def intake_answer_context(record, *, fallback_mode="", fallback_case="",
                          fallback_request="", fallback_appeal="") -> dict:
    """Resolve the originating intake, never the currently focused window.

    Only an active `kind=intake` pending-send record owns an incoming intake
    response. Older installations without the record fall back to the captured
    intake fields, not to a different mode's request data when fields exist.
    """
    row = record if isinstance(record, dict) and record.get("kind") == "intake" else {}
    mode = normalize(row.get("mode") or fallback_mode)
    case_number = str(row.get("case_number") or fallback_case or "")
    request_text = str(row.get("request_text") or fallback_request or "")
    appeal_text = str(row.get("appeal_text") or fallback_appeal or request_text)
    key = (str(row.get("created_at") or ""), mode, case_number,
           request_text, appeal_text)
    return {"mode": mode, "case_number": case_number,
            "request_text": request_text, "appeal_text": appeal_text,
            "key": key}
