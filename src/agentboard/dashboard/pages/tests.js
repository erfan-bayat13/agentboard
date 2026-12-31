// Tests: what was measured, how the tests themselves changed, and what they miss.
import {escape, when} from '/shared.js';
import {count, line, number, tipped} from '/pages/charts.js';
import {click, findings} from '/pages/findings.js';

const parts = ['passed', 'failed', 'skipped'];
const total = counts => parts.reduce((sum, name) => sum + (counts?.[name] ?? 0), 0);
const took = seconds => seconds < 60 ? `${seconds} s` : `${Math.floor(seconds / 60)} min ${Math.round(seconds % 60)} s`;
const ranges = lines => { // 3, 4, 5, 9 becomes 3–5, 9
  const found = [];
  for (const at of lines) found.at(-1)?.[1] === at - 1 ? found.at(-1)[1] = at : found.push([at, at]);
  return found.map(([a, b]) => a === b ? a : `${a}–${b}`).join(', ');
};

function latest(run) {
  const {counts, outcome} = run, sure = run.code_current;
  const title = counts && total(counts) ? parts.filter(name => counts[name]).map(name => `${number(counts[name])} ${name}`).join(', ') : counts ? 'No tests ran' : outcome === 'passed' ? 'The test command passed' : 'The test command failed';
  return `<section class="latest ${escape(outcome)}"><p class="result">${escape(title)}</p>
    <p>Measured ${when(run.at)} in ${took(run.seconds)} with <code>${escape(run.command)}</code></p>
    <p class="${sure === false ? 'warn' : 'fine'}">${sure == null ? 'It is unknown whether files changed since.' : sure ? 'No file has changed since, so this result is about the current code.' : 'Files changed since, so this result may be out of date.'}</p>
    ${outcome === 'passed' && run.coverage == null ? '<p class="fine">No coverage was recorded, so what these tests reach is unknown.</p>' : ''}
    ${run.not_in_coverage?.length ? `<p class="fine">Changed, but not in the coverage: ${escape(run.not_in_coverage.join(', '))}. What the tests reach there is unknown.</p>` : ''}
    ${run.failures.length ? `<ul class="failures">${run.failures.map(name => `<li>${escape(name)}</li>`).join('')}</ul>` : ''}</section>`;
}

function history(runs) {
  const list = runs.slice(0, 24).reverse(), counted = list.filter(run => run.counts), covered = list.filter(run => run.coverage != null);
  const most = Math.max(...counted.map(run => total(run.counts)), 1), columns = counted.length > 1 && `<section><h3>Results over time</h3><div class="columns-chart">${counted.map(run => {
    const tip = `${parts.filter(name => run.counts[name]).map(name => `${run.counts[name]} ${name}`).join(', ') || 'No tests ran'}\n${when(run.at, true)}${run.agent ? ', ' + run.agent : ''}`;
    let y = 120;
    return `<svg viewBox="0 0 28 124" ${tipped(tip)}>${parts.map(name => { const h = run.counts[name] / most * 112; if (!h) return ''; y -= h; return `<rect class="${name}" x="2" y="${(y + 1).toFixed(1)}" width="24" height="${Math.max(h - 2, 2).toFixed(1)}" rx="2"/>`; }).join('')}</svg>`;
  }).join('')}</div><ul class="key">${parts.filter(name => counted.some(run => run.counts[name])).map(name => `<li><i class="${name}"></i>${name}</li>`).join('')}</ul></section>`;
  const curve = covered.length > 1 && `<section><h3>Coverage over time</h3>${line(covered.map((run, index) => ({x: index / (covered.length - 1), y: run.coverage / 100, tip: `${run.coverage}% of lines\n${when(run.at, true)}`})),
    {top: '100%', bottom: '0%', left: when(covered[0].at, true), right: when(covered.at(-1).at, true), label: 'Coverage of each measured run'})}<p>Now ${covered.at(-1).coverage}%, first ${covered[0].coverage}%.</p></section>`;
  return columns || curve ? `<div class="pair">${columns || ''}${curve || ''}</div>` : '';
}

const verb = {removed: 'Removed', changed: 'Changed', added: 'Added'};
function changes(list) {
  const checks = entry => entry.change === 'added' ? count(entry.assertions_after, 'assertion') : entry.change === 'removed' ? `had ${count(entry.assertions_before, 'assertion')}`
    : entry.assertions_before === entry.assertions_after ? count(entry.assertions_after, 'assertion') : `${entry.assertions_before} to ${count(entry.assertions_after, 'assertion')}`;
  const less = entry => entry.change === 'removed' || entry.assertions_after < (entry.assertions_before ?? 0);
  return `<table><thead><tr><th>Change</th><th>Test</th><th>Checks</th></tr></thead><tbody>${Object.keys(verb).flatMap(kind => list.filter(entry => entry.change === kind)).map(entry =>
    `<tr class="${less(entry) ? 'less' : ''}"><td><i class="${entry.change}"></i>${verb[entry.change]}</td><td><b>${escape(entry.name)}</b> <small>${escape(entry.path)}</small></td><td>${checks(entry)}</td></tr>`).join('')}</tbody></table>`;
}

export function render(root, project, actions) {
  const {measured, reports, suite, changes: changed} = project.tests, last = measured[0], claimed = reports.filter(report => report.basis === 'reported');
  const known = suite.files.filter(file => file.tests != null), other = suite.files.length - known.length, sum = name => known.reduce((all, file) => all + file[name], 0);
  const missed = last?.untested ?? [];
  root.innerHTML = `<div class="wide"><div class="title"><h2>Tests</h2><p>${suite.files.length ? `${count(sum('tests'), 'Python test')} in ${count(known.length, 'file')}, with ${count(sum('assertions'), 'assertion')}${sum('skipped') ? ` and ${sum('skipped')} skipped` : ''}.${
      other ? ` ${count(other, 'test file')} in other languages cannot be counted.` : ''}` : 'This project has no test files yet.'}</p></div>
    ${last ? latest(last) : `<section class="latest"><p class="result">Not measured yet</p><p>Put <code>agentboard test --</code> in front of your usual command, and the result is measured instead of only claimed.</p><pre><code>agentboard test -- pytest</code></pre></section>`}
    ${history(measured)}
    <section><h3>Worth a look</h3>${findings(project, true, changed.length ? 'The rules found no weakened, skipped or empty test.' : 'No test has changed.')}</section>
    ${missed.length ? `<section><h3>Changed lines no test reached</h3><ul class="plain">${missed.map(({path, lines}) => `<li><b>${escape(path)}</b> ${lines.length === 1 ? 'line' : 'lines'} ${ranges(lines)}</li>`).join('')}</ul><p class="fine">From the coverage of the last measured run${last.code_current === false ? ', before the latest changes' : ''}.</p></section>` : ''}
    ${changed.length ? `<section><h3>How the tests changed</h3>${changes(changed)}</section>` : ''}
    ${claimed.length ? `<section><h3>What agents say they tested</h3><p class="fine">Nobody measured these results.</p><ul class="plain">${[...claimed].reverse().map(report => `<li><b>${escape(report.behaviors.join(', ') || report.summary)}</b>
      ${report.behaviors.length ? escape(report.summary) : ''} <small>${escape([report.outcome.value ?? 'outcome unknown', report.agent].filter(Boolean).join(', '))}, ${when(report.at, true)}</small></li>`).join('')}</ul></section>` : ''}</div>`;
  root.onclick = event => click(event, project, actions);
}
