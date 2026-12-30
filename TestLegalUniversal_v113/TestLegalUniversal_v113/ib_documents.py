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
    "название документа": "document_type",
    "заголовок": "document_type",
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


def extract_ogp_request_block(text: str) -> str:
    """Return the latest complete IB→OGP petition block from a chat capture.

    A generic decree-answer selector must not decide which text belongs to
    this separate document type. Match complete marker lines directly, tolerate
    trailing spaces from copied chat text, and choose the last pair when the
    page contains prompt examples or older answer iterations.
    """
    raw = str(text or "")
    starts: list[tuple[int, int]] = []
    ends: list[tuple[int, int]] = []
    offset = 0
    for line in raw.splitlines(keepends=True):
        content = line.rstrip("\r\n").strip()
        if content == OGP_REQUEST_START:
            starts.append((offset, offset + len(line)))
        elif content == OGP_REQUEST_END:
            ends.append((offset, offset + len(line)))
        offset += len(line)
    if starts:
        _start, opening_end = starts[-1]
        closing = next((pair for pair in ends if pair[0] >= opening_end), None)
        return raw[_start:closing[1]].strip() if closing else ""

    # Some chat renderers prefix marker lines (for example, quote glyphs).
    # Exact sentinel search remains safe because a complete pair is required.
    opening = raw.rfind(OGP_REQUEST_START)
    if opening >= 0:
        closing = raw.find(OGP_REQUEST_END, opening + len(OGP_REQUEST_START))
        if closing >= 0:
            return raw[opening:closing + len(OGP_REQUEST_END)].strip()
    return ""

_DECREE_SECTION_RE = re.compile(
    r"^\s*(?:={2,}\s*)?(?:"
    r"ПОСТАНОВЛЕНИЕ[^\n]*"
    r"|УСТАНОВИЛ(?:А)?|ПОСТАНОВИЛ(?:А)?"
    r"):?[ \t]*(?:={2,})?\s*$",
    re.IGNORECASE | re.MULTILINE,
)


