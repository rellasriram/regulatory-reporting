'use strict';
const $ = id => document.getElementById(id);
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let docs = [], active = null, selected = null, schedule = '', tab = 'explore', graphData = null;
async function api(url, options) {
  const response = await fetch(url, options); const payload = await response.json();
  if (!response.ok) throw new Error(payload.error || 'Request failed'); return payload;
}
function notice(text, error = false) { $('notice').hidden = false; $('notice').classList.toggle('error', error); $('notice').textContent = text; }
function download(data, name) { const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], {type:'application/json'})); const a = document.createElement('a'); a.href = url; a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000); }
async function refresh(preferred) {
  docs = await api('/api/documents'); $('metric-docs').textContent = docs.length; $('nav-doc-count').textContent = docs.length;
  const options = docs.map(d => `<option value="${esc(d.id)}">${esc(d.version)} · ${esc(d.kind)} · ${esc(d.filename)}</option>`).join('');
  $('version').innerHTML = options || '<option value="">No documents yet</option>';
  $('baseline').innerHTML = options;
  if (docs.length) { $('version').value = preferred || docs[0].id; await loadDocument(); }
  else { $('items').innerHTML = '<div class="empty"><div class="empty-icon">▤</div><h3>Start with the source</h3><p>Upload an instruction book, reporting form, or supplemental revision to explore its content.</p><button class="primary" onclick="document.getElementById(\'upload-dialog\').showModal()">Upload your first PDF</button></div>'; }
  renderLibrary();
}
async function loadDocument() {
  active = await api('/api/documents/' + $('version').value); selected = null;
  const d = active.document; $('metric-schedules').textContent = d.schedules.filter(s => /^(HC|HI)(-|$)/.test(s)).length;
  $('metric-sections').textContent = active.sections.length.toLocaleString();
  $('metric-codes').textContent = new Set(active.sections.flatMap(s => [...s.explicit_codes, ...s.catalog_codes])).size;
  $('document-meta').innerHTML = `<span class="document-status"><i></i>Indexed</span><span>${d.pages.toLocaleString()} pages</span><span>${d.kind === 'form' ? 'Reporting form' : d.kind === 'supplement' ? 'Supplemental revisions' : 'Instructions'}</span>`;
  $('active-source-name').textContent = d.filename;
  $('active-kind').textContent = d.kind === 'form' ? 'Reporting form' : d.kind === 'supplement' ? 'Supplement' : 'Instructions';
  const mapped = active.sections.filter(s => s.explicit_codes.length || s.catalog_codes.length).length;
  const percent = Math.round(mapped / Math.max(1, active.sections.length) * 100);
  $('coverage-label').textContent = `${mapped.toLocaleString()} / ${active.sections.length.toLocaleString()}`;
  $('coverage-bar').style.width = percent + '%';
  $('version-context').textContent = `${docs.filter(v => v.kind === d.kind).length} ${d.kind} version${docs.filter(v => v.kind === d.kind).length === 1 ? '' : 's'}`;
  schedule = d.schedules.includes(schedule) ? schedule : d.schedules.find(s => s.startsWith('HC-C')) || d.schedules[0];
  const base = docs.find(v => v.kind === d.kind && v.version < d.version); $('baseline').value = base?.id || docs.find(v => v.id !== d.id && v.kind === d.kind)?.id || d.id;
  $('comparison').innerHTML = '<div class="empty">Click Run comparison to compare the selected document with its baseline.</div>';
  $('inspector').innerHTML = '<div class="empty"><div class="empty-icon">↗</div><h3>Follow the evidence</h3><p>Select a section to inspect its text, MDRM mappings, and original PDF.</p></div>';
  renderSchedules(); selectScheduleItem(); document.dispatchEvent(new CustomEvent('atlas-document-changed')); if (tab === 'graph') await renderGraph();
}
function renderSchedules() {
  if (!active) return;
  const all = active.document.schedules; $('schedule-count').textContent = all.length;
  $('schedule-list').innerHTML = all.filter(s => s.toLowerCase().includes($('schedule-search').value.toLowerCase())).map(s => `<button class="schedule-button ${s === schedule ? 'active' : ''}" data-schedule="${esc(s)}">${esc(s)}<span>${active.sections.filter(x => x.schedule === s).length}</span></button>`).join('');
  document.querySelectorAll('[data-schedule]').forEach(b => b.onclick = () => { schedule = b.dataset.schedule; renderSchedules(); selectScheduleItem(); });
}
function selectScheduleItem() {
  const section = active.sections.find(s => s.schedule === schedule && s.item) || active.sections.find(s => s.schedule === schedule);
  if (section) inspect(section.key); else renderItems();
}
function renderItems() {
  if (!active) return;
  const q = $('search').value.toLowerCase(); $('schedule-label').textContent = schedule + ' / INSTRUCTIONS & EVIDENCE';
  const sections = active.sections.filter(s => s.schedule === schedule && (!$('items-only').checked || s.item) && [s.item, s.title, s.text, ...s.explicit_codes, ...s.catalog_codes].join(' ').toLowerCase().includes(q));
  $('evidence-heading').textContent = schedule.startsWith('HC') || schedule.startsWith('HI') ? `Schedule ${schedule}` : schedule;
  $('result-count').innerHTML = `<b>${sections.length}</b> evidence sections`;
  $('items').innerHTML = sections.map(s => `<button class="item ${selected?.key === s.key ? 'active' : ''}" data-key="${esc(s.key)}" aria-pressed="${selected?.key === s.key}"><div class="item-top"><span class="item-id">${s.item ? 'ITEM '+esc(s.item) : 'GENERAL GUIDANCE'}${s.part ? '<span class="part-tag">PART '+esc(s.part)+'</span>' : ''}</span><span class="item-page">${icon('file')} ${s.page}${s.end_page !== s.page ? '–'+s.end_page : ''}</span></div><strong>${esc(displayTitle(s))}</strong><p>${esc(s.text.replace(/^Line items?[^\n]*\n/i, '').slice(0,180))}</p><div class="item-bottom"><div class="codes">${[...new Set([...s.explicit_codes,...s.catalog_codes])].slice(0,3).map(c => `<span class="code">${esc(c)}</span>`).join('') || '<span class="no-codes">Instruction evidence</span>'}</div><span class="item-arrow">${icon('arrow')}</span></div></button>`).join('') || `<div class="empty"><div class="empty-icon">${icon('search')}</div><h3>No matching evidence</h3><p>Try another schedule or a different search term.</p></div>`;
  document.querySelectorAll('[data-key]').forEach(b => b.onclick = () => inspect(b.dataset.key));
}
function inspect(key) {
  selected = active.sections.find(s => s.key === key); if (!selected) return;
  const s = selected;
  $('inspector').innerHTML = `<div class="inspector-meta"><span class="type-badge">${esc(s.schedule)}</span><span>${s.part ? 'Part '+esc(s.part)+' · ' : ''}${s.item ? 'Item '+esc(s.item) : 'General guidance'}</span></div><h3>${esc(displayTitle(s))}</h3><div class="source-document"><div class="source-doc-icon">${icon('file')}</div><div><span>ORIGINAL SOURCE</span><strong>${esc(active.document.filename)}</strong><small>${prettyDate(active.document.version)} · Pages ${s.page}${s.end_page !== s.page ? '–'+s.end_page : ''}</small></div><span class="source-check">${icon('shield')}</span></div><button class="source-link" id="source-open"><span>${icon('external')}Open source page</span><span>Page ${s.page} ${icon('arrow')}</span></button><div class="section-label"><span>INSTRUCTION EVIDENCE</span><span class="small-label">PDF TEXT</span></div><div class="evidence-text">${esc(s.text)}</div><div class="section-label"><span>MDRM REFERENCES</span><span class="count-badge">${new Set([...s.explicit_codes,...s.catalog_codes]).size}</span></div><div class="mapping-list">${s.explicit_codes.map(c => `<div class="mapping-row"><code>${esc(c)}</code><span class="mapping-origin pdf">${icon('filecheck')}PDF reference</span></div>`).join('')}${s.catalog_codes.filter(c => !s.explicit_codes.includes(c)).map(c => `<div class="mapping-row"><code>${esc(c)}</code><span class="mapping-origin">${icon('graph')}Catalog mapping</span></div>`).join('') || (!s.explicit_codes.length ? '<p class="hint">No MDRM mapping identified for this section.</p>' : '')}</div><details class="extraction-note"><summary>${icon('shield')}Evidence & mapping notes</summary><p>Catalog mappings come from the existing schedule dictionary and are not version-verified. Extraction may include adjacent text. Verify the original source.</p></details><button class="secondary history-button" id="item-history">${icon('history')}Compare version history${icon('arrow')}</button>`;
  $('source-open').onclick = () => openPdf(active.document.id, s.page, s.title); $('item-history').onclick = () => { setTab('changes'); runCompare(s.key); };
  renderItems();
}
let pdfState = null;
function renderPdfPage() {
  const p = pdfState; $('pdf-page').value = p.page; $('pdf-page').max = p.total;
  $('pdf-total').textContent = 'of ' + p.total;
  $('pdf-title').textContent = `${p.title || 'Source document'} · Page ${p.page}`;
  $('pdf-frame').src = `/api/documents/${encodeURIComponent(p.id)}/pages/${p.page}.png${p.highlight?"?"+new URLSearchParams(p.highlight):""}`;
  $('pdf-new').href = `/api/documents/${encodeURIComponent(p.id)}/pdf#page=${p.page}`;
  $('pdf-prev').disabled = p.page <= 1; $('pdf-next').disabled = p.page >= p.total;
}
function openPdf(id, page, title, highlight = null) {
  pdfState = {id, page, title, highlight, total: docs.find(d => d.id === id)?.pages || page};
  renderPdfPage(); $('pdf-dialog').showModal();
}
$('pdf-prev').onclick = () => { if(pdfState.page > 1) { pdfState.page--; renderPdfPage(); } };
$('pdf-next').onclick = () => { if(pdfState.page < pdfState.total) { pdfState.page++; renderPdfPage(); } };
$('pdf-page').onchange = () => { const page = Number($('pdf-page').value); if(Number.isInteger(page) && page >= 1 && page <= pdfState.total) { pdfState.page = page; renderPdfPage(); } };

