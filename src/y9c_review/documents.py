"""Versioned, page-cited PDF extraction. SQLite is the durable evidence graph."""
from __future__ import annotations
from calendar import monthrange
import hashlib
import json
import re
import sqlite3
from datetime import datetime, timezone
from difflib import unified_diff
from pathlib import Path
import pymupdf
import unicodedata
from y9c_review.paths import DATA, ROOT, CATALOG_PATH

STORE = DATA / 'documents'
SCHEDULE = re.compile(r'\bSchedule\s+((?:HC|HI)(?:-[A-Z])?)(?:\b)', re.I)
ITEM = re.compile(r'^\s*(?:Line\s+Items?)\s+(M?\d+(?:(?:\.[a-zA-Z0-9]+)|(?:\([a-zA-Z0-9]+\)))*)[.\s]*(.*)', re.I)
CODE = re.compile(r'\bBH[A-Z0-9]{2}[A-Z0-9]{4}\b')

def connect():
    STORE.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(STORE / 'evidence.sqlite', timeout=60)
    db.row_factory = sqlite3.Row
    db.execute('CREATE TABLE IF NOT EXISTS documents (id TEXT PRIMARY KEY, metadata TEXT, sections TEXT)')
    db.execute('CREATE TABLE IF NOT EXISTS report_workspaces (report TEXT PRIMARY KEY)')
    return db

def catalog():
    return json.loads(CATALOG_PATH.read_text())['lines'] if CATALOG_PATH.exists() else []

def page_text(page):
    """Reconstruct left then right columns, merging separately drawn heading spans."""
    full = page.get_text()
    lines = []
    for block in page.get_text('dict')['blocks']:
        for line in block.get('lines', []):
            x0, y0, x1, y1 = line['bbox']
            if y0 < 90 or y0 > page.rect.height - 58:
                continue
            value = unicodedata.normalize('NFKC', ' '.join(span['text'] for span in line['spans']))
            lines.append((0 if x0 < page.rect.width / 2 else 1, round(y0), x0, re.sub(r'\s+', ' ', value)))
    merged = []
    for col, y, x, value in sorted(lines):
        if merged and merged[-1][0] == col and abs(merged[-1][1] - y) <= 2:
            merged[-1][2] += ' ' + value
        else:
            merged.append([col, y, value])
    return full, '\n'.join(line[2] for line in merged)


def form_column_codes(page):
    """Associate printed four-character mnemonics with their column's latest prefix.

    Column headers may change midway down a page (e.g. Memoranda). Use both
    coordinates rather than combining every prefix with every suffix.
    """
    words=page.get_text('words')
    headers=[w for w in words if re.fullmatch(r'BH[A-Z0-9]{2}',w[4]) and w[0]>page.rect.width*.3]
    result=[]
    for word in words:
        if not re.fullmatch(r'[A-Z0-9]{4}',word[4]) or re.fullmatch(r'BH[A-Z0-9]{2}',word[4]):continue
        candidates=[h for h in headers if h[1]<word[1] and abs(h[0]-word[0])<=18]
        if not candidates:continue
        header=max(candidates,key=lambda h:(h[1],-abs(h[0]-word[0])))
        result.append((word[1],header[4]+word[4]))
    return result


