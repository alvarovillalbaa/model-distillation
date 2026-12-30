# Bound verification acceptance

Date: 2026-11-16. Status: local source candidate; package metadata and dependency
pins are unchanged. This contract is additive to the historical 0.2 helper.

Last updated: 2026-11-25

The model_distillation.bound module accepts portable JSON evidence from an
explicit verifier operation. Exact-match policies work with the declared
Verification Runtime dependency. The decimal policy loads the shared decimal
arithmetic from a compatible Verification Runtime build on demand. The
JSON producer can execute in a separate environment or process.

## Caller-owned inputs

The caller provides the current Task, chosen/rejected TeacherResponse records,
the pending request, evidence, a separately trusted BoundPolicy and trusted Unix
seconds. Preserve the pending request from issuance; do not obtain its expected
identity or the acceptance policy from the untrusted evidence itself.

Task strings are native UTF-8 strings. Task difficulty accepts a finite native
int/float, rejects bool, and is normalized to a float in the request. A native
integer is accepted only when it can be converted exactly. The entire task
binds task_id, domain, prompt, difficulty and expected_answer. Teacher
response IDs must match the current task. Both current eligibility fields must
be strict true booleans before a pair can be accepted. Eligibility and license
fields remain caller assertions, not proof of legal rights.

```python
from model_distillation import Task, TeacherResponse
from model_distillation.bound import BoundPolicy, create_verification_request

task = Task("math-1", "math", "2+2?", 0.1, "4")
chosen = TeacherResponse("math-1", "teacher-a", " 4\n", "MIT", True)
request = create_verification_request(
    task, chosen, request_id="caller-owned-unique-request-id",
    issued_at=1000, expires_at=1060, normalization="strip",
)
policy = BoundPolicy(expected_checker="exact_match/v2", normalization="strip",
                     max_age_seconds=30, max_request_lifetime_seconds=60)
```

