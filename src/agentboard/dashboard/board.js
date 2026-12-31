import {when} from '/shared.js';

const $ = selector => document.querySelector(selector);
const views = ['overview', 'decisions', 'code', 'tests', 'skills', 'usage'], names = [...views, 'review'];
const panels = {};
const drafts = new Map(); // typed text and opened details, by panel and page
let view = 'overview', project = null, ref = null, depth = history.state?.depth ?? 0;
let opener = null, within = false; // what opened the details, and whether from another detail
let latest = 0, loading = null, saving = false, pressed = null, submitted = null;

// Server

async function call(path, body) {
  let response;
  try {
    response = await fetch(path, body && {method: 'POST', body: JSON.stringify(body),
      headers: {'X-Board': project.csrf, 'Content-Type': 'application/json'}});
  } catch { throw Error('AgentBoard is not responding. Check that it is still running.'); }
  const {ok, status} = response, data = await response.json().catch(() => null);
  if (!ok || data?.error) throw Object.assign(Error(data?.error || `The server answered with error ${status}.`),
    {status, conflict: status === 409});
  if (!data) throw Error('The server sent an unreadable answer.');
  return data;
}

// Never rejects. A failure keeps the last content on the page.
function load(done, form) {
  return loading = refresh(++latest, done, form);
}

async function refresh(turn, done, form) {
  $('#status').textContent = project ? 'Refreshing…' : 'Loading…';
  $('main').ariaBusy = 'true';
  if (!project) document.querySelectorAll('.loading').forEach(p => p.textContent = 'Loading…');
  let next, failure;
  try { next = await call('/project'); } catch (error) { failure = error; }
  if (turn !== latest) return loading;
  $('main').ariaBusy = 'false';
  if (failure) {
    $('#failure').textContent = (project ? `Not updated since ${when(project.generated_at, true)}. ` : 'Could not load the project. ') + failure.message;
    $('#stale').hidden = false;
    $('#status').textContent = done || '';
    if (!project) document.querySelectorAll('.loading').forEach(p => p.textContent = 'Not loaded.');
    return;
  }
  const first = !project;
  project = next;
  if ($('#stale').contains(document.activeElement)) $('#refresh').focus();
  $('#stale').hidden = true;
  $('#status').textContent = (done ? done + ' ' : '') + `Updated ${when(project.generated_at, true)}`;
  frame();
  await show(first, form);
}

async function save(path, body, done, form) {
  if (saving) throw Error('Still saving the previous change.');
  saving = true;
  $('#error').textContent = '';
  $('#status').textContent = 'Saving…';
  try {
    if (!project) throw Error('The project has not loaded yet.');
    await call(path, body);
  } catch (error) {
    if (error.conflict || error.status === 403) await load();
    else $('#status').textContent = '';
    // Without its evidence an item has no form any more. The note must not disappear with it.
    const lost = error.conflict && body.note && ![...document.querySelectorAll('textarea')].some(field => field.value === body.note);
    $('#error').textContent = 'Not saved. ' + (error.conflict
      ? `${error.message} ${lost ? `This was your note: “${body.note}”` : 'Anything you typed is kept. Check the current version, then try again.'}`
      : error.status === 403 ? 'The server refused the change, as it does after a restart. Try again.' : error.message);
    if ($('#detail').hidden) $('#error').scrollIntoView({block: 'center'});
    throw error;
  } finally { saving = false; }
  await load(done, form);
}

// Page

const loose = item => item.review.freshness !== 'current' || !['accepted', 'dismissed'].includes(item.review.state);

function frame() {
  const {project: {name}, warnings = []} = project;
  const empty = !project.runs.length && !project.proof.length && !project.changes.files.length && !project.targets.length
    && !Object.keys(project.events).length;
  $('#name').textContent = name + (project.demo ? ' (demo)' : '');
  document.title = `${name} · AgentBoard`;
  $('#warnings').replaceChildren(...warnings.map(text => Object.assign(document.createElement('li'), {textContent: text})));
  $('#warnings').hidden = !warnings.length;
  const found = tests => project.items.filter(item => item.kind === 'finding' && item.about_tests === tests && loose(item)).length;
  for (const [name, n] of [['code', found(false)], ['tests', found(true)]]) {
    const tab = document.querySelector(`.top [href="/#${name}"]`), label = tab.textContent.replace(/ \d+$/, '');
    tab.innerHTML = label + (n ? ` <span data-tip="${n} worth a look">${n}</span>` : '');
  }
  $('main').dataset.empty = empty;
  place();
}

function place() {
  const {empty} = $('main').dataset, detail = !!ref && !onOverview(ref);
  $('#detail').hidden = !detail;
  detail ? $('#detail .tools').append($('#error')) : $('#stale').after($('#error')); // the details cover the page
  $('#empty').hidden = empty !== 'true' || view !== 'overview';
  for (const name of views) $('#' + name).hidden = name !== view || name === 'overview' && empty === 'true';
  for (const tab of document.querySelectorAll('.top nav a')) tab.toggleAttribute('aria-current', tab.hash === '#' + view);
  $('.seen').hidden = !project;
  $('#back').hidden = !detail || !within;
}

