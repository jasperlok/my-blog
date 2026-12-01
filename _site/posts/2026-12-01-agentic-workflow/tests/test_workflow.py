"""Regression checks for the review findings, without network or model inference."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import pandas as pd
from pandas.testing import assert_frame_equal

from workflow.workflow_runner import load_workflow, run_workflow
from workflow.workflow_utils import atomic_text, format_value, format_change, write_json

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.output = Path(self.temp.name)
        self.ns = load_workflow(ROOT, self.output)
        self.source = pd.read_csv(FIXTURES / "source_metrics.csv")
        self.ns["medical_reimbursement_pl"] = self.source.copy()

    def initialise_analysis(self):
        panel = self.ns["build_metric_panel"]()
        self.ns.update(medical_reimbursement_metrics=panel, data_quality_report=self.ns["validate_dataset"](panel),
                       external_context=self.ns["load_external_healthcare_context"](),
                       medishield_context=self.ns["load_medishield_life_claim_experience"]())
        return panel

    def test_current_panel_matches_reconciled_baseline(self):
        actual = self.initialise_analysis()
        expected = pd.read_csv(FIXTURES / "expected_metrics.csv")
        assert_frame_equal(actual[expected.columns], expected, check_dtype=False, atol=1e-10, rtol=1e-10)

    def test_missing_company_year_blocks_before_panel_creation(self):
        missing = self.source[~((self.source.Company == "AIA") & (self.source.Year == 2025))]
        quality = self.ns["validate_dataset"](source=missing)
        self.assertEqual(quality["status"], "FAIL")
        self.assertFalse(next(r for r in quality["coverage"] if r["Company"] == "AIA")["2025"])
        with self.assertRaisesRegex(ValueError, "Source validation failed"):
            self.ns["build_metric_panel"](missing)

    def test_duplicates_nonfinite_and_bad_denominators_block(self):
        cases = [pd.concat([self.source, self.source.iloc[:1]], ignore_index=True)]
        for value in [float("nan"), float("inf")]:
            changed = self.source.copy()
            changed.loc[0, "Standardised Amount"] = value
            cases.append(changed)
        for value in [0, -1]:
            changed = self.source.copy()
            changed.loc[changed["Standard Metric"] == "lives_covered", "Standardised Amount"] = value
            cases.append(changed)
        for changed in cases:
            with self.subTest(value=changed.iloc[0].to_dict()):
                with self.assertRaises(ValueError):
                    self.ns["build_metric_panel"](changed)

    def test_frequency_is_material_and_research_has_driver_context(self):
        self.initialise_analysis()
        claims = self.ns["build_analytical_claims"]()
        for company in ("Income", "Singlife"):
            claim = next(c for c in claims if c["company"] == company and c["period"] == "2024-2025" and c["metric"] == "claims_frequency")
            self.assertGreater(claim["calculated_change"], .2)
            self.assertEqual(claim["change_unit"], "fraction")
            self.assertIn("lives_covered", claim["driver_context"])
            compact = self.ns["compact_movement"]({"company": company, "period": "2024-2025", "claims": [claim]})
            self.assertIn("premiums_earned", compact["driver_context"])
        self.assertNotIn("combined_ratio", {c["metric"] for c in claims})

    def test_invented_number_name_and_direction_fail_numeric_qa(self):
        self.initialise_analysis()
        claims = self.ns["build_analytical_claims"]()
        draft = self.ns["synthesize_commentary"](claims)
        self.assertEqual(self.ns["numeric_qa"](draft, claims)["status"], "PASS")
        for altered in [draft.replace("84.6%", "999.0%"), draft.replace("Prudential had the highest", "Income had the highest"),
                        draft.replace("increased", "decreased", 1)]:
            self.assertNotEqual(altered, draft)
            self.assertEqual(self.ns["numeric_qa"](altered, claims)["status"], "FAIL")
        altered_claims = copy.deepcopy(claims)
        altered_claims[0]["source_value"] = 999
        self.assertEqual(self.ns["numeric_qa"](draft, altered_claims)["status"], "FAIL")

    def test_company_label_moves_with_ranking(self):
        panel = self.initialise_analysis()
        panel.loc[(panel.Company == "Income") & (panel.Year == 2025), "underwriting_margin"] = .5
        draft = self.ns["synthesize_commentary"]([], panel=panel)
        self.assertIn("Income had the highest 2025 underwriting margin at 50.0%", draft)
        self.assertNotIn("Prudential had the highest 2025 underwriting margin at 50.0%", draft)

    def test_strict_json_and_units(self):
        panel = self.initialise_analysis()
        path = self.output / "strict.json"
        write_json(path, panel.to_dict("records"))
        data = json.loads(path.read_text(), parse_constant=lambda x: self.fail("Non-standard JSON: " + x))
        self.assertIsNone(data[0]["claim_amount_change_ratio"])
        self.assertEqual(format_value(.001, "SGD per claim"), "SGD 1,000")
        self.assertEqual(format_value(1.1, "multiple"), "1.10x")
        change = format_change(-15.124199, -59.668439, "SGD m")
        self.assertIn("+45m", change)
        self.assertNotIn("-74.7%", change)

    def test_fixed_occupancy_panel_and_source_dates(self):
        self.initialise_analysis()
        context = self.ns["external_context"]
        self.assertIn("WH", context["occupancy_excluded"])
        self.assertAlmostEqual(context["bed_occupancy_rate"][2025] * 100, 84.30131979026424)
        frame, source = self.ns["extract_utilisation"](ROOT, self.output)
        self.assertEqual(source["source_updated"], "2026-04-06")
        self.assertEqual(source["snapshot_generated"], "2026-08-22")
        self.assertEqual(len(frame), 18)

    def test_missing_occupancy_year_is_reported_during_loading(self):
        read_context_excel = self.ns["read_context_excel"]

        def without_2025(path, sheet, **kwargs):
            frame = read_context_excel(path, sheet, **kwargs)
            if sheet == "BOR(%)_historical":
                return frame.loc[pd.to_datetime(frame.Date).dt.year.ne(2025)].copy()
            return frame

        with patch.dict(self.ns, read_context_excel=without_2025):
            with self.assertRaisesRegex(ValueError, "Missing occupancy data for study years: 2025"):
                self.ns["load_external_healthcare_context"]()

    def test_all_declines_are_described_as_declines(self):
        panel = self.initialise_analysis().copy()
        prior = panel.loc[panel.Year.eq(2024)].set_index("Company")
        latest = panel.Year.eq(2025)
        panel.loc[latest, "underwriting_margin"] = panel.loc[latest, "Company"].map(prior.underwriting_margin) - 0.02
        panel.loc[latest, "claims_frequency"] = panel.loc[latest, "Company"].map(prior.claims_frequency) * 0.9
        commentary = self.ns["synthesize_commentary"]([], panel=panel)
        self.assertIn("smallest decline in underwriting margin (-2.0pp)", commentary)
        self.assertIn("smallest decline in claim frequency (-10.0%)", commentary)

    def test_rejected_utilisation_prose_cannot_be_published(self):
        self.initialise_analysis()
        def llm(system, payload, audit, config):
            audit.append({"test": True})
            if system == self.ns["UTILISATION_REVIEW_PROMPT"]:
                return {"approved": False, "issues": ["Day surgeries rose, not fell"]}
            return {"paragraphs": ["Day surgeries fell sharply.", "The groups measure different events."],
                    "evidence_ids": ["U1_2024_2025"]}
        with self.assertRaisesRegex(ValueError, "Semantic review rejected"):
            self.ns["run_utilisation_stage"]("## MediShield Life claim experience", self.ns["medishield_context"], llm=llm)
        result = json.loads((self.output / "medishield_utilisation_result.json").read_text())
        self.assertEqual(result["status"], "FAILED")
        self.assertFalse((self.output / "medishield_utilisation_commentary.md").exists())

    def test_paths_match_actual_layout(self):
        self.assertEqual(self.ns["DATA_FOLDER"], ROOT / "data/raw")
        self.assertEqual(self.ns["OUTPUT_FILE"], self.ns["DATA_FILE"])
        self.assertEqual(len(self.ns["get_input_files"]()), 21)

    def test_failed_load_invalidates_previous_ready_status(self):
        write_json(self.output / "final_status.json", {"status": "READY"})
        (self.output / "final_commentary.md").write_text("obsolete approved report")
        def broken(root, output):
            raise ImportError("synthetic dependency failure")
        state = run_workflow(ROOT, loader=broken, output_root=self.output)
        self.assertEqual(state["status"], "FAILED")
        self.assertIsNone(state["approved_report"])
        self.assertEqual(json.loads((self.output / "final_status.json").read_text())["status"], "FAILED")
        self.assertNotIn("obsolete approved", (self.output / "final_commentary.md").read_text())
        self.assertFalse((self.output / ".workflow.lock").exists())

    def make_mocked_loader(self, counters, fail_utilisation=False):
        def loader(root, output):
            ns = load_workflow(root, output)
            ns["build_canonical_dataset"] = lambda: (self.source.copy(), pd.DataFrame())
            for name in ("build_canonical_dataset", "build_metric_panel"):
                original = ns[name]
                def wrapper(*args, _name=name, _fn=original, **kwargs):
                    counters[_name] = counters.get(_name, 0) + 1
                    return _fn(*args, **kwargs)
                ns[name] = wrapper
            def charts():
                counters["charts"] = counters.get("charts", 0) + 1
                return {}
            ns["create_trend_graphics"] = charts
            if fail_utilisation:
                def broken(*args, **kwargs):
                    raise RuntimeError("synthetic model outage")
                ns["run_utilisation_stage"] = broken
            def llm(system, payload, audit, config):
                audit.append({"mock": True})
                if system in (ns["UTILISATION_REVIEW_PROMPT"], ns["REVIEW_CONTRACT"]):
                    return {"approved": True, "issues": []}
                if system.endswith(ns["PLAN_CONTRACT"]):
                    return {"drivers": "Need evidence", "hypotheses": [
                        {"id": "H1", "explanation": "Pricing", "topic": "pricing", "counter_topic": "unchanged pricing", "hospital_topic": None},
                        {"id": "H2", "explanation": "Mix", "topic": "portfolio mix", "counter_topic": "unchanged mix", "hospital_topic": None}]}
                if system.endswith(ns["ASSESS_CONTRACT"]):
                    return {"findings": [{"hypothesis_id": payload["plan"]["hypotheses"][0]["id"],
                        "claim_ids": [payload["movement"]["claims"][0]["claim_id"]], "explanation": "Unproven hypothesis",
                        "mechanism": "Not established", "insurer_exposure": "Unknown", "timing_assessment": "Unknown",
                        "timing_matches": False, "exposure_supported": False, "explicit_result_link": False,
                        "strength": "Weak", "evidence": [], "contradictory_evidence": "No sources", "unexplained": "Cause unknown"}],
                        "conclusion": "No reliable external explanation identified."}
                return {"paragraphs": ["The activity and insurance series measure different populations and events.",
                                       "The table cannot establish the causes of claims movements."],
                        "evidence_ids": list(payload["evidence"])}
            ns["research_llm"] = llm
            ns["search_untrusted_web"] = lambda *a, **k: []
            original_config = ns["research_config"]
            ns["research_config"] = lambda: {**original_config(), "checkpoint_dir": None, "max_groups": 100}
            return ns
        return loader

    def test_complete_mock_pipeline_runs_each_stage_once(self):
        counters = {}
        state = run_workflow(ROOT, loader=self.make_mocked_loader(counters), prepare=lambda ns: {"fixture": True}, output_root=self.output)
        self.assertEqual(state["status"], "READY", state.get("errors") or state.get("evaluation"))
        self.assertEqual(counters, {"build_canonical_dataset": 1, "build_metric_panel": 1, "charts": 1})
        self.assertTrue(Path(state["approved_report"]).is_file())

    def test_existing_lock_returns_failure_without_touching_active_run(self):
        lock = self.output / ".workflow.lock"
        lock.write_text("active owner", encoding="utf-8")
        status = self.output / "final_status.json"
        status.write_text('{"status": "RUNNING"}', encoding="utf-8")

        state = run_workflow(ROOT, loader=lambda *_: self.fail("Loader called while locked"),
                             output_root=self.output)

        self.assertEqual((state["status"], state["stage"]), ("FAILED", "lock"))
        self.assertEqual(state["errors"][0]["type"], "FileExistsError")
        self.assertIsNone(state["run_folder"])
        self.assertEqual(lock.read_text(encoding="utf-8"), "active owner")
        self.assertEqual(status.read_text(encoding="utf-8"), '{"status": "RUNNING"}')

    def test_lock_write_failure_releases_lock(self):
        with patch("workflow.workflow_runner.json.dump", side_effect=OSError("Lock write failed")):
            state = run_workflow(ROOT, loader=lambda *_: self.fail("Loader called before lock initialization"),
                                 output_root=self.output)
        self.assertEqual((state["status"], state["stage"]), ("FAILED", "lock"))
        self.assertEqual(state["errors"][0]["message"], "Lock write failed")
        self.assertFalse((self.output / ".workflow.lock").exists())

    def test_publication_failure_returns_failed_and_updates_writable_status_files(self):
        def fail_draft_write(path, content):
            if path.name == "draft_commentary.md":
                raise PermissionError("Draft destination is locked")
            atomic_text(path, content)

        with patch("workflow.workflow_runner.atomic_text", side_effect=fail_draft_write):
            state = run_workflow(ROOT, offline=True, loader=self.make_mocked_loader({}),
                                 prepare=lambda _: {}, output_root=self.output)
        self.assertEqual((state["status"], state["stage"]), ("FAILED", "publish"))
        self.assertIsNone(state["approved_report"])
        self.assertFalse((self.output / ".workflow.lock").exists())
        for path in (Path(state["run_folder"]) / "manifest.json", self.output / "final_status.json"):
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["status"], "FAILED")

    def test_model_outage_after_render_is_recorded(self):
        state = run_workflow(ROOT, loader=self.make_mocked_loader({}, fail_utilisation=True),
                             prepare=lambda ns: {}, output_root=self.output)
        self.assertEqual(state["status"], "FAILED")
        self.assertEqual(state["errors"][0]["stage"], "utilisation")
        self.assertTrue(Path(state["draft_report"]).is_file())
        self.assertIsNone(state["approved_report"])

    def test_offline_pipeline_never_marks_ready(self):
        state = run_workflow(ROOT, offline=True, loader=self.make_mocked_loader({}),
                             prepare=lambda ns: {}, output_root=self.output)
        self.assertEqual(state["status"], "REVIEW_REQUIRED")
        self.assertEqual(state["utilisation_status"], "NOT_RUN_OFFLINE")


if __name__ == "__main__":
    unittest.main()
