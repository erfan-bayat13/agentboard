// The decision ledger: what agents chose, why, and whether it fits what you agreed.
import {escape, text, when} from '/shared.js';

const id = ref => ref.slice(ref.indexOf(':') + 1);
const verdicts = {conflict: ['stop', 'Conflicts with'], unclear: ['wait', 'May not match'], consistent: ['fine', 'Matches']};
const standing = ({state, freshness}) => freshness === 'none' || state === 'pending' ? ['wait', 'Not reviewed'] : freshness !== 'current' ? ['wait', 'Changed since your review']
  : {accepted: ['fine', 'You accepted it'], dismissed: ['fine', 'You dismissed it'], 'revision requested': ['stop', 'You asked for a change']}[state];
let filter = 'all';

function agreed(ref, project) {
  const [name, version] = id(ref).split('@'), entry = project.requirements.find(other => other.id === name);
  const said = entry?.history.find(other => String(other.version) === version) ?? entry?.accepted;
  return `<button class="link" data-open="${escape('requirement:' + name)}">${escape(name)}</button>${said ? ` “${escape(said.text)}”` : ''}`;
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
      return `<p class="${kind}"><b>${words} ${check.requirements.length ? 'what you agreed' : 'the request'}</b></p>`; }).join('') || '<p><span>Not compared with any requirement</span></p>'}
      ${cited.map(ref => `<p>${agreed(ref, project)}</p>`).join('')}</div>
    <p class="mine ${tone}"><b>${mine}</b></p></li>`;
}

export function render(root, project, actions) {
  const judged = new Set(project.items.filter(item => item.kind === 'assessment').flatMap(item => item.about.map(id)));
  // An assessment that names no decision stands for itself.
  const all = project.items.filter(item => item.kind === 'decision' || item.kind === 'assessment' && !item.about.some(ref => project.items.some(other => 'event:' + other.id === ref)));
  const waits = item => { const check = project.items.find(other => other.kind === 'assessment' && other.about.includes('event:' + item.id)) ?? item; return standing(check.review)[0] !== 'fine'; };
  const shown = filter === 'all' ? all : all.filter(waits), {requirements} = project;
  root.innerHTML = `<div class="wide"><div class="title"><h2>Decisions</h2><p>What agents chose, why, and whether it fits what you agreed. Reasons are the agents’ own words.</p>
      <div class="pick" role="group" aria-label="Show">${[['all', `All ${all.length}`], ['open', `To review ${all.filter(waits).length}`]].map(([name, label]) => `<button data-filter="${name}" aria-pressed="${filter === name}">${label}</button>`).join('')}</div></div>
    <section class="agreed"><h3>What you agreed</h3>${requirements.length ? `<ul>${requirements.map(entry => `<li><button class="link" data-open="${escape('requirement:' + entry.id)}">${escape(entry.id)}</button>
      ${entry.accepted ? `<b>${escape(entry.accepted.text)}</b>` : '<span>Nothing accepted yet</span>'}${entry.proposals.length ? `<em>${entry.proposals.length} waiting for your approval</em>` : ''}</li>`).join('')}</ul>` : '<p class="fine">No requirement is recorded. An agent can propose one, and only you can accept it.</p>'}</section>
    ${shown.length ? `<ol class="ledger">${shown.map(item => entry(item, project)).join('')}</ol>` : `<p class="fine">${all.length ? 'You have reviewed every decision.' : 'No agent has reported a decision yet. Run <code>agentboard init</code> for instructions to give your agent.'}</p>`}</div>`;
  root.onclick = event => {
    const control = event.target.closest('[data-open], [data-filter]');
    if (control?.dataset.open) return actions.open(control.dataset.open);
    if (control) { filter = control.dataset.filter; render(root, project, actions); root.querySelector(`[data-filter="${filter}"]`).focus(); }
  };
}
