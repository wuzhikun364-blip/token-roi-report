#!/usr/bin/env python3
"""Validate and deterministically render normalized Token ROI evidence."""
from __future__ import annotations

import argparse
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

METRICS = ("input_tokens", "cached_input_tokens", "output_tokens")
PRICE_DIMENSIONS = ("provider", "model_id", "model_version", "service_tier", "endpoint", "batch_mode", "region")


def reject_symlink_path(path: Path) -> None:
    candidate = path.absolute()
    for component in (candidate, *candidate.parents):
        # Allow only OS-owned root aliases such as macOS /var and /tmp.
        if component.parent != Path("/") and component.is_symlink():
            raise ValueError(f"symlink path component is not allowed: {component}")
STATES = {"measured", "derived", "estimated", "unknown"}
CATEGORIES = (
    "manager", "worker", "development", "testing", "audit", "verification",
    "rework", "coordination", "context", "handoff", "bootstrap", "artifact_reread",
)


def validate_schema(value: Any, schema_name: str) -> None:
    def reject_nonfinite(item: Any, location: str = "$") -> None:
        if isinstance(item, float) and not math.isfinite(item):
            raise ValueError(f"non-finite number at {location}")
        if isinstance(item, dict):
            for key, child in item.items():
                reject_nonfinite(child, f"{location}/{key}")
        elif isinstance(item, list):
            for index, child in enumerate(item):
                reject_nonfinite(child, f"{location}/{index}")

    reject_nonfinite(value)
    schema_path = Path(__file__).resolve().parent.parent / "schemas" / schema_name
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    errors = sorted(
        Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(value),
        key=lambda item: list(item.absolute_path),
    )
    if errors:
        first = errors[0]
        location = "/".join(str(part) for part in first.absolute_path) or "$"
        raise ValueError(f"{schema_name} validation failed at {location}: {first.message}")


def finite_nonnegative(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value)) and value >= 0


def validate_normalized(data: Any) -> None:
    validate_schema(data, "token-roi-input.v0.4.json")
    if not isinstance(data, dict):
        raise ValueError("normalized input must be an object")
    required = {
        "schema_version", "report_only", "action_capabilities", "authorization_effect", "identity", "plan",
        "accepted_slice_id", "evidence_as_of", "events", "receipts", "authoritative_bills", "pricing_records", "capability_profiles", "sources", "diagnostics",
    }
    if set(data) != required:
        raise ValueError(f"normalized input keys mismatch: {sorted(set(data) ^ required)}")
    if data["schema_version"] != "token-roi-input.v0.4" or data["report_only"] is not True or data["action_capabilities"] != [] or data["authorization_effect"] != "none":
        raise ValueError("normalized input capability/schema boundary mismatch")
    task_id = data.get("identity", {}).get("stable_task_id")
    if not isinstance(task_id, str) or not task_id:
        raise ValueError("stable_task_id is required")
    if data["evidence_as_of"] is not None and parse_time(data["evidence_as_of"]) is None:
        raise ValueError("evidence_as_of must be timezone-aware")
    plan = data.get("plan")
    if not isinstance(plan, dict) or set(plan) != {"size_tier", "stages", "model_seats", "token_budget", "money_budget", "money_budget_currency"}:
        raise ValueError("invalid plan")
    if plan["token_budget"] is not None and (not isinstance(plan["token_budget"], int) or isinstance(plan["token_budget"], bool) or plan["token_budget"] < 0):
        raise ValueError("token budget must be a nonnegative integer")
    if plan["money_budget"] is not None and (not finite_nonnegative(plan["money_budget"]) or not isinstance(plan["money_budget_currency"], str) or not plan["money_budget_currency"]):
        raise ValueError("money budget requires finite nonnegative value and currency")
    for collection in ("events", "receipts", "authoritative_bills", "pricing_records", "capability_profiles", "sources"):
        if not isinstance(data[collection], list):
            raise ValueError(f"{collection} must be an array")
    for source in data["sources"]:
        if not isinstance(source, dict) or set(source) != {"path", "size_bytes", "mtime_ns", "sha256", "collected_at"}:
            raise ValueError("source keys mismatch")
        if not isinstance(source.get("path"), str) or not source["path"] or not isinstance(source.get("sha256"), str) or len(source["sha256"]) != 64:
            raise ValueError("every source requires SHA256")
        if any(character not in "0123456789abcdef" for character in source["sha256"].lower()):
            raise ValueError("source SHA256 must be hexadecimal")
    for event in data["events"]:
        required_event = {
            "event_id", "model_call_id", "source_event_id", "stable_task_id", "provider", "runtime", "agent_role",
            "model_id", "model_version", "service_tier", "reasoning_effort", "inference_profile", "endpoint", "batch_mode", "region", "session_id",
            "parent_session_id", "forked_from_id", "lineage_type", "stage", "event_kind", "categories",
            "usage_semantics", "usage_attribution_scope", "bucket_semantics", "bucket_semantics_version", "bucket_semantics_source", "usage", "evidence_state", "provider_specific_usage", "counter_sequence",
            "counter_reset_id", "counter_domain_id", "terminal_snapshot_id", "terminal_snapshot_sequence", "counter_reset_detected", "counter_ambiguity", "occurred_at", "adapter_name",
            "adapter_version", "adapter_maturity", "source",
        }
        if set(event) != required_event:
            raise ValueError(f"event keys mismatch: {sorted(set(event) ^ required_event)}")
        if event.get("stable_task_id") != task_id:
            raise ValueError("cross-task event in normalized input")
        for field in ("provider", "runtime", "agent_role", "model_id", "model_version", "service_tier", "reasoning_effort", "inference_profile", "endpoint", "batch_mode", "region", "session_id", "lineage_type", "usage_semantics", "usage_attribution_scope", "bucket_semantics", "bucket_semantics_version", "bucket_semantics_source", "evidence_state", "adapter_name", "adapter_version", "adapter_maturity"):
            if not isinstance(event.get(field), str) or not event[field]:
                raise ValueError(f"event requires {field}")
        if event["usage_semantics"] not in {"event_delta", "cumulative_counter", "terminal_total"}:
            raise ValueError("invalid usage semantics")
        if event["usage_attribution_scope"] not in {"event_dimensions", "counter_domain", "unknown"}:
            raise ValueError("invalid usage attribution scope")
        if event["usage_semantics"] == "terminal_total" and (
            not isinstance(event.get("counter_domain_id"), str) or not event["counter_domain_id"]
            or not isinstance(event.get("terminal_snapshot_id"), str) or not event["terminal_snapshot_id"]
            or not isinstance(event.get("terminal_snapshot_sequence"), int)
        ):
            raise ValueError("terminal_total requires counter domain, snapshot identity, and sequence")
        if event["bucket_semantics"] not in {"input_excludes_cached", "input_includes_cached", "unknown"}:
            raise ValueError("invalid bucket semantics")
        if event["occurred_at"] is not None and parse_time(event["occurred_at"]) is None:
            raise ValueError("event time must be timezone-aware UTC-normalizable")
        usage = event.get("usage")
        if not isinstance(usage, dict) or set(usage) != set(METRICS):
            raise ValueError("event usage keys mismatch")
        for observation in usage.values():
            if not isinstance(observation, dict) or set(observation) != {"value", "state"} or observation["state"] not in STATES:
                raise ValueError("invalid usage observation")
            if observation["value"] is None and observation["state"] != "unknown":
                raise ValueError("missing usage must be unknown")
            if observation["value"] is not None and (not isinstance(observation["value"], int) or isinstance(observation["value"], bool) or observation["value"] < 0):
                raise ValueError("token usage must be nonnegative integer or null")
    for receipt in data["receipts"]:
        if receipt.get("stable_task_id") != task_id:
            raise ValueError("cross-task receipt in normalized input")
        required_receipt = {"kind", "stable_task_id", "status", "evidence_at", "evidence_version", "evidence_hash", "valid_until", "temporal_errors", "source"}
        if receipt.get("kind") == "four_axis":
            required_receipt.add("axes")
        if receipt.get("kind") == "business_acceptance":
            required_receipt.update({"accepted", "slice_id"})
        if set(receipt) != required_receipt or not isinstance(receipt.get("temporal_errors"), list):
            raise ValueError("receipt keys mismatch")
        for field in ("evidence_at", "valid_until"):
            if receipt.get(field) is not None and parse_time(receipt[field]) is None:
                raise ValueError(f"receipt {field} must be timezone-aware")
    for bill in data["authoritative_bills"]:
        required_bill = {"bill_id", "stable_task_id", "billing_source", "pricing_version", "period_start", "period_end", "currency", "amount", "state", "allocation_method", "source"}
        if set(bill) != required_bill or bill.get("stable_task_id") != task_id or not finite_nonnegative(bill.get("amount")):
            raise ValueError("invalid or cross-task bill")
        if bill.get("state") != "measured" or any(not isinstance(bill.get(key), str) or not bill[key] for key in ("bill_id", "billing_source", "pricing_version", "period_start", "period_end", "currency", "allocation_method")):
            raise ValueError("bill identity and provenance fields are required")
        start, end = parse_time(bill["period_start"]), parse_time(bill["period_end"])
        if start is None or end is None or start >= end:
            raise ValueError("bill period must be timezone-aware and increasing")
    for price in data["pricing_records"]:
        required_price = {"pricing_id", "stable_task_id", "provider", "model_id", "pricing_version", "effective_start", "effective_end", "currency", "input_price_per_million", "cached_input_price_per_million", "output_price_per_million", "pricing_scope", "pricing_scope_version", "rate_dimensions_complete", "state", "source"}
        if set(price) != required_price or price.get("stable_task_id") != task_id or price.get("state") != "measured" or price.get("rate_dimensions_complete") is not True:
            raise ValueError("invalid or cross-task pricing evidence")
        for key in ("pricing_id", "provider", "model_id", "pricing_version", "effective_start", "currency"):
            if not isinstance(price.get(key), str) or not price[key]:
                raise ValueError("pricing identity/version/effective-time fields are required")
        for key in ("input_price_per_million", "cached_input_price_per_million", "output_price_per_million"):
            if not finite_nonnegative(price.get(key)):
                raise ValueError("pricing rates must be finite and nonnegative")
        if parse_time(price["effective_start"]) is None or (price["effective_end"] is not None and parse_time(price["effective_end"]) is None):
            raise ValueError("pricing time must be timezone-aware")
        if price["effective_end"] is not None and parse_time(price["effective_start"]) >= parse_time(price["effective_end"]):
            raise ValueError("pricing period must be increasing")
        scope = price.get("pricing_scope")
        allowed_scope = {"provider", "model_id", "model_version", "service_tier", "endpoint", "batch_mode", "region"}
        if not isinstance(scope, dict) or set(scope) != {"dimensions", "values"} or not isinstance(scope["dimensions"], list) or not isinstance(scope["values"], dict):
            raise ValueError("pricing scope must be explicit")
        if tuple(scope["dimensions"]) != PRICE_DIMENSIONS or set(scope["dimensions"]) != allowed_scope or set(scope["values"]) != set(scope["dimensions"]):
            raise ValueError("pricing scope dimensions/values mismatch")
        if any(not isinstance(scope["values"].get(key), str) or not scope["values"][key] for key in scope["dimensions"]):
            raise ValueError("pricing scope values must be explicit")
    for profile in data["capability_profiles"]:
        required_profile = {"stable_task_id", "provider", "model_id", "model_version", "profile_version", "effective_at", "source_reference", "annotations", "state", "source"}
        if set(profile) != required_profile or profile.get("stable_task_id") != task_id or profile.get("state") != "measured" or parse_time(profile.get("effective_at")) is None:
            raise ValueError("invalid or cross-task capability profile")


