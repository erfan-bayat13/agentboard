const $ = selector => document.querySelector(selector);
const escape = s => String(s).replace(/[&<>"']/g, c => ({
  '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'
})[c]);
const number = n => n == null ? 'Unknown' : n.toLocaleString();
const time = t => new Date(t).toLocaleTimeString();
let data, tab = 0, latest = 0, saving = false, review;
const badge = s => '<small>' + escape(s) + '</small>';
const empty = s => '<p class="empty">' + s + '</p>';

function diff(file, open = false) {
  if (!file) return empty('No matching change in this snapshot.');
  const lines = file.diff ? file.diff.split('\n').map((line, i) => {
    const color = i < 2 ? '' : ({'+':'plus','-':'minus','@':'hunk'}[line[0]] || '');
    return `<span class="${color}">${escape(line)}</span>`;
  }).join('') : file.note ? escape(file.note) : file.diff === null ? 'Preview unavailable · binary, link or snapshot limit' : 'No text difference · check file mode or final newline';
  return `<details ${open ? 'open' : ''}><summary>${escape(file.path)}
    ${file.added == null ? '' : `<b>+${file.added}</b> <em>−${file.removed}</em>`}
    </summary><pre>${lines}</pre></details>`;
}

function itemCard(item, index) {
  const label = item.agent ? item.agent + ', ' + item.type :
    item.source === 'coverage' ? 'Reporting gap' : 'Measured from Git';
  return `<article>
    <small>${escape(label)}</small>
    <h3>${escape(item.summary)}</h3>
    ${item.file ? diff(data.files.find(f => f.path === item.file), index === 0) : ''}
    <p>${review.standing(item.review)}</p>${review.past(item, data.run)}
    ${item.id.startsWith('scope/') ? '<p class="quiet">One answer covers the same change in every run that lists it.</p>' : ''}
    <form data-index="${index}">
      <select aria-label="Review status">${data.states.map(s => `<option ${s === (item.review.freshness === 'stale' ? 'pending' : item.review.state) ? 'selected' : ''}>${s}</option>`).join('')}</select>
      <input aria-label="Review note" maxlength="1600" placeholder="Add a review note…" value="${escape(item.review.note || '')}">
      <button>Save review</button>
    </form></article>`;
}

function renderList() {
  const pending = data.items.filter(i => i.review.state === 'pending' || i.review.freshness !== 'current').length;
  $('main nav').innerHTML = [`Review (${pending} pending)`, `Files (${data.files.length})`, `Timeline (${data.events.length})`]
    .map((label,i) => `<button aria-pressed="${tab === i}" data-tab="${i}">${label}</button>`).join('');
  let content;
  if (tab === 0) content = (data.finished && data.items.length ? '<p class="quiet">This run is finished, so a review here covers its files as they were at the end. The Board compares with the files as they are now.</p>' : '') + (data.items.map(itemCard).join('') || empty('No review items. Check Files for observed changes.'));
  if (tab === 1) content = data.files.map(f => `<article>${[f.status,...f.tags].map(badge).join('')}
    ${f.functions?.length ? '<p>Changed functions: ' + escape(f.functions.map(name => (f.kernels?.includes(name) ? 'kernel ' : '') + name).join(', ')) + '</p>' : ''}
    ${diff(f)}</article>`).join('') || empty(data.unavailable ? 'Changes unknown.' : 'No changes since the run started.');
  if (tab === 2) content = data.events.map(e => {
    const target = e.item && data.items.find(i => i.id === e.item);
    return `<article><div class="row">${badge(e.agent || e.source)} ${escape(e.type)} <time>${time(e.time)}</time></div>
      <h3>${escape(e.state || '')} ${escape(e.summary || '')} ${e.tokens == null ? '' : number(e.tokens)+' tokens'}</h3>
      ${e.item ? escape(target?.summary || e.item) : ''}${e.file ? diff(data.files.find(f => f.path === e.file)) : ''}</article>`;
  }).join('') || empty('No events reported.');
  $('#list').innerHTML = content;
}

