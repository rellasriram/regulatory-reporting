'use strict';
const $=id=>document.getElementById(id),esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])),num=v=>Number(v).toLocaleString(undefined,{maximumFractionDigits:3}),pretty=v=>typeof v==='string'?v:JSON.stringify(v),sign=v=>(v>0?'+':'')+num(v);
const state={documents:[],dictionary:null,entry:null,code:null,analysis:null,change:null,context:null,history:[],page:'review',pdf:null,requests:{library:0,entry:0,change:0,chat:0},busy:false};
async function api(path,options){const response=await fetch(path,options);let data;try{data=await response.json();}catch{throw Error('The local server did not return a valid response. Retry the request.');}if(!response.ok)throw Error(data.error||'Request failed');return data;}
const post=(path,body)=>api(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}),params=()=>({document:$('report-select').value,baseline:$('baseline-select').value}),dictionaryURL=code=>'/api/reporting-dictionary?'+new URLSearchParams({...params(),...(code?{code}: {})});
function status(id,message,error=false){$(id).textContent=message;$(id).classList.toggle('error',error);}
function downloadBlob(blob, name) {
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = name;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
}
function download(value,name,type='application/json'){
    downloadBlob(new Blob([typeof value==='string'?value:JSON.stringify(value,null,2)],{type}), name);
}
async function exportExcel(button, feedback, kind, data, filename) {
    if (!data) return;
    button.disabled = true;
    feedback.textContent = 'Preparing workbook…';
    try {
        const response = await fetch('/api/export/'+kind+'.xlsx', {
            method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(data),
        });
        if (!response.ok) {
            const error = await response.json().catch(() => ({}));
            throw Error(error.error || 'Excel export did not complete. Try again.');
        }
        downloadBlob(await response.blob(), filename);
        feedback.textContent = '';
    } catch (error) {
        feedback.textContent = error.message;
    } finally {
        button.disabled = false;
    }
}
function go(page){if(page==='assistant'){openAssistant();return;}state.page=page;document.querySelectorAll('.page').forEach(el=>el.hidden=el.id!==page);document.querySelectorAll('[data-page]').forEach(b=>{b.classList.toggle('active',b.dataset.page===page);b.setAttribute('aria-current',b.dataset.page===page?'page':'false');});$('location-label').textContent={review:'Change review',dictionary:'Reporting fields'}[page];$('upload-open').hidden=page!=='review';window.scrollTo({top:0,behavior:'instant'});if(!$('assistant').hidden)renderChatContext();}
const reportDate = new Intl.DateTimeFormat('en-US', {month:'long',year:'numeric',timeZone:'UTC'});
function versionOption(doc, library) {
    const duplicate = library.some(other => other.id !== doc.id && other.kind === doc.kind && other.version.slice(0,7) === doc.version.slice(0,7));
    const label = reportDate.format(new Date(doc.version + 'T00:00:00Z'));
    return `<option value="${esc(doc.id)}" title="${esc(doc.filename)}">${esc(label + (duplicate ? ' · ' + doc.filename : ''))}</option>`;
}
const historyKey = 'atlas-comparison-history-v1';
const day = 24 * 60 * 60 * 1000;
const shortVersion = date => reportDate.format(new Date(date+'T00:00:00Z'));

function readComparisonHistory() {
    try {
        const saved = JSON.parse(localStorage.getItem(historyKey) || '[]');
        return Array.isArray(saved) ? saved : [];
    } catch {
        return [];
    }
}

function renderComparisonHistory() {
    const rows = readComparisonHistory().flatMap(run => {
        const before = state.documents.find(doc => doc.id === run?.before);
        const after = state.documents.find(doc => doc.id === run?.after);
        return before && after && Number.isInteger(run.matched) ? [{...run,before,after}] : [];
    }).slice(0,4);
    const host = $('recent-comparison-list');
    $('recent-comparisons').hidden = !rows.length;
    host.innerHTML = rows.map((row,index) => `<article><div><strong>${esc(shortVersion(row.before.version))} → ${esc(shortVersion(row.after.version))}</strong><span>${num(row.matched)} matched changes${Number.isInteger(row.review)?' · '+num(row.review)+' to review':''}</span></div>
        <button class="button secondary small" type="button" data-recent-pair="${index}" ${state.busy?'disabled':''}>Compare again</button></article>`).join('');
    host.querySelectorAll('button').forEach(button => button.onclick = () => {
        const row = rows[Number(button.dataset.recentPair)];
        useVersionPair(row.before.id,row.after.id,true);
    });
}

function rememberComparison(pair,result) {
    if (result.model_unavailable) return;
    try {
        const prior = readComparisonHistory().filter(run => run?.before!==pair.baseline || run.after!==pair.document);
        const current = {
            before:pair.baseline,after:pair.document,
            matched:result.changes.filter(change => change.alignment==='matched_item').length,
            review:result.changes.filter(change => change.alignment!=='matched_item').length,
        };
        localStorage.setItem(historyKey,JSON.stringify([current,...prior].slice(0,4)));
    } catch { /* Comparison still works when browser storage is unavailable. */ }
}

function renderReviewSetup() {
    document.querySelectorAll('.setup-workflow span').forEach((step,index) => {
        if (index === (state.analysis ? 1 : 0)) step.setAttribute('aria-current','step');
        else step.removeAttribute('aria-current');
    });
    const pair = params();
    const docs = state.documents.filter(doc => doc.kind==='instructions');
    const previous = docs.find(doc => doc.id===pair.baseline);
    const current = docs.find(doc => doc.id===pair.document);
    const valid = previous && current && previous.id!==current.id;
    $('run-analysis').disabled = state.busy || !valid;
    const presets = [];
    const newest = docs[0];
    if (newest) {
        const prior = docs.find(doc => doc.version < newest.version);
        const priorYear = docs.find(doc => doc.version.slice(0,4) < newest.version.slice(0,4));
        if (prior) presets.push({before:prior,after:newest,label:'Latest two versions'});
        if (priorYear && priorYear.id!==prior?.id) presets.push({before:priorYear,after:newest,label:'Prior-year baseline'});
    }
    const presetHost = $('review-presets');
    presetHost.innerHTML = presets.map((preset,index) => `<button class="button secondary small" type="button" data-preset="${index}" aria-pressed="${preset.before.id===pair.baseline&&preset.after.id===pair.document}" ${state.busy?'disabled':''}>${preset.label}<small>${esc(shortVersion(preset.before.version))} → ${esc(shortVersion(preset.after.version))}</small></button>`).join('');
    presetHost.querySelectorAll('button').forEach(button => button.onclick = () => {
        const preset = presets[Number(button.dataset.preset)];
        useVersionPair(preset.before.id,preset.after.id);
    });
    const form = state.documents.find(doc => doc.kind==='form' && doc.version.slice(0,7)===current?.version.slice(0,7));
    const sourceList = $('review-source-list');
    const sources = [['Baseline',previous],['Under review',current],['Reporting form',form]];
    $('source-library-count').textContent = docs.length === 1 ? '1 indexed version' : num(docs.length)+' indexed versions';
    sourceList.innerHTML = sources.map(([role,doc],index) => `<div class="source-preflight-row"><div><span>${role}</span>
        <strong>${doc?esc(shortVersion(doc.version)):role==='Reporting form'?'No same-month form indexed':'Select a version'}</strong>
        ${doc?`<small title="${esc(doc.filename)}">${num(doc.pages)} PDF pages · ${num(doc.schedules.length)} indexed schedules</small>`:''}</div>
        ${doc?`<button type="button" class="button secondary small" data-review-source="${index}" aria-label="Open ${role.toLowerCase()} PDF">View PDF ↗</button>`:''}</div>`).join('');
    sourceList.querySelectorAll('button').forEach(button => button.onclick = () => {
        const [role,doc] = sources[Number(button.dataset.reviewSource)];
        openPdf(doc.id,1,role+' · '+shortVersion(doc.version));
    });
    let note = 'Choose two different versions to compare.';
    if (valid) {
        const gap = Math.round((Date.parse(current.version)-Date.parse(previous.version))/day);
        note = gap>0 ? num(gap)+' days between versions.' : gap<0 ?
            'The baseline is later than the version under review. Review the direction before comparing.' :
            'Both documents have the same effective date.';
    }
    $('pair-note').textContent = note;
    renderComparisonHistory();
}

