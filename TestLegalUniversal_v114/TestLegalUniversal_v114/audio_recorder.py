"""Microphone + default-speaker loopback capture and MP3 export."""
from __future__ import annotations

import inspect
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

import numpy as np

SAMPLE_RATE = 44_100
BLOCK_SIZE = 4096
MIC_GAIN = 1.2
SYSTEM_GAIN = 1.0


def mix_audio_frames(mic_frames, system_frames, mic_gain: float = MIC_GAIN,
                     system_gain: float = SYSTEM_GAIN):
    """Mix two mono streams, trim to the shorter stream, and peak-normalize."""
    if not mic_frames or not system_frames:
        raise ValueError("Не удалось получить звук и с микрофона, и с системного выхода")
    mic = np.concatenate([np.asarray(frame, dtype=np.float32).reshape(-1)
                          for frame in mic_frames]) * float(mic_gain)
    system = np.concatenate([np.asarray(frame, dtype=np.float32).reshape(-1)
                             for frame in system_frames]) * float(system_gain)
    length = min(mic.size, system.size)
    if length <= 0:
        raise ValueError("Аудиопоток оказался пустым")
    mixed = mic[:length] + system[:length]
    peak = float(np.max(np.abs(mixed))) if mixed.size else 0.0
    if peak > 1.0:
        mixed = mixed / peak
    return np.asarray(mixed, dtype=np.float32)


def _ffmpeg_cache_dir(static_ffmpeg_run) -> Path | None:
    """Return a writable per-user cache for static-ffmpeg when its API supports it."""
    try:
        import storage_paths
        platform_key = getattr(static_ffmpeg_run, "get_platform_key", None)
        platform_key = platform_key() if callable(platform_key) else sys.platform
        return Path(storage_paths.app_dir()) / "ffmpeg-cache" / str(platform_key)
    except Exception:
        return None


def _find_ffmpeg_file(value, static_ffmpeg_run, cache_dir=None) -> Path | None:
    """Resolve either an executable path or a package/cache directory to ffmpeg."""
    try:
        reported = Path(os.fspath(value))
    except (TypeError, ValueError):
        reported = Path("")

    exact = [reported]
    roots = []
    if reported.is_dir():
        roots.append(reported)
    else:
        roots.append(reported.parent)
    if cache_dir is not None:
        roots.append(Path(cache_dir))
    package_dir = getattr(static_ffmpeg_run, "SELF_DIR", "")
    if package_dir:
        package_dir = Path(package_dir)
        roots.extend((package_dir / "bin", package_dir))

    names = ("ffmpeg.exe", "ffmpeg")
    candidates = list(exact)
    for root in roots:
        candidates.extend(root / name for name in names)
        # static-ffmpeg versions use either bin/<platform>/ffmpeg[.exe] or
        # return the bin directory itself. Also cover the old package layout.
        for platform_name in ("win32", "linux", "linux_arm64", "darwin", "darwin_arm64"):
            candidates.extend(root / platform_name / name for name in names)
    for candidate in candidates:
        if candidate.is_file():
            return candidate

    # A returned bin directory can contain a platform subdirectory chosen by
    # static-ffmpeg. Search only the package/cache roots, not the whole app.
    for root in dict.fromkeys(roots):
        try:
            for name in names:
                found = next(root.rglob(name), None)
                if found is not None and found.is_file():
                    return found
        except OSError:
            continue
    return None


def _resolve_ffmpeg() -> str:
    """Return a usable FFmpeg path; recover from stale/misplaced package cache files."""
    try:
        from static_ffmpeg import run as static_ffmpeg_run
        getter = static_ffmpeg_run.get_or_fetch_platform_executables_else_raise
        cache_dir = _ffmpeg_cache_dir(static_ffmpeg_run)
        kwargs = {}
        try:
            parameters = inspect.signature(getter).parameters.values()
            if any(p.name == "download_dir" or p.kind == inspect.Parameter.VAR_KEYWORD
                   for p in parameters):
                kwargs["download_dir"] = str(cache_dir) if cache_dir else None
        except (TypeError, ValueError):
            # Some frozen Python callables do not expose a signature; use their
            # backwards-compatible no-argument API in that case.
            pass
        if kwargs and kwargs["download_dir"] is None:
            kwargs = {}
        ffmpeg, _ffprobe = getter(**kwargs)
        path = _find_ffmpeg_file(ffmpeg, static_ffmpeg_run, cache_dir)

        # A stale installed.crumb makes static-ffmpeg skip extraction even when
        # its executable has gone missing (common after interrupted packaging or
        # antivirus quarantine). Only remove the marker in our per-user cache,
        # then ask the library to populate that cache once more.
        marker = cache_dir / "installed.crumb" if cache_dir else None
        if path is None and marker is not None and marker.is_file() and kwargs:
            marker.unlink()
            ffmpeg, _ffprobe = getter(**kwargs)
            path = _find_ffmpeg_file(ffmpeg, static_ffmpeg_run, cache_dir)
    except Exception as exc:
        raise RuntimeError(
            f"Не удалось подготовить FFmpeg из static-ffmpeg: "
            f"{type(exc).__name__}: {exc}"
        ) from exc
    if path is None:
        reported = str(ffmpeg)
        raise RuntimeError(
            "static-ffmpeg не создал исполняемый файл ffmpeg: "
            f"{reported}. Проверены каталог пакета и пользовательский кэш "
            f"{cache_dir or '(не поддерживается этой версией пакета)'}. "
            "Перезапустите приложение с доступом к загрузке FFmpeg или проверьте, "
            "не удалил ли ffmpeg.exe антивирус."
        )
    return str(path)


