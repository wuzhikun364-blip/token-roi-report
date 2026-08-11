#!/usr/bin/env python3
"""Create one explicit, local, report-only evidence archive. No raw telemetry copy."""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SAFE_ID = re.compile(r"^[A-Za-z0-9._-]+$")
ARCHIVE_FILES = ("normalized-input.json", "report.json", "report.md", "diagnostics.json")


def reject_symlink_path(path: Path) -> None:
    candidate = path.absolute()
    for component in (candidate, *candidate.parents):
        # Allow only OS-owned root aliases such as macOS /var and /tmp.
        if component.parent != Path("/") and component.is_symlink():
            raise ValueError(f"symlink path component is not allowed: {component}")


def renderer_module():
    path = Path(__file__).with_name("render-token-roi-report.py")
    spec = importlib.util.spec_from_file_location("token_roi_renderer_archive", path)
    if not spec or not spec.loader:
        raise RuntimeError("renderer unavailable")
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def json_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n").encode("utf-8")


def canonical_hash(value: dict[str, Any]) -> str:
    return sha256_bytes(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8"))


def load_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"), parse_constant=lambda token: (_ for _ in ()).throw(ValueError(f"non-finite JSON number: {token}")))
    if not isinstance(value, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return value


def archive(args: argparse.Namespace) -> tuple[Path, str]:
    if not SAFE_ID.fullmatch(args.report_run_id):
        raise ValueError("report_run_id may contain only letters, digits, dot, underscore, and hyphen")
    normalized_path = Path(args.normalized_input).expanduser().resolve(strict=True)
    report_json_path = Path(args.report_json).expanduser().resolve(strict=True)
    report_md_path = Path(args.report_markdown).expanduser().resolve(strict=True)
    normalized = load_json(normalized_path)
    report = load_json(report_json_path)
    renderer = renderer_module()
    renderer.validate_normalized(normalized)
    expected_report = renderer.render(normalized)
    renderer.validate_report(report)
    if report != expected_report:
        raise ValueError("report.json is not the deterministic derivation of normalized input")
    expected_markdown = renderer.markdown(expected_report).encode("utf-8")
    if report_md_path.read_bytes() != expected_markdown:
        raise ValueError("report.md is not bound to report.json by deterministic rendering")
    task_id = normalized.get("identity", {}).get("stable_task_id")
    if not isinstance(task_id, str) or not SAFE_ID.fullmatch(task_id):
        raise ValueError("stable_task_id is missing or unsafe for an archive path")
    if report.get("identity", {}).get("stable_task_id") != task_id:
        raise ValueError("normalized input and report stable_task_id differ")
    if normalized.get("report_only") is not True or report.get("report_only") is not True:
        raise ValueError("archive accepts report-only evidence only")
    created_at = args.created_at or datetime.now(timezone.utc).isoformat()
    try:
        created = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
        if created.tzinfo is None or created.utcoffset() is None:
            raise ValueError
    except ValueError as exc:
        raise ValueError("created_at must be ISO-8601") from exc
    requested_root = Path(args.archive_dir).expanduser()
    reject_symlink_path(requested_root)
    requested_root.mkdir(parents=True, exist_ok=True)
    archive_root = requested_root.resolve(strict=True)
    task_root = archive_root / task_id
    target = task_root / args.report_run_id
    if task_root.is_symlink():
        raise ValueError("stable_task_id archive path must not be a symlink")
    task_root.mkdir(parents=True, exist_ok=True)
    try:
        target.mkdir()
    except FileExistsError as exc:
        raise FileExistsError(f"archive already exists; refusing overwrite: {target}") from exc
    if target.is_symlink() or target.resolve().parent != task_root.resolve():
        raise ValueError("archive target escaped the explicit archive directory")

    payloads = {
        "normalized-input.json": json_bytes(normalized),
        "report.json": json_bytes(report),
        "report.md": expected_markdown,
        "diagnostics.json": json_bytes(normalized.get("diagnostics", {})),
    }
    for name, payload in payloads.items():
        (target / name).write_bytes(payload)
    adapters = sorted({(event.get("adapter_name", "unknown"), event.get("adapter_version", "unknown")) for event in normalized.get("events", [])})
    models = sorted({(event.get("provider", "unknown"), event.get("runtime", "unknown"), event.get("model_id", "unknown"), event.get("model_version", "unknown")) for event in normalized.get("events", [])})
    manifest: dict[str, Any] = {
        "archive_schema_version": "token-roi-archive-manifest.v0.8",
        "report_run_id": args.report_run_id, "stable_task_id": task_id, "created_at": created_at,
        "tool_version": "token-roi-report-candidate.v0.8",
        "report_only": True, "action_capabilities": [], "authorization_effect": "none",
        "files": {name: {"sha256": sha256_file(target / name), "size_bytes": (target / name).stat().st_size} for name in ARCHIVE_FILES},
        "source_evidence": [
            {key: source.get(key) for key in ("path", "sha256", "size_bytes", "mtime_ns", "collected_at")}
            for source in normalized.get("sources", [])
        ],
        "adapters": [{"adapter_name": name, "adapter_version": version} for name, version in adapters],
        "lineage_summary": [
            {"provider": provider, "runtime": runtime, "model_id": model_id, "model_version": version}
            for provider, runtime, model_id, version in models
        ],
        "completeness_unknown_conflict_diagnostics": normalized.get("diagnostics", {}),
        "raw_telemetry_copied": False,
    }
    manifest["manifest_payload_sha256"] = canonical_hash(manifest)
    renderer.validate_schema(manifest, "token-roi-archive-manifest.v0.8.json")
    manifest_bytes = json_bytes(manifest)
    (target / "manifest.json").write_bytes(manifest_bytes)
    return target, sha256_bytes(manifest_bytes)


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser()
    result.add_argument("--normalized-input", required=True)
    result.add_argument("--report-json", required=True)
    result.add_argument("--report-markdown", required=True)
    result.add_argument("--archive-dir", required=True)
    result.add_argument("--report-run-id", required=True)
    result.add_argument("--created-at")
    return result


def main() -> int:
    target, manifest_sha256 = archive(parser().parse_args())
    print(json.dumps({"archive": str(target), "manifest_sha256": manifest_sha256}, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
