// Code you watch: the selections, their state, and choosing a function or lines.
import {compiled, escape} from '/shared.js';
import {place} from '/overview/overview.js';

let context, project, actions; // the page drawn last
let picker = {}; // path, source, replaces and problem while choosing code
let stopped = null, said = ''; // the selection stopped last, and what just happened

export const here = project => project.tests.suite.worktree; // the worktree this page serves
const range = ({start, end}) => start === end ? `line ${start}` : `lines ${start}–${end}`;

// What is known about one selection, and whether it should be chosen again. Exported for the tests.
export function standing(entry) {
  const {review: {state, freshness}, status, selector, version, needs_you: open} = entry, lines = selector.kind === 'lines';
  const since = freshness === 'none' || state === 'pending' ? 'since you selected it' : 'since your review';
  const asked = freshness === 'current' && state === 'revision requested' ? ' You asked for a change.' : '';
  if (entry.places && !lines) return {tone: 'wait', again: true, text: `Ambiguous. The file now has ${entry.places} functions that fit this name, so none of them is followed.`};
  if (entry.places) return {tone: 'wait', again: true, text: `Ambiguous. The text you selected is now in ${entry.places} places, so none of them is followed.`};
  if (status === 'missing') return {tone: 'wait', again: true, text: version === 'missing' ? 'Gone. The file no longer exists.' : `Gone. ${lines ? 'The file is now shorter than these lines.' : 'The file no longer has this function.'}`};
  if (status === 'unavailable') return {tone: 'wait', again: false, text: 'Unknown. The code cannot be read, or the structure of the file is unclear.'};
  if (freshness === 'unknown') return {tone: 'wait', again: false, text: 'Unknown whether it changed since your review.'};
  if (status === 'moved') return {tone: 'none', again: true, text: `Moved to ${range(entry)}. The text is the same.${asked}`};
  if (open) return {tone: 'wait', again: lines, text: `Changed ${since}.${lines ? ' Select it again if these lines now show other code.' : ''}`};
  return {tone: 'fine', again: false, text: `Unchanged ${since}.${asked}`};
}

function row(entry) {
  const {tone, text, again} = standing(entry), mine = entry.worktree === here(project), name = escape(place(entry));
  return `<li><div><b>${name}</b><p class="${tone}">${escape(text)}</p>${mine ? '' : `<small>In worktree ${escape(entry.worktree)}</small>`}</div>
    <div class="act"><button data-open="${escape('target:' + entry.id)}" aria-label="Open ${name}">Open</button>${
      again && mine ? `<button data-again="${escape(entry.id)}" aria-label="Select ${name} again">Select again</button>` : ''}<button class="quietly" data-stop="${escape(entry.id)}" aria-label="Stop watching ${name}">Stop watching</button></div></li>`;
}

