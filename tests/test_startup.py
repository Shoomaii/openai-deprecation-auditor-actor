"""Run the Docker entry point against isolated, local Apify storage."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class TestActorStartup(unittest.TestCase):
    def run_actor(self, content):
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "storage"
            kv = store / "key_value_stores" / "default"
            kv.mkdir(parents=True)
            payload = {
                "referenceDate": "2026-12-18",
                "snippets": [{"path": "sample.json", "content": content}],
            }
            (kv / "INPUT.json").write_text(json.dumps(payload), encoding="utf-8")
            # Do not inherit cloud credentials, live storage IDs or project .env files.
            env = {key: os.environ[key] for key in ("PATH", "SYSTEMROOT") if key in os.environ}
            env.update(
                HOME=tmp, PYTHONPATH=str(ROOT), APIFY_IS_AT_HOME="0",
                APIFY_LOCAL_STORAGE_DIR=str(store),
            )
            result = subprocess.run(
                [sys.executable, "-B", "-m", "src.main"],
                cwd=tmp, env=env, capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            output = json.loads((kv / "OUTPUT.json").read_text(encoding="utf-8"))
            markdown = (kv / "REPORT.md").read_text(encoding="utf-8")
            rows = [
                json.loads(path.read_text(encoding="utf-8"))
                for path in (store / "datasets" / "default").glob("[0-9]*.json")
            ]
            self.assertEqual(output["filesScanned"], 1)
            self.assertEqual(len(rows), 1)
            return output, markdown, rows[0]

    def test_snippet_reaches_all_three_outputs(self):
        output, markdown, row = self.run_actor('{"model":"tts-1-hd"}')
        self.assertEqual(output["totalFindings"], 1)
        self.assertEqual(output["findings"], [row])
        self.assertEqual(row["canonicalId"], "tts-1-hd")
        self.assertEqual(row["file"], "sample.json")
        self.assertIn("tts-1-hd", markdown)

    def test_clean_snippet_yields_a_summary_row(self):
        output, markdown, row = self.run_actor('{"message":"hello"}')
        self.assertEqual(output["findings"], [])
        self.assertEqual(row["totalFindings"], 0)
        self.assertEqual(row["overallUrgency"], "NONE")
        self.assertIn("Total findings:** 0", markdown)
