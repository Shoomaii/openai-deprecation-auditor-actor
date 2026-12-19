"""Unit tests for OpenAI API Deprecation Auditor."""

from __future__ import annotations

import datetime as dt
import unittest

from src.github_fetcher import is_scannable_path, parse_github_repo_url
from src.scanner import audit_files, render_markdown_report, scan_text


class TestDeprecationScanner(unittest.TestCase):
    REF_DATE = dt.date(2026, 12, 18)

    def test_detects_jan6_tts_models(self) -> None:
        code = (
            'client.audio.speech.create(model="tts-1", voice="alloy", input="hi")\n'
            'BACKUP_MODEL = "tts-1-hd"\n'
            'MINI_TTS = "gpt-4o-mini-tts-2025-12-15"\n'
        )
        hits = scan_text("app/voice.py", code, self.REF_DATE)
        canonical = [h["canonicalId"] for h in hits]
        self.assertEqual(canonical, ["tts-1", "tts-1-hd", "gpt-4o-mini-tts"])
        for h in hits:
            self.assertEqual(h["shutdownDate"], "2027-01-06")
            self.assertEqual(h["daysUntilShutdown"], 19)
            self.assertEqual(h["severity"], "CRITICAL")
            self.assertEqual(h["recommendedReplacement"], "gpt-realtime-2.1-mini")

    def test_longest_match_prevents_double_counting(self) -> None:
        code = 'const m = "gpt-4o-mini-transcribe-2025-03-20";\n'
        hits = scan_text("transcribe.ts", code, self.REF_DATE)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["canonicalId"], "gpt-4o-mini-transcribe-2025-03-20")
        self.assertEqual(hits[0]["shutdownDate"], "2027-01-20")

    def test_detects_jan14_gpt4o_and_41(self) -> None:
        code = (
            '{"nodes": [{"parameters": {"model": "gpt-4o"}}]}\n'
            'MODEL_FAST = "gpt-4o-mini-2024-07-18"\n'
            'MODEL_CODER = "gpt-4.1-mini"\n'
        )
        hits = scan_text("workflows/support.json", code, self.REF_DATE)
        self.assertEqual([h["canonicalId"] for h in hits], ["gpt-4o", "gpt-4o-mini", "gpt-4.1-mini"])
        for h in hits:
            self.assertEqual(h["shutdownDate"], "2027-01-14")
            self.assertEqual(h["recommendedReplacement"], "gpt-6-luna")

    def test_detects_feb26_whisper_and_translations_endpoint(self) -> None:
        code = (
            'model = "whisper-1"\n'
            'url = "https://api.openai.com/v1/audio/translations"\n'
        )
        hits = scan_text("audio.py", code, self.REF_DATE)
        ids = {h["canonicalId"] for h in hits}
        self.assertEqual(ids, {"whisper-1", "/v1/audio/translations"})
        by_id = {h["canonicalId"]: h for h in hits}
        self.assertEqual(by_id["/v1/audio/translations"]["recommendedReplacement"], "/v1/realtime/translations")
        self.assertEqual(by_id["whisper-1"]["shutdownDate"], "2027-02-26")

    def test_detects_already_shutdown_models_and_can_filter(self) -> None:
        code = 'MODEL = "gpt-5-mini"\nACTIVE = "gpt-6-luna"\n'
        hits_all = scan_text("config.py", code, self.REF_DATE, include_already_shutdown=True)
        self.assertEqual(len(hits_all), 1)
        self.assertEqual(hits_all[0]["status"], "SHUTDOWN")
        self.assertEqual(hits_all[0]["severity"], "CRITICAL")

        hits_upcoming = scan_text("config.py", code, self.REF_DATE, include_already_shutdown=False)
        self.assertEqual(hits_upcoming, [])

    def test_days_ahead_filter(self) -> None:
        code = 'A = "tts-1"\nB = "whisper-1"\nC = "gpt-live-1"\n'
        hits = scan_text("models.py", code, self.REF_DATE, days_ahead=30)
        self.assertEqual([h["canonicalId"] for h in hits], ["tts-1"])

    def test_audit_files_and_markdown_report(self) -> None:
        files = [
            ("src/chat.py", 'model = "gpt-4o-mini"\n'),
            ("src/tts.py", 'model = "tts-1"\nmodel2 = "tts-1"\n'),
            ("src/clean.py", 'model = "gpt-6-luna"\n'),
        ]
        report = audit_files(files, source="test/repo@main", reference_date="2026-12-18")
        self.assertEqual(report["overallUrgency"], "CRITICAL")
        self.assertEqual(report["filesScanned"], 3)
        self.assertEqual(report["filesWithFindings"], 2)
        self.assertEqual(report["totalFindings"], 3)
        self.assertEqual(len(report["migrationChecklist"]), 2)

        md = render_markdown_report(report)
        self.assertIn("Prioritized Migration Checklist", md)
        self.assertIn("tts-1", md)
        self.assertIn("gpt-6-luna", md)

    def test_no_false_positives_on_similar_strings(self) -> None:
        code = 'x = "my-gpt-4o-custom"\ny = "foo3"\nz = "gpt-6-luna"\n'
        hits = scan_text("safe.py", code, self.REF_DATE)
        self.assertEqual(hits, [])

    def test_eu_residency_service_tier_advisory(self) -> None:
        code = 'model = "gpt-5.4"\nservice_tier = "fast"\n'
        hits = scan_text("eu.py", code, self.REF_DATE)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["canonicalId"], "eu-residency-service-tier-fast-priority")
        self.assertEqual(hits[0]["shutdownDate"], "2027-01-11")


class TestGitHubFetcherHelpers(unittest.TestCase):
    def test_parse_github_repo_url(self) -> None:
        owner, repo, branch = parse_github_repo_url("https://github.com/openai/openai-cookbook")
        self.assertEqual((owner, repo, branch), ("openai", "openai-cookbook", None))

        owner, repo, branch = parse_github_repo_url("https://github.com/foo/bar/tree/release/v2")
        self.assertEqual((owner, repo, branch), ("foo", "bar", "release/v2"))

        owner, repo, branch = parse_github_repo_url("https://github.com/foo/bar.git", branch_override="dev")
        self.assertEqual((owner, repo, branch), ("foo", "bar", "dev"))

    def test_is_scannable_path(self) -> None:
        self.assertTrue(is_scannable_path("src/main.py", 1024))
        self.assertTrue(is_scannable_path(".env.example", 500))
        self.assertTrue(is_scannable_path("workflows/n8n.json", 4000))
        self.assertFalse(is_scannable_path("node_modules/pkg/index.js", 500))
        self.assertFalse(is_scannable_path("package-lock.json", 5000))
        self.assertFalse(is_scannable_path("assets/logo.png", 2048))
        self.assertFalse(is_scannable_path("src/huge.py", 500_000))


if __name__ == "__main__":
    unittest.main()
