// The overview: one sentence, the board over time, then the decisions that wait for the user.
import {against, basis, citation, escape, named, seen, text, when} from '/shared.js';
import {connect, duration, timeline} from '/overview/timeline.js';

const words = value => value ? String(value).replaceAll('_', ' ') : 'unknown';
const count = (n, one, many = one + 's') => `${n.toLocaleString()} ${n === 1 ? one : many}`;
const list = names => names.length < 3 ? names.join(' and ') : `${names.slice(0, -1).join(', ')} and ${names.at(-1)}`;
const split = ref => { const cut = ref.indexOf(':'); return [ref.slice(0, cut), ref.slice(cut + 1)]; };
const titled = (entries, id) => { const entry = entries.find(entry => entry.id === id); return entry?.title || id; };

export function place({path, selector: {kind, name, start, end}}) {
  return kind === 'function' ? `${named(name)} in ${path}` : kind === 'lines' ? `lines ${start}–${end} of ${path}` : path;
}

// What waits for the user. A report and the critical code it is about share one entry.
export function decisions(project) {
  const {items, targets, threads, requirements, events} = project, open = items.filter(item => item.needs_you);
  const covered = new Set(open.filter(item => item.kind === 'assessment').flatMap(item => item.about));
  const code = new Map();
  for (const entry of targets) if (entry.needs_you) code.set(entry.id, [...code.get(entry.id) ?? [], entry]);
  const result = open.filter(item => item.kind === 'assessment' || !covered.has('event:' + item.id)).map(item => {
    const mine = [...code].filter(([, entries]) => entries.every(entry => item.files.some(file => file.path === entry.path && file.worktree === entry.worktree)));
    if (item.kind === 'assessment') mine.forEach(([id]) => code.delete(id));
    return {kind: item.kind, item, targets: item.kind === 'assessment' ? mine.flatMap(([, entries]) => entries) : [],
      ref: item.kind === 'question' && item.thread ? 'thread:' + item.thread : 'item:' + item.id, at: events[item.id]?.at, agent: events[item.id]?.agent, thread: item.thread};
  });
  for (const [id, entries] of code) result.push({kind: 'code', targets: entries, ref: 'target:' + id});
  const asked = new Set(items.filter(item => item.kind === 'question').map(item => item.thread));
  for (const thread of threads) if (thread.waiting_on === 'you' && thread.state !== 'done' && !asked.has(thread.id))
    result.push({kind: 'waiting', ref: 'thread:' + thread.id, thread: thread.id, at: thread.last_update?.at, agent: thread.last_update?.agent});
  for (const {id, accepted, proposals} of requirements) for (const proposal of proposals)
    result.push({kind: 'proposal', ref: 'requirement:' + id, id, accepted, proposal, at: proposal.at, agent: proposal.agent});
  for (const entry of result) entry.chain = ['question', 'waiting'].includes(entry.kind) ? heldUp(entry.thread, project) : [];
  const order = entry => entry.chain.length ? 0 : entry.item?.verdict === 'conflict' ? 1 : entry.kind === 'scope' ? 3 : 2;
  return result.sort((a, b) => order(a) - order(b)).map((entry, index) => ({targets: [], ...entry, number: index + 1}));
}

// The milestones that wait for this thread, as far as shared workstreams tell.
function heldUp(id, project) {
  const streams = project.threads.find(thread => thread.id === id)?.workstreams ?? [];
  return project.milestones.filter(entry => entry.state === 'blocked').flatMap(entry => entry.blocked_by.map(({ref}) => {
    const cause = ref.startsWith('milestone:') && project.milestones.find(other => 'milestone:' + other.id === ref);
    return ref === 'thread:' + id || (cause && streams.includes(cause.workstream)) ? {cause, blocked: entry} : null;
  })).filter(Boolean);
}

// Decisions

const verdicts = {conflict: 'Conflicts with', unclear: 'May not match', consistent: 'Matches'};
const kinds = {question: 'An agent is waiting for your answer', waiting: 'An agent is waiting for you', scope: 'Changed outside the agreed scope', code: 'Your critical code changed', proposal: 'A requirement is waiting for your approval', decision: 'An agent decision changed after your review'};
const gone = {missing: 'is no longer there', unavailable: 'cannot be read'};

