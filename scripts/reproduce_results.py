"""Regenerate the core Atlas experiments and write readable result tables."""

import argparse
import csv
from html import escape
from os.path import relpath
from pathlib import Path
import subprocess
from urllib.parse import quote

from evaluate_semantic_changes import evaluate
from y9c_review.paths import ROOT
from y9c_review.pipeline import run, write_result

METHODS = {
    'bm25': 'BM25',
    'cosine': 'MiniLM cosine',
    'learned_head': 'MiniLM learned head',
    'graph_context_cosine': 'MiniLM + validation graph',
    'head_with_explicit_codes': 'Learned head + exact identifiers',
    'head_with_lifecycle_gate': 'Learned head + lifecycle gate',
}
PERTURBATIONS = {'word_wrap_hyphenation': 'Hyphenated line wraps',
                 'repeated_page_header': 'Repeated page header'}
CLASSIFIERS = {'model': 'MiniLM paired-text classifier', 'baseline': 'Lexical rules'}


def label(method):
    return METHODS.get(method, method)


def retrieval_tables(benchmark):
    ranking, robustness = [], []
    for case, detail in benchmark['cases'].items():
        for method, metrics in detail['methods'].items():
            ranking.append((
                case, label(method), metrics['labeled_line_recall_at_10'],
                metrics['mdrms_to_open_for_80_percent_labeled_line_recall'],
                metrics['flags_in_zero_action_case'],
                min((rank for rank in metrics['matched_line_ranks'].values() if rank is not None), default=None),
            ))
        for variant, methods in detail['robustness'].items():
            for method, metrics in methods.items():
                robustness.append((
                    case, PERTURBATIONS.get(variant, variant), label(method),
                    metrics['clean_recall_at_10'], metrics['labeled_line_recall_at_10'],
                    metrics['top_10_retained'],
                ))
    return ranking, robustness


def result_tables(pipeline, semantic):
    ranking, robustness = retrieval_tables(pipeline['benchmark'])
    classification = [
        (CLASSIFIERS[method], row['correct'], row['total'], row['substantive_flagged'],
         row['substantive_total'], row['editorial_flagged'], row['review_abstentions'])
        for method, row in semantic['summary'].items()
    ]
    cases = [(row['key'], row['label'], row['model'], row['baseline'], row['margin'],
              row['before_page'], row['after_page']) for row in semantic['cases']]
    impact = pipeline['impact']
    totals = impact['margin_reclassification']['totals']
    balances = [
        ('Commercial and industrial loans', totals['existing_contribution'], totals['revised_contribution']),
        ('Securities-purpose loans', totals['existing_securities'], totals['revised_securities']),
        ('Portfolio risk-weighted assets', totals['existing_portfolio_rwa'], totals['reviewed_portfolio_rwa']),
    ]
    reconciliation = [(name, before, after, after - before) for name, before, after in balances]
    checks = [
        (row['scenario'], row['inputs']['BHCK2170'], row['BHCK3300'],
         row['assets_minus_liabilities_and_equity'], row['control_status'])
        for row in impact['schedule_hc_balance_sheet']['scenarios']
    ]
    return {
        'ranking': ('Report-wide ranking', ('Case', 'Method', 'Recall at 10', 'Fields for 80% recall',
                    'Flags in zero-action case', 'First labeled line rank'), ranking),
        'robustness': ('PDF extraction robustness', ('Case', 'Perturbation', 'Method', 'Clean recall at 10',
                        'Perturbed recall at 10', 'Original top-ten fields retained'), robustness),
        'classification': ('Historical wording classification', ('Method', 'Exact category correct', 'Cases',
                           'Substantive edits detected', 'Substantive cases', 'Editorial false alerts',
                           'Abstentions on labeled non-review cases'), classification),
        'classification-cases': ('Classification by passage', ('Instruction ID', 'Expected', 'Model',
                                 'Lexical baseline', 'Score margin', 'Baseline PDF page', 'Revised PDF page'), cases),
        'reconciliation': ('Margin-loan reconciliation · USD thousands', ('Measure', 'Baseline', 'Reviewed', 'Change'),
                           reconciliation),
        'balance-sheet-check': ('Schedule HC balance-sheet check · USD thousands',
                                ('Control', 'Total assets', 'Liabilities and equity', 'Difference', 'Status'), checks),
    }


