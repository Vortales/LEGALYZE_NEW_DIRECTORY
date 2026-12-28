"""trial_gate.py — ограничение срока тестовой версии (v82).

Замечание пользователя («Обратная связь.docx» из «Постановление_82-2.7z»,
пункт 1): «добавь защиту тестировочной версии, в каждой версии, начиная с
новой, введи 30 дневный лимит на использование, то есть, пусть программа
обращается в сервис мирового времени в сеть (не локальное время на компьютере)
и проверяет, не прошел ли месяц с момента выпуска версии, если месяц прошел,
блокируй запуск программы».

Решения пользователя (раунды уточнений v82):

* `trial_days` — срок жизни версии: `config.TRIAL_DAYS` дней от даты
  выпуска `config.RELEASE_DATE`. Дату выпуска поднимаю каждым выпуском вместе
  с `CURRENT_VERSION`;
* `ntp_then_https` — мировое время берётся ИЗ СЕТИ: сначала NTP (UDP 123:
  `time.google.com`, затем `pool.ntp.org`), при неудаче — заголовок `Date`
  с HTTPS-хостов (`google.com`, `cloudflare.com`). Локальные часы не
  используются вовсе: их можно перевести;
* `block_without_time` — если мирового времени нет (нет связи, всё
  заблокировано), запуск НЕ разрешается: окно с причиной и выход. Локальное
  время запасным путём не делается сознательно — иначе лимит снимается
  переводом часов;
* `startup_only` — проверка выполняется один раз при запуске, до рабочего
  окна: программа либо стартует, либо показывает причину и завершается.
  Среди запущенной сессии срок не проверяется (пользователь выбрал этот
  вариант), поэтому долгая работа не обрывается на середине.

Модуль НЕ зависит от Qt и от сети на уровне импорта: все обращения к сети —
внутри функций, все сроки считаются от переданного `now`, поэтому пины выпуска
проверяют логику без единого запроса в сеть.
"""
from __future__ import annotations

import email.utils
import socket
import struct
import urllib.request
from datetime import date, datetime, timedelta, timezone

#: Порт NTP (SNTP): один UDP-запрос, ответ содержит метку времени сервера.
NTP_PORT = 123

#: Смещение эпох: NTP считает секунды от 01.01.1900, Unix — от 01.01.1970.
NTP_EPOCH_DELTA = 2208988800

#: Сколько секунд ждём один сервис (итог ограничен `TOTAL_BUDGET`).
NTP_TIMEOUT = 2.0
HTTPS_TIMEOUT = 3.0

#: Общий бюджет проверки при старте: дольше окно запуска не простаивает.
TOTAL_BUDGET = 10.0

#: Заголовок User-Agent запроса даты по HTTPS.
USER_AGENT = "Legalyze/trial-gate"

REASON_OK = "ok"
REASON_EXPIRED = "expired"
REASON_NO_TIME = "no_time"
REASON_NO_RELEASE = "no_release"


def _log(event: str, **fields) -> None:
    """Пишет событие в журнал диагностики, если он доступен."""
    try:
        import diagnostics as diag
        diag.event(event, **fields)
    except Exception:
        pass


# --------------------------------------------------------------------------- #
#  Дата создания версии и срок
# --------------------------------------------------------------------------- #

def parse_release_date(value=None) -> date | None:
    """Дата создания версии из `config.RELEASE_DATE`.

    Понимает и «2026-12-07», и «07.12.2026» — оба варианта пишут люди.
    Пустая или неразобранная строка даёт `None`: запуск тогда блокируется
    (`no_release`), потому что считать срок не от чего.
    """
    if value is None:
        try:
            import config
            value = getattr(config, "RELEASE_DATE", "")
        except Exception:
            value = ""
    text = str(value or "").strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def expiry_date(release: date | None, days: int | None = None) -> date | None:
    """Последний день работы версии: `дата создания + TRIAL_DAYS`."""
    if release is None:
        return None
    if days is None:
        try:
            import config
            days = int(getattr(config, "TRIAL_DAYS", 14))
        except Exception:
            days = 14
    return release + timedelta(days=int(days))


