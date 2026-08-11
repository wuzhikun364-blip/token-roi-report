#!/usr/bin/env python3
"""Normalize explicit local lifecycle evidence for a report-only Token ROI report.

Standard-library only. No network, model, task, hook, process, or control-plane access.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

METRICS = ("input_tokens", "cached_input_tokens", "output_tokens")
STATES = {"measured", "derived", "estimated", "unknown"}
CATEGORIES = (
    "manager", "worker", "development", "testing", "audit", "verification",
    "rework", "coordination", "context", "handoff", "bootstrap", "artifact_reread",
)
RECEIPT_KINDS = {
    "checkpoint", "handoff", "bootstrap", "artifact_read", "artifact_reread",
    "test", "testing", "audit", "verification", "four_axis", "business_acceptance",
}
BILL_KINDS = {"billing", "bill", "invoice"}
PRICE_KINDS = {"pricing_catalog", "pricing_record"}
CAPABILITY_KINDS = {"capability_profile"}
USAGE_KINDS = {"lifecycle_event", "lifecycle_report", "session_token_report", "model_usage", "run_usage"}


def reject_symlink_path(path: Path) -> None:
    candidate = path.absolute()
    for component in (candidate, *candidate.parents):
        # macOS exposes /var and /tmp as root-level compatibility symlinks.
        # They are OS-owned aliases; reject symlinks below that boundary.
        if component.parent != Path("/") and component.is_symlink():
            raise ValueError(f"symlink path component is not allowed: {component}")


def read_records(path: Path) -> list[dict[str, Any]]:
    text = path.read_text(encoding="utf-8")
    try:
        value = json.loads(text)
        if isinstance(value, list):
            return [x for x in value if isinstance(x, dict)]
        return [value] if isinstance(value, dict) else []
    except json.JSONDecodeError:
        rows: list[dict[str, Any]] = []
        for number, line in enumerate(text.splitlines(), 1):
            if not line.strip():
                continue
            try:
                value = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path}:{number}: invalid JSONL") from exc
            if isinstance(value, dict):
                rows.append(value)
        return rows


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def finite_nonnegative_number(value: Any) -> int | float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(float(value)) or value < 0:
        return None
    return value


def token_value(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def iso_time(value: Any) -> str | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            return None
    except (ValueError, TypeError):
        return None
    return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def parsed_time(value: Any) -> datetime | None:
    normalized = iso_time(value)
    return datetime.fromisoformat(normalized.replace("Z", "+00:00")) if normalized else None


def row_task_id(row: dict[str, Any]) -> str | None:
    """Return only an explicit economic task allocation.

    Provider-native task/issue fields remain available in source evidence, but
    are not authoritative allocation evidence and must never be promoted here.
    """
    allocation = row.get("task_allocation")
    if isinstance(allocation, dict) and allocation.get("stable_task_id"):
        return str(allocation["stable_task_id"])
    return None


def evidence_kind(row: dict[str, Any]) -> str:
    schema = str(row.get("schema") or row.get("schema_version") or "")
    explicit = str(row.get("evidence_type") or row.get("type") or "")
    if "lifecycle-usage-envelope" in schema or schema in {"token-roi-lifecycle-evidence.v0.2", "token-roi-lifecycle-evidence.v0.3", "token-roi-lifecycle-evidence.v0.4"}:
        return "lifecycle_event"
    if schema == "wu.lifecycle-usage-report.v1" and isinstance(row.get("lifecycle_total"), dict):
        return "lifecycle_report"
    if explicit in BILL_KINDS | PRICE_KINDS | RECEIPT_KINDS | CAPABILITY_KINDS:
        return explicit
    if row.get("report_type") == "session-token-report" or isinstance(row.get("session"), dict):
        return "session_token_report"
    if row.get("provider") == "claude" and (row.get("usage") is not None or row.get("message") is not None):
        return "model_usage"
    if row.get("provider") == "multica" and (row.get("run") is not None or row.get("task") is not None):
        return "run_usage"
    if explicit in {"model_turn", "run", "usage", "model_usage", "run_usage"}:
        return "model_usage"
    return explicit or "unknown"


def infer_adapter(row: dict[str, Any]) -> tuple[str, str, str]:
    schema = str(row.get("schema") or row.get("schema_version") or "")
    provider = str(row.get("provider") or "").lower()
    if schema in {"token-roi-lifecycle-evidence.v0.2", "token-roi-lifecycle-evidence.v0.3", "token-roi-lifecycle-evidence.v0.4"}:
        return "generic-json-contract", "0.3", provider or "unknown"
    if "wu.lifecycle" in schema or row.get("report_type") == "session-token-report" or "codex" in provider:
        return "codex-lifecycle-contract", "0.3", provider or "codex"
    if provider in {"claude", "claude-code", "anthropic"}:
        return "claude-code-contract", "0.3", "claude"
    if provider == "multica" or row.get("issue") is not None:
        return "multica-contract", "0.3", "multica"
    if provider in {"k3", "mimo", "openhands"}:
        return f"{provider}-explicit-contract", "0.3", provider
    return "generic-json-contract", "0.3", provider or "unknown"


def raw_usage(row: dict[str, Any], kind: str, adapter: str) -> tuple[dict[str, Any], dict[str, str | None], dict[str, Any]]:
    raw = row.get("usage") or row.get("total_usage") or row.get("tokens") or {}
    if kind == "lifecycle_report":
        summary = (row.get("lifecycle_total") or {}).get("usage") or {}
        raw = {name: (summary.get(name) or {}).get("total") for name in ("input_tokens", "cache_input_tokens", "output_tokens")}
    session = row.get("session") if isinstance(row.get("session"), dict) else {}
    if kind == "session_token_report" and "session_total_input_tokens" in session:
        raw = {
            "input_tokens": session.get("session_total_input_tokens"),
            "cached_input_tokens": session.get("session_cached_input_tokens"),
            "output_tokens": session.get("session_output_tokens"),
        }
    if adapter.startswith("claude-code") and isinstance(row.get("message"), dict):
        raw = row["message"].get("usage") or raw
    if not isinstance(raw, dict):
        raw = {}
    aliases = {
        "input_tokens": ("input_tokens", "input"),
        "cached_input_tokens": ("cached_input_tokens", "cache_input_tokens", "cache_read_input_tokens", "cached"),
        "output_tokens": ("output_tokens", "output"),
    }
    values: dict[str, Any] = {}
    states: dict[str, str | None] = {}
    used: set[str] = set()
    for metric, names in aliases.items():
        value = None
        for name in names:
            if name in raw:
                used.add(name)
                observation = raw[name]
                if isinstance(observation, dict) and set(observation) >= {"value", "state"}:
                    value = observation.get("value")
                    explicit_state = str(observation.get("state") or "").lower()
                    states[metric] = explicit_state if explicit_state in STATES else None
                else:
                    value = observation
                break
        values[metric] = value
        states.setdefault(metric, None)
    return values, states, {key: value for key, value in raw.items() if key not in used}


def normalize_state(row: dict[str, Any], values: dict[str, Any]) -> str:
    raw = str(row.get("evidence_state") or row.get("usage_state") or row.get("usage_observation") or "").lower()
    mapping = {
        "runtime_counter": "measured", "provider_terminal_event": "measured",
        "provider_event": "measured", "direct": "measured",
    }
    state = mapping.get(raw, raw)
    if state not in STATES:
        state = "measured" if any(token_value(v) is not None for v in values.values()) else "unknown"
    if not any(token_value(v) is not None for v in values.values()):
        return "unknown"
    return state


def normalize_event(row: dict[str, Any], source: dict[str, Any], index: int) -> dict[str, Any]:
    kind = evidence_kind(row)
    adapter, adapter_version, provider = infer_adapter(row)
    values, metric_states, provider_specific = raw_usage(row, kind, adapter)
    event_state = normalize_state(row, values)
    usage: dict[str, dict[str, Any]] = {}
    for name in METRICS:
        value = token_value(values[name])
        state = metric_states[name] or event_state
        if value is None or state == "unknown":
            usage[name] = {"value": None, "state": "unknown"}
        else:
            usage[name] = {"value": value, "state": state}
    usage_states = {observation["state"] for observation in usage.values()}
    event_state = (
        "unknown" if "unknown" in usage_states else
        "estimated" if "estimated" in usage_states else
        "derived" if "derived" in usage_states else
        "measured"
    )
    session = row.get("session") if isinstance(row.get("session"), dict) else {}
    lineage = session.get("session_lineage") if isinstance(session.get("session_lineage"), dict) else {}
    run = row.get("run") if isinstance(row.get("run"), dict) else {}
    task = row.get("task") if isinstance(row.get("task"), dict) else {}
    runtimes = row.get("runtimes") if isinstance(row.get("runtimes"), list) else []
    runtime = str(row.get("runtime") or row.get("runtime_name") or ("codex" if adapter == "codex-lifecycle" else provider))
    session_id = str(row.get("session_id") or row.get("runtime_id") or session.get("session_id") or session.get("id") or lineage.get("session_id") or lineage.get("rollout_session_id") or run.get("id") or task.get("id") or (runtimes[0] if runtimes else f"source:{source['sha256']}"))
    role = str(row.get("agent_role") or row.get("role") or session.get("agent_role") or "unknown")
    lineage_type = str(row.get("lineage_type") or ("fork" if row.get("forked_from_id") or lineage.get("forked_from_id") else "subagent" if row.get("subagent") or session.get("is_subagent") else "root"))
    stage = str(row.get("stage") or row.get("phase") or row.get("activity") or "unknown")
    event_kind = str(row.get("event_kind") or kind)
    categories: list[str] = []
    if role in {"manager", "worker"}:
        categories.append(role)
    activity_map = {"implementation":"development", "test":"testing", "verify":"verification", "compact":"context", "artifact_read":"artifact_reread"}
    for candidate in (stage, event_kind):
        category = activity_map.get(candidate, candidate)
        if category in CATEGORIES:
            categories.append(category)
    identity = str(row.get("provider_global_event_id") or row.get("source_event_id") or row.get("event_id") or f"{source['sha256']}#{index}")
    semantics = str(row.get("usage_semantics") or ("terminal_total" if kind in {"lifecycle_report", "session_token_report"} else "event_delta"))
    if semantics not in {"event_delta", "cumulative_counter", "terminal_total"}:
        semantics = "event_delta"
    attribution_scope = row.get("usage_attribution_scope")
    if attribution_scope not in {"event_dimensions", "counter_domain", "unknown"}:
        attribution_scope = "event_dimensions" if semantics == "event_delta" else "unknown"
    model_id = row.get("model_id") or row.get("model") or session.get("model_id") or session.get("model") or "unknown"
    model_version = row.get("model_version") or row.get("model_snapshot") or row.get("snapshot") or session.get("model_version") or "unknown"
    return {
        "event_id": identity,
        "model_call_id": str(row.get("model_call_id") or identity),
        "source_event_id": str(row.get("source_event_id") or row.get("event_id") or identity),
        "stable_task_id": row_task_id(row),
        "provider": provider,
        "runtime": runtime,
        "agent_role": role,
        "model_id": str(model_id),
        "model_version": str(model_version),
        "service_tier": str(row.get("service_tier") or "unknown"),
        "reasoning_effort": str(row.get("reasoning_effort") or "unknown"),
        "inference_profile": str(row.get("inference_profile") or "unknown"),
        "endpoint": str(row.get("endpoint") or "unknown"),
        "batch_mode": str(row.get("batch_mode") or "unknown"),
        "region": str(row.get("region") or "unknown"),
        "session_id": session_id,
        "parent_session_id": row.get("parent_session_id") or session.get("parent_session_id") or lineage.get("parent_session_id"),
        "forked_from_id": row.get("forked_from_id") or session.get("forked_from_id") or lineage.get("forked_from_id"),
        "lineage_type": lineage_type,
        "stage": stage,
        "event_kind": event_kind,
        "categories": sorted(set(categories)),
        "usage_semantics": semantics,
        "usage_attribution_scope": attribution_scope,
        "bucket_semantics": str(row.get("bucket_semantics") or "unknown") if row.get("bucket_semantics") in {"input_excludes_cached", "input_includes_cached"} else "unknown",
        "bucket_semantics_version": str(row.get("bucket_semantics_version") or "unknown"),
        "bucket_semantics_source": str(row.get("bucket_semantics_source") or "unknown"),
        "usage": usage,
        "evidence_state": event_state,
        "provider_specific_usage": provider_specific,
        "counter_sequence": token_value(row.get("counter_sequence")),
        "counter_reset_id": row.get("counter_reset_id"),
        "counter_domain_id": row.get("counter_domain_id"),
        "terminal_snapshot_id": row.get("terminal_snapshot_id"),
        "terminal_snapshot_sequence": token_value(row.get("terminal_snapshot_sequence")),
        "counter_reset_detected": False,
        "counter_ambiguity": semantics == "cumulative_counter" and row.get("counter_sequence") is None,
        "occurred_at": iso_time(row.get("occurred_at") or row.get("timestamp")),
        "adapter_name": adapter,
        "adapter_version": adapter_version,
        "adapter_maturity": "generic_contract",
        "source": {"path_or_uri": source["path"], "sha256": source["sha256"], "collected_at": source["collected_at"], "record_index": index},
    }


def normalize_bill(row: dict[str, Any], source: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    if evidence_kind(row) not in BILL_KINDS:
        return None, None
    required = ("bill_id", "billing_source", "pricing_version", "period_start", "period_end", "currency", "amount")
    missing = [key for key in required if row.get(key) is None]
    amount = finite_nonnegative_number(row.get("amount"))
    allocation = row.get("task_allocation")
    task_id = row_task_id(row)
    nonempty = all(isinstance(row.get(key), str) and bool(row[key].strip()) for key in ("bill_id", "billing_source", "pricing_version", "currency"))
    if missing or not nonempty or amount is None or not isinstance(allocation, dict) or not task_id:
        return None, "invalid billing evidence: identity, allocation, finite nonnegative amount, currency, version, and time range are required"
    start = parsed_time(row.get("period_start")); end = parsed_time(row.get("period_end"))
    if not start or not end or start >= end:
        return None, "invalid billing evidence time range"
    return {
        "bill_id": str(row["bill_id"]), "stable_task_id": task_id,
        "billing_source": str(row["billing_source"]), "pricing_version": str(row["pricing_version"]),
        "period_start": iso_time(row["period_start"]), "period_end": iso_time(row["period_end"]),
        "currency": str(row["currency"]), "amount": amount, "state": "measured",
        "allocation_method": str(allocation.get("method") or "explicit"),
        "source": {"path_or_uri": source["path"], "sha256": source["sha256"], "collected_at": source["collected_at"]},
    }, None


def normalize_price(row: dict[str, Any], source: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    if evidence_kind(row) not in PRICE_KINDS:
        return None, None
    allocation = row.get("task_allocation")
    task_id = row_task_id(row)
    strings = ("pricing_id", "provider", "model_id", "pricing_version", "effective_start", "currency")
    rates = ("input_price_per_million", "cached_input_price_per_million", "output_price_per_million")
    if not isinstance(allocation, dict) or not task_id or not all(isinstance(row.get(key), str) and row[key].strip() for key in strings):
        return None, "invalid pricing evidence: identity, task allocation, provider, model, version, effective time, and currency are required"
    start = parsed_time(row.get("effective_start")); end = parsed_time(row.get("effective_end")) if row.get("effective_end") is not None else None
    if not start or (row.get("effective_end") is not None and not end):
        return None, "invalid pricing evidence effective time"
    if end is not None and start >= end:
        return None, "invalid pricing evidence effective range"
    normalized_rates = {key: finite_nonnegative_number(row.get(key)) for key in rates}
    scope = row.get("pricing_scope")
    dimensions = scope.get("dimensions") if isinstance(scope, dict) else None
    values = scope.get("values") if isinstance(scope, dict) else None
    allowed = {"provider", "model_id", "model_version", "service_tier", "endpoint", "batch_mode", "region"}
    valid_scope = isinstance(dimensions, list) and len(dimensions) == len(allowed) and set(dimensions) == allowed and isinstance(values, dict) and set(values) == allowed and all(isinstance(values.get(key), str) and values[key] and values[key] != "unknown" for key in dimensions)
    if any(value is None for value in normalized_rates.values()) or not valid_scope or row.get("rate_dimensions_complete") is not True or not isinstance(row.get("pricing_scope_version"), str):
        return None, "pricing evidence requires finite rates and a complete explicit versioned pricing scope"
    return {
        "pricing_id": str(row["pricing_id"]), "stable_task_id": task_id,
        "provider": str(row["provider"]), "model_id": str(row["model_id"]),
        "pricing_version": str(row["pricing_version"]), "effective_start": iso_time(row["effective_start"]),
        "effective_end": iso_time(row.get("effective_end")), "currency": str(row["currency"]),
        **normalized_rates, "pricing_scope": {"dimensions": dimensions, "values": values},
        "pricing_scope_version": str(row["pricing_scope_version"]), "rate_dimensions_complete": True, "state": "measured",
        "source": {"path_or_uri": source["path"], "sha256": source["sha256"], "collected_at": source["collected_at"]},
    }, None


def normalize_receipt(row: dict[str, Any], source: dict[str, Any]) -> dict[str, Any] | None:
    kind = evidence_kind(row)
    if kind not in RECEIPT_KINDS:
        return None
    temporal_errors: list[str] = []
    evidence_at = iso_time(row.get("evidence_at"))
    valid_until = iso_time(row.get("valid_until")) if row.get("valid_until") is not None else None
    if kind in {"business_acceptance", "four_axis"} and evidence_at is None:
        temporal_errors.append("invalid_or_missing_evidence_at")
    if row.get("valid_until") is not None and valid_until is None:
        temporal_errors.append("invalid_valid_until")
    result: dict[str, Any] = {
        "kind": kind, "stable_task_id": row_task_id(row), "status": row.get("status"),
        "evidence_at": evidence_at, "evidence_version": row.get("evidence_version"),
        "evidence_hash": row.get("evidence_hash"), "valid_until": valid_until,
        "temporal_errors": temporal_errors,
        "source": {"path_or_uri": source["path"], "sha256": source["sha256"], "collected_at": source["collected_at"]},
    }
    if kind == "four_axis":
        result["axes"] = row.get("axes") if isinstance(row.get("axes"), dict) else {}
    if kind == "business_acceptance":
        accepted = row.get("accepted")
        result.update({
            "accepted": accepted if isinstance(accepted, bool) else None,
            "slice_id": row.get("slice_id"),
        })
    return result


def normalize_capability(row: dict[str, Any], source: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    if evidence_kind(row) not in CAPABILITY_KINDS:
        return None, None
    task_id = row_task_id(row)
    required = ("provider", "model_id", "profile_version", "effective_at", "source_reference")
    if not task_id or not all(isinstance(row.get(key), str) and row[key].strip() for key in required):
        return None, "capability profile requires explicit task, model, version, effective time, and source"
    effective_at = iso_time(row.get("effective_at"))
    if not effective_at or not isinstance(row.get("annotations"), dict):
        return None, "invalid capability profile time or annotations"
    return {
        "stable_task_id": task_id, "provider": str(row["provider"]), "model_id": str(row["model_id"]),
        "model_version": str(row.get("model_version") or "unknown"), "profile_version": str(row["profile_version"]),
        "effective_at": effective_at, "source_reference": str(row["source_reference"]),
        "annotations": row["annotations"], "state": "measured",
        "source": {"path_or_uri": source["path"], "sha256": source["sha256"], "collected_at": source["collected_at"]},
    }, None


def usage_expected(kind: str, row: dict[str, Any]) -> bool:
    if kind in USAGE_KINDS:
        return True
    if kind in RECEIPT_KINDS | BILL_KINDS | PRICE_KINDS:
        return isinstance(row.get("usage"), dict)
    return isinstance(row.get("usage"), dict) or row.get("event_kind") in {"model_turn", "model_usage", "run"}


def apply_counter_deltas(events: list[dict[str, Any]]) -> tuple[int, int]:
    previous: dict[tuple[str, str, str, str, str, str], dict[str, int | None]] = {}
    generations: dict[tuple[str, str, str, str, str], int] = {}
    resets = 0
    ambiguities = 0
    cumulative = [event for event in events if event["usage_semantics"] == "cumulative_counter"]
    groups: dict[tuple[str, str, str, str, str, str], list[dict[str, Any]]] = {}
    for event in cumulative:
        domain = str(event.get("counter_domain_id") or "unknown")
        segment = str(event.get("counter_reset_id") or "implicit")
        group = (event["stable_task_id"], event["provider"], event["runtime"], event["session_id"], domain, segment)
        groups.setdefault(group, []).append(event)
    invalid_groups: set[tuple[str, str, str, str, str, str]] = set()
    for group, rows in groups.items():
        sequences = [row.get("counter_sequence") for row in rows]
        if group[-2] == "unknown" or any(not isinstance(value, int) for value in sequences) or len(sequences) != len(set(sequences)):
            invalid_groups.add(group)
            ambiguities += 1
            for row in rows:
                row["counter_ambiguity"] = True
                row["evidence_state"] = "unknown"
                for metric in METRICS:
                    row["usage"][metric] = {"value": None, "state": "unknown"}
    ordered = sorted(cumulative, key=lambda x: (x["stable_task_id"], x["provider"], x["runtime"], x["session_id"], str(x.get("counter_domain_id") or "unknown"), x["counter_sequence"] if x["counter_sequence"] is not None else 10**18, x["source"]["record_index"]))
    for event in ordered:
        base = (event["stable_task_id"], event["provider"], event["runtime"], event["session_id"], str(event.get("counter_domain_id") or "unknown"))
        segment = str(event.get("counter_reset_id") or "implicit")
        if base + (segment,) in invalid_groups:
            continue
        generation = generations.get(base, 0)
        reset_id = str(event["counter_reset_id"] or f"implicit-{generation}")
        key = base + (reset_id,)
        prior = previous.get(key)
        raw = {metric: event["usage"][metric]["value"] for metric in METRICS}
        decreased = prior is not None and any(raw[m] is not None and prior[m] is not None and raw[m] < prior[m] for m in METRICS)
        if decreased:
            resets += 1
            generation += 1
            generations[base] = generation
            key = base + (f"implicit-{generation}",)
            prior = None
            event["counter_reset_detected"] = True
        elif prior is None and event["counter_reset_id"] is not None and any(k[:5] == base for k in previous):
            resets += 1
            event["counter_reset_detected"] = True
        if prior is not None:
            for metric in METRICS:
                value = raw[metric] - prior[metric] if raw[metric] is not None and prior[metric] is not None else None
                event["usage"][metric] = {"value": value, "state": "derived" if value is not None else "unknown"}
            event["evidence_state"] = "unknown" if any(item["state"] == "unknown" for item in event["usage"].values()) else "derived"
        previous[key] = raw
    return resets, ambiguities


def collect(args: argparse.Namespace) -> dict[str, Any]:
    collected_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    raw_as_of = getattr(args, "evidence_as_of", None)
    now = collected_at if raw_as_of is None else iso_time(raw_as_of)
    as_of_time = parsed_time(now)
    events: list[dict[str, Any]] = []
    receipts: list[dict[str, Any]] = []
    bills: list[dict[str, Any]] = []
    prices: list[dict[str, Any]] = []
    capabilities: list[dict[str, Any]] = []
    sources: list[dict[str, Any]] = []
    seen_events: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    seen_bills: dict[str, dict[str, Any]] = {}
    seen_prices: dict[str, dict[str, Any]] = {}
    duplicates = 0
    bill_duplicates = 0
    price_duplicates = 0
    rejected_terminal_snapshots = 0
    rejected_bills: list[str] = []
    rejected_prices: list[str] = []
    rejected_capabilities: list[str] = []
    rejected_missing_task = {"events": 0, "receipts": 0, "bills": 0, "pricing": 0, "capabilities": 0}
    invalid_times: list[str] = []
    invalid_as_of = raw_as_of is not None and now is None
    if invalid_as_of:
        invalid_times.append("evidence_as_of is invalid or timezone-naive")
    filtered = {"events": 0, "receipts": 0, "bills": 0, "pricing": 0, "capabilities": 0}
    for input_name in args.input:
        path = Path(input_name).expanduser().resolve(strict=True)
        stat = path.stat()
        source = {"path": str(path), "size_bytes": stat.st_size, "mtime_ns": stat.st_mtime_ns, "sha256": sha256_file(path), "collected_at": collected_at}
        sources.append(source)
        for index, row in enumerate(read_records(path), 1):
            task_id = row_task_id(row)
            kind = evidence_kind(row)
            economic_bucket = "bills" if kind in BILL_KINDS else "pricing" if kind in PRICE_KINDS else "capabilities" if kind in CAPABILITY_KINDS else "receipts" if kind in RECEIPT_KINDS else "events"
            if task_id is None and (usage_expected(kind, row) or kind in BILL_KINDS | PRICE_KINDS | RECEIPT_KINDS | CAPABILITY_KINDS):
                rejected_missing_task[economic_bucket] += 1
                continue
            if task_id is not None and task_id != args.stable_task_id:
                filtered[economic_bucket] += 1
                continue
            capability, capability_error = normalize_capability(row, source)
            if capability_error:
                rejected_capabilities.append(f"{source['sha256']}#{index}: {capability_error}")
                continue
            if capability is not None:
                if invalid_as_of:
                    rejected_capabilities.append(f"{source['sha256']}#{index}: evidence_as_of is invalid")
                    continue
                if as_of_time is not None and parsed_time(capability["effective_at"]) > as_of_time:
                    rejected_capabilities.append(f"{source['sha256']}#{index}: capability profile is from the future")
                    continue
                capabilities.append(capability)
                continue
            price, price_error = normalize_price(row, source)
            if price_error:
                rejected_prices.append(f"{source['sha256']}#{index}: {price_error}")
                continue
            if price is not None:
                if invalid_as_of:
                    rejected_prices.append(f"{source['sha256']}#{index}: evidence_as_of is invalid")
                    continue
                if as_of_time is not None and parsed_time(price["effective_start"]) > as_of_time:
                    rejected_prices.append(f"{source['sha256']}#{index}: pricing evidence is from the future")
                    continue
                if price["stable_task_id"] != args.stable_task_id:
                    filtered["pricing"] += 1
                elif price["pricing_id"] in seen_prices:
                    comparable = {k: v for k, v in price.items() if k != "source"}
                    original = {k: v for k, v in seen_prices[price["pricing_id"]].items() if k != "source"}
                    if comparable != original:
                        raise ValueError(f"conflicting duplicate pricing_id: {price['pricing_id']}")
                    price_duplicates += 1
                else:
                    seen_prices[price["pricing_id"]] = price
                    prices.append(price)
                continue
            bill, bill_error = normalize_bill(row, source)
            if bill_error:
                rejected_bills.append(f"{source['sha256']}#{index}: {bill_error}")
                continue
            if bill is not None:
                if invalid_as_of:
                    rejected_bills.append(f"{source['sha256']}#{index}: evidence_as_of is invalid")
                    continue
                if as_of_time is not None and parsed_time(bill["period_end"]) > as_of_time:
                    rejected_bills.append(f"{source['sha256']}#{index}: billing evidence period extends into the future")
                    continue
                if bill["stable_task_id"] != args.stable_task_id:
                    filtered["bills"] += 1
                elif bill["bill_id"] in seen_bills:
                    comparable = {k: v for k, v in bill.items() if k != "source"}
                    original = {k: v for k, v in seen_bills[bill["bill_id"]].items() if k != "source"}
                    if comparable != original:
                        raise ValueError(f"conflicting duplicate bill_id: {bill['bill_id']}")
                    bill_duplicates += 1
                else:
                    seen_bills[bill["bill_id"]] = bill
                    bills.append(bill)
                continue
            receipt = normalize_receipt(row, source)
            if receipt is not None:
                if receipt["stable_task_id"] == args.stable_task_id:
                    receipts.append(receipt)
                else:
                    filtered["receipts"] += 1
            if not usage_expected(kind, row):
                continue
            event = normalize_event(row, source, index)
            if event["usage_semantics"] == "terminal_total" and (
                not isinstance(event.get("counter_domain_id"), str) or not event["counter_domain_id"]
                or not isinstance(event.get("terminal_snapshot_id"), str) or not event["terminal_snapshot_id"]
                or not isinstance(event.get("terminal_snapshot_sequence"), int)
            ):
                rejected_terminal_snapshots += 1
                # Preserve the fact that a usage-bearing runtime event existed,
                # but quarantine its unusable terminal semantics.  This avoids
                # silently dropping expected telemetry or inventing a snapshot
                # identity.  The unknown event propagates through every view.
                event["usage_semantics"] = "event_delta"
                event["usage_attribution_scope"] = "unknown"
                event["usage"] = {metric: {"value": None, "state": "unknown"} for metric in METRICS}
                event["evidence_state"] = "unknown"
                event["provider_specific_usage"]["token_roi_rejection_reason"] = "terminal_total_missing_identity"
            if invalid_as_of:
                event["usage"] = {metric: {"value": None, "state": "unknown"} for metric in METRICS}
                event["evidence_state"] = "unknown"
            elif event["occurred_at"] is None:
                invalid_times.append(f"{source['sha256']}#{index}: model usage event time is missing, invalid, or timezone-naive")
                event["usage"] = {metric: {"value": None, "state": "unknown"} for metric in METRICS}
                event["evidence_state"] = "unknown"
            elif as_of_time is not None and parsed_time(event["occurred_at"]) > as_of_time:
                invalid_times.append(f"{source['sha256']}#{index}: model usage event is from the future")
                event["usage"] = {metric: {"value": None, "state": "unknown"} for metric in METRICS}
                event["evidence_state"] = "unknown"
            if event["stable_task_id"] != args.stable_task_id:
                filtered["events"] += 1
                continue
            identity = (event["provider"], event["runtime"], event["session_id"], event["event_id"])
            if identity in seen_events:
                comparable = {k: v for k, v in event.items() if k != "source"}
                original = {k: v for k, v in seen_events[identity].items() if k != "source"}
                if comparable != original:
                    raise ValueError(f"conflicting duplicate event identity: {identity}")
                duplicates += 1
                continue
            seen_events[identity] = event
            events.append(event)
    resets, counter_ambiguities = apply_counter_deltas(events)
    counter_ambiguities += rejected_terminal_snapshots
    overlap_pairs: list[list[str]] = []
    for pos, left in enumerate(bills):
        for right in bills[pos + 1:]:
            same_scope = left["billing_source"] == right["billing_source"] and left["currency"] == right["currency"] and left["stable_task_id"] == right["stable_task_id"]
            if same_scope and parsed_time(left["period_start"]) < parsed_time(right["period_end"]) and parsed_time(right["period_start"]) < parsed_time(left["period_end"]):
                overlap_pairs.append([left["bill_id"], right["bill_id"]])
    seats = []
    for item in args.planned_seat:
        role, separator, model = item.partition(":")
        seats.append({"agent_role": role, "model": model if separator else None})
    money_budget = finite_nonnegative_number(args.money_budget)
    if args.money_budget is not None and money_budget is None:
        raise ValueError("money budget must be finite and nonnegative")
    if money_budget is not None and not args.money_budget_currency:
        raise ValueError("money budget requires --money-budget-currency")
    return {
        "schema_version": "token-roi-input.v0.4",
        "report_only": True, "action_capabilities": [], "authorization_effect": "none",
        "identity": {"stable_task_id": args.stable_task_id, "project": args.project},
        "plan": {
            "size_tier": args.size_tier, "stages": args.planned_stage, "model_seats": seats,
            "token_budget": args.token_budget, "money_budget": money_budget,
            "money_budget_currency": args.money_budget_currency,
        },
        "accepted_slice_id": getattr(args, "accepted_slice_id", None),
        "evidence_as_of": now,
        "events": events, "receipts": receipts, "authoritative_bills": bills, "pricing_records": prices,
        "capability_profiles": capabilities, "sources": sources,
        "diagnostics": {
            "duplicate_events_ignored": duplicates, "duplicate_bills_ignored": bill_duplicates, "duplicate_pricing_ignored": price_duplicates,
            "counter_resets_detected": resets, "counter_ambiguities": counter_ambiguities,
            "billing_overlap_pairs": overlap_pairs, "rejected_billing_records": rejected_bills,
            "rejected_pricing_records": rejected_prices,
            "rejected_capability_profiles": rejected_capabilities,
            "rejected_missing_task_allocation": rejected_missing_task,
            "invalid_time_records": invalid_times,
            "filtered_other_task": filtered,
        },
    }


def parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stable-task-id", required=True)
    parser.add_argument("--project", required=True)
    parser.add_argument("--size-tier", choices=("tiny", "small", "medium", "large", "unknown"), default="unknown")
    parser.add_argument("--planned-stage", action="append", default=[])
    parser.add_argument("--planned-seat", action="append", default=[])
    parser.add_argument("--token-budget", type=int)
    parser.add_argument("--money-budget", type=float)
    parser.add_argument("--money-budget-currency")
    parser.add_argument("--accepted-slice-id")
    parser.add_argument("--evidence-as-of")
    parser.add_argument("--input", action="append", required=True)
    parser.add_argument("--output", required=True)
    return parser


def main() -> int:
    args = parser().parse_args()
    result = collect(args)
    output = Path(args.output).expanduser()
    reject_symlink_path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.is_symlink() or (output.exists() and not output.is_file()):
        raise ValueError(f"output must be a regular non-symlink file: {output}")
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