async function useVersionPair(before, after, run = false) {
    if (state.busy) return;
    if (params().baseline!==before || params().document!==after) {
        invalidate();
        $('report-select').value = after;
        setBaseline();
        $('baseline-select').value = before;
        renderReviewSetup();
        try {
            await loadDictionary();
        } catch (error) {
            status('run-status',error.message,true);
            return;
        }
    }
    if (run && params().baseline===before && params().document===after) $('analysis-form').requestSubmit();
}
async function loadLibrary(preferred){state.documents=(await api('/api/change-inputs')).documents;const docs=state.documents.filter(d=>d.kind==='instructions');$('report-select').innerHTML=docs.map(d=>versionOption(d,docs)).join('');if(preferred&&docs.some(d=>d.id===preferred))$('report-select').value=preferred;setBaseline();renderReviewSetup();if(params().document)await loadDictionary();else status('run-status','Add an instruction PDF to populate the comparison.');}
function setBaseline(){const doc=state.documents.find(d=>d.id===$('report-select').value);const graphLink=$('report-knowledge-graph');graphLink.hidden=!doc;if(doc)graphLink.href='/reports/fr-y9c/graph?'+new URLSearchParams({document:doc.id});$('baseline-select').innerHTML=state.documents.filter(d=>d.kind===doc?.kind&&d.id!==doc?.id).map(d=>versionOption(d,state.documents)).join('');const older=state.documents.find(d=>d.kind===doc?.kind&&d.version.slice(0,4)<doc.version.slice(0,4));if(older)$('baseline-select').value=older.id;$('active-version').textContent=doc?shortVersion(doc.version)+' · FR Y-9C':'No indexed instructions';}
function invalidate(){state.analysis=null;state.change=null;state.context=null;state.history=[];state.requests.change++;state.requests.entry++;$('comparison-workspace').hidden=true;$('chat-thread').innerHTML='<div class="chat-welcome"><h2>New report scope</h2><p>Ask about the selected instructions.</p></div>';status('run-status','Version selection changed. Run analysis to establish the new change context.');}
async function loadDictionary(){const token=++state.requests.library;status('run-status','Loading the reporting dictionary and registered source mappings…');const data=await api(dictionaryURL());if(token!==state.requests.library)return;data.items.sort((a,b)=>Number(b.mapped)-Number(a.mapped)||a.code.localeCompare(b.code));state.dictionary=data;const previous=state.code;$('dictionary-count').textContent=num(data.items.length);$('dictionary-schedule').innerHTML='<option value="">All schedules</option>'+[...new Set(data.items.map(e=>e.schedule))].sort().map(s=>`<option>${esc(s)}</option>`).join('');renderContext();renderDictionaryList();const pick=data.items.find(e=>e.code===previous)||data.items.find(e=>e.mapped)||data.items.find(e=>e.schedule==='HC-C')||data.items[0];if(pick)await selectCode(pick.code);if(!state.busy)status('run-status',state.analysis?'Comparison ready. Select an instruction to trace its implementation.':'Ready to compare the selected instruction versions.');}
$('report-select').onchange=async()=>{invalidate();setBaseline();renderReviewSetup();try{await loadDictionary();}catch(e){status('run-status',e.message,true);}};$('baseline-select').onchange=async()=>{invalidate();renderReviewSetup();try{await loadDictionary();}catch(e){status('run-status',e.message,true);}};
$('analysis-form').onsubmit=async e=>{e.preventDefault();if(state.busy)return;const context=params();if(!context.baseline||!context.document||context.baseline===context.document)return;state.busy=true;renderReviewSetup();$('baseline-select').disabled=true;$('report-select').disabled=true;$('run-analysis').disabled=true;$('run-analysis').textContent='Analyzing…';status('run-status','Comparing wording and linking reporting fields. This can take up to a minute.');try{const result=await post('/api/analyze-change',{mode:'versions',before:context.baseline,after:context.document});if(context.document!==params().document||context.baseline!==params().baseline)return;rememberComparison(context,result);state.analysis=result;state.change=null;rankedChanges.clear();$('change-semantic').value='';$('change-alignment').value=result.changes.some(change=>change.alignment==='matched_item')?'matched_item':'';renderComparison();status('run-status',result.message||`Comparison completed in ${(result.elapsed_ms/1000).toFixed(1)}s.`);$('results-heading').focus({preventScroll:true});$('comparison-workspace').scrollIntoView({block:'start',behavior:'smooth'});}catch(error){status('run-status',error.message,true);}finally{state.busy=false;$('baseline-select').disabled=false;$('report-select').disabled=false;$('run-analysis').textContent='Compare versions';renderReviewSetup();}};
function renderComparison(){const result=state.analysis;$('comparison-workspace').hidden=false;const changes=(result.changes||[]).filter(c=>c.wording_changed);const stats=[
    ['Matched instruction changes',changes.filter(change=>change.alignment==='matched_item').length],
    ['Documented fields ranked',new Set(result.items.flatMap(item=>item.codes)).size],
    ['Other passages to review',changes.filter(change=>change.alignment!=='matched_item').length]
];$('review-summary').innerHTML=stats.map(([label,value])=>`<div><span>${label}</span><strong>${num(value)}</strong></div>`).join('');$('change-schedule').innerHTML='<option value="">All schedules</option>'+[...new Set(changes.map(c=>(c.after||c.before).schedule))].sort().map(s=>`<option>${esc(s)}</option>`).join('');rankingScope='all';filterChanges();refreshRanking();}
let activeScoreStage = 3;

