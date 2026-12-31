// The overview: workstreams, what needs the user, what changed and briefings.
import {basis, escape, text, when} from '/shared.js';

const states = {blocked: 'Blocked', waiting_on_you: 'Waiting on you', needs_decision: 'Decision needed'};
const colors = {blocked: 'red', failed: 'red', waiting_on_you: 'amber', needs_decision: 'amber', waiting: 'amber'};
const order = Object.keys(states);
const lists = {workstream: 'workstreams', milestone: 'milestones', thread: 'threads', experiment: 'experiments',
  run: 'runs', requirement: 'requirements', item: 'items', target: 'targets'};

const words = value => value ? String(value).replaceAll('_', ' ') : 'unknown';
const label = state => states[state] ?? words(state)[0].toUpperCase() + words(state).slice(1);
const count = (n, one, many = one + 's') => `${n} ${n === 1 ? one : many}`;
const badge = state => `<span class="status ${colors[state] ?? (state === 'active' || state === 'running' ? '' : 'plain')}">${escape(label(state))}</span>`;
// Facts are HTML. Empty ones are left out.
const facts = (...parts) => `<small>${parts.filter(Boolean).join(' · ')}</small>`;
const button = (ref, content) => `<button class="link" data-open="${escape(ref)}">${escape(content)}</button>`;
const late = entry => entry.out_of_order && 'reports arrived out of order, the last one received is shown';

function split(ref) {
  const cut = ref.indexOf(':');
  return [ref.slice(0, cut), ref.slice(cut + 1)];
}

function find(ref, project) {
  const [kind, id] = split(ref ?? ''), plain = kind === 'requirement' ? id.split('@')[0] : id;
  return project[lists[kind]]?.find(entry => entry.id === plain);
}

function name(ref, project) {
  const found = find(ref, project);
  return found?.title || found?.task || found?.accepted?.text || found?.summary || split(ref)[1];
}

// Something reported may refer to something nobody has reported yet.
const link = (ref, project) => find(ref, project) ? button(ref, name(ref, project))
  : `${escape(name(ref, project))} (not reported yet)`;

function age(at, project) {
  const minutes = Math.floor((new Date(project.generated_at) - new Date(at ?? NaN)) / 60000);
  if (!(minutes >= 0)) return '';
  if (minutes < 60) return `${minutes} min ago`;
  return minutes < 2880 ? `${Math.floor(minutes / 60)} h ago` : `${Math.floor(minutes / 1440)} days ago`;
}
const updated = (at, project) => at ? `updated ${when(at, true)}${age(at, project) && `, ${age(at, project)}`}` : 'last update unknown';

// The first entries, and the rest behind a control that says how many there are.
function shorten(rows, limit, id, rest) {
  const cut = rows.length > limit + 1 ? limit : rows.length;
  return `<ul class="list">${rows.slice(0, cut).join('')}</ul>${cut < rows.length
    ? `<details data-more="${id}"><summary>${rest(rows.length - cut)}</summary><ul class="list">${rows.slice(cut).join('')}</ul></details>` : ''}`;
}

// Workstreams

function reasons(stream, project, waiting) {
  const threads = project.threads.filter(entry => stream.threads.includes(entry.id));
  if (stream.state.value === 'blocked') {
    return [...project.milestones.filter(entry => stream.milestones.includes(entry.id) && entry.state === 'blocked').flatMap(entry =>
      entry.blocked_by.length ? entry.blocked_by.map(by => {
        const parent = find(by.ref, project)?.workstream;
        return `Waits on ${link(by.ref, project)}${parent && parent !== stream.id ? ` in ${escape(name('workstream:' + parent, project))}` : ''}${
          by.reason ? `: ${escape(by.reason)}` : ''} <small>${basis(entry.basis)}</small>`;
      }) : [`${escape(entry.title || entry.id)} is blocked, no reason reported <small>${basis(entry.basis)}</small>`]),
    ...threads.filter(entry => entry.state === 'blocked').map(entry =>
      `${button('thread:' + entry.id, entry.title || entry.id)} is blocked${entry.waiting_on?.includes(':')
        ? `, waits on ${link(entry.waiting_on, project)}` : ''} <small>${basis(entry.basis)}</small>`)];
  }
  if (!order.includes(stream.state.value)) return [];
  return waiting.filter(entry => stream.threads.includes(entry.thread))
    .sort((a, b) => (b.kind === 'Question') - (a.kind === 'Question'))
    .map(entry => `${button(entry.ref, entry.title)} <small>${entry.basis}</small>`);
}