function chooser() {
  const {path = '', source, replaces, problem} = picker, old = replaces && project.targets.find(entry => entry.id === replaces);
  const functions = source?.functions, python = /\.pyi?$/.test(path), scanned = compiled(path), kernels = functions?.some(entry => entry.kind === 'kernel');
  return `${old ? `<p>Choose the code that should replace ${escape(place(old))}.</p>` : ''}
    <form data-watch="file"><label class="grow">File <input name="path" list="watch-files" value="${escape(path)}" autocomplete="off" required></label><datalist id="watch-files"></datalist><button>Show code</button></form>
    <p class="warn" role="alert" data-problem>${escape(problem)}</p>
    ${source ? `<h4 tabindex="-1">${escape(source.path)}</h4>
    ${functions?.length ? `<form data-watch="function"><label class="grow">${kernels ? 'Function or kernel' : 'Function'} <select name="name" required><option value="">Choose a ${kernels ? 'function or kernel' : 'function'}</option>${functions.map(({name, start, end, kind}) =>
      `<option value="${escape(name)}">${kind === 'kernel' ? 'Kernel ' : ''}${escape(name)}, ${range({start, end})}</option>`).join('')}</select></label><button>Watch ${kernels ? 'this code' : 'function'}</button></form>`
      : python ? `<p class="fine">${functions ? 'This file has no functions.' : 'This file does not parse as Python.'} You can still watch lines.</p>`
      : scanned ? `<p class="fine">${functions ? 'No function bodies were found in this file.' : 'Could not read this file’s structure, so no functions are offered.'} You can still watch lines.</p>` : ''}
    ${scanned && functions?.length ? '<p class="fine">Names and line ranges were read without a compiler, so they are approximate. They say nothing about performance.</p>' : ''}
    ${source.repeated?.length ? `<p class="fine">Left out, because each is defined more than once here: ${escape(source.repeated.join(', '))}. You can still watch their lines.</p>` : ''}
    ${source.lines.length ? `<form data-watch="lines"><label>First line <input type="number" name="start" min="1" max="${source.lines.length}" required></label><label>Last line <input type="number" name="end" min="1" max="${source.lines.length}" required></label><button>Watch lines</button></form>
    <p class="fine">You can also click the first and the last line.</p>
    <pre tabindex="0" role="region" aria-label="Code in ${escape(source.path)}">${source.lines.map((line, index) => `<span data-line="${index + 1}">${escape(line)}</span>`).join('')}</pre>` : '<p class="fine">This file is empty.</p>'}
    <p><button data-cancel>Cancel</button></p>` : ''}`;
}

function inner(open) {
  const {targets} = project;
  return `<h3>Code you watch</h3>
    ${targets.length ? `<ul class="findings">${targets.map(row).join('')}</ul>` : '<p class="fine">Nothing yet. Choose a function or lines that matter to you. Every later change to them then appears under “Needs you” on the Board.</p>'}
    <p data-said role="status" tabindex="-1">${escape(said)}${stopped ? ` <button class="link" data-undo>Undo</button>` : ''}</p>
    <details data-more="watch" ${open ? 'open' : ''}><summary>Watch more code</summary><div data-chooser>${chooser()}</div></details>`;
}

export function section(root, next, does) {
  [context, project, actions] = [root, next, does];
  queueMicrotask(highlight); // after the page has put typed values back
  return `<section class="watch">${inner(!!picker.path)}</section>`;
}

const find = selector => context.querySelector('.watch ' + selector);

function paint(focus) {
  const box = context.querySelector('.watch');
  if (!box) return;
  box.innerHTML = inner(!!picker.path || find('details').open);
  if (focus) find(focus)?.focus();
}

// Mark the lines that are about to be watched.
function highlight(scroll) {
  const form = picker.source && find('form[data-watch="lines"]');
  if (!form) return;
  const name = find('select')?.value, part = picker.source.functions?.find(entry => entry.name === name);
  const from = Number(form.elements.start.value), to = Number(form.elements.end.value) || from;
  const {start, end} = part ?? {start: from, end: to};
  for (const line of context.querySelectorAll('.watch [data-line]')) line.classList.toggle('hunk', !!start && line.dataset.line >= start && line.dataset.line <= end);
  const pre = find('pre'), first = scroll && start && find(`[data-line="${start}"]`);
  if (first) pre.scrollTop = first.offsetTop - pre.offsetTop - 40;
}

// Show a file to choose from. `replaces` is the selection this will take the place of.
export async function choose(path, replaces = null, problem = '') {
  const asked = picker = {path, replaces, problem};
  said = '';
  stopped = null;
  try { asked.source = await actions.file(path); }
  catch (error) { asked.problem = [problem, `Could not show this file. ${error.message}`].filter(Boolean).join(' '); }
  if (picker === asked) paint(asked.source ? 'h4' : '[name=path]');
  find('details')?.scrollIntoView({block: 'nearest'});
}

async function digest(text) {
  const bytes = new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text)));
  return [...bytes].map(byte => byte.toString(16).padStart(2, '0')).join('');
}

