'use strict';
// Every string from the server goes in through textContent. No innerHTML anywhere.
const token = new URLSearchParams(location.search).get('t');
const $ = s => document.querySelector(s);
const SVGNS = 'http://www.w3.org/2000/svg';
const ICONS = {
  menu: 'M4 6h16M4 12h12M4 18h16', side: 'M3 6a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2ZM9 4v16',
  left: 'm14 6-6 6 6 6', right: 'm10 6 6 6-6 6', down: 'm6 9 6 6 6-6', plus: 'M12 5v14M5 12h14',
  chat: 'M20 11a8 8 0 1 0-3 6l3 2-1-4a8 8 0 0 0 1-4Z', code: 'm8 7-5 5 5 5m8-10 5 5-5 5M14 5l-4 14',
  search: 'M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14ZM20 20l-4-4', clock: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18ZM12 7v5l3 2',
  library: 'M5 4v16M10 4v16M14 5l5 15', plug: 'M9 3v5m6-5v5M7 8h10v3a5 5 0 0 1-10 0Zm5 8v5', more: 'M5 12h.01M12 12h.01M19 12h.01',
  branch: 'M7 3v0a2 2 0 1 0 0 4 2 2 0 0 0 0-4Zm0 4v10m0 0a2 2 0 1 0 0 4 2 2 0 0 0 0-4ZM17 5a2 2 0 1 0 0 4 2 2 0 0 0 0-4Zm0 4c0 4-6 3-10 8',
  repo: 'M6 4h12v16H7a2 2 0 0 1-2-2V5ZM5 18a2 2 0 0 1 2-2h11', laptop: 'M5 6h14v9H5ZM3 19h18', cloud: 'M7 18a4 4 0 0 1 0-8 5 5 0 0 1 10 1 3.500 3.500 0 0 1 0 7Z',
  globe: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18ZM3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18', file: 'M7 3h7l5 5v13H7ZM14 3v5h5',
  diff: 'M12 4v8M8 8h8M8 18h8', term: 'm5 7 5 5-5 5M12 18h7', brain: 'M6 7h.01M18 8h.01M11 17h.01M6 7l12 1M6 7l5 10M18 8l-7 9',
  proof: 'M12 3 4 6v6c0 5 8 9 8 9s8-4 8-9V6Zm-3 9 2 2 4-4', send: 'M12 19V5m-6 6 6-6 6 6', stop: 'M7 7h10v10H7Z', pause: 'M9 6v12M15 6v12',
  play: 'm8 5 11 7-11 7Z', clip: 'm20 11-8 8a5 5 0 0 1-7-7l8-8a3.500 3.500 0 0 1 5 5l-8 8a2 2 0 0 1-3-3l7-7', slash: 'M5 4h14v16H5ZM14 8l-4 8',
  floor: 'M12 3 21 8l-9 5-9-5ZM3 8v7l9 5 9-5V8M12 13v7',
  close: 'M6 6l12 12M18 6 6 18', reload: 'M19 12a7 7 0 1 1-2-5l2 2m0-5v5h-5', trash: 'M5 7h14M10 7V4h4v3m-7 0 1 13h8l1-13'
};
function icon(name) {
  const s = document.createElementNS(SVGNS, 'svg'), p = document.createElementNS(SVGNS, 'path');
  s.setAttribute('viewBox', '0 0 24 24'); p.setAttribute('d', ICONS[name]); s.append(p); return s;
}
function h(tag, props = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k.startsWith('on')) e[k] = v; else if (k === 'class') e.className = v; else if (v !== undefined && v !== false) e.setAttribute(k, v === true ? '' : v);
  }
  e.append(...kids.flat().filter(k => k !== null && k !== undefined && k !== false));
  return e;
}
const btn = (label, onclick, props = {}) => h('button', {type: 'button', ...props, onclick}, ...[label].flat());
const ibtn = (name, title, onclick, cls = '') => btn(icon(name), onclick, {class: 'icon ' + cls, title, 'aria-label': title});

function toast(text, bad) {
  const t = h('div', {class: 'glass toast' + (bad ? ' bad' : '')}, text);
  $('#toasts').append(t); if (bad) t.setAttribute('role', 'alert'); setTimeout(() => t.remove(), bad ? 6000 : 2200);
}
async function request(path, options = {}) {
  const r = await fetch(path, {...options, headers: {'X-Token': token}});
  const data = await r.json();
  if (!r.ok) throw new Error(data.error || r.statusText);
  return data;
}
// brain reads follow the open session's brain
const get = (path, q = {}) => request(path + '?' + new URLSearchParams(S.boot && /graph|page|search|state/.test(path) ? {brain: current()?.brain || '', ...q} : q));
const act = (name, body = {}) => request('/api/' + name, {method: 'POST', body: JSON.stringify(body)});
const safe = fn => async (...a) => { try { return await fn(...a); } catch (e) { toast(e.message, true); } };

// ---- state -------------------------------------------------------------------------------
const S = {boot: null, session: null, view: 'session', pane: null, mode: 'code', seen: 0, status: 'idle',
           back: [], fwd: [], closed: new Set(), repo: null, sidebarSig: '', drafts: {}, offline: false};
const narrow = matchMedia('(max-width: 960px)');  // same width as style.css
const sessions = () => S.boot.repos.flatMap(r => r.sessions.map(s => ({...s, repo: r.path, repoName: r.name})));
const current = () => sessions().find(s => s.id === S.session);
const repo = () => current()?.repo || (S.boot.repos.find(r => r.path === S.repo) || S.boot.repos.find(r => r.path === S.boot.repo) || S.boot.repos[0]).path;
const repoName = () => S.boot.repos.find(r => r.path === repo()).name;

function go(view, session = S.session, record = true) {
  if (record && (view !== S.view || session !== S.session)) { S.back.push([S.view, S.session]); S.fwd = []; }
  S.view = view; S.session = session;
  if (narrow.matches) $('#app').classList.add('no-side');
  renderSidebar(true); renderMain();
}
function travel(from, to) {
  if (!from.length) return;
  to.push([S.view, S.session]);
  const [view, session] = from.pop();
  go(view, sessions().some(s => s.id === session) ? session : null, false);
}

// ---- menus and forms ---------------------------------------------------------------------
let menuAnchor = null, dismissed = null, pressed = null;  // pressed: where the last button was, in case a refresh replaced it
function closeMenu(refocus) { $('#menu').hidden = true; if (refocus && menuAnchor?.isConnected) menuAnchor.focus(); }
function menu(anchor, items, takeFocus = true) {
  const m = $('#menu');
  if (anchor === dismissed) { dismissed = null; return; }  // second click on the same button only closes it
  menuAnchor = anchor;
  m.replaceChildren(...items.filter(Boolean).map(it => {
    if (it === '-') return h('hr');
    if (typeof it === 'string') return h('div', {class: 'title'}, it);
    return btn([it.icon ? icon(it.icon) : null, h('span', {}, it.label), it.tick ? h('span', {class: 'tick'}, '✓') : it.hint ? h('span', {class: 'tick badge'}, it.hint) : null],
      () => { closeMenu(true); safe(it.run)(); }, {disabled: it.disabled, class: it.danger ? 'danger' : '', role: it.tick === undefined ? 'menuitem' : 'menuitemradio', 'aria-checked': it.tick === undefined ? undefined : String(!!it.tick)});
  }));
  m.hidden = false;
  const a = anchor.isConnected || !pressed ? anchor.getBoundingClientRect() : pressed, w = m.offsetWidth, ht = m.offsetHeight;
  m.style.left = Math.max(8, Math.min(a.left, innerWidth - w - 8)) + 'px';
  m.style.top = (a.bottom + ht + 8 > innerHeight ? Math.max(8, a.top - ht - 8) : a.bottom + 6) + 'px';
  if (takeFocus) m.querySelector('button:enabled')?.focus({preventScroll: true});
}
let cancelForm = () => {};
function form(title, fields, ok = 'Save') {
  return new Promise(resolve => {
    cancelForm();
    const inputs = {}, before = document.activeElement;
    const rows = fields.map(f => {
      let input;
      if (f.options) input = h('select', {}, f.options.map(o => h('option', {value: o[0], selected: o[0] === f.value}, o[1])));
      else if (f.area) input = h('textarea', {class: 'field', rows: 4});
      else input = h('input', {type: f.type || 'text', placeholder: f.placeholder, required: f.required, min: f.min});
      if (!f.options) input.value = f.value ?? '';
      inputs[f.name] = input;
      return h('label', {class: 'f'}, f.label, input);
    });
    const done = v => { cancelForm = () => {}; $('#modal').hidden = true; $('#app').inert = false; if (before?.isConnected) before.focus(); resolve(v); };
    const box = h('form', {class: 'glass', role: 'dialog', 'aria-modal': 'true', 'aria-label': title, onsubmit: e => { e.preventDefault(); done(Object.fromEntries(Object.entries(inputs).map(([k, v]) => [k, v.value]))); }},
      h('h2', {}, title), rows, h('div', {class: 'row'}, h('span', {class: 'spacer'}), btn('Cancel', () => done(null)), h('button', {class: 'primary', type: 'submit'}, ok)));
    $('#modal').replaceChildren(box); $('#modal').hidden = false; $('#app').inert = true;
    cancelForm = () => done(null); (box.querySelector('input,textarea') || box.querySelector('button')).focus();
  });
}

