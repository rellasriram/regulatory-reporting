# Atlas · Regulatory change review

Atlas uses a frozen MiniLM transformer to rank reporting fields and classify changes to FR Y-9C instructions. It links findings to the original PDFs and lets reviewers explore reporting dependencies in Neo4j.

[Run Atlas and reproduce the results](#reproducible-demo) · [Find the model code](#deep-learning-code) · [Browse the repository](#repository-map)

## Reproducible demo

Run these steps from the repository root after cloning. The results run uses CPU and requires Python 3.12 and internet access on the first run to download the pinned MiniLM checkpoint.

### 1. Install Python dependencies

Check that Python 3.12 is available before creating the virtual environment. On macOS or Linux, run `python3.12 --version`. In Windows PowerShell, run `py -3.12 --version`. The command should print `Python 3.12.x`.

If the command is missing, install Python 3.12 or add an existing Python 3.12 installation to your terminal's `PATH`. Open a new terminal and repeat the version check before continuing. On macOS or Linux, if `python3 --version` already reports Python 3.12, you can use `python3` in the first line below.

On macOS or Linux:

```bash
python3.12 -m venv .venv &&
source .venv/bin/activate &&
python -m pip install -r requirements.txt &&
python -m pip install -e . --no-deps
```

On Windows PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install -e . --no-deps
```

[requirements.txt](requirements.txt) installs PyTorch, Transformers, Sentence Transformers, PyMuPDF, NumPy, PyArrow, Flask, the Neo4j Python driver, and XlsxWriter. The editable install makes the Atlas package available to Python. On Windows, use `.\.venv\Scripts\python.exe` wherever the commands below use `python`.

### 2. Generate the research results

```bash
python scripts/reproduce_results.py --download-model
```

Open `output/pipeline/index.html` in your browser. It includes figures, CSV tables, and links to the code that computes each result. The run regenerates report-wide ranking, the validation-graph ablation, PDF extraction robustness, historical change classification, and reconciliation checks. The same folder contains the raw JSON results and source hashes.

For a quick check, the bundled evaluation scores **1,674 reporting fields**. On the main retrieval case, BM25, text-only MiniLM, and graph-augmented MiniLM find **5, 4, and 5 of 16** labeled lines at rank ten. The paired-edit classifier assigns **7 of 10** exact categories and flags all **4 substantive edits**.

This step prepares the bundled PDFs and model for the app. After the first run, omit `--download-model` to use the cached checkpoint offline. Ollama and Neo4j are unnecessary for this step.

### 3. Run Atlas

```bash
python -m y9c_review.serve
```

Keep this terminal running and open [http://localhost:8080/](http://localhost:8080/) in your browser. Select **FR Y-9C**, compare **April 2025** with **September 2026**, then filter to **HC-C** to inspect changed wording and linked MDRMs. Open an MDRM from Change Review to explore its graph, or use **Export Excel** to download the comparison. See the [workspace walkthrough](report/WORKSPACE_GUIDE.md) for the click-by-click steps.

### Optional services for the full app demo

**Ask Atlas and Graph assistant.** Install and start [Ollama](https://ollama.com/download). If it is not already running, keep `ollama serve` open in a separate terminal. Then download the local Qwen model:

```bash
ollama pull qwen3:1.7b
```

Ask Atlas uses Ollama for generated explanations. The Graph assistant also uses it to interpret less structured questions. Atlas supplies the default model name, and `ATLAS_CHAT_MODEL` can select another installed model.

**Interactive knowledge graph.** Install and start [Docker with Compose](https://docs.docker.com/get-docker/), then run:

```bash
docker compose up -d
```

Open **Knowledge graph → Build graph** in the selected report workspace. Search for an MDRM, expand its connections, or use **Ask the graph** for guided investigations. The Cypher editor supplies the selected document ID as `$snapshot`. In [Neo4j Browser](http://localhost:7475/browser/), connect to `bolt://localhost:7688`. Local credentials are in [docker-compose.yml](docker-compose.yml).

## Methods and scope

- **Field relevance.** A PyTorch head scores pairs of MiniLM embeddings. Documented field links scope the live ranking, and relevance orders evidence review.
- **Change classification.** A second head classifies changes using before-and-after embeddings and defers uncertain edits. The results page compares both approaches with lexical baselines and records their limitations.
- **Evidence and lineage.** Original PDFs support regulatory field links and published checks. The graph identifies configured and generated source lineage separately. Reconciliation uses synthetic positions.
- **Other reports.** Add an FFIEC report to index its Instructions PDFs and run a page-level comparison. The FR Y-9C experiments use the bundled historical versions.

## Deep learning code

| File | What to look for |
| --- | --- |
| [`document_model.py`](src/y9c_review/document_model.py) | Loads the pinned, frozen MiniLM encoder. |
| [`train.py`](src/y9c_review/train.py) | Defines and trains the PyTorch relevance head. Also runs the optional last-layer fine-tuning experiment. |
| [`change_analysis.py`](src/y9c_review/change_analysis.py) | Scores changed instructions against documented reporting fields and breaks down the score. |
| [`semantic_change.py`](src/y9c_review/semantic_change.py) | Encodes paired edits, fits a classification head, and defers uncertain changes. |
| [`report_benchmark.py`](src/y9c_review/report_benchmark.py) | Compares BM25, MiniLM, the trained head, and graph-augmented embeddings, including PDF robustness checks. |

The [result generator](scripts/reproduce_results.py) runs the main evaluations and writes the tables and figures.

## Repository map

| Looking for | Start here |
| --- | --- |
| Run every main evaluation | [`scripts/reproduce_results.py`](scripts/reproduce_results.py) calls the [pipeline](src/y9c_review/pipeline.py) and the [classification evaluator](scripts/evaluate_semantic_changes.py). |
| Understand an evaluation case | [Ranking labels](data/labels.json) and [historical edit labels](data/semantic_change_evaluation.json). The classifier uses separate [synthetic training pairs](data/semantic_change_training.json). |
| Verify data provenance | [Bundled PDF sources](historical/SOURCES.md) and the [public MDRM snapshot](data/public/README.md). |
| Follow a request from the app | [Flask routes](src/y9c_review/serve.py), [Change Review UI](src/y9c_review/web/project-ui.js), and [graph queries](src/y9c_review/knowledge_graph.py). |
| Find automated checks | [`tests/`](tests/). Run with `python -m unittest discover -s tests`. |

The generated results are written to `output/pipeline/`. Pass `--output-dir PATH` to keep a separate run. The [historical 28-line study](report/REPORT.md) can also be rerun with `python -m y9c_review.train --output-dir output/pipeline/curated` after caching MiniLM.
