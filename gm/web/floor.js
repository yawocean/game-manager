'use strict';
// The Floor: every worker is a tiny yak in a warm, see-through office. Drawn on one canvas; what the yaks
// do comes only from /api/floor. All art here is drawn in code. Uses app.js's helpers and yak.js.
const TX = 36, TY = 18, TZ = 34;  // one floor tile on screen, and one tile of height
const FD = 8, FH = 4;             // rooms are 8 deep, the hall between the two rows is 4
const WALK = 2.5;                 // tiles a second
const iso = (u, v, z = 0) => [(u - v) * TX, (u + v) * TY - z * TZ];
const GLOW = {idle: '#b9a7c9', working: '#5fb4ff', waiting: '#ffb84a', done: '#4fe0a0', error: '#ff7a70', queued: '#c9a2ff'};
const SAYS = {idle: 'idle', working: 'working', waiting: 'needs you', done: 'done', error: 'hit a snag', queued: 'queued'};
const COATS = ['#ffb38a', '#b9a2ff', '#8fd3ff', '#ffd77a', '#9be8c0', '#ff9fb8', '#c99a78', '#7f9cf5', '#6fd6d0', '#e58be0', '#d9e58a', '#f2e6d8'];
const ROOMS = ['#f09a6c', '#b793e6', '#7cb6dc', '#e48fb4', '#e6c06a', '#8cc4a4'];
const PLACE = {shelf: 'File shelf', terminal: 'Terminal', web: 'Web portal', board: 'Task board'};
const coats = new Map();  // everyone gets a coat, the least worn one on the floor
function coatOf(a, all) {
  if (a.kind === 'lead') return '';
  if (!coats.has(a.id)) {
    const n = hash(a.id), worn = hex => all.filter(x => coats.get(x.id) === hex).length;
    coats.set(a.id, COATS.map((_, i) => COATS[(n + i) % COATS.length]).reduce((best, hex) => worn(hex) < worn(best) ? hex : best));
  }
  return coats.get(a.id);
}
const hash = s => { let n = 7; for (const c of s) n = (n * 31 + c.charCodeAt(0)) >>> 0; return n; };
const ease = (a, b, dt, rate) => a + (b - a) * (1 - Math.exp(-rate * dt));

// ---- the drawing kit: solids on the floor, each kind drawn once and kept ---------------------
const tone = (hex, by) => {  // by < 0 darkens, > 0 lightens
  const n = parseInt(hex.slice(1), 16), f = c => Math.round(by < 0 ? c * (1 + by) : c + (255 - c) * by);
  return `rgb(${f(n >> 16)},${f(n >> 8 & 255)},${f(n & 255)})`;
};
function face(c, points, fill, edge) {
  c.beginPath(); points.forEach(([x, y], i) => i ? c.lineTo(x, y) : c.moveTo(x, y)); c.closePath();
  c.fillStyle = fill; c.fill();
  if (edge) { c.strokeStyle = edge; c.lineWidth = .8; c.lineJoin = 'round'; c.stroke(); }
}
function fade(c, a, b, from, to) { const g = c.createLinearGradient(...a, ...b); g.addColorStop(0, from); g.addColorStop(1, to); return g; }
// a box: light comes from the upper left, so the top is brightest and the right side is in shade
function box(c, u, v, z, du, dv, dz, hex, shine = .22) {
  const A = iso(u, v, z + dz), B = iso(u + du, v, z + dz), C = iso(u + du, v + dv, z + dz), D = iso(u, v + dv, z + dz);
  const c0 = iso(u + du, v + dv, z), d0 = iso(u, v + dv, z), b0 = iso(u + du, v, z);
  face(c, [D, C, c0, d0], fade(c, D, d0, tone(hex, -.12), tone(hex, -.34)));
  face(c, [C, B, b0, c0], fade(c, C, c0, tone(hex, -.36), tone(hex, -.56)));
  face(c, [A, B, C, D], fade(c, A, C, tone(hex, shine), tone(hex, .02)), 'rgba(255,240,225,.2)');
}
function blob(c, u, v, r, alpha, squash = 1) {  // a soft contact shadow
  const [x, y] = iso(u, v);
  c.save(); c.translate(x, y); c.scale(1, .5 * squash);
  const g = c.createRadialGradient(0, 0, 0, 0, 0, r * TX * 1.4);
  g.addColorStop(0, `rgba(18,6,28,${alpha})`); g.addColorStop(.55, `rgba(18,6,28,${alpha * .55})`); g.addColorStop(1, 'rgba(18,6,28,0)');
  c.fillStyle = g; c.beginPath(); c.arc(0, 0, r * TX * 1.4, 0, 7); c.fill(); c.restore();
}
const disc = (c, u, v, z, r, fill) => { const [x, y] = iso(u, v, z); c.beginPath(); c.ellipse(x, y, r * TX * 1.35, r * TX * .675, 0, 0, 7); c.fillStyle = fill; c.fill(); };
function plant(c, u, v, size = 1) {
  blob(c, u, v, .5 * size, .4);
  const [x, y] = iso(u, v), s = size;
  c.beginPath(); c.moveTo(x - 9 * s, y - 15 * s); c.lineTo(x - 6.500 * s, y); c.quadraticCurveTo(x, y + 4 * s, x + 6.500 * s, y); c.lineTo(x + 9 * s, y - 15 * s); c.closePath();
  c.fillStyle = fade(c, [x - 9, y], [x + 9, y], '#f0c9ae', '#a8685f'); c.fill();
  c.beginPath(); c.ellipse(x, y - 15 * s, 9 * s, 3.500 * s, 0, 0, 7); c.fillStyle = '#5a3040'; c.fill();
  for (let i = 0; i < 9; i++) {
    const a = -Math.PI / 2 + (i - 4) * .3, l = (25 + 9 * Math.cos((i - 4) * .7) + (i % 2) * 6) * s, ex = x + Math.cos(a) * l * .8, ey = y - 15 * s + Math.sin(a) * l;
    const bend = (i - 4) * 2.4 * s;
    c.beginPath(); c.moveTo(x, y - 14 * s); c.quadraticCurveTo(x + bend - 5 * s, y - 27 * s, ex, ey); c.quadraticCurveTo(x + bend + 5 * s, y - 25 * s, x, y - 14 * s);
    c.fillStyle = fade(c, [x, y - 14 * s], [ex, ey], '#2f6a5e', i % 2 ? '#7fd0a4' : '#5bb28e'); c.fill();
  }
}
function lampBody(c, u, v) {
  blob(c, u, v, .35, .4); box(c, u - .16, v - .16, 0, .32, .32, .06, '#4a3552');
  const [x, y] = iso(u, v), top = y - 2.15 * TZ;
  c.strokeStyle = '#d9b08c'; c.lineWidth = 1.8; c.beginPath(); c.moveTo(x, y - 2); c.lineTo(x, top); c.stroke();
  c.beginPath(); c.moveTo(x - 7, top - 13); c.lineTo(x + 7, top - 13); c.lineTo(x + 13, top + 5); c.quadraticCurveTo(x, top + 11, x - 13, top + 5); c.closePath();
  c.fillStyle = fade(c, [x, top - 13], [x, top + 8], '#ffe9c4', '#ffb468'); c.fill();
}
// furniture stands at its own origin; `size` is the room it needs left, up, right and down of it
const FURNITURE = {
  desk: {size: [60, 80, 60, 40], draw(c) {
    blob(c, .8, .5, .95, .42);
    box(c, .06, .08, 0, .14, .62, .6, '#8a5a52'); box(c, 1.4, .08, 0, .14, .62, .6, '#8a5a52'); box(c, 0, 0, .6, 1.6, .8, .09, '#c98f6d');
    box(c, .6, .16, .69, .34, .14, .1, '#4b3a55'); box(c, .3, .18, .78, .95, .08, .62, '#3b2d47', .3);
    box(c, 1.28, .42, .69, .14, .14, .16, '#ffe3c2'); box(c, .12, .3, .69, .22, .34, .05, '#f3dccb');
  }},
  bigdesk: {size: [80, 90, 80, 60], draw(c) {
    blob(c, 1.3, .6, 1.5, .45);
    box(c, 0, .05, 0, .8, .9, .66, '#7d4b4c'); box(c, 1.8, .05, 0, .8, .9, .66, '#7d4b4c'); box(c, -.08, 0, .66, 2.76, 1.02, .1, '#d79a70');
    box(c, 1.1, .2, .76, .34, .14, .1, '#4b3a55'); box(c, .7, .22, .84, 1.15, .08, .74, '#3b2d47', .3); box(c, .16, .34, .76, .3, .44, .08, '#f3dccb'); box(c, .2, .38, .84, .26, .36, .06, '#ffb38a');
    box(c, 2.2, .5, .76, .17, .17, .19, '#ffe3c2');
  }},
  shelf: {size: [60, 110, 80, 40], draw(c) {
    blob(c, .95, .35, 1.05, .45); box(c, 0, 0, 0, 1.9, .5, 2.2, '#8a5a55', .3);
    const books = ['#ffb38a', '#c9a2ff', '#ffe0a3', '#7fc4e8', '#ff9fb8', '#8edcb4', '#f3dccb'];
    for (let r = 0; r < 3; r++) {
      const z = .16 + r * .68; face(c, [iso(.1, .5, z + .56), iso(1.8, .5, z + .56), iso(1.8, .5, z), iso(.1, .5, z)], '#3a2136');
      let u = .14; for (let i = 0; u < 1.68; i++) { const w = .1 + (i * 7 + r * 5) % 4 * .025, t = .36 + (i * 5 + r * 3) % 5 * .035; if ((i + r * 2) % 7 !== 6) box(c, u, .4, z, w, .1, t, books[(i * 3 + r) % 7]); u += w + .02; }
    }
  }},
  terminal: {size: [50, 100, 70, 40], draw(c) {
    blob(c, .7, .4, .85, .45); box(c, 0, 0, 0, 1.4, .7, .55, '#5b4668'); box(c, .08, .1, .55, 1.24, .22, 1.2, '#2b2036', .35);
    face(c, [iso(.16, .32, 1.66), iso(1.24, .32, 1.66), iso(1.24, .32, .66), iso(.16, .32, .66)], '#0f1722'); box(c, .3, .42, .55, .8, .22, .04, '#cbb9d6');
  }},
  web: {size: [50, 115, 70, 40], draw(c) {
    blob(c, .7, .35, .85, .45); box(c, -.05, .05, 0, 1.5, .62, .16, '#6a5179'); box(c, .1, .16, .16, 1.2, .4, .08, '#8a6d9a');
  }},
  board: {size: [70, 110, 30, 60], draw(c) {
    blob(c, .1, 1.2, .8, .35); box(c, 0, .1, 0, .1, .1, .5, '#8a5a52'); box(c, 0, 2.2, 0, .1, .1, .5, '#8a5a52'); box(c, 0, 0, .45, .12, 2.4, 1.55, '#c98f6d');
    face(c, [iso(.121, 2.32, 1.92), iso(.121, .08, 1.92), iso(.121, .08, .53), iso(.121, 2.32, .53)], fade(c, iso(0, 2.3, 1.9), iso(0, 0, .5), '#fff3e4', '#ecd3cf'));
  }},
  mailbox: {size: [40, 80, 40, 30], draw(c) {
    blob(c, .3, .3, .55, .5); box(c, .22, .22, 0, .16, .16, .75, '#8a5a52'); box(c, 0, 0, .75, .6, .9, .46, '#ff8a5c', .35);
    face(c, [iso(.61, .8, 1.1), iso(.61, .12, 1.1), iso(.61, .12, 1), iso(.61, .8, 1)], '#5a2430'); box(c, .02, .9, 1.02, .05, .05, .42, '#ffe3c2'); box(c, .02, .9, 1.3, .3, .05, .16, '#ffd25e');
  }},
  sofa: {size: [110, 60, 90, 70], draw(c) {
    blob(c, 1.5, .6, 1.6, .42); box(c, 0, 0, 0, 3, .32, .95, '#a4527a', .28); box(c, 0, .3, 0, 3, .8, .42, '#c2688c', .25);
    box(c, 0, .1, 0, .28, 1.05, .66, '#a4527a', .28); box(c, 2.72, .1, 0, .28, 1.05, .66, '#a4527a', .28); box(c, .5, .32, .42, .5, .2, .42, '#ffc58f', .3); box(c, 1.9, .32, .42, .5, .2, .42, '#cbb0ff', .3);
  }},
  coffee: {size: [60, 90, 110, 50], draw(c) {
    blob(c, 1.3, .4, 1.4, .42); box(c, 0, 0, 0, 2.7, .8, .85, '#8c5b63'); box(c, -.05, -.02, .85, 2.8, .86, .08, '#f1d6c4');
    box(c, .3, .15, .93, .62, .46, .72, '#4b3a55', .35); box(c, .42, .56, .98, .36, .12, .2, '#ffb468'); for (let i = 0; i < 4; i++) box(c, 1.25 + i * .3, .3, .93, .15, .15, .16, ['#ffb38a', '#c9a2ff', '#ffe3c2', '#8edcb4'][i]);
  }},
  table: {size: [70, 50, 70, 50], draw(c) {
    blob(c, .6, .6, 1, .4); box(c, .5, .5, 0, .2, .2, .5, '#8a5a52'); const [x, y] = iso(.6, .6, .5);
    c.beginPath(); c.ellipse(x, y + 3, 34, 17, 0, 0, 7); c.fillStyle = '#8a5648'; c.fill(); c.beginPath(); c.ellipse(x, y, 34, 17, 0, 0, 7); c.fillStyle = fade(c, [x - 30, y - 12], [x + 30, y + 12], '#f0b98d', '#c98466'); c.fill();
    box(c, .4, .5, .5, .16, .16, .15, '#ffe3c2'); box(c, .72, .62, .5, .26, .2, .05, '#cbb0ff');
  }},
  plant: {size: [36, 62, 36, 14], draw: c => plant(c, 0, 0)}, tall: {size: [50, 90, 50, 18], draw: c => plant(c, 0, 0, 1.45)},
  lamp: {size: [30, 100, 30, 16], draw: c => lampBody(c, 0, 0)},
};
function light() {  // warm light, painted once
  if (!light.e) { const e = light.e = document.createElement('canvas'), c = e.getContext('2d'); e.width = e.height = 256; const g = c.createRadialGradient(128, 128, 0, 128, 128, 128); g.addColorStop(0, 'rgb(255,190,120)'); g.addColorStop(.25, 'rgba(255,170,104,.55)'); g.addColorStop(.6, 'rgba(255,140,96,.16)'); g.addColorStop(1, 'rgba(255,120,90,0)'); c.fillStyle = g; c.fillRect(0, 0, 256, 256); }
  return light.e;
}
const SHARP = 2.5;  // pictures are kept this many times larger than at zoom 1
for (const f of Object.values(FURNITURE)) f.size = f.size.map(n => n + 36);  // room for the soft shadows
const kept = new Map();
function picture(name, dark) {  // dark: the same thing with the light off
  if (dark) {
    const id = name + ' dark'; if (kept.has(id)) return kept.get(id);
    const p = picture(name), e = document.createElement('canvas'), c = e.getContext('2d'); e.width = p.width; e.height = p.height; c.drawImage(p, 0, 0);
    c.globalCompositeOperation = 'source-atop'; c.fillStyle = 'rgba(34,16,48,.62)'; c.fillRect(0, 0, e.width, e.height); kept.set(id, e); return e;
  }
  if (!kept.has(name)) {
    const {size: [l, t, r, b], draw} = FURNITURE[name], e = document.createElement('canvas');
    e.width = (l + r) * SHARP; e.height = (t + b) * SHARP; const c = e.getContext('2d'); c.scale(SHARP, SHARP); c.translate(l, t); draw(c); kept.set(name, e);
  }
  return kept.get(name);
}

