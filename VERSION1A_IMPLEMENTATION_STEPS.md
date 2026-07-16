# Version 1a: Implementation Steps (Mapped to Maintainer Feedback)

## Purpose
Version 1a is a full, working build of the Dagster-native RAG quality evaluation
example. Version 1 (the existing skeleton in `src/ragas_evaluation_pipeline/`)
stays untouched. Version 1a lives in a separate package
(`src/ragas_evaluation_pipeline_v1a/`).

Every step below is traced back to one of the 9 maintainer feedback points so the
PR can answer the feedback item-by-item.

**Scoring engine (key design decision):** the metric layer is pluggable via a
`scorer` flag so the example both runs offline in CI *and* genuinely uses RAGAS:
- `scorer="deterministic"` — default. Pure-Python offline scorers, no API key,
  no network. Satisfies "runs locally without external infrastructure" and keeps
  CI deterministic.
- `scorer="ragas"` — wires real `ragas.evaluate()` + an LLM judge. Satisfies the
  core purpose ("adding RAGAS"). Opt-in, requires an API key.

The asset graph, checks, regression, and metadata are identical for both modes —
only the engine behind the metric assets changes.

---

## 1) Core Philosophy — Orchestration & Evidence (not just "call RAGAS")
**Feedback:** "valuable if the example is framed around orchestration and
evidence, not just calling RAGAS inside a script."

**Steps**
1. Model RAG quality as a graph of Dagster assets with lineage, not one function.
2. Emit evidence (per-example inputs, contexts, answers, scores) as materialization
   metadata at every step, so each run is auditable.
3. Make the release decision (pass/fail) a first-class output, not a print statement.

---

## 2) Dagster-Native Architecture — Asset Pipeline
**Feedback:** "assets for the evaluation dataset, retrieved contexts, generated
answers, metric results, and run summary."

**Steps — build these assets in order:**
1. `evaluation_dataset_asset` — the questions, reference answers, expected citations.
2. `retrieved_contexts_asset` — documents found per question.
3. `generated_answers_asset` — what the (simulated) LLM produced.
4. `retrieval_metric_results_asset` — retrieval-side scores.
5. `generation_metric_results_asset` — generation-side scores.
6. `combined_metric_results_asset` — merged scores + evidence + metadata.
7. `regression_comparison_asset` — current vs previous result.
8. `run_summary_asset` — final summary + release decision.

Wire everything in `Definitions`.

**Not in 1a:** real retrieval (embeddings/vector store) and real generation (a
live LLM) — `retrieved_contexts_asset` and `generated_answers_asset` use offline
stand-ins. The asset *shapes* are real; the engines behind them are deferred to
Version 2. Synthetic test-set generation (RAGAS testset generator) is also out of
scope — the dataset is checked in by hand.

---

## 3) Automated Quality Gates — Asset Checks
**Feedback:** "asset checks for thresholds such as faithfulness, answer
relevancy, context recall, and citation coverage."

**Steps**
1. `faithfulness >= 0.80`
2. `answer_relevancy >= 0.75`
3. `context_recall >= 0.75`
4. `citation_coverage >= baseline`
5. One aggregate `release_gate_check` that fails if any required check fails.
6. Surface failing metric details in the check result metadata.

**Not in 1a:** alerting on gate failure (Slack/email) — the gate fails the run
and surfaces details in Dagster, but does not notify externally. Follow-up.

---

## 4) Zero-Friction Setup — Checked-In Local Data
**Feedback:** "a small checked-in dataset so the example runs locally without
external infrastructure."

**Steps**
1. Check in a tiny corpus (a handful of text paragraphs) and 3 questions.
2. No live DB, no Pinecone, no API key required to run in the **default**
   (`scorer="deterministic"`) mode.
3. Implement the metric layer behind a `scorer` flag:
   - `deterministic` (default) — pure-Python offline scorers honoring the same
     0..1 metric contract; CI-safe and reproducible.
   - `ragas` (opt-in) — real `ragas.evaluate()` + LLM judge; requires an API key.
4. Document clearly which mode produced any numbers shown in the README.

**Why both:** the default mode keeps the example zero-friction and CI-deterministic
(maintainer requirement); the `ragas` mode makes the example genuinely *use* RAGAS
(the core purpose of the contribution). Same asset graph for both.

