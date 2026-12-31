// Decision, code, thread and requirement pages.
import {basis, citation, escape, seen, text, when} from '/shared.js';

const oneWorktree = project => new Set([...project.runs, ...project.targets].map(entry => entry.worktree)).size < 2;
const split = ref => { const cut = ref.indexOf(':'); return [ref.slice(0, cut), ref.slice(cut + 1)]; };
const words = value => value ? escape(String(value).replaceAll('_', ' ')) : 'unknown';
const note = html => `<p class="quiet">${html}</p>`;
const mark = (html, color = '') => `<span class="status ${color}">${html}</span>`;
const how = value => `<small>${basis(value)}</small>`;
const list = rows => rows.length ? `<ul class="list">${rows.map(row => `<li>${row}</li>`).join('')}</ul>` : '';
const facts = rows => `<dl>${rows.filter(row => row[1]).map(([name, html]) => `<dt>${name}</dt><dd>${html}</dd>`).join('')}</dl>`;
const link = (ref, label) => `<a href="${ref.startsWith('run:') ? '/run?' : '#'}${
  encodeURIComponent(ref.startsWith('run:') ? ref.slice(4) : ref)}">${escape(label)}</a>`;

let shown = null; // the page drawn last, to keep its height while code loads again

export async function render(root, project, actions) {
  const {ref} = actions, [kind, id] = split(ref);
  const page = Object.hasOwn(pages, kind) && pages[kind];
  const slots = [], calls = new Map();
  const once = (key, start) => calls.get(key) ?? calls.set(key, start()).get(key);
  const context = {
    project,
    code: entry => once(`code ${entry.worktree} ${entry.id}`, () => actions.code(entry.id, entry.worktree)),
    run: run => once(`run ${run}`, () => actions.run(run)),
    diff: file => once(`diff ${file.worktree} ${file.path}`, () => actions.diff(file.worktree, file.path)),
    // Reserve a place for code or a diff. A failure stays inside it.
    slot(load) {
      slots.push(load);
      return `<div data-slot="${slots.length - 1}"><p class="quiet">Loading…</p></div>`;
    }
  };
  const html = page && page(id, context)
    || `<h2>Not found</h2><p class="empty">Nothing is recorded for “${escape(ref)}”.</p>`;
  if (shown === ref) root.style.minHeight = root.offsetHeight + 'px';
  shown = ref;
  root.innerHTML = html;
  root.onsubmit = event => {
    event.preventDefault();
    send(event.target, event.submitter, project, actions)?.catch(() => {}); // the shell shows the reason
  };
  await Promise.all(slots.map(async (load, index) => {
    const place = root.querySelector(`[data-slot="${index}"]`);
    let html;
    try { html = await load(); }
    catch (error) { html = note(`Could not load this part. ${escape(error.message)} Use Refresh to try again.`); }
    if (place.isConnected) place.innerHTML = html;
  }));
  if (shown === ref) root.style.minHeight = '';
}

// Saving. The version is the one this page was drawn with.

export function send(form, button, project, actions) {
  const {review, worktree, proposal, propose} = form.dataset, data = Object.fromEntries(new FormData(form));
  if (proposal) return actions.decide({proposal, state: button.value});
  if (propose) return actions.propose({requirement: propose, kind: data.kind, text: data.text,
    base_version: project.requirements.find(entry => entry.id === propose).accepted?.version ?? null});
  const [kind, id] = split(review), target = kind === 'target';
  const entry = target ? project.targets.find(entry => entry.id === id && entry.worktree === worktree)
    : project.items.find(entry => entry.id === id);
  return actions.review({...target ? {target: id, worktree} : {item: id},
    version: entry.version, seen: seen(entry), state: button?.value || data.state, note: data.note});
}

// Reviews

const choices = {pending: 'Leave pending', accepted: 'Accept', 'revision requested': 'Request revision', dismissed: 'Dismiss'};

export function standing({state, freshness}) {
  if (freshness === 'none') return mark('Not reviewed', 'amber');
  if (freshness === 'current') return mark(escape(state[0].toUpperCase() + state.slice(1)), state === 'accepted' || state === 'dismissed' ? '' : 'amber');
  if (freshness === 'stale') return mark('Changed since your review', 'amber')
    + ` Your earlier answer, “${escape(state)}”, was for a different version.`;
  return mark('Unknown', 'amber') + ` Your earlier answer was “${escape(state)}”. It is unknown whether it still applies.`;
}

