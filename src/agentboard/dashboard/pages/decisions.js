// The decision ledger: what agents chose, why, and whether it fits what you agreed.
import {against, basis, citation, escape, text, when} from '/shared.js';

const id = ref => ref.slice(ref.indexOf(':') + 1);
const verdicts = {conflict: ['stop', 'Conflicts with'], unclear: ['wait', 'May not match'], consistent: ['fine', 'Matches']};
const standing = ({state, freshness}) => freshness === 'none' || state === 'pending' ? ['wait', 'Not reviewed'] : freshness !== 'current' ? ['wait', 'Changed since your review']
  : {accepted: ['fine', 'You accepted it'], dismissed: ['fine', 'You dismissed it'], 'revision requested': ['stop', 'You asked for a change']}[state];
const requirementKinds = {constraint: 'Constraint', preference: 'Preference', acceptance: 'Acceptance check'};
let filter = 'all';
let adding = null; // the requirement being typed, or null while the form is closed
let shown = []; // what the page was drawn with last

function agreed(ref, project) {
  const {id: name, label, known, said, now, problem, changed} = citation(ref, project);
  if (problem) return `${escape(problem)}.${known ? ` <button class="link" data-open="${escape('requirement:' + name)}">Open ${escape(name)}</button>` : ''}`;
  return `<button class="link" data-open="${escape('requirement:' + name)}">${escape(label)}</button> “${escape(said.text)}”${
    changed ? ` <span>Changed since: “${escape(now.text)}” (@${now.version})</span>` : ''}`;
}

function requirement({id: name, accepted, history, proposals}, project) {
  const open = label => `<button class="link" data-open="${escape('requirement:' + name)}">${label}</button>`, earlier = history.slice(0, -1).reverse();
  const at = version => when(project.events[id(version.sources.at(-1))]?.at);
  return `<li>${open(escape(name))} ${accepted ? `<b>${escape(accepted.text)}</b> <small>Version ${accepted.version}, accepted ${when(accepted.at)}</small>` : '<span>Nothing accepted yet</span>'}
    ${proposals.map(proposal => `<p><em>${proposal.outdated ? 'Outdated proposal' : 'Waiting for your approval'}</em> “${escape(proposal.text)}”
      <small>from ${proposal.basis === 'human' ? 'you' : escape(proposal.agent || 'an unknown agent')}, ${when(proposal.at)}</small> ${open('Decide')}</p>`).join('')}
    ${earlier.length ? `<details data-earlier="${escape(name)}"><summary>${earlier.length} earlier ${earlier.length === 1 ? 'version' : 'versions'}</summary>
      <ul>${earlier.map(old => `<li>“${escape(old.text)}” <small>Version ${old.version}, accepted ${at(old)}</small></li>`).join('')}</ul></details>` : ''}</li>`;
}

// Rules the user wrote in the repository. A result names its evidence, and an unknown one accuses nobody.
const results = {followed: 'Followed', mismatch: '<em>Possible mismatch</em>', unknown: 'Not enough evidence'};
function outcome({run, result, detail, basis: known, ref}, project) {
  const link = {skills: 'Skills', tests: 'Tests'}[ref], task = project.runs.find(other => other.id === run)?.task ?? run;
  return `<p>${results[result] ?? results.unknown} <span>in</span> <button class="link" data-open="${escape('run:' + run)}">${escape(task)}</button>
    <small>${escape(detail)}${known === 'unknown' ? '' : ` (${escape(basis(known))})`}. ${link ? `<a href="/#${ref}">See ${link}</a>` : ref.startsWith('item:') ? `<button class="link" data-open="${escape(ref)}">See the evidence</button>` : ''}</small></p>`;
}

function rule({text: words, when: place, skill, tests, runs}, index, project) {
  const recent = runs.slice(0, 3), older = runs.slice(3), odd = older.filter(run => run.result === 'mismatch').length;
  return `<li><b>${escape(words)}</b> <small><code>${escape(place)}</code> ${skill ? `needs the skill ${escape(skill)} first` : `needs a change in <code>${escape(tests)}</code> or a measured test`}</small>
    <div>${recent.map(run => outcome(run, project)).join('') || '<p class="fine">No run has changed a matching file.</p>'}</div>
    ${older.length ? `<details data-earlier="rule-${index}"><summary>${older.length} earlier ${older.length === 1 ? 'run' : 'runs'}${odd ? `, ${odd} with a possible mismatch` : ''}</summary>${older.map(run => outcome(run, project)).join('')}</details>` : ''}</li>`;
}

function projectRules(project) {
  const {file, worktree, problem, changed_by: changed, rules} = project.rules;
  if (!rules.length && !problem && !changed.length) return '';
  const tasks = changed.map(run => `<button class="link" data-open="${escape('run:' + run)}">${escape(project.runs.find(other => other.id === run)?.task ?? run)}</button>`);
  return `<section class="agreed"><h3>Your project rules</h3>
    ${problem ? `<p class="warn">${escape(problem)}.</p>` : ''}
    ${tasks.length ? `<p class="warn">${escape(file)} changed during ${tasks.slice(0, 3).join(', ')}${tasks.length > 3 ? ` and ${tasks.length - 3} more` : ''}. Who changed it is not known, so check that no rule was weakened.</p>` : ''}
    ${rules.length ? `<ul>${rules.map((entry, index) => rule(entry, index, project)).join('')}</ul>
    <p class="fine">From ${escape(file)}${worktree === 'main' ? '' : ` in ${escape(worktree)}`} as it is now, compared with every run that changed a matching file. A missing report is never counted as a mismatch.</p>` : ''}</section>`;
}

