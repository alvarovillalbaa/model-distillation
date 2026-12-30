# Bound preference consumer source checks

Date: 2026-11-16. Status: verified local candidate; later offline installation
acceptance is linked below, with no published release.

The additive model_distillation.bound module consumes full-context JSON evidence
without importing a new verification-runtime API. The package version, pinned
dependency and all original Python/test files remain byte-identical. Its
[contract](../../../references/bound-verification.md) distinguishes this strict
entry path from the retained historical 0.2 helper.

## Executed source checks

With an explicit source export of verification-runtime revision
0f293f9808598a38f58f85563e1ccafd815bbd36 supplied as TASK_RUNTIME_SOURCE:

```sh
PYTHONPATH="src:$TASK_RUNTIME_SOURCE" python3 -B -m unittest discover -s tests -v
git diff --check
```

Observed on CPython 3.14.7: 25 tests passed, consisting of 21 new consumer tests
and four unchanged legacy tests. The declared old runtime supplied package
imports; no new producer module or sibling-checkout path was imported.

Checks cover full task definition changes at the same task ID, raw candidate and
reference changes, nonce/checker/configuration mismatches, every proof digest,
strict accepted/eligibility booleans, missing references, malformed native JSON,
duplicate JSON keys, Unicode/numeric representation, size/depth boundaries,
future/stale/expired evidence, request lifetime and inclusive time boundaries.
Batch probes verify duplicate-request rejection, current response eligibility,
whole-batch validation before any output, a separately trusted policy file,
exclusive output creation, preservation of existing files and temporary cleanup.

Unit evidence records are explicitly authored unsigned fixtures. These tests do
not establish producer execution or interoperability with the new producer;
that requires a separate cross-owner run over exact source exports and records.
Likewise, consistency checks do not authenticate timestamps or verifier code.

## Preserved original files

The following six pre-existing Python/test/metadata files were checked against
their pre-edit SHA-256 values:

| File | SHA-256 |
| --- | --- |
| examples/quickstart.py | 8e7620bd1fe6809b59dbe3bb454f807c601e33f86015eef483b6726d42734b46 |
| pyproject.toml | 546b5a1fab59d4537fffed66eac86c809800d7d29b23f0911b8e6d2fca264c6b |
| src/model_distillation/__init__.py | 3195eff683354fd49a1308cc535e744b98595065de5c78e72b2b3c67919353cb |
| src/model_distillation/cli.py | a643f2b63e0c9c1518768473eb7e8fbe024d90e0af3245c8facb864d973badbe |
| src/model_distillation/distillation.py | 3dddf7e6e5dc3e1bb322190e7be6c0de07ff133e2969bcd8014e75e4e3e60475 |
| tests/test_distillation.py | e65b2a5fa04070fe1dd02385968603747e0ae4db52e6b08ab78b66fd3f802e7c |

The checked consumer source SHA-256 is
6b22a9e9f29edd6c760800e8d8f5782df1e77d6d084d3ef77962fa6a8e369203;
the new test source SHA-256 is
97b3d3a49b8abdc9ee2ddcc2645be99d60274644947db39463671c7b1c96431d.
Documentation navigation and whitespace checks passed.

## Limits

These source checks made no dependency change, installation, wheel build,
migration, provider operation, publication or existing-composition update.
Storage Guard withheld build/install acceptance at that stage. A later explicit
task exception permitted offline wheel/fresh-install checks; the canonical
[Lab report](../../../../../lab/docs/results/2026/11-16/rl-installed-acceptance.md)
and [receipt](../../../../../lab/docs/results/2026/11-16/rl-installed-acceptance-v1.json)
record 25 installed consumer tests and an actual JSON handoff from a separately
installed producer. The consumer retained its declared old three-module runtime;
the producer used the new five-module runtime. Staged --no-deps local wheels do
not establish normal Git-URL resolution, publication or pin changes.
The consumer rejects request-digest replay
within one batch; it has no persistent registry and cannot establish once-only
acceptance across separate batches. An entirely fabricated, internally
consistent unsigned assertion can satisfy consistency checks. Caller policy,
trusted clock, pending-request ownership and verifier trust remain explicit
external responsibilities.