def validate_report(report: Any) -> None:
    validate_schema(report, "token-roi-report.v0.8.json")
    if not isinstance(report, dict):
        raise ValueError("report must be an object")
    required = {"schema_version", "report_only", "action_capabilities", "authorization_effect", "report_contract", "identity", "plan", "actual", "budget", "roi_summary", "lineage", "business_outcome", "evidence", "disclaimers"}
    if set(report) != required or report.get("schema_version") != "token-roi-report.v0.8":
        raise ValueError("report schema/keys mismatch")
    if report.get("report_only") is not True or report.get("action_capabilities") != [] or report.get("authorization_effect") != "none":
        raise ValueError("report capability boundary mismatch")


def metric(value: int | float | None, known_sum: int | float | None, state: str, unit: str, reason: str | None = None) -> dict[str, Any]:
    return {"value": value, "known_sum": known_sum, "state": state, "unit": unit, "reason": reason}


def combined_state(states: list[str], derived: bool = False) -> str:
    if "unknown" in states:
        return "unknown"
    if "estimated" in states:
        return "estimated"
    if derived or "derived" in states:
        return "derived"
    return "measured"


def _domain_key(event: dict[str, Any]) -> tuple[str, ...]:
    domain = event.get("counter_domain_id")
    if event["usage_semantics"] == "event_delta" and not domain:
        return (
            "event", event["stable_task_id"], event["provider"], event["runtime"],
            event["session_id"], event["event_id"],
        )
    return (
        "counter", event["stable_task_id"], event["provider"], event["runtime"],
        event["session_id"], str(domain or "unknown"),
    )


def _event_identity(event: dict[str, Any]) -> tuple[str, str, str, str, str]:
    return (
        event["stable_task_id"], event["provider"], event["runtime"],
        event["session_id"], event["event_id"],
    )


def _event_reference(event: dict[str, Any]) -> str:
    return "/".join(_event_identity(event))


