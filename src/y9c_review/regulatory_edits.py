"""Read published edit-check rows as evidence, never as executable code."""
import hashlib
import json
import re
from threading import RLock
import pymupdf
from y9c_review.documents import STORE,get_document
from y9c_review.paths import DATA

_LOCK=RLock()
REVISION='edit-rows-v1'

def parse_rows(text,page,document,version):
    if not re.search(r'Edits for the FR Y-9C',text[:250],re.I):return []
    rows=[]
    for block in re.split(r'\bFRY9C\s*\n',text)[1:]:
        lines=[line.strip() for line in block.splitlines() if line.strip()]
        if len(lines)<9 or not re.fullmatch(r'\d{8}',lines[0]) or not re.fullmatch(r'\d{8}',lines[1]):continue
        index=next((i for i in range(2,min(7,len(lines))) if re.fullmatch(r'(?:HC|HI)(?:-[A-Z])?(?:\([IV]+\))?',lines[i])),None)
        if index is None or index+4>=len(lines):continue
        raw_schedule=lines[index];edit_type=lines[index+1];edit_number=lines[index+2];target=lines[index+3];code=lines[index+4].upper()
        if not edit_number.isdigit() or not re.fullmatch(r'BH[A-Z0-9]{6}',code):continue
        match=re.fullmatch(r'((?:HC|HI)(?:-[A-Z])?)(?:\(([IV]+)\))?',raw_schedule)
        body='\n'.join(lines[index+5:]);body=re.split(r'\n(?:January|February|March|April|May|June|July|August|September|October|November|December) \d{4}\nFR Y-9C:',body)[0]
        raw_item=target[len(raw_schedule):] if target.startswith(raw_schedule) else target
        references=sorted(set(re.findall(r'\bBH[A-Z0-9]{6}\b',body.upper()))-{code})
        rows.append({'id':edit_type+':'+edit_number,'edit_number':edit_number,'type':edit_type,'change': ' '.join(lines[2:index]),'start':lines[0],'end':lines[1],'schedule':match[1],'part':match[2] or '','raw_item':raw_item,'target_item':target,'target_code':code,'referenced_codes':references,'text':body,'page':page,'document':document,'version':version})
    return rows

def checks(document):
    from y9c_review import documents as document_store
    folder=document_store.STORE/'derived';folder.mkdir(exist_ok=True)
    path=folder/('edits-'+document+'-'+REVISION+'.json')
    with _LOCK:
        if path.exists():return json.loads(path.read_text())
        meta=get_document(document)['document'];result=[]
        if meta['kind']=='instructions':
            with pymupdf.open(document_store.STORE/(document+'.pdf')) as reader:
                for page in reader:result.extend(parse_rows(page.get_text(),page.number+1,document,meta['version']))
        path.write_text(json.dumps(result));return result

def canonical_item(edit,sections):
    normalize=lambda s:re.sub(r'[^A-Z0-9]','',s.upper())
    raw=normalize(edit['raw_item']);candidates=[]
    for section in sections:
        if not section.get('item') or section['schedule']!=edit['schedule']:continue
        if edit['part'] and section.get('part') and edit['part']!=section['part']:continue
        item=normalize(section['item'])
        if raw==item or raw in (item+'A',item+'B',item+'C',item+'D'):candidates.append(section['item'])
    if candidates:return max(candidates,key=lambda s:len(normalize(s)))
    # Preserve the published target label when no instruction identity resolves.
    return edit['raw_item']
