"""Recipient-independent, fail-closed gate for Government/IB referrals.

This module validates recorded process inputs only. It does not discover legal
competence, choose a recipient, or certify that the cited authority is correct.
The target is deliberately free text rather than a bundled agency catalogue.
"""
from __future__ import annotations

import re
from typing import Any


_FAMILY_ALIASES = {
    "government": "government",
    "gov": "government",
    "ib": "ib",
    "intelligence branch": "ib",
}
_PLACEHOLDERS = frozenset({
    "не указано", "не указан", "не определено", "не определён",
    "не подтверждено", "требует проверки", "unknown", "tbd", "n/a",
})


def _text(value: Any) -> str:
    return str(value or "").strip()


def _identity(value: Any) -> str:
    return re.sub(r"[^0-9a-zа-яё]+", " ", _text(value).casefold()).strip()


def evaluate_recipient(*, family: str, route: str, recipient: str,
                       legal_basis: dict | None,
                       competence_family: str = "",
                       competence_route: str = "",
                       competence_confirmed: bool = False,
                       conflict_checked: bool = False,
                       conflict_found: bool = False,
                       challenged_party: str = "") -> dict[str, Any]:
    """Check whether a *proposed* target is ready for explicit operator action.

    ``family`` and ``route`` scope competence validation separately for
    Government and IB. The function accepts any specific recipient name and
    never substitutes another recipient. ``allowed`` means only that recorded
    fields passed structural checks; it does not mean a handoff occurred.
    """
    normalized_family = _FAMILY_ALIASES.get(_text(family).casefold(), "")
    if not normalized_family:
        return {"allowed": False, "status": "needs_clarification",
                "reason": "supported_family_not_confirmed", "missing": ["family"]}
    target = _text(recipient)
    if not target or target.casefold() in _PLACEHOLDERS:
        return {"allowed": False, "status": "needs_clarification",
                "reason": "recipient_not_identified", "missing": ["recipient"]}
    route_value = _text(route)
    if not route_value or route_value.casefold() in _PLACEHOLDERS:
        return {"allowed": False, "status": "needs_clarification",
                "reason": "route_not_identified", "missing": ["route"]}

    basis = dict(legal_basis or {})
    missing = [key for key in ("source", "citation", "rule")
               if not _text(basis.get(key))]
    scoped_family = _FAMILY_ALIASES.get(_text(competence_family).casefold(), "")
    if not competence_confirmed or scoped_family != normalized_family:
        missing.append("family_specific_competence")
    if _text(competence_route).casefold() != route_value.casefold():
        missing.append("route_specific_competence")
    if not conflict_checked:
        missing.append("conflict_check")
    if conflict_found:
        return {"allowed": False, "status": "blocked_conflict",
                "reason": "recipient_conflicts_with_challenged_party",
                "recipient": target, "family": normalized_family,
                "route": route_value, "missing": missing}
    challenged = _identity(challenged_party)
    target_identity = _identity(target)
    if challenged and target_identity and (
            target_identity == challenged
            or re.search(r"(?:^| )" + re.escape(challenged) + r"(?:$| )", target_identity)
            or re.search(r"(?:^| )" + re.escape(target_identity) + r"(?:$| )", challenged)):
        return {"allowed": False, "status": "blocked_conflict",
                "reason": "recipient_matches_challenged_party",
                "recipient": target, "family": normalized_family,
                "route": route_value, "missing": missing}
    if missing:
        return {"allowed": False, "status": "needs_clarification",
                "reason": "recipient_authority_or_conflict_unconfirmed",
                "recipient": target, "family": normalized_family,
                "route": route_value, "missing": missing}
    return {"allowed": True, "status": "ready_for_operator_action",
            "reason": "structural_checks_passed", "recipient": target,
            "family": normalized_family, "route": route_value,
            "legal_basis": basis, "handoff_recorded": False, "missing": []}
