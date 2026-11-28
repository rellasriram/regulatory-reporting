'use strict';

const el = id => document.getElementById(id);
const url = new URLSearchParams(location.search);
const snapshot = url.get('document');
const route = '/api/knowledge-graph/' + encodeURIComponent(snapshot || '');
const focusFromUrl = url.get('focus');
const labels = {report:'Report',version:'Version',schedule:'Schedule',line_item:'Line item',evidence:'PDF evidence',mdrm:'MDRM',logic:'Calculation rule',column:'Column',table:'Table',validation:'Validation check',source:'Source file'};
const palette = {report:'#234f98',version:'#34598e',schedule:'#365fc0',line_item:'#654b9c',evidence:'#556f96',mdrm:'#146b84',column:'#915230',table:'#315f92',logic:'#6d4f92',validation:'#8b4b6b',source:'#496080'};
const queryExample = 'MATCH p = (report:AtlasNode {snapshot: $snapshot, kind: "report"})' +
    '-[:ATLAS_RELATIONSHIP {kind: "CONTAINS"}]->(schedule:AtlasNode {snapshot: $snapshot})\nRETURN p LIMIT 25';
let graph = {nodes:[],edges:[],rows:[]};
let focus = snapshot;
let selected = null;
let sceneRoot = snapshot;
let menuReturn;
let drawing = [];
const positions = new Map();
const view = {zoom:1, x:0, y:0};
let gesture;
let moved = false;
let selectedKind = 'schedule';
let requestNumber = 0;
let questionNumber = 0;
let investigations = {schedules:[],tables:[]};

async function request(path, options) {
    const response = await fetch(path, options);
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw Error(result.error || 'Atlas could not complete this request.');
    return result;
}
function button(text, action) {
    const element = document.createElement('button');
    element.type = 'button';
    element.textContent = text;
    element.onclick = action;
    return element;
}
function describe(kind) {
    return labels[kind] || kind || 'Node';
}
function nodeTitle(node) {
    return node.label || node.id;
}
function updateSelection() {
    const node = graph.nodes.find(value => value.id === selected);
    const host = el('graph-selection');
    host.textContent = node ? describe(node.kind) + ' · ' + nodeTitle(node) + (node.title ? ' · ' + node.title : '') : 'Select a node to inspect its relationships.';
    if (node?.document && node?.page) {
        const link = document.createElement('a');
        link.textContent = 'Source PDF p. ' + node.page + ' ↗';
        const path = '/api/documents/' + encodeURIComponent(node.document);
        if (node.kind === 'validation' && node.target_code && /\d+$/.test(node.label)) {
            link.textContent = 'Highlighted edit · p. ' + node.page + ' ↗';
            link.href = path + '/pages/' + node.page + '.png?' + new URLSearchParams({
                edit_number: node.label.match(/\d+$/)[0], edit_target: node.target_code,
            });
        } else {
            link.href = path + '/pdf#page=' + node.page;
        }
        link.target = '_blank';
        link.rel = 'noopener';
        host.append(link);
    }
    const preview = el('graph-data-preview');
    preview.hidden = !node?.preview_json;
    preview.replaceChildren();
    if (node?.preview_json) {
        const rows = JSON.parse(node.preview_json);
        const heading = document.createElement('h3');
        heading.textContent = node.lineage_origin || 'Source observations';
        showRows(rows, 'graph-data-preview');
        preview.prepend(heading);
    }
    updateGraphSuggestions(node);
    el('graph-neighbors').querySelectorAll('button').forEach(item => item.setAttribute('aria-pressed', item.dataset.key === selected));
    el('graph-up').disabled = !selected || selected === snapshot;
    el('graph-node-actions').disabled = !selected;
    el('graph-down').disabled = !selected;
    draw();
}
function showGraph(result, options = {}) {
    const {expand = false, preservePositions = expand, anchor = focus} = options;
    const oldCount = expand ? graph.nodes.length : 0;
    const oldEdges = expand ? graph.edges.length : 0;
    if (!preservePositions) positions.clear();
    const nodes = new Map((expand ? graph.nodes : []).map(node => [node.id,node]));
    const edges = new Map((expand ? graph.edges : []).map(edge => [edgeKey(edge),edge]));
    for (const node of result.nodes) nodes.set(node.id,node);
    for (const edge of result.edges) edges.set(edgeKey(edge),edge);
    graph = {...result,nodes:[...nodes.values()],edges:[...edges.values()]};
    selected = nodes.has(anchor) ? anchor : graph.nodes[0]?.id;
    el('graph-empty').hidden = Boolean(graph.nodes.length);
    placeNodes(selected);
    const controls = graph.nodes.map(node => {
        const control = button(nodeTitle(node), () => { selected = node.id; updateSelection(); });
        control.dataset.key = node.id;
        return control;
    });
    el('graph-neighbors').replaceChildren(...controls);
    fitScene();
    updateSelection();
    return {nodes:graph.nodes.length-oldCount,edges:graph.edges.length-oldEdges};
}