---

## 5) Categorizing Failure Points — Retrieval vs Generation Separation
**Feedback:** "a clear separation between retrieval metrics and generation
metrics, because they fail for different reasons."

**Steps**
1. Retrieval metrics in their own asset: context precision, context recall,
   citation coverage (low here = search/indexing problem).
2. Generation metrics in their own asset: faithfulness, answer relevancy
   (low here = LLM hallucination / off-topic).
3. Merge into `combined_metric_results_asset` for downstream checks/reporting.

**Not in 1a:** the *full* RAGAS metric catalog. 1a wires ~5 core metrics through
both scorer modes. RAGAS also offers answer correctness, answer/semantic
similarity, context entity recall, noise sensitivity, factual correctness, aspect
critic, etc. — these can be added incrementally now that the `ragas` engine path
exists (Point 4); kept minimal in 1a for a focused first PR.

**Design addenda (two honesty safeguards, folded into Steps 6-7):**
1. *Reference-based correctness metric.* Retrieval metrics are id-set math and
   `faithfulness` only checks grounding in the retrieved text, so an answer that
   quotes the *wrong sentence from the right document* can still score well. We add
   an `answer_correctness` generation metric (generated answer vs the gold
   `reference_answer`) to catch that "right doc, wrong fact" case even in
   deterministic mode.
2. *Per-metric engine provenance.* In `scorer="ragas"` mode only the generation
   metrics use real RAGAS — retrieval stays deterministic id-math. A single run-level
   `scorer=ragas` tag would over-promise, so each metric carries its own `engine`
   tag (`ragas` vs `deterministic`) in the asset metadata, and the README states
   that ragas mode swaps the generation engine only.

---

## 6) Tracking Progress — Regression Comparison
**Feedback:** "a regression comparison against the previous materialized
evaluation result."

**Steps**
1. Load the previous result (Version 1a: checked-in baseline file; swap-in point
   for querying the Dagster instance in production).
2. Compute per-metric deltas (new vs previous).
3. `regression_tolerance_check` fails if any required metric drops beyond tolerance.
4. Record baseline run id + delta summary in `run_summary_asset`.

**Not in 1a:** partitioned / time-series lineage. Regression is a single
baseline-file comparison, not a full partitioned history with trend dashboards
across many runs. Follow-up: partitioned assets keyed by dataset/index version.

---

## 7) Rich Metadata Tracking — Lineage Tags
**Feedback:** "tags/metadata for model name, embedding model, index version,
prompt version, and corpus hash."

**Steps — attach to metric/summary assets:**
1. `model_name`
2. `embedding_model`
3. `index_version`
4. `prompt_version`
5. `corpus_hash` (computed from the corpus content)
6. `dataset_id`
7. `dataset_semver`
8. `evaluation_timestamp`

Provide these via a `RuntimeMetadataResource` so they are configurable and audited.

**Not in 1a:** cost / latency / token-usage tracking. In `deterministic` mode there
is nothing to meter; in `ragas` mode these can be captured from the LLM judge
calls. Kept out of the first PR to stay focused — natural follow-up on the `ragas`
path (Point 4).

---

## 8) Production Automation — Schedule & Sensor
**Feedback:** "a schedule or sensor showing how the same evaluation can run after
index refreshes."

**Steps**
1. Add a `schedule` for periodic evaluation (e.g. daily).
2. Add an `index_refresh_sensor` that triggers evaluation when the index version
   changes (Version 1a: a checked-in index-version marker file; the sensor
   compares it to its cursor and requests a run on change).
3. Keep it local-friendly so it actually fires in a demo.

---

## 9) The Big Picture — Quality as a Repeatable Pipeline Artifact
**Feedback:** "RAG quality should become a repeatable pipeline artifact with
lineage, thresholds, and release decisions."

**Steps**
1. README explains the lesson: lineage + thresholds + regression-based release
   decisions, not "how to call RAGAS".
2. Document each asset, each check, each metadata field, and the release-gate policy.
3. Clarify the two scorer modes: `deterministic` (default, offline, CI) vs
   `ragas` (real RAGAS + LLM judge), and which mode produced any shown numbers.

---