const scoreInputs = [
    {key:'query_contribution',name:'Changed wording',detail:'The model multiplies each component of the changed-text embedding by its learned change-text weight, then adds the products.'},
    {key:'field_contribution',name:'Field definition',detail:'The model multiplies each component of the reporting-field embedding by its learned field weight, then adds the products.'},
    {key:'gap_contribution',name:'Embedding difference',detail:'The model takes the absolute difference in each dimension, multiplies it by its learned difference weight, and adds the products.'},
    {key:'bias',name:'Bias',detail:'The bias is an intercept learned during training. It is added to every pair’s raw score.'},
    {key:'logit',name:'Raw score',detail:'The raw score is the sum of the three weighted embedding terms and the bias.'},
    {key:'score',name:'Relevance',detail:'Sigmoid converts the raw score to a value from zero to one. It preserves rank order. The score has no calibrated probability interpretation.'},
];

function renderScoreFlow(item) {
    const host = $('neural-network');
    const detail = item?.score_breakdown;
    if (!detail) {
        host.textContent = 'Select a ranked field to inspect its score.';
        return;
    }
    const values = {...detail,score:item.score};
    const fmt = value => (value >= 0 ? '+' : '−') + Math.abs(value).toFixed(4);
    const max = Math.max(.001,...scoreInputs.slice(0,4).map(input => Math.abs(values[input.key])));
    const showNode = key => {
        const input = scoreInputs.find(node => node.key === key);
        host.querySelectorAll('[data-score-node]').forEach(button => button.setAttribute('aria-pressed',button.dataset.scoreNode === key));
        $('score-node-reason').textContent = input.detail;
        if (state.change && rankingScope === 'selected' && item.passage?.key === state.change.key) {
            reviewFocus = {type:'score',code:item.codes[0],item,node:input.name};
            if (!$('assistant').hidden) renderChatContext();
        }
    };
    const terms = scoreInputs.slice(0,4).map(input => {
        const value = values[input.key];
        return `<button type="button" class="score-node term ${value<0?'negative':''}" data-score-node="${input.key}" aria-pressed="false"><span>${input.name}</span><b>${fmt(value)}</b><i aria-hidden="true" style="width:${100*Math.abs(value)/max}%"></i></button>`;
    }).join('');
    host.innerHTML = `<div class="actual-score-graph"><div class="score-terms">${terms}</div><div class="score-connector" aria-hidden="true"><span>Σ</span></div>
        <button type="button" class="score-node raw" data-score-node="logit" aria-pressed="false"><span>Raw score</span><b>${values.logit.toFixed(4)}</b></button>
        <div class="score-transform" aria-hidden="true"><span>σ</span></div><button type="button" class="score-node output" data-score-node="score" aria-pressed="false"><span>Relevance</span><b>${item.score.toFixed(4)}</b></button></div>
        <p id="score-node-reason" role="status"></p>`;
    host.querySelectorAll('[data-score-node]').forEach(button => button.onclick = () => showNode(button.dataset.scoreNode));
    $('score-node-reason').textContent = 'Select a node to see its role in the calculation. Blue terms increase the raw score, and rose terms decrease it.';
}

function scoreStageDetail(item) {
    const score = item.score_breakdown;
    if (!score) return '<p class="muted">Run the comparison again to inspect the calculation.</p>';
    const number = value => Number(value).toFixed(4);
    const signed = value => (value >= 0 ? '+' : '−') + number(Math.abs(value));
    if (activeScoreStage === 0) {
        return '<h4>What the model reads</h4><p>The two inputs below are the changed passage and the reporting definition, after removing explicit reporting identifiers. This is the passage that scored highest for the selected item.</p>';
    }
    if (activeScoreStage === 1) {
        const previews = [['Change vector',score.query_preview],['Reporting field vector',score.field_preview]];
        return `<h4>What MiniLM produces</h4><p>MiniLM turns each input into a normalized vector with <strong>${score.dimensions} dimensions</strong>. The first eight values from this run are shown below.</p>
            <div class="embedding-preview">${previews.map(([label,values])=>`<div><b>${label}</b><div>${values.map(value=>`<span class="${value<0?'negative':''}">${signed(value)}</span>`).join('')}</div></div>`).join('')}</div>`;
    }
    if (activeScoreStage === 2) {
        return `<h4>What the ranking head compares</h4><p>The head receives the change vector, the field vector, and the absolute difference between their corresponding dimensions. For this pair, cosine similarity is <strong>${number(score.cosine)}</strong> and the mean absolute difference is <strong>${number(score.mean_absolute_gap)}</strong>. The head uses the full vectors.</p>`;
    }
    const contributions = [
        ['Change vector',score.query_contribution],['Field vector',score.field_contribution],
        ['Absolute difference',score.gap_contribution],['Bias',score.bias],
    ];
    return `<h4>How the score is calculated</h4><p>The trained head adds four contributions and applies the sigmoid function to get a score between zero and one. Higher scores put a field earlier in this review queue. The scores have not been calibrated as probabilities.</p>
        <dl class="score-contributions">${contributions.map(([label,value])=>`<div><dt>${label}</dt><dd>${signed(value)}</dd></div>`).join('')}</dl>
        <p class="score-equation">Raw score <b>${number(score.logit)}</b><span> → </span><code>1 / (1 + e<sup>−raw score</sup>)</code><span> → </span><strong>${number(item.score)}</strong></p>`;
}

const rankedChanges = new Map();
let rankingScope = 'all';
let rankFocusCode = null;
let reviewFocus = null;
let selectRankedField = null;
let selectGraphField = null;

function selectRankSource(key) {
    const change = state.analysis?.changes.find(row => row.key === key);
    if (!change) return;
    $('change-search').value = '';
    $('change-schedule').value = '';
    $('change-alignment').value = '';
    $('change-semantic').value = '';
    chooseChange(change);
    filterChanges();
    $('change-detail').scrollIntoView({block:'start',behavior:'smooth'});
}

