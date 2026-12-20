"""Offline repository scans must preserve the identity of each Git object."""

import unittest
from unittest.mock import patch

import httpx

from src.github_fetcher import fetch_github_repo_files
from src.scanner import audit_files


class TestGitHubFileIdentity(unittest.IsolatedAsyncioTestCase):
    async def scan_repo(self, branch, contents, *, url_suffix="", override=None):
        # Model GitHub by looking up the decoded HTTP path in a tiny repository.
        def serve(request):
            if request.url.host == "api.github.com":
                if request.url.path != f"/repos/org/demo/git/trees/{branch}":
                    return httpx.Response(404)
                return httpx.Response(200, json={
                    "tree": [{"type": "blob", "path": path} for path in contents],
                })
            self.assertEqual(request.url.host, "raw.githubusercontent.com")
            prefix = f"/org/demo/{branch}/"
            if request.url.path.startswith(prefix):
                path = request.url.path[len(prefix):]
                if path in contents:
                    return httpx.Response(200, text=contents[path])
            return httpx.Response(404)

        client = httpx.AsyncClient(transport=httpx.MockTransport(serve))
        with patch("src.github_fetcher.httpx.AsyncClient", return_value=client):
            label, ref, files = await fetch_github_repo_files(
                "https://github.com/org/demo" + url_suffix, branch=override
            )
        self.assertEqual(ref, branch)
        self.assertEqual(dict(files), contents)
        return audit_files(files, label, reference_date="2026-12-20")

    async def test_similar_paths_keep_distinct_findings(self):
        contents = {
            "src/voice.py": "# no model",
            "src/voice.py#old.py": 'model = "tts-1"',
            "src/voice.py?old.py": 'model = "tts-1-hd"',
            "src/a b.py": "# no model",
            "src/a%20b.py": 'model = "gpt-4o"',
        }
        report = await self.scan_repo("main", contents, override="main")
        self.assertEqual(
            sorted((hit["file"], hit["canonicalId"]) for hit in report["findings"]),
            [("src/a%20b.py", "gpt-4o"), ("src/voice.py#old.py", "tts-1"),
             ("src/voice.py?old.py", "tts-1-hd")],
        )

    async def test_literal_branch_override_and_encoded_tree_url(self):
        await self.scan_repo("fix;v2", {"main.py": "pass"}, url_suffix="/tree/fix;v2")
        for options in ({"override": "fix/#42%20"}, {"url_suffix": "/tree/fix/%2342%2520"}):
            with self.subTest(options=options):
                await self.scan_repo("fix/#42%20", {"main.py": "pass"}, **options)