def form_sections(reader):
    sections, schedule, part = [], 'General', ''
    for number, page in enumerate(reader, 1):
        full = page.get_text()
        # Forms put the real schedule title above any cross-references in table rows.
        heading = SCHEDULE.search(page.get_text(clip=pymupdf.Rect(0, 0, page.rect.width, 145)))
        if heading:
            detected = heading.group(1).upper()
            if detected != schedule: schedule, part = detected, ''
        part_match = re.search(r'Part\s+(II|I)\b', full[:1600], re.I)
        if part_match: part = part_match.group(1).upper()
        rows, labels = [], []
        for block in page.get_text('dict')['blocks']:
            for line in block.get('lines', []):
                text = re.sub(r'\s+', ' ', ' '.join(span['text'] for span in line['spans'])).strip()
                rows.append((round(line['bbox'][1]), line['bbox'][0], text))
                if line['bbox'][0] > page.rect.width * .85 and re.fullmatch(r'(?:M\.)?\d+(?:\.[a-z]|\.\(\d+\))*\.?', text):
                    labels.append((round(line['bbox'][1]), text.rstrip('.')))
        merged = []
        for y, x, text in sorted(rows):
            if merged and abs(merged[-1][0] - y) <= 3: merged[-1][1] += ' ' + text
            else: merged.append([y, text])
        column_codes=form_column_codes(page)
        prefix = re.findall(r'\bBH[A-Z0-9]{2}\b', full)
        prefixes = set(prefix)
        current = None
        memo = False
        for y, text in merged:
            title = re.match(r'^Schedule\s+((?:HC|HI)(?:-[A-Z])?)[—–·-]', text)
            if title and title.group(1) != schedule:
                schedule, part, memo, current = title.group(1), '', False, None
            if text.startswith('Memoranda'): memo = True
            # Printed row identifiers at the right edge preserve hierarchy, including subitems.
            printed = next((value for yy, value in labels if abs(yy-y) <= 3), None)
            label = re.search(r'\s' + re.escape(printed) + r'\.?\s*$', text) if printed else None
            if label:
                item = ('M.' if memo and not printed.startswith('M.') else '') + printed
                current = {'schedule': schedule, 'part': part, 'item': item, 'title': re.sub(r'\.{2,}', ' ', text[:label.start()]).strip(), 'page': number, 'end_page': number, 'text': text}
                sections.append(current)
                explicit = re.findall(r'\b(BH[A-Z0-9]{2})\s*([A-Z0-9]{4})\b', text)
                current['form_codes'] = [a+b for a,b in explicit]+[code for yy,code in column_codes if abs(yy-y)<=4]
            elif current and len(text) > 10 and y < page.rect.height - 65:
                current['text'] += '\n' + text
        if not any(s['page'] == number for s in sections):
            sections.append({'schedule': schedule, 'part': part, 'item': '', 'title': f'{schedule} · form page {number}', 'page': number, 'end_page': number, 'text': full})
    return sections


def extract(raw, kind='instructions'):
    reader = pymupdf.open(stream=raw, filetype='pdf')
    if reader.needs_pass:
        raise ValueError('Encrypted PDFs are not supported. Upload an unlocked PDF.')
    sections, schedule, part, memo, current = [], 'General', '', False, None
    pages = []
    for number, page in enumerate(reader, 1):
        full, text = page_text(page)
        pages.append(full)
        footer = re.findall(r'\b((?:HC|HI)(?:-[A-Z])?)-\d+\b', full[-800:])
        heading = SCHEDULE.search(re.sub(r'\s+', ' ', full[:600]))
        detected = footer[-1].upper() if footer else (heading.group(1).upper() if heading else schedule)
        if re.search(r'\bGL-?\s*\d+\b', full[-400:]): detected = 'Glossary'
        if 'Contents' in full[-400:]: detected = 'Contents'
        if re.search(r'\bGEN-?\s*\d+\b', full[-400:]): detected = 'General'
        if detected != schedule:
            schedule, part, memo, current = detected, '', False, None
        for line in text.splitlines():
            if re.match(r'^PART\s+II(?:$|\s*[—–-])', line, re.I): part, current = 'II', None
            elif re.match(r'^PART\s+I(?:$|\s*[—–-])', line, re.I): part, current = 'I', None
            if re.match(r'^Memoranda\s*$', line, re.I): memo, current = True, None
            match = ITEM.match(line)
            if match:
                item = ('M.' if memo or 'memorandum' in line.lower() or match.group(1).upper().startswith('M') else '') + match.group(1).lstrip('Mm').rstrip('.')
                item = re.sub(r'\(([a-z])\)', r'.\1', item)
                item = re.sub(r'(?<!\.)\((\d+)\)', r'.(\1)', item)
                if not current or current['item'] != item or current['part'] != part:
                    current = {'schedule': schedule, 'part': part, 'item': item, 'title': match.group(2).strip(), 'page': number, 'end_page': number, 'text': ''}
                    sections.append(current)
            if current is None:
                current = {'schedule': schedule, 'part': part, 'item': '', 'title': f'{schedule} · instructions', 'page': number, 'end_page': number, 'text': ''}
                sections.append(current)
            if not current['title'] and not match:
                current['title'] = line[:200]
            current['text'] += line.rstrip() + '\n'
            current['end_page'] = number
        current = None if current and not current['item'] else current
    if sum(len(p.strip()) for p in pages) < 100:
        raise ValueError('No usable text layer found. OCR is required for this scanned PDF.')
    if kind == 'form': sections = form_sections(reader)
    counts = {}
    lookup = {(l['schedule'], l.get('part', ''), l['line_number']): l for l in catalog()}
    for section in sections:
        key = f"{section['schedule']}:{section['part']}:{section['item'] or 'general'}"
        counts[key] = counts.get(key, 0) + 1
        section['key'] = key + (f":{counts[key]}" if counts[key] > 1 else '')
        section['text'] = section['text'].strip()
        section['explicit_codes'] = sorted(set(CODE.findall(section['text']) + section.get('form_codes', [])))
        mapped = lookup.get((section['schedule'], section['part'], section['item'])) or lookup.get((section['schedule'], '', section['item']), {})
        section['catalog_codes'] = [s['code'] for s in mapped.get('series', [])]
        section['fingerprint'] = hashlib.sha256(re.sub(r'\s+', ' ', re.sub(r'-\n(?=[a-z])', '', section['text'])).encode()).hexdigest()
    return len(reader), sections, pages[0]

