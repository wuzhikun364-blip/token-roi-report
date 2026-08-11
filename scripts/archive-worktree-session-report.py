#!/usr/bin/env python3
"""Create an immutable, explicit worktree/session report artifact."""
from __future__ import annotations

import argparse
import importlib.util
from datetime import datetime, timezone
from pathlib import Path


def load_module(filename: str, name: str):
    path = Path(__file__).with_name(filename)
    spec = importlib.util.spec_from_file_location(name, path)
    if not spec or not spec.loader: raise RuntimeError(filename)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module); return module


CORE = load_module("worktree-stats-core.py", "worktree_stats_core_archive")
RENDERER = load_module("render-worktree-session-report.py", "worktree_stats_renderer_archive")
MEMBERS = ("normalized-input.json", "report.json", "report.md", "diagnostics.json")


def archive(args: argparse.Namespace) -> tuple[Path, str]:
    if not CORE.SAFE_ID.fullmatch(args.artifact_run_id): raise ValueError("unsafe artifact_run_id")
    normalized = CORE.strict_load(Path(args.normalized_input).expanduser().resolve(strict=True))
    report = CORE.strict_load(Path(args.report_json).expanduser().resolve(strict=True))
    CORE.validate(report, "worktree-session-report.v0.8.json")
    token_path = Path(args.token_roi_report) if args.token_roi_report else None
    presentation = report["presentation"]
    expected = RENDERER.render(normalized, token_path, presentation["report_form"], presentation["language"], presentation["report_trigger"])
    if report != expected: raise ValueError("report.json is not the deterministic normalized-input derivation")
    expected_md = RENDERER.markdown(expected).encode("utf-8")
    if Path(args.report_markdown).expanduser().resolve(strict=True).read_bytes() != expected_md: raise ValueError("report.md binding mismatch")
    task_id = normalized["identity"]["stable_task_id"]
    if not CORE.SAFE_ID.fullmatch(task_id): raise ValueError("unsafe stable_task_id")
    created_at = CORE.utc_text(args.created_at or datetime.now(timezone.utc).isoformat())
    root = Path(args.archive_dir).expanduser(); CORE.reject_symlink_path(root); root.mkdir(parents=True, exist_ok=True)
    task_root = root.resolve(strict=True) / task_id; task_root.mkdir(parents=True, exist_ok=True)
    target = task_root / args.artifact_run_id
    if task_root.is_symlink(): raise ValueError("task archive path must not be a symlink")
    target.mkdir()
    payloads = {"normalized-input.json": CORE.json_bytes(normalized), "report.json": CORE.json_bytes(report), "report.md": expected_md, "diagnostics.json": CORE.json_bytes(normalized["diagnostics"])}
    for name, payload in payloads.items(): (target / name).write_bytes(payload)
    binding = report.get("token_roi_binding")
    manifest = {
        "archive_schema_version": "worktree-session-archive-manifest.v0.8", "artifact_run_id": args.artifact_run_id,
        "stable_task_id": task_id, "created_at": created_at, "tool_version": "token-roi-report-candidate.v0.8",
        "report_only": True, "action_capabilities": [], "authorization_effect": "none",
        "report_form": presentation["report_form"], "language": presentation["language"], "report_trigger": presentation["report_trigger"],
        "report_family_id": report["audit_index"]["report_family_id"],
        "current_artifact_name": report["audit_index"]["current_artifact_name"],
        "paired_full_report_artifact_name": report["audit_index"]["paired_full_report_artifact_name"],
        "paired_full_report_canonical_sha256": report["audit_index"]["paired_full_report_canonical_sha256"],
        "files": {name: {"sha256": CORE.sha256_file(target / name), "size_bytes": (target / name).stat().st_size} for name in MEMBERS},
        "source_evidence": normalized["sources"], "token_roi_report_sha256": binding["report_sha256"] if binding else None,
        "raw_snapshots_copied": False,
    }
    manifest["manifest_payload_sha256"] = CORE.canonical_hash(manifest)
    CORE.validate(manifest, "worktree-session-archive-manifest.v0.8.json")
    payload = CORE.json_bytes(manifest); (target / "manifest.json").write_bytes(payload)
    return target, CORE.sha256_bytes(payload)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--normalized-input", required=True); parser.add_argument("--report-json", required=True); parser.add_argument("--report-markdown", required=True)
    parser.add_argument("--token-roi-report"); parser.add_argument("--archive-dir", required=True); parser.add_argument("--artifact-run-id", required=True); parser.add_argument("--created-at")
    target, digest = archive(parser.parse_args()); print(CORE.json_bytes({"archive": str(target), "manifest_sha256": digest}).decode().strip()); return 0


if __name__ == "__main__": raise SystemExit(main())
