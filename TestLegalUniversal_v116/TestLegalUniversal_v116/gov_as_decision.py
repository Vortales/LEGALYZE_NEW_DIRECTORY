"""Small, Qt-free decision gate for the post-HTML AS response."""


def apply(case, answer, parse_answer):
    """Apply a strict AS result, distinguishing a replay from a bad response.

    Returns ``applied``, ``duplicate``, ``unrecognized`` or ``rejected``. A
    duplicate is accepted only when the stored decision exactly matches the
    response, so a replay can release its pending send without applying twice.
    """
    need = str(parse_answer(str(answer or "")) or "").strip().casefold()
    if case is None or need not in {"yes", "no"}:
        return "unrecognized", need
    if case.apply_as_decision(need, str(answer or "")):
        return "applied", need
    dossier = dict(getattr(case, "dossier", {}) or {})
    if (dossier.get("as_decision") == "done"
            and str(dossier.get("as_need") or "").strip().casefold() == need):
        return "duplicate", need
    return "rejected", need


def process(store, case, answer, parse_answer, on_consumed):
    """Persist a new decision before releasing the matching pending request."""
    outcome, need = apply(case, answer, parse_answer)
    if outcome in {"applied", "duplicate"}:
        saved = store.save(case)
        if saved is None:
            return "save_failed", need
    if outcome in {"applied", "duplicate"} and callable(on_consumed):
        on_consumed()
    return outcome, need
