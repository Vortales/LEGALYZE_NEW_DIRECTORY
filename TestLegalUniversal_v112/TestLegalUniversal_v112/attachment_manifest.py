"""Helpers for file-only Google AI requests in v96."""
from __future__ import annotations

import os
import threading
from pathlib import Path

MAX_CHAT_FILES = 10
TASK_BODY_MARKER = "\n\n--- ЗАДАНИЕ / ТЕКСТ ФАЙЛА ---\n"
MESSAGE_SECTION_MARKER = "ТЕКСТ СООБЩЕНИЯ, РАНЬШЕ ВСТАВЛЯВШЕГОСЯ В ЧАТ:\n"
CONTEXT_LINK_MARKER = "--- СВЯЗЬ С ЗАЯВКОЙ LEGALYZE ---"


class AttachmentAttemptLedger:
    """Permit one automatic injection per file snapshot until a fresh chat."""

    def __init__(self):
        self._lock = threading.Lock()
        self._attempted = set()

    @staticmethod
    def _key(path):
        p = Path(path)
        try:
            p = p.resolve(strict=False)
        except Exception:
            p = p.absolute()
        return os.path.normcase(str(p))

    def claim_paths(self, paths):
        claimed = []
        with self._lock:
            for path in paths or []:
                if not path:
                    continue
                key = self._key(path)
                if key not in self._attempted:
                    self._attempted.add(key)
                    claimed.append(path)
        return claimed

    def release_paths(self, paths):
        """Allow a confirmed-missing attachment to be injected again."""
        released = 0
        with self._lock:
            for path in paths or []:
                if not path:
                    continue
                key = self._key(path)
                if key in self._attempted:
                    self._attempted.remove(key)
                    released += 1
        return released

    def reset(self):
        with self._lock:
            released = len(self._attempted)
            self._attempted.clear()
            return released

    def has_attempted(self):
        with self._lock:
            return bool(self._attempted)


def unique_paths(paths):
    """Return unique absolute file paths, preserving the requested order."""
    result, seen = [], set()
    for value in paths or []:
        if not value:
            continue
        path = Path(value)
        try:
            key = os.path.normcase(str(path.resolve(strict=False)))
        except Exception:
            key = os.path.normcase(str(path.absolute()))
        if key not in seen:
            result.append(path)
            seen.add(key)
    return result