// What the user answered before, newest first. `run` is the run the page shows this for.
export function past({id, answers = [], worktree}, run) {
  const line = answer => `“${escape(answer.state)}”, ${when(answer.at)}${
    answer.run && run && answer.run !== run ? `, for the same ${id.startsWith('skill/') ? 'skill' : 'change'} in ${link('run:' + answer.run, 'another run')}` : ''}${
    answer.worktree && answer.worktree !== worktree ? `, for the same code in worktree ${escape(answer.worktree)}` : ''}${
    {stale: ', about a different version', unknown: ', version unknown'}[answer.freshness] ?? ''}`;
  const [latest, ...earlier] = answers;
  if (!latest) return '';
  return `${note(`Latest answer: ${line(latest)}`)}${earlier.length ? `<details data-more="answers"><summary>${earlier.length} earlier ${earlier.length === 1 ? 'answer' : 'answers'}</summary>
    <ul class="list">${earlier.map(answer => `<li>${line(answer)}${answer.note ? `<div>${escape(answer.note)}</div>` : ''}</li>`).join('')}</ul></details>` : ''}`;
}

// The choice belongs to one version, so it is dropped when the version changes. The note is kept.
function review(ref, entry, title, hint = '') {
  const {state, freshness, note: saved} = entry.review, [kind, id] = split(ref);
  if (entry.kind === 'question') return `<form class="review" data-review="${escape(ref)}"><h3>${title}</h3>
    ${freshness === 'none' || state === 'pending' ? '' : `<p>${freshness === 'current' ? mark(state === 'dismissed' ? 'Dismissed' : 'Answered') : mark('The question changed since your answer', 'amber')}</p>`}
    ${past(entry)}
    <label class="note">Answer <textarea name="note" maxlength="1600">\n${escape(saved)}</textarea></label>
    <button value="accepted">Save answer</button><button class="plain" value="dismissed">Dismiss question</button>
    <p class="quiet">Saved on this board only. The agent does not receive it, so pass it on yourself.</p></form>`;
  return `<form class="review" data-review="${escape(ref)}" ${kind === 'target' ? `data-worktree="${escape(entry.worktree)}"` : ''}>
    <h3>${title}</h3><p>${standing(entry.review)}</p>${past(entry, entry.run?.value)}
    <fieldset><legend>Decision</legend>${Object.entries(choices).map(([value, label]) =>
      `<label><input type="radio" name="state" value="${value}" data-version="${escape(entry.version)}" required ${
        freshness === 'current' && state === value ? 'checked' : ''}> ${label}</label>`).join('')}</fieldset>
    <label class="note">Note <textarea name="note" maxlength="1600">\n${escape(saved)}</textarea></label>
    <button>Save review</button>
    <p class="quiet">${hint} Saved on this board only. Nothing is sent to an agent.</p></form>`;
}

// Code and diffs

const block = (label, lines) => `<pre tabindex="0" role="region" aria-label="${escape(label)}">${lines}</pre>`;

function diff(file) {
  if (file.diff == null) return note(file.note ? escape(file.note) : 'No preview of this change. The file is binary, a link or too large.');
  if (!file.diff) return note('No text difference. The file mode or line endings may have changed.');
  return block('Diff of ' + file.path, file.diff.split('\n').map((line, index) =>
    `<span class="${index < 2 ? '' : {'+': 'plus', '-': 'minus', '@': 'hunk'}[line[0]] || ''}">${escape(line)}</span>`).join(''));
}

const since = (run, finished) => finished
  ? `Diff frozen when ${link('run:' + run, 'run ' + run)} finished${finished === true ? '' : ', ' + when(finished)}. The file can be newer than this diff.`
  : `Diff from the start of ${link('run:' + run, 'run ' + run)} until now.`;

async function runDiff(run, file, {project, run: load}) {
  if (!run?.value) return note('The run is unknown, so no diff is shown.');
  const data = await load(run.value), from = `Link to this run: ${basis(run.basis)}.`;
  const worktree = data.worktree ?? project.runs.find(entry => entry.id === run.value)?.worktree;
  if (data.unavailable) return note(escape(data.unavailable));
  if (worktree !== file.worktree) return note(`${link('run:' + run.value, 'Run ' + run.value)} worked in another worktree, so it has no diff for this file. ${from}`);
  const found = data.files.find(entry => entry.path === file.path);
  return note(`${since(run.value, data.finished)} ${from}`)
    + (found ? diff(found) : note('This run shows no change to the file.'));
}

