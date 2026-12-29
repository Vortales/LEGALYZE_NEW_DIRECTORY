"""Independent production chain, clarification parser and issued documents.

This layer deliberately records operator-authored documents and confirmations;
it does not generate legal conclusions or certify that a citation is correct.
"""
from __future__ import annotations

import re
import time
from typing import Any

import production_cases


_NUMBERED_QUESTION = re.compile(r"^\s*(?:вопрос\s*)?(\d{1,3})[.)]\s*(.+?)\s*$", re.I)
_BULLET_QUESTION = re.compile(r"^\s*[-*•]\s+(.+?)\s*$")


def parse_clarification_questions(text: str) -> list[dict[str, Any]]:
    """Parse user/AI clarification text into numbered question rows.

    The parser only recognizes list formatting; it does not infer answers,
    findings, legal relevance, or whether an item is actually a question.
    """
    questions: list[dict[str, Any]] = []
    seen: set[str] = set()
    for line in str(text or "").replace("\r", "").split("\n"):
        numbered = _NUMBERED_QUESTION.match(line)
        bullet = _BULLET_QUESTION.match(line)
        if numbered:
            number, body = numbered.groups()
            identifier = str(int(number))
        elif bullet:
            body = bullet.group(1)
            identifier = str(len(questions) + 1)
        else:
            continue
        body = body.strip()
        if not body:
            continue
        base = identifier
        suffix = 2
        while identifier in seen:
            identifier = f"{base}-{suffix}"
            suffix += 1
        seen.add(identifier)
        questions.append({"id": identifier, "text": body, "answer": "",
                          "answered_at": None})
    return questions


def unresolved_questions(step: dict) -> list[dict]:
    unresolved = []
    for round_row in (step.get("clarification_rounds") or []):
        if not isinstance(round_row, dict) or round_row.get("closed"):
            continue
        for question in (round_row.get("questions") or []):
            if isinstance(question, dict) and not str(question.get("answer") or "").strip():
                unresolved.append(question)
    return unresolved


