"""Failure injection tests; only temporary outputs and mock model calls."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import pandas as pd
import openpyxl
import test_external_research as research_tests
from workflow.workflow_runner import execute_definitions, run_workflow
from workflow.research_plan import validate_plan

ROOT = Path(__file__).resolve().parents[1]


class FailurePaths(unittest.TestCase):
    def test_export_preserves_previous_workbook_and_cleans_temporary(self):
        ns = {"WORKING_FOLDER": ROOT}
        execute_definitions(ROOT / "00_A5_Individual_Medical_Expense_Batch_Extraction.ipynb", ns)
        rows = pd.DataFrame({"Company": ["Example"], "Description": ["Premium"], "Amount": [100]})
        validation = pd.DataFrame({"status": ["PASS"]})
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "report.xlsx"
            pd.DataFrame({"previous": [42]}).to_excel(target, index=False)
            previous = target.read_bytes()
            for failure in (OSError("formatting failed"), KeyboardInterrupt()):
                with patch.object(ns["openpyxl"], "load_workbook", side_effect=failure):
                    with self.assertRaises(type(failure)):
                        ns["export_results"](rows, validation, target)
                self.assertEqual(target.read_bytes(), previous)
                self.assertEqual(list(Path(folder).iterdir()), [target])
            with patch("os.replace", side_effect=PermissionError("locked destination")):
                with self.assertRaises(PermissionError):
                    ns["export_results"](rows, validation, target)
            self.assertEqual(target.read_bytes(), previous)
            self.assertEqual(list(Path(folder).iterdir()), [target])
            ns["export_results"](rows, validation, target)
            wb = openpyxl.load_workbook(target)
            try:
                self.assertEqual(wb.sheetnames, ["Individual Medical Expense", "Validation Log"])
                self.assertEqual(wb.worksheets[0].freeze_panes, "A2")
                self.assertEqual(wb.worksheets[0]["C2"].value, 100)
            finally:
                wb.close()

    def test_interrupt_records_cancellation_and_reraises(self):
        for stage in ("preflight", "extract"):
            with self.subTest(stage=stage), tempfile.TemporaryDirectory() as folder:
                output = Path(folder)
                def interrupt(*args):
                    raise KeyboardInterrupt()
                with self.assertRaises(KeyboardInterrupt):
                    run_workflow(ROOT, loader=interrupt if stage == "preflight" else lambda *_: {},
                                 prepare=interrupt, output_root=output)
                state = json.loads((output / "final_status.json").read_text())
                self.assertEqual(state["status"], "CANCELLED")
                self.assertEqual(state["errors"][0]["stage"], stage)
                self.assertEqual(state["errors"][0]["type"], "KeyboardInterrupt")
                self.assertIsNone(state["approved_report"])
                self.assertIn("completed_at", state)
                self.assertEqual(json.loads((Path(state["run_folder"]) / "manifest.json").read_text()), state)
                self.assertFalse((output / ".workflow.lock").exists())

    def test_plan_repair_success_failure_and_budget(self):
        for repair, budget in ((True, 100), (False, 100), (True, 1)):
            with self.subTest(repair=repair, budget=budget):
                f = research_tests.ResearchTests()
                f.setUp()
                f.config["max_calls"] = budget
                plans = []
                def llm(system, payload, audit, config):
                    response = f.llm(system, payload, audit, config)
                    if system.endswith(f.ns["PLAN_CONTRACT"]):
                        plans.append(copy.deepcopy(payload))
                        if len(plans) == 1 or not repair:
                            response["hypotheses"] = response["hypotheses"][:1]
                    return response
                result = f.ns["run_live_external_research"](research_tests.COMMENTARY, research_tests.CLAIMS,
                    config=f.config, llm=llm, search=f.search, retrieve=f.retrieve)
                if repair and budget > 1:
                    self.assertEqual(result["status"], "COMPLETE")
                    self.assertEqual(result["live_model_calls"], 6)
                else:
                    self.assertEqual(result["status"], "FAILED")
                    self.assertEqual(f.queries, [])
                    self.assertEqual(result["live_model_calls"], min(2, budget))
                if budget > 1:
                    self.assertEqual(len(plans), 2)
                    self.assertIn("2–3", plans[1]["validation_feedback"])

    def test_plan_schema_rejects_malformed_fields(self):
        from workflow.research_evaluation import fixed_plan
        invalid = [None, [], {}, {"drivers": "known", "hypotheses": [None, None]}]
        for field, value in (("id", []), ("explanation", None), ("topic", "claims 123"),
                             ("counter_topic", ""), ("hospital_topic", 7)):
            plan = fixed_plan()
            plan["hypotheses"][1][field] = value
            invalid.append(plan)
        plan = fixed_plan()
        plan["hypotheses"][1]["id"] = "H1"
        invalid.append(plan)
        for plan in invalid:
            with self.subTest(plan=plan), self.assertRaises(ValueError):
                validate_plan(plan)