async function codeDiff(entry, {code, diff: load}) {
  const data = await code(entry);
  if (!data.run) {
    const file = await load(entry).catch(() => null);
    return file ? note('Compared with your last commit.') + diff(file) : note('No run recorded a change to this file, so no diff is shown.');
  }
  return note(since(data.run, data.run_finished)) + diff(data);
}

const what = ({selector: {kind, name, start, end}}) => kind === 'function' ? name : kind === 'lines' ? `lines ${start}–${end}` : 'whole file';
const place = entry => `${entry.path} · ${what(entry)}`;

const lost = {
  missing: data => data.version === 'missing' ? 'The file no longer exists here.' : 'The selected code is no longer in this file.',
  unavailable: data => data.places ? `The selected text is now in ${data.places} places, so none of them is followed.` : data.version == null ? 'This worktree can no longer be read.'
    : 'The selected code cannot be shown. The file is unreadable or does not parse.'
};

async function source(entry, {code}) {
  const data = await code(entry);
  const changed = data.version === entry.version ? ''
    : '<p class="notice">This code changed while the page was loading. Use Refresh before you review it.</p>';
  if (lost[data.status] || data.text == null)
    return changed + (data.hidden ? note(escape(data.hidden)) : '') + `<p class="empty">${(lost[data.status] ?? lost.unavailable)(data)} It was selected as ${escape(place(entry))}.</p>`;
  const lines = data.text.split(/\r\n|\r|\n/);
  if (!lines.at(-1)) lines.pop();
  const {start, end} = entry.selector;
  return changed + note(`Lines ${data.start}–${data.end}, as they are now.${
    data.status === 'moved' ? ` The selected text moved here from lines ${start}–${end}.` : ''}`)
    + (lines.length ? block('Selected code in ' + entry.path, lines.map((line, index) =>
      `<span data-line="${data.start + index}">${escape(line)}</span>`).join('')) : note('The file is empty.'));
}

function reason({review: {freshness}, selected_version: selected, version}) {
  if (freshness !== 'none') return '';
  if (!selected || !version) return mark('Unknown whether it changed since you selected it', 'amber');
  return version === selected ? 'Unchanged since you selected it.' : mark('Changed since you selected it', 'amber');
}

// The complete selection, with a diff beside it. On an item page this is the diff of the item's run.
function selected(entry, context, title, run) {
  const ref = 'target:' + entry.id;
  return `<section class="part"><h3>${title}</h3>
    <p>${entry.status === 'ok' ? '' : mark(entry.places ? 'ambiguous' : words(entry.status), 'amber')} ${reason(entry)} You selected this code as critical.${entry.places || ['moved', 'missing'].includes(entry.status) ? ' You can <a href="#code">select it again</a> on the Code page.' : ''}</p>
    <div class="sides"><div><h4>Current code</h4>${context.slot(() => source(entry, context))}</div>
    <div><h4>Changes to the file</h4>${context.slot(() => run?.value ? runDiff(run, entry, context) : codeDiff(entry, context))}</div></div>
    ${review(ref, entry, 'Review of the selected code', 'This covers the selected code only.')}</section>`;
}

// Reports

const origin = ref => ref?.startsWith('event:') ? ref.slice(6) : null;
const by = event => event ? `${escape(event.agent || (event.basis === 'human' ? 'You' : 'AgentBoard'))}${
  event.role ? ', ' + escape(event.role) : ''}, ${when(event.at)}` : '';
const named = (entries, id) => { const entry = entries.find(entry => entry.id === id); return entry?.title || entry?.summary || id; };

const kinds = {assessment: 'Assessment', decision: 'Decision', question: 'Question', scope: 'Scope warning', gap: 'Reporting gap', finding: 'Found by a fixed rule'};
const verdicts = {conflict: ['Conflict reported', 'red'], consistent: ['Consistent, as reported'], unclear: ['Unclear, as reported', 'amber']};
const verdict = item => item.verdict ? mark(...verdicts[item.verdict] ?? [words(item.verdict)]) : item.kind === 'assessment' ? mark('Verdict unknown', 'amber') : '';
const evidence = {unchanged: 'Unchanged since the report', changed: 'Changed since the report', missing: 'The file no longer exists', unknown: 'Unknown whether it changed since the report'};

