"""Reference cases for a version's conservative decision cutoff."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from quant_test.data.availability_bounds import AvailabilityBound, BoundedObservationAvailability
from quant_test.data.versions import ObservationKey, ObservationVersion

KEY = ObservationKey("security-1", "provider-a", "listing-notice-1")


def at(day: int, hour: int) -> datetime:
    return datetime(2025, 5, day, hour, tzinfo=UTC)


def version_bounds() -> BoundedObservationAvailability:
    return BoundedObservationAvailability(
        public=AvailabilityBound(KEY, "original", "a" * 64, at(19, 12), "public/original"),
        provider=AvailabilityBound(KEY, "original", "a" * 64, at(19, 14), "provider/original"),
    )


@pytest.mark.parametrize("public_later", [False, True])
def test_cutoff_waits_for_later_bound_including_equality(public_later: bool) -> None:
    original = version_bounds()
    if public_later:
        original = BoundedObservationAvailability(
            public=replace(original.public, available_by=at(19, 14)),
            provider=replace(original.provider, available_by=at(19, 12)),
        )
    cutoff = at(19, 14)
    assert original.eligible_from == cutoff
    assert not original.is_eligible_at(cutoff - timedelta(microseconds=1))
    assert original.is_eligible_at(cutoff)


def test_late_capture_cannot_make_correction_eligible_at_earlier_decision() -> None:
    original = version_bounds()
    corrected = BoundedObservationAvailability(
        public=AvailabilityBound(KEY, "correction", "b" * 64, at(20, 15), "public/correction"),
        provider=AvailabilityBound(KEY, "correction", "b" * 64, at(20, 16), "provider/correction"),
    )
    decision = at(20, 16) - timedelta(microseconds=1)
    assert original.is_eligible_at(decision)
    assert not corrected.is_eligible_at(decision)
    assert corrected.is_eligible_at(at(20, 16))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("key", ObservationKey("security-1", "provider-b", "listing-notice-1")),
        ("version_id", "correction"),
        ("content_sha256", "b" * 64),
    ],
)
def test_channel_evidence_must_bind_the_same_version_bytes(field: str, value: object) -> None:
    original = version_bounds()
    with pytest.raises(ValueError, match="same observation version bytes"):
        BoundedObservationAvailability(
            original.public, replace(original.provider, **{field: value})
        )


@pytest.mark.parametrize("role", ["public", "provider"])
def test_both_channel_bounds_are_required(role: str) -> None:
    with pytest.raises(ValueError, match="each be an AvailabilityBound"):
        replace(version_bounds(), **{role: None})


@pytest.mark.parametrize(
    ("field", "invalid"),
    [
        ("key", "DFS"),
        ("version_id", "  "),
        ("content_sha256", "A" * 64),
        ("evidence_reference", None),
        ("evidence_reference", "  "),
        ("available_by", date(2025, 5, 19)),
        ("available_by", datetime(2025, 5, 19, 14)),
        ("available_by", datetime(2025, 3, 9, 2, 30, tzinfo=ZoneInfo("America/New_York"))),
        ("available_by", datetime.min.replace(tzinfo=timezone(timedelta(hours=1)))),
    ],
)
def test_reject_invalid_bound_fields(field: str, invalid: object) -> None:
    with pytest.raises(ValueError, match=field):
        replace(version_bounds().public, **{field: invalid})


def test_utc_comparison_keeps_repeated_fall_hour_distinct() -> None:
    original = version_bounds()
    eastern = ZoneInfo("America/New_York")
    first = datetime(2025, 11, 2, 1, 30, tzinfo=eastern, fold=0)
    second = datetime(2025, 11, 2, 1, 15, tzinfo=eastern, fold=1)
    available = BoundedObservationAvailability(
        replace(original.public, available_by=first),
        replace(original.provider, available_by=second),
    )
    assert available.eligible_from == datetime(2025, 11, 2, 6, 15, tzinfo=UTC)
    assert not available.is_eligible_at(first)
    assert available.is_eligible_at(second)
    with pytest.raises(ValueError, match="decision_at"):
        available.is_eligible_at(datetime(2025, 3, 9, 2, 30, tzinfo=eastern))


def test_exact_version_rejects_conservative_bounds() -> None:
    bounds = version_bounds()
    with pytest.raises(ValueError, match="validated InformationAvailability"):
        ObservationVersion(
            key=KEY,
            version_id="original",
            revision_rank=1,
            availability=bounds,  # type: ignore[arg-type]
            source_uri="https://example.invalid/notice",
            license_id="reference-case",
            content_sha256="a" * 64,
            retracted=False,
        )