def build_observation_plan(events: list[dict[str, Any]]) -> dict[str, Any]:
    """Interpret usage semantics once; every report view consumes this plan."""
    grouped: dict[tuple[str, ...], list[dict[str, Any]]] = {}
    for event in events:
        grouped.setdefault(_domain_key(event), []).append(event)
    session_semantics: dict[tuple[str, str, str, str], set[str]] = {}
    for event in events:
        session = (event["stable_task_id"], event["provider"], event["runtime"], event["session_id"])
        session_semantics.setdefault(session, set()).add(event["usage_semantics"])
    domains: list[dict[str, Any]] = []
    selected_events: list[dict[str, Any]] = []
    for key in sorted(grouped):
        rows = grouped[key]
        semantics = sorted({row["usage_semantics"] for row in rows})
        reasons: list[str] = []
        selected: list[dict[str, Any]] = []
        if len(semantics) > 1:
            reasons.append("mixed usage semantics in one counter domain lack explicit coverage evidence")
        elif semantics == ["terminal_total"]:
            ids = [row.get("terminal_snapshot_id") for row in rows]
            sequences = [row.get("terminal_snapshot_sequence") for row in rows]
            valid_identity = (
                key[-1] != "unknown"
                and all(isinstance(item, str) and item for item in ids)
                and len(set(ids)) == len(ids)
                and all(isinstance(item, int) and not isinstance(item, bool) for item in sequences)
                and len(set(sequences)) == len(sequences)
            )
            if valid_identity:
                selected = [max(rows, key=lambda row: row["terminal_snapshot_sequence"])]
            else:
                reasons.append("terminal_total lacks a unique domain, snapshot identity, or sequence")
        else:
            selected = list(rows)

        session = (rows[0]["stable_task_id"], rows[0]["provider"], rows[0]["runtime"], rows[0]["session_id"])
        if len(session_semantics[session]) > 1:
            reasons.append("mixed usage semantics in one session lack explicit disjoint coverage evidence")
        for row in rows:
            input_value = row["usage"]["input_tokens"]["value"]
            cached_value = row["usage"]["cached_input_tokens"]["value"]
            if (
                row.get("bucket_semantics") == "input_includes_cached"
                and input_value is not None and cached_value is not None
                and cached_value > input_value
            ):
                reasons.append("cached input exceeds inclusive input bucket")
        reasons = sorted(set(reasons))
        if reasons:
            selected = []

        scopes = {row.get("usage_attribution_scope", "unknown") for row in rows}
        full_attribution = scopes == {"event_dimensions"}
        attributable = ["provider", "runtime"]
        if full_attribution:
            attributable.extend(["model_id", "model_version", "agent_role", "stage", "categories"])
        domain = {
            "domain_id": "/".join(key),
            "event_ids": sorted(_event_reference(row) for row in rows),
            "usage_semantics": semantics,
            "selected_event_ids": sorted(_event_reference(row) for row in selected),
            "state": "unknown" if reasons else "selected",
            "reasons": reasons,
            "attribution_scope": "event_dimensions" if full_attribution else "counter_domain" if scopes == {"counter_domain"} else "unknown",
            "attributable_dimensions": attributable,
            "events": rows,
            "selected_events": selected,
        }
        domains.append(domain)
        selected_events.extend(selected)
    selected_ids = [_event_identity(event) for event in selected_events]
    if len(selected_ids) != len(set(selected_ids)):
        raise ValueError("observation plan selected an event more than once")
    return {"domains": domains, "selected_events": selected_events}


def public_observation_plan(plan: dict[str, Any]) -> dict[str, Any]:
    return {
        "selected_event_ids": sorted(_event_reference(event) for event in plan["selected_events"]),
        "domains": [
            {key: domain[key] for key in (
                "domain_id", "event_ids", "usage_semantics", "selected_event_ids", "state",
                "reasons", "attribution_scope", "attributable_dimensions",
            )}
            for domain in plan["domains"]
        ],
    }


def aggregate_selected(events: list[dict[str, Any]], unknown_reasons: list[str] | None = None) -> dict[str, Any]:
    unknown_reasons = sorted(set(unknown_reasons or []))
    result: dict[str, Any] = {}
    for name in METRICS:
        observations = [event["usage"][name] for event in events]
        known = [item["value"] for item in observations if item["value"] is not None]
        states = [item["state"] for item in observations]
        unknown = not observations or bool(unknown_reasons) or any(item["value"] is None for item in observations)
        known_sum = sum(known) if known else 0
        result[name] = metric(
            None if unknown else known_sum, known_sum,
            "unknown" if unknown else combined_state(states), "tokens",
            "; ".join(unknown_reasons) if unknown_reasons else "missing telemetry propagates" if unknown else None,
        )
    inputs = result["input_tokens"]
    outputs = result["output_tokens"]
    if inputs["value"] is None or outputs["value"] is None:
        result["total_tokens"] = metric(None, inputs["known_sum"] + outputs["known_sum"], "unknown", "tokens", "input or output telemetry is unknown")
    else:
        state = combined_state([inputs["state"], outputs["state"]], derived=True)
        total = inputs["value"] + outputs["value"]
        result["total_tokens"] = metric(total, total, state, "tokens", "input_tokens + output_tokens")
    return result


def aggregate_plan(plan: dict[str, Any]) -> dict[str, Any]:
    reasons = [reason for domain in plan["domains"] if domain["state"] == "unknown" for reason in domain["reasons"]]
    return aggregate_selected(plan["selected_events"], reasons)


def cache_analysis(plan: dict[str, Any]) -> dict[str, Any]:
    """Derive cache use only when every selected event declares bucket semantics."""
    reasons = [reason for domain in plan["domains"] if domain["state"] == "unknown" for reason in domain["reasons"]]
    uncached = 0
    cached = 0
    states: list[str] = []
    for event in plan["selected_events"]:
        semantics = event.get("bucket_semantics")
        input_observation = event["usage"]["input_tokens"]
        cached_observation = event["usage"]["cached_input_tokens"]
        if semantics == "unknown" or input_observation["value"] is None or cached_observation["value"] is None:
            reasons.append("cache bucket semantics or input telemetry is unknown")
            continue
        if semantics == "input_includes_cached":
            if cached_observation["value"] > input_observation["value"]:
                reasons.append("cached input exceeds inclusive input bucket")
                continue
            uncached += input_observation["value"] - cached_observation["value"]
        else:
            uncached += input_observation["value"]
        cached += cached_observation["value"]
        states.extend([input_observation["state"], cached_observation["state"]])
    reasons = sorted(set(reasons))
    known_total = uncached + cached
    if reasons or not plan["selected_events"]:
        reason = "; ".join(reasons) if reasons else "no selected usage events"
        return {
            "uncached_input_tokens": metric(None, uncached, "unknown", "tokens", reason),
            "cached_input_tokens": metric(None, cached, "unknown", "tokens", reason),
            "cache_share_percent": metric(None, None, "unknown", "percent", reason),
        }
    state = combined_state(states, derived=True)
    share = round(cached / known_total * 100, 2) if known_total > 0 else None
    return {
        "uncached_input_tokens": metric(uncached, uncached, state, "tokens", "normalized by explicit bucket semantics"),
        "cached_input_tokens": metric(cached, cached, state, "tokens", "explicit cached-input bucket"),
        "cache_share_percent": metric(share, share, state if share is not None else "unknown", "percent", "cached / (uncached + cached)" if share is not None else "input total is zero"),
    }


