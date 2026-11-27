"""costlib: prices file handling and Claude cost computation from a transcript."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

BIN = Path(__file__).resolve().parent.parent / "bin"
sys.path.insert(0, str(BIN))


def assistant(mid, model, **usage):
    return json.dumps({"type": "assistant", "message": {"id": mid, "model": model, "usage": usage}})


class CostLib(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["HC_DELEGATE_HOME"] = str(Path(self.tmp.name) / "home")
        import costlib
        self.costlib = costlib

    def tearDown(self):
        os.environ.pop("HC_DELEGATE_HOME", None)
        self.tmp.cleanup()

    def test_prices_copied_from_example_on_first_use(self):
        p = self.costlib.prices()
        self.assertIn("claude-sonnet-5-5", p)
        self.assertTrue((Path(self.tmp.name) / "home" / "prices.json").exists())

    def test_prices_user_file_wins(self):
        home = Path(self.tmp.name) / "home"
        home.mkdir()
        (home / "prices.json").write_text(json.dumps({"x": None}))
        self.assertEqual(self.costlib.prices(), {"x": None})

    def test_claude_usage_cost(self):
        home = Path(self.tmp.name) / "home"
        home.mkdir()
        (home / "prices.json").write_text(json.dumps(
            {"m": {"input": 1.0, "cache_write_5m": 1.25, "cache_write_1h": 2.0, "cache_read": 0.1, "output": 5.0}}))
        t = Path(self.tmp.name) / "s.jsonl"
        t.write_text("\n".join([
            assistant("a", "m", input_tokens=1_000_000, output_tokens=100_000, cache_read_input_tokens=1_000_000,
                      cache_creation_input_tokens=1_000_000),
            assistant("a", "m", input_tokens=1_000_000),          # duplicate id: counted once
            "not json",
        ]))
        self.costlib.amu.claude_transcript = lambda sid: t
        u = self.costlib.claude_usage("sid")
        self.assertEqual(u["requests"], 1)
        # 1 + 1.25 + 0.1 + 0.5 = 2.85
        self.assertEqual(u["cost_usd"], 2.85)
        self.assertEqual(u["total"], 3_100_000)

    def test_unknown_model_unpriced_but_counted(self):
        t = Path(self.tmp.name) / "s.jsonl"
        t.write_text(assistant("a", "unknown-model", input_tokens=10, output_tokens=5))
        self.costlib.amu.claude_transcript = lambda sid: t
        u = self.costlib.claude_usage("sid")
        self.assertIsNone(u["cost_usd"])
        self.assertEqual(u["total"], 15)

    def test_missing_transcript(self):
        self.costlib.amu.claude_transcript = lambda sid: None
        self.assertIsNone(self.costlib.claude_usage("sid"))


if __name__ == "__main__":
    unittest.main()