function edgeKey(edge) {
    return JSON.stringify([edge.source,edge.target,edge.type]);
}
function placeNodes(anchor) {
    if (!anchor) return;
    if (!positions.has(anchor)) positions.set(anchor,{
        x:positions.size ? Math.max(...[...positions.values()].map(point=>point.x))+170 : 0,
        y:0,
    });
    const origin = positions.get(anchor);
    const fresh = graph.nodes.filter(node => !positions.has(node.id));
    const radius = Math.max(140,Math.ceil(fresh.length/14)*145);
    for (const [index,node] of fresh.entries()) {
        // Keep existing nodes fixed and place new neighbors around their anchor.
        let attempt = 0;
        let point;
        do {
            const angle = (index + attempt*.57) * 2.399963;
            const ring = radius*(.48 + .52*Math.sqrt((index+1)/(fresh.length || 1))) + attempt*19;
            point = {x:origin.x+Math.cos(angle)*ring, y:origin.y+Math.sin(angle)*ring};
            attempt += 1;
        } while (attempt < 36 && [...positions.values()].some(p => Math.hypot(p.x-point.x,p.y-point.y)<83));
        positions.set(node.id,point);
    }
}
function canvasSize() {
    const canvas = el('graph-canvas');
    return {width:canvas.clientWidth || 440,height:canvas.clientHeight || 400};
}
function screen(point) {
    const {width,height} = canvasSize();
    return {x:width/2+view.x+point.x*view.zoom,y:height/2+view.y+point.y*view.zoom};
}
function fitScene() {
    if (!positions.size) {
        Object.assign(view,{zoom:1,x:0,y:0});
        draw();
        return;
    }
    const points = [...positions.values()];
    const xs = points.map(point=>point.x), ys = points.map(point=>point.y);
    const minX = Math.min(...xs), maxX = Math.max(...xs), minY = Math.min(...ys), maxY = Math.max(...ys);
    const {width,height} = canvasSize();
    view.zoom = Math.min(1.3,(width-116)/Math.max(140,maxX-minX),(height-72)/Math.max(100,maxY-minY));
    view.x = -(minX+maxX)/2*view.zoom;
    view.y = -(minY+maxY)/2*view.zoom;
    draw();
}
function zoomBy(factor, origin) {
    const {width,height} = canvasSize();
    const next = Math.max(.12,Math.min(3,view.zoom*factor));
    const ratio = next/view.zoom;
    const offsetX = (origin?.x ?? width/2)-width/2;
    const offsetY = (origin?.y ?? height/2)-height/2;
    view.x = offsetX+(view.x-offsetX)*ratio;
    view.y = offsetY+(view.y-offsetY)*ratio;
    view.zoom = next;
    draw();
}
function draw() {
    const canvas = el('graph-canvas');
    const context = canvas.getContext('2d');
    const {width,height} = canvasSize();
    const ratio = window.devicePixelRatio || 1;
    canvas.width = width * ratio;
    canvas.height = height * ratio;
    context.scale(ratio, ratio);
    const fontSize = Math.max(8,Math.min(15,12*view.zoom));
    const dot = Math.max(5,Math.min(12,10*view.zoom));
    context.font = '650 '+fontSize+'px system-ui';
    drawing = graph.nodes.filter(node=>positions.has(node.id)).map(node=>({
        node,...screen(positions.get(node.id)),dot,
    }));
    const byKey = new Map(drawing.map(point=>[point.node.id,point]));
    for (const edge of graph.edges) {
        const a = byKey.get(edge.source), b = byKey.get(edge.target);
        if (!a || !b || a === b) continue;
        const angle = Math.atan2(b.y-a.y,b.x-a.x);
        const endX = b.x-(dot+2)*Math.cos(angle), endY = b.y-(dot+2)*Math.sin(angle);
        const active = edge.source === selected || edge.target === selected;
        context.strokeStyle = active ? '#356ac0' : '#a5b8d6';
        context.lineWidth = active ? 1.7 : 1;
        context.beginPath();
        context.moveTo(a.x,a.y); context.lineTo(endX,endY);
        context.lineTo(endX-6*Math.cos(angle-.55),endY-6*Math.sin(angle-.55));
        context.moveTo(endX,endY); context.lineTo(endX-6*Math.cos(angle+.55),endY-6*Math.sin(angle+.55));
        context.stroke();
    }
    context.textAlign = 'center';
    context.textBaseline = 'top';
    for (const {node,x,y} of drawing) {
        if (x < -100 || y < -30 || x > width+100 || y > height+35) continue;
        const label = nodeTitle(node);
        const text = label.length > 23 ? label.slice(0,22)+'…' : label;
        context.beginPath();
        context.arc(x,y,dot,0,2*Math.PI);
        context.fillStyle = palette[node.kind] || '#4b658d';
        context.fill();
        context.strokeStyle = node.id === selected ? '#81a9f3' : '#fff';
        context.lineWidth = node.id === selected ? 4 : 1.5;
        context.stroke();
        if (view.zoom >= .38 || node.id === selected) {
            context.lineWidth = 3;
            context.strokeStyle = '#f6f9ff';
            context.strokeText(text,x,y+dot+3);
            context.fillStyle = '#223d64';
            context.fillText(text,x,y+dot+3);
        }
    }
}
const canvas = el('graph-canvas');
function pointer(event) {
    const bounds = canvas.getBoundingClientRect();
    return {x:event.clientX-bounds.left,y:event.clientY-bounds.top};
}
function hit(event) {
    const p = pointer(event);
    return [...drawing].reverse().find(n=>Math.hypot(n.x-p.x,n.y-p.y)<n.dot+7);
}
canvas.onpointerdown = event => {
    if (event.button !== 0) return;
    const target = hit(event);
    gesture = {...pointer(event), target:target?.node.id};
    moved = false;
    canvas.setPointerCapture(event.pointerId);
    if (target) { selected = target.node.id; updateSelection(); }
};
canvas.onpointermove = event => {
    if (!gesture) return;
    const point = pointer(event);
    const dx = point.x-gesture.x, dy = point.y-gesture.y;
    if (!dx && !dy) return;
    moved = true;
    if (gesture.target) {
        const node = positions.get(gesture.target);
        node.x += dx/view.zoom;
        node.y += dy/view.zoom;
    } else {
        view.x += dx;
        view.y += dy;
    }
    Object.assign(gesture,point);
    draw();
};
canvas.onpointerup = canvas.onpointercancel = () => { gesture = null; };
canvas.ondblclick = event => {
    const point = hit(event);
    if (!moved && point) explore(point.node.id,'out',true);
};
canvas.addEventListener('wheel', event => {
    event.preventDefault();
    zoomBy(Math.exp(-event.deltaY*.0015),pointer(event));
}, {passive:false});
new ResizeObserver(draw).observe(canvas);
el('graph-fit').onclick = fitScene;
el('graph-zoom-in').onclick = () => zoomBy(1.25);
el('graph-zoom-out').onclick = () => zoomBy(.8);
function removeSelected() {
    if (!selected) return;
    const removed = selected;
    positions.delete(removed);
    showGraph({...graph,nodes:graph.nodes.filter(node=>node.id !== removed),
        edges:graph.edges.filter(edge=>edge.source !== removed && edge.target !== removed)},
        {anchor:focus,preservePositions:true});
    el('graph-status').textContent = graph.nodes.length+' nodes remain in the scene.';
}