def task_shape(events: list[dict[str, Any]], lineage_present: bool, diagnostics: dict[str, Any]) -> dict[str, Any]:
    sessions = {(event["provider"], event["runtime"], event["session_id"]) for event in events}
    models = {(event["provider"], event["model_id"], event["model_version"]) for event in events if event["model_id"] != "unknown"}
    timestamps = [parse_time(event.get("occurred_at")) for event in events]
    known_times = [item for item in timestamps if item is not None]
    span = None
    span_state = "unknown"
    span_reason = "event timestamps are missing or invalid"
    if events and len(known_times) == len(events):
        span = int((max(known_times) - min(known_times)).total_seconds())
        span_state = "derived"
        span_reason = "latest event time minus earliest event time"
    return {
        "event_count": len(events),
        "session_count": len(sessions),
        "provider_count": len({event["provider"] for event in events}),
        "runtime_count": len({event["runtime"] for event in events}),
        "known_model_count": len(models),
        "model_switch_count": None,
        "multi_session": len(sessions) > 1,
        "subagent_or_fork_present": lineage_present,
        "counter_reset_count": int(diagnostics.get("counter_resets_detected", 0)),
        "observed_span_seconds": metric(span, span, span_state, "seconds", span_reason),
    }


def roi_summary(plan: dict[str, Any], canonical: dict[str, Any], monetary: dict[str, Any], outcome: dict[str, Any]) -> dict[str, Any]:
    """Report factual budget execution and ROI evidence; never infer value or advice."""
    limit = plan.get("token_budget")
    total = canonical["total_tokens"]
    utilization = metric(None, None, "unknown", "percent", "Token budget or canonical total is unavailable")
    remaining = metric(None, None, "unknown", "tokens", "Token budget or canonical total is unavailable")
    variance = metric(None, None, "unknown", "tokens", "Token budget or canonical total is unavailable")
    status = "not_configured" if limit is None else "unknown"
    if limit is not None and limit > 0 and total["value"] is not None and total["state"] in {"measured", "derived"}:
        utilization = metric(round(total["value"] / limit * 100, 2), None, "derived", "percent", "canonical total / Token budget")
        remaining_value = limit - total["value"]
        remaining = {"value": remaining_value, "known_sum": remaining_value, "state": "derived", "unit": "tokens", "reason": "Token budget - canonical total"}
        variance_value = total["value"] - limit
        variance = {"value": variance_value, "known_sum": variance_value, "state": "derived", "unit": "tokens", "reason": "canonical total - Token budget"}
        status = "within" if total["value"] <= limit else "over"
    elif limit == 0:
        status = "unknown"
        utilization["reason"] = "Token budget must be greater than zero"
    return {
        "token_budget_execution": {
            "token_limit": limit,
            "status": status,
            "utilization_percent": utilization,
            "remaining_tokens": remaining,
            "variance_tokens": variance,
        },
        "accepted_output": outcome,
        "authoritative_cost": monetary,
        "financial_roi": metric(None, None, "unknown", "percent", "missing realized benefit evidence for the same task, accepted slice, period, and currency"),
        "comparability": {"state": "unknown", "reason": "no matched cohort evidence; this report does not rank tasks or models"},
    }


def money(data: dict[str, Any]) -> dict[str, Any]:
    bills = data["authoritative_bills"]
    diagnostics = data["diagnostics"]
    if diagnostics.get("rejected_billing_records"):
        return metric(None, None, "unknown", "currency", "invalid billing evidence was rejected; completeness is unknown")
    if diagnostics.get("billing_overlap_pairs"):
        return metric(None, None, "unknown", "currency", "overlapping bills require authoritative allocation; no automatic sum")
    if not bills:
        return metric(None, None, "unknown", "currency", "no authoritative billing source with identity, allocation, version, and time range")
    currencies = {str(b["currency"]) for b in bills}
    if len(currencies) != 1:
        return metric(None, None, "unknown", "currency", "multiple currencies cannot be combined without authoritative exchange rate")
    total = sum(b["amount"] for b in bills)
    return metric(total, total, "measured", currencies.pop(), "deduplicated, non-overlapping authoritative task allocations")


def estimated_money(data: dict[str, Any], plan: dict[str, Any]) -> dict[str, Any]:
    records = data["pricing_records"]
    if data["diagnostics"].get("rejected_pricing_records"):
        return metric(None, None, "unknown", "currency", "invalid pricing evidence was rejected")
    if not records:
        return metric(None, None, "unknown", "currency", "no explicit versioned pricing evidence")
    amounts: list[float] = []
    currencies: set[str] = set()
    unknown_domains = [domain for domain in plan["domains"] if domain["state"] == "unknown"]
    if unknown_domains:
        return metric(None, 0, "unknown", "currency", "canonical observation plan contains unknown counter domains")
    for domain in plan["domains"]:
        if any(field not in domain["attributable_dimensions"] for field in ("model_id", "model_version")):
            return metric(None, 0, "unknown", "currency", "selected usage is not explicitly attributable to a model")
    for event in plan["selected_events"]:
        occurred = parse_time(event.get("occurred_at"))
        if occurred is None or event["model_id"] == "unknown" or event["bucket_semantics"] == "unknown" or event.get("bucket_semantics_version") == "unknown" or event.get("bucket_semantics_source") == "unknown":
            return metric(None, sum(amounts) if amounts else 0, "unknown", "currency", "model identity or event time is unknown; historical price cannot be selected")
        matches = []
        for record in records:
            start = parse_time(record["effective_start"])
            end = parse_time(record.get("effective_end"))
            scope = record["pricing_scope"]
            if tuple(scope["dimensions"]) != PRICE_DIMENSIONS:
                continue
            scope_match = all(str(event.get(dimension) or "unknown") == scope["values"][dimension] for dimension in scope["dimensions"])
            scope_known = all(str(event.get(dimension) or "unknown") != "unknown" for dimension in scope["dimensions"])
            if scope_known and scope_match and start and start <= occurred and (end is None or occurred < end):
                matches.append(record)
        if len(matches) != 1:
            return metric(None, sum(amounts) if amounts else 0, "unknown", "currency", "no unique effective pricing record for every usage event")
        record = matches[0]
        values = [event["usage"][name]["value"] for name in METRICS]
        if any(value is None for value in values):
            return metric(None, sum(amounts) if amounts else 0, "unknown", "currency", "usage needed for price derivation is unknown")
        uncached_input = values[0]
        if event["bucket_semantics"] == "input_includes_cached":
            if values[1] > values[0]:
                return metric(None, sum(amounts) if amounts else 0, "unknown", "currency", "cached input exceeds inclusive input bucket")
            uncached_input = values[0] - values[1]
        amount = (
            uncached_input * record["input_price_per_million"]
            + values[1] * record["cached_input_price_per_million"]
            + values[2] * record["output_price_per_million"]
        ) / 1_000_000
        amounts.append(amount); currencies.add(record["currency"])
    if not plan["selected_events"] or len(currencies) != 1:
        return metric(None, sum(amounts) if amounts else 0, "unknown", "currency", "pricing currencies cannot be combined or no usage events exist")
    total = sum(amounts)
    return metric(total, total, "estimated", currencies.pop(), "explicit provider/model/version/effective-time pricing evidence; separate from authoritative bill")