function workstreams(project, waiting) {
  const rank = stream => (order.indexOf(stream.state.value) + 1) || order.length + 1;
  const steps = entries => `<ul>${entries.map(entry =>
    `<li>${escape(entry.title || entry.id)}: ${escape(words(entry.state))} ${facts(basis(entry.basis), late(entry))}</li>`).join('')}</ul>`;
  const rows = [...project.workstreams].sort((a, b) => rank(a) - rank(b)).map(stream => {
    const own = project.milestones.filter(entry => stream.milestones.includes(entry.id));
    const times = [...own.map(entry => entry.updated_at), ...project.threads
      .filter(entry => stream.threads.includes(entry.id)).map(entry => entry.last_update?.at)].filter(Boolean);
    const newest = times.sort((a, b) => new Date(b) - new Date(a))[0];
    const next = own.find(entry => entry.id === stream.next_milestone);
    const why = reasons(stream, project, waiting);
    return `<li tabindex="-1" data-ref="workstream:${escape(stream.id)}">
      <h3>${escape(stream.title || stream.id)}</h3>
      <div class="state">${badge(stream.state.value)} ${facts(basis(stream.state.basis))}</div>
      <div class="next">${next ? `<p>Next: ${escape(next.title || next.id)}</p>` : stream.total && stream.done < stream.total ? '<p>Next milestone unknown</p>' : ''}
        ${why.slice(0, 3).map(reason => `<p>${reason}</p>`).join('')}${why.length > 3 ? `<p>and ${why.length - 3} more</p>` : ''}</div>
      <div class="steps">${stream.total ? `<details data-steps="${escape(stream.id)}"><summary>${stream.done} of ${count(stream.total, 'milestone')} done</summary>${steps(own)}</details>`
        : '<small>No milestones reported</small>'}${facts(updated(newest, project))}</div></li>`;
  });
  const loose = project.milestones.filter(entry => !find('workstream:' + entry.workstream, project));
  if (loose.length) rows.push(`<li><h3>No known workstream</h3><div class="steps">${steps(loose)}</div></li>`);
  return `<h2>Workstreams</h2><ul class="streams">${rows.join('')}</ul>`;
}

// Without workstreams, the latest run leads. Its files come from the run itself.

let shown = {}; // the files last drawn, kept while they load again
function currentWork({runs: [run, ...others]}) {
  const more = others.length ? ` ${count(others.length, 'earlier run')}, ${others.filter(entry => !entry.finished).length} without a recorded finish.` : '';
  return `<h2>${run.finished ? 'Latest run' : 'Current work'}</h2><article class="work"><h3>${button('run:' + run.id, run.task)}</h3>
    ${facts('started ' + when(run.started, true), run.finished ? 'finished ' + when(run.finished, true) : 'no finish recorded',
      run.worktree !== 'main' && 'worktree ' + escape(run.worktree))}
    <div data-run>${shown.run === run.id ? shown.html : '<p class="quiet">Loading changed files…</p>'}</div>${more && `<p class="quiet">${more}</p>`}</article>`;
}

async function runFiles(root, run, actions) {
  const box = root.querySelector('[data-run]');
  let html;
  try {
    const data = await actions.run(run.id);
    if (data.unavailable) throw Error(data.unavailable);
    const rows = data.files.map(file => `<li class="file">${escape(file.path)} ${facts(escape(words(file.status)), `+${file.added ?? '?'} −${file.removed ?? '?'}`,
      file.functions?.length && escape(file.functions.join(', ')), ...file.tags.map(escape))}</li>`);
    html = `<h4>${count(rows.length, 'file')} changed ${data.finished ? 'during' : 'since the start of'} this run <small>observed</small></h4>${
      rows.length ? shorten(rows, 8, 'run', n => count(n, 'more file')) : ''}`;
  } catch (error) { html = `<p>Changed files unknown. ${escape(typeof error?.message === 'string' ? error.message : '')}</p>`; }
  if (!box.isConnected) return; // redrawn meanwhile
  shown = {run: run.id, html};
  box.innerHTML = html;
}