const menu = el('graph-node-menu');
const menuButton = el('graph-node-actions');
const menuItems = [...menu.querySelectorAll('[role="menuitem"]')];
function closeNodeMenu(restoreFocus = false) {
    if (menu.hidden) return;
    menu.hidden = true;
    menuButton.setAttribute('aria-expanded','false');
    if (restoreFocus) menuReturn?.focus({preventScroll:true});
}
function openNodeMenu(node, x, y, trigger) {
    if (!node) return;
    selected = node.id;
    updateSelection();
    menuReturn = trigger;
    el('graph-menu-title').textContent = describe(node.kind)+' · '+nodeTitle(node);
    menu.hidden = false;
    menu.style.left = Math.max(8,Math.min(x,window.innerWidth-menu.offsetWidth-8))+'px';
    menu.style.top = Math.max(8,Math.min(y,window.innerHeight-menu.offsetHeight-8))+'px';
    menuButton.setAttribute('aria-expanded','true');
    menuItems[0].focus({preventScroll:true});
}
canvas.oncontextmenu = event => {
    const point = hit(event);
    if (!point) return;
    event.preventDefault();
    openNodeMenu(point.node,event.clientX,event.clientY,canvas);
};
function openSelectedMenu(trigger) {
    const bounds = trigger.getBoundingClientRect();
    openNodeMenu(graph.nodes.find(node=>node.id===selected),bounds.left,bounds.bottom+5,trigger);
}
menuButton.onclick = () => menu.hidden ? openSelectedMenu(menuButton) : closeNodeMenu(true);
canvas.onkeydown = event => {
    if (event.key === 'ContextMenu' || (event.shiftKey && event.key === 'F10')) {
        event.preventDefault();
        openSelectedMenu(menuButton);
    }
};
menu.addEventListener('keydown', event => {
    const index = menuItems.indexOf(document.activeElement);
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
        event.preventDefault();
        const step = event.key === 'ArrowDown' ? 1 : -1;
        menuItems[(index+step+menuItems.length)%menuItems.length].focus();
    }
    if (event.key === 'Escape' || event.key === 'Tab') closeNodeMenu(true);
});
document.addEventListener('pointerdown', event => {
    if (!menu.contains(event.target) && event.target !== menuButton) closeNodeMenu();
});
window.addEventListener('resize', () => closeNodeMenu());
for (const item of menuItems) {
    item.onclick = () => {
        const id = selected;
        closeNodeMenu(true);
        if (!id) return;
        const action = item.dataset.nodeAction;
        if (action === 'up') explore(id,'in',true);
        if (action === 'down') explore(id,'out',true);
        if (action === 'focus') explore(id);
        if (action === 'isolate') {
            const node = graph.nodes.find(candidate=>candidate.id===id);
            sceneRoot = focus = id;
            showGraph({nodes:[node],edges:[],rows:[]},{anchor:id});
            el('graph-crumbs').textContent = 'Focus: '+describe(node.kind)+' · '+nodeTitle(node);
            el('graph-status').textContent = 'Showing only the selected node. Drill up or down to reveal connections.';
        }
        if (action === 'remove') removeSelected();
    };
}

