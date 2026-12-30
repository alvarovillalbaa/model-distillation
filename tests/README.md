# Preference-data tests

Last updated: 2026-11-21

Use a Python 3.11+ environment with the declared verification-runtime dependency
already installed. From this checkout:

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v
```

If the dependency is absent, follow normal installation and Storage Guard rules;
do not import a sibling checkout in application code. A deliberately supplied
dependency source export can support source verification, but is not independent
installed-package proof.

`unit/` uses T1 pure records and the real verifier API. It checks preservation
of verified response bytes, normalization-equivalent changes that invalidate a
binding, chosen-task mismatch, missing-reference rejection, and authored demo
output. The existing root T1 suite retains eligibility, stale-result, and API
ownership checks in its original location. New module docstrings declare tiers;
unittest's `-s` selects a lane.

`regression/` uses T1 values to require actual boolean `True` for acceptance and
both eligibility assertions. Strings such as `"false"` and numeric `1` do not
become permission/verdict assertions through Python truthiness.

Read [theory](../docs/references/theory.md) for the meaning of a preference pair.
No model, network, database, production data, teacher generation, or trainer is
involved. Tests do not authenticate a verifier, establish legal rights, assess
rejected-answer quality, demonstrate student improvement, or prove installation.

The existing `test_bound.py` separately exercises the additive full-context
JSON consumer and remains in the root suite. Its
[contract](../docs/references/bound-verification.md) defines checker policy,
freshness and batch acceptance; the ID/hash helper covered here keeps its
narrower historical binding scope. Earlier installed receipts identify their
original source snapshots, before this quality update.

The bound tests also keep a valid positive verdict and change its diagnostic
to a failure, a missing-reference reason, or a noncanonical string. The Lab
integration makes the same change to genuine verifier evidence at the end of
a lineage batch and checks that the CLI publishes no rows.
Diagnostic handoff (local Lab record `docs/results/2026/11-20/verification-diagnostic-handoffs.md`)

`test_lineage.py` covers both teacher roles, raw transport pins, model
revision and license drift, strict eligibility and time bounds, and
the all-or-nothing JSONL command. It retains a control showing what
the earlier verifier contract can accept when the answer bytes stay fixed.
Fresh-request and reversed-role controls cover repeated emission comparisons.
A valid control shares one emission across comparisons with distinct partners.

The legacy and bound builders reject byte-identical responses from two
permitted teachers. Normalization-equivalent but byte-distinct text
exercises the raw comparison. The lineage test uses distinct pinned
emissions with identical text. Lab exercises the batch CLI with a late
invalid row and real verifier evidence.
Mixed-batch replay (local Lab record `docs/results/2026/11-20/preference-pair-distinctness.md`)

The contrast policy tests cover `strip`, Unicode edge whitespace,
`identity`, and trusted-configuration binding. A late matching rejected
answer blocks the entire batch. Lab follows genuine verifier evidence
through both policy choices and compares DPO checkpoint replay for valid
pairs. Contrast policy verification (local Lab record `docs/results/2026/11-21/exact-match-contrast.md`)
