"""T1: pure pair construction over real verifier values and original bytes."""
from dataclasses import replace
import unittest

from model_distillation import Task, TeacherResponse, build_preference_pair
from verification_runtime import verify_exact_match


class VerificationBindingTests(unittest.TestCase):
    def setUp(self):
        self.task = Task("case", "math", "2+2?", 0.1, "4")
        self.chosen = TeacherResponse("case", "fixture-a", " 4\n", "MIT", True)
        self.rejected = TeacherResponse("case", "fixture-b", "5", "MIT", True)
        self.result = verify_exact_match(subject_id="case", candidate=self.chosen.response, reference="4")

    def test_pair_preserves_the_verified_original_response_bytes(self):
        pair = build_preference_pair(self.task, self.chosen, self.rejected, self.result)
        self.assertEqual((pair.task_id, pair.chosen, pair.rejected, pair.source),
                         ("case", " 4\n", "5", "fixture-a_over_fixture-b"))

    def test_normalization_equivalent_candidate_cannot_reuse_raw_binding(self):
        with self.assertRaisesRegex(ValueError, "verification must belong"):
            build_preference_pair(self.task, replace(self.chosen, response="4"), self.rejected, self.result)

    def test_normalization_equivalent_reference_cannot_reuse_raw_binding(self):
        with self.assertRaisesRegex(ValueError, "verification must belong"):
            build_preference_pair(replace(self.task, expected_answer=" 4 "), self.chosen,
                                  self.rejected, self.result)

    def test_chosen_response_must_belong_to_the_same_task(self):
        with self.assertRaisesRegex(ValueError, "responses must belong"):
            build_preference_pair(self.task, replace(self.chosen, task_id="other"),
                                  self.rejected, self.result)

    def test_missing_reference_does_not_supply_an_accepted_result(self):
        task = replace(self.task, expected_answer=None)
        result = verify_exact_match(subject_id=task.task_id, candidate=self.chosen.response, reference=None)
        with self.assertRaisesRegex(ValueError, "accepted_result must be accepted"):
            build_preference_pair(task, self.chosen, self.rejected, result)


if __name__ == "__main__":
    unittest.main()
