"""Validate the entire plan before any public search is executed."""
import re


def validate_plan(plan):
    if not isinstance(plan, dict):
        raise ValueError("Plan must be a JSON object")
    if not isinstance(plan.get("drivers"), str) or not plan["drivers"].strip():
        raise ValueError("Plan drivers must be a nonempty string")
    hypotheses = plan.get("hypotheses")
    if not isinstance(hypotheses, list) or not 2 <= len(hypotheses) <= 3:
        raise ValueError("Plan requires 2–3 distinct hypotheses")
    ids = set()
    for hypothesis in hypotheses:
        if not isinstance(hypothesis, dict):
            raise ValueError("Each hypothesis must be an object")
        for field in ("id", "explanation"):
            if not isinstance(hypothesis.get(field), str) or not hypothesis[field].strip():
                raise ValueError("Hypothesis " + field + " must be a nonempty string")
        if hypothesis["id"] in ids:
            raise ValueError("Hypothesis IDs must be distinct")
        ids.add(hypothesis["id"])
        for field in ("topic", "counter_topic", "hospital_topic"):
            topic = hypothesis.get(field)
            if field == "hospital_topic" and topic is None:
                continue
            if not isinstance(topic, str) or not topic.strip() or len(topic) > 200 or re.search(r"\d", topic):
                raise ValueError(field + " must be a short public topic without internal figures")
    return plan