def budget_status(plan: dict[str, Any], usage: dict[str, Any], monetary: dict[str, Any]) -> dict[str, Any]:
    token_limit = plan["token_budget"]
    money_limit = plan["money_budget"]
    currency = plan["money_budget_currency"]
    if token_limit is None and money_limit is None:
        return {"status": "not_set", "token_limit": None, "money_limit": None, "money_currency": None, "reasons": ["未设置预算上限"]}
    decisions: list[str] = []
    reasons: list[str] = []
    total_metric = usage["total_tokens"]
    total = total_metric["value"]
    if token_limit is not None:
        if total is None or total_metric["state"] not in {"measured", "derived"}:
            decisions.append("unknown"); reasons.append("Token telemetry 不完整或仅为估算，不能判断 Token 预算")
        elif total > token_limit:
            decisions.append("over"); reasons.append(f"实际 {total} tokens 超过预算 {token_limit}")
        else:
            decisions.append("within"); reasons.append(f"实际 {total} tokens 未超过预算 {token_limit}")
    if money_limit is not None:
        if monetary["value"] is None:
            decisions.append("unknown"); reasons.append("账单成本为 unknown，不能判断货币预算")
        elif monetary["unit"] != currency:
            decisions.append("unknown"); reasons.append(f"账单币种 {monetary['unit']} 与预算币种 {currency} 不一致")
        elif monetary["value"] > money_limit:
            decisions.append("over"); reasons.append(f"真实账单 {monetary['value']:g} {currency} 超过预算 {money_limit:g} {currency}")
        else:
            decisions.append("within"); reasons.append(f"真实账单 {monetary['value']:g} {currency} 未超过预算 {money_limit:g} {currency}")
    status = "over" if "over" in decisions else "unknown" if "unknown" in decisions else "within"
    return {"status": status, "token_limit": token_limit, "money_limit": money_limit, "money_currency": currency, "reasons": reasons}


def parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            return None
        return parsed.astimezone(timezone.utc)
    except (ValueError, TypeError):
        return None


def acceptance(data: dict[str, Any]) -> dict[str, Any]:
    records = [item for item in data["receipts"] if item.get("kind") == "business_acceptance"]
    selected = data.get("accepted_slice_id")
    if not records:
        return {"accepted_business_slice": None, "accepted_slice_id": selected, "state": "unknown", "basis": "缺少显式 business_acceptance 证据"}
    slices = {item.get("slice_id") for item in records if item.get("slice_id")}
    if not selected:
        if len(slices) != 1:
            return {"accepted_business_slice": None, "accepted_slice_id": None, "state": "unknown", "basis": "存在零个或多个 slice，未明确选择 accepted slice ID"}
        selected = next(iter(slices))
    selected_records = [item for item in records if item.get("slice_id") == selected]
    if not selected_records:
        return {"accepted_business_slice": None, "accepted_slice_id": selected, "state": "unknown", "basis": "指定 slice 没有验收证据"}
    required = ("evidence_at", "evidence_version", "evidence_hash")
    if any(item.get("accepted") is None or item.get("temporal_errors") or any(not item.get(key) for key in required) for item in selected_records):
        return {"accepted_business_slice": None, "accepted_slice_id": selected, "state": "unknown", "basis": "验收证据缺少 tri-state 值、时间、版本或 hash"}
    as_of = parse_time(data.get("evidence_as_of"))
    if as_of is None:
        return {"accepted_business_slice": None, "accepted_slice_id": selected, "state": "unknown", "basis": "evidence_as_of 无效或缺少时区"}
    if any(parse_time(item.get("evidence_at")) is None or parse_time(item["evidence_at"]) > as_of for item in selected_records):
        return {"accepted_business_slice": None, "accepted_slice_id": selected, "state": "unknown", "basis": "验收证据时间无效或来自未来"}
    if any(item.get("valid_until") and (parse_time(item["valid_until"]) is None or parse_time(item["valid_until"]) < as_of) for item in selected_records):
        return {"accepted_business_slice": None, "accepted_slice_id": selected, "state": "unknown", "basis": "指定 slice 的验收证据已过期"}
    states = {item["accepted"] for item in selected_records}
    versions = {item["evidence_version"] for item in selected_records}
    hashes = {item["evidence_hash"] for item in selected_records}
    if len(states) != 1 or len(versions) != 1 or len(hashes) != 1:
        return {"accepted_business_slice": None, "accepted_slice_id": selected, "state": "unknown", "basis": "指定 slice 的验收状态、版本或 hash 冲突"}
    accepted = states.pop()
    return {"accepted_business_slice": accepted, "accepted_slice_id": selected, "state": "measured", "basis": "指定 slice 的显式、未过期且一致的验收证据"}


def grouped_usage(plan: dict[str, Any], fields: tuple[str, ...]) -> list[dict[str, Any]]:
    groups: dict[tuple[str, ...], list[dict[str, Any]]] = {}
    reasons: dict[tuple[str, ...], list[str]] = {}
    for domain in plan["domains"]:
        rows = domain["selected_events"]
        attribution_missing = any(field not in domain["attributable_dimensions"] for field in fields)
        if rows:
            for event in rows:
                key = tuple(
                    str(event.get(field) or "unknown") if field in domain["attributable_dimensions"] else "unknown"
                    for field in fields
                )
                groups.setdefault(key, []).append(event)
                if attribution_missing:
                    reasons.setdefault(key, []).append("counter-domain usage lacks explicit attribution for this split")
        elif domain["state"] == "unknown":
            first = domain["events"][0]
            key = tuple(str(first.get(field) or "unknown") if field in ("provider", "runtime") else "unknown" for field in fields)
            groups.setdefault(key, [])
            reasons.setdefault(key, []).extend(domain["reasons"])
    return [
        {"dimensions": dict(zip(fields, key)), "usage": aggregate_selected(groups[key], reasons.get(key))}
        for key in sorted(groups)
    ]


