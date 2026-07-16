"""End-to-end materialization test for the 8-asset graph (Step 12)."""

from dagster import load_assets_from_modules, materialize

from ragas_evaluation_pipeline.assets import pipeline
from ragas_evaluation_pipeline.resources.runtime_metadata_resource import (
    RuntimeMetadataResource,
)

_EXPECTED_ASSETS = {
    "evaluation_dataset_asset",
    "retrieved_contexts_asset",
    "generated_answers_asset",
    "retrieval_metric_results_asset",
    "generation_metric_results_asset",
    "combined_metric_results_asset",
    "regression_comparison_asset",
    "run_summary_asset",
}


def test_full_graph_materializes_in_deterministic_mode():
    assets = load_assets_from_modules([pipeline])
    result = materialize(
        assets, resources={"runtime_metadata": RuntimeMetadataResource()}
    )
    assert result.success

    materialized = {
        ev.asset_key.to_user_string()
        for ev in result.get_asset_materialization_events()
    }
    assert _EXPECTED_ASSETS <= materialized

    combined = result.output_for_node("combined_metric_results_asset")
    assert set(combined) == {"retrieval", "generation"}
    for group in combined.values():
        assert all(0.0 <= v <= 1.0 for v in group.values())


def test_retrieval_and_generation_metrics_are_separated():
    """Point 5: retrieval vs generation live in distinct assets/keys."""
    assets = load_assets_from_modules([pipeline])
    result = materialize(
        assets, resources={"runtime_metadata": RuntimeMetadataResource()}
    )
    ret = result.output_for_node("retrieval_metric_results_asset")["aggregate"]
    gen = result.output_for_node("generation_metric_results_asset")["aggregate"]
    assert "context_recall" in ret and "faithfulness" not in ret
    assert "faithfulness" in gen and "context_recall" not in gen
