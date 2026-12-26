'use strict';
// Loop editor: cards on a canvas with wires, in the manner of a node editor.
const LOOPNS = 'http://www.w3.org/2000/svg';
const L = {id: '', open: '', wire: null};
const CARD = 240, PORT_Y = 44, PORT_GAP = 22;

async function loopsView(body) {
  const session = current();
  const q = {repo: repo(), brain: session?.brain || ''};
  const loops = (await get('/api/loops', q)).loops;
  if (!body.isConnected) return;
  body.classList.add('loops');
  const loop = loops.find(l => l.id === L.id) || loops[0];
  L.id = loop.id;
  const save = async () => { await act('loop_save', {...q, loop}); };
  const redraw = () => renderMain();
  const node = id => loop.nodes.find(n => n.id === id);
  const uid = () => 'c' + Math.random().toString(36).slice(2, 8);

  const canvas = h('div', {class: 'canvas'});
  const svg = document.createElementNS(LOOPNS, 'svg');
  canvas.append(svg);
  const curve = (x1, y1, x2, y2) => { const d = Math.max(50, Math.abs(x2 - x1) / 2); return `M${x1} ${y1} C${x1 + d} ${y1} ${x2 - d} ${y2} ${x2} ${y2}`; };
  const outAt = (n, port) => [n.x + CARD, n.y + PORT_Y + PORT_GAP * n.outs.indexOf(port)];
  const inAt = n => [n.x, n.y + PORT_Y];
  const path = (d, cls, onclick) => { const p = document.createElementNS(LOOPNS, 'path'); p.setAttribute('d', d); p.setAttribute('class', cls); if (onclick) p.onclick = onclick; svg.append(p); return p; };
  function wires() {
    svg.replaceChildren();
    for (const [from, port, to] of loop.edges) {
      const d = curve(...outAt(node(from), port), ...inAt(node(to)));
      path(d, 'wire');
      path(d, 'hit', safe(async () => { loop.edges = loop.edges.filter(e => !(e[0] === from && e[1] === port && e[2] === to)); await save(); wires(); }))
        .append(Object.assign(document.createElementNS(LOOPNS, 'title'), {textContent: 'Click to cut this arrow'}));
    }
    svg.setAttribute('width', Math.max(1100, ...loop.nodes.map(n => n.x + CARD + 200)));
    svg.setAttribute('height', Math.max(520, ...loop.nodes.map(n => n.y + 280)));
  }
  const point = e => { const r = canvas.getBoundingClientRect(); return [e.clientX - r.left + canvas.scrollLeft, e.clientY - r.top + canvas.scrollTop]; };

  function drag(e, move, up) {
    e.preventDefault();
    const stop = ev => { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', stop); up(ev); };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', stop);
  }

  function element(n) {
    const el = h('div', {class: 'lcard' + (L.open === n.id ? ' on' : ''), 'data-id': n.id, tabindex: '0'},
      h('div', {class: 'lhead'}, n.title || 'New step'),
      h('p', {}, n.blurb || n.request || 'Click to describe it.'));
    const place = () => { el.style.left = n.x + 'px'; el.style.top = n.y + 'px'; };
    place();
    el.append(h('span', {class: 'port in', title: 'Drop an arrow here'}));
    n.outs.forEach((o, i) => {
      const dot = h('span', {class: 'port out', title: `Drag from "${o}" to another card`});
      const label = h('span', {class: 'plabel'}, o);
      dot.style.top = (PORT_Y - 6 + PORT_GAP * i) + 'px';
      label.style.top = (PORT_Y - 8 + PORT_GAP * i) + 'px';
      dot.onpointerdown = e => {
        e.stopPropagation();
        const line = path('', 'wire loose');
        drag(e, ev => line.setAttribute('d', curve(...outAt(n, o), ...point(ev))), safe(async ev => {
          const target = document.elementFromPoint(ev.clientX, ev.clientY)?.closest('.lcard');
          if (target) { loop.edges = loop.edges.filter(x => !(x[0] === n.id && x[1] === o)).concat([[n.id, o, target.dataset.id]]); await save(); }
          wires();
        }));
      };
      el.append(dot, label);
    });
    el.style.minHeight = (PORT_Y + PORT_GAP * n.outs.length + 26) + 'px';
    el.onpointerdown = e => {
      const [sx, sy, ox, oy] = [e.clientX, e.clientY, n.x, n.y];
      let moved = false;
      drag(e, ev => {
        moved = moved || Math.hypot(ev.clientX - sx, ev.clientY - sy) > 4;
        if (!moved) return;
        n.x = Math.round(Math.max(0, ox + ev.clientX - sx)); n.y = Math.round(Math.max(0, oy + ev.clientY - sy));
        place(); wires();
      }, safe(async () => { if (moved) await save(); else { L.open = n.id; redraw(); } }));
    };
    el.onkeydown = e => { if (e.key === 'Enter') { L.open = n.id; redraw(); } };
    return el;
  }

  async function insert() {
    const from = node(L.open) || loop.nodes[loop.nodes.length - 1];
    const v = await form('Add a step', [{name: 'request', label: 'In your own words, what should happen here?', area: true}], 'Add and send to Lead');
    if (!v?.request.trim()) return;
    const n = {id: uid(), title: v.request.trim().split(/[.\n]/)[0].slice(0, 48), blurb: '', steps: [], outs: ['next'], request: v.request.trim(),
      x: from ? from.x + 40 : 60, y: from ? from.y + 190 : 60};
    loop.nodes.push(n);
    if (from && !loop.edges.some(e => e[0] === from.id && e[1] === from.outs[0])) loop.edges.push([from.id, from.outs[0], n.id]);
    await save();
    L.open = n.id;
    await act('loop_assign', {...q, loop: loop.id, node: n.id, session: session?.id || ''});
    toast('Sent to your Lead. Approve the plan in the chat.');
    await refresh(); redraw();
  }

  function detail(n) {
    const field = (label, value, rows) => { const i = h(rows ? 'textarea' : 'input', rows ? {rows: String(rows)} : {}); i.value = value; return {i, el: h('label', {}, label, i)}; };
    const title = field('Name', n.title), blurb = field('In one simple sentence', n.blurb, 2),
      steps = field('How it is really done, one step per line', n.steps.join('\n'), 8), outs = field('Branches out (comma separated)', n.outs.join(', '));
    return h('aside', {class: 'ldetail'}, h('div', {class: 'row'}, h('strong', {}, n.title), ibtn('x', 'Close', () => { L.open = ''; redraw(); })),
      n.steps.length ? h('ol', {}, n.steps.map(s => h('li', {}, s))) : h('p', {class: 'none'}, n.request ? 'Waiting for a worker to fill in the steps.' : 'No steps yet.'),
      h('details', {}, h('summary', {}, 'Edit'), title.el, blurb.el, steps.el, outs.el,
        h('div', {class: 'row'}, btn('Save', safe(async () => {
          n.title = title.i.value; n.blurb = blurb.i.value; n.steps = steps.i.value.split('\n').map(s => s.trim()).filter(Boolean);
          n.outs = outs.i.value.split(',').map(s => s.trim()).filter(Boolean); if (!n.outs.length) n.outs = ['next'];
          await save(); redraw();
        }), {class: 'primary'}), btn('Delete card', safe(async () => {
          loop.nodes = loop.nodes.filter(x => x !== n); loop.edges = loop.edges.filter(e => e[0] !== n.id && e[2] !== n.id);
          L.open = ''; await save(); redraw();
        }), {class: 'danger'}))));
  }

  wires();
  canvas.append(...loop.nodes.map(element));
  body.append(
    h('div', {class: 'lbar'}, loops.map(l => btn(l.title, () => { L.id = l.id; L.open = ''; redraw(); }, {class: l.id === loop.id ? 'primary' : ''})),
      btn('New loop', safe(async () => {
        const v = await form('New loop', [{name: 'title', label: 'Name'}], 'Create');
        if (!v?.title.trim()) return;
        L.id = (await act('loop_save', {...q, loop: {title: v.title, nodes: [], edges: []}})).id; redraw();
      })), h('span', {class: 'grow'}), btn('Add a step', safe(insert), {class: 'primary'})),
    h('p', {class: 'none'}, 'Drag cards to move them. Drag a dot to another card to point the arrow there. Click an arrow to cut it. Click a card to open it.'),
    h('div', {class: 'lwrap'}, canvas, node(L.open) ? detail(node(L.open)) : null));
}