// ---- the building ----------------------------------------------------------------------------
// Rooms stand along both sides of a hall. The Lead's office comes first, across from the lounge.
function plan(rooms, agents) {
  const B = {rooms: [], things: [], walls: [], blocks: [], desks: {}, spots: {}};
  const put = (kind, u, v, du, dv, extra) => { B.things.push({kind, u, v, home: B.rooms[B.rooms.length - 1], key: u + v + (du + dv) / 2, ...extra}); if (du) B.blocks.push([u, v, du, dv]); };
  const wall = (u, v, du, dv, high) => B.walls.push({u, v, du, dv, high, key: u + v + (du + dv) / 2});
  const ends = [0, 0];
  const add = (key, name, side, people, hue) => {
    const cols = Math.max(2, Math.ceil(people.length / 2)), W = Math.max(10.5, 2.6 + 3 * cols), u = ends[side], v = side ? FD + FH : 0;
    ends[side] += W;
    const room = {key, name, side, u, v, W, hue, light: 0, door: [u + W - 1.5, side ? v : v + FD]};
    B.rooms.push(room); B.spots[key] = {};
    if (key !== ':lounge') {
      put('shelf', u + .7, v + .25, 1.9, .5); put('terminal', u + 4.1, v + .3, 1.4, .7); put('web', u + 7.3, v + .3, 1.4, .6, {room}); put('board', u + .25, v + 3, .15, 2.4, {room});
      B.spots[key] = {shelf: [u + 1.7, v + 1.65, 135], terminal: [u + 4.8, v + 1.75, 135], web: [u + 8, v + 1.75, 135], board: [u + 1.45, v + 4.2, -135]};
    }
    if (key === ':lead') {
      put('bigdesk', u + 3.500, v + 3.500, 2.6, 1); B.desks.lead = {u: u + 4.9, v: v + 5.7, room, screen: [u + 4.2, v + 3.72, 1.15, .84, .74], big: true};
      put('tall', u + .7, v + 7.2, .3, .3); put('lamp', u + 7.2, v + 3.4, .2, .2);
    } else if (key === ':lounge') {
      put('coffee', u + .7, v + .3, 2.7, .8); put('sofa', u + 3.8, v + .3, 3, 1.1); put('table', u + 4.4, v + 2.9, 1.2, 1.2); put('tall', u + 8.2, v + 7.1, .3, .3); put('plant', u + .6, v + 7.1, .3, .3); put('lamp', u + .7, v + 3.4, .2, .2);
      B.spots[key] = {coffee: [u + 1.7, v + 1.95, 135], rest: [u + 3.2, v + 5.4, 0], chat: [u + 6.6, v + 4.4, -60]};
    } else {
      people.forEach((a, i) => {
        const du = u + 2.8 + 3 * (i % cols), dv = v + (i < cols ? 3 : 5.6);
        put('desk', du, dv, 1.6, .8); B.desks[a.id] = {u: du + .8, v: dv + 1.42, room, screen: [du + .3, dv + .27, .95, .78, .62]};
      });
      put('lamp', u + W - .6, v + 2.4, .2, .2); put('plant', u + .6, v + 7.3, .3, .3);
      if (cols * 2 > people.length + 1) put('table', u + 3 + 3 * (cols - 1), v + 5.9, 1.2, 1.2);
    }
    // walls you can see through; the row at the back is taller
    for (let i = 0; i < FD; i++) if (u > 0 || side) wall(u, v + i, .1, 1, u ? .85 : 2.1);
    for (let i = 0; i < Math.ceil(W); i++) {
      const w = Math.min(1, W - i), mid = u + i + w / 2, door = Math.abs(mid - room.door[0]) < .95;
      if (!side) { if (!door) wall(u + i, v + FD - .1, w, .1, .42); } else if (!door) wall(u + i, v, w, .1, 1.15);
    }
    B.things.push({kind: 'sign', room, u: room.door[0], v: room.door[1], key: room.door[0] + room.door[1] + .2});
  };
  add(':lead', 'Lead', 0, [], '#ffb84a'); add(':lounge', 'Lounge', 1, [], '#ff9fb8');
  rooms.forEach((r, i) => add(r.key, r.name, ends[0] <= ends[1] ? 0 : 1, agents.filter(a => a.room === r.key), ROOMS[hash(r.key) % ROOMS.length], i));
  B.L = Math.max(...ends); B.ends = ends;
  const inside = B.things.length; put('mailbox', 4.2, FD + .5, .6, .9); B.spots.mail = [5.8, FD + 1.6];
  put('plant', .5, FD + .6, .3, .3); if (B.L > 16) put('plant', 14, FD + .5, .3, .3);
  for (const o of B.things.slice(inside)) o.home = null;  // these stand in the hall
  const [x0] = iso(0, FD * 2 + FH), x1 = Math.max(iso(ends[0], 0)[0], iso(B.L, FD)[0]), y1 = Math.max(iso(ends[1], FD * 2 + FH)[1], iso(B.L, FD + FH)[1]);
  B.box = {x: x0 - 40, y: -2.6 * TZ - 30, w: x1 - x0 + 80, h: y1 + 2.6 * TZ + 150};
  // half-tile map for finding a way round the furniture
  B.nu = Math.ceil(B.L * 2) + 1; B.nv = (FD * 2 + FH) * 2 + 1; B.shut = new Uint8Array(B.nu * B.nv);
  const close = (u, v, du, dv, m) => { for (let j = Math.max(0, Math.ceil((v - m) * 2)); j <= Math.min(B.nv - 1, (v + dv + m) * 2); j++) for (let i = Math.max(0, Math.ceil((u - m) * 2)); i <= Math.min(B.nu - 1, (u + du + m) * 2); i++) B.shut[j * B.nu + i] = 1; };
  for (const b of B.blocks) close(...b, .35); for (const w of B.walls) close(w.u, w.v, w.du, w.dv, .3);
  for (const side of [0, 1]) close(ends[side], side ? FD + FH : 0, B.L - ends[side] + 1, FD, side ? 0 : -.01);  // no room was built there
  for (const r of B.rooms) for (let j = -2; j <= 2; j++) for (let i = -1; i <= 1; i++) B.shut[Math.round(r.door[1] * 2 + j) * B.nu + Math.round(r.door[0] * 2 + i)] = 0;
  return B;
}
function route(B, from, to) {
  const at = ([u, v]) => Math.min(B.nv - 1, Math.max(0, Math.round(v * 2))) * B.nu + Math.min(B.nu - 1, Math.max(0, Math.round(u * 2)));
  const start = at(from), goal = at(to), came = new Int32Array(B.shut.length).fill(-1), queue = [start]; came[start] = start;
  for (let q = 0; q < queue.length && came[goal] < 0; q++) {
    const n = queue[q], i = n % B.nu, j = (n - i) / B.nu;
    for (const [di, dj] of [[1, 0], [0, 1], [-1, 0], [0, -1], [1, 1], [-1, 1], [1, -1], [-1, -1]]) {
      const x = i + di, y = j + dj, m = y * B.nu + x;
      if (x < 0 || y < 0 || x >= B.nu || y >= B.nv || came[m] >= 0 || (B.shut[m] && m !== goal && !(B.shut[n] && q < 60))) continue;
      if (di && dj && (B.shut[j * B.nu + x] || B.shut[m - di])) continue;
      came[m] = n; queue.push(m);
    }
  }
  if (came[goal] < 0) return null;
  const path = [to]; for (let n = came[goal]; n !== start; n = came[n]) path.unshift([n % B.nu / 2, Math.floor(n / B.nu) / 2]);
  // pull the string tight: skip corners that can be seen past
  const clear = (a, b) => { const n = Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]) * 5); for (let k = 1; k < n; k++) if (B.shut[at([a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n])]) return false; return true; };
  const out = []; let here = from;
  for (let k = 0; k < path.length;) { let far = k; for (let j = path.length - 1; j > k; j--) if (clear(here, path[j])) { far = j; break; } out.push(here = path[far]); k = far + 1; }
  return out;
}
// everything that never moves and never hides a yak: slab, floors, rugs, tall windows
function ground(B) {
  const e = document.createElement('canvas'), q = Math.min(2, 7000 / B.box.w), c = e.getContext('2d');
  e.width = B.box.w * q; e.height = B.box.h * q; c.scale(q, q); c.translate(-B.box.x, -B.box.y);
  const quad = (u, v, du, dv, z, fill, edge) => face(c, [iso(u, v, z), iso(u + du, v, z), iso(u + du, v + dv, z), iso(u, v + dv, z)], fill, edge);
  const slabs = [[0, FD, B.L, FH, '#6d4569'], ...B.rooms.map(r => [r.u, r.v, r.W, FD, '#7a4a66', r])];
  c.save(); c.filter = 'blur(22px)'; for (const [u, v, du, dv] of slabs) quad(u + .6, v + .6, du, dv, -1.3, 'rgba(14,4,24,.5)'); c.restore();
  for (const [u, v, du, dv] of slabs) {  // the floor's own thickness
    const a = iso(u, v + dv), b = iso(u + du, v + dv), d = iso(u + du, v), low = p => [p[0], p[1] + 13];
    face(c, [a, b, low(b), low(a)], fade(c, a, low(a), 'rgba(150,84,104,.95)', 'rgba(74,34,72,.95)')); face(c, [b, d, low(d), low(b)], fade(c, b, low(b), 'rgba(104,52,86,.95)', 'rgba(48,20,56,.95)'));
  }
  for (const [u, v, du, dv, , r] of slabs) {
    quad(u, v, du, dv, 0, r ? fade(c, iso(u, v), iso(u + du, v + dv), '#a26a72', '#5e3a63') : fade(c, iso(u, v), iso(u + du, v + dv), '#7c5074', '#553463'));
    c.save(); c.beginPath(); [iso(u, v), iso(u + du, v), iso(u + du, v + dv), iso(u, v + dv)].forEach(([x, y], i) => i ? c.lineTo(x, y) : c.moveTo(x, y)); c.clip();
    if (r) for (let j = 0; j < dv * 2; j++) for (let i = -1; i < du / 2.5 + 1; i++) {  // planks, each a slightly different wood
      const k = hash(`${j}/${i}/${r.key}`), s = u + i * 2.5 + (j % 3) * .8; quad(s, v + j / 2, 2.5, .5, 0, k % 2 ? `rgba(255,214,180,${.015 + k % 5 * .011})` : `rgba(40,10,40,${.015 + k % 7 * .012})`, 'rgba(40,14,44,.16)');
    } else for (let i = 0; i < du; i++) for (let j = 0; j < dv; j++) quad(u + i, v + j, 1, 1, 0, (i + j) % 2 ? 'rgba(255,220,235,.05)' : 'rgba(30,8,40,.05)');
    c.restore();
  }
  const [ha, hb] = [iso(0, FD + FH / 2), iso(B.L, FD + FH / 2)];
  quad(.8, FD + 2.05, B.L - 1.6, 1.3, 0, fade(c, ha, hb, 'rgba(255,148,87,.34)', 'rgba(192,132,252,.3)'), 'rgba(255,226,200,.28)'); quad(.95, FD + 2.18, B.L - 1.9, 1.04, 0, 'rgba(0,0,0,0)', 'rgba(255,226,200,.16)');
  for (const r of B.rooms) {
    const glow = (a, z = 0) => { const [x, y] = iso(r.u + r.W / 2, r.v + FD / 2, z); const g = c.createRadialGradient(x, y, 0, x, y, 200); g.addColorStop(0, r.hue + a); g.addColorStop(1, r.hue + '00'); return g; };
    quad(r.u, r.v, r.W, FD, 0, glow('30'));
    if (r.key === ':lead') for (const [m, a] of [[0, '66'], [.16, '3a'], [.3, '55']]) quad(r.u + 2.6 + m, r.v + 3.1 + m, 4.6 - 2 * m, 3.9 - 2 * m, 0, r.hue + a, 'rgba(255,240,220,.3)');
    if (r.key === ':lounge') for (const [k, a] of [[1.75, '4a'], [1.55, '38'], [1.2, '44']]) disc(c, r.u + 5, r.v + 3.6, 0, k, r.hue + a);
  }
  // tall outer walls at the back, with windows onto the sunset
  const high = 2.5, pane = (p, q0) => face(c, p, q0);
  for (const r of B.rooms.filter(x => !x.side)) {
    const a = iso(r.u, r.v, high), b = iso(r.u + r.W, r.v, high), a0 = iso(r.u, r.v), b0 = iso(r.u + r.W, r.v);
    face(c, [a, b, b0, a0], fade(c, a, a0, 'rgba(150,92,120,.62)', 'rgba(92,50,84,.9)'), 'rgba(255,226,206,.35)');
    for (let i = 0; i < Math.floor((r.W - 1) / 2.6); i++) {
      const u = r.u + .9 + i * 2.6, p = [iso(u, 0, 2.2), iso(u + 1.7, 0, 2.2), iso(u + 1.7, 0, 1.05), iso(u, 0, 1.05)];
      c.save(); c.globalCompositeOperation = 'destination-out'; pane(p, 'rgba(0,0,0,.72)'); c.restore(); pane(p, fade(c, p[0], p[2], 'rgba(255,190,120,.5)', 'rgba(255,120,140,.16)'));
      c.strokeStyle = 'rgba(255,236,220,.6)'; c.lineWidth = 1.4; c.beginPath(); c.moveTo(...iso(u + .85, 0, 2.2)); c.lineTo(...iso(u + .85, 0, 1.05)); c.moveTo(...p[0]); [p[1], p[2], p[3], p[0]].forEach(z => c.lineTo(...z)); c.stroke();
      c.save(); c.globalCompositeOperation = 'screen'; quad(u + .5, .9, 1.7, 2.6, 0, fade(c, iso(u, 1), iso(u + 1, 3.6), 'rgba(255,170,110,.2)', 'rgba(255,170,110,0)')); c.restore();
    }
  }
  const l = [iso(0, FD, high), iso(0, 0, high), iso(0, 0), iso(0, FD)]; face(c, l, fade(c, l[1], l[2], 'rgba(120,70,108,.62)', 'rgba(72,38,76,.9)'), 'rgba(255,226,206,.3)');
  return {e, q};
}

