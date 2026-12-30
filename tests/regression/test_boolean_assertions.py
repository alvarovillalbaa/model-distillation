"""T1: text/numbers must not be interpreted as boolean policy assertions."""
from dataclasses import replace
import unittest

from model_distillation import Task, TeacherResponse, build_preference_pair
from verification_runtime import verify_exact_match


class BooleanAssertionTests(unittest.TestCase):
    def setUp(self):
        self.task = Task("case", "math", "2+2?", 0.1, "4")
        self.chosen = TeacherResponse("case", "a", "4", "MIT", True)
        self.rejected = TeacherResponse("case", "b", "5", "MIT", True)
        self.result = verify_exact_match(subject_id="case", candidate="4", reference="4")

    def test_both_eligibility_flags_require_boolean_true(self):
        for value in ("false", "true", 1, 0, None, [], [True], {}):
            for field in ("chosen", "rejected"):
                chosen = replace(self.chosen, allowed_for_distillation=value) if field == "chosen" else self.chosen
                rejected = replace(self.rejected, allowed_for_distillation=value) if field == "rejected" else self.rejected
                with self.subTest(field=field, value=value), self.assertRaisesRegex(ValueError, "eligible"):
                    build_preference_pair(self.task, chosen, rejected, self.result)

    def test_verdict_requires_boolean_true(self):
        for value in ("false", "true", 1, 0, None, [], [True], {}):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "must be accepted"):
                build_preference_pair(self.task, self.chosen, self.rejected,
                                      replace(self.result, accepted=value))


if __name__ == "__main__":
    unittest.main()
