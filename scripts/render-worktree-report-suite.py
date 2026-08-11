#!/usr/bin/env python3
"""Create one immutable three-form worktree report suite and audit index."""
from __future__ import annotations

import argparse
import importlib.util
from pathlib import Path


def load_module(filename: str, name: str):
    path = Path(__file__).with_name(filename)
    spec = importlib.util.spec_from_file_location(name, path)
    if not spec or not spec.loader:
        raise RuntimeError(filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


CORE = load_module("worktree-stats-core.py", "worktree_stats_core_suite")
RENDERER = load_module("render-worktree-session-report.py", "worktree_stats_renderer_suite")
FORMS = ("report_log", "full", "session_short")


def file_record(path: Path) -> dict:
    return {"artifact_name": path.name, "sha256": CORE.sha256_file(path), "size_bytes": path.stat().st_size}


def create_suite(args: argparse.Namespace) -> tuple[Path, str]:
    normalized_path = Path(args.normalized_input).expanduser().resolve(strict=True)
    normalized = CORE.strict_load(normalized_path)
    CORE.validate(normalized, "worktree-session-input.v0.5.json")
    token_path = Path(args.token_roi_report).expanduser().resolve(strict=True) if args.token_roi_report else None
    reports = {
        form: RENDERER.render(normalized, token_path, form, args.language, args.report_trigger)
        for form in FORMS
    }
    family_ids = {report["audit_index"]["report_family_id"] for report in reports.values()}
    if len(family_ids) != 1:
        raise ValueError("three report forms do not share one report_family_id")
    family_id = family_ids.pop()
    full_hash = CORE.canonical_hash(reports["full"])
    log_index = reports["report_log"]["audit_index"]
    if log_index["paired_full_report_canonical_sha256"] != full_hash:
        raise ValueError("report_log does not bind the paired full report")
    if log_index["paired_full_report_artifact_name"] != reports["full"]["audit_index"]["current_artifact_name"]:
        raise ValueError("report_log paired full artifact name mismatch")

    target = Path(args.output_dir).expanduser()
    CORE.reject_symlink_path(target)
    if target.exists():
        raise FileExistsError(f"report suite directory already exists: {target}")
    target.mkdir(parents=True)
    normalized_out = target / "normalized-input.json"
    normalized_out.write_bytes(CORE.json_bytes(normalized))
    report_records = {}
    for form in FORMS:
        report = reports[form]
        json_path = target / report["audit_index"]["current_artifact_name"]
        markdown_path = json_path.with_suffix(".md")
        json_path.write_bytes(CORE.json_bytes(report))
        markdown_path.write_text(RENDERER.markdown(report), encoding="utf-8")
        report_records[form] = {
            "json": file_record(json_path),
            "markdown": file_record(markdown_path),
            "canonical_report_sha256": CORE.canonical_hash(report),
        }
    binding = reports["full"].get("token_roi_binding")
    index = {
        "schema_version": "worktree-report-suite-index.v0.7",
        "stable_task_id": normalized["identity"]["stable_task_id"],
        "observed_as_of": normalized["identity"]["observed_as_of"],
        "language": args.language,
        "report_trigger": args.report_trigger,
        "report_family_id": family_id,
        "report_only": True,
        "action_capabilities": [],
        "authorization_effect": "none",
        "normalized_input": file_record(normalized_out),
        "source_evidence_sha256": CORE.canonical_hash(normalized["sources"]),
        "token_roi_report_sha256": binding["report_sha256"] if binding else None,
        "reports": report_records,
    }
    CORE.validate(index, "worktree-report-suite-index.v0.7.json")
    index_path = target / "audit-index.json"
    index_path.write_bytes(CORE.json_bytes(index))
    return target, CORE.sha256_file(index_path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--normalized-input", required=True)
    parser.add_argument("--token-roi-report")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--language", choices=RENDERER.LANGUAGES, default="zh-CN")
    parser.add_argument("--report-trigger", choices=RENDERER.REPORT_TRIGGERS, default="manual")
    target, digest = create_suite(parser.parse_args())
    print(CORE.json_bytes({"report_suite": str(target), "audit_index_sha256": digest}).decode().strip())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
