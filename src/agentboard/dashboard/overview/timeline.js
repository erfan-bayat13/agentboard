// The board: one lane per workstream, one row per thread, time from left to right.
import {escape, text, when} from '/shared.js';

const HOUR = 3600000;
const ms = at => Date.parse(at ?? '');
const clip = (value, chars) => value.length > chars ? value.slice(0, Math.max(chars - 1, 0)).trimEnd() + '…' : value;
const wide = value => value.length * 5.9; // rough width of the narrow chart type
const attrs = (tip, ref) => `data-tip="${escape(tip)}" tabindex="0" ${ref ? `role="button" data-open="${escape(ref)}"` : 'role="img"'} aria-label="${escape(tip)}"`;

// Agents keep their colour in the order they first appeared.
export function agents(project) {
  const seen = Object.values(project.events).filter(event => event.agent).sort((a, b) => a.seq - b.seq).map(event => event.agent);
  for (const {key} of project.tokens.by_agent) if (key) seen.push(key);
  return new Map([...new Set(seen)].map((name, index) => [name, index < 4 ? 'a' + (index + 1) : 'a0']));
}

export function duration(from, to) {
  const minutes = Math.round((to - from) / 60000);
  if (!(minutes >= 0)) return '';
  if (minutes < 60) return `${minutes} min`;
  if (minutes < 2880) return `${Math.floor(minutes / 60)} h${minutes % 60 && minutes < 600 ? ` ${minutes % 60} min` : ''}`;
  return `${Math.round(minutes / 1440)} days`;
}

// From just before the last visit until now. A long quiet end is cut short.
function range(project) {
  const now = ms(project.generated_at), events = Object.values(project.events).map(event => ms(event.at));
  const starts = project.runs.map(run => ms(run.started));
  const last = Math.max(...events, ...starts, ...project.runs.map(run => ms(run.finished)).filter(Boolean), 0);
  const visit = ms(project.visit?.at), from = visit && visit < last ? visit : Math.min(...starts, ...events, now - HOUR);
  const span = Math.max(last - from, HOUR / 2), to = Math.min(now, last + span * .12);
  return {from: from - (to - from) * .045, to: Math.max(to, from + HOUR / 2), visit, now, cut: to < now ? last : null};
}

function ticks({from, to}) {
  const steps = [.25, .5, 1, 2, 3, 6, 12, 24, 48, 168, 720], step = steps.find(value => (to - from) / HOUR / value <= 8) ?? 2160;
  const at = new Date(from), result = [];
  step >= 1 ? at.setHours(step < 24 ? Math.floor(at.getHours() / step) * step : 0, 0, 0, 0) : at.setMinutes(0, 0, 0);
  while (+at < to) {
    if (+at > from) {
      const day = !at.getHours() && !at.getMinutes();
      result.push({at: +at, day, label: day ? at.toLocaleDateString([], {day: 'numeric', month: 'short'}) : at.toLocaleTimeString([], {hour: '2-digit', minute: '2-digit', hourCycle: 'h23'})});
    }
    step >= 24 ? at.setDate(at.getDate() + step / 24) : at.setTime(+at + step * HOUR);
  }
  return result;
}

const shapes = {
  decision: '<path d="M0-8 8 0 0 8-8 0Z"/>',
  passed: '<circle r="7.5"/><path class="cut" d="m-3.2.2 2.3 2.4 4.2-5"/>',
  failed: '<circle r="7.5"/><path class="cut" d="m-2.8-2.8 5.6 5.6m0-5.6-5.6 5.6"/>',
  milestone: '<rect x="-7.5" y="-7.5" width="15" height="15" rx="3"/><path class="cut" d="m-3.2.2 2.3 2.4 4.2-5"/>',
  dot: '<circle r="3.5"/>'
};

