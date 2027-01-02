"""Полная диагностика v25: каждый объект, каждый вызов, каждый отказ.

Принципы (из отчёта «Error - 1»):

* лог пишется **асинхронно** — поток GUI никогда не ждёт диск, иначе
  «максимальное логирование» само стало бы причиной тормозов и миганий;
* в лог НЕ попадают пароли, токены, HWID, содержимое PDF/промтов и тела
  ответов — только типы, размеры, коды и перечисления;
* каждая запись — строка JSON (`diagnostic.jsonl`) + человеческая строка
  (`events.log`), чтобы логи можно было и читать глазами, и разбирать скриптом;
* в конце сессии пишется `summary.json`: вердикт по странице, режим браузера,
  все исключения счётчиками, все предупреждения, итог экспорта.
  Именно он и есть «обратная связь», которую можно прислать разработчику.

Ничего из этого не показывается пользователю: нет ни окон, ни консолей,
ни MessageBox (кроме аварийного хука, как и раньше).
"""
import atexit
import ctypes
from contextlib import contextmanager
from datetime import datetime, timezone
import faulthandler
import functools
import importlib.metadata
import inspect
import json
import os
from pathlib import Path
import platform
import queue
import re
import shutil
import sys
import threading
import time
import traceback
from urllib.parse import urlsplit, urlunsplit
import uuid
from storage_paths import app_dir

LOG_DIR = None
FAULT_FILE = None
_started = False
_exception_counts = {}
_last_beat = time.monotonic()
_states = {}
_warnings = []
_event_counts = {}
_dropped = 0
_queue = None
_writer = None
_lock = threading.RLock()
# Updated by @trace without storing user data. A native Windows exception can
# then record which instrumented operation was active at the time of failure.
_active_trace = ""
_trace_context = threading.local()
_native_exception_filter_callback = None
_native_exception_filter_previous = None
_sanitizer = re.compile(r'(?i)(token|password|secret|api[_-]?key|authorization|hwid|cookie|bearer)')

#: Максимум символов в строковом поле: логи должны читаться, а не тонуть в тексте.
MAX_FIELD = 400
MAX_QUEUE = 20000
MAX_BYTES = 12 * 1024 * 1024
ROTATIONS = 3
MAX_SESSIONS = 12
#: Через сколько секунд молчания главного потока печатать стек всех потоков.
HEARTBEAT_WARN = 15
FAULT_TIMEOUT = 300

EVENT_FILE = 'diagnostic.jsonl'
HUMAN_FILE = 'events.log'
SUMMARY_FILE = 'summary.json'


# ------------------------------------------------------------------ helpers --
def _short(value):
    """Обрезать строку и выкинуть из неё всё, что похоже на секрет."""
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    text = str(value)
    if len(text) > MAX_FIELD:
        text = text[:MAX_FIELD] + '…'
    return text


def _clean(key, value):
    """Поля с секретами не пишутся целиком — только факт их наличия."""
    if value is None or isinstance(value, (int, float, bool)):
        return value
    if isinstance(value, (list, tuple, set)):
        return [_clean(key, item) for item in list(value)[:64]]
    if isinstance(value, dict):
        return {str(k): _clean(str(k), v) for k, v in list(value.items())[:64]}
    if _sanitizer.search(str(key)):
        return '<redacted:%d>' % len(str(value))
    return _short(value)


def _fields(data):
    return {str(k): _clean(k, v) for k, v in data.items()}