// Draw one panel. Text the user typed, opened details and focus survive.
async function draw(name, form) {
  const root = $('#' + name), page = `${name} ${name === 'review' ? ref : ''}`;
  const held = root.contains(document.activeElement) && document.activeElement !== root && key(document.activeElement);
  if (root.dataset.page) drafts.set(root.dataset.page, snapshot(root, form));
  root.dataset.page = page;
  const settle = () => {
    restore(root, drafts.get(page));
    if (held && document.activeElement === document.body) (find(held) ?? root).focus({preventScroll: true});
  };
  try {
    const drawn = panels[name].render(root, project, actions);
    settle();
    if (drawn?.then) {
      await drawn;
      if (root.dataset.page === page) settle();
    }
  } catch (error) {
    console.error(error);
    root.innerHTML = '<p class="empty">This section could not be shown. Reload the page to try again.</p>';
  }
}

// Navigation. The address holds the reference: /#thread:cuda-fft

const onOverview = ref => /^(workstream|milestone):/.test(ref);
const address = ref => '#' + encodeURIComponent(ref);
const home = () => location.pathname + (view === 'overview' ? '' : '#' + view);

function current() {
  try {
    const value = decodeURIComponent(location.hash.slice(1));
    return value.includes(':') ? value : null;
  } catch { return null; }
}

// Events and experiments have no page of their own. They lead to their item or thread.
function resolve(ref) {
  const cut = ref.indexOf(':'), kind = ref.slice(0, cut), id = ref.slice(cut + 1);
  if (kind === 'event') {
    const event = project.events[id];
    if (project.items.some(item => item.id === id)) return 'item:' + id;
    if (event?.thread) return 'thread:' + event.thread;
    if (event?.subject && !event.subject.startsWith('event:')) return resolve(event.subject);
  }
  if (kind === 'experiment') {
    const thread = project.experiments.find(entry => entry.id === id)?.thread;
    if (thread) return 'thread:' + thread;
  }
  return ref;
}

const parent = ref => project.milestones.find(entry => 'milestone:' + entry.id === ref)?.workstream;

async function show(moved, form) {
  const before = view, hash = location.hash.slice(1);
  ref = current();
  if (ref && project) ref = resolve(ref);
  view = !ref ? (views.includes(hash) ? hash : 'overview') : onOverview(ref) ? 'overview' : history.state?.view ?? view;
  if (ref?.startsWith('run:')) return location.replace('/run?' + encodeURIComponent(ref.slice(4)));
  place();
  if (!project) return;
  const page = ref;
  if (!moved || form || view !== before || !$('#' + view).dataset.page) draw(view, form);
  const drawn = ref && !onOverview(ref) ? draw('review', form) : null;
  if (!moved) return drawn;
  settle();
  await drawn;
  if (page === ref && [document.body, $('#review')].includes(document.activeElement)) settle();
}

// Focus the control that was used here before, otherwise the start of the page.
function settle() {
  const {focus, y} = history.state ?? {};
  const control = focus && find(focus);
  if (control) {
    if (!ref) scrollTo(0, y);
    return control.focus({preventScroll: true});
  }
  if (!ref && document.activeElement === document.body && !depth && !focus) return; // first load
  const root = ref && !onOverview(ref) ? $('#review') : $('#' + view);
  const row = name => root.querySelector(`[data-ref="${CSS.escape(name)}"]`);
  const target = ref && onOverview(ref) && (row(ref) ?? row('workstream:' + parent(ref)));
  const start = target || root.querySelector('h1, h2') || root;
  if (!start.matches('a, button, [tabindex]')) start.tabIndex = -1;
  if (root.id === 'review') $('#detail').scrollTo(0, 0);
  start.focus({preventScroll: root.id === 'review'});
}

function remember(control) {
  if (control) history.replaceState({...history.state, depth, focus: key(control), y: scrollY}, '');
}

function open(next) {
  remember(pressed?.isConnected ? pressed : document.activeElement);
  next = resolve(next);
  if (next.startsWith('run:')) return location.assign('/run?' + encodeURIComponent(next.slice(4)));
  within = !!ref && !onOverview(ref);
  if (!within) opener = key(pressed?.isConnected ? pressed : document.activeElement);
  if (next !== ref) history.pushState({depth: ++depth, view}, '', address(next));
  $('#error').textContent = '';
  show(true);
}

// Leave the details and return to the control on the board that opened them.
function close() {
  if (depth > 0) history.pushState({depth: ++depth}, '', home());
  else history.replaceState({depth: 0}, '', home());
  $('#error').textContent = '';
  show(false);
  const control = opener && find(opener);
  (control ?? $('#' + view)).focus({preventScroll: true});
}

function back() {
  if (depth > 0) return history.back();
  history.replaceState({depth: 0}, '', home());
  show(true);
}

// Finding the same control again after a panel is redrawn

