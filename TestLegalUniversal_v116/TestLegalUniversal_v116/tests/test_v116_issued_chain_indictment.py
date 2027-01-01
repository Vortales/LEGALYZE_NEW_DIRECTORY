import dossier
import gov_case
import gov_modes


FORMAL_ACT = (
    "ПОСТАНОВЛЕНИЕ № AG-I-27-2\n"
    "О возбуждении уголовного дела № 0001 и утверждении обвинительного заключения\n"
    "УТВЕРЖДАЮ\n"
)


def _case_with_step(body, artifact, *, done=True, stale=False):
    case = gov_case.GovCase(number="AG-I-27", mode=gov_modes.MODE_REVIEW)
    step = {
        "n": 1,
        "title": "О возбуждении уголовного дела и утверждении обвинительного заключения",
        "done": done,
        "stale": stale,
        "doc_number": "AG-I-27-2",
        "png": str(artifact),
    }
    case.work_letter = "A"
    case.work_plan = [dict(step)]
    case.work_chains = [{
        "letter": "A",
        "steps": [dict(step)],
        "nodes": {"2.1": {
            "answer": body,
            "done": done,
            "stale": stale,
            "doc_number": "AG-I-27-2",
            "png": str(artifact),
        }},
    }]
    return case


def test_reserved_number_and_planned_title_do_not_unlock_indictment(tmp_path):
    case = gov_case.GovCase(number="AG-I-27", mode=gov_modes.MODE_REVIEW)
    case.criminal_case_number = "0001"
    assert not dossier.indictment_section_required(case)

    artifact = tmp_path / "rendered.png"
    artifact.write_bytes(b"render")
    planned = _case_with_step("Обычный ответ без текста утверждённого акта", artifact)
    assert not dossier.indictment_section_required(planned)


def test_saved_completed_issued_act_unlocks_both_chapters_without_transfer(tmp_path):
    artifact = tmp_path / "AG-I-27-2.png"
    artifact.write_bytes(b"rendered act")
    case = _case_with_step(FORMAL_ACT, artifact)

    assert dossier.indictment_section_required(case)
    request = dossier.dossier_request(
        case, "Marcus DeLondo", number="DJA-01012027MD-01",
        mode=gov_modes.MODE_REVIEW,
        criminal_indictment_ready=dossier.indictment_section_required(case),
    )
    assert "VI. ОБВИНИТЕЛЬНОЕ ЗАКЛЮЧЕНИЕ:" in request
    assert "VII. ДОКАЗАТЕЛЬСТВА:" in request
    assert "выданным и сохранённым постановлением" in request

    fields = {
        "number": "DJA-01012027MD-01",
        "directed": "ОГП",
        "defendants": "Лицо; уголовная ветвь подтверждена",
        "general": "Сведения подтверждены",
        "preamble": "Преамбула",
        "course": "Установленные обстоятельства",
        "legal": "Правовая оценка",
        "decisions": "Уголовное дело остаётся в ОГП",
        "indictment": "УТВЕРЖДАЮ: утверждённое заключение",
        "charges": "Подтверждённая квалификация",
        "materials": "Документ из ручной формы",
        "author": "Marcus DeLondo",
        "materials_links": [],
    }
    assert dossier.check_dossier(fields, case) == []
    rendered = dossier.dossier_html(fields, "AG-I-27", gov_modes.MODE_REVIEW)
    assert "VI. ОБВИНИТЕЛЬНОЕ ЗАКЛЮЧЕНИЕ" in rendered
    assert "VII. ДОКАЗАТЕЛЬСТВА" in rendered


def test_final_dossier_rejects_missing_indictment_when_issued_act_requires_it(tmp_path):
    artifact = tmp_path / "AG-I-27-2.png"
    artifact.write_bytes(b"rendered act")
    case = _case_with_step(FORMAL_ACT, artifact)
    fields = {
        "number": "DJA-01012027MD-01",
        "directed": "ОГП",
        "defendants": "Лицо; подтверждённая уголовная ветвь",
        "general": "Общие сведения",
        "preamble": "Преамбула",
        "course": "Установленные обстоятельства",
        "legal": "Правовая оценка",
        "decisions": "Процессуальные решения",
        "indictment": "",
        "charges": "Квалификация",
        "materials": "Материал дела",
        "author": "Прокурор",
        "materials_links": [],
    }

    errors = dossier.check_dossier(fields, case)

    assert any("VI. ОБВИНИТЕЛЬНОЕ ЗАКЛЮЧЕНИЕ" in error for error in errors)


def test_stale_or_unfinished_source_step_does_not_unlock_indictment(tmp_path):
    artifact = tmp_path / "rendered.png"
    artifact.write_bytes(b"render")
    assert not dossier.indictment_section_required(
        _case_with_step(FORMAL_ACT, artifact, done=False))
    assert not dossier.indictment_section_required(
        _case_with_step(FORMAL_ACT, artifact, stale=True))


def test_ib_and_decree_modes_do_not_inherit_legacy_government_gate(tmp_path):
    artifact = tmp_path / "rendered.png"
    artifact.write_bytes(b"render")
    for mode in (gov_modes.MODE_IB_REVIEW, gov_modes.MODE_DECREE):
        case = _case_with_step(FORMAL_ACT, artifact)
        case.mode = mode
        assert not dossier.indictment_section_required(case)