async function explore(id, direction = 'both', remember = false) {
    const number = ++requestNumber;
    el('graph-status').textContent = 'Loading graph…';
    try {
        const args = {focus:id,direction};
        if (remember) args.relationship = el('graph-expansion-type').value;
        const result = await request(route + '?' + new URLSearchParams(args));
        if (number !== requestNumber) return;
        if (!remember) el('graph-answers').hidden = true;
        focus = id;
        if (!remember) sceneRoot = id;
        const added = showGraph(result,{expand:remember,anchor:id});
        const anchor = graph.nodes.find(value => value.id === sceneRoot);
        el('graph-crumbs').textContent = anchor ? 'Focus: ' + describe(anchor.kind) + ' · ' + nodeTitle(anchor) : '';
        const delta = added.nodes || added.edges
            ? `Added ${added.nodes} nodes and ${added.edges} relationships. `
            : 'No new connections in this direction. ';
        el('graph-status').textContent = result.nodes.length
            ? (remember ? delta : '') +
                `${graph.nodes.length} nodes and ${graph.edges.length} relationships in the scene.`
            : 'No matching node in this snapshot.';
    } catch (error) {
        if (number === requestNumber) el('graph-status').textContent = error.message;
    }
}
el('graph-root').onclick = () => explore(snapshot, 'out');
el('graph-down').onclick = () => { if (selected) explore(selected,'out',true); };
el('graph-up').onclick = () => {
    if (!selected) return;
    explore(selected,'in',true);
};