function mark(id, event, project, pins, colors) {
  const outcome = project.tests.reports.find(report => report.event === 'event:' + id)?.outcome.value;
  const line = text(event, project), who = event.agent ? `${event.basis} by ${event.agent}` : event.basis;
  const tip = `${line}\n${when(event.at, true)}, ${who}`;
  if (pins.has(id)) return {pin: pins.get(id).number, ref: pins.get(id).ref, tip: `Needs you: ${line}\n${when(event.at, true)}, ${who}`};
  const ref = project.items.some(item => item.id === id) ? 'item:' + id : event.thread ? 'thread:' + event.thread : null;
  const color = colors.get(event.agent) ?? 'a0';
  if (event.type === 'test') return {shape: outcome ?? 'dot', kind: outcome ?? color, ref, tip};
  if (event.type === 'decision') return {shape: 'decision', kind: color, ref, tip};
  if (event.type === 'milestone' && event.state === 'done') return {shape: 'milestone', kind: 'done', ref, tip};
  if (event.type === 'milestone' && event.state === 'blocked') return null; // drawn as a bar
  if (['usage', 'meter', 'finish', 'experiment'].includes(event.type)) return null;
  return {shape: 'dot', kind: color, ref, tip};
}

function row({thread, runs, blocked}, context) {
  const {project, scale, width, pins, colors, axis} = context, x = at => scale(ms(at));
  const events = Object.entries(project.events).filter(([, event]) => thread && event.thread === thread.id && ms(event.at) >= axis.from)
    .sort(([, a], [, b]) => ms(a.at) - ms(b.at) || a.seq - b.seq);
  const by = run => Object.values(project.events).find(event => event.run === run.id && event.agent)?.agent;
  const bars = [
    ...runs.map(run => ({kind: 'run', from: ms(run.started), to: ms(run.finished) || axis.to, open: !run.finished, color: colors.get(by(run)) ?? 'a0',
      label: run.task, ref: 'run:' + run.id, tip: `Run: ${run.task}\n${when(run.started, true)}, ${run.finished ? 'took ' + duration(ms(run.started), ms(run.finished)) : 'no finish recorded'}${by(run) ? ', ' + by(run) : ''}`})),
    ...project.experiments.filter(entry => thread && entry.thread === thread.id && entry.started_at).map(entry => ({
      kind: 'experiment ' + (entry.state === 'failed' ? 'failed' : ''), from: ms(entry.started_at), to: ms(entry.ended_at) || axis.to, open: !entry.ended_at, color: 'exp',
      label: `${entry.title || entry.id}${entry.overdue ? ', overdue' : entry.ended_at ? '' : `, ${entry.state}`}${entry.result ? `. ${entry.result}` : ''}`, ref: 'thread:' + thread.id,
      tip: `Experiment: ${entry.title || entry.id}\n${entry.state}${entry.overdue ? ', overdue' : ''}${entry.ended_at ? ' after ' + duration(ms(entry.started_at), ms(entry.ended_at)) : ''}, reported${entry.result ? '\n' + entry.result : ''}`})),
    ...blocked.map(entry => ({kind: 'blocked', from: ms(entry.updated_at), to: axis.to, open: true, color: 'stop', id: entry.id,
      label: `${entry.title || entry.id} is blocked${entry.blocked_by[0]?.reason ? `. ${entry.blocked_by[0].reason}` : ''}`, ref: thread && 'thread:' + thread.id,
      tip: `Blocked: ${entry.title || entry.id}\nsince ${when(entry.updated_at, true)}, reported${entry.blocked_by.map(by => by.reason ? '\n' + by.reason : '').join('')}`}))
  ].filter(bar => bar.to >= axis.from).sort((a, b) => a.from - b.from);

  // Bars that overlap, with their labels, go on separate levels.
  const levels = [];
  for (const bar of bars) {
    bar.x = Math.max(scale(bar.from), 0);
    bar.w = Math.max(scale(bar.to) - bar.x, 4);
    bar.inside = wide(bar.label) + 18 <= bar.w || bar.w > 150;
    const end = bar.inside ? bar.x + bar.w : Math.min(bar.x + bar.w + wide(bar.label) + 14, width);
    bar.level = levels.findIndex(used => used + 6 <= bar.x);
    if (bar.level < 0) bar.level = levels.length;
    levels[bar.level] = end;
  }
  const used = context.every ? events.filter(([, event]) => event.tokens) : [], top = 30, base = top + Math.max(levels.length, 1) * 23, height = base + (used.length ? 28 : 8);

  let edge = -Infinity;
  const marks = events.map(([id, event]) => {
    const found = mark(id, event, project, pins, colors);
    if (!found) return '';
    const at = x(event.at), size = found.pin ? 11 : found.shape === 'dot' ? 4 : 8;
    const to = Math.min(Math.max(at, edge + size + 3, size), width - size);
    edge = to + size;
    return `<g class="mark ${found.pin ? 'pin' : found.kind} ${context.every || found.pin || ['failed', 'milestone'].includes(found.shape) ? '' : 'minor'}" transform="translate(${to.toFixed(1)} 15)" ${attrs(found.tip, found.ref)}>
      <path class="lead" d="M0 ${size}L${(at - to).toFixed(1)} 13"/><circle class="hit" r="13"/>${found.pin
        ? `<circle r="11"/><text y="4.5" text-anchor="middle">${found.pin}</text>` : shapes[found.shape]}</g>`;
  }).join('');
  const drawn = bars.map(bar => {
    const y = top + bar.level * 23, room = bar.inside ? bar.w - 16 : width - bar.x - bar.w - 8;
    const label = clip(bar.label, Math.floor(room / 5.9));
    return `<g class="bar ${bar.kind} ${bar.color} ${bar.open ? 'open' : ''}" ${bar.id ? `data-blocked="${escape(bar.id)}"` : ''} ${attrs(bar.tip, bar.ref)}>
      <rect x="${bar.x.toFixed(1)}" y="${y}" width="${bar.w.toFixed(1)}" height="18" rx="4"/>
      ${label.length > 3 ? `<text class="${bar.inside ? 'in' : 'out'}" x="${(bar.inside ? bar.x + 9 : bar.x + bar.w + 7).toFixed(1)}" y="${y + 13}">${escape(label)}</text>` : ''}</g>`;
  }).join('');
  const tokens = used.map(([, event]) => {
    const h = Math.max(event.tokens / context.peak * 20, 2), at = Math.min(Math.max(x(event.at), 4), width - 4);
    return `<g class="use ${colors.get(event.agent) ?? 'a0'}" ${attrs(`${event.tokens.toLocaleString()} tokens${event.phase ? ' for ' + event.phase : ''}\n${when(event.at, true)}, reported by ${event.agent}`)}>
      <rect class="hit" x="${at - 8}" y="${base + 2}" width="16" height="24"/><rect x="${(at - 3.5).toFixed(1)}" y="${(base + 25 - h).toFixed(1)}" width="7" height="${h.toFixed(1)}" rx="2"/></g>`;
  }).join('');
  const grid = context.ticks.map(tick => `<line x1="${scale(tick.at).toFixed(1)}" x2="${scale(tick.at).toFixed(1)}" y2="${height + 200}"/>`).join('');
  const seen = axis.visit > axis.from ? `<rect class="before" width="${scale(axis.visit).toFixed(1)}" height="${height + 200}"/>` : '';
  return `<div class="cell"><svg class="track" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" role="group" aria-label="${escape(thread ? thread.title || thread.id : 'Runs')}">
    ${seen}<g class="grid">${grid}</g>${drawn}${tokens}${marks}</svg></div>`;
}

