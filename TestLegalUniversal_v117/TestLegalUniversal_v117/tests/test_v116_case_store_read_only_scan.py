import gov_case
import gov_modes


def test_review_number_scan_does_not_create_empty_ib_store(tmp_path):
    review = gov_case.GovCaseStore(tmp_path, gov_modes.MODE_REVIEW)
    ib_root = tmp_path / gov_modes.cases_dir(gov_modes.MODE_IB_REVIEW)

    assert review.root.is_dir()
    assert not ib_root.exists()
    case = review.open_or_create("sample appeal")

    assert case.number == "1"
    assert review.path(case.number).is_file()
    assert not ib_root.exists()


def test_read_only_store_can_scan_missing_root_without_creating_it(tmp_path):
    ib = gov_case.GovCaseStore(
        tmp_path, gov_modes.MODE_IB_REVIEW, create_root=False)

    assert ib.items() == []
    assert not ib.root.exists()


def test_cross_family_number_scans_never_create_sibling_roots(tmp_path):
    related = {
        gov_modes.MODE_REVIEW: gov_modes.MODE_IB_REVIEW,
        gov_modes.MODE_IB_REVIEW: gov_modes.MODE_REVIEW,
        gov_modes.MODE_DECREE: gov_modes.MODE_IB_SITUATION,
        gov_modes.MODE_IB_SITUATION: gov_modes.MODE_DECREE,
    }
    for mode, sibling_mode in related.items():
        root = tmp_path / mode
        store = gov_case.GovCaseStore(root, mode)
        sibling_root = root / gov_modes.cases_dir(sibling_mode)

        assert not sibling_root.exists()
        assert store.used_doc_bases() == []
        assert not sibling_root.exists()
