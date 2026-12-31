// Usage: what is left, what it cost and where the tokens went.
import {escape, when} from '/shared.js';
import {agents} from '/overview/timeline.js';
import {bars, compact, donut, line, number} from '/pages/charts.js';

const by = (a, b) => b.value - a.value;
const title = key => key[0].toUpperCase() + key.slice(1);
const kinds = {input: 'New input', output: 'Output', cache_read: 'Read from cache', cache_write: 'Written to cache'};

function allowance(limits) {
  if (!limits.length) return `<section><h3>What is left</h3><p class="fine">Unknown. No agent has reported its limits. Run <code>agentboard setup</code> to read them from Claude Code. Other tools can send a <code>meter</code> event.</p></section>`;
  return `<section><h3>What is left</h3><ul class="limits">${limits.map(limit => {
    const left = Math.max(0, Math.round(100 - limit.used_percent));
    return `<li><span>${escape(limit.name)}<small>${escape(limit.agent)}</small></span>${limit.expired ? '<b>Unknown</b><p>This window has reset since the last reading.</p>'
      : `<b>${left}% left</b><svg class="${left < 10 ? 'stop' : left < 25 ? 'wait' : 'p1'}" viewBox="0 0 100 10" preserveAspectRatio="none" aria-hidden="true"><rect class="rest" width="100" height="10"/><rect width="${left}" height="10"/></svg>
        <p>${limit.resets_at ? `Resets ${when(limit.resets_at, true)}. ` : ''}Read ${when(limit.at, true)}.</p>`}</li>`; }).join('')}</ul></section>`;
}

function growth(reports, colors) {
  if (reports.length < 2) return '';
  const list = [...reports].sort((a, b) => Date.parse(a.at) - Date.parse(b.at)), from = Date.parse(list[0].at), span = Date.parse(list.at(-1).at) - from || 1;
  const all = list.reduce((sum, entry) => sum + entry.tokens, 0) || 1;
  let sum = 0;
  const points = list.map(entry => ({x: (Date.parse(entry.at) - from) / span, y: (sum += entry.tokens) / all, color: colors.get(entry.agent) ?? 'a0',
    tip: `${number(entry.tokens)} tokens${entry.phase ? ' for ' + entry.phase : ''}\n${entry.agent}, ${when(entry.at, true)}`}));
  return `<section><h3>Tokens over time</h3>${line(points, {top: compact(all), left: when(list[0].at, true), right: when(list.at(-1).at, true), step: true, label: 'Tokens reported so far'})}</section>`;
}

export function render(root, project) {
  const {tokens, usage} = project, colors = agents(project), all = tokens.total.value, cost = usage.cost_usd.value;
  const phases = [...tokens.by_phase].filter(part => part.value).sort(by).map(part => ({name: part.key ? title(part.key) : 'No phase given', value: part.value}));
  const group = (name, rows) => rows.length ? `<section><h3>${name}</h3>${bars(rows)}</section>` : '';
  const thread = key => project.threads.find(entry => entry.id === key)?.title || key || 'No thread given';
  const models = usage.by_model.some(entry => entry.key) ? usage.by_model : [];
  root.innerHTML = `<div class="wide"><div class="title"><h2>Usage</h2><p>${all == null ? 'No agent has reported tokens.' : `${number(all)} tokens reported${usage.since_visit.value == null ? '' : `, ${number(usage.since_visit.value)} since your last visit`}.`} ${
      cost == null ? 'The cost is unknown.' : `About $${cost.toFixed(2)}, estimated by the agents’ own tools.`} Agents that report nothing are missing here.</p></div>
    ${allowance(usage.limits)}
    <div class="pair">${growth(usage.reports, colors)}
    ${all ? `<section><h3>By phase</h3><div class="split">${donut(phases, all)}<ul class="key">${phases.map((part, index) => `<li><i class="p${Math.min(index, 4)}"></i>${escape(part.name)}<b>${number(part.value)}</b></li>`).join('')}</ul></div></section>` : ''}
    ${group('By agent', [...tokens.by_agent].sort(by).map(entry => ({label: entry.key ?? 'No agent given', value: entry.value, color: colors.get(entry.key) ?? 'a0'})))}
    ${group('By thread', [...tokens.by_thread].sort(by).map(entry => ({label: thread(entry.key), value: entry.value})))}
    ${group('By model', [...models].sort(by).map(entry => ({label: entry.key ?? 'Not reported', value: entry.value})))}
    ${usage.kinds.length ? `<section><h3>By kind</h3>${bars(usage.kinds.map(entry => ({label: kinds[entry.key], value: entry.value})))}<p class="fine">Only from reports that say which kind they used.</p></section>` : ''}
    ${usage.sessions.length ? `<section><h3>Sessions</h3><ul class="plain">${usage.sessions.map(entry => `<li><b>${escape(entry.agent)}</b> ${escape([entry.model, entry.cost_usd == null ? null : `$${entry.cost_usd.toFixed(2)}`, entry.context_percent == null ? null : `context ${Math.round(entry.context_percent)}% full`].filter(Boolean).join(', '))} <small>${when(entry.at, true)}</small></li>`).join('')}</ul></section>` : ''}</div></div>`;
}
