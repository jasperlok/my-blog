"""Shared paths, strict JSON, arithmetic and metric presentation."""
from datetime import date, datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import os
import tempfile
import time


def project_root(start=None):
    start = Path(start or __file__).resolve()
    start = start.parent if start.is_file() else start
    for candidate in (start, *start.parents):
        if (candidate / "00_setup.ipynb").is_file():
            return candidate
    raise FileNotFoundError("Cannot locate 00_setup.ipynb; run from the project folder")


def json_safe(value):
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    if hasattr(value, "item"):
        return json_safe(value.item())
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Path):
        return str(value)
    return value


def atomic_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        # Windows sync/indexing processes can briefly lock the destination.
        # Keep the previous file intact until the atomic replacement succeeds.
        for attempt in range(7):
            try:
                os.replace(temporary, path)
                break
            except OSError as exc:
                if getattr(exc, "winerror", None) not in (5, 32, 33) or attempt == 6:
                    raise
                time.sleep(min(0.1 * 2 ** attempt, 1.0))
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def write_json(path, value):
    atomic_text(path, json.dumps(json_safe(value), ensure_ascii=False, indent=2, allow_nan=False))


def fingerprint(value):
    return hashlib.sha256(json.dumps(json_safe(value), sort_keys=True, ensure_ascii=False,
                                    allow_nan=False).encode()).hexdigest()


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def finite(value):
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def normalise_header(value):
    """Excel can represent the same year header as 2025, 2025.0 or '2025 '."""
    if finite(value) and 1900 <= float(value) <= 2100 and float(value).is_integer():
        return str(int(float(value)))
    return str(value).strip()


def safe_divide(numerator, denominator):
    return float("nan") if not finite(numerator) or not finite(denominator) or denominator == 0 else numerator / denominator


def pct_change(current, prior):
    """Signed change relative to the magnitude of the baseline; fraction, not percent."""
    return safe_divide(current - prior, abs(prior)) if finite(current) and finite(prior) else float("nan")


def format_value(value, unit):
    if not finite(value):
        return "n/a"
    if unit == "%":
        return f"{value * 100:.1f}%"
    if unit == "SGD m":
        return f"SGD {value:,.1f}m"
    if unit in ("SGD per claim", "SGD per life"):
        return f"SGD {value * 1_000_000:,.0f}"
    if unit == "count":
        return f"{value:,.0f}"
    if unit == "multiple":
        return f"{value:.2f}x"
    return f"{value:,.2f}"


def format_change(current, prior, unit):
    if not finite(current) or not finite(prior):
        return "n/a"
    delta = current - prior
    if unit == "%":
        return f"{delta * 100:+.1f}pp"
    scale = 1_000_000 if unit in ("SGD per claim", "SGD per life") else 1
    prefix = "SGD " if unit.startswith("SGD") else ""
    suffix = "m" if unit == "SGD m" else ""
    absolute = f"{prefix}{delta * scale:+,.0f}{suffix}"
    if prior <= 0:
        # A signed-base growth rate misrepresents losses/returns to profit.
        return absolute + " (absolute change)"
    return f"{absolute} ({pct_change(current, prior) * 100:+.1f}%)"