const states = {blocked: 'Blocked', waiting_on_you: 'Waiting on you', needs_decision: 'Needs your decision', active: 'Active', done: 'Done', planned: 'Planned'};
const urgent = ['blocked', 'waiting_on_you', 'needs_decision'];
const rank = stream => (urgent.indexOf(stream.state.value) + 1) || urgent.length + 1;
const threadStates = {active: 'Active', waiting: 'Waiting', blocked: 'Blocked', review: 'Ready for review', done: 'Done'};

// Milestones as stations on a line.
function stations(steps) {
  if (!steps.length) return '';
  const gap = Math.min(30, 150 / Math.max(steps.length - 1, 1)), at = index => 7 + index * gap, end = at(steps.length - 1) + 7;
  return `<svg class="stations" width="${end}" height="16" role="img" aria-label="${escape(steps.map(step => `${step.title || step.id}: ${step.state ?? 'unknown'}`).join(', '))}">
    <line x1="7" x2="${end - 7}" y1="8" y2="8"/>${steps.map((step, index) => `<circle class="${escape(step.state ?? '')}" cx="${at(index)}" cy="8" r="5.5" data-tip="${escape(`${step.title || step.id}\n${step.state ?? 'unknown'}, reported`)}"/>`).join('')}</svg>`;
}