def ingest(raw, filename, version, kind='instructions', source='upload'):
    if kind not in ('instructions', 'form', 'supplement'): raise ValueError('Unknown document type.')
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', version): raise ValueError('Provide the effective date as YYYY-MM-DD.')
    datetime.strptime(version, '%Y-%m-%d')
    if not raw.startswith(b'%PDF-'): raise ValueError('Upload a valid PDF file.')
    identifier = hashlib.sha256(raw).hexdigest()[:24]
    with connect() as db:
        existing = db.execute('SELECT metadata FROM documents WHERE id=?', (identifier,)).fetchone()
        if existing: return {**json.loads(existing[0]), 'duplicate': True}
    pages, sections, cover = extract(raw, kind)
    metadata = {'id': identifier, 'filename': Path(filename).name, 'version': version, 'kind': kind, 'source': source,
                'pages': pages, 'section_count': len(sections), 'schedules': sorted({s['schedule'] for s in sections}),
                'created_at': datetime.now(timezone.utc).isoformat(), 'method': 'Column-aware PDF text + structural rules; analyst verification required'}
    with connect() as db:
        (STORE / f'{identifier}.pdf').write_bytes(raw)
        db.execute('INSERT OR IGNORE INTO documents VALUES (?,?,?)', (identifier, json.dumps(metadata), json.dumps(sections)))
    return metadata

def version_for_month(reporting_month):
    """Normalize a reporting month to a sortable date."""
    if not re.fullmatch(r'[0-9]{4}-[0-9]{2}', reporting_month):
        raise ValueError('Enter the reporting month and year.')
    try:
        month_start = datetime.strptime(reporting_month, '%Y-%m')
    except ValueError:
        raise ValueError('Enter a valid reporting month and year.') from None
    last_day = monthrange(month_start.year, month_start.month)[1]
    return month_start.replace(day=last_day).date().isoformat()


def ingest_instructions(raw, filename, reporting_month):
    version = version_for_month(reporting_month)
    if not raw.startswith(b'%PDF-'):
        raise ValueError('Upload a valid PDF file.')
    with pymupdf.open(stream=raw, filetype='pdf') as pdf:
        if pdf.needs_pass:
            raise ValueError('Encrypted PDFs are not supported. Upload an unlocked PDF.')
        cover = pdf[0].get_text() if len(pdf) else ''
    # Official reporting forms use this filing instruction on the cover.
    if re.search(r'Report\s+at\s+the\s+close\s+of\s+business', cover, re.IGNORECASE):
        raise ValueError('This is the FR Y-9C reporting form. Upload the separate Instructions PDF.')
    if not re.search(r'\bInstructions\b', cover, re.IGNORECASE) or not re.search(
        r'\bFR\s+Y[-–]?9C\b', cover, re.IGNORECASE,
    ):
        raise ValueError('Choose the official FR Y-9C Instructions PDF with its cover page.')

    return ingest(raw, filename, version, kind='instructions')


def documents(report='fr-y9c'):
    with connect() as db:
        rows = [json.loads(row[0]) for row in db.execute('SELECT metadata FROM documents')]
    if report is not None:
        rows = [doc for doc in rows if doc.get('report', 'fr-y9c') == report]
    return sorted(rows, key=lambda d: (d['version'], d['created_at']), reverse=True)

