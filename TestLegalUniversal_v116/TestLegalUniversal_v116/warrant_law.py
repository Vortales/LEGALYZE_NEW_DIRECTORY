"""Order-request helpers without a static legal catalogue.

The current matter's attached normative PDFs are the sole authority for the
order type, grounds, powers, addressees and execution rules. This module only
provides neutral drafting guidance and checks basic request form.
"""
from __future__ import annotations

import re

WARRANT_TYPES: dict = {}
GOVERNOR_ONLY: tuple = ()
_CODE_RE = re.compile(r"\(([A-Z]{2,5})\)", re.IGNORECASE)
_CODE_BARE_RE = re.compile(r"\b([A-Z]{2,5})\b")
_NAME_RE = re.compile(r"\b([A-Z][A-Za-z]+(?:\s+[A-Z][A-Za-z]+){1,5})\b")
_NAME_TO_CODE: dict = {}
_ADDRESSEE_RE = re.compile(
    r"запросить\s+у\s+([A-ZА-ЯЁ][^,.;:\n]{3,120}?)(?:\s+выдач|\s+ордер)",
    re.IGNORECASE)


def warrant_type(code: str) -> dict:
    """No legal classification is cached; inspect the attached PDF."""
    return {}


def warrant_code_of(text: str) -> str:
    """Extract a label only; it does not establish legal status or powers."""
    raw = str(text or "")
    match = _CODE_RE.search(raw) or _CODE_BARE_RE.search(raw)
    return match.group(1).upper() if match else ""


def warrant_author_ok(code: str, addressee: str) -> bool:
    """Authority cannot be inferred without reading the current matter's PDF."""
    return False


def _addressee_of(points_text: str) -> str:
    match = _ADDRESSEE_RE.search(str(points_text or ""))
    return match.group(1).strip() if match else ""


def check_warrant_document(doc_type: str, points: list, facts: str = "") -> list:
    """Check structure only; legal validity must be verified against attached PDFs."""
    text = " ".join([str(doc_type or "")] + [str(p) for p in (points or [])]
                    + [str(facts or "")])
    if not text.strip():
        return ["Нет текста ордерной заявки для проверки."]
    issues = []
    if "запросить" not in text.lower():
        issues.append("Проверьте, что резолюция формулирует ходатайство о выдаче, а не утверждает, что ордер уже выдан.")
    if not _addressee_of(text):
        issues.append("Адресат ходатайства не указан. Его полномочия необходимо подтвердить нормативным PDF текущего дела.")
    issues.append("Статическая проверка не подтверждает вид ордера, основания, пределы, полномочия, порядок и условия исполнения. Сверьте их с нормативным PDF текущего дела; при отсутствии/нечитаемости PDF не делайте правовой вывод.")
    return issues


def warrant_request_block() -> str:
    """Universal drafting instructions for a request for an order."""
    return (
        "ОРДЕРНАЯ ЗАЯВКА — нормативные условия устанавливай только по PDF, "
        "реально приложенным к текущему делу. Из PDF определи точный вид "
        "ордера и его наименование, цель и пределы, основания, круг лиц и "
        "органов, уполномоченных запрашивать/выдавать и исполнять его, "
        "ограничения, особый порядок, обжалование, приостановление и отзыв. "
        "Не используй виды, статьи, условия или трактовки из памяти, примеров, "
        "прошлых документов либо статических справочников. Сохрани структуру "
        "документа: факты и подтверждённое основание; необходимость меры; "
        "просьба о конкретном действии, адресат, лицо и цель — только если "
        "это подтверждено PDF и материалами дела. Placeholder вида «статья X, "
        "часть Y» — только пример формата, замени данными PDF. Если PDF "
        "отсутствует, нечитаем или нужное положение не найдено, не угадывай "
        "ни вид, ни полномочия, ни основание: прямо укажи пробел и запроси "
        "нужный источник/проверку."
    )
