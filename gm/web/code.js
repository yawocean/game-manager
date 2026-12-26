'use strict';
// Code: every script in the project, to read, send back, approve or remove.
let codeOpen = '';

async function codeView(body) {
  const session = current();
  const q = {repo: repo(), brain: session?.brain || ''};
  const d = await get('/api/code', q);
  const loops = (await get('/api/loops', q)).loops;
  if (!body.isConnected) return;
  body.classList.add('dashboard', 'codetab');
  const again = () => renderMain();
  const sendBack = what => safe(async () => {
    const v = await form(`Send back ${what}`, [{name: 'note', label: 'What should change?', area: true}], 'Send to Lead');
    if (!v?.note.trim()) return;
    await act('code_changes', {...q, path: what, note: v.note, session: session?.id || ''});
    toast('Sent to your Lead. Approve the plan in the chat.'); await refresh(); again();
  });
  const confirmKill = (title, run) => safe(async () => { if (!await form(title, [], 'Kill')) return; await run(); await refresh(); again(); });
  const viewer = h('pre', {class: 'source', hidden: true});
  const open = safe(async path => {
    codeOpen = path;
    viewer.textContent = (await get('/api/code_file', {...q, path})).text;
    viewer.hidden = false; viewer.scrollIntoView({block: 'nearest'});
  });
  body.append(
    table('Scripts', ['File', 'Review', 'Size', 'Changed', ''], d.files.map(f => [
      btn(f.path, () => open(f.path)), h('span', {class: 'tag ' + (f.state === 'approved' ? 'good' : f.state === 'new' ? '' : 'busy')}, f.state), `${f.kb} KB`, ago(f.when),
      h('div', {class: 'acts'}, btn('Approve', safe(async () => { await act('code_approve', {...q, path: f.path}); again(); })),
        btn('Send back', sendBack(f.path)),
        btn('Kill', confirmKill(`Kill ${f.path}? It moves to the trash folder in .gm.`, async () => { const r = await act('code_kill', {...q, path: f.path}); toast(`Moved to ${r.trash}`); }), {class: 'danger'}))]),
      'No scripts yet. Ask your Lead for one.'),
    viewer,
    table('From workers, not merged yet', ['Branch', 'Scripts', ''], d.branches.map(b => [b.branch, b.files.join(', '),
      h('div', {class: 'acts'}, btn('See changes', () => openDiff(b.branch)), btn('Send back', sendBack(b.branch)),
        btn('Kill worker', confirmKill(`Stop the worker on ${b.branch}? Its work is kept.`, () => act('fire', {repo: q.repo, branch: b.branch})), {class: 'danger'}))]),
      'Nothing waiting. Merging goes through proof, as usual.'),
    table('Loops', ['Loop', 'Steps', ''], loops.filter(l => l.nodes.length).map(l => [l.title, l.nodes.map(n => n.title).join(' → '),
      h('div', {class: 'acts'}, btn('Edit', () => { L.id = l.id; go('loops'); }), btn('Send back', sendBack(`the loop "${l.title}"`)),
        btn('Kill', confirmKill(`Kill the loop ${l.title}?`, () => act('loop_kill', {...q, loop: l.id})), {class: 'danger'}))]), 'No loops.'),
    table('Lint rules in this project', ['Rule', 'What it guards'], d.rules.map(r => [r.name, `${r.field || ''} ${r.fix || ''}`]),
      'None yet. A failure that gets a guard shows up here.'));
  if (codeOpen && d.files.some(f => f.path === codeOpen)) open(codeOpen);
}
