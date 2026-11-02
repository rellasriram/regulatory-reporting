const $ = (id) => document.getElementById(id);

let session = null;
let currentId = "ndfi-2026";
let scheduleId = "HC-C";
let rows = [];
let selectedId = null;
let live = false;
let customRun = false;
let rankedCandidateCount = 0;
let decisions = {};

const esc = (value) => String(value ?? "").replace(/[&<>"\']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;", "\'":"&#39;"}[c]));

function current() {
  return session.changes.find((change) => change.id === currentId);
}

function decisionOf(id) {
  return (decisions[currentId] && decisions[currentId][id]) || "";
}

function stamp(value) {
  return {in: "In scope", boundary: "Boundary", out: "Set aside"}[value] || "Open";
}

async function boot() {
  const [payload, schedules, card] = await Promise.all([
    fetch("/api/session").then((response) => response.json()),
    fetch("/api/schedules").then((response) => response.json()),
    fetch("/api/model").then((response) => response.json()),
  ]);
  if (payload.error) {
    $("runlog").textContent = payload.error;
    return;
  }
  session = payload;
  decisions = payload.decisions || {};
  currentId = session.changes[0].id;
  session.changes.forEach((change) => {
    decisions[change.id] = decisions[change.id] || {};
    change.lines.forEach((line) => {
      if (line.decision) decisions[change.id][line.id] = line.decision;
    });
  });
  const graphStatus = session.graph || {};
  $("conn").innerHTML = graphStatus.ok
    ? `<span class="dot on"></span><strong>Neo4j graph connected</strong>`
    : `<span class="dot on"></span><strong>Local public graph available</strong>`;
  $("brand-sub").textContent = schedules.map((item) => `${item.id} ${item.lines}`).join(" · ");
  $("schedule").innerHTML = schedules.map((item) => `<option value="${item.id}">${item.id} · ${item.title} · ${item.lines} lines</option>`).join("");
  $("schedule").value = "HC-C";

  renderModel(card);
  renderFiles();
  showStored();

  bind();
}

function renderModel(card) {
  const ndfi = card.ndfi || {};
  $("model").innerHTML = `<div class="eyebrow">MODEL GUIDE</div><h3>How to read these scores</h3><p><b>Similarity</b> measures how closely the notice and reporting-item text align. It prioritizes review and is not a probability of regulatory impact.</p><p><b>Keyword rank</b> is a shared-word baseline. <b>Head rank</b> comes from the original evaluated 28-line review set and appears only where applicable.</p><details><summary>Model & evaluation details</summary><p>${esc(card.model)} uses frozen transformer embeddings. A classification head was trained on dictionary-description pairs, not notice interpretation.</p><p>Held-out definition recall at rank 1: ${esc(card.definition_recall_at_1 ?? '—')}. NDFI item 9.a: head rank ${esc(ndfi.item_9a_head_rank ?? '—')}, keyword rank ${esc(ndfi.item_9a_keyword_rank ?? '—')}, adapted encoder rank ${esc(ndfi.item_9a_finetune_rank ?? '—')}.</p></details><a href="/?view=changes">Analyze an uploaded document instead →</a>`;
}

