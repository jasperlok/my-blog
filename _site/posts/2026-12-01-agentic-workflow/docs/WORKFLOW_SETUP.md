# Running the reviewed workflow

Use Python 3.11 with the project root as the working directory. Python below 3.10
is rejected before notebook definitions are loaded. The successful local offline
run used Python 3.11.9, pandas 3.0.3, NumPy 2.2.6, openpyxl 3.1.5 and matplotlib
3.10.9. All notebook outputs have been cleared and their cell IDs normalised.

Install the full environment in your chosen Python environment:

```powershell
python -m pip install -r environment/requirements.txt
python -m ipykernel install --user --name healthcare-workflow --display-name "Healthcare workflow (Python 3.11)"
```

Select that kernel in Jupyter. Changing a notebook's metadata does not install a
kernel or switch an already-running kernel. The original master was running with
Python 3.9, which is not supported.

For a local data/validation/draft run, requiring no Ollama or internet:

```powershell
python -m workflow.workflow_runner --offline
```

On this machine the interpreter used for verification is:

```powershell
& C:\Users\jaspe\.pyenv\pyenv-win\versions\3.11.9\python.exe -m workflow.workflow_runner --offline
```

For a live run, start Ollama with the existing `qwen2.5:7b` model, install the
search/PDF dependencies, and run `06_master_orchestrator.ipynb` with `OFFLINE=False`
or run `python -m workflow.workflow_runner`. The local health check during this refactor
could not reach Ollama. The tested Python interpreter did not have `ddgs`,
`pypdf`, or the Jupyter packages installed. No live end-to-end research run is
claimed by the offline checks.

`workflow/workflow_runner.py` owns execution and failure handling. Notebook stages 00–05,
including 04a, contain definitions only. They are loaded once into a fresh namespace
per run. To explore a stage interactively, use `from workflow.workflow_runner import
load_workflow` and `ns = load_workflow()`, then call functions through `ns` and
provide their inputs. The batch notebook's `run_batch()` remains available for
manual extraction from the project root.

Every run writes to `output/runs/<run_id>/`. `output/final_status.json` is the
authority for the current attempt: it records `RUNNING` before loading, then
`READY`, `REVIEW_REQUIRED`, or `FAILED`. It includes the run folder, source hashes,
notebook hashes, status of both LLM stages, evaluation, and any error. The root
`final_commentary.md` is a convenience copy; when unapproved it is visibly labelled.
Consumers should use the manifest's `approved_report` and verify its SHA-256.
Offline runs never have an approved report. Previous run directories are retained.

The runner uses an exclusive lock to prevent two kernels publishing simultaneously.
The lock records its process and run IDs. If a process is terminated externally,
inspect those IDs and confirm it has stopped before removing a stale lock.

Raw inputs are in `data/raw`; the consolidated workbook is in `data/combined`.
The runner compares hashes of the raw files, extraction code and consolidated
workbook. It rebuilds only when these change. Extraction failure does not replace
the consolidated file. The adjacent `.sources.json` records the verified inputs.
There is no silent locked-file fallback. Every metric retains its original A5
sheet/cell and consolidated cell. Financial source units remain explicitly assumed
SGD until independently confirmed.

Analysis and charts run once. The worker and final evaluator are deterministic
Python stages, not separate LLMs. Actual LLM calls are recorded by the utilisation
and external-research stages. Numerical QA recomputes claims and compares the
report with the exact rendering of validated figures and approved additions;
altered numbers, names or directions block readiness. LLM semantic review remains
fallible and is not an independent human review.

Run the regression suite:

```powershell
python -m unittest discover -s tests -v
```

The CSV fixtures preserve the insurer numbers reconciled during the review. Tests
cover missing data, duplicate rows, invalid denominators, corrupted commentary,
research coverage, cache reuse, budgets, model outages, publication status and
single execution of the main stages. Mocked live tests do not verify the quality
of real model output or current web evidence.

## Folder guide

Run commands from the project root (the folder containing the numbered notebooks).

- `0*.ipynb`: workflow stages, master entry point, and batch extraction notebook.
- `workflow/`: Python runner, shared utilities, and research checkpoint helpers.
- `data/raw/`: original insurer workbooks.
- `data/combined/`: consolidated workbook and its source manifest.
- `data/context/`: supporting healthcare and population workbooks.
- `prompts/`: runtime and reference prompts.
- `environment/`: pip dependency lists.
- `docs/`: setup guides and historical code reviews.
- `tests/`: regression tests and numerical fixtures.
- `output/`: run artifacts, research checkpoints, and current report status.

Start with `06_master_orchestrator.ipynb`, or use
`python -m workflow.workflow_runner --offline` for a local draft run.
Historical output records retain the paths recorded when they were produced.
The next workflow run rebuilds the consolidated workbook if its source paths or
extractor hash have changed.
