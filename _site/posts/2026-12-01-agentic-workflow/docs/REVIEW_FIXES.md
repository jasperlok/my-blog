# Review fixes and verification

Implemented the fixes from CODE_REVIEW.md. The original review is historical;
its notebook line references describe the version reviewed before this refactor.
The excluded agentic-workflow R/HTML files were not edited.

| Area | Result |
| --- | --- |
| Source validation | Missing company/year/metric rows, duplicates, nonfinite values and invalid denominators block analysis. |
| Commentary validation | Claims are recomputed; altered figures, insurer names and directions fail numerical QA. |
| Publication | Every attempt has its own folder and manifest; failures invalidate current readiness and label drafts unapproved. |
| Extraction | Correct raw/consolidated paths; input hashes control rebuilding; original sheet/cell lineage is retained. |
| Interpretation | Rankings and directions derive from evidence; frequency, counts and insured lives enter materiality and research context. |
| LLM review | Utilisation requires separate semantic approval tied to its evidence and response; model activity is distinguished from deterministic stages. |
| Efficiency | Definitions load once, data are cached within a run, analysis/charts execute once, and completed research groups can be reused. |
| Retry logic | Ineffective evolution loop removed; research calls and elapsed time are bounded. |
| Formatting | Central unit formatting, absolute changes for nonpositive bases, and strict JSON without NaN. |
| Provenance | Source dates and definitions are extracted; no silent fallback to a different source. |
| Occupancy | Comparisons use a fixed complete hospital panel, explicitly labelled an unweighted average. |
| Environment | Python 3.11 setup and dependencies documented; notebook metadata and execution instructions aligned. |

Verification on 19 September 2026: all 32 regression tests passed. The actual
offline run `c3a8fe7f71304c7f8c1173fbcb58427e` completed without errors; financial
metrics matched the reconciled baseline. The P&L chart was visually inspected.
Tests also exercise mocked successful live orchestration and model failure.

The actual run remains REVIEW_REQUIRED because offline mode skips model and web
research. Ollama was unreachable and the tested interpreter lacked search/PDF
dependencies. No successful live end-to-end run is claimed. See WORKFLOW_SETUP.md
for installation and execution, and output/final_status.json for current status.

Historical outputs and the earlier edited Qwen draft remain in
output/legacy_before_review_fixes/. They are not current approvals. CSV fixtures
in tests/fixtures preserve the reconciled financial data used for regression checks.