def get_document(identifier):
    with connect() as db:
        row = db.execute('SELECT * FROM documents WHERE id=?', (identifier,)).fetchone()
    if row is None: raise ValueError('Document not found.')
    return {'document': json.loads(row['metadata']), 'sections': json.loads(row['sections'])}

def compare(before, after):
    old, new = get_document(before), get_document(after)
    if any(item['document'].get('report', 'fr-y9c') != 'fr-y9c' for item in (old, new)):
        raise ValueError('Open the report workspace to compare these instructions.')
    if old['document']['kind'] != new['document']['kind']: raise ValueError('Compare documents of the same type.')
    from y9c_review.comparison import review_sections, alignment
    a, b = ({s['key']: s for s in review_sections(d)} for d in (old, new))
    changes = []
    for key in sorted(a.keys() | b.keys()):
        previous, latest = a.get(key), b.get(key)
        status = 'added' if previous is None else 'removed' if latest is None else 'unchanged' if previous['fingerprint'] == latest['fingerprint'] else 'modified'
        if status != 'unchanged':
            from y9c_review.comparison import word_diff
            delta=word_diff((previous or {}).get('text',''),(latest or {}).get('text',''))
            removed=' '.join(run['text'] for run in delta['before'] if run['changed'])
            added=' '.join(run['text'] for run in delta['after'] if run['changed'])
            quality,quality_note=alignment(previous,latest,delta)
            number_change=bool(re.findall(r'\d[\d,.%]*',removed) != re.findall(r'\d[\d,.%]*',added))
            changes.append({'alignment':quality,'alignment_note':quality_note,'numeric_change':number_change,'key': key, 'status': status, 'before': previous, 'after': latest,
                'wording_changed':delta['wording_changed'],'added_words':delta['added_words'],'removed_words':delta['removed_words'],
                'removed_excerpt':removed[:400],'added_excerpt':added[:400],
                'diff': '\n'.join(unified_diff((previous or {}).get('text', '').splitlines(), (latest or {}).get('text', '').splitlines(), fromfile=old['document']['version'], tofile=new['document']['version'], lineterm=''))})
    return {'before': old['document'], 'after': new['document'], 'changes': changes,
            'unchanged': len(a.keys() & b.keys()) - sum(c['status'] == 'modified' for c in changes),
            'note': 'Text and structure comparison; pagination, extraction order, and moved items can cause differences. These are review candidates, not confirmed regulatory changes.'}

