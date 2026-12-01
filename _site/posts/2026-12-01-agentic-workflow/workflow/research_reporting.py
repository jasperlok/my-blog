"""Deterministic research diagnostics; no network or model calls."""
import re


def identified_excerpts(text):
    """Partition the supplied passage without changing its words."""
    passages = re.split(r"(?<=[.!?])\s+(?=[A-Z])", text)
    return {f"E{i}": passage for i, passage in enumerate(passages, 1) if passage.strip()}


def failure_category(error):
    message = error.lower()
    if "budget exhausted" in message:
        return "BUDGET_EXHAUSTED"
    if "timeout" in message:
        return "TIMEOUT"
    if "review rejected" in message:
        return "REVIEW_REJECTED"
    if "quote" in message or "excerpt" in message:
        return "INVALID_QUOTATION"
    if "retrieval" in message or "search failed" in message:
        return "RETRIEVAL_FAILED"
    if any(word in message for word in ("field", "boolean", "json", "finding", "assessment", "rating")):
        return "INVALID_ASSESSMENT"
    return "RESEARCH_ERROR"


def research_outcomes(output):
    rows = []
    for group in output.get("groups", []):
        if group.get("status") in ("COMPLETE", "COMPLETE_WITH_GAPS"):
            supported = any(f.get("review_approved") and f.get("strength") in ("Strong", "Moderate")
                            for f in group.get("findings", []))
            outcome = "EXPLANATION_SUPPORTED" if supported else "INSUFFICIENT_EVIDENCE"
            reason = group.get("conclusion", "Completed research did not establish an explanation.")
        else:
            reason = group.get("error", "Research not completed")
            outcome = failure_category(reason)
        rows.append({"company": group["company"], "period": group["period"],
                     "outcome": outcome, "reason": reason,
                     "retrieval_gaps": bool(group.get("retrieval_incomplete"))})
    rows.extend({"company": g["company"], "period": g["period"], "outcome": "DEFERRED",
                 "reason": "Not investigated within the group budget.", "retrieval_gaps": False}
                for g in output.get("deferred_movements", []))
    return rows


def table_text(value):
    return " ".join(str(value).split()).replace("|", "\\|")


def outcome_table(output):
    lines = ["| Insurer | Period | Research outcome | Reason |",
             "|:--|:--|:--|:--|"]
    for row in research_outcomes(output):
        reason = row["reason"] + (" Some searches or downloads failed." if row["retrieval_gaps"] else "")
        lines.append("| " + " | ".join(table_text(v) for v in
                     (row["company"], row["period"], row["outcome"], reason)) + " |")
    return "\n".join(lines)


def investigation_trace(output):
    lines = ["# Research investigation trace", "Generated from recorded evidence; no additional model calls.",
             outcome_table(output)]
    for group in output.get("groups", []):
        lines.append(f"## {group['company']} ({group['period']})")
        for claim in group.get("claims", []):
            lines.append(f"- Observation: {claim.get('interpretation') or claim.get('metric')}; "
                         f"recorded change {claim.get('calculated_change')} {claim.get('change_unit', '')}.")
        for hypothesis in group.get("plan", {}).get("hypotheses", []):
            hid = hypothesis["id"]
            lines.append(f"### {hid}: {hypothesis.get('explanation', '')}")
            for query in group.get("queries", []):
                if query.get("hypothesis_id") == hid:
                    lines.append(f"- Search ({query.get('kind')}): {query['query']} — {query.get('status', 'unknown')}")
                    for retrieval in query.get("retrievals", []):
                        lines.append(f"  - {retrieval.get('url')}: {retrieval.get('error') or retrieval.get('source_id')}")
            for attempt in group.get("assessment_attempts", []):
                if attempt["hypothesis_id"] == hid:
                    lines.append(f"- Attempt {attempt['attempt']}: {attempt.get('error', 'Accepted')}")
                    assessment = attempt.get("assessment")
                    if isinstance(assessment, dict):
                        for finding in assessment.get("findings", []):
                            if isinstance(finding, dict):
                                lines.append(f"  - Proposed explanation (not necessarily accepted): {finding.get('explanation')}")
                                lines.append(f"  - Reported contrary evidence: {finding.get('contradictory_evidence')}")
            for finding in group.get("findings", []):
                if finding.get("hypothesis_id") == hid:
                    lines.append(f"- Assessment ({finding['strength']}): {finding['explanation']}")
                    lines.append(f"- Contrary evidence: {finding['contradictory_evidence']}")
                    lines.append(f"- Unresolved: {finding['unexplained']}")
            for review in group.get("hypothesis_reviews", []):
                if review.get("hypothesis_id") == hid:
                    lines.append(f"- Review: approved={review.get('approved')}; issues={review.get('issues')}")
        lines.append(f"Disposition: {group.get('status')}. {group.get('error') or group.get('conclusion', '')}")
    return "\n\n".join(lines) + "\n"