function answered({state, freshness}) {
  return freshness === 'stale' ? `Changed since you marked it “${escape(state)}”.` : freshness === 'unknown' ? `Unknown whether it changed since you marked it “${escape(state)}”.` : '';
}

function lines(diff, limit = 9) {
  const rows = diff.split('\n').slice(2).filter(line => line && line[0] !== '@' && line[0] !== '\\');
  const first = rows.findIndex(line => line[0] !== ' '), from = Math.max(0, Math.min(first - 2, rows.length - limit));
  const kept = rows.slice(from, from + limit);
  while (!kept[0]?.trim()) kept.shift();
  const indent = Math.min(...kept.filter(line => line.trim().length > 1).map(line => line.slice(1).search(/\S/)));
  return `<pre tabindex="0" role="region" aria-label="Changed lines">${kept.map(line =>
    `<span class="${{'+': 'plus', '-': 'minus'}[line[0]] ?? ''}">${line[0] === ' ' ? ' ' : line[0]} ${escape(line.slice(1 + indent)) || ' '}</span>`).join('')}</pre>${
    rows.length > limit ? `<p class="fine">${count(rows.length - kept.length, 'more line')} in the full review</p>` : ''}`;
}

function figure(entry, {project, slot, actions}) {
  if (entry.chain.length) {
    const {cause, blocked} = entry.chain[0], thread = titled(project.threads, entry.thread);
    const after = project.milestones.filter(other => other.workstream === blocked.workstream && other.state === 'planned')[0];
    const step = (state, label, note) => `<li class="${state}"><b>${escape(label)}</b><span>${escape(note)}</span></li>`;
    return `<ol class="chain" aria-label="What this holds up">${step('wait', thread, 'waiting for you')}${cause ? step('', cause.title || cause.id, words(cause.state)) : ''}
      ${step('stop', blocked.title || blocked.id, 'blocked')}${after ? step('later', after.title || after.id, 'planned next') : ''}</ol>`;
  }
  const file = entry.item?.files[0], target = entry.targets[0];
  if (entry.kind === 'scope' && file && entry.item.run?.value || target || file && entry.item.run?.value) return slot(async () => {
    let found = target && !entry.item ? await actions.code(target.id, target.worktree)
      : (await actions.run(entry.item.run.value)).files.find(other => other.path === (target?.path ?? file.path));
    // Without a run, work is compared with the last commit.
    if (target && !found?.run && !found?.diff) found = await actions.diff(target.worktree, target.path).catch(() => null);
    return found?.diff ? `<p class="path">${escape(target?.path ?? file.path)}</p>${lines(found.diff)}` : `<p class="fine">${escape(found?.note ?? 'No diff is available for this file.')}</p>`;
  });
  return '';
}

function quote(entry, project) {
  if (entry.kind === 'proposal') return `${entry.accepted ? `<div><span>You accepted</span><q>${escape(entry.accepted.text)}</q></div>` : ''}<div><span>Proposed</span><q>${escape(entry.proposal.text)}</q></div>`;
  return (entry.item?.requirements ?? []).map(ref => {
    const {id, said} = citation(ref, project);
    return said ? `<div><span>You agreed on (${escape(id)})</span><q>${escape(said.text)}</q></div>` : '';
  }).join('');
}

function card(entry, context) {
  const {project} = context, {item, targets} = entry;
  const several = targets.length > 1 ? ` in ${list(targets.map(target => escape(target.worktree)))}` : '';
  const title = item?.summary ?? (entry.kind === 'code' ? `${place(targets[0])} ${targets[0].places ? 'now matches several places' : gone[targets[0].status] ?? 'changed'}` : entry.kind === 'proposal' ? entry.proposal.text : titled(project.threads, entry.thread));
  const failed = item?.kind === 'question' && project.tests.reports.filter(report => report.thread === entry.thread).at(-1);
  const notes = [
    item && targets.length ? `This also changed <b>${escape(place(targets[0]))}</b>${several}, which you marked as critical.` : several && `Changed${several}.`,
    failed && failed.outcome.value === 'failed' && `Last test: ${escape(failed.summary)}`,
    ...(item?.requirements ?? []).map(ref => citation(ref, project).problem).filter(Boolean).map(problem => escape(problem) + '.'),
    item?.requirement_current === false && 'This cites an earlier version of the requirement.',
    entry.proposal?.outdated && 'Outdated. You can only reject it.', answered((item ?? targets[0])?.review ?? {})].filter(Boolean);
  const quoted = quote(entry, project), action = {question: 'Answer', proposal: 'Decide', waiting: 'Open thread'}[entry.kind] ?? 'Review';
  return `<article class="decision ${quoted && entry.kind !== 'proposal' ? 'versus' : ''}"><span class="number" aria-hidden="true">${entry.number}</span>
    <p class="kind">${verdicts[item?.verdict] ? `${verdicts[item.verdict]} ${against(item, project)}` : kinds[entry.kind] ?? 'Needs a look'}</p><h3>${escape(title)}</h3>
    <div class="figure">${quoted ? `<div class="quotes">${quoted}</div>` : ''}${figure(entry, context)}</div>
    ${notes.map(note => `<p>${note}</p>`).join('')}
    <footer><button class="primary" data-open="${escape(entry.ref)}">${action}</button>
      <span>${entry.agent ? `${escape(entry.agent)} reported this, ` : entry.kind === 'code' || entry.kind === 'scope' ? 'Measured from Git' : ''}${entry.at ? when(entry.at, true) : ''}</span></footer></article>`;
}