async function refreshRanking() {
    const analysis = state.analysis;
    if (!analysis) return;
    const change = state.change;
    const selected = rankingScope === 'selected';
    const info = $('ranking-scope-status');
    if (!selected) {
        info.textContent = analysis.model_unavailable
            ? 'All schedules · model ranking unavailable.'
            : 'All schedules · '+num(analysis.items.length)+' documented fields across matched instructions.';
        renderRanking(analysis);
        return;
    }
    if (!change) {
        info.textContent = 'Select an instruction in the change list to rank related fields.';
        renderRanking({items:[]});
        return;
    }
    const section = change.after || change.before;
    const label = section.schedule+' · '+(section.item||'Guidance');
    const caution = change.alignment === 'matched_item' ? '' : ' The section match needs verification.';
    info.textContent = 'Source: '+label+'.'+caution;
    if ($('ranking-list').dataset.changeKey !== change.key) {
        $('ranking-list').innerHTML = '';
        $('rank-count').textContent = '';
        $('ranking-reason').innerHTML = '<p class="muted">Ranking fields for the selected instruction…</p>';
    }
    try {
        const result = await requestInstructionRanking(change);
        if (state.analysis !== analysis || state.change?.key !== change.key || rankingScope !== 'selected') return;
        info.textContent = 'Source: '+label+'. '+(result.model_unavailable
            ? 'Model ranking unavailable.'
            : (result.items.length===1 ? 'One documented field. Inspect its match below.' : num(result.items.length)+' documented fields to review.'))+caution;
        renderRanking(result);
    } catch (error) {
        if (state.analysis === analysis && state.change?.key === change.key && rankingScope === 'selected') {
            $('ranking-reason').textContent = error.message;
        }
    }
}

function requestInstructionRanking(change) {
    const analysis = state.analysis;
    if (!rankedChanges.has(change.key)) {
        const request = post('/api/analyze-change',{mode:'versions',before:analysis.baseline,after:analysis.document,change_key:change.key});
        rankedChanges.set(change.key,request);
        const clear = () => {
            if (rankedChanges.get(change.key) === request) rankedChanges.delete(change.key);
        };
        request.then(result => { if (result.model_unavailable) clear(); }, clear);
    }
    return rankedChanges.get(change.key);
}

function renderRanking(result) {
    const host = $('ranking-list');
    host.dataset.changeKey = result.change_key || '';
    const items = result.items || [];
    $('rank-count').textContent = items.length ? '· '+num(items.length)+(items.length===1?' field':' fields') : '';
    host.innerHTML = items.map((item,index) =>
        `<button type="button" data-ranked="${index}" aria-pressed="false">${items.length > 1 ? `<span class="rank-number">${item.rank}</span>` : ''}<span><b>${esc(item.id===item.codes[0] ? item.codes[0]+' · '+item.schedule+' '+item.item : item.schedule+' · '+item.item)}</b><small>${esc(item.title)}</small></span><span class="rank-value">${item.score.toFixed(3)}</span></button>`
    ).join('');
    let currentIndex = 0;
    const select = (index, sync = false) => {
        currentIndex = index;
        const item = items[index];
        host.querySelectorAll('button').forEach(button => button.setAttribute('aria-pressed', Number(button.dataset.ranked) === index));
        renderScoreFlow(item);
        const reason = $('ranking-reason');
        if (!item) {
            reason.textContent = result.message || 'No ranking was generated for this comparison.';
            return;
        }
        if (sync && (result.change_key || item.passage?.key === state.change?.key)) {
            rankFocusCode = item.codes[0];
            selectGraphField?.(rankFocusCode);
            reviewFocus = {...reviewFocus,type:'rank',code:rankFocusCode,item};
            if (!$('assistant').hidden) renderChatContext();
        }
        const excerpt = (item.ranking_query || item.passage?.text || '').trim();
        const definition = (item.ranking_definition || item.dictionary || item.title).trim();
        reason.innerHTML = `<div class="rank-reason-heading"><div><span>${items.length > 1 ? `REVIEW ORDER ${num(item.rank)} / ${num(items.length)}` : 'DOCUMENTED FIELD'}</span><h3>${esc(item.title)}</h3></div><strong>${item.score.toFixed(3)}<small>Relevance score</small></strong></div>
            <p>The learned head gave this item its highest score against <strong>${esc(item.passage?.label || 'the passage below')}</strong>. The score measures how closely the wording matches the field definition. The reporting impact depends on applicability and your calculation rules.</p>
            ${item.passage?.key?`<button type="button" id="ranking-change-link" class="button text small">View this instruction change →</button>`:''}
            <section class="score-stage-content">${scoreStageDetail(item)}</section>
            <div class="rank-evidence-pair"><section><h4>Highest-scoring change passage</h4><p>${esc(excerpt)}</p>
            ${item.passage?.document?`<button type="button" id="ranking-source" class="button secondary small">Open source PDF ↗</button>`:''}</section>
            <section><h4>Reporting definition compared</h4><p>${esc(definition)}</p><a id="ranking-field" class="button secondary small">Open in Knowledge graph →</a></section></div>
            <div class="rank-terms"><b>Shared wording</b>${item.shared_terms?.length?item.shared_terms.map(term=>`<span>${esc(term)}</span>`).join(''):'<small>No shared keyword tokens in this pair.</small>'}</div>
            <p class="rank-footnote">Shared terms help you compare the texts. The transformer uses contextual embeddings and does not assign its score by counting these words.</p>`;
        if ($('ranking-change-link')) $('ranking-change-link').onclick = () => selectRankSource(item.passage.key);
        if ($('ranking-source')) $('ranking-source').onclick = async () => {
            const passage = item.passage;
            const highlight = passage.key && passage.side ? {before:result.baseline,after:result.document,key:passage.key,side:passage.side} : null;
            let page = passage.page;
            if (highlight) {
                const button = $('ranking-source');
                button.disabled = true;
                try {
                    const detail = await api('/api/compare/section?' + new URLSearchParams(highlight));
                    const pages = detail.highlight_pages[passage.side];
                    if (pages.length) page = pages.reduce((best, candidate) => candidate.words > best.words ? candidate : best).page;
                } catch { /* The original section page remains available. */ }
                finally {button.disabled = false;}
                if ($('ranking-source') !== button) return;
            }
            openPdf(passage.document, page, passage.label, highlight);
        };
        $('ranking-field').href = fieldGraphUrl(item.codes[0]);
    };
    host.querySelectorAll('button').forEach(button => button.onclick = () => select(Number(button.dataset.ranked), true));
    selectRankedField = code => {
        const index = items.findIndex(item => item.codes.includes(code) && (result.change_key || item.passage?.key === state.change?.key));
        if (index !== -1) select(index);
    };
    if (result.change_key && rankFocusCode) {
        currentIndex = Math.max(0, items.findIndex(item => item.codes.includes(rankFocusCode)));
    }
    const stages = [...document.querySelectorAll('[data-score-stage]')];
    const activate = index => {
        activeScoreStage = index;
        stages.forEach(button => button.setAttribute('aria-pressed', Number(button.dataset.scoreStage) === index));
        select(currentIndex);
    };
    stages.forEach(button => button.onclick = () => {
        const stage = Number(button.dataset.scoreStage);
        activate(stage);
        const item = items[currentIndex];
        if (result.change_key && item) {
            reviewFocus = {...reviewFocus,type:'rank',code:item.codes[0],item};
            if (!$('assistant').hidden) renderChatContext();
        }
    });
    activate(3);
}

