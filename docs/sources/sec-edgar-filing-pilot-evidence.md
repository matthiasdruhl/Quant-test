# SEC EDGAR filing pilot evidence

On November 27, 2026 (Eastern time), the pilot retrieved the original and first
amended Capital One disclosures from the SEC's public EDGAR archive. Both
complete submissions reopened and matched the SEC indexes' byte counts.
The project used EDGAR as both the public and the selected source channel.
[Original index](https://www.sec.gov/Archives/edgar/data/927628/000119312525122059/0001193125-25-122059-index.html) · [Amendment index](https://www.sec.gov/Archives/edgar/data/927628/000119312525125037/0001193125-25-125037-index.html)

| Artifact | Original | Amendment No. 1 |
| --- | --- | --- |
| Accession | `0001193125-25-122059` | `0001193125-25-125037` |
| Size in bytes | 1,032,555 | 3,446,396 |
| Filing SHA-256 | `b5cddcc3b50a35505268d2f302d7708734d9430a1085bb0223d96a9c7190b979` | `788df468e4348f1e18d4d0cbb836f2a1e40a371fa6386dd4f3e8f24b9571ee26` |
| Capture record SHA-256 | `a28ab50ed8cfb67112e45c0546ea6a6d0b0af58943b376d02c66cb7c6618a31f` | `aa66232b3b3cf419aeec4afe8d9132a15c0938b4f37eb60d3f9095130637c220` |
| Download completed, UTC | `2026-11-28T01:09:29.078111Z` | `2026-11-28T01:11:06.510935Z` |
| Clock evidence SHA-256 | `d515318ee20bb26f20fe25934ddf4229add6a7c2354cb109cea8b28c0e90ac5c` | `50d4200a6bbc10ea412a977808986195a006965db97c156295b5df30a03d3f1b` |
| Pilot cutoff, UTC | `2026-11-28T01:11:00Z` | `2026-11-28T01:11:17Z` |

Two subagents independently checked the filing bytes, amendment linkage, clock
evidence, and replay. The original Item 9.01 says the acquired-business financial
statements and pro forma information will follow by amendment. The amendment
identifies the May 19 original and adds those exhibits under the same item. The
reviewed linkage record is
`e55dc4b609d045a4ba40f34aa6a1648066b488e78884d53e47a3a6c4d08eada1`.
[Original primary document](https://www.sec.gov/Archives/edgar/data/927628/000119312525122059/d934475d8k.htm) · [Amendment primary document](https://www.sec.gov/Archives/edgar/data/927628/000119312525125037/d942157d8ka.htm)

For each cutoff, a recorded NTP exchange with NIST took place after the
filing was archived. The response echoed the request's transmit timestamp
and reported a synchronized stratum-one server. The first transmission was
`01:10:58.188865714 UTC` and the second was `01:11:15.496853455 UTC`.
Each pilot cutoff rounds the server transmit time up to the next second and
adds one more second to allow for clock uncertainty. Public NTP responses are
unsigned, so this engineering evidence relies on the local host and network
being trusted. The cutoffs describe availability by the observed capture times.
First public availability in May 2025 remains unknown.
[NIST Internet Time Service](https://www.nist.gov/pml/time-and-frequency-division/time-distribution/internet-time-service-its)

The offline replay selected the following versions.

| Decision time, UTC | Selected accession |
| --- | --- |
| `2025-05-23T00:00:00Z` | None |
| `2026-11-28T01:10:59.999999Z` | None |
| `2026-11-28T01:11:00Z` | `0001193125-25-122059` |
| `2026-11-28T01:11:16.999999Z` | `0001193125-25-122059` |
| `2026-11-28T01:11:17Z` | `0001193125-25-125037` |

The replay report SHA-256 is
`9cac39d838acef83620fb67dc32dc791f7215a9c82030c84b8d60b6e214f7b9c`.
The complete filing bodies, capture records, clock evidence, linkage and replay
report are retained in the local `data/edgar-filing-pilot` archive outside Git.
From the repository root, run the offline verifier against that archive.

```sh
PYTHONPATH=src python scripts/replay_edgar_pilot.py --archive data/edgar-filing-pilot
```

The script verifies and reconstructs the inputs, uses the
[proposed bounded selector](../decisions/0021-conservative-availability-bounds.md)
for each decision time, and compares the resulting report with the archived
report. It opens both captures to validate the recorded run before exercising
the selector. The selector itself verifies only the chosen version's
dependencies at each decision time.

The pilot supplies filing-timing evidence. The market-data and strategy
backtest gates remain open.