// Headline

function headline(project, waiting) {
  const {workstreams, visit, runs, coordinator, changes: {events, files}} = project;
  const blocked = workstreams.filter(stream => stream.state.value === 'blocked').map(stream => stream.title || stream.id), n = waiting.length;
  const parts = [blocked.length ? `${list(blocked)} ${blocked.length > 1 ? 'are' : 'is'} blocked.` : '',
    n ? `${n === 1 ? 'One decision needs' : `${['', '', 'Two', 'Three', 'Four', 'Five'][n] ?? n} decisions need`} you.` : blocked.length ? 'Nothing needs your decision.' : 'Nothing is blocked or waiting for you.'];
  const solo = !workstreams.length && !project.threads.length && runs[0];
  const done = events.map(ref => project.events[split(ref)[1]]).filter(Boolean);
  const paths = files.filter(file => file.path !== null).length, lost = files.filter(file => file.path === null);
  const facts = [count(paths, 'file') + ' changed', count(done.length, 'update'),
    done.filter(event => event.type === 'milestone' && event.state === 'done').length, done.filter(event => event.type === 'experiment' && event.state === 'succeeded').length];
  const news = [facts[0], facts[1], facts[2] && count(facts[2], 'milestone') + ' done', facts[3] && count(facts[3], 'experiment') + ' finished'].filter(Boolean);
  return `<div class="lead"><h2>${escape(solo ? solo.task : parts.filter(Boolean).join(' '))}</h2>
    <p>${solo ? escape(parts[1]) + ' ' : ''}${visit ? `Since your last visit ${duration(Date.parse(visit.at), Date.parse(project.generated_at))} ago: ${news.join(', ')}.` : 'This is your first visit. Mark the page as seen to track what changes from here.'}</p>
    ${coordinator ? `<p class="says"><q>${escape(coordinator.summary)}</q> ${escape(coordinator.agent)}, ${when(coordinator.at, true)}</p>` : ''}
    ${lost.map(file => `<p class="says">Worktree ${escape(file.worktree)} could not be compared, so its file changes are unknown.</p>`).join('')}</div>`;
}

// The same updates as text

function log(project) {
  const refs = project.visit ? project.changes.events : Object.entries(project.events).sort(([, a], [, b]) => a.seq - b.seq).map(([id]) => 'event:' + id);
  if (!refs.length) return '';
  return `<details class="log" data-more="log"><summary>${project.visit ? `Read all ${refs.length} updates as a list` : 'Read all updates as a list'}</summary><table><thead><tr><th>When</th><th>Who</th><th>What</th><th>Source</th></tr></thead><tbody>${[...refs].reverse().map(ref => {
    const event = project.events[split(ref)[1]];
    const about = event?.subject && event.summary ? text({...event, summary: null}, project) + '. ' : '';
    return event ? `<tr><td>${when(event.at, true)}</td><td>${escape(event.agent ?? '')}</td><td>${event.thread ? `<button class="link" data-open="thread:${escape(event.thread)}">${escape(about + text(event, project))}</button>` : escape(about + text(event, project))}</td><td>${basis(event.basis)}</td></tr>` : '';
  }).join('')}</tbody></table></details>`;
}