def display_cell(value, column):
    if value is None:
        return '—'
    if isinstance(value, float):
        return f'{value:.1%}' if 'recall at 10' in column.lower() else f'{value:,.4f}'.rstrip('0').rstrip('.')
    return str(value)


def html_table(headers, rows):
    heading = ''.join(f'<th scope="col">{escape(name)}</th>' for name in headers)
    body = ''.join('<tr>' + ''.join(f'<td>{escape(display_cell(value, column))}</td>'
                                  for column, value in zip(headers, row)) + '</tr>' for row in rows)
    return f'<div class="scroll"><table><thead><tr>{heading}</tr></thead><tbody>{body}</tbody></table></div>'


def figure(title, series):
    bars = ''.join(
        f'<li><span>{escape(name)}</span><meter min="0" max="1" value="{value:.6f}" '
        f'aria-label="{escape(name, quote=True)}"></meter><strong>{escape(annotation)}</strong></li>'
        for name, value, annotation in series
    )
    return f'<figure><figcaption>{escape(title)}</figcaption><ul>{bars}</ul></figure>'


def source_link(directory, path, title):
    source = ROOT / path
    try:
        href = quote(Path(relpath(source, directory.resolve())).as_posix())
    except ValueError:
        # A custom output folder can be on another drive on Windows.
        href = source.as_uri()
    return f'<a href="{escape(href, quote=True)}">{escape(title)}</a>'


def write_dashboard(directory, pipeline, semantic, tables):
    benchmark = pipeline['benchmark']
    ndfi = benchmark['cases']['ndfi-2026']['methods']
    classifiers = semantic['summary']
    ndfi_labels = len(ndfi['bm25']['matched_line_ranks'])
    retrieval_chart = figure('NDFI retrieval · labeled lines found in the top 10', (
        (label(method), result['labeled_line_recall_at_10'],
         f"{round(result['labeled_line_recall_at_10'] * ndfi_labels)}/{ndfi_labels}")
        for method, result in ndfi.items()
        if method in ('bm25', 'cosine', 'learned_head', 'graph_context_cosine')
    ))
    classification_chart = figure('Historical edits · exact category accuracy', (
        (CLASSIFIERS[method], row['correct'] / row['total'], f"{row['correct']}/{row['total']}")
        for method, row in classifiers.items()
    ))
    sources = {
        'ranking': ('src/y9c_review/report_benchmark.py', 'Ranking and graph-ablation code'),
        'robustness': ('src/y9c_review/report_benchmark.py', 'PDF perturbation code'),
        'classification': ('scripts/evaluate_semantic_changes.py', 'Classification evaluation code'),
        'classification-cases': ('scripts/evaluate_semantic_changes.py', 'Passage-level evaluation code'),
        'reconciliation': ('src/y9c_review/impact_investigation.py', 'Reconciliation code'),
        'balance-sheet-check': ('src/y9c_review/pipeline.py', 'Balance-sheet check code'),
    }
    generator = source_link(directory, 'scripts/reproduce_results.py', 'Results page generator')
    pipeline_source = source_link(directory, 'src/y9c_review/pipeline.py', 'Pipeline entry point')
    classifier_source = source_link(directory, 'src/y9c_review/semantic_change.py', 'MiniLM classifier')
    sections = ''.join(
        f'<details id="{key}"><summary>{escape(title)}</summary><div class="detail"><a href="{key}.csv">Download CSV</a> · '
        f'{source_link(directory, *sources[key])}{html_table(headers, rows)}</div></details>'
        for key, (title, headers, rows) in tables.items()
    )
    html = f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Atlas · Reproduced results</title>
