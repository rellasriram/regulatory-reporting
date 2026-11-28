'use strict';

const byId = id => document.getElementById(id);
const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, char => ({
    '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;',
}[char]));
const dateFormat = new Intl.DateTimeFormat('en', {month:'short', year:'numeric', timeZone:'UTC'});
const month = version => dateFormat.format(new Date(version + 'T00:00:00Z'));
const reportId = location.pathname.split('/')[2];
const reportUrl = id => '/reports/' + encodeURIComponent(id);
const reportApi = '/api/report-workspaces';
const pdfUrl = (doc, page = 1) => '/api/documents/' + encodeURIComponent(doc.id) + '/pdf#page=' + page;
let library = [];
let currentReport;
let result;
let comparisonRequest = 0;

async function getJSON(path, options) {
    const response = await fetch(path, options);
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || 'Atlas could not complete the request. Try again.');
    return data;
}

async function loadReports() {
    library = (await getJSON(reportApi)).workspaces;
    byId('portal-status').textContent = '';
    if (!reportId) {
        renderHome();
        return;
    }
    currentReport = library.find(report => report.id === reportId && report.added);
    if (!currentReport) {
        byId('portal-status').textContent = 'This report has no workspace yet. Add it from Reporting workspaces.';
        return;
    }
    renderWorkspace(new URLSearchParams(location.search).get('document'));
}

function renderHome() {
    const reports = library.filter(report => report.added);
    const available = library.filter(report => !report.added);
    byId('report-home').hidden = false;
    byId('portal-home-link').setAttribute('aria-current', 'page');
    byId('open-add-report').hidden = !available.length;
    renderReportCards(reports);
    byId('report-choice').innerHTML = available.map(report =>
        `<option value="${escapeHtml(report.id)}">${escapeHtml(report.code)}</option>`).join('');
}

function renderReportCards(reports = library.filter(report => report.added)) {
    const query = byId('workspace-search').value.trim().toLowerCase();
    const compact = value => value.replace(/[^a-z0-9]/g, '');
    const readiness = byId('workspace-readiness').value;
    const shown = reports.filter(({code, title, versions}) => {
        const matches = !query || (code + ' ' + title).toLowerCase().includes(query)
            || (compact(query) && compact(code.toLowerCase()).includes(compact(query)));
        const ready = versions.length > 1;
        return matches && (!readiness || ready === (readiness === 'ready'));
    });
    byId('report-empty').hidden = shown.length > 0;
    const countLabel = shown.length === reports.length ? `${reports.length}` : `${shown.length} of ${reports.length}`;
    byId('report-count').textContent = countLabel + (reports.length === 1 ? ' workspace' : ' workspaces');
    byId('report-grid').innerHTML = shown.map(report => {
        const count = report.versions.length;
        const ready = count > 1;
        const latest = count ? 'Latest: ' + month(report.versions[0].version) : 'Upload two instruction versions';
        return `<a class="report-card" href="${reportUrl(report.id)}">
            <div class="report-card-top"><h3>${escapeHtml(report.code)}</h3>
                <span class="report-readiness${ready ? ' is-ready' : ''}">${ready ? 'Ready to compare' : 'Needs instructions'}</span>
            </div>
            <p>${escapeHtml(report.title)}</p>
            <div class="report-card-footer"><div><strong>${count} ${count === 1 ? 'version' : 'versions'}</strong><small>${escapeHtml(latest)}</small></div>
                <b>${ready ? 'Open review' : 'Set up'} <span aria-hidden="true">→</span></b></div>
        </a>`;
    }).join('');
}

function openAddReport() {
    byId('add-status').textContent = '';
    updateReportChoice();
    byId('add-report-dialog').showModal();
}
function updateReportChoice() {
    const report = library.find(entry => entry.id === byId('report-choice').value);
    byId('report-choice-description').textContent = report?.title || '';
}