function filterChanges(){const q=$('change-search').value.toLowerCase(),schedule=$('change-schedule').value,alignment=$('change-alignment').value,category=$('change-semantic').value,rows=(state.analysis?.changes||[]).filter(c=>c.wording_changed).filter(c=>{const s=c.after||c.before;return(!schedule||s.schedule===schedule)&&(!alignment||c.alignment===alignment)&&(!category||c.semantic_change?.category===category)&&(!q||[c.key,s.title,s.text].join(' ').toLowerCase().includes(q));});rows.sort((a,b)=>{const left=a.after||a.before,right=b.after||b.before;return left.schedule.localeCompare(right.schedule)||String(left.item||'').localeCompare(String(right.item||''),undefined,{numeric:true});});$('change-count').textContent=rows.length+' matching changes';$('change-list').innerHTML=rows.map((c,index)=>{const s=c.after||c.before;return `<button data-change="${index}" data-change-key="${esc(c.key)}" aria-pressed="${c.key===state.change?.key}" class="change-row ${c.key===state.change?.key?'active':''}"><span class="change-row-title">${esc(s.schedule+' · '+(s.item||'Guidance'))}</span><span class="change-caption">${esc(s.title||'Instruction wording').slice(0,85)}</span><span class="change-tags"><span class="change-category">${esc(c.semantic_change?.label||'Unclassified wording change')}</span><span class="quality ${c.alignment==='matched_item'?'':'needs-review'}">${c.alignment==='matched_item'?'Matched item':'Check item match'}</span></span></button>`;}).join('');$('change-list').querySelectorAll('button').forEach(b=>b.onclick=()=>chooseChange(rows[Number(b.dataset.change)]));const current=rows.find(c=>c.key===state.change?.key)||rows.find(row=>row.alignment==='matched_item')||rows[0];if(current){if(current.key!==state.change?.key)chooseChange(current,Boolean(schedule));}else{state.change=null;state.requests.change++;refreshRanking();$('change-detail').innerHTML='<div class="empty">No wording differences match these filters.</div>';}}
function modelFlow(section) {
    return `<section class="field-graph documented-graph" aria-label="Documented instruction-to-field links">
        <header><div><span class="graph-kicker">SOURCE EVIDENCE</span><h3>Reporting fields linked to this instruction</h3></div></header>
        <div class="documented-flow">
            <div class="field-graph-origin"><small>INSTRUCTION</small><b>${esc(section.schedule)} · ${esc(section.item||'Guidance')}</b></div>
            <div class="documented-connector" aria-hidden="true"></div>
            <div id="graph-direct-nodes" class="field-graph-targets">Looking up fields on the form and in the instructions…</div>
        </div>
        <article id="graph-reason" class="graph-reason" aria-live="polite"></article>
    </section>`;
}

async function showModelCandidates(change, token) {
    const scope = {...state.context};
    const host = $('graph-direct-nodes');
    const reasonHost = $('graph-reason');
    try {
        const ranked = await requestInstructionRanking(change);
        if (token !== state.requests.change) return;
        const ranks = new Map((ranked.items || []).map(item => [item.id,item]));
        const fields = new Map((ranked.field_graph?.items || []).map(link => {
            const entry = state.dictionary?.items.find(item => item.code === link.code);
            const proof = link.references[0];
            return [link.code,{proof,label:entry?.label||ranks.get(link.code)?.title||link.code}];
        }));
        host.innerHTML = [...fields].map(([code, field]) => {
            const segments = field.label.split(';');
            const caption = segments.length > 1 ? segments.slice(1).join(' · ') : field.label;
            return `<button type="button" data-field-node="${esc(code)}" title="${esc(field.label)}" aria-pressed="false"><b>${esc(code)}</b><small>${esc(caption)}</small></button>`;
        }).join('');
        function selectField(code, synchronize, automatic = false) {
            const field = fields.get(code);
            if (!field) return;
            const rank = ranks.get(code);
            const proof = field.proof;
            const sourceType = proof.kind === 'form' ? 'Reporting form' : 'Instructions';
            const reason = proof.kind === 'form'
                ? `The reporting form prints ${code} in Schedule ${proof.schedule}, item ${proof.item}.`
                : `Schedule ${proof.schedule}, item ${proof.item} explicitly names ${code} in the instructions.`;
            host.querySelectorAll('button').forEach(button => button.setAttribute('aria-pressed', button.dataset.fieldNode===code));
            if (!automatic) {
                rankFocusCode = code;
                reviewFocus = {code,type:synchronize?'field':'rank',item:rank,label:sourceType,proof,reason};
            }
            reasonHost.innerHTML = `<div class="graph-reason-heading"><div><small>${sourceType} · PDF p. ${proof.page}</small><h4>${esc(code)} <span>${esc(field.label)}</span></h4></div>
                ${rank?`<span class="graph-score">Rank ${rank.rank} · ${rank.score.toFixed(4)}</span>`:''}</div>
                <p>${esc(reason)} ${rank?'The model uses the changed wording to prioritize review of this field.':''}</p>
                <div class="graph-reason-actions"><button id="graph-source" class="button secondary small">Open source PDF ↗</button>
                ${rank?'<button id="graph-score-link" class="button primary small">Inspect relevance score ↓</button>':''}
                <a id="graph-field" class="button text small">Open in Knowledge graph →</a></div>`;
            $('graph-source').onclick = () => openPdf(proof.document,proof.page,code+' · '+sourceType);
            $('graph-field').href = fieldGraphUrl(code);
            if (rank) $('graph-score-link').onclick = async () => {
                rankFocusCode = code;
                rankingScope = 'selected';
                await refreshRanking();
                selectRankedField?.(code);
                $('ranking-explorer').scrollIntoView({block:'start',behavior:'smooth'});
            };
            if (synchronize) selectRankedField?.(code);
            if (!$('assistant').hidden) renderChatContext();
        }
        selectGraphField = code => selectField(code, false);
        host.querySelectorAll('button').forEach(button => button.onclick = () => selectField(button.dataset.fieldNode, true));
        const first = fields.has(rankFocusCode) ? rankFocusCode : fields.keys().next().value;
        if (first) selectField(first, false, true);
        else host.textContent = 'No reporting field is printed for this item or explicitly named in its instructions.';
    } catch (error) {
        if (token === state.requests.change) host.textContent = error.message;
    }
}
function openAssistant(open = true) {
    $('assistant').hidden = !open;
    $('assistant-launch').setAttribute('aria-expanded', open);
    if (open) {
        renderChatContext();
        $('chat-question').focus();
    } else {
        $('assistant-launch').focus();
    }
}
function changedWording(runs) {
    const changed = runs.flatMap((run, index) => run.changed ? [index] : []);
    if (!changed.length) return '<p class="muted">No changed wording on this side.</p>';
    const shown = new Set(changed.slice(0, 5).flatMap(index => [index - 1, index, index + 1]));
    let previous = -1;
    return runs.map((run, index) => {
        if (!shown.has(index)) return '';
        const words = run.text.split(/\s+/);
        const excerpt = run.changed ? words.slice(0, 80) : shown.has(index + 1) && runs[index + 1]?.changed ? words.slice(-22) : words.slice(0, 22);
        const prefix = (index > previous + 1 || words.length > excerpt.length && excerpt[0] !== words[0]) ? '… ' : '';
        const suffix = words.length > excerpt.length && excerpt.at(-1) !== words.at(-1) ? ' …' : '';
        previous = index;
        return prefix + (run.changed ? '<mark>' + esc(excerpt.join(' ')) + '</mark>' : esc(excerpt.join(' '))) + suffix;
    }).filter(Boolean).join(' ');
}