// Needs you: items, critical code, threads that wait without a question, and proposals

const verdicts = {conflict: 'Conflict', unclear: 'Unclear', consistent: 'Consistent'};
const kinds = {question: 'Question', scope: 'Outside scope', gap: 'Missing report', decision: 'Agent decision'};

function reviewed({state, freshness}) {
  if (freshness === 'stale') return `changed since your review (${escape(state)})`;
  return freshness === 'unknown' && `cannot tell if it changed since your review (${escape(state)})`;
}

function selection({path, selector}) {
  if (selector.kind === 'function') return `${selector.name}() in ${path}`;
  return selector.kind === 'lines' ? `lines ${selector.start}–${selector.end} of ${path}` : path;
}

function needs(project) {
  const {items, targets, threads, requirements, events} = project;
  const open = items.filter(item => item.needs_you);
  // An assessment covers the decisions it judges, so they are one entry.
  const covered = new Set(open.filter(item => item.kind === 'assessment').flatMap(item => item.about));
  const result = open.filter(item => item.kind === 'assessment' || !covered.has('event:' + item.id)).map(item => {
    const event = events[item.id], judged = items.filter(other => item.about.includes('event:' + other.id));
    const trees = [...new Set(item.files.map(file => file.worktree))].filter(tree => tree !== 'main');
    return {
      ref: item.kind === 'question' && item.thread ? 'thread:' + item.thread : 'item:' + item.id,
      kind: item.kind === 'assessment' ? verdicts[item.verdict] ?? 'No verdict' : kinds[item.kind] ?? label(item.kind),
      title: item.summary || item.id, thread: item.thread, at: event?.at, basis: basis(item.basis), agent: event?.agent,
      notes: [reviewed(item.review), trees.length && `worktree ${escape(trees.join(', '))}`,
        item.requirement_current === false && 'cites an earlier version of the requirement'],
      lines: [...item.requirements.map(ref => {
        const [id, version] = split(ref)[1].split('@');
        const said = requirements.find(entry => entry.id === id)?.history.find(entry => String(entry.version) === version);
        return said && `You accepted ${escape(id)}: ${escape(said.text)}`;
      }), ...judged.map(other => `Agent decision: ${escape(other.summary)}${
        other.needs_you && reviewed(other.review) ? `, ${reviewed(other.review)}` : ''}`)]
    };
  });
  // The same target in several worktrees opens one page.
  const code = new Map();
  for (const entry of targets) if (entry.needs_you) code.set(entry.id, [...code.get(entry.id) ?? [], entry]);
  for (const [id, entries] of code) {
    const gone = {missing: 'is missing', unavailable: 'could not be read'}, status = entries[0].status;
    const same = entries.every(entry => entry.status === status), several = entries.length > 1;
    result.push({ref: 'target:' + id, kind: 'Critical code', basis: basis(entries[0].basis),
      title: `${selection(entries[0])} ${same && gone[status] || 'changed'}`,
      notes: several ? [] : [reviewed(entries[0].review) || (entries[0].review.freshness === 'none' && 'never reviewed'),
        entries[0].worktree !== 'main' && `worktree ${escape(entries[0].worktree)}`],
      lines: several ? [`Worktrees: ${entries.map(entry => escape(entry.worktree) + (same || !gone[entry.status] ? '' : ` (${gone[entry.status]})`)).join(', ')}`] : []});
  }
  const asked = new Set(items.filter(item => item.kind === 'question').map(item => item.thread));
  for (const thread of threads) if (thread.waiting_on === 'you' && thread.state !== 'done' && !asked.has(thread.id)) {
    result.push({ref: 'thread:' + thread.id, kind: 'Waiting on you', title: thread.title || thread.id, thread: thread.id,
      at: thread.last_update?.at, basis: basis(thread.basis), agent: thread.last_update?.agent, notes: ['no question reported'], lines: []});
  }
  // Work that others wait for comes first. The connection is a guess from shared workstreams.
  for (const entry of result) entry.holds = ['Question', 'Waiting on you'].includes(entry.kind) ? heldUp(entry.thread, project) : [];
  result.sort((a, b) => !!b.holds.length - !!a.holds.length);
  for (const {id, accepted, proposals} of requirements) for (const entry of proposals) {
    result.push({ref: 'requirement:' + id, kind: accepted ? `Proposed change to ${id}` : `Proposed ${words(entry.kind)} ${id}`, title: entry.text, at: entry.at,
      basis: basis(entry.basis), agent: entry.agent, holds: [], notes: [entry.outdated && 'outdated, can only be rejected'],
      lines: accepted ? [`You accepted: ${escape(accepted.text)}`] : []});
  }
  return result;
}

