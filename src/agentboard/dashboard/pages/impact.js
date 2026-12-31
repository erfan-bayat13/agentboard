// What one task touched, step by step, and which other files may be affected.
import {basis, compiled, escape, named} from '/shared.js';
import {place} from '/overview/overview.js';
import {count} from '/pages/charts.js';
import {here} from '/pages/watch.js';

const SHOWN = 6;
let chosen, last = {}, turn = 0; // the task the user picked, and what was drawn last

const sum = names => names.length < 3 ? names.join(' and ') : `${names.slice(0, -1).join(', ')} and ${names.at(-1)}`;
const open = (ref, label) => `<button class="link" data-open="${escape(ref)}">${escape(label)}</button>`;
const tasks = project => project.proof.map(({run}) => ({run, name: run ? project.runs.find(entry => entry.id === run)?.task ?? run : 'Work since your last commit'}));

function pick(project) {
  const all = tasks(project), changed = project.proof.find(entry => entry.steps.some(step => step.key === 'changed' && step.state !== 'missing'));
  return all.find(entry => entry.run === chosen) ?? all.find(entry => entry.run === (changed ?? project.proof[0])?.run);
}

export function section(project) {
  const all = tasks(project), now = pick(project);
  if (!now) return '';
  return `<section class="touches"><h3>What this change touches</h3>
    ${all.length > 1 ? `<label>Task <select name="impact">${all.map(({run, name}) => `<option value="${escape(run)}" ${run === now.run ? 'selected' : ''}>${escape(name)}</option>`).join('')}</select></label>` : ''}
    <div data-impact>${last.run === now.run && last.html || '<p class="fine">Reading the files…</p>'}</div></section>`;
}

export async function load(root, project, actions) {
  const now = pick(project), mine = ++turn;
  if (!now) return;
  let html;
  try { html = map(await actions.impact(now.run), project); }
  catch (error) { html = `<p class="fine">Could not read what this change touches. ${escape(error?.message)}</p>`; }
  const box = root.querySelector('[data-impact]');
  if (mine !== turn || !box) return;
  last = {run: now.run, html};
  box.innerHTML = html;
}

export function change(event, root, project, actions) {
  if (event.target.name !== 'impact') return;
  chosen = event.target.value || null;
  root.querySelector('[data-impact]').innerHTML = '<p class="fine">Reading the files…</p>';
  load(root, project, actions);
}

// A changed file is opened in the list of changes on this page.
export function click(event, root) {
  const goal = event.target.closest('[data-change]')?.dataset.change;
  if (goal == null) return false;
  const box = [...root.querySelectorAll('details[data-file]')].find(entry => entry.dataset.file === goal);
  if (box) {
    box.open = true;
    box.scrollIntoView({block: 'start'});
    box.querySelector('summary').focus({preventScroll: true});
  }
  return true;
}

// Exported for the tests.
export function map(found, project) {
  const {files, tests, decisions, watched, affected, unknown, thread, workstreams, worktree, run} = found;
  if (!found.compared) return '<p class="fine">The worktree of this run was removed, so what it changed is unknown.</p>';
  const row = (key, name, how, entries, none) => `<dt>${name}${how && entries.length ? ` <small>${how}</small>` : ''}</dt><dd>${entries.length ? list(key, entries) : `<p class="fine">${none}</p>`}</dd>`;
  const known = (kind, id) => project[kind].find(entry => entry.id === id);
  const link = (kind, one, id) => known(kind, id) ? open(`${one}:${id}`, known(kind, id).title || id) : escape(id);
  const parts = [...workstreams.map(id => 'Workstream ' + link('workstreams', 'workstream', id)), ...thread ? ['Thread ' + link('threads', 'thread', thread)] : []];
  return `<dl>
    ${row('part', 'Part of', basis(found.basis), parts, 'No thread was reported for this work.')}
    ${row('task', 'Task', '', [run ? open('run:' + run, found.task) : 'Work since your last commit, without a run'], '')}
    ${row('files', 'Changed files', 'observed', files.map(file => changed(file, worktree)), 'No file changed.')}
    ${row('tests', 'Tests', '', tests.map(tested), 'No test result belongs to this task.')}
    ${row('decisions', 'Decisions', '', decisions.map(decided), 'No decision was reported for this work.')}
    ${row('watched', 'Code you watch', '', watched.map(entry => seen(entry)), 'None of it is in these files.')}
    ${files.length ? row('affected', 'May be affected', 'inferred', affected.map(entry => reached(entry, worktree === here(project))), 'No other file was found that imports, includes or mentions what changed.') : ''}
  </dl>${files.length ? limits(unknown) : ''}`;
}

