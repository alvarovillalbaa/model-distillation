"""T1: the demo returns an explicitly authored preference fixture."""
from contextlib import redirect_stdout
import io
import json
import unittest

from model_distillation.cli import main


class CliFixtureTests(unittest.TestCase):
    def test_demo_labels_authored_fixture_and_preserves_pair(self):
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            self.assertEqual(main(["demo"]), 0)
        payload = json.loads(stdout.getvalue())
        self.assertEqual(payload["source"], "authored_fixture")
        self.assertEqual(payload["pair"], {"task_id": "math-1", "chosen": "4", "rejected": "5",
                                           "source": "fixture-a_over_fixture-b"})


if __name__ == "__main__":
    unittest.main()
