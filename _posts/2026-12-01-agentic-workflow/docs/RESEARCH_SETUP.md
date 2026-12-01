# Local external research

Follow WORKFLOW_SETUP.md to install the environment. Start Ollama with the existing
qwen2.5:7b model before running `python -m workflow.workflow_runner`. The local service was
unreachable during refactor verification. Offline mode never approves a report.

Configuration uses RESEARCH_LLM_PROVIDER (ollama), RESEARCH_LLM_BASE_URL
(http://localhost:11434), RESEARCH_LLM_MODEL (qwen2.5:7b), and optional
RESEARCH_LLM_API_KEY. There is no silent provider fallback. Individual timeouts,
total call budgets and elapsed-time budgets are enforced. See the configuration
in 04_external_research.ipynb for all environment overrides and defaults.

The runtime uses prompts/external_research_local.md; the longer prompts remain
manual reference material. Each insurer/period receives hypotheses, supporting
and contrary searches, assessments and separate review calls. The reviewer uses
the same model; it is not independent human review. Deterministic checks validate
quotations, references, timing and exposure prerequisites. National activity alone
cannot establish insurer causes. RESEARCH_MAX_GROUPS=1 runs a pilot; deferred
groups block full readiness. The default covers all ten study groups.

Distinct URLs within each group are fetched with up to four workers, and evidence
is recorded in search-result order. Model calls remain sequential.
When DDGS fails, the workflow retries once with the same insurer and topic and
without the period in the query. Evidence still has to match the analysis period.
Each assessment gets one retry for a timeout, malformed response, validation
error or review rejection. Retries count toward the existing budgets.

For PDF retrieval, install `environment/requirements-research.txt` in the same Python
environment used by the workflow or notebook kernel. Retrieval logs name a
missing module when Python reports it.

Completed groups, validated plans and reviewed hypotheses are checkpointed in
output/research_checkpoints/ with a 24-hour expiry and checksums. On retry,
the workflow can reuse the plan and skip assessment and review for hypotheses
whose inputs and retrieved evidence still match. Cached calls are identified
separately from live calls. Group approval still requires every hypothesis to
pass review.

Research outputs and audits belong to output/runs/<run_id>/. Read
output/final_status.json for the current attempt and approved report. Historical
outputs are archived under output/legacy_before_review_fixes/.

Run `python -m unittest discover -s tests -v` for regression checks. Mocked model
and search tests verify orchestration and failure handling, not actual model
quality or current source availability.
