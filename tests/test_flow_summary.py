import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from flow_summary import ordered, stats, to_markdown  # noqa: E402


def load_flow():
    with open(ROOT / "flows" / "lms_main_extract.json", encoding="utf-8") as f:
        return json.load(f)


class FlowSummaryTests(unittest.TestCase):

    def test_run_order_follows_run_after(self):
        actions = {
            "C": {"runAfter": {"B": ["Succeeded"]}},
            "A": {"runAfter": {}},
            "B": {"runAfter": {"A": ["Succeeded"]}},
        }
        self.assertEqual(ordered(actions), ["A", "B", "C"])

    def test_main_flow_counts(self):
        s = stats(load_flow()["definition"])
        self.assertEqual(s["Loops"], 6)
        self.assertEqual(s["Deepest loop nesting"], 4)
        self.assertEqual(s["Web service calls"], 11)
        self.assertEqual(s["SQL Server calls"], 12)

    def test_course_loop_runs_five_in_parallel(self):
        loop = load_flow()["definition"]["actions"]["For_each_course"]
        self.assertEqual(loop["runtimeConfiguration"]["concurrency"]["repetitions"], 5)

    def test_published_flow_holds_no_secrets(self):
        text = (ROOT / "flows" / "lms_main_extract.json").read_text(encoding="utf-8")
        self.assertNotRegex(text, r"[0-9a-f]{24,}")
        self.assertNotRegex(text, r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
        self.assertNotRegex(text, r"[\w.+-]+@[\w-]+\.\w+")
        self.assertIn("parameters('LmsToken')", text)

    def test_markdown_has_tree(self):
        md = to_markdown(load_flow())
        self.assertIn("For_each_course  [Loop]  5 in parallel", md)


if __name__ == "__main__":
    unittest.main()