function trouble(text) {
  picker.problem = text;
  const place = find('[data-problem]');
  if (place) place.textContent = text;
}

async function add(selector) {
  const {path, replaces} = picker, same = ['kind', 'name', 'start', 'end'];
  if (project.targets.some(entry => entry.path === path && entry.worktree === here(project) && entry.id !== replaces && entry.status === 'ok' && same.every(key => entry.selector[key] === selector[key])))
    return trouble('You already watch this code.');
  const target = 'watch-' + [...crypto.getRandomValues(new Uint8Array(8))].map(byte => byte.toString(16).padStart(2, '0')).join('');
  try { await actions.watch({target, path, selector, ...replaces ? {replaces} : {}}, 'Now watching this code.'); }
  catch (error) {
    if (error.conflict) return choose(path, replaces, 'Not saved. This code changed after it was shown. Here is the current version, so please choose again.');
    return trouble('Not saved. ' + error.message);
  }
  picker = {};
  said = `Now watching ${place({path, selector})}.`;
  paint('[data-said]');
}

// Events. Each returns true if it was meant for this section.

export function submit(event) {
  const kind = event.target.dataset.watch, {elements} = event.target;
  if (!kind) return false;
  event.preventDefault();
  if (kind === 'file') choose(elements.path.value.trim(), picker.replaces);
  if (kind === 'function') {
    const {name, hash} = picker.source.functions.find(entry => entry.name === elements.name.value);
    add({kind, name, hash});
  }
  if (kind === 'lines') {
    const start = Number(elements.start.value), end = Number(elements.end.value);
    if (end < start) trouble('The last line must not come before the first line.');
    else digest(picker.source.lines.slice(start - 1, end).join('\n')).then(hash => add({kind, start, end, hash}));
  }
  return true;
}

export function input(event) {
  const form = event.target.closest('form[data-watch]');
  if (!form || form.dataset.watch === 'file') return;
  // Only one choice counts at a time.
  if (form.dataset.watch === 'lines' && find('select')) find('select').value = '';
  if (form.dataset.watch === 'function') for (const name of ['start', 'end']) find(`[name=${name}]`).value = '';
  highlight(form.dataset.watch === 'function');
}

export function click(event) {
  const control = event.target.closest('[data-stop], [data-undo], [data-again], [data-cancel], [data-watch-path], .watch [data-line]');
  if (!control) return false;
  const {stop, again, line, watchPath, undo, cancel} = control.dataset;
  if (watchPath) choose(watchPath);
  if (again) choose(project.targets.find(entry => entry.id === again).path, again);
  if (cancel != null) { picker = {}; paint('summary'); find('details').open = false; }
  if (stop) {
    const entry = project.targets.find(entry => entry.id === stop);
    actions.watch({target: stop, active: false}, 'Stopped watching.').then(() => {
      if (picker.replaces === stop) picker = {};
      [stopped, said] = [stop, `Stopped watching ${place(entry)}.`];
      paint('[data-undo]');
    }).catch(() => {});
  }
  if (undo != null) actions.watch({target: stopped}, 'Watching it again.').then(() => {
    [stopped, said] = [null, 'Watching it again, as before.'];
    paint('[data-said]');
  }).catch(() => {});
  if (line && getSelection().isCollapsed) {
    const {start, end} = find('form[data-watch="lines"]').elements, picked = Number(line);
    if (start.value && !end.value) [start.value, end.value] = [start.value, picked].map(Number).sort((a, b) => a - b);
    else [start.value, end.value] = [picked, ''];
    if (find('select')) find('select').value = '';
    highlight();
  }
  return true;
}

// The names are only needed once the user starts to choose.
export async function toggle(event) {
  if (event.target.dataset?.more !== 'watch' || !event.target.open) return;
  try {
    const {paths} = await actions.files(), names = find('datalist');
    if (names) names.innerHTML = paths.map(path => `<option value="${escape(path)}"></option>`).join('');
  } catch { /* A path can still be typed. */ }
}
