// Placeholder until U3 replaces it.
import {escape} from '/shared.js';

export function render(root, project, actions) {
  const cut = actions.ref.indexOf(':'), kind = actions.ref.slice(0, cut), id = actions.ref.slice(cut + 1);
  const list = {item: project.items, thread: project.threads, target: project.targets}[kind] || [];
  const entry = list.find(value => value.id === id);
  if (!entry) {
    root.innerHTML = `<h2>${escape(actions.ref)}</h2><p class="empty">Nothing has been reported under this name.</p>`;
    return;
  }
  root.innerHTML = `<h2>${escape(entry.title || entry.summary || entry.path)}</h2>
    ${entry.question ? `<p>${escape(entry.question)}</p>` : ''}
    ${entry.review ? `<form data-ref="${escape(actions.ref)}">
      <label>Review <select name="state">${['pending', 'accepted', 'revision requested', 'dismissed'].map(state =>
        `<option ${state === entry.review.state ? 'selected' : ''}>${state}</option>`).join('')}</select></label>
      <label class="grow">Note <input name="note" maxlength="1600" value="${escape(entry.review.note)}"></label>
      <button>Save review</button></form><p class="quiet">Saved on this board only. Nothing is sent to an agent.</p>` : ''}`;
  root.onsubmit = event => {
    event.preventDefault();
    const {state, note} = Object.fromEntries(new FormData(event.target));
    const subject = kind === 'target' ? {target: id, worktree: entry.worktree} : {item: id};
    actions.review({...subject, version: entry.version, state, note}).catch(() => {}); // the shell shows the reason
  };
}