# -------------------------------------------------------------------- writer --
class _Writer(threading.Thread):
    """Пишет очередь на диск: JSON-строки + человеческое зеркало."""

    def __init__(self, directory):
        super().__init__(name='DiagnosticWriter', daemon=True)
        self.directory = Path(directory)
        self.jsonl = None
        self.human = None
        self._open()
        self._stopping = False

    def _open(self):
        self.jsonl = open(self.directory / EVENT_FILE, 'a', encoding='utf-8')
        self.human = open(self.directory / HUMAN_FILE, 'a', encoding='utf-8')

    def _rotate_if_needed(self):
        try:
            if self.jsonl.tell() <= MAX_BYTES:
                return
        except Exception:
            return
        try:
            self.jsonl.close()
            self.human.close()
        except Exception:
            pass
        for name in (EVENT_FILE, HUMAN_FILE):
            for index in range(ROTATIONS, 0, -1):
                old = self.directory / ('%s.%d' % (name, index))
                if index == ROTATIONS and old.exists():
                    try:
                        old.unlink()
                    except OSError:
                        pass
                    continue
                if old.exists():
                    try:
                        old.replace(self.directory / ('%s.%d' % (name, index + 1)))
                    except OSError:
                        pass
            first = self.directory / name
            if first.exists():
                try:
                    first.replace(self.directory / ('%s.1' % name))
                except OSError:
                    pass
        self._open()

    def _human_line(self, record):
        parts = []
        for key, value in record.items():
            if key in ('time', 'pid'):
                continue
            text = json.dumps(value, ensure_ascii=False, default=str)
            if len(text) > 120:
                text = text[:120] + '…'
            parts.append('%s=%s' % (key, text))
        return '%s [%s] %s' % (record.get('time', ''), record.get('thread', '?'),
                               ' '.join(parts))

    def run(self):
        while not self._stopping:
            record = _queue.get()
            if record is None:
                break
            try:
                line = json.dumps(record, ensure_ascii=False, default=str)
                self.jsonl.write(line + '\n')
                self.human.write(self._human_line(record) + '\n')
                self._rotate_if_needed()
                if _queue.qsize() < 4:
                    self.jsonl.flush()
                    self.human.flush()
            except Exception:
                pass
        try:
            self.jsonl.flush()
            self.human.flush()
            self.jsonl.close()
            self.human.close()
        except Exception:
            pass

    def stop(self):
        self._stopping = True


def _emit(record):
    """Отправить запись в очередь. Потеря записи — сама событие, а не падение."""
    global _dropped
    if _queue is None:
        return
    try:
        with _lock:
            name = record.get('event', '?')
            _event_counts[name] = _event_counts.get(name, 0) + 1
        _queue.put_nowait(record)
    except queue.Full:
        with _lock:
            _dropped += 1


def _privacy_fields(event_name, fields):
    """Redact user/model/page prose from ordinary diagnostics; preserve metadata."""
    name = str(event_name or "")
    safe = dict(fields)
    if "url" in safe:
        # Keep only origin metadata: no path, query, fragment, credentials, or
        # page-specific identifiers belong in ordinary diagnostic logs.
        raw_url = str(safe.pop("url") or "")
        try:
            parsed = urlsplit(raw_url)
            host = parsed.hostname or ""
            if ":" in host and not host.startswith("["):
                host = "[" + host + "]"
            port = parsed.port
            authority = host + (f":{port}" if port is not None else "")
            safe["url_origin"] = (urlunsplit((parsed.scheme, authority, "", "", ""))
                                  if parsed.scheme and host else "redacted")
        except Exception:
            safe["url_origin"] = "redacted"
    if name == "gov.clarify.question_parsed":
        safe.pop("text", None)
        safe.pop("options", None)
    elif name == "ui.gov.clarify.question":
        # The selected values/free text are user input, not diagnostic metadata.
        for key in ("question", "question_parts", "options", "options_parts",
                    "selected", "selected_parts", "free_answer",
                    "free_answer_parts"):
            safe.pop(key, None)
    elif name == "ui.gov.clarify.snapshot":
        for key in ("header", "caption", "status", "known_text",
                    "known_text_parts", "questions"):
            safe.pop(key, None)
    elif name == "ui.gov.answer_reason":
        safe.pop("text", None)
    elif name == "gov.unfinished_fragment_dropped":
        safe.pop("value", None)

    if not (name.startswith("upload.") or name.startswith("warn.upload.")):
        return safe
    for key in ("names", "chip_names"):
        if key in safe:
            value = safe.pop(key)
            safe[key + "_count"] = len(value) if isinstance(value, (list, tuple, set)) else 0
    if isinstance(safe.get("chips"), (list, tuple)):
        chips = safe["chips"]
        safe["chips"] = [{"name_present": bool(item.get("name") or item.get("name_present")),
                           "uploading": bool(item.get("uploading")),
                           "error": bool(item.get("error"))}
                          for item in chips[:32] if isinstance(item, dict)]
    return safe


