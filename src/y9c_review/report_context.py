"""Resolve a question to MDRM, schedule, item, ancestors and sample calculation."""
import re
from y9c_review.documents import get_document
from y9c_review.reporting_dictionary import listing,detail


def resolve(question,document,context=None):
    context=context or {}
    if not context and not re.search(r'\bBH[A-Z0-9]{6}\b',question.upper()):return None
    data=listing(document,context.get('baseline'))
    explicit_codes=re.findall(r'\bBH[A-Z0-9]{6}\b',question.upper())
    code=explicit_codes[0] if explicit_codes else context.get('code')
    entry=next((e for e in data['items'] if e['code']==code),None)
    explicit_schedules=re.findall(r'\b(?:HC|HI)(?:-[A-Z])?\b',question.upper())
    items=re.findall(r'\b(?:item|items)\s+((?:M\.)?\d+(?:(?:\.[a-z0-9]+)|(?:\.\(\d+\))|(?:\([a-z0-9]+\)))*)',question,re.I)
    if re.search(r'\b(?:memorandum|memo)\b',question,re.I):items=[i if i.startswith('M.') else 'M.'+i for i in items]
    # An explicit new schedule/item overrides the current UI selection.
    broad=bool(re.search(r'all schedules|report as a whole|general instructions|filing deadline|who (?:must|should|has to) file|what is (?:the )?FR.?Y',question,re.I))
    schedule_only=bool(explicit_schedules and not items and not explicit_codes)
    use_entry=bool(not broad and not schedule_only and entry and (not explicit_schedules or entry['schedule'] in explicit_schedules) and (not items or entry['item'] in items or explicit_codes))
    schedule=explicit_schedules[0] if explicit_schedules else entry['schedule'] if use_entry else context.get('schedule')
    item=items[0] if items else entry['item'] if use_entry else '' if broad or schedule_only else context.get('item','')
    if explicit_schedules and entry and schedule!=entry['schedule'] and not items:item=''
    unresolved_identifier=bool(explicit_codes and not entry)
    if unresolved_identifier:schedule,item=None,''
    if broad and not explicit_schedules:schedule='General'
    selected=get_document(document);sections=selected['sections'];wanted=[]
    ancestors=[];parent=item
    while '.' in parent:
        parent=parent.rsplit('.',1)[0]
        if parent!='M':ancestors.append(parent)
    for s in sections:
        if s['schedule']!=schedule:continue
        if s['item']==item and item:wanted.append((0,s))
        elif s['item'] in ancestors:wanted.append((1,s))
    wanted.sort(key=lambda pair:(pair[0],-len(pair[1]['item'])))
    # When the item is not numbered in extracted instructions, retain explicit
    # form references instead of fabricating an instruction identity.
    sources=[]
    def source(meta,s,text=None):return {'document':meta['id'],'filename':meta['filename'],'version':meta['version'],'kind':meta['kind'],'schedule':s['schedule'],'item':s['item'],'part':s.get('part',''),'key':s['key'],'page':s['page'],'end_page':s.get('end_page',s['page']),'text':text or ' '.join(s['text'].split()[:280]),'codes':[code] if use_entry else [],'score':1.0}
    for priority,s in wanted[:3]:sources.append(source(selected['document'],s))
    if use_entry and len(sources)<3:
        for ref in entry['references']:
            if ref['method']!='explicit_pdf' or ref['kind']!='form' or not ref['item']:continue
            form=get_document(ref['document']);s=next((s for s in form['sections'] if s['key']==ref['key']),None)
            if s:sources.append(source(form['document'],s))
            if len(sources)>=3:break
    if use_entry and context.get('baseline') and re.search(r'\b(?:chang|compar|baseline|previous|histor|version)',question,re.I):
        old=get_document(context['baseline']);s=next((s for s in old['sections'] if s['schedule']==schedule and s['item']==item),None)
        if s:sources.insert(1,source(old['document'],s))
    if use_entry and re.search(r'validat|edit|check|depend|other MDRM|sum',question,re.I):
        for edit in entry.get('validation_checks',[])[:1]:
            sources.append({'document':document,'filename':selected['document']['filename'],'version':selected['document']['version'],'kind':'validation_edit','schedule':edit['schedule'],'item':entry['item'],'part':edit['part'],'key':'edit:'+edit['id'],'page':edit['page'],'end_page':edit['page'],'text':edit['type']+' edit '+edit['edit_number']+' for '+edit['target_item']+': '+edit['text'][:1700],'codes':[code],'score':1.0})
    mapping=None
    if use_entry and re.search(r'\b(?:case|logic|calculat\w*|tables?|columns?|records?|source data|lineage|rwa|risk.weight|differences?|residuals?|candidate|baseline value|report value)\b',question,re.I):
        d=detail(document,context.get('baseline'),code)
        mapping={'code':code,'type':entry['dictionary_type'],'sample_data':True,'note':d['note'],'units':d['units'],'baseline':d['result']['baseline'],'candidate':d['result']['proposed'],'difference':d['result']['delta'],'case_expression':d['rules']['proposed']['expression'],'tables':[s['table'] for s in d['sources']],'columns':d['columns'],'record_contributions':[{'record':r['record_id'],'baseline':r['baseline'],'candidate':r['proposed'],'delta':r['delta']} for r in d['result']['records']],'run_id':d['run_id']}
    if mapping is not None and code=='BHDM1766' and context.get('baseline'):
        from y9c_review.impact_investigation import investigate
        try:
            flow=investigate(document,context['baseline']);totals=flow['totals']
            mapping={'code':code,'type':'implementation_scenario','sample_data':True,'note':flow['mapping']['status']+'. The instruction names margin loans inside the C&I exclusion; no new risk weight is inferred.','units':flow['units'],'baseline':totals['existing_contribution'],'candidate':totals['revised_contribution'],'difference':totals['reporting_difference'],'case_expression':flow['rules']['revised'],'tables':[s['table'] for s in flow['sources']],'columns':[{'name':name,'description':description} for name,description in flow['columns'].items()],'record_contributions':[{'record':r['loan_id'],'baseline':r['existing_contribution'],'candidate':r['revised_contribution'],'delta':r['reporting_difference']} for r in flow['records']],'capital_reconciliation':{'ci_rwa_difference':totals['rwa_attribution_difference'],'portfolio_rwa_difference':totals['portfolio_rwa_difference']},'run_id':flow['run_id']}
        except ValueError:
            mapping=None
    return {'code':code if use_entry or unresolved_identifier else None,'unresolved_identifier':unresolved_identifier,'schedule':schedule,'item':item,'label':entry['label'] if use_entry else None,'mdrm_definition':entry.get('definition') if use_entry else None,'published_referencing_checks':entry.get('referenced_by_checks',[])[:6] if use_entry else [],'published_dependencies':([{'target_code':e['target_code'],'type':e['type'],'page':e['page'],'referenced_codes':e['referenced_codes']} for e in entry.get('validation_checks',[])[:4]]) if use_entry else [],'sources':sources[:4],'dictionary':mapping,'query_hint':('Schedule '+schedule+' item '+item) if schedule and item else schedule or '', 'scope_note':'Context includes the exact item and available parent requirements. Generated dictionary eligibility is sample implementation data, never report authority.'}
