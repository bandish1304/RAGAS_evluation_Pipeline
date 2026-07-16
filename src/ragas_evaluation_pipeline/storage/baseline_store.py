"""Load the baseline metrics used for regression comparison (Point 6).

Version 1a reads a checked-in baseline file (``data/baseline_metrics.json``).
This module is the single swap-in point for later querying the Dagster instance
for the previous materialized result in production.
"""

from __future__ import annotations

import json

from ragas_evaluation_pipeline.config import BASELINE_PATH


def load_baseline() -> dict:
    """Read the checked-in baseline metrics file."""
    return json.loads(BASELINE_PATH.read_text(encoding="utf-8"))


def flatten_metrics(metrics: dict) -> dict:
    """Flatten {"retrieval": {...}, "generation": {...}} into one metric->value map.

    Works for both the baseline file and the combined_metric_results_asset value,
    since they share the same retrieval/generation shape.
    """
    flat: dict = {}
    for group in ("retrieval", "generation"):
        for name, value in metrics.get(group, {}).items():
            if isinstance(value, (int, float)):
                flat[name] = float(value)
    return flat
