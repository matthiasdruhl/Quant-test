"""Capture one of two public EDGAR submissions for the Item 9.01 pilot."""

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


def capture(archive: LocalRawArchive, submission: str, user_agent: str) -> str:
    """Archive the exact response and its local observation record. Return the record digest."""
    if not user_agent.strip() or not user_agent.isascii() or not user_agent.isprintable():
        raise ValueError("provide a printable ASCII User-Agent with your project and contact")
    accession, form = SUBMISSIONS[submission]
    path = f"/Archives/edgar/data/{int(CIK)}/{accession.replace('-', '')}/{accession}.txt"
    connection = HTTPSConnection(HOST, timeout=20)
    started_at = datetime.now(UTC)
    try:
        connection.request(
            "GET", path, headers={"User-Agent": user_agent, "Accept-Encoding": "identity"}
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

    if completed_at < started_at:
        raise ValueError("local clock moved backward during the capture")
    acceptance = _acceptance_label(payload, accession, form)
    content_sha256 = hashlib.sha256(payload).hexdigest()
    record = {
        "schema": "edgar-pilot-capture-v1",
        "source_url": f"https://{HOST}{path}",
        "reuse_policy_url": REUSE_POLICY,
        "accession": accession,
        "cik": CIK,
        "form": form,
        "sec_acceptance_label": acceptance,
        "request_started_at_utc": started_at.isoformat(timespec="microseconds"),
        "response_completed_at_utc": completed_at.isoformat(timespec="microseconds"),
        "content_bytes": len(payload),
        "content_sha256": content_sha256,
    }
    record_bytes = json.dumps(record, sort_keys=True, separators=(",", ":")).encode("ascii")
    record_sha256 = hashlib.sha256(record_bytes).hexdigest()
    archive.put(content_sha256, payload)
    archive.put(record_sha256, record_bytes)
    return record_sha256


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("submission", choices=SUBMISSIONS)
    parser.add_argument("--archive", required=True, type=Path, help="existing local archive folder")
    parser.add_argument("--user-agent", required=True, help="identify your project and contact")
    args = parser.parse_args()
    try:
        archive = LocalRawArchive(args.archive.absolute())
        print(capture(archive, args.submission, args.user_agent))
    except (HTTPException, OSError, RawArchiveError, ValueError) as error:
        parser.exit(1, f"EDGAR capture failed: {error}\n")


if __name__ == "__main__":
    main()
