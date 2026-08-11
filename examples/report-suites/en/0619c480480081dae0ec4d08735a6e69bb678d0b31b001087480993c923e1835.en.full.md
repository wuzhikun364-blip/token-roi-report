# Task resource and execution retrospective

- Stable task: `roi-demo`
- Evidence as of: `2026-08-10T02:30:00Z`
- Sessions: 3 (root 1 / child 2)
- Agents / runtimes / models / worktrees: unknown / 2 / unknown / 2
- State: active unknown, blocked unknown, completed unknown, unknown 1
- Dirty worktrees: unknown; dirty unknown: 1
- Missing owner: 1; missing lease: 1
- Stale: unknown; freshness unknown: 1

## Latest session snapshots

- `codex/codex-desktop/s1`: blocked; Agent `agent-manager-public`; model `gpt-5.6-sol@unknown · effort=high · profile=sol · tier=priority`; worktree `wt-public-a`; HEAD `2222222`; dirty `False`
- `codex/codex-desktop/s2`: completed; Agent `agent-worker-public`; model `gpt-5.6-luna@unknown · effort=max · profile=luna · tier=priority`; worktree `wt-public-a`; HEAD `3333333`; dirty `False`
- `generic/local-runner/s3`: unknown; Agent `unknown`; model `unknown@unknown · effort=unknown · profile=unknown · tier=unknown`; worktree `wt-public-b`; HEAD `unknown`; dirty `unknown`

## HEAD divergence

- worktree `wt-public-a` has multiple HEADs: 2222222, 3333333

## Token analysis and ROI evidence

- Report SHA256: `e340b50518bf2cd386e2577005db270079f3baf469ba9124ba74f08d3676dbeb`
- Canonical total tokens: 2770 (derived)
- Accepted business slice: measured / `slice-1`
- Report-session coverage: 2/2; missing snapshots 0
- Token budget status / utilization / remaining: within / 27.7% / 7230 tokens
- Cache share: unknown%; financial ROI unknown (unknown)

## Full Token analysis and ROI evidence

- Size / stages: small / development, testing
- Budget: within · token limit 10000 · money limit 2.0 USD
- Authoritative bill: 1.25 USD (measured)
- Estimated money: unknown currency (unknown)
- Evidence confidence: high

### Model usage

| provider | model_id | version | total tokens | state |
|---|---|---|---:|---|
| codex | gpt-worker | 2026-08 | 790 | derived |
| codex | unknown | unknown | unknown | unknown |

- Accepted business slice: True · `slice-1` (measured)

## Boundaries

- This local report-only statistic is not authorization, completion, business acceptance, or original billing evidence.
- The scripts do not discover, create, or switch sessions or worktrees; snapshots must be supplied explicitly.
- Local normalization, reporting, and archiving use zero model tokens; external model-assisted collection must be accounted separately.
