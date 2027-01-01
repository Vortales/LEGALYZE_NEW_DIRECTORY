"""Atomic same-act transition between linked administrative and criminal branches.

The coordinator persists both separate documents and both branch histories as a
single compensated transaction. It does not assess substantive law; the caller
must supply the AI proposals, specific bases, and explicit employee checks.
"""
from __future__ import annotations

from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import time
from typing import Callable

import production_cases
import production_registry

TRANSITION_START = "===SAME_ACT_TRANSITION_JSON==="
TRANSITION_END = "===END_SAME_ACT_TRANSITION_JSON==="


def _text(value) -> str:
    return str(value or "").strip()


def _atomic_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix="transition-draft-", suffix=".tmp",
                                     dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def _restore_bytes(path: Path, previous: bytes | None) -> None:
    if previous is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".rollback.tmp")
    temporary.write_bytes(previous)
    os.replace(temporary, path)


def _stable_transition_id(administrative_case) -> str:
    seed = "|".join((administrative_case.production_id,
                     administrative_case.source_case_id,
                     administrative_case.source_episode_id))
    return "same-act-" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:24]


def build_ai_transition_request(administrative_case) -> str:
    """Ask AI for two separate same-act transition proposals, not a decision."""
    payload = {
        "source_case_id": administrative_case.source_case_id,
        "source_episode_id": administrative_case.source_episode_id,
        "administrative_production": {
            "production_id": administrative_case.production_id,
            "production_number": administrative_case.production_number,
            "status": administrative_case.status,
            "legal_basis": administrative_case.legal_basis,
            "facts": administrative_case.facts,
            "documents": administrative_case.documents,
            "steps": administrative_case.steps,
        },
    }
    return (
        "Оцени только представленные материалы и нормативные PDF, фактически "
        "приложенные к текущему делу. Используй PDF как единственный источник "
        "правовых реквизитов и трактовок; не переноси нормы или выводы из памяти, "
        "примеров, прошлых ответов и статических данных. Placeholder «статья X, "
        "часть Y» — только пример формата. Если нужный PDF отсутствует, нечитаем "
        "или не содержит нужного положения, не угадывай и явно укажи пробел. "
        "Проверь, относится ли возможное уголовное производство к тому же "
        "деянию, что и активное административное производство. Не смешивай "
        "этот переход с самостоятельным административным нарушением. Если "
        "основание для любой части перехода не подтверждается, укажи пробел, "
        "не придумывай норму, полномочие или форму документа. Предложи два "
        "раздельных печатных документа: закрытие административной ветви и "
        "начало уголовной. Названия свободные; поля этапа/действия не выводи "
        "из заголовка. Не утверждай юридическую истинность вывода. Верни "
        "только JSON между точными маркерами:\n"
        f"{TRANSITION_START}\n"
        "{\"same_act\":true,\"same_act_analysis\":\"...\","
        "\"administrative_closure\":{\"title\":\"...\",\"body\":\"...\","
        "\"legal_basis\":{\"source\":\"...\",\"citation\":\"...\",\"rule\":\"...\"}},"
        "\"criminal_start\":{\"title\":\"...\",\"body\":\"...\","
        "\"legal_basis\":{\"source\":\"...\",\"citation\":\"...\",\"rule\":\"...\"}}}\n"
        f"{TRANSITION_END}\n\n"
        + json.dumps(payload, ensure_ascii=False, indent=2)
    )