// How far each task is checked: a line that is solid up to the first step that is not. A check says nothing about correctness.
const legend = {proven: 'Measured, or decided by you', weak: 'Only claimed, partly known or out of date', broken: 'Contradicted', missing: 'Nothing known'};
const checkWords = ({state, basis}) => state === 'proven' ? basis === 'human' ? 'Decided by you' : 'Measured' : legend[state];
const columns = {asked: 'You asked', chose: 'Agent chose', changed: 'Changed', tested: 'Tested', you: 'You'};
const marks = {
  proven: '<circle r="9"/><path class="sign" d="M-4 0l3 3l5-6"/>', weak: '<circle class="open" r="8"/><path class="half" d="M0-8A8 8 0 0 0 0 8Z"/>',
  broken: '<rect x="-8" y="-8" width="16" height="16" rx="3"/><path class="sign" d="M-3.5-3.5l7 7M3.5-3.5l-7 7"/>', missing: '<circle class="open" r="8"/>', given: '<circle r="4"/>'};

function proofStep(step, held, whole) {
  const text = escape(step.summary), page = {tests: '/#tests', code: '/#code'}[step.ref];
  const label = page ? `<a href="${page}">${text}</a>` : step.ref ? `<button class="link" data-open="${escape(step.ref)}">${text}</button>` : text;
  return `<li class="${escape(step.state)} ${held ? 'held' : ''}"><svg viewBox="-10 -10 20 20" width="20" height="20" aria-hidden="true">${marks[step.state] ?? marks.missing}</svg>
    <div><small>${columns[step.key]}</small><b>${label}</b>${step.detail ? `<p>${escape(step.detail)}</p>` : ''}${checkWords(step) ? `<span class="unseen">${checkWords(step)}</span>` : ''}${whole ? accept(whole) : ''}</div></li>`;
}

function accept({item, review}) {
  const done = review.state === 'accepted' && review.freshness === 'current';
  return `<button class="accept" data-accept="${escape(item)}" data-state="${done ? 'pending' : 'accepted'}">${done ? 'Undo' : 'Accept this task'}</button>`;
}

function proofRow(task) {
  const stop = task.stops_at ? task.steps.findIndex(step => step.key === task.stops_at) : task.steps.length;
  return `<li><ol class="proofline">${task.steps.map((step, index) => proofStep(step, index < stop, step.key === 'you' && task.acceptance)).join('')}</ol></li>`;
}

function proof({proof: tasks}) {
  if (!tasks.length) return '';
  const whole = tasks.filter(task => !task.stops_at).length, recent = tasks.slice(0, 4), older = tasks.slice(4), key = ['proven', 'weak', 'broken', 'missing'];
  return `<h2>How far each task is checked</h2>
    <p class="fine">${tasks.length === 1 ? `${tasks[0].run ? 'This task' : 'Your work since the last commit'} is ${whole ? '' : 'not '}checked all the way.` : whole ? `${whole} of ${tasks.length} tasks ${whole === 1 ? 'is' : 'are'} checked all the way.` : `None of the ${tasks.length} tasks is checked all the way.`} The dark line ends at the first step that is not. A check does not mean that the code is right.${
      tasks.some(task => !task.run) ? ' Run <code>agentboard setup</code> so your agent reports tasks and decisions.' : ''}</p>
    <ul class="proof">${recent.map(proofRow).join('')}</ul>
    ${older.length ? `<details class="log" data-more="proof"><summary>${count(older.length, 'older task')}</summary><ul class="proof">${older.map(proofRow).join('')}</ul></details>` : ''}
    <ul class="proof-key">${key.map(name => `<li class="${name}"><svg viewBox="-10 -10 20 20" width="16" height="16" aria-hidden="true">${marks[name]}</svg>${legend[name]}</li>`).join('')}</ul>`;
}