// ---- actions -----------------------------------------------------------------------------
let asked = 0, shown = 0;
async function refresh() {
  const n = ++asked, boot = await get('/api/boot', {repo: S.boot.repos.some(r => r.path === repo()) ? repo() : ''});
  if (n < shown) return;  // a slower, older answer must not undo a newer one
  shown = n; S.boot = boot;
  if (S.session && !current()) { S.session = null; if (S.view === 'session') renderMain(); }
  if (S.view === 'session' && $('#main h1')) $('#main h1').textContent = current()?.title || 'New session';
  renderSidebar(); updateStatusbar(); syncPane();
}
// a new session is a blank screen: pick the folder or repo and where it runs, then just type
async function newSession(path = repo()) {
  S.repo = path; go('session', null); $('#prompt')?.focus(); return true;
}
// made on the first message, named after it: each session is its own project with its own brain
async function ensureSession(text = '') {
  if (S.session) return true;
  const path = repo(), words = text.startsWith('/') ? '' : text.replace(/[^\p{L}\p{N} ]+/gu, ' ').trim().split(/\s+/).slice(0, 4).join(' ').slice(0, 36);
  let made;
  for (let n = 1; !made; n++) {
    try { made = await act('new_session', /[a-z0-9]/i.test(words) ? {repo: path, game: n > 1 ? `${words} ${n}` : words} : {repo: path}); }
    catch (e) { if (n > 9 || !/already has a session/.test(e.message)) throw e; }
  }
  await refresh(); go('session', made.id); return true;
}
async function send(text) {
  await ensureSession(text);
  await act(localStorage.getItem('yak.where') === 'cloud' ? 'cloud' : 'send', {session: S.session, text});
  poll(true); return true;
}
async function addRepo(from) {
  const own = from === 'github' ? {native: false} : await act('browse', {});
  const path = own.native ? own.path : await pickProject(from);
  if (!path) return false;
  toast('Opening…');
  S.repo = (await act('add_folder', {path})).path; await refresh(); go('session', null); toast('Folder added');
  return true;
}
async function setting(change) { await ensureSession(); await act('settings', {session: S.session, ...change}); await refresh(); }
async function sideChat(s, agent) { const {id} = await act('side_chat', {session: s.id, agent}); await refresh(); go('session', id); }
function sessionMenu(anchor, s) {
  menu(anchor, [
    {label: 'Talk to an agent…', icon: 'chat', run: async () => {
      const {agents} = await get('/api/agents', {repo: s.repo});
      menu(anchor, ['Side chat: nothing to review, decisions go to the Lead', {label: 'About this session', run: () => sideChat(s)},
        ...agents.map(a => ({label: a.replace('gm/', ''), icon: 'branch', run: () => sideChat(s, a)}))]);
    }},
    {label: 'Rename', run: async () => { const v = await form('Rename session', [{name: 'title', label: 'Name', value: s.title, required: true}]); if (v) { await act('rename', {session: s.id, ...v}); await refresh(); } }},
    s.parent ? null : {label: 'Run plans without asking', tick: !!s.auto, run: async () => { await act('settings', {session: s.id, auto: !s.auto}); await refresh(); }},
    {label: 'Stop', icon: 'stop', disabled: !['working', 'waiting'].includes(s.status), run: () => act('stop', {session: s.id})},
    '-',
    {label: 'Delete…', icon: 'trash', danger: true, run: async () => { if (!await form(`Delete “${s.title}” and its messages?`, [], 'Delete')) return; await act('delete', {session: s.id}); delete S.drafts[s.id]; await refresh(); toast('Deleted'); }}
  ]);
}

