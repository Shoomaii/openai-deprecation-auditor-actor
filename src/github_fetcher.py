"""Fetch scannable text files from a public (or token-authorized) GitHub repo."""

from __future__ import annotations

import asyncio
from typing import List, Optional, Tuple
from urllib.parse import quote, unquote, urlsplit

import httpx

SCANNABLE_EXTENSIONS = {
    ".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx",
    ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg",
    ".env", ".example", ".sh", ".bash", ".go", ".rs",
    ".java", ".kt", ".rb", ".php", ".cs", ".swift",
    ".md", ".mdx", ".txt",
}

IGNORED_DIRS = {
    ".git/", "node_modules/", ".venv/", "venv/", "__pycache__/",
    "dist/", "build/", ".next/", ".nuxt/", "coverage/", "vendor/", "target/",
}

IGNORED_FILENAMES = {
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml",
    "poetry.lock", "Cargo.lock", "composer.lock", "Gemfile.lock",
}

MAX_FILE_BYTES = 250_000


def parse_github_repo_url(repo_url: str, branch_override: Optional[str] = None) -> Tuple[str, str, Optional[str]]:
    cleaned = repo_url.strip()
    if cleaned.startswith("git@github.com:"):
        cleaned = "https://github.com/" + cleaned.split("git@github.com:", 1)[1]

    parsed = urlsplit(cleaned)
    if parsed.netloc.lower() not in {"github.com", "www.github.com"}:
        raise ValueError(f"Expected a github.com URL, got: {repo_url}")

    parts = [p for p in parsed.path.strip("/").split("/") if p]
    if len(parts) < 2:
        raise ValueError(f"Could not parse owner/repo from URL: {repo_url}")

    owner = parts[0]
    repo = parts[1].removesuffix(".git")
    branch = branch_override.strip() if branch_override and branch_override.strip() else None

    if not branch and len(parts) >= 4 and parts[2] == "tree":
        branch = unquote("/".join(parts[3:]))

    return owner, repo, branch


def is_scannable_path(path: str, size: Optional[int] = None) -> bool:
    if size is not None and size > MAX_FILE_BYTES:
        return False

    norm = path.replace("\\", "/")
    for prefix in IGNORED_DIRS:
        if norm.startswith(prefix) or f"/{prefix}" in norm:
            return False

    filename = norm.rsplit("/", 1)[-1]
    if filename in IGNORED_FILENAMES:
        return False
    if filename.endswith(".min.js") or filename.endswith(".min.css"):
        return False
    if filename.startswith(".env"):
        return True

    dot_idx = filename.rfind(".")
    if dot_idx == -1:
        return False
    ext = filename[dot_idx:].lower()
    return ext in SCANNABLE_EXTENSIONS


async def fetch_github_repo_files(
    repo_url: str,
    branch: Optional[str] = None,
    github_token: Optional[str] = None,
    max_files: int = 150,
    timeout_s: float = 20.0,
) -> Tuple[str, str, List[Tuple[str, str]]]:
    owner, repo, url_branch = parse_github_repo_url(repo_url, branch_override=branch)

    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "openai-deprecation-auditor-actor/1.0",
    }
    if github_token and github_token.strip():
        headers["Authorization"] = f"Bearer {github_token.strip()}"

    async with httpx.AsyncClient(headers=headers, timeout=timeout_s, follow_redirects=True) as client:
        resolved_branch = url_branch
        if not resolved_branch:
            meta_resp = await client.get(f"https://api.github.com/repos/{owner}/{repo}")
            meta_resp.raise_for_status()
            resolved_branch = meta_resp.json().get("default_branch", "main")

        # Git refs and tree paths are literal names. Preserve directory separators.
        encoded_branch = quote(resolved_branch, safe="/")
        tree_resp = await client.get(
            f"https://api.github.com/repos/{owner}/{repo}/git/trees/{encoded_branch}",
            params={"recursive": "1"},
        )
        tree_resp.raise_for_status()
        tree_data = tree_resp.json()

        candidates = [
            item["path"]
            for item in tree_data.get("tree", [])
            if item.get("type") == "blob" and is_scannable_path(item.get("path", ""), item.get("size"))
        ]

        def _priority(p: str) -> Tuple[int, str]:
            lower = p.lower()
            if lower.endswith((".py", ".js", ".mjs", ".ts", ".tsx", ".jsx", ".json", ".yaml", ".yml", ".env", ".toml")):
                return (0, p)
            if lower.endswith((".go", ".rs", ".java", ".rb", ".php", ".cs")):
                return (1, p)
            return (2, p)

        candidates.sort(key=_priority)
        selected = candidates[:max_files]

        sem = asyncio.Semaphore(10)

        async def _download(file_path: str) -> Optional[Tuple[str, str]]:
            raw_url = (
                f"https://raw.githubusercontent.com/{owner}/{repo}/{encoded_branch}/"
                f"{quote(file_path, safe='/')}"
            )
            async with sem:
                try:
                    resp = await client.get(raw_url)
                    if resp.status_code != 200:
                        return None
                    if "\x00" in resp.text[:1024]:
                        return None
                    return (file_path, resp.text)
                except httpx.HTTPError:
                    return None

        results = await asyncio.gather(*[_download(p) for p in selected])
        files = [r for r in results if r is not None]

    return f"{owner}/{repo}@{resolved_branch}", resolved_branch, files