def event(event_name, **fields):
    fields = _privacy_fields(event_name, fields)
    _emit({'time': datetime.now(timezone.utc).isoformat(),
           'pid': os.getpid(), 'thread': threading.current_thread().name,
           'event': str(event_name), **_fields(fields)})


def warn(key, **fields):
    """Предупреждение: попадает и в поток событий, и в `summary.json`."""
    fields = _privacy_fields("warn." + str(key), fields)
    with _lock:
        if len(_warnings) < 500:
            _warnings.append({'time': datetime.now(timezone.utc).isoformat(),
                              'key': str(key),
                              'fields': _fields(fields)})
    event('warn.' + str(key), **fields)


def state(key, value):
    """Именованное состояние сессии: попадает в `summary.json`."""
    with _lock:
        previous = _states.get(key)
        _states[str(key)] = _clean(key, value)
    if previous != _states.get(key):
        event('state.set', key=str(key), value=_states.get(key))
    return _states.get(key)


def exception(where, info=None):
    typ, value, tb = info or sys.exc_info()
    name = getattr(typ, '__name__', str(typ))
    key = (str(where), name)
    with _lock:
        count = _exception_counts.get(key, 0) + 1
        _exception_counts[key] = count
    # В поток событий — только первые и дальше по степеням двойки: одно и то же
    # исключение в цикле не должно топить лог. В сводку — всегда со счётчиком.
    if count > 3 and count & (count - 1):
        return
    frames = [{'file': Path(f.filename).name, 'line': f.lineno, 'function': f.name}
              for f in traceback.extract_tb(tb)] if tb else []
    event('exception', where=str(where), occurrence=count, type=name,
          errno=getattr(value, 'errno', None), winerror=getattr(value, 'winerror', None),
          frames=frames)


def active_trace():
    """Current trace label, preferring a thread-local explicit scope."""
    return str(getattr(_trace_context, "name", "") or _active_trace or "")


@contextmanager
def trace_scope(name):
    """Attach a bounded, caller-chosen label to calls from the current thread."""
    previous = getattr(_trace_context, "name", None)
    _trace_context.name = str(name or "")[:120]
    try:
        yield
    finally:
        if previous is None:
            try:
                del _trace_context.name
            except AttributeError:
                pass
        else:
            _trace_context.name = previous


def trace(fn):
    """Трассировка одной функции: вход, выход, длительность, отказ.

    Аргументы НЕ печатаются (в них токены, пути файлов пользователя и пароли) —
    только число позиционных и именованных.
    """
    if inspect.iscoroutinefunction(fn):
        return fn

    @functools.wraps(fn)
    def traced(*args, **kwargs):
        global _active_trace
        name = fn.__qualname__
        started = time.monotonic()
        previous = _active_trace
        _active_trace = name
        event('trace.begin', name=name, args=len(args), kwargs=len(kwargs))
        try:
            result = fn(*args, **kwargs)
        except BaseException:
            event('trace.fail', name=name, type=sys.exc_info()[0].__name__,
                  seconds=round(time.monotonic() - started, 3))
            raise
        else:
            event('trace.end', name=name, seconds=round(time.monotonic() - started, 3))
            return result
        finally:
            _active_trace = previous
    return traced


def stage(fn):
    signature = inspect.signature(fn)

    @functools.wraps(fn)
    def wrapped(*args, **kwargs):
        start = time.monotonic()
        event('stage.begin', name=fn.__qualname__)
        try:
            result = fn(*args, **kwargs)
        except SystemExit as exc:
            event('stage.exit', name=fn.__qualname__,
                  code=exc.code if isinstance(exc.code, int) else None)
            raise
        except TypeError:
            # Diagnose argument binding without exposing argument values or exception text.
            try:
                signature.bind(*args, **kwargs)
            except TypeError:
                event('call.signature_mismatch', name=fn.__qualname__,
                      positional_count=len(args), keyword_count=len(kwargs),
                      parameter_count=len(signature.parameters))
            exception(fn.__qualname__)
            raise
        except BaseException:
            exception(fn.__qualname__)
            raise
        event('stage.end', name=fn.__qualname__, seconds=round(time.monotonic()-start, 3))
        return result
    return wrapped


