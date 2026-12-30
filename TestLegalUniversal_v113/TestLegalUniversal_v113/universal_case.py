"""Unified one-situation case with person-scoped, independent proceedings.

This module intentionally has no Qt dependency. It is a fresh v113 schema: it
never imports or migrates the older administrative/criminal branch registries.
Each article/episode is an independently resolvable position; a person and then
the overall case complete only after every included position is resolved.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
import json
import os
from pathlib import Path
import re
import tempfile
import time
from typing import Any
import uuid


TRACK_CRIMINAL = "criminal"
TRACK_ADMINISTRATIVE = "administrative"
TRACK_TYPES = frozenset({TRACK_CRIMINAL, TRACK_ADMINISTRATIVE})
CASE_OPEN = "open"
CASE_READY_FOR_DJA = "ready_for_dja"
CASE_FINALIZED = "finalized"
CASE_CLOSED = "closed"
POSITION_OPEN = "open"
POSITION_ACTIVE = "in_progress"
POSITION_RESOLVED = "resolved"
TRACK_RESOLVED = "resolved"
QUALIFICATION_POSSIBLE = "possible"
QUALIFICATION_CONFIRMED = "confirmed"
QUALIFICATION_NOT_APPLICABLE = "not_applicable"
QUALIFICATION_STATES = frozenset({
    QUALIFICATION_POSSIBLE, QUALIFICATION_CONFIRMED,
    QUALIFICATION_NOT_APPLICABLE,
})
FACT_STATES = frozenset({
    "reported", "confirmed", "unknown", "disputed", "refuted",
    "no_material", "no_response",
})


def _text(value: Any) -> str:
    return str(value or "").strip()


def _id(value: Any = "") -> str:
    return re.sub(r"[^A-Za-zА-Яа-яЁё0-9_.-]+", "_", _text(value))[:100].strip("._-")


def _utc_now() -> float:
    return time.time()


def _normalize_initials(value: str) -> str:
    result = re.sub(r"[^A-ZА-ЯЁ]", "", _text(value).upper())
    if not result:
        raise ValueError("Укажите инициалы ответственного для номера DJA")
    return result[:4]


@dataclass
class UniversalCase:
    """One case for one situation/appeal, containing all involved persons."""
    case_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    title: str = ""
    source_kind: str = "situation"
    source_text: str = ""
    origin_case_id: str = ""
    origin_document_id: str = ""
    origin_mode: str = ""
    status: str = CASE_OPEN
    persons: list[dict] = field(default_factory=list)
    facts: list[dict] = field(default_factory=list)
    intermediate_documents: list[dict] = field(default_factory=list)
    final_dja: dict = field(default_factory=dict)
    as_decision: dict = field(default_factory=dict)
    created_at: float = field(default_factory=_utc_now)
    updated_at: float = field(default_factory=_utc_now)
    closed_at: float | None = None

    def __post_init__(self) -> None:
        self.case_id = _id(self.case_id) or uuid.uuid4().hex
        self.title = _text(self.title)
        self.source_kind = _text(self.source_kind) or "situation"
        self.source_text = str(self.source_text or "")
        self.origin_case_id = _text(self.origin_case_id)
        self.origin_document_id = _text(self.origin_document_id)
        self.origin_mode = _text(self.origin_mode)
        self.persons = [dict(row) for row in self.persons if isinstance(row, dict)]
        self.facts = [dict(row) for row in self.facts if isinstance(row, dict)]
        self.intermediate_documents = [dict(row) for row in self.intermediate_documents
                                       if isinstance(row, dict)]
        self.final_dja = dict(self.final_dja) if isinstance(self.final_dja, dict) else {}
        self.as_decision = dict(self.as_decision) if isinstance(self.as_decision, dict) else {}

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: dict | None) -> "UniversalCase":
        data = payload if isinstance(payload, dict) else {}
        names = cls.__dataclass_fields__
        return cls(**{key: value for key, value in data.items() if key in names})

    def _touch(self) -> None:
        self.updated_at = _utc_now()

    def add_person(self, *, name: str, person_id: str = "", role: str = "",
                   phone: str = "", department: str = "", title: str = "",
                   person_id_value: str = "") -> dict:
        if self.status in {CASE_FINALIZED, CASE_CLOSED}:
            raise ValueError("Нельзя добавлять участника после формирования итогового DJA")
        name = _text(name)
        if not name:
            raise ValueError("У участника должно быть имя")
        row = {
            "id": _id(person_id) or uuid.uuid4().hex,
            "name": name,
            "person_id": _text(person_id_value),
            "role": _text(role),
            "phone": _text(phone),
            "department": _text(department),
            "title": _text(title),
            "tracks": [],
            "created_at": _utc_now(),
        }
        if any(str(item.get("id")) == row["id"] for item in self.persons):
            raise ValueError("Такой участник уже есть в деле")
        self.persons.append(row)
        self._refresh_lifecycle()
        return row

    def person(self, person_id: str) -> dict:
        wanted = _id(person_id)
        row = next((item for item in self.persons if _id(item.get("id")) == wanted), None)
        if row is None:
            raise KeyError(f"Участник не найден: {person_id}")
        return row

    def add_track(self, person_id: str, track_type: str, *, title: str = "") -> dict:
        if self.status in {CASE_FINALIZED, CASE_CLOSED}:
            raise ValueError("Нельзя добавлять производство после формирования итогового DJA")
        kind = _text(track_type).casefold()
        if kind not in TRACK_TYPES:
            raise ValueError("Тип производства должен быть criminal или administrative")
        person = self.person(person_id)
        if any(row.get("type") == kind for row in person.get("tracks", [])):
            raise ValueError("У этого лица уже есть такое производство; добавьте позицию в него")
        row = {
            "id": uuid.uuid4().hex,
            "type": kind,
            "title": _text(title) or ("Уголовное производство" if kind == TRACK_CRIMINAL
                                      else "Административное производство"),
            "status": CASE_OPEN,
            "positions": [],
            "outcome": "",
            "created_at": _utc_now(),
        }
        person.setdefault("tracks", []).append(row)
        self._refresh_lifecycle()
        return row

    def track(self, person_id: str, track_id: str) -> dict:
        person = self.person(person_id)
        row = next((item for item in person.get("tracks", [])
                    if _id(item.get("id")) == _id(track_id)), None)
        if row is None:
            raise KeyError(f"Производство не найдено: {track_id}")
        return row

    def add_position(self, person_id: str, track_id: str, *, article: str,
                     episode: str = "", qualification: str = QUALIFICATION_POSSIBLE,
                     facts: list[str] | None = None,
                     evidence: list[str] | None = None) -> dict:
        if self.status in {CASE_FINALIZED, CASE_CLOSED}:
            raise ValueError("Нельзя добавлять позицию после формирования итогового DJA")
        track = self.track(person_id, track_id)
        article = _text(article)
        if not article:
            raise ValueError("Укажите статью или правовую норму")
        if qualification not in QUALIFICATION_STATES:
            raise ValueError("Неверный статус правовой квалификации")
        if qualification == QUALIFICATION_CONFIRMED and not _text(episode):
            raise ValueError("Подтверждённая квалификация требует описания конкретного эпизода")
        row = {
            "id": uuid.uuid4().hex,
            "article": article,
            "episode": _text(episode),
            "qualification": qualification,
            "status": POSITION_OPEN,
            "facts": [_text(item) for item in facts or [] if _text(item)],
            "evidence": [_text(item) for item in evidence or [] if _text(item)],
            "outcome": "",
            "created_at": _utc_now(),
            "resolved_at": None,
        }
        track.setdefault("positions", []).append(row)
        track["status"] = CASE_OPEN
        self._refresh_lifecycle()
        return row

    def position(self, person_id: str, track_id: str, position_id: str) -> dict:
        track = self.track(person_id, track_id)
        row = next((item for item in track.get("positions", [])
                    if _id(item.get("id")) == _id(position_id)), None)
        if row is None:
            raise KeyError(f"Позиция не найдена: {position_id}")
        return row

    def update_position(self, person_id: str, track_id: str, position_id: str, *,
                        facts: list[str] | None = None,
                        evidence: list[str] | None = None,
                        qualification: str | None = None) -> dict:
        row = self.position(person_id, track_id, position_id)
        if row.get("status") == POSITION_RESOLVED:
            raise ValueError("Закрытая позиция не редактируется; откройте новую позицию/эпизод")
        if facts is not None:
            row["facts"] = [_text(item) for item in facts if _text(item)]
        if evidence is not None:
            row["evidence"] = [_text(item) for item in evidence if _text(item)]
        if qualification is not None:
            if qualification not in QUALIFICATION_STATES:
                raise ValueError("Неверный статус правовой квалификации")
            if (qualification == QUALIFICATION_CONFIRMED
                    and not _text(row.get("episode"))):
                raise ValueError("Подтверждённая квалификация требует описания эпизода")
            row["qualification"] = qualification
        row["status"] = POSITION_ACTIVE
        self._refresh_lifecycle()
        return row

    def resolve_position(self, person_id: str, track_id: str, position_id: str,
                         *, outcome: str, facts: list[str] | None = None,
                         evidence: list[str] | None = None) -> dict:
        row = self.position(person_id, track_id, position_id)
        outcome = _text(outcome)
        if not outcome:
            raise ValueError("Для закрытия позиции укажите её отдельный исход")
        if facts is not None:
            row["facts"] = [_text(item) for item in facts if _text(item)]
        if evidence is not None:
            row["evidence"] = [_text(item) for item in evidence if _text(item)]
        row.update({"status": POSITION_RESOLVED, "outcome": outcome,
                    "resolved_at": _utc_now()})
        track = self.track(person_id, track_id)
        track["status"] = (TRACK_RESOLVED if track.get("positions")
                           and all(p.get("status") == POSITION_RESOLVED
                                   for p in track["positions"]) else CASE_OPEN)
        self._refresh_lifecycle()
        return row

    def resolve_empty_track(self, person_id: str, track_id: str, *,
                            outcome: str, facts: list[str] | None = None,
                            evidence: list[str] | None = None) -> dict:
        """Explicitly close a production in which no article/episode applies."""
        track = self.track(person_id, track_id)
        if track.get("positions"):
            raise ValueError("Производство с позициями закрывается по каждой позиции отдельно")
        outcome = _text(outcome)
        if not outcome:
            raise ValueError("Укажите, почему в этом производстве нет разрешаемых позиций")
        track.update({
            "status": TRACK_RESOLVED,
            "outcome": outcome,
            "resolution_facts": [_text(item) for item in facts or [] if _text(item)],
            "resolution_evidence": [_text(item) for item in evidence or [] if _text(item)],
            "resolved_at": _utc_now(),
        })
        self._refresh_lifecycle()
        return track

    def add_fact_revision(self, *, fact_key: str, value: str, status: str,
                          source: str, note: str = "") -> dict:
        """Append a fact revision; the latest revision is the sole current value."""
        if self.status in {CASE_FINALIZED, CASE_CLOSED}:
            raise ValueError("Факты итогового DJA после формирования не меняются")
        key, value, source = _text(fact_key), _text(value), _text(source)
        status = _text(status).casefold()
        if not key or not value or status not in FACT_STATES:
            raise ValueError("Нужны ключ, значение и допустимый статус факта")
        if status == "confirmed" and not source:
            raise ValueError("Подтверждённому факту нужен конкретный источник")
        previous = self.current_fact(key)
        revision = {
            "id": uuid.uuid4().hex,
            "key": key,
            "value": value,
            "status": status,
            "source": source,
            "note": _text(note),
            "revision": 1 + max((int(row.get("revision") or 0)
                                  for row in self.facts if row.get("key") == key),
                                 default=0),
            "supersedes": str(previous.get("id") or "") if previous else "",
            "recorded_at": _utc_now(),
        }
        self.facts.append(revision)
        if previous and any(previous.get(key) != revision.get(key)
                            for key in ("value", "status", "source")):
            self._reopen_positions_for_fact_revision(key, revision)
        else:
            self._touch()
        return revision

    def _reopen_positions_for_fact_revision(self, fact_key: str, revision: dict) -> None:
        """Require re-review when an already used fact receives a new value."""
        now = _utc_now()
        reopened = False
        for person in self.persons:
            for track in person.get("tracks", []):
                for position in track.get("positions", []):
                    if position.get("status") != POSITION_RESOLVED:
                        continue
                    history = position.setdefault("resolution_history", [])
                    history.append({
                        "outcome": position.get("outcome", ""),
                        "resolved_at": position.get("resolved_at"),
                        "reopened_by_fact_key": fact_key,
                        "fact_revision_id": revision.get("id", ""),
                        "reopened_at": now,
                    })
                    position["status"] = POSITION_OPEN
                    position["outcome"] = ""
                    position["resolved_at"] = None
                    track["status"] = CASE_OPEN
                    reopened = True
        if reopened:
            self.status = CASE_OPEN
        self._touch()

    def current_fact(self, fact_key: str) -> dict | None:
        rows = [row for row in self.facts if row.get("key") == _text(fact_key)]
        return max(rows, key=lambda row: (int(row.get("revision") or 0),
                                          float(row.get("recorded_at") or 0))) if rows else None

    def current_facts(self) -> list[dict]:
        latest: dict[str, dict] = {}
        for row in self.facts:
            key = _text(row.get("key"))
            if not key:
                continue
            old = latest.get(key)
            if old is None or (int(row.get("revision") or 0),
                               float(row.get("recorded_at") or 0)) > (
                               int(old.get("revision") or 0),
                               float(old.get("recorded_at") or 0)):
                latest[key] = row
        return [dict(latest[key]) for key in sorted(latest)]

    def person_complete(self, person_id: str) -> bool:
        tracks = self.person(person_id).get("tracks", [])
        if not tracks:
            return False
        for track in tracks:
            positions = track.get("positions", [])
            if positions:
                if not all(row.get("status") == POSITION_RESOLVED for row in positions):
                    return False
            elif track.get("status") != TRACK_RESOLVED or not _text(track.get("outcome")):
                return False
        return True

    def all_persons_complete(self) -> bool:
        return bool(self.persons) and all(self.person_complete(row.get("id", ""))
                                          for row in self.persons)

    def can_form_final_dja(self) -> bool:
        return self.all_persons_complete() and self.status not in {CASE_FINALIZED, CASE_CLOSED}

    def add_intermediate_document(self, *, person_ids: list[str],
                                  document_type: str, title: str, body: str,
                                  issued_at: str = "") -> dict:
        """Attach an intermediate ruling only to its explicitly affected people."""
        if self.status in {CASE_FINALIZED, CASE_CLOSED}:
            raise ValueError("Нельзя добавить промежуточный документ после итогового DJA")
        ids = list(dict.fromkeys(_id(value) for value in person_ids if _id(value)))
        known = {_id(person.get("id")) for person in self.persons}
        if not ids or any(person_id not in known for person_id in ids):
            raise ValueError("Укажите существующих участников, которых затрагивает документ")
        title, body = _text(title), _text(body)
        if not _text(document_type) or not title or not body:
            raise ValueError("Промежуточному документу нужны вид, заголовок и текст")
        row = {
            "id": uuid.uuid4().hex,
            "type": _text(document_type),
            "title": title,
            "body": body,
            "person_ids": ids,
            "issued_at": _text(issued_at) or datetime.now().isoformat(timespec="seconds"),
        }
        self.intermediate_documents.append(row)
        self._touch()
        return row

    def final_dja_request(self) -> str:
        """Build an AI request for the one final case document, including all people."""
        if not self.can_form_final_dja():
            raise ValueError("Итоговое «Дело» доступно после разрешения всех позиций по всем лицам")
        data = {
            "case_id": self.case_id,
            "title": self.title,
            "source_kind": self.source_kind,
            "source_text": self.source_text,
            "participants": [],
            "current_facts": [dict(row) for row in self.current_facts()],
            "intermediate_documents": [dict(row) for row in self.intermediate_documents],
        }
        for person in self.persons:
            p = {key: value for key, value in person.items() if key != "tracks"}
            p["tracks"] = []
            for track in person.get("tracks", []):
                p["tracks"].append({
                    "type": track.get("type"),
                    "title": track.get("title"),
                    "outcome": track.get("outcome", ""),
                    "resolution_facts": track.get("resolution_facts", []),
                    "resolution_evidence": track.get("resolution_evidence", []),
                    "positions": [{key: value for key, value in position.items()
                                   if key not in {"created_at", "resolved_at"}}
                                  for position in track.get("positions", [])],
                })
            data["participants"].append(p)
        return (
            "Составь один итоговый документ «Дело» по единой ситуации/обращению. "
            "Перечисли всех участников, но не смешивай персональные обстоятельства, "
            "доказательства, статьи и исходы. Промежуточные документы относятся "
            "только к перечисленным в person_ids лицам; не распространяй их на всех "
            "участников. Уголовные и административные позиции одного лица показывай "
            "раздельными подразделами. Не превращай возможную "
            "статью/квалификацию в установленную: учитывай поле qualification. "
            "Для каждой позиции отрази её самостоятельные факты, доказательства и "
            "исход. Используй только актуальные current_facts; старые версии из "
            "истории фактов не объявляй действующими. Не добавляй правовые нормы, "
            "которых нет в исходных материалах. Верни только текст окончательного "
            "документа между маркерами ===ДЕЛО=== и ===КОНЕЦ ДЕЛА===.\n\n"
            + json.dumps(data, ensure_ascii=False, indent=2)
        )

    def accept_final_dja(self, *, number: str, body: str, formed_at: datetime | None = None) -> dict:
        if not self.can_form_final_dja():
            raise ValueError("Нельзя сформировать итоговое «Дело» до разрешения всех позиций")
        number = _text(number)
        body = _text(body)
        if not number or not body:
            raise ValueError("Нужны номер DJA и текст итогового документа")
        if not re.fullmatch(r"DJA-\d{6}[A-ZА-ЯЁ]{1,4}-\d{2,}", number):
            raise ValueError("Номер должен иметь формат DJA-ДДММГГ<инициалы>-NN")
        if self.final_dja.get("number") and self.final_dja["number"] != number:
            raise ValueError("Номер итогового DJA уже закреплён за делом")
        timestamp = formed_at or datetime.now()
        expected_date = timestamp.strftime("%d%m%y")
        if number[4:10] != expected_date:
            raise ValueError("Дата DJA должна совпадать с датой формирования документа")
        self.final_dja = {"kind": "Дело", "number": number, "body": body,
                          "formed_at": timestamp.isoformat(timespec="seconds"),
                          "formed_at_epoch": timestamp.timestamp()}
        self.status = CASE_FINALIZED
        self._touch()
        return dict(self.final_dja)

    def record_as_decision(self, decision: str, *, source_document_number: str) -> dict:
        if self.status != CASE_FINALIZED or not self.final_dja.get("number"):
            raise ValueError("Вопрос об ордере AS допустим только после формирования итогового DJA")
        value = _text(decision).casefold()
        if value not in {"required", "not_required", "pending"}:
            raise ValueError("Неизвестный результат по ордеру AS")
        if _text(source_document_number) != _text(self.final_dja.get("number")):
            raise ValueError("Решение AS должно ссылаться на итоговый DJA этого дела")
        self.as_decision = {"decision": value,
                            "source_document_number": _text(source_document_number),
                            "recorded_at": _utc_now()}
        self._touch()
        return dict(self.as_decision)

    def close(self, *, reason: str) -> None:
        if self.status != CASE_FINALIZED:
            raise ValueError("Общее дело можно закрыть только после итогового DJA")
        if not _text(reason):
            raise ValueError("Укажите основание закрытия общего дела")
        self.status = CASE_CLOSED
        self.closed_at = _utc_now()
        self.final_dja["closure_reason"] = _text(reason)
        self._touch()

    def _refresh_lifecycle(self) -> None:
        if self.status in {CASE_FINALIZED, CASE_CLOSED}:
            return
        self.status = CASE_READY_FOR_DJA if self.can_form_final_dja() else CASE_OPEN
        self._touch()


class UniversalCaseStore:
    """Atomic JSON persistence for fresh unified cases, independent of old stores."""

    def __init__(self, root: str | Path):
        self.root = Path(root) / "universal_cases"
        self.root.mkdir(parents=True, exist_ok=True)

    def path(self, case_id: str) -> Path:
        case_id = _id(case_id)
        if not case_id:
            raise ValueError("Пустой ID единого дела")
        return self.root / case_id / "case.json"

    def create(self, *, title: str, source_kind: str = "situation",
               source_text: str = "", case_id: str = "",
               origin_case_id: str = "", origin_document_id: str = "",
               origin_mode: str = "") -> UniversalCase:
        case = UniversalCase(case_id=case_id or uuid.uuid4().hex, title=title,
                             source_kind=source_kind, source_text=source_text,
                             origin_case_id=origin_case_id,
                             origin_document_id=origin_document_id,
                             origin_mode=origin_mode)
        if self.path(case.case_id).exists():
            raise ValueError("Единое дело с таким ID уже существует")
        self.save(case)
        return case

    def save(self, case: UniversalCase) -> Path:
        destination = self.path(case.case_id)
        destination.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(prefix="universal-case-", suffix=".tmp",
                                         dir=destination.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
                json.dump(case.to_dict(), stream, ensure_ascii=False, indent=2)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, destination)
        finally:
            Path(temporary).unlink(missing_ok=True)
        return destination

    def load(self, case_id: str) -> UniversalCase | None:
        path = self.path(case_id)
        if not path.is_file():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        return UniversalCase.from_dict(payload)

    def list_cases(self) -> list[UniversalCase]:
        result = []
        for path in sorted(self.root.glob("*/case.json")):
            try:
                result.append(UniversalCase.from_dict(
                    json.loads(path.read_text(encoding="utf-8"))))
            except (OSError, ValueError, TypeError):
                continue
        return sorted(result, key=lambda row: (row.created_at, row.case_id))

    def find_by_origin(self, *, origin_case_id: str, origin_mode: str) -> UniversalCase | None:
        """Find by source identity and domain/mode; Government and IB counters may overlap."""
        source_id = _text(origin_case_id)
        mode = _text(origin_mode).casefold()
        if not source_id or not mode:
            return None
        return next((case for case in self.list_cases()
                     if case.origin_case_id == source_id
                     and case.origin_mode.casefold() == mode), None)


class DJASequenceRegistry:
    """One continuous sequence per responsible initials, across dates and tracks."""

    def __init__(self, root: str | Path):
        self.path = Path(root) / "universal_cases" / "dja_numbers.json"
        self.lock_path = self.path.with_suffix(".lock")

    def reserve(self, *, initials: str, case_id: str,
                formed_at: datetime | None = None) -> str:
        initials = _normalize_initials(initials)
        case_id = _id(case_id)
        if not case_id:
            raise ValueError("Для резервации номера нужен ID единого дела")
        when = formed_at or datetime.now()
        date_text = when.strftime("%d%m%y")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.lock_path.open("a+b") as lock:
            if os.name == "nt":
                import msvcrt
                lock.seek(0, os.SEEK_END)
                if lock.tell() == 0:
                    lock.write(b"0")
                    lock.flush()
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
            else:
                import fcntl
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            try:
                if self.path.exists():
                    payload = json.loads(self.path.read_text(encoding="utf-8"))
                    reservations = payload.get("reservations") if isinstance(payload, dict) else None
                    if not isinstance(reservations, list):
                        raise ValueError("Реестр DJA повреждён; номер не выдан")
                else:
                    reservations = []
                existing = next((row for row in reservations
                                 if row.get("case_id") == case_id), None)
                if existing:
                    if existing.get("initials") != initials:
                        raise ValueError("Ранее выданный номер закреплён за другими инициалами")
                    return _text(existing.get("number"))
                used = [int(row.get("sequence") or 0) for row in reservations
                        if _text(row.get("initials")).upper() == initials]
                sequence = max(used, default=0) + 1
                number = f"DJA-{date_text}{initials}-{sequence:02d}"
                reservations.append({"number": number, "initials": initials,
                                     "sequence": sequence, "case_id": case_id,
                                     "formed_date": date_text,
                                     "formed_at": when.isoformat(timespec="seconds")})
                fd, temporary = tempfile.mkstemp(prefix="dja-numbers-", suffix=".tmp",
                                                 dir=self.path.parent)
                try:
                    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
                        json.dump({"reservations": reservations}, stream,
                                  ensure_ascii=False, indent=2)
                        stream.flush()
                        os.fsync(stream.fileno())
                    os.replace(temporary, self.path)
                finally:
                    Path(temporary).unlink(missing_ok=True)
                return number
            finally:
                if os.name == "nt":
                    import msvcrt
                    lock.seek(0)
                    msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
