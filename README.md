# RAG quality evaluation with Dagster

This is a small, self-contained example of evaluating a retrieval-augmented
generation (RAG) system as a Dagster pipeline instead of a throwaway script.

The point isn't really "how to call RAGAS". The point is what you do around it:
model the evaluation as a graph of assets so you get lineage, attach the inputs
and scores to each run as evidence, put threshold checks in front of a release
decision, and compare every run against the last one so you notice regressions.
That's the part that tends to be missing when people evaluate RAG with a
one-off notebook.

It runs offline by default (no API key, deterministic so CI is stable), and you
can flip a switch to use real RAGAS with a Groq model when you want to.

## Running it

You'll need Python 3.11+.

    python -m venv .venv
    .venv\Scripts\Activate.ps1        # macOS/Linux: source .venv/bin/activate
    pip install -e .

    dagster dev -m ragas_evaluation_pipeline.definitions

Then go to http://localhost:3000, hit "Materialize all", and look at the Asset
Checks tab to see whether the release gate passed. No key, no external services.

To run the tests:

    pip install -e ".[dev]"
    pytest

## What the pipeline actually does

There are eight assets, wired so each one's inputs already exist by the time it
runs:

    dataset -> contexts -> answers -> retrieval metrics  \
                                    -> generation metrics  -> combined -> regression -> summary

Walking through them:

1. evaluation_dataset_asset loads the questions, the gold answers, and the
   citations we expect. It also hashes the corpus so you can tell later exactly
   which knowledge base a run used.
2. retrieved_contexts_asset picks the top documents for each question. This is a
   simple word-overlap retriever standing in for a real vector store.
3. generated_answers_asset produces an answer grounded in those documents (a
   stand-in for an LLM generator).
4. retrieval_metric_results_asset scores the retrieval side: context precision,
   context recall, citation coverage.
5. generation_metric_results_asset scores the generation side: faithfulness,
   answer relevancy, answer correctness.
6. combined_metric_results_asset merges the two and attaches the run's metadata.
7. regression_comparison_asset diffs the current scores against a checked-in
   baseline.
8. run_summary_asset writes the final summary, the deltas, and a timestamp.

Retrieval and generation metrics are kept in separate assets on purpose. They
fail for different reasons - retrieval problems are usually search or indexing,
generation problems are usually hallucination or drifting off-topic - so keeping
them apart makes it much easier to see where a run went wrong.

## The release gate

Seven asset checks run against the combined and regression assets. The
thresholds all live in one place, config.py, so they're easy to find and tune.

- faithfulness has to be at least 0.80
- answer relevancy at least 0.40 (more on that number below)
- answer correctness at least 0.60
- context recall at least 0.75
- citation coverage can't drop below the baseline
- release_gate_check is the aggregate one - it fails if any of the above fail,
  and it lists exactly which metrics missed
- regression_tolerance_check fails if any metric slipped more than 0.05 versus
  the baseline

About that 0.40 relevancy floor: the offline scorer measures relevancy by how
many of the question's words show up in the answer. An extractive answer often
restates the fact without echoing the question ("Where is Everest?" -> "It lies
in the Himalayas..."), so it scores low even though it's correct. The threshold
is set to what the offline scorer realistically hits. If you switch to real
RAGAS, which uses embeddings, you'd want to raise this back toward 0.75.

## What gets recorded on each run

Every metric and summary run tags itself with enough to reproduce and compare
it: model name, embedding model, index version, prompt version, the active
scorer, the corpus hash, the dataset id and version, and a timestamp.

There's one more field worth pointing out: metric_engines. It records, per
metric, which engine actually produced the number. That matters because in RAGAS
mode not everything is RAGAS (see below), and a single run-level "scorer=ragas"
label would be misleading. So each metric carries its own tag.

## Deterministic vs real RAGAS

Both modes run the exact same asset graph, checks, regression, and metadata. The
only thing that changes is the engine behind the metric assets, which lives in
metrics/engine.py.

The default, deterministic, uses pure-Python scorers. No key, no network, stable
for CI.

The opt-in mode, ragas, calls real ragas.evaluate() with a Groq model as the
judge. One caveat: Groq doesn't serve embeddings, and RAGAS answer relevancy
needs embeddings, so in this mode only faithfulness goes through real RAGAS. The
rest stay deterministic, and the metric_engines metadata says so honestly.

To run it:

    pip install -e ".[ragas]"
    copy .env.example .env

Then edit .env and set:

    RAGAS_SCORER=ragas
    GROQ_API_KEY=your_groq_key

dagster dev picks up .env automatically. The dependency pins for this mode, and
why the langchain stack is held at the 0.3.x line, are written up in
INSTALLED_PACKAGES.md.

One thing to be clear about: every number in this repo, including the baseline,
came from the deterministic scorer. Real RAGAS numbers depend on the judge model
and will be different.

## Automation

There's a daily schedule (evaluation_daily_schedule) that runs the whole thing
at 9am, and a sensor (index_refresh_sensor) that kicks off a run whenever
data/index_version.txt changes. If you edit that file while dagster dev is
running, you'll see the evaluation re-run on its own - that's the "re-evaluate
after the index refreshes" story.

## Layout

    src/ragas_evaluation_pipeline/
      config.py            thresholds, paths, tolerances
      data/                the corpus, dataset, baseline, and index marker
      metrics/             scorers.py (offline) and engine.py (the dispatch)
      storage/             baseline load/flatten - swap point for real history
      resources/           the runtime metadata resource
      assets/              pipeline.py, the eight assets
      checks/              threshold and regression checks
      jobs/ schedules/ sensors/
      definitions.py       what dagster dev loads
    tests/

## A couple of design notes

Two small decisions that are easy to miss but matter:

Answer correctness exists because the other metrics have a blind spot. Retrieval
metrics only check which document ids came back, and faithfulness only checks
that the answer is grounded somewhere in the retrieved text. An answer that
grabs the wrong sentence out of the right document passes both - it's "grounded"
but wrong. Comparing the answer to the gold reference catches that.

The per-metric engine tags exist so the dashboard never overstates things. It's
tempting to label a whole run "RAGAS" once you've turned it on, but that isn't
true here, and being precise about it is cheap.
