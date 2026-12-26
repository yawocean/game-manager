'use strict';
// The dashboard view. Uses app.js's helpers; every server string goes in through textContent.
const dot = state => h('span', {class: 'tag ' + (['done', 'merged'].includes(state) ? 'good' : ['failed', 'error', 'stopped'].includes(state) ? 'bad' : ['running', 'working', 'waiting', 'queued', 'granted', 'waiting for limit'].includes(state) ? 'busy' : '')}, state);
const ago = t => { const s = Date.now() / 1000 - t; return s < 90 ? 'just now' : s < 5400 ? `${Math.round(s / 60)} min ago` : s < 172800 ? `${Math.round(s / 3600)} h ago` : `${Math.round(s / 86400)} d ago`; };

// one meter, pointed at whatever the two dropdowns say; the choice is remembered
const METER = {
  all: ['Everything', () => ['all tasks']],
  game: ['A project', t => t.games],
  bot: ['A kind of bot', t => [t.bot]],
  worker: ['One bot', t => [`${t.job} / ${t.id}`]],
  job: ['A job', t => [t.job]],
};
const PARTS = [['done', 'Done', ['done', 'merged']], ['busy', 'In progress', ['queued', 'granted', 'running']],
  ['bad', 'Failed or stopped', ['failed', 'stopped', 'error', 'lost']], ['todo', 'Not started', []]];

const tally = tasks => {
  const known = PARTS.flatMap(p => p[2]);
  return PARTS.map(([key, label, states]) => [key, label, tasks.filter(t => key === 'todo' ? !known.includes(t.state) : states.includes(t.state)).length]);
};
const chart = (title, ...body) => h('figure', {class: 'chart'}, h('figcaption', {}, title), body);

function donut(counts, total) {
  const NS = 'http://www.w3.org/2000/svg';
  const make = (tag, attrs) => { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v); return e; };
  const svg = make('svg', {viewBox: '0 0 120 120', role: 'img', 'aria-label': counts.map(c => `${c[1]} ${c[2]}`).join(', ')});
  svg.append(make('circle', {cx: 60, cy: 60, r: 46, class: 'ring'}));
  let from = 0;
  const around = 2 * Math.PI * 46;
  for (const [key, label, n] of counts) {
    if (!n) continue;
    const length = around * n / total;
    const arc = make('circle', {cx: 60, cy: 60, r: 46, class: 'arc ' + key, transform: 'rotate(-90 60 60)',
      'stroke-dasharray': `${Math.max(1, length - (n < total ? 2 : 0))} ${around}`, 'stroke-dashoffset': -from});
    arc.append(Object.assign(make('title', {}), {textContent: `${label}: ${n}`}));
    svg.append(arc);
    from += length;
  }
  const middle = make('text', {x: 60, y: 66, class: 'middle'});
  middle.textContent = String(total);
  svg.append(middle);
  return svg;
}

// one stacked row per name, longest row = the most tasks, so sizes compare as well as shares
function rows(tasks, names) {
  const groups = [...new Set(tasks.flatMap(names))].sort().map(n => [n, tasks.filter(t => names(t).includes(n))]);
  if (!groups.length) return h('p', {class: 'none'}, 'Nothing to show yet.');
  const most = Math.max(...groups.map(g => g[1].length));
  return h('div', {class: 'bars'}, groups.slice(0, 10).map(([name, mine]) => {
    const track = h('div', {class: 'segments'}, tally(mine).filter(c => c[2]).map(([key, label, n]) => {
      const part = h('i', {class: key, title: `${name} · ${label}: ${n}`});
      part.style.width = 100 * n / most + '%';
      return part;
    }));
    return h('div', {class: 'barrow'}, h('span', {class: 'name', title: name}, name), track, h('span', {class: 'value'}, String(mine.length)));
  }));
}

// one series, one colour: how much was asked for on each of the last 14 days
function days(tasks) {
  const start = new Date(); start.setHours(0, 0, 0, 0);
  const list = [...Array(14)].map((_, i) => { const d = new Date(start); d.setDate(d.getDate() - 13 + i); return d; });
  const counts = list.map(d => tasks.filter(t => new Date(t.when * 1000).toDateString() === d.toDateString()).length);
  const most = Math.max(1, ...counts);
  return h('div', {class: 'columns'}, list.map((d, i) => {
    const bar = h('i', {});
    bar.style.height = 100 * counts[i] / most + '%';
    return h('div', {class: 'column', title: `${d.toLocaleDateString()}: ${counts[i]} tasks`},
      h('span', {class: 'value'}, counts[i] ? String(counts[i]) : ''), h('div', {class: 'well'}, bar), h('span', {class: 'name'}, String(d.getDate())));
  }));
}