function heldUp(id, project) {
  const streams = find('thread:' + id, project)?.workstreams ?? [];
  const blocked = project.milestones.filter(entry => entry.state === 'blocked' && entry.blocked_by.some(({ref}) =>
    ref === 'thread:' + id || streams.includes(ref.startsWith('workstream:') ? split(ref)[1] : ref.startsWith('milestone:') && find(ref, project)?.workstream)));
  return [...new Set(blocked.map(entry => entry.workstream ? name('workstream:' + entry.workstream, project) : entry.title || entry.id))];
}

function needsYou(waiting, project) {
  const rows = waiting.map(entry => `<li>${button(entry.ref, entry.title)}
    ${[...entry.lines, entry.holds.length && `May hold up ${escape(entry.holds.join(', '))} <small>inferred</small>`]
      .filter(Boolean).map(line => `<p>${line}</p>`).join('')}
    ${facts(`<b>${escape(entry.kind)}</b>`, ...entry.notes, entry.thread && entry.kind !== 'Waiting on you' && escape(name('thread:' + entry.thread, project)),
      entry.at && when(entry.at, true), entry.basis + (entry.agent ? ` by ${escape(entry.agent)}` : ''))}</li>`);
  const reports = Object.values(project.events).filter(event => event.basis === 'reported');
  const newest = reports.sort((a, b) => b.seq - a.seq)[0];
  return `<section><h2>Needs you (${rows.length})</h2>${rows.length ? shorten(rows, 8, 'needs', n => `${n} more that need you`)
    : `<p class="empty">Nothing needs your decision. ${newest ? `Newest report: ${when(newest.at, true)}${age(newest.at, project) && `, ${age(newest.at, project)}`}.` : 'No agent has reported anything.'}</p>`}</section>`;
}

// Since last visit

// Where an event leads. Some, like a briefing, have no page.
function goal(id, event, project) {
  if (project.items.some(item => item.id === id)) return 'item:' + id;
  if (event.thread && find('thread:' + event.thread, project)) return 'thread:' + event.thread;
  const proposed = project.requirements.find(entry => entry.proposals.some(proposal => proposal.id === id));
  if (proposed) return 'requirement:' + proposed.id;
  return find(event.subject, project) && event.subject;
}

function changes(project) {
  const {visit, changes: {events, files}} = project;
  if (!visit) return '<section><h2>Since last visit</h2><p class="empty">First visit. Changes appear here after you mark the page as seen.</p></section>';
  const news = [...events].reverse().map(ref => {
    const id = split(ref)[1], event = project.events[id];
    if (!event) return '<li>Unknown event</li>';
    const subject = find(event.subject, project), thread = event.thread && 'thread:' + event.thread;
    const line = (event.summary && subject ? name(event.subject, project) + ': ' : '') + text(event, project);
    const page = goal(id, event, project);
    return `<li>${page ? button(page, line) : `<span>${escape(line)}</span>`}
      ${facts(when(event.at, true), escape(words(event.type)) + (event.summary && event.state ? ` ${escape(words(event.state))}` : ''),
        thread && thread !== event.subject && escape(name(thread, project)), basis(event.basis) + (event.agent ? ` by ${escape(event.agent)}` : ''))}</li>`;
  });
  const known = files.filter(file => file.path !== null), lost = files.filter(file => file.path === null);
  const many = new Set(files.map(file => file.worktree)).size > 1;
  const paths = known.map(file => `<li class="file">${escape(file.path)} ${facts(escape(words(file.status)),
    (many || file.worktree !== 'main') && 'worktree ' + escape(file.worktree), basis(file.basis))}</li>`);
  return `<section><h2>Since last visit</h2><p class="quiet">${count(news.length, 'update')}, ${count(known.length, 'changed file')}${
    lost.length ? `, ${count(lost.length, 'worktree')} not compared` : ''}</p>
    ${lost.map(file => `<p class="notice">Worktree ${escape(file.worktree)} could not be compared. Its file changes are unknown.</p>`).join('')}
    ${news.length ? shorten(news, 5, 'news', n => count(n, 'earlier update')) : ''}
    ${paths.length ? `<h3>Changed files</h3>${shorten(paths, 5, 'files', n => count(n, 'more file'))}` : ''}</section>`;
}