## 10) PR Packaging & Dagster CI Readiness (Final Step Before Submission)
This step is not in the maintainer's 7 bullets — it is what makes the finished
pipeline actually mergeable into the Dagster `examples/` codebase. Do this last,
after the pipeline is built and verified locally.

**Steps**
1. **Collapse to one clean package.** Drop the `_v1a` suffix and remove the
   placeholder skeleton so the PR contains a single, well-named example package.
2. **Match `examples/` conventions.** Mirror the structure of existing Dagster
   examples: top-level README, `pyproject.toml`/`setup.py`, and any required
   build/metadata files the repo expects.
3. **Pass Dagster's CI locally first.** Run their linter (ruff), type checks, and
   the test suite so the PR is green on submission, not just on your machine.
4. **Pin dependencies sensibly.** `dagster` plus `ragas` (and its LLM client) as
   an optional/extra so the default offline mode installs without heavy deps.
5. **Write the PR description to answer the feedback item-by-item.** Map each of
   musaabhasan's 7 points to where it is implemented, and proactively explain the
   dual-scorer design (offline default for CI + real `ragas` mode) so the
   "does it actually use RAGAS?" question is resolved up front.
6. **Sign the CLA/DCO** required by the Dagster repo before requesting review.

**Note:** acceptance is ultimately the maintainer's decision; this step maximizes
the odds by making the PR clean, green, and self-explanatory.

---

## Acceptance Checklist (Version 1a)
- [ ] 8 assets exist (dataset → contexts → answers → retrieval metrics →
      generation metrics → combined → regression → summary).
- [ ] Threshold checks for faithfulness, answer relevancy, context recall,
      citation coverage.
- [ ] Aggregate release-gate check.
- [ ] Checked-in local data; runs with no external infra in default mode.
- [ ] Pluggable `scorer` flag: `deterministic` (default, CI) + `ragas` (real RAGAS).
- [ ] Retrieval and generation metrics in separate assets.
- [ ] Regression comparison vs previous/baseline result.
- [ ] Metadata: model_name, embedding_model, index_version, prompt_version,
      corpus_hash, dataset_id, dataset_semver.
- [ ] Schedule + working index-refresh sensor.
- [ ] README covers orchestration + evidence + release-decision intent.
- [ ] Version 1 skeleton left unchanged.
- [ ] Packaged to Dagster `examples/` conventions; lint + type + tests green.
- [ ] PR description maps the 7 feedback points + explains the dual-scorer design.
- [ ] CLA/DCO signed.

---

# Detailed Build Walkthrough (Learn-By-Doing Guide)

This section is a hands-on, file-by-file guide. Follow it top to bottom and you
will build the whole pipeline yourself and understand *why* each piece exists.

**Mental model to keep in mind the whole time:**
```
INPUTS            SCORING (RAGAS)        DECISIONS
#1 dataset   →   #4 retrieval metrics →  checks (thresholds)
#2 contexts  →   #5 generation metrics → #7 regression
#3 answers                            →  #8 run summary (pass/fail)
```
Steps #1–#3 prepare inputs. #4–#5 are where RAGAS produces scores. #6–#8 combine,
compare, and decide. Build them in that order so each asset's input already exists.

---

## Step 0 — Environment setup
```bash
# from the project root
python -m venv .venv
.venv\Scripts\activate            # Windows PowerShell:  .venv\Scripts\Activate.ps1
pip install dagster==1.13.3 dagster-webserver==1.13.3
pip install pytest                 # for tests
# OPTIONAL (only for scorer="ragas" mode — needs an API key):
# pip install ragas
```
Why: Dagster is the orchestrator + local UI (`dagster dev`). RAGAS is optional so
the example installs and runs with zero external deps in the default mode.

---

## Step 1 — Package skeleton
Create this folder layout under `src/`:
```
ragas_evaluation_pipeline_v1a/
  __init__.py
  config.py
  data/                     # checked-in inputs (Step 2)
  metrics/
    __init__.py
    scorers.py              # deterministic scorers
    engine.py              # dispatch: deterministic vs ragas
  storage/
    __init__.py
    baseline_store.py
  resources/
    __init__.py
    runtime_metadata_resource.py
  assets/
    __init__.py            # imports all 8 assets
    (one file per asset, or group them)
  checks/
    __init__.py
    threshold_checks.py
    regression_checks.py
  jobs/__init__.py
  schedules/__init__.py
  sensors/__init__.py
  definitions.py            # wires everything together
```
Why: Dagster discovers your code through `definitions.py`. Small modules keep the
example review-friendly (a maintainer requirement).