el('graph-search-form').onsubmit = async event => {
    event.preventDefault();
    const host = el('graph-search-results');
    host.hidden = false;
    host.textContent = 'Searching this report…';
    try {
        const term = el('graph-search').value;
        const data = await request(route + '?' + new URLSearchParams({search:term}));
        if (el('graph-search').value !== term) return;
        host.replaceChildren(...data.matches.map(node => button(
            describe(node.kind)+' · '+(node.label || node.id), () => {
                host.hidden = true;
                explore(node.id);
            },
        )));
        const exact = data.matches.find(node => node.id.toLowerCase() === term.trim().toLowerCase());
        if (exact) {
            host.hidden = true;
            explore(exact.id);
        }
        if (!data.matches.length) host.textContent = 'No matching nodes in this report version.';
    } catch (error) {
        host.textContent = error.message;
    }
};

function addNodes(rows, append = false) {
    const panel = el('graph-nodes');
    if (!append) panel.replaceChildren();
    for (const node of rows.slice(0,100)) panel.append(button(node.label || node.id, () => explore(node.id)));
    const more = el('graph-more');
    more.hidden = rows.length <= 100;
    more.onclick = async () => {
        more.disabled = true;
        const kind = selectedKind;
        try {
            const data = await request(route + '?' + new URLSearchParams({kind,after:rows[99].id}));
            if (selectedKind === kind) addNodes(data.nodes,true);
        } catch (error) {
            el('graph-status').textContent = error.message;
        } finally {
            more.disabled = false;
        }
    };
}
function renderCatalog(data) {
    el('graph-types').replaceChildren(...data.types.map(row => {
        const control = button(describe(row.kind) + ' · ' + row.count, async () => {
            selectedKind = row.kind;
            el('graph-node-heading').textContent = describe(row.kind) + ' nodes';
            el('graph-types').querySelectorAll('button').forEach(item => item.setAttribute('aria-pressed',item === control));
            try {
                const result = await request(route + '?' + new URLSearchParams({kind:row.kind}));
                if (selectedKind === row.kind) addNodes(result.nodes);
            } catch (error) { el('graph-status').textContent = error.message; }
        });
        control.setAttribute('aria-pressed', row.kind === selectedKind);
        return control;
    }));
    el('graph-relationships').replaceChildren(...data.relationships.map(row => {
        return button(row.kind.replaceAll('_',' ').toLowerCase() + ' · ' + row.count, () => {
            el('graph-query').value = 'MATCH p = (:AtlasNode {snapshot:$snapshot})' +
                '-[r:ATLAS_RELATIONSHIP]->(:AtlasNode {snapshot:$snapshot})\n' +
                'WHERE r.kind = ' + JSON.stringify(row.kind) + '\nRETURN p LIMIT 50';
            el('graph-query-form').requestSubmit();
        });
    }));
    const filter = el('graph-expansion-type');
    const previous = filter.value;
    filter.replaceChildren(new Option('All types',''),...data.relationships.map(row=>
        new Option(row.kind.replaceAll('_',' ').toLowerCase(),row.kind)));
    if ([...filter.options].some(option=>option.value===previous)) filter.value = previous;
    el('graph-node-heading').textContent = describe(selectedKind) + ' nodes';
    addNodes(data.nodes);
}
const questionRoute = route + '/investigate';
const questionHelp = {
    schedule:'Shows field references mapped to the selected schedule or line item.',
    table:'Shows configured MDRM rules that read columns in this table. Review applicability before changing source logic.',
    sources:'Shows the configured columns read by this MDRM’s rules.',
    validation:'Shows where the MDRM appears as a target or input in a published check.',
};
function selectedQuestion() {
    return el('graph-question').value;
}
function questionValue() {
    const mode = selectedQuestion();
    return mode === 'schedule' || mode === 'table'
        ? el('graph-question-value').value : el('graph-question-code').value.trim().toUpperCase();
}
function updateQuestionButton() {
    el('graph-investigate').disabled = !questionValue();
}
async function loadLineItemChoices() {
    const schedule = el('graph-question-value').value;
    const number = ++questionNumber;
    const field = el('graph-question-item');
    field.replaceChildren(new Option('All line items',''));
    if (!schedule) return;
    try {
        const result = await request(questionRoute + '?' + new URLSearchParams({schedule}));
        if (questionNumber !== number || selectedQuestion() !== 'schedule') return;
        field.append(...result.items.map(item => new Option(item,item)));
    } catch (error) {
        if (questionNumber === number) el('graph-investigation-hint').textContent = error.message;
    }
}
function setupQuestion() {
    const mode = selectedQuestion(), scoped = mode === 'schedule' || mode === 'table';
    questionNumber += 1;
    el('graph-question-scope').hidden = !scoped;
    el('graph-question-code-wrap').hidden = scoped;
    el('graph-question-item-wrap').hidden = mode !== 'schedule';
    el('graph-investigation-hint').textContent = questionHelp[mode];
    if (scoped) {
        const choices = mode === 'schedule' ? investigations.schedules : investigations.tables;
        el('graph-question-value-label').textContent = mode === 'schedule' ? 'Schedule' : 'Source table';
        el('graph-question-value').replaceChildren(new Option(
            choices.length ? 'Choose '+(mode === 'schedule' ? 'a schedule' : 'a table') : 'No options in this version',''
        ),...choices.map(row => new Option(row.label || row.id,row.id)));
        if (mode === 'schedule') loadLineItemChoices();
    }
    updateQuestionButton();
}
el('graph-question').onchange = setupQuestion;
el('graph-question-value').onchange = () => {
    updateQuestionButton();
    if (selectedQuestion() === 'schedule') loadLineItemChoices();
};
el('graph-question-code').oninput = updateQuestionButton;
el('graph-investigate-form').onsubmit = async event => {
    event.preventDefault();
    const question = selectedQuestion(), value = questionValue();
    if (!value) return;
    const scope = question === 'schedule' || question === 'table'
        ? el('graph-question-value').selectedOptions[0]?.text : value;
    const item = question === 'schedule' ? el('graph-question-item').value : '';
    const number = ++requestNumber;
    const run = el('graph-investigate');
    run.disabled = true;
    el('graph-investigation-hint').textContent = 'Finding connected fields…';
    try {
        const result = await request(questionRoute,{method:'POST',headers:{'Content-Type':'application/json'},
            body:JSON.stringify({question,value,item})});
        if (number !== requestNumber) return;
        el('graph-answers').hidden = false;
        el('graph-answer-title').textContent = scope + (item ? ' · Item '+item : '');
        const unique = new Map(result.rows.map(row=>[JSON.stringify(row),row]));
        const rows = [...unique.values()];
        el('graph-answer-summary').textContent = rows.length
            ? rows.length + ' distinct connections shown' + (result.truncated ? ' from the first 100 paths.' : '.')
            : 'No matching connections in this report version.';
        const anchor = (result.nodes.find(node=>node.id===value)
            || result.nodes.find(node=>question==='table' && node.kind==='table' && node.label===value)
            || result.nodes[0])?.id;
        focus = sceneRoot = anchor;
        showGraph(result,{anchor});
        showRows(rows,'graph-answer-rows');
        el('graph-crumbs').textContent = 'Investigation: '+scope+(item ? ' · Item '+item : '');
        el('graph-status').textContent = result.nodes.length+' nodes and '+result.edges.length+' relationships in this investigation.';
        el('graph-investigation-hint').textContent = questionHelp[question];
    } catch (error) {
        if (number === requestNumber) el('graph-investigation-hint').textContent = error.message;
    } finally {
        updateQuestionButton();
    }
};