class AudioRecordingSession:
    """Capture default microphone and default-speaker loopback in parallel."""

    def __init__(self, output_path: str | Path):
        self.output_path = Path(output_path)
        self.recording = False
        self._stop = threading.Event()
        self._mic_frames = []
        self._system_frames = []
        self._errors = []
        self._threads = []
        self._lock = threading.Lock()

    def start(self):
        try:
            import soundcard as sc
        except Exception as exc:
            # Include the underlying import failure in the GUI message.  The
            # old generic message hid whether SoundCard, cffi, or its native
            # backend was missing from a standalone build.
            detail = f"{type(exc).__name__}: {exc}"
            raise RuntimeError(
                f"Не удалось загрузить модуль SoundCard для записи ({detail})"
            ) from exc
        microphone = sc.default_microphone()
        speaker = sc.default_speaker()
        if microphone is None:
            raise RuntimeError("В Windows не найден микрофон по умолчанию")
        if speaker is None:
            raise RuntimeError("В Windows не найдено устройство вывода по умолчанию")
        try:
            loopback = sc.get_microphone(id=str(speaker.name), include_loopback=True)
        except Exception as exc:
            raise RuntimeError(f"Не удалось открыть системный loopback: {exc}") from exc
        if loopback is None:
            raise RuntimeError("Не удалось получить системный loopback микрофона")

        self._mic_frames.clear()
        self._system_frames.clear()
        self._errors.clear()
        self._stop.clear()
        self.recording = True
        self._threads = [
            threading.Thread(target=self._capture, args=(microphone, 1, self._mic_frames),
                             name="LegalyzeMicCapture", daemon=True),
            threading.Thread(target=self._capture, args=(loopback, 2, self._system_frames),
                             name="LegalyzeLoopbackCapture", daemon=True),
        ]
        try:
            for thread in self._threads:
                thread.start()
        except Exception:
            self.abort()
            raise

    def _capture(self, device, channels: int, destination: list):
        try:
            with device.recorder(samplerate=SAMPLE_RATE, channels=channels,
                                 blocksize=BLOCK_SIZE) as recorder:
                while not self._stop.is_set():
                    frame = np.asarray(
                        recorder.record(numframes=BLOCK_SIZE), dtype=np.float32)
                    if frame.ndim == 2:
                        frame = np.mean(frame, axis=1)
                    frame = frame.reshape(-1)
                    if frame.size:
                        destination.append(frame)
        except Exception as exc:
            with self._lock:
                self._errors.append(exc)
            self._stop.set()
            self.recording = False

    def abort(self):
        """Stop capture threads without encoding, for application shutdown."""
        self.recording = False
        self._stop.set()
        for thread in self._threads:
            if thread.is_alive():
                thread.join(timeout=3.0)

    def stop_and_save(self) -> Path:
        self.recording = False
        self._stop.set()
        for thread in self._threads:
            thread.join(timeout=15.0)
            if thread.is_alive():
                raise RuntimeError("Не удалось вовремя остановить аудиоустройство")
        if self._errors:
            raise RuntimeError(f"Ошибка захвата аудио: {self._errors[0]}")

        mixed = mix_audio_frames(self._mic_frames, self._system_frames)
        self.output_path.parent.mkdir(parents=True, exist_ok=True)
        wav_fd, wav_name = tempfile.mkstemp(prefix="legalyze_audio_", suffix=".wav",
                                            dir=str(self.output_path.parent))
        os.close(wav_fd)
        mp3_fd, mp3_name = tempfile.mkstemp(prefix="legalyze_audio_", suffix=".mp3",
                                            dir=str(self.output_path.parent))
        os.close(mp3_fd)
        wav_path = Path(wav_name)
        temp_mp3 = Path(mp3_name)
        try:
            import soundfile as sf
            sf.write(str(wav_path), mixed, SAMPLE_RATE, subtype="PCM_16")
            ffmpeg = _resolve_ffmpeg()
            result = subprocess.run(
                [ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
                 "-i", str(wav_path), "-vn", "-codec:a", "libmp3lame",
                 "-b:a", "192k", str(temp_mp3)],
                capture_output=True, text=True, timeout=180, check=False,
            )
            if result.returncode != 0 or not temp_mp3.is_file() or temp_mp3.stat().st_size <= 0:
                details = (result.stderr or "").strip()[-500:]
                raise RuntimeError("FFmpeg не создал MP3" + (f": {details}" if details else ""))
            os.replace(temp_mp3, self.output_path)
            return self.output_path
        finally:
            for path in (wav_path, temp_mp3):
                try:
                    path.unlink(missing_ok=True)
                except Exception:
                    pass
