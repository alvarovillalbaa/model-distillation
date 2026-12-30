# Pinned teacher lineage v1

Last updated: 2026-11-21

Use this offline profile when a verified preference pair must identify
both of its declared teacher emissions. The
[bound verification contract](../references/bound-verification.md) still
checks the full task, chosen response, verifier result and caller-trusted clock.
This profile adds the following independently selected JSON files.

| Document | Exact fields |
| --- | --- |
| `teacher-registry/v1` | `schema` and `teachers`. Each row contains `teacher_id`, `model`, `revision`, `license` and `approved_for_distillation`. |
| `teacher-emissions/v1` | `schema` and `emissions`. Each row contains `event_id`, `teacher_id`, `teacher_sha256`, `task_sha256`, `generation_config_sha256`, `response_sha256` and `generated_at`. |
| `lineage-bound-preference-batch/v1` | `schema` and `examples`. Each row contains `example` (a bound-verification example), `chosen_event_id` and `rejected_event_id`. |

Supply the registry and ledger's raw SHA-256 pins separately from the
batch. The native API expects exact file bytes. Transport is UTF-8 JSON
with no duplicate keys or nonfinite numbers. The registry limit is 64 KiB
and 128 rows. The ledger limit is 1 MiB and 1,024 rows. The batch retains
the 32 MiB and 128-example limits. Teacher IDs and event IDs are unique
within their respective files. Labels are nonblank and fit 256 UTF-8 bytes
without control characters.

`teacher_sha256` identifies the canonical complete teacher row.
`task_sha256` identifies the canonical normalized task from the pending
verification request. `response_sha256` identifies the original response's
UTF-8 bytes, including whitespace. `generation_config_sha256` records
the selected configuration identity. Retain the actual configuration
separately when it must be inspectable.

For each accepted role, the registered teacher's exact license must
match the response and its approval flag must be the boolean `true`.
The selected emission must bind the same teacher row, task and response
bytes. The underlying bound policy requires distinct response bytes.
The lineage profile requires two distinct emission IDs per row. It accepts
each pair of event IDs at most once in a batch, regardless of role order or
verification request ID. One emission can appear in multiple comparisons
with different partners. `generated_at` is a declared nonnegative integer
in seconds. The chosen emission must
be dated by verification request issuance, and the rejected emission by
the caller's trusted acceptance time. Both boundaries are inclusive.
[Worked batch example](../references/theory.md#verifying-again-keeps-the-same-comparison)

## Accept and consume

```sh
python3 -B -m model_distillation.lineage \
  --input batch.json --policy verifier-policy.json --output new-pairs.jsonl \
  --registry teachers.json --registry-sha256 REGISTRY_SHA256 \
  --emissions emissions.json --emissions-sha256 EMISSIONS_SHA256 \
  --now 102
```

The equivalent native function is `accept_lineage_batch`. It takes the
example list, both file byte strings and their expected digests, a
`BoundPolicy` or `ExactMatchContrastPolicy`, and trusted `now`. The CLI
validates every example before
publishing a new file with an exclusive link. An invalid batch or existing
destination exits 2.

The `lineage-bound-preference/v1` export retains the existing bound
verification fields and adds `teacher_lineage` with the raw registry and
ledger digests. Its structured chosen and rejected roles carry event ID
and hash, teacher ID and hash, model, revision, license, response digest
and generation-configuration digest. The original `source` label remains
for readers that display it. A trainer can hash the complete JSONL line
to carry the structured identities into its dataset and checkpoint.

Use `verify_lineage_export` before tokenization when the consumer has a
separately selected example list, registry and ledger pins, policy and
acceptance clock. It rebuilds the accepted rows under those inputs and
requires the received bytes to match their canonical UTF-8 JSON Lines
encoding in order, including each final LF. It returns the reconstructed
records. An export digest can select a file before this check. The replay
then establishes which input selection could have produced that file.
[Worked replay example](../references/theory.md#replay-the-selection-before-using-the-export)

The registry records caller-supplied approvals and declared revisions.
An emission record is a pinned assertion. Provider execution, model
weights, license rights, clock attestation and global replay protection
need their own evidence. Verifier evidence concerns the chosen answer.
With `ExactMatchContrastPolicy`, the consumer also compares the rejected
answer against the same trusted reference and normalization. With
`DecimalToleranceContrastPolicy`, both answers must be valid decimals and
only the chosen answer can be inside the trusted tolerance.
[Exact-match contrast](../references/bound-verification.md#require-an-exact-match-contrast) · [Decimal contrast](../references/bound-verification.md#require-a-decimal-tolerance-contrast)
Worked Lab handoff (local Lab record `experiments/teacher_lineage/README.md`)
