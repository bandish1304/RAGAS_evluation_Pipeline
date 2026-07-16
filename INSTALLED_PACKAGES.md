# Installed Packages (`.venv`)

Snapshot of the project virtual environment as verified on **2026-07-08**.
Interpreter: **Python 3.13.9** at `.venv/Scripts/python.exe`.

## Core (required — declared in `pyproject.toml`)

| Package | Version | Purpose |
|---|---|---|
| `dagster` | 1.13.3 | Orchestrator + asset graph |
| `dagster-webserver` | 1.13.3 | Local UI (`dagster dev`) |
| `pytest` | 9.1.0 | Test runner (`dev` extra) |

The **default `scorer="deterministic"` mode uses only these** — no network, no API
key. This is the CI-safe, zero-friction path.

## RAGAS opt-in (`scorer="ragas"` — `pip install '.[ragas]'`)

| Package | Version | Notes |
|---|---|---|
| `ragas` | 0.4.3 | Real RAGAS metrics (latest release) |
| `datasets` | 5.0.0 | Builds the `Dataset` passed to `ragas.evaluate()` |
| `instructor` | 1.15.4 | ragas dependency (structured LLM output) |
| `openai` | 1.109.1 | LLM judge client |
| `langchain` | 0.3.27 | Pinned to the 0.3.x generation (see below) |
| `langchain-core` | 0.3.79 | " |
| `langchain-community` | 0.3.31 | Ships `chat_models.vertexai` that ragas 0.4.3 imports |
| `langchain-openai` | 0.2.14 | Provides the `.llms.base` layout ragas 0.4.3 expects |
| `langchain-text-splitters` | 0.3.11 | langchain 0.3 dependency |

Other relevant transitive packages: `numpy==2.5.0`, `pydantic==2.13.4`,
`tiktoken==0.13.0`, `pandas==3.0.3`.

## Why the langchain stack is pinned to 0.3.x (important)

`ragas==0.4.3` hard-imports, at module load, in `ragas/llms/base.py`:

```python
from langchain_community.chat_models.vertexai import ChatVertexAI
from langchain_openai.llms.base import BaseOpenAI
```

Those module paths were **removed in the langchain 1.x line**. The venv originally
had `langchain 1.3.11` / `langchain-community 0.4.2`, so `import ragas` failed with:

```
ModuleNotFoundError: No module named 'langchain_community.chat_models.vertexai'
```

Fix applied: realign the langchain stack down to the **0.3.x generation**, which
still exposes those modules *and* accepts `numpy>=2` (so it installs on Python 3.13
from wheels — the older 0.2.x line pins `numpy<2`, which has no 3.13 wheel and
fails to build without an MSVC toolchain).

## Known caveats

- **`import ragas` works; a live `ragas.evaluate()` run has NOT been verified** —
  it needs a real LLM API key, which isn't set here.
- **Dependency-resolver warnings are expected and benign for this project.** Pinning
  langchain to 0.3.x leaves `langgraph`, `langgraph-sdk`, `langchain-classic`
  (which want `langchain-core` 1.x) and `instructor` (which wants `openai` 2.x)
  reporting conflicts. None of those are used by this project — `dagster` and the
  deterministic scorers do not depend on langchain — and all core imports were
  verified working after the change.
- If you need the langchain 1.x stack back for other work, keep RAGAS in a
  **separate virtual environment** rather than fighting the pins here.

## How to reproduce this environment

```bash
python -m venv .venv
.venv\Scripts\Activate.ps1          # Windows PowerShell
pip install -e .                    # core: dagster + webserver
pip install -e '.[dev]'             # + pytest
pip install -e '.[ragas]'           # optional: real RAGAS (needs API key to run)
```

## Verified working on 2026-07-08

- `import dagster` → 1.13.3 ✅
- `engine.score_generation("deterministic", ...)` → returns 0..1 scores ✅
- `import ragas` + `from ragas import evaluate` + `from ragas.metrics import ...` ✅
- `import instructor` ✅ (runtime LLM call untested — needs API key)