function semanticAssessment(change) {
    const decision = change.semantic_change;
    if (!decision) return '';
    const pair = decision.evidence;
    return `<section class="semantic-assessment ${decision.category==='review'?'uncertain':''}" aria-label="Model assessment of instruction change">
        <header><div><small>SEMANTIC CHANGE CLASSIFIER</small><h3>${esc(decision.label)}</h3></div><span>MiniLM · paired instructions</span></header>
        <p>${esc(decision.reason)}</p>
        ${pair?`<div class="semantic-evidence">${pair.removed?`<div><small>Removed wording</small><p>${esc(pair.removed)}</p></div>`:''}${pair.added?`<div><small>Added wording</small><p>${esc(pair.added)}</p></div>`:''}</div>`:''}
        <p class="semantic-note">${decision.baseline_label?`Wording baseline: ${esc(decision.baseline_label)}. `:''}Verify the original wording below before deciding whether reporting treatment changes.</p>
    </section>`;
}

async function chooseChange(change, focusRanking = true) {
    state.change = change;
    rankFocusCode = null;
    reviewFocus = null;
    selectRankedField = null;
    selectGraphField = null;
    rankingScope = focusRanking ? 'selected' : 'all';
    refreshRanking();
    const token = ++state.requests.change;
    const section = change.after || change.before;
    state.context = {schedule:section.schedule,item:section.item,part:section.part||'',key:change.key,title:section.title,origin:'Selected instruction change'};
    const itemLabel = section.schedule+' · '+(section.item||'Guidance');
    $('change-list').querySelectorAll('.change-row').forEach(row => {
        const active = row.dataset.changeKey === change.key;
        row.classList.toggle('active', active);
        row.setAttribute('aria-pressed', active);
    });
    renderContext();
    if (!$('assistant').hidden) renderChatContext();
    const host = $('change-detail');
    host.innerHTML = '<div class="empty">Loading changed wording and source references…</div>';
    try {
        const p = params();
        const detail = await api('/api/compare/section?'+new URLSearchParams({before:p.baseline,after:p.document,key:change.key}));
        if (token !== state.requests.change) return;
        const sourceCards = ['before','after'].map(side => {
            const source = detail[side], doc = detail[side+'_document'];
            const page = detail.highlight_pages[side][0]?.page || source?.page;
            return `<section class="wording-card ${side}"><header><div><h3>${side==='before'?'Previous wording':'Current wording'}</h3><span>${esc(reportDate.format(new Date(doc.version+'T00:00:00Z')))}</span></div>${page?`<button class="button secondary small" data-open-source="${side}" data-source-page="${page}">PDF p. ${page} ↗</button>`:''}</header><div class="wording-excerpt">${source?changedWording(detail.diff[side]):'<p class="muted">No matched section in this version.</p>'}</div></section>`;
        }).join('');
        host.innerHTML = `<div class="review-inspector-heading"><div><span class="inspector-identity">${esc(itemLabel)}</span><h2>${esc(section.title||'Instruction wording')}</h2></div><span class="review-state ${change.alignment==='matched_item'?'':'attention'}">${change.alignment==='matched_item'?'Item matched':'Verify section match'}</span></div>
            ${change.alignment==='matched_item'?'':`<p class="review-caution">${esc(change.alignment_note||'Check the original headings before relying on the comparison.')}</p>`}
            ${semanticAssessment(change)}<div class="wording-diff">${sourceCards}</div>${modelFlow(section)}`;
        host.querySelectorAll('[data-open-source]').forEach(button => {
            button.onclick = () => {
                const side = button.dataset.openSource;
                openPdf(detail[side+'_document'].id, Number(button.dataset.sourcePage), itemLabel, {before:p.baseline,after:p.document,key:change.key,side});
            };
        });
        showModelCandidates(change, token);
    } catch (error) {
        if (token === state.requests.change) host.innerHTML = `<div class="empty error">${esc(error.message)}</div>`;
    }
}
function contextMatch(entry){const c=state.context;if(!c)return true;return c.codes?.includes(entry.code)||entry.schedule===c.schedule&&entry.item===c.item||entry.references.some(r=>r.schedule===c.schedule&&r.item===c.item&&(!c.part||r.part===c.part));}
function fieldGraphUrl(code) {
    return '/reports/fr-y9c/graph?' + new URLSearchParams({document:params().document,focus:code});
}
function renderContext(){const c=state.context,p=params(),before=state.documents.find(d=>d.id===p.baseline),after=state.documents.find(d=>d.id===p.document);$('investigation-context').innerHTML=`<div class="context-source"><span class="context-dot"></span><div><small>${esc(c?.origin||'FR Y-9C reporting')}</small><b>${esc(c?c.schedule+' · '+(c.item||'Guidance'):(state.code?'Selected field: '+state.code:'Select an MDRM to view its definition'))}</b></div></div><span class="context-version">${esc(before?.version||'No baseline')} <span>→</span> ${esc(after?.version||'')}</span><span class="context-state">${state.analysis?'Instructions compared':'Reporting fields'}</span>`;}
function renderDictionaryList(){if(!state.dictionary)return;const q=$('dictionary-search').value.toLowerCase(),scope=$('dictionary-scope').value,schedule=$('dictionary-schedule').value,rows=state.dictionary.items.filter(e=>(!schedule||e.schedule===schedule)&&(!q||[e.code,e.schedule,e.item,e.label].join(' ').toLowerCase().includes(q))&&(scope!=='selected'||contextMatch(e))&&(scope!=='affected'||state.analysis?.mdrm_impacts?.items.some(r=>r.code===e.code)));const listHtml=rows.slice(0,100).map(e=>`<button data-code="${esc(e.code)}" class="dictionary-row ${state.code===e.code?'active':''}"><span><b>${esc(e.code)}</b></span><small>${esc(e.schedule+' · '+(e.item||'Item unresolved'))}</small><span class="dictionary-label">${esc(e.label).slice(0,95)}</span></button>`).join('')+(rows.length>100?`<p class="list-note">Showing 100 of ${num(rows.length)}. Refine the search.</p>`:rows.length?'':'<p class="list-note">No matching identifiers. Change the scope or search.</p>');$('dictionary-count').textContent=num(rows.length);$('dictionary-list').innerHTML=listHtml;document.querySelectorAll('#dictionary-list [data-code]').forEach(b=>b.onclick=()=>selectCode(b.dataset.code));}
function selectCode(code) {
    const entry = state.dictionary?.items.find(item => item.code === code);
    if (!entry) return;
    state.code = code;
    state.entry = {entry};
    renderContext();
    renderDictionaryList();
    $('dictionary-empty').hidden = true;
    $('dictionary-brief').hidden = false;
    renderDictionaryBrief();
    if (!$('assistant').hidden) renderChatContext();
}
function renderDictionaryBrief() {
    const {entry} = state.entry;
    const definition = entry.definition;
    const references = deduplicateEvidence(entry.references || []);
    const main = ['form','instructions'].map(kind =>
        references.find(ref => ref.kind===kind && ref.item===entry.item) ||
        references.find(ref => ref.kind===kind)
    ).filter(Boolean);
    const code = entry.code;
    $('dictionary-brief').innerHTML = `<div class="field-overview-heading"><div><p>${esc(entry.schedule)}${entry.item?` · Item ${esc(entry.item)}`:''}</p>
        <h2>${esc(definition?.name||entry.label)}</h2></div><span class="field-code">${esc(code)}</span></div>
        <section class="field-definition"><h3>What it reports</h3><p>${esc(definition?.excerpt||'A definition excerpt is unavailable. Check the original source for the applicable wording.')}</p></section>
        ${main.length?`<div class="field-source-links">${main.map((ref,index)=>`<button type="button" class="button secondary small" data-brief-pdf="${index}">${ref.kind==='form'?'Reporting form':'Instructions'} · PDF p. ${ref.page} ↗</button>`).join('')}</div>`:''}`;
    $('dictionary-brief').querySelectorAll('[data-brief-pdf]').forEach(button => button.onclick = () => {
        const ref = main[Number(button.dataset.briefPdf)];
        openPdf(ref.document, ref.page, code+' · '+ref.schedule+' '+ref.item, evidenceHighlight(entry,ref));
    });
    const action = document.createElement('button');
    action.type = 'button';
    action.className = 'button secondary small';
    action.textContent = 'Export field and sources ↓';
    const feedback = document.createElement('span');
    feedback.setAttribute('role','status');
    action.onclick = () => exportExcel(action,feedback,'field',{entry},code+'-reporting-field.xlsx');
    $('dictionary-brief').append(action,feedback);
}
function printedItem(item){return String(item||'').replace(/\.([a-z0-9]+)/gi,'($1)');}
function evidenceHighlight(entry,ref){if(ref.highlight_spec)return ref.highlight_spec;const code=entry.code||'',suffix=code.replace(/^[A-Z]{4}/,''),item=printedItem(ref.item||entry.item||'');if(ref.kind==='form')return {mark:[suffix,code].filter(Boolean).join(',')};if(ref.method==='published_edit_target'||!item)return {mark:code};return {phrase:'Line Item '+item};}
$('return-comparison').onclick=()=>go('review');$('export-comparison-excel').onclick=e=>exportExcel(e.currentTarget,$('comparison-export-status'),'comparison',state.analysis,'FRY9C-change-review.xlsx');$('export-analysis').onclick=()=>download(state.analysis,'FRY9C-change-review.json');['dictionary-scope','dictionary-schedule'].forEach(id=>$(id).onchange=renderDictionaryList);$('dictionary-search').oninput=renderDictionaryList;['change-alignment','change-semantic','change-search'].forEach(id=>$(id)[id==='change-search'?'oninput':'onchange']=filterChanges);
$('change-schedule').onchange = () => {
    rankingScope = $('change-schedule').value ? 'selected' : 'all';
    filterChanges();
    refreshRanking();
};
function openPdf(document,page,title,highlight){state.pdf={document,page,title,highlight,total:state.documents.find(d=>d.id===document)?.pages||page};renderPdf();if(!$('pdf-dialog').open)$('pdf-dialog').showModal();}
function renderPdf(){const p=state.pdf;$('pdf-title').textContent=p.title;$('pdf-page').textContent='PDF page '+p.page+' of '+p.total;$('pdf-image').src=`/api/documents/${p.document}/pages/${p.page}.png${p.highlight?'?'+new URLSearchParams(p.highlight):''}`;$('pdf-original').href=`/api/documents/${p.document}/pdf#page=${p.page}`;$('pdf-prev').disabled=p.page<=1;$('pdf-next').disabled=p.page>=p.total;}
$('pdf-close').onclick=()=>{$('pdf-dialog').close();$('pdf-image').removeAttribute('src');};$('pdf-prev').onclick=()=>{state.pdf.page--;renderPdf();};$('pdf-next').onclick=()=>{state.pdf.page++;renderPdf();};$('upload-open').onclick=()=>$('upload-dialog').showModal();$('upload-close').onclick=()=>$('upload-dialog').close();$('upload-form').onsubmit=async e=>{e.preventDefault();$('upload-save').disabled=true;status('upload-status','Extracting document sections and source references…');try{const r=await api('/api/documents',{method:'POST',body:new FormData(e.target)});invalidate();await loadLibrary(r.id);$('upload-dialog').close();go('review');status('run-status',r.duplicate?'These instructions are already indexed for '+shortVersion(r.version)+'.':'Instructions indexed for '+shortVersion(r.version)+'. Select a baseline and compare versions.');}catch(error){status('upload-status',error.message,true);}finally{$('upload-save').disabled=false;}};
function activeChatScope() {
    if (state.page === 'review') {
        const section = state.change?.after || state.change?.before;
        return section ? {schedule:section.schedule,item:section.item,change_key:state.change.key,...(reviewFocus?.code?{code:reviewFocus.code}:{})} : {};
    }
    const entry = state.entry?.entry;
    return entry ? {code:entry.code,schedule:entry.schedule,item:entry.item} : {};
}