// ---- the yaks: small copies of the painted sheet, one coat colour each -------------------------
const Herd = {
  coats: new Map(),
  async load() { this.ready ||= Perch.load(); await this.ready; this.art = Perch.yak.art; this.sheet = Perch.img; },
  coat(hex, size) {
    const id = hex + size; if (this.coats.has(id)) return this.coats.get(id);
    const e = document.createElement('canvas'), c = e.getContext('2d'), parts = {}; let x = 0, y = 0, row = 0;
    const list = Object.entries(this.art.parts).sort((a, b) => b[1][3] - a[1][3]); e.width = 1024;
    for (const [n, [, , w, hi, ox, oy]] of list) { const W = Math.ceil(w * size) + 2, H = Math.ceil(hi * size) + 2; if (x + W > 1024) { x = 0; y += row; row = 0; } parts[n] = [x, y, W - 1, H - 1, ox * size, oy * size]; x += W; row = Math.max(row, H); }
    e.height = y + row; c.imageSmoothingQuality = 'high';
    for (const [n, [sx, sy, w, hi]] of list) c.drawImage(this.sheet, sx, sy, w, hi, parts[n][0], parts[n][1], w * size, hi * size);
    if (hex) {
      const plain = document.createElement('canvas'); plain.width = e.width; plain.height = e.height; plain.getContext('2d').drawImage(e, 0, 0);
      c.globalCompositeOperation = 'multiply'; c.globalAlpha = .62; c.fillStyle = hex; c.fillRect(0, 0, e.width, e.height);
      c.globalCompositeOperation = 'destination-in'; c.globalAlpha = 1; c.drawImage(plain, 0, 0);
    }
    const coat = {img: e, art: {...this.art, k: this.art.k * size, parts}}; this.coats.set(id, coat); return coat;
  },
  draw(c, yak, hex, x, y, width, dense) {
    const coat = this.coat(hex, width * dense / 630 > .3 ? .5 : .2), art = yak.art;
    yak.art = coat.art; yak.draw(c, coat.img, x, y, width); yak.art = art;
  },
};

