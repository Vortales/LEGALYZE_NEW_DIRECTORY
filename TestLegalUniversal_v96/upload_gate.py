"""upload_gate.py — «можно ли отправлять запрос в чат ИИ» (v58).

Замечание пользователя по четырём дампам страницы ИИ
(`Загрузка.txt`, `После загрузки.txt`, `Ошибка загрузки.txt`, `Удалить.txt`):

    «Если при экспорте файлов в чат с ИИ один из них ещё не загрузился, то есть
    кнопка отправки недоступна, то ожидать кнопку отправки и только тогда,
    когда она сменит состояние на активное, то отправлять запрос… Если имеется
    хоть одна ошибка в экспортируемом файле, то удалить файл и заново его
    загрузить (логика автодогрузки при отсутствующих файлах уже имеется)».

Что показало сравнение дампов:

| Состояние | хост чипа | значок/текст | кнопка «Отправить» |
|---|---|---|---|
| идёт загрузка | `gcB4oc oacyne` | — | `IbS5tc wdK4Nc`, `tabindex="-1"` |
| готово | `gcB4oc` | — | без этих классов, `tabindex="0"` |
| ошибка | `gcB4oc bGkj2b` | `div.rUmyzd`, `div.oIIrVc` + «При загрузке произошла ошибка» | `IbS5tc wdK4Nc`, `tabindex="-1"` |
| наведение на удаление | `gcB4oc XYXmld` | — | — |

Крестик `div.zXgSbc` и `data-progressvalue="0"` есть во ВСЕХ состояниях —
поэтому старый признак «есть крестик → файл готов» мог подтвердить файл,
который вообще не загрузился.

Правила этого модуля (проверяются тестами):

1. ошибка важнее всего: пока в чате есть чип с ошибкой — отправлять нельзя;
2. ошибку считаем настоящей, только если она видна `ERROR_CONFIRM` раз подряд
   (защита от мигания индикатора);
3. иначе ждём активную кнопку «Отправить» не дольше `SEND_BUTTON_TIMEOUT`;
4. после `CHIP_ERROR_RETRIES` неудачных попыток на файл — перезагрузка браузера;
5. пустой чат (нет текста в поле ввода) — не повод ни ждать, ни перезагружать:
   ориентир только вложения;
6. запрос без вложений не отправляется никогда;
7. v77 (решение пользователя `all_layers`): имя чипа может прийти с подписью
   КНОПКИ УДАЛЕНИЯ — «Удалить Memphis.pdf» вместо «Memphis.pdf» (выгрузка
   «Постановление_77.7z», сессия `20261202-192626-14112-d0525c`, 19:30:03–
   19:30:22: все четыре чипа с префиксом, кнопка «Отправить» активна,
   `send_enabled=true`, а шлюз 20 секунд отвечал `incomplete` — заявка
   уточнения 2.1-2 не ушла, `fail_reason="button-timeout"`). Поэтому служебный
   префикс срезается (`clean_chip_name`), а обязательные файлы ищутся по
   подстроке (`missing_chips`) — так же, как это уже делает `_chat_has_file`
   в `main.py`.

Модуль не зависит от Qt и CDP: состояние ему подаётся словарями.
"""

from __future__ import annotations

import os
import threading
from pathlib import Path


