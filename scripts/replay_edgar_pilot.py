"""Reproduce the recorded November 27 EDGAR pilot from its local archive."""

import argparse
import hashlib
import json
import struct
from datetime import UTC, datetime, timedelta
from pathlib import Path

from capture_edgar_pilot import verify_capture

from quant_test.data.availability_bounds import AvailabilityBound, BoundedObservationAvailability
from quant_test.data.bounded_revision_replay import (
    BoundedRevisionPair,
    replay_bounded_revision_pair,
)
from quant_test.data.raw_archive import LocalRawArchive, RawArchiveError
from quant_test.data.versions import ObservationKey

KEY = ObservationKey(
    "issuer:sec-cik:0000927628", "sec-edgar-public", "discover-merger:8-k:item-9.01"
)
INPUTS = (
    (
        "original",
        "a28ab50ed8cfb67112e45c0546ea6a6d0b0af58943b376d02c66cb7c6618a31f",
        "d515318ee20bb26f20fe25934ddf4229add6a7c2354cb109cea8b28c0e90ac5c",
    ),
    (
        "amendment",
        "aa66232b3b3cf419aeec4afe8d9132a15c0938b4f37eb60d3f9095130637c220",
        "50d4200a6bbc10ea412a977808986195a006965db97c156295b5df30a03d3f1b",
    ),
)
LINKAGE_SHA256 = "e55dc4b609d045a4ba40f34aa6a1648066b488e78884d53e47a3a6c4d08eada1"
REPORT_SHA256 = "9cac39d838acef83620fb67dc32dc791f7215a9c82030c84b8d60b6e214f7b9c"
NTP_EPOCH_OFFSET = 2_208_988_800


def _version(
    archive: LocalRawArchive, role: str, capture_sha256: str, witness_sha256: str
) -> BoundedObservationAvailability:
    record = json.loads(verify_capture(archive, role, capture_sha256))
    witness = json.loads(archive.get(witness_sha256))
    captured_at = datetime.fromisoformat(record["response_completed_at_utc"])
    queried_at = datetime.fromisoformat(witness["request_started_at_utc"])
    witnessed_at = datetime.fromisoformat(witness["response_completed_at_utc"])
    if (
        witness["schema"] != "edgar-pilot-ntp-witness-v1"
        or witness["capture_sha256"] != capture_sha256
        or witness["content_sha256"] != record["content_sha256"]
        or witness["hostname"] != "time-d-wwv.nist.gov"
        or witness["peer"] != "132.163.97.4"
        or witness["port"] != 123
        or not captured_at < queried_at <= witnessed_at
    ):
        raise ValueError(f"{role} clock evidence does not match the capture and source")

    request = bytes.fromhex(witness["request_hex"])
    response = bytes.fromhex(witness["response_hex"])
    if (
        len(request) != 48
        or len(response) != 48
        or request[40:48] != response[24:32]
        or response[0] >> 6 == 3
        or response[0] & 7 != 4
        or response[1] != 1
        or response[12:16] != b"NIST"
        or not bytes(8) < response[32:40] <= response[40:48]
    ):
        raise ValueError(f"{role} clock evidence has an unexpected NTP response")
    seconds, fraction = struct.unpack("!II", response[40:48])
    cutoff = datetime.fromtimestamp(seconds - NTP_EPOCH_OFFSET, UTC) + timedelta(seconds=2)
    if (seconds, fraction) != (
        witness["ntp_transmit_seconds"],
        witness["ntp_transmit_fraction"],
    ) or cutoff != datetime.fromisoformat(witness["available_by_utc"]):
        raise ValueError(f"{role} clock evidence does not reproduce the recorded cutoff")

    bound = AvailabilityBound(
        KEY, record["accession"], record["content_sha256"], cutoff, witness_sha256
    )
    return BoundedObservationAvailability(public=bound, provider=bound)


def replay(archive: LocalRawArchive) -> bytes:
    """Verify capture evidence and reproduce the exact archived boundary report."""
    original, amendment = [_version(archive, *record) for record in INPUTS]
    linkage = json.loads(archive.get(LINKAGE_SHA256))
    if any(
        linkage[role]["accession"] != version.public.version_id
        or linkage[role]["sha256"] != version.public.content_sha256
        for role, version in (("original", original), ("amendment", amendment))
    ):
        raise ValueError("reviewed amendment linkage does not match the captured filings")
    pair = BoundedRevisionPair(original, amendment, original.public.version_id, LINKAGE_SHA256)
    just_before = timedelta(microseconds=1)
    times = (
        datetime(2025, 5, 23, tzinfo=UTC),
        original.eligible_from - just_before,
        original.eligible_from,
        amendment.eligible_from - just_before,
        amendment.eligible_from,
    )
    decisions = []
    for decision_at in times:
        selected = replay_bounded_revision_pair(archive, pair, decision_at)
        decisions.append(
            {
                "decision_at": decision_at.isoformat(),
                "selected_accession": selected.public.version_id if selected else None,
            }
        )
    report = {
        "schema": "edgar-pilot-replay-report-v1",
        "scope": KEY.observation_id,
        "captures": [capture for _, capture, _ in INPUTS],
        "clock_witnesses": [witness for _, _, witness in INPUTS],
        "linkage": LINKAGE_SHA256,
        "decisions": decisions,
        "clock_limit": "Observed in a trusted local pilot with unauthenticated public NIST time.",
    }
    encoded = json.dumps(report, sort_keys=True, separators=(",", ":")).encode("ascii")
    if (
        hashlib.sha256(encoded).hexdigest() != REPORT_SHA256
        or archive.get(REPORT_SHA256) != encoded
    ):
        raise ValueError("recomputed report differs from the recorded live pilot")
    return encoded


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path, help="existing pilot archive folder")
    args = parser.parse_args()
    try:
        print(replay(LocalRawArchive(args.archive.absolute())).decode("ascii"))
    except (RawArchiveError, ValueError) as error:
        parser.exit(1, f"EDGAR replay failed: {error}\n")


if __name__ == "__main__":
    main()