function renderWorkspace(preferred) {
    const {code, title, versions} = currentReport;
    document.title = 'Atlas · ' + code;
    byId('portal-active-report').textContent = code;
    byId('portal-active-report').hidden = false;
    byId('report-review').hidden = false;
    byId('report-heading').textContent = code;
    byId('report-description').textContent = title + '. Compare wording and open the cited PDF pages.';
    byId('upload-report-description').textContent = 'Upload the ' + code + ' Instructions PDF and use the effective month and year from its cover.';
    const before = byId('report-before'), after = byId('report-after');
    const options = versions.map(doc => {
        const duplicateMonth = versions.some(other => other.id !== doc.id && other.version.slice(0,7) === doc.version.slice(0,7));
        return `<option value="${escapeHtml(doc.id)}">${escapeHtml(month(doc.version) + (duplicateMonth ? ' · ' + doc.filename : ''))}</option>`;
    }).join('');
    before.innerHTML = after.innerHTML = '<option value="">Select a version</option>' + options;
    after.value = versions.find(doc => doc.id === preferred)?.id || versions[0]?.id || '';
    before.value = versions.find(doc => doc.id !== after.value)?.id || '';
    byId('comparison-note').textContent = versions.length < 2
        ? 'Add two instruction versions to start a comparison.'
        : 'Choose the earlier baseline and the revised instructions.';
    byId('report-library').innerHTML = versions.length ? versions.map(doc =>
        `<div class="report-library-row"><div><strong>${escapeHtml(month(doc.version))}</strong>
        <small>${escapeHtml(doc.filename)} · ${doc.pages} pages</small></div>
        <a class="button secondary small" href="${pdfUrl(doc)}" target="_blank" rel="noopener">Open PDF ↗</a></div>`
    ).join('') : '<p>No instructions indexed for this report.</p>';
    const sources = document.createElement('nav');
    sources.className = 'portal-source-links';
    sources.setAttribute('aria-label', 'Official report sources');
    for (const [label, url] of [
        ['Current instructions ↗', currentReport.current_url],
        ['Historical versions ↗', currentReport.historical_url],
    ]) {
        if (!url) continue;
        const link = document.createElement('a');
        link.href = url;
        link.target = '_blank';
        link.rel = 'noopener';
        link.textContent = label;
        sources.append(link);
    }
    byId('report-library').append(sources);
    resetComparison();
}

function resetComparison() {
    comparisonRequest += 1;
    result = null;
    byId('report-results').hidden = true;
    byId('review-status').textContent = '';
    const before = byId('report-before').value, after = byId('report-after').value;
    const graph = byId('portal-knowledge-graph');
    graph.hidden = !after;
    if (after) graph.href = reportUrl(reportId) + '/graph?' + new URLSearchParams({document:after});
    byId('compare-submit').disabled = !before || !after || before === after;
}

function renderChanges() {
    const query = byId('report-change-search').value.trim().toLowerCase();
    const rows = result.changes.filter(row => [row.key, row.status, row.added_excerpt, row.removed_excerpt]
        .some(value => String(value || '').toLowerCase().includes(query)));
    byId('report-changes').innerHTML = rows.map((row, index) =>
        `<button type="button" class="report-change" data-index="${index}" aria-pressed="false"><b>PDF pages ${escapeHtml(row.key)}</b><span>${escapeHtml(row.status)}</span></button>`
    ).join('');
    const buttons = [...byId('report-changes').querySelectorAll('button')];
    buttons.forEach((button, index) => {
        button.onclick = () => {
            buttons.forEach(item => item.setAttribute('aria-pressed', item === button));
            renderDiff(rows[index]);
        };
    });
    if (buttons.length) buttons[0].click();
    else byId('report-diff').textContent = result.changes.length ? 'No changes match this search.' : 'No wording differences detected.';
}

