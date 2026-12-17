"""Neutral workflow primitives shared by Government and IB.

This module contains no Government or IB business rules. Domain adapters
register immutable mode descriptions here; controllers can then ask for the
mode's domain, workflow kind, storage namespace, instruction family, and
artwork family without treating Government as the default owner of every flow.

Legacy case classes and persisted JSON formats remain compatible in v108.8.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Mapping


DOMAIN_GOVERNMENT = "government"
DOMAIN_IB = "ib"
KIND_APPEAL = "appeal"
KIND_SITUATION = "situation"
ASSET_GOVERNMENT = "government"
ASSET_IB = "ib"
INSTRUCTIONS_GOVERNMENT = "government"
INSTRUCTIONS_IB = "ib"


@dataclass(frozen=True)
class WorkflowProfile:
    """Domain-neutral description of one workflow mode."""

    mode: str
    domain: str
    kind: str
    storage_namespace: str
    asset_family: str
    instruction_family: str
    stages: tuple[str, ...]
    payload: Mapping[str, Any]

    @classmethod
    def create(cls, mode: str, payload: Mapping[str, Any], *, domain: str,
               kind: str, asset_family: str, instruction_family: str
               ) -> "WorkflowProfile":
        key = str(mode or "").strip().lower()
        if not key:
            raise ValueError("workflow mode must not be empty")
        if domain not in (DOMAIN_GOVERNMENT, DOMAIN_IB):
            raise ValueError(f"unknown workflow domain: {domain}")
        if kind not in (KIND_APPEAL, KIND_SITUATION):
            raise ValueError(f"unknown workflow kind: {kind}")
        if asset_family not in (ASSET_GOVERNMENT, ASSET_IB):
            raise ValueError(f"unknown asset family: {asset_family}")
        frozen_payload = MappingProxyType(deepcopy(dict(payload or {})))
        return cls(
            mode=key,
            domain=domain,
            kind=kind,
            storage_namespace=str(frozen_payload.get("cases_dir") or key),
            asset_family=asset_family,
            instruction_family=instruction_family,
            stages=tuple(str(x) for x in frozen_payload.get("stages", ())),
            payload=frozen_payload,
        )


class WorkflowRegistry:
    """Small registry with duplicate protection and legacy mode lookup."""

    def __init__(self) -> None:
        self._profiles: dict[str, WorkflowProfile] = {}

    def clear(self) -> None:
        self._profiles.clear()

    def register(self, profile: WorkflowProfile) -> WorkflowProfile:
        existing = self._profiles.get(profile.mode)
        if existing is not None:
            if existing != profile:
                raise ValueError(f"workflow mode already registered differently: {profile.mode}")
            return existing
        self._profiles[profile.mode] = profile
        return profile

    def resolve(self, mode: str) -> WorkflowProfile:
        key = str(mode or "").strip().lower()
        try:
            return self._profiles[key]
        except KeyError as exc:
            raise KeyError(f"unknown workflow mode: {key or '<empty>'}") from exc

    def normalize(self, mode: str, default: str) -> str:
        key = str(mode or default).strip().lower()
        return key if key in self._profiles else str(default)

    def is_domain(self, mode: str, domain: str) -> bool:
        try:
            return self.resolve(mode).domain == domain
        except KeyError:
            return False

    def profiles(self) -> tuple[WorkflowProfile, ...]:
        return tuple(self._profiles[key] for key in sorted(self._profiles))


registry = WorkflowRegistry()


def register_profiles(payloads: Mapping[str, Mapping[str, Any]], *,
                      ib_modes: tuple[str, ...], situation_modes: tuple[str, ...],
                      default_instruction_family: str = INSTRUCTIONS_GOVERNMENT
                      ) -> None:
    """Register profiles supplied by the domain configuration/compatibility layer."""
    ib_keys = {str(key).strip().lower() for key in ib_modes}
    situation_keys = {str(key).strip().lower() for key in situation_modes}
    for mode, payload in payloads.items():
        key = str(mode).strip().lower()
        domain = DOMAIN_IB if key in ib_keys else DOMAIN_GOVERNMENT
        kind = KIND_SITUATION if key in situation_keys else KIND_APPEAL
        family = ASSET_IB if domain == DOMAIN_IB else ASSET_GOVERNMENT
        instruction_family = INSTRUCTIONS_IB if domain == DOMAIN_IB \
            else default_instruction_family
        # Copy metadata into the neutral profile. Do not alter legacy domain
        # dictionaries: old callers and serialized fixture expectations own them.
        profile_payload = dict(payload or {})
        profile_payload.update({
            "workflow_domain": domain,
            "asset_family": family,
            "instruction_family": instruction_family,
        })
        registry.register(WorkflowProfile.create(
            key, profile_payload, domain=domain, kind=kind, asset_family=family,
            instruction_family=instruction_family))


def normalize_mode(mode: str, default: str) -> str:
    return registry.normalize(mode, default)


def profile_for(mode: str) -> WorkflowProfile:
    return registry.resolve(mode)


def is_ib_mode(mode: str) -> bool:
    return registry.is_domain(mode, DOMAIN_IB)


def is_government_mode(mode: str) -> bool:
    return registry.is_domain(mode, DOMAIN_GOVERNMENT)


def select_assets(assets, mode: str):
    """Select assets by the registered profile, not by document class/name."""
    if assets is None:
        return assets
    try:
        normalized = normalize_mode(mode, "review")
        family = profile_for(normalized).asset_family
    except KeyError:
        return assets
    selector = getattr(assets, "for_ib" if family == ASSET_IB else "for_gov", None)
    return selector() if callable(selector) else assets
