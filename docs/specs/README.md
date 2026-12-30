# model-distillation specification

Last updated: 2026-11-16

Status: implemented. The README describes the implemented primitive scope; the inherited blueprint includes future work.

## Responsibility

Task/response records, teacher eligibility, verification-result binding and
preference-pair construction. Objective verification execution is owned by
verification-runtime; Open Evals keeps general evaluation composition/scoring.

## First next work

- [x] Add a local [teacher registry and response lineage profile](teacher-lineage-v1.md).
- [x] Accept [bound decimal verification and numeric contrast](../references/bound-verification.md#require-a-decimal-tolerance-contrast).
- [ ] Establish trusted capture of teacher emissions for real provider generation.
- [ ] Integrate further verifiers through explicit result identities.
- [ ] Keep model training and Open Evals integration optional.

The 0.2 interface consumes verification-runtime results directly. Correctness
does not grant teacher-output rights, and a stale result for changed candidate
or reference bytes is rejected before constructing a pair.

The additive [bound verification candidate](../references/bound-verification.md)
defines strict JSON request/evidence acceptance against full current Task fields,
raw response/reference bytes, expected checker/configuration, trusted freshness
limits and teacher eligibility. It rejects duplicate requests within a batch and
publishes JSONL atomically only after all examples validate. Both builders
require distinct original response bytes. The decimal policy additionally
requires a runtime with the shared decimal comparison module. Signed execution
and durable cross-batch replay protection require separate infrastructure.
The original exact-match candidate has separate fresh-install acceptance as
recorded below.

## Interfaces and composition

Use the public package API or CLI documented in the README. There is no import from Lab and no required evaluation service.

[Inherited blueprint](blueprint.md) preserves the relevant original design sections. Provider claims, dates, estimates, and unimplemented features there are historical requirements, not new measurements.

[Inherited backlog](backlog.md) records the original planning status; use the implementation status above for the current boundary.

## Acceptance

Source checks are available with an explicit source root. The exact local
candidate also passed offline wheel/fresh-install acceptance under the approved
task-scoped storage exception: 25 installed consumer tests plus native/CLI
checks, using only its declared old three-module runtime. An actual JSON handoff
from the separately installed five-module producer succeeded. The canonical
Lab report (local Lab record `docs/results/2026/11-16/rl-installed-acceptance.md`)
and receipt (local Lab record `docs/results/2026/11-16/rl-installed-acceptance-v1.json`)
record five staged wheels, four fresh environments and 122 installed tests in
total. No normal Git-URL dependency resolution, publication or composition-pin
update is established; consumer policy and unsigned-evidence limits remain.