const controls = 'a, button, input, textarea, select, summary, details, time, [tabindex]';
function signature(node) {
  const own = {...node.dataset}, form = node.closest('form');
  const named = node.id || Object.keys(own).length;
  return JSON.stringify([node.tagName, node.id, own, node.name, node.getAttribute('aria-label'),
    node.type === 'radio' || node.type === 'checkbox' ? node.value : '',
    named || node.matches('input, textarea, select') ? '' : (node.querySelector('summary') ?? node).textContent,
    form && form !== node ? [form.id, {...form.dataset}] : 0]);
}
const alike = (root, sign) => [...root.querySelectorAll(controls)].filter(node => signature(node) === sign);

function key(node) {
  const root = node.closest(names.map(name => '#' + name).join()) ?? document.body, sign = signature(node);
  return {root: root.id, sign, nth: alike(root, sign).indexOf(node)};
}
const find = ({root, sign, nth}) => alike(root ? $('#' + root) : document.body, sign)[nth];

function changed(field) {
  if (field.type === 'radio' || field.type === 'checkbox') return field.checked !== field.defaultChecked;
  if (field.tagName !== 'SELECT') return field.value !== field.defaultValue;
  const options = [...field.options];
  return field.value !== (options.find(option => option.defaultSelected) ?? options[0])?.value;
}

function snapshot(root, form) {
  return [...root.querySelectorAll('input, textarea, select, details')]
    .filter(node => node.tagName === 'DETAILS' || (!form?.contains(node) && changed(node)))
    .map(node => ({key: key(node), value: node.value, checked: node.checked, open: node.open}));
}

function restore(root, saved = []) {
  for (const {key, value, checked, open} of saved) {
    const node = find(key);
    if (!node) continue;
    if (node.tagName === 'DETAILS') node.open = open;
    else if (node.type === 'radio' || node.type === 'checkbox') node.checked = checked;
    else if (!changed(node)) node.value = value;
  }
}

// What panels can do. A failed save shows its message here and also rejects.

const actions = {
  get ref() { return ref; },
  open, back,
  refresh() { $('#error').textContent = ''; return load(); },
  review: body => save('/review', body, 'Review saved.', submitted),
  decide: body => save('/intent', body, 'Decision saved.', submitted),
  propose: body => save('/intent', body, 'Proposal saved.', submitted),
  watch: (body, done) => save('/watch', body, done, submitted),
  impact: run => call('/impact' + (run ? '?' + new URLSearchParams({run}) : '')),
  files: () => call('/files'),
  file: path => call('/file?' + new URLSearchParams({path})),
  markSeen: () => save('/visit', {seq: project?.as_of.seq, tree: project?.as_of.tree}, 'Marked as seen.'),
  code: (target, worktree) => call('/code?' + new URLSearchParams({target, worktree})),
  run: id => call('/data?' + encodeURIComponent(id)),
  diff: (worktree, path) => call('/diff?' + new URLSearchParams({worktree, path}))
};

addEventListener('click', event => {
  submitted = null;
  pressed = event.target.closest?.('a, button, summary, [tabindex]');
  if (pressed?.matches('a[href]')) remember(pressed);
}, true);
addEventListener('submit', event => submitted = event.target, true);
addEventListener('hashchange', () => {
  depth = history.state?.depth ?? depth + 1;
  if (!history.state) history.replaceState({depth}, '');
  $('#error').textContent = '';
  show(true);
});
$('#refresh').onclick = $('#retry').onclick = actions.refresh;
$('#back').onclick = () => { within = false; back(); };
$('#close').onclick = close;
$('.seen').onclick = () => actions.markSeen().catch(() => {});

// Full time on hover and focus
const tip = $('#tip');
function hint(event) {
  const time = event.target.closest?.('[data-tip], time[data-full]');
  tip.hidden = !time;
  if (!time) return;
  tip.textContent = time.dataset.tip ?? time.dataset.full;
  if (!time.dataset.tip) time.setAttribute('aria-describedby', 'tip');
  const box = time.getBoundingClientRect();
  tip.style.left = Math.max(8, Math.min(box.left, innerWidth - tip.offsetWidth - 8)) + 'px';
  tip.style.top = (box.bottom + tip.offsetHeight + 8 > innerHeight ? box.top - tip.offsetHeight - 4 : box.bottom + 4) + 'px';
}
addEventListener('mouseover', hint);
addEventListener('focusin', hint);
addEventListener('focusout', () => tip.hidden = true);
addEventListener('scroll', () => tip.hidden = true, true);
addEventListener('keydown', event => {
  if (event.key !== 'Escape') return;
  if (tip.hidden && !$('#detail').hidden) close();
  tip.hidden = true;
 });

history.scrollRestoration = 'manual';
await Promise.all(names.map(async name => {
  const folder = ['overview', 'review'].includes(name) ? name : 'pages';
  try { panels[name] = await import(`/${folder}/${name}.js`); }
  catch (error) { console.error(error); }
}));
ref = current();
if (views.includes(location.hash.slice(1))) view = location.hash.slice(1);
place();
load();
