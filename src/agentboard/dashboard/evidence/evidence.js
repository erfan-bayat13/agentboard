// Placeholder until U4 replaces it.
import {escape} from '/shared.js';

export function render(root, {tests, skills, tokens}) {
  const total = tokens.total.value;
  root.innerHTML = `<h2>Evidence</h2><p>Tests: ${tests.reports.length ? tests.reports.length + ' reported' : 'not reported'}.
    Skills: ${skills.length ? skills.map(entry => escape(entry.skill)).join(', ') + ' reported' : 'not reported'}.
    Tokens: ${total == null ? 'unknown' : total.toLocaleString() + ' reported'}.</p>`;
}
