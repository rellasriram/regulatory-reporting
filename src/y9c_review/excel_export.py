"""Write completed Atlas review results as portable Excel workbooks."""

from io import BytesIO

from xlsxwriter import Workbook


XLSX_TYPE = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


def workbook(buffer):
    # PDF excerpts and uploaded values must remain text, including formula-like strings.
    return Workbook(buffer, {'in_memory': True, 'strings_to_formulas': False,
                             'strings_to_urls': False, 'strings_to_numbers': False})


def sheet(book, name, columns, rows):
    tab = book.add_worksheet(name)
    header = book.add_format({'bold': True, 'font_color': '#FFFFFF', 'bg_color': '#253950'})
    wrapped = book.add_format({'text_wrap': True, 'valign': 'top'})
    for index, (label, width) in enumerate(columns):
        tab.write(0, index, label, header)
        tab.set_column(index, index, width, wrapped)
    last_row = 0
    for last_row, row in enumerate(rows, start=1):
        tab.write_row(last_row, 0, [
            value[:32745] + ' … [see source PDF]' if isinstance(value, str) and len(value) > 32767
            else value for value in row
        ])
    tab.freeze_panes(1, 0)
    tab.autofilter(0, 0, last_row, len(columns) - 1)


def reference_rows(references):
    for ref in references:
        yield (
            ref.get('kind'), ref.get('version'), ref.get('page'), ref.get('schedule'),
            ref.get('item'), ref.get('title'), ref.get('document'), ref.get('method'),
        )


REFERENCE_COLUMNS = (
    ('Source type', 18), ('Version', 15), ('PDF page', 12), ('Schedule', 12),
    ('Item', 12), ('Source title', 58), ('Document ID', 28), ('Reference method', 23),
)


def comparison_xlsx(result):
    changes, ranked = result['changes'], result['items']
    if not isinstance(changes, list) or not isinstance(ranked, list):
        raise ValueError('Export a completed comparison.')
    graph = result.get('field_graph') or {}
    links = graph.get('items', [])
    buffer = BytesIO()
    with workbook(buffer) as book:
        sheet(book, 'Comparison', (('Property', 25), ('Value', 86)), [
            ('Comparison', result.get('title')),
            ('Baseline document ID', result.get('baseline')),
            ('Revised document ID', result.get('document')),
            ('Changed instructions', len(changes)),
            ('Documented MDRMs', len({link['code'] for link in links})),
            ('Fields with model scores', len(ranked)),
            ('Model', result.get('model')),
            ('Run status', result.get('message') or 'Comparison completed'),
            ('Relevance score', 'Orders evidence for review. Verify applicability and impact using the cited source.'),
        ])
        change_rows = []
        for change in changes:
            before, after = change.get('before') or {}, change.get('after') or {}
            section = after or before
            semantic = change.get('semantic_change') or {}
            change_rows.append((
                change['key'], section.get('schedule'), section.get('item'), section.get('title'),
                change.get('alignment'), semantic.get('label'), before.get('page'), after.get('page'),
                change.get('removed_excerpt'), change.get('added_excerpt'),
            ))
        sheet(book, 'Changed Instructions', (
            ('Change ID', 21), ('Schedule', 12), ('Item', 12), ('Instruction', 44),
            ('Source match', 18), ('Model change category', 23), ('Baseline PDF page', 16),
            ('Revised PDF page', 16), ('Removed wording', 56), ('Added wording', 56),
        ), change_rows)
        sheet(book, 'Documented MDRMs', (
            ('Change ID', 21), ('MDRM', 13), ('Schedule', 12), ('Link basis', 20),
        ), (
            (key, link['code'], link.get('schedule'), link.get('basis'))
            for link in links for key in link['change_keys']
        ))
        sheet(book, 'MDRM Source References', (('MDRM', 13), ('Linked schedule', 16)) + REFERENCE_COLUMNS, (
            (link['code'], link.get('schedule'), *reference)
            for link in links for reference in reference_rows(link['references'])
        ))
        sheet(book, 'Model Ranking', (
            ('Review order', 14), ('MDRM', 17), ('Schedule', 12), ('Item', 12),
            ('Field definition', 52), ('Relevance score', 17), ('Cosine similarity', 17),
            ('Best matching change', 22), ('Source PDF page', 16), ('Scored passage', 62),
        ), (
            (row.get('rank') if len(ranked) > 1 else None, ', '.join(row['codes']),
             row.get('schedule'), row.get('item'), row.get('title'), row.get('score'),
             row.get('cosine'), row['passage'].get('key'), row['passage'].get('page'),
             row.get('ranking_query') or row['passage'].get('text'))
            for row in ranked
        ))
    buffer.seek(0)
    return buffer


def page_comparison_xlsx(result):
    buffer = BytesIO()
    with workbook(buffer) as book:
        sheet(book, 'Comparison', (('Property', 25), ('Value', 86)), [
            ('Comparison', result.get('title')),
            ('Baseline PDF', result['before']['filename']),
            ('Revised PDF', result['after']['filename']),
            ('Changed page pairs', len(result['changes'])),
            ('Review guidance', result.get('message')),
        ])
        sheet(book, 'Changed Pages', (
            ('Baseline PDF page', 17), ('Revised PDF page', 17), ('Status', 14),
            ('Page alignment', 31), ('Removed wording', 60), ('Added wording', 60),
        ), (
            ((row.get('before') or {}).get('page'), (row.get('after') or {}).get('page'),
             row['status'], row['alignment'], row['removed_excerpt'], row['added_excerpt'])
            for row in result['changes']
        ))
    buffer.seek(0)
    return buffer


def reporting_field_xlsx(detail):
    entry, result = detail['entry'], detail.get('result')
    buffer = BytesIO()
    with workbook(buffer) as book:
        fields = [
            ('MDRM', entry['code']), ('Field definition', entry.get('label')),
            ('Schedule', entry.get('schedule')), ('Item', entry.get('item')),
            ('Definition excerpt', (entry.get('definition') or {}).get('excerpt')),
        ]
        if result is not None:
            fields.extend([
                ('Mapping type', entry.get('dictionary_type')), ('Run ID', detail.get('run_id')),
                ('Units', detail.get('units')), ('Baseline', result.get('baseline')),
                ('Candidate', result.get('proposed')), ('Difference', result.get('delta')),
                ('Calculation context', detail.get('note')),
            ])
        sheet(book, 'Reporting Field', (('Property', 25), ('Value', 86)), fields)
        sheet(book, 'Source References', REFERENCE_COLUMNS, reference_rows(entry['references']))
        if result is not None:
            sheet(book, 'Record Contributions', (
                ('Record ID', 24), ('Source table', 32),
                ('Baseline', 17), ('Candidate', 17), ('Difference', 17),
            ), (
                (row.get('record_id'), row.get('_table'), row.get('baseline'),
                 row.get('proposed'), row.get('delta'))
                for row in result.get('records', [])
            ))
    buffer.seek(0)
    return buffer