function tokens(usage) {
  const list = Object.entries(usage).map(([role, u]) => [role, u.input_tokens + u.output_tokens]).sort((a, b) => b[1] - a[1]);
  if (!list.length) return h('p', {class: 'none'}, 'No model calls yet.');
  return h('div', {class: 'bars'}, list.map(([role, n]) => {
    const part = h('i', {class: 'amount', title: `${role}: ${n.toLocaleString()} tokens`});
    part.style.width = 100 * n / Math.max(1, list[0][1]) + '%';
    return h('div', {class: 'barrow'}, h('span', {class: 'name'}, role), h('div', {class: 'segments'}, part), h('span', {class: 'value'}, n.toLocaleString()));
  }));
}

function countUp(to) {
  const el = h('strong', {}, `${to}%`);
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) return el;
  const began = performance.now();
  const tick = now => { const t = Math.min(1, (now - began) / 800); el.textContent = `${Math.round(to * (1 - (1 - t) ** 3))}%`; if (t < 1) requestAnimationFrame(tick); };
  requestAnimationFrame(tick);
  return el;
}

function meter(tasks, usage) {
  const card = h('section', {class: 'meter'}), charts = h('div', {class: 'charts'});
  function draw() {
    let by = localStorage.getItem('yak.meter.by');
    if (!METER[by]) by = 'all';
    const values = [...new Set(tasks.flatMap(METER[by][1]))].sort();
    let value = localStorage.getItem('yak.meter.value');
    if (!values.includes(value)) value = values[0];
    const mine = tasks.filter(t => by === 'all' || METER[by][1](t).includes(value));
    const counts = tally(mine);
    const percent = mine.length ? Math.round(100 * counts[0][2] / mine.length) : 0;
    const pick = (label, options, chosen, key) => {
      const s = h('select', {'aria-label': label}, options.map(([v, text]) => h('option', {value: v}, text)));
      s.value = chosen;
      s.onchange = () => { localStorage.setItem(key, s.value); draw(); };
      return h('label', {}, label, s);
    };
    const bar = h('div', {class: 'segments'}, counts.map(([key, label, n]) => {
      const part = h('i', {class: key, title: `${label}: ${n}`});
      part.style.width = (mine.length ? 100 * n / mine.length : 0) + '%';
      return part;
    }));
    card.replaceChildren(
      h('div', {class: 'picks'},
        pick('Measure', Object.entries(METER).map(([k, v]) => [k, v[0]]), by, 'yak.meter.by'),
        by === 'all' ? null : pick('Which', values.map(v => [v, v]), value || '', 'yak.meter.value')),
      h('div', {class: 'big'}, countUp(percent), h('span', {}, mine.length ? `${counts[0][2]} of ${mine.length} tasks done` : 'No tasks here yet')),
      bar,
      h('div', {class: 'legend'}, counts.map(([key, label, n]) => h('span', {}, h('b', {class: key}), `${label} ${n}`))));
    charts.replaceChildren(
      chart('Where the selected tasks stand', donut(counts, mine.length)),
      chart('Tasks planned, last 14 days (selection)', days(mine)),
      chart('Progress by project', rows(tasks, t => t.games)),
      chart('Progress by kind of bot', rows(tasks, t => [t.bot])),
      chart('Tokens used by role', tokens(usage)));
  }
  draw();
  return [card, charts];
}

function table(title, heads, rows, empty) {
  return h('section', {class: 'block'}, h('h3', {}, title, h('span', {class: 'count'}, String(rows.length))),
    rows.length ? h('div', {class: 'tablewrap'}, h('table', {}, h('thead', {}, h('tr', {}, heads.map(x => h('th', {}, x)))),
      h('tbody', {}, rows.map(r => h('tr', {}, r.map(c => h('td', {}, c))))))) : h('p', {class: 'none'}, empty));
}

