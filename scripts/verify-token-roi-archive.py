#!/usr/bin/env python3
"""Read-only integrity verification for a Token ROI report archive."""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

EXPECTED_FILES = {"manifest.json", "normalized-input.json", "report.json", "report.md", "diagnostics.json"}
EXPECTED_MEMBERS = {"normalized-input.json", "report.json", "report.md", "diagnostics.json"}
SAFE_ID = re.compile(r"^[A-Za-z0-9._-]+$")


def aware_time(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.tzinfo is not None and parsed.utcoffset() is not None
    except ValueError:
        return False


def manifest_errors(manifest: Any) -> list[str]:
    if not isinstance(manifest, dict):
        return ["manifest must be an object"]
    required = {"archive_schema_version", "report_run_id", "stable_task_id", "created_at", "tool_version", "report_only", "action_capabilities", "authorization_effect", "files", "source_evidence", "adapters", "lineage_summary", "completeness_unknown_conflict_diagnostics", "raw_telemetry_copied"}
    errors: list[str] = []
    if set(manifest) != required:
        errors.append(f"manifest keys mismatch: {sorted(set(manifest) ^ required)}")
    if manifest.get("archive_schema_version") != "token-roi-archive-manifest.v0.4" or manifest.get("tool_version") != "token-roi-report-candidate.v0.4":
        errors.append("manifest schema/tool version mismatch")
    if manifest.get("report_only") is not True or manifest.get("action_capabilities") != [] or manifest.get("authorization_effect") != "none" or manifest.get("raw_telemetry_copied") is not False:
        errors.append("manifest report-only boundary mismatch")
    if not all(isinstance(manifest.get(key), str) and SAFE_ID.fullmatch(manifest[key]) for key in ("report_run_id", "stable_task_id")):
        errors.append("manifest IDs are missing or unsafe")
    if not aware_time(manifest.get("created_at")):
        errors.append("manifest created_at must be timezone-aware")
    files = manifest.get("files")
    if not isinstance(files, dict) or set(files) != EXPECTED_MEMBERS:
        errors.append("manifest.files must contain exactly the four archive members")
    else:
        for name, value in files.items():
            if not isinstance(value, dict) or set(value) != {"sha256", "size_bytes"} or not isinstance(value.get("sha256"), str) or not re.fullmatch(r"[0-9a-f]{64}", value["sha256"]) or not isinstance(value.get("size_bytes"), int) or value["size_bytes"] < 0:
                errors.append(f"invalid manifest file entry: {name}")
    for key in ("source_evidence", "adapters", "lineage_summary"):
        if not isinstance(manifest.get(key), list):
            errors.append(f"manifest {key} must be an array")
    if not isinstance(manifest.get("completeness_unknown_conflict_diagnostics"), dict):
        errors.append("manifest diagnostics must be an object")
    return errors


def renderer_module():
    path = Path(__file__).with_name("render-token-roi-report.py")
    spec = importlib.util.spec_from_file_location("token_roi_renderer_verify", path)
    if not spec or not spec.loader:
        raise RuntimeError("renderer unavailable")
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def canonical_hash(value: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()


def strict_load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"), parse_constant=lambda token: (_ for _ in ()).throw(ValueError(f"non-finite JSON number: {token}")))


def reject_symlink_path(path: Path) -> None:
    candidate = path.absolute()
    for component in (candidate, *candidate.parents):
        if component.parent != Path("/") and component.is_symlink():
            raise ValueError(f"archive path must not contain symlinks: {component}")


def verify(path: Path, expected_manifest_sha256: str | None) -> dict[str, Any]:
    errors: list[str] = []
    if not path.is_dir():
        return {"valid": False, "errors": ["archive directory does not exist"]}
    children = list(path.iterdir())
    names = {item.name for item in children}
    if names != EXPECTED_FILES:
        errors.append(f"archive file set mismatch: {sorted(names ^ EXPECTED_FILES)}")
    for item in children:
        if item.is_symlink() or not item.is_file():
            errors.append(f"archive member must be a regular non-symlink file: {item.name}")
    if not isinstance(expected_manifest_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", expected_manifest_sha256):
        errors.append("external expected manifest SHA256 trust anchor is required")
    elif (path / "manifest.json").is_file() and not (path / "manifest.json").is_symlink() and sha256_file(path / "manifest.json") != expected_manifest_sha256:
        errors.append("manifest SHA256 does not match external trust anchor")
    try:
        manifest = strict_load(path / "manifest.json")
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        return {"valid": False, "errors": [f"manifest unreadable: {exc}"]}
    renderer = renderer_module()
    try:
        renderer.validate_schema(manifest, "token-roi-archive-manifest.v0.4.json")
    except (OSError, json.JSONDecodeError, ValueError, TypeError, RuntimeError) as exc:
        errors.append(f"manifest schema validation failed: {exc}")
    if not isinstance(manifest, dict):
        errors.extend(manifest_errors(manifest))
        return {"valid": False, "errors": errors}
    payload_manifest = dict(manifest)
    stored_self_hash = payload_manifest.pop("manifest_payload_sha256", None)
    try:
        if stored_self_hash != canonical_hash(payload_manifest):
            errors.append("manifest payload hash mismatch")
    except (ValueError, TypeError) as exc:
        errors.append(f"manifest canonicalization failed: {exc}")
    manifest = payload_manifest
    errors.extend(manifest_errors(manifest))
    files = manifest.get("files")
    for name, expected in files.items() if isinstance(files, dict) else ():
        member = path / name
        if name not in EXPECTED_FILES - {"manifest.json"} or member.is_symlink() or not member.is_file():
            errors.append(f"unexpected or missing manifest member: {name}")
            continue
        if sha256_file(member) != expected.get("sha256") or member.stat().st_size != expected.get("size_bytes"):
            errors.append(f"archive member hash/size mismatch: {name}")
    try:
        normalized = strict_load(path / "normalized-input.json")
        report = strict_load(path / "report.json")
        diagnostics = strict_load(path / "diagnostics.json")
        renderer.validate_normalized(normalized)
        renderer.validate_report(report)
        expected_report = renderer.render(normalized)
        if report != expected_report:
            errors.append("report.json is not the deterministic derivation of normalized input")
        if (path / "report.md").read_text(encoding="utf-8") != renderer.markdown(expected_report):
            errors.append("report.md is not bound to report.json")
        if diagnostics != normalized.get("diagnostics"):
            errors.append("diagnostics.json does not match normalized input")
        if normalized.get("identity", {}).get("stable_task_id") != manifest.get("stable_task_id") or report.get("identity", {}).get("stable_task_id") != manifest.get("stable_task_id"):
            errors.append("stable_task_id drift between manifest, normalized input, and report")
        sources = [{key: source.get(key) for key in ("path", "sha256", "size_bytes", "mtime_ns", "collected_at")} for source in normalized.get("sources", [])]
        if sources != manifest.get("source_evidence"):
            errors.append("source evidence hash/reference drift")
        adapters = sorted({(event.get("adapter_name", "unknown"), event.get("adapter_version", "unknown")) for event in normalized.get("events", [])})
        recorded = sorted((item.get("adapter_name"), item.get("adapter_version")) for item in manifest.get("adapters", []))
        if adapters != recorded:
            errors.append("adapter version drift")
        lineage = sorted({(event.get("provider", "unknown"), event.get("runtime", "unknown"), event.get("model_id", "unknown"), event.get("model_version", "unknown")) for event in normalized.get("events", [])})
        recorded_lineage = sorted((item.get("provider"), item.get("runtime"), item.get("model_id"), item.get("model_version")) for item in manifest.get("lineage_summary", []))
        if lineage != recorded_lineage:
            errors.append("provider/runtime/model lineage summary drift")
        if manifest.get("completeness_unknown_conflict_diagnostics") != normalized.get("diagnostics"):
            errors.append("manifest completeness/unknown/conflict diagnostics drift")
    except (OSError, json.JSONDecodeError, AttributeError, ValueError, TypeError, RuntimeError) as exc:
        errors.append(f"archive payload validation failed: {exc}")
    return {"valid": not errors, "errors": errors}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", required=True)
    parser.add_argument("--expected-manifest-sha256", required=True)
    args = parser.parse_args()
    requested = Path(args.archive).expanduser()
    try:
        reject_symlink_path(requested)
        result = verify(requested.resolve(), args.expected_manifest_sha256)
    except (OSError, ValueError) as exc:
        result = {"valid": False, "errors": [str(exc)]}
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
