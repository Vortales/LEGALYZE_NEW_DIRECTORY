"""Pure validation helpers for the isolated audio-upload path."""
from __future__ import annotations

import json
import re
import time


SUPPORTED_ATTACHMENT_EXTENSION_PATTERN = (
    r"mp3|pdf|txt|docx?|rtf|odt|xlsx?|csv|pptx?|png|jpe?g|gif|webp|zip|rar|7z|md|json"
)


def scope_js_attachment_extension_pattern(expression: str) -> str:
    """Bind the extension regex as a per-evaluation function parameter.

    Chrome Runtime.evaluate reuses one JavaScript execution context. A top-level
    `const` declaration would therefore collide on the second page probe.
    Function parameters are local to each invocation and remain safely reusable.
    """
    source = str(expression or "").strip()
    return (
        "(function(SUPPORTED_ATTACHMENT_EXTENSION_PATTERN) { return ("
        + source + "); })(" + json.dumps(SUPPORTED_ATTACHMENT_EXTENSION_PATTERN) + ")"
    )


def is_supported_attachment_filename(filename: str) -> bool:
    """Mirror the browser probe's filename-extension allowlist for regression tests."""
    return bool(re.fullmatch(
        rf".+\.(?:{SUPPORTED_ATTACHMENT_EXTENSION_PATTERN})",
        str(filename or "").strip(), re.IGNORECASE,
    ))


def retry_composer_probe(probe, attempts: int = 3, delay: float = 0.35,
                         sleep=time.sleep) -> tuple[dict, int]:
    """Retry transient CDP/composer probe failures a small bounded number of times."""
    attempts = max(1, min(int(attempts), 5))
    result = {}
    for attempt in range(1, attempts + 1):
        try:
            observed = probe()
            result = observed if isinstance(observed, dict) else {}
        except Exception:
            result = {}
        if result.get("probe_ok"):
            return result, attempt
        if attempt < attempts:
            sleep(max(0.0, float(delay)))
    return result, attempts


def normalized_names(names) -> set[str]:
    return {str(name).strip().casefold() for name in (names or []) if str(name).strip()}


def unexpected_attachment_names(names, expected) -> list[str]:
    """Return visible names that are not part of the explicitly allowed set."""
    allowed = normalized_names(expected)
    found = {}
    for raw in names or []:
        display = str(raw or "").strip()
        if display and display.casefold() not in allowed:
            found.setdefault(display.casefold(), display)
    return sorted(found.values(), key=str.casefold)


def attachment_names_match(names, expected) -> bool:
    return normalized_names(names) == normalized_names(expected)


def exact_filename_count(state, filename: str) -> int:
    """Count exact current-composer chips matching filename (not substrings)."""
    wanted = str(filename or "").strip().casefold()
    chips = (state or {}).get("chips", []) or []
    count = sum(1 for chip in chips
                if str((chip or {}).get("name") or "").strip().casefold() == wanted)
    if count:
        return count
    # `names` is populated only for visible, non-error, non-uploading cards.
    # It is scoped to the active composer, so it is safe as a ready-chip fallback.
    return sum(1 for name in (state or {}).get("names", []) or []
               if str(name or "").strip().casefold() == wanted)


def audio_attachment_status(state, filename: str) -> dict:
    """Resolve only the requested file's current-composer chip state.

    A generic composer spinner/error may belong to a different attachment and
    must never block or fail confirmation of this exact filename. When the
    chip itself has no readable label, `names` is the ready-only scoped list.
    """
    state = state if isinstance(state, dict) else {}
    wanted = str(filename or "").strip().casefold()
    matching = [chip for chip in (state.get("chips") or [])
                if isinstance(chip, dict)
                and str(chip.get("name") or "").strip().casefold() == wanted]
    if matching:
        error = any(bool(chip.get("error")) for chip in matching)
        uploading = any(bool(chip.get("uploading")) for chip in matching)
        return {
            "count": len(matching),
            "uploading": uploading,
            "error": error,
            "ready": not error and not uploading,
            "source": "named-chip",
        }
    count = sum(1 for name in (state.get("names") or [])
                if str(name or "").strip().casefold() == wanted)
    return {
        "count": count,
        "uploading": False,
        "error": False,
        "ready": count > 0,
        "source": "ready-name-list" if count else "not-found",
    }


def normalize_input_probe(value) -> dict:
    """Allowlist file-input telemetry; never return names or page-provided text."""
    data = value if isinstance(value, dict) else {}

    def count(key):
        raw = data.get(key)
        if type(raw) is not int:
            return 0
        return max(0, min(raw, 1000))

    return {
        "probe_ok": bool(data.get("probe_ok")),
        "file_input_count": count("file_input_count"),
        "inputs_with_files": count("inputs_with_files"),
        "files_selected": count("files_selected"),
        "target_file_count": count("target_file_count"),
    }
