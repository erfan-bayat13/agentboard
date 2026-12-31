// Placeholder until U2 replaces it.
import {basis, escape, text, when} from '/shared.js';

const label = state => state ? escape(state.replaceAll('_', ' ')) : 'unknown';

export function render(root, project, actions) {
  const {workstreams, milestones, changes, coordinator, threads, runs} = project;
  const waiting = [...project.items, ...project.targets].filter(entry => entry.needs_you);
  const next = id => milestones.find(entry => entry.id === id)?.title || 'No open milestone';
  root.innerHTML = `${workstreams.length ? `<h2>Workstreams</h2><ul class="streams">${workstreams.map(entry => `
      <li tabindex="-1" data-ref="workstream:${escape(entry.id)}"><strong>${escape(entry.title || entry.id)}</strong>
      <span>${entry.done} of ${entry.total} milestones</span>
      <span><span class="status ${entry.state.value === 'active' ? '' : 'amber'}">${label(entry.state.value)}</span> <small>${basis(entry.state.basis)}</small></span>
      <span>${escape(next(entry.next_milestone))}</span></li>`).join('')}</ul>`
    : runs.length ? `<h2>Current work</h2><p>${escape(runs[0].task)}, started ${when(runs[0].started)}</p>` : ''}
    <div class="columns"><section><h2>Needs you (${waiting.length})</h2>${waiting.map(entry => {
      const ref = entry.kind === 'question' && entry.thread ? 'thread:' + entry.thread
        : (project.items.includes(entry) ? 'item:' : 'target:') + entry.id;
      return `<article><h3>${escape(entry.summary || entry.path)}</h3><button data-open="${escape(ref)}">Open</button></article>`;
    }).join('') || '<p class="empty">Nothing needs your decision.</p>'}</section>
    <section><h2>Since last visit</h2>${project.visit ? `<ul class="list">${changes.events.map(ref => {
      const event = project.events[ref.slice(6)];
      return `<li>${when(event?.at)} ${escape(text(event, project))} <small>${basis(event?.basis)}</small></li>`;
    }).join('')}${changes.files.map(file => `<li>${escape(file.path)} ${escape(file.status)} <small>${basis(file.basis)}</small></li>`).join('')
      || '<li>No changes.</li>'}</ul>` : '<p class="empty">First visit. Changes appear here after you mark the page as seen.</p>'}</section></div>
    ${coordinator || threads.length ? `<h2>Briefings</h2>${coordinator ? `<p>${escape(coordinator.agent)}, ${when(coordinator.at)}: ${escape(coordinator.summary)}</p>` : ''}
      <ul class="list">${threads.map(entry => `<li><button data-open="thread:${escape(entry.id)}">${escape(entry.title || entry.id)}</button> ${label(entry.state)}</li>`).join('')}</ul>` : ''}`;
  root.onclick = event => {
    const button = event.target.closest('[data-open]');
    if (button) actions.open(button.dataset.open);
  };
}