---

## Step 2 — Checked-in data (Point 4)
Create three files under `data/`.

`data/corpus.json` — the "knowledge base" (a few paragraphs with ids):
```json
[
  {"id": "doc1", "title": "Eiffel Tower", "text": "The Eiffel Tower is located in Paris, France. It was completed in 1889 and stands 330 meters tall."},
  {"id": "doc2", "title": "Great Wall of China", "text": "The Great Wall of China is over 13000 miles long."},
  {"id": "doc3", "title": "Mount Everest", "text": "Mount Everest is the highest mountain at 8849 meters. It lies in the Himalayas on the border of Nepal and China."}
]
```

`data/evaluation_dataset.json` — the questions + gold answers + expected citations:
```json
{
  "dataset_id": "geo-facts-eval",
  "dataset_semver": "1.0.0",
  "examples": [
    {"question_id": "q1", "question": "How tall is the Eiffel Tower?", "reference_answer": "The Eiffel Tower stands 330 meters tall.", "expected_citation_ids": ["doc1"]}
  ]
}
```

`data/baseline_metrics.json` — the "previous result" for regression (Point 6):
```json
{"baseline_run_id": "baseline-2026-06-01", "retrieval": {"context_recall": 1.0, "citation_coverage": 1.0}, "generation": {"faithfulness": 1.0, "answer_relevancy": 1.0}}
```

`data/index_version.txt` — a one-line marker the sensor watches (Point 8):
```
idx-2026-06-01
```
Why: checked-in data = the example runs instantly after `git clone`, no DB/Pinecone.

---

## Step 3 — Central config (`config.py`)
Put every threshold and path in one auditable place:
```python
from pathlib import Path

DATA_DIR = Path(__file__).parent / "data"
CORPUS_PATH = DATA_DIR / "corpus.json"
DATASET_PATH = DATA_DIR / "evaluation_dataset.json"
BASELINE_PATH = DATA_DIR / "baseline_metrics.json"
INDEX_VERSION_PATH = DATA_DIR / "index_version.txt"

TOP_K = 2

FAITHFULNESS_MIN = 0.80
ANSWER_RELEVANCY_MIN = 0.75
CONTEXT_RECALL_MIN = 0.75
REGRESSION_TOLERANCE = 0.05
```
Why: the release-gate policy lives in one file, so reviewers can see/tune it fast.

---

## Step 4 — Scorers (`metrics/scorers.py`) — deterministic engine
These are pure-Python stand-ins that produce a 0..1 score per metric, offline.
Key functions to implement:
- `tokenize(text)` — lowercase content words (drop stopwords)
- `retrieve(question, corpus, k)` — rank docs by word overlap, return top-k
- `context_precision / context_recall / citation_coverage` — set overlap math
- `generate_answer(reference, contexts)` — pick the context sentence best matching
  the reference (simulates a grounded extractive generator)
- `faithfulness_score(answer, contexts)` — fraction of answer words found in context
- `answer_relevancy_score(question, answer)` — fraction of question words in answer

Why: these honor the *same contract* RAGAS uses (a 0..1 score), so the asset graph
does not care which engine produced the number. That's what makes the flag work.

---

## Step 5 — Scorer dispatch (`metrics/engine.py`) — where RAGAS plugs in
```python
from ragas_evaluation_pipeline_v1a.metrics import scorers

def score_generation(mode, question, answer, contexts, reference):
    if mode == "ragas":
        return _ragas_generation(question, answer, contexts, reference)  # real RAGAS
    return {
        "faithfulness": scorers.faithfulness_score(answer, contexts),
        "answer_relevancy": scorers.answer_relevancy_score(question, answer),
    }

def _ragas_generation(question, answer, contexts, reference):
    # OPT-IN: requires `pip install ragas` + an API key.
    from ragas import evaluate
    from ragas.metrics import faithfulness, answer_relevancy
    from datasets import Dataset
    ds = Dataset.from_dict({
        "question": [question], "answer": [answer],
        "contexts": [[c["text"] for c in contexts]], "ground_truth": [reference],
    })
    result = evaluate(ds, metrics=[faithfulness, answer_relevancy])
    return {"faithfulness": float(result["faithfulness"]),
            "answer_relevancy": float(result["answer_relevancy"])}
```
Why: **this is the single place RAGAS "steps in."** Flip `mode` to `"ragas"` and the
exact same pipeline now runs real RAGAS. Everything downstream is unchanged.