const Floor = {
  still: matchMedia('(prefers-reduced-motion: reduce)'), people: new Map(), mail: [], seen: new Set(), cam: null, open: '', hover: '', data: null, build: null, sig: '', spark: [],

  async show(body) {
    body.classList.add('floor'); this.body = body; this.cam = null; this.view = null; this.sig = ''; this.people.clear(); this.mail = []; this.seen.clear(); this.first = true; this.bar = this.doors = ''; this.open = this.follow = this.hover = this.shown = ''; this.build = this.data = null; this.spark = []; this.moved = false; this.resize?.disconnect();
    const canvas = this.canvas = h('canvas', {tabindex: '0', role: 'img', 'aria-label': 'Office floor. Arrow keys move, plus and minus zoom. The list below names everyone.'});
    this.hud = h('div', {class: 'fhud', role: 'status'}); this.strip = h('div', {class: 'fstrip'}); this.tabs = h('div', {class: 'frooms glass', role: 'group', 'aria-label': 'Rooms'}); this.room = ''; this.panel = h('aside', {class: 'fpanel glass', 'aria-label': 'Details', hidden: true});
    const step = by => () => this.zoom(by);
    body.replaceChildren(h('div', {class: 'fstage'}, canvas, this.hud, this.tabs, h('div', {class: 'fzoom glass'}, btn('+', step(1.3), {'aria-label': 'Zoom in'}), btn('−', step(1 / 1.3), {'aria-label': 'Zoom out'}), btn('Fit', () => this.enter('')))), this.strip, this.panel);
    this.controls(canvas);
    try { await Herd.load(); } catch { toast('The yak art did not load', true); return; } if (!body.isConnected || body !== this.body) return;
    this.resize = new ResizeObserver(() => { if (!canvas.isConnected) { this.resize.disconnect(); return; } if (!this.moved) this.fit(true); this.wake(); }); this.resize.observe(canvas);
    await this.poll(body);
  },
  async poll(body) {
    if (body !== this.body || !body.isConnected) return;
    try { if (!document.hidden) { const where = repo(), data = await get('/api/floor', {repo: where}); if (body !== this.body || !body.isConnected) return; this.repo = where; this.take(data); this.offline = false; } }
    catch (e) { if (!this.offline) toast(e.message, true); this.offline = true; }
    clearTimeout(this.timer); this.timer = setTimeout(() => this.poll(body), 1500);
  },

  // ---- what the server said ----
  take(d) {
    this.data = d;
    const sig = JSON.stringify([d.rooms.map(r => r.key), d.agents.map(a => [a.id, a.room])]);
    if (sig !== this.sig) {
      const lights = Object.fromEntries((this.build?.rooms || []).map(r => [r.key, [r.light, r.quiet]])); this.sig = sig; this.build = plan(d.rooms, d.agents); this.base = ground(this.build);
      for (const r of this.build.rooms) { r.light = lights[r.key]?.[0] || 0; r.quiet = lights[r.key]?.[1] || 0; }
      for (const p of this.people.values()) p.goal = '';
      if (!this.moved || this.room) this.fit(this.first);
    }
    const B = this.build, all = [{...d.lead, room: ':lead'}, ...d.agents], here = new Set(all.map(a => a.id));
    all.forEach((a, i) => {
      let p = this.people.get(a.id);
      if (!p) {
        const desk = B.desks[a.id], n = hash(a.id), yak = new Yak(Herd.art, 1 + n % 9999); yak.t = n % 50; yak.blink = yak.glance = yak.flick = yak.breeze = yak.t + n % 5; yak.next = yak.t + 6 + n % 9; yak.dir = n % 2 ? 1 : -1; yak.yaw = 45 * yak.dir;
        const door = desk.room.door, inside = this.first || this.still.matches;
        p = {id: a.id, yak, u: inside ? desk.u : door[0], v: inside ? desk.v : door[1], path: [], alpha: inside ? 1 : 0, goal: inside ? 'desk' : '', coat: coatOf(a, d.agents), size: a.kind === 'lead' ? 104 : a.kind === 'session' ? 74 : 62, was: a.status, since: performance.now() - 60000, turn: 0};
        this.people.set(a.id, p);
      }
      if (p.was !== a.status) { p.was = a.status; p.since = performance.now(); if (a.status === 'done') this.burst(p); }
      p.a = a; p.gone = false; p.order = i;
    });
    for (const p of this.people.values()) if (!here.has(p.id)) p.gone = true;
    for (const m of d.mail) { if (!this.seen.has(m.id) && !this.first && !this.still.matches) this.mail.push({...m, at: -.15 * this.mail.length}); this.seen.add(m.id); }
    this.first = false; this.words(d); this.wake();
  },
  words(d) {
    const rooms = JSON.stringify([d.rooms, d.agents.map(a => [a.room, a.status])]);
    if (rooms !== this.doors) {
      this.doors = rooms; const had = this.tabs.contains(document.activeElement) ? document.activeElement.dataset.room : null;
      const tab = (key, name, state, title) => { const b = btn([key ? h('i', {class: 'fdot ' + state}) : null, name], () => this.enter(key), {title}); b.dataset.room = key; return b; };
      this.tabs.replaceChildren(tab('', 'All', '', 'The whole floor'), ...d.rooms.map(r => {
        const has = s => d.agents.filter(a => a.room === r.key && a.status === s).length, state = ['waiting', 'working', 'error'].find(has) || 'idle';
        return tab(r.key, r.name, state, `${r.name}: ${has('working')} working, ${has('waiting')} waiting for you`);
      }));
      this.tabs.hidden = !d.rooms.length; this.mark(); if (had !== null) [...this.tabs.children].find(b => b.dataset.room === had)?.focus({preventScroll: true});
    }
    const c = d.counts, live = [['working', c.working, 'working'], ['waiting', c.waiting, 'waiting for you'], ['done', c.done, 'done'], ...(c.queued ? [['queued', c.queued, 'queued']] : []), ...(c.trouble ? [['error', c.trouble, 'hit a snag']] : [])];
    const everyone = [d.lead, ...d.agents], sig = JSON.stringify([live, d.paused, everyone.map(a => [a.id, a.name, a.status, a.tool, a.target]), this.open]);
    if (sig !== this.bar) {
      this.bar = sig;
      this.hud.replaceChildren(...live.map(([k, n, text]) => h('span', {class: 'fcount ' + k + (n ? ' some' : '')}, h('b', {}, String(n)), text)), d.paused ? h('span', {class: 'fcount waiting some'}, 'all workers paused') : '');
      const focus = this.strip.contains(document.activeElement) ? document.activeElement.dataset.id : '';
      this.strip.replaceChildren(...everyone.map(a => {
        const b = btn([this.portrait(a), h('span', {class: 'who'}, h('b', {}, a.name), h('small', {}, this.doing(a)))], () => this.pick(a.id), {class: 'fcard ' + a.status + (this.open === a.id ? ' on' : ''), 'aria-label': `${a.name}, ${SAYS[a.status]}`, 'aria-pressed': String(this.open === a.id)}); b.dataset.id = a.id; return b;
      }), d.agents.length ? '' : h('p', {class: 'none'}, 'Nobody else is in. Ask the Lead for something and workers will walk in.'));
      if (focus) [...this.strip.children].find(x => x.dataset?.id === focus)?.focus({preventScroll: true});
    }
    this.detail();
  },
  doing(a) {
    if (a.status === 'working' && this.data.paused && a.kind === 'worker') return 'paused';
    return a.status === 'working' && a.tool ? `${a.tool}${a.target ? ' ' + a.target.split(/[\\/]/).pop() : ''}` : SAYS[a.status];
  },
  portrait(a) {
    const e = h('canvas', {class: 'fface', width: '72', height: '72', 'aria-hidden': 'true'}), y = new Yak(Herd.art, 3); y.next = 1e9; y.set({waiting: 'ask', error: 'snag', done: 'happy'}[a.status] || 'idle'); for (let i = 0; i < 4; i++) y.step(.1);
    Herd.draw(e.getContext('2d'), y, coatOf(a, this.data.agents), 33, 90, 96, 1); return e;
  },

  // ---- the panel ----
  pick(id) { this.open = this.open === id ? '' : id; this.shown = ''; this.follow = this.open; if (this.data) this.words(this.data); this.wake(); },
  detail() {
    const a = this.open && [this.data.lead, ...this.data.agents].find(x => x.id === this.open), panel = this.panel;
    this.body.classList.toggle('has-panel', !!a);
    if (!a) { panel.hidden = true; if (this.open) { this.open = ''; } this.shown = ''; return; }
    const sig = JSON.stringify([a.id, a.status, a.tool, a.target, a.says, a.asked, a.question, a.session, this.data.paused, a.report, a.shots]);
    if (sig === this.shown) return;
    const same = this.shown && JSON.parse(this.shown)[0] === a.id, old = same ? panel.querySelector('textarea') : null, typed = old?.value || '', had = old && old === document.activeElement;
    this.shown = sig;
    const worker = a.kind === 'worker', owner = this.data.agents.find(x => x.session === a.session && x.kind === 'session'), asking = (worker ? owner?.question : a.question) || '';
    const area = h('textarea', {class: 'field', rows: '3', 'aria-label': 'Message', placeholder: worker ? 'Tell the Lead what to change about this task…' : a.kind === 'lead' && !a.session ? 'What should we build?' : 'Say something…'}); area.value = typed;
    const tell = text => act('send', {session: a.session, text});
    const say = safe(async () => {
      const text = area.value.trim(); if (!text) return;
      if (!a.session) { if (!await newSession()) return; await act('send', {session: S.session, text}); }
      else await tell(worker ? `About task "${a.name}": ${text}` : text);
      area.value = ''; toast(worker ? 'Sent to the Lead' : 'Sent'); await this.refresh();
    });
    area.onkeydown = e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); if (!send.disabled) say(); } };
    const blocked = asking && a.status !== 'waiting', send = btn(blocked ? 'Answer its question first' : 'Send', say, {class: 'primary', disabled: !!blocked || (worker && !a.session)});
    const answer = text => safe(async () => { await tell(text); toast('Answered'); await this.refresh(); });
    const live = ['working', 'queued'].includes(a.status);
    panel.replaceChildren(...[
      h('div', {class: 'fhead'}, this.portrait(a), h('div', {}, h('h2', {}, a.name), h('small', {}, `${a.role}${a.about ? ' · now with ' + a.about : ''}`)), ibtn('close', 'Close', () => this.pick(a.id))),
      h('span', {class: 'fstate ' + a.status}, SAYS[a.status]),
      a.status === 'working' ? h('p', {class: 'fnow'}, a.tool ? [h('b', {}, a.tool), ' ', a.target, h('small', {}, a.station ? ` at the ${PLACE[a.station].toLowerCase()}` : '')] : 'Thinking at its desk.') : null,
      a.status === 'waiting' && a.question ? h('div', {class: 'fask'}, h('p', {}, a.question), h('div', {class: 'row'}, btn('Yes', answer('y'), {class: 'primary'}), btn('No', answer('n')))) : null,
      a.report ? [h('h3', {}, 'Its report'), h('p', {class: 'fsays'}, a.report)] : null,
      a.shots?.length ? [h('h3', {}, 'Screenshots it took'), ...a.shots.map(name => {
        const img = h('img', {class: 'fshot', alt: name, title: 'Click to enlarge', onclick: () => img.classList.toggle('big')});
        safe(async () => { img.src = (await get('/api/shot', {repo: this.repo, branch: a.branch, name})).src; })();
        return img;
      })] : null,
      a.says ? [h('h3', {}, worker ? 'Why' : 'Latest words'), h('p', {class: 'fsays'}, a.says)] : null, a.asked ? [h('h3', {}, worker ? 'Its brief' : 'You asked'), h('p', {class: 'fsays dim'}, a.asked)] : null,
      area, h('div', {class: 'row'}, send),
      h('div', {class: 'row facts'},
        a.session ? btn([icon('chat'), 'Open session'], () => go('session', a.session)) : null,
        a.branch && !(worker && live) ? btn([icon('diff'), 'See work'], () => openDiff(a.branch)) : null,
        !worker && a.kind !== 'lead' && ['working', 'waiting'].includes(a.status) ? btn([icon('stop'), 'Stop'], safe(async () => { await act('stop', {session: a.session}); toast('Stopping'); await this.refresh(); }), {class: 'danger'}) : null,
        worker && live ? btn([icon('trash'), 'Fire'], safe(async () => { if (!await form(`Fire “${a.name}”? It stops now; its files are kept.`, [], 'Fire')) return; await act('fire', {repo: this.repo, branch: a.branch}); toast('Worker stopped'); await this.refresh(); }), {class: 'danger'}) : null)].flat().filter(Boolean));
    panel.hidden = false; if (had) area.focus();
  },
  async refresh() { const body = this.body, data = await get('/api/floor', {repo: this.repo}); if (body === this.body && body.isConnected) this.take(data); },

  // ---- camera ----
  fit(now) {
    if (!this.build || !this.canvas.clientWidth) return;
    const at = this.room && this.build.rooms.find(r => r.key === this.room); if (this.room && !at) { this.room = ''; this.mark(); }
    const b = at ? this.around(at) : this.build.box, w = this.canvas.clientWidth, t = this.canvas.clientHeight, z = Math.min(at ? 2 : 1.7, Math.max(.32, Math.min(w / (b.w + 10), (t - 40) / (b.h - 90))));
    this.view = {x: b.x + b.w / 2, y: b.y + b.h / 2 - 50, z}; this.moved = false; if (now || !this.cam || this.still.matches) this.cam = {...this.view}; this.wake();
  },
  zoom(by, x = this.canvas.clientWidth / 2, y = this.canvas.clientHeight / 2) {
    if (!this.view) return; const v = this.view, z = Math.min(3, Math.max(.3, v.z * by)), dx = x - this.canvas.clientWidth / 2, dy = y - this.canvas.clientHeight / 2;
    v.x += dx / v.z - dx / z; v.y += dy / v.z - dy / z; v.z = z; this.wander(); this.settle();
  },
  around(r) { const [x0] = iso(r.u, r.v + FD), [x1] = iso(r.u + r.W, r.v), [, y0] = iso(r.u, r.v, 2.6), [, y1] = iso(r.u + r.W, r.v + FD); return {x: x0 - 20, y: y0 - 20, w: x1 - x0 + 40, h: y1 - y0 + 150}; },
  wander() { this.moved = true; this.follow = ''; if (this.room !== null) { this.room = null; this.mark(); } },  // moved by hand: no longer at a room
  enter(key) { this.follow = ''; this.room = key; this.mark(); this.fit(); },
  mark() { for (const b of this.tabs.children) { const on = b.dataset.room === this.room; b.classList.toggle('on', on); b.setAttribute('aria-pressed', String(on)); } },
  settle() {
    const v = this.view, b = this.build.box; v.x = Math.min(b.x + b.w, Math.max(b.x, v.x)); v.y = Math.min(b.y + b.h, Math.max(b.y, v.y));
    if (this.still.matches) this.cam = {...v}; this.wake();
  },
  controls(canvas) {
    const at = e => { const r = canvas.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; }, fingers = new Map(); let gap = 0, far = 0;
    canvas.onwheel = e => { e.preventDefault(); this.zoom(Math.exp(-Math.max(-60, Math.min(60, e.deltaY * (e.deltaMode ? 16 : 1))) * .004), ...at(e)); };
    canvas.onpointerdown = e => { canvas.setPointerCapture(e.pointerId); fingers.set(e.pointerId, at(e)); gap = 0; far = 0; };
    canvas.onpointermove = e => {
      const p = at(e), was = fingers.get(e.pointerId);
      if (!was) { const id = this.under(...p); if (id !== this.hover) { this.hover = id; canvas.style.cursor = id ? 'pointer' : ''; this.wake(); } return; }
      fingers.set(e.pointerId, p); if (!this.view) return;
      if (fingers.size === 2) { const [a, b] = [...fingers.values()], d = Math.hypot(a[0] - b[0], a[1] - b[1]); if (gap) this.zoom(d / gap, (a[0] + b[0]) / 2, (a[1] + b[1]) / 2); gap = d; far = 99; return; }
      far += Math.hypot(p[0] - was[0], p[1] - was[1]); if (far < 5) return;
      this.view.x -= (p[0] - was[0]) / this.view.z; this.view.y -= (p[1] - was[1]) / this.view.z; this.wander(); this.settle(); this.cam.x = this.view.x; this.cam.y = this.view.y;
    };
    canvas.onpointerup = e => { if (fingers.delete(e.pointerId) && far < 5) { const id = this.under(...at(e)); if (id) this.pick(id); else if (this.open) this.pick(this.open); } };
    canvas.onpointercancel = e => fingers.delete(e.pointerId); canvas.onpointerleave = () => { if (this.hover) { this.hover = ''; this.wake(); } }; canvas.ondblclick = () => this.enter('');
    canvas.onkeydown = e => {
      const move = {ArrowLeft: [-60, 0], ArrowRight: [60, 0], ArrowUp: [0, -60], ArrowDown: [0, 60]}[e.key]; if (e.ctrlKey || e.metaKey || !this.view) return;
      if (move) { e.preventDefault(); this.view.x += move[0] / this.view.z; this.view.y += move[1] / this.view.z; this.wander(); this.settle(); }
      if (e.key === '+' || e.key === '=') this.zoom(1.25); if (e.key === '-') this.zoom(.8); if (e.key === '0') this.enter(''); if (e.key === 'Escape' && this.open) this.pick(this.open);
    };
  },
  under(x, y) {
    if (!this.cam) return ''; const c = this.cam, X = (x - this.canvas.clientWidth / 2) / c.z + c.x, Y = (y - this.canvas.clientHeight / 2) / c.z + c.y;
    return [...this.people.values()].filter(p => { const [px, py] = iso(p.u, p.v); return !p.gone && Math.abs(X - px) < p.size * .48 && Y < py + 10 && Y > py - p.size * 1.1; }).sort((a, b) => b.u + b.v - a.u - a.v)[0]?.id || '';
  },

  // ---- one yak's mind: where to be and how to stand there ----
  think(p, now) {
    const B = this.build, a = p.a, desk = B.desks[a.id]; if (!desk) return;
    const paused = this.data.paused && a.kind === 'worker';
    let goal = 'desk';
    if (a.status === 'waiting' && a.kind !== 'lead') goal = 'mail'; else if (a.status === 'working' && a.station && !paused) goal = a.station;
    else if (a.status === 'idle' && a.kind !== 'lead' && !this.still.matches) {  // a stroll to the lounge now and then
      p.stroll ??= now + 30000 + hash(p.id) % 60000; if (now > p.stroll) { p.stroll = now + 90000 + hash(p.id + now) % 90000; p.out = now + 16000; } if (now < p.out) goal = 'coffee';
    }
    if (goal === p.goal || (p.goal && p.goal !== 'desk' && goal !== 'mail' && a.status === 'working' && now - p.since2 < 2600)) return;  // no darting about
    const mates = [...this.people.values()].filter(o => o !== p && !o.gone && o.goal === goal && (goal === 'mail' || goal === 'coffee' || o.a.room === a.room)).length;
    let to;
    if (goal === 'desk') to = [desk.u, desk.v]; else if (goal === 'mail') to = [Math.min(B.L - 1, B.spots.mail[0] + mates * 1.9), B.spots.mail[1]];
    else { const s = goal === 'coffee' ? B.spots[':lounge'][['coffee', 'rest', 'chat'][mates % 3]] : B.spots[a.room][goal]; to = [s[0] + (goal === 'coffee' || goal === 'board' ? 0 : mates % 3 * 1.35), s[1] + (goal === 'board' ? mates % 3 * 1.3 : mates % 2 * .35)]; p.look = s[2]; }
    p.goal = goal; p.since2 = now; p.path = this.still.matches ? [] : route(B, [p.u, p.v], to) || [to]; if (this.still.matches) { p.u = to[0]; p.v = to[1]; }
  },
  pose(p, now) {
    const y = p.yak, a = p.a, stand = face => { y.face = face; }, sit = () => { if (y.face !== null) { y.yaw = ((y.yaw + 180) % 360 + 360) % 360 - 180; y.dir = y.yaw < 0 ? -1 : 1; y.face = null; } };
    if (p.path.length) { y.set('walk'); return; }
    if (p.goal === 'mail') { stand(0); y.set('ask'); return; }
    if (p.goal === 'coffee') { stand(p.look); y.set('idle'); y.since %= 14; return; }
    if (p.goal !== 'desk') { stand(p.look); y.set('think'); return; }
    sit();
    const fresh = now - p.since;
    if (a.status === 'working') y.set(this.data.paused && a.kind === 'worker' ? 'sleep' : 'work');
    else if (a.status === 'done' && fresh < 6000) y.set('happy'); else if (a.status === 'error') y.set('snag');
    else if (a.status === 'queued') y.set('listen'); else if (a.status === 'waiting') y.set('ask'); else y.set(a.kind !== 'lead' && this.data.now - a.updated > 1200 ? 'sleep' : 'idle');
  },
  move(p, dt, now) {
    p.alpha = ease(p.alpha, p.gone ? 0 : 1, dt, p.gone ? 2.5 : 5); if (p.gone) { if (p.alpha < .03) this.people.delete(p.id); }
    else { this.think(p, now); this.pose(p, now); }
    const y = p.yak;
    if (p.path.length && !p.gone) {
      const [tu, tv] = p.path[0], du = tu - p.u, dv = tv - p.v, d = Math.hypot(du, dv);
      const want = Math.atan2(du - dv, du + dv) * 180 / Math.PI; if (d > .02) y.face = want;
      const off = Math.abs(((want - y.yaw) % 360 + 540) % 360 - 180), left = p.path.reduce((n, q, i) => n + Math.hypot(q[0] - (i ? p.path[i - 1][0] : p.u), q[1] - (i ? p.path[i - 1][1] : p.v)), 0);
      const pace = y.shape || y.fold ? 0 : WALK * Math.min(1, .25 + left * .7) * Math.max(.25, 1 - off / 120); p.pace = ease(p.pace || 0, pace, dt, 7);
      const go = Math.min(d, p.pace * dt); if (d > 0) { p.u += du / d * go; p.v += dv / d * go; } if (d - go < .04) p.path.shift();
    } else p.pace = 0;
    y.step(Math.min(.09, dt * (p.path.length ? 1.5 : 1)));
  },
  burst(p) { if (this.still.matches) return; for (let i = 0; i < 14; i++) { const a = i / 14 * 6.283; this.spark.push({u: p.u, v: p.v, x: Math.cos(a) * (24 + i % 3 * 9), y: Math.sin(a) * 14, t: 0, hue: [GLOW.done, '#ffd77a', '#ffb38a'][i % 3]}); } },

  // ---- frames ----
  wake() { if (!this.running && this.canvas?.isConnected) { this.running = true; this.last = performance.now(); requestAnimationFrame(t => this.frame(t)); } },
  frame(now) {
    const e = this.canvas, dt = Math.min(.05, Math.max(0, (now - this.last) / 1000)); this.last = now;
    if (!e.isConnected || !this.build || !this.data) { this.running = false; return; }
    if (this.still.matches) { this.quiet(now); this.running = false; return; }
    if (!document.hidden) { for (const p of this.people.values()) this.move(p, dt, now); this.look(dt); this.paint(now, dt); }
    requestAnimationFrame(t => this.frame(t));
  },
  quiet(now) {  // reduced motion: everyone is simply where they should be
    for (const p of [...this.people.values()]) {
      if (p.gone) { this.people.delete(p.id); continue; }
      this.think(p, now); p.path = []; p.alpha = 1; this.pose(p, now); const y = p.yak, sig = y.state + y.face; if (p.sat !== sig) { p.sat = sig; y.since = 0; for (let i = 0; i < 20; i++) y.step(.09); }
    }
    if (this.follow) this.look(9); this.cam = {...this.view}; this.mail = []; this.spark = []; this.paint(now, 9);
  },
  look(dt) {
    const p = this.follow && this.people.get(this.follow);
    if (p && this.view) { const [x, y] = iso(p.u, p.v, .8), z = Math.max(this.view.z, 1.15), side = this.body.classList.contains('has-panel') && this.canvas.clientWidth > 760 ? 160 / z : 0; this.view = {x: x + side, y, z}; this.moved = true; if (this.room !== null) { this.room = null; this.mark(); } }
    if (this.view && this.cam) for (const k of ['x', 'y', 'z']) this.cam[k] = ease(this.cam[k], this.view[k], dt, 7);
  },
  spot(id) { if (id === 'owner') { const [x, y] = iso(4.5, FD + 1, 1.2); return [x, y]; } const p = this.people.get(id) || this.people.get('lead'); if (!p) return null; const [x, y] = iso(p.u, p.v); return [x, y - p.size * .8]; },
  paint(now, dt) {
    const e = this.canvas, dense = Math.min(2, devicePixelRatio || 1), w = e.clientWidth, t = e.clientHeight, c = e.getContext('2d'), {x, y, z} = this.cam, B = this.build, s = now / 1000; this.tick = (this.tick || 0) + 1; this.dt = dt;
    if (e.width !== Math.round(w * dense) || e.height !== Math.round(t * dense)) { e.width = Math.round(w * dense); e.height = Math.round(t * dense); }
    c.setTransform(1, 0, 0, 1, 0, 0); c.clearRect(0, 0, e.width, e.height); const k = z * dense; c.setTransform(k, 0, 0, k, w * dense / 2 - x * k, t * dense / 2 - y * k); c.imageSmoothingQuality = 'high';
    c.drawImage(this.base.e, B.box.x, B.box.y, B.box.w, B.box.h);
    const people = [...this.people.values()], live = {}; for (const p of people) if (['working', 'waiting'].includes(p.a.status) && !p.gone) live[p.a.kind === 'lead' ? ':lead' : p.a.room] = 1;
    c.globalCompositeOperation = 'screen';
    for (const r of B.rooms) {  // lamps come up where work is going on
      r.light = ease(r.light, live[r.key] ? 1 : r.key[0] === ':' ? .55 : .12, dt, 1.6);
      const [gx, gy] = iso(r.u + r.W / 2, r.v + FD / 2), R = r.W * 34; c.globalAlpha = .34 * r.light; c.drawImage(light(), gx - R, gy - R * .55, 2 * R, R * 1.1);
    }
    c.globalAlpha = 1; c.globalCompositeOperation = 'source-over';
    for (const r of B.rooms) {  // and go down where nothing is
      r.quiet = ease(r.quiet ?? 0, live[r.key] || r.key[0] === ':' ? 0 : 1, dt, 1.6); if (r.quiet < .02) continue;
      c.globalAlpha = r.quiet; face(c, [iso(r.u, r.v), iso(r.u + r.W, r.v), iso(r.u + r.W, r.v + FD), iso(r.u, r.v + FD)], 'rgba(30,14,46,.55)');
    }
    c.globalAlpha = 1;
    for (const d of Object.values(B.desks)) this.cushion(c, d);
    for (const p of people) this.halo(c, p, s);
    const items = [...B.things.map(o => [o.key, () => this.thing(c, o, s)]), ...B.walls.map(o => [o.key, () => this.wall(c, o)]), ...people.map(p => [p.u + p.v, () => this.stamp(c, p, k)])];
    for (const p of people) { const d = B.desks[p.id]; if (d && !p.gone) items.push([d.screen[0] - .3 + d.screen[1] - .27 + (d.big ? 2 : 1.25), () => this.screen(c, p, d, s)]); }
    items.sort((a, b) => a[0] - b[0]); for (const it of items) it[1]();
    for (const m of this.mail) this.letter(c, m, dt); this.mail = this.mail.filter(m => m.at < 1);
    for (const f of this.spark) { f.t += dt * 1.1; const [fx, fy] = iso(f.u, f.v, 1), q = 1 - (1 - f.t) ** 3; c.globalAlpha = Math.max(0, 1 - f.t); c.fillStyle = f.hue; c.beginPath(); c.arc(fx + f.x * q, fy + f.y * q - 22 * q + 26 * f.t * f.t, 2.4, 0, 7); c.fill(); } c.globalAlpha = 1; this.spark = this.spark.filter(f => f.t < 1);
    c.setTransform(dense, 0, 0, dense, 0, 0); const place = ([px, py]) => [(px - x) * z + w / 2, (py - y) * z + t / 2];
    this.labels(c, people, place, z, s);
  },
  stamp(c, p, k) {  // a yak is redrawn every other frame and moved on every one; whole, so a fading one has no seams
    const [x, y] = iso(p.u, p.v), {cam, canvas} = this, R = p.size * .75, up = p.size * 1.4, low = p.size * .2;
    if (Math.abs(x - cam.x) > canvas.clientWidth / 2 / cam.z + R || Math.abs(y - cam.y) > canvas.clientHeight / 2 / cam.z + up) return;
    const fit = Math.pow(2, Math.ceil(Math.log2(k) * 3) / 3), e = p.pic ||= document.createElement('canvas'), w = Math.ceil(2 * R * fit), t = Math.ceil((up + low) * fit);
    if (e.width !== w || e.height !== t || this.still.matches || (this.tick + p.order) % 2) {
      if (e.width !== w || e.height !== t) { e.width = w; e.height = t; }
      const g = e.getContext('2d'); g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, w, t); g.setTransform(fit, 0, 0, fit, 0, 0); Herd.draw(g, p.yak, p.coat, R, up, p.size, fit);
    }
    c.globalAlpha = p.alpha; c.drawImage(e, x - R, y - up - (1 - p.alpha) * 14, w / fit, t / fit); c.globalAlpha = 1;
  },
  thing(c, o, s) {
    if (o.kind === 'sign') { this.sign(c, o); return; }
    const {size: [l, t, r, b]} = FURNITURE[o.kind], [x, y] = iso(o.u, o.v), quiet = o.home?.quiet || 0; c.drawImage(picture(o.kind), x - l, y - t, l + r, t + b);
    if (quiet > .02) { c.globalAlpha = quiet; c.drawImage(picture(o.kind, true), x - l, y - t, l + r, t + b); c.globalAlpha = 1; }
    if (o.kind === 'web') this.portal(c, o, s); if (o.kind === 'board') this.notes(c, o); if (o.kind === 'terminal') this.lines(c, o, s);
    if (o.kind === 'lamp') { const [gx, gy] = iso(o.u, o.v, 2.15), R = 66; c.save(); c.globalCompositeOperation = 'screen'; c.globalAlpha = .55 * (1 - .8 * quiet); c.drawImage(light(), gx - R, gy - R, 2 * R, 2 * R); c.restore(); }
  },
  wall(c, {u, v, du, dv, high}) {  // each kind of glass is painted once
    const id = `${du}/${dv}/${high}`, [x, y] = iso(u, v), l = 40, t = high * TZ + 4;
    if (!kept.has(id)) {
      const e = document.createElement('canvas'), g = e.getContext('2d'); e.width = 80 * SHARP; e.height = (t + 24) * SHARP; g.scale(SHARP, SHARP); g.translate(l, t);
      const a = iso(0, 0, high), b = iso(du, 0, high), d = iso(du, dv, high), f = iso(0, dv, high), low = p => [p[0], p[1] + high * TZ];
      const glass = (p, q, n) => face(g, [p, q, low(q), low(p)], fade(g, p, low(p), `rgba(255,214,206,${.2 * n})`, `rgba(120,64,110,${.42 * n})`));
      if (du > dv) glass(f, d, 1); else glass(d, b, .8); face(g, [a, b, d, f], 'rgba(255,232,216,.6)'); kept.set(id, e);
    }
    c.drawImage(kept.get(id), x - l, y - t, 80, t + 24);
  },
  sign(c, {room}) {
    const [u, v] = room.door, n = room.name.length > 13 ? room.name.slice(0, 12) + '…' : room.name, w = Math.max(1.9, n.length * .2 + .5), a = u - w / 2, high = 1.75, wood = '#8a5a55';
    box(c, u - .95, v - .06, 0, .12, .12, high, wood); box(c, u + .83, v - .06, 0, .12, .12, high, wood); box(c, a, v - .09, high, w, .18, .5, '#4a2f50', .3);
    const [x, y] = iso(a, v + .09, high + .5); c.save(); c.transform(1, .5, 0, 1, x, y); c.fillStyle = room.hue; c.fillRect(5, 5, 2.5, 7); c.font = '600 9.500px "Yak SF Mono","SF Mono",monospace'; c.fillStyle = '#fff1e2'; c.textBaseline = 'middle'; c.fillText(n, 11, 9.2, w * TX - 14); c.restore();
  },
  cushion(c, d) {
    const r = d.big ? 1 : .68; blob(c, d.u + .05, d.v + .08, r * .95, .3); disc(c, d.u, d.v, -.04, r * .86, tone(d.room.hue, -.45)); const [x, y] = iso(d.u, d.v, .05); disc(c, d.u, d.v, .05, r * .86, fade(c, [x - 40, y - 20], [x + 40, y + 20], tone(d.room.hue, .12), tone(d.room.hue, -.28)));
  },
  halo(c, p, s) {
    if (p.gone) return; const hot = p.goal === 'mail', on = p.id === this.hover || p.id === this.open; if (!hot && !on && p.a.status !== 'working') return;
    const [x, y] = iso(p.u, p.v), hue = GLOW[p.a.status], n = this.still.matches ? .5 : (s * (hot ? .8 : .4) + hash(p.id) % 10 / 10) % 1, r = p.size * .52;
    c.lineWidth = 1.6; c.strokeStyle = hue; c.globalAlpha = p.alpha * (on ? .95 : .55); c.beginPath(); c.ellipse(x, y - 2, r, r * .5, 0, 0, 7); c.stroke(); if (hot || on) { c.globalAlpha = p.alpha * (1 - n) * .7; c.beginPath(); c.ellipse(x, y - 2, r * (1 + n * .6), r * .5 * (1 + n * .6), 0, 0, 7); c.stroke(); } c.globalAlpha = 1;
  },
  screen(c, p, d, s) {  // the light of a screen in use, on the face of its monitor
    const [u, v, w, z, t] = d.screen, on = p.a.status === 'working' && !p.path.length, m = .07, q = [iso(u + m, v, z + t - m), iso(u + w - m, v, z + t - m), iso(u + w - m, v, z + m), iso(u + m, v, z + m)];
    c.save(); c.beginPath(); q.forEach(([x, y], i) => i ? c.lineTo(x, y) : c.moveTo(x, y)); c.closePath(); c.clip(); c.fillStyle = on ? '#152238' : '#1d1526'; const [x0, y0] = q[0]; c.save(); c.transform(1, .5, 0, 1, x0, y0); c.fillRect(-2, -2, w * TX + 4, t * TZ + 4);
    if (on) { for (let i = 0; i < 6; i++) { const n = hash(p.id + (i + Math.floor(s * 1.4))); c.fillStyle = [p.coat || '#ffd77a', '#8fd3ff', '#cbb0ff'][n % 3]; c.globalAlpha = .85; c.fillRect(3 + n % 3 * 3, 2 + i * 3.6, 6 + n % 13, 1.500); } }
    else { c.globalAlpha = .5; c.fillStyle = GLOW[p.a.status]; c.beginPath(); c.arc(w * TX / 2 - 2, t * TZ / 2 - 2, 1.8, 0, 7); c.fill(); } c.restore(); c.restore();
  },
  lines(c, o, s) {
    const [x, y] = iso(o.u + .16, o.v + .32, 1.66), busy = [...this.people.values()].some(p => p.goal === 'terminal' && !p.path.length && this.build.spots[p.a.kind === 'lead' ? ':lead' : p.a.room].terminal[0] - o.u < 2 && Math.abs(p.u - o.u) < 4 && Math.abs(p.v - o.v) < 4);
    c.save(); c.transform(1, .5, 0, 1, x, y); c.beginPath(); c.rect(0, 0, 38, 34); c.clip(); const roll = busy && !this.still.matches ? s * 9 : 0, n0 = Math.floor(roll / 5);
    for (let i = 0; i < 8; i++) { const n = hash(`${i + n0}`); c.fillStyle = busy ? '#6ff0b8' : 'rgba(111,240,184,.32)'; c.fillRect(4, 4 + i * 5 - roll % 5, 5 + n % 22, 1.700); } if (Math.floor(s * 1.6) % 2) { c.fillStyle = '#ffd77a'; c.fillRect(4, 29, 4, 2.4); } c.restore();
  },
  portal(c, o, s) {
    const [x, y] = iso(o.u + .7, o.v + .36, 1.14), t = this.still.matches ? 1 : s, use = [...this.people.values()].some(p => p.goal === 'web' && !p.path.length && Math.abs(p.u - o.u) < 4 && Math.abs(p.v - o.v) < 4);
    c.save(); c.transform(1, .5, 0, 1, x, y); const g = c.createRadialGradient(-5, -7, 1, 0, 0, 25); g.addColorStop(0, use ? '#e6fbff' : '#c8e6ff'); g.addColorStop(.45, use ? '#6fc4ff' : '#7f8fdc'); g.addColorStop(1, '#6a3fa8'); c.fillStyle = g; c.beginPath(); c.ellipse(0, 0, 19, 27, 0, 0, 7); c.fill(); c.clip();
    c.lineWidth = 1.2; for (let i = 0; i < 3; i++) { const q = (t * (use ? .5 : .16) + i / 3) % 1; c.strokeStyle = `rgba(255,255,255,${.55 * (1 - q)})`; c.beginPath(); c.ellipse(0, 0, 19 * q, 27 * q, 0, 0, 7); c.stroke(); } c.restore();
    c.save(); c.transform(1, .5, 0, 1, x, y); c.lineWidth = 3.6; c.strokeStyle = '#f0c8a0'; c.beginPath(); c.ellipse(0, 0, 20, 28, 0, 0, 7); c.stroke(); c.lineWidth = 1; c.strokeStyle = 'rgba(255,255,255,.7)'; c.beginPath(); c.ellipse(-1, -1, 20, 28, 0, 2.6, 4.8); c.stroke(); c.restore();
  },
  notes(c, o) {  // one paper per task on this room's board: to do, doing, done
    const mine = this.data.agents.filter(a => a.kind === 'worker' && (o.room.key === ':lead' || a.room === o.room.key)), cols = [['queued', 'error'], ['working'], ['done']];
    const at = (n, z) => iso(o.u + .125, o.v + 2.3 - n, z); c.strokeStyle = 'rgba(120,70,90,.35)'; c.lineWidth = .8; for (const n of [.75, 1.5]) { c.beginPath(); c.moveTo(...at(n, 1.85)); c.lineTo(...at(n, .6)); c.stroke(); }
    cols.forEach((states, i) => { c.globalAlpha = 1; face(c, [at(i * .75 + .12, 1.84), at(i * .75 + .6, 1.84), at(i * .75 + .6, 1.79), at(i * .75 + .12, 1.79)], [GLOW.queued, GLOW.working, GLOW.done][i]); mine.filter(a => states.includes(a.status)).slice(0, 6).forEach((a, j) => { const n = i * .75 + .1 + j % 2 * .3, z = 1.7 - Math.floor(j / 2) * .36; face(c, [at(n, z), at(n + .25, z), at(n + .25, z - .28), at(n, z - .28)], coatOf(a, this.data.agents), 'rgba(90,40,60,.3)'); }); });
  },
  letter(c, m, dt) {
    m.at += dt * .62; if (m.at < 0) return; const a = this.spot(m.from), b = this.spot(m.to); if (!a || !b) { m.at = 2; return; }
    const t = Math.min(1, m.at), q = t < .5 ? 4 * t ** 3 : 1 - (2 - 2 * t) ** 3 / 2, rise = 60 + Math.hypot(b[0] - a[0], b[1] - a[1]) * .22, pos = n => [a[0] + (b[0] - a[0]) * n, a[1] + (b[1] - a[1]) * n - Math.sin(Math.PI * n) * rise];
    c.save(); c.lineCap = 'round'; for (let i = 0; i < 14; i++) { const n = Math.max(0, q - i * .016), o = Math.max(0, q - (i + 1) * .016); c.strokeStyle = `rgba(255,206,140,${.5 * (1 - i / 14)})`; c.lineWidth = 3.4 * (1 - i / 14); c.beginPath(); c.moveTo(...pos(n)); c.lineTo(...pos(o)); c.stroke(); }
    const [x, y] = pos(q), size = Math.min(1, t * 8, (1 - t) * 8 + .01), next = pos(Math.min(1, q + .02)); c.translate(x, y); c.rotate(Math.max(-.4, Math.min(.4, (next[1] - y) * .03))); c.scale(size, size); c.shadowColor = 'rgba(255,180,100,.8)'; c.shadowBlur = 14; c.fillStyle = '#fff6ea'; c.beginPath(); c.roundRect(-11, -7.500, 22, 15, 2.5); c.fill(); c.shadowBlur = 0; c.strokeStyle = '#c98a72'; c.lineWidth = 1.1; c.beginPath(); c.moveTo(-10, -6.500); c.lineTo(0, 1.500); c.lineTo(10, -6.500); c.stroke(); c.fillStyle = '#ff7a5c'; c.beginPath(); c.arc(0, 1.500, 2.2, 0, 7); c.fill(); c.restore();
  },
  // Names go under a yak and what it does goes above it. Everything is placed before anything is drawn,
  // the one you point at first, so no label ever settles on top of another.
  labels(c, people, place, z, s) {
    const font = '"Yak SF Mono","SF Mono",ui-monospace,Consolas,monospace', cut = (t, n) => t.length > n ? t.slice(0, n - 1) + '…' : t, names = [], says = [];
    const mine = p => p.id === this.hover || p.id === this.open, near = people.filter(p => !p.gone && p.alpha > .4).sort((a, b) => mine(b) - mine(a) || b.u + b.v - a.u - a.v || a.order - b.order);
    for (const p of near) {
      const a = p.a, on = mine(p), [x, y] = place(iso(p.u, p.v)), asks = a.status === 'waiting' && a.kind !== 'lead';
      if (z > .5 || on || a.kind === 'lead') {
        const text = cut(a.name, on ? 34 : 14) + (on ? ` · ${SAYS[a.status]}` : ''), type = `${on ? 600 : 500} ${on ? 11.5 : 10}px ${font}`; c.font = type;
        names.push({p, on, text, type, x, y, w: c.measureText(text).width + 26, h: on ? 22 : 18, want: y + 9 * z, way: 1, slot: 'under'});
      }
      const text = asks ? 'needs you' : a.status === 'working' && (a.tool || on) ? on ? cut(this.doing(a), 40) : z < .95 ? a.tool : cut(this.doing(a), 22) : a.status === 'error' && on ? 'hit a snag' : '';
      if (text && (z > .42 || asks)) { const type = `600 10.500px ${font}`; c.font = type; says.push({p, on, asks, text, type, x, y, w: c.measureText(text).width + 22, h: 22, want: y - p.size * (p.yak.shape ? .95 : 1.22) * z - 24, way: -1, slot: 'over'}); }
    }
    names.reverse().sort((a, b) => b.on - a.on);  // names give way downwards, so the back row goes first; bubbles upwards, front row first
    const all = this.drawn = [...names, ...says], taken = [], gap = 5;
    for (const l of all) {
      let y = l.want, hit; const h = l.h + (l.slot === 'over' ? 5 : 0);  // 5 for the little dot below a bubble
      for (let i = 0; i < 40 && (hit = taken.find(b => l.x - l.w / 2 < b.x + b.w + gap && b.x < l.x + l.w / 2 + gap && y < b.y + b.h + gap && b.y < y + h + gap)); i++) y = l.way < 0 ? hit.y - h - gap : hit.y + hit.h + gap;
      taken.push({x: l.x - l.w / 2, y, w: l.w, h}); const at = l.p.at ||= {}, off = y - l.y;
      at[l.slot] = at[l.slot] === undefined || this.still.matches ? off : ease(at[l.slot], off, this.dt, 16); l.top = l.y + at[l.slot];
    }
    c.save(); c.textBaseline = 'middle'; c.textAlign = 'left';
    for (const l of all.sort((a, b) => a.on - b.on)) this.label(c, l, s);
    c.restore();
  },
  label(c, {p, on, asks, text, type, x, w, h, top, slot}, s) {
    const a = p.a, left = x - w / 2, over = slot === 'over', y = top + (over && !this.still.matches ? Math.sin(s * 1.8 + hash(p.id)) * 1.5 : 0), calm = !on && !over && ['idle', 'done'].includes(a.status);
    c.globalAlpha = p.alpha * (calm ? .62 : 1); c.font = type; c.shadowColor = asks ? 'rgba(255,170,70,.6)' : 'rgba(14,4,24,.4)'; c.shadowBlur = asks ? 16 : 10; c.shadowOffsetY = asks ? 0 : 3;
    c.fillStyle = asks ? '#ffbf5c' : `rgba(38,22,48,${on ? .95 : .82})`; c.beginPath(); c.roundRect(left, y, w, h, h / 2); c.fill(); c.shadowColor = 'transparent'; c.shadowOffsetY = 0;
    if (over) { c.beginPath(); c.arc(x + 3, y + h + 3.5, 2.2, 0, 7); c.fill(); }
    if (!asks) { c.strokeStyle = on ? GLOW[a.status] : 'rgba(255,240,225,.22)'; c.lineWidth = 1; c.beginPath(); c.roundRect(left, y, w, h, h / 2); c.stroke(); }
    if (!over) { c.fillStyle = GLOW[a.status]; c.beginPath(); c.arc(left + 10, y + h / 2, 2.8, 0, 7); c.fill(); }
    c.fillStyle = asks ? '#40210c' : '#fff4ea'; c.fillText(text, left + (over ? 11 : 17), y + h / 2 + .5);
  },
};
const floorView = body => Floor.show(body);
