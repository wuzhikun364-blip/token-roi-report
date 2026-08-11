#!/usr/bin/env python3
"""Verify worktree/session report artifact hashes, schemas and derivation."""
from __future__ import annotations

import argparse
import importlib.util
import re
from pathlib import Path


def load_module(filename: str, name: str):
    path = Path(__file__).with_name(filename); spec = importlib.util.spec_from_file_location(name, path)
    if not spec or not spec.loader: raise RuntimeError(filename)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module); return module


CORE = load_module("worktree-stats-core.py", "worktree_stats_core_verify")
RENDERER = load_module("render-worktree-session-report.py", "worktree_stats_renderer_verify")
EXPECTED = {"manifest.json", "normalized-input.json", "report.json", "report.md", "diagnostics.json"}
MEMBERS = EXPECTED - {"manifest.json"}


def verify(path: Path, anchor: str, token_path: Path | None) -> dict:
    errors = []
    if not path.is_dir(): return {"valid": False, "errors": ["archive directory does not exist"]}
    children = list(path.iterdir())
    if {item.name for item in children} != EXPECTED: errors.append("archive members must be exact")
    if any(item.is_symlink() or not item.is_file() for item in children): errors.append("archive members must be regular non-symlink files")
    if not re.fullmatch(r"[0-9a-f]{64}", anchor or ""): errors.append("external manifest SHA256 anchor is required")
    elif (path / "manifest.json").is_file() and CORE.sha256_file(path / "manifest.json") != anchor: errors.append("manifest external anchor mismatch")
    try:
        manifest = CORE.strict_load(path / "manifest.json"); CORE.validate(manifest, "worktree-session-archive-manifest.v0.7.json")
        payload = dict(manifest); stored = payload.pop("manifest_payload_sha256")
        if stored != CORE.canonical_hash(payload): errors.append("manifest payload hash mismatch")
        if set(manifest["files"]) != MEMBERS: errors.append("manifest file set mismatch")
        for name, expected in manifest["files"].items():
            member = path / name
            if not member.is_file() or member.is_symlink() or CORE.sha256_file(member) != expected["sha256"] or member.stat().st_size != expected["size_bytes"]: errors.append(f"member hash/size mismatch: {name}")
        normalized = CORE.strict_load(path / "normalized-input.json"); report = CORE.strict_load(path / "report.json"); diagnostics = CORE.strict_load(path / "diagnostics.json")
        presentation = report["presentation"]
        expected_report = RENDERER.render(normalized, token_path, presentation["report_form"], presentation["language"], presentation["report_trigger"])
        if report != expected_report: errors.append("report deterministic derivation mismatch")
        if (path / "report.md").read_text(encoding="utf-8") != RENDERER.markdown(expected_report): errors.append("report Markdown binding mismatch")
        if diagnostics != normalized["diagnostics"]: errors.append("diagnostics mismatch")
        if manifest["stable_task_id"] != normalized["identity"]["stable_task_id"]: errors.append("stable task drift")
        if manifest["source_evidence"] != normalized["sources"]: errors.append("source evidence drift")
        if manifest["report_form"] != presentation["report_form"] or manifest["language"] != presentation["language"]: errors.append("presentation metadata drift")
        if manifest["report_trigger"] != presentation["report_trigger"]: errors.append("report trigger drift")
        if manifest["report_family_id"] != report["audit_index"]["report_family_id"]: errors.append("report family index drift")
        if manifest["paired_full_report_canonical_sha256"] != report["audit_index"]["paired_full_report_canonical_sha256"]: errors.append("paired full report hash drift")
        if manifest["current_artifact_name"] != report["audit_index"]["current_artifact_name"] or manifest["paired_full_report_artifact_name"] != report["audit_index"]["paired_full_report_artifact_name"]: errors.append("report artifact index drift")
        binding = report.get("token_roi_binding"); expected_token_hash = binding["report_sha256"] if binding else None
        if manifest["token_roi_report_sha256"] != expected_token_hash: errors.append("Token ROI binding hash drift")
    except Exception as exc:
        errors.append(f"archive validation failed: {exc}")
    return {"valid": not errors, "errors": errors}


def main() -> int:
    parser = argparse.ArgumentParser(); parser.add_argument("--archive", required=True); parser.add_argument("--expected-manifest-sha256", required=True); parser.add_argument("--token-roi-report")
    args = parser.parse_args(); requested = Path(args.archive).expanduser()
    try:
        CORE.reject_symlink_path(requested); result = verify(requested.resolve(), args.expected_manifest_sha256, Path(args.token_roi_report) if args.token_roi_report else None)
    except Exception as exc: result = {"valid": False, "errors": [str(exc)]}
    print(CORE.json_bytes(result).decode().strip()); return 0 if result["valid"] else 1


if __name__ == "__main__": raise SystemExit(main())