<style>
body{{font:15px/1.55 system-ui,sans-serif;color:#172643;background:#f1f5fb;margin:0}}
main{{max-width:1100px;margin:auto;padding:30px clamp(12px,4vw,42px)}}
h1{{margin:0;font-size:2rem}} h2{{margin:0;font-size:1.2rem}} a{{color:#245898}}
figure,details{{margin:16px 0;background:white;border:1px solid #d9e4f3;border-radius:8px;padding:16px}}
summary{{font-weight:650;cursor:pointer}} .detail{{padding-top:12px}}
header{{padding:24px 0 8px}} header p{{margin:6px 0;color:#435571}}
.charts{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,320px),1fr));gap:15px}}
figcaption{{font-weight:700}} ul{{list-style:none;padding:0;margin:10px 0 0}}
li{{display:grid;grid-template-columns:minmax(115px,1fr) minmax(70px,1fr) 46px;align-items:center;gap:9px;margin:6px 0}}
meter{{width:100%;accent-color:#3264c1}} meter::-webkit-meter-optimum-value{{background:#3264c1}} meter::-moz-meter-bar{{background:#3264c1}} strong{{text-align:right}}
.scroll{{overflow:auto;margin-top:8px}} table{{border-collapse:collapse;width:100%;font-size:13px}}
th,td{{border-bottom:1px solid #dfe8f6;padding:6px 9px;text-align:left;vertical-align:top}}
th{{background:#edf3fd}}
</style>
<main>
<header>
<h1>Atlas research results</h1>
<p>FR Y-9C · {benchmark['candidate_count']:,} candidate reporting fields</p>
</header>
<section aria-labelledby="overview">
<h2 id="overview">Model performance</h2>
<div class="charts">{retrieval_chart}{classification_chart}</div>
<p>The retrieval chart counts labeled reporting lines found in the first ten results.
The classification chart counts exact categories across ten historical passages.</p>
</section>
<section aria-labelledby="details">
<h2 id="details">Detailed results</h2>
<p>Open a result to inspect the table, download its CSV, or view the code that produced it.
Reconciliation uses synthetic records.</p>
{sections}
</section>
<details><summary>Reproduction code and raw results</summary>
<div class="detail"><p>{generator} · {pipeline_source} · {classifier_source}</p>
<p><a href="latest.json">Pipeline evidence JSON</a> · <a href="semantic-changes.json">Classification predictions JSON</a></p>
<p>MiniLM revision <code>{escape(benchmark['model_revision'])}</code></p></div>
</details></main></html>"""
    (directory / 'index.html').write_text(html, encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--download-model', action='store_true', help='Cache the pinned public MiniLM checkpoint on the first run.')
    parser.add_argument('--output-dir', type=Path, default=ROOT / 'output/pipeline')
    args = parser.parse_args()
    try:
        pipeline = run(args.download_model, semantic_evaluator=evaluate)
        semantic = pipeline.pop('semantic_evaluation')
        tables = result_tables(pipeline, semantic)
        args.output_dir.mkdir(parents=True, exist_ok=True)
        write_result(args.output_dir / 'latest.json', pipeline)
        write_result(args.output_dir / 'semantic-changes.json', semantic)
        for name, (_, headers, rows) in tables.items():
            with (args.output_dir / f'{name}.csv').open('w', encoding='utf-8', newline='') as stream:
                writer = csv.writer(stream)
                writer.writerow(headers)
                writer.writerows(rows)
        write_dashboard(args.output_dir, pipeline, semantic, tables)
    except (OSError, ValueError, ImportError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f'Reproduction failed: {exc}\n')
    print(f'Open {(args.output_dir / "index.html").resolve()}')


if __name__ == '__main__':
    main()
