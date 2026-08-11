#!/usr/bin/env python3
"""Verify a three-form worktree report suite against an external index anchor."""
from __future__ import annotations

import argparse
import importlib.util
import re
from pathlib import Path


def load_module(filename: str, name: str):
    path = Path(__file__).with_name(filename)
    spec = importlib.util.spec_from_file_location(name, path)
    if not spec or not spec.loader:
        raise RuntimeError(filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


CORE = load_module("worktree-stats-core.py", "worktree_stats_core_suite_verify")
RENDERER = load_module("render-worktree-session-report.py", "worktree_stats_renderer_suite_verify")
FORMS = ("report_log", "full", "session_short")


def verify(path: Path, anchor: str, token_path: Path | None) -> dict:
    errors: list[str] = []
    try:
        if not path.is_dir():
            return {"valid": False, "errors": ["report suite directory does not exist"]}
        index_path = path / "audit-index.json"
        if not re.fullmatch(r"[0-9a-f]{64}", anchor or ""):
            errors.append("external audit index SHA256 anchor is required")
        elif not index_path.is_file() or CORE.sha256_file(index_path) != anchor:
            errors.append("audit index external anchor mismatch")
        index = CORE.strict_load(index_path)
        CORE.validate(index, "worktree-report-suite-index.v0.8.json")
        expected_names = {"audit-index.json", index["normalized_input"]["artifact_name"]}
        for record in index["reports"].values():
            expected_names.add(record["json"]["artifact_name"])
            expected_names.add(record["markdown"]["artifact_name"])
        children = list(path.iterdir())
        if {child.name for child in children} != expected_names:
            errors.append("report suite members must be exact")
        if any(child.is_symlink() or not child.is_file() for child in children):
            errors.append("report suite members must be regular non-symlink files")
        normalized_path = path / index["normalized_input"]["artifact_name"]
        normalized = CORE.strict_load(normalized_path)
        CORE.validate(normalized, "worktree-session-input.v0.5.json")
        if CORE.sha256_file(normalized_path) != index["normalized_input"]["sha256"] or normalized_path.stat().st_size != index["normalized_input"]["size_bytes"]:
            errors.append("normalized input hash/size mismatch")
        if index["stable_task_id"] != normalized["identity"]["stable_task_id"] or index["observed_as_of"] != normalized["identity"]["observed_as_of"]:
            errors.append("suite identity drift")
        if index["source_evidence_sha256"] != CORE.canonical_hash(normalized["sources"]):
            errors.append("source evidence hash drift")
        reports = {}
        for form in FORMS:
            record = index["reports"][form]
            json_path = path / record["json"]["artifact_name"]
            markdown_path = path / record["markdown"]["artifact_name"]
            for member_path, member_record in ((json_path, record["json"]), (markdown_path, record["markdown"])):
                if not member_path.is_file() or member_path.is_symlink() or CORE.sha256_file(member_path) != member_record["sha256"] or member_path.stat().st_size != member_record["size_bytes"]:
                    errors.append(f"member hash/size mismatch: {member_path.name}")
            report = CORE.strict_load(json_path)
            CORE.validate(report, "worktree-session-report.v0.8.json")
            declared_json_name = report["audit_index"]["current_artifact_name"]
            declared_markdown_name = Path(declared_json_name).with_suffix(".md").name
            if record["json"]["artifact_name"] != declared_json_name:
                errors.append(f"{form} index artifact name does not match report declaration")
            if record["markdown"]["artifact_name"] != declared_markdown_name:
                errors.append(f"{form} Markdown artifact name does not match report declaration")
            expected = RENDERER.render(normalized, token_path, form, index["language"], index["report_trigger"])
            if report != expected:
                errors.append(f"{form} deterministic derivation mismatch")
            if markdown_path.read_text(encoding="utf-8") != RENDERER.markdown(expected):
                errors.append(f"{form} Markdown binding mismatch")
            if record["canonical_report_sha256"] != CORE.canonical_hash(report):
                errors.append(f"{form} canonical report hash mismatch")
            reports[form] = report
        family_ids = {report["audit_index"]["report_family_id"] for report in reports.values()}
        if family_ids != {index["report_family_id"]}:
            errors.append("report family drift")
        full_hash = CORE.canonical_hash(reports["full"])
        if reports["report_log"]["audit_index"]["paired_full_report_canonical_sha256"] != full_hash:
            errors.append("report_log paired full hash mismatch")
        if reports["report_log"]["audit_index"]["paired_full_report_artifact_name"] != reports["full"]["audit_index"]["current_artifact_name"]:
            errors.append("report_log paired full artifact mismatch")
        paired_full_name = reports["report_log"]["audit_index"]["paired_full_report_artifact_name"]
        if paired_full_name != index["reports"]["full"]["json"]["artifact_name"] or not (path / paired_full_name).is_file():
            errors.append("report_log paired full artifact is not the indexed suite member")
        binding = reports["full"].get("token_roi_binding")
        expected_token_hash = binding["report_sha256"] if binding else None
        if index["token_roi_report_sha256"] != expected_token_hash:
            errors.append("Token ROI binding hash drift")
    except Exception as exc:
        errors.append(f"report suite validation failed: {exc}")
    return {"valid": not errors, "errors": errors}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--report-suite", required=True)
    parser.add_argument("--expected-index-sha256", required=True)
    parser.add_argument("--token-roi-report")
    args = parser.parse_args()
    requested = Path(args.report_suite).expanduser()
    try:
        CORE.reject_symlink_path(requested)
        token_path = Path(args.token_roi_report).expanduser().resolve(strict=True) if args.token_roi_report else None
        result = verify(requested.resolve(), args.expected_index_sha256, token_path)
    except Exception as exc:
        result = {"valid": False, "errors": [str(exc)]}
    print(CORE.json_bytes(result).decode().strip())
    return 0 if result["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
