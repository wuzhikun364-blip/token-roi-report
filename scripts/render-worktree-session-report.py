#!/usr/bin/env python3
"""Render deterministic worktree/session statistics from normalized local evidence."""
from __future__ import annotations

import argparse
import importlib.util
from pathlib import Path
from typing import Any


def load_module(filename: str, name: str):
    path = Path(__file__).with_name(filename)
    spec = importlib.util.spec_from_file_location(name, path)
    if not spec or not spec.loader:
        raise RuntimeError(f"module unavailable: {filename}")
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


CORE = load_module("worktree-stats-core.py", "worktree_stats_core_render")
TOKEN_RENDERER = load_module("render-token-roi-report.py", "token_roi_renderer_binding")


def known_distinct(values: list[Any], label: str) -> dict[str, Any]:
    known = {value for value in values if isinstance(value, str) and value and value != "unknown"}
    if any(value in (None, "", "unknown") for value in values):
        return CORE.unknown_metric(f"{label} evidence is incomplete", len(known))
    return CORE.metric(len(known), "derived")


def state_counts(snapshots: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    unknown = sum(row["task_state"] == "unknown" for row in snapshots)
    result = {}
    for state in ("active", "blocked", "completed"):
        count = sum(row["task_state"] == state for row in snapshots)
        result[state] = CORE.unknown_metric("one or more latest session states are unknown", count) if unknown else CORE.metric(count, "derived")
    result["unknown"] = CORE.metric(unknown, "derived")
    return result


def worktree_rollup(snapshots: list[dict[str, Any]], as_of) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    worktrees: dict[str, list[dict[str, Any]]] = {}
    for row in snapshots:
        worktrees.setdefault(row["worktree_id"], []).append(row)
    dirty_known = 0
    dirty_unknown = 0
    unknown_head = 0
    divergences = []
    for worktree_id, rows in sorted(worktrees.items()):
        dirty_values = [row["dirty"] for row in rows]
        if any(value is True for value in dirty_values):
            dirty_known += 1
        elif any(value is None for value in dirty_values):
            dirty_unknown += 1
        heads = sorted({row["head_sha"] for row in rows if isinstance(row["head_sha"], str) and row["head_sha"] != "unknown"})
        if any(row["head_sha"] in (None, "unknown") for row in rows):
            unknown_head += 1
        if len(heads) > 1:
            divergences.append({"worktree_id": worktree_id, "head_shas": heads, "sessions": sorted(row["session_id"] for row in rows)})
    stale = 0
    freshness_unknown = 0
    for row in snapshots:
        freshness = row["evidence_freshness"]
        valid_until = freshness.get("valid_until")
        if freshness["state"] == "unknown" or valid_until is None:
            freshness_unknown += 1
        elif CORE.aware_utc(valid_until) < as_of:
            stale += 1
    dirty_metric = CORE.unknown_metric("one or more worktrees have unknown dirty state", dirty_known) if dirty_unknown else CORE.metric(dirty_known, "derived")
    return {
        "worktree_count": known_distinct([row["worktree_id"] for row in snapshots], "worktree"),
        "dirty_worktree_count": dirty_metric,
        "unknown_dirty_worktree_count": CORE.metric(dirty_unknown, "derived"),
        "owner_missing_session_count": CORE.metric(sum(row["owner_ref"] is None for row in snapshots), "derived"),
        "lease_missing_session_count": CORE.metric(sum(row["lease_ref"] is None for row in snapshots), "derived"),
        "stale_snapshot_count": CORE.unknown_metric("freshness is unknown for one or more snapshots", stale) if freshness_unknown else CORE.metric(stale, "derived"),
        "unknown_freshness_snapshot_count": CORE.metric(freshness_unknown, "derived"),
        "unknown_head_worktree_count": CORE.metric(unknown_head, "derived"),
    }, divergences


def bind_token_report(path: Path | None, stable_task_id: str, snapshots: list[dict[str, Any]], include_full: bool = False) -> dict[str, Any] | None:
    if path is None:
        return None
    resolved = path.expanduser().resolve(strict=True)
    token_report = CORE.strict_load(resolved)
    TOKEN_RENDERER.validate_report(token_report)
    report_task = token_report["identity"]["stable_task_id"]
    if report_task != stable_task_id:
        raise ValueError("Token ROI report stable_task_id differs from worktree statistics task")
    snapshot_sessions = {(row["provider"], row["runtime"], row["session_id"]) for row in snapshots}
    report_sessions = {
        (row["provider"], row["runtime"], row["session_id"])
        for row in token_report["lineage"]["sessions"]
    }
    missing = sorted(report_sessions - snapshot_sessions)
    economics = token_economics(token_report)
    return {
        "report_sha256": CORE.sha256_file(resolved),
        "canonical_token_usage": token_report["actual"]["canonical_usage"],
        "accepted_business_slice": {
            "state": token_report["business_outcome"]["state"],
            "accepted_slice_id": token_report["business_outcome"]["accepted_slice_id"],
            "accepted": token_report["business_outcome"]["accepted_business_slice"],
        },
        "report_session_count": len(report_sessions),
        "matched_session_count": len(report_sessions & snapshot_sessions),
        "missing_worktree_snapshot_sessions": [
            {"provider": provider, "runtime": runtime, "session_id": session_id}
            for provider, runtime, session_id in missing
        ],
        "token_economics": economics,
        "bound_full_report": token_report if include_full else None,
    }


def token_metric(value: float | int | None, state: str, unit: str, reason: str | None = None) -> dict[str, Any]:
    return {"value": value, "known_sum": value, "state": state, "unit": unit, "reason": reason}


def token_economics(token_report: dict[str, Any]) -> dict[str, Any]:
    """Build a conservative, non-financial Token budget assessment.

    This never treats acceptance as money, estimated price as a bill, or a budget
    ratio as financial ROI. Financial ROI stays unknown until explicit benefit
    evidence exists in a future versioned contract.
    """
    total = token_report["actual"]["canonical_usage"]["total_tokens"]
    budget = token_report["budget"]
    outcome = token_report["business_outcome"]
    token_limit = budget.get("token_limit")
    measured_cost = token_report["actual"]["authoritative_monetary_cost"]

    utilization = token_metric(None, "unknown", "percent", "missing or ambiguous canonical Token total")
    efficiency = token_metric(None, "unknown", "index_100", "missing accepted slice or Token budget evidence")
    assessment = "unknown"
    basis = "none"
    budget_status = "unknown"

    total_value = total.get("value")
    if token_limit is None:
        budget_status = "not_configured"
        utilization = token_metric(None, "unknown", "percent", "Token budget is not configured")
        efficiency = token_metric(None, "unknown", "index_100", "Token budget is not configured")
        assessment = "not_configured"
    elif not isinstance(token_limit, (int, float)) or token_limit <= 0:
        utilization = token_metric(None, "unknown", "percent", "Token budget must be greater than zero")
        efficiency = token_metric(None, "unknown", "index_100", "Token budget must be greater than zero")
    elif not isinstance(total_value, (int, float)):
        utilization = token_metric(None, "unknown", "percent", "canonical Token total is unknown")
    else:
        utilization = token_metric(round(total_value / token_limit * 100, 2), "derived", "percent")
        budget_status = "within" if total_value <= token_limit else "over"
        if outcome.get("accepted_business_slice") is True and outcome.get("state") == "measured":
            if total_value > 0:
                efficiency = token_metric(round(token_limit / total_value * 100, 2), "derived", "index_100")
                assessment = "economical" if total_value <= token_limit else "not_economical"
                basis = "accepted_slice_and_token_budget"
            else:
                efficiency = token_metric(None, "unknown", "index_100", "canonical Token total must be greater than zero")
        else:
            efficiency = token_metric(None, "unknown", "index_100", "no explicitly measured accepted business slice")

    return {
        "token_limit": token_limit,
        "token_budget_status": budget_status,
        "token_budget_utilization_percent": utilization,
        "token_budget_efficiency_index": efficiency,
        "token_economic_assessment": assessment,
        "assessment_basis": basis,
        "authoritative_monetary_cost": measured_cost,
        "money_limit": budget.get("money_limit"),
        "money_currency": budget.get("money_currency"),
        "financial_roi": token_metric(None, "unknown", "percent", "explicit benefit evidence is not available"),
    }


REPORT_FORMS = ("report_log", "full", "session_short")
LANGUAGES = ("zh-CN", "en")
REPORT_TRIGGERS = ("heartbeat", "stage_exit", "budget_alert", "anomaly", "manual")


def render(
    data: dict[str, Any], token_report_path: Path | None = None,
    report_form: str = "full", language: str = "zh-CN", report_trigger: str = "manual",
) -> dict[str, Any]:
    if report_form not in REPORT_FORMS:
        raise ValueError(f"unsupported report form: {report_form}")
    if language not in LANGUAGES:
        raise ValueError(f"unsupported language: {language}")
    if report_trigger not in REPORT_TRIGGERS:
        raise ValueError(f"unsupported report trigger: {report_trigger}")
    CORE.validate(data, "worktree-session-input.v0.5.json")
    snapshots = data["snapshots"]
    as_of = CORE.aware_utc(data["identity"]["observed_as_of"])
    if not snapshots:
        empty_reason = "no unambiguous latest snapshots for this stable task"
        base = {name: CORE.unknown_metric(empty_reason) for name in ("session_count", "root_session_count", "child_session_count", "agent_count", "provider_count", "runtime_count", "model_count")}
        base["states"] = {state: CORE.unknown_metric(empty_reason) for state in ("active", "blocked", "completed", "unknown")}
        worktree_summary = {name: CORE.unknown_metric(empty_reason) for name in ("worktree_count", "dirty_worktree_count", "unknown_dirty_worktree_count", "owner_missing_session_count", "lease_missing_session_count", "stale_snapshot_count", "unknown_freshness_snapshot_count", "unknown_head_worktree_count")}
        divergences = []
    else:
        base = {
            "session_count": CORE.metric(len(snapshots), "derived"),
            "root_session_count": CORE.metric(sum(row["parent_thread_id"] is None for row in snapshots), "derived"),
            "child_session_count": CORE.metric(sum(row["parent_thread_id"] is not None for row in snapshots), "derived"),
            "agent_count": known_distinct([row["agent_id"] for row in snapshots], "agent"),
            "provider_count": known_distinct([row["provider"] for row in snapshots], "provider"),
            "runtime_count": known_distinct([row["runtime"] for row in snapshots], "runtime"),
            "model_count": known_distinct([row["model_id"] for row in snapshots], "model"),
            "states": state_counts(snapshots),
        }
        worktree_summary, divergences = worktree_rollup(snapshots, as_of)
    summary = {**base, **worktree_summary}
    binding = bind_token_report(token_report_path, data["identity"]["stable_task_id"], snapshots, report_form == "full")
    family_payload = {
        "contract": "worktree-session-report-family.v0.7",
        "stable_task_id": data["identity"]["stable_task_id"],
        "observed_as_of": data["identity"]["observed_as_of"],
        "report_trigger": report_trigger,
        "source_evidence": data["sources"],
        "token_roi_report_sha256": binding["report_sha256"] if binding else None,
    }
    family_id = CORE.canonical_hash(family_payload)
    artifact_name = f"{family_id}.{language}.{report_form}.json"
    report = {
        "schema_version": "worktree-session-report.v0.7", "report_only": True,
        "action_capabilities": [], "authorization_effect": "none",
        "identity": data["identity"],
        "presentation": {"report_form": report_form, "language": language, "report_trigger": report_trigger},
        "audit_index": {
            "report_family_id": family_id,
            "current_artifact_name": artifact_name,
            "paired_full_report_artifact_name": None,
            "paired_full_report_canonical_sha256": None,
            "source_evidence_sha256": CORE.canonical_hash(data["sources"]),
        },
        "summary": summary,
        "latest_sessions": snapshots, "head_divergences": divergences,
        "token_roi_binding": binding, "diagnostics": data["diagnostics"],
        "disclaimers": ([
            "这是本地只读运行统计，不是授权、完成、业务验收或原始账单证据。",
            "脚本不发现、不创建、不切换会话或 Git 工作树；快照只能由外部工程闭环显式传入。",
            "本地归一化、统计和存档本身调用 0 个模型；外部采集若调用模型必须另行记账。",
        ] if language == "zh-CN" else [
            "This local report-only statistic is not authorization, completion, business acceptance, or original billing evidence.",
            "The scripts do not discover, create, or switch sessions or worktrees; snapshots must be supplied explicitly.",
            "Local normalization, reporting, and archiving use zero model tokens; external model-assisted collection must be accounted separately.",
        ]),
    }
    if report_form == "report_log":
        paired_full = render(data, token_report_path, "full", language, report_trigger)
        report["audit_index"]["paired_full_report_artifact_name"] = f"{family_id}.{language}.full.json"
        report["audit_index"]["paired_full_report_canonical_sha256"] = CORE.canonical_hash(paired_full)
    CORE.validate(report, "worktree-session-report.v0.7.json")
    return report


def fmt(value: dict[str, Any]) -> str:
    return "unknown" if value["value"] is None else str(value["value"])


def model_label(row: dict[str, Any]) -> str:
    version = row.get("model_version") or "unknown"
    effort = row.get("reasoning_effort") or "unknown"
    profile = row.get("inference_profile") or "unknown"
    tier = row.get("service_tier") or "unknown"
    return f"{row['model_id']}@{version} · effort={effort} · profile={profile} · tier={tier}"


def zh_metric(value: dict[str, Any], suffix: str = "") -> str:
    if value["value"] is None:
        known = value.get("known_sum")
        detail = f"；已知部分 {known}{suffix}" if isinstance(known, (int, float)) and known else ""
        return f"无法判断（证据不完整{detail}）"
    return f"{value['value']}{suffix}（{zh_state(value['state'])}）"


def zh_count(value: dict[str, Any]) -> str:
    """Render count metrics without leaking machine-state words into Chinese prose."""
    if value["value"] is not None:
        return str(value["value"])
    known = value.get("known_sum")
    if isinstance(known, (int, float)) and known:
        return f"无法判断（已知部分 {known}）"
    return "无法判断"


def zh_state(value: str) -> str:
    return {
        "active": "运行中", "blocked": "已阻塞", "completed": "已完成", "unknown": "无法判断",
        "measured": "实测", "derived": "推导", "estimated": "估算",
        "within": "预算内", "over": "已超预算", "not_configured": "未设置",
        "economical": "经济", "not_economical": "不经济",
        "high": "高", "medium": "中", "low": "低",
    }.get(value, value)


def zh_trigger(value: str) -> str:
    return {
        "heartbeat": "定期快照", "stage_exit": "阶段出口", "budget_alert": "预算提醒",
        "anomaly": "异常复核", "manual": "人工生成",
    }.get(value, value)


def zh_size(value: str) -> str:
    return {"small": "小型", "medium": "中型", "large": "大型"}.get(value, value)


def zh_stage(value: str) -> str:
    return {
        "manager": "管理", "worker": "执行", "development": "开发", "testing": "测试",
        "audit": "审计", "verification": "验证", "rework": "返工", "coordination": "协作",
        "context": "上下文", "handoff": "交接", "bootstrap": "启动准备",
        "artifact_reread": "产物重读", "reporting": "报告", "archive": "归档", "storage": "存储",
    }.get(value, value)


def zh_model_label(row: dict[str, Any]) -> str:
    model_id = row.get("model_id")
    provider = zh_optional(row.get("provider"))
    runtime = zh_optional(row.get("runtime"))
    if model_id in (None, "", "unknown"):
        return f"模型身份未记录（服务提供方：{provider}；运行环境：{runtime}）"
    details = []
    version = row.get("model_version")
    details.append(f"版本 {version}" if version not in (None, "", "unknown") else "版本未记录")
    if row.get("reasoning_effort") not in (None, "", "unknown"):
        details.append(f"推理档位 {row['reasoning_effort']}")
    if row.get("inference_profile") not in (None, "", "unknown"):
        details.append(f"运行配置 {row['inference_profile']}")
    if row.get("service_tier") not in (None, "", "unknown"):
        details.append(f"服务级别 {row['service_tier']}")
    return f"{model_id}（{'；'.join(details)}）"


def zh_optional(value: Any, unknown_label: str = "未记录") -> str:
    return unknown_label if value in (None, "", "unknown") else str(value)


def zh_bool(value: bool | None, true_label: str, false_label: str) -> str:
    if value is True:
        return true_label
    if value is False:
        return false_label
    return "无法判断"


def anomaly_count(report: dict[str, Any]) -> int:
    diagnostics = report["diagnostics"]
    return (
        len(diagnostics.get("conflicting_snapshot_ids", []))
        + len(diagnostics.get("ambiguous_latest_sessions", []))
        + diagnostics.get("rejected_invalid", 0)
        + diagnostics.get("rejected_wrong_task", 0)
        + len(report["head_divergences"])
    )


def markdown(report: dict[str, Any]) -> str:
    language = report["presentation"]["language"]
    report_form = report["presentation"]["report_form"]
    if report_form == "report_log":
        return log_markdown(report, language)
    if report_form == "session_short":
        return short_markdown(report, language)
    return full_markdown(report, language)


def log_markdown(report: dict[str, Any], language: str) -> str:
    summary = report["summary"]
    report_hash = CORE.canonical_hash(report)
    audit = report["audit_index"]
    binding = report["token_roi_binding"]
    token_value = "unknown" if binding is None or binding["canonical_token_usage"]["total_tokens"]["value"] is None else str(binding["canonical_token_usage"]["total_tokens"]["value"])
    if language == "en":
        lines = [
            "# Report log", "",
            f"- Task: `{report['identity']['stable_task_id']}`",
            f"- Evidence as of: `{report['identity']['observed_as_of']}`",
            f"- Canonical report SHA256: `{report_hash}`",
            f"- Report family ID: `{audit['report_family_id']}`",
            f"- Trigger: `{report['presentation']['report_trigger']}`",
            f"- Paired full artifact: `{audit['paired_full_report_artifact_name']}`",
            f"- Paired full report SHA256: `{audit['paired_full_report_canonical_sha256']}`",
            f"- Sessions / worktrees: {fmt(summary['session_count'])} / {fmt(summary['worktree_count'])}",
            f"- Canonical tokens: {token_value}",
            f"- Diagnostics requiring review: {anomaly_count(report)}",
            "- Meaning: one immutable report-only log record; it is not acceptance or authorization.",
        ]
    else:
        lines = [
            "# 审计报告日志", "",
            f"- 任务：`{report['identity']['stable_task_id']}`",
            f"- 证据截止时间：`{report['identity']['observed_as_of']}`",
            f"- 本报告校验值（SHA256）：`{report_hash}`",
            f"- 报告族 ID：`{audit['report_family_id']}`",
            f"- 生成原因：{zh_trigger(report['presentation']['report_trigger'])}",
            f"- 配套完整报告文件：`{audit['paired_full_report_artifact_name']}`",
            f"- 配套完整报告校验值（SHA256）：`{audit['paired_full_report_canonical_sha256']}`",
            f"- 会话数 / Git 工作树数：{zh_count(summary['session_count'])} / {zh_count(summary['worktree_count'])}",
            f"- 可核算 Token 总量：{'无法判断' if token_value == 'unknown' else token_value}",
            f"- 待复核诊断：{anomaly_count(report)}",
            "- 口径：这是单次不可变的只读审计索引，不代表业务验收或授权。",
        ]
    return "\n".join(lines) + "\n"


def short_markdown(report: dict[str, Any], language: str) -> str:
    summary = report["summary"]
    binding = report["token_roi_binding"]
    if language == "en":
        lines = [
            "# Session brief", "",
            f"- Task: `{report['identity']['stable_task_id']}` · as of `{report['identity']['observed_as_of']}`",
        ]
        if binding is None:
            lines.extend([
                "- Token consumption: unknown (no Token ROI report was explicitly bound)",
                "- Token budget utilization: unknown",
                "- Token budget efficiency index: unknown (non-financial)",
                "- Economic assessment: unknown; financial ROI cannot be calculated",
            ])
        else:
            usage = binding["canonical_token_usage"]
            econ = binding["token_economics"]
            lines.extend([
                f"- Token consumption: total {fmt(usage['total_tokens'])}; input {fmt(usage['input_tokens'])}; cached input {fmt(usage['cached_input_tokens'])}; output {fmt(usage['output_tokens'])}",
                f"- Token budget utilization: {fmt(econ['token_budget_utilization_percent'])}% ({econ['token_budget_status']})",
                f"- Token budget efficiency index: {fmt(econ['token_budget_efficiency_index'])} (100 = budget benchmark; non-financial)",
                f"- Economic assessment: {econ['token_economic_assessment']} (Token-budget basis)",
                "- Financial ROI: unknown (explicit benefit evidence is unavailable)",
            ])
        lines.extend([
            f"- Sessions: {fmt(summary['session_count'])} (root {fmt(summary['root_session_count'])} / child {fmt(summary['child_session_count'])})",
            f"- State: active {fmt(summary['states']['active'])}, blocked {fmt(summary['states']['blocked'])}, completed {fmt(summary['states']['completed'])}, unknown {fmt(summary['states']['unknown'])}",
            f"- Worktrees: {fmt(summary['worktree_count'])}; dirty {fmt(summary['dirty_worktree_count'])}; HEAD divergences {len(report['head_divergences'])}",
            f"- Review diagnostics: {anomaly_count(report)}", "", "## Latest sessions", "",
        ])
    else:
        lines = [
            "# 本次会话 Token 效益简报", "",
            f"- 任务：`{report['identity']['stable_task_id']}` · 证据截止：`{report['identity']['observed_as_of']}`",
        ]
        if binding is None:
            lines.extend([
                "- Token 消耗：无法判断（未显式绑定 Token 投入产出报告）",
                "- Token 预算使用率：无法判断",
                "- Token 预算效益指数：无法判断（非财务 ROI）",
                "- 经济性：无法判断；财务 ROI 无法计算",
            ])
        else:
            usage = binding["canonical_token_usage"]
            econ = binding["token_economics"]
            lines.extend([
                f"- Token 消耗：总量 {zh_metric(usage['total_tokens'])}；输入 {zh_metric(usage['input_tokens'])}；缓存输入 {zh_metric(usage['cached_input_tokens'])}；输出 {zh_metric(usage['output_tokens'])}",
                f"- Token 预算使用率：{zh_metric(econ['token_budget_utilization_percent'], '%')}；预算状态：{zh_state(econ['token_budget_status'])}",
                f"- Token 预算效益指数：{zh_metric(econ['token_budget_efficiency_index'])}；100 为预算基准，非财务 ROI",
                f"- 经济性（Token 预算口径）：{zh_state(econ['token_economic_assessment'])}",
                "- 财务 ROI：无法计算（缺少与本任务、同一验收成果绑定的明确收益证据）",
            ])
        lines.extend([
            f"- 会话数：{zh_count(summary['session_count'])}（根会话 {zh_count(summary['root_session_count'])} / 子会话 {zh_count(summary['child_session_count'])}）",
            f"- 状态：运行中 {zh_count(summary['states']['active'])}，已阻塞 {zh_count(summary['states']['blocked'])}，已完成 {zh_count(summary['states']['completed'])}，无法判断 {zh_count(summary['states']['unknown'])}",
            f"- Git 工作树：{zh_count(summary['worktree_count'])}；存在未提交改动 {zh_count(summary['dirty_worktree_count'])}；提交版本分叉 {len(report['head_divergences'])}",
            f"- 待复核诊断：{anomaly_count(report)}", "", "## 最新会话", "",
        ])
    for row in report["latest_sessions"]:
        if language == "en":
            lines.append(f"- Session `{row['session_id']}` · {row['task_state']} · `{model_label(row)}` · `{row['worktree_id']}`")
        else:
            lines.append(f"- 会话 `{row['session_id']}` · {zh_state(row['task_state'])} · {zh_model_label(row)} · Git 工作树 `{row['worktree_id']}`")
    if not report["latest_sessions"]:
        lines.append("- No unambiguous latest session snapshot." if language == "en" else "- 没有可无歧义采用的最新会话快照。")
    return "\n".join(lines) + "\n"


def full_markdown(report: dict[str, Any], language: str) -> str:
    summary = report["summary"]
    if language == "en":
        lines = [
            "# Task resource and execution retrospective", "",
            f"- Stable task: `{report['identity']['stable_task_id']}`",
            f"- Evidence as of: `{report['identity']['observed_as_of']}`",
            f"- Sessions: {fmt(summary['session_count'])} (root {fmt(summary['root_session_count'])} / child {fmt(summary['child_session_count'])})",
            f"- Agents / runtimes / models / worktrees: {fmt(summary['agent_count'])} / {fmt(summary['runtime_count'])} / {fmt(summary['model_count'])} / {fmt(summary['worktree_count'])}",
            f"- State: active {fmt(summary['states']['active'])}, blocked {fmt(summary['states']['blocked'])}, completed {fmt(summary['states']['completed'])}, unknown {fmt(summary['states']['unknown'])}",
            f"- Dirty worktrees: {fmt(summary['dirty_worktree_count'])}; dirty unknown: {fmt(summary['unknown_dirty_worktree_count'])}",
            f"- Missing owner: {fmt(summary['owner_missing_session_count'])}; missing lease: {fmt(summary['lease_missing_session_count'])}",
            f"- Stale: {fmt(summary['stale_snapshot_count'])}; freshness unknown: {fmt(summary['unknown_freshness_snapshot_count'])}",
            "", "## Latest session snapshots", "",
        ]
    else:
        lines = [
            "# 任务资源投入与执行复盘", "",
            f"- 稳定任务 ID：`{report['identity']['stable_task_id']}`",
            f"- 证据截止时间：`{report['identity']['observed_as_of']}`",
            f"- 会话数：{zh_count(summary['session_count'])}（根会话 {zh_count(summary['root_session_count'])} / 子会话 {zh_count(summary['child_session_count'])}）",
            f"- 执行角色 / 运行环境 / 模型 / Git 工作树：{zh_count(summary['agent_count'])} / {zh_count(summary['runtime_count'])} / {zh_count(summary['model_count'])} / {zh_count(summary['worktree_count'])}",
            f"- 状态：运行中 {zh_count(summary['states']['active'])}，已阻塞 {zh_count(summary['states']['blocked'])}，已完成 {zh_count(summary['states']['completed'])}，无法判断 {zh_count(summary['states']['unknown'])}",
            f"- 有未提交改动的工作树：{zh_count(summary['dirty_worktree_count'])}；改动状态无法确认：{zh_count(summary['unknown_dirty_worktree_count'])}",
            f"- 负责人信息缺失：{zh_count(summary['owner_missing_session_count'])}；租约信息缺失：{zh_count(summary['lease_missing_session_count'])}",
            f"- 过期快照：{zh_count(summary['stale_snapshot_count'])}；新鲜度无法确认：{zh_count(summary['unknown_freshness_snapshot_count'])}",
            "", "## 最新会话快照", "",
        ]
    if report["latest_sessions"]:
        for row in report["latest_sessions"]:
            if language == "en":
                lines.append(f"- `{row['provider']}/{row['runtime']}/{row['session_id']}`: {row['task_state']}; Agent `{row['agent_id'] or 'unknown'}`; model `{model_label(row)}`; worktree `{row['worktree_id']}`; HEAD `{row['head_sha'] or 'unknown'}`; dirty `{row['dirty'] if row['dirty'] is not None else 'unknown'}`")
            else:
                lines.append(
                    f"- `{zh_optional(row['provider'])}/{zh_optional(row['runtime'])}/{row['session_id']}`：{zh_state(row['task_state'])}；"
                    f"执行角色 `{zh_optional(row['agent_id'])}`；{zh_model_label(row)}；Git 工作树 `{row['worktree_id']}`；"
                    f"提交版本 `{zh_optional(row['head_sha'])}`；未提交改动：{zh_bool(row['dirty'], '有', '无')}"
                )
    else:
        lines.append("- No unambiguous latest snapshot." if language == "en" else "- 没有可无歧义采用的最新快照。")
    lines.extend(["", "## HEAD divergence" if language == "en" else "## 提交版本分叉", ""])
    if report["head_divergences"]:
        for item in report["head_divergences"]:
            if language == "en":
                lines.append(f"- worktree `{item['worktree_id']}` has multiple HEADs: {', '.join(item['head_shas'])}")
            else:
                lines.append(f"- Git 工作树 `{item['worktree_id']}` 出现多个提交版本：{', '.join(item['head_shas'])}")
    else:
        lines.append("- No provable HEAD divergence in one worktree." if language == "en" else "- 未发现同一 Git 工作树存在可证明的提交版本分叉。")
    lines.extend(["", "## Token ROI binding" if language == "en" else "## Token 投入产出摘要", ""])
    binding = report["token_roi_binding"]
    if binding is None:
        lines.append("- No Token ROI report was bound explicitly." if language == "en" else "- 未显式绑定 Token 投入产出报告，Token 消耗、预算效益和财务 ROI 均无法判断。")
    else:
        total = binding["canonical_token_usage"]["total_tokens"]
        econ = binding["token_economics"]
        if language == "en":
            lines.append(f"- Report SHA256: `{binding['report_sha256']}`")
            lines.append(f"- Canonical total tokens: {total['value'] if total['value'] is not None else 'unknown'} ({total['state']})")
            lines.append(f"- Accepted business slice: {binding['accepted_business_slice']['state']} / `{binding['accepted_business_slice']['accepted_slice_id'] or 'unknown'}`")
            lines.append(f"- Report-session coverage: {binding['matched_session_count']}/{binding['report_session_count']}; missing snapshots {len(binding['missing_worktree_snapshot_sessions'])}")
            lines.append(f"- Token budget utilization / efficiency index: {fmt(econ['token_budget_utilization_percent'])}% / {fmt(econ['token_budget_efficiency_index'])}")
            lines.append(f"- Economic assessment: {econ['token_economic_assessment']} (Token-budget basis); financial ROI unknown")
        else:
            acceptance = binding["accepted_business_slice"]
            accepted_text = zh_bool(acceptance["accepted"], "已验收", "未验收")
            lines.append(f"- 配套 Token 报告校验值（SHA256）：`{binding['report_sha256']}`")
            lines.append(f"- 可核算 Token 总量：{zh_metric(total)}")
            lines.append(f"- 业务成果：{accepted_text}；验收切片 `{zh_optional(acceptance['accepted_slice_id'])}`；证据状态 {zh_state(acceptance['state'])}")
            lines.append(f"- 会话覆盖：Token 报告记录 {binding['report_session_count']} 个会话，其中 {binding['matched_session_count']} 个有工作树快照，缺少 {len(binding['missing_worktree_snapshot_sessions'])} 个")
            lines.append(f"- Token 预算使用率：{zh_metric(econ['token_budget_utilization_percent'], '%')}；预算效益指数：{zh_metric(econ['token_budget_efficiency_index'])}")
            lines.append(f"- 经济性（Token 预算口径）：{zh_state(econ['token_economic_assessment'])}；财务 ROI：无法计算（缺少明确收益证据）")
        bound = binding["bound_full_report"]
        if bound is not None:
            budget = bound["budget"]
            measured_money = bound["actual"]["authoritative_monetary_cost"]
            estimated_money = bound["actual"]["estimated_monetary_cost"]
            if language == "en":
                lines.extend([
                    "", "## Full Token ROI retrospective", "",
                    f"- Size / stages: {bound['plan']['size_tier']} / {', '.join(bound['plan']['stages'])}",
                    f"- Budget: {budget['status']} · token limit {budget['token_limit'] if budget['token_limit'] is not None else 'unknown'} · money limit {budget['money_limit'] if budget['money_limit'] is not None else 'unknown'} {budget['money_currency'] or 'unknown'}",
                    f"- Authoritative bill: {measured_money['value'] if measured_money['value'] is not None else 'unknown'} {measured_money['unit']} ({measured_money['state']})",
                    f"- Estimated money: {estimated_money['value'] if estimated_money['value'] is not None else 'unknown'} {estimated_money['unit']} ({estimated_money['state']})",
                    f"- Evidence confidence: {bound['evidence']['confidence']}",
                    "", "### Model usage", "",
                    "| provider | model_id | version | total tokens | state |",
                    "|---|---|---|---:|---|",
                ])
            else:
                lines.extend([
                    "", "## 完整 Token 投入产出复盘", "",
                    f"- 任务规模 / 阶段：{zh_size(bound['plan']['size_tier'])} / {'、'.join(zh_stage(item) for item in bound['plan']['stages'])}",
                    f"- 预算：{zh_state(budget['status'])}；Token 上限 {zh_optional(budget['token_limit'], '未设置')}；金额上限 {zh_optional(budget['money_limit'], '未设置')} {zh_optional(budget['money_currency'], '')}",
                    f"- 权威账单：{zh_metric(measured_money, ' ' + measured_money['unit'])}",
                    f"- 估算金额：{zh_metric(estimated_money, ' ' + estimated_money['unit'])}（不等同权威账单）",
                    f"- 证据置信度：{zh_state(bound['evidence']['confidence'])}",
                    "", "### 按模型统计", "",
                    "| 服务提供方 | 模型标识 | 模型版本 | Token 总量 | 证据状态 |",
                    "|---|---|---|---:|---|",
                ])
            for item in bound["actual"]["by_model"]:
                dimensions = item["dimensions"]
                metric_value = item["usage"]["total_tokens"]
                if language == "zh-CN" and dimensions["model_id"] == "unknown":
                    if metric_value.get("known_sum"):
                        lines.append(f"\n- 另有 {metric_value['known_sum']} Token 的已知部分无法归属到具体模型；为避免串账，不纳入上表。")
                    continue
                value = metric_value["value"] if metric_value["value"] is not None else ("无法判断" if language == "zh-CN" else "unknown")
                state = zh_state(metric_value["state"]) if language == "zh-CN" else metric_value["state"]
                version = zh_optional(dimensions["model_version"]) if language == "zh-CN" else dimensions["model_version"]
                lines.append(f"| {dimensions['provider']} | {dimensions['model_id']} | {version} | {value} | {state} |")
            accepted = bound["business_outcome"]
            accepted_label = accepted["accepted_business_slice"] if accepted["accepted_business_slice"] is not None else "unknown"
            if language == "en":
                lines.extend(["", f"- Accepted business slice: {accepted_label} · `{accepted['accepted_slice_id'] or 'unknown'}` ({accepted['state']})"])
            else:
                lines.extend(["", f"- 业务成果：{zh_bool(accepted['accepted_business_slice'], '已验收', '未验收')}；验收切片 `{zh_optional(accepted['accepted_slice_id'])}`；证据状态 {zh_state(accepted['state'])}"])
    lines.extend(["", "## Boundaries" if language == "en" else "## 使用边界", "", *[f"- {item}" for item in report["disclaimers"]]])
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--token-roi-report")
    parser.add_argument("--output-json", required=True)
    parser.add_argument("--output-markdown", required=True)
    parser.add_argument("--report-form", choices=REPORT_FORMS, default="full")
    parser.add_argument("--language", choices=LANGUAGES, default="zh-CN")
    parser.add_argument("--report-trigger", choices=REPORT_TRIGGERS, default="manual")
    args = parser.parse_args()
    data = CORE.strict_load(Path(args.input).expanduser().resolve(strict=True))
    report = render(data, Path(args.token_roi_report) if args.token_roi_report else None, args.report_form, args.language, args.report_trigger)
    CORE.safe_write(Path(args.output_json).expanduser(), CORE.json_bytes(report))
    CORE.safe_write(Path(args.output_markdown).expanduser(), markdown(report).encode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
