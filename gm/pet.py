"""The yak pet: how it holds itself this instant, which dots that makes, and when it speaks up."""
import math

from .config import TOOL_ROOT
from .util import read_json

ART = read_json(TOOL_ROOT / "gm" / "web" / "pet.json")
WIDTH, HEIGHT = len(ART["grid"][0]), len(ART["grid"])
RGB = {k: tuple(int(v[i:i + 2], 16) for i in (1, 3, 5)) for k, v in ART["colors"].items()}
# (column, row, colour name, part). Parts: b body, f fringe, t tail, k hoof, h head, c curls, l r ears,
# e E eyes, x mouth, j jaw.
CELLS = [(x, y, c, ART["parts"][y][x]) for y, line in enumerate(ART["grid"]) for x, c in enumerate(line) if c != "."]
CELLS.sort(key=lambda cell: "btfkhlrcxjeE".index(cell[3]))  # back to front
GRASS = [(-1, 0.1), (-1.9, -0.1), (-2.8, -0.5), (-3.6, -1.1), (-4.4, -0.9)]
MIX = {}


def mix(a, b, k):
    """Colour a turning into b, in 16 steps so colours repeat and can be reused."""
    k = max(0, min(16, round(k * 16)))
    if (a, b, k) not in MIX:
        MIX[a, b, k] = "#%02x%02x%02x" % tuple(round(p + (q - p) * k / 16) for p, q in zip(RGB[a], RGB[b]))
    return MIX[a, b, k]


def bump(t, start, length):
    """0, up to 1 and back to 0 while t is inside the window."""
    k = (t - start) / length
    return math.sin(math.pi * k) ** 2 if 0 < k < 1 else 0


def hold(t, start, length, edge=0.5):
    """Like bump, but it rises, stays at 1, then falls."""
    k = max(0, min(1, (t - start) / edge, (start + length - t) / edge))
    return k * k * (3 - 2 * k)


def pose(t, mood="idle"):
    """How the yak holds itself at time t. mood: idle, listening, talking or thinking.
    lid: 0 wide open, 1 shut. Turns are in cells or radians."""
    p = {"breath": math.sin(t * 1.15), "x": 0.35 * math.sin(t * 0.47), "y": 0.3 * math.sin(t * 1.15 - 0.7),
         "tilt": 0.035 * math.sin(t * 0.61 + 1), "lid": 0.42 + 0.05 * math.sin(t * 0.3), "mouth": 0, "chew": 0,
         "left": 0.15 * math.sin(t * 0.9), "right": 0.15 * math.sin(t * 0.8 + 2),
         "look_x": 0.8 * math.sin(t * 0.23) ** 3, "look_y": 0.1, "swish": 0.7 + 0.3 * math.sin(t * 0.37),
         "hear": 0, "think": 0, "grass": 1}
    blink = max(bump(t % 5.3, 0.6, 0.55), bump(t % 13.1, 9.0, 0.45))
    if mood != "listening":  # flicks; a listening ear holds still
        p["left"] += 0.9 * math.sin(t * 14) * bump(t % 7.9, 3, 0.8)
        p["right"] += 0.9 * math.sin(t * 14) * bump(t % 11.3, 6, 0.8)
    if mood == "idle":
        yawn = hold(t % 41, 30, 3.4, 1.1)
        chewing = hold(t % 17, 5, 7) * (1 - yawn)
        p["chew"] = chewing * math.sin(t * 5.2)
        p["mouth"] = max(0.16 * chewing * (1 + math.sin(t * 5.2 + 1.6)), yawn)
        p["lid"] += 0.6 * yawn
        p["y"] -= 0.9 * yawn
        p["tilt"] -= 0.05 * yawn
        p["left"] -= 0.7 * yawn
        p["right"] -= 0.7 * yawn
        p["grass"] = 1 - yawn
    elif mood == "listening":
        p.update(lid=0.04, tilt=0.11 + 0.015 * math.sin(t * 1.3), look_x=0.1, look_y=0, hear=1, grass=0.0)
        p["left"] += 1.1
        p["right"] += 1.1
        p["y"] -= 0.35
    elif mood == "talking":
        phrase = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(t * 2.1)) ** 0.5
        p["mouth"] = phrase * (0.5 + 0.5 * math.sin(t * 11 + 2 * math.sin(t * 4.3)))
        p["y"] += 0.35 * math.sin(t * 4.2) - 0.12 * p["mouth"]
        p["tilt"] += 0.04 * math.sin(t * 2.1)
        p.update(lid=0.3, look_x=0.15 * math.sin(t), grass=0.0)
    elif mood == "thinking":
        p.update(lid=0.3, look_x=0.9, look_y=-0.6, tilt=-0.09 + 0.02 * math.sin(t * 1.1), think=1,
                 chew=0.45 * math.sin(t * 1.7), grass=0.0)
    p["lid"] = min(1, p["lid"] + blink)
    return p


