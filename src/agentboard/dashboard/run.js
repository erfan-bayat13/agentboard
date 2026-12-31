const $ = selector => document.querySelector(selector);
const escape = s => String(s).replace(/[&<>"']/g, c => ({
  '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'
})[c]);
const number = n => n == null ? 'Unknown' : n.toLocaleString();
const time = t => new Date(t).toLocaleTimeString();
let data, tab = 0, latest = 0;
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
  const {review} = item;
  const label = item.agent ? item.agent + ', ' + item.type :
    item.source === 'coverage' ? 'Reporting gap' : 'Measured from Git';
  return `<article>
    <div class="row"><small>${escape(label)}</small><span class="status ${review.state === 'pending' ? 'amber' : ''}">${escape(review.state)}</span></div>
    <h3>${escape(item.summary)}</h3>
    ${item.file ? diff(data.files.find(f => f.path === item.file), index === 0) : ''}
    <form data-index="${index}">
      <select aria-label="Review status">${data.states.map(s => `<option ${s === review.state ? 'selected' : ''}>${s}</option>`).join('')}</select>
      <input aria-label="Review note" maxlength="1600" placeholder="Add a review note…" value="${escape(review.summary || '')}">
      <button>Save review</button>
    </form></article>`;
}

function renderList() {
  const pending = data.items.filter(i => i.review.state === 'pending').length;
  $('main nav').innerHTML = [`Review (${pending} pending)`, `Files (${data.files.length})`, `Timeline (${data.events.length})`]
    .map((label,i) => `<button aria-pressed="${tab === i}" data-tab="${i}">${label}</button>`).join('');
  let content;
  if (tab === 0) content = data.items.map(itemCard).join('') || empty('No review items. Check Files for observed changes.');
  if (tab === 1) content = data.files.map(f => `<article>${[f.status,...f.tags].map(badge).join('')}
    ${f.functions?.length ? '<p>Changed functions: ' + escape(f.functions.join(', ')) + '</p>' : ''}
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

async function load(run = '', saved) {
  const turn = ++latest;
  try {
    const response = await fetch('/data?' + run);
    const next = await response.json();
    if (turn !== latest) return;
    if (next.error) throw Error(next.error);
    // Keep unsaved text, for example when a restarted server refused it.
    const typed = data?.run === next.run ? [...document.querySelectorAll('#list form')].map(form => [data.items[form.dataset.index]?.id,
      form.querySelector('select').value, form.querySelector('input')]).filter(([id,, input]) => id !== saved && input.value !== input.defaultValue) : [];
    data = next;
    data.items.sort((a,b) => Number(b.type === "assessment") - Number(a.type === "assessment"));
    render();
    for (const [id, state, input] of typed) {
      const form = $(`#list form[data-index="${data.items.findIndex(item => item.id === id)}"]`);
      if (form) { form.querySelector('select').value = state; form.querySelector('input').value = input.value; }
    }
    $('#error').textContent = data.unavailable || '';
  } catch (e) { if (turn === latest) $('#error').textContent = e.message; }
}
$('nav').onclick = e => {
  if (e.target.dataset.tab != null) { tab = Number(e.target.dataset.tab); renderList(); }
};
$('#list').onsubmit = async e => {
  e.preventDefault();
  const form = e.target;
  const item = data.items[form.dataset.index].id;
  try {
    const response = await fetch('/review', {method:'POST', headers:{'X-Board':data.csrf,'Content-Type':'application/json'},
      body:JSON.stringify({run:data.run, item, state:form.querySelector('select').value, note:form.querySelector('input').value})});
    if (!response.ok) throw Error('Could not save. Refresh and check whether the evidence changed.');
    await load(data.run, item);
  } catch (err) { $('#error').textContent = err.message; }
};
$('#runs').onchange = e => load(e.target.value);
$('#refresh').onclick = () => load(data?.run);
load(location.search.slice(1));