const itemRow = (item, project) => `${link('item:' + item.id, item.summary)}
  <small>${[kinds[item.kind] ?? words(item.kind), basis(item.basis)].join(' · ')}</small> ${standing(item.review)}`;

function cited(ref, project) {
  const {id, known, said: was, now, problem} = citation(ref, project);
  if (problem) return `<p>${known ? link('requirement:' + id, id) : escape(id)}</p>${note(escape(problem) + '.')}`;
  const accepted = project.events[origin(was.sources.at(-1))];
  return `<blockquote>${escape(was.text)}</blockquote><p>${link('requirement:' + id, `${id} version ${was.version}`)},
    accepted ${when(accepted?.at)} ${how('human')}</p>${now.version === was.version ? note('Still the accepted version.')
      : `<p>${mark('Superseded', 'amber')} Version ${now.version} is now accepted:</p><blockquote>${escape(now.text)}</blockquote>`}`;
}

function itemPage(id, context) {
  const {project} = context, item = project.items.find(entry => entry.id === id);
  if (!item) return;
  const event = project.events[origin(item.sources[0])], thread = item.thread && project.threads.find(entry => entry.id === item.thread);
  const critical = file => project.targets.filter(entry => entry.path === file.path && entry.worktree === file.worktree);
  const others = project.items.filter(entry => entry !== item && !item.about.includes('event:' + entry.id) && item.thread && entry.thread === item.thread
    && entry.files.some(file => item.files.some(own => own.path === file.path && own.worktree === file.worktree)));
  const state = file => item.kind === 'finding' ? '' : item.kind !== 'scope' ? `<p>${evidence[file.evidence] ?? evidence.unknown} ${how(file.evidence === 'unknown' ? null : 'observed')}</p>`
    : file.evidence === 'unknown' ? '<p>Unknown whether it changed since the run finished</p>' : '';
  const files = [...item.files].sort((a, b) => !!critical(b).length - !!critical(a).length); // selected code first
  return `<h2>${escape(item.summary)}</h2>
    <p>${item.label ? mark(escape(item.label), 'amber') : ''} ${verdict(item)} ${kinds[item.kind] ?? words(item.kind)} ${how(item.basis)}</p>
    <div class="columns">${['assessment', 'decision'].includes(item.kind) ? `<section><h3>Accepted requirement</h3>${
      item.requirements.map(ref => cited(ref, project)).join('') || note('This report names no requirement.')}</section>` : ''}
    <section><h3>Source</h3>${facts([
      ['From', by(event) || (item.kind === 'scope' ? 'Git, compared with the declared scope of the run' : item.kind === 'gap' ? 'No report mentions this skill' : item.rule === 'project-rule' ? 'Your rule in .agentboard.toml, compared with what is known about this run. No language model was used' : item.kind === 'finding' ? 'AgentBoard compared the files. No language model was used' : 'Unknown')],
      ['Thread', thread ? link('thread:' + thread.id, thread.title || thread.id) : item.thread ? escape(item.thread) : 'Unknown'],
      ['Run', item.run?.value ? `${link('run:' + item.run.value, item.run.value)} ${how(item.run.basis)}` : 'Unknown'],
      ['Judges', item.about.map(ref => link(ref, text(project.events[origin(ref)], project))).join('<br>')]])}</section></div>
    ${files.map(file => {
      const heading = escape(file.path) + (oneWorktree(project) ? '' : ` in ${escape(file.worktree)}`);
      const [first, ...rest] = critical(file);
      return `<h2>${heading}</h2>${state(file)}${
        first ? selected(first, context, 'Selected code: ' + escape(what(first)), item.run) + rest.map(entry => selected(entry, context, 'Selected code: ' + escape(what(entry)), item.run)).join('')
          : context.slot(async () => item.kind === 'finding' && !item.run?.value ? note('Compared with your last commit.') + diff(await context.diff(file)) : runDiff(item.run, file, context))}`;
    }).join('') || (['question', 'gap'].includes(item.kind) ? '' : note('No files were named, so there is no diff to show.'))}
    ${review('item:' + item.id, item, item.kind === 'question' ? 'Your answer to the question' : ['scope', 'finding'].includes(item.kind) ? 'Your view of this' : 'Review of this report', {
      scope: 'One answer covers the same change in every run that lists it.',
      assessment: item.requirements.length ? 'Accepting leaves the requirement as it is. To change it, open the requirement and propose new wording.' : ''}[item.kind])}
    ${others.length ? `<h2>Other reports on these files</h2>${note('From the same thread. The reports do not say that they are linked.')}
      ${list(others.map(entry => itemRow(entry, project)))}` : ''}`;
}

