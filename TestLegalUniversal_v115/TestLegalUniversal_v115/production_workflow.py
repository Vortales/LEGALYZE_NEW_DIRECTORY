"""Independent production chain, clarification parser and issued documents.

This layer deliberately records operator-authored documents and confirmations;
it does not generate legal conclusions or certify that a citation is correct.
"""
from __future__ import annotations

import json
import re
import time
import uuid
from typing import Any, Callable

import production_cases


_NUMBERED_QUESTION = re.compile(r"^\s*(?:вопрос\s*)?(\d{1,3})[.)]\s*(.+?)\s*$", re.I)
_BULLET_QUESTION = re.compile(r"^\s*[-*•]\s+(.+?)\s*$")
_MATERIALITY_MARKER = re.compile(r"\s*\[BLOCKS_STEP\s*:\s*(yes|no)\]\s*$", re.I)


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
        suggestion = None
        marker = _MATERIALITY_MARKER.search(body)
        if marker:
            suggestion = marker.group(1).casefold() == "yes"
            body = body[:marker.start()].rstrip()
        base = identifier
        suffix = 2
        while identifier in seen:
            identifier = f"{base}-{suffix}"
            suffix += 1
        seen.add(identifier)
        questions.append({"id": identifier, "text": body, "answer": "",
                          "response_status": "pending",
                          # The AI may suggest materiality via BLOCKS_STEP, but
                          # suggestions are not authority. Even BLOCKS_STEP:no
                          # stays blocking until an operator confirms it.
                          "ai_materiality_suggestion": suggestion,
                          "material_to_step": True,
                          "answered_at": None})
    return questions


