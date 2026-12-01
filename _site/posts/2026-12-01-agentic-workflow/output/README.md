# Output layout

Read `final_status.json` first. It identifies the current run, its validation and
research status, and its approved report or unapproved draft. `final_commentary.md`
is a convenience copy and is explicitly labelled when not approved.

- `runs/<run_id>/`: all artifacts belonging to one attempt; `manifest.json` is
  the run's status and provenance record.
- `research_checkpoints/`: completed external-research groups, reusable for up to
  24 hours only when inputs, prompts, model settings and research code match.
- `legacy_before_review_fixes/`: preserved historical outputs, including the old
  READY report and edited Qwen commentary. These are not current approvals.
- `code_review_checks.json`: historical reproductions of the pre-fix defects.

The offline run intentionally leaves live interpretation and external research
pending. It validates the source data and produces charts and a draft, but cannot
mark the report READY.
