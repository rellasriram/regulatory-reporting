"""Proposal-aligned live relevance ranking: frozen MiniLM + learned pair head.

The head uses dictionary-to-item pairs (the proposal's limited-label fallback).
It is not claimed to be trained or independently validated on unseen notices.
"""
import hashlib
import json
import random
import re
import time
from threading import Lock
import numpy as np
from y9c_review.paths import PROCESSED

_LOCK=Lock()
_BUNDLE={}

def bundle():
    from y9c_review.catalog import load_catalog,review_lines
    from y9c_review.document_model import encoder
    from y9c_review.train import Head,_train_head,_pairs,SEED
    import torch
    lines=review_lines(load_catalog())
    signature=hashlib.sha256(json.dumps([(l['id'],l['query_text_stripped'],l['doc_text_stripped']) for l in lines]).encode()).hexdigest()[:16]
    if _BUNDLE.get('signature')==signature:return _BUNDLE
    model=encoder()
    texts=[l['query_text_stripped'] for l in lines]+[l['doc_text_stripped'] for l in lines]
    bank=PROCESSED/('review-vectors-'+signature+'.npz');checkpoint=PROCESSED/('review-head-'+signature+'.pt')
    if bank.exists():
        with np.load(bank,allow_pickle=False) as f:vectors=f['vectors']
    else:
        vectors=model.encode(texts,normalize_embeddings=True,show_progress_bar=False,convert_to_numpy=True)
        PROCESSED.mkdir(parents=True,exist_ok=True);np.savez_compressed(bank,vectors=vectors)
    if checkpoint.exists():
        head=Head(vectors.shape[1]);head.load_state_dict(torch.load(checkpoint,map_location='cpu',weights_only=True));head.eval()
    else:
        torch.manual_seed(SEED)
        head=_train_head(vectors[:len(lines)],vectors[len(lines):],_pairs(len(lines),random.Random(SEED)))
        torch.save(head.state_dict(),checkpoint)
    _BUNDLE.update(signature=signature,model=model,head=head,lines=lines,docs=vectors[len(lines):])
    return _BUNDLE