function render() {
  const run = data.runs.find(r => r.id === data.run);
  $('#project').textContent = data.project + (data.demo ? ' (demo)' : '');
  $('#runs').innerHTML = data.runs.map(r => `<option value="${r.id}" ${r === run ? 'selected' : ''}>${escape(r.task)}</option>`).join('');
  const seconds = Math.floor(((data.finished ? Date.parse(data.finished) : Date.now()) - Date.parse(run.started))/1000);
  $('#intro').innerHTML = `<div class="row">${badge(data.finished ? 'Finished' : 'In progress')} Run ${run.id}, started ${new Date(run.started).toLocaleString([], {dateStyle: 'medium', timeStyle: 'short'})}, ${seconds < 3600 ? '' : Math.floor(seconds/3600) + ' h '}${Math.floor(seconds/60)%60} min</div>
    <h1>${escape(run.task)}</h1>Scope &nbsp; ${data.scope.map(badge).join('') || 'Unspecified'}`;
  const usage = data.events.filter(e => e.type === 'usage');
  const used = data.events.filter(e => e.type === 'skill').map(e => e.skill || e.summary);
  const skills = [...new Set([...data.skills,...used])];
  const tests = data.events.filter(e => e.type === 'test');
  $('aside').innerHTML = `<article class="dark"><div class="row">Reported tokens</div>
    <h2>${number(data.tokens)}</h2>
    ${usage.map(e => `<div class="row">${escape([e.summary || e.phase, e.agent].filter(Boolean).join(', '))}<strong>${number(e.tokens)}</strong></div>
    <progress max="${data.tokens || 1}" value="${e.tokens}"></progress>`).join('')}
    <footer>Only reported usage is counted.</footer></article>
    <article><h4>Skills</h4>${skills.map(s => `<p class="row">${escape(s)}<span class="status ${used.includes(s) ? '' : 'amber'}">${used.includes(s) ? 'Reported' : 'Unconfirmed'}</span></p>`).join('') || 'Unknown'}
    <hr><h4>Tests</h4>${tests.map(e => `<p>${escape(e.summary)} <small>${e.source === 'observed' ? 'measured' : 'reported'}${e.agent ? ', ' + escape(e.agent) : ''}</small></p>`).join('') || 'Unknown'}</article>
    <article><h4>${data.files.length} changed ${data.files.length === 1 ? 'file' : 'files'}</h4>
    ${data.files.slice(0,6).map(f => `<p class="row">${escape(f.path)}<span>${f.status}</span></p>`).join('')}
    <footer>Compared with the start snapshot. Changes may come from any contributor.${data.left_out ? ` ${number(data.left_out)} ${data.left_out === 1 ? 'file is' : 'files are'} left out by .agentboardignore and not compared.` : ''}${data.text_removed ? ` Source text removed on ${escape(data.text_removed.slice(0, 10))}.` : ''}</footer></article>`;
  renderList();
}

// The field and choice of every form the user changed, and of `kept`, the one being saved.
function typed(saved, kept) {
  return [...document.querySelectorAll('#list form')].map(form => {
    const select = form.querySelector('select'), input = form.querySelector('input');
    const moved = input.value !== input.defaultValue || !select.selectedOptions[0].defaultSelected;
    return {item: data.items[form.dataset.index], state: select.value, note: input.value, moved};
  }).filter(entry => entry.item.id !== saved && (entry.moved || entry.item.id === kept));
}

// An outside change that changed again is a new item, so look for the same file.
const successor = item => data.items.findIndex(other => other.id === item.id) + 1
  || item.id.startsWith('scope/') && data.items.findIndex(other => other.id.startsWith('scope/') && other.file === item.file) + 1;

async function load(run = '', saved, kept) {
  const turn = ++latest;
  try {
    review ??= await import('/review/review.js');
    const response = await fetch('/data?' + run);
    const next = await response.json();
    if (turn !== latest) return;
    if (next.error) throw Error(next.error);
    // Keep unsaved text, for example when a restarted server refused it.
    const drafts = data?.run === next.run ? typed(saved, kept) : [];
    data = next;
    data.items.sort((a,b) => Number(b.type === "assessment") - Number(a.type === "assessment"));
    render();
    for (const {item, state, note} of drafts) {
      const form = $(`#list form[data-index="${successor(item) - 1}"]`);
      if (form) { form.querySelector('select').value = state; form.querySelector('input').value = note; }
    }
    $('#error').textContent = data.unavailable || '';
  } catch (e) { if (turn === latest) $('#error').textContent = e.message; }
}
$('nav').onclick = e => {
  if (e.target.dataset.tab != null) { tab = Number(e.target.dataset.tab); renderList(); }
};
$('#list').onsubmit = async e => {
  e.preventDefault();
  if (saving) return;
  saving = true;
  const form = e.target, item = data.items[form.dataset.index];
  const state = form.querySelector('select').value, note = form.querySelector('input').value;
  try {
    const response = await fetch('/review', {method:'POST', headers:{'X-Board':data.csrf,'Content-Type':'application/json'},
      body:JSON.stringify({run:data.run, item:item.id, version:item.version, seen:item.answers[0]?.id ?? null, state, note})});
    if (response.ok) return await load(data.run, item.id);
    const reason = (await response.json().catch(() => null))?.error || `The server answered with error ${response.status}.`;
    if (response.status !== 409 && response.status !== 403) throw Error(reason);
    await load(data.run, null, item.id);
    refused(item, note, response.status === 409 ? reason : 'The server refused the change, as it does after a restart.');
  } catch (err) { $('#error').textContent = 'Not saved. ' + err.message; }
  finally { saving = false; }
};

// Say why beside the form, with the current evidence open. Saving again is up to the user.
function refused(item, note, reason) {
  const form = $(`#list form[data-index="${successor(item) - 1}"]`);
  if (!form) {
    $('#error').textContent = `Not saved. ${reason} This item is not listed in this run any more.${note ? ` This was your note: “${note}”` : ''}`;
    return $('#error').scrollIntoView({block: 'center'});
  }
  const message = Object.assign(document.createElement('p'), {className: 'notice', role: 'alert',
    textContent: `Not saved. ${reason} Your choice and note are kept below. Check what is shown now, then save again if you still agree.`});
  form.before(message);
  form.closest('article').querySelector('details:has(pre)')?.setAttribute('open', '');
  form.querySelector('input').focus();
}
$('#runs').onchange = e => load(e.target.value);
$('#refresh').onclick = () => load(data?.run);
load(location.search.slice(1));
