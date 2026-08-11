from __future__ import annotations

import ast
import copy
import hashlib
import importlib.util
import json
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COLLECTOR_PATH = ROOT / "scripts" / "collect-token-roi-inputs.py"
RENDERER_PATH = ROOT / "scripts" / "render-token-roi-report.py"
ARCHIVER_PATH = ROOT / "scripts" / "archive-token-roi-report.py"
VERIFIER_PATH = ROOT / "scripts" / "verify-token-roi-archive.py"


def verify_command(archive: Path, expected_hash: str | None = None) -> list[str]:
    anchor = expected_hash or hashlib.sha256((archive / "manifest.json").read_bytes()).hexdigest()
    return [sys.executable, str(VERIFIER_PATH), "--archive", str(archive), "--expected-manifest-sha256", anchor]


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


COLLECTOR = load(COLLECTOR_PATH, "token_roi_collector")
RENDERER = load(RENDERER_PATH, "token_roi_renderer")


def args_for(path: Path, task: str = "task-1", **overrides):
    values = {
        "stable_task_id": task, "project": "demo", "size_tier": "small",
        "planned_stage": ["development", "testing"], "planned_seat": ["manager:model-a"],
        "token_budget": 10000, "money_budget": 5.0, "money_budget_currency": "USD",
        "accepted_slice_id": "slice-1", "evidence_as_of": "2026-08-11T00:00:00Z", "input": [str(path)],
    }
    values.update(overrides)
    return type("Args", (), values)()