function targetPage(id, context) {
  const {project} = context, entries = project.targets.filter(entry => entry.id === id);
  if (!entries.length) return;
  const reports = project.items.filter(item => item.files.some(file => entries.some(entry => entry.path === file.path && entry.worktree === file.worktree)));
  return `<h2>${escape(place(entries[0]))}</h2>
    ${entries.map(entry => selected(entry, context, 'Worktree ' + escape(entry.worktree))).join('')}
    ${reports.length ? `<h2>Reports that name this file</h2>${list(reports.map(item => itemRow(item, project)))}` : ''}`;
}

// Threads

const late = {failed: 'red', cancelled: 'amber', unknown: 'amber'};
const experiment = (entry, project) => `<h3>${escape(entry.title || entry.id)}</h3>
  <p>${mark(words(entry.state), late[entry.state])} ${entry.overdue ? mark('Overdue', 'amber') + ' No end was reported by the expected time.' : ''} ${how(entry.basis)}</p>
  ${facts([
    ['Result', entry.result ? escape(entry.result) : 'Not reported'],
    ['Started', when(entry.started_at)],
    ['Ended', entry.ended_at ? when(entry.ended_at) : 'Not reported'],
    ['Expected end', when(entry.expected_end)],
    ['Started from', entry.launched_from ? link(entry.launched_from, split(entry.launched_from).join(' ')) : 'Unknown'],
    ['Code version', entry.code_version?.value ? `${escape(entry.code_version.value)} ${how(entry.code_version.basis)}` : 'Unknown']])}`;

function eventRow(event, project) {
  const about = event.subject && event.summary ? escape(text({...event, summary: null}, project)) + '. ' : '';
  return `${when(event.at)} <span>${about}${escape(text(event, project))}
    <small>${escape([event.type.replaceAll('_', ' '), event.agent, event.role].filter(Boolean).join(' · '))} · ${basis(event.basis)}</small></span>`;
}

const refName = (ref, project) => {
  const [kind, id] = split(ref);
  return named(project[kind + 's'] ?? [], id);
};

function threadPage(id, {project}) {
  const thread = project.threads.find(entry => entry.id === id);
  if (!thread) return;
  const items = project.items.filter(item => item.thread === id), last = thread.last_update;
  const questions = items.filter(item => item.kind === 'question'), others = items.filter(item => item.kind !== 'question');
  const experiments = project.experiments.filter(entry => entry.thread === id), runs = project.runs.filter(run => run.thread === id);
  const events = Object.values(project.events).filter(event => event.thread === id)
    .sort((a, b) => Date.parse(a.at) - Date.parse(b.at) || a.seq - b.seq);
  const blocked = project.milestones.filter(entry => entry.state === 'blocked'
    && (thread.workstreams.includes(entry.workstream) || entry.blocked_by.some(cause => cause.ref === 'thread:' + id)));
  const waits = thread.waiting_on;
  return `<h2>${escape(thread.title || id)}</h2>
    <p>${mark(waits === 'you' ? 'Waiting on you' : words(thread.state), waits || ['waiting', 'blocked'].includes(thread.state) ? 'amber' : '')}
      ${how(thread.basis)} · Last update ${when(last?.at)}${last?.agent ? ` by ${escape(last.agent)}` : ''}</p>
    ${thread.out_of_order ? note('Some reports arrived out of order. The last one received counts.') : ''}
    ${facts([
      ['Open question', thread.question ? escape(thread.question) : 'None reported'],
      ['Waits for', waits && waits !== 'you' && link(waits, refName(waits, project))],
      ['Next action', thread.next_action ? escape(thread.next_action) : 'Not reported'],
      ['State', waits === 'you' && words(thread.state)],
      ['Workstreams', thread.workstreams.map(name => link('workstream:' + name, named(project.workstreams, name))).join(', ') || 'Unknown'],
      ['Contributors', escape(thread.contributors.join(', ')) || 'Unknown'],
      ['Runs', runs.map(run => `${link('run:' + run.id, run.task)}, started ${when(run.started)}, ${run.finished ? 'finished ' + when(run.finished) : 'not finished'}`).join('<br>') || 'None recorded']])}
    ${questions.map(item => review('item:' + item.id, item, item.summary === thread.question ? 'Your answer to the open question' : escape(item.summary))).join('')}
    ${blocked.length ? `<h2>Blocked milestones</h2>${list(blocked.map(entry => `${link('milestone:' + entry.id, entry.title || entry.id)} ${how(entry.basis)}
      ${entry.blocked_by.map(cause => `<div>Waits for ${link(cause.ref, refName(cause.ref, project))}${cause.reason ? ': ' + escape(cause.reason) : ''}</div>`).join('') || '<div>Reason not reported</div>'}`))}` : ''}
    ${experiments.length ? `<h2>Experiments</h2>${list(experiments.map(entry => experiment(entry, project)))}` : ''}
    ${others.length ? `<h2>Related reports</h2>${list(others.map(item => itemRow(item, project)))}` : ''}
    <h2>History</h2>${thread.state === 'done' ? note('This thread is done, so older reports may be left out.') : ''}
    ${events.length ? `<ol class="list events">${events.map(event => `<li>${eventRow(event, project)}</li>`).join('')}</ol>` : note('No reports to show.')}`;
}