// One sentence for each of the other pages
function glance(project) {
  const {tests, code, usage, tokens, items, skill_log: skills} = project, late = skills.filter(use => use.late.length).length, last = tests.measured[0], open = kind => items.filter(item => item.kind === 'finding' && item.about_tests === kind
    && !(item.review.freshness === 'current' && ['accepted', 'dismissed'].includes(item.review.state)));
  const names = found => list([...new Set(found.map(item => item.label.toLowerCase()))].slice(0, 3)), decided = items.filter(item => item.kind === 'decision').length;
  const notes = (found, none) => found.length ? `<b>${count(found.length, 'thing')} worth a look:</b> ${escape(names(found))}.` : none;
  const result = last && (last.counts ? ['passed', 'failed', 'skipped'].filter(name => last.counts[name]).map(name => `${last.counts[name]} ${name}`).join(', ') || 'No tests ran' : last.outcome);
  const tight = usage.limits.filter(limit => !limit.expired).sort((a, b) => b.used_percent - a.used_percent)[0];
  const rows = [
    ['decisions', 'Decisions', decided ? `${count(decided, 'decision')} reported by agents.` : 'No decision was reported.'],
    ['code', 'Code', `${count(code.files.length, 'file')} changed. ${notes(open(false), code.files.length ? 'The rules found nothing to point out.' : '')}`],
    ['tests', 'Tests', `${last ? `Last measured run: ${escape(result)}${last.code_current === false ? ', but files changed since' : ''}.` : 'No test run was measured.'} ${notes(open(true), '')}`],
    ['skills', 'Skills', skills.length ? `${escape(list([...new Set(skills.map(use => use.skill))]))} loaded.${late ? ` <b>${count(late, 'time')} after the code was already edited.</b>` : ''}` : 'No skill use is known.'],
    ['usage', 'Usage', `${tokens.total.value == null ? 'No tokens reported.' : count(tokens.total.value, 'token') + ' reported.'} ${tight ? `${Math.max(0, Math.round(100 - tight.used_percent))}% of the ${escape(tight.name)} limit is left.` : 'What is left is unknown.'}`]];
  return `<h2>The rest at a glance</h2><ul class="glance">${rows.map(([name, title, html]) => `<li><a href="/#${name}">${title}</a><p>${html}</p></li>`).join('')}</ul>`;
}

let watcher, every = false;
export async function render(root, project, actions) {
  const waiting = decisions(project), pins = new Map(waiting.filter(entry => entry.item).map(entry => [entry.item.id, entry])), slots = [];
  const calls = new Map(), once = (key, start) => calls.get(key) ?? calls.set(key, start()).get(key);
  const context = {project, slot: load => `<div data-slot="${slots.push(load) - 1}"><p class="fine">Loading the change…</p></div>`,
    actions: {run: id => once('run ' + id, () => actions.run(id)), code: (id, tree) => once(`code ${id} ${tree}`, () => actions.code(id, tree)), diff: actions.diff}};
  root.innerHTML = `<div class="wide">${headline(project, waiting)}<div class="board"></div>${log(project)}
    ${proof(project)}
    <h2 id="needs">Needs you</h2>${waiting.length ? `<div class="decisions">${waiting.map(entry => card(entry, context)).join('')}</div>` : '<p class="fine">Nothing is waiting for you.</p>'}
    ${glance(project)}</div>`;
  const board = root.querySelector('.board');
  const paint = () => {
    if (!project.workstreams.length && !project.threads.length && !project.runs.length) return;
    board.innerHTML = timeline(project, pins, board.clientWidth || 1184, every);
    connect(board, project);
  };
  paint();
  watcher?.disconnect();
  if (globalThis.ResizeObserver) {
    let width = board.clientWidth;
    watcher = new ResizeObserver(() => { if (board.clientWidth !== width) { width = board.clientWidth; paint(); } });
    watcher.observe(board);
  }
  root.onchange = event => { if (event.target.name === 'every') { every = event.target.checked; paint(); root.querySelector('[name=every]').focus(); } };
  root.onclick = event => {
    const answer = event.target.closest('[data-accept]');
    if (answer) {
      const whole = project.proof.find(task => task.acceptance?.item === answer.dataset.accept).acceptance;
      return void actions.review({item: whole.item, version: whole.version, seen: seen(whole), state: answer.dataset.state, note: ''}).catch(() => {});
    }
    const control = event.target.closest('[data-open]');
    if (control) actions.open(control.dataset.open);
  };
  root.onkeydown = event => {
    const control = event.target.closest('g[data-open]');
    if (control && (event.key === 'Enter' || event.key === ' ')) { event.preventDefault(); actions.open(control.dataset.open); }
  };
  await Promise.all(slots.map(async (load, index) => {
    const place = root.querySelector(`[data-slot="${index}"]`);
    let html;
    try { html = await load(); } catch (error) { html = `<p class="fine">Could not load the change. ${escape(error?.message)}</p>`; }
    if (place?.isConnected) place.innerHTML = html;
  }));
}
