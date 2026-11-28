"""Provenance-preserving MDRM inventory; extraction is separate from bank lineage."""
from y9c_review.documents import get_document, documents
from y9c_review.implementation import config


def inventory(document, baseline=None, *, form_id=None):
    selected = get_document(document)
    # A form supplies explicit identifiers often absent from prose instructions.
    forms = [d for d in documents() if d['kind'] == 'form' and d['version'][:7] == selected['document']['version'][:7] and d['id'] != document and (form_id is None or d['id'] == form_id)]
    if form_id is not None and not forms:
        raise ValueError('The selected form must match the instruction version.')
    sources = [selected] + [get_document(d['id']) for d in forms]
    mappings = {m['code']: m for m in config()['mappings']}
    entries = {}
    for source in sources:
        meta = source['document']
        for section in source['sections']:
            explicit = set(section.get('explicit_codes', []))
            for code in explicit | set(section.get('catalog_codes', [])):
                entry = entries.setdefault(code, {'code': code, 'references': [], 'mapped': code in mappings})
                entry['references'].append({'document': meta['id'], 'version': meta['version'], 'kind': meta['kind'], 'page': section['page'], 'key': section['key'], 'schedule': section['schedule'], 'part': section.get('part', ''), 'item': section['item'], 'title': section['title'], 'method': 'explicit_pdf' if code in explicit else 'study_catalog'})
    from y9c_review.regulatory_edits import checks,canonical_item
    published=checks(document)
    all_sections=[s for source in sources for s in source['sections']]
    for edit in published:
        code=edit['target_code'];item=canonical_item(edit,all_sections)
        entry=entries.setdefault(code,{'code':code,'references':[],'mapped':code in mappings})
        ref={'document':document,'version':selected['document']['version'],'kind':'validation_edit','page':edit['page'],'key':'edit:'+edit['id'],'schedule':edit['schedule'],'part':edit['part'],'item':item,'title':edit['target_item']+' · '+edit['type']+' edit '+edit['edit_number'],'method':'published_edit_target'}
        if not any(r['key']==ref['key'] for r in entry['references']):entry['references'].append(ref)
        entry.setdefault('validation_checks',[]).append(edit)
        for related in edit['referenced_codes']:
            related_entry=entries.setdefault(related,{'code':related,'references':[],'mapped':related in mappings})
            related_entry.setdefault('referenced_by_checks',[]).append({'id':edit['id'],'target_code':code,'page':edit['page'],'schedule':edit['schedule'],'part':edit['part'],'item':item})
    for code, mapping in mappings.items():
        # Keep supplied mappings visible even when the PDF does not state the code.
        entries.setdefault(code, {'code': code, 'references': [], 'mapped': True})['mapping'] = mapping
    old_codes = None
    if baseline:
        old = get_document(baseline)
        old_codes = {c for s in old['sections'] for c in s.get('explicit_codes', [])}
    for entry in entries.values():
        entry['explicit'] = any(r['method'] in ('explicit_pdf','published_edit_target') for r in entry['references'])
        entry['baseline_explicit'] = None if old_codes is None else entry['code'] in old_codes
        entry['coverage'] = 'calculation_available' if entry['mapped'] else 'evidence_only'
    return {'document': selected['document'], 'baseline': baseline, 'forms': forms,
            'items': sorted(entries.values(), key=lambda e: e['code']),
            'counts': {'identifiers': len(entries), 'explicit': sum(e['explicit'] for e in entries.values()), 'mapped': sum(e['mapped'] for e in entries.values())},
            'note': 'Identifiers are extracted from PDF text/form fields or linked from the study catalog. Coverage is not a claim of complete extraction. Missing identifiers in instruction prose do not imply regulatory deletion.'}
