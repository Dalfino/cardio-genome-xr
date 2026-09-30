# CardioGenome XR — Makefile
.DEFAULT_GOAL := help
PYTHON ?= python3
PIP := $(PYTHON) -m pip
OFFLINE_ENV := CGX_OFFLINE=1

.PHONY: help install install-dev test lint eval-golden features fetch-mane download-uniprot download-clinvar download-afdb export-seq esm-plan up-panel up-ingest up-esm up-structure up-splice up-freq clean

help: ## Show targets
        @grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}{printf "  \033[36m%-20s\033[0m %s\n",$$1,$$2}'

install: ## Install core package + service requirements
        $(PIP) install -e packages/cgen-core
        $(PIP) install -r services/gene-panel/requirements.txt -r services/variant-ingest/requirements.txt \
          -r services/esm-scorer/requirements.txt -r services/structure-mapper/requirements.txt \
          -r services/splice-scorer/requirements.txt -r services/frequency-annotator/requirements.txt

install-dev: install ## + dev tooling
        $(PIP) install -r requirements-dev.txt

test: ## Run full offline-safe test suite
        $(OFFLINE_ENV) $(PYTHON) -m pytest -q

lint: ## Ruff lint + format check
        $(PYTHON) -m ruff check .
        $(PYTHON) -m ruff format --check .

eval-golden: ## Run the golden-set eval gate (offline parse+normalize)
        $(OFFLINE_ENV) $(PYTHON) scripts/run_eval.py --suite golden_ingest

features: ## Build the golden feature table (Phase A2 gate, offline-safe)
        $(OFFLINE_ENV) $(PYTHON) scripts/build_feature_table.py

export-seq: ## Export panel protein sequences (FASTA for the Kaggle ESM pass)
        $(PYTHON) scripts/export_sequences.py

esm-plan: ## Dry-run the Kaggle ESM-2 pass (budget plan, no GPU needed)
        $(PYTHON) scripts/kaggle/esm2_pass.py --fasta eval/exports/panel_sequences.fasta --golden eval/reports/golden_features.json --dry-run

fetch-mane: ## Resolve MANE Select transcripts for the panel (Ensembl REST)
        $(PYTHON) scripts/fetch_mane_transcripts.py --panel data/gene_panel/panel_v1.json --out data/gene_panel/panel_enrichment.json

download-uniprot: ## Fetch UniProt accessions + summaries for panel genes
        $(PYTHON) scripts/download_uniprot.py --out data/uniprot/uniprot_panel.json

download-clinvar: ## Download + filter ClinVar variant_summary to panel genes
        $(PYTHON) scripts/download_clinvar.py --out data/clinvar

download-afdb: ## Fetch AlphaFold DB predictions for panel proteins
        $(PYTHON) scripts/download_afdb.py --af-dir data/afdb --min-plddt 50

fetch-gnomad-golden: ## Fetch gnomAD v4.1 exome AFs for the golden set (GCS, pure-Python tabix)
	python scripts/fetch_gnomad_frequencies.py

evidence: ## Build the golden evidence table (Phase A3 partial gate)
	python scripts/build_evidence_table.py

manifest: ## Rebuild data/manifest.json (sha256 of every data file)
        $(PYTHON) scripts/build_manifest.py

up-panel: ## Run gene-panel service locally (8202)
        $(PYTHON) -m uvicorn gene_panel.main:app --port 8202 --app-dir services/gene-panel

up-ingest: ## Run variant-ingest service locally (8201)
        $(PYTHON) -m uvicorn variant_ingest.main:app --port 8201 --app-dir services/variant-ingest

up-esm: ## Run esm-scorer service locally (8203)
        $(PYTHON) -m uvicorn esm_scorer.main:app --port 8203 --app-dir services/esm-scorer

up-structure: ## Run structure-mapper service locally (8204)
        $(PYTHON) -m uvicorn structure_mapper.main:app --port 8204 --app-dir services/structure-mapper

up-splice: ## Run splice-scorer service locally (8205)
        $(PYTHON) -m uvicorn splice_scorer.main:app --port 8205 --app-dir services/splice-scorer

up-freq: ## Run frequency-annotator service locally (8206)
        $(PYTHON) -m uvicorn frequency_annotator.main:app --port 8206 --app-dir services/frequency-annotator

clean: ## Remove caches and logs
        rm -rf .pytest_cache .ruff_cache logs/*.jsonl
