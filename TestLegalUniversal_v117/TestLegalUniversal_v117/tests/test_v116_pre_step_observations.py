import gov_case
import gov_modes


def test_government_intake_requests_and_preserves_pre_step_observations():
    case = gov_case.GovCase(
        number="AG-I-27",
        appeal_raw="Attached appeal",
        pre_step_observations="В записи виден тайм-код 01:44; источник требует проверки.",
    )
    request = gov_case.intake_request(case, mode=gov_modes.MODE_REVIEW)

    assert "НАБЛЮДЕНИЯ ПРОКУРОРА ДО ШАГА 1:" in request
    assert case.pre_step_observations in request
    assert "исходными версиями, а не подтверждёнными фактами" in request
    assert "независимо проверь их по материалам и PDF" in request
    assert case.pre_step_observations in case.own_facts_text()
    assert gov_case.GovCase.from_dict(case.to_dict()).pre_step_observations == case.pre_step_observations


def test_ib_intake_uses_ib_operator_role_for_pre_step_observations():
    case = gov_case.GovCase(
        number="IB-1",
        appeal_raw="Attached material",
        pre_step_observations="Сотрудник отметил спорный фрагмент видео.",
    )
    request = gov_case.intake_request(case, mode=gov_modes.MODE_IB_REVIEW)

    assert "НАБЛЮДЕНИЯ СОТРУДНИКА IB ДО ШАГА 1:" in request
    assert "Сотрудник отметил спорный фрагмент видео." in request
