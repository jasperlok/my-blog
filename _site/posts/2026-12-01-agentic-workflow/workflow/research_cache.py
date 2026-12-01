"""Versioned, expiring checkpoints for completed research groups."""
from datetime import datetime, timezone
from pathlib import Path
import json
from workflow.workflow_utils import fingerprint, write_json, utc_now


def checkpoint_key(group, instructions, config, code_digest):
    settings = {k: config.get(k) for k in ("base_url", "model", "provider", "num_ctx", "num_predict",
                "max_results", "max_source_chars", "max_evidence_sources", "excerpt_chars")}
    return fingerprint({"schema": 1, "group": group, "instructions": instructions,
                        "settings": settings, "code": code_digest})


def load_checkpoint(key, config):
    if not config.get("checkpoint_dir") or config.get("refresh"):
        return None
    path = Path(config["checkpoint_dir"]) / (key + ".json")
    if not path.exists():
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(value["saved_at"])).total_seconds()
        if age < 0 or age > config.get("checkpoint_ttl_hours", 24) * 3600:
            return None
        if value["key"] != key or value["checksum"] != fingerprint(value["payload"]):
            return None
        if value["payload"]["record"]["status"] not in ("COMPLETE", "COMPLETE_WITH_GAPS"):
            return None
        return value["payload"]
    except (KeyError, ValueError, TypeError):
        return None


def save_checkpoint(key, payload, config):
    if config.get("checkpoint_dir"):
        write_json(Path(config["checkpoint_dir"]) / (key + ".json"),
                   {"key": key, "saved_at": utc_now(), "checksum": fingerprint(payload), "payload": payload})
