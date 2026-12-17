import pytest

import gov_modes
import workflow_core


def test_legacy_modes_register_as_independent_domain_profiles():
    assert workflow_core.is_government_mode(gov_modes.MODE_REVIEW)
    assert workflow_core.is_government_mode(gov_modes.MODE_DECREE)
    assert workflow_core.is_ib_mode(gov_modes.MODE_IB_REVIEW)
    assert workflow_core.is_ib_mode(gov_modes.MODE_IB_SITUATION)
    assert workflow_core.profile_for(gov_modes.MODE_IB_REVIEW).kind == workflow_core.KIND_APPEAL
    assert workflow_core.profile_for(gov_modes.MODE_IB_SITUATION).kind == workflow_core.KIND_SITUATION
    assert workflow_core.profile_for(gov_modes.MODE_IB_REVIEW).storage_namespace == "cases_ib_review"
    assert workflow_core.profile_for(gov_modes.MODE_IB_SITUATION).storage_namespace == "cases_ib_situation"
    assert workflow_core.profile_for(gov_modes.MODE_IB_REVIEW).asset_family == workflow_core.ASSET_IB
    assert workflow_core.profile_for(gov_modes.MODE_REVIEW).asset_family == workflow_core.ASSET_GOVERNMENT


def test_registry_duplicate_protection_and_unknown_mode():
    profile = workflow_core.profile_for(gov_modes.MODE_REVIEW)
    assert workflow_core.registry.register(profile) == profile
    with pytest.raises(KeyError):
        workflow_core.profile_for("missing")
    conflicting = workflow_core.WorkflowProfile.create(
        "review", {}, domain=workflow_core.DOMAIN_IB,
        kind=workflow_core.KIND_APPEAL,
        asset_family=workflow_core.ASSET_IB,
        instruction_family=workflow_core.INSTRUCTIONS_IB,
    )
    with pytest.raises(ValueError):
        workflow_core.registry.register(conflicting)


def test_profile_metadata_does_not_mutate_legacy_business_profiles():
    profile = workflow_core.profile_for(gov_modes.MODE_IB_REVIEW)
    assert "workflow_domain" in profile.payload
    assert "workflow_domain" not in gov_modes.PROFILES[gov_modes.MODE_IB_REVIEW]
    assert "asset_family" not in gov_modes.PROFILES[gov_modes.MODE_IB_REVIEW]


def test_neutral_asset_selection_keeps_department_families_separate():
    class Assets:
        def for_ib(self):
            return "ib-assets"

        def for_gov(self):
            return "government-assets"

    assets = Assets()
    assert workflow_core.select_assets(assets, gov_modes.MODE_IB_REVIEW) == "ib-assets"
    assert workflow_core.select_assets(assets, gov_modes.MODE_IB_SITUATION) == "ib-assets"
    assert workflow_core.select_assets(assets, gov_modes.MODE_REVIEW) == "government-assets"
    assert workflow_core.select_assets(assets, gov_modes.MODE_DECREE) == "government-assets"
