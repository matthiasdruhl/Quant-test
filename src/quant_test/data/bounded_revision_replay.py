"""Offline selection and archive integrity checks for a two-version pilot."""

from dataclasses import dataclass
from datetime import datetime
from re import fullmatch

from quant_test.core.time import normalize_utc_instant
from quant_test.data.availability_bounds import BoundedObservationAvailability
from quant_test.data.raw_archive import LocalRawArchive


def _require_digest(value: str, name: str) -> None:
    if not isinstance(value, str) or fullmatch(r"[0-9a-f]{64}", value) is None:
        raise ValueError(f"{name} must be a lowercase SHA-256 hex digest")


@dataclass(frozen=True, slots=True)
class BoundedRevisionPair:
    """Explicit original and direct correction with archived evidence references.

    The caller establishes the source's version linkage and the meaning of each
    artifact. This pilot requires a decision window between the two cutoffs.
    """

    original: BoundedObservationAvailability
    correction: BoundedObservationAvailability
    correction_predecessor_id: str
    revision_evidence_sha256: str

    def __post_init__(self) -> None:
        if (
            type(self.original) is not BoundedObservationAvailability
            or type(self.correction) is not BoundedObservationAvailability
        ):
            raise ValueError("original and correction must be BoundedObservationAvailability")
        if self.original.public.key != self.correction.public.key:
            raise ValueError("original and correction must have the same observation key")
        if self.original.public.version_id == self.correction.public.version_id:
            raise ValueError("original and correction must have distinct version IDs")
        if (
            not isinstance(self.correction_predecessor_id, str)
            or self.correction_predecessor_id != self.original.public.version_id
        ):
            raise ValueError("correction predecessor must identify the original version")
        if self.original.eligible_from >= self.correction.eligible_from:
            raise ValueError("correction cutoff must follow the original cutoff")
        _require_digest(self.revision_evidence_sha256, "revision_evidence_sha256")
        for role, version in (("original", self.original), ("correction", self.correction)):
            _require_digest(version.public.evidence_reference, f"{role}.public evidence reference")
            _require_digest(
                version.provider.evidence_reference, f"{role}.provider evidence reference"
            )


def replay_bounded_revision_pair(
    archive: LocalRawArchive, pair: BoundedRevisionPair, decision_at: datetime
) -> BoundedObservationAvailability | None:
    """Return the selected assertion after verifying its archived dependencies.

    Dependencies unique to a future version are never read. Missing or corrupt selected
    dependencies raise archive errors. Artifact contents are never returned or
    interpreted, and archive integrity cannot authenticate source assertions.
    """
    if not isinstance(archive, LocalRawArchive):
        raise ValueError("archive must be a LocalRawArchive")
    if type(pair) is not BoundedRevisionPair:
        raise ValueError("pair must be a BoundedRevisionPair")
    decision = normalize_utc_instant(decision_at, "decision_at")
    if decision < pair.original.eligible_from:
        return None

    corrected = pair.correction.eligible_from <= decision
    selected = pair.correction if corrected else pair.original
    dependencies: tuple[str, ...] = (
        selected.public.content_sha256,
        selected.public.evidence_reference,
        selected.provider.evidence_reference,
    )
    if corrected:
        dependencies = (*dependencies, pair.revision_evidence_sha256)
    for digest in dict.fromkeys(dependencies):
        archive.get(digest)
    return selected
