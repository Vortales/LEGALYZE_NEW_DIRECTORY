"""Small, UI-independent status summary for the active IB case."""
from __future__ import annotations

import gov_case
import gov_modes


WARNING = "warning"
SUCCESS = "success"
NEUTRAL = "neutral"


def main_window_status(case, mode: str | None = None):
    """Return ``(short text, semantic color)`` for an active IB case.

    This describes case/workflow state only. It never implies that a request was
    sent to or accepted by OGP. Non-IB cases return ``None``.
    """
    if case is None:
        return None
    mode = gov_modes.normalize(mode or getattr(case, "mode", ""))
    if not gov_modes.is_ib(mode):
        return None

    if gov_modes.is_ib_appeal(mode):
        route = str(getattr(case, "ib_route_status", "") or "")
        if route == gov_case.IB_ROUTE_TRANSFERRED:
            return "маршрут подтверждён", SUCCESS
        if route == gov_case.IB_ROUTE_PENDING:
            for step in case.current_plan():
                if not gov_case.GovCase._ib_is_petition_step(step):
                    continue
                node = case.work_node(f"2.{int(step.get('n') or 0)}")
                if node.get("done") and str(node.get("png") or "").strip():
                    return "ходатайство сформировано, но не отправлено", NEUTRAL
            return "передача не подтверждена", WARNING
        return "маршрут не установлен", WARNING

    if case.status == gov_case.STATUS_CLOSED:
        return "ситуация завершена", NEUTRAL
    if case.status == gov_case.STATUS_REFUSED:
        return "ситуация отклонена", WARNING
    plan = list(case.current_plan() or [])
    if not plan:
        return ("новая ситуация" if case.status == gov_case.STATUS_NEW
                else "ситуация в работе"), NEUTRAL
    next_step = next((step for step in plan if not step.get("done")), None)
    if next_step is None:
        return "цепочка шагов завершена", NEUTRAL
    number = int(next_step.get("n") or 0)
    return f"ситуация в работе — шаг {number} из {len(plan)}", NEUTRAL