def parse_ai_document_response(response: str) -> dict[str, str]:
    """Validate and parse the marked structured AI document payload."""
    text = str(response or "").strip()
    start_marker = ProductionWorkflow.AI_DOCUMENT_START
    end_marker = ProductionWorkflow.AI_DOCUMENT_END
    start = text.find(start_marker)
    end = text.find(end_marker, start + len(start_marker))
    if start < 0 or end < 0:
        raise ValueError("AI document response markers are missing")
    raw = text[start + len(start_marker):end].strip()
    try:
        payload = json.loads(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError("AI document response is not valid JSON") from exc
    if not isinstance(payload, dict):
        raise ValueError("AI document response must be a JSON object")
    title = str(payload.get("title") or "").strip()
    body = str(payload.get("body") or "").strip()
    if not title or not body:
        raise ValueError("AI final document must contain title and body")
    return {"title": title, "body": body,
            "outcome": str(payload.get("outcome") or "").strip()}


def unresolved_questions(step: dict) -> list[dict]:
    unresolved = []
    for round_row in (step.get("clarification_rounds") or []):
        if not isinstance(round_row, dict) or round_row.get("closed"):
            continue
        for question in (round_row.get("questions") or []):
            if not isinstance(question, dict):
                continue
            if question.get("material_to_step", True) is False:
                continue
            answer = str(question.get("answer") or "").strip()
            raw_status = question.get("response_status")
            # Backward compatibility: older v112 records only had the answer
            # text. A non-empty legacy answer remains an explicit answer.
            status = (str(raw_status).strip().casefold() if raw_status is not None
                      else ("answered" if answer else "pending"))
            # Unknown and no_response are explicit recorded states, not answers
            # that permit a decision depending on the missing material.
            if status not in {"answered", "resolved"} or not answer:
                unresolved.append(question)
    return unresolved


class ProductionWorkflow:
    """Mutations for one separate production record and its own document chain."""

    AI_DOCUMENT_START = "===PRODUCTION_DOCUMENT_JSON==="
    AI_DOCUMENT_END = "===END_PRODUCTION_DOCUMENT_JSON==="

    def __init__(self, store: production_cases.ProductionCaseStore,
                 case: production_cases.ProductionCase,
                 document_number_allocator: Callable | None = None):
        if case.production_type != store.production_type:
            raise ValueError("production type does not match its storage")
        self.store = store
        self.case = case
        self.document_number_allocator = document_number_allocator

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

    def add_incoming_petition(self, *, text: str, petitioner: str = "",
                              received_at: str = "", attachments=None) -> dict:
        self._active()
        row = self.case.add_incoming_petition(
            text=text, petitioner=petitioner, received_at=received_at,
            attachments=attachments)
        self.store.save(self.case)
        return row

    def apply_adaptive_plan(self, proposed_steps: list[dict]) -> list[dict]:
        """Replace only the unfinished tail; retain completed work and state."""
        self._active()
        completed = [dict(row) for row in self.case.steps
                     if row.get("status") == "completed"]
        pending_by_title = {
            str(row.get("title") or "").strip().casefold(): row
            for row in self.case.steps if row.get("status") != "completed"
        }
        result = []
        for row in completed:
            row["number"] = len(result) + 1
            result.append(row)
        seen = {str(row.get("title") or "").strip().casefold() for row in completed}
        for raw in proposed_steps or []:
            if not isinstance(raw, dict):
                continue
            title = str(raw.get("title") or "").strip()
            instruction = str(raw.get("instruction") or raw.get("activity") or "").strip()
            if not title or title.casefold() in seen:
                continue
            previous = pending_by_title.get(title.casefold(), {})
            row = dict(previous) if previous else {
                "id": f"step-{uuid.uuid4().hex[:12]}", "status": "pending",
                "clarification_rounds": [], "document_ids": [],
                "created_at": time.time(),
            }
            row.update({"number": len(result) + 1, "title": title,
                        "instruction": instruction or title})
            result.append(row)
            seen.add(title.casefold())
        if not result and self.case.steps:
            raise ValueError("adaptive plan cannot remove every started step")
        self.case.steps = result
        self.store.save(self.case)
        return [dict(row) for row in result]

    def document_generation_request(self, step_id: str) -> str:
        """Build the AI request for a final, source-grounded production document."""
        self._active()
        step = self._step(step_id)
        if unresolved_questions(step):
            raise ValueError("unanswered clarification blocks document generation")
        basis = dict(step.get("legal_basis") or {})
        if not all(str(basis.get(key) or "").strip()
                   for key in ("source", "citation", "rule")):
            raise ValueError("document generation requires the step's specific legal basis")
        if not (step.get("confirmations") or {}).get("competence_confirmed"):
            raise ValueError("competence must be confirmed before document generation")
        if not (step.get("confirmations") or {}).get("procedure_confirmed"):
            raise ValueError("procedure must be confirmed before document generation")
        facts = []
        for fact in self.case.facts:
            facts.append({key: fact.get(key) for key in
                          ("key", "value", "status", "source", "source_ref")
                          if fact.get(key) not in (None, "")})
        answers = []
        for round_row in step.get("clarification_rounds") or []:
            for question in round_row.get("questions") or []:
                answers.append({"question": question.get("text", ""),
                                "answer": question.get("answer", ""),
                                "response_status": question.get("response_status") or
                                                  ("answered" if question.get("answer") else "pending"),
                                "material_to_step": question.get("material_to_step", True)})
        payload = {
            "production_type": self.case.production_type,
            "production_number": self.case.production_number,
            "source_case_id": self.case.source_case_id,
            "source_document_id": self.case.source_episode_id,
            "subject": self.case.subject,
            "event_summary": self.case.event_summary,
            "step_title": step.get("title", ""),
            "requested_action": step.get("instruction", ""),
            "legal_basis": basis,
            "facts_with_status_and_sources": facts,
            "clarification_answers": answers,
            "administrative_articles": self.case.administrative_articles,
        }
        return (
            "Подготовь окончательный документ именно для указанного шага и вида "
            "производства. Название и содержание частей документа выбери по "
            "ситуации и норме, проверенной по нормативному PDF, реально приложенному "
            "к текущему делу; не используй закрытый список заголовков. Источником "
            "правовых реквизитов и трактовки является только этот PDF, а не память, "
            "пример, прежний ответ или статическая константа. Placeholder «статья X, "
            "часть Y» — только пример формата, замени данными PDF. Если PDF "
            "отсутствует/нечитаем или норма не найдена, не угадывай: укажи в body, "
            "что основание не подтверждено и требует источника/проверки. Не выдумывай "
            "факты, источники, нормы, полномочия или процессуальные действия. "
            "Факт со статусом reported/unknown/no_material/no_response/disputed/refuted "
            "не описывай как доказанный. Если источник "
            "подтверждённого факта отсутствует или основание не позволяет оформить "
            "документ, верни в body явное указание на этот пробел и не утверждай "
            "неподтверждённый вывод. Верни только JSON между точными маркерами:\n"
            f"{self.AI_DOCUMENT_START}\n{{\"title\":\"...\",\"body\":\"...\","
            "\"outcome\":\"\"}}\n"
            f"{self.AI_DOCUMENT_END}\n\n"
            + json.dumps(payload, ensure_ascii=False, indent=2)
        )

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
                             question_id: str, answer: str,
                             response_status: str = "answered") -> None:
        """Record an explicit answer or an explicit unknown/no-response state.

        Only an actual answer resolves a material question. Recording
        ``unknown`` or ``no_response`` preserves the state for the AI and
        history without treating it as evidence or permission to finish the
        dependent step.
        """
        self._active()
        answer = str(answer or "").strip()
        status = str(response_status or "answered").strip().casefold()
        if status not in {"answered", "unknown", "no_response"}:
            raise ValueError("clarification response status is not recognized")
        if status == "answered" and not answer:
            raise ValueError("an explicit user answer is required")
        if status in {"unknown", "no_response"} and not answer:
            answer = "Неизвестно" if status == "unknown" else "Ответ не получен"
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
        question["response_status"] = status
        question["answered_at"] = time.time()
        self.store.save(self.case)

    def set_clarification_materiality(self, step_id: str, round_id: str,
                                     question_id: str, *,
                                     material_to_step: bool,
                                     user_confirmed: bool, reason: str = "") -> None:
        """Explicitly scope a question to this step; never infer irrelevance."""
        self._active()
        if not user_confirmed:
            raise ValueError("operator confirmation is required to change materiality")
        if material_to_step is False and not str(reason or "").strip():
            raise ValueError("marking a question non-blocking requires a reason")
        step = self._step(step_id)
        round_row = next((row for row in step.get("clarification_rounds", [])
                          if row.get("id") == round_id), None)
        if round_row is None or round_row.get("closed"):
            raise ValueError("clarification round is unavailable")
        question = next((row for row in round_row.get("questions", [])
                         if row.get("id") == question_id), None)
        if question is None:
            raise ValueError("clarification question is unavailable")
        question["material_to_step"] = bool(material_to_step)
        question["materiality_decision"] = {
            "user_confirmed": True,
            "ai_suggestion": question.get("ai_materiality_suggestion"),
            "reason": str(reason or "").strip(),
            "recorded_at": time.time(),
        }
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
        blockers = unresolved_questions({"clarification_rounds": [round_row]})
        if blockers:
            raise ValueError("unanswered material clarification keeps this step open")
        round_row.update({"closed": True, "closed_by_user": True,
                          "closure_reason": str(reason).strip(),
                          "closed_at": time.time()})
        self.store.save(self.case)

    def issue_document(self, *, step_id: str, document_id: str,
                       title: str, body: str, kind: str = "step",
                       outcome: str = "") -> dict:
        self._active()
        step = self._step(step_id)
        requested_id = str(document_id or "").strip()
        title = str(title or "").strip()
        body = str(body or "").strip()
        if not title or not body or (not requested_id and not self.document_number_allocator):
            raise ValueError("document title and text are required; number must be allocated")
        if self.document_number_allocator:
            document_id = str(self.document_number_allocator(
                self.case, step, requested_id) or "").strip()
        else:
            document_id = requested_id
        if not document_id:
            raise ValueError("shared source document number could not be allocated")
        normalized_outcome = str(outcome or "").strip().casefold()
        if step.get("mandatory_petition_response") and normalized_outcome not in {
                "full", "partial", "refused"}:
            raise ValueError("petition response requires full, partial or refused outcome")
        if unresolved_questions(step):
            raise ValueError("unanswered clarification blocks document issuance")
        relative_path = self.store.write_document(self.case, document_id, title, body)
        row = {"id": document_id, "kind": str(kind or "step"),
               "title": title, "path": str(relative_path), "status": "issued",
               "step_id": step["id"], "outcome": normalized_outcome,
               "requested_number": requested_id,
               "issued_at": time.time()}
        if not self.case.add_document(row):
            raise ValueError("document identifier is already used")
        step.setdefault("document_ids", []).append(document_id)
        step["status"] = "completed"
        step["completed_at"] = time.time()
        if step.get("mandatory_petition_response"):
            petition = next((item for item in self.case.incoming_petitions
                             if item.get("id") == step.get("petition_id")), None)
            if petition is None:
                raise ValueError("registered petition for mandatory answer is missing")
            petition["status"] = "answered"
            petition["response_document_id"] = document_id
            petition["outcome"] = normalized_outcome
        self.store.save(self.case)
        return row

    def issue_ai_document(self, *, step_id: str, response: str,
                          document_id: str = "") -> dict:
        """Parse the structured AI result and persist it as the final document."""
        payload = parse_ai_document_response(response)
        return self.issue_document(
            step_id=step_id, document_id=document_id, title=payload["title"],
            body=payload["body"], kind="ai_final",
            outcome=payload.get("outcome", ""))

    def close(self, *, reason: str, legal_basis: dict, document_id: str,
              title: str, body: str, user_confirmed: bool,
              competence_confirmed: bool, procedure_confirmed: bool,
              indictment_ready: bool = False) -> None:
        self._active()
        if not user_confirmed:
            raise ValueError("explicit user confirmation is required to close")
        if indictment_ready and self.case.production_type != production_cases.production_registry.CRIMINAL:
            raise ValueError("indictment readiness applies only to a criminal production")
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
                        document_id=row["id"],
                        indictment_ready=bool(indictment_ready))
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
