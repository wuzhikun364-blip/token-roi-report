#!/usr/bin/env python3
"""Shared deterministic helpers for report-only worktree/session statistics."""
from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

ROOT = Path(__file__).resolve().parents[1]
SAFE_ID = re.compile(r"^[A-Za-z0-9._-]+$")


def strict_load(path: Path) -> Any:
    return json.loads(
        path.read_text(encoding="utf-8"),
        parse_constant=lambda token: (_ for _ in ()).throw(ValueError(f"non-finite JSON number: {token}")),
    )


def finite_tree(value: Any, location: str = "$") -> None:
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError(f"non-finite number at {location}")
    if isinstance(value, dict):
        for key, child in value.items():
            finite_tree(child, f"{location}/{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            finite_tree(child, f"{location}/{index}")


def validate(value: Any, schema_name: str) -> None:
    finite_tree(value)
    schema = strict_load(ROOT / "schemas" / schema_name)
    registry = Registry()
    for schema_path in sorted((ROOT / "schemas").glob("*.json")):
        local_schema = strict_load(schema_path)
        resource = Resource.from_contents(local_schema)
        registry = registry.with_resource(schema_path.name, resource)
        if isinstance(local_schema.get("$id"), str):
            registry = registry.with_resource(local_schema["$id"], resource)
    errors = sorted(
        Draft202012Validator(schema, registry=registry, format_checker=FormatChecker()).iter_errors(value),
        key=lambda error: list(error.path),
    )
    if errors:
        error = errors[0]
        location = "/".join(str(part) for part in error.path) or "$"
        raise ValueError(f"{schema_name} {location}: {error.message}")


def aware_utc(value: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError("timestamp must be a string")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("timestamp must include timezone")
    return parsed.astimezone(timezone.utc)


def utc_text(value: str) -> str:
    return aware_utc(value).isoformat().replace("+00:00", "Z")


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def json_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n").encode("utf-8")


def canonical_hash(value: Any) -> str:
    return sha256_bytes(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8"))


def reject_symlink_path(path: Path) -> None:
    candidate = path.absolute()
    for component in (candidate, *candidate.parents):
        if component.parent != Path("/") and component.is_symlink():
            raise ValueError(f"symlink path component is not allowed: {component}")


def safe_write(path: Path, payload: bytes) -> None:
    reject_symlink_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and (path.is_symlink() or not path.is_file()):
        raise ValueError(f"output must be a regular file: {path}")
    path.write_bytes(payload)


def metric(value: int | None, state: str, reason: str | None = None, known_sum: int | None = None) -> dict[str, Any]:
    return {"value": value, "known_sum": value if known_sum is None else known_sum, "state": state, "unit": "count", "reason": reason}


def unknown_metric(reason: str, known_sum: int = 0) -> dict[str, Any]:
    return metric(None, "unknown", reason, known_sum)