function renderChatContext() {
    const doc = state.documents.find(item => item.id === params().document);
    const scope = activeChatScope();
    const identity = [scope.code, scope.schedule, scope.item].filter(Boolean).join(' · ');
    $('assistant-context').textContent = [identity || 'Report-wide', doc?.version].filter(Boolean).join(' / ');
    const prompts = [];
    if (state.page === 'review' && reviewFocus?.code) {
        const code = reviewFocus.code;
        if (reviewFocus.type === 'score' && reviewFocus.node) {
            prompts.push(`How does ${reviewFocus.node.toLowerCase()} affect the relevance score for ${code}?`,`Why did Atlas rank ${code} for this instruction?`);
        } else if (reviewFocus.type === 'rank') {
            prompts.push(`How was the relevance score for ${code} calculated?`, `Why did Atlas rank ${code} for this instruction?`);
        } else {
            prompts.push(`Why is ${code} linked to this instruction?`, reviewFocus.item ? `How was the relevance score for ${code} calculated?` : `What does ${code} report?`);
        }
    } else if (state.page === 'dictionary' && scope.code) {
        prompts.push(`What does ${scope.code} report?`, `Where in the report instructions can I verify ${scope.code}?`);
    } else if (state.page === 'review' && scope.item) {
        prompts.push(`What changed between the selected versions for Schedule ${scope.schedule}, item ${scope.item}?`);
    } else {
        prompts.push('What is the purpose of the FR Y-9C report?');
    }
    const starters = $('chat-starters');
    starters.innerHTML = prompts.map((prompt,index) => `<button type="button" class="button secondary small" data-prompt="${index}">${esc(prompt)}</button>`).join('');
    starters.querySelectorAll('button').forEach(button => button.onclick = () => {
        $('chat-question').value = prompts[Number(button.dataset.prompt)];
        $('chat-question').focus();
    });
}

