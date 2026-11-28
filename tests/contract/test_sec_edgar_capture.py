import hashlib
import importlib.util
import json
from datetime import UTC, datetime
from http.client import HTTPResponse
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock

import pytest

from quant_test.data.raw_archive import LocalRawArchive, PayloadCorruptError, PayloadMissingError

SCRIPT = Path(__file__).parents[2] / "scripts" / "capture_edgar_pilot.py"
SPEC = importlib.util.spec_from_file_location("quant_edgar_capture_tests", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
capture_edgar_pilot = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(capture_edgar_pilot)

# An in-memory HTTP response exercises framing and persistence independently of SEC access.
ORIGINAL = (
    b"<SEC-DOCUMENT>0001193125-25-122059.txt : 20250519\r\n"
    b"<SEC-HEADER>0001193125-25-122059.hdr.sgml : 20250519\r\n"
    b"<ACCEPTANCE-DATETIME>20250519060528\r\n"
    b"ACCESSION NUMBER:\t0001193125-25-122059\r\n"
    b"CONFORMED SUBMISSION TYPE:\t8-K\r\n"
    b"\t\tCENTRAL INDEX KEY:\t0000927628\r\n"
    b"</SEC-HEADER>\r\n"
    b"<DOCUMENT>\r\n<TEXT>fixture\r\n</TEXT>\r\n</DOCUMENT>\r\n"
    b"</SEC-DOCUMENT>\r\n"
)
AMENDMENT = (
    ORIGINAL.replace(b"25-122059", b"25-125037")
    .replace(b"8-K\r\n", b"8-K/A\r\n")
    .replace(b"20250519060528", b"20250522160516")
    .replace(b"20250519", b"20250522")
)
USER_AGENT = "Quant Test fixture test@example.invalid"
REQUEST_TIME = datetime(2026, 11, 28, 1, 0, 0, 130, tzinfo=UTC)
COMPLETION_TIME = datetime(2026, 11, 28, 1, 0, 0, 850, tzinfo=UTC)


def _serve(monkeypatch: pytest.MonkeyPatch, wire: bytes) -> Mock:
    socket = Mock()
    socket.makefile.return_value = BytesIO(wire)
    response = HTTPResponse(socket)
    response.begin()
    connection = Mock()
    connection.getresponse.return_value = response
    monkeypatch.setattr(capture_edgar_pilot, "HTTPSConnection", Mock(return_value=connection))
    return connection


def _wire(
    payload: bytes, *, status: int = 200, length: int | None = None, encoding: str = "identity"
) -> bytes:
    if length is None:
        length = len(payload)
    return (
        f"HTTP/1.1 {status} Test\r\n"
        f"Content-Length: {length}\r\n"
        f"Content-Encoding: {encoding}\r\n\r\n"
    ).encode("ascii") + payload


@pytest.mark.parametrize(
    ("role", "payload", "accession", "form", "acceptance"),
    [
        ("original", ORIGINAL, "0001193125-25-122059", "8-K", "20250519060528"),
        ("amendment", AMENDMENT, "0001193125-25-125037", "8-K/A", "20250522160516"),
    ],
)
def test_capture_reopens_exact_payload_and_keeps_acceptance_separate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    role: str,
    payload: bytes,
    accession: str,
    form: str,
    acceptance: str,
) -> None:
    connection = _serve(monkeypatch, _wire(payload))
    clock = Mock(wraps=datetime)
    clock.now.side_effect = (REQUEST_TIME, COMPLETION_TIME)
    monkeypatch.setattr(capture_edgar_pilot, "datetime", clock)
    archive_path = tmp_path.resolve()
    receipt_digest = capture_edgar_pilot.capture(LocalRawArchive(archive_path), role, USER_AGENT)
    path = f"/Archives/edgar/data/927628/{accession.replace('-', '')}/{accession}.txt"
    connection.request.assert_called_once_with(
        "GET", path, headers={"User-Agent": USER_AGENT, "Accept-Encoding": "identity"}
    )
    connection.close.assert_called_once_with()
    archive = LocalRawArchive(archive_path)
    verified = capture_edgar_pilot.verify_capture(archive, role, receipt_digest)
    assert verified == archive.get(receipt_digest)
    connection.request.assert_called_once()
    record = json.loads(verified)
    assert record["source_url"] == f"https://www.sec.gov{path}"
    assert record["accession"] == accession
    assert record["form"] == form
    assert record["sec_acceptance_label"] == acceptance
    started = datetime.fromisoformat(record["request_started_at_utc"])
    completed = datetime.fromisoformat(record["response_completed_at_utc"])
    assert started.tzinfo is UTC and completed.tzinfo is UTC
    assert started == REQUEST_TIME
    assert completed == COMPLETION_TIME
    assert record["content_bytes"] == len(payload)
    assert record["content_sha256"] == hashlib.sha256(payload).hexdigest()
    assert archive.get(record["content_sha256"]) == payload