// Briefings

function experiment(entry) {
  const {started_at: from, ended_at: to} = entry, minutes = Math.round((new Date(to ?? NaN) - new Date(from ?? NaN)) / 60000);
  const took = minutes >= 0 && `took ${minutes >= 60 ? `${Math.floor(minutes / 60)} h ` : ''}${minutes % 60} min`;
  return `<p>Experiment ${escape(entry.title || entry.id)}: ${badge(entry.state)} ${entry.overdue
    ? `<span class="status amber">Overdue</span> expected by ${when(entry.expected_end, true)} <small>inferred</small> ` : ''}${escape(entry.result)}
    ${facts('started ' + when(from, true).replace('Unknown', 'time unknown'), to && 'ended ' + when(to, true), took,
      `code version ${entry.code_version.value === null ? 'unknown' : escape(entry.code_version.value)}`, basis(entry.basis), late(entry))}</p>`;
}

function briefings(project) {
  const {coordinator, threads, experiments} = project;
  const loose = experiments.filter(entry => !find('thread:' + entry.thread, project));
  if (!coordinator && !threads.length && !loose.length) return '';
  const row = entry => {
    const last = entry.last_update, event = last && project.events[split(last.event)[1]];
    return `<li><div class="row">${button('thread:' + entry.id, entry.title || entry.id)} ${badge(entry.state)}
      ${facts(basis(entry.basis), escape(entry.workstreams.map(id => name('workstream:' + id, project)).join(', ')), late(entry))}</div>
      ${entry.question ? `<p>Open question${entry.waiting_on === 'you' ? ' for you' : ''}: ${escape(entry.question)}</p>` : ''}
      ${entry.waiting_on && !(entry.question && entry.waiting_on === 'you') ? `<p>Waits on ${entry.waiting_on === 'you' ? 'you' : link(entry.waiting_on, project)}</p>` : ''}
      ${entry.state === 'done' ? '' : `<p>Next: ${entry.next_action ? escape(entry.next_action) : 'not reported'}</p>`}
      ${experiments.filter(other => other.thread === entry.id).map(experiment).join('')}
      <p>${last ? `Last update: ${event && !(entry.question && event.summary === entry.question) ? escape(text(event, project)) : ''}
        ${facts(when(last.at, true), age(last.at, project), last.agent && 'by ' + escape(last.agent))}` : 'Last update unknown'}</p></li>`;
  };
  const recent = [...threads].sort((a, b) => new Date(b.last_update?.at ?? 0) - new Date(a.last_update?.at ?? 0));
  const open = recent.filter(entry => entry.state !== 'done').map(row), done = recent.filter(entry => entry.state === 'done').map(row);
  return `<h2>Briefings</h2>${coordinator ? `<article><p>${escape(coordinator.summary)}</p>
      ${facts('Coordinator ' + escape(coordinator.agent), when(coordinator.at, true), age(coordinator.at, project), basis(coordinator.basis))}</article>` : ''}
    ${open.length ? shorten(open, 6, 'threads', n => count(n, 'more open thread')) : ''}
    ${done.length ? `<details data-more="done"><summary>${count(done.length, 'finished thread')}</summary><ul class="list">${done.join('')}</ul></details>` : ''}
    ${loose.length ? `<h3>Experiments without a thread</h3>${shorten(loose.map(entry => `<li>${experiment(entry)}</li>`), 6, 'experiments', n => count(n, 'more experiment'))}` : ''}`;
}

export function render(root, project, actions) {
  const waiting = needs(project), progress = project.workstreams.length || project.milestones.length;
  const solo = !progress && project.runs.length;
  root.innerHTML = `${progress ? workstreams(project, waiting) : solo ? currentWork(project) : ''}
    <div class="columns">${needsYou(waiting, project)}${changes(project)}</div>${briefings(project)}`;
  root.onclick = event => {
    const control = event.target.closest('[data-open]');
    if (control) actions.open(control.dataset.open);
  };
  if (solo) return runFiles(root, project.runs[0], actions);
}
