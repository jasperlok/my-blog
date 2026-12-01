"""Optional live baseline comparison; never invoked by the reporting runner."""
import argparse
import json
from pathlib import Path
from workflow.workflow_runner import execute_definitions
from workflow.workflow_utils import write_json, atomic_text
from workflow.research_reporting import investigation_trace, research_outcomes


def fixed_plan():
    return {"drivers": "Fixed topics; infer no missing drivers.", "hypotheses": [
        {"id": "H1", "explanation": "Pricing or portfolio changes",
         "topic": "annual report health insurance pricing portfolio mix",
         "counter_topic": "unchanged health insurance premiums portfolio", "hospital_topic": None},
        {"id": "H2", "explanation": "Claims experience or management changes",
         "topic": "annual report health insurance claims management",
         "counter_topic": "health insurance claims deterioration", "hospital_topic": None}]}


def metrics(result):
    rows = research_outcomes(result)
    return {"status": result["status"], "elapsed_seconds": result["elapsed_seconds"],
            "live_model_calls": result["live_model_calls"],
            "supported_comparisons": sum(r["outcome"] == "EXPLANATION_SUPPORTED" for r in rows),
            "insufficient_evidence_comparisons": sum(r["outcome"] == "INSUFFICIENT_EVIDENCE" for r in rows),
            "failed_comparisons": sum(g["status"] == "FAILED" for g in result["groups"]),
            "deferred_comparisons": len(result["deferred_movements"]),
            "human_verified_findings": None, "human_detected_unsupported_claims": None,
            "reviewer_minutes": None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--adaptive-first", action="store_true")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    saved = json.loads(args.input.read_text(encoding="utf-8"))
    args.output.mkdir(parents=True, exist_ok=False)
    ns = {"WORKING_FOLDER": root, "OUTPUT_FOLDER": args.output}
    execute_definitions(root / "04_external_research.ipynb", ns)
    config = {**ns["research_config"](), "checkpoint_dir": None, "refresh": True}
    summary = {}
    for mode in (("adaptive", "fixed") if args.adaptive_first else ("fixed", "adaptive")):
        avoided = 0
        def model(system, payload, audit, settings):
            nonlocal avoided
            if mode == "fixed" and system.endswith(ns["PLAN_CONTRACT"]):
                avoided += 1
                return fixed_plan()
            return ns["research_llm"](system, payload, audit, settings)
        result = ns["run_live_external_research"](saved["input_commentary"], saved["input_claims"],
                                                    config=config, llm=model)
        result["budgeted_call_slots"] = result["live_model_calls"]
        result["live_model_calls"] -= avoided
        result["experiment_mode"] = mode
        write_json(args.output / f"{mode}.json", result)
        atomic_text(args.output / f"{mode}_trace.md", investigation_trace(result))
        summary[mode] = metrics(result)
        write_json(args.output / "comparison.json", summary)


if __name__ == "__main__":
    main()
