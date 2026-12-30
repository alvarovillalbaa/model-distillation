# model-distillation

<!-- project-family:start -->
> **Project family:** [AI Research Lab](https://github.com/alvarovillalbaa#ai-research-lab) · **Area:** Distillation
<!-- project-family:end -->

Last updated: 2026-12-30

Construct verifier-gated preference data from explicitly permitted teacher responses.

**Status: implemented.** Version 0.2 is a Python 3.11+ library and CLI with an
explicit pinned verification-runtime dependency. The
[0.1 installed receipt](docs/results/2026/11-10/installed-package.json) is
historical; acceptance for this extraction is recorded separately in Lab.

[2027 implementation plan and acceptance tests](docs/roadmap/2027.md)

An additive local source candidate now provides strict, full-context JSON
verification acceptance through model_distillation.bound. It binds task
definition, candidate/reference, request, checker/configuration and a trusted
freshness policy before creating preference data. Its batch CLI validates all
examples before publishing a new JSONL file. Read the
[bound verification contract](docs/references/bound-verification.md) for its
wire schema, separate caller-trusted policy and unsigned-evidence limits.
The original local candidate passed an offline wheel build, fresh isolated
native/console checks and 25 installed tests. The canonical
Lab acceptance report (local Lab record `docs/results/2026/11-16/rl-installed-acceptance.md`)
and receipt (local Lab record `docs/results/2026/11-16/rl-installed-acceptance-v1.json`)
record five wheels, four fresh environments and 122 installed tests in total.
The consumer retains only its declared old three-module runtime while accepting
JSON evidence from the separately installed five-module producer. Wheels were
explicitly staged with --no-deps under the approved storage exception. This
does not establish normal Git-URL dependency resolution, publication or a
composition-pin update.

The original bound consumer's additions are retained as a source patch against
the Model Distillation base in the study lock. Lab verifies the resulting
package bytes before replaying the original producer and consumer handoff.
[Retained consumer source patch](docs/provenance/verification-binding-v1.patch)

Use the [teacher lineage profile](docs/specs/teacher-lineage-v1.md) when an
accepted pair must retain teacher revisions and emission identities for
both responses. It adds an independently pinned registry and emission ledger
to the existing full-context verification checks.
Use the [exact-match contrast policy](docs/references/bound-verification.md#require-an-exact-match-contrast)
for datasets that require the rejected answer to fail the same comparison
as the verified chosen answer. The
[decimal tolerance contrast policy](docs/references/bound-verification.md#require-a-decimal-tolerance-contrast)
does the same for valid scalar decimals and requires a Verification Runtime
build with the shared decimal checker.

## Independent use

From this repository:

```sh
python3 -m pip install .
python3 -m model_distillation.cli demo
python3 examples/quickstart.py
```

No sibling checkout, GPU, account, database, or network service is needed for these examples.

## Ownership

Read [preference data and verification binding](docs/references/theory.md) for
the relationship between a verified answer and a training preference.
[Tests](tests/README.md) cover this boundary using the real verifier library.
The pair builders require distinct response bytes. The full-context
CLI validates this for every row before publishing a batch.
Current mixed-batch and installed checks (local Lab record `docs/results/2026/11-20/preference-pair-distinctness.md`)

Task/response records, teacher eligibility, verification-result binding and
preference-pair construction. Objective answer checking belongs to
[verification-runtime](https://github.com/alvarovillalbaa/verification-runtime).
Import its `VerificationResult` and `verify_exact_match` directly; version 0.2
removes those old model-distillation exports.

Outside this component: Teacher inference, a training engine, a general evaluation platform, or legal license approval.

## Compose

Use independently, or register a pinned version in [Lab](https://github.com/alvarovillalbaa/lab). A dependency on Lab is never required. Libraries connect through declared dependencies or explicit artifact/job interfaces.

[Specification and next work](docs/specs/README.md) · [Extraction provenance](docs/provenance/lab-provenance.json)

MIT applies to the code and authored documentation in this repository. External datasets, model weights, provider services, and third-party projects retain their own terms.

The demo uses authored fixture responses and makes no model call.
`allowed_for_distillation` is a caller assertion; it does not establish legal
rights. It and the accepted verdict must be actual boolean `True`, without
coercing strings or numbers. Pair construction requires eligible responses and a result bound to
the task ID, original chosen-response bytes and expected-reference bytes.
It does not independently authenticate the verifier or establish its correctness.
This describes the historical helper. New full-context dataset entry must use
the bound API/CLI explicitly; legacy results cannot enter that path.

[References](REFERENCES.md) · [Sources](SOURCES.md) · [Evidence limits](GAPS.md)
