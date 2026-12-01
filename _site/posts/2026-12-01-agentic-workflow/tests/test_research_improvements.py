import unittest
import test_external_research as fixtures
from test_external_research import COMMENTARY, CLAIMS, QUOTE
from workflow.research_reporting import investigation_trace
from workflow.research_evaluation import fixed_plan, metrics


class Improvements(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.ResearchTests()
        self.fixture.setUp()

    def run_case(self, transform):
        f = self.fixture
        def llm(system, payload, audit, config):
            response = f.llm(system, payload, audit, config)
            if system.endswith(f.ns["ASSESS_CONTRACT"]):
                for finding in response["findings"]:
                    transform(finding)
            return response
        return f.ns["run_live_external_research"](COMMENTARY, CLAIMS, config=f.config,
                    llm=llm, search=f.search, retrieve=f.retrieve)

    def test_insufficient_evidence_with_sources(self):
        result = self.run_case(lambda f: f.update(strength="Weak", outcome="INSUFFICIENT_EVIDENCE",
            explanation="The reviewed sources did not establish an explanation."))
        self.assertEqual(result["status"], "COMPLETE")
        self.assertEqual(result["outcomes"][0]["outcome"], "INSUFFICIENT_EVIDENCE")
        self.assertEqual(result["live_model_calls"], 5)
        self.assertEqual(self.fixture.ns["select_relevant_external_research"](COMMENTARY, CLAIMS, result), [])

    def test_exact_excerpt_selection_and_unknown_id(self):
        for valid in (True, False):
            def transform(f):
                evidence = f["evidence"][0]
                evidence.pop("quote")
                evidence["excerpt_id"] = "E1" if valid else "E999"
            result = self.run_case(transform)
            self.assertEqual(result["status"], "COMPLETE" if valid else "FAILED")
            if valid:
                self.assertEqual(result["facts"][0]["evidence"][0]["quote"], QUOTE)
                self.assertEqual(result["live_model_calls"], 5)
            else:
                self.assertEqual(result["outcomes"][0]["outcome"], "INVALID_QUOTATION")

    def test_conflicting_outcome_and_quote_are_rejected(self):
        result = self.run_case(lambda f: f.update(outcome="INSUFFICIENT_EVIDENCE"))
        self.assertEqual(result["status"], "FAILED")
        result = self.run_case(lambda f: f["evidence"][0].update(excerpt_id="E1", quote="invented quotation"))
        self.assertEqual(result["status"], "FAILED")

    def test_failure_table_trace_and_metrics(self):
        f = self.fixture
        f.mode = "rejected"
        result = f.run_research()
        rendered = f.ns["weave_external_research_into_commentary"](COMMENTARY, [], result)
        self.assertIn("REVIEW_REJECTED", rendered)
        self.assertIn("Unsupported causal attribution", rendered)
        trace = investigation_trace(result)
        self.assertIn("Attempt 2", trace)
        self.assertIn("counter_topic", trace)
        self.assertEqual(metrics(result)["failed_comparisons"], 1)
        self.assertIsNone(metrics(result)["reviewer_minutes"])
        self.assertEqual(len(fixed_plan()["hypotheses"]), 2)