def contains_decree_structure(text: str) -> bool:
    """Detect decree-shaped section headings without parsing petition prose.

    Generic Government parsing is intentionally not used here: ordinary
    letters contain labels such as «Дата», «От» and «Подпись», which can
    populate default decree fields despite the text being a standalone
    petition. Only explicit decree sections block the IB petition renderer.
    """
    return bool(_DECREE_SECTION_RE.search(_clean(text)))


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
    criminal_case_number: str = ""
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
        """Request the next review step using the complete, unchanged source."""
        mode = _clean(self.action)
        if mode == "ROUTE_CLARIFICATION":
            task = (
                "Сначала задай сотруднику IB только один вопрос и остановись: "
                "«Материал уже официально переадресован/передан ОГП в IB на "
                "основании оформленного документа или IB только просит ОГП о "
                "передаче?» Не делай предположений, не печатай решение о "
                "принятии, ходатайство, постановление или план действий и не "
                "начинай работу по существу до ответа.")
        elif mode == "OGP_REFERRAL_REQUEST":
            task = (
                "Материал пока не передан в IB. Проверь приложенную базу на "
                "правовое основание, адресата и обязательные согласования для "
                "запроса/ходатайства о передаче. Если основание подтверждено, "
                "подготовь только проект просьбы и ожидай решения ОГП; если "
                "основание не подтверждено, задай уточнение и не создавай "
                "документ. Не открывай IB-производство и не начинай расследование.")
        else:
            task = (
                "Рассмотри этот полный исходный материал по этапам. Не требуй "
                "от оператора заранее устанавливать компетенцию, статус лица, "
                "иммунитет или ордер: установи доступное по материалам сам. "
                "Если для законного следующего действия не хватает фактов, "
                "выдай только нумерованные вопросы в блоке IB-УТОЧНЕНИЕ и "
                "остановись до ответов; неизвестное не додумывай. После "
                "уточнений оцени весь исходный текст и вынеси соответствующий "
                "документ IB, ссылаясь на приложенную актуальную правовую базу. "
                "Официальная передача из ОГП — отдельный входной статус, а не "
                "решение по существу обращения.")
        previous_rounds = _clean(self.clarification_answers)
        transition_gate = ""
        if (previous_rounds and mode not in {"ROUTE_CLARIFICATION",
                                             "OGP_REFERRAL_REQUEST"}
                and not re.search(
                    r"нужны ли (?:ещё |дополнительные )?(?:дальнейшие |следующие )?шаги после результата",
                    previous_rounds, re.IGNORECASE)):
            transition_gate = (
                "ОБЯЗАТЕЛЬНЫЙ КОНТРОЛЬ ПЕРЕХОДА: в текущий нумерованный блок "
                "IB-УТОЧНЕНИЕ включи один вопрос сотруднику IB: нужны ли ещё "
                "шаги после результата последнего действия или сведений "
                "достаточно для завершения. Не повторяй вопрос, если он уже "
                "закрыт в истории.")
        lines = [REQUEST_START,
                 f"Режим: {mode}",
                 f"Источник: {_clean(self.source)}",
                 f"Номер дела IB: {_clean(self.case_number) or 'не назначен'}",
                 (f"Номер уголовного дела, назначенный реестром: "
                  f"{_clean(self.criminal_case_number)}. Используй дословно; "
                  "не запрашивай номер повторно."
                  if _clean(self.criminal_case_number) else ""),
                 "Задача следующего этапа:", task,
                 transition_gate,
                 f"Раунд уточнения: {len([x for x in _clean(self.clarification_answers).split('===КОНЕЦ IB-УТОЧНЕНИЯ===') if x.strip()]) + 1}",
                 ""]
        if mode == "OGP_TRANSFERRED":
            lines.extend([f"ID официальной передачи: {_clean(self.transfer_id) or 'не указан'}",
                          "РЕШЕНИЕ ОГП О ПЕРЕДАЧЕ (учитывай как входной статус, не как решение по существу):",
                          _clean(self.transfer_document) or "текст документа передачи не приложен"])
        lines.extend(["", "ПОЛНЫЙ ИСХОДНЫЙ ТЕКСТ (не сокращать; учитывать целиком):",
                      _clean(self.original_text) or "не приложено"])
        if _clean(self.clarification_answers):
            lines.extend(["", "ПРЕДЫДУЩИЕ РАУНДЫ УТОЧНЕНИЯ (сохраняй вопросы и ответы, не повторяй закрытое):",
                          _clean(self.clarification_answers)])
        lines.extend(["", REQUEST_END])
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
        code = _clean(self.decision_code).upper()
        if code:
            return code == "INITIATE"
        text = " ".join(_clean(getattr(self, name, "")) for name in
                         ("decision_status", "reasoning", "resolution")).lower()
        if re.search(r"не\s+(?:начинать|начать|приступать|приступить|возбуждать|возбудить)",
                     text):
            return False
        return any(phrase in text for phrase in (
            "начать расследован", "начать досудебн", "приступить к расследован",
            "возбудить уголовное дело", "начать уголовное производство",
        ))

    def investigation_prerequisites_clear(self) -> bool:
        """Fail closed on unresolved legal facts reported by the AI itself.

        Operators are not asked to pre-classify immunity/competence. If the
        issued response still describes either as unknown, the document cannot
        authorize investigation; the next action is a clarification round.
        """
        unknown = ("не установлено", "не установлена", "не выяснено",
                   "неизвестно", "требует уточнения", "требует проверки",
                   "не подтверждена", "не подтверждено", "ожидает")
        competence = _clean(self.competence_analysis).casefold()
        immunity = _clean(self.immunity_and_order).casefold()
        if not competence or any(token in competence for token in unknown):
            return False
        no_immunity = any(token in immunity for token in (
            "иммунитета нет", "иммунитет отсутствует", "не обладает иммунитетом",
            "иммунитет не применяется", "иммунитет не распространяется",
            "иммунитет не предусмотрен", "иммунитет не требуется"))
        if no_immunity:
            return True
        has_immunity = any(token in immunity for token in (
            "иммунитет имеется", "иммунитет есть", "обладает иммунитетом",
            "иммунитет распространяется"))
        if not has_immunity or any(token in immunity for token in unknown):
            return False
        order_received = any(token in immunity for token in (
            "ai получен", "ai выдан", "ордер ai получен", "ордер ai выдан",
            "ордер получен", "ордер выдан"))
        order_placeholder = any(token in immunity for token in (
            "проект", "запрос направлен", "не получен", "не выдан", "ожидается"))
        return order_received and not order_placeholder

    def expected_type_for(self, source: str) -> str:
        if source == "ib_situation":
            return "постановление по ситуации"
        if source in {"ogp_transferred", "direct_report"}:
            return "постановление по обращению"
        return ""

    def type_matches_source(self, source: str) -> bool:
        """Validate supported source family without cataloguing printed titles.

        The route comes from the request/case source. `document_type` is the
        freely proposed title printed on the form and must not switch the
        workflow merely because its wording differs from a canonical phrase.
        """
        expected = self.expected_type_for(source)
        return bool(expected and _clean(self.document_type))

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
        """Return initials plus surname for the handwritten signature field."""
        raw = _clean(self.author)
        name = re.split(r"[,;(]", raw, maxsplit=1)[0]
        if re.fullmatch(r"(?:сотрудник|специальный агент|агент)(?:\s+ib)?",
                        name.strip(), re.IGNORECASE):
            return ""
        parts = re.findall(r"[A-Za-zА-Яа-яЁё][A-Za-zА-Яа-яЁё'’\-]*", name)
        if len(parts) >= 2:
            first, surname = parts[-2:]
            return f"{first[0].upper()}. {surname[:1].upper() + surname[1:]}"
        return parts[0] if parts else raw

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
