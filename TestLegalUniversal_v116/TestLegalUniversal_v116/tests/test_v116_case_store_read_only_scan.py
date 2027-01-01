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