function updateGraphSuggestions(node) {
    const code = node?.kind === 'mdrm' ? node.id : 'BHCK3300';
    const table = node?.kind === 'table' ? node.label
        : investigations.tables.find(row=>row.label==='warehouse.loan_positions')?.label || investigations.tables[0]?.label;
    const schedule = node?.kind === 'schedule' ? node.label.replace(/^Schedule /i,'') : investigations.schedules.find(item=>item.label==='HC-C')?.label || investigations.schedules[0]?.label?.replace(/^Schedule /i,'');
    const supportedCodes = node?.kind === 'mdrm' || !el('graph-return').href.includes('/ffiec-');
    const questions = [
        ...(schedule ? ['Which MDRMs belong to Schedule '+schedule+'?'] : []),
        ...(table ? ['Which MDRMs read from '+table+'?', 'What columns are in '+table+'?'] : []),
        ...(supportedCodes ? ['Which source columns does '+code+' read?', 'Which checks reference '+code+'?'] : []),
    ].slice(0,4);
    el('graph-chat-suggestions').replaceChildren(...questions.map(question =>
        button(question, () => {
            if (!el('graph-chat-send').disabled) askGraph(question);
        })));
}
function chatMessage(title, content) {
    const message = document.createElement('article');
    const label = document.createElement('strong');
    const text = document.createElement('p');
    label.textContent = title;
    text.textContent = content;
    message.append(label,text);
    el('graph-chat-thread').append(message);
    el('graph-chat-thread').scrollTop = el('graph-chat-thread').scrollHeight;
    return text;
}
async function askGraph(question) {
    question = question.trim();
    if (!question) return;
    const send = el('graph-chat-send');
    send.disabled = true;
    el('graph-chat-question').value = '';
    chatMessage('You',question);
    const answer = chatMessage('Atlas','Finding connections…');
    const number = ++requestNumber;
    const selectedNode = graph.nodes.find(node=>node.id===selected);
    const context = selectedNode?.kind === 'table' ? selectedNode.label : selected || '';
    try {
        const response = await request(route+'/chat',{method:'POST',headers:{'Content-Type':'application/json'},
            body:JSON.stringify({question,context})});
        answer.textContent = response.answer;
        const result = response.result;
        if (!result) return;
        const trace = document.createElement('details');
        const summary = document.createElement('summary');
        const statement = document.createElement('pre');
        summary.textContent = 'Cypher executed' + (response.planner==='Local AI' ? ' · planned by local AI' : '');
        statement.textContent = result.cypher;
        trace.append(summary,statement);
        answer.parentElement.append(trace);
        if (requestNumber !== number) return;
        const anchor = (result.nodes.find(node=>node.id===response.focus)
            || result.nodes.find(node=>node.label===response.focus)
            || result.nodes[0])?.id;
        focus = sceneRoot = anchor;
        showGraph(result,{anchor});
        el('graph-answers').hidden = false;
        el('graph-answer-title').textContent = 'Graph assistant results';
        el('graph-answer-summary').textContent = response.answer;
        showRows(result.rows,'graph-answer-rows');
        el('graph-crumbs').textContent = 'Graph assistant · '+response.focus;
        el('graph-status').textContent = result.nodes.length+' nodes and '+result.edges.length+' relationships in this investigation.';
        el('graph-query').value = result.cypher;
    } catch (error) {
        answer.textContent = error.message;
    } finally {
        send.disabled = false;
    }
}
el('graph-chat-form').onsubmit = event => {
    event.preventDefault();
    if (!el('graph-chat-send').disabled) askGraph(el('graph-chat-question').value);
};

