"""Deterministic reporting-store fixtures for fields without configured source mappings."""

import hashlib
import json
import re


def attach_generated_field(nodes, edges, entry, reporting_month):
    code = entry['code']
    schedule = entry.get('schedule') or 'Unresolved'
    schedule_slug = re.sub(r'[^a-z0-9]+', '_', schedule.lower()).strip('_') or 'unresolved'
    table_name = f'reporting.y9c_{schedule_slug}_positions'
    table = f'generated:table:{table_name}'
    rule = f'generated:rule:{code}'
    field_name = 'value_' + code.lower()
    column = f'{table}:{field_name}'
    origin = {'lineage_origin': 'Generated lineage', 'dictionary_type': 'generated_contract'}

    nodes.setdefault(table, {'id': table, 'kind': 'table', 'label': table_name,
                             'title': f'Schedule {schedule} reporting positions', **origin})
    base = int.from_bytes(hashlib.sha256(code.encode()).digest()[:3], 'big') % 90_000 + 100
    observations = [
        {'Institution': f'ATLAS-{index:03d}', 'Reporting month': reporting_month,
         'Position ID': f'{schedule_slug.upper()}-{index:04d}', field_name: round(base * multiplier, 2)}
        for index, multiplier in enumerate((1, .64, 1.37), 1)
    ]
    nodes[column] = {'id': column, 'kind': 'column', 'label': field_name, 'title': entry.get('label') or code,
                     'preview_json': json.dumps(observations), **origin}
    nodes[rule] = {'id': rule, 'kind': 'logic', 'label': f'Reporting input · {code}',
                   'title': 'Field-level source binding for the reporting data model', **origin}
    nodes[code] = {**nodes.get(code, {}), 'id': code, 'kind': 'mdrm', 'label': code,
                   'title': entry.get('label') or code}
    edges.extend([
        {'source': code, 'target': rule, 'type': 'CALCULATED_BY'},
        {'source': rule, 'target': column, 'type': 'READS'},
        {'source': column, 'target': table, 'type': 'COLUMN_OF'},
    ])
    for name, title in (
        ('institution_id', 'Reporting institution identifier'),
        ('reporting_month', 'Reporting period'),
        ('position_id', 'Source position identifier'),
    ):
        shared = f'{table}:{name}'
        nodes.setdefault(shared, {'id': shared, 'kind': 'column', 'label': name, 'title': title, **origin})
        edges.append({'source': shared, 'target': table, 'type': 'COLUMN_OF'})