def parse_ai_transition_response(response: str) -> dict:
    """Parse both AI proposals without treating them as legal validation."""
    text = str(response or "").strip()
    start = text.find(TRANSITION_START)
    end = text.find(TRANSITION_END, start + len(TRANSITION_START))
    if start < 0 or end < 0:
        raise ValueError("same-act transition response markers are missing")
    raw = text[start + len(TRANSITION_START):end].strip()
    try:
        payload = json.loads(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError("same-act transition response is not valid JSON") from exc
    if not isinstance(payload, dict):
        raise ValueError("same-act transition response must be a JSON object")
    if payload.get("same_act") is not True:
        raise ValueError("AI did not propose a same-act transition")
    result = {"same_act_analysis": str(payload.get("same_act_analysis") or "").strip()}
    for key in ("administrative_closure", "criminal_start"):
        item = payload.get(key)
        if not isinstance(item, dict):
            raise ValueError(f"{key} proposal is missing")
        basis = dict(item.get("legal_basis") or {})
        if not _text(item.get("title")) or not _text(item.get("body")):
            raise ValueError(f"{key} title and body are required")
        if not all(_text(basis.get(field))
                   for field in ("source", "citation", "rule")):
            raise ValueError(f"{key} legal basis is incomplete")
        result[key] = {"title": _text(item.get("title")),
                       "body": str(item.get("body") or "").strip(),
                       "legal_basis": basis}
    return result


def commit_same_act_transition(*, administrative_store,
                               administrative_case,
                               criminal_store,
                               source_store,
                               source_case,
                               initials: str,
                               criminal_start_basis: dict,
                               administrative_closure_basis: dict,
                               criminal_start_title: str,
                               criminal_start_body: str,
                               ai_response: str = "",
                               administrative_closure_title: str,
                               administrative_closure_body: str,
                               same_act_confirmed: bool,
                               competent_person_confirmed: bool,
                               procedure_confirmed: bool,
                               user_confirmed: bool,
                               document_number_allocator: Callable,
                               when: datetime | None = None) -> dict:
    """Commit the two-document same-act transition or roll it back completely.

    AI proposals and their cited bases are archived as a draft before any
    branch mutation. The returned ``allowed`` flag is true only after both
    branch records, both documents, and the source backlink are persisted.
    A failure restores prior case JSON and removes all newly issued files and
    the new criminal case; the draft and the audit cancellation remain.
    """
    admin = administrative_case
    if admin is None or admin.production_type != production_registry.ADMINISTRATIVE:
        return {"allowed": False, "reason": "administrative_case_required"}
    if criminal_store.production_type != production_registry.CRIMINAL:
        return {"allowed": False, "reason": "criminal_store_required"}
    if not callable(document_number_allocator):
        return {"allowed": False, "reason": "shared_document_allocator_required"}
    if not _text(criminal_start_title) or not _text(criminal_start_body):
        return {"allowed": False, "reason": "criminal_start_document_incomplete"}
    if not _text(administrative_closure_title) or not _text(administrative_closure_body):
        return {"allowed": False, "reason": "administrative_closure_document_incomplete"}

    source = source_store.load(admin.source_case_id)
    if source is None or str(getattr(source, "number", "")) != admin.source_case_id:
        return {"allowed": False, "reason": "source_case_unavailable"}
    if source_case is not None and str(getattr(source_case, "number", "")) != admin.source_case_id:
        return {"allowed": False, "reason": "source_case_mismatch"}
    if admin.status != production_cases.STATUS_ACTIVE:
        return {"allowed": False, "reason": "administrative_production_not_active"}

    transition_id = _stable_transition_id(admin)
    existing = criminal_store.load(transition_id)
    if existing is not None:
        prior = next((row for row in admin.steps
                      if row.get("event") == "same_act_transition"
                      and row.get("criminal_start_document_id")), None)
        if prior:
            return {"allowed": True, "reason": "transition_already_recorded",
                    "criminal_case": existing}
        return {"allowed": False, "reason": "transition_record_requires_manual_review"}

    draft_dir = administrative_store._case_path(admin.production_id).parent / "drafts"
    draft_path = draft_dir / f"{transition_id}.json"
    draft = {
        "type": production_cases.CLOSE_REASON_SAME_ACT_CRIMINAL_TRANSITION,
        "source_case_id": admin.source_case_id,
        "source_episode_id": admin.source_episode_id,
        "criminal_start": {"title": _text(criminal_start_title),
                           "body": str(criminal_start_body or ""),
                           "legal_basis": dict(criminal_start_basis or {})},
        "administrative_closure": {
            "title": _text(administrative_closure_title),
            "body": str(administrative_closure_body or ""),
            "legal_basis": dict(administrative_closure_basis or {})},
        "confirmations": {
            "user_confirmed": bool(user_confirmed),
            "competent_person_confirmed": bool(competent_person_confirmed),
            "procedure_confirmed": bool(procedure_confirmed),
            "recorded_at": time.time(),
        },
    }
    draft["ai_response_raw"] = str(ai_response or "")
    if ai_response:
        try:
            proposal = parse_ai_transition_response(ai_response)
        except ValueError as exc:
            draft["proposal_parse_error"] = str(exc)
            try:
                _atomic_json(draft_path, draft)
            except Exception as save_exc:
                return {"allowed": False, "reason": "transition_draft_save_failed",
                        "error": str(save_exc), "draft_path": str(draft_path)}
            return {"allowed": False, "reason": "ai_transition_proposal_invalid",
                    "error": str(exc), "draft_path": str(draft_path)}
        administrative_closure_title = proposal["administrative_closure"]["title"]
        administrative_closure_body = proposal["administrative_closure"]["body"]
        administrative_closure_basis = proposal["administrative_closure"]["legal_basis"]
        criminal_start_title = proposal["criminal_start"]["title"]
        criminal_start_body = proposal["criminal_start"]["body"]
        criminal_start_basis = proposal["criminal_start"]["legal_basis"]
        draft["administrative_closure"] = proposal["administrative_closure"]
        draft["criminal_start"] = proposal["criminal_start"]
        draft["ai_proposal"] = proposal
    else:
        draft["ai_proposal"] = {
            "administrative_closure": draft["administrative_closure"],
            "criminal_start": draft["criminal_start"],
        }
    try:
        _atomic_json(draft_path, draft)
    except Exception as exc:
        return {"allowed": False, "reason": "transition_draft_save_failed",
                "error": str(exc), "draft_path": str(draft_path)}

    # Check the staff confirmation and both legal/competence bases before a
    # criminal DJA number or either shared document number can be allocated.
    basis_probe = production_cases.same_act_transition_gate(
        same_act=bool(same_act_confirmed), criminal_start=criminal_start_basis,
        administrative_closure=administrative_closure_basis,
        competent_person_confirmed=competent_person_confirmed,
        procedure_confirmed=procedure_confirmed,
        user_confirmed=user_confirmed,
        closure_document_id="probe-closure",
        criminal_start_document_id="probe-start")
    if not basis_probe["allowed"]:
        return {"allowed": False, "reason": basis_probe["reason"],
                "missing": basis_probe["missing"], "draft_path": str(draft_path)}

    criminal_case_path = criminal_store._case_path(transition_id)
    if criminal_case_path.exists():
        return {"allowed": False, "reason": "criminal_transition_record_exists",
                "draft_path": str(draft_path)}
    admin_case_path = administrative_store._case_path(admin.production_id)
    source_case_path = source_store.path(admin.source_case_id)
    admin_before = admin_case_path.read_bytes() if admin_case_path.is_file() else None
    source_before = source_case_path.read_bytes() if source_case_path.is_file() else None
    admin_snapshot = production_cases.ProductionCase.from_dict(admin.to_dict())
    created_document_paths: list[Path] = []
    admin_documents_dir = admin_case_path.parent / "documents"
    admin_documents_before = ({item.resolve() for item in admin_documents_dir.iterdir()}
                              if admin_documents_dir.exists() else set())
    created_criminal = False
    reserved = False
    when = when or datetime.now()
    try:
        reserved = True
        created_criminal = True
        criminal, create_result = criminal_store.create(
            initials=initials, source_case_id=admin.source_case_id,
            source_episode_id=admin.source_episode_id,
            route=admin.route, mode=admin.mode,
            legal_basis=criminal_start_basis,
            user_confirmed=True,
            competence_confirmed=competent_person_confirmed,
            procedure_confirmed=procedure_confirmed,
            subject=admin.subject, event_summary=admin.event_summary,
            facts=[dict(item) for item in admin.facts],
            when=when, production_id=transition_id)
        if not create_result.get("allowed") or criminal is None:
            production_registry.cancel_reservation(
                criminal_store.root.parent,
                production_type=production_registry.CRIMINAL,
                initials=initials, source_case_id=admin.source_case_id,
                production_id=transition_id,
                reason="atomic same-act transition start gate failed")
            reserved = False
            created_criminal = False
            return {"allowed": False, "reason": create_result.get("reason")
                    or "criminal_production_create_failed",
                    "missing": create_result.get("missing", []),
                    "draft_path": str(draft_path)}
        created_criminal = True
        reserved = True

        admin_step_id = f"transition-close-{transition_id[-8:]}"
        admin_step = {"id": admin_step_id, "number": max(
            (int(row.get("number") or 0) for row in admin.steps
             if isinstance(row, dict)), default=0) + 1,
            "title": "Закрыть административную ветвь по тому же деянию",
            "instruction": "Отдельный документ закрытия при переходе в уголовную ветвь",
            "status": "pending", "clarification_rounds": [],
            "document_ids": [], "created_at": time.time()}
        criminal_step = criminal.steps[0]

        closure_id = _text(document_number_allocator(
            admin, admin_step, "same-act-administrative-closure"))
        criminal_start_id = _text(document_number_allocator(
            criminal, criminal_step, "same-act-criminal-start"))
        gate = production_cases.same_act_transition_gate(
            same_act=True, criminal_start=criminal_start_basis,
            administrative_closure=administrative_closure_basis,
            competent_person_confirmed=competent_person_confirmed,
            procedure_confirmed=procedure_confirmed,
            user_confirmed=user_confirmed,
            closure_document_id=closure_id,
            criminal_start_document_id=criminal_start_id)
        if not gate["allowed"]:
            raise ValueError("transition blocked: " + ", ".join(gate["missing"]))

        closure_rel = administrative_store.write_document(
            admin, closure_id, administrative_closure_title,
            administrative_closure_body)
        closure_path = admin_case_path.parent / "documents" / closure_rel.name
        created_document_paths.append(closure_path)
        start_rel = criminal_store.write_document(
            criminal, criminal_start_id, criminal_start_title,
            criminal_start_body)
        start_path = criminal_case_path.parent / "documents" / start_rel.name
        created_document_paths.append(start_path)

        closure_row = {
            "id": closure_id, "kind": "closure", "title": _text(administrative_closure_title),
            "path": str(closure_rel), "status": "issued",
            "step_id": admin_step_id, "issued_at": time.time(),
        }
        start_row = {
            "id": criminal_start_id, "kind": "start", "title": _text(criminal_start_title),
            "path": str(start_rel), "status": "issued",
            "step_id": criminal_step["id"], "issued_at": time.time(),
        }
        if not admin.add_document(closure_row) or not criminal.add_document(start_row):
            raise ValueError("transition document identifier is already used")
        admin_step["document_ids"].append(closure_id)
        admin_step["status"] = "completed"
        admin_step["completed_at"] = time.time()
        admin.steps.append(admin_step)
        criminal_step["document_ids"] = list(criminal_step.get("document_ids") or [])
        criminal_step["document_ids"].append(criminal_start_id)
        criminal_step["status"] = "completed"
        criminal_step["completed_at"] = time.time()

        result = production_cases.record_same_act_transition(
            admin, criminal,
            criminal_start_basis=criminal_start_basis,
            administrative_closure_basis=administrative_closure_basis,
            competent_person_confirmed=competent_person_confirmed,
            procedure_confirmed=procedure_confirmed,
            closure_document_id=closure_id,
            criminal_start_document_id=criminal_start_id,
            user_confirmed=user_confirmed)
        if not result.get("allowed"):
            raise ValueError("transition recording failed: " + str(result.get("reason")))
        admin.start_confirmations["closure_confirmations"] = {
            "user_confirmed": True,
            "competent_person_confirmed": True,
            "procedure_confirmed": True,
            "confirmed_at": time.time(),
        }
        criminal.start_confirmations["same_act_transition_confirmed"] = {
            "user_confirmed": True,
            "competent_person_confirmed": True,
            "procedure_confirmed": True,
            "confirmed_at": time.time(),
        }

        # The document allocator may have persisted shared source numbers.
        # Reload before writing the backlink so those reservations survive.
        source = source_store.load(admin.source_case_id)
        if source is None:
            raise OSError("source case disappeared during transition")
        reference = {
            "production_id": criminal.production_id,
            "production_type": criminal.production_type,
            "production_number": criminal.production_number,
            "source_episode_id": criminal.source_episode_id,
            "route": criminal.route, "mode": criminal.mode,
            "status": criminal.status,
        }
        source.add_production_ref(reference)
        if administrative_store.save(admin) is None:
            raise OSError("administrative transition record did not persist")
        if criminal_store.save(criminal) is None:
            raise OSError("criminal transition record did not persist")
        saved_source = source_store.save(source, force=True)
        if saved_source is None:
            raise OSError("source backlink did not persist")
        return {"allowed": True, "reason": "transition_committed",
                "administrative_case": admin, "criminal_case": criminal,
                "transition": result.get("transition"),
                "draft_path": str(draft_path)}
    except Exception as exc:
        # Compensate every persisted branch/source JSON and newly written final
        # file. Draft remains untouched so the operator can retry/review.
        rollback_errors = []
        try:
            _restore_bytes(admin_case_path, admin_before)
        except OSError as rollback_exc:
            rollback_errors.append(f"administrative case restore: {rollback_exc}")
        try:
            _restore_bytes(source_case_path, source_before)
        except OSError as rollback_exc:
            rollback_errors.append(f"source case restore: {rollback_exc}")
        for path in created_document_paths:
            try:
                path.unlink(missing_ok=True)
            except OSError as rollback_exc:
                rollback_errors.append(f"document cleanup {path}: {rollback_exc}")
        if admin_documents_dir.exists():
            for path in admin_documents_dir.iterdir():
                if path.resolve() not in admin_documents_before:
                    try:
                        path.unlink(missing_ok=True)
                    except OSError as rollback_exc:
                        rollback_errors.append(f"partial document cleanup {path}: {rollback_exc}")
        if created_criminal:
            try:
                shutil.rmtree(criminal_case_path.parent)
            except FileNotFoundError:
                pass
            except OSError as rollback_exc:
                rollback_errors.append(f"criminal case cleanup: {rollback_exc}")
        if reserved:
            try:
                cancelled = production_registry.cancel_reservation(
                    criminal_store.root.parent,
                    production_type=production_registry.CRIMINAL,
                    initials=initials, source_case_id=admin.source_case_id,
                    production_id=transition_id,
                    reason="atomic same-act transition rolled back")
                if not cancelled:
                    rollback_errors.append("criminal DJA reservation was not cancelled")
            except Exception as rollback_exc:
                rollback_errors.append(f"criminal DJA cancellation: {rollback_exc}")
        admin.__dict__.clear()
        admin.__dict__.update(admin_snapshot.__dict__)
        return {"allowed": False,
                "reason": "transition_rolled_back" if not rollback_errors
                          else "transition_rollback_incomplete",
                "error": str(exc) or type(exc).__name__,
                "rollback_errors": rollback_errors,
                "draft_path": str(draft_path)}