def ease(old, new, k=0.35):
    """One step from the old pose towards the new, so moods flow into each other."""
    return {name: old[name] + (value - old[name]) * k for name, value in new.items()} if old else new


def dots(t, mood="idle", held=None):
    """[(column, row, size, colour)] at time t, always the same dots in the same order.
    Size is a share of one cell; 0 is hidden. held: a pose to draw in place of the mood's own."""
    p, out, sin = held or pose(t, mood), [], math.sin
    mouth, tilt = p["mouth"], p["tilt"]

    def head(x, y):
        return x + p["x"] - tilt * (y - 19), y + p["y"] + tilt * (x - 13)

    for x, y, c, part in CELLS:
        size, color = 0.86, None
        if part in "bf":
            px = x + p["breath"] * (x - 20) * 0.012
            py = y - p["breath"] * (28 - y) * 0.022
            if part == "f":
                px += (y - 20) * 0.09 * sin(t * 1.4 - x * 0.45)
            if "0" < c < "6":  # light wandering through the fur
                color = mix(c, chr(ord(c) + 1), 0.4 + 0.4 * sin(t * 0.7 - x * 0.33 - y * 0.21))
        elif part == "t":
            low = (y - 11) / 13
            px = x + p["swish"] * 1.9 * low * low * sin(t * 1.7 - low * 1.3)
            py = y - p["breath"] * 0.2
        elif part == "k":
            px, py = x, y
        elif part in "lr":
            far, lift = (6 - x if part == "l" else x - 20), p["left" if part == "l" else "right"]
            px, py = head(x, y - lift * far * 0.38)
        elif part == "c":
            px, py = head(x + 0.05 * (y - 6) * sin(t * 1.3 - x * 0.5), y)
            if c < "6":
                color = mix(c, chr(ord(c) + 1), 0.3 + 0.3 * sin(t * 0.7 - x * 0.33))
        elif part == "j":
            px, py = head(x + p["chew"] * 0.55, y + mouth * 2.3)
            if y > 23:  # the beard trails the jaw
                px += (y - 23) * 0.14 * sin(t * 1.6 - y * 0.6)
        elif part == "x":
            for i in (2, 1, 0) if y == 21 else (0,):  # stacked while shut, spread down as the jaw drops
                px, py = head(x + p["chew"] * 0.4, y + mouth * 1.05 * i)
                if abs(x - 13) > 3 and y == 21:  # cheeks
                    color = ART["colors"]["M"]
                else:
                    color = mix("x", "tongue" if mouth > 0.3 and i == 2 and abs(x - 13) < 3 else "mouth", mouth * 3)
                out.append((px, py, size, color))
            continue
        else:
            px, py = head(x, y)
            if part in "eE":
                column, row = x - (8.5 if part == "e" else 17.5), y - 13
                shut = p["lid"] * 3 - row
                pupil = 1.5 - max(abs(column - p["look_x"]), abs(row - 1.3 - p["look_y"]))
                if shut >= 0.5:
                    color = mix("lid", "pupil", 0.75 if row == 2 else 0)  # a shut eye keeps its lash line
                else:
                    color = mix("e", "pupil", pupil * 2 - 0.4)
        out.append((px, py, size, color or ART["colors"][c]))

    for x, y in GRASS:
        px, py = head(8.2 + x + p["chew"] * 0.4, 21.2 + y - x * 0.18 * sin(t * 1.1 + p["chew"]))
        out.append((px, py, 0.62 * p["grass"], ART["colors"]["grass"]))
    for ring in range(3):  # sound coming in at the raised ear
        near = max(0, sin(t * 5 + ring * 1.1))
        for k in range(-2 - ring, 3 + ring):
            a = k * 0.27 / (1 + ring * 0.25)
            r = 2 + ring * 1.4
            out.append((0.2 - r * math.cos(a), 12.6 + r * sin(a), p["hear"] * (0.25 + 0.5 * near),
                        ART["colors"]["glow"]))
    for i in range(3):  # a thought, one dot after another
        up = max(0, sin(t * 3.2 - i * 0.9))
        for x, y in ((0, 0), (1, 0), (0, 1), (1, 1)):
            out.append((8.8 + i * 3.4 + x, 0.4 - 1.1 * up + y, p["think"] * (0.6 + 0.3 * up),
                        mix("m", "glow", up)))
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


def news(before, after):
    """Lines to say after statuses change, most pressing first. before and after map session title to status."""
    waiting, failed, done = [], [], []
    for title, status in after.items():
        if status == before.get(title, status):
            continue
        if status == "waiting":
            waiting.append(f"{title} needs your OK, whenever you're ready.")
        elif status == "error":
            failed.append(f"{title} hit a snag. Worth a look.")
        elif status == "done" and before[title] == "working":
            done.append(f"{title} is done. Nice and easy.")
    return waiting + failed + done