def trial_settings() -> tuple:
    """`(RELEASE_DATE, TRIAL_DAYS)` из config — одна точка правды."""
    try:
        import config
        raw = getattr(config, "RELEASE_DATE", "")
        days = int(getattr(config, "TRIAL_DAYS", 14))
    except Exception:
        raw, days = "", 14
    return raw, days


# --------------------------------------------------------------------------- #
#  Мировое время из сети
# --------------------------------------------------------------------------- #

def ntp_time(host: str, timeout: float = NTP_TIMEOUT) -> datetime | None:
    """Время по SNTP (UDP 123) без сторонних библиотек.

    Один пакет режима 3 (client), в ответе сервера берётся transmit timestamp
    — слова 10–11 пакета: секунды от 01.01.1900 и их дробная часть.
    """
    packet = b"\x1b" + 47 * b"\0"
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(float(timeout))
            sock.sendto(packet, (host, NTP_PORT))
            data, _peer = sock.recvfrom(1024)
    except Exception:
        _log("trial.ntp.failed", host=str(host)[:60])
        return None
    if len(data) < 48:
        _log("trial.ntp.short_answer", host=str(host)[:60], chars=len(data))
        return None
    try:
        seconds = struct.unpack("!12I", data[:48])[10]
    except Exception:
        return None
    if not seconds:
        return None
    try:
        return datetime.fromtimestamp(int(seconds) - NTP_EPOCH_DELTA,
                                      tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None


def https_time(url: str, timeout: float = HTTPS_TIMEOUT) -> datetime | None:
    """Время из заголовка `Date` HTTPS-ответа (запасной путь после NTP).

    Заголовок `Date` обязателен в ответе HTTP/1.1 и всегда по GMT, поэтому
    годится как мировое время; тело ответа не читается.
    """
    raw = ""
    for method in ("HEAD", "GET"):
        try:
            request = urllib.request.Request(
                url, method=method, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=float(timeout)) as got:
                raw = got.headers.get("Date") or ""
            if raw:
                break
        except Exception:
            continue
    if not raw:
        _log("trial.https.failed", url=str(url)[:80])
        return None
    try:
        moment = email.utils.parsedate_to_datetime(raw)
    except Exception:
        _log("trial.https.bad_date", url=str(url)[:80], date=str(raw)[:40])
        return None
    if moment is None:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def hosts() -> tuple:
    """`(NTP-хосты, HTTPS-адреса)` из config (с запасными значениями)."""
    try:
        import config
        ntp = tuple(getattr(config, "TIME_NTP_HOSTS", ()) or ())
        https = tuple(getattr(config, "TIME_HTTPS_URLS", ()) or ())
    except Exception:
        ntp, https = (), ()
    if not ntp:
        ntp = ("time.google.com", "pool.ntp.org")
    if not https:
        https = ("https://www.google.com/", "https://www.cloudflare.com/")
    return ntp, https


def world_time(budget: float = TOTAL_BUDGET) -> tuple:
    """Мировое время из сети: `(datetime | None, источник)`.

    Порядок — NTP-хосты, затем HTTPS-хосты (`ntp_then_https`). Источник
    возвращается строкой («ntp:time.google.com», «https:…»), пустая строка —
    времени нет ниоткуда. Локальные часы НЕ подменяют ответ сети: перевод
    часов на машине не должен снимать лимит (`block_without_time`).
    """
    import time as _time
    started = _time.monotonic()
    ntp_hosts, https_urls = hosts()
    for host in ntp_hosts:
        if _time.monotonic() - started > budget:
            _log("trial.budget.spent", stage="ntp", host=str(host)[:60])
            break
        moment = ntp_time(host)
        if moment is not None:
            source = f"ntp:{host}"
            _log("trial.time.source", source=source[:80],
                 seconds=round(_time.monotonic() - started, 3))
            return moment, source
    for url in https_urls:
        if _time.monotonic() - started > budget:
            _log("trial.budget.spent", stage="https", url=str(url)[:80])
            break
        moment = https_time(url)
        if moment is not None:
            source = f"https:{url}"
            _log("trial.time.source", source=source[:80],
                 seconds=round(_time.monotonic() - started, 3))
            return moment, source
    _log("trial.time.unavailable",
         seconds=round(_time.monotonic() - started, 3),
         ntp_hosts=len(ntp_hosts), https_urls=len(https_urls))
    return None, ""


# --------------------------------------------------------------------------- #
#  Вердикт
# --------------------------------------------------------------------------- #

def verdict(now, release: date | None, days: int | None = None) -> dict:
    """Решение о запуске по мировому времени `now` и дате выпуска `release`.

    `allowed=True` только когда время получено из сети и срок не истёк.
    Последний день срока (`release + days`) включён в разрешённые.
    """
    if days is None:
        days = int(trial_settings()[1] or 14)
    expiry = expiry_date(release, days)
    if release is None or expiry is None:
        return {"allowed": False, "reason": REASON_NO_RELEASE, "days_left": None,
                "expiry": None, "days": int(days)}
    if now is None:
        return {"allowed": False, "reason": REASON_NO_TIME, "days_left": None,
                "expiry": expiry, "days": int(days)}
    today = now.date() if isinstance(now, datetime) else now
    if today > expiry:
        return {"allowed": False, "reason": REASON_EXPIRED,
                "days_left": (expiry - today).days, "expiry": expiry,
                "days": int(days)}
    return {"allowed": True, "reason": REASON_OK,
            "days_left": (expiry - today).days, "expiry": expiry,
            "days": int(days)}


def check(now=None, source: str = "", fetch: bool = True) -> dict:
    """Полная проверка при запуске: мировое время → вердикт.

    `now`/`source` можно передать готовыми (пины и отладка) — тогда запросов
    в сеть нет. `fetch=False` запрещает выход в сеть вовсе.
    """
    raw_release, days = trial_settings()
    release = parse_release_date(raw_release)
    if now is None and fetch:
        moment, source = world_time()
        now = moment
    result = verdict(now, release, days)
    result.update({
        "now": now,
        "source": str(source or ""),
        "release": release,
        "release_raw": str(raw_release or ""),
        "checked_at": datetime.now(timezone.utc),
    })
    _log("trial.check", allowed=bool(result.get("allowed")),
         reason=str(result.get("reason")), source=str(source or "")[:80],
         release=str(release or ""), expiry=str(result.get("expiry") or ""),
         days_left=result.get("days_left"),
         version=str(_version()))
    return result


def _version() -> str:
    try:
        import config
        return str(getattr(config, "CURRENT_VERSION", ""))
    except Exception:
        return ""


def ru_date(day) -> str:
    """Дата по-русски: «07.12.2026»."""
    if not day:
        return "—"
    return f"{day.day:02d}.{day.month:02d}.{day.year}"


def block_text(result: dict) -> tuple:
    """`(заголовок, текст)` окна блокировки запуска."""
    reason = str(result.get("reason") or "")
    version = _version() or "этой версии"
    expiry = ru_date(result.get("expiry"))
    if reason == REASON_EXPIRED:
        return (
            "Срок тестовой версии истёк",
            f"Legalyze {version}: {int(result.get('days') or 14)}-дневный срок тестовой версии закончился "
            f"{expiry}. Дальше программа не запускается — нужна новая версия.\n\n"
            f"Мировое время получено: {result.get('source') or '—'}.\n"
            f"Обратная связь ds@insideofdead",
        )
    if reason == REASON_NO_TIME:
        return (
            "Нет связи с сервисом мирового времени",
            f"Legalyze {version} проверяет срок тестовой версии по мировому "
            "времени из сети (NTP, затем HTTPS). Сейчас время получить "
            "не удалось, а по локальным часам программа не работает: перевести "
            "часы слишком просто.\n\n"
            "Проверьте доступ в сеть и запустите программу снова.\n"
            f"Срок версии: до {expiry} включительно.\n"
            "Обратная связь ds@insideofdead",
        )
    return (
        "Проверка срока не выполнена",
        f"Legalyze {version}: не удалось определить дату выпуска версии "
        f"({result.get('release_raw') or 'пусто'}). Запуск заблокирован.\n\n"
        "Обратная связь ds@insideofdead",
    )


def days_left_text(result: dict) -> str:
    """Строка статуса: «Тестовая версия: осталось N дн. (до 06.01.2027)»."""
    left = result.get("days_left")
    if left is None:
        return ""
    return (f"Тестовая версия: осталось {int(left)} дн. "
            f"(до {ru_date(result.get('expiry'))})")
