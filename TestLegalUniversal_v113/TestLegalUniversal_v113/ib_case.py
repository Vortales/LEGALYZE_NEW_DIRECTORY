"""Isolated IB case model and routing guards.

This module deliberately does not share IAD/ID or Government case stores. It
models workflow state only; legal criteria and document wording are supplied
from the current attached legal layer through the IB instruction file.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
import os
from pathlib import Path
import re
import tempfile
import time
from typing import Any


SOURCE_UNCONFIRMED = "route_unconfirmed"
SOURCE_OGP_TRANSFERRED = "ogp_transferred"
SOURCE_OGP_PENDING = "ogp_pending"
SOURCE_DIRECT = "direct_report"
SOURCE_SITUATION = "ib_situation"

STATUS_WAITING_OGP = "waiting_ogp"
STATUS_WAITING_AI = "waiting_ai"
STATUS_WAITING_REVIEW = "waiting_review"
STATUS_OPEN = "open"
STATUS_WAITING_LEADERSHIP = "waiting_leadership"
STATUS_TRANSFERRED = "transferred"
STATUS_REFUSED = "refused"
STATUS_CLOSED = "closed"

IMMUNITY_YES = "yes"
IMMUNITY_NO = "no"
IMMUNITY_UNKNOWN = "unknown"

REFUSAL_GROUNDS = frozenset({
    "no_event",
    "no_composition",
    "limitation_expired",
    "no_required_complaint",
})


def _text(value: Any) -> str:
    return str(value or "").strip()


def _safe_id(value: Any) -> str:
    text = re.sub(r"[^A-Za-z0-9_.-]+", "_", _text(value))
    return text[:100].strip("._-")


def classify_initial_route(*, source: str, original_text: str,
                            transfer_document: str = "",
                            ogp_request_document: str = "") -> dict:
    """Return a non-authoritative intake state without inventing jurisdiction.

    OGP's not-yet-issued decision remains pending; an internal request to OGP
    is not treated as a transfer. A received transfer requires its source
    document before an IB case can be opened.
    """
    source = _text(source)
    original = _text(original_text)
    transfer = _text(transfer_document)
    if not original:
        return {"ok": False, "status": "invalid", "reason": "missing_original"}
    if source == SOURCE_UNCONFIRMED:
        return {"ok": True, "status": STATUS_WAITING_REVIEW,
                "case_may_open": False, "reason": "route_unconfirmed",
                "question": ("Материал уже официально передан ОГП в IB "
                             "на основании оформленного документа или IB "
                             "только просит ОГП о передаче?")}
    if source == SOURCE_OGP_PENDING:
        status = STATUS_WAITING_OGP
        if ogp_request_document:
            return {"ok": True, "status": status, "case_may_open": False,
                    "request_document": _text(ogp_request_document)}
        return {"ok": True, "status": status, "case_may_open": False,
                "request_document": ""}
    if source == SOURCE_OGP_TRANSFERRED:
        if not transfer:
            return {"ok": False, "status": "invalid",
                    "reason": "missing_transfer_document"}
        return {"ok": True, "status": STATUS_OPEN, "case_may_open": True,
                "transfer_document": transfer}
    if source in (SOURCE_DIRECT, SOURCE_SITUATION):
        return {"ok": True, "status": STATUS_OPEN, "case_may_open": True}
    return {"ok": False, "status": "invalid", "reason": "unknown_source"}


def investigation_gate(*, source: str, competence: bool | None,
                       immunity: str, ai_order: str = "",
                       ai_order_verified: bool = False) -> dict:
    """Only a material not yet formally transferred by OGP is a hard gate.

    Competence, subject status, immunity and any required authorization are
    questions for the staged review and clarification rounds. Requiring the
    operator to know those facts before the first review was a workflow dead
    end: unknown facts should lead to a request for clarification, not prevent
    the full source material from being assessed.
    """
    source = _text(source)
    if source == SOURCE_UNCONFIRMED:
        return {"allowed": False, "status": STATUS_WAITING_REVIEW,
                "reason": "route_unconfirmed"}
    if source == SOURCE_OGP_PENDING:
        return {"allowed": False, "status": STATUS_WAITING_OGP,
                "reason": "formal_ogp_transfer_required"}
    return {"allowed": True, "status": STATUS_OPEN,
            "reason": "review_facts_in_stages"}


def refusal_ground_allowed(ground: str) -> bool:
    """Article-73 ground validation; lack of competence is not a ground."""
    return _text(ground).lower() in REFUSAL_GROUNDS


def transfer_out_gate(*, recipient: str, legal_route: str,
                      leadership_approved: bool) -> dict:
    """Require a concrete recipient/route and IB leadership approval."""
    placeholders = {"не указано", "не указан", "не определено", "не определён",
                    "не требуется", "не установлено", "требует проверки",
                    "unknown", "tbd", "n/a"}
    recipient_text = _text(recipient).casefold()
    route_text = _text(legal_route).casefold()
    if not recipient_text or recipient_text in placeholders:
        return {"allowed": False, "status": STATUS_WAITING_REVIEW,
                "reason": "recipient_not_selected"}
    if not route_text or route_text in placeholders:
        return {"allowed": False, "status": STATUS_WAITING_REVIEW,
                "reason": "legal_route_not_verified"}
    if not leadership_approved:
        return {"allowed": False, "status": STATUS_WAITING_LEADERSHIP,
                "reason": "ib_leadership_approval_required"}
    return {"allowed": True, "status": STATUS_TRANSFERRED, "reason": "ready"}


@dataclass
class IBCase:
    number: str
    source: str
    source_text: str
    criminal_case_number: str = ""
    subject: str = ""
    subject_department: str = ""
    immunity: str = IMMUNITY_UNKNOWN
    competence: bool | None = None
    ai_order: str = ""
    ai_order_verified: bool = False
    original_document: str = ""
    transfer_document: str = ""
    status: str = STATUS_WAITING_REVIEW
    outcome: str = ""
    refusal_ground: str = ""
    transfer_recipient: str = ""
    transfer_legal_route: str = ""
    leadership_approved: bool = False
    transfer_document_path: str = ""
    transfer_id: str = ""
    documents: list[dict] = field(default_factory=list)
    # Separate criminal/administrative productions linked to this IB case.
    # They never consume or reorder this case's document sequence.
    production_refs: list[dict] = field(default_factory=list)
    clarification_answers: list[dict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)

    def __post_init__(self) -> None:
        self.number = _text(self.number)
        self.source = _text(self.source)
        self.source_text = _text(self.source_text)
        self.immunity = _text(self.immunity).lower() or IMMUNITY_UNKNOWN
        self.transfer_id = _safe_id(self.transfer_id)
        if self.outcome == "refuse" and not refusal_ground_allowed(self.refusal_ground):
            self.outcome = ""
            self.refusal_ground = ""

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: dict | None) -> "IBCase":
        data = payload if isinstance(payload, dict) else {}
        allowed = set(cls.__dataclass_fields__)
        values = {key: value for key, value in data.items() if key in allowed}
        values["documents"] = [dict(row) for row in (data.get("documents") or [])
                                if isinstance(row, dict)]
        values["production_refs"] = [
            dict(row) for row in (data.get("production_refs") or [])
            if isinstance(row, dict)]
        values["clarification_answers"] = [
            dict(row) for row in (data.get("clarification_answers") or [])
            if isinstance(row, dict)]
        values["notes"] = [str(row) for row in (data.get("notes") or [])]
        return cls(**values)

    def can_begin_investigation(self) -> dict:
        return investigation_gate(source=self.source, competence=self.competence,
                                  immunity=self.immunity, ai_order=self.ai_order,
                                  ai_order_verified=self.ai_order_verified)

    def add_document(self, row: dict) -> bool:
        """Append once by stable id; repeated answer polls cannot duplicate."""
        row = dict(row or {})
        doc_id = _safe_id(row.get("id"))
        if not doc_id or any(_safe_id(item.get("id")) == doc_id
                             for item in self.documents):
            return False
        row["id"] = doc_id
        self.documents.append(row)
        self.updated_at = time.time()
        return True

    def add_production_ref(self, reference: dict) -> bool:
        """Add a linked independent production without changing IB document order."""
        row = dict(reference or {})
        production_id = _safe_id(row.get("production_id"))
        source_episode_id = _text(row.get("source_episode_id"))
        production_type = _text(row.get("production_type"))
        production_number = _text(row.get("production_number"))
        if not all((production_id, source_episode_id, production_type,
                    production_number)):
            return False
        if any(_safe_id(old.get("production_id")) == production_id
               for old in self.production_refs):
            return False
        row["production_id"] = production_id
        self.production_refs.append(row)
        self.updated_at = time.time()
        return True

    def answer_clarification_for_production(self, round_index: int,
                                            question_id: str, answer: str) -> bool:
        """Persist an explicit operator answer before branching from IB."""
        answer_text = _text(answer)
        question_key = _text(question_id)
        if round_index < 0 or not question_key or not answer_text:
            return False
        for row in self.clarification_answers:
            try:
                same_round = int(row.get("round_index", -1)) == int(round_index)
            except (TypeError, ValueError):
                continue
            if same_round and _text(row.get("question_id")) == question_key:
                return False
        self.clarification_answers.append({
            "round_index": int(round_index), "question_id": question_key,
            "answer": answer_text, "answered_at": time.time(),
        })
        self.updated_at = time.time()
        return True

    def finalize_transfer(self, document_path: str) -> bool:
        """Mark transferred only after the single transfer file is on disk."""
        path = Path(_text(document_path))
        if self.status == STATUS_TRANSFERRED:
            return False
        if not path.is_file():
            return False
        if not transfer_out_gate(recipient=self.transfer_recipient,
                                 legal_route=self.transfer_legal_route,
                                 leadership_approved=self.leadership_approved)["allowed"]:
            self.status = STATUS_WAITING_LEADERSHIP if not self.leadership_approved \
                else STATUS_WAITING_REVIEW
            self.updated_at = time.time()
            return False
        if not self.transfer_id:
            self.transfer_id = f"{self.number}-transfer"
        self.transfer_document_path = str(path)
        self.status = STATUS_TRANSFERRED
        self.outcome = "transfer"
        self.add_document({"id": self.transfer_id, "kind": "transfer",
                           "path": str(path)})
        self.updated_at = time.time()
        return True


class IBCaseStore:
    """Separate, atomic JSON store for IB matters."""

    def __init__(self, root: str | Path):
        self.root = Path(root) / "cases_ib"
        self.root.mkdir(parents=True, exist_ok=True)

    def _case_path(self, number: str) -> Path:
        safe = _safe_id(number)
        if not safe:
            raise ValueError("empty IB case number")
        return self.root / safe / "case.json"

    def next_number(self) -> str:
        top = 0
        for path in self.root.glob("IB-*/case.json"):
            match = re.search(r"(\d+)$", path.parent.name)
            if match:
                top = max(top, int(match.group(1)))
        return f"IB-{top + 1:04d}"

    def find_by_transfer(self, transfer_id: str) -> IBCase | None:
        transfer_id = _safe_id(transfer_id)
        if not transfer_id:
            return None
        for path in self.root.glob("IB-*/case.json"):
            case = self.load(path.parent.name)
            if case and case.transfer_id == transfer_id:
                return case
        return None

    def reserve_criminal_case_number(self, case: IBCase, confirmed: str = "") -> str:
        """Use the same neutral number registry while keeping IB storage separate."""
        import criminal_case_numbers
        confirmed = (str(confirmed or "").strip()
                    or str(getattr(case, "criminal_case_number", "") or "").strip()
                    or criminal_case_numbers.confirmed_from_text(
                        case.source_text, case.original_document,
                        case.transfer_document, "\n".join(case.notes)))
        number = criminal_case_numbers.reserve(
            criminal_case_numbers.registry_root(),
            route=case.source or "ib", case_id=case.number,
            confirmed=confirmed)
        case.criminal_case_number = number
        self.save(case)
        return number

    def list_cases(self) -> list[IBCase]:
        cases = []
        for path in self.root.glob("IB-*/case.json"):
            case = self.load(path.parent.name)
            if case:
                cases.append(case)
        return sorted(cases, key=lambda case: case.created_at, reverse=True)

    def create(self, *, source: str, source_text: str, transfer_id: str = "",
               **fields) -> tuple[IBCase, bool]:
        existing = self.find_by_transfer(transfer_id) if transfer_id else None
        if existing:
            return existing, False
        number = self.next_number()
        case = IBCase(number=number, source=source, source_text=source_text,
                      transfer_id=transfer_id, **fields)
        self.save(case)
        return case, True

    def load(self, number: str) -> IBCase | None:
        path = self._case_path(number)
        try:
            return IBCase.from_dict(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError):
            return None

    def save(self, case: IBCase) -> Path:
        path = self._case_path(case.number)
        path.parent.mkdir(parents=True, exist_ok=True)
        case.updated_at = time.time()
        data = json.dumps(case.to_dict(), ensure_ascii=False, indent=2)
        fd, tmp_name = tempfile.mkstemp(prefix="case-", suffix=".tmp",
                                        dir=path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(tmp_name, path)
        finally:
            try:
                Path(tmp_name).unlink(missing_ok=True)
            except OSError:
                pass
        return path


def receive_government_transfer(root: str | Path, *, gov_case_number: str,
                                source_text: str, transfer_document: str,
                                document_number: str = "", target: str = "") -> tuple[IBCase, bool]:
    """Register an officially issued Government transfer as an IB intake.

    The stable transfer ID makes repeated answer processing idempotent. The
    Government decision is the transfer evidence; the complete original
    appeal is copied into the IB case folder and kept as the case's source text.
    """
    if "intelligence branch" not in _text(target).casefold():
        raise ValueError("Government decision does not route this matter to IB")
    source = _text(source_text)
    decision = Path(_text(transfer_document))
    if not source or not decision.is_file():
        raise ValueError("Full source text and issued Government decision are required")
    safe_gov = _safe_id(gov_case_number) or "case"
    safe_doc = _safe_id(document_number) or "decision"
    transfer_id = _safe_id(f"OGP-{safe_gov}-{safe_doc}")
    store = IBCaseStore(root)
    existing = store.find_by_transfer(transfer_id)
    if existing:
        return existing, False
    case, created = store.create(
        source=SOURCE_OGP_TRANSFERRED, source_text=source,
        transfer_id=transfer_id, transfer_document=str(decision),
        status=STATUS_OPEN)
    if created:
        source_path = store.root / case.number / "Исходное обращение ОГП.txt"
        source_path.parent.mkdir(parents=True, exist_ok=True)
        source_path.write_text(source, encoding="utf-8")
        case.original_document = str(source_path)
        case.transfer_document_path = str(decision)
        case.add_document({"id": transfer_id, "kind": "government_transfer",
                           "path": str(decision), "original": str(source_path),
                           "government_case": _text(gov_case_number),
                           "document_number": _text(document_number)})
        store.save(case)
    return case, created
