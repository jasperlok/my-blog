# Day surgery and outpatient commentary

04a_medishield_utilisation.ipynb extracts SingStat M870311, calculates annual
changes and study-period growth, prepares evidence and calls the configured
existing LLM. workflow/workflow_runner.py inserts its subsection under MediShield Life.
Follow WORKFLOW_SETUP.md to run the master notebook or CLI. Stage notebooks
contain definitions rather than automatic execution chains.

The default source is data/context/M870311_Hospital Admission.xlsx, an official
saved workbook. Publication/generation dates and definitions are extracted from
the file and recorded with its hash. The explicit live API option requires live
metadata and does not silently fall back to saved values or saved definitions.
Live retrieval was not verified by the offline refactor checks.

Python calculates and renders day-surgery, specialist-outpatient and MediShield
claim-count changes for both annual periods. It generates two qualitative
paragraphs from the observed directions and comparable rates. The review
receives the draft, selected evidence, directions and full source definitions.
A semantic-review call must approve the exact evidence and response. The
evaluator checks the approval and fingerprint before the report can be approved.
The original writer prompt is retained as a historical reference.

Counts, changes, analysis, provenance, commentary and model audits are saved in
output/runs/<run_id>/. Errors fail the current attempt. Offline mode produces a
pending interpretation and never marks the report READY. Consult
output/final_status.json for the current attempt.

Activity counts are not unique patients or insurance claims. Public-sector
activity cannot establish insurer-specific causes. Coverage changes are reported
from provenance; their separate effect is not estimated. The previously edited
Qwen preview and failed repair audits are historical artifacts under
output/legacy_before_review_fixes/.