function setTab(name) {
  tab = name; document.body.dataset.view=name; history.replaceState({}, '', location.pathname + '?view=' + name); document.querySelectorAll('.view').forEach(v => v.hidden = v.id !== name); document.querySelectorAll('[data-tab]').forEach(b => b.classList.toggle('active', b.dataset.tab === name));
  const titles = {explore:'Document explorer',changes:'Version comparison',graph:'Knowledge graph',library:'Document library',qa:'Report assistant',impact:'Impact analysis',sources:'Source data'};
  $('title').innerHTML = titles[name] + '<span class="title-dot">.</span>';
  $('subtitle').textContent = {explore:'Every requirement. Every version. Connected to the source.',changes:'Understand what changed. Trace every difference to its evidence.',graph:'Explore the connections between versions, schedules, and reporting items.',library:'A single source of truth for your regulatory reporting documents.',qa:'Ask report-wide questions and verify every answer against cited sources.',impact:'Review model proposals, execute reporting rules, and trace every difference.',sources:'Inspect the actual records, mappings, and rules behind your reporting values.'}[name];
  const guidance = {
    explore:['Understand a reporting requirement','Choose a document and schedule. Select an item to read its instructions and open the original source page.','Compare versions','changes'],
    changes:['Identify what changed between versions','Choose an older baseline and run comparison. Inspect a difference, then rank related items to explore potential impact.','Assess implementation impact','impact'],
    impact:['Investigate reporting impact','Run the local model against report evidence and current inputs. Review the proposed rule and calculated record contributions.','Inspect source data','sources'],
    sources:['Start with the actual inputs','Edit source rows, replace files or update mappings. Every saved change is validated before calculation.','Run impact analysis','impact'],
    graph:['Trace the full reporting network','Start with all schedules. Search or select a node to inspect its sources and connected items, then narrow the graph if needed.','Explore source documents','explore'],
    qa:['Ask questions across the report','Choose a local model and document scope. Ask a question, then open the cited sources to verify the answer.','Explore source documents','explore'],
    library:['Build your version history','Upload dated forms, instructions, or supplemental revisions. Each version adds evidence and updates the document graph.','Upload a document','upload']
  }[name];
  $('purpose-title').textContent = guidance[0]; $('purpose-copy').textContent = guidance[1];
  $('purpose-next').innerHTML = esc(guidance[2]) + icon('arrow');
  $('purpose-next').onclick = () => guidance[3] === 'upload' ? $('upload-dialog').showModal() : setTab(guidance[3]);
  $('breadcrumb').textContent = {explore:'Document explorer',changes:'Version comparison',graph:'Knowledge graph',library:'Document library',qa:'Report assistant',impact:'Impact analysis',sources:'Source data'}[name];
  if(['impact','sources'].includes(name)&&typeof implementationUI!=='undefined')implementationUI.open(name);
  if (name === 'graph') renderGraph().catch(e => notice(e.message, true));
}
let comparisonResult = null, comparisonDetail = null, comparisonSelection = null, comparisonRequest = 0;
async function runCompare(focusKey) {
  if(!active) return notice('Upload two dated documents to compare versions.',true);
  if($('baseline').value===active.document.id) return notice('Choose a baseline different from the selected document.',true);
  const button=$('run-compare');button.disabled=true;button.textContent='Comparing versions…';
  try {
    const result=await api(`/api/compare?before=${encodeURIComponent($('baseline').value)}&after=${active.document.id}`);
    comparisonResult=result; comparisonSelection=null; comparisonDetail=null;
    const wording=result.changes.filter(c=>c.wording_changed), formatting=result.changes.length-wording.length;
    $('comparison').innerHTML=`<div class="comparison-overview"><div><h2>${prettyDate(result.before.version)} <span>→</span> ${prettyDate(result.after.version)}</h2><p>Read the old and new wording side by side. Open original pages to verify highlighted changes.</p></div><div class="comparison-totals"><span><b>${wording.length}</b>text candidates</span><span><b>${formatting}</b>formatting only</span><span><b>${result.unchanged}</b>unchanged sections</span></div></div><div class="compare-filter-bar"><div class="evidence-search">${icon('search')}<input id="change-search" type="search" placeholder="Find a schedule, item, or changed wording…" aria-label="Filter changes"></div><select id="change-schedule" aria-label="Schedule filter"><option value="">All schedules</option>${[...new Set(result.changes.map(c=>(c.after||c.before).schedule))].sort().map(s=>`<option>${esc(s)}</option>`).join('')}</select><select id="change-quality" aria-label="Alignment filter"><option value="all">All alignment levels</option><option value="matched_item">Matched line items</option><option value="check_alignment">Check extraction alignment</option><option value="guidance">General guidance</option><option value="unpaired">Unpaired identities</option></select><select id="change-numeric" aria-label="Numeric differences"><option value="all">All wording</option><option value="numbers">Numbers / thresholds changed</option></select><select id="change-status" aria-label="Change type"><option value="all">All change types</option><option value="modified">Modified</option><option value="added">Added</option><option value="removed">Removed</option></select><label><input id="wording-only" type="checkbox" checked>Hide formatting-only differences</label></div><div class="comparison-workspace"><aside id="change-list" class="change-list"></aside><div id="change-detail" class="change-detail"><div class="empty">Select a change to read the baseline and selected version.</div></div></div>`;
    const paint=()=>{
      const query=$('change-search').value.toLowerCase(),status=$('change-status').value;
      const rows=result.changes.filter(c=>(!$('change-schedule').value||(c.after||c.before).schedule===$('change-schedule').value)&&($('change-quality').value==='all'||c.alignment===$('change-quality').value)&&($('change-numeric').value==='all'||c.numeric_change)&&(!$('wording-only').checked||c.wording_changed)&&(status==='all'||c.status===status)&&[c.key,(c.after||c.before).title,...(c.after||c.before).explicit_codes,...(c.after||c.before).catalog_codes,c.added_excerpt,c.removed_excerpt].join(' ').toLowerCase().includes(query));
      $('change-list').innerHTML=`<div class="change-list-heading">${rows.length} matching changes</div>`+rows.map(c=>{const s=c.after||c.before;return `<button class="change-row ${comparisonSelection===c.key?'active':''}" data-change-key="${esc(c.key)}"><span class="change-row-meta"><b>${esc(s.schedule)}${s.part?' · Part '+esc(s.part):''}${s.item?' · '+esc(s.item):''}</b><span class="status ${c.status}">${c.status}</span></span><strong>${esc(displayTitle(s))}</strong><small>${c.wording_changed?`+${c.added_words} / −${c.removed_words} words`:'Formatting / extraction difference'}</small></button>`;}).join('')||'<div class="empty">No changes match these filters.</div>';
      $('change-list').querySelectorAll('[data-change-key]').forEach(b=>b.onclick=()=>selectComparison(b.dataset.changeKey,paint));
      return rows;
    };
    const applyFilters=()=>{const visible=paint();if(!visible.some(c=>c.key===comparisonSelection)){comparisonRequest++;comparisonSelection=null;if(visible[0])selectComparison(visible[0].key,paint);else $('change-detail').innerHTML='<div class="empty">No changes match these filters.</div>';}};
    ['change-schedule','change-quality','change-numeric','change-status','wording-only'].forEach(id=>$(id).onchange=applyFilters);
    $('change-search').oninput=applyFilters;
    const rows=paint();
    const first=rows.find(c=>c.key===focusKey)||rows.find(c=>(c.after||c.before).item)||rows[0];
    if(first) await selectComparison(first.key,paint);
    if(focusKey&&!result.changes.some(c=>c.key===focusKey)) notice('This section has identical text in these versions. Try a changed item in the list.');
  } catch(e){notice(e.message,true);}finally{button.disabled=false;button.textContent='Run comparison';}
}
async function selectComparison(key,repaint){
  comparisonSelection=key;if(repaint)repaint();const request=++comparisonRequest;
  $('change-detail').innerHTML='<div class="empty">Preparing side-by-side evidence and PDF highlights…</div>';
  try{
    const result=comparisonResult;
    const detail=await api(`/api/compare/section?before=${result.before.id}&after=${result.after.id}&key=${encodeURIComponent(key)}`);
    if(request!==comparisonRequest)return;comparisonDetail=detail;
    const change=result.changes.find(c=>c.key===key),s=detail.after||detail.before;
    const fragments=side=>detail.diff[side].filter(r=>r.changed).map(r=>r.text).join(' ');
    const before=fragments('before'),after=fragments('after');
    $('change-detail').innerHTML=`<div class="change-detail-heading"><div><span class="eyebrow">${esc(s.schedule)}${s.part?' · PART '+esc(s.part):''}${s.item?' · ITEM '+esc(s.item):''}</span><h2>${esc(displayTitle(s))}</h2></div><span class="status ${change.status}">${change.status}</span></div><div class="change-explanation"><h3>What changed in the text?</h3><div class="${change.alignment==='matched_item'?'hint':'alignment-warning'}">${esc(change.alignment_note)} This is an unverified text candidate, not a compliance finding.</div>${!detail.diff.wording_changed?'<p>The extracted words are identical. This difference comes from layout or extraction order.</p>':`<p><b>${detail.diff.added_words} words added</b> and <b>${detail.diff.removed_words} words removed</b>. ${change.status==='added'?'This section appears only in the selected version.':change.status==='removed'?'This section is absent from the selected version.':'Red marks removed wording; blue marks new wording.'}</p>${before?`<div><span>Removed</span><q>${esc(before.slice(0,400))}${before.length>400?'…':''}</q></div>`:''}${after?`<div><span>Added</span><q>${esc(after.slice(0,400))}${after.length>400?'…':''}</q></div>`:''}`}<small>Text differences require source review before deciding regulatory impact.</small></div><div class="comparison-reading-controls"><label><input id="changes-only" type="checkbox" checked>Changed passages only</label><button class="secondary" id="compare-originals">${icon('files')}Compare original PDF pages</button><button class="secondary" id="rank-comparison">${icon('sparkles')}Find related items</button></div><div class="side-by-side-text">${['before','after'].map(side=>`<article class="version-pane ${side}"><div class="version-pane-heading"><span>${side==='before'?'BASELINE · OLD WORDING':'SELECTED · NEW WORDING'}</span><strong>${prettyDate(detail[side+'_document'].version)}</strong><button data-open-side="${side}" ${!detail[side]?'disabled':''}>${icon('external')}Highlighted PDF</button></div><div class="version-text" id="text-${side}"></div></article>`).join('')}</div><p><button class="secondary" id="assess-implementation">Assess implementation impact →</button></p><div id="comparison-impact"></div>`;
    const renderText=()=>['before','after'].forEach(side=>{
      const runs=detail.diff[side];
      $('text-'+side).innerHTML=runs.length?runs.map(run=>{
        let text=run.text;
        if(!run.changed&&$('changes-only').checked&&text.split(' ').length>85){const tokens=text.split(' ');text=tokens.slice(0,35).join(' ')+' … [unchanged text omitted] … '+tokens.slice(-35).join(' ');}
        return run.changed?`<mark class="${side==='before'?'removed-text':'added-text'}">${esc(text)}</mark>`:esc(text);
      }).join(' '):'<p class="empty">This section is not present in this version.</p>';
    });
    $('changes-only').onchange=renderText;renderText();
    document.querySelectorAll('[data-open-side]').forEach(b=>b.onclick=()=>openComparedSource(b.dataset.openSide));
    $('assess-implementation').onclick=()=>implementationUI.openForItem(s,result.before.id,result.after.id);
    $('compare-originals').onclick=()=>openPdfComparison(detail);
    $('rank-comparison').onclick=async()=>{
      const b=$('rank-comparison');b.disabled=true;b.textContent='Ranking related items…';
      try{const ranked=await api('/api/document-impact',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({before:result.before.id,after:result.after.id,key})});
        $('comparison-impact').innerHTML=`<div class="impact-results"><h3>Potentially related reporting items</h3><p>${esc(ranked.method)}</p>${ranked.results.map(r=>`<button class="source-link" data-related="${esc(r.key)}"><span>${esc(r.schedule)} · ${esc(r.item)} — ${esc(r.title)}</span><span>${r.score} similarity →</span></button>`).join('')}</div>`;
        document.querySelectorAll('[data-related]').forEach(button=>button.onclick=()=>{const item=active.sections.find(s=>s.key===button.dataset.related);schedule=item.schedule;setTab('explore');renderSchedules();inspect(item.key);});
      }catch(e){notice(e.message,true);}finally{b.disabled=false;b.innerHTML=icon('sparkles')+'Find related items';}
    };
  }catch(e){$('change-detail').innerHTML=`<div class="empty">${esc(e.message)}</div>`;}
}
function sourceHighlight(side){return {before:comparisonResult.before.id,after:comparisonResult.after.id,key:comparisonSelection,side};}
function openComparedSource(side){const d=comparisonDetail,section=d[side];if(!section)return;openPdf(d[side+'_document'].id,d.highlight_pages[side][0]?.page||section.page,section.title,sourceHighlight(side));}
let dualPdf=null;
function openPdfComparison(detail){dualPdf={detail,pages:{before:detail.highlight_pages.before[0]?.page||detail.before?.page||1,after:detail.highlight_pages.after[0]?.page||detail.after?.page||1}};renderDualPdf();$('compare-pdf-dialog').showModal();}
function renderDualPdf(){
  $('compare-pdf-content').innerHTML=['before','after'].map(side=>{const d=dualPdf.detail,section=d[side],doc=d[side+'_document'],page=dualPdf.pages[side],context=sourceHighlight(side),query=new URLSearchParams(context);
    return `<article class="dual-pdf-pane"><div class="dual-pdf-heading"><div><b>${side==='before'?'Baseline · removals in red':'Selected · additions in blue'}</b><span>${prettyDate(doc.version)}</span></div><div><button data-pdf-move="${side}:-1" ${page<=1?'disabled':''}>←</button><label>Page <input data-dual-page="${side}" type="number" min="1" max="${doc.pages}" value="${page}"></label><span>/ ${doc.pages}</span><button data-pdf-move="${side}:1" ${page>=doc.pages?'disabled':''}>→</button></div></div>${section?`<div class="highlight-page-links">${d.highlight_pages[side].map(p=>`<button data-pdf-jump="${side}:${p.page}">Page ${p.page}: ${p.words} highlighted words</button>`).join('')||'No changed words matched on the source pages.'}</div><div class="dual-pdf-scroll"><img alt="${side==='before'?'Baseline':'Selected'} original PDF with changed words highlighted" src="/api/documents/${doc.id}/pages/${page}.png?${query}"></div>`:'<div class="empty">Section not present in this version.</div>'}</article>`;}).join('');
  document.querySelectorAll('[data-pdf-move]').forEach(b=>b.onclick=()=>{const[side,delta]=b.dataset.pdfMove.split(':');dualPdf.pages[side]+=Number(delta);renderDualPdf();});
  document.querySelectorAll('[data-pdf-jump]').forEach(b=>b.onclick=()=>{const[side,page]=b.dataset.pdfJump.split(':');dualPdf.pages[side]=Number(page);renderDualPdf();});
  document.querySelectorAll('[data-dual-page]').forEach(input=>input.onchange=()=>{const value=Number(input.value),side=input.dataset.dualPage;if(Number.isInteger(value)&&value>=1&&value<=dualPdf.detail[side+'_document'].pages){dualPdf.pages[side]=value;renderDualPdf();}});
}
$('close-compare-pdf').onclick=()=>$('compare-pdf-dialog').close();

