# OpenAI API Deprecation Auditor (2026–2027)

Scan any **public GitHub repository** or **inline code / n8n workflow JSON snippets** for retiring OpenAI API models and endpoints before they stop accepting requests—and get a structured **JSON report** plus a prioritized **Markdown migration checklist** (`REPORT.md`).

> **Catalog verified:** December 18, 2026 against the official [OpenAI API Deprecations](https://developers.openai.com/api/docs/deprecations) page.

## Upcoming & Recent Shutdowns Covered

| Shutdown Date | Retiring Models / Endpoints | Recommended Replacement |
| --- | --- | --- |
| **Jan 6, 2027** | `tts-1`, `tts-1-hd`, `gpt-4o-mini-tts` (all snapshots) | `gpt-realtime-2.1-mini` |
| **Jan 11, 2027** | GPT-5.2 / GPT-5.4 / 5.4-mini EU residency `service_tier: fast \| priority` | `service_tier: default` or GPT-6.2 family |
| **Jan 14, 2027** | `gpt-4o`, `gpt-4o-mini`, `gpt-4.1`, `gpt-4.1-mini` (+ snapshots) | `gpt-6-luna` |
| **Jan 20, 2027** | `gpt-realtime`, `gpt-4o-realtime`, `gpt-realtime-mini`, `gpt-4o-mini-realtime` | `gpt-realtime-2.1` / `gpt-realtime-2.1-mini` |
| **Jan 20, 2027** | `gpt-audio`, `gpt-4o-audio`, `gpt-audio-mini`, `gpt-4o-mini-audio` | `gpt-audio-1.5` |
| **Jan 20, 2027** | `gpt-4o-mini-transcribe-2025-03-20` (pinned March snapshot) | `gpt-transcribe` / `gpt-live-transcribe` |
| **Feb 1, 2027** | `gpt-5.5-cyber-preview` | Most capable cyber model available |
| **Feb 10, 2027** | `gpt-image-2` (`gpt-image-2-2026-04-21`) | `gpt-image-2.6-sunburst` / `gpt-image-2.6-flare` |
| **Feb 26, 2027** | `whisper-1`, `gpt-4o-transcribe`, `gpt-4o-mini-transcribe`, `gpt-4o-transcribe-diarize` | `gpt-transcribe` (files) / `gpt-live-transcribe` (live) |
| **Feb 26, 2027** | `/v1/audio/translations` | `/v1/realtime/translations` |
| **Apr 1, 2027** | `gpt-5.3-codex`, `gpt-5.1` | `gpt-6.2-sol` |
| **Apr 1, 2027** | `gpt-5.4-nano` (`gpt-5.4-nano-2026-03-17`) | `gpt-6-luna` |
| **Jun 1, 2027** | `gpt-realtime-2`, `gpt-live-1` | `gpt-realtime-2.1`, `gpt-live-1.1` |
| *Already shut down* | `gpt-5`, `gpt-5-mini`, `gpt-5-nano`, `gpt-5-pro`, `o3`, `o3-pro` (Dec 11), `/v1/fine_tuning/*` (Dec 15), `gpt-image-1.5` / `gpt-image-1-mini` / `chatgpt-image-latest` (Dec 1), `/v1/prompts` (Nov 30) | See official replacement per item |

## Why Use This Actor?

- **Zero code leaves your control when using `snippets`**, or scan any public GitHub repo in seconds without cloning locally.
- **Longest-match-first tokenization** prevents noisy double-counting (e.g., `gpt-4o-mini-transcribe-2025-03-20` is reported once, not three times as `gpt-4o`, `gpt-4o-mini`, and `gpt-4o-mini-transcribe`).
- **CI / n8n / Slack ready:** Output includes `overallUrgency`, `countsBySeverity`, `countsByShutdownDate`, a deduplicated `migrationChecklist`, and exact `file:line:column` matches.
- **Dual output:** Full JSON in Key-Value Store (`OUTPUT`), human-readable checklist in `REPORT.md`, and flat per-hit rows in the default Dataset.

## Input Examples

### 1. Audit a public GitHub repository
```json
{
  "repoUrl": "https://github.com/owner/my-ai-app",
  "maxFiles": 150,
  "includeAlreadyShutdown": true
}
```

### 2. Audit inline code or exported n8n workflow JSON
```json
{
  "snippets": [
    {
      "path": "workflows/voice-bot.json",
      "content": "{\"model\": \"tts-1\", \"fallback\": \"gpt-4o-mini\"}"
    }
  ],
  "daysAhead": 60
}
```

## Local Development & Tests

```bash
pip install -r requirements.txt
python3 -m unittest discover -s tests -v
```

## License

MIT License — Shoomaii