def category_usage(plan: dict[str, Any], category: str) -> dict[str, Any]:
    selected: list[dict[str, Any]] = []
    reasons: list[str] = []
    for domain in plan["domains"]:
        mentioned = any(category in event["categories"] for event in domain["events"])
        if not mentioned:
            continue
        if domain["state"] == "unknown":
            reasons.extend(domain["reasons"])
        elif "categories" not in domain["attributable_dimensions"]:
            selected.extend(domain["selected_events"])
            reasons.append("counter-domain usage lacks explicit category attribution")
        else:
            selected.extend(event for event in domain["selected_events"] if category in event["categories"])
    return aggregate_selected(selected, reasons)


def assert_group_conservation(canonical: dict[str, Any], groups: list[dict[str, Any]], label: str) -> None:
    for name in METRICS:
        if canonical[name]["value"] is None or any(group["usage"][name]["value"] is None for group in groups):
            continue
        grouped_total = sum(group["usage"][name]["value"] for group in groups)
        if grouped_total != canonical[name]["value"]:
            raise ValueError(f"{label} mutually exclusive buckets do not conserve {name}")


def model_switches(events: list[dict[str, Any]], plan: dict[str, Any]) -> list[dict[str, Any]]:
    selected_ids = {_event_identity(event) for event in plan["selected_events"]}
    attributable_ids = {
        _event_identity(event)
        for domain in plan["domains"]
        if "model_id" in domain["attributable_dimensions"]
        for event in domain["selected_events"]
    }

    def switch_usage(event: dict[str, Any]) -> dict[str, Any]:
        identity = _event_identity(event)
        if identity not in selected_ids or identity not in attributable_ids:
            return aggregate_selected([], ["switch-side usage is not selected and explicitly model-attributable"])
        return aggregate_selected([event])

    sessions: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for event in events:
        sessions.setdefault((event["provider"], event["runtime"], event["session_id"]), []).append(event)
    switches: list[dict[str, Any]] = []
    for (_, runtime, session_id), rows in sorted(sessions.items()):
        ordered = sorted(rows, key=lambda row: (row.get("occurred_at") or "9999", row["source"].get("record_index", 0), row["event_id"]))
        for previous, current in zip(ordered, ordered[1:]):
            before = (previous["provider"], previous["model_id"], previous["model_version"])
            after = (current["provider"], current["model_id"], current["model_version"])
            if before != after:
                switches.append({
                    "runtime": runtime, "session_id": session_id, "occurred_at": current.get("occurred_at"),
                    "from": {"provider": before[0], "model_id": before[1], "model_version": before[2], "event_id": previous["event_id"], "usage": switch_usage(previous)},
                    "to": {"provider": after[0], "model_id": after[1], "model_version": after[2], "event_id": current["event_id"], "usage": switch_usage(current)},
                })
    return switches


def four_axis_assessment(data: dict[str, Any]) -> dict[str, Any]:
    records = [item for item in data["receipts"] if item.get("kind") == "four_axis"]
    as_of = parse_time(data.get("evidence_as_of"))
    if not records or as_of is None:
        return {"axes": {}, "state": "unknown", "reasons": ["缺少四轴证据或有效 evidence_as_of"]}
    axes: dict[str, Any] = {}
    evidence_keys: dict[str, tuple[Any, Any, Any]] = {}
    reasons: list[str] = []
    for record in records:
        at = parse_time(record.get("evidence_at")); until = parse_time(record.get("valid_until")) if record.get("valid_until") else None
        if record.get("temporal_errors") or at is None or at > as_of or (record.get("valid_until") and (until is None or until < as_of)):
            reasons.append("四轴证据时间无效、来自未来或已过期")
            continue
        if not record.get("evidence_version") or not record.get("evidence_hash"):
            reasons.append("四轴证据缺少版本或 hash")
            continue
        for axis, value in (record.get("axes") or {}).items():
            identity = (record["evidence_version"], record["evidence_hash"], record["evidence_at"])
            if axis in axes and (axes[axis] != value or evidence_keys[axis] != identity):
                reasons.append(f"四轴 {axis} 存在冲突或不可证明的新旧覆盖")
            else:
                axes[axis] = value; evidence_keys[axis] = identity
    state = "measured" if not reasons and len(axes) == 4 else "unknown"
    return {"axes": axes if state == "measured" else {}, "state": state, "reasons": sorted(set(reasons)) or (["四轴证据不完整"] if state == "unknown" else [])}


def confidence(data: dict[str, Any], plan: dict[str, Any], canonical: dict[str, Any], monetary: dict[str, Any], budget: dict[str, Any], outcome: dict[str, Any], axes_assessment: dict[str, Any], lineage_present: bool) -> tuple[str, list[str]]:
    reasons: list[str] = []
    low = False
    if canonical["total_tokens"]["value"] is None:
        low = True; reasons.append("canonical usage 为 unknown")
    if budget["status"] == "unknown":
        low = True; reasons.append("预算判断为 unknown")
    if data["plan"]["money_budget"] is not None and monetary["value"] is None:
        low = True; reasons.append("货币预算存在但账单成本为 unknown")
    if data["diagnostics"].get("counter_ambiguities") or any(domain["state"] == "unknown" for domain in plan["domains"]):
        low = True; reasons.append("counter 顺序或 reset segment 存在歧义")
    if low:
        return "low", reasons
    medium_reasons: list[str] = []
    if outcome["state"] != "measured":
        medium_reasons.append("业务验收为 unknown")
    if axes_assessment["state"] != "measured":
        medium_reasons.append("四轴证据冲突、陈旧或不完整")
    if lineage_present:
        medium_reasons.append("存在 fork/subagent lineage")
    if monetary["value"] is None:
        medium_reasons.append("账单成本为 unknown")
    if data["diagnostics"].get("counter_resets_detected"):
        medium_reasons.append("检测到 counter reset，已分段但降低置信度")
    return ("medium", medium_reasons) if medium_reasons else ("high", ["telemetry、账单/预算、验收和四轴证据均完整且无 lineage/reset 歧义"])


