"""Report workspace registry and PDF-page comparison for additional report families."""

import hashlib
import json
import re
from datetime import datetime, timezone
from difflib import SequenceMatcher
from itertools import zip_longest

import pymupdf

from y9c_review import documents
from y9c_review.comparison import word_diff, words

FFIEC_DIRECTORY = 'https://www.ffiec.gov/resources/reporting-forms'
REPORTS = {
    'fr-y9c': ('FR Y-9C', 'Consolidated financial statements for holding companies'),
    'ffiec-002': ('FFIEC 002', 'Assets and liabilities of U.S. branches and agencies of foreign banks'),
    'ffiec-002s': ('FFIEC 002S', 'Assets and liabilities of managed non-U.S. branches'),
    'ffiec-009': ('FFIEC 009', 'Country Exposure Report'),
    'ffiec-009a': ('FFIEC 009A', 'Country Exposure Information Report'),
    'ffiec-019': ('FFIEC 019', 'Country exposure of U.S. branches and agencies of foreign banks'),
    'ffiec-030': ('FFIEC 030', 'Foreign Branch Report of Condition'),
    'ffiec-030s': ('FFIEC 030S', 'Abbreviated Foreign Branch Report of Condition'),
    'ffiec-101': ('FFIEC 101', 'Regulatory capital reporting under the advanced capital adequacy framework'),
    'ffiec-102': ('FFIEC 102', 'Market risk regulatory reporting'),
    'ffiec-031': ('FFIEC 031', 'Call Report for banks with domestic and foreign offices'),
    'ffiec-041': ('FFIEC 041', 'Call Report for banks with domestic offices only'),
    'ffiec-051': ('FFIEC 051', 'Call Report for eligible banks with domestic offices only'),
}



def workspace_library():
    with documents.connect() as db:
        active = {'fr-y9c', *(row['report'] for row in db.execute('SELECT report FROM report_workspaces'))}
    files = documents.documents(report=None)
    return [
        {
            'id': report, 'code': code, 'title': title,
            'added': report in active,
            'current_url': (f'{FFIEC_DIRECTORY}/{report.replace("-", "")}'
                            if report.startswith('ffiec-') and report != 'ffiec-009a' else None),
            'historical_url': (f'{FFIEC_DIRECTORY}/{report.replace("-", "")}-historic'
                               if report.startswith('ffiec-') else None),
            'versions': [file for file in files if file.get('report', 'fr-y9c') == report
                         and file['kind'] == 'instructions'],
        }
        for report, (code, title) in REPORTS.items()
    ]


def add_workspace(report):
    if report not in REPORTS:
        raise ValueError('Choose a reporting form from the list.')
    with documents.connect() as db:
        db.execute('INSERT OR IGNORE INTO report_workspaces VALUES (?)', (report,))


def require_workspace(report):
    if report not in REPORTS or report == 'fr-y9c':
        raise ValueError('Choose an added report workspace.')
    with documents.connect() as db:
        if not db.execute('SELECT 1 FROM report_workspaces WHERE report=?', (report,)).fetchone():
            raise ValueError('Add this report to your workspace first.')


def index_instructions(report, raw, filename, month):
    require_workspace(report)
    version = documents.version_for_month(month)
    if not raw.startswith(b'%PDF-'):
        raise ValueError('Upload a valid PDF file.')
    sections = []
    with pymupdf.open(stream=raw, filetype='pdf') as pdf:
        if pdf.needs_pass:
            raise ValueError('Upload an unlocked Instructions PDF.')
        first_pages = (pdf[index].get_text().strip() for index in range(min(3, len(pdf))))
        cover = next((page for page in first_pages if page), '')
        code = REPORTS[report][0].split()[-1]
        code_pattern = r'\bFFIEC\s*' + code[:3] + (r'[\s-]*' + code[3:] if code[3:] else '') + r'\b'
        if report == 'ffiec-041':
            code_pattern = r'\bFFIEC\s*(?:031\s*(?:and|[&/–-])\s*(?:FFIEC\s*)?)?041\b'
        if not re.search(r'\binstructions\b', cover, re.I) or not re.search(code_pattern, cover, re.I):
            raise ValueError(f'Upload the {REPORTS[report][0]} Instructions PDF with its cover page.')
        for number, page in enumerate(pdf, 1):
            content = page.get_text(sort=True).strip()
            if content:
                fingerprint = hashlib.sha256(' '.join(words(content)).encode()).hexdigest()
                sections.append({'page': number, 'text': content, 'fingerprint': fingerprint})
        if not sections:
            raise ValueError('No selectable text found. Upload an OCR-processed Instructions PDF.')
        pages = len(pdf)
    identifier = hashlib.sha256(report.encode() + b'\0' + raw).hexdigest()[:24]
    metadata = {
        'id': identifier, 'report': report, 'kind': 'instructions', 'filename': filename.rsplit('/', 1)[-1],
        'version': version, 'pages': pages, 'section_count': len(sections), 'schedules': [],
        'created_at': datetime.now(timezone.utc).isoformat(), 'method': 'Page-level PDF text extraction',
    }
    with documents.connect() as db:
        stored = db.execute('SELECT metadata FROM documents WHERE id=?', (identifier,)).fetchone()
        if stored is not None:
            return {**json.loads(stored['metadata']), 'duplicate': True}
        (documents.STORE / f'{identifier}.pdf').write_bytes(raw)
        db.execute('INSERT INTO documents VALUES (?,?,?)', (identifier, json.dumps(metadata), json.dumps(sections)))
    return metadata


def compare_instructions(report, baseline, revised):
    require_workspace(report)
    if not baseline or not revised or baseline == revised:
        raise ValueError('Select two different versions.')
    previous, current = documents.get_document(baseline), documents.get_document(revised)
    if any(doc['document'].get('report') != report for doc in (previous, current)):
        raise ValueError('Both instruction versions must belong to this report workspace.')
    old, new = previous['sections'], current['sections']
    # Unchanged pages anchor the comparison across insertions and pagination shifts.
    alignment = SequenceMatcher(None, [p['fingerprint'] for p in old],
                                [p['fingerprint'] for p in new], autojunk=False)
    changes = []
    for operation, i, j, k, l in alignment.get_opcodes():
        if operation == 'equal':
            continue
        for left, right in zip_longest(old[i:j], new[k:l]):
            delta = word_diff((left or {}).get('text', ''), (right or {}).get('text', ''))
            if not delta['wording_changed']:
                continue
            before_page = (left or {}).get('page')
            after_page = (right or {}).get('page')
            changes.append({
                'key': f'{before_page or "—"} → {after_page or "—"}',
                'before': left, 'after': right, 'diff': delta,
                'status': 'Modified' if left and right else 'Added' if right else 'Removed',
                'alignment': 'Page alignment · verify source' if left and right else 'Unpaired page · verify source',
                'removed_excerpt': ' '.join(run['text'] for run in delta['before'] if run['changed'])[:2000],
                'added_excerpt': ' '.join(run['text'] for run in delta['after'] if run['changed'])[:2000],
            })
    return {
        'title': REPORTS[report][0] + ' · ' + previous['document']['version'][:7] + ' → ' + current['document']['version'][:7],
        'baseline': baseline, 'document': revised, 'before': previous['document'], 'after': current['document'],
        'report': report, 'changes': changes, 'items': [],
        'message': 'Page-level comparison. Verify source pages when wording moves or pagination changes.',
    }
