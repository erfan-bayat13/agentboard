// Skills: which guidance an agent loaded, when, and whether that was before it edited the code.
import {escape, when} from '/shared.js';
import {count, tipped} from '/pages/charts.js';

const names = paths => paths.map(path => `<b>${escape(path)}</b>`).join(', ');
const clock = at => new Date(at).toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'});

// One session on a line: the skill, and each file at its first edit that the hook saw.
function strip(use) {
  if (!use.edits.length) return '';
  const marks = [{at: use.at, skill: true, tip: `${use.skill} loaded`}, ...use.edits.map(edit => ({at: edit.at, late: use.late.includes(edit.path), tip: `${edit.path}, first edit seen`}))]
    .sort((a, b) => Date.parse(a.at) - Date.parse(b.at));
  const from = Date.parse(marks[0].at), span = Date.parse(marks.at(-1).at) - from || 1, x = mark => 14 + (Date.parse(mark.at) - from) / span * 572;
  const own = marks.find(mark => mark.skill);
  return `<figure class="strip"><svg viewBox="0 0 600 40" role="group" aria-label="Order of skill and edits"><path class="late" d="M14 20H${x(own).toFixed(1)}"/><path class="ready" d="M${x(own).toFixed(1)} 20H586"/>
    ${marks.map(mark => `<g transform="translate(${x(mark).toFixed(1)} 20)" class="${mark.skill ? 'skill' : mark.late ? 'late' : 'ready'}" ${tipped(`${mark.tip}\n${clock(mark.at)}`)}><circle class="hit" r="14"/>${mark.skill ? '<rect x="-7" y="-7" width="14" height="14" rx="2" transform="rotate(45)"/>' : '<circle r="6"/>'}</g>`).join('')}</svg>
    <figcaption><span>${clock(marks[0].at)}</span><span>${clock(marks.at(-1).at)}</span></figcaption></figure>`;
}

const short = paths => names(paths.slice(0, 5)) + (paths.length > 5 ? ` and ${paths.length - 5} more` : '');

// The headline never says more than was seen. `unseen` is null if that cannot be told.
function verdict({basis, late, ready, unseen}) {
  if (basis !== 'observed') return late.length ? ['wait', `Reported as loaded ${ready.length ? 'after some files' : 'after the file'} had changed`]
    : ready.length ? ['fine', 'Reported before the file changed'] : ['none', 'Reported, order unknown'];
  if (late.length) return ['wait', ready.length ? 'Loaded between the edits that were seen' : 'Loaded after edits were seen'];
  if (ready.length) return [unseen?.length ? 'none' : 'fine', `Loaded before the edits that were seen${unseen?.length ? ', the rest is unknown' : ''}`];
  return ['none', unseen?.length ? 'Order unknown' : 'Loaded, no edits seen'];
}

function entry(use, project) {
  const thread = project.threads.find(other => other.id === use.thread), seen = use.basis === 'observed', unseen = use.unseen ?? [];
  const [tone, words] = verdict(use), edit = seen ? 'the first seen edit of ' : '';
  return `<li><div class="who"><b>${escape(use.skill)}</b><span>${escape(use.agent ?? 'Unknown agent')}, ${when(use.at, true)}</span>${thread ? `<span>${escape(thread.title || thread.id)}</span>` : ''}</div>
    <div class="what"><p class="${tone}"><b>${words}</b></p>
      ${use.late.length ? `<p>Too late for ${edit}${names(use.late)}</p>` : ''}${use.ready.length ? `<p>In time for ${edit}${names(use.ready)}</p>` : ''}${use.unknown.length ? `<p>No order known for ${short(use.unknown)}</p>` : ''}
      ${unseen.length ? `<p>${count(unseen.length, 'file')} changed in ways the hook could not see, so the order is unknown: ${short(unseen)}</p>` : ''}
      <small>${seen ? `Load seen by the agent’s tool hook${use.unseen ? '' : `. Whether other files changed is unknown${use.run ? '' : ', because no single task was open then'}`}` : `Reported by the agent${use.late.length || use.ready.length ? '. The order is worked out from file changes' : ''}`}</small></div>
    <div>${strip(use)}</div></li>`;
}

export function render(root, project) {
  const {skill_log: log, available_skills: available} = project, used = new Set(log.map(use => use.skill.split(':').at(-1)));
  const gaps = project.items.filter(item => item.kind === 'gap'), idle = available.filter(name => !used.has(name) && !gaps.some(item => item.summary.endsWith(' ' + name))), seen = log.some(use => use.basis === 'observed');
  const late = log.filter(use => use.late.length).length;
  root.innerHTML = `<div class="wide"><div class="title"><h2>Skills</h2><p>${log.length ? `${count(used.size, 'skill')} loaded.${late ? ` ${late === log.length ? (late === 1 ? 'It was' : 'All were') : `${late} of ${log.length} ${late === 1 ? 'was' : 'were'}`} loaded after code had already changed.` : ''}` : 'No skill use is known yet.'} Loading a skill does not prove the agent followed it.</p></div>
    ${log.length ? `<section><h3>When they were loaded</h3><ol class="uses">${log.map(use => entry(use, project)).join('')}</ol>
      ${log.some(use => use.edits.length) ? '<ul class="key"><li><i class="skill"></i>skill loaded</li><li><i class="late"></i>first edit seen before it</li><li><i class="ready"></i>first edit seen after it</li></ul>' : ''}</section>` : ''}
    ${gaps.length ? `<section><h3>Expected, but not seen</h3><ul class="plain">${gaps.map(item => `<li>${escape(item.summary)}</li>`).join('')}</ul></section>` : ''}
    ${idle.length ? `<section><h3>In this repository, but not seen in use</h3><p>${names(idle)}</p></section>` : ''}
    <section><details data-more="hook" ${seen || log.length ? '' : 'open'}><summary>${seen ? 'How this is recorded' : 'Record skills automatically'}</summary>
      <p>An agent’s tool hook can tell AgentBoard which skills were loaded and when an edit tool first changed each file. It does not see files changed by shell commands, scripts or by hand, so a file may have changed earlier than its first seen edit. No model is needed, and no prompt, command or file content is stored. For Claude Code, <code>agentboard setup</code> turns it on.</p>
      <p class="fine">Codex has a similar hook. Use the command <code>agentboard hook --agent codex</code> there. Without a hook, agents can report skills themselves.</p></details></section></div>`;
}
