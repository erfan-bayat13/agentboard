// Evidence: what changed in the code, where the tokens went, what was tested.
import {escape, when} from '/shared.js';
import {agents} from '/overview/timeline.js';
import {place} from '/overview/overview.js';

const number = value => value == null ? 'unknown' : value.toLocaleString();
const compact = value => value >= 10000 ? (value / 1000).toFixed(1).replace('.0', '') + 'K' : number(value);
const by = (a, b) => b.value - a.value;

// Parts of one whole. The parts are listed beside it with their amounts.
function donut(parts, total) {
  const r = 58, round = 2 * Math.PI * r;
  let from = 0;
  return `<svg class="donut" viewBox="-76 -76 152 152" role="img" aria-label="${escape(parts.map(part => `${part.name} ${number(part.value)}`).join(', '))}">${parts.map((part, index) => {
    const size = part.value / total * round, gap = parts.length > 1 ? 3 : 0, at = from;
    from += size;
    return `<circle class="p${Math.min(index, 4)}" r="${r}" data-tip="${escape(`${part.name}\n${number(part.value)} tokens, ${Math.round(part.value / total * 100)}%`)}" stroke-dasharray="${Math.max(size - gap, 1).toFixed(1)} ${round.toFixed(1)}" stroke-dashoffset="${(-at).toFixed(1)}"/>`;
  }).join('')}<text class="sum" y="3" text-anchor="middle">${compact(total)}</text><text y="21" text-anchor="middle">tokens</text></svg>`;
}

function tokens(project) {
  const {total, by_phase: phases, by_agent: people} = project.tokens, colors = agents(project);
  if (total.value == null) return '';
  const parts = [...phases].sort(by).map(part => ({...part, name: part.key ? part.key[0].toUpperCase() + part.key.slice(1) : 'No phase given'}));
  const most = Math.max(...people.map(entry => entry.value ?? 0), 1);
  return `<section><h3>Where the tokens went</h3><div class="split">${total.value ? donut(parts.filter(part => part.value), total.value) : '<p>0 tokens reported</p>'}
    <ul class="key">${parts.map((part, index) => `<li><i class="p${Math.min(index, 4)}"></i>${escape(part.name)}<b>${number(part.value)}</b></li>`).join('')}</ul></div>
    <ul class="bars">${[...people].sort(by).map(entry => `<li><span>${escape(entry.key ?? 'No agent given')}</span><svg class="${colors.get(entry.key) ?? 'a0'}" viewBox="0 0 100 10" preserveAspectRatio="none" aria-hidden="true"><rect width="${((entry.value ?? 0) / most * 100).toFixed(1)}" height="10"/></svg><b>${number(entry.value)}</b></li>`).join('')}</ul>
    <p class="fine">Reported by the agents. Agents that report nothing are missing here.</p></section>`;
}