class TokenRoiReportTests(unittest.TestCase):
    def write(self, temporary: str, rows: list[dict], name: str = "input.json") -> Path:
        path = Path(temporary) / name
        path.write_text(json.dumps(rows, allow_nan=True), encoding="utf-8")
        return path

    def collect_rows(self, rows: list[dict], task: str = "task-1", **overrides):
        rows = copy.deepcopy(rows)
        for row in rows:
            if "task_allocation" not in row:
                native_task = row.get("stable_task_id") or row.get("task_id")
                issue = row.get("issue") if isinstance(row.get("issue"), dict) else {}
                native_task = native_task or issue.get("id")
                if native_task:
                    row["task_allocation"] = {"stable_task_id": native_task, "method": "explicit-test-fixture"}
            kind = COLLECTOR.evidence_kind(row)
            if COLLECTOR.usage_expected(kind, row) and "occurred_at" not in row and "timestamp" not in row:
                row["occurred_at"] = "2026-01-01T00:00:00Z"
        with tempfile.TemporaryDirectory() as tmp:
            return COLLECTOR.collect(args_for(self.write(tmp, rows), task, **overrides))

    def make_archive(self, root: Path, rows: list[dict] | None = None):
        root.mkdir(parents=True, exist_ok=True)
        input_path = root / "input.json"
        input_path.write_text(json.dumps(rows or [{"type":"model_usage","task_allocation":{"stable_task_id":"task-1","method":"explicit-test-fixture"},"event_id":"e","usage":{"input_tokens":1,"cached_input_tokens":0,"output_tokens":1}}]), encoding="utf-8")
        normalized = COLLECTOR.collect(args_for(input_path, evidence_as_of="2026-01-01T00:00:00Z", money_budget=None, money_budget_currency=None, accepted_slice_id=None))
        report = RENDERER.render(normalized)
        normalized_path, report_path, markdown_path = root / "n.json", root / "r.json", root / "r.md"
        normalized_path.write_text(json.dumps(normalized), encoding="utf-8")
        report_path.write_text(json.dumps(report), encoding="utf-8")
        markdown_path.write_text(RENDERER.markdown(report), encoding="utf-8")
        result = subprocess.run([
            sys.executable, str(ARCHIVER_PATH), "--normalized-input", str(normalized_path),
            "--report-json", str(report_path), "--report-markdown", str(markdown_path),
            "--archive-dir", str(root / "archive"), "--report-run-id", "run",
            "--created-at", "2026-01-01T00:00:00Z",
        ], check=True, capture_output=True, text=True)
        created = json.loads(result.stdout)
        return Path(created["archive"]), created["manifest_sha256"]

    def test_complete_telemetry_real_bill_and_acceptance(self) -> None:
        data = COLLECTOR.collect(args_for(ROOT / "fixtures" / "complete-telemetry.json", "roi-demo"))
        report = RENDERER.render(data)
        self.assertEqual(2770, report["actual"]["canonical_usage"]["total_tokens"]["value"])
        self.assertEqual(1.25, report["actual"]["authoritative_monetary_cost"]["value"])
        self.assertEqual("high", report["evidence"]["confidence"])
        self.assertTrue(report["business_outcome"]["accepted_business_slice"])
        self.assertFalse(report["lineage"]["economic_ab_eligible"])
        self.assertTrue(report["lineage"]["economic_ab_eligibility_reasons"])

    def test_v08_is_task_token_analysis_with_fact_only_roi_layer(self) -> None:
        data = COLLECTOR.collect(args_for(ROOT / "fixtures" / "complete-telemetry.json", "roi-demo"))
        report = RENDERER.render(data)
        self.assertEqual("token-roi-report.v0.8", report["schema_version"])
        self.assertEqual("task_token_analysis_with_roi_summary", report["report_contract"]["purpose"])
        self.assertEqual(0, report["report_contract"]["model_calls"])
        self.assertFalse(report["report_contract"]["recommendations_generated"])
        self.assertIn("cache_analysis", report["actual"])
        self.assertIn("task_shape", report["actual"])
        self.assertNotIn("recommendations", report)
        rendered = RENDERER.markdown(report)
        self.assertIn("# 任务 Token 剖析与 ROI 汇报", rendered)
        self.assertIn("## Token 消耗明细", rendered)
        self.assertIn("## ROI 汇报层", rendered)
        self.assertNotIn("## 建议", rendered)
        for forbidden in ("recommendations", "next_step", "next_check"):
            mutated = copy.deepcopy(report)
            mutated[forbidden] = []
            with self.assertRaises(ValueError):
                RENDERER.validate_report(mutated)

    def test_mixed_known_and_wholly_missing_usage_propagates_unknown(self) -> None:
        data = COLLECTOR.collect(args_for(ROOT / "fixtures" / "missing-telemetry.json", "roi-missing", money_budget=None, money_budget_currency=None, accepted_slice_id=None))
        self.assertEqual(2, len(data["events"]))
        report = RENDERER.render(data)
        usage = report["actual"]["canonical_usage"]
        self.assertIsNone(usage["input_tokens"]["value"])
        self.assertEqual(1200, usage["input_tokens"]["known_sum"])
        self.assertIsNone(usage["total_tokens"]["value"])
        self.assertEqual("unknown", report["budget"]["status"])

    def test_pure_receipt_does_not_enter_canonical_usage(self) -> None:
        rows = [{"evidence_type":"handoff","task_id":"task-1","event_id":"h","status":"received"}]
        data = self.collect_rows(rows, money_budget=None, money_budget_currency=None, accepted_slice_id=None)
        self.assertEqual([], data["events"])
        self.assertEqual(1, len(data["receipts"]))

    def test_other_task_bill_acceptance_and_four_axis_are_filtered(self) -> None:
        rows = [
            {"type":"model_usage","task_id":"task-1","event_id":"e","usage":{"input_tokens":10,"output_tokens":1,"cached_input_tokens":2}},
            {"evidence_type":"billing","bill_id":"other-bill","task_allocation":{"stable_task_id":"OTHER"},"billing_source":"invoice","pricing_version":"v1","period_start":"2026-01-01T00:00:00Z","period_end":"2026-01-02T00:00:00Z","currency":"USD","amount":99},
            {"evidence_type":"business_acceptance","task_id":"OTHER","slice_id":"slice-1","accepted":True,"evidence_at":"2026-01-01T00:00:00Z","evidence_version":"v1","evidence_hash":"a"*64},
            {"evidence_type":"four_axis","task_id":"OTHER","axes":{"code":"pass","tests":"pass","runtime":"pass","business":"pass"}},
        ]
        data = self.collect_rows(rows)
        report = RENDERER.render(data)
        self.assertEqual([], data["authoritative_bills"])
        self.assertEqual([], data["receipts"])
        self.assertIsNone(report["actual"]["authoritative_monetary_cost"]["value"])
        self.assertIsNone(report["business_outcome"]["accepted_business_slice"])
        self.assertEqual({}, report["evidence"]["four_axes"])

    def test_duplicate_bill_does_not_double_charge(self) -> None:
        bill = {"evidence_type":"billing","bill_id":"b1","task_allocation":{"stable_task_id":"task-1"},"billing_source":"invoice","pricing_version":"v1","period_start":"2026-01-01T00:00:00Z","period_end":"2026-01-02T00:00:00Z","currency":"USD","amount":2.5}
        data = self.collect_rows([bill, copy.deepcopy(bill)], accepted_slice_id=None)
        report = RENDERER.render(data)
        self.assertEqual(2.5, report["actual"]["authoritative_monetary_cost"]["value"])
        self.assertEqual(1, data["diagnostics"]["duplicate_bills_ignored"])

    def test_overlapping_bills_make_money_unknown(self) -> None:
        common = {"evidence_type":"billing","task_allocation":{"stable_task_id":"task-1"},"billing_source":"invoice","pricing_version":"v1","currency":"USD","amount":2}
        rows = [
            common | {"bill_id":"b1","period_start":"2026-01-01T00:00:00Z","period_end":"2026-01-03T00:00:00Z"},
            common | {"bill_id":"b2","period_start":"2026-01-02T00:00:00Z","period_end":"2026-01-04T00:00:00Z"},
        ]
        report = RENDERER.render(self.collect_rows(rows, accepted_slice_id=None))
        self.assertIsNone(report["actual"]["authoritative_monetary_cost"]["value"])
        self.assertEqual("unknown", report["budget"]["status"])

    def test_nan_infinity_negative_bill_rejected_and_budget_rejected(self) -> None:
        base = {"evidence_type":"billing","task_allocation":{"stable_task_id":"task-1"},"billing_source":"invoice","pricing_version":"v1","period_start":"2026-01-01T00:00:00Z","period_end":"2026-01-02T00:00:00Z","currency":"USD"}
        for index, value in enumerate((math.nan, math.inf, -1)):
            data = self.collect_rows([base | {"bill_id":f"b{index}","amount":value}], accepted_slice_id=None)
            self.assertTrue(data["diagnostics"]["rejected_billing_records"])
            self.assertIsNone(RENDERER.render(data)["actual"]["authoritative_monetary_cost"]["value"])
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write(tmp, [])
            with self.assertRaises(ValueError):
                COLLECTOR.collect(args_for(path, money_budget=math.nan))

    def test_money_budget_requires_currency(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write(tmp, [])
            with self.assertRaises(ValueError):
                COLLECTOR.collect(args_for(path, money_budget=5, money_budget_currency=None))

    def test_estimated_usage_is_never_upgraded_to_measured(self) -> None:
        rows = [{"type":"model_usage","task_id":"task-1","event_id":"e","usage_state":"estimated","usage":{"input_tokens":100,"cached_input_tokens":50,"output_tokens":10}}]
        report = RENDERER.render(self.collect_rows(rows, money_budget=None, money_budget_currency=None, accepted_slice_id=None))
        self.assertEqual("estimated", report["actual"]["canonical_usage"]["input_tokens"]["state"])
        self.assertEqual("estimated", report["actual"]["canonical_usage"]["total_tokens"]["state"])
        self.assertEqual("unknown", report["budget"]["status"])
        execution = report["roi_summary"]["token_budget_execution"]
        self.assertEqual("unknown", execution["status"])
        self.assertIsNone(execution["utilization_percent"]["value"])

    def test_chinese_model_unknown_is_human_readable_without_guessing(self) -> None:
        rows = [{
            "type":"model_usage", "task_id":"task-1", "event_id":"unknown-model",
            "provider":"codex", "runtime":"codex", "model_id":"unknown", "model_version":"unknown",
            "usage":{"input_tokens":10,"cached_input_tokens":2,"output_tokens":1},
        }]
        report = RENDERER.render(self.collect_rows(rows, money_budget=None, money_budget_currency=None, accepted_slice_id=None))
        rendered = RENDERER.markdown(report)
        self.assertIn("| codex | 未记录 | 未记录 |", rendered)
        self.assertNotIn("unknown@unknown", rendered)
        self.assertNotIn("| codex | unknown | unknown |", rendered)

    def test_generic_metric_level_state_is_preserved(self) -> None:
        rows = [{
            "schema_version":"token-roi-lifecycle-evidence.v0.3", "type":"model_usage",
            "stable_task_id":"task-1", "event_id":"e", "provider":"generic", "runtime":"runner",
            "usage":{"input_tokens":{"value":100,"state":"estimated"}, "cached_input_tokens":{"value":20,"state":"derived"}, "output_tokens":{"value":10,"state":"measured"}},
        }]
        report = RENDERER.render(self.collect_rows(rows, money_budget=None, money_budget_currency=None, accepted_slice_id=None))
        usage = report["actual"]["canonical_usage"]
        self.assertEqual("estimated", usage["input_tokens"]["state"])
        self.assertEqual("derived", usage["cached_input_tokens"]["state"])
        self.assertEqual("estimated", usage["total_tokens"]["state"])

    def test_acceptance_missing_conflict_stale_and_multiple_slices_unknown(self) -> None:
        base = {"evidence_type":"business_acceptance","task_id":"task-1","slice_id":"slice-1","evidence_at":"2026-01-01T00:00:00Z","evidence_version":"v1","evidence_hash":"a"*64}
        cases = [
            [],
            [base],
            [base | {"accepted":True}, base | {"accepted":False}],
            [base | {"accepted":True,"valid_until":"2026-01-02T00:00:00Z"}],
            [base | {"accepted":True}, base | {"accepted":True,"slice_id":"slice-2"}],
        ]
        for index, rows in enumerate(cases):
            selected = None if index == 4 else "slice-1"
            report = RENDERER.render(self.collect_rows(rows, accepted_slice_id=selected, money_budget=None, money_budget_currency=None))
            self.assertIsNone(report["business_outcome"]["accepted_business_slice"], index)
            self.assertEqual("unknown", report["business_outcome"]["state"])

    def test_money_budget_unknown_caps_confidence_low(self) -> None:
        rows = [
            {"type":"model_usage","task_id":"task-1","event_id":"e","usage":{"input_tokens":10,"cached_input_tokens":2,"output_tokens":1}},
            {"evidence_type":"four_axis","task_id":"task-1","axes":{"code":"pass","tests":"pass","runtime":"pass","business":"pass"}},
            {"evidence_type":"business_acceptance","task_id":"task-1","slice_id":"slice-1","accepted":True,"evidence_at":"2026-01-01T00:00:00Z","evidence_version":"v1","evidence_hash":"a"*64},
        ]
        report = RENDERER.render(self.collect_rows(rows))
        self.assertEqual("unknown", report["budget"]["status"])
        self.assertEqual("low", report["evidence"]["confidence"])

    def test_source_hash_changes_when_content_changes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write(tmp, [{"type":"model_usage","task_id":"task-1","event_id":"e1"}])
            first = COLLECTOR.collect(args_for(path, money_budget=None, money_budget_currency=None))["sources"][0]["sha256"]
            path.write_text(json.dumps([{"type":"model_usage","task_id":"task-1","event_id":"e2"}]), encoding="utf-8")
            second = COLLECTOR.collect(args_for(path, money_budget=None, money_budget_currency=None))["sources"][0]["sha256"]
        self.assertNotEqual(first, second)

    def test_generic_codex_claude_multica_share_contract_and_traceability(self) -> None:
        data = COLLECTOR.collect(args_for(ROOT / "fixtures" / "multi-agent.json", "roi-multi", money_budget=None, money_budget_currency=None, accepted_slice_id=None))
        required = {"stable_task_id", "provider", "runtime", "agent_role", "model_id", "model_version", "service_tier", "reasoning_effort", "inference_profile", "session_id", "lineage_type", "usage_semantics", "usage", "evidence_state", "provider_specific_usage", "adapter_name", "adapter_version", "source"}
        adapters = {event["adapter_name"] for event in data["events"]}
        self.assertTrue({"generic-json-contract", "claude-code-contract", "multica-contract", "k3-explicit-contract", "mimo-explicit-contract", "openhands-explicit-contract"} <= adapters)
        self.assertEqual({"generic_contract"}, {event["adapter_maturity"] for event in data["events"]})
        for event in data["events"]:
            self.assertTrue(required <= set(event))
            self.assertEqual(64, len(event["source"]["sha256"]))

    def test_provider_specific_missing_fields_stay_unknown(self) -> None:
        data = COLLECTOR.collect(args_for(ROOT / "fixtures" / "multi-agent.json", "roi-multi", money_budget=None, money_budget_currency=None, accepted_slice_id=None))
        k3 = next(event for event in data["events"] if event["provider"] == "k3")
        self.assertTrue(all(observation["state"] == "unknown" and observation["value"] is None for observation in k3["usage"].values()))
        claude = next(event for event in data["events"] if event["provider"] == "claude")
        self.assertIn("cache_creation_input_tokens", claude["provider_specific_usage"])

    def test_cross_runtime_counters_are_not_differenced(self) -> None:
        rows = [
            {"type":"model_usage","task_id":"task-1","provider":"generic","runtime":"r1","session_id":"same","event_id":"e1","usage_semantics":"cumulative_counter","counter_domain_id":"provider-total","counter_sequence":1,"usage":{"input_tokens":100,"cached_input_tokens":50,"output_tokens":10}},
            {"type":"model_usage","task_id":"task-1","provider":"generic","runtime":"r2","session_id":"same","event_id":"e2","usage_semantics":"cumulative_counter","counter_domain_id":"provider-total","counter_sequence":2,"usage":{"input_tokens":150,"cached_input_tokens":70,"output_tokens":15}},
        ]
        report = RENDERER.render(self.collect_rows(rows, money_budget=None, money_budget_currency=None, accepted_slice_id=None))
        self.assertEqual(275, report["actual"]["canonical_usage"]["total_tokens"]["value"])

    def test_counter_reset_detected_and_segmented(self) -> None:
        rows = [
            {"type":"model_usage","task_id":"task-1","runtime":"r","session_id":"s","event_id":"e1","usage_semantics":"cumulative_counter","counter_domain_id":"provider-total","counter_sequence":1,"usage":{"input_tokens":100,"cached_input_tokens":50,"output_tokens":10}},
            {"type":"model_usage","task_id":"task-1","runtime":"r","session_id":"s","event_id":"e2","usage_semantics":"cumulative_counter","counter_domain_id":"provider-total","counter_sequence":2,"usage":{"input_tokens":180,"cached_input_tokens":90,"output_tokens":20}},
            {"type":"model_usage","task_id":"task-1","runtime":"r","session_id":"s","event_id":"e3","usage_semantics":"cumulative_counter","counter_domain_id":"provider-total","counter_sequence":3,"usage":{"input_tokens":30,"cached_input_tokens":10,"output_tokens":4}},
        ]
        report = RENDERER.render(self.collect_rows(rows, money_budget=None, money_budget_currency=None, accepted_slice_id=None))
        self.assertEqual(1, report["lineage"]["counter_resets_detected"])
        self.assertEqual(234, report["actual"]["canonical_usage"]["total_tokens"]["value"])

    def test_normalized_input_strict_validation(self) -> None:
        data = self.collect_rows([], money_budget=None, money_budget_currency=None, accepted_slice_id=None)
        data["unexpected"] = True
        with self.assertRaises(ValueError):
            RENDERER.render(data)

    def test_deterministic_render_and_capability_boundary(self) -> None:
        data = COLLECTOR.collect(args_for(ROOT / "fixtures" / "complete-telemetry.json", "roi-demo"))
        self.assertEqual(RENDERER.render(data), RENDERER.render(data))
        report = RENDERER.render(data)
        self.assertTrue(report["report_only"]); self.assertEqual([], report["action_capabilities"]); self.assertEqual("none", report["authorization_effect"])

    def test_no_network_model_process_or_task_control_code_paths(self) -> None:
        forbidden_imports = {"socket", "urllib", "http", "requests", "aiohttp", "openai", "anthropic", "subprocess"}
        forbidden_calls = {"system", "popen", "fork", "exec", "spawn", "urlopen", "create_thread", "send_message_to_thread"}
        for path in (COLLECTOR_PATH, RENDERER_PATH):
            tree = ast.parse(path.read_text(encoding="utf-8")); imports = set(); calls = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import): imports.update(alias.name.split(".")[0] for alias in node.names)
                if isinstance(node, ast.ImportFrom) and node.module: imports.add(node.module.split(".")[0])
                if isinstance(node, ast.Call):
                    function = node.func
                    calls.add(function.attr if isinstance(function, ast.Attribute) else function.id if isinstance(function, ast.Name) else "")
            self.assertFalse(imports & forbidden_imports, (path, imports & forbidden_imports))
            self.assertFalse(calls & forbidden_calls, (path, calls & forbidden_calls))

    def test_cli_writes_only_explicit_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            input_path = self.write(tmp, [{"type":"model_usage","task_id":"task-1","event_id":"e","usage":{"input_tokens":1,"cached_input_tokens":1,"output_tokens":1}}])
            normalized = root / "chosen" / "normalized.json"; report_json = root / "chosen" / "report.json"; report_md = root / "chosen" / "report.md"
            subprocess.run([sys.executable, str(COLLECTOR_PATH), "--stable-task-id", "task-1", "--project", "demo", "--input", str(input_path), "--output", str(normalized)], check=True, cwd=root)
            subprocess.run([sys.executable, str(RENDERER_PATH), "--input", str(normalized), "--output-json", str(report_json), "--output-markdown", str(report_md)], check=True, cwd=root)
            files = {path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file()}
            self.assertEqual({"input.json", "chosen/normalized.json", "chosen/report.json", "chosen/report.md"}, files)

    def test_model_views_unknown_model_and_switches_are_separate(self) -> None:
        rows = [
            {"type":"model_usage","task_id":"task-1","provider":"p","runtime":"r","session_id":"s","event_id":"e1","model_id":"model-a","model_version":"v1","agent_role":"manager","stage":"development","occurred_at":"2026-01-01T00:00:00Z","usage":{"input_tokens":100,"cached_input_tokens":40,"output_tokens":10}},
            {"type":"model_usage","task_id":"task-1","provider":"p","runtime":"r","session_id":"s","event_id":"e2","model_id":"model-b","model_version":"v2","agent_role":"worker","stage":"testing","occurred_at":"2026-01-01T00:01:00Z","usage":{"input_tokens":200,"cached_input_tokens":80,"output_tokens":20}},
            {"type":"model_usage","task_id":"task-1","provider":"p","runtime":"r","session_id":"unknown-s","event_id":"e3","agent_role":"worker","stage":"audit","occurred_at":"2026-01-01T00:02:00Z","usage":{"input_tokens":30,"cached_input_tokens":10,"output_tokens":3}},
        ]
        report = RENDERER.render(self.collect_rows(rows, money_budget=None, money_budget_currency=None, accepted_slice_id=None))
        by_model = {(item["dimensions"]["model_id"], item["usage"]["total_tokens"]["value"]) for item in report["actual"]["by_model"]}
        self.assertEqual({("model-a", 110), ("model-b", 220), ("unknown", 33)}, by_model)
        self.assertEqual(33, report["actual"]["unknown_model_usage"]["total_tokens"]["value"])
        self.assertEqual(1, len(report["actual"]["model_switches"]))
        self.assertEqual("model-a", report["actual"]["model_switches"][0]["from"]["model_id"])
        self.assertEqual("model-b", report["actual"]["model_switches"][0]["to"]["model_id"])
        self.assertEqual(3, len(report["actual"]["by_model_and_role"]))
        self.assertEqual(3, len(report["actual"]["by_model_and_stage"]))

    def test_model_switches_do_not_cross_provider_lineage(self) -> None:
        rows = [
            {"type":"model_usage","task_id":"task-1","provider":"p1","runtime":"shared","session_id":"s","event_id":"a","model_id":"m1","model_version":"v","occurred_at":"2026-01-01T00:00:00Z","usage":{"input_tokens":1,"cached_input_tokens":0,"output_tokens":1}},
            {"type":"model_usage","task_id":"task-1","provider":"p2","runtime":"shared","session_id":"s","event_id":"b","model_id":"m2","model_version":"v","occurred_at":"2026-01-01T00:01:00Z","usage":{"input_tokens":1,"cached_input_tokens":0,"output_tokens":1}},
        ]
        report = RENDERER.render(self.collect_rows(rows, money_budget=None, money_budget_currency=None, accepted_slice_id=None))
        self.assertEqual([], report["actual"]["model_switches"])

    def test_provider_specific_fields_do_not_enter_canonical_sum(self) -> None:
        rows = [{"type":"model_usage","task_id":"task-1","event_id":"e","provider":"claude","model_id":"m","usage":{"input_tokens":100,"cached_input_tokens":20,"output_tokens":10,"reasoning_tokens":999,"cache_creation_input_tokens":777}}]
        data = self.collect_rows(rows, money_budget=None, money_budget_currency=None, accepted_slice_id=None)
        self.assertEqual(110, RENDERER.render(data)["actual"]["canonical_usage"]["total_tokens"]["value"])
        self.assertEqual(999, data["events"][0]["provider_specific_usage"]["reasoning_tokens"])

    def test_versioned_effective_pricing_is_estimated_and_separate_from_bill(self) -> None:
        rows = [
            {"type":"model_usage","task_id":"task-1","event_id":"e","provider":"p","model_id":"m","model_version":"v","service_tier":"standard","endpoint":"responses","batch_mode":"false","region":"global","occurred_at":"2026-01-02T00:00:00Z","bucket_semantics":"input_excludes_cached","bucket_semantics_version":"p-v1","bucket_semantics_source":"provider usage contract","usage":{"input_tokens":1_000_000,"cached_input_tokens":500_000,"output_tokens":100_000}},
            {"evidence_type":"pricing_catalog","pricing_id":"price-1","task_allocation":{"stable_task_id":"task-1"},"provider":"p","model_id":"m","pricing_version":"2026-01","effective_start":"2026-01-01T00:00:00Z","currency":"USD","input_price_per_million":2,"cached_input_price_per_million":1,"output_price_per_million":10,"pricing_scope":{"dimensions":["provider","model_id","model_version","service_tier","endpoint","batch_mode","region"],"values":{"provider":"p","model_id":"m","model_version":"v","service_tier":"standard","endpoint":"responses","batch_mode":"false","region":"global"}},"pricing_scope_version":"v1","rate_dimensions_complete":True},
            {"evidence_type":"billing","bill_id":"bill-1","task_allocation":{"stable_task_id":"task-1"},"billing_source":"invoice","pricing_version":"invoice-v1","period_start":"2026-01-01T00:00:00Z","period_end":"2026-01-03T00:00:00Z","currency":"USD","amount":9},
        ]
        report = RENDERER.render(self.collect_rows(rows, accepted_slice_id=None))
        self.assertEqual(9, report["actual"]["authoritative_monetary_cost"]["value"])
        self.assertEqual("measured", report["actual"]["authoritative_monetary_cost"]["state"])
        self.assertEqual(3.5, report["actual"]["estimated_monetary_cost"]["value"])
        self.assertEqual("estimated", report["actual"]["estimated_monetary_cost"]["state"])

    def test_pricing_without_effective_time_is_rejected_and_history_stays_unknown(self) -> None:
        rows = [
            {"type":"model_usage","task_id":"task-1","event_id":"e","provider":"p","model_id":"m","occurred_at":"2025-01-01T00:00:00Z","usage":{"input_tokens":10,"cached_input_tokens":2,"output_tokens":1}},
            {"evidence_type":"pricing_catalog","pricing_id":"bad","task_allocation":{"stable_task_id":"task-1"},"provider":"p","model_id":"m","pricing_version":"current","currency":"USD","input_price_per_million":1,"cached_input_price_per_million":1,"output_price_per_million":1,"token_buckets_disjoint":True},
        ]
        data = self.collect_rows(rows, money_budget=None, money_budget_currency=None, accepted_slice_id=None)
        self.assertTrue(data["diagnostics"]["rejected_pricing_records"])
        self.assertIsNone(RENDERER.render(data)["actual"]["estimated_monetary_cost"]["value"])

    def test_archive_is_explicit_immutable_minimal_and_tamper_evident(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); input_path = self.write(tmp, [{"type":"model_usage","task_allocation":{"stable_task_id":"task-1","method":"explicit-test-fixture"},"event_id":"e","usage":{"input_tokens":1,"cached_input_tokens":1,"output_tokens":1}}])
            normalized_path = root / "normalized.json"; report_path = root / "report.json"; markdown_path = root / "report.md"
            subprocess.run([sys.executable, str(COLLECTOR_PATH), "--stable-task-id", "task-1", "--project", "demo", "--input", str(input_path), "--output", str(normalized_path), "--evidence-as-of", "2026-01-01T00:00:00Z"], check=True)
            subprocess.run([sys.executable, str(RENDERER_PATH), "--input", str(normalized_path), "--output-json", str(report_path), "--output-markdown", str(markdown_path)], check=True)
            archive_root = root / "chosen-archive"
            command = [sys.executable, str(ARCHIVER_PATH), "--normalized-input", str(normalized_path), "--report-json", str(report_path), "--report-markdown", str(markdown_path), "--archive-dir", str(archive_root), "--report-run-id", "run-1", "--created-at", "2026-01-01T00:00:00Z"]
            subprocess.run(command, check=True)
            archive = archive_root / "task-1" / "run-1"
            self.assertEqual({"manifest.json", "normalized-input.json", "report.json", "report.md", "diagnostics.json"}, {p.name for p in archive.iterdir()})
            manifest = json.loads((archive / "manifest.json").read_text())
            self.assertFalse(manifest["raw_telemetry_copied"])
            self.assertEqual([], manifest["action_capabilities"])
            self.assertNotIn("input.json", {p.name for p in archive.iterdir()})
            self.assertEqual(0, subprocess.run(verify_command(archive), capture_output=True).returncode)
            self.assertNotEqual(0, subprocess.run(command, capture_output=True).returncode)
            (archive / "report.md").write_text("tampered", encoding="utf-8")
            result = subprocess.run(verify_command(archive), capture_output=True, text=True)
            self.assertNotEqual(0, result.returncode)
            self.assertIn("hash/size mismatch", result.stdout)

    def test_archive_source_and_adapter_drift_are_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); input_path = self.write(tmp, [{"type":"model_usage","task_allocation":{"stable_task_id":"task-1","method":"explicit-test-fixture"},"event_id":"e","adapter_name":"generic-json","adapter_version":"0.2","usage":{"input_tokens":1,"cached_input_tokens":0,"output_tokens":1}}])
            normalized = COLLECTOR.collect(args_for(input_path, evidence_as_of="2026-01-01T00:00:00Z", money_budget=None, money_budget_currency=None, accepted_slice_id=None))
            report = RENDERER.render(normalized)
            n = root / "n.json"; j = root / "r.json"; m = root / "r.md"
            n.write_text(json.dumps(normalized), encoding="utf-8"); j.write_text(json.dumps(report), encoding="utf-8"); m.write_text(RENDERER.markdown(report), encoding="utf-8")
            subprocess.run([sys.executable, str(ARCHIVER_PATH), "--normalized-input", str(n), "--report-json", str(j), "--report-markdown", str(m), "--archive-dir", str(root / "a"), "--report-run-id", "r", "--created-at", "2026-01-01T00:00:00Z"], check=True)
            archive = root / "a" / "task-1" / "r"; manifest_path = archive / "manifest.json"
            manifest = json.loads(manifest_path.read_text()); manifest["source_evidence"][0]["sha256"] = "0" * 64; manifest["adapters"][0]["adapter_version"] = "drift"; manifest.pop("manifest_payload_sha256")
            manifest["manifest_payload_sha256"] = __import__("hashlib").sha256(json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            result = subprocess.run(verify_command(archive), capture_output=True, text=True)
            self.assertIn("source evidence hash/reference drift", result.stdout)
            self.assertIn("adapter version drift", result.stdout)

    def test_archive_rejects_extra_directories_and_symlink_members(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); input_path=self.write(tmp,[{"type":"model_usage","task_allocation":{"stable_task_id":"task-1","method":"explicit-test-fixture"},"event_id":"e","usage":{"input_tokens":1,"cached_input_tokens":0,"output_tokens":1}}])
            normalized=COLLECTOR.collect(args_for(input_path,evidence_as_of="2026-01-01T00:00:00Z",money_budget=None,money_budget_currency=None,accepted_slice_id=None)); report=RENDERER.render(normalized)
            n=root/"n.json"; j=root/"r.json"; m=root/"r.md"; n.write_text(json.dumps(normalized)); j.write_text(json.dumps(report)); m.write_text(RENDERER.markdown(report))
            command=[sys.executable,str(ARCHIVER_PATH),"--normalized-input",str(n),"--report-json",str(j),"--report-markdown",str(m),"--archive-dir",str(root/"a"),"--report-run-id","run","--created-at","2026-01-01T00:00:00Z"]
            subprocess.run(command,check=True); archive=root/"a"/"task-1"/"run"
            (archive/"extra-directory").mkdir()
            self.assertNotEqual(0,subprocess.run(verify_command(archive),capture_output=True).returncode)
            (archive/"extra-directory").rmdir()
            report_md=archive/"report.md"; original=report_md.read_bytes(); report_md.unlink(); outside=root/"outside.md"; outside.write_bytes(original); report_md.symlink_to(outside)
            self.assertNotEqual(0,subprocess.run(verify_command(archive),capture_output=True).returncode)

    def test_no_background_watch_cleanup_or_network_in_all_scripts(self) -> None:
        forbidden_imports = {"socket", "urllib", "http", "requests", "aiohttp", "openai", "anthropic", "subprocess", "schedule"}
        forbidden_calls = {"system", "popen", "fork", "exec", "spawn", "urlopen", "unlink", "rmtree", "remove", "create_thread", "send_message_to_thread"}
        for path in ROOT.joinpath("scripts").glob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8")); imports = set(); calls = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import): imports.update(alias.name.split(".")[0] for alias in node.names)
                if isinstance(node, ast.ImportFrom) and node.module: imports.add(node.module.split(".")[0])
                if isinstance(node, ast.Call):
                    function = node.func; calls.add(function.attr if isinstance(function, ast.Attribute) else function.id if isinstance(function, ast.Name) else "")
            self.assertFalse(imports & forbidden_imports, (path, imports & forbidden_imports))
            self.assertFalse(calls & forbidden_calls, (path, calls & forbidden_calls))

    def test_missing_task_allocation_is_rejected_not_cli_assigned(self) -> None:
        rows = [
            {"type":"model_usage","event_id":"no-task","usage":{"input_tokens":99,"cached_input_tokens":1,"output_tokens":9}},
            {"evidence_type":"business_acceptance","slice_id":"slice-1","accepted":True,"evidence_at":"2026-01-01T00:00:00Z","evidence_version":"v1","evidence_hash":"a"*64},
            {"evidence_type":"four_axis","axes":{"code":"pass"},"evidence_at":"2026-01-01T00:00:00Z","evidence_version":"v1","evidence_hash":"b"*64},
            {"evidence_type":"billing","bill_id":"b","billing_source":"invoice","pricing_version":"v1","period_start":"2026-01-01T00:00:00Z","period_end":"2026-01-02T00:00:00Z","currency":"USD","amount":1},
        ]
        data = self.collect_rows(rows)
        self.assertEqual([], data["events"]); self.assertEqual([], data["receipts"]); self.assertEqual([], data["authoritative_bills"])
        rejected = data["diagnostics"]["rejected_missing_task_allocation"]
        self.assertEqual(1, rejected["events"]); self.assertEqual(2, rejected["receipts"]); self.assertEqual(1, rejected["bills"])
        raw_only = [
            {"type":"model_usage","task_id":"task-1","event_id":"raw","occurred_at":"2026-01-01T00:00:00Z","usage":{"input_tokens":99}},
            {"evidence_type":"business_acceptance","task_id":"task-1","accepted":True,"evidence_at":"2026-01-01T00:00:00Z"},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            raw_data = COLLECTOR.collect(args_for(self.write(tmp, raw_only)))
        self.assertEqual([], raw_data["events"]); self.assertEqual([], raw_data["receipts"])
        self.assertEqual(1, raw_data["diagnostics"]["rejected_missing_task_allocation"]["events"])
        self.assertEqual(1, raw_data["diagnostics"]["rejected_missing_task_allocation"]["receipts"])

    def test_explicit_counter_reset_segments_are_independent(self) -> None:
        rows = []
        for reset_id, values in (("r1", (100, 150)), ("r2", (20, 30))):
            for sequence, value in enumerate(values, 1):
                rows.append({"type":"model_usage","task_id":"task-1","provider":"p","runtime":"r","session_id":"s","event_id":f"{reset_id}-{sequence}","usage_semantics":"cumulative_counter","counter_domain_id":"total","counter_reset_id":reset_id,"counter_sequence":sequence,"usage":{"input_tokens":value,"cached_input_tokens":0,"output_tokens":0}})
        data = self.collect_rows(rows, money_budget=None, money_budget_currency=None, accepted_slice_id=None)
        report = RENDERER.render(data)
        self.assertEqual(180, report["actual"]["canonical_usage"]["input_tokens"]["value"])
        self.assertEqual(0, data["diagnostics"]["counter_ambiguities"])
        self.assertEqual(1, data["diagnostics"]["counter_resets_detected"])

    def test_cumulative_counters_are_independent_across_sessions(self) -> None:
        rows = []
        for session, values in (("s1", (100, 150)), ("s2", (20, 35))):
            for sequence, value in enumerate(values, 1):
                rows.append({"type":"model_usage","task_id":"task-1","provider":"p","runtime":"r","session_id":session,"event_id":f"{session}-{sequence}","usage_semantics":"cumulative_counter","counter_domain_id":"total","counter_sequence":sequence,"usage":{"input_tokens":value,"cached_input_tokens":0,"output_tokens":0}})
        report = RENDERER.render(self.collect_rows(rows, money_budget=None, money_budget_currency=None, accepted_slice_id=None))
        self.assertEqual(185, report["actual"]["canonical_usage"]["input_tokens"]["value"])

    def test_terminal_total_latest_snapshot_only_and_ambiguity_unknown(self) -> None:
        base = {"type":"model_usage","task_id":"task-1","provider":"p","model_id":"m","runtime":"r","session_id":"s","usage_semantics":"terminal_total","counter_domain_id":"provider-total"}
        rows = [
            base | {"event_id":"t1","terminal_snapshot_id":"snap-1","terminal_snapshot_sequence":1,"usage":{"input_tokens":100,"cached_input_tokens":20,"output_tokens":10}},
            base | {"event_id":"t2","terminal_snapshot_id":"snap-2","terminal_snapshot_sequence":2,"usage":{"input_tokens":150,"cached_input_tokens":30,"output_tokens":15}},
        ]
        report = RENDERER.render(self.collect_rows(rows, money_budget=None, money_budget_currency=None, accepted_slice_id=None))
        self.assertEqual(165, report["actual"]["canonical_usage"]["total_tokens"]["value"])
        ambiguous = [dict(row, counter_domain_id=None, terminal_snapshot_id=None, terminal_snapshot_sequence=None) for row in rows]
        report = RENDERER.render(self.collect_rows(ambiguous, money_budget=None, money_budget_currency=None, accepted_slice_id=None))
        self.assertIsNone(report["actual"]["canonical_usage"]["total_tokens"]["value"])

    def test_terminal_totals_are_independent_across_session_and_runtime(self) -> None:
        rows = [
            {"type":"model_usage","task_id":"task-1","runtime":"r1","session_id":"s1","event_id":"a","usage_semantics":"terminal_total","counter_domain_id":"total","terminal_snapshot_id":"a-snap","terminal_snapshot_sequence":1,"usage":{"input_tokens":100,"cached_input_tokens":0,"output_tokens":10}},
            {"type":"model_usage","task_id":"task-1","runtime":"r1","session_id":"s2","event_id":"b","usage_semantics":"terminal_total","counter_domain_id":"total","terminal_snapshot_id":"b-snap","terminal_snapshot_sequence":1,"usage":{"input_tokens":50,"cached_input_tokens":0,"output_tokens":5}},
            {"type":"model_usage","task_id":"task-1","runtime":"r2","session_id":"s1","event_id":"c","usage_semantics":"terminal_total","counter_domain_id":"total","terminal_snapshot_id":"c-snap","terminal_snapshot_sequence":1,"usage":{"input_tokens":25,"cached_input_tokens":0,"output_tokens":2}},
        ]
        report = RENDERER.render(self.collect_rows(rows, money_budget=None, money_budget_currency=None, accepted_slice_id=None))
        self.assertEqual(192, report["actual"]["canonical_usage"]["total_tokens"]["value"])

    def test_mixed_event_delta_and_terminal_total_same_domain_is_unknown(self) -> None:
        common = {"type":"model_usage","task_id":"task-1","provider":"p","runtime":"r","session_id":"s","counter_domain_id":"total"}
        rows = [
            common | {"event_id":"delta","usage_semantics":"event_delta","usage":{"input_tokens":100,"cached_input_tokens":0,"output_tokens":10}},
            common | {"event_id":"terminal","usage_semantics":"terminal_total","terminal_snapshot_id":"snap-1","terminal_snapshot_sequence":1,"usage":{"input_tokens":100,"cached_input_tokens":0,"output_tokens":10}},
        ]
        report = RENDERER.render(self.collect_rows(rows, money_budget=None, money_budget_currency=None, accepted_slice_id=None))
        self.assertIsNone(report["actual"]["canonical_usage"]["total_tokens"]["value"])
        domain = report["actual"]["observation_plan"]["domains"][0]
        self.assertEqual("unknown", domain["state"])
        self.assertEqual([], domain["selected_event_ids"])

    def test_domainless_delta_and_terminal_in_same_session_is_unknown(self) -> None:
        rows = [
            {"type":"model_usage","task_id":"task-1","provider":"p","runtime":"r","session_id":"s","event_id":"delta","usage_semantics":"event_delta","usage":{"input_tokens":100,"cached_input_tokens":0,"output_tokens":10}},
            {"type":"model_usage","task_id":"task-1","provider":"p","runtime":"r","session_id":"s","event_id":"terminal","usage_semantics":"terminal_total","counter_domain_id":"D","terminal_snapshot_id":"snap","terminal_snapshot_sequence":1,"usage":{"input_tokens":100,"cached_input_tokens":0,"output_tokens":10}},
        ]
        report = RENDERER.render(self.collect_rows(rows, money_budget=None, money_budget_currency=None, accepted_slice_id=None))
        self.assertIsNone(report["actual"]["canonical_usage"]["total_tokens"]["value"])
        self.assertTrue(all(domain["state"] == "unknown" for domain in report["actual"]["observation_plan"]["domains"]))

    def test_inclusive_cached_bucket_must_conserve_input(self) -> None:
        rows = [{
            "type":"model_usage","task_id":"task-1","provider":"p","runtime":"r","session_id":"s","event_id":"bad-buckets",
            "usage_semantics":"event_delta","bucket_semantics":"input_includes_cached","bucket_semantics_version":"v1","bucket_semantics_source":"provider-doc-v1",
            "usage":{"input_tokens":10,"cached_input_tokens":11,"output_tokens":1},
        }]
        report = RENDERER.render(self.collect_rows(rows, money_budget=None, money_budget_currency=None, accepted_slice_id=None))
        self.assertIsNone(report["actual"]["canonical_usage"]["total_tokens"]["value"])
        self.assertIn("cached input exceeds inclusive input bucket", report["actual"]["observation_plan"]["domains"][0]["reasons"])

    def test_domainless_event_ids_are_scoped_by_lineage(self) -> None:
        rows = [
            {"type":"model_usage","task_id":"task-1","provider":"p1","runtime":"r1","session_id":"s1","event_id":"same","usage":{"input_tokens":10,"cached_input_tokens":0,"output_tokens":1}},
            {"type":"model_usage","task_id":"task-1","provider":"p2","runtime":"r2","session_id":"s2","event_id":"same","usage":{"input_tokens":20,"cached_input_tokens":0,"output_tokens":2}},
        ]
        report = RENDERER.render(self.collect_rows(rows, money_budget=None, money_budget_currency=None, accepted_slice_id=None))
        self.assertEqual(33, report["actual"]["canonical_usage"]["total_tokens"]["value"])

    def test_in_memory_nonfinite_report_is_rejected(self) -> None:
        report = RENDERER.render(self.collect_rows([], money_budget=None, money_budget_currency=None, accepted_slice_id=None))
        report["budget"]["money_limit"] = float("nan")
        with self.assertRaisesRegex(ValueError, "non-finite number"):
            RENDERER.validate_report(report)

    def test_estimated_money_uses_only_selected_terminal_snapshot(self) -> None:
        common = {
            "type":"model_usage", "task_id":"task-1", "provider":"p", "runtime":"r", "session_id":"s",
            "model_id":"m", "model_version":"v", "service_tier":"priority", "endpoint":"responses",
            "batch_mode":"false", "region":"global", "usage_semantics":"terminal_total",
            "usage_attribution_scope":"event_dimensions", "counter_domain_id":"total",
            "bucket_semantics":"input_excludes_cached", "bucket_semantics_version":"v1",
            "bucket_semantics_source":"provider-contract-v1",
        }
        rows = [
            common | {"event_id":"old","terminal_snapshot_id":"snap-1","terminal_snapshot_sequence":1,"usage":{"input_tokens":100,"cached_input_tokens":10,"output_tokens":5}},
            common | {"event_id":"new","terminal_snapshot_id":"snap-2","terminal_snapshot_sequence":2,"usage":{"input_tokens":150,"cached_input_tokens":15,"output_tokens":10}},
            {"evidence_type":"pricing_catalog","pricing_id":"price","task_allocation":{"stable_task_id":"task-1"},"provider":"p","model_id":"m","pricing_version":"v1","effective_start":"2025-01-01T00:00:00Z","currency":"USD","input_price_per_million":2,"cached_input_price_per_million":1,"output_price_per_million":3,"pricing_scope":{"dimensions":["provider","model_id","model_version","service_tier","endpoint","batch_mode","region"],"values":{"provider":"p","model_id":"m","model_version":"v","service_tier":"priority","endpoint":"responses","batch_mode":"false","region":"global"}},"pricing_scope_version":"scope-v1","rate_dimensions_complete":True},
        ]
        report = RENDERER.render(self.collect_rows(rows, money_budget=None, money_budget_currency=None, accepted_slice_id=None))
        self.assertEqual(["task-1/p/r/s/new"], report["actual"]["observation_plan"]["selected_event_ids"])
        self.assertAlmostEqual(0.000345, report["actual"]["estimated_monetary_cost"]["value"])

    def test_terminal_model_change_is_not_double_counted_or_falsely_attributed(self) -> None:
        common = {"type":"model_usage","task_id":"task-1","provider":"p","runtime":"r","session_id":"s","usage_semantics":"terminal_total","counter_domain_id":"total"}
        rows = [
            common | {"event_id":"old","model_id":"old-model","model_version":"v1","terminal_snapshot_id":"snap-1","terminal_snapshot_sequence":1,"usage":{"input_tokens":100,"cached_input_tokens":0,"output_tokens":10}},
            common | {"event_id":"new","model_id":"new-model","model_version":"v2","terminal_snapshot_id":"snap-2","terminal_snapshot_sequence":2,"usage":{"input_tokens":150,"cached_input_tokens":0,"output_tokens":15}},
        ]
        report = RENDERER.render(self.collect_rows(rows, money_budget=None, money_budget_currency=None, accepted_slice_id=None))
        self.assertEqual(165, report["actual"]["canonical_usage"]["total_tokens"]["value"])
        self.assertEqual(1, len(report["actual"]["by_model"]))
        self.assertEqual("unknown", report["actual"]["by_model"][0]["dimensions"]["model_id"])
        self.assertIsNone(report["actual"]["by_model"][0]["usage"]["total_tokens"]["value"])
        self.assertIsNone(report["actual"]["unknown_model_usage"]["total_tokens"]["value"])

    def test_terminal_without_identity_is_quarantined_and_schema_rejects_claim(self) -> None:
        row = {"type":"model_usage","task_id":"task-1","provider":"p","runtime":"r","session_id":"s","event_id":"bad","usage_semantics":"terminal_total","usage":{"input_tokens":77,"cached_input_tokens":0,"output_tokens":7}}
        data = self.collect_rows([row], money_budget=None, money_budget_currency=None, accepted_slice_id=None)
        self.assertEqual(1, len(data["events"]))
        self.assertEqual("unknown", data["events"][0]["evidence_state"])
        self.assertIsNone(RENDERER.render(data)["actual"]["canonical_usage"]["total_tokens"]["value"])
        claimed = copy.deepcopy(data)
        claimed["events"][0]["usage_semantics"] = "terminal_total"
        with self.assertRaises(ValueError):
            RENDERER.render(claimed)

    def test_mutually_exclusive_views_conserve_selected_usage(self) -> None:
        rows = [
            {"type":"model_usage","task_id":"task-1","event_id":"a","provider":"p1","runtime":"r1","model_id":"m1","model_version":"v1","agent_role":"manager","stage":"development","usage":{"input_tokens":10,"cached_input_tokens":2,"output_tokens":3}},
            {"type":"model_usage","task_id":"task-1","event_id":"b","provider":"p2","runtime":"r2","model_id":"m2","model_version":"v2","agent_role":"worker","stage":"testing","usage":{"input_tokens":20,"cached_input_tokens":4,"output_tokens":5}},
        ]
        report = RENDERER.render(self.collect_rows(rows, money_budget=None, money_budget_currency=None, accepted_slice_id=None))
        canonical = report["actual"]["canonical_usage"]
        for view in ("by_provider", "by_runtime", "by_model", "by_model_and_role", "by_model_and_stage"):
            for metric in ("input_tokens", "cached_input_tokens", "output_tokens", "total_tokens"):
                self.assertEqual(canonical[metric]["value"], sum(group["usage"][metric]["value"] for group in report["actual"][view]))

    def test_times_are_utc_normalized_and_invalid_future_expired_are_unknown(self) -> None:
        bill = {"evidence_type":"billing","bill_id":"b","task_allocation":{"stable_task_id":"task-1"},"billing_source":"invoice","pricing_version":"v1","period_start":"2026-01-01T08:00:00+08:00","period_end":"2026-01-02T08:00:00+08:00","currency":"USD","amount":1}
        data = self.collect_rows([bill], accepted_slice_id=None)
        self.assertEqual("2026-01-01T00:00:00Z", data["authoritative_bills"][0]["period_start"])
        naive = dict(bill, bill_id="naive", period_start="2026-01-01T00:00:00")
        self.assertTrue(self.collect_rows([naive], accepted_slice_id=None)["diagnostics"]["rejected_billing_records"])
        base = {"evidence_type":"business_acceptance","task_id":"task-1","slice_id":"slice-1","accepted":True,"evidence_version":"v1","evidence_hash":"a"*64}
        for row in (base | {"evidence_at":"invalid"}, base | {"evidence_at":"2026-08-12T00:00:00Z"}, base | {"evidence_at":"2026-01-01T00:00:00Z","valid_until":"2026-01-02T00:00:00Z"}):
            outcome = RENDERER.render(self.collect_rows([row]))["business_outcome"]
            self.assertIsNone(outcome["accepted_business_slice"])
        invalid_as_of = RENDERER.render(self.collect_rows([base | {"evidence_at":"2026-01-01T00:00:00Z"}], evidence_as_of="naive"))["business_outcome"]
        self.assertIsNone(invalid_as_of["accepted_business_slice"])
        usage = {"type":"model_usage","task_id":"task-1","event_id":"time","occurred_at":"2026-01-01T08:00:00+08:00","usage":{"input_tokens":2,"cached_input_tokens":0,"output_tokens":1}}
        normalized = self.collect_rows([usage], accepted_slice_id=None)
        self.assertEqual("2026-01-01T00:00:00Z", normalized["events"][0]["occurred_at"])
        for occurred_at in ("2026-01-01T00:00:00", "invalid", "2026-08-12T00:00:00Z"):
            invalid_usage = self.collect_rows([usage | {"occurred_at":occurred_at}], accepted_slice_id=None)
            self.assertIsNone(invalid_usage["events"][0]["usage"]["input_tokens"]["value"])
        invalid_cutoff = self.collect_rows([usage], evidence_as_of="naive", accepted_slice_id=None)
        self.assertIsNone(invalid_cutoff["events"][0]["usage"]["input_tokens"]["value"])
        future_bill = dict(bill, bill_id="future", period_start="2026-08-11T01:00:00Z", period_end="2026-08-12T00:00:00Z")
        self.assertTrue(self.collect_rows([future_bill], accepted_slice_id=None)["diagnostics"]["rejected_billing_records"])

    def test_pricing_requires_bucket_semantics_and_full_explicit_scope(self) -> None:
        event = {"type":"model_usage","task_id":"task-1","event_id":"e","provider":"p","model_id":"m","model_version":"v","service_tier":"priority","endpoint":"responses","batch_mode":"false","region":"global","occurred_at":"2026-01-02T00:00:00Z","usage":{"input_tokens":100,"cached_input_tokens":50,"output_tokens":10}}
        price = {"evidence_type":"pricing_catalog","pricing_id":"p1","task_allocation":{"stable_task_id":"task-1"},"provider":"p","model_id":"m","pricing_version":"v1","effective_start":"2026-01-01T00:00:00Z","currency":"USD","input_price_per_million":2,"cached_input_price_per_million":1,"output_price_per_million":3,"pricing_scope":{"dimensions":["provider","model_id","model_version","service_tier","endpoint","batch_mode","region"],"values":{"provider":"p","model_id":"m","model_version":"v","service_tier":"priority","endpoint":"responses","batch_mode":"false","region":"global"}},"pricing_scope_version":"scope-v1","rate_dimensions_complete":True}
        data = self.collect_rows([event, price], money_budget=None, money_budget_currency=None, accepted_slice_id=None)
        self.assertIsNone(RENDERER.render(data)["actual"]["estimated_monetary_cost"]["value"])
        event.update({"bucket_semantics":"input_includes_cached","bucket_semantics_version":"v1","bucket_semantics_source":"provider contract"})
        report = RENDERER.render(self.collect_rows([event, price], money_budget=None, money_budget_currency=None, accepted_slice_id=None))
        self.assertAlmostEqual((50*2 + 50*1 + 10*3)/1_000_000, report["actual"]["estimated_monetary_cost"]["value"])
        mismatched = copy.deepcopy(price); mismatched["pricing_id"]="p2"; mismatched["pricing_scope"]["values"]["service_tier"]="standard"
        self.assertIsNone(RENDERER.render(self.collect_rows([event, mismatched], money_budget=None, money_budget_currency=None, accepted_slice_id=None))["actual"]["estimated_monetary_cost"]["value"])

    def test_four_axis_conflict_cannot_raise_confidence(self) -> None:
        base = {"evidence_type":"four_axis","task_id":"task-1","evidence_at":"2026-01-01T00:00:00Z","valid_until":"2026-12-01T00:00:00Z","evidence_version":"v1","evidence_hash":"a"*64,"axes":{"code":"pass","tests":"pass","runtime":"pass","business":"pass"}}
        conflict = copy.deepcopy(base); conflict["evidence_hash"]="b"*64; conflict["axes"]["tests"]="fail"
        report = RENDERER.render(self.collect_rows([base, conflict], money_budget=None, money_budget_currency=None, accepted_slice_id=None))
        self.assertEqual("unknown", report["evidence"]["four_axis_assessment"]["state"])
        self.assertNotEqual("high", report["evidence"]["confidence"])

    def test_archive_manifest_exact_members_and_deterministic_derivation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); input_path=self.write(tmp,[{"type":"model_usage","task_id":"task-1","event_id":"e","usage":{"input_tokens":1,"cached_input_tokens":0,"output_tokens":1}}])
            normalized=COLLECTOR.collect(args_for(input_path,evidence_as_of="2026-01-01T00:00:00Z",money_budget=None,money_budget_currency=None,accepted_slice_id=None)); report=RENDERER.render(normalized)
            n=root/"n.json"; j=root/"r.json"; m=root/"r.md"; n.write_text(json.dumps(normalized)); j.write_text(json.dumps(report)); m.write_text(RENDERER.markdown(report))
            command=[sys.executable,str(ARCHIVER_PATH),"--normalized-input",str(n),"--report-json",str(j),"--report-markdown",str(m),"--archive-dir",str(root/"a"),"--report-run-id","run","--created-at","2026-01-01T00:00:00Z"]
            subprocess.run(command,check=True); archive=root/"a"/"task-1"/"run"; manifest_path=archive/"manifest.json"
            manifest=json.loads(manifest_path.read_text()); manifest["files"].pop("report.md"); manifest.pop("manifest_payload_sha256"); manifest["manifest_payload_sha256"]=__import__("hashlib").sha256(json.dumps(manifest,ensure_ascii=False,sort_keys=True,separators=(",",":" )).encode()).hexdigest(); manifest_path.write_text(json.dumps(manifest))
            self.assertNotEqual(0,subprocess.run(verify_command(archive),capture_output=True).returncode)
            fabricated=copy.deepcopy(report); fabricated["disclaimers"].append("fabricated"); j.write_text(json.dumps(fabricated));
            bad_command=[sys.executable,str(ARCHIVER_PATH),"--normalized-input",str(n),"--report-json",str(j),"--report-markdown",str(m),"--archive-dir",str(root/"b"),"--report-run-id","run","--created-at","2026-01-01T00:00:00Z"]
            bad=subprocess.run(bad_command,capture_output=True)
            self.assertNotEqual(0,bad.returncode)

            # Even a fabricated report whose file and manifest hashes are recomputed
            # must fail deterministic normalized-input -> report verification.
            j.write_text(json.dumps(report)); m.write_text(RENDERER.markdown(report))
            derive_command=[sys.executable,str(ARCHIVER_PATH),"--normalized-input",str(n),"--report-json",str(j),"--report-markdown",str(m),"--archive-dir",str(root/"c"),"--report-run-id","run","--created-at","2026-01-01T00:00:00Z"]
            subprocess.run(derive_command,check=True); derive_archive=root/"c"/"task-1"/"run"; derive_report=derive_archive/"report.json"; derive_manifest_path=derive_archive/"manifest.json"
            derive_fabricated=copy.deepcopy(report); derive_fabricated["disclaimers"].append("fabricated"); derive_report.write_text(json.dumps(derive_fabricated,ensure_ascii=False,sort_keys=True,indent=2)+"\n")
            derive_manifest=json.loads(derive_manifest_path.read_text()); payload=derive_report.read_bytes(); derive_manifest["files"]["report.json"]={"sha256":__import__("hashlib").sha256(payload).hexdigest(),"size_bytes":len(payload)}; derive_manifest.pop("manifest_payload_sha256"); derive_manifest["manifest_payload_sha256"]=__import__("hashlib").sha256(json.dumps(derive_manifest,ensure_ascii=False,sort_keys=True,separators=(",",":" )).encode()).hexdigest(); derive_manifest_path.write_text(json.dumps(derive_manifest))
            self.assertNotEqual(0,subprocess.run(verify_command(derive_archive),capture_output=True).returncode)

            # Schema-invalid payloads must not pass merely because custom
            # semantic checks and all checksums are internally consistent.
            invalid_normalized=copy.deepcopy(normalized); invalid_normalized["sources"][0]["size_bytes"]="NOT_AN_INTEGER"
            with self.assertRaises(ValueError):
                RENDERER.render(invalid_normalized)
            archived_normalized=derive_archive/"normalized-input.json"; archived_normalized.write_text(json.dumps(invalid_normalized,ensure_ascii=False,sort_keys=True,indent=2)+"\n")
            derive_manifest=json.loads(derive_manifest_path.read_text()); payload=archived_normalized.read_bytes(); derive_manifest["files"]["normalized-input.json"]={"sha256":__import__("hashlib").sha256(payload).hexdigest(),"size_bytes":len(payload)}; derive_manifest.pop("manifest_payload_sha256"); derive_manifest["manifest_payload_sha256"]=__import__("hashlib").sha256(json.dumps(derive_manifest,ensure_ascii=False,sort_keys=True,separators=(",",":" )).encode()).hexdigest(); derive_manifest_path.write_text(json.dumps(derive_manifest))
            self.assertNotEqual(0,subprocess.run(verify_command(derive_archive),capture_output=True).returncode)

    def test_cumulative_counter_requires_sequence_and_domain(self) -> None:
        base = {"type":"model_usage","task_id":"task-1","provider":"p","runtime":"r","session_id":"s","usage_semantics":"cumulative_counter"}
        for rows in (
            [base | {"event_id":"a","counter_domain_id":"d","usage":{"input_tokens":100,"cached_input_tokens":0,"output_tokens":1}}],
            [base | {"event_id":"b","counter_sequence":1,"usage":{"input_tokens":100,"cached_input_tokens":0,"output_tokens":1}}],
        ):
            data = self.collect_rows(rows, money_budget=None, money_budget_currency=None, accepted_slice_id=None)
            report = RENDERER.render(data)
            self.assertIsNone(report["actual"]["canonical_usage"]["total_tokens"]["value"])
            self.assertGreater(data["diagnostics"]["counter_ambiguities"], 0)

    def test_counter_domains_and_providers_are_independent(self) -> None:
        rows = []
        for provider, domain, first, second in (("p", "A", 100, 150), ("p", "B", 1000, 1200)):
            rows.extend([
                {"type":"model_usage","task_id":"task-1","provider":provider,"runtime":"r","session_id":"s","event_id":f"{domain}1","usage_semantics":"cumulative_counter","counter_domain_id":domain,"counter_sequence":1,"usage":{"input_tokens":first,"cached_input_tokens":0,"output_tokens":0}},
                {"type":"model_usage","task_id":"task-1","provider":provider,"runtime":"r","session_id":"s","event_id":f"{domain}2","usage_semantics":"cumulative_counter","counter_domain_id":domain,"counter_sequence":2,"usage":{"input_tokens":second,"cached_input_tokens":0,"output_tokens":0}},
            ])
        report = RENDERER.render(self.collect_rows(rows, money_budget=None, money_budget_currency=None, accepted_slice_id=None))
        self.assertEqual(1350, report["actual"]["canonical_usage"]["input_tokens"]["value"])

        provider_rows = [
            {"type":"model_usage","task_id":"task-1","provider":"codex","runtime":"shared","session_id":"s","event_id":"c","usage_semantics":"cumulative_counter","counter_domain_id":"total","counter_sequence":1,"usage":{"input_tokens":100,"cached_input_tokens":0,"output_tokens":0}},
            {"type":"model_usage","task_id":"task-1","provider":"claude","runtime":"shared","session_id":"s","event_id":"d","usage_semantics":"cumulative_counter","counter_domain_id":"total","counter_sequence":1,"usage":{"input_tokens":250,"cached_input_tokens":0,"output_tokens":0}},
        ]
        report = RENDERER.render(self.collect_rows(provider_rows, money_budget=None, money_budget_currency=None, accepted_slice_id=None))
        self.assertEqual(350, report["actual"]["canonical_usage"]["input_tokens"]["value"])

    def test_terminal_totals_are_independent_across_providers(self) -> None:
        rows = [
            {"type":"model_usage","task_id":"task-1","provider":"codex","runtime":"shared","session_id":"s","event_id":"c","usage_semantics":"terminal_total","counter_domain_id":"total","terminal_snapshot_id":"c1","terminal_snapshot_sequence":1,"usage":{"input_tokens":100,"cached_input_tokens":0,"output_tokens":0}},
            {"type":"model_usage","task_id":"task-1","provider":"claude","runtime":"shared","session_id":"s","event_id":"d","usage_semantics":"terminal_total","counter_domain_id":"total","terminal_snapshot_id":"d1","terminal_snapshot_sequence":1,"usage":{"input_tokens":250,"cached_input_tokens":0,"output_tokens":0}},
        ]
        report = RENDERER.render(self.collect_rows(rows, money_budget=None, money_budget_currency=None, accepted_slice_id=None))
        self.assertEqual(350, report["actual"]["canonical_usage"]["input_tokens"]["value"])

    def test_pricing_rejects_unknown_bucket_provenance_and_rate_dimension(self) -> None:
        event = {"type":"model_usage","task_id":"task-1","event_id":"e","provider":"p","model_id":"m","model_version":"v","service_tier":"priority","endpoint":"responses","batch_mode":"false","region":"global","occurred_at":"2026-01-02T00:00:00Z","bucket_semantics":"input_excludes_cached","bucket_semantics_version":"unknown","bucket_semantics_source":"unknown","usage":{"input_tokens":100,"cached_input_tokens":50,"output_tokens":10}}
        price = {"evidence_type":"pricing_catalog","pricing_id":"p1","task_allocation":{"stable_task_id":"task-1"},"provider":"p","model_id":"m","pricing_version":"v1","effective_start":"2026-01-01T00:00:00Z","currency":"USD","input_price_per_million":2,"cached_input_price_per_million":1,"output_price_per_million":3,"pricing_scope":{"dimensions":["provider","model_id","model_version","service_tier","endpoint","batch_mode","region"],"values":{"provider":"p","model_id":"m","model_version":"v","service_tier":"priority","endpoint":"responses","batch_mode":"false","region":"global"}},"pricing_scope_version":"scope-v1","rate_dimensions_complete":True}
        report = RENDERER.render(self.collect_rows([event, price], money_budget=None, money_budget_currency=None, accepted_slice_id=None))
        self.assertIsNone(report["actual"]["estimated_monetary_cost"]["value"])
        known = event | {"bucket_semantics_version":"v1", "bucket_semantics_source":"provider-contract-v1"}
        unknown_region = known | {"region":"unknown"}
        report = RENDERER.render(self.collect_rows([unknown_region, price], money_budget=None, money_budget_currency=None, accepted_slice_id=None))
        self.assertIsNone(report["actual"]["estimated_monetary_cost"]["value"])
        partial = copy.deepcopy(price)
        partial["pricing_id"] = "partial"
        partial["pricing_scope"] = {"dimensions":["provider","model_id"], "values":{"provider":"p","model_id":"m"}}
        data = self.collect_rows([known, partial], money_budget=None, money_budget_currency=None, accepted_slice_id=None)
        self.assertEqual([], data["pricing_records"])
        self.assertTrue(data["diagnostics"]["rejected_pricing_records"])
        self.assertIsNone(RENDERER.render(data)["actual"]["estimated_monetary_cost"]["value"])

    def test_archive_external_anchor_rejects_fully_rehashed_fabrication(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            archive, original_anchor = self.make_archive(Path(tmp))
            normalized_path, report_path, markdown_path = archive / "normalized-input.json", archive / "report.json", archive / "report.md"
            normalized = json.loads(normalized_path.read_text()); normalized["plan"]["token_budget"] = 999999
            report = RENDERER.render(normalized)
            payloads = {
                "normalized-input.json": json.dumps(normalized, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                "report.json": json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                "report.md": RENDERER.markdown(report),
                "diagnostics.json": json.dumps(normalized["diagnostics"], ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            }
            for name, content in payloads.items(): (archive / name).write_text(content, encoding="utf-8")
            manifest_path = archive / "manifest.json"; manifest = json.loads(manifest_path.read_text())
            for name in payloads:
                payload = (archive / name).read_bytes(); manifest["files"][name] = {"sha256":hashlib.sha256(payload).hexdigest(), "size_bytes":len(payload)}
            manifest.pop("manifest_payload_sha256"); manifest["manifest_payload_sha256"] = hashlib.sha256(json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            result = subprocess.run(verify_command(archive, original_anchor), capture_output=True, text=True)
            self.assertNotEqual(0, result.returncode); self.assertIn("external trust anchor", result.stdout)

    def test_archive_manifest_semantic_summaries_cannot_drift(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            archive, _ = self.make_archive(Path(tmp)); manifest_path = archive / "manifest.json"
            manifest = json.loads(manifest_path.read_text())
            manifest["lineage_summary"] = [{"provider":"fabricated","runtime":"x","model_id":"m","model_version":"v"}]
            manifest["completeness_unknown_conflict_diagnostics"]["counter_ambiguities"] += 1
            manifest.pop("manifest_payload_sha256"); manifest["manifest_payload_sha256"] = hashlib.sha256(json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            result = subprocess.run(verify_command(archive), capture_output=True, text=True)
            self.assertNotEqual(0, result.returncode); self.assertIn("lineage summary drift", result.stdout); self.assertIn("diagnostics drift", result.stdout)

    def test_archive_verifier_malformed_manifest_is_structured_invalid(self) -> None:
        for raw in ("[1]\n", '{"completeness_unknown_conflict_diagnostics":{"n":NaN}}\n', '{"files":[]}\n', '{"files":null}\n'):
            with tempfile.TemporaryDirectory() as tmp:
                archive, _ = self.make_archive(Path(tmp)); manifest_path = archive / "manifest.json"; manifest_path.write_text(raw, encoding="utf-8")
                result = subprocess.run(verify_command(archive), capture_output=True, text=True)
                self.assertNotEqual(0, result.returncode); parsed = json.loads(result.stdout); self.assertFalse(parsed["valid"]); self.assertNotIn("Traceback", result.stderr)

    def test_archive_verifier_rejects_symlink_archive_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); archive, anchor = self.make_archive(root / "source")
            link = root / "archive-link"; link.symlink_to(archive, target_is_directory=True)
            result = subprocess.run(verify_command(link, anchor), capture_output=True, text=True)
            self.assertNotEqual(0, result.returncode); self.assertFalse(json.loads(result.stdout)["valid"]); self.assertNotIn("Traceback", result.stderr)

    def test_archive_and_render_reject_parent_symlink_escape(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); source_archive, _ = self.make_archive(root / "source")
            lexical = root / "lexical"; evil = root / "evil"; lexical.mkdir(); evil.mkdir(); (lexical / "sub").symlink_to(evil, target_is_directory=True)
            archive_result = subprocess.run([
                sys.executable, str(ARCHIVER_PATH), "--normalized-input", str(source_archive / "normalized-input.json"),
                "--report-json", str(source_archive / "report.json"), "--report-markdown", str(source_archive / "report.md"),
                "--archive-dir", str(lexical / "sub" / "newarchive"), "--report-run-id", "escape",
                "--created-at", "2026-01-01T00:00:00Z",
            ], capture_output=True, text=True)
            self.assertNotEqual(0, archive_result.returncode); self.assertFalse((evil / "newarchive").exists())
            render_result = subprocess.run([
                sys.executable, str(RENDERER_PATH), "--input", str(source_archive / "normalized-input.json"),
                "--output-json", str(lexical / "sub" / "report.json"), "--output-markdown", str(lexical / "sub" / "report.md"),
            ], capture_output=True, text=True)
            self.assertNotEqual(0, render_result.returncode); self.assertFalse((evil / "report.json").exists())

    def test_invalid_evidence_as_of_renders_schema_valid_unknown_time(self) -> None:
        data = self.collect_rows([], evidence_as_of="not-a-time", money_budget=None, money_budget_currency=None, accepted_slice_id=None)
        report = RENDERER.render(data)
        self.assertIsNone(report["identity"]["generated_at"])
        RENDERER.validate_report(report)

if __name__ == "__main__":
    unittest.main()
