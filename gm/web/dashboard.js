'use strict';
// The dashboard view. Uses app.js's helpers; every server string goes in through textContent.
const dot = state => h('span', {class: 'tag ' + (['done', 'merged'].includes(state) ? 'good' : ['failed', 'error', 'stopped'].includes(state) ? 'bad' : ['running', 'working', 'waiting', 'queued', 'granted'].includes(state) ? 'busy' : '')}, state);
const ago = t => { const s = Date.now() / 1000 - t; return s < 90 ? 'just now' : s < 5400 ? `${Math.round(s / 60)} min ago` : s < 172800 ? `${Math.round(s / 3600)} h ago` : `${Math.round(s / 86400)} d ago`; };

// one meter, pointed at whatever the two dropdowns say; the choice is remembered
const METER = {
  all: ['Everything', () => ['all tasks']],
  game: ['A game', t => t.games],
  bot: ['A kind of bot', t => [t.bot]],
  worker: ['One bot', t => [`${t.job} / ${t.id}`]],
  job: ['A job', t => [t.job]],
};
const PARTS = [['done', 'Done', ['done', 'merged']], ['busy', 'In progress', ['queued', 'granted', 'running']],
  ['bad', 'Failed or stopped', ['failed', 'stopped', 'error', 'lost']], ['todo', 'Not started', []]];

function meter(tasks) {
  const card = h('section', {class: 'meter'});
  function draw() {
    let by = localStorage.getItem('yak.meter.by');
    if (!METER[by]) by = 'all';
    const values = [...new Set(tasks.flatMap(METER[by][1]))].sort();
    let value = localStorage.getItem('yak.meter.value');
    if (!values.includes(value)) value = values[0];
    const mine = tasks.filter(t => by === 'all' || METER[by][1](t).includes(value));
    const known = PARTS.flatMap(p => p[2]);
    const counts = PARTS.map(([key, label, states]) => [key, label, mine.filter(t => key === 'todo' ? !known.includes(t.state) : states.includes(t.state)).length]);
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
      h('div', {class: 'big'}, h('strong', {}, `${percent}%`), h('span', {}, mine.length ? `${counts[0][2]} of ${mine.length} tasks done` : 'No tasks here yet')),
      bar,
      h('div', {class: 'legend'}, counts.map(([key, label, n]) => h('span', {}, h('b', {class: key}), `${label} ${n}`))));
  }
  draw();
  return card;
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
  body.append(
    meter(d.meter),
    h('div', {class: 'tiles'}, Object.entries(d.metrics).map(([k, v]) => h('div', {class: 'tile'}, h('strong', {}, Number(v) === v ? v.toLocaleString() : v), h('span', {}, k)))),
    table('Your games', ['Game', 'Tasks done', 'Asset files', 'Size', 'Brain pages'],
      d.games.map(g => [btn(g.game, () => go('session', g.session)), `${g.done}/${g.tasks}`, String(g.assets), `${g.kb.toLocaleString()} KB`, String(g.brain_pages)]), 'No games yet.'),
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