// ---- sidebar -----------------------------------------------------------------------------
function markMode() { for (const [m, t] of [['chat', 'Chat'], ['code', 'Code']]) $(`.seg [aria-label="${t}"]`)?.setAttribute('aria-pressed', String(m === S.mode)); }
function setMode(mode) { S.mode = mode; $('#app').classList.toggle('mode-code', mode === 'code'); $('#app').classList.toggle('mode-chat', mode === 'chat'); markMode(); if (mode === 'chat') showPane(null); }
function renderSidebar(force) {
  const b = S.boot;
  const sig = JSON.stringify([b.repos.map(r => [r.path, r.sessions.map(s => ({...s, updated: 0}))]), b.account, b.failures, b.limit, b.tokens, S.session, S.view, b.schedules.length, [...S.closed]]);
  if (!force && sig === S.sidebarSig) return;
  S.sidebarSig = sig;
  const bar = $('#sidebar'), top = bar.querySelector('.list')?.scrollTop || 0;
  const key = x => `${x.closest('.item')?.dataset.id || ''}|${x.getAttribute('aria-label') || x.title || x.textContent}`;
  const focused = bar.contains(document.activeElement) ? key(document.activeElement) : null;
  const nav = (label, ic, view, badge) => btn([icon(ic), label, badge ? h('span', {class: 'badge' + (view === 'status' ? ' hot' : '')}, String(badge)) : null],
    () => view === 'new' ? safe(newSession)() : go(view), {class: S.view === view ? 'on' : '', 'aria-current': S.view === view ? 'page' : undefined});
  const groups = b.repos.map(r => h('div', {class: 'group' + (S.closed.has(r.path) ? ' closed' : '')},
    h('div', {class: 'head'},
      btn([r.name, icon('down')], () => { S.closed.has(r.path) ? S.closed.delete(r.path) : S.closed.add(r.path); renderSidebar(true); }, {title: r.path, 'aria-expanded': String(!S.closed.has(r.path))}),
      ibtn('plus', 'New session in ' + r.name, safe(() => newSession(r.path)))),
    r.sessions.filter(s => !s.parent).flatMap(s => [s, ...r.sessions.filter(c => c.parent === s.id)]).map(s => h('div', {class: 'item' + (s.parent ? ' sub' : '') + (s.id === S.session && S.view === 'session' ? ' on' : ''), 'data-id': s.id},
      btn([s.scheduled ? icon('clock') : null, h('span', {class: 't'}, s.title)], () => go('session', s.id), {title: s.title}),
      ibtn('branch', 'Changes and branches', () => { go('session', s.id); setMode('code'); showPane('diff'); }, 'act code-only'),
      ibtn('more', 'Session options', e => sessionMenu(e.currentTarget, {...s, repo: r.path}), 'act'),
      h('span', {class: 'dot ' + s.status, title: s.status, role: 'img', 'aria-label': s.status})))));
  const five = b.limit?.utilization;
  bar.replaceChildren(
    h('div', {class: 'lights'},
      btn('', () => showPane(null), {class: 'r', title: 'Close side pane', 'aria-label': 'Close side pane'}),
      btn('', () => $('#app').classList.add('no-side'), {class: 'y', title: 'Hide sidebar', 'aria-label': 'Hide sidebar'}),
      btn('', () => document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen(), {class: 'g', title: 'Full screen', 'aria-label': 'Full screen'}),
      h('div', {class: 'brand'}, h('img', {src: '/logo.svg', alt: ''}), 'Yak')),
    h('div', {class: 'row'},
      ibtn('menu', 'Hide sidebar', () => $('#app').classList.add('no-side')),
      ibtn('side', 'Toggle side pane', () => showPane(S.pane ? null : 'browser')),
      ibtn('left', 'Back', () => travel(S.back, S.fwd)), ibtn('right', 'Forward', () => travel(S.fwd, S.back)),
      h('span', {class: 'spacer'}),
      h('div', {class: 'seg'}, h('span', {class: 'thumb'}), ibtn('chat', 'Chat', () => setMode('chat')), ibtn('code', 'Code', () => setMode('code')))),
    h('nav', {class: 'nav'}, nav('New', 'plus', 'new'), nav('Search', 'search', 'search'), nav('Scheduled', 'clock', 'scheduled', b.schedules.length || 0),
      nav('Dashboard', 'proof', 'dashboard'), nav('Floor', 'floor', 'floor'), nav('Loops', 'brain', 'loops'), nav('Scripts', 'term', 'code'), nav('Your library', 'library', 'library'), nav('Plugins & skills', 'plug', 'plugins'),
      btn([icon('more'), 'More', b.failures ? h('span', {class: 'badge hot'}, String(b.failures)) : null], e => menu(e.currentTarget, [
        {label: 'Usage, jobs & failures', icon: 'proof', hint: b.failures ? b.failures + ' open' : '', run: () => go('status')},
        {label: 'Fix open failures', disabled: !b.failures, run: () => { go('session'); return send('/improve'); }},
        {label: 'Pause all workers', icon: 'pause', run: async () => { await act('pause_all', {paused: true}); toast('All paused'); }},
        {label: 'Resume all workers', icon: 'play', run: async () => { await act('pause_all', {paused: false}); toast('Resumed'); }},
        '-', {label: 'Open folder…', icon: 'plus', run: safe(addRepo)}, {label: 'Open from GitHub…', icon: 'repo', run: safe(() => addRepo('github'))}, {label: 'Keyboard shortcuts', run: () => go('shortcuts')}]))),
    h('div', {class: 'list'}, groups),
    h('div', {class: 'foot'},
      btn([h('span', {class: 'avatar'}, (b.account.name || '?')[0].toUpperCase()), h('span', {class: 't'}, `${b.account.name.split('@')[0]} · ${b.account.plan}`), icon('down')],
        e => menu(e.currentTarget, [b.account.name, b.account.plan, '-', {label: 'Usage, jobs & failures', run: () => go('status')},
          {label: b.account.loggedIn ? 'Sign out: run `claude /logout`' : 'Sign in: run `claude /login`', disabled: true}]), {class: 'who'}),
      h('span', {class: 'ring', style: `--p:${Math.round((five ?? 0) * 100)}%`, title: five === undefined ? `${b.tokens} tokens used by Yak in this repo` : `${Math.round(five * 100)}% of current usage window`})));
  bar.querySelector('.list').scrollTop = top;
  if (focused) [...bar.querySelectorAll('button')].find(x => key(x) === focused)?.focus({preventScroll: true});
  markMode();
}

// ---- main views --------------------------------------------------------------------------
function header(title) {
  const paneBtn = (name, ic, label) => {
    const b = ibtn(ic, label, () => showPane(S.pane === name ? null : name), 'code-only' + (S.pane === name ? ' on' : ''));
    b.dataset.pane = name; b.setAttribute('aria-pressed', String(S.pane === name)); return b;
  };
  return h('header', {},
    ibtn('side', 'Toggle sidebar', () => $('#app').classList.toggle('no-side')),
    h('h1', {}, title),
    paneBtn('browser', 'globe', 'Browser'), paneBtn('files', 'file', 'Files'), paneBtn('diff', 'diff', 'Changes'),
    paneBtn('terminal', 'term', 'Terminal'), paneBtn('brain', 'brain', 'Second brain'), paneBtn('proof', 'proof', 'Proof'));
}
function renderMain() {
  $('#main').classList.remove('fresh');
  const views = {code: body => codeView(body), floor: body => floorView(body), loops: body => loopsView(body), dashboard: body => dashboardView(body), session: sessionView, search: searchView, scheduled: scheduledView, library: libraryView, plugins: pluginsView, status: statusView, shortcuts: shortcutsView};
  const titles = {code: 'Scripts', floor: 'Floor', loops: 'Loops', dashboard: 'Dashboard', session: current()?.title || 'New session', search: 'Search', scheduled: 'Scheduled tasks', library: 'Your library', plugins: 'Plugins & skills', status: 'Usage, jobs & failures', shortcuts: 'Keyboard shortcuts'};
  const body = h('div', {class: 'col'});
  syncPane();
  $('#main').replaceChildren(header(titles[S.view]), h('div', {class: 'scroll', id: 'scroll'}, body));
  safe(views[S.view])(body);
}
function sessionView(body) {
  body.id = 'log'; body.setAttribute('role', 'log'); S.seen = 0;
  const id = S.session || '', side = !!current()?.parent;
  const area = h('textarea', {id: 'prompt', rows: 2, 'aria-label': 'Message', placeholder: side ? 'Talk to this agent…' : 'Ask Yak…  ( / for commands )'});
  area.value = S.drafts[id] || '';
  const set = text => { area.value = text; area.oninput(); };
  const submit = async () => {
    const text = area.value.trim(); if (!text) return;
    set(''); closeMenu();
    if (text === '/details') { localStorage.setItem('yak.details', localStorage.getItem('yak.details') === 'on' ? 'off' : 'on'); renderMain(); return; }
    if (await safe(send)(text)) return;
    S.drafts[id] = text;  // not sent: give the words back
    if (area.isConnected) set(text); else if ($('#prompt') && !$('#prompt').value) { $('#prompt').value = text; $('#prompt').oninput(); }
  };
  area.onkeydown = e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); submit(); } if (e.key === '/' && !area.value && !side) commandMenu(slash, false); if (e.key === 'ArrowDown' && !$('#menu').hidden) { e.preventDefault(); $('#menu button:enabled')?.focus(); } };
  area.oninput = () => { S.drafts[id] = area.value; if (area.value !== '/') closeMenu(); area.style.height = 'auto'; area.style.height = area.scrollHeight + 'px'; };
  // keeps what is already typed or attached as the command's argument
  const insert = text => { const rest = area.value === '/' ? '' : area.value; set(rest ? text.trimEnd() + ' ' + rest : text); area.focus(); };
  const commands = [['/do ', 'Quick: one Claude does it directly, no workers'], ['/details', 'Show or hide the working details'], ['/ingest ', 'Add a file to the second brain'], ['/keep ', 'Save the last answer to the brain'], ['/lint', 'Check the wiki'],
    ['/improve', 'Fix open failures'], ['/fails', 'Failures and timings'], ['/usage', 'Tokens per role'], ['/status', 'Workers'], ['/digest', 'Shipped and prevented'], ['/new', 'Fresh Lead memory']];
  const commandMenu = safe(async (anchor, takeFocus) => {
    const {skills} = await get('/api/skills', {repo: repo()});
    if (!anchor.isConnected || (!takeFocus && area.value !== '/')) return;
    menu(anchor, ['Commands', ...commands.map(([c, d]) => ({label: c.trim(), hint: d, run: () => insert(c)})), '-', `Your skills (${skills.length})`,
      ...skills.map(s => ({label: s.name, run: () => insert(`Use the ${s.name} skill: `)}))], takeFocus);
  });
  const slash = ibtn('slash', 'Commands and skills', () => commandMenu(slash, true));
  slash.hidden = side;  // an agent takes plain words only
  const stop = ibtn('stop', 'Stop', safe(async () => { if (S.session) { await act('stop', {session: S.session}); toast('Stopping'); } }), 'round danger');
  stop.id = 'stop'; stop.hidden = true;
  const composer = h('div', {class: 'composer glass'}, area, h('div', {class: 'row'},
    ibtn('clip', 'Attach files', () => $('#upload').click()), slash, h('span', {class: 'spacer'}),
    stop, ibtn('send', 'Send', submit, 'round primary')));
  $('#main').classList.toggle('fresh', !S.session);
  if (!S.session) $('#main').append(h('h2', {class: 'greet'}, 'What are we building?'));
  $('#main').append(composer, h('div', {class: 'statusbar', id: 'statusbar'}));
  Perch.sit(composer);
  if (area.value) area.oninput();
  updateStatusbar(); poll(true);
}