@pytest.mark.parametrize(
    ("wire", "message"),
    [
        (_wire(b"denied", status=403), "SEC returned HTTP 403"),
        (_wire(b"redirect", status=302), "SEC returned HTTP 302"),
        (_wire(ORIGINAL, encoding="gzip"), "unexpected content encoding"),
        (_wire(ORIGINAL, length=len(ORIGINAL) + 1), "response size is incomplete"),
        (_wire(b"", length=9 * 1024 * 1024), "exceeds the capture size limit"),
        (_wire(ORIGINAL.removesuffix(b"</SEC-DOCUMENT>\r\n")), "not a complete submission"),
        (_wire(AMENDMENT), "not a complete submission"),
        (_wire(ORIGINAL.replace(b"0000927628", b"0000000000")), "expected CENTRAL INDEX KEY"),
    ],
)
def test_capture_rejects_bad_response_without_publishing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, wire: bytes, message: str
) -> None:
    connection = _serve(monkeypatch, wire)
    with pytest.raises(ValueError, match=message):
        capture_edgar_pilot.capture(LocalRawArchive(tmp_path.resolve()), "original", USER_AGENT)
    assert not list(tmp_path.iterdir())
    connection.close.assert_called_once_with()


def _store(archive: LocalRawArchive, payload: bytes) -> str:
    digest = hashlib.sha256(payload).hexdigest()
    archive.put(digest, payload)
    return digest


def _original_record(payload_digest: str) -> dict[str, object]:
    return {
        "schema": "edgar-pilot-capture-v1",
        "source_url": (
            "https://www.sec.gov/Archives/edgar/data/927628/"
            "000119312525122059/0001193125-25-122059.txt"
        ),
        "reuse_policy_url": "https://www.sec.gov/about/webmaster-frequently-asked-questions",
        "accession": "0001193125-25-122059",
        "cik": "0000927628",
        "form": "8-K",
        "sec_acceptance_label": "20250519060528",
        "request_started_at_utc": "2026-11-28T01:00:00.000130+00:00",
        "response_completed_at_utc": "2026-11-28T01:00:00.000850+00:00",
        "content_bytes": len(ORIGINAL),
        "content_sha256": payload_digest,
    }


def _record_bytes(record: dict[str, object]) -> bytes:
    return json.dumps(record, sort_keys=True, separators=(",", ":")).encode("ascii")


def test_verify_cli_reopens_the_original_without_network_or_writes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    archive_path = tmp_path.resolve()
    archive = LocalRawArchive(archive_path)
    payload_digest = _store(archive, ORIGINAL)
    expected = _record_bytes(_original_record(payload_digest))
    record_digest = _store(archive, expected)
    connect = Mock(side_effect=AssertionError("verification must be offline"))
    monkeypatch.setattr(capture_edgar_pilot, "HTTPSConnection", connect)
    monkeypatch.setattr(
        "sys.argv",
        [str(SCRIPT), "original", "--archive", str(archive_path), "--verify", record_digest],
    )

    capture_edgar_pilot.main()

    assert capsys.readouterr().out == expected.decode("ascii") + "\n"
    assert {entry.name for entry in archive_path.iterdir()} == {record_digest, payload_digest}
    connect.assert_not_called()


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("source_url", "https://example.invalid", "differs from the canonical record"),
        ("sec_acceptance_label", "20250522160516", "differs from the canonical record"),
        ("content_bytes", True, "differs from the canonical record"),
        ("request_started_at_utc", "2026-11-28T01:00:00.000130", "canonical UTC timestamp"),
        ("response_completed_at_utc", "2026-11-28T01:00:00.000850Z", "canonical UTC timestamp"),
        ("response_completed_at_utc", "2026-11-28T01:00:00.000129+00:00", "before the request"),
    ],
)
def test_verify_rejects_rehashed_inconsistent_metadata(
    tmp_path: Path, field: str, value: object, message: str
) -> None:
    archive = LocalRawArchive(tmp_path.resolve())
    record = _original_record(_store(archive, ORIGINAL))
    record[field] = value
    record_digest = _store(archive, _record_bytes(record))

    with pytest.raises(ValueError, match=message):
        capture_edgar_pilot.verify_capture(archive, "original", record_digest)


def test_verify_rejects_wrong_payload_and_duplicate_fields(tmp_path: Path) -> None:
    archive = LocalRawArchive(tmp_path.resolve())
    wrong_payload = _original_record(_store(archive, AMENDMENT))
    with pytest.raises(ValueError, match="expected accession"):
        capture_edgar_pilot.verify_capture(
            archive, "original", _store(archive, _record_bytes(wrong_payload))
        )

    record = _record_bytes(_original_record(_store(archive, ORIGINAL)))
    duplicate = b'{"form":"8-K",' + record[1:]
    with pytest.raises(ValueError, match="differs from the canonical record"):
        capture_edgar_pilot.verify_capture(archive, "original", _store(archive, duplicate))


def test_verify_fails_when_a_record_or_payload_cannot_be_reopened(tmp_path: Path) -> None:
    archive_path = tmp_path.resolve()
    archive = LocalRawArchive(archive_path)
    payload_digest = hashlib.sha256(ORIGINAL).hexdigest()
    record = _record_bytes(_original_record(payload_digest))
    record_digest = hashlib.sha256(record).hexdigest()

    with pytest.raises(PayloadMissingError, match=record_digest):
        capture_edgar_pilot.verify_capture(archive, "original", record_digest)

    archive.put(record_digest, record)
    with pytest.raises(PayloadMissingError, match=payload_digest):
        capture_edgar_pilot.verify_capture(archive, "original", record_digest)

    (archive_path / payload_digest).write_bytes(AMENDMENT)
    with pytest.raises(PayloadCorruptError, match=payload_digest):
        capture_edgar_pilot.verify_capture(archive, "original", record_digest)