class ProductionWorkflow:
    """Mutations for one separate production record and its own document chain."""

    def __init__(self, store: production_cases.ProductionCaseStore,
                 case: production_cases.ProductionCase):
        if case.production_type != store.production_type:
            raise ValueError("production type does not match its storage")
        self.store = store
        self.case = case

    def _active(self) -> None:
        if self.case.status != production_cases.STATUS_ACTIVE:
            raise ValueError("production is not active")

    def add_step(self, *, title: str, instruction: str, legal_basis: dict,
                 user_confirmed: bool, competence_confirmed: bool,
                 procedure_confirmed: bool) -> dict:
        self._active()
        title = str(title or "").strip()
        instruction = str(instruction or "").strip()
        if not title or not instruction:
            raise ValueError("step title and requested action are required")
        gate = production_cases.production_start_gate(
            user_confirmed=user_confirmed, legal_basis=legal_basis,
            competence_confirmed=competence_confirmed,
            procedure_confirmed=procedure_confirmed)
        if not gate["allowed"]:
            raise ValueError("step requires explicit confirmation, legal basis, "
                             "competence and procedure")
        number = max((int(row.get("number") or 0) for row in self.case.steps),
                     default=0) + 1
        row = {
            "id": f"step-{number:03d}", "number": number,
            "title": title, "instruction": instruction,
            "legal_basis": dict(legal_basis or {}), "status": "pending",
            "confirmations": {
                "user_confirmed": True,
                "competence_confirmed": True,
                "procedure_confirmed": True,
                "confirmed_at": time.time(),
            },
            "clarification_rounds": [], "document_ids": [],
            "created_at": time.time(),
        }
        if not self.case.add_step(row):
            raise ValueError("step identifier already exists")
        self.store.save(self.case)
        return row

    def add_clarifications(self, step_id: str, text: str) -> list[dict]:
        self._active()
        step = self._step(step_id)
        if step.get("status") != "pending":
            raise ValueError("clarifications can only be attached to a pending step")
        questions = parse_clarification_questions(text)
        if not questions:
            raise ValueError("no numbered or bulleted clarification questions were parsed")
        round_number = len(step.setdefault("clarification_rounds", [])) + 1
        round_row = {"id": f"round-{round_number:03d}", "questions": questions,
                     "source_text": str(text or "").strip(), "closed": False,
                     "created_at": time.time()}
        step["clarification_rounds"].append(round_row)
        self.store.save(self.case)
        return questions

    def answer_clarification(self, step_id: str, round_id: str,
                             question_id: str, answer: str) -> None:
        self._active()
        answer = str(answer or "").strip()
        if not answer:
            raise ValueError("an explicit user answer is required")
        step = self._step(step_id)
        round_row = next((row for row in step.get("clarification_rounds", [])
                          if row.get("id") == round_id), None)
        if round_row is None or round_row.get("closed"):
            raise ValueError("clarification round is unavailable")
        question = next((row for row in round_row.get("questions", [])
                         if row.get("id") == question_id), None)
        if question is None:
            raise ValueError("clarification question is unavailable")
        question["answer"] = answer
        question["answered_at"] = time.time()
        self.store.save(self.case)

    def close_clarification_round(self, step_id: str, round_id: str, *,
                                 user_confirmed: bool, reason: str) -> None:
        self._active()
        if not user_confirmed or not str(reason or "").strip():
            raise ValueError("closing unanswered clarification requires explicit confirmation and reason")
        step = self._step(step_id)
        round_row = next((row for row in step.get("clarification_rounds", [])
                          if row.get("id") == round_id), None)
        if round_row is None:
            raise ValueError("clarification round is unavailable")
        round_row.update({"closed": True, "closed_by_user": True,
                          "closure_reason": str(reason).strip(),
                          "closed_at": time.time()})
        self.store.save(self.case)

    def issue_document(self, *, step_id: str, document_id: str,
                       title: str, body: str, kind: str = "step") -> dict:
        self._active()
        step = self._step(step_id)
        document_id = str(document_id or "").strip()
        title = str(title or "").strip()
        body = str(body or "").strip()
        if not document_id or not title or not body:
            raise ValueError("document number, title and text are required")
        if unresolved_questions(step):
            raise ValueError("unanswered clarification blocks document issuance")
        relative_path = self.store.write_document(self.case, document_id, title, body)
        row = {"id": document_id, "kind": str(kind or "step"),
               "title": title, "path": str(relative_path), "status": "issued",
               "step_id": step["id"], "issued_at": time.time()}
        if not self.case.add_document(row):
            raise ValueError("document identifier is already used")
        step.setdefault("document_ids", []).append(document_id)
        step["status"] = "completed"
        step["completed_at"] = time.time()
        self.store.save(self.case)
        return row

    def close(self, *, reason: str, legal_basis: dict, document_id: str,
              title: str, body: str, user_confirmed: bool,
              competence_confirmed: bool, procedure_confirmed: bool) -> None:
        self._active()
        if not user_confirmed:
            raise ValueError("explicit user confirmation is required to close")
        if not competence_confirmed or not procedure_confirmed:
            raise ValueError("competence and procedural order must be confirmed")
        if not str(reason or "").strip():
            raise ValueError("closure requires its determined outcome")
        if not all(str((legal_basis or {}).get(key) or "").strip()
                   for key in ("source", "citation", "rule")):
            raise ValueError("closure requires a specific applicable legal basis")
        if not all(str(value or "").strip()
                   for value in (document_id, title, body)):
            raise ValueError("closure document number, title and text are required")
        if any(row.get("status") != "completed" for row in self.case.steps):
            raise ValueError("all started steps must be completed before closure")
        for step in self.case.steps:
            if unresolved_questions(step):
                raise ValueError("unanswered clarification blocks closure")
        row = self.issue_document(step_id=self._closure_step(),
                                  document_id=document_id, title=title, body=body,
                                  kind="closure")
        # Keep closure document as an explicit, separately issued record.
        self.case.close(reason=reason, legal_basis=legal_basis,
                        document_id=row["id"])
        self.case.start_confirmations["closure_confirmations"] = {
            "user_confirmed": True, "competence_confirmed": True,
            "procedure_confirmed": True, "confirmed_at": time.time(),
        }
        self.store.save(self.case)

    def _closure_step(self) -> str:
        # Closure is a document in the independent production chain. Its step
        # uses an internal stable id and cannot alter source-case numbering.
        number = max((int(row.get("number") or 0) for row in self.case.steps),
                     default=0) + 1
        step_id = f"closure-{number:03d}"
        self.case.steps.append({"id": step_id, "number": number,
                                "title": "Закрытие производства",
                                "instruction": "Документ о принятом решении",
                                "status": "pending", "clarification_rounds": [],
                                "document_ids": []})
        return step_id

    def _step(self, step_id: str) -> dict:
        row = next((item for item in self.case.steps if item.get("id") == step_id), None)
        if row is None:
            raise ValueError("production step not found")
        return row
