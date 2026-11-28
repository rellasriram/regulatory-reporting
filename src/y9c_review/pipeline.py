"""Reproduce the FR Y-9C course benchmark and verified sample impact pack."""

import argparse
from collections import Counter
import csv
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
import subprocess
import sys
from tempfile import NamedTemporaryFile
from time import perf_counter

from y9c_review.paths import ROOT, DATA, MDRM_CSV, CHANGES_PATH, LABELS_PATH, CATALOG_PATH

from y9c_review.document_model import MODEL_NAME, MODEL_REVISION
INPUTS = {
    'baseline': ('Instructions_20250401', '2025-04-01', 'instructions'),
    'adjacent': ('Instructions_20260630', '2026-06-30', 'instructions'),
    'selected': ('Instructions_20260930', '2026-09-30', 'instructions'),
    'form': ('Form_20260930', '2026-09-30', 'form'),
}


def load_evidence():
    from y9c_review.documents import ingest

    evidence = {}
    for role, (name, effective_date, kind) in INPUTS.items():
        path = ROOT / 'historical' / f'FR_Y9C_{name}.pdf'
        raw = path.read_bytes()
        record = ingest(raw, path.name, effective_date, kind, 'course pipeline')
        if record['version'] != effective_date or record['kind'] != kind or not record['section_count']:
            raise ValueError(f'Unexpected evidence metadata for {path.name}.')
        evidence[role] = {
            key: record[key] for key in ('id', 'filename', 'version', 'pages', 'section_count', 'schedules')
        }
        evidence[role]['sha256'] = sha256(raw).hexdigest()
    return evidence


def verify_balance_sheet(form):
    """Check the published Schedule HC subtotal against synthetic reported assets."""
    identifiers = ('BHCK2948', 'BHCKG105', 'BHCK2170', 'BHCK3300')
    references = {}
    for code in identifiers:
        section = next((
            section for section in form['sections']
            if section['schedule'] == 'HC' and code in section['explicit_codes']
        ), None)
        if section is None:
            raise ValueError(f'Missing Schedule HC form evidence for {code}.')
        references[code] = {key: section[key] for key in ('page', 'item', 'title')}
    subtotal_caption = references['BHCK3300']['title'].lower()
    if 'sum of items 21 and 28' not in subtotal_caption:
        raise ValueError('The published form subtotal differs from the configured Schedule HC calculation.')

    raw = (DATA / 'demo/balance_sheet.csv').read_bytes()
    scenarios = []
    for row in csv.DictReader(raw.decode('utf-8').splitlines()):
        inputs = {code: int(row[code]) for code in identifiers[:-1]}
        subtotal = inputs['BHCK2948'] + inputs['BHCKG105']
        difference = inputs['BHCK2170'] - subtotal
        if (subtotal, difference) != (int(row['expected_BHCK3300']), int(row['expected_difference'])):
            raise ValueError(f"Schedule HC balance sheet scenario failed: {row['scenario']}.")
        scenarios.append({
            'scenario': row['scenario'], 'inputs': inputs, 'BHCK3300': subtotal,
            'assets_minus_liabilities_and_equity': difference,
            'control_status': 'balanced' if difference == 0 else 'review_required',
        })
    if {row['control_status'] for row in scenarios} != {'balanced', 'review_required'}:
        raise ValueError('Schedule HC fixtures must include a balanced and an out-of-balance scenario.')
    return {
        'units': 'USD thousands', 'source_sha256': sha256(raw).hexdigest(),
        'form_id': form['document']['id'], 'form_references': references,
        'formula': 'BHCK3300 = BHCK2948 + BHCKG105', 'scenarios': scenarios,
    }


def verify_impact(selected, baseline, adjacent):
    from y9c_review import impact_investigation as engine, implementation

    impact = engine.investigate(selected, baseline)
    unchanged = engine.investigate(selected, adjacent)
    expected_path = engine.FOLDER / 'expected_results.csv'
    expected_bytes = expected_path.read_bytes()
    expected = list(csv.DictReader(expected_bytes.decode('utf-8').splitlines()))
    fields = ('existing_contribution', 'revised_contribution', 'existing_securities', 'revised_securities')
    actual = {
        row['loan_id']: tuple(row[field] for field in fields) for row in impact['records']
    }
    oracle = {row['loan_id']: tuple(float(row[field]) for field in fields) for row in expected}
    if len(oracle) != len(expected) or actual != oracle:
        raise ValueError('Commercial-lending account contributions differ from expected_results.csv.')
    if not impact['requirement']['change_detected'] or not all(check['pass'] for check in impact['checks']):
        raise ValueError('The changed margin-loan scenario failed its evidence or reconciliation checks.')
    if unchanged['requirement']['change_detected'] or any(row['reporting_difference'] for row in unchanged['records']):
        raise ValueError('The adjacent instruction versions should produce no record-level movement.')

    config_bytes = (implementation.WORKSPACE / 'config.json').read_bytes()
    config = implementation.validate(json.loads(config_bytes))
    sources = implementation.sources(config)
    results = implementation.execute(config, sources)
    expected_mappings = {'BHCKJ454': (100, 625), 'BHDMJ454': (100, 325), 'BHCKPV09': (100, 125)}
    actual_mappings = {row['code']: (row['baseline'], row['proposed']) for row in results}
    if any(actual_mappings.get(code) != pair for code, pair in expected_mappings.items()):
        raise ValueError('Configured NDFI mappings differ from the shipped sample expectations.')
    return {
        'data_classification': 'synthetic demonstration',
        'margin_reclassification': impact,
        'unchanged_control': {
            'requirement': unchanged['requirement'], 'totals': unchanged['totals'],
            'checks': unchanged['checks'], 'run_id': unchanged['run_id'],
        },
        'expected_results_sha256': sha256(expected_bytes).hexdigest(),
        'ndfi_source_hashes': {source['id']: source['sha256'] for source in sources},
        'ndfi_config_revision': config['revision'],
        'ndfi_config_sha256': sha256(config_bytes).hexdigest(),
        'ndfi_mappings': results,
    }


