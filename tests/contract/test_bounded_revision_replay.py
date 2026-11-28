"""Reference cutoffs and selected-dependency failure cases for the offline pilot."""

import hashlib
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from quant_test.data.availability_bounds import AvailabilityBound, BoundedObservationAvailability
from quant_test.data.bounded_revision_replay import (
    BoundedRevisionPair,
    replay_bounded_revision_pair,
)
from quant_test.data.raw_archive import LocalRawArchive, PayloadCorruptError, PayloadMissingError
from quant_test.data.versions import ObservationKey

KEY = ObservationKey("fixture-security", "fixture-source", "fixture-event")
ORIGINAL_BYTES = (b"first source version", b"first public proof", b"first provider proof")
CORRECTION_BYTES = (
    b"changed source version",
    b"changed public proof",
    b"changed provider proof",
    b"source links correction to original",
)


def digest(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def at(hour: int) -> datetime:
    return datetime(2025, 5, 20, hour, tzinfo=UTC)


def pair() -> BoundedRevisionPair:
    original, public, provider = map(digest, ORIGINAL_BYTES)
    correction, corrected_public, corrected_provider, link = map(digest, CORRECTION_BYTES)
    return BoundedRevisionPair(
        original=BoundedObservationAvailability(
            AvailabilityBound(KEY, "v1", original, at(12), public),
            AvailabilityBound(KEY, "v1", original, at(13), provider),
        ),
        correction=BoundedObservationAvailability(
            AvailabilityBound(KEY, "v2", correction, at(16), corrected_public),
            AvailabilityBound(KEY, "v2", correction, at(15), corrected_provider),
        ),
        correction_predecessor_id="v1",
        revision_evidence_sha256=link,
    )


def archive_objects(archive: LocalRawArchive, objects: tuple[bytes, ...]) -> None:
    for content in objects:
        archive.put(digest(content), content)


def test_replay_cutoffs_and_future_dependencies(tmp_path: Path) -> None:
    archive = LocalRawArchive(tmp_path)
    versions = pair()
    before_correction = at(16) - timedelta(microseconds=1)

    assert replay_bounded_revision_pair(archive, versions, at(12)) is None
    archive_objects(archive, ORIGINAL_BYTES)
    assert replay_bounded_revision_pair(archive, versions, at(13)) is versions.original
    assert replay_bounded_revision_pair(archive, versions, before_correction) is versions.original

    archive_objects(archive, CORRECTION_BYTES)
    reopened = LocalRawArchive(tmp_path)
    assert replay_bounded_revision_pair(reopened, versions, before_correction) is versions.original
    assert replay_bounded_revision_pair(reopened, versions, at(16)) is versions.correction
    assert replay_bounded_revision_pair(reopened, versions, at(18)) is versions.correction


@pytest.mark.parametrize("broken", CORRECTION_BYTES, ids=["payload", "public", "provider", "link"])
@pytest.mark.parametrize("corrupt", [False, True], ids=["missing", "corrupt"])
def test_unavailable_correction_dependencies_never_fall_back(
    tmp_path: Path, broken: bytes, corrupt: bool
) -> None:
    archive = LocalRawArchive(tmp_path)
    versions = pair()
    archive_objects(archive, ORIGINAL_BYTES + tuple(b for b in CORRECTION_BYTES if b != broken))
    if corrupt:
        (tmp_path / digest(broken)).write_bytes(b"not the archived bytes")

    assert replay_bounded_revision_pair(archive, versions, at(15)) is versions.original
    with pytest.raises(
        PayloadCorruptError if corrupt else PayloadMissingError, match=digest(broken)
    ):
        replay_bounded_revision_pair(archive, versions, at(16))


def test_original_dependencies_are_required_at_its_cutoff(tmp_path: Path) -> None:
    archive = LocalRawArchive(tmp_path)
    archive_objects(archive, ORIGINAL_BYTES[:2] + CORRECTION_BYTES)
    with pytest.raises(PayloadMissingError, match=digest(ORIGINAL_BYTES[2])):
        replay_bounded_revision_pair(archive, pair(), at(13))


def test_replay_rejects_invalid_decision_before_reading(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="decision_at"):
        replay_bounded_revision_pair(LocalRawArchive(tmp_path), pair(), at(13).replace(tzinfo=None))


def test_replay_rejects_a_decision_with_overridden_time_comparisons(tmp_path: Path) -> None:
    class ComparisonOverride(datetime):
        def __lt__(self, other: object) -> bool:
            return False

        def __ge__(self, other: object) -> bool:
            return True

    versions = pair()
    decision = ComparisonOverride(2025, 5, 20, 12, tzinfo=UTC)
    with pytest.raises(ValueError, match="decision_at must be a standard datetime"):
        versions.correction.is_eligible_at(decision)
    with pytest.raises(ValueError, match="decision_at must be a standard datetime"):
        replay_bounded_revision_pair(LocalRawArchive(tmp_path), versions, decision)


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"key": ObservationKey("other", "fixture-source", "fixture-event")}, "observation key"),
        ({"version_id": "v1"}, "distinct version IDs"),
        ({"available_by": at(13)}, "cutoff must follow"),
        ({"available_by": at(12)}, "cutoff must follow"),
    ],
)
def test_pair_rejects_incompatible_versions(change: dict[str, object], expected: str) -> None:
    versions = pair()
    changed = BoundedObservationAvailability(
        replace(versions.correction.public, **change),
        replace(versions.correction.provider, **change),
    )
    with pytest.raises(ValueError, match=expected):
        replace(versions, correction=changed)


def test_pair_requires_original_predecessor_and_archive_references() -> None:
    versions = pair()
    with pytest.raises(ValueError, match="predecessor"):
        replace(versions, correction_predecessor_id="another version")
    with pytest.raises(ValueError, match="revision_evidence_sha256"):
        replace(versions, revision_evidence_sha256="https://example.invalid/revision")
    changed = replace(
        versions.correction,
        provider=replace(versions.correction.provider, evidence_reference="unresolved reference"),
    )
    with pytest.raises(ValueError, match="correction.provider evidence reference"):
        replace(versions, correction=changed)
