// The yak: painted layers moved by springs, so hair and tail trail behind the body.
// gm/pet.py holds the same rig for the desktop overlay; tests/test_yak.py checks that they agree.
class Yak {
  constructor(art, seed = 7) {
    this.art = art; this.t = 0; this.walk = 0; this.state = 'idle'; this.since = 0; this.seed = seed; this.dir = 1;
    this.blink = 2; this.glance = 3; this.flick = 2.5; this.breeze = 4; this.gx = 0; this.habit = ''; this.began = 0; this.next = 5; this.s = {};
    for (const k in art.springs) this.s[k] = {x: k === 'open' ? 1 : 0, v: 0};
  }
  rand() { this.seed = (this.seed * 16807) % 2147483647; return this.seed / 2147483647; }
  set(state) { if (state !== this.state) { this.state = state; this.since = 0; this.s.squash.v -= .55; } }
  step(dt) { const n = Math.min(12, Math.max(1, Math.round(dt * 120))); for (let i = 0; i < n; i++) this.tick(1 / 120); }
  tick(dt) {
    const t = this.t += dt, q = this.since += dt, s = this.s, wave = Yak.wave, clamp = Yak.clamp;
    const go = {y: 0, squash: .011 * wave(t, .27), lean: .5 * wave(t, .11), headRot: 2.1 * wave(t, .13) + .8 * wave(t, .31, 1), headX: 3 * wave(t, .09), headY: 7 * wave(t, .27, -.9),
      tail: 8 * wave(t, .36) + 3 * wave(t, .83), look: this.gx, lookY: 0, open: 1, happy: 0, shut: 0, mouth: 0, gait: 0, gust: 0, wink: 0};
    if (t > this.glance) { this.gx = this.rand() < .45 ? 0 : (this.rand() - .5) * 28; this.glance = t + 1.6 + this.rand() * 3; }
    if (t > this.flick) { s.tail.v += (this.rand() < .5 ? -1 : 1) * 150; this.flick = t + 1.8 + this.rand() * 3; }
    if (t > this.breeze) { s.gust.v += 9; this.breeze = t + 5 + this.rand() * 5; }  // a gust runs through the fur
    if (this.state === 'idle') this.fidget(go, t - this.began);
    const look = {
      walk: () => {
        this.walk += dt * 1.55; const p = this.walk * Yak.TAU;
        Object.assign(go, {gait: 1, y: -13 * Math.abs(Math.sin(p)), lean: 1.1 * Math.sin(p) + 1, squash: .022 * Math.cos(2 * p), headRot: 2.6 * Math.sin(p - .6), headY: 10 * Math.cos(2 * p - .7), tail: 12 * Math.sin(p - .9), look: 8, gust: .5});
      },
      talk: () => {  // syllables: quick mouth shapes inside slower phrases
        const phrase = clamp(1.5 * wave(t, .42) + 1.25, 0, 1), beat = phrase * Math.max(0, .55 * wave(t, 4.3) + .35 * wave(t, 2.7, 1) + .3);
        Object.assign(go, {mouth: beat, headRot: 4 * wave(t, .38) + 1.8 * wave(t, .9), headY: -12 * beat - 6 * phrase, squash: .014 * beat, look: 9 * wave(t, .21)});
      },
      listen: () => Object.assign(go, {headRot: -6 + wave(t, .3), headY: -12, look: 6, lookY: -5, y: q < .2 ? -40 : 0}),
      think: () => Object.assign(go, {headRot: (Math.floor(q / 2.4) % 2 ? -5 : 4.5) + 1.8 * wave(t, .2), headY: 4, look: 13 + 5 * wave(t, .17), lookY: -13}),
      work: () => Object.assign(go, {headRot: 3 + 1.2 * wave(t, .5), headY: 10 + 5 * wave(t, 1.1), look: 6 * wave(t, .35), lookY: 9, squash: .008 * wave(t, 1.1)}),
      happy: () => {
        const h = (q % .62) / .62, up = q < 1.86;
        Object.assign(go, {happy: 1, open: 0, y: up ? -70 * Math.sin(Math.PI * h) : 0, squash: up ? (h < .14 || h > .9 ? -.05 : .03) : .012 * wave(t, .5), tail: 15 * wave(t, 1.7), headRot: 4 * wave(t, .8)});
      },
      ask: () => Object.assign(go, {y: q % 2.4 < .32 ? -34 : 0, headRot: -4 + 2.5 * wave(t, .5), headY: -12, tail: 11 * wave(t, 1)}),
      snag: () => Object.assign(go, {headRot: 5 + .8 * wave(t, .2), headY: 26, lookY: 8, look: 0, squash: -.02, tail: 2 * wave(t, .2) - 6}),
      sleep: () => Object.assign(go, {shut: 1, open: 0, headRot: 6 + 1.2 * wave(t, .16), headY: 46 + 12 * wave(t, .16), squash: -.035 + .022 * wave(t, .16), tail: 2 * wave(t, .16) - 4}),
    }[this.state];
    if (look) look();
    if (go.open && t > this.blink) { go.open = 0; if (t > this.blink + .1) this.blink = t + (this.rand() < .2 ? .22 : 2 + this.rand() * 3.4); }
    go.hair = -(s.headRot.v * .13) - s.headX.v * .02 - s.y.v * .016;
    for (const k in go) { const p = s[k], [a, b] = this.art.springs[k]; p.v += ((go[k] - p.x) * a - p.v * b) * dt; p.x += p.v * dt; }
  }
  // Small habits while nothing is going on, one at a time
  fidget(go, h) {
    const {wave, clamp} = Yak, arc = long => Math.sin(Math.PI * clamp(h / long, 0, 1)) ** 2;
    if (this.t > this.next) {
      this.habit = ['shake', 'stretch', 'peer', 'nod', 'wink', 'stomp'][Math.floor(this.rand() * 6)]; this.began = this.t; h = 0;
      this.next = this.t + 5 + this.rand() * 5;
    }
    if (this.habit === 'shake' && h < 1.1) { go.headRot += 12 * arc(1.1) * wave(h, 3.4); go.gust = .7 * arc(1.1); }  // shakes its fringe out
    if (this.habit === 'stretch') { const e = arc(1.9); go.headY -= 36 * e; go.squash += .05 * e; go.tail += 14 * e; if (e > .35) go.open = 0; }
    if (this.habit === 'peer') { const e = arc(2.4); go.headX += 28 * e; go.headRot += 6 * e; go.look += 14 * e; go.lean += 2 * e; }  // leans in to read your screen
    if (this.habit === 'nod' && h < 2.8) { const k = h / 2.8; go.headY += 46 * k * k; go.headRot += 6 * k; go.open = clamp(1.15 - k, .2, 1); }  // nods off, then snaps awake
    if (this.habit === 'wink' && h < .8) { go.wink = h > .15 && h < .5 ? 1 : 0; go.headRot -= 6 * arc(.8); }
    if (this.habit === 'stomp' && h < .9) go.y = -30 * Math.abs(Math.sin(h / .45 * Math.PI));
  }
  // Every layer to draw, back to front: [name, matrix, opacity]
  pose() {
    const v = {}, {mul, at, wave, clamp} = Yak, t = this.t, p = this.walk * Yak.TAU;
    for (const k in this.s) v[k] = this.s[k].x;
    const flip = at(755, 1640, 0, this.dir, 1), hop = Math.min(v.y, 0) * (1 - v.gait);
    const all = mul(flip, at(755, 1650, 0, 1 - v.squash * .8, 1 + v.squash, 0, hop));
    const body = mul(all, at(700, 1450, v.lean * .55, 1, 1, 0, v.y - hop)), head = mul(body, at(860, 900, v.headRot, 1, 1, v.headX, v.headY));
    const J = {body, head, half: mul(body, at(700, 860, v.headRot * .4, 1, 1, 0, v.headY * .4)), tail: mul(body, at(330, 1090, v.tail)),
      nose: mul(head, at(1190, 910, 0, 1, 1 - v.mouth * .05, v.look * .25, -v.mouth * 5)), eyes: mul(head, at(1090, 760, 0, 1, 1, v.look, v.lookY)),
      mouth: mul(head, at(1190, 955, 0, .55 + .45 * v.mouth, clamp(v.mouth, 0, 1.15), v.look * .25, 0))};
    [[640, 1380, 0, 12], [1040, 1300, Math.PI, 12], [440, 1220, Math.PI, 9.5], [810, 1240, 0, 9.5]].forEach(([x, y, o, swing], i) => {
      J['leg' + i] = mul(all, at(x, y, -Math.sin(p + o) * swing * v.gait, 1, 1, 0, -Math.max(0, Math.cos(p + o)) * 30 * v.gait));
    });
    const out = [['shadow', mul(flip, at(755, 1640, 0, 1 + v.y * .0016, 1 + v.y * .0016)), clamp(1 + v.y * .004, .5, 1)]];
    for (const [name, joint, x, y, wind, hang] of this.art.layers) {
      let m = J[joint], a = 1;
      if (wind || hang) {
        const drift = wave(t, .34, x * .006) + .45 * wave(t, .81, x * .011), gust = v.gust * (1.1 + wave(t, 1.9, -x * .005));
        m = mul(m, at(x, y, wind * .55 * (drift + gust * .9) + hang * v.hair * .9));
      }
      if (name === 'eyes') {
        const o = clamp(v.open, .07, 1.06), wide = 1 + (1 - o) * .12;
        if (v.happy <= .5 && v.shut <= .5) out.push(['eyeL', mul(m, at(970, 787, 0, wide, Math.max(.07, o * (1 - v.wink)))), 1], ['eyeR', mul(m, at(1223, 715, 0, wide, o)), 1]);
        continue;
      }
      if (name === 'eyesHappy' && v.happy <= .5) continue;
      if (name === 'eyesShut' && (v.shut <= .5 || v.happy > .5)) continue;
      if (name === 'mouth' && v.mouth < .06) continue;
      out.push([name, m, a]);
    }
    return out;
  }
  draw(c, img, x, y, width) {  // x, y: the middle of the ground shadow
    const k = width / 1500, z = k / this.art.k;
    for (const [name, m, a] of this.pose()) {
      const b = this.art.parts[name];
      c.save(); c.globalAlpha = a; c.translate(x - 755 * k, y - 1640 * k); c.transform(m[0], m[1], m[2], m[3], m[4] * k, m[5] * k); c.scale(z, z);
      c.drawImage(img, b[0], b[1], b[2], b[3], b[4], b[5], b[2], b[3]); c.restore();
    }
  }
}
Yak.TAU = Math.PI * 2;
Yak.wave = (t, f, p = 0) => Math.sin(t * f * Yak.TAU + p);
Yak.clamp = (v, a, b) => Math.max(a, Math.min(b, v));
Yak.mul = (a, b) => [a[0] * b[0] + a[2] * b[1], a[1] * b[0] + a[3] * b[1], a[0] * b[2] + a[2] * b[3], a[1] * b[2] + a[3] * b[3], a[0] * b[4] + a[2] * b[5] + a[4], a[1] * b[4] + a[3] * b[5] + a[5]];
// turn by r degrees and scale about (px, py), then move by (x, y)
Yak.at = (px, py, r = 0, sx = 1, sy = 1, x = 0, y = 0) => { const c = Math.cos(r * Math.PI / 180), n = Math.sin(r * Math.PI / 180); return [c * sx, n * sx, -n * sy, c * sy, px + x - c * sx * px + n * sy * py, py + y - n * sx * px - c * sy * py]; };
globalThis.Yak = Yak;