function updateReviewSummary() {
  if (!session) return;
  const change = current(), marked = decisions[currentId] || {};
  $("review-notices").textContent = session.changes.length;
  $("review-candidates").textContent = live ? rankedCandidateCount : change.candidate_count;
  $("review-completed").textContent = customRun ? '—' : Object.keys(marked).length;
  $("review-in").textContent = customRun ? '—' : Object.values(marked).filter(v => v === 'in').length;
  $("queue-count").textContent = live ? `${rows.length} ranked results` : `${rows.length} stored candidates`;
  const status = change.status === 'not_in_effect' ? 'Proposal · not in effect' : change.status === 'in_effect' ? 'Effective guidance' : 'Supplied review case';
  $("notice-context").innerHTML = `<div class="notice-context-top"><span class="type-badge">${esc(change.file_no)}</span><span class="notice-status ${change.status === 'not_in_effect' ? 'proposal' : ''}">${esc(status)}</span><span>${esc(change.deadline)}</span></div><h2>${esc(change.tab_title)}</h2><p>${esc(change.question)}</p>${change.status_note ? `<div class="proposal-note">${esc(change.status_note)}</div>` : ''}<details><summary>Source & context</summary><p>${esc(change.cite)}</p><p>${esc(change.window)}</p></details>`;
  if(customRun) {
    $("notice-context").innerHTML = `<div class="notice-context-top"><span class="type-badge">CUSTOM TEXT</span><span class="notice-status proposal">Exploratory ranking</span></div><h2>Your pasted notice text</h2><p>${esc($("notice").value.slice(0,240))}${$("notice").value.length>240?'…':''}</p><p class="hint">Ranked against the selected catalog. Supplied notice passages and saved scope decisions do not apply to this custom run.</p><button class="ghost" id="return-notice">Return to supplied notice review</button>`;
    $("return-notice").onclick = () => {customRun=false;live=false;$("notice").value='';showStored();};
  }
  renderReviewRecord();
}
function reviewRecord() {
  return Object.entries(decisions[currentId] || {}).map(([id, decision]) => {
    const line = current().lines.find(l=>l.id===id) || rows.find(l=>l.id===id);
    return {id, decision, caption:line?.caption || id, tasks:decision === 'in' ? line?.tasks || ['Review the original source and attach the institutional source mapping for this item.'] : []};
  });
}
function renderReviewRecord() {
  const records = customRun ? [] : reviewRecord();
  $("review-record-count").textContent = records.length ? `${records.length} decisions recorded` : 'No decisions yet';
  $("review-record").innerHTML = records.length ? records.map(r=>`<div class="review-record-row"><div><span class="pill ${r.decision}">${stamp(r.decision)}</span><strong>${esc(r.id)}</strong><span>${esc(r.caption)}</span></div>${r.tasks.length?`<ul>${r.tasks.map(t=>`<li>${esc(t)}</li>`).join('')}</ul>`:'<p>No implementation tasks generated for this decision.</p>'}</div>`).join('') : `<div class="review-record-empty">${customRun ? 'Custom text runs are exploratory. Switch back to a supplied notice to record scope decisions.' : 'Select a candidate and mark it In scope, Boundary only, or Set aside. In-scope decisions build the suggested task list here.'}</div>`;
}
function exportReview() {
  const record = {exported_at:new Date().toISOString(), workspace:'Atlas impact workbench', mode:customRun?'custom text ranking':'supplied notice review', change:customRun?null:{id:currentId,title:current().tab_title,status:current().status,source:current().cite}, custom_text:customRun?$("notice").value:null, schedule:$("schedule").value, ranking_method:live?'Frozen MiniLM cosine similarity':'Stored classifier evaluation ranks', candidates:rows, decisions:customRun?[]:reviewRecord(), limitation:'Model scores prioritize analyst review. Public lineage does not supply institutional source mappings.'};
  const url=URL.createObjectURL(new Blob([JSON.stringify(record,null,2)],{type:'application/json'}));const link=document.createElement('a');link.href=url;link.download=`atlas-review-${customRun?'custom':currentId}.json`;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
}

function renderFiles() {
  $("files").innerHTML = session.changes.map((change) => `
    <button class="file${change.id === currentId ? " on" : ""}" data-id="${change.id}">
      <small>${esc(change.file_no)}</small>
      <b>${esc(change.tab_title)}</b>
    </button>`).join("");
  $("files").querySelectorAll(".file").forEach((button) => {
    button.onclick = () => {
      currentId = button.dataset.id;
      live = false; customRun = false; $("notice").value = "";
      selectedId = null;
      renderFiles();
      showStored();
    

    };
  });
}

function showStored() {
  const change = current();
  rows = change.lines.map((line) => ({
    id: line.id,
    schedule: line.schedule,
    line: line.line,
    caption: line.caption,
    mdrm: line.mdrm,
    cosine: null,
    cosine_rank: line.model_rank,
    word_rank: line.keyword_rank,
    head: Number(line.score),
    head_rank: line.model_rank,
    head_of: change.candidate_count,
    named: line.why.includes("names the line"),
  }));
  selectedId = rows[0] ? rows[0].id : null;
  $("runlog").textContent = `${change.tab_title}. Showing ${rows.length} candidates from the stored ${change.candidate_count}-item evaluation. Run ranking to score the full selected schedule.`;
  renderTable();
  renderDetail();
  updateReviewSummary();
}

function renderTable() {
  $("lines").innerHTML = rows.map((line) => `
    <tr class="${line.id === selectedId ? "on" : ""}" data-id="${esc(line.id)}">
      <td class="mono"><span class="rank-number">${String(line.cosine_rank).padStart(2,"0")}</span></td>
      <td><div class="line-identifier">${esc(line.schedule)} · ${esc(line.line)}</div><div class="line-caption">${esc(line.caption)}</div>
        <div class="why">${esc(line.mdrm)}${line.named ? " · named in this file" : ""}</div></td>
      <td class="mono"><span class="score-value">${line.cosine == null ? "—" : line.cosine.toFixed(2)}</span></td>
      <td class="mono">${line.head_rank ? line.head_rank + "/" + line.head_of : "—"}</td>
      <td class="mono">${line.word_rank}</td>
      <td><span class="pill ${decisionOf(line.id)}">${stamp(decisionOf(line.id))}</span></td>
    </tr>`).join("");
  $("lines").querySelectorAll("tr").forEach((row) => {
    row.onclick = () => {
      selectedId = row.dataset.id;
      renderTable();
      renderDetail();

    };
  });
}