def graph(identifier, schedule=None):
    payload = get_document(identifier)
    nodes, edges = {}, []
    def node(id, kind, label, **extra): nodes[id] = {'id': id, 'kind': kind, 'label': label, **extra}
    node(identifier, 'version', payload['document']['version'], document=identifier, title=payload['document']['filename'])
    for s in payload['sections']:
        if schedule and s['schedule'] != schedule: continue
        sid = 'schedule:' + s['schedule']; lid = identifier + ':' + s['key']
        node(sid, 'schedule', s['schedule'], schedule=s['schedule']); node(lid, 'evidence', s['item'] or s['title'], page=s['page'], end_page=s['end_page'], key=s['key'], schedule=s['schedule'], title=s['title'], document=identifier, part=s['part'])
        edges.extend([{'source': identifier, 'target': sid, 'type': 'CONTAINS'}, {'source': sid, 'target': lid, 'type': 'HAS_EVIDENCE'}])
        for code in set(s['explicit_codes'] + s['catalog_codes']):
            node(code, 'mdrm', code)
            edges.append({'source': lid, 'target': code, 'type': 'EXPLICIT_CODE' if code in s['explicit_codes'] else 'CATALOG_MAPPING'})
    # Link only explicit, resolvable schedule/item references. These are textual
    # cross-references, not inferred financial dependencies.
    targets = {}
    for section in payload['sections']:
        if section['item']:
            targets.setdefault((section['schedule'], section['item']), []).append(section)
    pattern = re.compile(r'Schedule\s+((?:HC|HI)(?:-[A-Z])?)\s*,?\s*(?:Part\s+[IV]+\s*,?\s*)?(Memorandum\s+)?items?\s+(\d+(?:(?:\.[a-z0-9]+)|(?:\([a-z0-9]+\)))*)', re.I)
    for section in payload['sections']:
        source_id = identifier + ':' + section['key']
        if source_id not in nodes: continue
        for match in pattern.finditer(re.sub(r'\s+', ' ', section['text'])):
            item = ('M.' if match[2] else '') + match[3].rstrip('.')
            item = re.sub(r'\(([a-z])\)', r'.\1', item)
            item = re.sub(r'(?<!\.)\((\d+)\)', r'.(\1)', item)
            candidates = targets.get((match[1].upper(), item), [])
            if len(candidates) != 1: continue
            target_id = identifier + ':' + candidates[0]['key']
            if target_id in nodes and target_id != source_id:
                edges.append({'source': source_id, 'target': target_id, 'type': 'REFERENCES', 'note': match[0]})
    # Retain the full chronological chain, not just the nearest baseline.
    newer_id, newer_sections = identifier, payload['sections']
    previous_versions = [d for d in documents() if d['kind'] == payload['document']['kind'] and d['version'] < payload['document']['version']]
    for previous in previous_versions:
        node(previous['id'], 'version', previous['version'], document=previous['id'], title=previous['filename'])
        edges.append({'source': previous['id'], 'target': newer_id, 'type': 'PRECEDES'})
        old_sections = get_document(previous['id'])['sections']
        prior = {section['key']: section for section in old_sections}
        newer = {section['key']: section for section in newer_sections}
        for old in old_sections:
            if schedule and old['schedule'] != schedule: continue
            old_id = previous['id'] + ':' + old['key']
            sid = 'schedule:' + old['schedule']
            if sid not in nodes:
                node(sid, 'schedule', old['schedule'], schedule=old['schedule'], historical_only=True)
            edges.append({'source': previous['id'], 'target': sid, 'type': 'CONTAINS'})
            node(old_id, 'prior_evidence', old['item'] or old['title'], page=old['page'], end_page=old['end_page'], document=previous['id'], schedule=old['schedule'], title=old['title'], key=old['key'], part=old['part'])
            edges.append({'source': previous['id'], 'target': old_id, 'type': 'HAS_EVIDENCE'})
            for code in set(old['explicit_codes'] + old['catalog_codes']):
                node(code, 'mdrm', code)
                edges.append({'source': old_id, 'target': code, 'type': 'EXPLICIT_CODE' if code in old['explicit_codes'] else 'CATALOG_MAPPING'})
            latest = newer.get(old['key'])
            if latest:
                edges.append({'source': old_id, 'target': newer_id + ':' + old['key'], 'type': 'UNCHANGED_IN' if old['fingerprint'] == latest['fingerprint'] else 'REVISED_IN'})
            else:
                edges.append({'source': old_id, 'target': newer_id, 'type': 'REMOVED_IN'})
        newer_id, newer_sections = previous['id'], old_sections
    return {'nodes': list(nodes.values()), 'edges': list({(e['source'],e['target'],e['type']):e for e in edges}.values()), 'storage': 'SQLite evidence graph; version snapshots retained'}

def import_historical():
    results, errors = [], []
    seen = set()
    for folder in (ROOT / 'historical', ROOT / 'Historical'):
        if not folder.exists(): continue
        for path in sorted(folder.rglob('*')):
            if path.suffix.lower() != '.pdf' or str(path.resolve()).casefold() in seen: continue
            seen.add(str(path.resolve()).casefold())
            date = re.search(r'(20\d{2})[-_]?([01]\d)(?:[-_]?([0-3]\d))?', path.name)
            if not date:
                errors.append({'file': path.name, 'error': 'Include effective YYYYMMDD or YYYY-MM-DD in the filename.'}); continue
            version = f'{date[1]}-{date[2]}-{date[3] or "01"}'
            try: results.append(ingest(path.read_bytes(), path.name, version, 'form' if re.search(r'(?i)(?:^|[_ -])form(?:[_ -]|$)', path.stem) else 'supplement' if 'supplement' in path.stem.lower() else 'instructions', 'historical folder'))
            except Exception as exc: errors.append({'file': path.name, 'error': str(exc)})
    return {'documents': results, 'errors': errors}

if __name__ == '__main__':
    print(json.dumps(import_historical(), indent=2))
