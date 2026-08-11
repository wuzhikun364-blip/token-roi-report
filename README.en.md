# Token ROI Report

English · [中文](README.md)

> Current release: `v0.8.0-alpha`. Task Token analysis is the primary layer; ROI is a derived evidence layer.

Token ROI Report is a local, deterministic, report-only accounting tool for explicit token, cache, model, runtime, stage, session, agent, Git worktree, billing, and acceptance evidence.

It produces three linked forms: `report_log` for audit indexing, `full` for a complete task retrospective, and `session_short` for embedding in an AI task report. The short form shows canonical input/cached-input/output/total usage, Token budget execution, cache share, the financial-ROI evidence boundary, and current sessions.

The tool makes **zero model calls**, performs no network access, produces no recommendations, and never schedules agents or changes control-plane state. Missing evidence remains `unknown`.

The contract is provider-neutral. `provider`, `runtime`, `model_id`, `model_version`, `service_tier`, `reasoning_effort`, and `inference_profile` remain separate. Authoritative IDs from Codex, Claude Code, K3, MiMo, Multica, OpenHands, or generic runtimes can be preserved; missing IDs are never guessed.

Token budget reporting is limited to utilization, remaining amount, variance, and status. Financial ROI requires realized benefit and authoritative cost evidence aligned to the same task, accepted output, period, and currency. Otherwise it is unknown.

```bash
python3 -m pip install -r requirements.txt
python3 -m unittest discover -s tests -v
python3 validation/validate_deliverables.py
```

See [README.md](README.md) for CLI examples and `docs/` for architecture, privacy, migration, verification, and public capability boundaries. Licensed under the [MIT License](LICENSE).