function list(key, entries) {
  const items = part => `<ul>${part.map(html => `<li>${html}</li>`).join('')}</ul>`;
  return items(entries.slice(0, SHOWN)) + (entries.length > SHOWN ? `<details data-more="impact-${key}"><summary>Show all ${entries.length}</summary>${items(entries.slice(SHOWN))}</details>` : '');
}

function changed({path, status, functions, kernels}, worktree) {
  const names = (functions ?? []).map(name => named(name, kernels)), code = compiled(path) || /\.pyi?$/.test(path);
  const what = names.length ? sum(names.length > 4 ? [...names.slice(0, 4), `${names.length - 4} more`] : names) + (compiled(path) ? ', found without a compiler' : '')
    : !code ? '' : functions ? 'No function changed' : 'Which functions changed is unknown';
  return `<button class="link" data-change="${escape(`${worktree}\n${path}`)}">${escape(path)}</button>${status === 'modified' ? '' : ` ${escape(status)}`}${what ? `<small>${escape(what)}</small>` : ''}`;
}

function tested({outcome, summary, basis: how, current, missed, files}) {
  const notes = how !== 'observed' ? ['Claimed by the agent, not measured', files.length ? `Names ${sum(files)}` : ''] : [
    'Measured', current === false ? 'The files changed since' : '',
    missed == null ? 'Which changed lines it reached is unknown' : missed.length ? `Did not reach ${sum(missed.map(({path, lines}) => `${count(lines, 'changed line')} in ${path}`))}` : 'Its coverage report names no changed line that it missed'];
  return `<a href="/#tests">${escape(outcome ? `Tests ${outcome}` : 'Outcome not reported')}</a>${summary && summary !== `Tests ${outcome}` ? `: ${escape(summary)}` : ''}<small>${escape(notes.filter(Boolean).join('. '))}</small>`;
}

const decided = ({item, summary, files, basis: how}) => `${open('item:' + item, summary || 'Without a summary')}<small>${how === 'reported' ? 'Reported by the agent' : 'Source unknown'}. ${escape(files.length ? `Names ${sum(files)}` : 'Names none of the changed files')}</small>`;

function seen(entry) {
  const text = entry.changed == null ? 'Whether this task changed it is unknown' : entry.changed ? 'Changed by this task' : 'Not changed by this task';
  return `${open('target:' + entry.target, place(entry))}<small>${text}${entry.basis === 'inferred' ? ', found without a compiler' : ''}</small>`;
}

function reached({path, changed, links}, mine) {
  const reasons = links.map(({how, of, names, places}) => {
    const file = of.split('/').at(-1), mentions = names.length ? sum(names.length > 4 ? [...names.slice(0, 4), `${names.length - 4} more`] : names) : '';
    if (how === 'mentions') return `mentions ${mentions} from ${file}`;
    return `${how} ${file}${mentions ? ` and mentions ${mentions}` : ''}${places > 1 ? `, or another of ${places} files that fit` : ''}`;
  }).join('. ');
  return `${mine ? `<button class="link" data-watch-path="${escape(path)}">${escape(path)}</button>` : escape(path)}<small>${escape(reasons[0].toUpperCase() + reasons.slice(1))}${changed ? '. Also changed by this task' : ''}</small>`;
}

function limits({unread, shared, other}) {
  return `<p class="fine">“May be affected” is read from import and include statements and from names. A file listed there can be unaffected, and one that is not listed can still be affected.
    ${unread ? `${count(unread, 'file')} could not be read.` : ''}
    ${shared.length ? `${escape(sum(shared.slice(0, 5)))}${shared.length > 5 ? ` and ${shared.length - 5} more names` : ''} ${shared.length > 1 ? 'are each' : 'is'} defined in several files, so mentions are not listed.` : ''}
    ${other ? `What uses the ${count(other, 'changed file')} in other languages or formats is unknown.` : ''}</p>`;
}