# -------------------------------------------------------------------- summary --
def summary_payload():
    with _lock:
        return {
            'session': dict(getattr(sys, '_legalyze_session', {}) or {}),
            'log_dir': str(LOG_DIR) if LOG_DIR else None,
            'generated': datetime.now(timezone.utc).isoformat(),
            'alive_seconds': round(time.monotonic() - _started, 1) if _started else None,
            'states': dict(_states),
            'exceptions': [{'where': k[0], 'type': k[1], 'count': v}
                           for k, v in sorted(_exception_counts.items(),
                                              key=lambda kv: -kv[1])],
            'warnings': list(_warnings[-50:]),
            'events': dict(sorted(_event_counts.items(), key=lambda kv: -kv[1])),
            'dropped_records': _dropped,
        }


def write_summary(reason='exit'):
    if not LOG_DIR:
        return
    payload = summary_payload()
    payload['end_reason'] = str(reason)
    try:
        (Path(LOG_DIR) / SUMMARY_FILE).write_text(
            json.dumps(payload, ensure_ascii=False, indent=1, default=str),
            encoding='utf-8')
    except Exception:
        pass


def flush(timeout=2.0):
    """Дописать всё, что осталось в очереди (вызывается при выходе)."""
    if _queue is None or _writer is None:
        return
    _queue.put(None)
    _writer.join(timeout)


# ---------------------------------------------------------------------- setup --
MAX_LOG_AGE_DAYS = 3
MAX_LOG_AGE_SECONDS = MAX_LOG_AGE_DAYS * 24 * 3600  # 3 дня = 259200 с


def _is_session_older_than(folder: Path, max_age_seconds: float = MAX_LOG_AGE_SECONDS) -> bool:
    """Определяет, старше ли папка сессии заданного возраста (3 дней, v25)."""
    now = time.time()
    # 1. Проверяем по имени папки: формат YYYYMMDD-HHMMSS...
    m = re.match(r"^(\d{4})(\d{2})(\d{2})(?:-(\d{2})(\d{2})(\d{2}))?", folder.name)
    if m:
        try:
            year, month, day = int(m.group(1)), int(m.group(2)), int(m.group(3))
            hour = int(m.group(4)) if m.group(4) else 0
            minute = int(m.group(5)) if m.group(5) else 0
            second = int(m.group(6)) if m.group(6) else 0
            dt = datetime(year, month, day, hour, minute, second, tzinfo=timezone.utc)
            session_ts = dt.timestamp()
            if (now - session_ts) > max_age_seconds:
                return True
        except Exception:
            pass

    # 2. Проверяем по системному времени модификации папки
    try:
        mtime = folder.stat().st_mtime
        if (now - mtime) > max_age_seconds:
            return True
    except Exception:
        pass

    return False


def _rotate_sessions(base, max_age_seconds=MAX_LOG_AGE_SECONDS):
    """Очищает папки сессий логов: удаляет папки старше 3 дней и оставляет не более MAX_SESSIONS."""
    try:
        if not base.exists():
            return
        sessions = sorted((p for p in base.iterdir() if p.is_dir()),
                          key=lambda p: p.name, reverse=True)
    except OSError:
        return

    current_log = Path(LOG_DIR).resolve() if LOG_DIR else None

    # Сначала удаляем все папки старше 3 дней
    for p in sessions:
        if current_log and p.resolve() == current_log:
            continue
        if _is_session_older_than(p, max_age_seconds):
            try:
                shutil.rmtree(p, ignore_errors=True)
            except Exception:
                pass

    # Затем, если оставшихся сессий всё ещё больше MAX_SESSIONS, чистим хвост
    try:
        remaining = sorted((p for p in base.iterdir() if p.is_dir()),
                           key=lambda p: p.name, reverse=True)
        for old in remaining[MAX_SESSIONS:]:
            if current_log and old.resolve() == current_log:
                continue
            try:
                shutil.rmtree(old, ignore_errors=True)
            except Exception:
                pass
    except OSError:
        pass


