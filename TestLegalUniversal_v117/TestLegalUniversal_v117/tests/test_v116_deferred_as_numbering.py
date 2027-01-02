import gov_case
import gov_modes


def _legacy_as_case(*, final_issued=False):
    numbered = {"1": 1, "2.1": 2, "2.2": 3}
    nodes = {
        "2.1": {"done": True, "doc_number": "AG-I-27-2", "png": "issued-2.png"},
        "2.2": {"done": False, "stale": False},
    }
    if final_issued:
        numbered["3"] = 4
        nodes["3"] = {"done": True, "doc_number": "AG-I-27-4", "png": "issued-4.png"}
    case = gov_case.GovCase(
        number="1", mode=gov_modes.MODE_REVIEW, doc_base="AG-I-27",
        numbering="v66", as_after_html=True, doc_index=numbered,
        work_step=2, work_letter="Z",
    )
    steps = [
        {"n": 1, "kind": "case", "title": "Возбудить уголовное дело", "done": True,
         "doc_number": "AG-I-27-2", "png": "issued-2.png"},
        {"n": 2, "kind": "as", "title": "Ордер AS", "done": False},
    ]
    case.work_plan = [dict(row) for row in steps]
    case.work_chains = [{"letter": "Z", "steps": steps, "nodes": nodes}]
    case.work_nodes = nodes
    return case


def test_unissued_deferred_as_does_not_consume_document_number():
    case = _legacy_as_case()

    assert case.doc_number_for("2.2") == ""
    assert "2.2" not in case.doc_index
    assert case.doc_number_for("3") == "AG-I-27-3"
    assert case.doc_index["3"] == 3
    assert sorted(case.doc_index.values()) == [1, 2, 3]


def test_compacting_an_unissued_as_reservation_never_renumbers_issued_documents():
    case = _legacy_as_case(final_issued=True)

    assert case.doc_number_for("2.2") == ""
    assert case.doc_index["1"] == 1
    assert case.doc_index["2.1"] == 2
    assert case.doc_index["3"] == 4
    assert case.doc_number_for("3") == "AG-I-27-4"