function renderLibrary() {
  $('library-list').innerHTML = `<div class="library-table-head"><span>DOCUMENT</span><span>EFFECTIVE DATE</span><span>CONTENT</span><span>STATUS</span><span></span></div>` + docs.map(d => `<div class="library-row"><div class="library-document"><div class="library-icon">${icon('file')}</div><div><strong>${esc(d.filename)}</strong><small>${d.kind === 'form' ? 'Reporting form' : d.kind === 'supplement' ? 'Supplemental revisions' : 'Instructions'}<span>PDF</span></small></div></div><div class="library-date">${prettyDate(d.version)}</div><div class="library-content">${d.pages.toLocaleString()} pages<small>${d.section_count.toLocaleString()} sections</small></div><span class="badge"><i></i>Indexed</span><button class="secondary" data-doc="${esc(d.id)}">Explore ${icon('arrow')}</button></div>`).join('') || '<div class="empty">Your library is empty. Upload a PDF to get started.</div>';
  document.querySelectorAll('[data-doc]').forEach(b => b.onclick = async () => { $('version').value = b.dataset.doc; await loadDocument(); setTab('explore'); });
}
const knowledge = {doc:null, scale:1, x:0, y:0, selected:null, hover:null, focus:false, drag:null, moved:false, nodes:[], edges:[], allNodes:new Map(), request:0};
const graphColors = {version:'#234f9b', schedule:'#3b76ea', evidence:'#86a9e7', mdrm:'#c3a579', prior_evidence:'#c5cddb'};
async function renderGraph() {
  if (!active) { $('graph-summary').textContent = 'Upload a document to build its knowledge graph.'; return; }
  if (knowledge.doc !== active.document.id) {
    const request = ++knowledge.request;
    $('graph-summary').textContent = 'Loading the complete document graph…';
    const data = await api(`/api/documents/${active.document.id}/graph`);
    if (request !== knowledge.request) return;
    graphData = data; knowledge.doc = active.document.id; knowledge.selected = null; knowledge.focus = false;
    knowledge.allNodes = new Map(data.nodes.map(n => [n.id,n]));
    $('graph-schedule').innerHTML = '<option value="">All schedules</option>' + active.document.schedules.map(s => `<option value="${esc(s)}">${esc(s)}</option>`).join('');
    $('graph-search').value = '';
  }
  updateKnowledge(true);
}
function updateKnowledge(fit = false) {
  if (!graphData) return;
  const lineage=$('graph-mode').value==='implementation';$('graph-history').disabled=lineage;
  $('unified-lineage').hidden=!lineage;document.querySelector('.graph-viewport').hidden=lineage;
  if(lineage&&typeof implementationUI!=='undefined'){implementationUI.renderGraph(graphData);return;}
  const overview = $('graph-mode').value === 'overview' && !$('graph-search').value.trim() && !knowledge.focus;
  const scope = $('graph-schedule').value, history = $('graph-history').checked;
  let nodes = graphData.nodes.filter(n => !['report','logic','column','table','source'].includes(n.kind)).filter(n => history || (!n.historical_only && n.kind !== 'prior_evidence' && !(n.kind === 'version' && n.id !== active.document.id)));
  if (scope) {
    const keep = new Set(nodes.filter(n => n.kind === 'version' || n.schedule === scope).map(n => n.id));
    for (const e of graphData.edges) if (keep.has(e.source) && knowledge.allNodes.get(e.target)?.kind === 'mdrm') keep.add(e.target);
    nodes = nodes.filter(n => keep.has(n.id));
  }
  if (!history) {
    const keep = new Set(nodes.filter(n => n.kind !== 'mdrm').map(n => n.id));
    graphData.edges.forEach(e => { if(keep.has(e.source) && knowledge.allNodes.get(e.target)?.kind === 'mdrm') keep.add(e.target); });
    nodes = nodes.filter(n => keep.has(n.id));
  }
  const q = $('graph-search').value.trim().toLowerCase();
  knowledge.matches = q ? nodes.filter(n => [n.label,n.title,n.schedule,n.part].join(' ').toLowerCase().includes(q)) : [];
  if (q) {
    const matchedIds = new Set(knowledge.matches.map(n => n.id));
    const keep = new Set(matchedIds);
    for (const e of graphData.edges) {
      if (matchedIds.has(e.source)) keep.add(e.target);
      if (matchedIds.has(e.target)) keep.add(e.source);
    }
    nodes = nodes.filter(n => keep.has(n.id));
  }
  if (knowledge.focus && knowledge.selected) {
    const keep = new Set([knowledge.selected]);
    graphData.edges.forEach(e => { if(e.source === knowledge.selected) keep.add(e.target); if(e.target === knowledge.selected) keep.add(e.source); });
    nodes = nodes.filter(n => keep.has(n.id));
  }
  const visible = new Set(nodes.map(n => n.id));
  knowledge.nodes = nodes;
  knowledge.edges = graphData.edges.filter(e => visible.has(e.source) && visible.has(e.target));
  if(overview) {
    const hubs=nodes.filter(n=>n.kind==='version'||n.kind==='schedule');
    const hubIds=new Set(hubs.map(n=>n.id));
    const aggregate=new Map();
    knowledge.edges.filter(e=>hubIds.has(e.source)&&hubIds.has(e.target)).forEach(e=>aggregate.set(e.source+'|'+e.target+'|'+e.type,e));
    knowledge.nodes=hubs; knowledge.edges=[...aggregate.values()]; nodes=hubs;
  }
  knowledge.overview=overview;

  const schedules = nodes.filter(n => n.kind === 'schedule').sort((a,b) => a.label.localeCompare(b.label));
  const columns = scope || knowledge.focus ? 1 : Math.min(5, Math.max(1, Math.ceil(Math.sqrt(schedules.length))));
  const gapX = 365, gapY = 330;
  const centers = new Map(schedules.map((n,i) => [n.label,{x:200+(i%columns)*gapX,y:235+Math.floor(i/columns)*gapY}]));
  const assignment = new Map();
  const present = new Map(nodes.map(n => [n.id,n]));
  for (const e of knowledge.edges) {
    const from = present.get(e.source), to = present.get(e.target);
    if (to?.kind === 'mdrm' && from?.schedule && !assignment.has(to.id)) assignment.set(to.id,from.schedule);
  }
  const buckets = new Map();
  nodes.forEach(n => {
    if (n.kind === 'version') return;
    const family = n.schedule || assignment.get(n.id) || schedules[0]?.label || 'Other';
    const center = centers.get(family) || {x:200,y:235};
    if (n.kind === 'schedule') { n.x = center.x; n.y = center.y; return; }
    const key = family+':'+n.kind;
    if (!buckets.has(key)) buckets.set(key,[]); buckets.get(key).push(n);
  });
  buckets.forEach(group => group.forEach((n,i) => {
    const center = centers.get(n.schedule || assignment.get(n.id) || schedules[0]?.label) || {x:200,y:235};
    const angle = i * 2.399963;
    let radius = 35+Math.sqrt(i/Math.max(1,group.length))*75;
    if (n.kind === 'mdrm') radius = 118+Math.sqrt(i/Math.max(1,group.length))*35;
    if (n.kind === 'prior_evidence') radius = 30+Math.sqrt(i/Math.max(1,group.length))*55;
    n.x = center.x+Math.cos(angle)*radius; n.y = center.y+Math.sin(angle)*radius;
  }));
  const versions = nodes.filter(n => n.kind === 'version');
  versions.forEach((n,i) => {n.x = (columns*gapX)/2 + (i-(versions.length-1)/2)*190; n.y = 38;});
  $('graph-summary').innerHTML = `<span><b>${nodes.length.toLocaleString()}</b> ${overview?'labeled groups':'visible nodes'}</span><span><b>${knowledge.edges.length.toLocaleString()}</b> relationships</span><span><b>${new Set(nodes.map(n => n.schedule).filter(s => /^(HC|HI)(-|$)/.test(s || ''))).size}</b> reporting schedules</span><span class="graph-scope-label">${overview?'Overview of '+graphData.nodes.length.toLocaleString()+' source nodes':scope || 'Full document'}${knowledge.focus ? ' · Selected connections' : ''}${q ? ' · '+knowledge.matches.length+' search matches' : ''}</span><button id="graph-reset">Reset view</button>`;
  $('graph-reset').onclick = () => { $('graph-schedule').value = ''; $('graph-search').value = ''; knowledge.focus = false; knowledge.selected = null; updateKnowledge(true); };
  if (fit) fitKnowledge(); else drawKnowledge();
  inspectKnowledge(knowledge.selected ? knowledge.allNodes.get(knowledge.selected) : null);
}
function fitKnowledge() {
  const canvas = $('knowledge-canvas'); if (!canvas.clientWidth || !knowledge.nodes.length) { drawKnowledge(); return; }
  const xs=knowledge.nodes.map(n=>n.x), ys=knowledge.nodes.map(n=>n.y);
  const minX=Math.min(...xs)-65, maxX=Math.max(...xs)+100, minY=Math.min(...ys)-40, maxY=Math.max(...ys)+55;
  knowledge.scale = Math.min(canvas.clientWidth/(maxX-minX), canvas.clientHeight/(maxY-minY), 2);
  knowledge.x = (canvas.clientWidth-(maxX-minX)*knowledge.scale)/2-minX*knowledge.scale;
  knowledge.y = (canvas.clientHeight-(maxY-minY)*knowledge.scale)/2-minY*knowledge.scale;
  drawKnowledge();
}
function drawKnowledge() {
  const canvas=$('knowledge-canvas'), w=canvas.clientWidth, h=canvas.clientHeight; if(!w || !h) return;
  const ratio=window.devicePixelRatio || 1; canvas.width=w*ratio; canvas.height=h*ratio;
  const ctx=canvas.getContext('2d'); ctx.setTransform(ratio,0,0,ratio,0,0); ctx.clearRect(0,0,w,h);
  ctx.save(); ctx.translate(knowledge.x,knowledge.y); ctx.scale(knowledge.scale,knowledge.scale);
  const selected = knowledge.selected || knowledge.hover;
  const linked = new Set([selected]);
  knowledge.edges.forEach(e => {if(e.source===selected) linked.add(e.target); if(e.target===selected) linked.add(e.source);});
  const byId=new Map(knowledge.nodes.map(n=>[n.id,n]));
  knowledge.edges.forEach(e => {
    const a=byId.get(e.source), b=byId.get(e.target); if(!a || !b) return;
    const focused=e.source===selected || e.target===selected;
    ctx.beginPath();ctx.moveTo(a.x,a.y);ctx.lineTo(b.x,b.y);
    ctx.strokeStyle=focused ? '#5888d9' : e.type==='REFERENCES' ? '#90aed546' : '#b6c8e132';
    ctx.lineWidth=(focused?1.5:.6)/Math.max(.6,knowledge.scale);
    ctx.setLineDash(['CATALOG_MAPPING','REVISED_IN','UNCHANGED_IN'].includes(e.type)?[3,3]:[]);ctx.stroke();
  });
  ctx.setLineDash([]);
  knowledge.nodes.forEach(n => {
    const hub=n.kind==='schedule' || n.kind==='version'; const radius=hub?8/knowledge.scale:n.kind==='mdrm'?3:2.4;
    ctx.globalAlpha=selected && !linked.has(n.id) ? .28 : 1;
    if(n.id===selected){ctx.beginPath();ctx.arc(n.x,n.y,radius+6/knowledge.scale,0,Math.PI*2);ctx.fillStyle='#477eeb22';ctx.fill();}
    ctx.beginPath();ctx.arc(n.x,n.y,radius,0,Math.PI*2);ctx.fillStyle=graphColors[n.kind] || '#8ba6cf';ctx.fill();
    if(hub || n.id===selected || (knowledge.nodes.length<=60) || (knowledge.scale>1.4 && linked.has(n.id))){
      ctx.font=`${hub?600:400} ${(hub?14:13)/knowledge.scale}px -apple-system, sans-serif`;
      const text=n.kind==='schedule'?n.label+' · '+active.sections.filter(s=>s.schedule===n.label).length+' sections':n.kind==='evidence'||n.kind==='prior_evidence'?(n.schedule+' '+n.label).slice(0,35):n.label.slice(0,35);
      const metrics=ctx.measureText(text);ctx.fillStyle='#f9fbffed';ctx.fillRect(n.x+radius+3/knowledge.scale,n.y-11/knowledge.scale,metrics.width+6/knowledge.scale,20/knowledge.scale);
      ctx.fillStyle=hub?'#203d67':'#334b6b';ctx.fillText(text,n.x+radius+6/knowledge.scale,n.y+3/knowledge.scale);
    }
  });
  ctx.restore();ctx.globalAlpha=1;
  if(!knowledge.nodes.length){ctx.fillStyle='#9babbe';ctx.font='12px -apple-system, sans-serif';ctx.textAlign='center';ctx.fillText('No matching nodes. Try a different search or reset the view.',w/2,h/2);}
}
function inspectKnowledge(node) {
  const box=$('graph-selected');
  if(!node) {
    const candidates=$('graph-search').value.trim()?knowledge.matches:knowledge.nodes.filter(n=>n.kind==='schedule');
    box.innerHTML=`<div class="graph-inspector-heading">${icon('scan')} ${$('graph-search').value.trim()?'Search results':'Explore the graph'}</div><h3>${$('graph-search').value.trim()?'Matching nodes':'All schedules, connected'}</h3><p>Choose a schedule or select a node on the canvas. Zoom in to explore individual evidence and MDRM connections.</p><div class="graph-node-list">${candidates.slice(0,80).map(n=>`<button data-knowledge-node="${esc(n.id)}"><i style="background:${graphColors[n.kind]}"></i><span>${esc(n.label)}<small>${esc(n.kind === 'schedule' ? active.sections.filter(s=>s.schedule===n.label).length+' evidence sections' : n.title || n.kind)}</small></span>${icon('arrow')}</button>`).join('')}</div>${candidates.length>80?'<p class="hint">Showing 80 matches. Refine your search to find a specific node.</p>':''}`;
  } else {
    const links=graphData.edges.filter(e=>e.source===node.id || e.target===node.id);
    box.innerHTML=`<div class="graph-inspector-heading"><i style="background:${graphColors[node.kind]}"></i>${esc(node.kind.replace('_',' '))}</div><h3>${esc(node.label)}</h3><p>${esc(node.title || (node.kind==='schedule'?'Reporting schedule and its extracted evidence.':'Connected reference in the document evidence graph.'))}</p>${node.page?`<button class="source-link" id="knowledge-source">${icon('external')}Open PDF · page ${node.page}${icon('arrow')}</button>`:''}${node.kind==='schedule'?'<button class="primary" id="knowledge-detail">Show this schedule’s items</button>':''}<button class="secondary" id="knowledge-focus">${icon('graph')}${knowledge.focus?'Show full scope':'Focus connections'}</button>${node.kind==='schedule'?'<button class="secondary" id="knowledge-schedule">Explore this schedule '+icon('arrow')+'</button>':''}<div class="section-label">${links.length} CONNECTED RELATIONSHIPS</div><div class="graph-node-list">${links.slice(0,35).map(e=>{const other=knowledge.allNodes.get(e.source===node.id?e.target:e.source);return other?`<button data-knowledge-node="${esc(other.id)}"><i style="background:${graphColors[other.kind]}"></i><span>${esc(other.label)}<small>${esc(e.type.replaceAll('_',' '))}</small></span>${icon('arrow')}</button>`:'';}).join('')}</div>${links.length>35?'<p class="hint">Showing 35 connections. Focus or search the graph to explore more. The graph export includes every relationship.</p>':''}`;
    if(node.kind==='schedule') $('knowledge-detail').onclick=()=>{ $('graph-mode').value='detail';$('graph-schedule').value=node.schedule;knowledge.focus=false;knowledge.selected=null;updateKnowledge(true);};
    if(node.page) $('knowledge-source').onclick=()=>openPdf(node.document || active.document.id,node.page,node.title || node.label);
    $('knowledge-focus').onclick=()=>{knowledge.focus=!knowledge.focus;updateKnowledge(true);};
    if(node.kind==='schedule') $('knowledge-schedule').onclick=()=>{schedule=node.label;setTab('explore');renderSchedules();selectScheduleItem();};
  }
  box.querySelectorAll('[data-knowledge-node]').forEach(b=>b.onclick=()=>selectKnowledge(b.dataset.knowledgeNode));
}
function selectKnowledge(id) {
  knowledge.selected=id; const node=knowledge.allNodes.get(id); if(!node) return;
  if(knowledge.focus) updateKnowledge(true); else {inspectKnowledge(node);drawKnowledge();}
}
function graphPoint(event){const r=$('knowledge-canvas').getBoundingClientRect();return{x:(event.clientX-r.left-knowledge.x)/knowledge.scale,y:(event.clientY-r.top-knowledge.y)/knowledge.scale};}
function graphHit(point){let closest=null,distance=10/knowledge.scale;knowledge.nodes.forEach(n=>{const d=Math.hypot(n.x-point.x,n.y-point.y);if(d<distance){closest=n;distance=d;}});return closest;}
const knowledgeCanvas=$('knowledge-canvas');
knowledgeCanvas.onpointerdown=e=>{knowledge.drag={x:e.clientX,y:e.clientY,panX:knowledge.x,panY:knowledge.y};knowledge.moved=false;knowledgeCanvas.setPointerCapture(e.pointerId);};
knowledgeCanvas.onpointermove=e=>{
  if(knowledge.drag){if(Math.hypot(e.clientX-knowledge.drag.x,e.clientY-knowledge.drag.y)>3)knowledge.moved=true;knowledge.x=knowledge.drag.panX+e.clientX-knowledge.drag.x;knowledge.y=knowledge.drag.panY+e.clientY-knowledge.drag.y;drawKnowledge();return;}
  const node=graphHit(graphPoint(e));knowledgeCanvas.style.cursor=node?'pointer':'grab';knowledge.hover=node?.id || null;
  const tooltip=$('graph-tooltip');tooltip.hidden=!node;
  if(node){const r=knowledgeCanvas.getBoundingClientRect();tooltip.textContent=`${node.label}${node.title?' · '+node.title:''}`;tooltip.style.left=Math.min(e.clientX-r.left+12,r.width-230)+'px';tooltip.style.top=Math.max(8,e.clientY-r.top-35)+'px';}
  drawKnowledge();
};
knowledgeCanvas.onpointerup=e=>{if(!knowledge.moved){const node=graphHit(graphPoint(e));knowledge.selected=node?.id || null;inspectKnowledge(node);drawKnowledge();}knowledge.drag=null;};
knowledgeCanvas.onpointercancel=()=>{knowledge.drag=null;};
knowledgeCanvas.onpointerleave=()=>{$('graph-tooltip').hidden=true;knowledge.hover=null;};
function zoomKnowledge(factor,x=$('knowledge-canvas').clientWidth/2,y=$('knowledge-canvas').clientHeight/2){const next=Math.max(.08,Math.min(8,knowledge.scale*factor));knowledge.x=x-(x-knowledge.x)*next/knowledge.scale;knowledge.y=y-(y-knowledge.y)*next/knowledge.scale;knowledge.scale=next;drawKnowledge();}
knowledgeCanvas.addEventListener('wheel',e=>{e.preventDefault();const r=knowledgeCanvas.getBoundingClientRect();zoomKnowledge(e.deltaY<0?1.1:.9,e.clientX-r.left,e.clientY-r.top);},{passive:false});
$('graph-mode').onchange=()=>{knowledge.focus=false;knowledge.selected=null;updateKnowledge(true);};
$('sync-neo4j').onclick=async()=>{const button=$('sync-neo4j');if(!active)return;button.disabled=true;button.textContent='Syncing graph…';try{const result=await api('/api/documents/'+active.document.id+'/neo4j',{method:'POST'});$('neo4j-result').innerHTML=`<p>Synced ${result.nodes.toLocaleString()} nodes and ${result.relationships.toLocaleString()} relationships. Open Neo4j and run:</p><pre>${esc(result.cypher)}</pre>`;}catch(error){$('neo4j-result').textContent=error.message;}finally{button.disabled=false;button.textContent='Sync this graph to Neo4j';}};
$('graph-schedule').onchange=()=>{knowledge.selected=null;knowledge.focus=false;updateKnowledge(true);};
$('graph-history').onchange=()=>updateKnowledge(true);
$('graph-search').oninput=()=>{knowledge.focus=false;knowledge.selected=null;updateKnowledge(true);};
$('graph-fit').onclick=fitKnowledge;$('graph-zoom-in').onclick=()=>zoomKnowledge(1.3);$('graph-zoom-out').onclick=()=>zoomKnowledge(1/1.3);
new ResizeObserver(()=>{if(tab==='graph')fitKnowledge();}).observe($('graph-content'));