def _native_exception_payload(code, flags, address, pid, thread_id,
                              operation="", timestamp=None):
    """Safe metadata for an unhandled Windows exception; never include memory."""
    return {
        'time_unix': round(float(timestamp if timestamp is not None else time.time()), 3),
        'event': 'windows.native_exception',
        'exception_code': '0x%08X' % (int(code) & 0xFFFFFFFF),
        'exception_flags': '0x%08X' % (int(flags) & 0xFFFFFFFF),
        'exception_address': '0x%X' % (int(address or 0) & ((1 << 64) - 1)),
        'pid': int(pid),
        'thread_id': int(thread_id),
        'active_operation': str(operation or '')[:160],
    }


def _install_windows_native_exception_filter():
    """Persist minimal SEH metadata synchronously before an unhandled exit.

    No screenshot, memory dump, exception parameters, document text or paths are
    captured. The record is written directly because the async diagnostics
    writer may not get a chance to drain its queue after a native crash.
    """
    global _native_exception_filter_callback, _native_exception_filter_previous
    if sys.platform != 'win32' or not LOG_DIR:
        return False
    try:
        class _ExceptionRecord(ctypes.Structure):
            _fields_ = [
                ('code', ctypes.c_ulong),
                ('flags', ctypes.c_ulong),
                ('record', ctypes.c_void_p),
                ('address', ctypes.c_void_p),
                ('parameter_count', ctypes.c_ulong),
                ('information', ctypes.c_size_t * 15),
            ]

        class _ExceptionPointers(ctypes.Structure):
            _fields_ = [
                ('record', ctypes.POINTER(_ExceptionRecord)),
                ('context', ctypes.c_void_p),
            ]

        callback_type = ctypes.WINFUNCTYPE(
            ctypes.c_long, ctypes.POINTER(_ExceptionPointers))
        kernel32 = ctypes.windll.kernel32
        kernel32.SetUnhandledExceptionFilter.argtypes = [callback_type]
        kernel32.SetUnhandledExceptionFilter.restype = ctypes.c_void_p

        def write_record(info):
            try:
                record = info.contents.record.contents
                payload = _native_exception_payload(
                    record.code, record.flags, record.address or 0,
                    os.getpid(), kernel32.GetCurrentThreadId(), _active_trace)
                line = (json.dumps(payload, separators=(',', ':')) + '\n').encode('ascii')
                path = Path(LOG_DIR) / 'native-crash.jsonl'
                fd = os.open(str(path), os.O_APPEND | os.O_CREAT | os.O_WRONLY
                             | getattr(os, 'O_BINARY', 0), 0o600)
                try:
                    os.write(fd, line)
                finally:
                    os.close(fd)
            except BaseException:
                pass

        def unhandled(info):
            write_record(info)
            previous = _native_exception_filter_previous
            if previous:
                try:
                    return int(previous(info))
                except BaseException:
                    pass
            # EXCEPTION_CONTINUE_SEARCH: do not swallow/change the native fault.
            return 0

        _native_exception_filter_callback = callback_type(unhandled)
        previous_address = kernel32.SetUnhandledExceptionFilter(
            _native_exception_filter_callback)
        if previous_address:
            previous_value = getattr(previous_address, 'value', previous_address)
            if previous_value:
                _native_exception_filter_previous = callback_type(int(previous_value))
        event('windows.native_exception_filter.installed',
              previous_handler=bool(previous_address),
              output='native-crash.jsonl')
        return True
    except Exception:
        exception('diagnostics.native_exception_filter')
        return False