// Yak talks; the working noise (tool calls, plans, dumps) stays hidden until /details
function plain(text) {
  if (/^(  |committed your|running your pass|proving the|proof |\/|wiki lint: clean)/.test(text)) return '';
  if (/^(error|failed|cannot integrate|blocked by pass gates|not merged|could not merge|refused)/.test(text))
    return 'That did not go through: ' + text.replace(/^(error|failed):\s*/, '').split('\n')[0].slice(0, 160) + '\nType /details for the rest.';
  if (/usage limit/.test(text)) return 'You have hit your subscription limit for now.';
  return text.replace(/\nChanged: .*/s, '');
}
// enough markdown to read well, built as elements (never as HTML). Code is folded away.
function rich(text) {
  const inline = line => line.split(/(\*\*[^*]+\*\*|`[^`]+`)/).map(p => p.startsWith('**') && p.length > 4 ? h('b', {}, p.slice(2, -2)) : p.startsWith('`') && p.length > 2 ? h('code', {}, p.slice(1, -1)) : p);
  return text.split(/```/).flatMap((part, i) => {
    if (i % 2) return [h('details', {}, h('summary', {}, 'Show code'), h('pre', {}, part.replace(/^\w*\n/, '')))];
    return part.replace(/^\n+|\n+$/g, '').split('\n').map(line => {
      const head = line.match(/^#{1,4} (.*)/), item = line.match(/^\s*(?:[-*]|(\d+\.)) (.*)/);
      if (head) return h('div', {class: 'mdh'}, ...inline(head[1]));
      if (item) return h('div', {class: 'mdli'}, h('span', {}, item[1] || '•'), h('span', {}, ...inline(item[2])));
      return h('div', {class: line ? 'mdp' : 'mdgap'}, ...inline(line));
    });
  });
}
const EFFORTS = ['low', 'medium', 'high', 'xhigh', 'max'];
// the Lead's model is per session; every other role's model and effort is per project
function modelMenu(anchor, leadId) {
  const choices = Object.entries(S.boot.choices);
  const again = items => setTimeout(() => menu(anchor, items), 0);
  const save = (role, change) => async () => { await act('role_model', {repo: repo(), role, ...change}); await refresh(); };
  const role = (name, m) => again([`${name}: model`, ...choices.map(([id, label]) => ({label, tick: id === m.id, run: save(name, {model: id})})),
    '-', `${name}: effort`, ...EFFORTS.map(x => ({label: x, tick: x === m.effort, run: save(name, {effort: x})}))]);
  menu(anchor, ['Lead model', ...choices.map(([id, label]) => ({label, tick: id === leadId, run: () => setting({model: id})})),
    '-', 'Workers and helpers', ...Object.entries(S.boot.models).filter(([k]) => k !== 'lead').map(([k, m]) => ({label: `${k}: ${m.label} · ${m.effort}`, run: () => role(k, m)}))]);
}
function updateStatusbar() {
  const bar = $('#statusbar'); if (!bar) return;
  const s = current(), lead = S.boot.models.lead;
  const modelId = s?.lead?.id || lead.id, effort = s?.lead?.effort || lead.effort;
  const known = [...new Map(Object.values(S.boot.models).filter(m => m.id).map(m => [m.id, m.label])).entries()];
  const label = S.boot.choices[modelId] || known.find(k => k[0] === modelId)?.[1] || lead.label;
  const sig = JSON.stringify([repo(), s?.brain, modelId, effort, s?.auto, s?.id, known, S.boot.models, S.boot.full]);
  if (bar.dataset.sig === sig) return;
  bar.dataset.sig = sig;
  bar.replaceChildren(
    btn([icon('repo'), repoName()], e => menu(e.currentTarget, ['Repository',
      ...S.boot.repos.map(r => ({label: r.name, tick: r.path === repo(), run: () => { if (r.path === repo()) return; S.repo = r.path; go('session', S.session ? r.sessions[0]?.id || null : null); }})),
      '-', {label: 'Open folder…', icon: 'plus', run: safe(addRepo)}, {label: 'Open from GitHub…', icon: 'repo', run: safe(() => addRepo('github'))}])),
    (() => {
      const cloud = localStorage.getItem('yak.where') === 'cloud';
      const pick = where => () => { localStorage.setItem('yak.where', where); renderMain(); };
      return btn([icon(cloud ? 'cloud' : 'laptop'), cloud ? 'Cloud' : 'Local'], e => menu(e.currentTarget, ['Where work runs',
        {label: 'Local (this computer)', icon: 'laptop', tick: !cloud, run: pick('local')},
        {label: 'Cloud (Claude Code on the web)', icon: 'cloud', tick: cloud, run: pick('cloud')}]));
    })(),
    ibtn('branch', 'Branches', safe(async e => {
      const anchor = e.currentTarget, b = await get('/api/branches', {repo: repo()});
      menu(anchor, [`On ${b.current}${b.dirty ? ' (uncommitted changes)' : ''}\nProven work merges into ${b.target}`, '-',
        {label: 'Uncommitted changes', icon: 'diff', run: () => openDiff('')},
        ...b.branches.filter(x => x !== b.target).reverse().slice(0, 30).map(x => ({label: x, icon: 'branch', run: () => openDiff(x)}))]);
    })),
    btn([icon('brain'), s?.brain || 'main'], safe(async e => {
      const anchor = e.currentTarget, {brains} = await get('/api/brains', {repo: repo()});
      const pick = b => () => setting({brain: b});
      menu(anchor, ['Brain for this session\nStored in this project only', ...brains.map(b => ({label: b || 'main', icon: 'brain', tick: b === (s?.brain || ''), run: pick(b)})), '-',
        {label: 'New brain…', icon: 'plus', disabled: !S.session, run: async () => {
          const v = await form('New brain', [{name: 'name', label: 'Name', required: true}], 'Create');
          if (v?.name.trim()) { await act('brain_new', {session: S.session, name: v.name}); await refresh(); }
        }}]);
    }), {title: 'Second brain'}),
    h('span', {class: 'spacer'}),
    ...(s?.parent ? [h('span', {class: 'note'}, 'Side chat: read-only, decisions go to the Lead')] : [
    btn([h('span', {}, 'Auto-run'), h('span', {class: 'badge' + (s?.auto || S.boot.full ? ' hot' : '')}, s?.auto || S.boot.full ? 'on' : 'off')],
      safe(() => setting({auto: !s?.auto})), {'aria-pressed': String(!!s?.auto), title: 'Run plans without asking. Merging always asks.'}),
    btn(label, e => modelMenu(e.currentTarget, modelId), {title: 'Models'}),
    btn([h('span', {}, effort[0].toUpperCase() + effort.slice(1)), h('span', {class: 'pill'}, h('i', {style: `width:${(EFFORTS.indexOf(effort) + 1) * 5.6}px`}))],
      e => menu(e.currentTarget, ['Effort', ...EFFORTS.map(x => ({label: x[0].toUpperCase() + x.slice(1), tick: x === effort, run: () => setting({effort: x})}))]), {title: 'Effort'})]));
}

function addEvent(log, ev) {
  if (ev.kind === 'you') log.append(h('div', {class: 'msg you'}, ev.text));
  else if (ev.kind === 'changes') {
    if (!ev.files.length) return;
    const count = name => ev.files.reduce((n, f) => n + (f[name] || 0), 0);
    log.append(h('details', {class: 'card receipt'}, h('summary', {}, `${ev.files.length} files changed`,
      h('span', {class: 'plus'}, `+${count('added')}`), h('span', {class: 'minus'}, `−${count('deleted')}`)),
      ev.files.map(f => h('div', {class: 'file-count'}, h('code', {}, f.path),
        f.added == null ? h('span', {}, 'Binary') : h('span', {}, `+${f.added} / −${f.deleted}`))),
      btn('View diff', () => showPane('diff', ev.branch))));
  } else if (ev.kind === 'usage') {
    log.append(h('div', {class: 'receipt usage'}, `${ev.model || 'Lead'} · ${ev.input_tokens.toLocaleString()} in · ${ev.output_tokens.toLocaleString()} out` +
      (ev.cache_read_input_tokens ? ` · ${ev.cache_read_input_tokens.toLocaleString()} cache reads` : '') + ` · ${ev.seconds}s`));
  } else if (ev.kind === 'proof') {
    log.append(h('div', {class: 'card receipt'}, h('strong', {}, `Proof: ${ev.verdict}`), btn('View evidence', () => showPane('proof', ev.packet))));
  } else if (ev.kind === 'steer' || ev.kind === 'progress') {
    log.append(h('div', {class: 'msg live-note'}, ev.text));
  } else if (ev.kind === 'ask') {
    const card = h('div', {class: 'card ask'}, h('h3', {}, 'Needs you'), ev.text);
    const answer = a => safe(async () => {
      const row = card.querySelector('.row'); row.remove();
      try { await act('send', {session: S.session, text: a}); } catch (e) { card.append(row); throw e; }
      poll(true);
    })();
    card.append(h('div', {class: 'row'}, btn('Yes', () => answer('y'), {class: 'primary'}), btn('No', () => answer('n'))));
    log.querySelectorAll('.card.ask .row').forEach(r => r.remove());
    log.append(card);
  } else {
    const full = localStorage.getItem('yak.details') === 'on';
    const said = full ? ev.text : plain(ev.text);
    if (said) log.append(h('div', {class: 'msg' + (ev.text.startsWith('  ') ? ' tool' : '')}, ...rich(said)));
  }
}
let polling = false;
async function poll(now) {
  if (polling || S.view !== 'session') return;
  const log = $('#log'); if (!log) return;
  if (!S.session) {
    if (!log.querySelector('.hero')) log.replaceChildren(h('div', {class: 'hero'}, h('img', {src: '/logo.svg', alt: ''}), h('h2', {}, 'What are we building?'), 'One chat. Agents build, Python proves, you decide.'));
    return;
  }
  polling = true;
  try {
    const id = S.session, data = await get('/api/events', {session: id, since: S.seen});
    if (id !== S.session || log !== $('#log')) return;
    const scroll = $('#scroll'), stick = scroll.scrollHeight - scroll.scrollTop - scroll.clientHeight < 80;
    S.offline = false;
    if (!S.seen && data.events.length) log.replaceChildren();
    if (!S.seen && !data.events.length && !log.children.length) log.replaceChildren(h('div', {class: 'hero'}, h('img', {src: '/logo.svg', alt: ''}), h('h2', {}, 'What are we building?'), 'One chat. Agents build, Python proves, you decide.'));
    for (const ev of data.events) addEvent(log, ev);
    const spoken = S.seen ? data.events.filter(e => e.kind !== 'you' && e.kind !== 'ask' && !e.text.startsWith('  ·')).reduce((n, e) => n + e.text.length, 0) : 0;
    Perch.tell(data.status, spoken);
    S.seen += data.events.length;
    if (data.status !== 'waiting') log.querySelectorAll('.card.ask .row').forEach(r => r.remove());
    const live = data.status === 'working', busy = log.querySelector('.working');
    $('#stop').hidden = !live && data.status !== 'waiting';
    if (!live) busy?.remove();
    else {
      const elapsed = Math.max(0, Date.now() / 1000 - (data.active_since || Date.now() / 1000));
      const label = elapsed >= 60 ? `In progress · ${Math.floor(elapsed / 60)} min` : 'In progress';
      const text = `${label}\n${data.progress || 'Waiting for the first worker update.'}`;
      const card = busy || h('div', {class: 'msg working live-note'});
      if (card.textContent !== text) card.textContent = text;
      const slot = elapsed >= 600 ? 3 + Math.floor((elapsed - 600) / 600) : elapsed >= 300 ? 2 : elapsed >= 120 ? 1 : 0;
      const seen = (log.dataset.progressMark || '').split(':');
      if (String(data.active_since) !== seen[0]) log.dataset.progressMark = `${data.active_since}:0`;
      if (slot > Number(log.dataset.progressMark.split(':')[1]) && data.active_since) {
        log.dataset.progressMark = `${data.active_since}:${slot}`;
        addEvent(log, {kind: 'progress', text: `Progress check · ${Math.floor(elapsed / 60)} min\n${data.progress}`});
      }
      if (!busy || data.events.length || card !== log.lastChild) log.append(card);
    }
    if (stick || now) scroll.scrollTop = scroll.scrollHeight;
  } catch (e) { if (!S.offline && current()) toast(e.message, true); S.offline = true; }  // say it once, not every poll
  finally { polling = false; if (log !== $('#log')) poll(true); }
}

async function searchView(body) {
  const results = h('div', {class: 'col'});
  let n = 0;
  const input = h('input', {'aria-label': 'Search', placeholder: 'Search sessions and the second brain', oninput: safe(async () => {
    const mine = ++n, r = await get('/api/search', {q: input.value, repo: repo()});
    if (mine !== n) return;
    results.replaceChildren(
      ...r.sessions.map(s => btn([icon('chat'), h('span', {}, `${s.title} — ${s.snippet}`)], () => go('session', s.session))),
      ...r.pages.map(p => btn([icon('brain'), h('span', {}, p.title)], () => { setMode('code'); showPane('brain', p.id); })));
    if (!results.children.length && input.value) results.append(h('div', {class: 'empty'}, 'Nothing found.'));
  })});
  body.append(input, results); input.focus();
}
function scheduledView(body) {
  const edit = async (t = {kind: 'daily', at: '08:47', minutes: 60, enabled: true}) => {
    const v = await form(t.id ? 'Edit task' : 'New scheduled task', [
      {name: 'title', label: 'Name', value: t.title, required: true}, {name: 'prompt', label: 'What should Yak do?', area: true, value: t.prompt},
      {name: 'repo', label: 'Repository', options: S.boot.repos.map(r => [r.path, r.name]), value: t.repo || repo()},
      {name: 'game', label: 'Project', options: [['', 'No project (whole folder)'], ...[...new Set(sessions().map(s => s.game).filter(Boolean))].map(g => [g, g])], value: t.game || ''},
      {name: 'kind', label: 'Schedule', options: [['daily', 'Every day at a time'], ['every', 'Every N minutes']], value: t.kind},
      {name: 'at', label: 'Time (daily)', type: 'time', value: t.at || '08:47'}, {name: 'minutes', label: 'Minutes (interval)', type: 'number', min: 5, value: t.minutes || 60},
      {name: 'auto', label: 'Plans', options: [['no', 'Wait for my OK'], ['yes', 'Run without asking (merge still asks)']], value: t.auto ? 'yes' : 'no'}]);
    if (v) { await act('schedule_save', {...t, ...v, auto: v.auto === 'yes'}); await refresh(); if (S.view === 'scheduled') renderMain(); toast('Scheduled'); }
  };
  body.append(h('div', {class: 'card'}, 'Tasks run while Yak is open. Each run is a new session.'),
    h('div', {}, btn([icon('plus'), 'New task'], safe(() => edit()), {class: 'primary'})),
    ...S.boot.schedules.map(t => h('div', {class: 'card'}, h('h3', {}, t.title), t.prompt,
      h('div', {class: 'row'},
        h('button', {type: 'button', class: 'switch' + (t.enabled ? ' on' : ''), title: 'Enabled', role: 'switch', 'aria-checked': String(t.enabled), onclick: safe(async e => {
          const knob = e.currentTarget; knob.classList.toggle('on');
          try { await act('schedule_save', {...t, enabled: !t.enabled}); } catch (err) { knob.classList.toggle('on'); throw err; }
          await refresh(); setTimeout(() => { if (S.view === 'scheduled') renderMain(); }, 350); })}),
        h('span', {class: 'badge'}, t.kind === 'daily' ? `daily ${t.at}` : `every ${t.minutes} min`),
        h('span', {class: 'badge'}, t.enabled ? 'next ' + new Date(t.next_run * 1000).toLocaleString() : 'off'),
        h('span', {class: 'spacer'}),
        ibtn('play', 'Run now', safe(async () => { const {id} = await act('schedule_run', {id: t.id}); await refresh(); go('session', id); })),
        btn('Edit', safe(() => edit(t))),
        ibtn('trash', 'Delete', safe(async () => { await act('schedule_delete', {id: t.id}); await refresh(); renderMain(); }), 'danger')))));
}
async function libraryView(body) {
  const [g, ev] = await Promise.all([get('/api/graph', {repo: repo()}), get('/api/evidence', {repo: repo()})]);
  body.append(h('div', {class: 'card'}, h('h3', {}, 'Second brain'), `${g.nodes.length} pages, ${g.edges.length} links`,
      h('div', {class: 'row'}, btn([icon('brain'), 'Open graph'], () => { setMode('code'); showPane('brain'); }, {class: 'primary'}))),
    h('div', {class: 'card'}, h('h3', {}, 'Proof packets'), ev.packets.length ? ev.packets.map(p => btn([icon('proof'), h('span', {}, `${p.verdict} · ${p.task}`)], () => { setMode('code'); showPane('proof', p.name); })) : 'None yet.'));
}
async function pluginsView(body) {
  const [p, s] = await Promise.all([get('/api/plugins', {repo: repo()}), get('/api/skills', {repo: repo()})]);
  const list = (title, rows) => h('div', {class: 'card'}, h('h3', {}, `${title} (${rows.length})`), rows.length ? rows.map(r => h('div', {}, r)) : 'None yet.');
  body.append(h('div', {class: 'card'}, 'Your Claude Code skills and plugins load into the Lead and workers automatically.'),
    list('Connected apps (MCP)', p.apps), list('Skills', s.skills.map(x => `${x.name} — ${x.description} [${x.source}]`)), list('Recipes', p.recipes), list('Lint rules', p.rules), list('Solved mistakes', p.lessons));
}
async function statusView(body) {
  const s = await get('/api/state', {repo: repo()});
  const card = (title, lines) => h('div', {class: 'card'}, h('h3', {}, title), lines.length ? lines.map(l => h('div', {}, l)) : 'Nothing.');
  body.append(
    card('Open failures', s.improve.open.map(i => `×${i.count}  ${i.requirement} → ${i.suggested}`)),
    h('div', {}, btn('Fix open failures', () => { go('session'); safe(send)('/improve'); }, {class: 'primary', disabled: !s.improve.open.length})),
    card('Tokens by role', Object.entries(s.usage).map(([k, v]) => `${k}: ${v.calls} calls, ${v.input_tokens} in, ${v.output_tokens} out`)),
    card('Step timings', Object.entries(s.improve.timings).map(([k, v]) => `${k}: median ${v.median_s}s, ${v.failures}/${v.runs} failed`)),
    card('Workers', Object.entries(s.jobs).slice(-12).map(([k, v]) => `${v.state}  ${k}`)),
    card('Exceptions for you', s.digest.exceptions.map(e => `${e.kind}: ${e.subject} — ${e.detail}`)),
    card('Wiki lint', s.lint));
}
function shortcutsView(body) {
  body.append(h('div', {class: 'card'}, ['Ctrl/⌘ K — search', 'Ctrl/⌘ Shift O — new session', 'Ctrl/⌘ B — sidebar', 'Ctrl/⌘ J — side pane', 'Enter — send', 'Shift Enter — new line', '/ — commands and skills', 'Esc — close menus'].map(x => h('div', {}, x))));
}

// ---- side panes --------------------------------------------------------------------------
let paneFor = '', paneArg = null, paneTimer = null, graphRun = 0;
const paneContext = () => `${repo()}|${current()?.brain || ''}`;
// files, changes, brain and proof belong to one repo and brain: follow the open session
function syncPane() { if (['files', 'diff', 'brain', 'proof'].includes(S.pane) && paneFor !== paneContext()) showPane(S.pane); }
function showPane(name, arg = null) {
  const inside = $('#pane').contains(document.activeElement);
  paneFor = paneContext(); S.pane = name; paneArg = arg; clearInterval(paneTimer); graphRun++;
  const app = $('#app');
  app.classList.toggle('has-pane', !!name);
  app.style.setProperty('--pane', name ? (app.dataset.width || Math.round(innerWidth * .38)) + 'px' : '0px');
  document.querySelectorAll('#main header [data-pane]').forEach(b => { b.classList.toggle('on', b.dataset.pane === name); b.setAttribute('aria-pressed', String(b.dataset.pane === name)); });
  if (!name) return $('#pane').replaceChildren();
  const tabs = [['browser', 'globe', 'Browser'], ['files', 'file', 'Files'], ['diff', 'diff', 'Changes'], ['terminal', 'term', 'Terminal'], ['brain', 'brain', 'Brain'], ['proof', 'proof', 'Proof']];
  const body = h('div', {class: 'pane-body'});
  $('#pane').replaceChildren(h('div', {class: 'tabs'}, tabs.map(([n, ic, label]) => btn([icon(ic), n === name ? label : null], () => showPane(n), {class: n === name ? 'on' : '', title: label, 'aria-label': label})),
    h('span', {class: 'spacer'}), ibtn('close', 'Close pane', () => showPane(null))), body);
  if (inside) $('#pane .tabs .on').focus();
  safe({browser: browserPane, files: filesPane, diff: diffPane, terminal: termPane, brain: brainPane, proof: proofPane}[name])(body);
}
const openDiff = ref => { setMode('code'); showPane('diff', ref); };

async function browserPane(body) {
  const address = h('input', {placeholder: 'Search or enter address', 'aria-label': 'Address'});
  const tabs = h('div', {class: 'browsertabs'}), img = h('img', {alt: 'Page', hidden: true}), note = h('div', {class: 'empty', role: 'status'}, 'Starting the browser…');
  const screen = h('div', {class: 'screen', tabindex: 0, role: 'application', 'aria-label': 'Web page. Shift Tab leaves it.'}, note, img);
  let view = {width: 1100, height: 720}, busy = false, url = null, tabSig = '';
  const failed = e => { note.textContent = e.message; note.hidden = false; };  // stays recoverable: the next good shot clears it
  const shot = async () => {
    if (busy || !body.isConnected || document.hidden) return;
    busy = true;
    try {
      const r = await fetch('/api/browser', {method: 'POST', headers: {'X-Token': token}, body: JSON.stringify({op: 'shot'})});
      if (!r.ok) throw new Error((await r.json()).error);
      const next = URL.createObjectURL(await r.blob()), old = url; url = next; img.src = next; if (old) URL.revokeObjectURL(old);
      img.hidden = false; note.hidden = true;
    } catch (e) { failed(e); } finally { busy = false; }
  };
  const step = async (op, args = {}) => {
    const s = await act('browser', {op, ...args});
    view = s.view; if (document.activeElement !== address) address.value = s.url === 'about:blank' ? '' : s.url;
    const sig = JSON.stringify([s.tabs, s.active]);
    if (sig !== tabSig) tabs.replaceChildren(...s.tabs.map((t, i) => h('div', {class: 'item' + (i === s.active ? ' on' : '')},
      btn(h('span', {}, t === 'about:blank' ? 'New tab' : t), () => run('select_tab', {index: i})), ibtn('close', 'Close tab', () => run('close_tab', {index: i}), 'act'))),
      ibtn('plus', 'New tab', () => run('new_tab')));
    tabSig = sig;
    await shot();
  };
  const run = safe(step);
  img.onclick = e => { screen.focus(); const r = img.getBoundingClientRect(); run('click', {x: (e.clientX - r.left) * view.width / r.width, y: (e.clientY - r.top) * view.height / r.height}); };
  let wheel = 0, timer = null;
  screen.onwheel = e => { e.preventDefault(); wheel += e.deltaY; clearTimeout(timer); timer = setTimeout(() => { run('scroll', {dy: wheel}); wheel = 0; }, 90); };
  const keys = []; let typing = false;
  const pump = async () => { if (typing) return; typing = true; while (keys.length) { const [op, args] = keys.shift(); await run(op, args); } typing = false; };
  screen.onkeydown = e => {
    if (e.metaKey || e.ctrlKey || (e.key === 'Tab' && e.shiftKey)) return;  // Shift Tab leaves the page
    if (e.key.length > 1 && !/^(Enter|Tab|Backspace|Delete|Escape|Home|End|PageUp|PageDown|Arrow\w+)$/.test(e.key)) return;
    e.preventDefault();
    const last = keys.at(-1);
    if (e.key.length > 1) keys.push(['key', {key: e.key}]);
    else if (last?.[0] === 'type') last[1].text += e.key;  // fast typing goes in one request
    else keys.push(['type', {text: e.key}]);
    pump();
  };
  body.append(tabs, h('form', {class: 'address', onsubmit: e => { e.preventDefault(); if (address.value.trim()) { address.blur(); run('open', {url: address.value}); } }},
    ibtn('left', 'Page back', () => run('back')), ibtn('right', 'Page forward', () => run('forward')), ibtn('reload', 'Reload', () => run('reload')), address), screen);
  if (paneArg) await run('open', {url: paneArg}); else await run('state');
  if (!body.isConnected) return;  // closed while the browser was starting
  // state too, so the address and tabs follow a clicked link
  paneTimer = setInterval(() => { if (!busy && !document.hidden) step('state').catch(failed); }, 2000);
}
async function filesPane(body) {
  const {files} = await get('/api/files', {repo: repo()});
  const list = h('div', {class: 'nav'}), filter = h('input', {placeholder: 'Filter files', 'aria-label': 'Filter files'});
  const open = safe(async path => {
    const {text} = await get('/api/file', {repo: repo(), path});
    body.replaceChildren(h('div', {class: 'row'}, ibtn('left', 'Back to files', () => showPane('files')), h('span', {}, path)), h('pre', {}, text));
  });
  const draw = () => list.replaceChildren(...files.filter(f => f.toLowerCase().includes(filter.value.toLowerCase())).slice(0, 400).map(f => btn([icon('file'), h('span', {}, f)], () => open(f), {title: f})));
  filter.oninput = draw;
  body.append(h('div', {class: 'row'}, filter), list); draw();
}
function diffLines(text) {
  return h('pre', {}, text.split('\n').slice(0, 3000).map(l => h('div', {class: l.startsWith('+') ? 'add' : l.startsWith('-') ? 'del' : l.startsWith('@@') ? 'hunk' : ''}, l || ' ')));
}
async function diffPane(body) {
  const ref = paneArg || '', d = await get('/api/diff', {repo: repo(), ref});
  const pick = h('select', {'aria-label': 'What to compare', onchange: () => showPane('diff', pick.value)}, h('option', {value: ''}, 'Uncommitted changes'), d.branches.map(b => h('option', {value: b, selected: b === ref}, b)));
  body.append(h('div', {class: 'row'}, pick, ibtn('reload', 'Refresh', () => showPane('diff', ref))), diffLines(d.text));
}
const terminalLog = [];
function termPane(body) {
  const out = h('pre', {}, terminalLog.join('')), input = h('input', {placeholder: 'Command (no interactive programs)', 'aria-label': 'Command'});
  const submit = safe(async e => {
    e.preventDefault(); const command = input.value.trim(); if (!command) return;
    const line = `${repoName()} $ ${command}\n`; input.value = ''; out.append(line); input.disabled = true;
    try { const r = await act('terminal', {repo: repo(), command}); const text = r.output + (r.code ? `[exit ${r.code}]\n` : ''); out.append(text); terminalLog.push(line + text); }
    catch (err) { out.append(err.message + '\n'); throw err; }
    finally { input.disabled = false; input.focus(); body.scrollTop = body.scrollHeight; }
  });
  body.append(out, h('form', {class: 'address', onsubmit: submit}, input)); input.focus();
}
async function proofPane(body) {
  if (paneArg) {
    const p = await get('/api/packet', {repo: repo(), name: paneArg});
    body.append(h('div', {class: 'row'}, ibtn('left', 'All packets', () => showPane('proof'))),
      p.preview ? h('img', {class: 'shot', src: 'data:image/png;base64,' + p.preview, alt: 'Preview render'}) : null, h('pre', {}, p.summary));
    return;
  }
  const {packets} = await get('/api/evidence', {repo: repo()});
  body.append(h('div', {class: 'nav'}, packets.map(p => btn([icon('proof'), h('span', {}, `${p.verdict} · ${p.task}`)], () => showPane('proof', p.name)))));
  if (!packets.length) body.append(h('div', {class: 'empty'}, 'No proof packets yet.'));
}
async function brainPane(body) {
  const canvas = h('canvas', {role: 'img', 'aria-label': 'Graph of this brain. Use Search to open pages from the keyboard.'}), page = h('pre', {}, 'Click a node to read its page.');
  body.append(canvas, page);
  const mine = ++graphRun, ctx = canvas.getContext('2d');
  const colors = {sources: '#f59e0b', entities: '#34d399', concepts: '#60a5fa', jobs: '#c084fc', lessons: '#f87171', missing: '#52525b'};
  let nodes = [], edges = [], view = {x: 0, y: 0, k: 1}, drag = null, heat = 1, ticks = 0, dirty = true;
  const load = async () => {
    const g = await get('/api/graph', {repo: repo()}), old = new Map(nodes.map(n => [n.id, n]));
    if (g.nodes.length !== nodes.length || g.edges.length !== edges.length) heat = 1;
    nodes = g.nodes.map((n, i) => ({x: Math.cos(i * 2.4) * 9 * i, y: Math.sin(i * 2.4) * 9 * i, vx: 0, vy: 0, ...old.get(n.id), ...n}));
    const by = new Map(nodes.map(n => [n.id, n])); edges = g.edges.map(([a, b]) => [by.get(a), by.get(b)]); dirty = true;
  };
  const open = safe(async id => { page.textContent = (await get('/api/page', {repo: repo(), id})).text; });
  const step = () => {
    if (heat < .02) return;
    heat *= .99;
    for (const a of nodes) for (const b of nodes) if (a !== b) { const dx = a.x - b.x, dy = a.y - b.y, d = dx * dx + dy * dy + 25; a.vx += dx / d * 40; a.vy += dy / d * 40; }
    for (const [a, b] of edges) { const dx = b.x - a.x, dy = b.y - a.y, f = (Math.hypot(dx, dy) - 80) * .0018; a.vx += dx * f; a.vy += dy * f; b.vx -= dx * f; b.vy -= dy * f; }
    for (const n of nodes) { n.vx -= n.x * .003; n.vy -= n.y * .003; n.vx *= .8; n.vy *= .8; if (n !== drag?.node) { n.x += n.vx * heat * 2; n.y += n.vy * heat * 2; } }
  };
  const draw = () => {
    if (mine !== graphRun || !canvas.isConnected) return;
    if (++ticks % 240 === 0) load().catch(() => {});
    const r = devicePixelRatio || 1, w = canvas.clientWidth, ht = canvas.clientHeight;
    const resized = canvas.width !== Math.round(w * r) || canvas.height !== Math.round(ht * r);
    if (!resized && !dirty && heat < .02) return requestAnimationFrame(draw);  // settled: nothing to repaint
    step(); dirty = false;
    if (resized) { canvas.width = Math.round(w * r); canvas.height = Math.round(ht * r); }
    ctx.setTransform(r, 0, 0, r, 0, 0); ctx.clearRect(0, 0, w, ht); ctx.translate(w / 2 + view.x, ht / 2 + view.y); ctx.scale(view.k, view.k);
    ctx.strokeStyle = 'rgba(255,255,255,.18)';
    for (const [a, b] of edges) { ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke(); }
    ctx.font = '11px -apple-system, system-ui'; ctx.textAlign = 'center';
    for (const n of nodes) {
      ctx.fillStyle = colors[n.kind] || '#999'; ctx.shadowColor = ctx.fillStyle; ctx.shadowBlur = 12; ctx.beginPath(); ctx.arc(n.x, n.y, 7, 0, 7); ctx.fill();
      ctx.shadowBlur = 0; ctx.fillStyle = '#d9dbe1'; ctx.fillText(n.title.slice(0, 26), n.x, n.y + 19);
    }
    requestAnimationFrame(draw);
  };
  const at = e => ({x: (e.offsetX - canvas.clientWidth / 2 - view.x) / view.k, y: (e.offsetY - canvas.clientHeight / 2 - view.y) / view.k});
  canvas.onpointerdown = e => { const p = at(e); drag = {node: nodes.find(n => Math.hypot(n.x - p.x, n.y - p.y) < 12), sx: e.offsetX, sy: e.offsetY, moved: false}; canvas.setPointerCapture(e.pointerId); };
  canvas.onpointermove = e => {
    if (!drag) return;
    const dx = e.offsetX - drag.sx, dy = e.offsetY - drag.sy;
    if (Math.abs(dx) + Math.abs(dy) > 3) drag.moved = true;
    if (!drag.moved) return;
    dirty = true;
    if (drag.node) { Object.assign(drag.node, at(e)); heat = Math.max(heat, .2); } else { view.x += dx; view.y += dy; drag.sx = e.offsetX; drag.sy = e.offsetY; }
  };
  canvas.onpointerup = () => { if (drag?.node && !drag.moved) open(drag.node.id); drag = null; };
  canvas.onpointercancel = () => { drag = null; };
  canvas.onwheel = e => { e.preventDefault(); dirty = true; view.k = Math.min(4, Math.max(.2, view.k * (e.deltaY < 0 ? 1.1 : .9))); };
  await load();
  if (paneArg) open(paneArg);
  draw();
}

// ---- global feel and wiring --------------------------------------------------------------
addEventListener('pointerdown', e => {
  const m = $('#menu'), outside = !m.contains(e.target);
  dismissed = !m.hidden && outside && menuAnchor?.contains(e.target) ? menuAnchor : null;
  if (outside) closeMenu();
  const b = e.target.closest?.('button');
  if (!b || b.classList.contains('switch') || b.closest('.lights')) return;
  const r = b.getBoundingClientRect(), size = Math.max(r.width, r.height) * 2.2;
  const s = h('span', {class: 'ripple', style: `width:${size}px;height:${size}px;left:${e.clientX - r.left - size / 2}px;top:${e.clientY - r.top - size / 2}px`});
  b.append(s); setTimeout(() => s.remove(), 650);
});
addEventListener('click', e => {
  const b = e.target.closest?.('button'); if (b && !$('#menu').contains(b)) pressed = b.getBoundingClientRect();
}, true);
$('#menu').onkeydown = e => {
  const all = [...$('#menu').querySelectorAll('button:enabled')], i = all.indexOf(document.activeElement);
  const to = {ArrowDown: i + 1, ArrowUp: i - 1, Home: 0, End: -1}[e.key];
  if (to !== undefined) { e.preventDefault(); all.at(to % all.length)?.focus(); }
  if (e.key === 'Tab') { e.preventDefault(); closeMenu(true); }
};
addEventListener('pointermove', e => {
  const b = e.target.closest?.('button'); if (!b) return;
  const r = b.getBoundingClientRect(); b.style.setProperty('--mx', e.clientX - r.left + 'px'); b.style.setProperty('--my', e.clientY - r.top + 'px');
});
addEventListener('keydown', e => {
  if (e.key === 'Escape') { if (!$('#menu').hidden) closeMenu(true); else cancelForm(); }
  if (!(e.metaKey || e.ctrlKey) || !$('#modal').hidden || !S.boot) return;
  const k = e.key.toLowerCase();
  if (k === 'k') { e.preventDefault(); go('search'); }
  if (k === 'o' && e.shiftKey) { e.preventDefault(); safe(newSession)(); }
  if (k === 'b') { e.preventDefault(); $('#app').classList.toggle('no-side'); }
  if (k === 'j') { e.preventDefault(); showPane(S.pane ? null : 'browser'); }
});
$('#upload').onchange = safe(async e => {
  const files = [...e.target.files]; e.target.value = '';  // cleared first, so the same file can be picked again
  for (const file of files) {
    if (file.size > 11e6) { toast(`${file.name} is over 11 MB. Copy it into the repo folder instead.`, true); continue; }
    const data = await new Promise((res, rej) => { const r = new FileReader(); r.onload = () => res(r.result.split(',')[1] || ''); r.onerror = () => rej(r.error); r.readAsDataURL(file); });
    const {path} = await act('upload', {repo: repo(), name: file.name, data});
    const area = $('#prompt'); if (area) { area.value += (area.value ? '\n' : '') + path; area.oninput(); }
    toast('Attached ' + file.name);
  }
});
function resizePane(width) {
  const app = $('#app');
  app.dataset.width = Math.round(Math.min(innerWidth * .7, Math.max(280, width))); app.style.setProperty('--pane', app.dataset.width + 'px');
}
$('#resizer').onkeydown = e => {
  const by = {ArrowLeft: 24, ArrowRight: -24}[e.key];
  if (by && S.pane) { e.preventDefault(); resizePane($('#pane').offsetWidth + by); }
};
$('#resizer').onpointerdown = e => {
  const app = $('#app'), el = e.currentTarget;
  if (!S.pane) return;
  el.setPointerCapture(e.pointerId); app.classList.add('dragging');
  el.onpointermove = m => resizePane(innerWidth - m.clientX - 10);
  el.onpointerup = el.onpointercancel = () => { el.onpointermove = null; app.classList.remove('dragging'); };
};

(async () => {
  try {
    S.boot = await get('/api/boot');
    S.session = S.boot.repos.find(r => r.path === S.boot.repo)?.sessions[0]?.id || null;
    if (narrow.matches) $('#app').classList.add('no-side');
    renderSidebar(true); renderMain();
    setInterval(() => poll(), 800);
    setInterval(() => { if (!document.hidden) refresh().catch(() => {}); }, 3000);
  } catch (e) { $('#main').replaceChildren(h('div', {class: 'empty', role: 'alert'}, `Yak could not start: ${e.message}`)); }
})();