// Files that changed, with lines added and removed. The counts come from the latest run that touched each file.
async function files(project, actions) {
  const wanted = project.visit ? project.changes.files.filter(file => file.path !== null) : null, runs = project.runs.slice(0, 6), found = new Map();
  for (const run of await Promise.all(runs.map(run => actions.run(run.id).then(data => ({...data, id: run.id, tree: run.worktree}), () => null))))
    for (const file of run?.files ?? []) if (!found.has(run.tree + ' ' + file.path)) found.set(run.tree + ' ' + file.path, {...file, run: run.id, worktree: run.tree});
  const rows = (wanted?.map(file => ({...file, ...found.get(file.worktree + ' ' + file.path), status: file.status})) ?? [...found.values()])
    .sort((a, b) => (b.added ?? 0) + (b.removed ?? 0) - (a.added ?? 0) - (a.removed ?? 0));
  if (!rows.length) return '<p class="fine">No files changed.</p>';
  const most = Math.max(...rows.map(file => (file.added ?? 0) + (file.removed ?? 0)), 1), width = value => (value ?? 0) / most * 100;
  const row = file => {
    const target = project.targets.find(entry => entry.path === file.path && entry.worktree === file.worktree), ref = target ? 'target:' + target.id : file.run && 'run:' + file.run;
    const name = `<b>${escape(file.path.split('/').at(-1))}</b> <small>${escape(file.path.split('/').slice(0, -1).join('/'))}</small>`;
    return `<li>${ref ? `<button class="link" data-open="${escape(ref)}">${name}</button>` : `<span>${name}</span>`}
      <svg viewBox="0 0 100 10" preserveAspectRatio="none" aria-hidden="true"><rect class="more" width="${width(file.added).toFixed(1)}" height="10"/><rect class="less" x="${(width(file.added) + (file.added && file.removed ? .6 : 0)).toFixed(1)}" width="${width(file.removed).toFixed(1)}" height="10"/></svg>
      <span class="sum">${file.added == null ? escape(file.status) : [file.added && `<i class="plus">+${file.added}</i>`, file.removed && `<i class="minus">−${file.removed}</i>`].filter(Boolean).join(' ')}</span>
      ${target ? `<small class="critical">Critical: ${escape(place(target))}</small>` : file.functions?.length ? `<small>${escape(file.functions.map(name => name + '()').join(', '))}</small>` : `<small>${escape(file.status)}</small>`}</li>`;
  };
  return `<ul class="files">${rows.slice(0, 8).map(row).join('')}</ul>${rows.length > 8 ? `<details data-more="files"><summary>${rows.length - 8} more files</summary><ul class="files">${rows.slice(8).map(row).join('')}</ul></details>` : ''}`;
}

const icon = outcome => `<svg class="${escape(outcome ?? 'none')}" width="20" height="20" viewBox="-10 -10 20 20" aria-hidden="true"><circle r="9"/>${
  outcome === 'passed' ? '<path d="m-3.8.2 2.7 2.8 5-6"/>' : outcome === 'failed' ? '<path d="m-3.2-3.2 6.4 6.4m0-6.4-6.4 6.4"/>' : '<path d="M-3.5 0h7"/>'}</svg>`;
const order = {before: 'before the first change to', after: 'only after the first change to'};

function checks(project) {
  const {reports, changed_files: changed, coverage} = project.tests;
  if (!reports.length && !changed.length && !project.skills.length) return '';
  const thread = id => project.threads.find(entry => entry.id === id)?.title || id;
  return `<section><h3>What was checked</h3><ul class="checks">${[...reports].reverse().slice(0, 6).map(report => `<li>${icon(report.outcome.value)}<div><b>${escape(report.behaviors.join(', ') || report.summary)}</b>
      ${report.behaviors.length ? `<span>${escape(report.summary)}</span>` : '<span>Not linked to any behavior</span>'}
      <small>${escape([report.outcome.value ? `${report.outcome.value}, as reported` : 'outcome unknown', report.thread && thread(report.thread), when(report.at, true)].filter(Boolean).join(', '))}</small></div></li>`).join('')}
    ${changed.filter(file => file.assertions_changed.value).map(file => `<li>${icon('failed')}<div><b>Assertions changed in ${escape(file.path)}</b><span>${file.after_failure.value ? 'After a reported failure. Worth a look.' : file.after_failure.value === false ? 'Before any reported failure.' : 'Unknown whether this was after a failure.'}</span></div></li>`).join('')}</ul>
    ${project.skills.map(skill => `<p>Skill <b>${escape(skill.skill)}</b>: ${skill.uses.filter(use => use.path && order[use.timing.value]).map(use => `loaded ${order[use.timing.value]} ${escape(use.path)}`).join(', ') || 'unknown when it was loaded'}.</p>`).join('')}
    <p class="fine">${coverage.value == null ? 'Test coverage is unknown.' : `Coverage: ${escape(coverage.value)}.`} Results are what agents reported.</p></section>`;
}

export async function render(root, project, actions) {
  root.innerHTML = `<div class="wide"><h2>Evidence</h2><div class="charts"><section><h3>What changed in the code</h3><div data-files><p class="fine">Loading…</p></div></section>${tokens(project)}${checks(project)}</div></div>`;
  root.onclick = event => {
    const control = event.target.closest('[data-open]');
    if (control) actions.open(control.dataset.open);
  };
  const box = root.querySelector('[data-files]'), html = await files(project, actions);
  if (box?.isConnected) box.innerHTML = html;
}
