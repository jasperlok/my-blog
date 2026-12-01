"""One execution owner for the definition-only notebooks.

Run ``python -m workflow.workflow_runner --offline`` for a verified data/draft run.
Run without --offline to require live LLM and external-research review.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import uuid

from workflow.workflow_utils import atomic_text, fingerprint, project_root, utc_now, write_json

STAGES = ["00_setup.ipynb", "01_data_extraction.ipynb", "02_validation_analysis.ipynb",
          "03_worker_harness.ipynb", "04_external_research.ipynb", "04a_medishield_utilisation.ipynb", "05_evaluator.ipynb"]
BATCH_NOTEBOOK = "00_A5_Individual_Medical_Expense_Batch_Extraction.ipynb"


def execute_definitions(path, namespace):
    notebook = json.loads(Path(path).read_text(encoding="utf-8"))
    for index, cell in enumerate(notebook["cells"]):
        if cell["cell_type"] == "code" and "manual-run" not in cell.get("metadata", {}).get("tags", []):
            code = "".join(cell["source"])
            if any(line.lstrip().startswith("%run") for line in code.splitlines()):
                raise ValueError(f"Nested %run is forbidden: {path}")
            exec(compile(code, f"{path}:cell{index}", "exec"), namespace)


def load_workflow(root=None, output=None):
    root = Path(root or project_root()).resolve()
    namespace = {"WORKING_FOLDER": root, "OUTPUT_FOLDER": Path(output or root / "output"), "__name__": "workflow_notebooks"}
    for name in STAGES:
        execute_definitions(root / name, namespace)
    execute_definitions(root / BATCH_NOTEBOOK, namespace)
    return namespace


def prepare_consolidated(namespace):
    """Rebuild only when raw files, extractor code or consolidated bytes change."""
    root = namespace["WORKING_FOLDER"]
    files = namespace["get_input_files"]()
    if not files:
        raise ValueError("No source insurer workbooks found")
    target = namespace["DATA_FILE"]
    manifest_path = target.with_suffix(".sources.json")
    inputs = {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    code_hash = hashlib.sha256((root / BATCH_NOTEBOOK).read_bytes()).hexdigest()
    signature = fingerprint({"inputs": inputs, "extractor": code_hash})
    if manifest_path.exists() and target.exists():
        saved = json.loads(manifest_path.read_text(encoding="utf-8"))
        if saved.get("signature") == signature and saved.get("consolidated_sha256") == hashlib.sha256(target.read_bytes()).hexdigest():
            return {**saved, "mode": "verified_unchanged_sources"}
    rows, validation = namespace["batch_process"](files)
    write_json(namespace["OUTPUT_FOLDER"] / "raw_validation.json", validation.to_dict("records"))
    if rows.empty or validation.empty or (validation.status != "PASS").any():
        raise ValueError("Raw extraction has failures; consolidated workbook was not replaced")
    temporary = target.with_name(target.stem + ".building.xlsx")
    try:
        namespace["export_results"](rows, validation, temporary)
        os.replace(temporary, target)
    finally:
        if temporary.exists():
            temporary.unlink()
    manifest = {"signature": signature, "sources": inputs, "extractor_sha256": code_hash,
                "consolidated_sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
                "created_at": utc_now(), "mode": "rebuilt_from_raw"}
    write_json(manifest_path, manifest)
    return manifest


def run_workflow(root=None, offline=False, *, loader=None, prepare=None, output_root=None):
    root = Path(root or project_root()).resolve()
    output_root = Path(output_root or root / "output")
    output_root.mkdir(parents=True, exist_ok=True)
    lock = output_root / ".workflow.lock"
    run_id = uuid.uuid4().hex
    run_folder = output_root / "runs" / run_id
    state = {"schema_version": 2, "run_id": run_id, "status": "RUNNING", "stage": "initialise",
             "started_at": utc_now(), "offline": offline, "run_folder": str(run_folder),
             "approved_report": None, "draft_report": None, "errors": [], "stage_log": []}

    # Only the lock owner can publish or clean up shared outputs.
    try:
        descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError as exc:
        state.update(status="FAILED", stage="lock", run_folder=None, completed_at=utc_now())
        state["errors"].append({"stage": "lock", "type": type(exc).__name__,
                                "message": f"Workflow output directory is locked: {lock}"})
        return state
    namespace, draft = None, ""

    def record(stage):
        state["stage"] = stage
        state["stage_log"].append({"stage": stage, "at": utc_now()})
        write_json(run_folder / "manifest.json", state)
        write_json(output_root / "final_status.json", state)

    try:
        state["stage"] = "lock"
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump({"pid": os.getpid(), "run_id": run_id, "started_at": state["started_at"]}, handle)
        # Status is established before checking Python or importing third-party dependencies.
        record("preflight")
        atomic_text(output_root / "final_commentary.md", f"# Run in progress\n\nRun `{run_id}` has no approved report yet. See final_status.json.\n")
        if sys.version_info < (3, 10):
            raise RuntimeError("Use Python 3.10 or newer; Python 3.11 is the tested kernel")
        namespace = (loader or load_workflow)(root, run_folder)
        state["runtime"] = {"python": sys.version, "notebook_sha256": {
            name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in STAGES}}
        record("extract")
        state["source_manifest"] = (prepare or prepare_consolidated)(namespace)
        canonical, mapping = namespace["build_canonical_dataset"]()
        namespace.update(medical_reimbursement_pl=canonical, metric_mapping=mapping)
        source_quality = namespace["validate_dataset"]()
        write_json(run_folder / "data_quality_report.json", source_quality)
        if source_quality["status"] != "PASS":
            raise ValueError("Source validation failed; see data_quality_report.json")
        record("analyse")
        panel = namespace["build_metric_panel"]()
        quality = namespace["validate_dataset"](panel)
        namespace.update(medical_reimbursement_metrics=panel, data_quality_report=quality)
        write_json(run_folder / "data_quality_report.json", quality)
        if quality["status"] != "PASS":
            raise ValueError("Derived metrics failed validation")
        panel.to_csv(run_folder / "medical_reimbursement_metrics.csv", index=False)
        write_json(run_folder / "medical_reimbursement_metrics.json", panel.to_dict("records"))
        external = namespace["load_external_healthcare_context"]()
        medishield = namespace["load_medishield_life_claim_experience"]()
        namespace.update(external_context=external, medishield_context=medishield)
        claims = namespace["build_analytical_claims"]()
        namespace["validate_claims"](claims)
        write_json(run_folder / "analytical_claims.json", claims)
        write_json(run_folder / "context_source_provenance.json", namespace["SOURCE_PROVENANCE"])
        record("render")
        draft = namespace["synthesize_commentary"](claims)
        atomic_text(run_folder / "initial_commentary.md", draft)
        state["charts"] = {k: str(v) for k, v in namespace["create_trend_graphics"]().items()}
        record("utilisation")
        utilisation = namespace["run_utilisation_stage"](draft, medishield, offline=offline)
        draft = utilisation["commentary"]
        state["utilisation_status"] = utilisation["status"]
        atomic_text(run_folder / "commentary_with_utilisation.md", draft)
        evidence = {"utilisation": utilisation}
        if not offline:
            record("external_research")
            research = namespace["run_external_research_stage"](draft, claims)
            draft = research["commentary"]
            state["research_status"] = research["research_status"]
            evidence.update(external_research=research["research_output"], selected_research=research["selected_research"])
        else:
            state["research_status"] = "NOT_RUN_OFFLINE"
        record("evaluate")
        evaluation = namespace["evaluator"](draft, claims, evidence)
        write_json(run_folder / "evaluator_feedback.json", evaluation)
        state["evaluation"] = evaluation
        state["status"] = "READY" if evaluation["decision"] == "READY" and not offline else "REVIEW_REQUIRED"
        state["worker_execution"] = "deterministic"
        state["evaluator_execution"] = "deterministic"
        state["model"] = utilisation.get("model")
    except KeyboardInterrupt as exc:
        state.update(status="CANCELLED", approved_report=None)
        state["errors"].append({"stage": state["stage"], "type": type(exc).__name__,
                                "message": "Workflow interrupted by user"})
        raise
    except Exception as exc:
        state["status"] = "FAILED"
        state["errors"].append({"stage": state["stage"], "type": type(exc).__name__, "message": str(exc)})
    finally:
        try:
            state["completed_at"] = utc_now()
            if state["status"] == "READY":
                report = run_folder / "final_commentary.md"
                atomic_text(report, draft)
                state["approved_report"] = str(report)
                state["report_sha256"] = hashlib.sha256(draft.encode()).hexdigest()
                atomic_text(output_root / "final_commentary.md", draft)
            else:
                report = run_folder / "draft_commentary.md"
                message = "# AI-assisted draft — human review required\n\n"
                atomic_text(report, message + (draft or "No commentary was produced."))
                state["draft_report"] = str(report)
                atomic_text(output_root / "final_commentary.md", message + (draft or "No commentary was produced."))
            write_json(run_folder / "manifest.json", state)
            # This manifest is the final commit marker and the authority for report readiness.
            write_json(output_root / "final_status.json", state)
        except Exception as exc:
            state.update(status="FAILED", stage="publish", approved_report=None)
            state.pop("report_sha256", None)
            state["errors"].append({"stage": "publish", "type": type(exc).__name__, "message": str(exc)})
            try:
                atomic_text(output_root / "final_commentary.md", "# Report publication failed\n")
            except OSError as write_error:
                state["errors"].append({"stage": "publish", "type": type(write_error).__name__,
                                        "message": str(write_error)})
            for destination in (run_folder / "manifest.json", output_root / "final_status.json"):
                try:
                    write_json(destination, state)
                except Exception as write_error:
                    state["errors"].append({"stage": "publish", "type": type(write_error).__name__,
                                            "message": f"Could not record failure in {destination.name}: {write_error}"})
        finally:
            lock.unlink(missing_ok=True)
    return state


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="Extract, validate and render without network/model calls; never marks READY")
    arguments = parser.parse_args()
    result = run_workflow(offline=arguments.offline)
    print(json.dumps({k: result.get(k) for k in ("run_id", "status", "run_folder", "approved_report", "draft_report", "errors")}, indent=2))
    raise SystemExit(1 if result["status"] == "FAILED" else 0)
