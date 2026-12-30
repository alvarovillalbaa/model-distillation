# Preference data and verification binding

Last updated: 2026-11-21

## What a preference pair means

A preference dataset names a prompt/task, a chosen response, and a rejected
response. A downstream learner can use that ranking as training evidence.
[Direct Preference Optimization](https://arxiv.org/abs/2305.18290) is one method
that learns from preference data; this package constructs records and implements
no DPO loss, optimizer, teacher inference, or student training.

Here a pair means the chosen response passed a supplied verifier and both
responses carry the caller's eligibility assertion. The rejected response is
not independently checked. This is a narrow construction policy, not a guarantee
of human preference, response diversity, or improved student quality.

## Three independent questions

The pair builder asks whether the result is accepted, whether it belongs to the
exact task/candidate/reference, and whether both responses are marked eligible
for distillation. A correct answer does not establish rights. An eligible answer
does not establish correctness. A result for yesterday's bytes does not justify
a changed response today. Acceptance and eligibility require actual boolean
`True`; a string such as `"false"` or numeric `1` is rejected. The
[boolean regressions](../../tests/regression/test_boolean_assertions.py) pin this
input-type boundary, independently of verifier trust or legal rights.

Binding compares task ID plus hashes of the original candidate and reference
bytes. The verifier strips edge whitespace for matching, but the pair builder
retains the response exactly as verified. Reformatting requires a fresh result.

```python
from model_distillation import Task, TeacherResponse, build_preference_pair
from verification_runtime import verify_exact_match

task = Task("math-1", "math", "2+2?", 0.1, "4")
chosen = TeacherResponse("math-1", "authored-a", " 4\n", "MIT", True)
rejected = TeacherResponse("math-1", "authored-b", "5", "MIT", True)
result = verify_exact_match(subject_id=task.task_id, candidate=chosen.response,
                            reference=task.expected_answer)
pair = build_preference_pair(task, chosen, rejected, result)
assert pair.chosen == " 4\n"
assert pair.source == "authored-a_over_authored-b"
```

[Binding tests](../../tests/unit/test_verification_binding.py) use the real
declared verifier dependency. They reject reuse after normalization-equivalent
candidate/reference changes, task mismatch, or a missing-reference rejection.
These pure tests establish the local value handoff; they do not authenticate a
remote verifier or demonstrate package installation.

## A preference requires two different responses

Suppose two permitted teachers both return `"4"` for the same arithmetic
task. The verifier can accept the answer and both emissions can have valid
provenance. There is still a single response sequence. The preference
builder rejects that pairing because swapping the labels would leave
the training example identical.

The rule compares original UTF-8 response bytes. With the `strip` checker,
`" 4\n"` and `"4"` compare equally to the reference. Those strings have
different bytes, so the distinctness check allows them. Chosen-answer
verification supplies no label about the quality of the rejected response.
A downstream tokenizer may collapse byte-distinct strings to the same
token sequence. Model Posttraining checks the final encoded pair separately.
[Loss and gradient for an identical pair](https://github.com/alvarovillalbaa/model-posttraining/blob/main/docs/references/theory.md#identical-token-sequences-provide-no-preference-gradient)

## Check the verdict on the bound answer

The input hashes answer which bytes the verifier was asked to compare.
The acceptance rule answers whether those bytes represent a match. A
record for `" 5\n"` and reference `"4"` can contain the correct hashes and
still assert `accepted: true`. The bound consumer compares `"5"` with
`"4"` under `strip` and rejects that verdict. Under `identity`, even
`" 4\n"` fails against `"4"`. Under `strip`, it passes and the JSONL
retains its original spaces and newline.

A lineage record adds evidence about which teacher emitted the answer.
The deterministic comparison still applies to the chosen text under the
pending request's policy. The caller supplies the rejected text and the
eligibility decisions for both roles.
Mixed-batch lineage example (local Lab record `docs/results/2026/11-20/bound-preference-verdict.md`)

## Use an objective contrast for correctness

A correctness dataset can define the binary label
`match(text) = normalize(text) == normalize(reference)`. Its intended
pair has labels `(true, false)` for the chosen and rejected answers.

For reference `"4"`, take chosen `"4"` and rejected `" 4\n"`. Under
`strip`, both labels are true. The sequences may tokenize differently,
so optimizing a preference could still change the model. This row gives
no evidence that one answer is more correct under the chosen rule. With
rejected `"5"`, the labels are `(true, false)`. Under `identity`, the
original whitespace variant also fails because the bytes must match.

The opt-in contrast policy keeps the producer's chosen-answer evidence and
applies its exact rule to the rejected text before exporting the pair.
It provides a contrast for that rule. Semantic correctness, teacher
reliability, and effects on an unseen distribution each need distinct
evidence.
[Policy and replay inputs](bound-verification.md#require-an-exact-match-contrast)

## Why both numeric answers need verification

For reference `100`, an absolute tolerance of `0.05` and a relative
tolerance of `0.001` give a maximum error of `max(0.05, 0.001 × 100) = 0.1`.
This produces the closed interval `[99.9, 100.1]`. The candidate `100.1`
is on the boundary and passes. `99.90` also passes, so using it as a
negative would tell a preference trainer to disfavor a correct answer.
`100.10000000000000001` is outside by exactly `10⁻¹⁷`. Decimal
comparison as fractions retains that difference when binary64 rounds both
answers to the same value.

The relative contribution falls to zero for reference `0`. With an
absolute tolerance of `0.02`, `-0.02` passes and `0.021` fails.
An answer such as `"0.021 kg"` fails the decimal grammar. For a dataset
about numerical closeness, keep both responses in the scalar domain so the
contrast tests magnitude. A formatting dataset would need its own criterion.

Case selection matters for replay. The tolerance strings `0.02` and
`0.020` define the same set of passing values. Their request and
configuration identities differ. A DPO checkpoint that includes the
accepted JSONL record hashes consequently binds the selected verification
inputs even when tokenized prompts, answers and labels are identical.
[Policy format](bound-verification.md#require-a-decimal-tolerance-contrast) · Lab test (local Lab record `tests/integration/test_decimal_preference_handoff.py`)

## A verifier diagnostic belongs to the result

The registered exact-match rule returns a verdict and a fixed explanation.
For the candidate `" 4\n"` and reference `"4"`, the `strip` rule yields
`true` and `matched expected answer`. Replacing only the explanation with
`did not match expected answer` leaves the comparison, request digest,
and candidate/reference digests unchanged. Hashing the altered file
produces a new file digest. It still contains a contradictory result.

Model Distillation attaches the hash of the complete evidence to each
accepted preference row. It checks the positive diagnostic before emitting
that hash. Lab's separate Open Evals adapter consumes both outcomes. It
checks the complete verifier field set and the expected diagnostic for
each outcome before passing a scoreable marker to Open Evals. A replay test
can change the diagnostic alone and supply the altered file's actual digest.
Rejection then checks the meaning of the receipt after its bytes have been
identified.
[Verifier wire contract](https://github.com/alvarovillalbaa/verification-runtime/blob/main/docs/references/bound-verification-v1.md#evidence-verification-evidencev1) · End-to-end checks (local Lab record `docs/results/2026/11-20/verification-diagnostic-handoffs.md`)

## From a fixture to a research claim

The demo uses authored responses and makes no model call. `license` and
`allowed_for_distillation` are supplied metadata; this library does not adjudicate
rights. Broader verifier adapters may accept without a text reference, but need
their own documented identity and trust rules.

A student-quality study additionally needs a permitted response source, frozen
data and holdout policy, an explicit trainer, baseline and ablations, measured
outcomes, and uncertainty. Keep those stages in their owning components and
assemble the study in Lab.

The local DPO handoff uses the [bound JSONL export](bound-verification.md).
For example, an accepted line may rank `A` over `AA` for one task. The
consumer retains the exact line's SHA-256 and tokenizes its two response
strings with the selected tokenizer. The full-line digest covers the
rejected string as well as the chosen string and verifier bindings. A
normalization-preserving edit to either response still changes the training
record's identity. Model Posttraining owns the loss, the end-marker policy
and the checkpoint checks.

## Answer identity and teacher identity

An exact-match verifier can accept the same `A` from teacher revision
`r1` or `r2`. Its job is to compare the response and reference under the
declared checker. To reproduce the dataset selection, also retain which
teacher record and emission supplied each response.

The [lineage profile](../specs/teacher-lineage-v1.md) checks two levels of
identity. The registry hash identifies the selected document and each
canonical teacher hash identifies a row within it. The emission ledger
then links the teacher row, full task, configuration digest and exact
response bytes. A stale ledger for `r1` fails when paired with the
`r2` registry, even if both registry and ledger files individually
match their supplied pins.

Consider two fully consistent sets of records for `A` over `B`.
Changing only the chosen teacher's revision preserves the tokens and
DPO loss terms. It changes the accepted JSONL line and thus the dataset
identity carried into the checkpoint. The checkpoint still refers to a
particular experiment, so a strict resume requires its original lineage.
Lab worked comparison (local Lab record `experiments/teacher_lineage/README.md`)

### Bind the task before normalizing difficulty

The bound preference profile stores a float for difficulty. At `2**53`,
the next representable float is `2**53 + 2`. Casting the integer
`2**53 + 1` rounds it to `2**53`. The two input tasks could therefore
have the same serialized difficulty and the same task digest. The
earlier verifier evidence and teacher emission hashes could all agree
with that digest.

The request builder, acceptance check and Task record helper now
require an integer difficulty to survive float conversion exactly.
Both `2**53` and `2**53 + 2` remain usable. For raw JSON, the consumer
also checks nonzero literals that would decode to zero before comparing
the pending request. These cases show how two consistent hashes can
still bind the wrong input if information disappears before hashing.
Producer and lineage regression (local Lab record `docs/results/2026/11-21/bound-task-numeric-identity.md`)

## Verifying again keeps the same comparison

Suppose event `e1` emitted `"4"` and event `e2` emitted `"5"`.
An exact-match request verifies `e1`. A later request with a new ID can
verify the same emission again. Both requests have valid and distinct
evidence. They still support just one comparison between those emissions.

If a batch averages gradients from two comparisons, each has weight one
half. Appending a copy of the first comparison gives it two thirds of
the weight. Reversing the same two emission IDs can also present both
directions of a preference for the same observations. The lineage batch
allows each unordered pair of event IDs once. It can still compare
`e1` with a different rejected emission, such as `e3`.
[Lineage contract](../specs/teacher-lineage-v1.md) · Verifier and trainer handoff (local Lab record `docs/results/2026/11-20/lineage-emission-comparisons.md`)

## Replay the selection before using the export

A file digest tells a reader which bytes it received. To check the
relationship to the evidence, rebuild what the selected inputs would
produce. For example, imagine a verifier accepts `A` under request
`r1`. A fresh request `r2` can independently accept `A` from the same
emission. Both exports tokenize to the same `A` over `B` pair. The request
and evidence digests differ, so the export from `r2` does not reproduce
the selected `r1` export.

The canonical export includes both role records and binds the accepted
verification context through its hashes. Rebuilding the ordered rows
catches a changed event hash under a freshly computed file digest. Once
the export matches, hashing each complete line carries its evidence into
the DPO dataset identity and checkpoint. Selecting a different valid
verification changes the experiment inputs, even when it changes no gradient.
Lab replay and fault controls (local Lab record `docs/results/2026/11-21/teacher-lineage-export-replay.md`)

The same reasoning applies to a bound batch without emission records.
Suppose request `r1` is checked at second 101 and accepted at second 102.
A second check at 102 can also accept the same answer under the same policy.
Its evidence digest and accepted JSONL row differ. A training protocol that
selects second 101 must check the completion time as well as the request
digest. Replaying acceptance proves that an export follows from its inputs.
Comparing the replayed context with the protocol proves that the training
run selected the intended inputs.
Worked bound-export replay (local Lab record `docs/results/2026/11-25/bound-preference-export-replay.md`)
