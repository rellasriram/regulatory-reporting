"""Translate report graph questions into scoped, read-only investigations."""

import json
import re

from y9c_review.knowledge_graph import investigate, investigation_options, search_nodes
from y9c_review.qa import DEFAULT_MODEL, ollama

_CODE = re.compile(r'\b(?:BH[A-Z]{2}|RCFD|RCON|RCFN|RCFA|RSSD|RIAD)[A-Z0-9]{4}\b', re.I)
_ITEM = re.compile(r'\b(?:line\s+)?item\s+(M\.?\s*)?(\d+(?:[.][A-Za-z0-9]+|\([A-Za-z0-9]+\))*)', re.I)
_INTENTS = {'schedule', 'table', 'sources', 'validation', 'columns'}


def resolve_question(question, options, context, context_title=""):
    text = question.casefold()
    match = _CODE.search(question)
    code = match[0].upper() if match else ''
    if not code and _CODE.fullmatch(context or '') and (
        re.search(r'\b(this|selected|its)\b', text) or context_title and context_title.casefold() in text
    ):
        code = context.upper()
    table = next((entry for entry in sorted(options['tables'], key=lambda entry: -len(entry['label']))
                  if entry['label'].casefold() in text or entry['id'] == context and
                  re.search(r'\b(this|selected|its)\s+table\b', text)), None)
    schedule = next((entry for entry in sorted(options['schedules'], key=lambda entry: -len(entry['label']))
                     if re.search(r'(?<![\w-])' + re.escape(entry['label']) + r'(?![\w-])', question, re.I)), None)
    item = _ITEM.search(question)
    if code:
        return {
            'question': 'validation' if re.search(r'\b(checks?|validation|edits?|cross[- ]references?)\b', text) else 'sources',
            'value': code,
        }
    if table:
        column_only = re.search(r'\b(schema|columns?|describe|inspect|structure)\b', text) and 'mdrm' not in text
        return {'question': 'columns' if column_only else 'table', 'value': table['id']}
    if schedule:
        return {'question': 'schedule', 'value': schedule['id'],
                'item': (('M.' if item[1] else '') + re.sub(r'\(([A-Za-z0-9]+)\)', r'.\1', item[2])) if item else ''}
    return None


def model_plan(question, options, context):
    """The model chooses an intent and identifiers. It cannot supply executable Cypher."""
    system = (
        'Select exactly one graph investigation and return JSON with question, value, item. '
        'Allowed questions: table (MDRMs dependent on a table), columns (table structure), '
        'sources (source columns for an MDRM), schedule (fields on a schedule or item), '
        'validation (checks for an MDRM). Use a listed ID for schedules/tables. '
        'Use a reporting code provided by the user or selected context for MDRM questions. '
        'If a supported scope cannot be inferred, return an empty value. Do not generate Cypher.'
    )
    request = {'question': question, 'selected_node': context, **options}
    response = ollama('/api/chat', {
        'model': DEFAULT_MODEL, 'stream': False, 'format': 'json', 'think': False,
        'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': json.dumps(request)}],
        'options': {'temperature': 0, 'num_predict': 120}, 'keep_alive': '30m',
    }, timeout=12)
    return json.loads(response['message']['content'])


def graph_answer(identifier, question, context=''):
    if not isinstance(question, str) or not question.strip() or len(question) > 500:
        raise ValueError('Enter a graph question of up to 500 characters.')
    context = context if isinstance(context, str) else ''
    options = investigation_options(identifier)
    context_title = ''
    if _CODE.fullmatch(context) and not _CODE.search(question):
        matches = search_nodes(identifier, context)['matches']
        context_title = next((row['title'] or '' for row in matches if row['id'] == context), '')
    plan = resolve_question(question, options, context, context_title)
    planner = 'Graph matching'
    if plan is None:
        try:
            plan = model_plan(question, options, context)
            planner = 'Local AI'
        except (OSError, ValueError, KeyError, TypeError):
            plan = None
    intent = plan.get('question') if isinstance(plan, dict) else None
    value = plan.get('value') if isinstance(plan, dict) else None
    item = plan.get('item', '') if isinstance(plan, dict) else ''
    # Do not let a valid but unrelated identifier from the model redirect the question.
    tables = {table['id'] for table in options['tables'] if table['id'] == context
              or table['label'].casefold() in question.casefold()}
    schedules = {schedule['id'] for schedule in options['schedules'] if schedule['id'] == context
                 or re.search(r'(?<![\w-])' + re.escape(schedule['label']) + r'(?![\w-])', question, re.I)}
    allowed = {'table': tables, 'columns': tables, 'schedule': schedules}
    if not isinstance(intent, str) or intent not in _INTENTS or not isinstance(value, str) or (
        intent in allowed and value not in allowed[intent]
    ) or (intent not in allowed and (
        not _CODE.fullmatch(value) or value.casefold() not in (question + ' ' + context).casefold()
    )):
        return {'answer': 'Choose a source table, a schedule, or an MDRM code. '
                          'For example, ask which columns BHCK3300 reads or which checks reference it.'}

    result = investigate(identifier, intent, value, item if isinstance(item, str) else '')
    rows = list({json.dumps(row, sort_keys=True): row for row in result['rows']}.values())
    result['rows'] = rows
    subject = value.removeprefix('schedule:')
    count = len(rows)
    summary = {
        'table': f'{subject} has {len({row["MDRM"] for row in rows if "MDRM" in row})} linked MDRMs in the returned paths. The results show the columns and rules to review.',
        'columns': f'{subject} has {count} columns in the returned catalog.',
        'sources': f'{subject} has {count} returned source-column bindings.',
        'schedule': f'Schedule {subject} has {len({row["MDRM"] for row in rows if "MDRM" in row})} distinct MDRMs in the returned mappings.',
        'validation': f'{subject} has {count} returned target, check and input relationships.',
    }[intent] if rows else f'No matching {intent} paths were found for {subject} in this report version.'
    if any(row.get('Lineage') == 'Generated lineage' for row in rows):
        summary += ' Generated lineage describes the local reporting data model.'
    if result['truncated']:
        summary += ' Results reflect the first 100 paths.'
    return {'answer': summary, 'planner': planner, 'result': result, 'focus': value}
