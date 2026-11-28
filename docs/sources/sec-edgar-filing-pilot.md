# SEC EDGAR filing capture pilot

The pilot captures two public SEC submissions for Capital One's acquisition of
Discover. The original 8-K has accession `0001193125-25-122059`. Amendment No. 1
has accession `0001193125-25-125037` and adds financial statements and pro forma
information under Item 9.01. The complete submission files include the exhibits.
The pilot's eventual replay scope is Item 9.01. [Original filing index](https://www.sec.gov/Archives/edgar/data/927628/000119312525122059/0001193125-25-122059-index.html) · [Amendment filing index](https://www.sec.gov/Archives/edgar/data/927628/000119312525125037/0001193125-25-125037-index.html)

The SEC allows public filing reuse without separate permission and requests
that automated clients identify themselves. The script makes one HTTPS request
per invocation. It uses Python's standard HTTP client and the existing local
raw archive so the capture can be reviewed and retained without adopting an
EDGAR client or adding a storage dependency. A general filings collector is
outside this pilot's scope. [SEC reuse and timing FAQ](https://www.sec.gov/about/webmaster-frequently-asked-questions) · [SEC fair access](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data)

## Capture

From the repository root, set `EDGAR_USER_AGENT` to your project name followed
by a monitored contact email, using the SEC's documented format. Run the original
before the amendment and retain both printed capture-record digests.

```sh
mkdir -p data/edgar-filing-pilot
PYTHONPATH=src python scripts/capture_edgar_pilot.py original \
  --archive data/edgar-filing-pilot --user-agent "${EDGAR_USER_AGENT}"
PYTHONPATH=src python scripts/capture_edgar_pilot.py amendment \
  --archive data/edgar-filing-pilot --user-agent "${EDGAR_USER_AGENT}"
```

Each successful command stores the bytes, then publishes a JSON capture record
with the source URL, accession, SEC acceptance label, local UTC observation
times, and payload digest. The SEC does not guarantee how soon after acceptance
a filing appears on its website. Local observation times require separate
clock-accuracy evidence before they can support a conservative cutoff.

## Reopen a capture

Set `RECORD_SHA256` to the digest printed by a successful capture. Use the
capture's role, `original` or `amendment`, when reopening it.

```sh
PYTHONPATH=src python scripts/capture_edgar_pilot.py original \
  --archive data/edgar-filing-pilot --verify "${RECORD_SHA256}"
```

The command checks the record and filing digests, reconstructs the metadata
from the expected filing and exact archived bytes, and prints the verified
record. It runs offline and leaves the archive read-only.

## Verification

- The offline capture tests exercise both filing IDs, byte preservation,
  separate acceptance and capture times, and rejection of incomplete or
  unexpected responses. No live access is needed for those tests.
- On November 27, 2026, an initial request with a repository URL for a contact
  received HTTP 403. The project-name and monitored-email format succeeded.
  Both live captures reopened successfully. See the
  [capture and replay evidence](sec-edgar-filing-pilot-evidence.md).
