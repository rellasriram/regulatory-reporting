# Atlas · FR Y-9C reporting intelligence

One local workspace connects versioned PDF instructions to reporting identifiers, model-proposed calculation rules, source records, and a unified knowledge graph.

## Start

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -e . --no-deps
python scripts/prepare_data.py --models
python -m y9c_review.catalog
python -m y9c_review.documents
ollama pull qwen3:1.7b
ollama serve
# In another terminal:
python -m y9c_review.serve
```

Open http://127.0.0.1:8080. Ollama must have a model installed; this workspace uses `qwen3:1.7b` by default. `ATLAS_CHAT_MODEL` can select another installed model. No cloud AI key is needed. Neo4j is optional; on-screen graph exploration and calculations work without it.

## Connected dashboard

The interface is organized around a reporting data dictionary and a single investigation context:

1. **Change review:** identify MDRMs linked to changed requirements and obtain model explanations using schedule, line-item and parent context. Distinguish evidence associations from semantic candidates, inspect highlighted original PDFs, and trace any listed identifier end to end.
2. **Dictionary & impact:** the selected item and version pair carry into one workspace containing interactive lineage, exact baseline/candidate CASE logic, field definitions, source tables/files, record contributions and evidence. Bottom-up follows requirement to result; top-down reconciles an observed value back to records, predicates and report evidence. The graph is part of this investigation, not a separate page.
3. **Report assistant:** continue the item investigation with exact MDRM/schedule/item context, parent applicability and local MDRM definitions. Explicit questions about another schedule override the current selection. Fast retrieval and local-model synthesis both retain source navigation; sample CASE/data questions use the executed dictionary with separate citations.

Three configured loan-source mappings use the existing Parquet/CSV records. Other discovered MDRMs have explicitly generated staging contracts and synthetic records, persisted under `data/workspace/dictionary/`. Every entry has an executable CASE example; a generated eligibility flag is **not** an inferred regulatory rule. Original evidence links, study-catalog associations and sample dictionary mappings are labeled separately. See [the complete walkthrough](report/WORKSPACE_GUIDE.md).

### Core deep learning model

Live inference uses the frozen `all-MiniLM-L6-v2` transformer and a PyTorch pair-classification head. The model is fit on dictionary-description/item pairs for the 28-item study scope, matching the proposal's limited-label fallback. The head and embeddings are cached against a catalog signature under `data/processed/`; current input passages are encoded and scored at run time. The application does not replay stored notice scores.

This is not a claim of independently validated notice classification or full-report generalization. Relevance scores are not calibrated probabilities. Expand **Model and evaluation details** to compare the selected item's transformer rank, keyword rank and pretrained cosine score. The original evaluation and frozen-vs-adapted experiments remain in `report/REPORT.md`.

## Editable implementation inputs

`data/workspace/config.json` stores the schema, source registry, MDRM mappings, baseline rules and candidate rules. The shipped sample configuration includes BHCKJ454, BHDMJ454 and BHCKPV09. These identifiers and their scope filters are configuration entries, not branches in the calculation engine. Additional mappings can be added without changing Python or JavaScript.

`data/workspace/sources/` contains actual sample Parquet and CSV inputs. Their presence is explicitly labeled as sample data; internal bank lineage is not inferred from public instructions. The backend supports versioned source files with SHA-256 checksums. Model runs and exports retain the exact input hashes, configuration revision, SQL/parameters, model output, and results in `data/workspace/runs/`.

The transformer ranks reporting relevance. SQLite computes illustrative data impact from supplied mappings; the classifier never invents amounts. The local impact model proposes candidate category and source scope from an analyst request and retrieved instructions; the UI executes the validated candidate and exposes its rules and records. A model proposal must use registered source/category identifiers and valid citation IDs. Valid citation IDs do not guarantee that a model's interpretation is correct. An analyst must review scope, effective dates, consolidation and other applicable conditions before accepting a proposed implementation. Arithmetic reconciliation does not certify compliance.

[Workspace guide](report/WORKSPACE_GUIDE.md)

## Neo4j

```bash
docker compose up -d
```

Open http://localhost:7475, connect to `bolt://localhost:7688`. Local credentials are user `neo4j`, password `y9c-review-local` as configured in `docker-compose.yml`.

The backend graph-sync endpoint writes the same unified evidence and dictionary graph into a namespaced `AtlasNode` snapshot, including CASE expressions and generated-contract labels. Its generated relationships are refreshed when rules change; unrelated labels/data are untouched. Historical immutable PDF evidence and saved analysis files remain available locally. The obsolete standalone implementation namespace is migrated away during sync.

The older `python -m y9c_review.graph_load` command is a separate research/evaluation loader that wipes its configured database. It is not used by the workspace sync.

## Validation and boundaries

```bash
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -v
node --check src/y9c_review/web/project-ui.js
```

Extraction is structural PyMuPDF parsing, not perfect document understanding. OCR is required for scanned PDFs. Wrapped headings, tables, boundaries and historical MDRM mappings require verification. Comparison aligns schedule/part/item identities; renumbered or low-overlap items are flagged for review. Main evidence and original PDFs are in `data/documents/`; back up that directory and `data/workspace/`.

This is a localhost research application with an enterprise-style interface. Authentication, access control and production hosting are not configured. The original curated MiniLM ranking evaluation is documented in `report/REPORT.md`; it is separate from live implementation analysis.

## BHDM1766 investigation

Impact contains a five-step investigation for HC-C item 4: instruction evidence, reporting identifier, margin-facility classification and CASE predicate, affected accounts, and financial reconciliation. Start from either the instruction change or the financial movement. The working inputs and versioned mapping are in `data/workspace/investigations/commercial_lending/`. Recalculate reads the source CSV files and executes SQLite rules. Reporting classification and capital attribution have separate reconciliations.

The added margin-loan phrase sits within the C&I exclusion list. The working scenario remedies an assumed classification gap and routes affected balances to securities-purpose lending. It does not establish a new risk weight or a change in total portfolio RWA. Account/risk inputs are synthetic teaching data, not historical bank submissions. Historical mapping and entity applicability require validation.

## Course project scope and evidence

The proposal is `Sriram_Rella_Proposal_2.pdf`. The core experiment compares keyword matching, pretrained cosine retrieval, a frozen transformer plus trained pair head, and last-layer adaptation on a 28-item study. Recorded metrics are in `data/processed/metrics.json`. Definition-query evaluation holds out each query while retaining the candidate catalog; it is not a fully unseen-document benchmark. One notice family and two control documents do not establish generalization to unseen regulatory change families. Broader PDF/dictionary coverage in the UI is separate from the evaluated classifier scope.

The workspace guide reflects the current application. `report/REPORT.md` preserves the earlier experimental report and its contemporaneous application descriptions. Model weights, generated evidence stores, local run history, virtual environments and expanded MDRM CSV files are excluded from Git. Public source PDFs, the compressed MDRM snapshot, input configurations, tests, metrics and application code are included for reproduction.