def render(data: dict[str, Any]) -> dict[str, Any]:
    validate_normalized(data)
    events = data["events"]
    observation_plan = build_observation_plan(events)
    canonical = aggregate_plan(observation_plan)
    by_category = {name: category_usage(observation_plan, name) for name in CATEGORIES}
    by_provider = grouped_usage(observation_plan, ("provider",))
    by_runtime = grouped_usage(observation_plan, ("runtime",))
    by_model = grouped_usage(observation_plan, ("provider", "model_id", "model_version"))
    by_model_and_role = grouped_usage(observation_plan, ("provider", "model_id", "model_version", "agent_role"))
    by_model_and_stage = grouped_usage(observation_plan, ("provider", "model_id", "model_version", "stage"))
    assert_group_conservation(canonical, by_provider, "by_provider")
    assert_group_conservation(canonical, by_runtime, "by_runtime")
    assert_group_conservation(canonical, by_model, "by_model")
    assert_group_conservation(canonical, by_model_and_role, "by_model_and_role")
    assert_group_conservation(canonical, by_model_and_stage, "by_model_and_stage")
    monetary = money(data)
    estimated_monetary = estimated_money(data, observation_plan)
    budget = budget_status(data["plan"], canonical, monetary)
    outcome = acceptance(data)
    sessions: dict[tuple[str, str], dict[str, Any]] = {}
    lineage_present = False
    providers: set[str] = set()
    runtimes: set[str] = set()
    for event in events:
        key = (event["runtime"], event["session_id"])
        sessions.setdefault(key, {k: event.get(k) for k in ("provider", "runtime", "session_id", "parent_session_id", "forked_from_id", "lineage_type", "agent_role", "model_id", "model_version", "adapter_name", "adapter_version")})
        lineage_present |= event["lineage_type"] in {"fork", "subagent"} or bool(event.get("parent_session_id") or event.get("forked_from_id"))
        providers.add(event["provider"]); runtimes.add(event["runtime"])
    axes_assessment = four_axis_assessment(data)
    conf, conf_reasons = confidence(data, observation_plan, canonical, monetary, budget, outcome, axes_assessment, lineage_present)
    eligibility_reasons = [
        "本报告只观察一个 stable_task_id，不能自行证明真实独立匹配 A/B",
        "A/B 必须按 stable_task_id 与 accepted business slice 比较，不能按 session/reentry 数量比较",
    ]
    if lineage_present:
        eligibility_reasons.append("存在 fork/subagent lineage")
    if canonical["total_tokens"]["value"] is None:
        eligibility_reasons.append("canonical telemetry 不完整")
    if outcome["accepted_business_slice"] is not True:
        eligibility_reasons.append("accepted business slice 未得到明确一致确认")
    cache = cache_analysis(observation_plan)
    shape = task_shape(events, lineage_present, data["diagnostics"])
    switches = model_switches(events, observation_plan)
    shape["model_switch_count"] = len(switches)
    report = {
        "schema_version": "token-roi-report.v0.8",
        "report_only": True, "action_capabilities": [], "authorization_effect": "none",
        "report_contract": {
            "purpose": "task_token_analysis_with_roi_summary",
            "model_calls": 0, "network_calls": 0, "recommendations_generated": False,
            "analysis_layer": "actual", "roi_layer": "roi_summary",
        },
        "identity": {**data["identity"], "generated_at": data["evidence_as_of"]},
        "plan": {k: data["plan"][k] for k in ("size_tier", "stages", "model_seats")},
        "actual": {
            "observation_plan": public_observation_plan(observation_plan),
            "canonical_usage": canonical, "by_category": by_category,
            "by_provider": by_provider, "by_runtime": by_runtime,
            "by_model": by_model,
            "by_model_and_role": by_model_and_role,
            "by_model_and_stage": by_model_and_stage,
            "cache_analysis": cache, "task_shape": shape,
            "unknown_model_usage": aggregate_selected(
                [event for domain in observation_plan["domains"] for event in domain["selected_events"] if event["model_id"] == "unknown" or "model_id" not in domain["attributable_dimensions"]],
                ["model attribution is unknown"] if any("model_id" not in domain["attributable_dimensions"] and domain["selected_events"] for domain in observation_plan["domains"]) else [],
            ),
            "model_switches": switches,
            "model_capability_annotations": data["capability_profiles"],
            "authoritative_monetary_cost": monetary, "estimated_monetary_cost": estimated_monetary,
        },
        "budget": budget,
        "roi_summary": roi_summary(data["plan"], canonical, monetary, outcome),
        "lineage": {
            "sessions": list(sessions.values()), "providers": sorted(providers), "runtimes": sorted(runtimes),
            "counter_resets_detected": data["diagnostics"].get("counter_resets_detected", 0),
            "counter_ambiguities": data["diagnostics"].get("counter_ambiguities", 0),
            "subagent_or_fork_present": lineage_present, "economic_ab_eligible": False,
            "economic_ab_eligibility_reasons": eligibility_reasons,
        },
        "business_outcome": outcome,
        "evidence": {
            "confidence": conf, "confidence_reasons": conf_reasons, "sources": data["sources"],
            "four_axes": axes_assessment["axes"], "four_axis_assessment": axes_assessment, "diagnostics": data["diagnostics"],
        },
        "disclaimers": [
            "本报告工具没有管理权限，也不会自行安装或启用其他组件。",
            "provider、runtime、model 与 agent role 是不同维度；provider-specific token 不强行等同。",
            "cached input 与累计 input 不直接换算真实费用。",
            "模型能力只展示显式、版本化 capability profile 注释，不评分、不调度、不建议自动替换。",
            "换新会话是否节省总 Token 尚未证明；单任务数据不能作为经济 A/B。",
            "报告不调度 Agent，不唤醒模型，不创建或切换任务，不改变 gate、权限、测试、审计或任务终止。",
            "本工具只输出事实、证据状态与 ROI 证据边界，不生成开发建议、继续/暂停判断或模型替换建议。",
        ],
    }
    validate_report(report)
    return report


def show(value: Any) -> str:
    if value is None:
        return "无法判断"
    if isinstance(value, bool):
        return "是" if value else "否"
    return f"{value:,}" if isinstance(value, int) else str(value)


def zh_state(value: Any) -> str:
    return {
        "measured": "实测", "derived": "推导", "estimated": "估算", "unknown": "无法判断",
        "within": "预算内", "over": "超预算", "not_set": "未设置", "not_configured": "未设置",
        "high": "高", "medium": "中", "low": "低",
    }.get(str(value), str(value))


def zh_identity(value: Any) -> str:
    return "未记录" if value in (None, "", "unknown") else str(value)


def zh_unit(value: Any) -> str:
    return "币种未记录" if value in (None, "", "unknown", "currency") else str(value)


def zh_percent(metric_value: Any) -> str:
    return "无法判断" if metric_value is None else f"{show(metric_value)}%"


def zh_money(value: Any, unit: Any) -> str:
    return "无法判断" if value is None else f"{show(value)} {zh_unit(unit)}"


ZH_CATEGORY = {
    "manager": "管理",
    "worker": "执行",
    "development": "开发",
    "testing": "测试",
    "audit": "审计",
    "verification": "验证",
    "rework": "返工",
    "coordination": "协调",
    "context": "上下文",
    "handoff": "交接",
    "bootstrap": "启动恢复",
    "artifact_reread": "产物重读",
}


def zh_category(value: Any) -> str:
    return ZH_CATEGORY.get(str(value), zh_identity(value))


def zh_reason(value: Any) -> str:
    translations = {
        "missing realized benefit evidence for the same task, accepted slice, period, and currency":
            "缺少同一任务、同一验收切片、同一期间和币种的已实现收益证据",
        "no matched cohort evidence; this report does not rank tasks or models":
            "缺少匹配的对照组证据；本报告不对任务或模型排名",
    }
    return translations.get(str(value), str(value).replace(" tokens", " Token"))


