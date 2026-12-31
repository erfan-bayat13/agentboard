// Small charts shared by the pages. Every value is also written out beside its chart.
import {escape} from '/shared.js';

export const number = value => value == null ? 'unknown' : value.toLocaleString();
export const compact = value => value >= 1e6 ? (value / 1e6).toFixed(1).replace('.0', '') + 'M' : value >= 1e4 ? (value / 1e3).toFixed(1).replace('.0', '') + 'K' : number(value);
export const count = (n, one, many = one + 's') => `${number(n)} ${n === 1 ? one : many}`;
export const tipped = tip => `data-tip="${escape(tip)}" tabindex="0" role="img" aria-label="${escape(tip)}"`;

// Parts of one whole. The parts are listed beside it with their amounts.
export function donut(parts, total) {
  const r = 58, round = 2 * Math.PI * r;
  let from = 0;
  return `<svg class="donut" viewBox="-76 -76 152 152" role="img" aria-label="${escape(parts.map(part => `${part.name} ${number(part.value)}`).join(', '))}">${parts.map((part, index) => {
    const size = part.value / total * round, gap = parts.length > 1 ? 3 : 0, at = from;
    from += size;
    return `<circle class="p${Math.min(index, 4)}" r="${r}" data-tip="${escape(`${part.name}\n${number(part.value)} tokens, ${Math.round(part.value / total * 100)}%`)}" stroke-dasharray="${Math.max(size - gap, 1).toFixed(1)} ${round.toFixed(1)}" stroke-dashoffset="${(-at).toFixed(1)}"/>`;
  }).join('')}<text class="sum" y="3" text-anchor="middle">${compact(total)}</text><text y="21" text-anchor="middle">tokens</text></svg>`;
}

// One bar per row: [{label, value, note, color}]. The label is plain text.
export function bars(rows) {
  const most = Math.max(...rows.map(row => row.value ?? 0), 1);
  return `<ul class="bars">${rows.map(({label, value, color = 'p1'}) => `<li><span>${escape(label)}</span><svg class="${color}" viewBox="0 0 100 10" preserveAspectRatio="none" aria-hidden="true"><rect width="${((value ?? 0) / most * 100).toFixed(1)}" height="10"/></svg><b>${number(value)}</b></li>`).join('')}</ul>`;
}

// A line over time or over runs: points are {x, y, tip, color}, both already between 0 and 1.
export function line(points, {top, bottom = '0', left = '', right = '', step = false, label}) {
  const w = 640, h = 170, x = p => 6 + p.x * (w - 12), y = p => h - 8 - p.y * (h - 22);
  const path = points.map((p, index) => index ? `${step ? `H${x(p).toFixed(1)}V` : `L${x(p).toFixed(1)} `}${y(p).toFixed(1)}` : `M${x(p).toFixed(1)} ${y(p).toFixed(1)}`).join('');
  return `<figure class="line"><div class="scale" aria-hidden="true"><span>${escape(top)}</span><span>${escape(bottom)}</span></div>
    <svg viewBox="0 0 ${w} ${h}" role="group" aria-label="${escape(label)}"><path class="rule" d="M0 14H${w}M0 ${h - 8}H${w}"/>${points.length > 1 ? `<path class="stroke" d="${path}"/>` : ''}
    ${points.map(p => `<g class="${p.color ?? 'p0'}" transform="translate(${x(p).toFixed(1)} ${y(p).toFixed(1)})" ${tipped(p.tip)}><circle class="hit" r="13"/><circle r="5"/></g>`).join('')}</svg>
    <figcaption><span>${escape(left)}</span><span>${escape(right)}</span></figcaption></figure>`;
}