The [synthetic request example](../../examples/bound_request.py) writes a request
to stdout without claiming that verification or preference acceptance occurred.
The [producer contract](https://github.com/alvarovillalbaa/verification-runtime/blob/main/docs/references/bound-verification-v1.md)
in verification-runtime owns exact_match/v2 execution. Its
configuration actually selects strip or identity comparison; a configuration
label alone does not change legacy exact_match/v1 behavior.

## Exact JSON wire records

Requests have exactly these fields:

```json
{
  "schema": "verification-request/v1",
  "request_id": "caller-owned-unique-request-id",
  "issued_at": 1000,
  "expires_at": 1060,
  "task": {
    "task_id": "math-1",
    "domain": "math",
    "prompt": "2+2?",
    "difficulty": 0.1,
    "expected_answer": "4"
  },
  "candidate": " 4\n",
  "reference": "4",
  "checker": "exact_match/v2",
  "configuration": {"normalization": "strip"}
}
```

request_id is nonempty after strip, preserved verbatim and at most 256 UTF-8
bytes. expires_at must exceed issued_at. Timestamps are nonnegative native
integers; booleans, floats and string coercions are rejected.

Evidence has exactly schema, request_id, request_sha256, task_sha256,
candidate_sha256, reference_sha256, checker, configuration_sha256, completed_at,
accepted and reason. Its schema is verification-evidence/v1. accepted must be
strict true at acceptance; a truthy 1/string is invalid. Digest strings are
exactly 64 lowercase hexadecimal characters. A missing reference can be
represented in a request/evidence rejection, but cannot enter a verified pair.

Canonical JSON uses json.dumps with sort_keys=True, separators=(",", ":"),
ensure_ascii=False and allow_nan=False. Only exact native JSON values are
allowed: None, bool, int, finite float, UTF-8 str, list and dict with native str
keys. Tuples, subclasses, cycles, nonfinite values and unpaired surrogates are
rejected. Depth starts at zero; every object value/list item adds one; depth
above 64 is rejected. Native JSON float/int representation is preserved, so a
wire task containing difficulty 1 differs from the normalized current task's
1.0. Transport parsing rejects duplicate keys at every nesting level and
rejects nonzero numeric literals that would decode to zero.
[Worked numeric identity](theory.md#bind-the-task-before-normalizing-difficulty)

request_sha256 hashes the complete canonical request; task_sha256 hashes the
canonical full task; configuration_sha256 hashes the canonical configuration.
Candidate/reference digests hash their original UTF-8 bytes before comparison
normalization. Canonical requests and evidence each have a 65,536-byte cap.
Returned requests are deep-owned JSON copies.

## Acceptance policy and time window

build_bound_preference_pair(task, chosen, rejected, request, evidence,
policy=policy, now=now) returns an owned JSON dict. It reconstructs the expected
request from the current task/response and trusted configuration, then verifies
every evidence identity and digest. Unknown fields, schemas and checker versions
are rejected. Each policy selects one registered checker.
With the exact-match policies, an accepted verdict must agree with the
exact-match rule on the chosen answer.
With `strip`, the consumer compares both strings after Python's edge-whitespace
removal. With `identity`, it compares the original strings. For a match, the
registered checker also requires the exact diagnostic `matched expected answer`.
The output preserves the raw answer bytes and binds the complete evidence.
By default, the rejected response remains the caller's selected contrast.
[Worked verdict check](theory.md#check-the-verdict-on-the-bound-answer)

The chosen and rejected responses must have distinct original UTF-8 bytes.
Different teachers can return the same response. The verifier's normalization
does not change which bytes the pair builder compares.
[Worked example](theory.md#a-preference-requires-two-different-responses)

### Require an exact-match contrast

For correctness datasets, use `ExactMatchContrastPolicy` with the same
fields as `BoundPolicy`. It adds a check that the rejected response fails
the same comparison as the verified chosen response. The consumer
uses the trusted normalization and the same reference for both answers.
`strip` can make two byte-distinct strings match. `identity` compares
the original text.

For either batch CLI, use the separate trusted policy file with
`schema: "exact-match-contrast-policy/v1"` and the same four policy
fields shown below. A rejected answer that matches causes the whole
batch to fail. The wire requests, evidence and accepted JSONL use the
existing schemas. Keep the independently selected policy with the
batch and evidence so the comparison can be reproduced.
[Worked contrast example](theory.md#use-an-objective-contrast-for-correctness)

### Require a decimal tolerance contrast

Select `DecimalToleranceContrastPolicy(absolute="0.05", relative="0.001")`
and issue the request with `create_decimal_verification_request`. Pass the
same explicit `absolute` and `relative` values when issuing the request.
Both APIs need a Verification Runtime build containing
`verification_runtime.decimal_tolerance`. The installed module supplies the
same bounded decimal comparison used by the producer.

For either batch CLI, supply this separate trusted policy file.

```json
{
  "schema": "decimal-tolerance-contrast-policy/v1",
  "expected_checker": "decimal_tolerance/v1",
  "absolute": "0.05",
  "relative": "0.001",
  "max_age_seconds": 30,
  "max_request_lifetime_seconds": 60
}
```

The consumer reconstructs the exact request from the trusted tolerances,
then recomputes the chosen answer's verdict and diagnostic. The rejected
answer must be a valid decimal strictly outside the same inclusive band.
An in-band answer, malformed decimal or unauthorized teacher fails the
batch. Keep the selected policy and original evidence with the dataset for
replay. For lineage JSONL, also keep the selected examples and pins for the
teacher registry and emission ledger.
[Worked numeric contrast](theory.md#why-both-numeric-answers-need-verification) · [Producer wire contract](https://github.com/alvarovillalbaa/verification-runtime/blob/main/docs/references/bound-verification-v1.md#decimal-tolerance)

### Freshness for all policies

The trusted window requires all of:

- issued_at <= completed_at <= now <= expires_at.
- now - completed_at <= policy.max_age_seconds.
- expires_at - issued_at <= policy.max_request_lifetime_seconds.

Boundaries are inclusive. max_age_seconds is a nonnegative native integer;
max_request_lifetime_seconds is positive. The caller's trusted clock is not
supplied by evidence. No timestamp in this unsigned protocol proves when an
execution actually happened.

The resulting bound-preference/v1 record contains task_id, original chosen and
rejected text, source teacher IDs, request_id, request_sha256, evidence_sha256,
task_sha256, configuration_sha256, candidate_sha256, reference_sha256, checker,
issued_at, verified_at and accepted_at. verified_at is the producer's asserted
completed_at; accepted_at is the caller's trusted now. Keep the full request and
evidence alongside these digests in the owning run's evidence store.

## Batch CLI and atomic output

accept_batch(examples, policy=policy, now=now) accepts 1..128 examples, validates
all of them and rejects duplicate request SHA-256 values within that batch.
Each example has exactly task, chosen, rejected, request and evidence. Task and
teacher-response objects have exactly the existing dataclass fields; malformed
values are rejected rather than converted by the legacy task_from_record helper.

The input wrapper has exactly schema="bound-preference-batch/v1" and examples.
It cannot carry an acceptance policy. The separate trusted policy file has
exactly these fields. The schema selects the ordinary or exact-match
contrast policy.

```json
{
  "schema": "bound-verification-policy/v1",
  "expected_checker": "exact_match/v2",
  "normalization": "strip",
  "max_age_seconds": 30,
  "max_request_lifetime_seconds": 60
}
```

```sh
python3 -B -m model_distillation.bound --input batch.json --policy trusted-policy.json --output new-pairs.jsonl
```

The default trusted now is the local clock; --now explicitly supplies another
caller-trusted integer for replay. The policy transport is capped at 65,536 bytes
and the batch transport at 32 MiB. Both use strict UTF-8/JSON parsing. No output
file is created until the entire batch validates. Publication uses a temporary
file in the destination directory and an atomic exclusive hard link, followed
by temporary-file cleanup. Existing files and symlinks are never replaced. The
destination directory must already exist. Success returns 0; invalid input or
output refusal returns 2.

Use `verify_bound_export(raw, examples, policy=policy, now=now)` when a
consumer has already selected the batch and needs to check an existing
export. It replays acceptance under the supplied policy and clock, then
checks the received UTF-8 JSONL bytes against every canonical row in order,
including its final LF. It returns the reconstructed rows after the whole
export matches. The caller decides which batch and verification context to
use. Worked training handoff (local Lab record `docs/results/2026/11-25/bound-preference-export-replay.md`)

## Proof limits and legacy behavior

The original 0.2 `build_preference_pair` helper checks task ID,
response/reference bytes, eligibility and response distinctness. Use the
bound API or CLI when the consumer requires full-context request evidence.

The consumer verifies the deterministic comparison and checks the supplied
evidence for internal consistency. Verifier identity, execution provenance,
and timestamp attestation require their own evidence. The caller needs an
external durable registry for cross-batch replay policy.

Focused source checks use the existing pinned runtime, with no dependency
changes. Separate offline wheel/fresh-install acceptance subsequently passed
under the approved task-scoped storage exception. The canonical
Lab report (local Lab record `docs/results/2026/11-16/rl-installed-acceptance.md`)
and receipt (local Lab record `docs/results/2026/11-16/rl-installed-acceptance-v1.json`)
verify the consumer with its declared old three-module runtime accepting actual
JSON evidence from a separately installed five-module producer. That staged
--no-deps path does not prove normal Git-URL resolution, publication or an
existing package composition update. Unsigned-evidence and replay limits above
remain unchanged.
