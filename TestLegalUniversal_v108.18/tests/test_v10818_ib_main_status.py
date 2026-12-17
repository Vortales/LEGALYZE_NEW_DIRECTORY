from pathlib import Path

import gov_case
import gov_modes
import ib_status


ROOT = Path(__file__).resolve().parents[1]


def test_main_status_distinguishes_pending_and_confirmed_appeal_route():
    pending = gov_case.GovCase(
        number="IB-R1", mode=gov_modes.MODE_IB_REVIEW,
        ib_route_status=gov_case.IB_ROUTE_PENDING)
    assert ib_status.main_window_status(pending) == (
        "передача не подтверждена", ib_status.WARNING)

    transferred = gov_case.GovCase(
        number="IB-R2", mode=gov_modes.MODE_IB_REVIEW,
        ib_route_status=gov_case.IB_ROUTE_TRANSFERRED)
    assert ib_status.main_window_status(transferred) == (
        "маршрут подтверждён", ib_status.SUCCESS)

    unknown = gov_case.GovCase(number="IB-R3", mode=gov_modes.MODE_IB_REVIEW)
    assert ib_status.main_window_status(unknown) == (
        "маршрут не установлен", ib_status.WARNING)


def test_main_status_does_not_claim_petition_submission_after_png():
    case = gov_case.GovCase(
        number="IB-P1", mode=gov_modes.MODE_IB_REVIEW,
        ib_route_status=gov_case.IB_ROUTE_PENDING)
    case.apply_chains([{
        "letter": "Z", "title": "Адаптивный вариант", "steps": [
            {"title": "Истребовать доказательства", "kind": "request"},
        ],
    }])
    case.set_work_node("2.1", done=True, png="/case/petition.png")
    assert ib_status.main_window_status(case) == (
        "ходатайство сформировано, но не отправлено", ib_status.NEUTRAL)


def test_main_status_shows_situation_progress_without_appeal_route_language():
    case = gov_case.GovCase(
        number="IB-S1", mode=gov_modes.MODE_IB_SITUATION, adaptive=True)
    case.apply_chains([{
        "letter": "Z", "title": "Обычный надзор", "steps": [
            {"title": "Истребовать материалы", "kind": "request"},
            {"title": "Опросить сотрудника", "kind": "request"},
        ],
    }])
    assert ib_status.main_window_status(case) == (
        "ситуация в работе — шаг 1 из 2", ib_status.NEUTRAL)
    assert ib_status.main_window_status(case, gov_modes.MODE_REVIEW) is None


def test_gui_composes_ib_state_only_with_ready_status_and_restores_global_ready():
    source = (ROOT / "main.py").read_text(encoding="utf-8")
    setter = source.split("def _set_status(self, text: str, color: str = None):", 1)[1]
    setter = setter.split("def _status_room(self)", 1)[0]
    assert "if text == FEEDBACK_STATUS_READY:" in setter
    assert "display_text = f\"{text} · {ib_label}\"" in setter
    assert "self._status_text = text" in setter
    assert "self.status_label.setToolTip(display_text)" in setter

    close = source.split("def _on_gov_dialog_finished(self, _result=0):", 1)[1]
    close = close.split("# ─────────────────────────── v60", 1)[0]
    assert "self._gov_dialog = None" in close
    assert "self._set_status(FEEDBACK_STATUS_READY, THEME[\"ok\"])" in close

    ui = (ROOT / "postanovlenie_prokuror_ui.py").read_text(encoding="utf-8")
    refresh = ui.split("def _refresh_case_view(self) -> None:", 1)[1].split(
        "def _on_appeal_changed(self)", 1)[0]
    assert "_refresh_active_ib_main_status" in refresh

    build = (ROOT / "build_nuitka_standalone.ps1").read_text(encoding="utf-8")
    assert '"--include-module=ib_status"' in build
