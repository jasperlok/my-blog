# Separate research comparison

This optional experiment makes live searches and model calls. It is never invoked
by normal reporting. From the project root, in the configured Python environment:

```powershell
python -m workflow.research_evaluation --input output/runs/3b36e89211b048888885d0737905e33a/external_research_output.json --output output/research_comparison_01
```

The output directory must be new. Both arms use identical internal inputs, model,
retrieval settings, evidence review and budget limits. Checkpoint reuse is disabled.
The fixed arm uses two predefined hypotheses with supporting and contrary searches;
the adaptive arm uses the model planner. A planning slot is reserved for the fixed
arm but no planning model call is made. Budgets apply separately to each arm, so
this experiment can take approximately two research runs.

`comparison.json` records elapsed time, actual model calls, supported comparisons,
insufficient evidence, failures and deferrals. Model approval is not human
verification. Have a reviewer inspect both traces and original sources, preferably
without knowing which arm produced them. Fill the initially null human-verified
findings, unsupported claims and reviewer minutes fields; missing scores are not
zero. Source-unit confirmation remains a separate check.

Live search results vary with time and adaptive searches can differ in number.
Repeat with `--adaptive-first`, or use matched archived retrieval fixtures, before
claiming a quality or runtime advantage. This is a practical comparison, not a
causal estimate of the planner's contribution.

Normal live runs now write `research_investigation_trace.md` without extra model
calls. `docs/SAVED_RESEARCH_TRACE.md` illustrates the historical article run;
older records do not contain every intermediate assessment attempt. This trace
does not represent a new successful investigation or refresh the saved report.