def run(download_model, *, semantic_evaluator=None):
    from sentence_transformers import SentenceTransformer
    from y9c_review.catalog import load_catalog
    from y9c_review.changes import load_changes
    from y9c_review.documents import compare, get_document
    from y9c_review.mdrm_impact import structural_impacts
    from y9c_review.report_benchmark import evaluate, report_candidates
    from y9c_review.trace_inventory import inventory

    started = perf_counter()
    subprocess.run([sys.executable, str(ROOT / 'scripts/prepare_data.py')], check=True)
    print('Loading pinned report evidence and reconciling sample accounts.', flush=True)
    evidence = load_evidence()
    baseline, adjacent, selected, form_id = (
        evidence[role]['id'] for role in ('baseline', 'adjacent', 'selected', 'form')
    )
    form = get_document(form_id)
    report = inventory(selected, baseline, form_id=form_id)
    comparison = compare(baseline, selected)
    linked = structural_impacts(comparison['changes'], report['items'])
    candidates = report_candidates(form, report)
    if not candidates or not comparison['changes'] or not linked:
        raise ValueError('No report candidates or changed evidence were extracted.')
    impacts = verify_impact(selected, baseline, adjacent)
    impacts['schedule_hc_balance_sheet'] = verify_balance_sheet(form)
    margin_code = impacts['margin_reclassification']['code']
    if not any(row['code'] == margin_code and any(c['key'] == 'HC-C::4' for c in row['changes']) for row in linked):
        raise ValueError(f'No structural link connects the HC-C item 4 change to {margin_code}.')

    print(f'Ranking {len(candidates)} MDRMs with MiniLM on CPU.', flush=True)
    model = SentenceTransformer(
        MODEL_NAME, revision=MODEL_REVISION, device='cpu', local_files_only=not download_model,
    )
    benchmark_start = perf_counter()
    benchmark = evaluate(candidates, load_changes(), load_catalog(), model)
    benchmark['elapsed_seconds'] = round(perf_counter() - benchmark_start, 2)
    benchmark['model_revision'] = MODEL_REVISION
    semantic = semantic_evaluator(model) if semantic_evaluator is not None else None
    margin_mapping = impacts['margin_reclassification']['mapping']
    reclassification_codes = {margin_mapping['code'], margin_mapping['destination_code']}
    by_schedule = Counter(
        schedule for candidate in candidates.values()
        for schedule in {ref['schedule'] for ref in candidate['form_references']}
    )
    return {
        'schema_version': 1,
        'status': 'passed_sample_checks',
        'source_hashes': {
            path.name: sha256(path.read_bytes()).hexdigest()
            for path in (MDRM_CSV, CHANGES_PATH, LABELS_PATH, CATALOG_PATH)
        },
        'runtime': {
            'python': sys.version.split()[0],
            **{package: version(package) for package in ('torch', 'transformers', 'sentence-transformers', 'pymupdf', 'numpy', 'pyarrow')},
            'elapsed_seconds': round(perf_counter() - started, 2),
        },
        'evidence': evidence,
        'coverage': {
            **report['counts'],
            'structurally_linked_mdrms': len(linked),
            'changed_sections': len(comparison['changes']),
            'form_mdrms_by_schedule': dict(sorted(by_schedule.items())),
            'form_item_rows_without_explicit_mdrm': [
                {key: section[key] for key in ('key', 'page', 'title')}
                for section in form['sections'] if section['item'] and not section['explicit_codes']
            ],
            'inventory': [
                {
                    'code': entry['code'],
                    'references': entry['references'],
                    'calculation': 'configured_sample' if entry['mapped'] else
                        'reclassification_sample' if entry['code'] in reclassification_codes else
                        'form_subtotal_sample' if entry['code'] == 'BHCK3300' else 'generated_example',
                }
                for entry in report['items']
            ],
        },
        'structural_review': linked,
        'benchmark': benchmark,
        **({'semantic_evaluation': semantic} if semantic is not None else {}),
        'impact': impacts,
    }


def write_result(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    # Publish only complete runs and preserve the previous artifact on failure.
    with NamedTemporaryFile(mode='w', dir=path.parent, encoding='utf-8', delete=False) as handle:
        temporary = Path(handle.name)
    try:
        with temporary.open('w', encoding='utf-8') as handle:
            json.dump(payload, handle, indent=2, allow_nan=False)
            handle.write('\n')
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'output/pipeline/latest.json')
    parser.add_argument('--download-model', action='store_true', help='Allow the first run to cache the pinned MiniLM model.')
    args = parser.parse_args()
    try:
        result = run(args.download_model)
        write_result(args.output, result)
    except (OSError, ValueError, ImportError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f'Pipeline failed: {exc}\n')
    print(f"Verified sample pipeline across {result['benchmark']['candidate_count']} ranking candidates.")
    print(f'Wrote {args.output.resolve()}')


if __name__ == '__main__':
    main()