document.querySelectorAll('[data-tab]').forEach(b => b.onclick = () => setTab(b.dataset.tab));
$('open-upload').onclick = () => $('upload-dialog').showModal(); $('close-upload').onclick = () => $('upload-dialog').close();
$('close-pdf').onclick = () => { $('pdf-dialog').close(); $('pdf-frame').removeAttribute('src'); };
$('items-only').onchange = renderItems;
$('density-toggle').onclick = () => { const compact = $('items').classList.toggle('compact'); $('density-toggle').setAttribute('aria-pressed', compact); };
document.addEventListener('keydown', e => { if(e.key === '/' && !['INPUT','TEXTAREA','SELECT'].includes(document.activeElement.tagName) && !document.querySelector('dialog[open]')) { e.preventDefault(); setTab('explore'); $('search').focus(); } });
$('version').onchange = () => loadDocument().catch(e => notice(e.message,true)); $('schedule-search').oninput = renderSchedules; $('search').oninput = renderItems;
$('run-compare').onclick = () => runCompare();
$('export').onclick = () => active ? download(active, `y9c-evidence-${active.document.version}.json`) : notice('Upload a document first.', true);
$('export-graph').onclick = () => graphData ? download(graphData, 'y9c-knowledge-graph.json') : notice('Select a document first.', true);
$('upload-form').onsubmit = async e => {
  e.preventDefault(); const button = $('run-upload'); button.disabled = true; button.textContent = 'Extracting PDF and updating graph…'; $('upload-error').textContent = '';
  try { const result = await api('/api/documents', {method:'POST',body:new FormData(e.target)}); $('upload-dialog').close(); await refresh(result.id); setTab('explore'); if (docs.some(d => d.kind === result.kind && d.version < result.version)) { setTab('changes'); await runCompare(); } notice(result.duplicate ? 'This exact PDF is already indexed. Opened the existing version.' : `Indexed ${result.section_count} sections across ${result.pages} pages. Evidence graph updated.`); }
  catch(error) { $('upload-error').textContent = error.message; }
  finally { button.disabled = false; button.textContent = 'Run extraction →'; }
};
$('import-history').onclick = async () => {
  const b = $('import-history'); b.disabled = true; b.textContent = 'Importing…';
  try { const result = await api('/api/documents/import', {method:'POST'}); await refresh(); notice(`${result.documents.length} PDFs indexed or already present. ${result.errors.length ? result.errors.map(e => e.file+': '+e.error).join(' · ') : result.documents.length ? 'Evidence graph updated.' : 'No PDFs found in historical/. Add dated PDF files, then import again.'}`, !!result.errors.length); }
  catch(e) { notice(e.message, true); } finally { b.disabled = false; b.textContent = '↻ Import historical folder'; }
};
hydrateIcons();
$('purpose-next').onclick = () => setTab('changes');
refresh().then(() => { const view = new URLSearchParams(location.search).get('view'); if (['explore','changes','graph','library','qa','impact','sources'].includes(view)) setTab(view); }).catch(e => notice(e.message, true));