async function dashboardView(body) {
  const d = await get('/api/dashboard', {repo: repo()});
  if (!body.isConnected) return;
  body.classList.add('dashboard');
  if (Date.now() - (dashboardView.seen || 0) > 4000) { body.classList.add('enter'); setTimeout(() => body.classList.remove('enter'), 1600); }
  dashboardView.seen = Date.now();
  const reload = async () => { await refresh(); if (S.view === 'dashboard') renderMain(); };
  const reprompt = async (session, preset = '') => {
    const v = await form('Re-prompt', [{name: 'text', label: 'What should it do now?', area: true, value: preset}], 'Send');
    if (!v?.text.trim()) return;
    if (session) await act('send', {session, text: v.text}); else await send(v.text);
    toast('Sent'); await reload();
  };
  const work = branch => ibtn('diff', 'See the work', () => openDiff(branch));
  const taskRow = t => [h('div', {}, h('strong', {}, t.id), h('div', {class: 'sub'}, t.brief)), dot(t.state), t.role, ago(t.when),
    h('div', {class: 'acts'}, work(t.branch), btn('Re-prompt', safe(() => reprompt(null, `Revise task "${t.id}": ${t.brief}`))),
      ['queued', 'granted', 'running'].includes(t.state) ? btn('Fire', safe(async () => {
        if (!await form(`Fire the worker on ${t.id}?`, [], 'Fire')) return;
        await act('fire', {repo: repo(), branch: t.branch}); toast('Worker stopped'); await reload();
      }), {class: 'danger'}) : null)];
  const due = t => t ? new Date(t * 1000).toLocaleString() : 'Not reported';
  const usageRows = (d.quota_windows || []).map(w => [
    w.window.replaceAll('_', ' '), w.utilization == null ? 'Not reported' : `${(w.utilization * 100).toLocaleString(undefined, {maximumFractionDigits: 1})}%`,
    due(w.resume_at), due(w.measured_at)]);
  const resumes = (d.quota_resumes || []).map(r => [
    r.tasks.join(', '), dot('waiting'), r.windows.map(w => w.window.replaceAll('_', ' ')).join(', '),
    due(r.resume_at), r.resume_at ? 'Continues while Yak is open' : 'Saved; awaiting a reported reset']);
  body.append(
    h('section', {class: 'ops-head'}, h('div', {class: 'ops-kicker'}, 'WORKSPACE / OPERATIONS'),
      h('h2', {}, 'Task control'), h('p', {}, 'Live jobs, verification, and scheduled work for ', repoName())),
    h('div', {class: 'ops-grid'},
      ...[['Active workers', d.metrics['active workers']], ['Scheduled resumes', resumes.length],
          ['Proofs passed', d.metrics['proofs passed']], ['Needs attention', d.metrics['waiting for you']]].map(([k,v]) =>
        h('div', {class: 'ops-kpi'}, h('span', {}, k), h('strong', {}, String(v))))),
    table('Resume queue', ['Tasks', 'State', 'Provider window', 'Reset time', 'Next action'], resumes, 'No tasks parked for a usage reset.'),
    table('Provider usage', ['Window', 'Reported usage', 'Reset time', 'Last reported'], usageRows, 'Claude has not reported usage percentages yet.'),

    ...meter(d.meter, d.usage),
    h('div', {class: 'tiles'}, Object.entries(d.metrics).map(([k, v]) => h('div', {class: 'tile'}, h('strong', {}, Number(v) === v ? v.toLocaleString() : v), h('span', {}, k)))),
    table('Your projects', ['Project', 'Tasks done', 'Asset files', 'Size', 'Brain pages'],
      d.games.map(g => [btn(g.game, () => go('session', g.session)), `${g.done}/${g.tasks}`, String(g.assets), `${g.kb.toLocaleString()} KB`, String(g.brain_pages)]), 'No projects yet.'),
    table('What just happened', ['Who', 'Status', 'Last asked', 'Latest', ''],
      d.workers.map(w => [h('div', {}, h('strong', {}, (w.side ? '↳ ' : '') + w.title), h('div', {class: 'sub'}, ago(w.updated))), dot(w.status), w.asked || '—', w.summary || '—',
        h('div', {class: 'acts'}, ibtn('chat', 'Open', () => go('session', w.session)), btn('Re-prompt', safe(() => reprompt(w.session))),
          ['working', 'waiting'].includes(w.status) ? btn('Fire', safe(async () => { await act('stop', {session: w.session}); toast('Stopped'); await reload(); }), {class: 'danger'}) : null)]), 'No sessions yet.'),
    table('Outstanding tasks', ['Task', 'State', 'Role', 'Planned', ''], d.outstanding.map(taskRow), 'Nothing outstanding.'),
    table('Finished tasks', ['Task', 'State', 'Role', 'Planned', ''], d.finished.map(taskRow), 'Nothing finished yet.'),
    table('Scheduled', ['Name', 'When', 'Next run', 'On', ''], d.scheduled.map(t => [
      h('div', {}, h('strong', {}, t.title), h('div', {class: 'sub'}, t.prompt)), t.kind === 'daily' ? `daily ${t.at}` : `every ${t.minutes} min`,
      new Date(t.next_run * 1000).toLocaleString(), t.enabled ? 'yes' : 'no',
      h('div', {class: 'acts'}, ibtn('play', 'Run now', safe(async () => { await act('schedule_run', {id: t.id}); await reload(); })),
        btn('Edit', () => go('scheduled')), ibtn('trash', 'Delete', safe(async () => { await act('schedule_delete', {id: t.id}); await reload(); }), 'danger'))]), 'Nothing scheduled.'));
}
