"""T1/T2 strict pinned teacher lineage and all-or-nothing CLI acceptance."""

from copy import deepcopy
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from model_distillation import Task, TeacherResponse
from model_distillation.bound import BoundPolicy, accept_batch, create_verification_request
from model_distillation.lineage import accept_lineage_batch, verify_lineage_export
from test_bound import fixture_evidence, wire_hash


def raw(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()


def hash_bytes(value):
    return sha256(value).hexdigest()


class LineageTests(unittest.TestCase):
    def setUp(self):
        task = Task("math", "authored", "2 + 2?", 0.5, "4")
        chosen = TeacherResponse("math", "alpha", " 4\n", "fixture-license", True)
        rejected = TeacherResponse("math", "beta", "5é", "fixture-license", True)
        self.policy = BoundPolicy()
        request = create_verification_request(task, chosen, request_id="verify-1",
                                              issued_at=1000, expires_at=1100, normalization="strip")
        self.example = {"task": asdict(task), "chosen": asdict(chosen), "rejected": asdict(rejected),
                        "request": request, "evidence": fixture_evidence(request)}
        self.batch = [{"example": self.example, "chosen_event_id": "e1", "rejected_event_id": "e2"}]
        self.registry = {"schema": "teacher-registry/v1", "teachers": [
            {"teacher_id": teacher.teacher_id, "model": f"fixture/{teacher.teacher_id}", "revision": "r1",
             "license": teacher.license, "approved_for_distillation": True}
            for teacher in (chosen, rejected)
        ]}
        self.emissions = {"schema": "teacher-emissions/v1", "emissions": [
            {"event_id": event, "teacher_id": teacher["teacher_id"], "teacher_sha256": wire_hash(teacher),
             "task_sha256": wire_hash(request["task"]), "generation_config_sha256": wire_hash({"mode": "authored"}),
             "response_sha256": hash_bytes(response.response.encode()), "generated_at": 1000}
            for event, teacher, response in zip(("e1", "e2"), self.registry["teachers"], (chosen, rejected))
        ]}

    def args(self):
        registry, ledger = raw(self.registry), raw(self.emissions)
        return {"registry_bytes": registry, "expected_registry_sha256": hash_bytes(registry),
                "emissions_bytes": ledger, "expected_emissions_sha256": hash_bytes(ledger),
                "policy": self.policy, "now": 1050}

    def accept(self, **overrides):
        return accept_lineage_batch(self.batch, **{**self.args(), **overrides})

    def test_both_roles_bind_exact_current_bytes_and_structured_teacher_identity(self):
        pair, = self.accept()
        historical, = accept_batch([self.example], policy=self.policy, now=1050)
        self.assertEqual(pair.pop("schema"), "lineage-bound-preference/v1")
        lineage = pair.pop("teacher_lineage")
        self.assertEqual({**pair, "schema": "bound-preference/v1"}, historical)
        self.assertEqual(lineage["registry_sha256"], self.args()["expected_registry_sha256"])
        self.assertEqual(lineage["emissions_sha256"], self.args()["expected_emissions_sha256"])
        for role, emission in zip(("chosen", "rejected"), self.emissions["emissions"]):
            row = lineage[role]
            self.assertEqual((row["event_id"], row["event_sha256"]), (emission["event_id"], wire_hash(emission)))
            self.assertEqual(row["response_sha256"], hash_bytes(self.example[role]["response"].encode()))
            self.assertEqual(row["generation_config_sha256"], emission["generation_config_sha256"])

    def test_export_replay_covers_every_field_and_exact_jsonl_bytes(self):
        pairs = self.accept()
        accepted = b"".join(map(raw, pairs))
        self.assertEqual(verify_lineage_export(accepted, self.batch, **self.args()), pairs)
        changed = deepcopy(pairs[0])
        changed["teacher_lineage"]["chosen"]["event_sha256"] = "0" * 64
        for candidate in (raw(changed), accepted.rstrip(b"\n"), accepted + b"\n", accepted * 2, b" " + accepted):
            with self.subTest(candidate_size=len(candidate)), self.assertRaisesRegex(ValueError, "selected lineage batch"):
                verify_lineage_export(candidate, self.batch, **self.args())

        wrong_pin = {**self.args(), "expected_emissions_sha256": "0" * 64}
        with self.assertRaisesRegex(ValueError, "emission ledger differs"):
            verify_lineage_export(accepted, self.batch, **wrong_pin)

    def test_export_replay_binds_the_selected_clock_and_verification_request(self):
        original = b"".join(map(raw, self.accept()))
        self.example["request"]["request_id"] = "selected-alternate-verification"
        self.example["evidence"] = fixture_evidence(self.example["request"])
        pairs = self.accept()
        alternative = b"".join(map(raw, pairs))
        self.assertEqual(verify_lineage_export(alternative, self.batch, **self.args()), pairs)
        for candidate, options in ((original, self.args()), (alternative, {**self.args(), "now": 1051})):
            with self.assertRaisesRegex(ValueError, "selected lineage batch"):
                verify_lineage_export(candidate, self.batch, **options)

    def test_old_verdict_accepts_teacher_rename_but_lineage_rejects_both_roles(self):
        for role in ("chosen", "rejected"):
            original = self.example[role]["teacher_id"]
            with self.subTest(role=role):
                self.example[role]["teacher_id"] = "different"
                self.assertEqual(len(accept_batch([self.example], policy=self.policy, now=1050)), 1)
                with self.assertRaisesRegex(ValueError, "selected teacher response"):
                    self.accept()
            self.example[role]["teacher_id"] = original
        self.example["rejected"]["response"] += "!"
        self.assertEqual(len(accept_batch([self.example], policy=self.policy, now=1050)), 1)
        with self.assertRaisesRegex(ValueError, "selected teacher response"):
            self.accept()

    def test_changed_teacher_revision_or_license_requires_exact_matching_lineage(self):
        teacher = self.registry["teachers"][0]
        teacher["revision"] = "r2"
        with self.assertRaisesRegex(ValueError, "bind a teacher record"):
            self.accept()
        self.emissions["emissions"][0]["teacher_sha256"] = wire_hash(teacher)
        self.assertEqual(self.accept()[0]["teacher_lineage"]["chosen"]["revision"], "r2")
        for field, value, error in (("license", "changed", "license or eligibility"),
                                    ("approved_for_distillation", False, "license or eligibility"),
                                    ("approved_for_distillation", 1, "strict boolean")):
            original = teacher[field]
            with self.subTest(field=field):
                teacher[field] = value
                self.emissions["emissions"][0]["teacher_sha256"] = wire_hash(teacher)
                with self.assertRaisesRegex(ValueError, error):
                    self.accept()
            teacher[field] = original

    def test_trusted_raw_file_pins_cover_whitespace_config_and_inventory(self):
        args = self.args()
        for name in ("registry_bytes", "emissions_bytes"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "independent pin"):
                self.accept(**{**args, name: args[name] + b" "})
        self.emissions["emissions"][0]["generation_config_sha256"] = "a" * 64
        with self.assertRaisesRegex(ValueError, "independent pin"):
            self.accept(expected_emissions_sha256=args["expected_emissions_sha256"])
        registry = b'{"schema":"teacher-registry/v1","teachers":[],"teachers":[]}'
        with self.assertRaisesRegex(ValueError, "Duplicate JSON"):
            self.accept(registry_bytes=registry, expected_registry_sha256=hash_bytes(registry))

    def test_rejects_missing_role_duplicate_and_cross_task_events(self):
        self.batch[0]["rejected_event_id"] = "missing"
        with self.assertRaisesRegex(ValueError, "absent"):
            self.accept()
        self.batch[0]["rejected_event_id"] = "e1"
        with self.assertRaisesRegex(ValueError, "distinct emissions"):
            self.accept()
        self.batch[0]["rejected_event_id"] = "e2"
        self.emissions["emissions"].append(dict(self.emissions["emissions"][0]))
        with self.assertRaisesRegex(ValueError, "duplicate emission"):
            self.accept()
        self.emissions["emissions"].pop()
        self.emissions["emissions"][1]["task_sha256"] = "f" * 64
        with self.assertRaisesRegex(ValueError, "full task"):
            self.accept()
        self.registry["teachers"].append(dict(self.registry["teachers"][0]))
        with self.assertRaisesRegex(ValueError, "duplicate teacher"):
            self.accept()

    def test_distinct_emissions_of_identical_text_do_not_form_a_preference(self):
        example = self.batch[0]["example"]
        example["rejected"]["response"] = example["chosen"]["response"]
        self.emissions["emissions"][1]["response_sha256"] = hash_bytes(example["rejected"]["response"].encode())
        with self.assertRaisesRegex(ValueError, "distinct response bytes"):
            self.accept()

    def test_chosen_boundary_is_issuance_and_rejected_boundary_is_trusted_now(self):
        for role, index, boundary in (("chosen", 0, 1000), ("rejected", 1, 1050)):
            record = self.emissions["emissions"][index]
            record["generated_at"] = boundary
            self.assertEqual(len(self.accept()), 1)
            for value, error in ((boundary + 1, "emission time"), (True, "native nonnegative"),
                                 (-1, "native nonnegative")):
                with self.subTest(role=role, value=value), self.assertRaisesRegex(ValueError, error):
                    record["generated_at"] = value
                    self.accept()
            record["generated_at"] = 1000

    def test_previous_verifier_checks_still_gate_lineage(self):
        self.example["evidence"]["accepted"] = False
        with self.assertRaisesRegex(ValueError, "must be accepted"):
            self.accept()
        self.example["evidence"]["accepted"] = True
        self.batch.append(deepcopy(self.batch[0]))
        with self.assertRaisesRegex(ValueError, "cannot be accepted twice"):
            self.accept()

    def test_fresh_verification_does_not_create_a_second_emission_comparison(self):
        repeated = deepcopy(self.batch[0])
        request = repeated["example"]["request"]
        request["request_id"] = "verify-2"
        repeated["example"]["evidence"] = fixture_evidence(request)
        bound = accept_batch([self.example, repeated["example"]], policy=self.policy, now=1050)
        self.assertNotEqual(bound[0]["request_sha256"], bound[1]["request_sha256"])
        self.batch.append(repeated)
        with self.assertRaisesRegex(ValueError, "same two emissions"):
            self.accept()

        new_rejected = "6"
        repeated["rejected_event_id"] = "e3"
        repeated["example"]["rejected"]["response"] = new_rejected
        self.emissions["emissions"].append({
            **self.emissions["emissions"][1], "event_id": "e3", "response_sha256": hash_bytes(new_rejected.encode()),
        })
        first, second = self.accept()
        self.assertEqual(first["teacher_lineage"]["chosen"], second["teacher_lineage"]["chosen"])
        self.assertNotEqual(first["teacher_lineage"]["rejected"], second["teacher_lineage"]["rejected"])
        self.assertEqual(second["rejected"], new_rejected)

    def test_reversing_the_same_emissions_does_not_create_a_new_comparison(self):
        self.example["rejected"]["response"] = "4"
        self.emissions["emissions"][1]["response_sha256"] = hash_bytes(b"4")
        reversed_row = {"example": deepcopy(self.example), "chosen_event_id": "e2", "rejected_event_id": "e1"}
        reversed_example = reversed_row["example"]
        reversed_example["chosen"], reversed_example["rejected"] = reversed_example["rejected"], reversed_example["chosen"]
        request = create_verification_request(Task(**self.example["task"]), TeacherResponse(**reversed_example["chosen"]),
                                              request_id="verify-reversed", issued_at=1001, expires_at=1100,
                                              normalization="strip")
        reversed_example.update(request=request, evidence=fixture_evidence(request))
        original, reversed_pair = accept_batch([self.example, reversed_example], policy=self.policy, now=1050)
        self.assertEqual((original["chosen"], original["rejected"]), (reversed_pair["rejected"], reversed_pair["chosen"]))
        self.batch.append(reversed_row)
        with self.assertRaisesRegex(ValueError, "same two emissions"):
            self.accept()

    def test_cli_publishes_no_partial_output_and_never_clobbers(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            paths = {name: root / f"{name}.json" for name in ("input", "policy", "registry", "emissions", "output")}
            paths["policy"].write_bytes(raw({"schema": "bound-verification-policy/v1", **asdict(self.policy)}))
            paths["registry"].write_bytes(raw(self.registry))
            paths["emissions"].write_bytes(raw(self.emissions))
            command = [sys.executable, "-B", "-m", "model_distillation.lineage",
                       "--registry-sha256", self.args()["expected_registry_sha256"],
                       "--emissions-sha256", self.args()["expected_emissions_sha256"], "--now", "1050"]
            for name, path in paths.items():
                command.extend([f"--{name}", str(path)])

            def run(examples):
                paths["input"].write_bytes(raw({"schema": "lineage-bound-preference-batch/v1", "examples": examples}))
                return subprocess.run(command, capture_output=True, timeout=8)

            late = deepcopy(self.batch[0])
            request = late["example"]["request"]
            request["request_id"] = "another-valid-request"
            late["example"]["evidence"] = fixture_evidence(request)
            late["rejected_event_id"] = "absent"
            refused = run([*self.batch, late])
            self.assertEqual((refused.returncode, refused.stdout), (2, b""))
            self.assertIn(b"absent from the pinned ledger", refused.stderr)
            self.assertFalse(paths["output"].exists())
            self.assertFalse(list(root.glob(".bound-preference-*.tmp")))
            accepted = run(self.batch)
            self.assertEqual(accepted.returncode, 0, accepted.stderr)
            expected = raw(self.accept()[0])
            self.assertEqual(paths["output"].read_bytes(), expected)
            self.assertEqual(run(self.batch).returncode, 2)
            self.assertEqual(paths["output"].read_bytes(), expected)