async function loadWorkspace(preferred = focusFromUrl) {
    if (!snapshot) return;
    el('graph-status').textContent = 'Checking the report snapshot…';
    try {
        const data = await request(route + '?' + new URLSearchParams({kind:selectedKind}));
        const doc = data.document;
        el('graph-context').textContent = doc.filename + ' · ' + doc.version.slice(0,7);
        el('graph-return').href = '/reports/' + encodeURIComponent(doc.report || 'fr-y9c') + '?' + new URLSearchParams({document:snapshot});
        el('graph-sync').hidden = false;
        el('graph-workspace').hidden = !data.synced;
        if (!data.synced) {
            el('graph-status').textContent = 'This report version is indexed. Build its Neo4j snapshot to explore the graph.';
            el('graph-sync').textContent = 'Build graph';
            return;
        }
        el('graph-sync').textContent = 'Refresh snapshot';
        renderCatalog(data);
        try {
            investigations = await request(questionRoute);
            setupQuestion();
            updateGraphSuggestions();
        } catch (error) {
            el('graph-investigation-hint').textContent = error.message;
        }
        await explore(preferred || snapshot, preferred ? 'both' : 'out');
    } catch (error) {
        el('graph-status').textContent = error.message;
    }
}
el('graph-sync').onclick = async () => {
    const sync = el('graph-sync');
    sync.disabled = true;
    el('graph-status').textContent = 'Building the graph snapshot in Neo4j…';
    try {
        await request('/api/documents/' + encodeURIComponent(snapshot) + '/neo4j',{method:'POST'});
        await loadWorkspace(focus);
    } catch (error) {
        el('graph-status').textContent = error.message;
    } finally { sync.disabled = false; }
};
el('graph-example').onclick = () => { el('graph-query').value = queryExample; };
el('graph-query').value = queryExample;
function showRows(rows, id = 'graph-query-output') {
    const host = el(id);
    host.replaceChildren();
    if (!rows.length) return;
    const table = document.createElement('table'), headings = Object.keys(rows[0]);
    const header = table.createTHead().insertRow();
    for (const heading of headings) {
        const cell = document.createElement('th'); cell.textContent = heading; header.append(cell);
    }
    const body = table.createTBody();
    for (const record of rows) {
        const row = body.insertRow();
        for (const heading of headings) {
            const value = record[heading];
            row.insertCell().textContent = typeof value === 'string' ? value : JSON.stringify(value);
        }
    }
    host.append(table);
}
el('graph-query-form').onsubmit = async event => {
    event.preventDefault();
    const run = el('graph-run'), status = el('graph-query-status');
    const number = ++requestNumber;
    run.disabled = true;
    status.textContent = 'Running Cypher…';
    try {
        const result = await request(route,{method:'POST',headers:{'Content-Type':'application/json'},
            body:JSON.stringify({query:el('graph-query').value})});
        if (number !== requestNumber) return;
        showGraph(result);
        el('graph-answers').hidden = true;
        showRows(result.rows);
        el('graph-crumbs').textContent = 'Cypher results';
        el('graph-status').textContent = '';
        status.textContent = result.rows.length + (result.truncated ? '+ rows. Showing the first 100.' : ' rows returned.');
    } catch (error) { if (number === requestNumber) status.textContent = error.message; }
    finally { run.disabled = false; }
};
loadWorkspace();