def markdown(report: dict[str, Any]) -> str:
    canonical = report["actual"]["canonical_usage"]
    monetary = report["actual"]["authoritative_monetary_cost"]
    estimated_monetary = report["actual"]["estimated_monetary_cost"]
    seats = "、".join(f"{zh_category(seat.get('agent_role'))} Agent：{zh_identity(seat.get('model'))}" for seat in report["plan"]["model_seats"]) or "未提供"
    stages = "、".join(zh_category(stage) for stage in report["plan"]["stages"]) or "未提供"
    size_tier = {"tiny": "微型", "small": "小型", "medium": "中型", "large": "大型", "unknown": "未记录"}.get(report["plan"]["size_tier"], report["plan"]["size_tier"])
    lines = [
        "# 任务 Token 剖析与 ROI 汇报", "",
        f"- 任务：`{report['identity']['stable_task_id']}`（{report['identity']['project']}）",
        f"- 规模档位：{size_tier}", f"- 计划阶段：{stages}", f"- 计划模型席位：{seats}",
        f"- 预算状态：**{zh_state(report['budget']['status'])}**", f"- 证据置信度：**{zh_state(report['evidence']['confidence'])}**", "",
        "## Token 消耗明细", "",
        f"唯一汇总口径：输入={show(canonical['input_tokens']['value'])}，缓存输入={show(canonical['cached_input_tokens']['value'])}，输出={show(canonical['output_tokens']['value'])}，总计={show(canonical['total_tokens']['value'])} Token。",
        f"真实账单成本：{zh_money(monetary['value'], monetary['unit'])}（{zh_state(monetary['state'])}）。",
        f"显式价格证据估算：{zh_money(estimated_monetary['value'], estimated_monetary['unit'])}（{zh_state(estimated_monetary['state'])}，不替代真实账单）。", "",
        f"缓存输入占比：{zh_percent(report['actual']['cache_analysis']['cache_share_percent']['value'])}（{zh_state(report['actual']['cache_analysis']['cache_share_percent']['state'])}）。",
        f"任务观测：{report['actual']['task_shape']['session_count']} 个会话，{report['actual']['task_shape']['model_switch_count']} 次模型切换，观测跨度 {show(report['actual']['task_shape']['observed_span_seconds']['value'])} 秒。", "",
        "分类成本是重叠诊断视图，不能彼此相加：", "", "| 分类 | 总 Token | 状态 |", "|---|---:|---|",
    ]
    for name, usage in report["actual"]["by_category"].items():
        lines.append(f"| {zh_category(name)} | {show(usage['total_tokens']['value'])} | {zh_state(usage['total_tokens']['state'])} |")
    lines.extend(["", "## 模型维度分析", "", "| 服务提供方 | 模型标识 | 模型版本 | 总 Token | 状态 |", "|---|---|---|---:|---|"])
    for group in report["actual"]["by_model"]:
        dimensions = group["dimensions"]; total = group["usage"]["total_tokens"]
        lines.append(f"| {zh_identity(dimensions['provider'])} | {zh_identity(dimensions['model_id'])} | {zh_identity(dimensions['model_version'])} | {show(total['value'])} | {zh_state(total['state'])} |")
    lines.extend(["", "按模型 × Agent 角色：", "", "| 模型标识 | 模型版本 | Agent 角色 | 总 Token | 状态 |", "|---|---|---|---:|---|"])
    for group in report["actual"]["by_model_and_role"]:
        dimensions = group["dimensions"]; total = group["usage"]["total_tokens"]
        lines.append(f"| {zh_identity(dimensions['model_id'])} | {zh_identity(dimensions['model_version'])} | {zh_category(dimensions['agent_role'])} | {show(total['value'])} | {zh_state(total['state'])} |")
    lines.extend(["", "按模型 × 阶段：", "", "| 模型标识 | 模型版本 | 阶段 | 总 Token | 状态 |", "|---|---|---|---:|---|"])
    for group in report["actual"]["by_model_and_stage"]:
        dimensions = group["dimensions"]; total = group["usage"]["total_tokens"]
        lines.append(f"| {zh_identity(dimensions['model_id'])} | {zh_identity(dimensions['model_version'])} | {zh_category(dimensions['stage'])} | {show(total['value'])} | {zh_state(total['state'])} |")
    lines.append(f"\n模型身份未记录的用量：{show(report['actual']['unknown_model_usage']['total_tokens']['value'])} Token（{zh_state(report['actual']['unknown_model_usage']['total_tokens']['state'])}）。")
    if report["actual"]["model_switches"]:
        lines.append("\n模型切换：")
        for switch in report["actual"]["model_switches"]:
            lines.append(f"- {show(switch['occurred_at'])} · {zh_identity(switch['runtime'])}/{zh_identity(switch['session_id'])}：{zh_identity(switch['from']['model_id'])} → {zh_identity(switch['to']['model_id'])}。")
    roi = report["roi_summary"]
    execution = roi["token_budget_execution"]
    lines.extend(["", "## ROI 汇报层", ""])
    lines.append(f"- Token 预算执行：{zh_state(execution['status'])}；使用率 {zh_percent(execution['utilization_percent']['value'])}；剩余 {show(execution['remaining_tokens']['value'])} Token。")
    lines.append(f"- 财务 ROI：{show(roi['financial_roi']['value'])}（{zh_state(roi['financial_roi']['state'])}；{zh_reason(roi['financial_roi']['reason'])}）。")
    lines.append("- 本节只汇报预算执行与 ROI 证据是否齐备，不把预算内、验收通过或低 Token 等同于收益。")
    lines.extend(["", "## 证据判断", ""])
    lines.extend(f"- {zh_reason(reason)}" for reason in report["budget"]["reasons"])
    outcome = report["business_outcome"]
    lines.append(f"- 已验收业务切片：{show(outcome['accepted_business_slice'])}；切片={show(outcome['accepted_slice_id'])}；依据：{outcome['basis']}。")
    lines.append(f"- 计数器重置：{report['lineage']['counter_resets_detected']}；计数器歧义：{report['lineage']['counter_ambiguities']}；分支/子 Agent：{show(report['lineage']['subagent_or_fork_present'])}。")
    lines.append("- 经济 A/B 资格：不具备。原因：" + "；".join(report["lineage"]["economic_ab_eligibility_reasons"]) + "。")
    lines.extend(["", "## 边界声明", ""])
    lines.extend(f"- {item}" for item in report["disclaimers"])
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output-json", required=True)
    parser.add_argument("--output-markdown", required=True)
    args = parser.parse_args()
    data = json.loads(Path(args.input).expanduser().read_text(encoding="utf-8"), parse_constant=lambda value: (_ for _ in ()).throw(ValueError(f"non-finite JSON number: {value}")))
    report = render(data)
    json_path = Path(args.output_json).expanduser()
    markdown_path = Path(args.output_markdown).expanduser()
    for path in (json_path, markdown_path):
        reject_symlink_path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ValueError(f"output must be a regular non-symlink file: {path}")
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")
    markdown_path.write_text(markdown(report), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
