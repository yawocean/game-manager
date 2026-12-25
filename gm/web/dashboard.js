'use strict';
// The dashboard view. Uses app.js's helpers; every server string goes in through textContent.
const dot = state => h('span', {class: 'tag ' + (['done', 'merged'].includes(state) ? 'good' : ['failed', 'error', 'stopped'].includes(state) ? 'bad' : ['running', 'working', 'waiting', 'queued', 'granted'].includes(state) ? 'busy' : '')}, state);
const ago = t => { const s = Date.now() / 1000 - t; return s < 90 ? 'just now' : s < 5400 ? `${Math.round(s / 60)} min ago` : s < 172800 ? `${Math.round(s / 3600)} h ago` : `${Math.round(s / 86400)} d ago`; };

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
  const p = d.progress;
  body.append(
    h('section', {class: 'block'}, h('div', {class: 'big'}, h('strong', {}, `${p.percent}%`), h('span', {}, `${p.done} of ${p.total} tasks done`)),
      h('div', {class: 'bar'}, h('i', {style: `width:${p.percent}%`}))),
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
