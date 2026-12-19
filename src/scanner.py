"""Static scanner for retiring OpenAI API models and endpoints."""

from __future__ import annotations

import datetime as dt
import re
from collections import Counter
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .catalog import (
    CATALOG_LAST_VERIFIED,
    CATALOG_SOURCE_URL,
    DEPRECATION_CATALOG,
    DeprecationEntry,
)

_MODEL_BOUNDARY_LEFT = r"(?<![A-Za-z0-9_\-\.])"
_MODEL_BOUNDARY_RIGHT = r"(?![A-Za-z0-9_\-\.])"


def _build_compiled_rules() -> List[Tuple[re.Pattern[str], DeprecationEntry, str]]:
    rules: List[Tuple[int, re.Pattern[str], DeprecationEntry, str]] = []

    for entry in DEPRECATION_CATALOG:
        if entry.pattern:
            compiled = re.compile(entry.pattern)
            rules.append((len(entry.id) + 100, compiled, entry, entry.id))
            continue

        all_ids = (entry.id,) + entry.aliases
        for literal in all_ids:
            escaped = re.escape(literal)
            pat = re.compile(f"{_MODEL_BOUNDARY_LEFT}{escaped}{_MODEL_BOUNDARY_RIGHT}")
            rules.append((len(literal), pat, entry, literal))

    rules.sort(key=lambda x: x[0], reverse=True)
    return [(pat, entry, label) for _, pat, entry, label in rules]


_COMPILED_RULES = _build_compiled_rules()

_EU_SERVICE_TIER_RE = re.compile(r"""["']?service_tier["']?\s*[:=]\s*["'](fast|priority)["']""", re.IGNORECASE)


def parse_reference_date(value: Optional[str] = None) -> dt.date:
    if value:
        return dt.date.fromisoformat(value.strip()[:10])
    return dt.datetime.now(dt.timezone.utc).date()


def classify_urgency(days_until: int) -> Tuple[str, str]:
    if days_until < 0:
        return "SHUTDOWN", "CRITICAL"
    if days_until <= 30:
        return "DEPRECATED", "CRITICAL"
    if days_until <= 45:
        return "DEPRECATED", "HIGH"
    if days_until <= 90:
        return "DEPRECATED", "MEDIUM"
    return "DEPRECATED", "LOW"


def scan_text(
    path: str,
    content: str,
    reference_date: dt.date,
    days_ahead: int = 0,
    include_already_shutdown: bool = True,
) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    if not content:
        return findings

    lines = content.splitlines()
    for line_no, line in enumerate(lines, start=1):
        occupied: List[Tuple[int, int]] = []

        for pattern, entry, _label in _COMPILED_RULES:
            for match in pattern.finditer(line):
                start, end = match.span()
                if any(not (end <= s or start >= e) for s, e in occupied):
                    continue

                shutdown_dt = dt.date.fromisoformat(entry.shutdown_date)
                days_until = (shutdown_dt - reference_date).days

                if not include_already_shutdown and days_until < 0:
                    occupied.append((start, end))
                    continue

                if days_ahead > 0 and days_until > days_ahead:
                    occupied.append((start, end))
                    continue

                status, severity = classify_urgency(days_until)
                occupied.append((start, end))

                findings.append(
                    {
                        "file": path,
                        "line": line_no,
                        "column": start + 1,
                        "matchedId": match.group(0),
                        "canonicalId": entry.id,
                        "kind": entry.kind,
                        "category": entry.category,
                        "status": status,
                        "severity": severity,
                        "noticeDate": entry.notice_date,
                        "shutdownDate": entry.shutdown_date,
                        "daysUntilShutdown": days_until,
                        "recommendedReplacement": entry.recommended_replacement,
                        "migrationNote": entry.migration_note,
                        "snippet": line.strip()[:240],
                    }
                )

        if _EU_SERVICE_TIER_RE.search(line) and (
            "gpt-5.2" in content or "gpt-5.4" in content
        ):
            shutdown_dt = dt.date(2027, 1, 11)
            days_until = (shutdown_dt - reference_date).days
            if (include_already_shutdown or days_until >= 0) and (
                days_ahead == 0 or days_until <= days_ahead
            ):
                status, severity = classify_urgency(days_until)
                findings.append(
                    {
                        "file": path,
                        "line": line_no,
                        "column": 1,
                        "matchedId": "service_tier: fast|priority (with GPT-5.2/5.4)",
                        "canonicalId": "eu-residency-service-tier-fast-priority",
                        "kind": "feature",
                        "category": "eu_residency",
                        "status": status,
                        "severity": severity,
                        "noticeDate": "2026-11-18",
                        "shutdownDate": "2027-01-11",
                        "daysUntilShutdown": days_until,
                        "recommendedReplacement": "Standard processing (service_tier: default) with EU residency, or GPT-6.2 family",
                        "migrationNote": "If using EU data residency, GPT-5.2/5.4/5.4-mini with service_tier fast or priority retires Jan 11, 2027.",
                        "snippet": line.strip()[:240],
                    }
                )

    return findings


