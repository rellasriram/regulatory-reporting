"""Run the semantic change evaluation against the bundled historical PDFs."""
import argparse
from collections import Counter
import json
from pathlib import Path

from y9c_review.documents import compare, import_historical
from y9c_review.paths import DATA
from y9c_review.semantic_change import classify_changes, evidence_pair, lexical_baseline


def evaluate(model=None):
    study = json.loads((DATA/'semantic_change_evaluation.json').read_text())
    loaded = import_historical()
    documents = {doc['version']: doc['id'] for doc in loaded['documents'] if doc['kind'] == 'instructions'}
    before, after = (documents[study[side]] for side in ('before', 'after'))
    by_key = {row['key']:row for row in compare(before,after)['changes']}
    selected = [by_key[case['key']] for case in study['cases']]
    predictions = classify_changes(selected, model=model)
    cases = []
    for case in study['cases']:
        key = case['key']
        change = by_key[key]
        pair = evidence_pair(change['before']['text'],change['after']['text'])
        baseline = lexical_baseline(pair) if change['alignment'] == 'matched_item' else 'review'
        cases.append({**case,'model':predictions[key]['category'],'baseline':baseline,
                      'margin':predictions[key].get('margin'), 'before_page':change['before']['page'],
                      'after_page':change['after']['page']})
    totals = {}
    for method in ('model','baseline'):
        substantive = {'scope','threshold'}
        totals[method] = {
            'correct': sum(row[method]==row['label'] for row in cases),
            'total': len(cases),
            'substantive_flagged': sum(row[method] in substantive for row in cases if row['label'] in substantive),
            'substantive_total': sum(row['label'] in substantive for row in cases),
            'editorial_flagged': sum(row[method] in substantive for row in cases if row['label']=='wording'),
            'review_abstentions': sum(row[method]=='review' for row in cases if row['label']!='review'),
            'labels': dict(Counter(row[method] for row in cases)),
        }
    return {'protocol':study['protocol'],'summary':totals,'cases':cases}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    report = evaluate()
    rendered = json.dumps(report,indent=2)+'\n'
    if args.output:
        args.output.parent.mkdir(parents=True,exist_ok=True)
        args.output.write_text(rendered,encoding='utf-8')
    print(rendered,end='')


if __name__ == '__main__':
    main()
