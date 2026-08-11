#!/usr/bin/env python3
"""Validate checked-in candidate examples against the published JSON Schemas."""
from __future__ import annotations

import json
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

ROOT = Path(__file__).resolve().parents[1]


def validate(schema_name: str, paths: list[Path]) -> None:
    schema = json.loads((ROOT / "schemas" / schema_name).read_text(encoding="utf-8"))
    registry = Registry()
    for schema_path in sorted((ROOT / "schemas").glob("*.json")):
        local_schema = json.loads(schema_path.read_text(encoding="utf-8"))
        resource = Resource.from_contents(local_schema)
        registry = registry.with_resource(schema_path.name, resource)
        if isinstance(local_schema.get("$id"), str):
            registry = registry.with_resource(local_schema["$id"], resource)
    validator = Draft202012Validator(schema, registry=registry, format_checker=FormatChecker())
    for path in paths:
        value = json.loads(path.read_text(encoding="utf-8"))
        errors = sorted(validator.iter_errors(value), key=lambda error: list(error.absolute_path))
        if errors:
            details = "\n".join(f"{path}: {list(error.absolute_path)}: {error.message}" for error in errors)
            raise SystemExit(details)
        print(f"VALID {schema_name}: {path.relative_to(ROOT)}")


def main() -> int:
    validate("token-roi-input.v0.4.json", sorted(path for path in (ROOT / "examples").glob("*.normalized.json") if not path.name.startswith("worktree-")))
    validate("token-roi-report.v0.8.json", sorted(path for path in (ROOT / "examples").glob("*.report.json") if not path.name.startswith("worktree-")))
    manifests = sorted((ROOT / "examples" / "archive").glob("*/*/manifest.json"))
    if manifests:
        validate("token-roi-archive-manifest.v0.8.json", manifests)
    legacy_manifests = sorted((ROOT / "examples" / "legacy-token-archive").glob("*/*/manifest.json"))
    if legacy_manifests:
        validate("token-roi-archive-manifest.v0.4.json", legacy_manifests)
    worktree_normalized = ROOT / "examples" / "worktree-session.normalized.json"
    if worktree_normalized.exists():
        validate("worktree-session-input.v0.5.json", [worktree_normalized])
    worktree_reports = sorted(
        path for path in (ROOT / "examples").glob("worktree-session.*.json")
        if path.name != "worktree-session.normalized.json"
    )
    if worktree_reports:
        validate("worktree-session-report.v0.8.json", worktree_reports)
    suite_indexes = sorted((ROOT / "examples" / "report-suites").glob("*/audit-index.json"))
    if suite_indexes:
        validate("worktree-report-suite-index.v0.8.json", suite_indexes)
    suite_reports = sorted((ROOT / "examples" / "report-suites").glob("*/*.json"))
    suite_reports = [path for path in suite_reports if path.name not in {"audit-index.json", "normalized-input.json"}]
    if suite_reports:
        validate("worktree-session-report.v0.8.json", suite_reports)
    suite_inputs = sorted((ROOT / "examples" / "report-suites").glob("*/normalized-input.json"))
    if suite_inputs:
        validate("worktree-session-input.v0.5.json", suite_inputs)
    worktree_manifests = sorted((ROOT / "examples" / "worktree-session-archive").glob("*/*/manifest.json"))
    if worktree_manifests:
        validate("worktree-session-archive-manifest.v0.8.json", worktree_manifests)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