function renderDiff(row) {
    const side = (label, page, doc, runs) => `<section><h3>${label}</h3>${page ?
        `<a href="${pdfUrl(doc,page.page)}" target="_blank" rel="noopener">Open PDF page ${page.page} ↗</a>` :
        '<p>No corresponding page in this version.</p>'}<div class="report-diff-text">${runs.map(run =>
        run.changed ? `<mark>${escapeHtml(run.text)}</mark>` : escapeHtml(run.text)).join(' ')}</div></section>`;
    byId('report-diff').innerHTML = `<h2>PDF pages ${escapeHtml(row.key)}</h2><p>${escapeHtml(row.alignment)}</p>
        <div class="report-diff-pair">${side('Baseline',row.before,result.before,row.diff.before)}
        ${side('Revised',row.after,result.after,row.diff.after)}</div>`;
}

byId('open-add-report').onclick = openAddReport;
byId('workspace-search').oninput = () => renderReportCards();
byId('workspace-readiness').onchange = () => renderReportCards();
byId('report-choice').onchange = updateReportChoice;
document.querySelectorAll('[data-close]').forEach(button => {
    button.onclick = () => byId(button.dataset.close).close();
});
byId('add-report-form').onsubmit = async event => {
    event.preventDefault();
    const id = byId('report-choice').value;
    const button = byId('add-submit');
    button.disabled = true;
    try {
        await getJSON(reportApi + '/' + encodeURIComponent(id), {method:'POST'});
        location.assign(reportUrl(id));
    } catch (error) {
        byId('add-status').textContent = error.message;
        button.disabled = false;
    }
};
byId('open-upload').onclick = () => {
    byId('report-upload-status').textContent = '';
    byId('report-upload-dialog').showModal();
};
byId('report-upload-form').onsubmit = async event => {
    event.preventDefault();
    const form = event.currentTarget;
    const button = byId('report-upload-submit');
    button.disabled = true;
    byId('report-upload-status').textContent = 'Indexing instructions…';
    try {
        const indexed = await getJSON(reportApi + '/' + reportId + '/instructions', {method:'POST', body:new FormData(form)});
        await loadReports();
        renderWorkspace(indexed.id);
        byId('report-upload-dialog').close();
        form.reset();
        byId('review-status').textContent = month(indexed.version) + (indexed.duplicate ? ' was already indexed.' : ' instructions indexed.');
    } catch (error) {
        byId('report-upload-status').textContent = error.message;
    } finally {
        button.disabled = false;
    }
};
byId('report-before').onchange = byId('report-after').onchange = resetComparison;
byId('report-comparison').onsubmit = async event => {
    event.preventDefault();
    const button = byId('compare-submit');
    if (button.disabled) return;
    const request = ++comparisonRequest;
    const params = new URLSearchParams({before:byId('report-before').value, after:byId('report-after').value});
    button.disabled = true;
    byId('review-status').textContent = 'Comparing instruction pages…';
    try {
        const compared = await getJSON(reportApi + '/' + reportId + '/compare?' + params);
        if (comparisonRequest !== request) return;
        result = compared;
        byId('report-change-search').value = '';
        byId('report-results').hidden = false;
        byId('report-result-note').textContent = result.changes.length + ' page changes. ' + result.message;
        renderChanges();
        byId('review-status').textContent = '';
    } catch (error) {
        if (comparisonRequest === request) byId('review-status').textContent = error.message;
    } finally {
        if (comparisonRequest === request) button.disabled = false;
    }
};
byId('report-change-search').oninput = renderChanges;
byId('report-export').onclick = async event => {
    if (!result) return;
    const button = event.currentTarget;
    button.disabled = true;
    try {
        const response = await fetch('/api/export/page-comparison.xlsx', {
            method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(result),
        });
        if (!response.ok) throw new Error('Excel export did not complete. Try again.');
        const objectUrl = URL.createObjectURL(await response.blob());
        const link = document.createElement('a');
        link.href = objectUrl;
        link.download = currentReport.code.replace(' ', '-') + '-change-review.xlsx';
        link.click();
        setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
    } catch (error) {
        byId('review-status').textContent = error.message;
    } finally {
        button.disabled = false;
    }
};

loadReports().catch(error => { byId('portal-status').textContent = error.message; });
