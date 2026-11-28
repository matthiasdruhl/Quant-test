"""Separate assertions for the conservative availability of one source version."""

from dataclasses import dataclass
from datetime import datetime
from re import fullmatch

from quant_test.core.time import normalize_utc_instant
from quant_test.data.versions import ObservationKey


@dataclass(frozen=True, slots=True)
class AvailabilityBound:
    """Assert that exact version bytes were accessible by an evidenced instant.

    The caller must verify that the reference supports the asserted channel,
    version and time. Construction validates only the assertion's structure.
    """

    key: ObservationKey
    version_id: str
    content_sha256: str
    available_by: datetime
    evidence_reference: str

    def __post_init__(self) -> None:
        if not isinstance(self.key, ObservationKey):
            raise ValueError("key must be an ObservationKey")
        if not isinstance(self.version_id, str) or not self.version_id.strip():
            raise ValueError("version_id must be nonblank text")
        if (
            not isinstance(self.content_sha256, str)
            or fullmatch(r"[0-9a-f]{64}", self.content_sha256) is None
        ):
            raise ValueError("content_sha256 must be a lowercase SHA-256 hex digest")
        if not isinstance(self.evidence_reference, str) or not self.evidence_reference.strip():
            raise ValueError("evidence_reference must be nonblank text")
        object.__setattr__(
            self, "available_by", normalize_utc_instant(self.available_by, "available_by")
        )


@dataclass(frozen=True, slots=True)
class BoundedObservationAvailability:
    """Check a version against explicit public and provider bounds."""

    public: AvailabilityBound
    provider: AvailabilityBound

    def __post_init__(self) -> None:
        if (
            type(self.public) is not AvailabilityBound
            or type(self.provider) is not AvailabilityBound
        ):
            raise ValueError("public and provider must each be an AvailabilityBound")
        if (self.public.key, self.public.version_id, self.public.content_sha256) != (
            self.provider.key,
            self.provider.version_id,
            self.provider.content_sha256,
        ):
            raise ValueError("public and provider must identify the same observation version bytes")

    @property
    def eligible_from(self) -> datetime:
        """The conservative cutoff in UTC. The exact first usable time may be earlier."""
        return max(self.public.available_by, self.provider.available_by)

    def is_eligible_at(self, decision_at: datetime) -> bool:
        """Check the decision cutoff against both asserted bounds."""
        return self.eligible_from <= normalize_utc_instant(decision_at, "decision_at")
