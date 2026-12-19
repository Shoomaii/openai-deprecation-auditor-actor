"""Apify Actor entrypoint for OpenAI API Deprecation Auditor."""

from __future__ import annotations

import asyncio
from typing import List, Tuple

from apify import Actor

from .github_fetcher import fetch_github_repo_files
from .scanner import audit_files, render_markdown_report


async def main() -> None:
    async with Actor:
        actor_input = await Actor.get_input() or {}

        repo_url = (actor_input.get("repoUrl") or "").strip()
        branch = (actor_input.get("branch") or "").strip() or None
        github_token = (actor_input.get("githubToken") or "").strip() or None
        max_files = int(actor_input.get("maxFiles") or 150)
        snippets = actor_input.get("snippets") or []
        days_ahead = int(actor_input.get("daysAhead") or 0)
        include_already_shutdown = bool(actor_input.get("includeAlreadyShutdown", True))
        reference_date = (actor_input.get("referenceDate") or "").strip() or None

        if not repo_url and not snippets:
            raise ValueError("Provide at least one of 'repoUrl' or 'snippets' in Actor input.")

        all_files: List[Tuple[str, str]] = []
        source_labels: List[str] = []

        if repo_url:
            Actor.log.info(f"Fetching scannable files from {repo_url} (maxFiles={max_files})...")
            label, _resolved_branch, repo_files = await fetch_github_repo_files(
                repo_url=repo_url,
                branch=branch,
                github_token=github_token,
                max_files=max_files,
            )
            Actor.log.info(f"Fetched {len(repo_files)} files from {label}.")
            all_files.extend(repo_files)
            source_labels.append(label)

        if snippets:
            for idx, item in enumerate(snippets, start=1):
                if isinstance(item, dict):
                    path = str(item.get("path") or f"snippet_{idx}.txt")
                    content = str(item.get("content") or "")
                    all_files.append((path, content))
            source_labels.append(f"inline-snippets({len(snippets)})")

        source = " + ".join(source_labels)
        report = audit_files(
            files=all_files,
            source=source,
            reference_date=reference_date,
            days_ahead=days_ahead,
            include_already_shutdown=include_already_shutdown,
        )

        await Actor.set_value("OUTPUT", report)
        markdown = render_markdown_report(report)
        await Actor.set_value("REPORT.md", markdown, content_type="text/markdown; charset=utf-8")

        if report["findings"]:
            await Actor.push_data(report["findings"])
        else:
            await Actor.push_data(
                [
                    {
                        "source": report["source"],
                        "referenceDate": report["referenceDate"],
                        "overallUrgency": "NONE",
                        "filesScanned": report["filesScanned"],
                        "totalFindings": 0,
                        "message": "No retiring OpenAI API models or endpoints found.",
                    }
                ]
            )

        Actor.log.info(
            f"Audit complete: urgency={report['overallUrgency']}, "
            f"filesScanned={report['filesScanned']}, "
            f"findings={report['totalFindings']}."
        )


if __name__ == "__main__":
    asyncio.run(main())
