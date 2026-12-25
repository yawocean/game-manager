"""The yak pet: a painted 2D puppet moved by springs, and when it speaks up.
gm/web/yak.js is the same rig for the app window; tests/test_yak.py checks that they agree."""
import math

from .config import TOOL_ROOT
from .util import read_json

WEB = TOOL_ROOT / "gm" / "web"
ART = read_json(WEB / "yak.json")
WIDTH, HEIGHT, FEET = 1500, 1740, (755, 1640)  # the drawing's size, and the middle of its ground shadow
TAU = math.pi * 2


def wave(t, f, p=0):
    return math.sin(t * f * TAU + p)


def clamp(v, a, b):
    return max(a, min(b, v))


def mul(a, b):
    return (a[0] * b[0] + a[2] * b[1], a[1] * b[0] + a[3] * b[1], a[0] * b[2] + a[2] * b[3],
            a[1] * b[2] + a[3] * b[3], a[0] * b[4] + a[2] * b[5] + a[4], a[1] * b[4] + a[3] * b[5] + a[5])


def at(px, py, r=0, sx=1, sy=1, x=0, y=0):
    """Turn by r degrees and scale about (px, py), then move by (x, y)."""
    c, n = math.cos(math.radians(r)), math.sin(math.radians(r))
    return (c * sx, n * sx, -n * sy, c * sy, px + x - c * sx * px + n * sy * py, py + y - n * sx * px - c * sy * py)


