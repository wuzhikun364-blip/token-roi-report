from __future__ import annotations

import copy
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def module(filename, name):
    path = ROOT / "scripts" / filename; spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec); spec.loader.exec_module(value); return value


COLLECT = module("collect-worktree-session-snapshots.py", "wt_collect_tests")
RENDER = module("render-worktree-session-report.py", "wt_render_tests")
ARCHIVE = ROOT / "scripts" / "archive-worktree-session-report.py"
VERIFY = ROOT / "scripts" / "verify-worktree-session-archive.py"
SUITE = ROOT / "scripts" / "render-worktree-report-suite.py"
VERIFY_SUITE = ROOT / "scripts" / "verify-worktree-report-suite.py"
FIXTURE = ROOT / "fixtures" / "worktree-session-snapshots.json"
TOKEN_REPORT = ROOT / "examples" / "complete.report.json"


class WorktreeSessionTests(unittest.TestCase):
    def collect(self, path=FIXTURE, task="roi-demo"):
        return COLLECT.collect([Path(path)], task, "2026-08-10T02:30:00Z")

    def write_rows(self, root, rows):
        path = Path(root) / "rows.json"; path.write_text(json.dumps(rows), encoding="utf-8"); return path

    def test_latest_wins_and_cross_session_summary(self):
        data = self.collect(); self.assertEqual(3, len(data["snapshots"])); self.assertNotIn("snap-s1-old", {row["snapshot_id"] for row in data["snapshots"]})
        report = RENDER.render(data)
        self.assertEqual(3, report["summary"]["session_count"]["value"]); self.assertEqual(1, report["summary"]["root_session_count"]["value"]); self.assertEqual(2, report["summary"]["child_session_count"]["value"])
        self.assertIsNone(report["summary"]["agent_count"]["value"]); self.assertIsNone(report["summary"]["model_count"]["value"])

    def test_conflicting_snapshot_id_is_diagnosed_and_excluded(self):
        rows = json.loads(FIXTURE.read_text()); other = copy.deepcopy(rows[1]); other["task_state"] = "completed"; rows.append(other)
        with tempfile.TemporaryDirectory() as tmp:
            data = self.collect(self.write_rows(tmp, rows)); self.assertIn("snap-s1-new", data["diagnostics"]["conflicting_snapshot_ids"]); self.assertEqual(2, len(data["snapshots"]))

    def test_wrong_task_allocation_is_filtered(self):
        rows = json.loads(FIXTURE.read_text()); wrong = copy.deepcopy(rows[0]); wrong["snapshot_id"] = "wrong"; wrong["task_allocation"]["stable_task_id"] = "other"; rows.append(wrong)
        with tempfile.TemporaryDirectory() as tmp:
            data = self.collect(self.write_rows(tmp, rows)); self.assertEqual(1, data["diagnostics"]["rejected_wrong_task"])

    def test_unknown_propagates_not_zero(self):
        report = RENDER.render(self.collect()); self.assertIsNone(report["summary"]["states"]["active"]["value"]); self.assertIsNone(report["summary"]["dirty_worktree_count"]["value"]); self.assertEqual(1, report["summary"]["unknown_dirty_worktree_count"]["value"])

    def test_head_divergence_is_explicit(self):
        report = RENDER.render(self.collect()); self.assertEqual("wt-public-a", report["head_divergences"][0]["worktree_id"]); self.assertEqual(["2222222", "3333333"], report["head_divergences"][0]["head_shas"])

    def test_token_roi_binding_and_wrong_task_rejection(self):
        report = RENDER.render(self.collect(), TOKEN_REPORT); self.assertEqual(2, report["token_roi_binding"]["matched_session_count"]); self.assertEqual([], report["token_roi_binding"]["missing_worktree_snapshot_sessions"])
        other = copy.deepcopy(json.loads(TOKEN_REPORT.read_text())); other["identity"]["stable_task_id"] = "other"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "other.json"; path.write_text(json.dumps(other), encoding="utf-8")
            with self.assertRaises(ValueError): RENDER.render(self.collect(), path)

    def test_cli_and_output_parent_symlink_escape_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); evil = root / "evil"; evil.mkdir(); (root / "link").symlink_to(evil, target_is_directory=True)
            process = subprocess.run([sys.executable, str(ROOT / "scripts" / "collect-worktree-session-snapshots.py"), "--stable-task-id", "roi-demo", "--observed-as-of", "2026-08-10T02:30:00Z", "--input", str(FIXTURE), "--output", str(root / "link" / "out.json")], capture_output=True)
            self.assertNotEqual(0, process.returncode); self.assertFalse((evil / "out.json").exists())

    def test_archive_is_immutable_and_tamper_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); normalized = root / "normalized.json"; report_json = root / "report.json"; report_md = root / "report.md"
            data = self.collect(); report = RENDER.render(data, TOKEN_REPORT)
            normalized.write_bytes(RENDER.CORE.json_bytes(data)); report_json.write_bytes(RENDER.CORE.json_bytes(report)); report_md.write_text(RENDER.markdown(report), encoding="utf-8")
            args = [sys.executable, str(ARCHIVE), "--normalized-input", str(normalized), "--report-json", str(report_json), "--report-markdown", str(report_md), "--token-roi-report", str(TOKEN_REPORT), "--archive-dir", str(root / "archive"), "--artifact-run-id", "run-1", "--created-at", "2026-08-10T03:00:00Z"]
            made = subprocess.run(args, check=True, capture_output=True, text=True); result = json.loads(made.stdout); archive = Path(result["archive"])
            verify = [sys.executable, str(VERIFY), "--archive", str(archive), "--expected-manifest-sha256", result["manifest_sha256"], "--token-roi-report", str(TOKEN_REPORT)]
            self.assertEqual(0, subprocess.run(verify, capture_output=True).returncode); self.assertNotEqual(0, subprocess.run(args, capture_output=True).returncode)
            (archive / "report.md").write_text("tampered", encoding="utf-8"); self.assertNotEqual(0, subprocess.run(verify, capture_output=True).returncode)

    def test_scripts_have_no_forbidden_capabilities(self):
        forbidden = ("subprocess", "requests", "urllib", "socket", "anthropic", "openai", "daemon", "cron", "watch", "create_thread", "switch_thread")
        for path in (ROOT / "scripts").glob("*worktree*.py"):
            text = path.read_text().lower(); self.assertFalse([word for word in forbidden if word in text], path)

    def test_deterministic_json_markdown_and_schema(self):
        data = self.collect(); a = RENDER.render(data, TOKEN_REPORT); b = RENDER.render(data, TOKEN_REPORT); self.assertEqual(a, b); self.assertEqual(RENDER.markdown(a), RENDER.markdown(b)); RENDER.CORE.validate(a, "worktree-session-report.v0.7.json")

    def test_three_report_forms_in_chinese_and_english(self):
        expected_titles = {
            ("report_log", "zh-CN"): "# 审计报告日志",
            ("report_log", "en"): "# Report log",
            ("full", "zh-CN"): "# 任务资源投入与执行复盘",
            ("full", "en"): "# Task resource and execution retrospective",
            ("session_short", "zh-CN"): "# 本次会话 Token 效益简报",
            ("session_short", "en"): "# Session brief",
        }
        data = self.collect()
        for (report_form, language), title in expected_titles.items():
            with self.subTest(report_form=report_form, language=language):
                report = RENDER.render(data, TOKEN_REPORT, report_form, language)
                self.assertEqual(report_form, report["presentation"]["report_form"])
                self.assertEqual(language, report["presentation"]["language"])
                self.assertTrue(RENDER.markdown(report).startswith(title))
                RENDER.CORE.validate(report, "worktree-session-report.v0.7.json")

    def test_model_identity_keeps_id_version_and_runtime_profile_separate(self):
        report = RENDER.render(self.collect(), report_form="session_short")
        models = {row["model_id"]: row for row in report["latest_sessions"]}
        self.assertEqual("high", models["gpt-5.6-sol"]["reasoning_effort"])
        self.assertEqual("sol", models["gpt-5.6-sol"]["inference_profile"])
        self.assertEqual("max", models["gpt-5.6-luna"]["reasoning_effort"])
        self.assertEqual("unknown", models["gpt-5.6-luna"]["model_version"])
        rendered = RENDER.markdown(report)
        self.assertIn("gpt-5.6-sol（版本未记录；推理档位 high；运行配置 sol；服务级别 priority）", rendered)
        self.assertIn("gpt-5.6-luna（版本未记录；推理档位 max；运行配置 luna；服务级别 priority）", rendered)

    def test_unknown_model_is_not_defaulted(self):
        report = RENDER.render(self.collect(), report_form="session_short", language="zh-CN")
        unknown = next(row for row in report["latest_sessions"] if row["session_id"] == "s3")
        self.assertEqual("unknown", unknown["model_id"])
        rendered = RENDER.markdown(report)
        self.assertIn("模型身份未记录（服务提供方：generic；运行环境：local-runner）", rendered)
        self.assertNotIn("unknown@unknown", rendered)

    def test_literal_unknown_provider_and_runtime_are_humanized_in_chinese(self):
        data = self.collect()
        data["snapshots"][0]["provider"] = "unknown"
        data["snapshots"][0]["runtime"] = "unknown"
        data["snapshots"][0]["model_id"] = "unknown"
        data["snapshots"][0]["model_version"] = "unknown"
        rendered = RENDER.markdown(RENDER.render(data, report_form="full", language="zh-CN"))
        self.assertIn("模型身份未记录（服务提供方：未记录；运行环境：未记录）", rendered)
        self.assertNotIn("unknown", rendered)

    def test_session_short_leads_with_token_budget_efficiency_and_financial_roi_boundary(self):
        report = RENDER.render(self.collect(), TOKEN_REPORT, "session_short", "zh-CN")
        economics = report["token_roi_binding"]["token_economics"]
        self.assertEqual(27.7, economics["token_budget_utilization_percent"]["value"])
        self.assertEqual(361.01, economics["token_budget_efficiency_index"]["value"])
        self.assertEqual("economical", economics["token_economic_assessment"])
        self.assertIsNone(economics["financial_roi"]["value"])
        rendered = RENDER.markdown(report)
        self.assertLess(rendered.index("Token 消耗"), rendered.index("会话数"))
        self.assertIn("总量 2770（推导）", rendered)
        self.assertIn("Token 预算使用率：27.7%（推导）", rendered)
        self.assertIn("Token 预算效益指数：361.01（推导）", rendered)
        self.assertIn("经济性（Token 预算口径）：经济", rendered)
        self.assertIn("财务 ROI：无法计算", rendered)

    def test_short_report_without_token_binding_is_explicitly_unknown(self):
        report = RENDER.render(self.collect(), report_form="session_short", language="zh-CN")
        rendered = RENDER.markdown(report)
        self.assertIn("Token 消耗：无法判断", rendered)
        self.assertIn("Token 预算使用率：无法判断", rendered)
        self.assertIn("Token 预算效益指数：无法判断", rendered)
        self.assertNotIn("经济性（Token 预算口径）：经济", rendered)

    def test_token_efficiency_unknown_without_measured_acceptance_or_budget(self):
        report = copy.deepcopy(json.loads(TOKEN_REPORT.read_text()))
        report["business_outcome"]["state"] = "unknown"
        report["business_outcome"]["accepted_business_slice"] = None
        report["business_outcome"]["accepted_slice_id"] = None
        result = RENDER.token_economics(report)
        self.assertIsNone(result["token_budget_efficiency_index"]["value"])
        self.assertEqual("unknown", result["token_economic_assessment"])
        report["budget"]["token_limit"] = None
        result = RENDER.token_economics(report)
        self.assertEqual("not_configured", result["token_budget_status"])
        self.assertIsNone(result["token_budget_utilization_percent"]["value"])

    def test_chinese_full_report_hides_unattributed_unknown_model_row(self):
        report = RENDER.render(self.collect(), TOKEN_REPORT, "full", "zh-CN")
        rendered = RENDER.markdown(report)
        self.assertNotIn("| codex | unknown | unknown | unknown | unknown |", rendered)
        self.assertNotIn("unknown@unknown", rendered)
        self.assertIn("另有 1980 Token 的已知部分无法归属到具体模型", rendered)
        self.assertIn("## Token 投入产出摘要", rendered)
        self.assertNotIn("canonical total tokens", rendered)
        self.assertNotIn("accepted business slice", rendered)

    def test_chinese_markdown_does_not_leak_machine_state_words(self):
        for form in ("report_log", "session_short", "full"):
            rendered = RENDER.markdown(RENDER.render(self.collect(), TOKEN_REPORT, form, "zh-CN", "stage_exit"))
            for forbidden in ("unknown@unknown", "report-only", "worktree", "stage_exit", "canonical total tokens", "accepted business slice"):
                self.assertNotIn(forbidden, rendered, (form, forbidden))
        full = RENDER.markdown(RENDER.render(self.collect(), TOKEN_REPORT, "full", "zh-CN", "stage_exit"))
        self.assertIn("任务规模 / 阶段：小型 / 开发、测试", full)
        log = RENDER.markdown(RENDER.render(self.collect(), TOKEN_REPORT, "report_log", "zh-CN", "stage_exit"))
        self.assertIn("生成原因：阶段出口", log)

    def test_report_log_indexes_its_paired_full_report(self):
        data = self.collect()
        full = RENDER.render(data, TOKEN_REPORT, "full", "zh-CN")
        log = RENDER.render(data, TOKEN_REPORT, "report_log", "zh-CN")
        short = RENDER.render(data, TOKEN_REPORT, "session_short", "zh-CN")
        self.assertEqual(full["audit_index"]["report_family_id"], log["audit_index"]["report_family_id"])
        self.assertEqual(full["audit_index"]["report_family_id"], short["audit_index"]["report_family_id"])
        self.assertEqual(RENDER.CORE.canonical_hash(full), log["audit_index"]["paired_full_report_canonical_sha256"])
        self.assertIn(log["audit_index"]["paired_full_report_canonical_sha256"], RENDER.markdown(log))

    def test_report_form_pairing_is_enforced_by_schema(self):
        data = self.collect()
        log = RENDER.render(data, TOKEN_REPORT, "report_log", "zh-CN")
        full = RENDER.render(data, TOKEN_REPORT, "full", "zh-CN")
        short = RENDER.render(data, TOKEN_REPORT, "session_short", "zh-CN")
        bad_log = copy.deepcopy(log); bad_log["audit_index"]["paired_full_report_canonical_sha256"] = None
        bad_full = copy.deepcopy(full); bad_full["audit_index"]["paired_full_report_canonical_sha256"] = "0" * 64
        bad_short = copy.deepcopy(short); bad_short["audit_index"]["paired_full_report_artifact_name"] = log["audit_index"]["paired_full_report_artifact_name"]
        for value in (bad_log, bad_full, bad_short):
            with self.assertRaises(ValueError):
                RENDER.CORE.validate(value, "worktree-session-report.v0.7.json")

    def test_report_trigger_is_explicit_and_indexed(self):
        data = self.collect()
        first = RENDER.render(data, TOKEN_REPORT, "report_log", "en", "stage_exit")
        second = RENDER.render(data, TOKEN_REPORT, "full", "en", "stage_exit")
        self.assertEqual("stage_exit", first["presentation"]["report_trigger"])
        self.assertEqual(first["audit_index"]["report_family_id"], second["audit_index"]["report_family_id"])
        self.assertIn("Trigger: `stage_exit`", RENDER.markdown(first))

    def test_three_report_suite_verifies_pair_and_detects_tamper(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); normalized = root / "normalized.json"
            normalized.write_bytes(RENDER.CORE.json_bytes(self.collect()))
            suite = root / "suite"
            create = [sys.executable, str(SUITE), "--normalized-input", str(normalized), "--token-roi-report", str(TOKEN_REPORT), "--output-dir", str(suite), "--language", "zh-CN", "--report-trigger", "stage_exit"]
            made = subprocess.run(create, check=True, capture_output=True, text=True)
            result = json.loads(made.stdout)
            verify = [sys.executable, str(VERIFY_SUITE), "--report-suite", str(suite), "--expected-index-sha256", result["audit_index_sha256"], "--token-roi-report", str(TOKEN_REPORT)]
            checked = subprocess.run(verify, capture_output=True, text=True)
            self.assertEqual(0, checked.returncode, checked.stdout + checked.stderr)
            self.assertNotEqual(0, subprocess.run(create, capture_output=True).returncode)
            index = json.loads((suite / "audit-index.json").read_text())
            full_path = suite / index["reports"]["full"]["json"]["artifact_name"]
            full_path.write_text("{}\n", encoding="utf-8")
            self.assertNotEqual(0, subprocess.run(verify, capture_output=True).returncode)

    def test_three_report_suite_rejects_parent_symlink_escape(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); evil = root / "evil"; evil.mkdir(); (root / "link").symlink_to(evil, target_is_directory=True)
            normalized = root / "normalized.json"; normalized.write_bytes(RENDER.CORE.json_bytes(self.collect()))
            command = [sys.executable, str(SUITE), "--normalized-input", str(normalized), "--output-dir", str(root / "link" / "suite")]
            self.assertNotEqual(0, subprocess.run(command, capture_output=True).returncode)
            self.assertFalse((evil / "suite").exists())

    def test_three_report_suite_rejects_renamed_full_that_breaks_log_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); normalized = root / "normalized.json"
            normalized.write_bytes(RENDER.CORE.json_bytes(self.collect()))
            suite = root / "suite"
            create = [sys.executable, str(SUITE), "--normalized-input", str(normalized), "--token-roi-report", str(TOKEN_REPORT), "--output-dir", str(suite), "--language", "zh-CN", "--report-trigger", "stage_exit"]
            subprocess.run(create, check=True, capture_output=True, text=True)
            index_path = suite / "audit-index.json"
            index = json.loads(index_path.read_text(encoding="utf-8"))
            full_record = index["reports"]["full"]
            old_json = suite / full_record["json"]["artifact_name"]
            old_markdown = suite / full_record["markdown"]["artifact_name"]
            new_json = suite / "renamed-full.json"
            new_markdown = suite / "renamed-full.md"
            old_json.rename(new_json); old_markdown.rename(new_markdown)
            for path, member in ((new_json, full_record["json"]), (new_markdown, full_record["markdown"])):
                member["artifact_name"] = path.name
                member["sha256"] = RENDER.CORE.sha256_file(path)
                member["size_bytes"] = path.stat().st_size
            index_path.write_bytes(RENDER.CORE.json_bytes(index))
            anchor = RENDER.CORE.sha256_file(index_path)
            verify = [sys.executable, str(VERIFY_SUITE), "--report-suite", str(suite), "--expected-index-sha256", anchor, "--token-roi-report", str(TOKEN_REPORT)]
            checked = subprocess.run(verify, capture_output=True, text=True)
            self.assertNotEqual(0, checked.returncode, checked.stdout + checked.stderr)
            self.assertIn("index artifact name does not match report declaration", checked.stdout)
            self.assertIn("paired full artifact is not the indexed suite member", checked.stdout)

    def test_english_markdown_contains_no_chinese_residue(self):
        for form in RENDER.REPORT_FORMS:
            markdown = RENDER.markdown(RENDER.render(self.collect(), TOKEN_REPORT, form, "en"))
            self.assertFalse(any("\u4e00" <= character <= "\u9fff" for character in markdown), form)


if __name__ == "__main__": unittest.main()
