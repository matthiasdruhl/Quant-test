# ADR 0021: Conservative availability bounds for source replay

- **Date:** 2026-11-24
- **Status:** Proposed for M1 review. The comparison primitive and offline pair check are implemented.
- **Scope:** Conservative source eligibility and an offline check for one original/correction pair.

## Context

A contemporaneous capture can establish that a particular version was accessible
by a known instant. It does not establish when that version first became available.
Waiting until the proven bound avoids using the version too early. The existing
[exact availability contract](0002-information-eligibility.md) serves consumers
that have exact release evidence and stays separate.

## Decision

Represent a public and a provider availability bound separately. Each carries an
`ObservationKey`, version ID, exact payload SHA-256 and an evidence reference.
The two must identify the same observation, version and payload. Each bound
uses the same standard, reopenable civil times as persisted observations,
normalizes to UTC, and is inclusive. A version passes this timestamp
check when both bounds are no later than the decision, so its gate opens at the
later bound. One evidence artifact can support both roles only if it establishes
availability on both channels for the same version.

Source qualification must verify evidence before constructing these assertions.
Suitable evidence can include a contemporaneous successful capture of the version
from the relevant channel or an originally delivered vintage with reliable
delivery records. Preserve exact bytes, timestamp precision, clock uncertainty,
scope and the reference to evidence. Apply any justified clock uncertainty on the
later side before supplying the bound. When a source artifact contains many rows,
the evidence must identify the specific version within the artifact. If the two
channels use different representations, qualification must show that each supports
the version and fields the consumer will actually use, before binding both
references to the consumer's payload digest. A matching symbol or effective date
alone is insufficient. The digest identifies the bytes and supplies no evidence of
release time by itself. A later
download supports a bound at the time of the later capture. Scheduled cadence,
effective dates, guessed lags and today's corrected values do not establish an
earlier bound.

`data.availability_bounds` validates the structure and compares one version's
bounds. A later capture can document a missing interval of knowledge but cannot
reconstruct the state within it. Operational eligibility continues to require
local ingestion and completed processing.

## Offline pair check

`data.bounded_revision_replay` checks one original version and one asserted
direct correction for the same observation key. The pair requires distinct
version IDs, an explicit predecessor ID matching the original, and a strictly
later correction cutoff. The strict order defines a pilot with a decision
between cutoffs. Equal or reversed bounds are inconclusive for this pilot,
even when a larger source history could resolve eligibility. Provider release
order remains separate from the time proved by a particular capture.

The two public and two provider evidence references must be exact archive
digests on this path. The pair also pins an archive digest for source linkage
evidence. No artifact is read before the original cutoff. At and after the
original cutoff, select the latest eligible assertion before reading its data
and both channel artifacts. Verify the linkage artifact too when the correction
is selected. `LocalRawArchive.get` verifies the exact bytes for each digest.
Missing or corrupt selected dependencies raise and there is no fallback. Return
the selected assertion only, so archive data and evidence bytes are not exposed
through the replay result.

The caller must establish the correctness of each bound, the source version
order and the interpretation of the linkage artifact. The check does not parse
or authenticate artifact contents, establish complete vendor history, or handle
withdrawals. It is a read-only consumer for a two-version pilot. An evaluable
dataset still needs qualified input, complete scope and reproducible snapshots.

## Reference cases

| Case | Independently expected result |
| --- | --- |
| Public by 12:00 UTC and provider by 14:00 UTC | Ineligible just before 14:00 and eligible exactly at 14:00. The limit is the same if the public channel supplies the later bound. |
| Correction effective yesterday, first observed on both channels at 16:00 today | The correction fails at 15:59:59.999999 today. Evidence for the original version supplies no earlier bound for the correction. |
| Missing channel evidence, distinct version/key/digest, naive time or nonexistent local time | Reject the input. Preserve valid fall folds as distinct UTC instants. |
| A bounded assertion is supplied to `ObservationVersion` | Reject it. The exact catalog and existing receipt policy keep their current input contracts. |
| A correction artifact is missing or corrupt | Earlier replay can select the original. At the correction cutoff the replay raises without returning the original. |

## Alternatives and rollout

Keep the comparison and evidence roles in project code under [ADR 0020](0020-open-source-first-dependency-strategy.md).
Reuse the existing UTC validator. Archives, storage engines and provider clients
may supply evidence, while the repo owns the decision rule. Using a fixed delay
on an effective date cannot prevent hindsight from revised data. Replacing exact
release fields with a capture timestamp would erase the distinction between the
earliest release and the latest instant by which we can prove access.

The pair check reuses the existing archive and introduces no storage format or
runtime dependency. Provider acquisition and semantic qualification remain
separate work. The M1 gates remain open.