def build_linked_request_text(*, request_name, request_body, message_text="",
                              appeal_path=None, instruction_paths=(),
                              pdf_path=None, template_path=None):
    """Build an attached task file with explicit reading order and cross-links.

    `message_text` is copied into this file as the former chat message. No prompt
    text needs to be typed into the chat composer.
    """
    body = str(request_body or "").strip()
    if TASK_BODY_MARKER in body:
        body = body.split(TASK_BODY_MARKER, 1)[1].strip()
    ordered = [request_name]
    if appeal_path:
        ordered.append(Path(appeal_path).name)
    ordered.extend(Path(p).name for p in instruction_paths or [] if p)
    if pdf_path:
        ordered.append(Path(pdf_path).name)
    if template_path:
        ordered.append(Path(template_path).name)
    ordered = list(dict.fromkeys(name for name in ordered if name))

    lines = [
        "ЗАДАНИЕ ДЛЯ ИИ — ЧИТАТЬ ВЛОЖЕНИЯ В УКАЗАННОМ ПОРЯДКЕ",
        "",
        "Сначала прочитай этот файл целиком. Все указания, которые раньше",
        "передавались коротким сообщением в поле чата, находятся ниже в разделе",
        "«ТЕКСТ СООБЩЕНИЯ»; отдельного текстового сообщения от программы не будет.",
        "",
        "ПОРЯДОК ЧТЕНИЯ И СВЯЗИ ФАЙЛОВ:",
    ]
    for index, name in enumerate(ordered, 1):
        if index == 1:
            role = "этот файл: короткое сообщение и полный текст заявки"
        elif appeal_path and name == Path(appeal_path).name:
            role = "описание ситуации/обращения; использовать как фактический материал"
        elif name == "ЗБ.pdf":
            role = "общая законодательная база; обязательный источник права для каждого режима"
        elif name == "РОГП.pdf":
            role = "регламент ОГП; применять только к приложенному этапу проверки регламента или первичной проверке обращения Government"
        elif name in {"УFIB.pdf", "УLSCSD.pdf", "УLSPD.pdf"}:
            role = "ведомственный устав; применять только к соответствующему ведомству и вместе с общей базой"
        elif pdf_path and name == Path(pdf_path).name:
            role = "промт и общие правила; применять с учётом более конкретных вложений"
        elif template_path and name == Path(template_path).name:
            role = "шаблон/требования к форме результата"
        elif Path(name).suffix.lower() == ".pdf":
            role = "дополнительный законодательный источник; применять только к указанному ведомству или этапу"
        else:
            role = "функциональные инструкции проекта; учитывать до применения заявки"
        lines.append(f"{index}. [{name}]({name}) — {role}.")
    lines.extend([
        "",
        "Читай вложения в указанном порядке и применяй каждый только в его",
        "области: заявка задаёт задачу, этап, факты и формат; функциональные",
        "инструкции — процесс; приложенные законодательные PDF — источник права.",
        "Дополнительный устав или регламент не распространяй на другие ведомства",
        "или этапы. Не считай имена файлов заменой их содержимого.",
        "",
        "ТЕКСТ СООБЩЕНИЯ, РАНЬШЕ ВСТАВЛЯВШЕГОСЯ В ЧАТ:",
        str(message_text or "").strip() or "Отдельного короткого сообщения нет; выполни полный текст заявки ниже.",
        TASK_BODY_MARKER,
        body or str(message_text or "").strip(),
        "",
    ])
    return "\n".join(lines)


def extract_message_text(content):
    text = str(content or "")
    if MESSAGE_SECTION_MARKER not in text or TASK_BODY_MARKER not in text:
        return ""
    return text.split(MESSAGE_SECTION_MARKER, 1)[1].split(TASK_BODY_MARKER, 1)[0].strip()


def write_linked_request(path, *, message_text="", request_body="",
                         appeal_path=None, instruction_paths=(),
                         pdf_path=None, template_path=None):
    """Write/rewrite the request file idempotently and return its content."""
    path = Path(path)
    prior = str(request_body or "")
    if not message_text:
        message_text = extract_message_text(prior)
    content = build_linked_request_text(
        request_name=path.name,
        request_body=prior,
        message_text=message_text,
        appeal_path=appeal_path,
        instruction_paths=instruction_paths,
        pdf_path=pdf_path,
        template_path=template_path,
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return content


def link_context_file(path, request_path):
    """Add a backlink/order note to a companion situation text file."""
    path, request_path = Path(path), Path(request_path)
    if not path.is_file() or path.resolve() == request_path.resolve():
        return False
    try:
        body = path.read_text(encoding="utf-8")
    except Exception:
        return False
    if CONTEXT_LINK_MARKER in body:
        body = body.split(CONTEXT_LINK_MARKER, 1)[1].lstrip()
    prefix = (
        f"{CONTEXT_LINK_MARKER}\n"
        f"Сначала прочитай связанную заявку «[{request_path.name}]({request_path.name})»; "
        "затем используй этот файл как описание фактов.\n\n"
    )
    path.write_text(prefix + body, encoding="utf-8")
    return True


def validate_file_count(paths, limit=MAX_CHAT_FILES):
    """Raise a readable ValueError when the unique outgoing set exceeds limit."""
    unique = unique_paths(paths)
    if len(unique) > int(limit):
        raise ValueError(f"file_limit_exceeded:{len(unique)}:{int(limit)}")
    return unique