def build_migration_checklist(findings: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    grouped: Dict[Tuple[str, str], Dict[str, Any]] = {}

    for f in findings:
        key = (f["shutdownDate"], f["canonicalId"])
        if key not in grouped:
            grouped[key] = {
                "shutdownDate": f["shutdownDate"],
                "daysUntilShutdown": f["daysUntilShutdown"],
                "status": f["status"],
                "severity": f["severity"],
                "canonicalId": f["canonicalId"],
                "kind": f["kind"],
                "category": f["category"],
                "recommendedReplacement": f["recommendedReplacement"],
                "migrationNote": f["migrationNote"],
                "occurrences": 0,
                "files": set(),
            }
        grouped[key]["occurrences"] += 1
        grouped[key]["files"].add(f["file"])

    checklist: List[Dict[str, Any]] = []
    for item in sorted(grouped.values(), key=lambda x: (x["shutdownDate"], x["canonicalId"])):
        checklist.append(
            {
                **item,
                "files": sorted(item["files"]),
            }
        )
    return checklist


def audit_files(
    files: Iterable[Tuple[str, str]],
    source: str,
    reference_date: Optional[str] = None,
    days_ahead: int = 0,
    include_already_shutdown: bool = True,
) -> Dict[str, Any]:
    ref_date = parse_reference_date(reference_date)
    all_findings: List[Dict[str, Any]] = []
    files_scanned = 0
    files_with_findings: set[str] = set()

    for path, content in files:
        files_scanned += 1
        hits = scan_text(
            path=path,
            content=content,
            reference_date=ref_date,
            days_ahead=days_ahead,
            include_already_shutdown=include_already_shutdown,
        )
        if hits:
            files_with_findings.add(path)
            all_findings.extend(hits)

    all_findings.sort(key=lambda x: (x["shutdownDate"], x["file"], x["line"]))

    severity_counts = Counter(f["severity"] for f in all_findings)
    date_counts = Counter(f["shutdownDate"] for f in all_findings)
    model_counts = Counter(f["canonicalId"] for f in all_findings)
    checklist = build_migration_checklist(all_findings)

    if severity_counts.get("CRITICAL", 0) > 0:
        overall_urgency = "CRITICAL"
    elif severity_counts.get("HIGH", 0) > 0:
        overall_urgency = "HIGH"
    elif severity_counts.get("MEDIUM", 0) > 0:
        overall_urgency = "MEDIUM"
    elif severity_counts.get("LOW", 0) > 0:
        overall_urgency = "LOW"
    else:
        overall_urgency = "NONE"

    return {
        "source": source,
        "referenceDate": ref_date.isoformat(),
        "catalogLastVerified": CATALOG_LAST_VERIFIED,
        "catalogSourceUrl": CATALOG_SOURCE_URL,
        "overallUrgency": overall_urgency,
        "filesScanned": files_scanned,
        "filesWithFindings": len(files_with_findings),
        "totalFindings": len(all_findings),
        "countsBySeverity": dict(severity_counts),
        "countsByShutdownDate": dict(sorted(date_counts.items())),
        "countsByModel": dict(model_counts.most_common()),
        "migrationChecklist": checklist,
        "findings": all_findings,
    }


def render_markdown_report(report: Dict[str, Any]) -> str:
    lines = [
        f"# OpenAI API Deprecation Audit — `{report['source']}`",
        "",
        f"- **Reference date:** {report['referenceDate']}",
        f"- **Overall urgency:** **{report['overallUrgency']}**",
        f"- **Files scanned:** {report['filesScanned']} ({report['filesWithFindings']} impacted)",
        f"- **Total findings:** {report['totalFindings']}",
        f"- **Catalog verified:** {report['catalogLastVerified']} ([OpenAI Deprecations]({report['catalogSourceUrl']}))",
        "",
    ]

    if not report["migrationChecklist"]:
        lines.append("No retiring or shut-down OpenAI API models/endpoints were detected in the scanned files.")
        return "\n".join(lines) + "\n"

    lines.extend(
        [
            "## Prioritized Migration Checklist",
            "",
            "| Shutdown Date | Days Left | Status | Affected Model / Endpoint | Recommended Replacement | Hits | Files |",
            "| --- | ---: | --- | --- | --- | ---: | ---: |",
        ]
    )
    for item in report["migrationChecklist"]:
        days_label = f"{item['daysUntilShutdown']}d" if item["daysUntilShutdown"] >= 0 else f"SHUT DOWN ({abs(item['daysUntilShutdown'])}d ago)"
        lines.append(
            f"| {item['shutdownDate']} | {days_label} | {item['status']} | `{item['canonicalId']}` | `{item['recommendedReplacement']}` | {item['occurrences']} | {len(item['files'])} |"
        )

    lines.extend(["", "## Migration Notes", ""])
    for item in report["migrationChecklist"]:
        lines.append(f"- **`{item['canonicalId']}`** ({item['shutdownDate']} → `{item['recommendedReplacement']}`): {item['migrationNote']}")

    return "\n".join(lines) + "\n"