---

## Step 6 — Metadata resource (`resources/runtime_metadata_resource.py`) (Point 7)
```python
from dagster import ConfigurableResource

class RuntimeMetadataResource(ConfigurableResource):
    model_name: str = "simulated-extractive-qa"
    embedding_model: str = "keyword-overlap-v0"
    index_version: str = "idx-2026-06-01"
    prompt_version: str = "prompt-v1"
    scorer: str = "deterministic"   # or "ragas"

    def as_tags(self) -> dict:
        return {"model_name": self.model_name, "embedding_model": self.embedding_model,
                "index_version": self.index_version, "prompt_version": self.prompt_version,
                "scorer": self.scorer}
```
Why: lineage. Every run records which model/prompt/index produced the scores, so
when a score changes you know *what* changed. `corpus_hash` is computed in the
dataset asset (from the corpus file contents) and added to metadata there.

---

## Step 7 — The 8 assets (Point 2)
Build them in order. Each takes the previous asset(s) as parameters (Dagster wires
them by matching the parameter name to the upstream asset name).

```python
# assets/pipeline.py
import json, hashlib
from dagster import asset, AssetExecutionContext
from ragas_evaluation_pipeline_v1a.config import CORPUS_PATH, DATASET_PATH, TOP_K
from ragas_evaluation_pipeline_v1a.metrics import scorers, engine
from ragas_evaluation_pipeline_v1a.resources.runtime_metadata_resource import RuntimeMetadataResource

# #1 dataset
@asset
def evaluation_dataset_asset(context: AssetExecutionContext) -> dict:
    data = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    corpus_hash = hashlib.sha256(CORPUS_PATH.read_bytes()).hexdigest()[:12]
    context.add_output_metadata({"dataset_id": data["dataset_id"],
                                 "dataset_semver": data["dataset_semver"],
                                 "corpus_hash": corpus_hash,
                                 "num_examples": len(data["examples"])})
    return data

# #2 retrieved contexts
@asset
def retrieved_contexts_asset(evaluation_dataset_asset: dict) -> list[dict]:
    corpus = json.loads(CORPUS_PATH.read_text(encoding="utf-8"))
    out = []
    for ex in evaluation_dataset_asset["examples"]:
        docs = scorers.retrieve(ex["question"], corpus, TOP_K)
        out.append({"question_id": ex["question_id"],
                    "retrieved_context_ids": [d["id"] for d in docs],
                    "contexts": docs})
    return out

# #3 generated answers
@asset
def generated_answers_asset(evaluation_dataset_asset: dict,
                            retrieved_contexts_asset: list[dict]) -> list[dict]:
    ctx = {r["question_id"]: r for r in retrieved_contexts_asset}
    out = []
    for ex in evaluation_dataset_asset["examples"]:
        r = ctx[ex["question_id"]]
        answer = scorers.generate_answer(ex["reference_answer"], r["contexts"])
        out.append({"question_id": ex["question_id"], "generated_answer": answer,
                    "cited_context_ids": r["retrieved_context_ids"][:1]})
    return out

# #4 retrieval metrics  ← RAGAS-style retrieval scoring starts here
@asset
def retrieval_metric_results_asset(evaluation_dataset_asset, retrieved_contexts_asset,
                                   generated_answers_asset) -> dict:
    ctx = {r["question_id"]: r for r in retrieved_contexts_asset}
    ans = {a["question_id"]: a for a in generated_answers_asset}
    rows = []
    for ex in evaluation_dataset_asset["examples"]:
        qid, exp = ex["question_id"], ex["expected_citation_ids"]
        rows.append({"question_id": qid,
            "context_recall": scorers.context_recall(exp, ctx[qid]["retrieved_context_ids"]),
            "citation_coverage": scorers.citation_coverage(exp, ans[qid]["cited_context_ids"])})
    return {"per_example": rows, "aggregate": _mean(rows, ["context_recall", "citation_coverage"])}

# #5 generation metrics  ← RAGAS steps in (flag-controlled)
@asset
def generation_metric_results_asset(context, evaluation_dataset_asset,
                                    retrieved_contexts_asset, generated_answers_asset,
                                    runtime_metadata: RuntimeMetadataResource) -> dict:
    ctx = {r["question_id"]: r for r in retrieved_contexts_asset}
    ans = {a["question_id"]: a for a in generated_answers_asset}
    rows = []
    for ex in evaluation_dataset_asset["examples"]:
        qid = ex["question_id"]
        scores = engine.score_generation(runtime_metadata.scorer, ex["question"],
                    ans[qid]["generated_answer"], ctx[qid]["contexts"], ex["reference_answer"])
        rows.append({"question_id": qid, **scores})
    return {"per_example": rows, "aggregate": _mean(rows, ["faithfulness", "answer_relevancy"])}

# #6 combined
@asset
def combined_metric_results_asset(context, retrieval_metric_results_asset,
                                  generation_metric_results_asset,
                                  runtime_metadata: RuntimeMetadataResource) -> dict:
    combined = {"retrieval": retrieval_metric_results_asset["aggregate"],
                "generation": generation_metric_results_asset["aggregate"]}
    context.add_output_metadata({**runtime_metadata.as_tags(),
        "retrieval": combined["retrieval"], "generation": combined["generation"]})
    return combined

# #7 regression
@asset
def regression_comparison_asset(combined_metric_results_asset) -> dict:
    from ragas_evaluation_pipeline_v1a.storage.baseline_store import load_baseline, flatten_metrics
    base = flatten_metrics(load_baseline())
    curr = flatten_metrics(combined_metric_results_asset)
    deltas = {m: round(curr[m] - base.get(m, 0.0), 4) for m in curr}
    return {"deltas": deltas, "current": curr, "baseline": base}

# #8 run summary
@asset
def run_summary_asset(context, combined_metric_results_asset, regression_comparison_asset,
                      runtime_metadata: RuntimeMetadataResource) -> dict:
    summary = {"metrics": combined_metric_results_asset,
               "deltas": regression_comparison_asset["deltas"],
               "metadata": runtime_metadata.as_tags()}
    context.add_output_metadata(runtime_metadata.as_tags())
    return summary

def _mean(rows, keys):
    n = len(rows) or 1
    return {k: round(sum(r[k] for r in rows) / n, 4) for k in keys}
```
Why: this IS the "orchestration + evidence" the maintainer asked for — a lineage
graph where each step's output is inspectable in the Dagster UI.