// The user answered, but the agent has not reported since.
const answered = (thread, project) => thread.waiting_on === 'you' && project.items.some(item =>
  item.kind === 'question' && item.thread === thread.id && !item.needs_you && item.review.state === 'accepted');

function side(thread, project) {
  const state = answered(thread, project) ? 'You answered' : thread.waiting_on === 'you' ? 'Waiting on you' : threadStates[thread.state] ?? 'State unknown';
  return `<div class="side"><button class="link" data-open="thread:${escape(thread.id)}">${escape(thread.title || thread.id)}</button>
    <span>${state === 'You answered' ? state : `${state}, ${when(thread.last_update?.at, true)}`}</span>
    ${thread.next_action ? `<span data-tip="${escape('Next: ' + thread.next_action)}">Next: ${escape(thread.next_action)}</span>` : ''}</div>`;
}

// Without `every`, routine reports appear only when the reader points at a lane.
export function timeline(project, pins, full, every = false) {
  const narrow = full < 760, width = Math.round(narrow ? full : full - 188 - 214), axis = range(project), colors = agents(project);
  const scale = at => (at - axis.from) / (axis.to - axis.from) * width;
  const peak = Math.max(...Object.values(project.events).map(event => event.tokens ?? 0), 1);
  const context = {every, project, scale, width, pins, colors, axis, peak, ticks: ticks(axis)};
  const own = thread => project.runs.filter(run => run.thread === thread.id);
  const known = new Set(project.workstreams.map(stream => stream.id)), home = thread => thread.workstreams.find(id => known.has(id));
  const lane = (title, note, steps, rows) => `<section class="lane"><div class="name"><h3>${escape(title)}</h3>${note}${stations(steps)}</div><div class="rows">${rows}</div></section>`;
  const threadRow = (thread, blocked = []) => `<div class="row-track">${row({thread, runs: own(thread), blocked}, context)}${side(thread, project)}</div>`;

  // Threads without news since the last visit share one line.
  const quiet = thread => thread.waiting_on !== 'you' && ms(thread.last_update?.at) < axis.from && !own(thread).some(run => (ms(run.finished) || axis.to) >= axis.from)
    && !project.experiments.some(entry => entry.thread === thread.id && (ms(entry.ended_at) || axis.to) >= axis.from);
  const silent = threads => threads.length ? `<p class="silent">No news from ${threads.map(thread => `<button class="link" data-open="thread:${escape(thread.id)}">${escape(thread.title || thread.id)}</button>`).join(', ')}</p>` : '';

  const lanes = [...project.workstreams].sort((a, b) => rank(a) - rank(b)).map(stream => {
    const steps = project.milestones.filter(entry => entry.workstream === stream.id), blocked = steps.filter(entry => entry.state === 'blocked');
    const threads = project.threads.filter(thread => home(thread) === stream.id), next = steps.find(entry => entry.id === stream.next_milestone);
    const asking = project.threads.filter(thread => thread.workstreams.includes(stream.id) && thread.waiting_on === 'you');
    const settled = stream.state.value === 'waiting_on_you' && asking.every(thread => answered(thread, project)), state = settled ? 'active' : stream.state.value;
    const note = `<p class="state ${escape(state ?? '')}" data-tip="Worked out from the reports">${settled ? 'You answered' : states[state] ?? 'State unknown'}</p>`;
    const busy = threads.filter(thread => !quiet(thread)), rest = threads.filter(quiet);
    const rows = (busy.length || blocked.length || !rest.length ? busy.map((thread, index) => threadRow(thread, index ? [] : blocked)).join('') || (blocked.length || !rest.length) && `<div class="row-track">${row({thread: null, runs: [], blocked}, context)}<div class="side">${next ? `<span>Next: ${escape(next.title || next.id)}</span>` : ''}</div></div>` : '') + silent(rest);
    return lane(stream.title || stream.id, note, steps, rows);
  });
  const loose = project.threads.filter(thread => !home(thread)), single = project.runs.filter(run => !project.threads.some(thread => thread.id === run.thread)).slice(0, 6);
  if (loose.length) lanes.push(lane(known.size ? 'Other threads' : 'Threads', '', [], loose.filter(thread => !quiet(thread)).map(thread => threadRow(thread)).join('') + silent(loose.filter(quiet))));
  if (single.length) lanes.push(lane(lanes.length ? 'Other runs' : 'Runs', '', [], single.map(run => `<div class="row-track">${row({thread: null, runs: [run], blocked: []}, context)}
    <div class="side"><button class="link" data-open="run:${escape(run.id)}">Open run</button><span>${run.finished ? 'Finished ' + when(run.finished, true) : 'No finish recorded'}</span></div></div>`).join('')));

  const labels = context.ticks.filter(tick => scale(tick.at) > 18 && scale(tick.at) < width - 22 && !(axis.visit > axis.from && scale(tick.at) > scale(axis.visit) - 24 && scale(tick.at) < scale(axis.visit) + 92));
  const used = new Set(Object.values(project.events).filter(event => ms(event.at) >= axis.from).map(event => event.agent).filter(Boolean));
  const drawn = lanes.join('');
  const key = (kind, shape, label) => `<li><svg width="18" height="18" viewBox="-9 -9 18 18" aria-hidden="true"><g class="mark ${kind}">${shapes[shape]}</g></svg>${label}</li>`;
  return `<div class="timeline ${narrow ? 'narrow' : ''}">
    <div class="axis"><svg width="${width}" height="26" aria-hidden="true">${labels.map(tick => `<text class="${tick.day ? 'day' : ''}" x="${scale(tick.at).toFixed(1)}" y="17" text-anchor="middle">${escape(tick.label)}</text>`).join('')}
      ${axis.visit > axis.from ? `<text class="visit" x="${scale(axis.visit).toFixed(1)}" y="17">Your last visit</text>` : ''}</svg></div>
    ${drawn}<svg class="links" aria-hidden="true"></svg>
    <ul class="legend">${[...colors].filter(([name, color]) => used.has(name) && (every || drawn.includes(`class="${color}`) || drawn.includes(` ${color}`))).map(([name, color]) => `<li><i class="${color}"></i>${escape(name)}</li>`).join('')}
      ${[['a0', 'decision', 'decision'], ['passed', 'passed', 'test passed'], ['failed', 'failed', 'test failed'], ['done', 'milestone', 'milestone done']]
        .filter(([, shape]) => drawn.includes(shapes[shape]) && (every || ['failed', 'milestone'].includes(shape))).map(parts => key(...parts)).join('')}
      ${drawn.includes('"use ') ? '<li><i class="column"></i>tokens used</li>' : ''}<li><label><input type="checkbox" name="every" ${every ? 'checked' : ''}>Show every report</label></li>${axis.cut ? `<li>Nothing reported since ${when(axis.cut, true)}</li>` : ''}</ul></div>`;
}

// Lines from a blocked milestone to the lane it waits for. They need the final layout.
export function connect(root, project) {
  const layer = root.querySelector('.links'), board = root.querySelector('.timeline');
  if (!layer || board.classList.contains('narrow')) return;
  const origin = board.getBoundingClientRect(), titles = [...root.querySelectorAll('.lane')];
  const streams = new Map(project.workstreams.map(stream => [stream.id, titles.find(lane => lane.querySelector('h3').textContent === (stream.title || stream.id))]));
  layer.innerHTML = project.milestones.filter(entry => entry.state === 'blocked').flatMap(entry => entry.blocked_by.map(({ref}) => {
    const from = root.querySelector(`[data-blocked="${CSS.escape(entry.id)}"] rect`), id = ref.slice(ref.indexOf(':') + 1);
    const lane = streams.get(ref.startsWith('milestone:') ? project.milestones.find(other => other.id === id)?.workstream
      : ref.startsWith('thread:') ? project.threads.find(thread => thread.id === id)?.workstreams[0] : id);
    const track = lane?.querySelector('.track');
    if (!from || !track || lane.contains(from)) return '';
    const a = from.getBoundingClientRect(), b = track.getBoundingClientRect(), down = b.top > a.top;
    const x = a.left - origin.left, y = (down ? a.bottom : a.top) - origin.top, to = (down ? b.top + 5 : b.bottom - 5) - origin.top;
    return `<path d="M${x + 1} ${y}V${to - (down ? 6 : -6)}"/><path class="head" d="M${x - 4} ${to - (down ? 7 : -7)}h10l-5 ${down ? 7 : -7}Z"/>`;
  })).join('');
}
