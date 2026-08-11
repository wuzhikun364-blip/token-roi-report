# Token ROI Report

English · [中文](README.md)

> Current release: `v0.7.0-alpha`. This is a runnable, testable open-source candidate. It is not an agent manager, financial system, or business-acceptance system.

Token ROI Report is a local, deterministic, report-only accounting tool for explicit lifecycle, token, billing, acceptance, session, agent, model, and Git worktree evidence.

It produces three linked report forms:

- `report_log`: a compact audit index linked to the paired full report by artifact name and canonical SHA256;
- `full`: a stage or project retrospective;
- `session_short`: a first-screen Token budget and session efficiency brief.

Markdown is available in Simplified Chinese and English. JSON field names stay stable across languages.

## Safety boundary

The tool does not call models or networks, discover or schedule agents, create or switch sessions/worktrees, change permissions or gates, accept business work, or terminate tasks. Every input and output path is explicitly supplied by the caller.

`report_only=true`, `action_capabilities=[]`, and `authorization_effect=none` are fixed report boundaries.

The Token budget efficiency index is a non-financial budget indicator. Financial ROI remains unknown unless explicit benefit evidence and authoritative cost evidence are available for the same task, accepted slice, currency, and time range.

## Runtime and model coverage

The contract is provider-neutral. Codex, Claude Code, K3, MiMo, Multica, OpenHands, and other runtimes can map authoritative evidence into the generic JSON/JSONL contract.

`provider`, `runtime`, `model_id`, `model_version`, `service_tier`, `reasoning_effort`, and `inference_profile` are separate fields. The tool preserves an exact runtime-provided model ID such as `gpt-5.6-sol` or `gpt-5.6-luna`; it never invents a model ID when telemetry is missing. Listed runtimes are compatibility targets, not claims of vendor-certified native adapters.

## Install and verify

Requires Python 3.11+, `jsonschema>=4.18`, and `referencing>=0.30`.

```bash
git clone https://github.com/wuzhikun364-blip/token-roi-report.git
cd token-roi-report
python3 -m pip install -r requirements.txt
python3 -m unittest discover -s tests -v
python3 validation/validate_deliverables.py
```

See [README.md](README.md) for the complete CLI examples, [public notice](docs/PUBLIC_NOTICE.md) for the capability boundary, and [verification](VERIFICATION.md) for the evidence gates.

## License and contribution

Licensed under the [MIT License](LICENSE). Before contributing, read [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md), and [docs/PRIVACY.md](docs/PRIVACY.md).