def analyze(body):
    from y9c_review.changes import load_changes
    from y9c_review.documents import compare,get_document
    from y9c_review.textutil import strip_identifiers,content_tokens
    from y9c_review.train import _logits
    from y9c_review.implementation import current as implementation
    started=time.perf_counter();chunks=[];changes=[];document=body.get('after');baseline=body.get('before');notice_id=body.get('notice')
    if body.get('mode')=='versions':
        if not document or not baseline or document==baseline:raise ValueError('Choose two different report versions.')
        result=compare(baseline,document)
        # Numbered item identity is more stable than page-indexed guidance.
        changes=[c for c in result['changes'] if c['wording_changed']]
        for c in changes:
            from y9c_review.comparison import word_diff
            # Comparison rows expose a human-readable diff preview, not word runs.
            diff=word_diff((c.get('before') or {}).get('text',''),(c.get('after') or {}).get('text',''))
            for side in ('after','before'):
                s=c.get(side)
                if not s:continue
                text=' '.join(run['text'] for run in diff[side] if run['changed'])
                # Preserve small but material edits (thresholds, dates, negations) with section context.
                if text.strip() and len(text)<=40:text='Changed wording: '+text+' Section context: '+s['text'][:2000]
                words=text.split()
                for offset in range(0,len(words),140):
                    excerpt=' '.join(words[offset:offset+180])
                    if len(excerpt)>40:chunks.append({'text':excerpt,'label':s['schedule']+' '+(s['item'] or 'general guidance'),'document':document if side=='after' else baseline,'page':s['page'],'key':s['key'],'side':side,'alignment':c['alignment']})
        title=get_document(baseline)['document']['version']+' → '+get_document(document)['document']['version']
    else:
        notices=load_changes();notice=notices.get(notice_id)
        text=str(body.get('text') or '').strip()
        if text:
            if len(text)>30000:raise ValueError('Use at most 30,000 characters of change guidance.')
            for offset in range(0,len(text.split()),140):chunks.append({'text':' '.join(text.split()[offset:offset+180]),'label':'Supplied change guidance'})
            title='Supplied change guidance'
        elif notice:
            chunks=[{'text':p['text'],'label':p['label']} for p in notice['passages']];title=notice['tab_title']
        else:raise ValueError('Choose a notice or enter change guidance.')
    if not chunks:return {'title':title,'items':[],'changes':changes,'elapsed_ms':round((time.perf_counter()-started)*1000),'message':'No wording differences were detected in these versions. No affected-item ranking was generated.'}
    # Report every context limit; never silently present a complete review.
    chunks=sorted(chunks,key=lambda c:(c.get('alignment') in ('check_alignment','unpaired','guidance'),c['label']))
    total_chunks=len(chunks);chunks=chunks[:48]
    with _LOCK:
        b=bundle();vectors=b['model'].encode([strip_identifiers(c['text'])[:2000] for c in chunks],normalize_embeddings=True,show_progress_bar=False,convert_to_numpy=True)
        logits=np.stack([_logits(b['head'],np.repeat(v[None,:],len(b['lines']),axis=0),b['docs']) for v in vectors])
        best=logits.max(axis=0);best_passage=logits.argmax(axis=0);cosines=(vectors @ b['docs'].T).max(axis=0)
    asked=set(content_tokens(' '.join(c['text'] for c in chunks)))
    overlap=[len(asked & set(content_tokens(l['doc_text_stripped']))) for l in b['lines']]
    keyword_order=sorted(range(len(overlap)),key=lambda i:-overlap[i]);keyword_rank={i:p+1 for p,i in enumerate(keyword_order)}
    candidate_doc=get_document(document) if document else None
    implemented=implementation({'document':document,**({'baseline':baseline} if baseline else {})})
    items=[]
    for position,i in enumerate(np.argsort(-best),1):
        line=b['lines'][int(i)];codes=[s['code'] for s in line['series']];passage=chunks[int(best_passage[i])]
        section=next((s for s in (candidate_doc or {}).get('sections',[]) if s['schedule']==line['schedule'] and s['item']==line['line_number']),None)
        impacts=[r for r in implemented['results'] if r['code'] in codes]
        tasks=['Verify the guidance against the cited source and confirm applicability.']
        if impacts:
            tasks+=['Review the supplied calculation mapping and affected source fields.','Reconcile record-level differences and test the reporting output.']
        else:tasks+=['Attach an implementation mapping before assessing data impact.']
        items.append({'id':line['id'],'rank':position,'schedule':line['schedule'],'item':line['line_number'],'title':line['caption'],'codes':codes,'score':round(float(1/(1+np.exp(-np.clip(best[i],-50,50)))),4),'cosine':round(float(cosines[i]),4),'keyword_rank':keyword_rank[int(i)],'passage':passage,'instruction':{'document':document,'page':section['page'],'key':section['key'],'text':section['text']} if section else None,'dictionary':line['query_text'],'impacts':impacts,'tasks':tasks})
    from y9c_review.mdrm_impact import overview
    attributed=overview(changes,document) if document and changes else {'items':[],'dictionary_count':0}
    return {'mdrm_impacts':attributed,'title':title,'items':items,'changes':changes,'model':'all-MiniLM-L6-v2 + PyTorch classification head','method':'Frozen transformer; dictionary-pair-trained head; identifiers removed. Scores are not calibrated probabilities.','training':str(len(b['lines']))+' catalog items; description-to-item matching fallback. Notice relevance remains a separate evaluation task.','scored_chunks':len(chunks),'total_chunks':total_chunks,'candidate_count':len(items),'elapsed_ms':round((time.perf_counter()-started)*1000),'document':document,'baseline':baseline,'run_context':implemented['run_id'],'sample_data':implemented['sample_data']}