---

## Step 8 — Asset checks (Point 3)
```python
# checks/threshold_checks.py
from dagster import asset_check, AssetCheckResult
from ragas_evaluation_pipeline_v1a.config import FAITHFULNESS_MIN, ANSWER_RELEVANCY_MIN, CONTEXT_RECALL_MIN

@asset_check(asset="combined_metric_results_asset")
def faithfulness_check(combined_metric_results_asset) -> AssetCheckResult:
    v = combined_metric_results_asset["generation"]["faithfulness"]
    return AssetCheckResult(passed=v >= FAITHFULNESS_MIN,
                            metadata={"value": v, "threshold": FAITHFULNESS_MIN})
# ...repeat for answer_relevancy_check, context_recall_check, citation_coverage_check...

@asset_check(asset="combined_metric_results_asset")
def release_gate_check(combined_metric_results_asset) -> AssetCheckResult:
    g = combined_metric_results_asset["generation"]; r = combined_metric_results_asset["retrieval"]
    passed = (g["faithfulness"] >= FAITHFULNESS_MIN and g["answer_relevancy"] >= ANSWER_RELEVANCY_MIN
              and r["context_recall"] >= CONTEXT_RECALL_MIN)
    return AssetCheckResult(passed=passed, metadata={"gate": "release"})
```
```python
# checks/regression_checks.py
from dagster import asset_check, AssetCheckResult
from ragas_evaluation_pipeline_v1a.config import REGRESSION_TOLERANCE

@asset_check(asset="regression_comparison_asset")
def regression_tolerance_check(regression_comparison_asset) -> AssetCheckResult:
    worst = min(regression_comparison_asset["deltas"].values(), default=0.0)
    return AssetCheckResult(passed=worst >= -REGRESSION_TOLERANCE,
                            metadata={"worst_delta": worst, "tolerance": -REGRESSION_TOLERANCE})
```
Why: checks are the automated alarm system — the run goes red if quality drops.
Note: a check receives the asset's value via a parameter named after the asset.

