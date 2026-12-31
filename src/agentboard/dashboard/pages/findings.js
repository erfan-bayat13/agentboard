// Findings: what the fixed rules noticed. Shown on the Code and the Tests page.
import {escape, seen} from '/shared.js';

const answers = {accepted: 'You accepted this', dismissed: 'You dismissed this', 'revision requested': 'You asked for a fix'};
export const settled = item => item.review.freshness === 'current' && ['accepted', 'dismissed'].includes(item.review.state);
export const open = (project, tests) => project.items.filter(item => item.kind === 'finding' && item.about_tests === tests && !settled(item));

function row(item, project) {
  const file = item.files[0], thread = project.threads.find(entry => entry.id === item.thread), reviewed = item.review.freshness === 'current' && answers[item.review.state];
  return `<li class="${settled(item) ? 'settled' : ''}"><div><b>${escape(item.label)}</b><p>${escape(item.summary)}</p>
    <small>${escape(file.path)}${item.line ? ', line ' + item.line : ''}${thread ? `, ${escape(thread.title || thread.id)}` : ''}${reviewed ? `. ${reviewed}` : ''}</small></div>
    <div class="act"><button data-open="${escape('item:' + item.id)}">Look at the code</button>${settled(item) ? '' : `<button class="quietly" data-dismiss="${escape(item.id)}">Dismiss</button>`}</div></li>`;
}

export function findings(project, tests, none) {
  const all = project.items.filter(item => item.kind === 'finding' && item.about_tests === tests);
  const now = all.filter(item => !settled(item)), before = all.filter(settled);
  return `${now.length ? `<ul class="findings">${now.map(item => row(item, project)).join('')}</ul>` : `<p class="fine">${none}</p>`}
    ${before.length ? `<details data-more="settled"><summary>${before.length} already settled</summary><ul class="findings">${before.map(item => row(item, project)).join('')}</ul></details>` : ''}`;
}

export function click(event, project, actions) {
  const control = event.target.closest('[data-open], [data-dismiss]');
  if (control?.dataset.open) return actions.open(control.dataset.open);
  const item = control && project.items.find(entry => entry.id === control.dataset.dismiss);
  if (item) actions.review({item: item.id, version: item.version, seen: seen(item), state: 'dismissed', note: ''}).catch(() => {});
}