class AttachmentAttemptLedger:
    """Не допускает повторный автоматический впрыск того же локального файла.

    Идентификатор включает путь, размер и время изменения: одинаковая заявка
    не отправляется бесконечно, но изменённая версия файла считается новой.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._attempted = set()

    @staticmethod
    def _key(path):
        value = Path(path)
        try:
            resolved = value.resolve(strict=False)
        except Exception:
            resolved = value.absolute()
        try:
            stat = resolved.stat()
            size, mtime_ns = int(stat.st_size), int(stat.st_mtime_ns)
        except OSError:
            size, mtime_ns = -1, -1
        return (os.path.normcase(str(resolved)), size, mtime_ns)

    def claim_paths(self, paths):
        """Забирает пути для одной попытки и возвращает только новые пути."""
        claimed = []
        with self._lock:
            for path in paths or []:
                if not path:
                    continue
                key = self._key(path)
                if key in self._attempted:
                    continue
                self._attempted.add(key)
                claimed.append(path)
        return claimed

    def reset(self, paths=None):
        """Сбрасывает весь цикл либо только явные пути при новой заявке."""
        with self._lock:
            if paths is None:
                self._attempted.clear()
                return
            wanted = {self._key(path)[0] for path in paths or [] if path}
            if wanted:
                self._attempted = {key for key in self._attempted
                                   if key[0] not in wanted}

    def has_attempted(self):
        with self._lock:
            return bool(self._attempted)


# --------------------------------------------------------------------------- #
#  Константы времени и порогов
# --------------------------------------------------------------------------- #
#: Сколько максимум ждём активную кнопку «Отправить» (решение пользователя).
SEND_BUTTON_TIMEOUT = 20.0
#: Сколько ждём после активации кнопки, чтобы чипы «устоялись».
SETTLE_SECONDS = 0.6
#: Сколько раз подряд должна подтвердиться ошибка загрузки (антидребезг).
ERROR_CONFIRM = 2
#: v77 (решение пользователя `debounce`): сколько раз подряд опрос должен НЕ
#: увидеть ни одного имени вложения, прежде чем автодогрузка прикрепит все
#: файлы заново. Опрос чипов мигает: в выгрузке «Постановление_77.7z» в
#: 19:30:05 один опрос вернул пустой список при четырёх прикреплённых файлах,
#: автодогрузка прикрепила все четыре ещё раз — `upload.state present=8`.
NAMES_CONFIRM = 2
#: v78 (решение пользователя `fix_now`): период успокоения после УСПЕШНОГО
#: прикрепления, секунды. Пока он не прошёл, автодогрузка не прикрепляет все
#: файлы заново, даже если опрос показал пустые имена: страница ещё не успела
#: показать чипы. В выгрузке «Постановление_78.7z» (20:41:21) опрос вернул
#: пустые имена и `present=0` при четырёх фактически прикреплённых файлах, а
#: через три секунды журнал показал `upload.state present=8` — то есть
#: догрузка сложила в чат второй комплект.
ATTACH_CALM = 2.0
#: v78: сколько опросов подряд должны вернуть пустые имена, прежде чем
#: автодогрузка ПРИКРЕПИТ ВСЕ ФАЙЛЫ ЗАНОВО. Больше `NAMES_CONFIRM`, потому что
#: цена ошибки здесь выше: лишний комплект вложений остаётся в чате.
ATTACH_CONFIRM = 4
#: Опрос состояния страницы, секунды.
POLL_SECONDS = 0.25
#: Сколько раз пробуем «удалить сломанный чип → прикрепить заново».
CHIP_ERROR_RETRIES = 3
#: Сколько раз перезагружаем чат, если кнопка так и не стала активной.
RELOAD_RETRIES = 2

#: Причины отказа отправки (для журнала и статуса окна).
REASON_NO_PAGE = "no-page"
REASON_NO_FILES = "no-files"
REASON_UPLOADING = "uploading"
REASON_ERROR = "upload-error"
REASON_INCOMPLETE = "incomplete"
REASON_BUTTON = "send-disabled"
REASON_SETTLING = "settling"
REASON_RELOAD = "reloading"


def file_name(path) -> str:
    """Имя файла без папки (пустая строка, если пути нет)."""
    from pathlib import Path

    if not path:
        return ""
    try:
        return Path(str(path)).name
    except Exception:
        return ""


def required_names(pdf_path=None, template_path=None, document_path=None,
                   template_name: str = "", appeal_path=None) -> list:
    """Имена файлов, которые обязаны быть в чате (v58: как в chat_ready)."""
    names = []
    for value in (pdf_path, template_path, document_path, appeal_path):
        name = file_name(value)
        if name and name not in names:
            names.append(name)
    if template_name and template_name not in names:
        names.append(template_name)
    return names


#: Служебные слова, которыми страница подписывает КНОПКУ УДАЛЕНИЯ вложения.
#: Это не имя файла: `aria-label="Удалить Memphis.pdf"` (v77).
DELETE_WORDS = ("удалить файл", "удалить", "убрать файл", "убрать",
                "remove file", "remove", "delete file", "delete")


def clean_chip_name(name) -> str:
    """Имя вложения без служебной подписи кнопки удаления (v77).

    Страница отдаёт имя чипа из `title`/`aria-label` ближайшего узла
    `div[role="button"]`. В состоянии «вложение можно удалить» этим узлом
    оказывается кнопка удаления, и имя приходит как «Удалить Memphis.pdf» —
    для шлюза это тот же файл, поэтому служебное слово срезаем (в начале и в
    конце строки), пробелы приводим к одному. Решение пользователя
    `all_layers`: то же самое делает JS-опрос в `main.JS_CHECK_FILES`, а
    `missing_chips` сверх того сравнивает имена по подстроке.
    """
    text = " ".join(str(name or "").split()).strip()
    low = text.lower()
    for word in DELETE_WORDS:
        if low.startswith(word):
            rest = text[len(word):].strip(" \u00a0-–—:")
            if rest:
                return rest
            break
    for word in DELETE_WORDS:
        if low.endswith(word) and len(text) > len(word):
            rest = text[:len(text) - len(word)].strip(" \u00a0-–—:")
            if rest:
                return rest
            break
    return text


def has_file(names, wanted) -> bool:
    """Есть ли `wanted` среди имён вложений (по подстроке, как `_chat_has_file`)."""
    want = clean_chip_name(wanted).lower()
    if not want:
        return False
    for name in names or []:
        text = clean_chip_name(name).lower()
        if text and (want in text or text in want):
            return True
    return False


def normalize_chips(raw) -> list:
    """Приводит список чипов со страницы к `[{name, uploading, error}]`.

    Страница может отдать мусор (None, строки, лишние поля) — здесь всё
    приводится к предсказуемому виду, дубли имён склеиваются: на три файла
    Google отдаёт шесть вложенных узлов (v43.5).
    """
    chips: list = []
    seen: dict = {}
    for item in (raw or []):
        if not isinstance(item, dict):
            continue
        # v77: имя без подписи кнопки удаления («Удалить Memphis.pdf»).
        name = clean_chip_name(item.get("name"))
        uploading = bool(item.get("uploading"))
        error = bool(item.get("error"))
        key = name.lower()
        if key and key in seen:
            chip = seen[key]
            chip["uploading"] = chip["uploading"] or uploading
            chip["error"] = chip["error"] or error
            continue
        chip = {"name": name, "uploading": uploading, "error": error}
        chips.append(chip)
        if key:
            seen[key] = chip
    return chips


def normalize_send(raw) -> dict:
    """Состояние кнопки «Отправить» → `{found, enabled, reason}`."""
    raw = raw if isinstance(raw, dict) else {}
    found = bool(raw.get("found"))
    if not found:
        return {"found": False, "enabled": False, "reason": "not-found"}
    disabled_attr = bool(raw.get("disabled"))
    aria = str(raw.get("aria_disabled") or "").lower()
    classes = str(raw.get("classes") or "")
    tabindex = str(raw.get("tabindex") or "")
    blocked = ("IbS5tc" in classes or "wdK4Nc" in classes
               or tabindex.strip() == "-1")
    enabled = not (disabled_attr or aria == "true" or blocked)
    reason = "" if enabled else "disabled"
    return {"found": True, "enabled": enabled, "reason": reason}


def error_chips(chips: list) -> list:
    """Чипы с ошибкой загрузки."""
    return [chip for chip in (chips or []) if chip.get("error")]


def uploading_chips(chips: list) -> list:
    """Чипы, которые ещё грузятся."""
    return [chip for chip in (chips or []) if chip.get("uploading")]


def ready_chips(chips: list) -> list:
    """Чипы, которые загрузились (ни ошибки, ни загрузки)."""
    return [chip for chip in (chips or [])
            if not chip.get("error") and not chip.get("uploading")]


def missing_chips(chips: list, required: list) -> list:
    """Каких обязательных файлов нет среди загруженных.

    v77 (решение пользователя `all_layers`): сравнение по подстроке в обе
    стороны, как в `main._chat_has_file`, и после `clean_chip_name`. Точное
    сравнение ломалось на имени с подписью кнопки удаления: чип
    «Удалить Memphis.pdf» не совпадал с обязательным «Memphis.pdf», шлюз
    отвечал `incomplete` при активной кнопке «Отправить», и заявка не уходила
    вовсе (выгрузка «Постановление_77.7z», `fail_reason="button-timeout"`).
    """
    have = [clean_chip_name(chip.get("name")).lower()
            for chip in ready_chips(chips)]
    have = [name for name in have if name]
    missing = []
    for name in (required or []):
        want = clean_chip_name(name).lower()
        if not want:
            continue
        if not any(want in text or text in want for text in have):
            missing.append(name)
    return missing


def should_send(chips: list, send: dict, required: list,
                error_streak: int = 0, confirmed_at: float | None = None,
                now: float | None = None, settle: float = SETTLE_SECONDS) -> dict:
    """Можно ли прямо сейчас отправить запрос в чат.

    Порядок проверок — как решил пользователь:

    1. в чате есть чип с ошибкой (подтверждённой `error_streak` раз) — нельзя;
    2. идёт загрузка файла — нельзя, ждём;
    3. кнопка «Отправить» неактивна — нельзя, ждём (до 20 с);
    4. не все обязательные файлы загрузились — нельзя, ждём;
    5. после подтверждения не прошла выдержка — нельзя, ждём.
    """
    import time

    now = time.monotonic() if now is None else float(now)
    chips = normalize_chips(chips)
    send = normalize_send(send)
    required = [name for name in (required or []) if name]
    result = {"ready": False, "reason": "", "chips": chips,
              "names": [chip["name"] for chip in ready_chips(chips)]}
    # v77: сколько вложений загружено — раньше `should_send` этого не
    # возвращал, и событие `pending_send.wait` писало `present=null`
    # (выгрузка «Постановление_77.7z»: 11 событий ожидания, все с null).
    result["present"] = len(result["names"])

    errors = error_chips(chips)
    if errors and int(error_streak) >= int(ERROR_CONFIRM):
        result["reason"] = REASON_ERROR
        result["errors"] = [chip["name"] for chip in errors][:4]
        return result
    if not required:
        result["reason"] = REASON_NO_FILES
        return result
    if uploading_chips(chips):
        result["reason"] = REASON_UPLOADING
        return result
    if not send["enabled"]:
        # Кнопка закрыта и тогда, когда файлы ещё не прикрепились: это и есть
        # главный признак «экспорт не завершён» (v58).
        result["reason"] = REASON_BUTTON if send["found"] else REASON_NO_PAGE
        return result
    missing = missing_chips(chips, required)
    if missing:
        result["reason"] = REASON_INCOMPLETE
        result["missing"] = missing[:4]
        return result
    if confirmed_at is not None and now - float(confirmed_at) < float(settle):
        result["reason"] = REASON_SETTLING
        return result
    result["ready"] = True
    return result


def button_timed_out(waited: float, timeout: float = SEND_BUTTON_TIMEOUT) -> bool:
    """Истекло ли ожидание активной кнопки (20 секунд по умолчанию)."""
    return float(waited) >= float(timeout)


def retries_exhausted(attempt: int, limit: int = CHIP_ERROR_RETRIES) -> bool:
    """Пора ли перезагружать браузер после неудачных попыток с файлом.

    Пользователь: «После 3 неудачных попыток, перезагружай браузер».
    """
    return int(attempt) >= int(limit)


def reloads_exhausted(count: int, limit: int = RELOAD_RETRIES) -> bool:
    """Исчерпан ли лимит перезагрузок чата."""
    return int(count) >= int(limit)


def status_text(reason: str, waited: float = 0.0, attempt: int = 0) -> str:
    """Текст для строки состояния окна (по-русски, без технического мусора)."""
    waited = max(0.0, float(waited))
    if reason == REASON_ERROR:
        return ("ИИ не принял файл — удаляю его из чата и прикрепляю заново"
                + (f" (попытка {attempt})" if attempt else ""))
    if reason == REASON_UPLOADING:
        return f"ИИ принимает файл… {waited:.0f} с"
    if reason in (REASON_BUTTON, REASON_NO_PAGE):
        return f"Ждём, пока ИИ примет файл (кнопка «Отправить» ещё неактивна)… {waited:.0f} с"
    if reason == REASON_INCOMPLETE:
        return f"Ждём вложения в чате… {waited:.0f} с"
    if reason == REASON_SETTLING:
        return "Файлы на месте — отправляем…"
    if reason == REASON_NO_FILES:
        return "Некому отправлять: файлы не выбраны"
    if reason == REASON_RELOAD:
        return "Чат не принял файлы — перезагружаю страницу ИИ и повторяю"
    return "Готовим отправку…"


def blocked_text() -> str:
    """Сообщение, когда файл так и не прикрепился."""
    return ("ИИ не принял файл: запрос без вложений не отправляю. "
            "Проверьте соединение и повторите «Сформировать».")
