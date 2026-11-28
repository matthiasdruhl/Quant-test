"""Capture or verify one of two public EDGAR submissions for the Item 9.01 pilot."""

import argparse
import hashlib
import json
import re
from datetime import UTC, datetime
from http.client import HTTPException, HTTPSConnection
from pathlib import Path

from quant_test.data.raw_archive import LocalRawArchive, RawArchiveError

HOST = "www.sec.gov"
CIK = "0000927628"
SUBMISSIONS = {
    "original": ("0001193125-25-122059", "8-K"),
    "amendment": ("0001193125-25-125037", "8-K/A"),
}
REUSE_POLICY = "https://www.sec.gov/about/webmaster-frequently-asked-questions"
MAX_BYTES = 8 * 1024 * 1024


def _submission_path(accession: str) -> str:
    return f"/Archives/edgar/data/{int(CIK)}/{accession.replace('-', '')}/{accession}.txt"


def _acceptance_label(payload: bytes, accession: str, form: str) -> str:
    header, separator, _ = payload.partition(b"</SEC-HEADER>")
    first_line = header.split(b"\n", 1)[0]
    if (
        not separator
        or not first_line.startswith(f"<SEC-DOCUMENT>{accession}.txt :".encode())
        or not payload.rstrip().endswith(b"</SEC-DOCUMENT>")
    ):
        raise ValueError("response is not a complete submission for the expected accession")
    for name, value in (
        ("ACCESSION NUMBER", accession),
        ("CONFORMED SUBMISSION TYPE", form),
        ("CENTRAL INDEX KEY", CIK),
    ):
        pattern = rb"^[ \t]*" + name.encode() + rb":[ \t]*" + re.escape(value.encode()) + rb"\r?$"
        if re.search(pattern, header, re.MULTILINE) is None:
            raise ValueError(f"submission header does not match the expected {name}")
    acceptance = list(re.finditer(rb"^<ACCEPTANCE-DATETIME>([0-9]{14})\r?$", header, re.MULTILINE))
    if len(acceptance) != 1:
        raise ValueError("submission header must contain one SEC acceptance label")
    return acceptance[0][1].decode("ascii")


def _encode_capture(
    submission: str,
    payload: bytes,
    content_sha256: str,
    started_at: datetime,
    completed_at: datetime,
) -> bytes:
    if completed_at < started_at:
        raise ValueError("capture completed before the request started")
    if len(payload) > MAX_BYTES:
        raise ValueError("SEC submission exceeds the capture size limit")
    accession, form = SUBMISSIONS[submission]
    record = {
        "schema": "edgar-pilot-capture-v1",
        "source_url": f"https://{HOST}{_submission_path(accession)}",
        "reuse_policy_url": REUSE_POLICY,
        "accession": accession,
        "cik": CIK,
        "form": form,
        "sec_acceptance_label": _acceptance_label(payload, accession, form),
        "request_started_at_utc": started_at.isoformat(timespec="microseconds"),
        "response_completed_at_utc": completed_at.isoformat(timespec="microseconds"),
        "content_bytes": len(payload),
        "content_sha256": content_sha256,
    }
    return json.dumps(record, sort_keys=True, separators=(",", ":")).encode("ascii")


def capture(archive: LocalRawArchive, submission: str, user_agent: str) -> str:
    """Archive the exact response and its local observation record. Return the record digest."""
    if not user_agent.strip() or not user_agent.isascii() or not user_agent.isprintable():
        raise ValueError("provide a printable ASCII User-Agent with your project and contact")
    accession, _ = SUBMISSIONS[submission]
    connection = HTTPSConnection(HOST, timeout=20)
    started_at = datetime.now(UTC)
    try:
        connection.request(
            "GET",
            _submission_path(accession),
            headers={"User-Agent": user_agent, "Accept-Encoding": "identity"},
        )
        with connection.getresponse() as response:
            if response.status != 200:
                raise ValueError(f"SEC returned HTTP {response.status} for {accession}")
            if response.getheader("Content-Encoding", "identity").lower() != "identity":
                raise ValueError("SEC response used unexpected content encoding")
            length = response.length
            if length is not None and length > MAX_BYTES:
                raise ValueError("SEC submission exceeds the capture size limit")
            payload = response.read(MAX_BYTES + 1)
            completed_at = datetime.now(UTC)
            if len(payload) > MAX_BYTES or (length is not None and len(payload) != length):
                raise ValueError("SEC response size is incomplete or exceeds the capture limit")
    finally:
        connection.close()

    content_sha256 = hashlib.sha256(payload).hexdigest()
    record_bytes = _encode_capture(submission, payload, content_sha256, started_at, completed_at)
    record_sha256 = hashlib.sha256(record_bytes).hexdigest()
    archive.put(content_sha256, payload)
    archive.put(record_sha256, record_bytes)
    return record_sha256


def _observed_utc(value: object, field: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be a UTC timestamp")
    instant = datetime.fromisoformat(value)
    if instant.tzinfo is not UTC or instant.isoformat(timespec="microseconds") != value:
        raise ValueError(f"{field} must be a canonical UTC timestamp")
    return instant


def verify_capture(archive: LocalRawArchive, submission: str, record_sha256: str) -> bytes:
    """Return a verified capture record for the expected role without writing or using network."""
    record_bytes = archive.get(record_sha256)
    record = json.loads(record_bytes)
    if not isinstance(record, dict) or record.get("schema") != "edgar-pilot-capture-v1":
        raise ValueError("expected an EDGAR pilot v1 capture record")
    content_sha256 = record.get("content_sha256")
    if not isinstance(content_sha256, str):
        raise ValueError("capture record must have a payload digest")
    started_at = _observed_utc(record.get("request_started_at_utc"), "request_started_at_utc")
    completed_at = _observed_utc(
        record.get("response_completed_at_utc"), "response_completed_at_utc"
    )
    payload = archive.get(content_sha256)
    expected = _encode_capture(submission, payload, content_sha256, started_at, completed_at)
    if record_bytes != expected:
        raise ValueError("capture record differs from the canonical record for this payload")
    return record_bytes


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("submission", choices=SUBMISSIONS)
    parser.add_argument("--archive", required=True, type=Path, help="existing local archive folder")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--user-agent", help="identify your project and contact for a capture")
    mode.add_argument("--verify", metavar="RECORD_SHA256", help="verify a capture offline")
    args = parser.parse_args()
    try:
        archive = LocalRawArchive(args.archive.absolute())
        if args.verify is not None:
            print(verify_capture(archive, args.submission, args.verify).decode("ascii"))
        else:
            print(capture(archive, args.submission, args.user_agent))
    except (HTTPException, OSError, RawArchiveError, ValueError) as error:
        parser.exit(1, f"EDGAR pilot failed: {error}\n")


if __name__ == "__main__":
    main()