class Yak:
    """States: idle, walk, talk, listen, think, work, happy, ask, snag, sleep. `dir` is where it is headed, 1 for right.
    `yaw` is where it faces: 0 at you, 90 right, 180 away. It has a drawing for each side of the yak, and
    turns through them. `shape` is a view for a pose of its own, such as lying down."""

    def __init__(self, seed=7):
        self.t, self.walk, self.state, self.since, self.seed, self.dir = 0, 0, "idle", 0, seed, 1
        self.blink, self.glance, self.flick, self.breeze, self.gx = 2, 3, 2.5, 4, 0
        self.habit, self.began, self.next = "", 0, 5
        self.yaw, self.spin, self.shape, self.to, self.fold = 45.0, 0.0, "", "", 0.0
        self.x = {k: 1.0 if k == "open" else 0.0 for k in ART["springs"]}
        self.v = dict.fromkeys(ART["springs"], 0.0)

    def rand(self):
        self.seed = self.seed * 16807 % 2147483647
        return self.seed / 2147483647

    def set(self, state):
        if state != self.state:
            self.state, self.since = state, 0
            self.v["squash"] -= 0.55

    def step(self, dt):
        for _ in range(min(12, max(1, math.floor(dt * 120 + 0.5)))):
            self.tick(1 / 120)

    def tick(self, dt):
        self.t += dt
        self.since += dt
        t, q, sin = self.t, self.since, math.sin
        go = {"y": 0, "squash": .011 * wave(t, .27), "lean": .5 * wave(t, .11),
              "headRot": 2.1 * wave(t, .13) + .8 * wave(t, .31, 1), "headX": 3 * wave(t, .09),
              "headY": 7 * wave(t, .27, -.9), "tail": 8 * wave(t, .36) + 3 * wave(t, .83), "look": self.gx,
              "lookY": 0, "open": 1, "happy": 0, "shut": 0, "mouth": 0, "gait": 0, "gust": 0, "wink": 0}
        if t > self.glance:
            self.gx = 0 if self.rand() < .45 else (self.rand() - .5) * 28
            self.glance = t + 1.6 + self.rand() * 3
        if t > self.flick:
            self.v["tail"] += (-1 if self.rand() < .5 else 1) * 150
            self.flick = t + 1.8 + self.rand() * 3
        if t > self.breeze:  # a gust runs through the fur
            self.v["gust"] += 9
            self.breeze = t + 5 + self.rand() * 5
        if self.state == "idle":
            self.fidget(go, t - self.began)
        if self.state == "walk":
            self.walk += dt * 1.55
            p = self.walk * TAU
            go.update(gait=1, y=-13 * abs(sin(p)), lean=1.1 * sin(p) + 1, squash=.022 * math.cos(2 * p),
                      headRot=2.6 * sin(p - .6), headY=10 * math.cos(2 * p - .7), tail=12 * sin(p - .9), look=8, gust=.5)
        elif self.state == "talk":  # syllables: quick mouth shapes inside slower phrases
            phrase = clamp(1.5 * wave(t, .42) + 1.25, 0, 1)
            beat = phrase * max(0, .55 * wave(t, 4.3) + .35 * wave(t, 2.7, 1) + .3)
            go.update(mouth=beat, headRot=4 * wave(t, .38) + 1.8 * wave(t, .9), headY=-12 * beat - 6 * phrase,
                      squash=.014 * beat, look=9 * wave(t, .21))
        elif self.state == "listen":
            go.update(headRot=-6 + wave(t, .3), headY=-12, look=6, lookY=-5, y=-40 if q < .2 else 0)
        elif self.state == "think":
            go.update(headRot=(-5 if q // 2.4 % 2 else 4.5) + 1.8 * wave(t, .2), headY=4, look=13 + 5 * wave(t, .17), lookY=-13)
        elif self.state == "work":
            go.update(headRot=3 + 1.2 * wave(t, .5), headY=10 + 5 * wave(t, 1.1), look=6 * wave(t, .35), lookY=9,
                      squash=.008 * wave(t, 1.1))
        elif self.state == "happy":
            h, up = (q % .62) / .62, q < 1.86
            go.update(happy=1, open=0, y=-70 * sin(math.pi * h) if up else 0,
                      squash=(-.05 if h < .14 or h > .9 else .03) if up else .012 * wave(t, .5),
                      tail=15 * wave(t, 1.7), headRot=4 * wave(t, .8))
        elif self.state == "ask":
            go.update(y=-34 if q % 2.4 < .32 else 0, headRot=-4 + 2.5 * wave(t, .5), headY=-12, tail=11 * wave(t, 1))
        elif self.state == "snag":
            go.update(headRot=5 + .8 * wave(t, .2), headY=26, lookY=8, look=0, squash=-.02, tail=2 * wave(t, .2) - 6)
        elif self.state == "sleep":
            go.update(shut=1, open=0, headRot=6 + 1.2 * wave(t, .16), headY=46 + 12 * wave(t, .16),
                      squash=-.035 + .022 * wave(t, .16), tail=2 * wave(t, .16) - 4)
        self.turn(go, dt)
        if go["open"] and t > self.blink:
            go["open"] = 0
            if t > self.blink + .1:
                self.blink = t + (.22 if self.rand() < .2 else 2 + self.rand() * 3.4)
        v = self.v
        go["hair"] = -(v["headRot"] * .13) - v["headX"] * .02 - v["y"] * .016
        for k, want in go.items():
            a, b = ART["springs"][k]
            v[k] += ((want - self.x[k]) * a - v[k] * b) * dt
            self.x[k] += v[k] * dt

    def turn(self, go, dt):
        """Turn towards where it is headed on small steps, and get into or out of a pose."""
        views, q = ART["views"], self.since
        want = {"sleep": "L", "work": "W", "idle": "T" if q % 60 > 14 else ""}.get(self.state, "")
        want = want if want in views else ""
        aim = 78 if self.state == "walk" else views[self.shape or want]["yaw"] if self.shape or want else 45
        off = self.dir * aim - self.yaw
        if self.shape != want and not self.fold and abs(off) < 6:
            same = self.shape and want and views[self.shape]["yaw"] == views[want]["yaw"]
            self.to, self.fold = want if same or not self.shape else "", dt
        if self.fold:
            was, self.fold = self.fold, self.fold + dt / .5
            if was < .5 <= self.fold:
                self.shape = self.to
            if self.fold >= 1:
                self.fold = 0.0
        self.spin += (clamp(off * 6, -250, 250) - self.spin) * min(1, 12 * dt)
        self.yaw += self.spin * dt
        step = clamp(abs(self.spin) / 150, 0, 1)
        if self.state != "walk":
            self.walk += dt * 2 * step
            go["gait"] = max(go["gait"], .8 * step)
            go["y"] -= 16 * step * abs(math.sin(self.walk * TAU))
        go["gust"] += .35 * step

    def stride(self, width):
        """Pixels a second to move a yak this wide, so its feet do not slide."""
        facing = abs(self.yaw - 360 * math.floor((self.yaw + 180) / 360))
        return self.dir * width * .27 * self.x["gait"] if self.state == "walk" and facing > 55 else 0

    def fidget(self, go, h):
        """Small habits while nothing is going on, one at a time."""
        def arc(long):
            return math.sin(math.pi * clamp(h / long, 0, 1)) ** 2
        if self.t > self.next:
            self.habit = ("shake", "stretch", "peer", "nod", "wink", "stomp", "twirl")[math.floor(self.rand() * 7)]
            self.began, h = self.t, 0
            self.next = self.t + 5 + self.rand() * 5
            if self.habit == "twirl" and not self.shape:  # all the way round, tail to nose
                self.yaw -= 360 * self.dir
        if self.habit == "shake" and h < 1.1:  # shakes its fringe out
            go["headRot"] += 12 * arc(1.1) * wave(h, 3.4)
            go["gust"] = .7 * arc(1.1)
        elif self.habit == "stretch":
            e = arc(1.9)
            go["headY"] -= 36 * e
            go["squash"] += .05 * e
            go["tail"] += 14 * e
            if e > .35:
                go["open"] = 0
        elif self.habit == "peer":  # leans in to read your screen
            e = arc(2.4)
            go["headX"] += 28 * e
            go["headRot"] += 6 * e
            go["look"] += 14 * e
            go["lean"] += 2 * e
        elif self.habit == "nod" and h < 2.8:  # nods off, then snaps awake
            k = h / 2.8
            go["headY"] += 46 * k * k
            go["headRot"] += 6 * k
            go["open"] = clamp(1.15 - k, .2, 1)
        elif self.habit == "wink" and h < .8:
            go["wink"] = 1 if .15 < h < .5 else 0
            go["headRot"] -= 6 * arc(.8)
        elif self.habit == "stomp" and h < .9:
            go["y"] = -30 * abs(math.sin(h / .45 * math.pi))

    def seen(self):
        """The drawing to show for where it faces: (name, 1 or -1 for its other side, degrees past that drawing)."""
        a = self.yaw - 360 * math.floor((self.yaw + 180) / 360)
        b = abs(a)
        name = self.shape or ("F" if b < 22 else "H" if b < 62 else "S" if b < 104 else "Q" if b < 155 else "B")
        yaw = ART["views"][name]["yaw"]
        other = 1 if yaw in (0, 180) else -1 if (a < 0) != (yaw < 0) else 1
        past = a * other - yaw
        return name, other, clamp(past + 360 if past < -180 else past, -30, 30)

    def pose(self):
        """Every layer to draw, back to front: (name, matrix, opacity)."""
        v, t, p = self.x, self.t, self.walk * TAU
        name, other, past = self.seen()
        view = ART["views"][name]
        side, nod = view["side"], view.get("nod", 1)  # some poses hardly move the head
        slide = math.sin(math.radians(past))  # near parts slide further than far ones as it turns
        lead = math.sin(math.radians(clamp(past + self.spin * other * .04, -34, 34)))  # the head goes first
        (hx, hy), (nx, ny), (mx, my) = view["hip"], view["nose"], view["mouth"]
        flip, hop = at(755, 1640, 0, other, 1), min(v["y"], 0) * (1 - v["gait"])
        tall = 1 + v["squash"] - .2 * math.sin(math.pi * self.fold) ** 2
        whole = mul(flip, at(755, 1650, 0, 1.8 - tall * .8, tall, 0, hop))
        body = mul(whole, at(hx, hy, v["lean"] * .55 * side, 1, 1, 0, v["y"] - hop))
        head = mul(body, at(*view["neck"], v["headRot"] * side * nod, 1, 1, v["headX"] * side * nod, v["headY"] * nod))
        look = v["look"] * side
        mouth = mul(head, at(mx, my, 0, .55 + .45 * v["mouth"], clamp(v["mouth"], 0, 1.15), look * .25, 0))
        eyes = mul(head, at(*view["eyes"], 0, 1, 1, look, v["lookY"]))
        joints = {"body": body, "head": head, "half": mul(body, at(*view["half"], v["headRot"] * .4 * side, 1, 1, 0, v["headY"] * .4)),
                  "tail": mul(body, at(*view["tail"], v["tail"] * side)),
                  "nose": mul(head, at(nx, ny, 0, 1, 1 - v["mouth"] * .05, look * .25, -v["mouth"] * 5)),
                  "open": eyes, "happy": eyes, "shut": eyes, "mouth": mouth, "whole": whole,
                  "arm": mul(body, at(*view["legs"][2][:2], 2.6 * clamp(wave(t, .23) + .5, 0, 1) * wave(t, 3.6)))}
        for i, (x, y, o, swing) in enumerate(view["legs"]):
            joints[f"leg{i}"] = mul(whole, at(x, y, -math.sin(p + o * TAU) * swing * v["gait"], 1, 1, 0,
                                              -max(0, math.cos(p + o * TAU)) * 30 * v["gait"]))
        lift = 1 + v["y"] * .0016
        out = []
        for part, joint, x, y, wind, hang, near in view["layers"]:
            if joint == "shadow":
                out.append((part, at(755, 1640, 0, lift, lift), clamp(1 + v["y"] * .004, .5, 1)))
                continue
            if joint == "float":  # a z drifting up from a sleeper
                up = (t * .3 + wind) % 1
                out.append((part, mul(flip, at(x, y, 7 * wave(t, .4, wind), (.6 + .4 * up) * other, .6 + .4 * up, 50 * up - 20,
                                                90 - 170 * up)), math.sin(math.pi * up)))
                continue
            if joint == "spark":
                on = clamp(3 * wave(t - wind, .3) - 1.7, 0, 1)
                if on > 0:
                    out.append((part, mul(whole, at(x, y, 0, .75 + .25 * on, .75 + .25 * on)), on))
                continue
            if (joint == "open" and (v["happy"] > .5 or v["shut"] > .5)) or (joint == "happy" and v["happy"] <= .5) \
                    or (joint == "shut" and (v["shut"] <= .5 or v["happy"] > .5)) or (joint == "mouth" and v["mouth"] < .06):
                continue
            m = mul(joints[joint], (1, 0, 0, 1, near * (slide if joint in ("body", "tail", "whole", "arm") or joint[:3] == "leg" else lead), 0))
            if joint == "open":  # here wind marks the eye that winks
                o = clamp(v["open"], .07, 1.06)
                m = mul(m, at(x, y, 0, 1 + (1 - o) * .12, max(.07, o * (1 - v["wink"] * wind))))
            elif wind or hang:
                drift = wave(t, .34, x * .006) + .45 * wave(t, .81, x * .011)
                gust = v["gust"] * (1.1 + wave(t, 1.9, -x * .005))
                m = mul(m, at(x, y, wind * .55 * (drift + gust * .9) + hang * v["hair"] * .9 * side))
            out.append((part, m, 1))
        return out


class Painter:
    """Draws a Yak into a see-through picture. Works on small, already scaled layers, so a frame takes a few ms."""

    def __init__(self, width):
        from PIL import Image
        self.width, self.k = width, width / WIDTH
        self.size = (round(width * 1.36), round(width * 1.36))  # room for hops, the tail and the horns
        self.foot = (self.size[0] / 2, self.size[1] - width * .09)
        sheet = Image.open(WEB / "yak.webp").convert("RGBa")
        z, self.parts = self.k / ART["k"], {}
        for name, (x, y, w, h, ox, oy) in ART["parts"].items():
            small = sheet.crop((x, y, x + w, y + h)).resize((max(1, round(w * z)), max(1, round(h * z))), Image.Resampling.BOX)
            part = Image.new("RGBa", (small.width + 2, small.height + 2))  # an empty edge keeps turned edges smooth
            part.paste(small, (1, 1))
            # from this little picture to the drawing's own coordinates
            sx, sy = w / small.width / ART["k"], h / small.height / ART["k"]
            self.parts[name] = part, (sx, 0, 0, sy, ox / ART["k"] - sx, oy / ART["k"] - sy)

    def paint(self, yak):
        """A premultiplied RGBa picture."""
        from PIL import Image, ImageChops
        out, k = Image.new("RGBa", self.size), self.k
        place = (k, 0, 0, k, self.foot[0] - FEET[0] * k, self.foot[1] - FEET[1] * k)
        for name, matrix, opacity in yak.pose():
            part, own = self.parts[name]
            a, b, c, d, e, f = mul(place, mul(matrix, own))
            w, h = part.size
            xs, ys = zip(*((a * x + c * y + e, b * x + d * y + f) for x in (0, w) for y in (0, h)))
            box = (max(0, math.floor(min(xs))), max(0, math.floor(min(ys))),
                   min(self.size[0], math.ceil(max(xs))), min(self.size[1], math.ceil(max(ys))))
            det = a * d - b * c
            if box[0] >= box[2] or box[1] >= box[3] or abs(det) < 1e-6:
                continue
            ia, ib, ic, id_ = d / det, -c / det, -b / det, a / det
            ox, oy = box[0] - e, box[1] - f
            piece = part.transform((box[2] - box[0], box[3] - box[1]), Image.Transform.AFFINE,
                                   (ia, ib, ia * ox + ib * oy, ic, id_, ic * ox + id_ * oy), Image.Resampling.BILINEAR)
            if opacity < 1:
                piece = piece.point(lambda v: round(v * opacity))
            under = out.crop(box)
            under.paste((0, 0, 0, 0), (0, 0, *under.size), piece.split()[3])
            out.paste(ImageChops.add(under, piece), box[:2])
        return out


def names(listing):
    """{session id: (what to call it, status)}, naming its project or place in the list when titles repeat."""
    rows = [(repo["name"], s) for repo in listing for s in repo["sessions"] if not s["parent"]]
    titles, seen, out = [s["title"] for _, s in rows], {}, {}
    for repo, s in rows:
        name = s["title"]
        if titles.count(name) > 1:
            name = f"{name} in {repo}"
            seen[name] = seen.get(name, 0) + 1
            if seen[name] > 1:
                name += f", number {seen[name]}"
        out[s["id"]] = (name, s["status"])
    return out


# Always the plain fact first, then the yak's opinion of it.
LINES = {"waiting": ("needs your OK. I'd decide, but I have hooves.", "needs your OK. No rush. I'm a yak, I invented no rush.",
                     "needs your OK. One click, then back to being mysterious.", "needs your OK. It asked nicely, for a machine."),
         "error": ("hit a snag. Not my best work. Have a look with me?", "hit a snag. It happens to the best of us, and also to this.",
                   "hit a snag. I looked at it sternly. It didn't help.", "hit a snag. Deep breath, then the error."),
         "done": ("is done. Checked, too. I'm thorough like that.", "is done. I'd high-five you, but, hooves.",
                  "is done. You may pretend it was easy.", "is done. Go on, have a look. I'll wait here looking casual.")}
turn = {}


def line(status, title):
    """The next line for this kind of news, so it never says the same thing twice running."""
    turn[status] = turn.get(status, -1) + 1
    return f"{title} {LINES[status][turn[status] % len(LINES[status])]}"


def news(before, after):
    """Lines to say after statuses change, most pressing first. before and after map session title to status."""
    waiting, failed, done = [], [], []
    for title, status in after.items():
        if status == before.get(title, status):
            continue
        if status == "waiting":
            waiting.append(line("waiting", title))
        elif status == "error":
            failed.append(line("error", title))
        elif status == "done" and before[title] == "working":
            done.append(line("done", title))
    return waiting + failed + done


def feeling(before, after):
    """How the yak takes those changes: ask (someone needs you), snag, happy, or None."""
    changed = {status for title, status in after.items() if title in before and status != before[title]}
    return "ask" if "waiting" in changed else "snag" if "error" in changed else "happy" if "done" in changed else None
