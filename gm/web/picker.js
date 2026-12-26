'use strict';
// Choose where to work: a folder on this computer or a GitHub repository.
function pickProject(start = 'folder') {
  return new Promise(resolve => {
    cancelForm();
    const before = document.activeElement;
    const done = v => { cancelForm = () => {}; $('#modal').hidden = true; $('#app').inert = false; if (before?.isConnected) before.focus(); resolve(v); };
    const list = h('div', {class: 'picklist'}), where = h('input', {type: 'text', 'aria-label': 'Path or GitHub address'});
    const use = h('button', {type: 'submit', class: 'primary'}, 'Open');
    let tab = 'folder', repos = null;
    const row = (name, note, onclick) => btn([icon(tab === 'folder' ? 'file' : 'repo'), h('span', {class: 'grow'}, name), note ? h('span', {class: 'note'}, note) : null], onclick);
    const browse = safe(async path => {
      const d = await get('/api/folders', {path});
      where.value = d.path;
      list.replaceChildren(d.parent ? row('..', 'up', () => browse(d.parent)) : '', ...d.folders.map(f => row(f.name, f.repo ? 'repository' : '', () => browse(f.path))));
    });
    const github = safe(async () => {
      list.replaceChildren(h('p', {class: 'note'}, 'Loading your repositories…'));
      repos ||= await get('/api/github');
      if (tab !== 'github') return;
      const typed = where.value.toLowerCase();
      list.replaceChildren(...repos.repos.filter(r => !typed || r.name.toLowerCase().includes(typed)).map(r => row(r.name, r.private ? 'private' : 'public', () => done(r.url))),
        repos.note ? h('p', {class: 'note'}, repos.note) : '');
    });
    const show = next => {
      tab = next; where.value = '';
      for (const b of tabs.children) b.setAttribute('aria-pressed', String(b.dataset.tab === tab));
      where.placeholder = tab === 'folder' ? 'Folder path' : 'Search, or paste a GitHub address';
      if (tab === 'folder') browse(''); else github();
    };
    const tabs = h('div', {class: 'row'}, btn('This computer', () => show('folder'), {'data-tab': 'folder'}), btn('GitHub', () => show('github'), {'data-tab': 'github'}));
    where.oninput = () => { if (tab === 'github' && repos) github(); };
    const box = h('form', {class: 'glass picker', role: 'dialog', 'aria-modal': 'true', 'aria-label': 'Open a folder or repository',
      onsubmit: e => { e.preventDefault(); const v = where.value.trim(); if (tab === 'folder' && document.activeElement === where) browse(v).then(() => use.focus()); else if (v) done(v); }},
      h('h2', {}, 'Open a folder or repository'), tabs, where, list,
      h('div', {class: 'row'}, h('span', {class: 'spacer'}), btn('Cancel', () => done(null)), use));
    $('#modal').replaceChildren(box); $('#modal').hidden = false; $('#app').inert = true;
    cancelForm = () => done(null);
    show(start === 'github' ? 'github' : 'folder'); where.focus();
  });
}
