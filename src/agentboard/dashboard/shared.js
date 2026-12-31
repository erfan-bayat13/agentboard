// Helpers for every panel. `escape` and `when` return HTML, `basis` and `text` return plain text.
export const escape = value => String(value ?? '').replace(/[&<>"']/g, c => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
})[c]);

// Local time, with the date unless it is today. The full time appears on hover and focus.
// Pass plain = true for text only, for example inside a button or link.
export function when(value, plain = false) {
  const at = new Date(value ?? NaN);
  if (isNaN(at)) return 'Unknown';
  const now = new Date(), clock = {hour: '2-digit', minute: '2-digit', hourCycle: 'h23'};
  const day = {month: 'short', day: 'numeric'};
  if (at.getFullYear() !== now.getFullYear()) day.year = 'numeric';
  const short = at.toLocaleString([], at.toDateString() === now.toDateString() ? clock : {...day, ...clock});
  if (plain) return short;
  const full = at.toLocaleString([], {dateStyle: 'full', timeStyle: 'long'});
  return `<time datetime="${at.toISOString()}" data-full="${escape(full)}" tabindex="0">${escape(short)}</time>`;
}

const words = {observed: 'observed', reported: 'reported', inferred: 'inferred', human: 'your decision'};
export const basis = value => Object.hasOwn(words, value ?? '') ? words[value] : 'unknown';

const lists = {workstream: 'workstreams', milestone: 'milestones', thread: 'threads',
  experiment: 'experiments', run: 'runs', requirement: 'requirements', item: 'items', target: 'targets'};

function title(ref, project) {
  const cut = ref.indexOf(':'), kind = ref.slice(0, cut), id = ref.slice(cut + 1);
  if (kind === 'event') return project.events?.[id]?.summary || 'An earlier report';
  const plain = kind === 'requirement' ? id.split('@')[0] : id;
  const found = project[lists[kind]]?.find(entry => entry.id === plain);
  return found?.title || found?.task || found?.summary || found?.accepted?.text || plain;
}

// The latest answer this page shows. Sent along, so a save cannot overwrite one it never showed.
export const seen = entry => entry.answers?.[0]?.id ?? null;

// One line about an event. The result is untrusted, so escape it before use as HTML.
export function text(event, project) {
  if (!event) return 'Unknown event';
  if (event.summary) return event.summary;
  const type = String(event.type || 'event').replaceAll('_', ' ');
  if (event.type === 'finish') return 'Run finished' + (event.subject ? ': ' + title(event.subject, project) : '');
  if (!event.subject) return type[0].toUpperCase() + type.slice(1) + ' recorded without a summary';
  return title(event.subject, project) + ': ' + (event.state ? event.state.replaceAll('_', ' ') : type + ' updated');
}
