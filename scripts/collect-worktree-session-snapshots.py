#!/usr/bin/env python3
"""Normalize explicit local worktree/session snapshots. No discovery or control actions."""
from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
from typing import Any


def core_module():
    path = Path(__file__).with_name("worktree-stats-core.py")
    spec = importlib.util.spec_from_file_location("worktree_stats_core_collect", path)
    if not spec or not spec.loader:
        raise RuntimeError("worktree stats core unavailable")
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


CORE = core_module()


def rows_from(path: Path) -> list[Any]:
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".jsonl":
        return [json.loads(line, parse_constant=lambda token: (_ for _ in ()).throw(ValueError(token))) for line in text.splitlines() if line.strip()]
    value = json.loads(text, parse_constant=lambda token: (_ for _ in ()).throw(ValueError(token)))
    return value if isinstance(value, list) else [value]


def canonical_snapshot(row: dict[str, Any]) -> dict[str, Any]:
    result = dict(row)
    result["observed_at"] = CORE.utc_text(row["observed_at"])
    freshness = dict(row["evidence_freshness"])
    if freshness.get("valid_until") is not None:
        freshness["valid_until"] = CORE.utc_text(freshness["valid_until"])
    result["evidence_freshness"] = freshness
    return result


def collect(paths: list[Path], stable_task_id: str, observed_as_of: str) -> dict[str, Any]:
    as_of = CORE.aware_utc(observed_as_of)
    accepted: list[dict[str, Any]] = []
    diagnostics = {
        "input_rows": 0, "accepted_rows": 0, "selected_snapshots": 0,
        "rejected_invalid": 0, "rejected_wrong_task": 0, "duplicate_snapshots": 0,
        "conflicting_snapshot_ids": [], "ambiguous_latest_sessions": [],
    }
    sources = []
    for provided_path in paths:
        resolved = provided_path.expanduser().resolve(strict=True)
        raw_rows = rows_from(resolved)
        sources.append({"source_ref": str(provided_path), "sha256": CORE.sha256_file(resolved), "size_bytes": resolved.stat().st_size})
        for raw in raw_rows:
            diagnostics["input_rows"] += 1
            if not isinstance(raw, dict):
                diagnostics["rejected_invalid"] += 1
                continue
            allocation = raw.get("task_allocation")
            allocated = allocation.get("stable_task_id") if isinstance(allocation, dict) else None
            if raw.get("stable_task_id") != stable_task_id or allocated != stable_task_id:
                diagnostics["rejected_wrong_task"] += 1
                continue
            try:
                CORE.validate(raw, "worktree-session-snapshot.v0.5.json")
                row = canonical_snapshot(raw)
                if CORE.aware_utc(row["observed_at"]) > as_of:
                    raise ValueError("future snapshot")
            except (ValueError, TypeError):
                diagnostics["rejected_invalid"] += 1
                continue
            accepted.append(row)

    by_id: dict[str, list[dict[str, Any]]] = {}
    for row in accepted:
        by_id.setdefault(row["snapshot_id"], []).append(row)
    deduplicated: list[dict[str, Any]] = []
    conflicted_sessions: set[tuple[str, str, str]] = set()
    for snapshot_id, group in sorted(by_id.items()):
        hashes = {CORE.canonical_hash(item) for item in group}
        if len(hashes) > 1:
            diagnostics["conflicting_snapshot_ids"].append(snapshot_id)
            conflicted_sessions.update((item["provider"], item["runtime"], item["session_id"]) for item in group)
            continue
        deduplicated.append(group[0])
        diagnostics["duplicate_snapshots"] += len(group) - 1

    sessions: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for row in deduplicated:
        key = (row["provider"], row["runtime"], row["session_id"])
        if key not in conflicted_sessions:
            sessions.setdefault(key, []).append(row)
    selected: list[dict[str, Any]] = []
    for key, group in sorted(sessions.items()):
        newest_time = max(CORE.aware_utc(item["observed_at"]) for item in group)
        newest = [item for item in group if CORE.aware_utc(item["observed_at"]) == newest_time]
        if len(newest) != 1:
            diagnostics["ambiguous_latest_sessions"].append("/".join(key))
            continue
        selected.append(newest[0])

    selected.sort(key=lambda row: (row["provider"], row["runtime"], row["session_id"]))
    diagnostics["accepted_rows"] = len(accepted)
    diagnostics["selected_snapshots"] = len(selected)
    result = {
        "schema_version": "worktree-session-input.v0.5", "report_only": True,
        "action_capabilities": [], "authorization_effect": "none",
        "identity": {"stable_task_id": stable_task_id, "observed_as_of": CORE.utc_text(observed_as_of)},
        "snapshots": selected, "sources": sorted(sources, key=lambda item: item["source_ref"]), "diagnostics": diagnostics,
    }
    CORE.validate(result, "worktree-session-input.v0.5.json")
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stable-task-id", required=True)
    parser.add_argument("--observed-as-of", required=True)
    parser.add_argument("--input", action="append", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    result = collect([Path(item) for item in args.input], args.stable_task_id, args.observed_as_of)
    CORE.safe_write(Path(args.output).expanduser(), CORE.json_bytes(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