---

## Step 9 — Job, schedule, sensor (Point 8)
```python
# jobs/__init__.py
from dagster import define_asset_job, AssetSelection
evaluation_job = define_asset_job("evaluation_job", selection=AssetSelection.all())

# schedules/__init__.py
from dagster import ScheduleDefinition
from ragas_evaluation_pipeline_v1a.jobs import evaluation_job
evaluation_daily_schedule = ScheduleDefinition(job=evaluation_job, cron_schedule="0 9 * * *")

# sensors/__init__.py  — fires when the index-version marker changes
from dagster import sensor, RunRequest, SkipReason
from ragas_evaluation_pipeline_v1a.jobs import evaluation_job
from ragas_evaluation_pipeline_v1a.config import INDEX_VERSION_PATH

@sensor(job=evaluation_job, minimum_interval_seconds=30)
def index_refresh_sensor(context):
    current = INDEX_VERSION_PATH.read_text(encoding="utf-8").strip()
    if context.cursor == current:
        return SkipReason(f"index version unchanged ({current})")
    context.update_cursor(current)
    return RunRequest(run_key=current)
```
Why: shows the same evaluation re-running automatically after an index refresh —
edit `index_version.txt` and the sensor triggers a run.

---

## Step 10 — Wire it together (`definitions.py`)
```python
from dagster import Definitions, load_assets_from_modules
from ragas_evaluation_pipeline_v1a.assets import pipeline
from ragas_evaluation_pipeline_v1a.checks import threshold_checks, regression_checks
from ragas_evaluation_pipeline_v1a.jobs import evaluation_job
from ragas_evaluation_pipeline_v1a.schedules import evaluation_daily_schedule
from ragas_evaluation_pipeline_v1a.sensors import index_refresh_sensor
from ragas_evaluation_pipeline_v1a.resources.runtime_metadata_resource import RuntimeMetadataResource

defs = Definitions(
    assets=load_assets_from_modules([pipeline]),
    asset_checks=[threshold_checks.faithfulness_check, threshold_checks.release_gate_check,
                  regression_checks.regression_tolerance_check],   # + the rest
    jobs=[evaluation_job],
    schedules=[evaluation_daily_schedule],
    sensors=[index_refresh_sensor],
    resources={"runtime_metadata": RuntimeMetadataResource()},
)
```
Why: `Definitions` is the single entry point Dagster loads.

---

## Step 11 — Run it locally
```bash
dagster dev -m ragas_evaluation_pipeline_v1a.definitions
```
Then in the UI (http://localhost:3000): click **Materialize all**, watch the asset
graph run, open each asset to see the evidence/metadata, and check the asset-checks
tab for pass/fail. To try real RAGAS: set the resource `scorer="ragas"` (needs an
API key) and re-materialize.

---

## Step 12 — Tests (Point 9 / plan step 9)
```python
# tests/test_pipeline.py
from ragas_evaluation_pipeline_v1a.metrics import scorers

def test_recall_and_precision():
    assert scorers.context_recall(["doc1"], ["doc1", "doc2"]) == 1.0
    assert scorers.context_precision(["doc1"], ["doc1", "doc2"]) == 0.5

def test_faithfulness_grounded():
    ctx = [{"text": "The Eiffel Tower stands 330 meters tall."}]
    assert scorers.faithfulness_score("The Eiffel Tower stands 330 meters tall.", ctx) == 1.0
```
Also add: an end-to-end materialization test (`materialize([...])`), a threshold
check pass/fail test, and a sensor-cursor test. Run with `pytest`.

---

## Step 13 — README + PR packaging (Point 9 + Section 10)
Write the README around the *lesson* (lineage + thresholds + release decisions),
document each asset/check/metadata field and the two scorer modes, then follow
Section 10 to collapse to one clean package, pass Dagster's CI, and open the PR.

**You're done** when the Acceptance Checklist above is fully ticked.