function renderDetail() {
  const line = rows.find((item) => item.id === selectedId);
  if (!line) {
    $("detail").innerHTML = `<p class="empty">Select a line.</p>`;
    return;
  }
  const head = line.head_rank
    ? `The classification head ranks it ${line.head_rank} of ${line.head_of} on the original review list.`
    : "The classification head was not applied. This line was outside the 28-line list that head was evaluated on.";
  const cosine = line.cosine == null
    ? "Press Run to score this schedule with the frozen embeddings."
    : `Cosine of the frozen embeddings is ${line.cosine.toFixed(2)}, rank ${line.cosine_rank} of ${rows.length} on ${line.schedule}.`;
  const width = (rank) => `${Math.max(8, 100 - (rank - 1) * 3)}%`;
  $("detail").innerHTML = `
    <h3 style="margin:0 0 6px">${esc(line.schedule)} ${esc(line.line)} · ${esc(line.caption)}</h3>
    <div class="bars">
      <div class="bar"><span>Embeddings</span><i><span style="width:${line.cosine == null ? "0%" : Math.max(0, Math.round(line.cosine * 100)) + "%"}"></span></i><span>${line.cosine == null ? "—" : line.cosine.toFixed(2)}</span></div>
      <div class="bar"><span>Head rank</span><i><span style="width:${line.head_rank ? width(line.head_rank) : "0%"}"></span></i><span>${line.head_rank || "—"}</span></div>
      <div class="bar"><span>Word rank</span><i><span style="width:${width(line.word_rank)}"></span></i><span>${line.word_rank}</span></div>
    </div>
    <p>${cosine} ${head} Shared-word rank is ${line.word_rank}. ${line.named ? "This file names the line." : ""}</p>
    <div class="decision-heading">ANALYST SCOPE DECISION</div><div class="decisions">
      <button type="button" ${customRun ? "disabled" : ""} data-v="in" aria-pressed="${decisionOf(line.id) === "in"}">In scope</button>
      <button type="button" ${customRun ? "disabled" : ""} data-v="boundary" aria-pressed="${decisionOf(line.id) === "boundary"}">Boundary only</button>
      <button type="button" ${customRun ? "disabled" : ""} data-v="out" aria-pressed="${decisionOf(line.id) === "out"}">Set aside</button>
    </div>${customRun?'<p class="hint">Custom text ranking is exploratory. Decisions are disabled so custom results do not overwrite the supplied notice review.</p>':''}`;
  const evidence = current().lines.find(l=>l.id===line.id);
  $("notice-evidence").innerHTML = evidence && !customRun ? `<details open><summary>Supporting evidence for ${esc(line.schedule)} ${esc(line.line)}</summary><div class="evidence-columns"><div><span>DICTIONARY EXCERPT</span><p>${esc(evidence.before)}</p></div><div><span>CURATED NOTICE PASSAGE</span><p>${esc(evidence.after)}</p></div></div><p class="hint">${esc(current().cite)}</p></details>` : `<p class="hint">${customRun?"Ranked against your pasted text. The curated notice passages do not substantiate this custom run.":"This item is outside the stored evidence review set. Inspect the public trace and verify the original source before deciding."}</p>`;
  $("detail").querySelectorAll(".decisions button").forEach((button) => {
    button.onclick = async () => {
      const response = await fetch("/api/decision", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({change: currentId, line: line.id, decision: button.dataset.v}),
      });
      const payload = await response.json();
      if (!response.ok || payload.error) { $("runlog").textContent = payload.error || "Decision could not be saved."; return; }
      decisions[currentId] = decisions[currentId] || {};
      decisions[currentId][line.id] = button.dataset.v;
      session = payload;
      updateReviewSummary();
      renderTable();
      renderDetail();
    };
  });
}

async function runRank() {
  const button = $("run"); button.disabled = true; button.textContent = 'Ranking items…';
  $("runlog").textContent = "Reading the notice and ranking schedule items with MiniLM…";
  try {
    const response = await fetch('/api/rank', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({schedule:$("schedule").value,change:currentId,text:$("notice").value})});
    const payload = await response.json();
    if(!response.ok || !payload.ok) throw new Error(payload.error || 'The model could not score this schedule.');
    live=true; customRun=!!$("notice").value.trim(); rankedCandidateCount=payload.candidate_count; scheduleId=payload.schedule;
    rows=payload.lines.slice(0,40);selectedId=rows[0]?.id || null;
    $("runlog").textContent = `Ranked ${payload.candidate_count} ${payload.schedule} items. Showing the top ${rows.length} by frozen transformer similarity.${customRun?' Custom text run: scope decisions are disabled.':' Select an item, inspect its evidence, and record a scope decision.'}`;
    renderTable();renderDetail();updateReviewSummary();
  } catch(error) { $("runlog").textContent = 'Ranking unavailable. '+error.message; }
  finally {button.disabled=false;button.textContent='Rank reporting items';}
}

function show(tab) {
  document.querySelectorAll('section.tab').forEach(section=>section.hidden=section.id!==tab);
  document.querySelectorAll('.review-tabs button').forEach(button=>button.classList.toggle('on',button.dataset.tab===tab));
}
function bind(){
  $('export-review').onclick=exportReview;
  document.querySelectorAll('.review-tabs button').forEach(button=>button.onclick=()=>show(button.dataset.tab));
  $('run').onclick=runRank;
  $('schedule').onchange=()=>{scheduleId=$('schedule').value;$('runlog').textContent=`Schedule ${scheduleId} selected. Click Rank reporting items to refresh the queue.`;};
}
hydrateIcons();
boot().catch(error=>{$('runlog').textContent='The review workspace could not load. '+error.message;});