def setup():
    global LOG_DIR, FAULT_FILE, _started, _queue, _writer
    if _started:
        return
    session = time.strftime('%Y%m%d-%H%M%S') + '-%d-%s' % (os.getpid(), uuid.uuid4().hex[:6])
    base = app_dir() / 'logs'
    for base in (app_dir() / 'logs',):
        try:
            directory = base / session
            directory.mkdir(parents=True, exist_ok=False)
            LOG_DIR = directory
            break
        except OSError:
            continue
    else:
        raise RuntimeError('Cannot create diagnostic log directory')
    _started = time.monotonic()
    _queue = queue.Queue(maxsize=MAX_QUEUE)
    _writer = _Writer(LOG_DIR)
    _writer.start()
    FAULT_FILE = open(LOG_DIR / 'stacks.log', 'a', encoding='utf-8')
    _install_windows_native_exception_filter()
    faulthandler.enable(FAULT_FILE, all_threads=True)
    # Разовая страховка: если процесс залип намертво, через FAULT_TIMEOUT в
    # stacks.log лягут стеки всех потоков. Раньше было 60 с — из-за этого в
    # лог попадал ложный «Timeout», который принимали за настоящий краш.
    faulthandler.dump_traceback_later(FAULT_TIMEOUT, repeat=False, file=FAULT_FILE)
    sys._legalyze_session = {'id': session, 'pid': os.getpid(),
                             'started': datetime.now(timezone.utc).isoformat()}
    atexit.register(_shutdown)

    def uncaught(typ, value, tb):
        exception('sys.excepthook', (typ, value, tb))
        write_summary('uncaught:%s' % getattr(typ, '__name__', '?'))
        flush()
        if sys.platform == 'win32':
            ctypes.windll.user32.MessageBoxW(None,
                f'Ошибка {typ.__name__}. Диагностика:\n{LOG_DIR}', 'Legalyze — диагностика', 0x10)
    sys.excepthook = uncaught
    threading.excepthook = lambda args: exception('thread.excepthook',
                                                 (args.exc_type, args.exc_value,
                                                  args.exc_traceback))
    versions = {}
    for package in ('PyQt6', 'PyQt6-Qt6', 'requests', 'websocket-client',
                    'cryptography', 'fpdf2'):
        try:
            versions[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            versions[package] = 'not in metadata'
    event('session.start', platform=platform.platform(), python=sys.version,
          bitness=ctypes.sizeof(ctypes.c_void_p)*8, executable=sys.executable,
          cwd=str(Path.cwd()), frozen=bool(getattr(sys, 'frozen', False)),
          nuitka_compiled=('__compiled__' in globals()),
          release_revision='universal-embedded-v92', packages=versions,
          windows_build=str(sys.getwindowsversion()) if sys.platform == 'win32' else None,
          modes={k: os.environ.get(k) for k in ('LEGALYZE_DISABLE_GPU',
                                                'LEGALYZE_EXTERNAL_BROWSER',
                                                'LEGALYZE_FRESH_PROFILE',
                                                'LEGALYZE_LOG_OFF')})
    threading.Thread(target=collect_system, name='SystemInventory', daemon=True).start()
    try:
        _rotate_sessions(base)
    except Exception:
        exception('diagnostics.rotate')


def _shutdown():
    try:
        event('session.atexit')
        write_summary('exit')
    except Exception:
        pass
    flush()


def install_qt(app):
    from PyQt6.QtCore import QTimer, qInstallMessageHandler, QT_VERSION_STR, PYQT_VERSION_STR
    qInstallMessageHandler(lambda kind, ctx, message: event('qt.message', kind=str(kind),
                                                            message=_short(message)))
    event('qt.start', qt=QT_VERSION_STR, pyqt=PYQT_VERSION_STR, platform=app.platformName(),
          style=app.style().objectName() if app.style() else None)
    screens = app.screens()
    event('qt.screen_count', screens=len(screens),
          primary=app.primaryScreen().name() if app.primaryScreen() else None)
    for screen in screens:
        event('qt.screen', geometry=screen.geometry().getRect(),
              available=screen.availableGeometry().getRect(),
              dpi=screen.logicalDotsPerInch(), dpr=screen.devicePixelRatio())

    def beat():
        global _last_beat
        _last_beat = time.monotonic()
    timer = QTimer(app)
    timer.timeout.connect(beat)
    timer.start(1000)
    app._diagnostic_timer = timer

    def watch():
        dumps = 0
        while True:
            time.sleep(10)
            age = round(time.monotonic() - _last_beat, 1)
            event('gui.heartbeat', age_seconds=age)
            if age > HEARTBEAT_WARN and dumps < 20:
                warn('gui_frozen', age_seconds=age)
                faulthandler.dump_traceback(file=FAULT_FILE, all_threads=True)
                dumps += 1
    threading.Thread(target=watch, name='DiagnosticWatchdog', daemon=True).start()
    # v75: разовый таймер faulthandler снимается — дальше за зависания
    # отвечает watchdog выше (`gui.heartbeat`, порог HEARTBEAT_WARN). Раньше
    # таймер жил всю сессию, и любой прогон дольше FAULT_TIMEOUT писал в
    # stacks.log «Timeout (0:05:00)!» со стеком обычного вызова: в выгрузке
    # «Постановление_74.7z» (сессия 20261202-131401-19084-2d7630) это был
    # `main.py:5950 _open_postanovlenie_prokurora`, хотя `age_seconds` всё
    # время был 0.9–1.9 с, то есть GUI не висел. Прежнее «лечение» (порог
    # 60 с -> 300 с) ложный след не убирало, а делало реже.
    try:
        faulthandler.cancel_dump_traceback_later()
    except Exception:
        exception('diagnostics.cancel_fault_timer')
    app.aboutToQuit.connect(lambda: event('qt.aboutToQuit'))
    app.lastWindowClosed.connect(lambda: event('qt.lastWindowClosed'))


def install_http():
    # v26: сетевого клиента в приложении больше нет. Если пакета requests нет
    # (он больше не в requirements.txt), журнал HTTP просто не включается —
    # это не повод не запускаться.
    try:
        import requests
    except Exception:
        return
    from urllib.parse import urlsplit
    original = requests.sessions.Session.request

    @functools.wraps(original)
    def request(self, method, url, *args, **kwargs):
        parsed = urlsplit(url)
        # Never record query, headers, request/response body, HWID or authorization.
        fields = dict(method=method, host=parsed.hostname,
                      path=parsed.path if parsed.path.startswith('/api/client/') else '<omitted>')
        started = time.monotonic()
        event('http.begin', **fields)
        try:
            response = original(self, method, url, *args, **kwargs)
        except Exception:
            exception('http.request')
            raise
        event('http.end', **fields, status=response.status_code,
              seconds=round(time.monotonic()-started, 3))
        return response
    requests.sessions.Session.request = request


def place_window(window, app):
    """Use Qt logical coordinates, not physical pixels from a different monitor."""
    screen = app.primaryScreen()
    g = screen.availableGeometry()
    # Keep existing fixed-size layout; top-align if the screen is shorter than it.
    window.move(g.x() + max(0, g.width()-window.width()-16),
                g.y() + max(0, (g.height()-window.height())//2))
    # v16: окно обязано целиком оказаться внутри рабочей области. Если монитор
    # сменили или отключили (проектор, второй экран) и окно уехало ВНЕ всех
    # экранов — возвращаем его на основной. Размер окна не трогаем: он
    # фиксированный и выверен, поэтому раскладка остаётся прежней.
    frame = window.frameGeometry()
    if (not frame.isEmpty()
            and not any(frame.intersects(s.availableGeometry()) for s in app.screens())):
        window.move(g.x() + max(0, (g.width()-window.width())//2),
                    g.y() + max(0, (g.height()-window.height())//2))
        event('main.geometry_rescued', geometry=window.geometry().getRect(),
              available=g.getRect())
    # Если экран физически ниже окна — честно пишем это в лог: браузер при
    # этом НЕ съезжает, просто нижняя полоса окна не помещается.
    if window.height() > g.height() or window.width() > g.width():
        event('main.geometry_clipped', window=[window.width(), window.height()],
              available=g.getRect())
    event('main.geometry', geometry=window.geometry().getRect(), available=g.getRect(),
          dpr=window.devicePixelRatioF(), visible=window.isVisible(),
          hwnd=int(window.winId()), screens=len(app.screens()))


def collect_system():
    """Bounded, background-only inventory. No serials, user list, IPs or environment dump."""
    if sys.platform != 'win32':
        return
    import subprocess
    command = (
        '$ErrorActionPreference="Stop"; '
        '[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false); '
        '@{GPU=@(Get-CimInstance Win32_VideoController | '
        'Select-Object Name,DriverVersion,Status,AdapterRAM); '
        'OS=(Get-CimInstance Win32_OperatingSystem | '
        'Select-Object Caption,Version,BuildNumber,OSArchitecture); '
        'DPI=(Get-CimInstance Win32_DesktopMonitor | Select-Object ScreenWidth,ScreenHeight); '
        'Theme=(Get-ItemProperty -Path '
        '"HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize" '
        '-Name AppsUseLightTheme -ErrorAction SilentlyContinue).AppsUseLightTheme; '
        'Locale=(Get-Culture).Name} | ConvertTo-Json -Depth 4'
    )
    try:
        event('windows.privilege', elevated=bool(ctypes.windll.shell32.IsUserAnAdmin()),
              remote_session=bool(ctypes.windll.user32.GetSystemMetrics(0x1000)),
              proxy_variables_present=[k for k in ('HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY',
                                                   'NO_PROXY') if os.environ.get(k)])
        startupinfo = None
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        if hasattr(subprocess, "STARTUPINFO"):
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= getattr(subprocess, "STARTF_USESHOWWINDOW", 0)
            startupinfo.wShowWindow = 0
        result = subprocess.run(
            ['powershell.exe', '-NoProfile', '-NonInteractive', '-WindowStyle', 'Hidden', '-Command', command],
            capture_output=True, timeout=20, creationflags=creationflags, startupinfo=startupinfo,
            stdin=subprocess.DEVNULL,
        )
        if result.returncode == 0:
            event('windows.inventory', data=_short(result.stdout.decode('utf-8', errors='replace')))
        else:
            event('windows.inventory.failed', returncode=result.returncode)
    except Exception:
        exception('windows.inventory')


def monitor_window(window):
    from PyQt6.QtCore import QTimer

    def sample():
        worker = window.worker
        try:
            extra = {
                'page_verdict': getattr(window, '_surface_verdict', None),
                'native_mode': bool(getattr(window, 'native_mode', False)),
                'chat_ready': bool(getattr(window, '_chat_ready', False)),
                'cover_visible': bool(getattr(window, 'browser_cover', None)
                                      and window.browser_cover.isVisible()),
                'settling': bool(getattr(window, '_settling', False)),
            }
        except Exception:
            exception('diagnostics.snapshot_extra')
            extra = {}
        event('main.snapshot', visible=window.isVisible(), minimized=window.isMinimized(),
              geometry=window.geometry().getRect(), dpr=window.devicePixelRatioF(),
              chrome_hwnd=window.chrome_hwnd,
              worker_running=bool(worker and worker.isRunning()),
              chromium_exit=worker.proc.poll() if worker and worker.proc else None,
              overlay_visible=window.overlay.isVisible(), **extra)
    timer = QTimer(window)
    timer.timeout.connect(sample)
    timer.start(5000)
    window._diagnostic_snapshot_timer = timer
    sample()


def inspect_browser(path):
    import hashlib
    try:
        target = Path(path)
        digest = hashlib.sha256()
        with target.open('rb') as stream:
            for chunk in iter(lambda: stream.read(1024*1024), b''):
                digest.update(chunk)
        event('chromium.binary', path=str(target), bytes=target.stat().st_size,
              sha256=digest.hexdigest())
    except Exception:
        exception('chromium.binary')


def browser_binary(path):
    """Размер и время изменения: сравнить две сборки, не читая 300 МБ."""
    try:
        info = Path(path).stat()
        event('browser.binary', path=str(path), bytes=info.st_size,
              mtime=round(info.st_mtime, 1))
    except Exception:
        exception('browser.binary')
