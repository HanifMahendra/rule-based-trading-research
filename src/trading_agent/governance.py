"""Dataset evidence and fail-closed use policy shared by research and future workflows.

A caller-supplied tier is not a certificate. Certification verification deliberately has
no success path until the provenance remediation milestone supplies a trusted registry.
"""

import re
from dataclasses import dataclass
from enum import StrEnum


class DatasetTier(StrEnum):
    RESEARCH_ONLY = "RESEARCH_ONLY"
    POINT_IN_TIME_CERTIFIED = "POINT_IN_TIME_CERTIFIED"


class DataUse(StrEnum):
    RESEARCH_TRAINING = "RESEARCH_TRAINING"
    RESEARCH_EVALUATION = "RESEARCH_EVALUATION"
    RESEARCH_PREDICTION = "RESEARCH_PREDICTION"
    PRODUCTION_VALIDATION = "PRODUCTION_VALIDATION"
    CHAMPION_PROMOTION = "CHAMPION_PROMOTION"
    PRODUCTION_READINESS = "PRODUCTION_READINESS"
    PRODUCTION_MODEL_SELECTION = "PRODUCTION_MODEL_SELECTION"
    VALIDATED_EDGE_CLAIM = "VALIDATED_EDGE_CLAIM"
    OUT_OF_SAMPLE_CERTIFICATION = "OUT_OF_SAMPLE_CERTIFICATION"
    RL_DECISION = "RL_DECISION"
    PAPER_PRODUCTION_DECISION = "PAPER_PRODUCTION_DECISION"
    LIVE_DECISION = "LIVE_DECISION"


RESEARCH_USES = frozenset(
    {DataUse.RESEARCH_TRAINING, DataUse.RESEARCH_EVALUATION, DataUse.RESEARCH_PREDICTION}
)


@dataclass(frozen=True)
class DatasetEvidence:
    content_sha256: str
    validation_tier: DatasetTier = DatasetTier.RESEARCH_ONLY
    parent_hashes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.validation_tier, DatasetTier):
            raise ValueError("Dataset tier must be a known DatasetTier")
        if any(
            not re.fullmatch(r"[0-9a-f]{64}", digest)
            for digest in (self.content_sha256, *self.parent_hashes)
        ):
            raise ValueError("Dataset evidence requires SHA256 identities")


class DatasetUseDenied(PermissionError):
    pass


def require_data_use(evidence: DatasetEvidence | None, use: DataUse) -> None:
    if not isinstance(use, DataUse) or not isinstance(evidence, DatasetEvidence):
        raise DatasetUseDenied("Missing or unknown dataset evidence/use; fail closed")
    if use in RESEARCH_USES:
        return
    if evidence.validation_tier != DatasetTier.POINT_IN_TIME_CERTIFIED:
        raise DatasetUseDenied(
            f"{use.value} requires POINT_IN_TIME_CERTIFIED data; RESEARCH_ONLY denied"
        )
    # Neither JSON fields, enum assignment, high scores nor operator approval of research
    # may stand in for verified as-of provenance. Even a forged certified tier is denied.
    raise DatasetUseDenied("Point-in-time certificate verifier is unavailable; fail closed")


def cache_tier(advertised: object = DatasetTier.RESEARCH_ONLY.value) -> DatasetTier:
    """Legacy caches default to research; unknown/claimed-certified cache labels fail."""
    if advertised != DatasetTier.RESEARCH_ONLY.value:
        raise DatasetUseDenied("This cache format cannot certify point-in-time data")
    return DatasetTier.RESEARCH_ONLY
