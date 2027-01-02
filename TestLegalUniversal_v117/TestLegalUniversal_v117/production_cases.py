"""Linked but independent Government/IB administrative and criminal files.

The storage shape intentionally follows the existing IBCase/IBCaseStore JSON
pattern, while production-specific fields replace IB-only route fields. A
production record is created only after the explicit start decision and a
complete legal/competence/procedure gate. Source material and its numbered
Document chain remain owned by GovCase; this module owns branch records.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import inspect
import json
import os
from pathlib import Path
import re
import tempfile
import time
from typing import Any
import uuid

import production_registry

STATUS_ACTIVE = "active"
STATUS_WAITING_REVIEW = "waiting_review"
STATUS_CLOSED = "closed"
STATUS_DECLINED_BEFORE_START = "declined_before_start"

FACT_STATUSES = frozenset({
    "reported", "confirmed", "unknown", "no_material", "declined",
    "no_response", "disputed", "refuted",
})
CLOSE_REASON_SAME_ACT_CRIMINAL_TRANSITION = "same_act_criminal_transition"


def _text(value: Any) -> str:
    return str(value or "").strip()


def _safe_id(value: Any) -> str:
    # Preserve the Cyrillic DJA suffix in operator-facing document identifiers.
    return re.sub(r"[^A-Za-zА-Яа-яЁё0-9_.-]+", "_", _text(value))[:120].strip("._-")


def completed_source_episode(case, step_number: int) -> dict | None:
    """Resolve a completed step with an issued document as a branch source."""
    if case is None:
        return None
    try:
        wanted = int(step_number)
    except (TypeError, ValueError):
        return None
    plan_getter = getattr(case, "current_plan", None)
    try:
        plan = list(plan_getter() or []) if callable(plan_getter) else list(
            getattr(case, "work_plan", None) or [])
    except Exception:
        return None
    row = None
    for item in plan:
        if not isinstance(item, dict):
            continue
        try:
            number = int(item.get("n") or 0)
        except (TypeError, ValueError):
            continue
        if number == wanted:
            row = dict(item)
            break
    if not row or not row.get("done"):
        return None
    document_number = _text(row.get("doc_number"))
    if not document_number:
        return None
    node = {}
    getter = getattr(case, "work_node", None)
    if callable(getter):
        try:
            node = dict(getter(f"2.{wanted}") or {})
        except Exception:
            node = {}
    context_rows = []
    answer = _text(node.get("answer"))
    if answer:
        context_rows.append("Ответ по документу шага:\n" + answer)
    clarify = node.get("clarify") if isinstance(node.get("clarify"), dict) else {}
    clarify_closed = bool(clarify.get("closed"))
    if (clarify.get("unparsed") or clarify.get("unparsed_text")) and not clarify_closed:
        return None
    for round_row in (clarify.get("rounds") or []):
        if not isinstance(round_row, dict):
            continue
        questions = [dict(item) for item in (round_row.get("questions") or [])
                     if isinstance(item, dict)]
        answers = [dict(item) for item in (round_row.get("answers") or [])
                   if isinstance(item, dict)]
        answer_by_n = {str(item.get("n") or ""): item for item in answers}
        round_lines = []
        for question in questions:
            qn = str(question.get("n") or "")
            answer_row = answer_by_n.get(qn, {})
            response = _text(answer_row.get("text") or answer_row.get("own"))
            if not response and not clarify_closed:
                return None
            question_text = _text(question.get("text"))
            if question_text or response:
                round_lines.append(
                    f"Вопрос: {question_text}\nОтвет пользователя: {response}")
        known = _text(round_row.get("known"))
        if known:
            round_lines.append("Дополнение пользователя: " + known)
        if round_lines:
            label = _text(round_row.get("label")) or "уточнение"
            context_rows.append(label + ":\n" + "\n".join(round_lines))
    return {
        "source_episode_id": document_number,
        "step_number": wanted,
        "step_title": _text(row.get("title")),
        "why": _text(row.get("why")),
        "answer_context": "\n\n".join(context_rows)[:16000],
    }


def completed_ib_source_episode(case, document_id: str) -> dict | None:
    """Resolve a persisted IB decision document as the branch starting point."""
    if case is None:
        return None
    wanted = _text(document_id)
    if not wanted:
        return None
    row = next((dict(item) for item in (getattr(case, "documents", []) or [])
                if isinstance(item, dict)
                and _text(item.get("id")) == wanted
                and _text(item.get("kind")) == "decision"), None)
    if row is None:
        return None
    path = Path(_text(row.get("path")))
    if not path.is_file():
        return None
    notes = [str(item).strip() for item in (getattr(case, "notes", []) or [])
             if str(item).strip()]
    try:
        import ib_documents
        import production_workflow
        clarification_answers = [
            dict(item) for item in (getattr(case, "clarification_answers", []) or [])
            if isinstance(item, dict)]
    except Exception:
        return None
    resolved_context = []
    for round_index, note in enumerate(getattr(case, "notes", []) or []):
        try:
            raw_questions = ib_documents.extract_clarification(str(note))
        except Exception:
            return None
        if not raw_questions:
            continue
        questions = production_workflow.parse_clarification_questions(
            "\n".join(raw_questions))
        if len(questions) != len(raw_questions):
            return None
        for question in questions:
            response = next((str(answer.get("answer") or "").strip()
                             for answer in clarification_answers
                             if answer.get("round_index") == round_index
                             and str(answer.get("question_id") or "") == question["id"]), "")
            if not response:
                return None
            resolved_context.append(
                f"Вопрос IB: {question['text']}\nОтвет пользователя: {response}")
    context = ["Исходный материал IB:\n" + _text(getattr(case, "source_text", ""))]
    context.extend("Сохранённый ответ/уточнение IB:\n" + note for note in notes)
    if resolved_context:
        context.append("Явные ответы пользователя на уточнения:\n"
                       + "\n".join(resolved_context))
    return {
        "source_episode_id": wanted,
        "step_number": len(getattr(case, "documents", []) or []),
        "step_title": _text(row.get("title") or row.get("kind") or "Решение IB"),
        "why": "Ранее выданный документ решения IB",
        "answer_context": "\n\n".join(context)[:16000],
        "document_path": str(path),
    }


def production_start_gate(*, user_confirmed: bool, legal_basis: dict | None,
                          competence_confirmed: bool,
                          procedure_confirmed: bool) -> dict[str, Any]:
    """Require recorded basis fields and independent operator confirmations.

    This structural gate does not verify whether a citation or legal conclusion
    is correct. A blank/unknown citation is not repaired by the application;
    the caller must keep the proposal in the source chain and resolve missing
    authority/procedure before creating a branch or reserving a DJA number.
    """
    basis = dict(legal_basis or {})
    required = ("source", "citation", "rule")
    missing = [key for key in required if not _text(basis.get(key))]
    if not user_confirmed:
        return {"allowed": False, "reason": "operator_confirmation_required",
                "missing": missing}
    if missing:
        return {"allowed": False, "reason": "legal_basis_incomplete",
                "missing": missing}
    if not competence_confirmed:
        return {"allowed": False, "reason": "competence_unconfirmed",
                "missing": []}
    if not procedure_confirmed:
        return {"allowed": False, "reason": "procedure_unconfirmed",
                "missing": []}
    return {"allowed": True, "reason": "ready", "missing": []}


def same_act_transition_gate(*, same_act: bool, criminal_start: dict | None,
                             administrative_closure: dict | None,
                             competent_person_confirmed: bool,
                             procedure_confirmed: bool,
                             user_confirmed: bool = False,
                             closure_document_id: str = "",
                             criminal_start_document_id: str = "") -> dict[str, Any]:
    """Validate prerequisites before recording a same-act transition.

    Merely detecting possible crime elements does not satisfy either legal gate.
    Both production-specific acts must be represented by separate documents and
    retain a relation to the same source material. Unknown law returns a blocked
    result; this helper never chooses or invents the form of either document.
    """
    crime = dict(criminal_start or {})
    close = dict(administrative_closure or {})
    missing: list[str] = []
    if not same_act:
        return {"allowed": False, "reason": "not_same_act", "missing": []}
    for key in ("source", "citation", "rule"):
        if not _text(crime.get(key)):
            missing.append("criminal_" + key)
        if not _text(close.get(key)):
            missing.append("administrative_closure_" + key)
    if not competent_person_confirmed:
        missing.append("competent_person")
    if not procedure_confirmed:
        missing.append("procedure")
    if not user_confirmed:
        missing.append("single_transition_confirmation")
    if not _text(closure_document_id):
        missing.append("administrative_closure_document")
    if not _text(criminal_start_document_id):
        missing.append("criminal_start_document")
    if (_text(closure_document_id)
            and _text(closure_document_id) == _text(criminal_start_document_id)):
        missing.append("separate_transition_documents")
    if missing:
        return {"allowed": False, "reason": "transition_prerequisite_missing",
                "missing": missing}
    return {"allowed": True, "reason": "ready", "missing": []}


@dataclass
class ProductionCase:
    """One branch-specific production linked to an original source material."""
    production_id: str
    production_type: str
    source_case_id: str
    source_episode_id: str
    route: str
    mode: str
    production_number: str
    status: str = STATUS_ACTIVE
    subject: str = ""
    event_summary: str = ""
    administrative_articles: list[dict] = field(default_factory=list)
    facts: list[dict] = field(default_factory=list)
    legal_basis: list[dict] = field(default_factory=list)
    start_confirmations: dict = field(default_factory=dict)
    linked_productions: list[str] = field(default_factory=list)
    incoming_petitions: list[dict] = field(default_factory=list)
    documents: list[dict] = field(default_factory=list)
    steps: list[dict] = field(default_factory=list)
    closure_reason: str = ""
    closure_basis: dict = field(default_factory=dict)
    indictment_ready: bool = False
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)

    def __post_init__(self) -> None:
        self.production_id = _safe_id(self.production_id)
        self.production_type = production_registry.normalize_type(self.production_type)
        self.source_case_id = _text(self.source_case_id)
        self.source_episode_id = _text(self.source_episode_id)
        self.route = _text(self.route)
        self.mode = _text(self.mode)
        self.production_number = _text(self.production_number)
        if not self.production_id or not self.source_case_id or not self.source_episode_id:
            raise ValueError("production ID, source case, and episode are required")
        parsed_number = production_registry.parse_number(self.production_number)
        if not parsed_number or parsed_number["production_type"] != self.production_type:
            raise ValueError("production DJA number must include its matching type suffix")
        self.administrative_articles = [dict(row) for row in self.administrative_articles
                                        if isinstance(row, dict)]
        self.facts = [dict(row) for row in self.facts if isinstance(row, dict)]
        self.legal_basis = [dict(row) for row in self.legal_basis
                            if isinstance(row, dict)]
        self.start_confirmations = (dict(self.start_confirmations)
                                    if isinstance(self.start_confirmations, dict) else {})
        self.linked_productions = list(dict.fromkeys(
            _text(row) for row in self.linked_productions if _text(row)))
        self.incoming_petitions = [dict(row) for row in self.incoming_petitions
                                   if isinstance(row, dict)]
        self.documents = [dict(row) for row in self.documents if isinstance(row, dict)]
        self.steps = [dict(row) for row in self.steps if isinstance(row, dict)]
        self.indictment_ready = bool(
            self.indictment_ready and self.production_type == production_registry.CRIMINAL)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: dict | None) -> "ProductionCase":
        data = payload if isinstance(payload, dict) else {}
        allowed = set(cls.__dataclass_fields__)
        values = {key: value for key, value in data.items() if key in allowed}
        for key in ("administrative_articles", "facts", "legal_basis",
                    "linked_productions", "incoming_petitions", "documents", "steps"):
            values[key] = list(data.get(key) or [])
        return cls(**values)

    def add_document(self, row: dict) -> bool:
        item = dict(row or {})
        identifier = _safe_id(item.get("id"))
        if not identifier or any(_safe_id(old.get("id")) == identifier
                                 for old in self.documents):
            return False
        item["id"] = identifier
        self.documents.append(item)
        self.updated_at = time.time()
        return True

    def add_step(self, row: dict) -> bool:
        item = dict(row or {})
        identifier = _safe_id(item.get("id"))
        if not identifier or any(_safe_id(old.get("id")) == identifier
                                 for old in self.steps):
            return False
        item["id"] = identifier
        self.steps.append(item)
        self.updated_at = time.time()
        return True

    def add_fact(self, fact: dict) -> dict:
        """Record a material fact with an explicit knowledge state and source.

        A fact labelled confirmed must identify the concrete document, record,
        URL or timestamp that supports it; a bare assertion is not evidence.
        """
        row = dict(fact or {})
        key = _text(row.get("key") or row.get("fact"))
        status = _text(row.get("status")).casefold()
        if not key or status not in FACT_STATUSES:
            raise ValueError("fact key and a recognized evidence status are required")
        source = _text(row.get("source") or row.get("source_ref"))
        if status == "confirmed" and not source:
            raise ValueError("confirmed fact requires a specific source reference")
        row.update({"key": key, "status": status, "source": source,
                    "recorded_at": row.get("recorded_at") or time.time()})
        self.facts.append(row)
        self.updated_at = time.time()
        return row

    def add_incoming_petition(self, *, text: str, petitioner: str = "",
                              received_at: str = "", attachments=None) -> dict:
        """Register a motion in an appeal/review file and require an answer step."""
        if self.status != STATUS_ACTIVE:
            raise ValueError("incoming motions are accepted only while the file is active")
        mode = (_text(self.mode) + " " + _text(self.route)).casefold()
        if "situation" in mode or "review" not in mode:
            raise ValueError("incoming motions are available only in appeal/review routes")
        body = _text(text)
        if not body:
            raise ValueError("incoming motion text is required")
        petition_id = f"petition-{uuid.uuid4().hex[:12]}"
        row = {"id": petition_id, "text": body,
               "petitioner": _text(petitioner), "received_at": _text(received_at),
               "attachments": [_text(item) for item in (attachments or []) if _text(item)],
               "status": "received", "response_step_id": "",
               "created_at": time.time()}
        self.incoming_petitions.append(row)
        number = max((int(item.get("number") or 0) for item in self.steps), default=0) + 1
        step_id = "answer-" + petition_id
        self.steps.append({
            "id": step_id, "number": number,
            "title": "Рассмотреть входящее ходатайство и дать ответ",
            "instruction": ("Подготовить отдельный ответ по зарегистрированному "
                            "ходатайству: удовлетворить полностью, частично либо отказать; "
                            "форма определяется применимыми нормами."),
            "status": "pending", "mandatory_petition_response": True,
            "petition_id": petition_id, "legal_basis": [],
            "confirmations": {}, "clarification_rounds": [],
            "document_ids": [], "created_at": time.time(),
        })
        row["response_step_id"] = step_id
        self.updated_at = time.time()
        return row

    def close(self, *, reason: str, legal_basis: dict,
              document_id: str = "", indictment_ready: bool = False) -> None:
        reason = _text(reason)
        basis = dict(legal_basis or {})
        if not reason:
            raise ValueError("production closure requires its determined outcome")
        if not all(_text(basis.get(key)) for key in ("source", "citation", "rule")):
            raise ValueError("closure requires a specific applicable legal basis")
        if not _text(document_id):
            raise ValueError("closure requires its own issued document reference")
        if self.status == STATUS_CLOSED:
            raise ValueError("production is already closed")
        existing = next((row for row in self.documents
                         if _safe_id(row.get("id")) == _safe_id(document_id)), None)
        if existing is not None:
            if (existing.get("kind") != "closure"
                    or existing.get("status") != "issued"):
                raise ValueError("closure document reference is already in use")
        elif not self.add_document({"id": document_id, "kind": "closure"}):
            raise ValueError("closure document could not be recorded")
        self.status = STATUS_CLOSED
        self.closure_reason = reason
        self.closure_basis = basis
        self.indictment_ready = bool(
            indictment_ready and self.production_type == production_registry.CRIMINAL)
        self.updated_at = time.time()


def record_same_act_transition(administrative_case: ProductionCase,
                               criminal_case: ProductionCase, *,
                               criminal_start_basis: dict,
                               administrative_closure_basis: dict,
                               competent_person_confirmed: bool,
                               procedure_confirmed: bool,
                               closure_document_id: str,
                               criminal_start_document_id: str,
                               user_confirmed: bool = False) -> dict:
    """Close the same-act administrative branch and link a criminal branch.

    This records a user-authorized workflow transition only after both final
    documents already exist as separate issued records. It does not determine
    whether the cited rules are legally correct.
    """
    if (administrative_case.production_type != production_registry.ADMINISTRATIVE
            or criminal_case.production_type != production_registry.CRIMINAL):
        return {"allowed": False, "reason": "production_type_mismatch", "missing": []}
    if (administrative_case.source_case_id != criminal_case.source_case_id
            or administrative_case.source_episode_id != criminal_case.source_episode_id):
        return {"allowed": False, "reason": "source_material_mismatch", "missing": []}
    closure = next((row for row in administrative_case.documents
                    if _text(row.get("id")) == _text(closure_document_id)
                    and row.get("kind") == "closure"
                    and row.get("status") == "issued"), None)
    start = next((row for row in criminal_case.documents
                  if _text(row.get("id")) == _text(criminal_start_document_id)
                  and row.get("kind") in {"start", "criminal_start", "ai_final"}
                  and row.get("status") == "issued"), None)
    gate = same_act_transition_gate(
        same_act=True, criminal_start=criminal_start_basis,
        administrative_closure=administrative_closure_basis,
        competent_person_confirmed=competent_person_confirmed,
        procedure_confirmed=procedure_confirmed,
        user_confirmed=user_confirmed,
        closure_document_id=closure_document_id,
        criminal_start_document_id=criminal_start_document_id)
    if not gate["allowed"]:
        return gate
    if closure is None or start is None:
        missing = []
        if closure is None:
            missing.append("issued_administrative_closure_document")
        if start is None:
            missing.append("issued_criminal_start_document")
        return {"allowed": False, "reason": "transition_document_not_issued",
                "missing": missing}
    existing = next((row for row in administrative_case.steps
                     if row.get("event") == "same_act_transition"
                     and _text(row.get("administrative_closure_document_id"))
                     == _text(closure_document_id)
                     and _text(row.get("criminal_start_document_id"))
                     == _text(criminal_start_document_id)), None)
    if existing:
        return {"allowed": True, "reason": "transition_already_recorded",
                "missing": [], "transition": dict(existing)}
    if administrative_case.status != STATUS_ACTIVE:
        return {"allowed": False, "reason": "administrative_production_not_active",
                "missing": []}
    if criminal_case.status != STATUS_ACTIVE:
        return {"allowed": False, "reason": "criminal_production_not_active",
                "missing": []}
    if administrative_case.status != STATUS_CLOSED:
        administrative_case.close(
            reason=CLOSE_REASON_SAME_ACT_CRIMINAL_TRANSITION,
            legal_basis=administrative_closure_basis,
            document_id=closure_document_id)
    if administrative_case.production_id not in criminal_case.linked_productions:
        criminal_case.linked_productions.append(administrative_case.production_id)
    if criminal_case.production_id not in administrative_case.linked_productions:
        administrative_case.linked_productions.append(criminal_case.production_id)
    transition = {
        "type": CLOSE_REASON_SAME_ACT_CRIMINAL_TRANSITION,
        "administrative_closure_document_id": _text(closure_document_id),
        "criminal_start_document_id": _text(criminal_start_document_id),
        "criminal_basis": dict(criminal_start_basis or {}),
        "administrative_closure_basis": dict(administrative_closure_basis or {}),
        "recorded_at": time.time(),
    }
    administrative_case.steps.append({"event": "same_act_transition", **transition})
    criminal_case.steps.append({"event": "same_act_transition", **transition})
    administrative_case.updated_at = criminal_case.updated_at = time.time()
    return {"allowed": True, "reason": "transition_recorded", "missing": [],
            "transition": transition}


def final_dossier_types(source_case, store_factory=None) -> set[str]:
    """Verified production types linked to a source case, never raw refs alone."""
    refs = [dict(row) for row in (getattr(source_case, "production_refs", []) or [])
            if isinstance(row, dict)]
    factory = store_factory or ProductionCaseStore.for_application
    try:
        import gov_modes
        source_mode = gov_modes.normalize(getattr(source_case, "mode", ""))
    except Exception:
        source_mode = str(getattr(source_case, "mode", "") or "")
    verified = set()
    for ref in refs:
        try:
            kind = production_registry.normalize_type(ref.get("production_type", ""))
            production_id = _text(ref.get("production_id"))
            production = factory(kind).load(production_id) if production_id else None
            import gov_modes
            valid = bool(
                production
                and production.production_id == production_id
                and production.production_type == kind
                and production.source_case_id == _text(getattr(source_case, "number", ""))
                and production.source_episode_id == _text(ref.get("source_episode_id"))
                and production.production_number == _text(ref.get("production_number"))
                and production.route == _text(ref.get("route"))
                and gov_modes.normalize(getattr(production, "mode", "")) == source_mode
                and gov_modes.normalize(ref.get("mode", "")) == source_mode
            )
            if valid:
                verified.add(kind)
        except Exception:
            continue
    return verified


def final_dossier_indictment_ready(source_case, store_factory=None) -> bool:
    """True only for a linked, closed criminal branch explicitly marked ready.

    Closing a criminal production alone is not enough: the operator must also
    explicitly confirm that the investigation is complete and the materials
    are prepared for referral with an indictment. Old records default to False.
    """
    refs = [dict(row) for row in (getattr(source_case, "production_refs", []) or [])
            if isinstance(row, dict)]
    factory = store_factory or ProductionCaseStore.for_application
    try:
        import gov_modes
        source_mode = gov_modes.normalize(getattr(source_case, "mode", ""))
    except Exception:
        source_mode = str(getattr(source_case, "mode", "") or "")
    for ref in refs:
        try:
            kind = production_registry.normalize_type(ref.get("production_type", ""))
            if kind != production_registry.CRIMINAL:
                continue
            production_id = _text(ref.get("production_id"))
            production = factory(kind).load(production_id) if production_id else None
            if not production:
                continue
            valid_link = bool(
                production.production_id == production_id
                and production.production_type == kind
                and production.source_case_id == _text(getattr(source_case, "number", ""))
                and production.source_episode_id == _text(ref.get("source_episode_id"))
                and production.production_number == _text(ref.get("production_number"))
                and production.route == _text(ref.get("route"))
                and gov_modes.normalize(getattr(production, "mode", "")) == source_mode
                and gov_modes.normalize(ref.get("mode", "")) == source_mode
            )
            closure = next((row for row in production.documents
                            if row.get("kind") == "closure"
                            and row.get("status") == "issued"), None)
            confirmations = dict(
                (production.start_confirmations or {}).get("closure_confirmations") or {})
            explicitly_confirmed = all(confirmations.get(key) is True for key in
                                       ("user_confirmed", "competence_confirmed",
                                        "procedure_confirmed"))
            if (valid_link and production.status == STATUS_CLOSED
                    and production.indictment_ready
                    and bool(_text(production.closure_reason))
                    and all(_text((production.closure_basis or {}).get(key))
                            for key in ("source", "citation", "rule"))
                    and closure and explicitly_confirmed):
                return True
        except Exception:
            continue
    return False


def final_dossier_context(source_case, store_factory=None, *, summary: bool = False) -> str:
    """Return verified, branch-separated data for the final source-case DJA.

    The source case owns the single final dossier; linked criminal and
    administrative records remain independent. Only references that still
    match their persisted branch records are included as verified data.
    """
    refs = [dict(row) for row in (getattr(source_case, "production_refs", []) or [])
            if isinstance(row, dict)]
    if not refs:
        return "" if summary else "Связанные уголовные/административные производства: не зарегистрированы."
    factory = store_factory or ProductionCaseStore.for_application
    try:
        import gov_modes
        source_mode = gov_modes.normalize(getattr(source_case, "mode", ""))
    except Exception:
        source_mode = str(getattr(source_case, "mode", "") or "")
    result = []
    label_by_type = {production_registry.CRIMINAL: "УГОЛОВНОЕ",
                     production_registry.ADMINISTRATIVE: "АДМИНИСТРАТИВНОЕ"}
    for ref in refs:
        try:
            kind = production_registry.normalize_type(ref.get("production_type", ""))
            production_id = _text(ref.get("production_id"))
            production = factory(kind).load(production_id) if production_id else None
            mode = gov_modes.normalize(getattr(production, "mode", "")) if production else ""
            valid = bool(
                production
                and production.production_id == production_id
                and production.production_type == kind
                and production.source_case_id == _text(getattr(source_case, "number", ""))
                and production.source_episode_id == _text(ref.get("source_episode_id"))
                and production.production_number == _text(ref.get("production_number"))
                and production.route == _text(ref.get("route"))
                and mode == source_mode
                and gov_modes.normalize(ref.get("mode", "")) == source_mode
            )
        except Exception:
            production = None
            kind = ""
            valid = False
        if not valid:
            result.append({
                "тип": label_by_type.get(kind, "НЕ УСТАНОВЛЕН"),
                "номер из ссылки": _text(ref.get("production_number")),
                "статус": "СВЯЗЬ НЕ ПРОШЛА ПРОВЕРКУ; не использовать как подтверждённые сведения",
            })
            continue

        def rows(items, keys):
            return [{key: row.get(key) for key in keys if key in row}
                    for row in items[:100] if isinstance(row, dict)]

        result.append({
            "тип": label_by_type.get(kind, kind.upper()),
            "номер производства": production.production_number,
            "статус": production.status,
            "субъект": production.subject,
            "описание события": production.event_summary,
            "административные статьи": rows(
                production.administrative_articles,
                ("article", "citation", "text", "status", "episode", "fact")),
            "факты с их статусом и источником": rows(
                production.facts,
                ("key", "fact", "description", "status", "source", "recorded_at")),
            "зафиксированные правовые основания": rows(
                production.legal_basis,
                ("source", "citation", "rule")),
            "входящие ходатайства": rows(
                production.incoming_petitions,
                ("id", "petitioner", "received_at", "status", "text")),
            "документы и шаги": rows(
                production.documents + production.steps,
                ("id", "kind", "title", "number", "document_number", "status",
                 "result", "summary", "decision", "when", "date")),
            "связанные производства": list(production.linked_productions),
            "основание закрытия": production.closure_reason,
            "основание закрытия по записи": dict(production.closure_basis or {}),
            "готовность обвинительного заключения": bool(
                kind == production_registry.CRIMINAL
                and final_dossier_indictment_ready(source_case, factory)),
        })
    if summary:
        lines = ["Связанные уголовные и административные производства "
                 "(сведения из сохранённых записей, ветви раздельны):"]
        labels = {
            "номер производства": "Номер",
            "статус": "Статус",
            "субъект": "Субъект",
            "описание события": "Описание события",
            "административные статьи": "Административные статьи",
            "факты с их статусом и источником": "Факты, статус и источник",
            "зафиксированные правовые основания": "Зафиксированные основания",
            "входящие ходатайства": "Входящие ходатайства",
            "документы и шаги": "Документы и шаги",
            "связанные производства": "Связанные производства",
            "основание закрытия": "Основание закрытия",
            "основание закрытия по записи": "Записанное основание закрытия",
            "готовность обвинительного заключения": "Подготовка обвинительного заключения подтверждена",
            "номер из ссылки": "Номер из ссылки",
        }
        for branch in result:
            lines.append(f"ВЕТВЬ {branch.get('тип', 'НЕ УСТАНОВЛЕНА')}:")
            for key, label in labels.items():
                value = branch.get(key)
                if value in (None, "", [], {}):
                    continue
                text = json.dumps(value, ensure_ascii=False, default=str)
                text = re.sub(r"(?i)(?:https?://|www\.)[^\s\"']+",
                              "[URL скрыт; исходная запись сохранена]", text)
                text = re.sub(r"(?i)\b(?:[a-z0-9-]+\.)+(?:com|net|org|ru|gov|edu|io|gg)(?:/[^\s\"']*)?",
                              "[домен скрыт; исходная запись сохранена]", text)
                lines.append(f"{label}: {text}")
        return "\n".join(lines)
    return ("СВЯЗАННЫЕ САМОСТОЯТЕЛЬНЫЕ ПРОИЗВОДСТВА (каждая ветвь и её "
            "сведения сохраняются отдельно; проверяй статус, не смешивай факты):\n"
            + json.dumps(result, ensure_ascii=False, indent=2, default=str))


class ProductionCaseStore:
    """Atomic JSON stores separated by production type, linked to source cases."""
    @classmethod
    def for_application(cls, production_type: str) -> "ProductionCaseStore":
        """Use the shared app-data directory, not a user-selected output folder."""
        return cls(production_registry.registry_root(), production_type)

    def __init__(self, root: str | Path, production_type: str):
        self.production_type = production_registry.normalize_type(production_type)
        suffix = "administrative" if self.production_type == production_registry.ADMINISTRATIVE \
            else "criminal"
        self.root = Path(root) / f"cases_{suffix}"
        self.root.mkdir(parents=True, exist_ok=True)

    def _case_path(self, production_id: str) -> Path:
        safe = _safe_id(production_id)
        if not safe:
            raise ValueError("empty production identifier")
        return self.root / safe / "case.json"

    def write_document(self, case: ProductionCase, document_id: str,
                       title: str, body: str) -> Path:
        """Atomically persist an operator-authored document in this production."""
        if case.production_type != self.production_type:
            raise ValueError("production type does not match this registry")
        safe_document_id = _safe_id(document_id)
        if not safe_document_id or safe_document_id != _text(document_id):
            raise ValueError("document identifier contains unsafe characters")
        if any(_safe_id(row.get("id")) == safe_document_id
               for row in case.documents):
            raise ValueError("document identifier is already used")
        directory = self._case_path(case.production_id).parent / "documents"
        directory.mkdir(parents=True, exist_ok=True)
        destination = directory / f"{safe_document_id}.txt"
        if destination.exists():
            raise ValueError("document file already exists")
        content = f"{_text(title)}\n\n{str(body or '').strip()}\n"
        fd, temporary = tempfile.mkstemp(prefix="document-", suffix=".tmp",
                                         dir=directory)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, destination)
        finally:
            try:
                Path(temporary).unlink(missing_ok=True)
            except OSError:
                pass
        return destination.relative_to(self._case_path(case.production_id).parent)

    def create(self, *, initials: str, source_case_id: str,
               source_episode_id: str, route: str, mode: str,
               legal_basis: dict, user_confirmed: bool,
               competence_confirmed: bool, procedure_confirmed: bool,
               subject: str = "", event_summary: str = "",
               administrative_articles: list[dict] | None = None,
               facts: list[dict] | None = None,
               when=None, production_id: str = "") -> tuple[ProductionCase | None, dict]:
        gate = production_start_gate(
            user_confirmed=user_confirmed, legal_basis=legal_basis,
            competence_confirmed=competence_confirmed,
            procedure_confirmed=procedure_confirmed)
        if not gate["allowed"]:
            return None, gate
        source_case_id = _text(source_case_id)
        source_episode_id = _text(source_episode_id)
        if not source_case_id or not source_episode_id:
            return None, {"allowed": False, "reason": "source_reference_missing",
                          "missing": []}
        fact_rows = [dict(row) for row in (facts or []) if isinstance(row, dict)]
        for fact in fact_rows:
            status = _text(fact.get("status")).casefold()
            if status not in FACT_STATUSES:
                return None, {"allowed": False, "reason": "evidence_status_missing_or_invalid",
                              "missing": ["fact_status"]}
            if status == "confirmed" and not _text(
                    fact.get("source") or fact.get("source_ref")):
                return None, {"allowed": False,
                              "reason": "confirmed_fact_source_missing",
                              "missing": ["fact_source"]}
        production_id = _safe_id(production_id) or uuid.uuid4().hex
        number = production_registry.reserve(
            self.root.parent, production_type=self.production_type,
            initials=initials, source_case_id=source_case_id,
            production_id=production_id, route=route, when=when)
        basis_rows = [dict(legal_basis or {})]
        case = ProductionCase(
            production_id=production_id,
            production_type=self.production_type,
            source_case_id=source_case_id,
            source_episode_id=source_episode_id,
            route=route, mode=mode, production_number=number,
            subject=subject, event_summary=event_summary,
            administrative_articles=list(administrative_articles or []),
            facts=fact_rows, legal_basis=basis_rows,
            start_confirmations={
                "user_confirmed": bool(user_confirmed),
                "competence_confirmed": bool(competence_confirmed),
                "procedure_confirmed": bool(procedure_confirmed),
                "confirmed_at": time.time(),
            })
        branch_label = ("административного" if self.production_type
                        == production_registry.ADMINISTRATIVE else "уголовного")
        case.steps.append({
            "id": "opening-001", "number": 1,
            "title": f"Оформить документ о начале {branch_label} производства",
            "instruction": ("ИИ формирует окончательный документ, его точное "
                            "название и форму по подтверждённому основанию; "
                            "не подменять документ предположением о норме."),
            "legal_basis": dict(legal_basis or {}), "status": "pending",
            "confirmations": dict(case.start_confirmations),
            "clarification_rounds": [], "document_ids": [],
            "created_at": time.time(),
        })
        self.save(case)
        return case, {"allowed": True, "reason": "created", "missing": []}

    def create_for_source(self, *, source_store, source_case,
                          source_episode_id: str, initials: str,
                          legal_basis: dict, user_confirmed: bool,
                          competence_confirmed: bool,
                          procedure_confirmed: bool, route: str = "",
                          mode: str = "", subject: str = "",
                          event_summary: str = "",
                          administrative_articles: list[dict] | None = None,
                          facts: list[dict] | None = None,
                          when=None) -> tuple[ProductionCase | None, dict]:
        """Create a branch and link it to an existing Government/IB source case.

        The source's own 0001-N document sequence is not changed. If persisting
        the backlink fails after branch creation, keep the branch visible and
        mark it for manual reconciliation rather than deleting either history.
        """
        if source_case is None or not _text(getattr(source_case, "number", "")):
            return None, {"allowed": False, "reason": "source_case_missing",
                          "missing": []}
        source_mode = _text(getattr(source_case, "mode", ""))
        route = _text(route or source_mode)
        mode = _text(mode or source_mode)
        if source_mode and mode != source_mode:
            return None, {"allowed": False, "reason": "source_mode_mismatch",
                          "missing": []}
        case, result = self.create(
            initials=initials, source_case_id=str(source_case.number),
            source_episode_id=source_episode_id, route=route, mode=mode,
            legal_basis=legal_basis, user_confirmed=user_confirmed,
            competence_confirmed=competence_confirmed,
            procedure_confirmed=procedure_confirmed, subject=subject,
            event_summary=event_summary,
            administrative_articles=administrative_articles, facts=facts,
            when=when)
        if case is None:
            return None, result
        reference = {
            "production_id": case.production_id,
            "production_type": case.production_type,
            "production_number": case.production_number,
            "source_episode_id": case.source_episode_id,
            "route": case.route,
            "mode": case.mode,
            "status": case.status,
        }
        add_reference = getattr(source_case, "add_production_ref", None)
        if not callable(add_reference) or not add_reference(reference):
            case.status = STATUS_WAITING_REVIEW
            case.steps.append({"event": "source_link_missing",
                               "reason": "source_case_cannot_store_production_ref"})
            self.save(case)
            return case, {"allowed": False, "reason": "source_link_unavailable",
                          "missing": []}
        try:
            save_method = source_store.save
            save_parameters = inspect.signature(save_method).parameters
            save_kwargs = {"force": True} if "force" in save_parameters else {}
            saved = save_method(source_case, **save_kwargs)
            if saved is None:
                raise OSError("source case store did not persist the link")
        except Exception as exc:
            case.status = STATUS_WAITING_REVIEW
            case.steps.append({"event": "source_link_save_failed",
                               "reason": type(exc).__name__})
            self.save(case)
            return case, {"allowed": False, "reason": "source_link_save_failed",
                          "missing": []}
        return case, {"allowed": True, "reason": "linked", "missing": []}

    def load(self, production_id: str) -> ProductionCase | None:
        try:
            payload = json.loads(self._case_path(production_id).read_text(encoding="utf-8"))
            case = ProductionCase.from_dict(payload)
            if case.production_type != self.production_type:
                return None
            return case
        except (OSError, ValueError, TypeError):
            return None

    def list_for_source(self, source_case_id: str) -> list[ProductionCase]:
        wanted = _text(source_case_id)
        results: list[ProductionCase] = []
        for path in self.root.glob("*/case.json"):
            case = self.load(path.parent.name)
            if case and case.source_case_id == wanted:
                results.append(case)
        return sorted(results, key=lambda row: (row.created_at, row.production_number))

    def save(self, case: ProductionCase) -> Path:
        if case.production_type != self.production_type:
            raise ValueError("production type does not match this registry")
        path = self._case_path(case.production_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        case.updated_at = time.time()
        data = json.dumps(case.to_dict(), ensure_ascii=False, indent=2)
        fd, temporary = tempfile.mkstemp(prefix="case-", suffix=".tmp", dir=path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            try:
                Path(temporary).unlink(missing_ok=True)
            except OSError:
                pass
        return path
