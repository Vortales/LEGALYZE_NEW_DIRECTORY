"""IB request/document data and strict AI block parser; no IAD/ID mutations."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date
import re
from typing import Any

import ib_case

REQUEST_START = "===ЗАЯВКА IB==="
REQUEST_END = "===КОНЕЦ ЗАЯВКИ IB==="
DOCUMENT_START = "===ПОСТАНОВЛЕНИЕ IB==="
DOCUMENT_END = "===КОНЕЦ ПОСТАНОВЛЕНИЯ IB==="
CLARIFY_START = "===IB-УТОЧНЕНИЕ==="
CLARIFY_END = "===КОНЕЦ IB-УТОЧНЕНИЯ==="
OGP_REQUEST_START = "===IB-ЗАПРОС ОГП==="
OGP_REQUEST_END = "===КОНЕЦ IB-ЗАПРОСА ОГП==="

LABELS = {
    "вид документа": "document_type",
    "код решения": "decision_code",
    "код основания отказа": "refusal_ground",
    "статус решения": "decision_status",
    "номер дела ib": "case_number",
    "номер документа": "document_number",
    "дата": "document_date",
    "должностное лицо": "author",
    "предмет и источник материала": "source_summary",
    "установленные обстоятельства": "facts",
    "оценка компетенции и подследственности": "competence_analysis",
    "статус иммунитета и ордер": "immunity_and_order",
    "вопросы и ответы уточнения": "clarifications",
    "правовое обоснование по приложенной базе": "legal_basis",
    "мотивировка": "reasoning",
    "постановил": "resolution",
    "адресат и порядок передачи": "recipient_and_route",
    "согласование руководства": "leadership_approval",
    "порядок уведомления и обжалования": "notice_and_appeal",
    "приложения": "attachments",
    "адресат": "recipient",
    "предмет и происхождение материала": "source_summary",
    "просьба": "request",
    "обоснование по приложенной базе": "legal_basis",
}


def _clean(value: Any) -> str:
    return str(value or "").replace("\r\n", "\n").replace("\r", "\n").strip()


def _marker_block(text: str, start: str, end: str) -> str:
    text = _clean(text)
    start_at = text.find(start)
    if start_at < 0:
        return ""
    start_at += len(start)
    end_at = text.find(end, start_at)
    if end_at < 0:
        return ""
    return text[start_at:end_at].strip()


def _parse_labels(block: str) -> dict[str, str]:
    rows = block.splitlines()
    values: dict[str, list[str]] = {}
    current = ""
    for raw in rows:
        line = raw.strip()
        if not line:
            if current:
                values[current].append("")
            continue
        key, sep, value = line.partition(":")
        normalized = re.sub(r"\s+", " ", key.strip().lower())
        field_name = LABELS.get(normalized) if sep else None
        if field_name:
            current = field_name
            values.setdefault(current, []).append(value.strip())
        elif current:
            values[current].append(line)
    return {key: "\n".join(parts).strip() for key, parts in values.items()}


@dataclass
class IBRequest:
    action: str
    source: str
    original_text: str
    case_number: str = ""
    applicant: str = ""
    subject: str = ""
    subject_department: str = ""
    situation: str = ""
    transfer_document: str = ""
    original_document: str = ""
    transfer_id: str = ""
    immunity: str = ib_case.IMMUNITY_UNKNOWN
    ai_order: str = ""
    ai_order_verified: bool = False
    competence_note: str = ""
    clarification_answers: str = ""
    leadership_approval: str = ""
    recipient: str = ""
    legal_route: str = ""
    refusal_ground: str = ""
    created_at: str = field(default_factory=lambda: date.today().strftime("%d.%m.%Y"))

    def to_chat_txt(self) -> str:
        lines = [REQUEST_START,
                 f"Режим: {_clean(self.action)}",
                 f"Источник: {_clean(self.source)}",
                 f"Номер дела IB: {_clean(self.case_number) or 'не назначен'}",
                 f"Заявитель / сотрудник IB: {_clean(self.applicant) or 'не указано'}",
                 f"Лицо и ведомство: {_clean(self.subject) or 'не установлено'}; "
                 f"{_clean(self.subject_department) or 'не установлено'}",
                 f"Статус иммунитета: {_clean(self.immunity)}",
                 f"Ордер AI: {_clean(self.ai_order) or 'не представлен'}; "
                 f"проверен и получен: {'да' if self.ai_order_verified else 'нет'}",
                 f"Компетенция IB предварительно подтверждена: {_clean(self.competence_note) or 'не установлено'}",
                 f"Документ передачи ОГП: {_clean(self.transfer_document) or 'не представлен'}",
                 f"Исходный документ обращения: {_clean(self.original_document) or 'не представлен'}",
                 f"Идентификатор передачи: {_clean(self.transfer_id)}",
                 f"Компетенция / маршрут: {_clean(self.competence_note) or 'требует проверки'}",
                 f"Адресат: {_clean(self.recipient) or 'не определён'}",
                 f"Предполагаемый правовой маршрут: {_clean(self.legal_route) or 'требует проверки'}",
                 f"Согласование руководства IB: {_clean(self.leadership_approval) or 'не указано'}",
                 f"Основание отказа (если применимо): {_clean(self.refusal_ground) or 'не заявлено'}",
                 "",
                 "Исходное обращение / сообщение:", _clean(self.original_text) or "не приложено",
                 "",
                 "Описание ситуации IB:", _clean(self.situation) or "не указано",
                 "",
                 "Ответы на отдельные уточнения:",
                 _clean(self.clarification_answers) or "ещё не получены",
                 REQUEST_END]
        return "\n".join(lines)


@dataclass
class IBDocument:
    document_type: str = "Постановление IB"
    decision_code: str = ""
    refusal_ground: str = ""
    decision_status: str = ""
    case_number: str = ""
    document_number: str = ""
    document_date: str = field(default_factory=lambda: date.today().strftime("%d.%m.%Y"))
    author: str = ""
    source_summary: str = ""
    facts: str = ""
    competence_analysis: str = ""
    immunity_and_order: str = ""
    clarifications: str = ""
    legal_basis: str = ""
    reasoning: str = ""
    resolution: str = ""
    recipient_and_route: str = ""
    leadership_approval: str = ""
    notice_and_appeal: str = ""
    attachments: str = ""
    vedomstvo: str = "Федеральное Расследовательское Бюро"
    podrazdelenie: str = "Intelligence Branch"
    created_at: float = 0.0
    raw_answer: str = ""

    @classmethod
    def from_response(cls, text: str, request: IBRequest | None = None) -> "IBDocument | None":
        block = _marker_block(text, DOCUMENT_START, DOCUMENT_END)
        if not block:
            return None
        fields = _parse_labels(block)
        doc = cls(**{key: fields[key] for key in LABELS.values()
                     if key in fields and key in cls.__dataclass_fields__})
        if request:
            doc.case_number = doc.case_number or request.case_number
            doc.author = doc.author or request.applicant
            doc.source_summary = doc.source_summary or request.original_text[:700]
            doc.clarifications = doc.clarifications or request.clarification_answers
        doc.raw_answer = block
        return doc

    def missing_fields(self) -> list[str]:
        required = ("document_type", "decision_code", "decision_status",
                    "document_number", "document_date", "author",
                    "facts", "competence_analysis", "reasoning", "resolution")
        return [name for name in required if not _clean(getattr(self, name, ""))]

    def decision_valid(self) -> bool:
        code = _clean(self.decision_code).upper()
        if code == "REFUSE":
            return ib_case.refusal_ground_allowed(self.refusal_ground)
        if code == "TRANSFER":
            return bool(_clean(self.recipient_and_route)
                        and _clean(self.leadership_approval))
        if code in {"WAITING_OGP", "WAITING_AI", "WAITING_LEADERSHIP",
                    "WAITING_REVIEW", "INITIATE", "CLARIFY", "INFO"}:
            return True
        return False

    def proposes_investigation(self) -> bool:
        if _clean(self.decision_code).upper() == "INITIATE":
            return True
        text = " ".join(_clean(getattr(self, name, "")) for name in
                         ("decision_status", "reasoning", "resolution")).lower()
        return any(phrase in text for phrase in (
            "начать расследован", "начать досудебн", "приступить к расследован",
            "возбудить уголовное дело", "начать уголовное производство",
        ))

    def expected_type_for(self, source: str) -> str:
        if source == "ib_situation":
            return "постановление по ситуации"
        if source in {"ogp_transferred", "direct_report"}:
            return "постановление по обращению"
        return ""

    def type_matches_source(self, source: str) -> bool:
        expected = self.expected_type_for(source)
        actual = _clean(self.document_type).casefold()
        return bool(expected and actual == expected)

    def preamble(self) -> str:
        fields = [self.vedomstvo, self.podrazdelenie,
                  f"№ {self.document_number}" if self.document_number else "",
                  self.document_date]
        return "\n".join(item for item in fields if _clean(item))

    def document_title(self) -> str:
        return _clean(self.document_type) or "Постановление IB"

    def facts_text(self) -> str:
        return _clean(self.facts)

    def decision_points(self) -> list[str]:
        rows = [row.strip(" •-\t") for row in _clean(self.resolution).splitlines()]
        rows = [row for row in rows if row]
        if len(rows) == 1 and ";" in rows[0]:
            rows = [part.strip() for part in rows[0].split(";") if part.strip()]
        return rows or ["Решение не сформировано: резолютивная часть отсутствует."]

    def basis_text(self) -> str:
        return _clean(self.legal_basis)

    def signature(self) -> str:
        return _clean(self.author)

    def get(self, key: str, default: str = "") -> str:
        return _clean(getattr(self, key, default))

    def to_dict(self) -> dict:
        return asdict(self)

    def to_chat_txt(self) -> str:
        fields = asdict(self)
        rows = [DOCUMENT_START]
        for key, value in fields.items():
            if key in {"raw_answer", "created_at", "vedomstvo", "podrazdelenie"}:
                continue
            label = key.replace("_", " ").capitalize()
            if _clean(value):
                rows.append(f"{label}: {_clean(value)}")
        rows.append(DOCUMENT_END)
        return "\n".join(rows)


def extract_clarification(text: str) -> list[str]:
    block = _marker_block(text, CLARIFY_START, CLARIFY_END)
    if not block:
        return []
    return [line.strip() for line in block.splitlines() if line.strip()]


def extract_ogp_request(text: str) -> dict[str, str] | None:
    block = _marker_block(text, OGP_REQUEST_START, OGP_REQUEST_END)
    return _parse_labels(block) if block else None
