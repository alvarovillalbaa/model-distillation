"""Context, freshness, policy and atomic dataset boundaries for JSON evidence."""

from copy import deepcopy
from dataclasses import asdict, replace
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from model_distillation import Task, TeacherResponse
from model_distillation.bound import (
    BoundPolicy, accept_batch, build_bound_preference_pair, canonical_json,
    create_verification_request, policy_from_record, read_json, verify_bound_export,
)


def wire_hash(value):
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"),
                         ensure_ascii=False, allow_nan=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def fixture_evidence(request, **updates):
    """Authored unsigned fixture, not evidence of a verifier execution."""
    result = {
        "schema": "verification-evidence/v1", "request_id": request["request_id"],
        "request_sha256": wire_hash(request), "task_sha256": wire_hash(request["task"]),
        "candidate_sha256": hashlib.sha256(request["candidate"].encode("utf-8")).hexdigest(),
        "reference_sha256": (None if request["reference"] is None else
                             hashlib.sha256(request["reference"].encode("utf-8")).hexdigest()),
        "checker": request["checker"], "configuration_sha256": wire_hash(request["configuration"]),
        "completed_at": 1040, "accepted": True, "reason": "matched expected answer",
    }
    return {**result, **updates}


class BoundTests(unittest.TestCase):
    def setUp(self):
        self.task = Task("math-é", "math", "¿Cuánto es 2+2?", 1, "4")
        self.chosen = TeacherResponse("math-é", "teacher-a", " 4\n", "MIT", True)
        self.rejected = TeacherResponse("math-é", "teacher-b", "5", "MIT", True)
        self.policy = BoundPolicy(max_age_seconds=20, max_request_lifetime_seconds=100)
        self.request = create_verification_request(
            self.task, self.chosen, request_id="request-é", issued_at=1000, expires_at=1100,
            normalization="strip",
        )
        self.evidence = fixture_evidence(self.request)

    def build(self, **changes):
        args = {"task": self.task, "chosen": self.chosen, "rejected": self.rejected,
                "request": self.request, "evidence": self.evidence,
                "policy": self.policy, "now": 1050}
        return build_bound_preference_pair(**{**args, **changes})

    def example(self):
        return {"task": asdict(self.task), "chosen": asdict(self.chosen),
                "rejected": asdict(self.rejected), "request": deepcopy(self.request),
                "evidence": deepcopy(self.evidence)}

    def test_decimal_policy_replays_verdict_diagnostic_and_requires_a_numeric_contrast(self):
        from model_distillation.bound import create_decimal_verification_request

        task = replace(self.task, expected_answer="100")
        chosen = replace(self.chosen, response="100.1")
        rejected = replace(self.rejected, response="100.10000000000000001")
        record = {"schema": "decimal-tolerance-contrast-policy/v1", "expected_checker": "decimal_tolerance/v1",
                  "absolute": "0.05", "relative": "0.001", "max_age_seconds": 20,
                  "max_request_lifetime_seconds": 100}
        policy = policy_from_record(record)
        request = create_decimal_verification_request(
            task, chosen, request_id="decimal-boundary", issued_at=1000, expires_at=1100,
            absolute=policy.absolute, relative=policy.relative,
        )
        evidence = fixture_evidence(request, reason="within_tolerance")
        args = dict(task=task, chosen=chosen, rejected=rejected, request=request, evidence=evidence, policy=policy)
        pair = self.build(**args)
        self.assertEqual((pair["chosen"], pair["rejected"]), ("100.1", "100.10000000000000001"))
        self.assertEqual(pair["configuration_sha256"], wire_hash(request["configuration"]))
        self.assertEqual(pair["checker"], "decimal_tolerance/v1")

        for answer, message in (("100.100", "inside the trusted decimal tolerance"),
                                ("99.90", "inside the trusted decimal tolerance"),
                                (" 101", "valid decimal"),
                                ("NaN", "valid decimal")):
            with self.subTest(answer=answer), self.assertRaisesRegex(ValueError, message):
                self.build(**{**args, "rejected": replace(rejected, response=answer)})

        for changes, message in (
            ({"evidence": {**evidence, "reason": "matched expected answer"}}, "diagnostic"),
            ({"evidence": {**evidence, "completed_at": 1029}}, "stale"),
            ({"rejected": replace(rejected, allowed_for_distillation=False)}, "eligible"),
            ({"policy": self.policy}, "trusted configuration"),
        ):
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, message):
                self.build(**{**args, **changes})

        widened = {**request, "configuration": {"absolute": "0.05", "relative": "0.01"}}
        with self.assertRaisesRegex(ValueError, "trusted configuration"):
            self.build(**{**args, "request": widened,
                          "evidence": fixture_evidence(widened, reason="within_tolerance")})
        outside = {**request, "candidate": "100.11"}
        with self.assertRaisesRegex(ValueError, "verdict differs"):
            self.build(**{**args, "chosen": replace(chosen, response=outside["candidate"]), "request": outside,
                          "evidence": fixture_evidence(outside, reason="within_tolerance")})

    def test_accepted_pair_preserves_exact_context_lineage(self):
        pair = self.build()
        self.assertEqual(pair["schema"], "bound-preference/v1")
        self.assertEqual(pair["chosen"], " 4\n")
        self.assertEqual(pair["request_sha256"], wire_hash(self.request))
        self.assertEqual(pair["evidence_sha256"], wire_hash(self.evidence))
        self.assertEqual(pair["task_sha256"], wire_hash(self.request["task"]))
        self.assertEqual((pair["verified_at"], pair["accepted_at"]), (1040, 1050))
        self.assertIs(type(self.request["task"]["difficulty"]), float)

    def test_pair_requires_distinct_raw_responses_independently_of_checker_normalization(self):
        repeated = replace(self.rejected, response=self.chosen.response)
        with self.assertRaisesRegex(ValueError, "distinct response bytes"):
            self.build(rejected=repeated)
        raw_variant = replace(self.rejected, response="4")
        pair = self.build(rejected=raw_variant)
        self.assertEqual((pair["chosen"], pair["rejected"]), (" 4\n", "4"))

    def test_exact_match_contrast_uses_the_trusted_normalization_for_both_answers(self):
        from model_distillation.bound import ExactMatchContrastPolicy

        policy = ExactMatchContrastPolicy(**asdict(self.policy))
        self.assertEqual(self.build(policy=policy), self.build())
        for text in ("4", "\u00a04\t"):
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, "Rejected response matches"):
                self.build(policy=policy, rejected=replace(self.rejected, response=text))

        chosen = replace(self.chosen, response="4")
        request = create_verification_request(chosen=chosen, task=self.task, request_id="identity",
                                              issued_at=1000, expires_at=1100, normalization="identity")
        policy = replace(policy, normalization="identity")
        pair = self.build(chosen=chosen, rejected=replace(self.rejected, response=" 4\n"),
                          request=request, evidence=fixture_evidence(request), policy=policy)
        self.assertEqual((pair["chosen"], pair["rejected"]), ("4", " 4\n"))
        with self.assertRaisesRegex(ValueError, "trusted configuration"):
            self.build(policy=policy)

    def test_canonical_unicode_and_numeric_representation_are_explicit(self):
        self.assertEqual(canonical_json({"é": [1.0, True, None]}), '{"é":[1.0,true,null]}')
        self.assertNotEqual(wire_hash({"x": 1}), wire_hash({"x": 1.0}))
        changed = deepcopy(self.request)
        changed["task"]["difficulty"] = 1
        with self.assertRaises(ValueError):
            self.build(request=changed, evidence=fixture_evidence(changed))

    def test_task_difficulty_can_only_normalize_an_exactly_representable_integer(self):
        from model_distillation import task_from_record

        base = 2**53
        for difficulty in (base, base + 2):
            task = replace(self.task, difficulty=difficulty)
            record = asdict(task)
            self.assertEqual(task_from_record(record).difficulty, difficulty)
            request = create_verification_request(task, self.chosen, request_id="exact-integer",
                                                  issued_at=1000, expires_at=1100, normalization="strip")
            self.assertEqual(request["task"]["difficulty"], difficulty)
            self.assertIs(type(request["task"]["difficulty"]), float)
            self.assertEqual(self.build(task=task, request=request, evidence=fixture_evidence(request))["task_sha256"],
                             wire_hash(request["task"]))
        lossy = replace(self.task, difficulty=base + 1)
        with self.assertRaisesRegex(ValueError, "difficulty integer cannot be represented exactly"):
            task_from_record(asdict(lossy))
        with self.assertRaisesRegex(ValueError, "difficulty integer cannot be represented exactly"):
            create_verification_request(lossy, self.chosen, request_id="lossy-integer",
                                        issued_at=1000, expires_at=1100, normalization="strip")

    def test_wire_reader_rejects_nonzero_float_literals_that_lose_their_value(self):
        for literal in ("2e-324", "-1E-400"):
            with self.subTest(literal=literal), self.assertRaisesRegex(ValueError, "JSON number underflows to zero"):
                read_json('{"difficulty":' + literal + "}")
        for literal, expected in (("0E+400", 0.0), ("3e-324", 5e-324)):
            with self.subTest(literal=literal):
                self.assertEqual(read_json('{"difficulty":' + literal + "}"), {"difficulty": expected})

    def test_same_id_changed_task_fields_fail_even_with_consistent_new_proof(self):
        for field, value in (("prompt", "Different question"), ("domain", "other"),
                             ("difficulty", 2.0), ("expected_answer", " 4")):
            changed = deepcopy(self.request)
            changed["task"][field] = value
            if field == "expected_answer":
                changed["reference"] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.build(request=changed, evidence=fixture_evidence(changed))

    def test_current_task_and_raw_response_changes_reject_old_proof(self):
        variants = (
            {"task": replace(self.task, prompt="4? different task")},
            {"task": replace(self.task, domain="changed")},
            {"task": replace(self.task, difficulty=2.0)},
            {"task": replace(self.task, expected_answer=" 4")},
            {"chosen": replace(self.chosen, response="4")},
        )
        for changes in variants:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.build(**changes)

    def test_nonce_checker_and_configuration_changes_reject_old_proof(self):
        for field, value in (("request_id", "other-nonce"), ("checker", "exact_match/v1"),
                             ("configuration", {"normalization": "identity"})):
            changed = deepcopy(self.request)
            changed[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.build(request=changed)
        with self.assertRaises(ValueError):
            self.build(evidence={**self.evidence, "checker": "exact_match/v1"})

    def test_configuration_must_match_separate_trusted_policy(self):
        with self.assertRaises(ValueError):
            self.build(policy=replace(self.policy, normalization="identity"))
        chosen = replace(self.chosen, response="4")
        request = create_verification_request(self.task, chosen, request_id="identity-case", issued_at=1000,
                                              expires_at=1100, normalization="identity")
        pair = self.build(chosen=chosen, request=request, evidence=fixture_evidence(request),
                          policy=replace(self.policy, normalization="identity"))
        self.assertEqual(pair["configuration_sha256"], wire_hash({"normalization": "identity"}))

    def test_every_hash_is_recomputed_and_digest_syntax_is_strict(self):
        fields = ("request_sha256", "task_sha256", "candidate_sha256", "reference_sha256", "configuration_sha256")
        for field in fields:
            for value in ("0" * 64, "F" * 64, "not-a-digest", 1, None):
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    self.build(evidence={**self.evidence, field: value})

    def test_only_strict_true_evidence_can_be_accepted(self):
        for value in (False, 1, "true", None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.build(evidence={**self.evidence, "accepted": value})

    def test_acceptance_requires_the_chosen_answer_to_match_under_the_trusted_rule(self):
        cases = (("strip", " 5\n", False), ("strip", "\ufeff4", False), ("strip", "\u00854\u001c", True),
                 ("identity", " 4\n", False), ("identity", "4", True))
        for normalization, response, matches in cases:
            with self.subTest(normalization=normalization, response=response):
                chosen = replace(self.chosen, response=response)
                rejected = replace(self.rejected, response="different")
                request = create_verification_request(self.task, chosen, request_id="verdict-replay",
                                                      issued_at=1000, expires_at=1100, normalization=normalization)
                inputs = {"chosen": chosen, "rejected": rejected, "request": request,
                          "evidence": fixture_evidence(request), "policy": replace(self.policy, normalization=normalization)}
                if matches:
                    self.assertEqual(self.build(**inputs)["chosen"], response)
                else:
                    with self.assertRaisesRegex(ValueError, "verdict differs from the exact-match rule"):
                        self.build(**inputs)

    def test_accepted_diagnostic_must_match_the_registered_checker(self):
        self.assertEqual(self.build()["evidence_sha256"], wire_hash(self.evidence))
        for reason in ("did not match expected answer", "task has no expected answer", "", "matched expected answer "):
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, "diagnostic differs"):
                self.build(evidence={**self.evidence, "reason": reason})

    def test_legacy_and_unknown_schema_or_extra_fields_are_rejected(self):
        with self.assertRaises(ValueError):
            self.build(evidence={"accepted": True})
        for name in ("request", "evidence"):
            original = getattr(self, name)
            for changed in ({**original, "extra": "field"}, {**original, "schema": "unknown/v1"}):
                with self.subTest(name=name), self.assertRaises(ValueError):
                    self.build(**{name: changed})

    def test_missing_reference_rejects_even_an_accepted_assertion(self):
        task = replace(self.task, expected_answer=None)
        request = create_verification_request(task, self.chosen, request_id="no-reference", issued_at=1000,
                                              expires_at=1100, normalization="strip")
        with self.assertRaises(ValueError):
            self.build(task=task, request=request, evidence=fixture_evidence(request))

    def test_teacher_eligibility_and_task_ids_remain_independent_gates(self):
        for name in ("chosen", "rejected"):
            response = getattr(self, name)
            for changed in (replace(response, allowed_for_distillation=False),
                            replace(response, allowed_for_distillation=1), replace(response, task_id="other")):
                with self.subTest(name=name, response=changed), self.assertRaises(ValueError):
                    self.build(**{name: changed})

    def test_freshness_future_expiry_and_lifetime_are_enforced(self):
        cases = (
            {"now": 1101}, {"now": 999}, {"evidence": {**self.evidence, "completed_at": 999}},
            {"evidence": {**self.evidence, "completed_at": 1051}},
            {"evidence": {**self.evidence, "completed_at": 1029}},
            {"policy": replace(self.policy, max_request_lifetime_seconds=99)},
        )
        for changes in cases:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.build(**changes)
        for instant in (1000, 1100):
            self.assertEqual(self.build(now=instant, evidence={**self.evidence, "completed_at": instant})["accepted_at"], instant)

    def test_timestamp_coercions_and_bad_policy_fields_are_rejected(self):
        for value in (True, 1000.0, "1000", -1):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.build(now=value)
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.build(evidence={**self.evidence, "completed_at": value})
            for field in ("issued_at", "expires_at"):
                changed = deepcopy(self.request)
                changed[field] = value
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    self.build(request=changed)
        for changes in ({"max_age_seconds": True}, {"max_age_seconds": -1},
                        {"max_request_lifetime_seconds": 0}, {"expected_checker": "other/v1"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                BoundPolicy(**changes)

    def test_invalid_task_types_and_unencodable_strings_fail(self):
        for changes in ({"difficulty": True}, {"difficulty": float("nan")},
                        {"difficulty": float("inf")}, {"prompt": 4}, {"domain": "\ud800"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.build(task=replace(self.task, **changes))

    def test_native_json_guards_and_depth_boundary(self):
        class CustomString(str):
            pass
        for value in ({"x": (1,)}, {1: "bad-key"}, {"x": float("nan")}, {"x": CustomString("x")}):
            with self.subTest(value=repr(value)), self.assertRaises(ValueError):
                canonical_json(value)
        cycle = []
        cycle.append(cycle)
        with self.assertRaises(ValueError):
            canonical_json(cycle)
        value = "leaf"
        for _ in range(64):
            value = [value]
        canonical_json(value)
        with self.assertRaises(ValueError):
            canonical_json([value])

    def test_strict_json_transport_rejects_duplicates_nonfinite_and_surrogates(self):
        for text in ('{"x":1,"x":2}', '{"x":{"a":1,"a":2}}', '{"x":NaN}',
                     '{"x":1e999}', '"\\ud800"'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                read_json(text)

    def test_request_id_and_request_size_limits(self):
        for request_id in (" ", "é" * 129, 4):
            with self.subTest(request_id=request_id), self.assertRaises(ValueError):
                create_verification_request(self.task, self.chosen, request_id=request_id,
                                            issued_at=1000, expires_at=1100, normalization="strip")
        with self.assertRaises(ValueError):
            create_verification_request(replace(self.task, prompt="x" * 65536), self.chosen,
                                        request_id="big", issued_at=1000, expires_at=1100, normalization="strip")

    def test_batch_rejects_duplicate_requests_and_validates_every_example(self):
        example = self.example()
        saved = deepcopy(example)
        self.assertEqual(len(accept_batch([example], policy=self.policy, now=1050)), 1)
        self.assertEqual(example, saved)
        with self.assertRaises(ValueError):
            accept_batch([example, deepcopy(example)], policy=self.policy, now=1050)
        changed = self.example()
        changed["evidence"]["accepted"] = False
        with self.assertRaises(ValueError):
            accept_batch([example, changed], policy=self.policy, now=1050)
        with self.assertRaises(ValueError):
            accept_batch([example] * 129, policy=self.policy, now=1050)
        # This API intentionally does not claim a durable replay registry.
        self.assertEqual(accept_batch([example], policy=self.policy, now=1050),
                         accept_batch([example], policy=self.policy, now=1050))

    def test_batch_and_policy_schemas_cannot_smuggle_a_policy(self):
        changed = self.example()
        changed["policy"] = {"accepted": True}
        with self.assertRaises(ValueError):
            accept_batch([changed], policy=self.policy, now=1050)
        record = {"schema": "bound-verification-policy/v1", "expected_checker": "exact_match/v2",
                  "normalization": "strip", "max_age_seconds": 20, "max_request_lifetime_seconds": 100}
        self.assertEqual(policy_from_record(record), self.policy)
        with self.assertRaises(ValueError):
            policy_from_record({**record, "untrusted_extra": True})

    def cli(self, directory, batch, *, output=None, policy=None):
        source = directory / "batch.json"
        source.write_text(json.dumps(batch, ensure_ascii=False), encoding="utf-8")
        policy_file = directory / "policy.json"
        policy_file.write_text(json.dumps(policy or {"schema": "bound-verification-policy/v1",
            "expected_checker": "exact_match/v2", "normalization": "strip",
            "max_age_seconds": 20, "max_request_lifetime_seconds": 100}), encoding="utf-8")
        return subprocess.run([sys.executable, "-B", "-m", "model_distillation.bound", "--input", str(source),
                               "--policy", str(policy_file), "--output", str(output or directory / "pairs.jsonl"),
                               "--now", "1050"], capture_output=True, text=True, check=False)

    def test_replay_requires_the_exact_ordered_export_from_valid_evidence(self):
        first, second = self.example(), self.example()
        second["request"]["request_id"] = "request-2"
        second["evidence"] = fixture_evidence(second["request"])
        batch = {"schema": "bound-preference-batch/v1", "examples": [first, second]}
        options = {"policy": self.policy, "now": 1050}
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            execution = self.cli(root, batch)
            self.assertEqual(execution.returncode, 0, execution.stderr)
            raw = (root / "pairs.jsonl").read_bytes()
        pairs = verify_bound_export(raw, batch["examples"], **options)
        self.assertEqual(pairs, accept_batch(batch["examples"], **options))
        line_one, line_two = raw.splitlines(keepends=True)
        self.assertIn("math-é".encode(), line_one)
        for changed in (raw[:-1], raw + b"\n", line_two + line_one, raw.replace(b'":', b'": ', 1),
                        raw.replace(pairs[0]["evidence_sha256"].encode(), b"0" * 64)):
            with self.subTest(changed=changed[:80]), self.assertRaisesRegex(ValueError, "accepted export differs"):
                verify_bound_export(changed, batch["examples"], **options)
        with self.assertRaisesRegex(ValueError, "nonempty"):
            verify_bound_export(b"", batch["examples"], **options)
        with self.assertRaisesRegex(ValueError, "outside the pending request window"):
            verify_bound_export(raw, batch["examples"], policy=self.policy, now=1101)

    def test_cli_writes_bound_jsonl_and_refuses_overwrite_without_temp_residue(self):
        batch = {"schema": "bound-preference-batch/v1", "examples": [self.example()]}
        with tempfile.TemporaryDirectory(prefix="bound-consumer-test-") as temporary:
            directory = Path(temporary)
            first = self.cli(directory, batch)
            self.assertEqual(first.returncode, 0, first.stderr)
            output = directory / "pairs.jsonl"
            saved = output.read_bytes()
            self.assertEqual(json.loads(saved)["schema"], "bound-preference/v1")
            second = self.cli(directory, batch)
            self.assertEqual(second.returncode, 2)
            self.assertEqual(output.read_bytes(), saved)
            self.assertFalse(list(directory.glob(".bound-preference-*.tmp")))

    def test_cli_is_all_or_nothing_and_rejects_policy_inside_untrusted_input(self):
        changed = self.example()
        changed["evidence"]["accepted"] = False
        with tempfile.TemporaryDirectory(prefix="bound-consumer-test-") as temporary:
            directory = Path(temporary)
            for batch in ({"schema": "bound-preference-batch/v1", "examples": [self.example(), changed]},
                          {"schema": "bound-preference-batch/v1", "examples": [self.example()], "policy": {}}):
                result = self.cli(directory, batch)
                self.assertEqual(result.returncode, 2)
                self.assertFalse((directory / "pairs.jsonl").exists())
                self.assertFalse(list(directory.glob(".bound-preference-*.tmp")))

    def test_contrast_policy_cli_rejects_a_matching_negative_in_a_mixed_batch(self):
        policy = {"schema": "exact-match-contrast-policy/v1", **asdict(self.policy)}
        clean, changed = self.example(), self.example()
        changed["request"]["request_id"] = "other-request"
        changed["evidence"] = fixture_evidence(changed["request"])
        changed["rejected"]["response"] = "4"
        batch = {"schema": "bound-preference-batch/v1", "examples": [clean, changed]}
        with tempfile.TemporaryDirectory(prefix="bound-contrast-test-") as temporary:
            directory = Path(temporary)
            output = directory / "pairs.jsonl"
            result = self.cli(directory, batch, policy=policy)
            self.assertEqual((result.returncode, result.stdout), (2, ""), result.stderr)
            self.assertIn("Rejected response matches", result.stderr)
            self.assertFalse(output.exists())
            self.assertFalse(list(directory.glob(".bound-preference-*.tmp")))
            changed["rejected"]["response"] = "6"
            result = self.cli(directory, batch, policy=policy)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual([json.loads(row)["rejected"] for row in output.read_bytes().splitlines()], ["5", "6"])


if __name__ == "__main__":
    unittest.main()
