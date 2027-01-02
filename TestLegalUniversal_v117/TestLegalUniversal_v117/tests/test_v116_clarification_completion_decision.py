import gov_case
import gov_modes


def _case(answer):
    plan = [{"n": 1, "kind": "case", "title": "Рассмотреть результат",
             "done": True, "doc_number": "AG-I-27-2"}]
    case = gov_case.GovCase(
        number="AG-I-27", mode=gov_modes.MODE_REVIEW, adaptive=True,
        appeal_raw="Материал", work_plan=plan,
        work_chains=[{"letter": "A", "title": "План",
                      "steps": plan, "nodes": {}}], work_letter="A")
    case.set_work_node("2.1", clarify={"rounds": [{
        "n": 1,
        "questions": [{"n": 1, "text":
                       "Нужны ли дальнейшие шаги после результата?"}],
        "answers": [{"n": 1, "question":
                     "Нужны ли дальнейшие шаги после результата?",
                     "text": answer}],
    }]})
    return case


def test_explicit_completion_decision_is_carried_into_next_clarification():
    case = _case(
        "Сведений достаточно для вынесения постановления о завершении обращения")

    request = gov_case.clarify_request(case, "2.1")

    assert "ПРЯМОЕ РЕШЕНИЕ О ЗАВЕРШЕНИИ УЖЕ СОХРАНЕНО" in request
    assert "Не задавай снова" in request
    assert "Выполни выбранное завершение" in request
    assert "неотвеченные действия" in request


def test_unrelated_sufficiency_answer_does_not_lock_completion_choice():
    case = _case("Сведений достаточно для проведения проверки")

    request = gov_case.clarify_request(case, "2.1")

    assert "ПРЯМОЕ РЕШЕНИЕ О ЗАВЕРШЕНИИ УЖЕ СОХРАНЕНО" not in request
