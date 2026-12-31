// Code: which files changed, by how much, and what the fixed rules noticed.
import {escape} from '/shared.js';
import {place} from '/overview/overview.js';
import {count, number} from '/pages/charts.js';
import {click, findings} from '/pages/findings.js';

const folder = path => path.includes('/') ? path.slice(0, path.lastIndexOf('/')) : 'Top folder';
const size = file => (file.added ?? 0) + (file.removed ?? 0);

function row(file, most, project) {
  const target = project.targets.find(entry => entry.path === file.path && entry.worktree === file.worktree), width = value => ((value ?? 0) / most * 100).toFixed(1);
  const tags = [target && `<em>Critical: ${escape(place(target))}</em>`, file.tags.includes('manifest') && '<em>Dependencies</em>', file.tags.includes('outside scope') && '<em>Outside the agreed scope</em>'].filter(Boolean);
  return `<li><details data-file="${escape(`${file.worktree}\n${file.path}`)}"><summary><span class="file"><b>${escape(file.path.split('/').at(-1))}</b>${file.status === 'modified' ? '' : ` <small>${escape(file.status)}</small>`} ${tags.join(' ')}
        ${file.functions?.length ? `<small class="functions">${escape(file.functions.slice(0, 5).map(name => name + '()').join(', '))}${file.functions.length > 5 ? ` and ${file.functions.length - 5} more` : ''}</small>` : ''}</span>
      <svg viewBox="0 0 100 10" preserveAspectRatio="none" aria-hidden="true"><rect class="more" width="${width(file.added)}" height="10"/><rect class="less" x="${width(file.added)}" width="${width(file.removed)}" height="10"/></svg>
      <span class="sum">${file.added == null ? 'no preview' : `<i class="plus">+${number(file.added)}</i> <i class="minus">−${number(file.removed)}</i>`}</span></summary>
    <div class="diff"><p class="fine">Loading the change…</p></div></details></li>`;
}

const diff = file => file?.diff ? `<pre tabindex="0" role="region" aria-label="Changed lines">${file.diff.split('\n').slice(2).map(line =>
  `<span class="${{'+': 'plus', '-': 'minus', '@': 'hunk'}[line[0]] ?? ''}">${escape(line) || ' '}</span>`).join('')}</pre>` : `<p class="fine">${escape(file?.note ?? 'There is no text to compare. The file is binary, too large, or only its mode changed.')}</p>`;

let current;
const listening = new WeakSet();
async function show(event) {
  const box = event.target, {project, actions} = current;
  if (!box.open || !box.dataset?.file || box.dataset.loaded) return;
  box.dataset.loaded = 'yes';
  const [worktree, path] = box.dataset.file.split('\n'), file = project.code.files.find(entry => entry.path === path && entry.worktree === worktree);
  let html;
  try { html = diff(file.run ? (await actions.run(file.run)).files.find(entry => entry.path === path) : await actions.diff(worktree, path)); }
  catch (error) { delete box.dataset.loaded; html = `<p class="fine">Could not load the change. ${escape(error.message)}</p>`; }
  box.querySelector('.diff').innerHTML = html;
}

export function render(root, project, actions) {
  current = {project, actions};
  if (!listening.has(root)) { root.addEventListener('toggle', show, true); listening.add(root); }
  const {files, since_commit: commit} = project.code, trees = new Set(files.map(file => file.worktree)), most = Math.max(...files.map(size), 1);
  const groups = new Map();
  for (const file of [...files].sort((a, b) => size(b) - size(a))) {
    const name = folder(file.path) + (trees.size > 1 ? `, worktree ${file.worktree}` : '');
    groups.set(name, [...groups.get(name) ?? [], file]);
  }
  const sum = name => files.reduce((total, file) => total + (file[name] ?? 0), 0);
  const uncounted = files.filter(file => file.added == null).length;
  const hidden = project.code.left_out.map(entry => `${count(entry.files, 'file')} left out by .agentboardignore${project.code.left_out.length > 1 ? ` in worktree ${entry.worktree}` : ''}`).join(', ');
  root.innerHTML = `<div class="wide"><div class="title"><h2>Code</h2><p>${files.length ? `${count(files.length, 'file')} changed, ${number(sum('added'))} lines added and ${number(sum('removed'))} removed${uncounted ? `, not counting ${count(uncounted, 'file')} without a preview` : ''}. ${
      commit && !project.runs.length ? 'Compared with your last commit.' : 'Each file is compared with the start of the last run that changed it.'}` : hidden ? 'Nothing else has changed.' : 'Nothing has changed.'}</p>${hidden ? `<p class="fine">${escape(hidden)}. Changes there are not shown.</p>` : ''}</div>
    <section><h3>Worth a look</h3>${findings(project, false, files.length ? 'The rules found nothing to point out. They check Python structure, dependencies and silenced checkers, not whether the code is right.' : 'No changes to check.')}
      ${project.items.some(item => item.kind === 'finding' && !item.about_tests) ? '<p class="fine">Found by fixed rules, without a language model. Each one may be on purpose.</p>' : ''}</section>
    ${files.length ? `<section><h3>What changed</h3>${[...groups].map(([name, entries]) => `<div class="folder"><h4>${escape(name)}</h4><ul class="files">${entries.map(file => row(file, most, project)).join('')}</ul></div>`).join('')}</section>` : ''}</div>`;
  root.onclick = event => click(event, project, actions);
}