// The number is the next free one. If another page took it, the server refuses and the text stays here.
function addition(next) {
  if (!adding) return '<button class="link" data-add="open">Add a requirement</button>';
  return `<form data-create="requirement"><label class="note">What should always hold? <textarea name="text" required>\n${escape(adding.text)}</textarea></label>
    <label>Kind <select name="kind">${Object.entries(requirementKinds).map(([value, label]) =>
      `<option value="${value}" ${value === adding.kind ? 'selected' : ''}>${label}</option>`).join('')}</select></label>
    <button>Save as proposal</button><button type="button" class="plain" data-add="close">Cancel</button>
    <p class="fine">It becomes ${escape(next)} and counts as agreed only after you accept it. Nothing is sent to an agent.</p></form>`;
}

function entry(item, project) {
  const event = project.events[item.id] ?? {}, judged = project.items.filter(other => other.kind === 'assessment' && other.about.includes('event:' + item.id));
  const checks = item.kind === 'assessment' ? [item] : judged, [tone, mine] = standing((judged[0] ?? item).review);
  const thread = project.threads.find(other => other.id === item.thread);
  const cited = [...new Set([...item.requirements, ...judged.flatMap(other => other.requirements)])];
  return `<li><div class="who"><b>${escape(event.agent ?? 'Unknown agent')}</b>${when(event.at, true)}${thread ? `<span>${escape(thread.title || thread.id)}</span>` : ''}</div>
    <div class="what"><h3><button class="link" data-open="${escape('item:' + (judged[0] ?? item).id)}">${escape(item.summary)}</button></h3>
      ${item.kind === 'decision' ? `<p>${event.reason ? `<span>Why</span> ${escape(event.reason)}` : '<span>No reason was reported</span>'}</p>` : ''}
      ${event.alternatives?.length ? `<p><span>Not chosen</span> ${escape(event.alternatives.join('; '))}</p>` : ''}
      ${item.files.length ? `<p><span>Files</span> ${escape(item.files.map(file => file.path).join(', '))}</p>` : ''}</div>
    <div class="fit">${checks.map(check => { const [kind, words] = verdicts[check.verdict] ?? verdicts.unclear;
      return `<p class="${kind}"><b>${words} ${against(check, project)}</b></p>`; }).join('') || '<p><span>Not compared with any requirement</span></p>'}
      ${cited.map(ref => `<p>${agreed(ref, project)}</p>`).join('')}</div>
    <p class="mine ${tone}"><b>${mine}</b></p></li>`;
}

export function render(root, project, actions) {
  shown = [root, project, actions];
  const judged = new Set(project.items.filter(item => item.kind === 'assessment').flatMap(item => item.about.map(id)));
  // An assessment that names no decision stands for itself.
  const all = project.items.filter(item => item.kind === 'decision' || item.kind === 'assessment' && !item.about.some(ref => project.items.some(other => 'event:' + other.id === ref)));
  const waits = item => { const check = project.items.find(other => other.kind === 'assessment' && other.about.includes('event:' + item.id)) ?? item; return standing(check.review)[0] !== 'fine'; };
  const listed = filter === 'all' ? all : all.filter(waits), {requirements} = project;
  root.innerHTML = `<div class="wide"><div class="title"><h2>Decisions</h2><p>What agents chose, why, and whether it fits what you agreed. Reasons are the agents’ own words.</p>
      <div class="pick" role="group" aria-label="Show">${[['all', `All ${all.length}`], ['open', `To review ${all.filter(waits).length}`]].map(([name, label]) => `<button data-filter="${name}" aria-pressed="${filter === name}">${label}</button>`).join('')}</div></div>
    <section class="agreed"><h3>What you agreed</h3>${requirements.length ? `<ul>${requirements.map(entry => requirement(entry, project)).join('')}</ul>`
      : '<p class="fine">Write down what must stay true, such as “Keep SGD”, so each decision can be compared with it.</p>'}${addition(project.next_requirement)}</section>
    ${projectRules(project)}
    ${listed.length ? `<ol class="ledger">${listed.map(item => entry(item, project)).join('')}</ol>` : `<p class="fine">${all.length ? 'You have reviewed every decision.' : 'No agent has reported a decision yet. Run <code>agentboard setup</code> to connect your agent.'}</p>`}</div>`;
  root.onclick = event => {
    const control = event.target.closest('[data-open], [data-filter], [data-add]');
    if (control?.dataset.open) return actions.open(control.dataset.open);
    if (control?.dataset.filter) { filter = control.dataset.filter; render(root, project, actions); root.querySelector(`[data-filter="${filter}"]`).focus(); }
    if (control?.dataset.add) {
      adding = control.dataset.add === 'open' ? {text: '', kind: 'constraint'} : null;
      render(root, project, actions);
      root.querySelector(adding ? '[data-create] textarea' : '[data-add]').focus();
    }
  };
  root.oninput = event => { if (adding && event.target.closest('[data-create]')) adding[event.target.name] = event.target.value; };
  root.onsubmit = async event => {
    event.preventDefault();
    const name = project.next_requirement;
    try { await actions.propose({requirement: name, new: true, kind: adding.kind, text: adding.text, base_version: null}); }
    catch { return; } // the shell shows the reason, and the text stays
    adding = null;
    render(...shown);
    root.querySelector(`[data-open="${CSS.escape('requirement:' + name)}"]`)?.focus();
  };
}
