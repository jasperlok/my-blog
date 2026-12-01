"""Offline integration tests against executable notebook code; no paid/network calls."""
import ast
import copy
import json
from pathlib import Path
import unittest
import tempfile
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]


def load_notebook():
    notebook = json.loads((ROOT / "04_external_research.ipynb").read_text(encoding="utf-8"))
    namespace = {"WORKING_FOLDER": ROOT}
    for cell in notebook["cells"]:
        if cell["cell_type"] == "code":
            exec(compile("".join(cell["source"]), "04_external_research.ipynb", "exec"), namespace)
    return namespace


CLAIMS = [{"claim_id": "C001", "company": "Example Insurer", "period": "2024-2025",
           "metric": "loss_ratio", "claim_type": "MATERIAL_MARGIN_CHANGE",
           "source_value": 0.8, "comparison_value": 0.9, "calculated_change": -10,
           "interpretation": "Example Insurer loss ratio improved."}]
COMMENTARY = "## Company performance\nInternal figure: 80%.\n\n## Overall\nInternal conclusion.\n"
QUOTE = "The insurer repriced its health policies during the reporting period."


class ResearchTests(unittest.TestCase):
    def setUp(self):
        self.ns = load_notebook()
        self.config = {"base_url": "https://mock.invalid/v1", "model": "mock",
                       "api_key": "", "timeout": 1, "max_groups": 10,
                       "max_results": 3, "max_source_chars": 16000}
        self.mode = "supported"
        self.queries = []

    def llm(self, system, payload, audit, config):
        audit.append({"mock": True})
        if system.endswith(self.ns["PLAN_CONTRACT"]):
            return {"drivers": "Premium repricing or claims changes.", "hypotheses": [
                {"id": "H1", "explanation": "Repricing", "topic": "annual report repricing",
                 "counter_topic": "unchanged health premiums", "hospital_topic": None},
                {"id": "H2", "explanation": "Claims management", "topic": "claims management",
                 "counter_topic": "claims deterioration", "hospital_topic": "hospital panel changes"}]}
        if system == self.ns["REVIEW_CONTRACT"]:
            return {"approved": self.mode != "rejected", "issues": ["Unsupported causal attribution"] if self.mode == "rejected" else []}
        findings = []
        has_sources = bool(payload["sources"])
        for hypothesis in payload["plan"]["hypotheses"]:
            findings.append({"hypothesis_id": hypothesis["id"], "claim_ids": ["C001"],
                "explanation": "Premium repricing may have contributed.", "mechanism": "Higher earned premium reduces loss ratio, holding claims constant.",
                "insurer_exposure": "Insurer health portfolio", "timing_assessment": "During analysed period",
                "timing_matches": has_sources, "exposure_supported": has_sources,
                "explicit_result_link": False, "strength": "Moderate" if has_sources else "Weak",
                "evidence": [{"source_id": "S1", "quote": QUOTE if self.mode != "bad_quote" else "This quotation is not in the source document.",
                              "publication_date": None, "event_date": None, "stance": "supports"}] if has_sources else [],
                "contradictory_evidence": "None identified.", "unexplained": "Size of impact remains unquantified."})
        if self.mode == "bad_claim":
            findings[0]["claim_ids"] = ["C999"]
        if self.mode == "bad_strength":
            findings[0]["strength"] = "Strong"
        return {"findings": findings, "conclusion": "Possible contribution; magnitude unproven."}

    def search(self, query, max_results):
        self.queries.append(query)
        if self.mode == "search_failure":
            raise TimeoutError("Unavailable")
        if self.mode == "some_fetch_failures":
            return [{"title": "Official annual report", "href": "https://example.org/report"},
                    {"title": "Blocked source", "href": "https://example.org/blocked"}]
        return [] if self.mode == "empty" else [{"title": "Official annual report", "href": "https://example.org/report", "body": "Discovery snippet"}]

    def retrieve(self, url, max_chars):
        if self.mode == "fetch_failure" or url.endswith("/blocked"):
            raise ValueError("Unreadable")
        return {"url": url, "final_url": url, "text": QUOTE, "truncated": False}

    def run_research(self, claims=None):
        return self.ns["run_live_external_research"](COMMENTARY, CLAIMS if claims is None else claims,
            config=self.config, llm=self.llm, search=self.search, retrieve=self.retrieve)

    def test_supported_end_to_end_and_integrity(self):
        result = self.run_research()
        self.assertEqual(result["status"], "COMPLETE")
        selected = self.ns["select_relevant_external_research"](COMMENTARY, CLAIMS, result)
        rendered = self.ns["weave_external_research_into_commentary"](COMMENTARY, selected, result)
        self.assertEqual(len(selected), 2)
        self.assertIn("https://example.org/report", rendered)
        self.assertEqual(self.ns["research_evidence_qa"](rendered, CLAIMS, result, selected), [])
        self.assertTrue(self.ns["research_evidence_qa"](rendered.replace("80%", "90%"), CLAIMS, result, selected))
        self.assertEqual(result["input_claims"], CLAIMS)
        self.assertTrue(any("unchanged health premiums" in q for q in self.queries))
        self.assertTrue(any("hospital panel changes" in q for q in self.queries))
        self.assertFalse(any("C001" in q or "80%" in q for q in self.queries))

    def test_commentary_highlights_at_most_three_distinct_groups(self):
        companies = ["First", "Second", "Third", "Fourth"]
        groups = [{"company": company, "period": "2024-2025", "status": "COMPLETE"}
                  for company in companies]
        findings = [{**group, "strength": "Strong" if group["company"] == "Fourth" else "Moderate",
                     "explanation": "A possible explanation.", "evidence": []} for group in groups]
        findings.append({**findings[-1], "explanation": "A duplicate group finding."})
        rendered = self.ns["weave_external_research_into_commentary"](COMMENTARY, findings, {"groups": groups})
        bullets = [line for line in rendered.splitlines() if line.startswith("- **")]
        self.assertEqual(len(bullets), 3)
        self.assertIn("Fourth", bullets[0])
        self.assertIn("First", bullets[1])
        self.assertIn("Second", bullets[2])
        self.assertNotIn("A duplicate group finding", rendered)
        self.assertTrue(rendered.endswith("## Overall\nInternal conclusion.\n"))

    def test_successful_empty_search_is_valid_no_explanation(self):
        self.mode = "empty"
        result = self.run_research()
        self.assertEqual(result["status"], "COMPLETE")
        selected = self.ns["select_relevant_external_research"](COMMENTARY, CLAIMS, result)
        rendered = self.ns["weave_external_research_into_commentary"](COMMENTARY, selected, result)
        self.assertEqual(selected, [])
        self.assertIn("No reliable external explanation identified", rendered)
        self.assertEqual(self.ns["research_evidence_qa"](rendered, CLAIMS, result, selected), [])

    def test_invalid_evidence_and_technical_failures_block(self):
        for mode in ("bad_quote", "bad_claim", "bad_strength", "rejected", "search_failure", "fetch_failure"):
            with self.subTest(mode=mode):
                self.mode = mode
                result = self.run_research()
                self.assertEqual(result["status"], "FAILED")
                self.assertEqual(result["facts"], [])
                rendered = self.ns["weave_external_research_into_commentary"](COMMENTARY, [], result)
                self.assertNotIn("No reliable external explanation identified", rendered)
                self.assertTrue(self.ns["research_evidence_qa"](rendered, CLAIMS, result, []))

    def test_null_evidence_quote_triggers_repair(self):
        feedback = []

        def llm(system, payload, audit, config):
            response = self.llm(system, payload, audit, config)
            if system.endswith(self.ns["ASSESS_CONTRACT"]):
                if "validation_feedback" in payload:
                    feedback.append(payload["validation_feedback"])
                else:
                    response["findings"][0]["evidence"][0]["quote"] = None
            return response

        result = self.ns["run_live_external_research"](COMMENTARY, CLAIMS,
            config=self.config, llm=llm, search=self.search, retrieve=self.retrieve)
        self.assertEqual(result["status"], "COMPLETE")
        self.assertEqual(len(feedback), 2)
        self.assertTrue(all("quote must be strings" in message for message in feedback))

    def test_search_retries_with_the_fallback_query(self):
        class DDGSException(Exception):
            pass

        result = [{"href": "https://example.org/report"}]
        ddgs = Mock()
        ddgs.return_value.text.side_effect = [DDGSException("No results found"), result]
        attempts = []
        with patch.dict("sys.modules", {"ddgs": SimpleNamespace(DDGS=ddgs),
                                        "ddgs.exceptions": SimpleNamespace(DDGSException=DDGSException)}):
            found = self.ns["search_untrusted_web"]("dated query", fallback_query="broader query", attempts=attempts)
        self.assertEqual(found, result)
        self.assertEqual(attempts, ["dated query", "broader query"])

    def test_rejected_assessment_gets_one_repair_with_reviewer_feedback(self):
        rejected = False
        feedback = []

        def llm(system, payload, audit, config):
            nonlocal rejected
            if system == self.ns["REVIEW_CONTRACT"] and not rejected:
                rejected = True
                return {"approved": False, "issues": ["Insurer exposure is unclear"]}
            if system.endswith(self.ns["ASSESS_CONTRACT"]) and "validation_feedback" in payload:
                feedback.append(payload["validation_feedback"])
            return self.llm(system, payload, audit, config)

        result = self.ns["run_live_external_research"](COMMENTARY, CLAIMS,
            config=self.config, llm=llm, search=self.search, retrieve=self.retrieve)
        self.assertEqual(result["status"], "COMPLETE")
        self.assertEqual(result["live_model_calls"], 7)
        self.assertEqual(len(feedback), 1)
        self.assertIn("Insurer exposure is unclear", feedback[0])

    def test_assessment_timeout_gets_one_retry(self):
        timed_out = False

        def llm(system, payload, audit, config):
            nonlocal timed_out
            if system.endswith(self.ns["ASSESS_CONTRACT"]) and not timed_out:
                timed_out = True
                raise RuntimeError("Research LLM call failed: TimeoutError") from TimeoutError()
            return self.llm(system, payload, audit, config)

        result = self.ns["run_live_external_research"](COMMENTARY, CLAIMS,
            config=self.config, llm=llm, search=self.search, retrieve=self.retrieve)
        self.assertEqual(result["status"], "COMPLETE")
        self.assertEqual(result["live_model_calls"], 6)

    def test_budget_deferral_is_explicit(self):
        self.config["max_groups"] = 1
        other = {**CLAIMS[0], "claim_id": "C002", "company": "Other Insurer"}
        result = self.run_research(CLAIMS + [other])
        self.assertEqual(result["status"], "PARTIAL")
        self.assertEqual(len(result["deferred_movements"]), 1)

    def test_some_retrieval_failures_are_disclosed_nonblocking_gaps(self):
        self.mode = "some_fetch_failures"
        result = self.run_research()
        self.assertEqual(result["status"], "COMPLETE_WITH_GAPS")
        selected = self.ns["select_relevant_external_research"](COMMENTARY, CLAIMS, result)
        rendered = self.ns["weave_external_research_into_commentary"](COMMENTARY, selected, result)
        self.assertIn("Some searches or downloads failed", rendered)
        self.assertEqual(self.ns["research_evidence_qa"](rendered, CLAIMS, result, selected), [])

    def test_no_material_movements(self):
        result = self.run_research([])
        self.assertEqual(result["status"], "NO_MATERIAL_MOVEMENTS")
        self.assertEqual(result["llm_calls"], [])
        self.assertGreaterEqual(result["elapsed_seconds"], 0)

    def test_checkpoint_reuses_completed_group_and_invalidates_changed_model(self):
        self.mode = "empty"
        with tempfile.TemporaryDirectory() as folder:
            self.config["checkpoint_dir"] = folder
            first = self.run_research()
            self.assertEqual(first["status"], "COMPLETE")
            self.assertEqual(first["live_model_calls"], 5)
            second = self.run_research()
            self.assertEqual(second["live_model_calls"], 0)
            self.assertTrue(second["groups"][0]["reused_checkpoint"])
            self.config["model"] = "different-model"
            third = self.run_research()
            self.assertEqual(third["live_model_calls"], 5)

    def test_model_call_budget_blocks_incomplete_research(self):
        self.mode = "empty"
        self.config["max_calls"] = 1
        result = self.run_research()
        self.assertEqual(result["status"], "FAILED")
        self.assertEqual(result["live_model_calls"], 1)
        self.assertIn("budget exhausted", result["errors"][0]["error"])

    def test_resumes_after_one_hypothesis_passes_review(self):
        self.mode = "empty"
        with tempfile.TemporaryDirectory() as folder:
            self.config.update(checkpoint_dir=folder, max_calls=3)
            first = self.run_research()
            self.assertEqual(first["status"], "FAILED")
            self.assertEqual(first["facts"], [])
            self.config["max_calls"] = 2
            second = self.run_research()
            self.assertEqual(second["status"], "COMPLETE")
            self.assertEqual(second["live_model_calls"], 2)
            self.assertEqual(len(second["facts"]), 2)
            self.assertEqual(sum(bool(call.get("reused_checkpoint")) for call in second["llm_calls"]), 3)

    def test_local_default_needs_no_key(self):
        with patch.dict("os.environ", {}, clear=True):
            config = self.ns["research_config"]()
            self.assertEqual(config["model"], "qwen2.5:7b")
            self.assertEqual(config["provider"], "ollama")
            self.assertEqual(config["api_key"], "")

    def test_oversized_prompt_fails_before_network(self):
        with self.assertRaisesRegex(ValueError, "context budget"):
            self.ns["research_llm"]("JSON" * 6000, {}, [], self.config)

    def test_contiguous_excerpt_and_counter_source_coverage(self):
        text = "Introduction " * 500 + "Health repricing premiums " * 100
        excerpt = self.ns["evidence_excerpt"](text, "health repricing premiums", 500)
        self.assertIn(excerpt, text)
        self.assertIn("repricing", excerpt)
        result = self.run_research()
        self.assertEqual(set(result["groups"][0]["assessment_source_ids"]), {"H1", "H2"})
        self.assertEqual(len(result["groups"][0]["hypothesis_reviews"]), 2)

    def test_provider_credentials_are_not_forwarded_to_local_server(self):
        with patch.dict("os.environ", {"RESEARCH_LLM_BASE_URL": "http://localhost:1234/v1",
                                       "OPENAI_API_KEY": "test-secret"}, clear=True):
            self.assertEqual(self.ns["research_config"]()["api_key"], "")

    def test_notebook_syntax_and_evaluator_integration(self):
        for name in ("04_external_research.ipynb", "05_evaluator.ipynb", "06_master_orchestrator.ipynb"):
            notebook = json.loads((ROOT / name).read_text(encoding="utf-8"))
            for cell in notebook["cells"]:
                if cell["cell_type"] == "code":
                    code = "\n".join(line for line in "".join(cell["source"]).splitlines() if not line.startswith("%"))
                    ast.parse(code)
                    if name == "05_evaluator.ipynb":
                        self.ns.update(EVALUATOR_MODEL_CONFIG={"role": "evaluator", "primary_model": "eval"},
                                       WORKER_MODEL_CONFIG={"primary_model": "worker"})
                        exec(code, self.ns)
        self.mode = "empty"
        result = self.run_research()
        rendered = self.ns["weave_external_research_into_commentary"](COMMENTARY, [], result)
        evaluation = self.ns["evaluator"](rendered, CLAIMS, {"external_research": result, "selected_research": []})
        self.assertEqual(evaluation["external_research_review"]["issues"], [])


if __name__ == "__main__":
    unittest.main()