$('assistant-launch').onclick = () => openAssistant($('assistant').hidden);
$('assistant-close').onclick = () => openAssistant(false);
$('assistant').addEventListener('keydown', event => {if (event.key === 'Escape') openAssistant(false);});
function answerScoreQuestion(question) {
    const focus = reviewFocus;
    const item = focus?.item;
    if (state.page !== 'review' || !focus?.code || !question.toUpperCase().includes(focus.code)) return null;
    if (/why is .* linked/i.test(question) && focus.reason) {
        const source = focus.proof;
        return {answer:focus.reason+(source?' [1]':''),sources:source?[{
            id:1,document:source.document,page:source.page,schedule:source.schedule||state.context.schedule,
            item:source.item||state.context.item,text:source.text||focus.reason,
        }]:[],model:'Atlas field relationships',mode:focus.label,elapsed_ms:0};
    }
    if (!item?.score_breakdown || !/relevance score|why did atlas rank/i.test(question)) return null;
    const value = item.score_breakdown;
    const format = number => number.toFixed(4);
    const passage = item.passage;
    const node = scoreInputs.find(input => input.name === focus.node);
    const nodeDetail = node && question.toLowerCase().includes(node.name.toLowerCase()) ? node.detail+'\n\n' : '';
    return {
        answer: nodeDetail+ `${focus.code} ranked ${item.rank} for ${passage.label}.

The model added the changed-wording contribution (${format(value.query_contribution)}), field-definition contribution (${format(value.field_contribution)}), embedding-difference contribution (${format(value.gap_contribution)}), and bias (${format(value.bias)}). Sigmoid converted the resulting raw score of ${format(value.logit)} to ${format(item.score)}.

The value determines review order. The graph shows the basis for the field link separately.`,
        sources:[],model:'Atlas relevance model',mode:'Score calculation',elapsed_ms:0,
    };
}

$('chat-form').onsubmit=async e=>{e.preventDefault();const question=$('chat-question').value.trim();if(!question)return;const scope=params().document;$('chat-thread').querySelector('.chat-welcome')?.remove();$('chat-thread').insertAdjacentHTML('beforeend',`<article class="chat-message user">${esc(question)}</article>`);$('chat-question').value='';$('chat-send').disabled=true;status('chat-status','Retrieving evidence for this question…');try{const r=answerScoreQuestion(question)||await post('/api/qa',{question,scope,mode:'explain',history:state.history,context:{...activeChatScope(),baseline:params().baseline}});if(scope!==params().document)return;const turn=state.history.length;$('chat-thread').insertAdjacentHTML('beforeend',`<article class="chat-message answer"><span class="tiny-label">${esc(narrative(r.mode||r.model))}</span><p>${esc(narrative(r.answer)).replace(/\n/g,'<br>').replace(/\[(\d+|D|M)\]/g,(_,id)=>`<button class="inline-citation" data-answer-ref="${turn}:${id}">[${id}]</button>`)}</p>${r.limitations?`<p class="answer-limit">${esc(narrative(r.limitations))}</p>`:''}${r.context?`<div class="answer-context"><b>Resolved context:</b> ${esc([r.context.code,r.context.schedule,r.context.item].filter(Boolean).join(' · ')||'Report-wide research')}${r.context.dictionary?'<span> [D] Executed registered calculations · '+esc(r.context.dictionary.run_id)+'</span>':''}${r.context.mdrm_definition?'<span>[M] Local MDRM metadata: '+esc(r.context.mdrm_definition.name)+'</span>':''}</div>`:''}<div class="answer-sources">${r.sources.map((s,index)=>`<div class="answer-source"><button id="citation-${turn}-${index}">[${s.id}] ${esc(s.schedule+' · '+s.item)} · PDF ${s.page} ↗</button><small>${esc(s.filename||'')} · ${esc(s.version||'')}</small><details><summary>Inspect retrieved passage</summary><p>${esc(s.text||'')}</p></details></div>`).join('')}</div></article>`);r.sources.forEach((s,index)=>$(`citation-${turn}-${index}`).onclick=()=>openPdf(s.document,s.page,s.schedule+' '+s.item));$('chat-thread').querySelectorAll(`[data-answer-ref^="${turn}:"]`).forEach(b=>b.onclick=async()=>{const id=b.dataset.answerRef.split(':')[1];if(id==='D'||id==='M'){if(r.context?.code&&state.dictionary.items.some(e=>e.code===r.context.code)){go('dictionary');await selectCode(r.context.code);selectView(id==='D'?'logic':'evidence');}}else{const s=r.sources.find(s=>String(s.id)===id);if(s)openPdf(s.document,s.page,s.schedule+' '+s.item);}});state.history.push({role:'user',content:question},{role:'assistant',content:r.answer});status('chat-status',`${r.model} · ${(r.elapsed_ms/1000).toFixed(1)}s · verify applicability against the original evidence`);}catch(error){status('chat-status',error.message,true);}finally{$('chat-send').disabled=false;$('chat-thread').scrollTop=$('chat-thread').scrollHeight;}};
$('new-chat').onclick=()=>{state.history=[];$('chat-thread').innerHTML='<div class="chat-welcome"><h2>Ask about the report</h2><p>Start a new source-grounded investigation.</p></div>';status('chat-status','');};document.querySelectorAll('[data-page]').forEach(b=>b.onclick=()=>go(b.dataset.page));loadLibrary(new URLSearchParams(location.search).get('document')).catch(error=>status('run-status',error.message,true));

function deduplicateEvidence(refs){const editPages=new Set(refs.filter(r=>r.kind==='validation_edit').map(r=>r.document+':'+r.page)),seen=new Set();return refs.filter(r=>{if(r.kind==='instructions'&&!r.item&&editPages.has(r.document+':'+r.page))return false;const key=[r.document,r.page,r.kind,r.key,r.item].join(':');if(seen.has(key))return false;seen.add(key);return true;});}