// Requirements

function requirementPage(name, {project}) {
  const id = name.split('@')[0], entry = project.requirements.find(entry => entry.id === id);
  if (!entry) return;
  const {accepted, history, proposals} = entry;
  const citing = project.items.filter(item => item.requirements.some(ref => citation(ref, project).id === id));
  const cites = item => item.requirements.map(ref => citation(ref, project)).filter(found => found.id === id)
    .map(({problem, changed, said}) => problem ? ` ${escape(problem)}.` : changed ? ` Cites version ${said.version}, superseded.` : '').join('');
  const before = version => version == null ? 'before any version was accepted' : `for version ${version}`;
  return `<h2>${escape(id)}</h2>
    ${accepted ? `<blockquote>${escape(accepted.text)}</blockquote>
      <p>Version ${accepted.version}, ${words(entry.kind)}, accepted ${when(accepted.at)} ${how(accepted.basis)}</p>`
      : '<p class="empty">Nothing is accepted yet.</p>'}
    ${history.length > 1 ? `<h2>Earlier versions</h2>${list(history.slice(0, -1).reverse().map(old =>
      `Version ${old.version}: ${escape(old.text)}, accepted ${when(project.events[origin(old.sources.at(-1))]?.at)}`))}` : ''}
    ${proposals.length ? `<h2>Open proposals</h2>${note('Only you can accept or reject these.')}${proposals.map(proposal => `
      <form class="review" data-proposal="${escape(proposal.id)}"><h3>${escape(proposal.text)}</h3>
      <p>${words(proposal.kind)}, proposed by ${proposal.basis === 'human' ? 'you' : escape(proposal.agent || 'an unknown agent')}, ${when(proposal.at)} ${proposal.basis === 'human' ? '' : how(proposal.basis)}</p>
      ${proposal.outdated ? `<p>${mark('Outdated', 'amber')} This was written ${before(proposal.base_version)}. ${accepted ? `Version ${accepted.version} is accepted now` : 'That version is not accepted'}, so you can only reject it. To use this wording, propose it again below.</p>`
        : `<button value="accepted">Accept${accepted ? ` as version ${accepted.version + 1}` : ''}</button>`}
      <button class="plain" value="rejected">Reject</button></form>`).join('')}` : ''}
    <form class="review" data-propose="${escape(id)}"><h3>Propose a change</h3>
      <label>Kind <select name="kind">${['constraint', 'preference', 'acceptance'].map(kind =>
        `<option ${kind === entry.kind ? 'selected' : ''}>${kind}</option>`).join('')}</select></label>
      <label class="note">New wording <textarea name="text" required></textarea></label>
      <button>Save proposal</button>
      <p class="quiet">The accepted text stays until you accept the proposal. Nothing is sent to an agent.</p></form>
    ${citing.length ? `<h2>Reports that cite this requirement</h2>${list(citing.map(item => itemRow(item, project) + cites(item)))}` : ''}`;
}

const pages = {
  item: itemPage,
  target: targetPage,
  thread: threadPage,
  requirement: requirementPage,
  // The shell sends these here only if no thread is known.
  experiment(id, {project}) {
    const entry = project.experiments.find(entry => entry.id === id);
    return entry && `<h2>Experiment</h2>${experiment(entry, project)}${note('No thread was reported for it.')}`;
  },
  event(id, {project}) {
    const event = project.events[id];
    return event && `<h2>Report</h2><p>${eventRow(event, project)}</p>`;
  }
};