// The yak in the app: it stands on the message box and follows what the open session is doing.
const Perch = {
  yak: null, img: null, box: null, last: 0, mood: 'idle', until: 0, status: '', typing: 0, active: performance.now(), still: matchMedia('(prefers-reduced-motion: reduce)'),
  async load() {
    if (!this.ready) this.ready = (async () => {
      const art = await (await fetch('/yak.json')).json(), img = new Image(); img.src = '/yak.webp'; await img.decode();
      this.img = img; this.yak = new Yak(art, 1 + Date.now() % 9999); this.yak.dir = -1;
      this.still.addEventListener('change', () => this.wake()); document.addEventListener('visibilitychange', () => this.wake());
    })();
    return this.ready;
  },
  async sit(composer) {
    const box = this.box = document.createElement('canvas'); box.className = 'perch'; box.setAttribute('aria-hidden', 'true');
    composer.append(box); composer.addEventListener('input', () => { this.typing = this.active = performance.now(); this.wake(); });
    this.status = ''; this.mood = 'idle'; this.until = 0;
    try { await this.load(); } catch { box.remove(); return; }  // the app works without its pet
    this.wake();
  },
  // status: the session's; talking: a reply just arrived
  tell(status, talking) {
    const now = performance.now(), was = this.status; this.status = status;
    if (talking) { this.mood = 'talk'; this.until = now + Math.min(6000, 900 + talking * 22); }
    else if (was && status !== was && status !== 'working') { this.mood = {waiting: 'ask', error: 'snag', done: 'happy'}[status] || 'idle'; this.until = now + (status === 'done' ? 3800 : 9000); }
    if (talking || status !== was || status === 'working') { this.active = now; this.wake(); }
  },
  state(now) {
    if (now < this.until) return this.mood;
    if (now - this.typing < 1800) return 'listen';
    if (this.status === 'working') return 'work';
    return now - this.active > 180000 ? 'sleep' : 'idle';
  },
  wake() { if (!this.running && this.yak && !document.hidden) { this.running = true; this.last = performance.now(); requestAnimationFrame(t => this.frame(t)); } },
  frame(now) {
    const {box, yak} = this;
    if (!box.isConnected || document.hidden) { this.running = false; return; }
    const still = this.still.matches, state = this.state(now);
    if (still && box.dataset.state === state) { this.running = false; setTimeout(() => this.wake(), 1000); return; }
    if (still || now - this.last > 24) {  // about 40 frames a second is plenty
      yak.set(state); if (still) for (let i = 0; i < 12; i++) yak.step(.1); else yak.step(Math.min(.1, (now - this.last) / 1000));
      this.last = now; box.dataset.state = state;
      const wide = box.clientWidth, tall = box.clientHeight, dense = Math.min(3, devicePixelRatio || 1), c = box.getContext('2d');
      if (box.width !== Math.round(wide * dense)) { box.width = Math.round(wide * dense); box.height = Math.round(tall * dense); }
      c.setTransform(dense, 0, 0, dense, 0, 0); c.clearRect(0, 0, wide, tall); c.imageSmoothingQuality = 'high';
      yak.draw(c, this.img, wide / 2, tall - 10, wide / 1.36);
    }
    requestAnimationFrame(t => this.frame(t));
  },
};
globalThis.Perch = Perch;
