'use strict';
const reportAssistant={history:[],sources:new Map(),state:null,busy:false};
const qaEl=id=>document.getElementById(id);
const qaEscape=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
async function initReportAssistant(){
  if(!qaEl('qa-model'))return;
  try{const response=await fetch('/api/qa/status');const state=await response.json();reportAssistant.state=state;
    qaEl('qa-model').innerHTML=state.models.map(name=>`<option value="${qaEscape(name)}">${qaEscape(name)}</option>`).join('')||'<option value="">No local model available</option>';
    qaEl('qa-model').value=state.default_model;
    qaEl('qa-model-badge').textContent=qaEl('qa-mode').value==='fast'?'Quick source retrieval':state.available?state.default_model+' · local':'Ollama unavailable';
    qaEl('qa-status').textContent=state.available?'Local model ready. Answers search the indexed report library.':state.error;
    qaEl('qa-scope').insertAdjacentHTML('beforeend',state.documents.map(d=>`<option value="${qaEscape(d.id)}">${qaEscape(d.version+' · '+d.kind+' · '+d.filename)}</option>`).join(''));
    qaEl('qa-send').disabled=qaEl('qa-mode').value!=='fast'&&!state.available;
  }catch(error){qaEl('qa-status').textContent='Could not connect to the report assistant. Start the local server and Ollama, then reload.';}
}
function qaFormat(text){return qaEscape(text).replace(/\*\*([^*]+)\*\*/g,'<strong>$1</strong>').replace(/\[(\d+)\]/g,'<span class="inline-source">[$1]</span>').replace(/\n/g,'<br>');}
async function askReport(question){
  question=String(question||'').trim();if(!question||reportAssistant.busy)return;
  const thread=qaEl('qa-thread');thread.querySelector('.assistant-welcome')?.remove();
  thread.insertAdjacentHTML('beforeend',`<article class="qa-message user"><div class="qa-speaker">YOU</div><p>${qaEscape(question)}</p></article>`);
  reportAssistant.busy=true;qaEl('qa-send').disabled=true;qaEl('qa-pending').hidden=false;qaEl('qa-pending').textContent=qaEl('qa-mode').value==='fast'?'Finding source passages…':'Generating a concise explanation from report evidence…';
  thread.scrollTop=thread.scrollHeight;
  try{
    const response=await fetch('/api/qa',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({question,scope:qaEl('qa-scope').value,model:qaEl('qa-model').value,history:reportAssistant.history,mode:qaEl('qa-mode').value})});
    const result=await response.json();if(!response.ok)throw new Error(result.error||'The local model could not answer.');
    const turn=reportAssistant.history.length;
    result.sources.forEach(source=>reportAssistant.sources.set(turn+':'+source.id,source));
    thread.insertAdjacentHTML('beforeend',`<article class="qa-message assistant"><div class="qa-speaker">ATLAS <span>${qaEscape(result.model)} · local</span></div><div class="qa-answer">${!result.supported&&result.mode!=='Quick source answer'?'<strong>Unverified model response</strong><br>':''}${qaFormat(result.answer)}</div>${!result.supported&&result.mode!=='Quick source answer'?'<div class="qa-evidence-gap">Evidence is incomplete. Review the sources and limitations below.</div>':''}${result.limitations?`<p class="qa-limitations">${qaEscape(result.limitations)}</p>`:''}<div class="qa-source-heading">Supporting source passages</div><div class="qa-sources">${result.sources.map(source=>`<button data-qa-source="${turn}:${source.id}"><b>[${source.id}] ${qaEscape(source.schedule)}${source.item?' · Item '+qaEscape(source.item):''}</b><span>${qaEscape(source.filename)} · ${qaEscape(source.version)}</span><small>PDF page ${source.page}${source.end_page!==source.page?'–'+source.end_page:''} · Open source →</small><q>${qaEscape(source.text.slice(0,220))}…</q></button>`).join('')}</div><small class="qa-timing">${(result.elapsed_ms/1000).toFixed(1)} seconds · ${qaEscape(result.mode)}${result.cached?' · cached':''}</small></article>`);
    reportAssistant.history.push({role:'user',content:question},{role:'assistant',content:result.answer});
    qaEl('qa-thread').querySelectorAll('[data-qa-source]').forEach(button=>button.onclick=()=>openQASource(reportAssistant.sources.get(button.dataset.qaSource)));
  }catch(error){thread.insertAdjacentHTML('beforeend',`<article class="qa-message assistant"><p role="alert">${qaEscape(error.message)}</p><p>You can retry the question. No answer was generated.</p></article>`);}
  finally{reportAssistant.busy=false;qaEl('qa-send').disabled=false;qaEl('qa-pending').hidden=true;thread.scrollTop=thread.scrollHeight;}
}
let qaPdf=null;
function openQASource(source){
  if(typeof openPdf==='function'){openPdf(source.document,source.page,source.schedule+' '+source.item);return;}
  qaPdf={source,page:source.page,total:reportAssistant.state.documents.find(d=>d.id===source.document)?.pages||source.end_page};renderQAPdf();qaEl('pdf-dialog').showModal();
}
function renderQAPdf(){const p=qaPdf;qaEl('pdf-title').textContent=p.source.schedule+' '+p.source.item+' · Page '+p.page;qaEl('pdf-frame').src=`/api/documents/${p.source.document}/pages/${p.page}.png`;qaEl('pdf-new').href=`/api/documents/${p.source.document}/pdf#page=${p.page}`;qaEl('pdf-page').value=p.page;qaEl('pdf-page').max=p.total;qaEl('pdf-total').textContent='of '+p.total;qaEl('pdf-prev').disabled=p.page<=1;qaEl('pdf-next').disabled=p.page>=p.total;}
if(qaEl('qa-form')){
  qaEl('qa-form').onsubmit=event=>{event.preventDefault();const question=qaEl('qa-question').value;qaEl('qa-question').value='';askReport(question);};
  qaEl('qa-question').onkeydown=event=>{if(event.key==='Enter'&&!event.shiftKey){event.preventDefault();qaEl('qa-form').requestSubmit();}};
  document.querySelectorAll('[data-qa-question]').forEach(button=>button.onclick=()=>askReport(button.dataset.qaQuestion));
  qaEl('qa-clear').onclick=()=>{if(reportAssistant.busy)return;reportAssistant.history=[];reportAssistant.sources.clear();qaEl('qa-thread').innerHTML='<div class="empty"><h3>New conversation</h3><p>Ask a question about the selected report scope.</p></div>';};
  qaEl('qa-mode').onchange=()=>{qaEl('qa-model-badge').textContent=qaEl('qa-mode').value==='fast'?'Quick source retrieval':qaEl('qa-model').value+' · local';qaEl('qa-send').disabled=reportAssistant.busy||(qaEl('qa-mode').value!=='fast'&&!reportAssistant.state?.available);qaEl('qa-status').textContent=qaEl('qa-mode').value==='fast'?'Quick mode returns cited source excerpts without waiting for language-model generation.':'Local model synthesis: concise explanations; generation takes longer than source retrieval.';};
  qaEl('qa-model').onchange=()=>{qaEl('qa-model-badge').textContent=qaEl('qa-model').value+' · local';};
  qaEl('qa-scope').onchange=()=>{reportAssistant.history=[];qaEl('qa-status').textContent='Document scope changed. Follow-up context has been reset; visible earlier answers retain their original sources.';};
  if(typeof openPdf!=='function'){
    qaEl('close-pdf').onclick=()=>qaEl('pdf-dialog').close();qaEl('pdf-prev').onclick=()=>{qaPdf.page--;renderQAPdf();};qaEl('pdf-next').onclick=()=>{qaPdf.page++;renderQAPdf();};qaEl('pdf-page').onchange=()=>{const n=Number(qaEl('pdf-page').value);if(Number.isInteger(n)&&n>=1&&n<=qaPdf.total){qaPdf.page=n;renderQAPdf();}};
  }
  initReportAssistant();
}
