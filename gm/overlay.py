"""Above every window, click-through: the yak pet with a speech bubble, and one labelled cursor per
busy agent. The yak and its bubble have windows of their own, for smooth edges. The cursors show activity; agents do not move the real mouse. The pet speaks up on its
own only while you are in another window."""
import math, queue, time

from . import appstate, bubble, config, cursors, ink, layered, pet, scheduler
from .util import read_json, write_json

CLEAR = "#010203"  # this colour is see-through


def agents(app):
    """[(label, state)] for every busy session and running worker."""
    rows = [(("↳ " if s["parent"] else "") + s["title"], s["status"]) for repo in app.store.listing() for s in repo["sessions"]
            if s["status"] in ("working", "waiting")]
    for repo in app.store.settings["repos"]:
        jobs = scheduler.from_config(config.load(repo)).snapshot()["jobs"]
        rows += [(j["branch"].removeprefix("gm/"), j["state"]) for j in jobs.values() if j["state"] == "running"]
    return rows


class Overlay:
    def __init__(self, app, say=lambda text: None, clicked=None):
        import ctypes, tkinter
        self.app, self.events, self.say = app, queue.Queue(), say
        self.user32, self.seen, self.talk_until = ctypes.windll.user32, {}, 0
        self.state = {"listening": False, "heard": "", "reply": "", "until": 0}
        self.root = root = tkinter.Tk()
        self.w, self.h = root.winfo_screenwidth(), root.winfo_screenheight()
        root.overrideredirect(True)
        root.geometry(f"{self.w}x{self.h}+0+0")
        root.attributes("-topmost", True)
        root.attributes("-transparentcolor", CLEAR)
        self.canvas = tkinter.Canvas(root, width=self.w, height=self.h, bg=CLEAR, highlightthickness=0)
        self.canvas.pack()
        root.update_idletasks()
        user32 = self.user32
        hwnd = user32.GetParent(root.winfo_id())
        # layered | transparent to clicks | no taskbar button | never takes focus
        style = user32.GetWindowLongW(hwnd, -20) | 0x80000 | 0x20 | 0x80 | 0x08000000
        user32.SetWindowLongW(hwnd, -20, style)
        self.rows, self.read_at = [], 0
        self.meet(layered.Window(), layered.Window(), layered.work_area())
        self.button_down = lambda: bool(self.user32.GetAsyncKeyState(1) & 0x8000)
        self.clicked = clicked
        if clicked is not None:
            self.talk_button()

    def talk_button(self):
        """A small round button above the taskbar. It takes clicks but never takes focus."""
        import tkinter
        win = tkinter.Toplevel(self.root)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.attributes("-transparentcolor", CLEAR)
        win.geometry(f"64x64+{self.w // 2 - 32}+{self.h - 130}")
        self.button = tkinter.Canvas(win, width=64, height=64, bg=CLEAR, highlightthickness=0, cursor="hand2")
        self.button.pack()
        self.dot = self.button.create_oval(6, 6, 58, 58, fill="#2a1a3d", outline="#ff9457", width=2)
        self.button.create_oval(26, 17, 38, 39, fill="#fff7ee", outline="")
        self.button.create_line(20, 32, 20, 40, 32, 46, 44, 40, 44, 32, fill="#fff7ee", width=2, smooth=True)
        self.button.create_line(32, 46, 32, 52, fill="#fff7ee", width=2)
        self.button.bind("<Button-1>", self.toggle)
        win.update_idletasks()
        hwnd = self.user32.GetParent(win.winfo_id())
        self.user32.SetWindowLongW(hwnd, -20, self.user32.GetWindowLongW(hwnd, -20) | 0x80 | 0x08000000)

    def toggle(self, _=None):
        if self.clicked.is_set():
            self.clicked.clear()
        else:
            self.clicked.set()
        self.button.itemconfigure(self.dot, fill="#ee5d6c" if self.clicked.is_set() else "#2a1a3d")

    def meet(self, pet_window, bubble_window, area):
        """Bring in the yak: about 200 pixels wide on a 1080p screen, in the bottom right corner."""
        self.scale = max(0.7, min(2.2, self.h / 1080))
        self.yak, self.painter = pet.Yak(int(time.time()) % 9999 + 1), pet.Painter(round(200 * self.scale))
        self.yak.dir = -1  # towards the middle of the screen
        self.pet_window, self.bubble_window, self.area = pet_window, bubble_window, area
        self.last, self.busy_at, self.feeling, self.feel_until = time.time(), time.time(), None, 0
        self.alpha, self.pop, self.pop_v, self.words = 1.0, 0.0, 0.0, None
        self.away, self.stroll_to, self.stroll_at = 0.0, None, time.time() + 20  # pixels left of its corner
        # cursor windows are made as they are needed, one per agent and one for Yak
        self.make, self.cursors, self.goal, self.goal_until = type(pet_window), {}, None, 0
        self.button_down = lambda: False  # the left mouse button; set for real on Windows
        self.was_down = False
        self.grab, self.moved = None, list(read_json(appstate.home() / "yak-place.json", {}).get("moved", [0, 0]))

    def paint_cursors(self, now):
        s, scale = self.state, self.scale
        _, _, right, bottom = self.area
        want = {}
        acting = now < self.goal_until
        if acting or s["listening"] or now < self.talk_until:  # at its work, else resting by the yak
            x, y = self.goal if acting else (right - self.away + self.moved[0] - 250 * scale, bottom + self.moved[1] - 150 * scale)
            want["yak"] = ("Yak", cursors.YAK, x, y)
        for i, (label, state) in enumerate(self.rows[:6]):
            color = "#ffb020" if state == "waiting" else cursors.COLORS[i % len(cursors.COLORS)]
            want[f"agent {i}"] = (f"{label[:22]} · {state}", color, self.w - 280 * scale + 16 * math.sin(now * 1.3 + i * 2),
                                  (90 + i * 62) * scale + 10 * math.cos(now * 1.7 + i))
        for key, (label, color, x, y) in want.items():
            if key not in self.cursors:
                start = (right - self.away - 250 * scale, bottom - 150 * scale) if key == "yak" else (x, y)
                self.cursors[key] = (self.make(), cursors.Flight(*start))
            window, flight = self.cursors[key]
            if key == "yak":
                flight.to(x, y, now)
                x, y = flight.at(now)
            image, tip = cursors.picture(label, color, scale)
            window.show(image, x - tip, y - tip)
        for key, (window, _) in self.cursors.items():
            if key not in want:
                window.hide()

    def post(self, **change):
        """Safe from any thread."""
        self.events.put(change)

    def in_yak(self):
        """Is the Yak window the one in front?"""
        import ctypes
        title = ctypes.create_unicode_buffer(256)
        self.user32.GetWindowTextW(self.user32.GetForegroundWindow(), title, 256)
        return title.value == "Yak" or title.value.startswith(("Yak -", "Yak —"))

    def watch(self):
        """Tell the owner what changed while they were looking elsewhere."""
        now = pet.names(self.app.store.listing())
        before = {now[i][0]: status for i, (_, status) in self.seen.items() if i in now}
        lines, self.seen = pet.news(before, dict(now.values())), now
        feeling = pet.feeling(before, dict(now.values()))
        if feeling:
            self.feeling, self.feel_until = feeling, time.time() + (4 if feeling == "happy" else 8)
        if lines and not self.state["listening"] and not self.in_yak():
            line = " ".join(lines[:2])
            self.post(heard="", reply=line)
            self.say(line)

    def state_of(self, now):
        """What the yak should be doing, from what is going on."""
        s = self.state
        busy = ("listen" if s["listening"] else "talk" if now < self.talk_until
                else "think" if s["heard"] and not s["reply"] and now < s["until"]
                else self.feeling if now < self.feel_until
                else "work" if any(state in ("working", "running") for _, state in self.rows) else None)
        if busy:
            self.busy_at = now
        return busy or ("sleep" if now - self.busy_at > 240 else "idle")

    def stroll(self, now, step):
        """Now and then, with nothing going on, it walks along the bottom right of the screen and back."""
        if self.stroll_to is None and now > self.stroll_at and self.moved == [0, 0]:  # not once you have placed it
            reach = 0.22 * (self.area[2] - self.area[0])
            self.stroll_to = 0 if self.away > reach / 2 else reach * (0.6 + 0.4 * self.yak.rand())
        if self.stroll_to is None:
            return "idle"
        self.yak.dir = -1 if self.stroll_to > self.away else 1
        self.away -= self.yak.stride(self.painter.width) * step
        if (self.stroll_to - self.away) * self.yak.dir >= 0:
            self.stroll_to, self.stroll_at, self.yak.dir = None, now + 35 + 35 * self.yak.rand(), -1
        return "walk"

    def paint_yak(self, now):
        step, self.last = min(0.1, now - self.last), now
        state = self.state_of(now)
        if state == "idle":
            state = self.stroll(now, step)
        else:  # it stops where it is and looks at the middle of the screen
            self.stroll_to, self.yak.dir = None, -1
            self.stroll_at = max(self.stroll_at, now + 12)
        self.yak.set(state)
        self.yak.step(step)
        (w, h), (_, _, right, bottom) = self.painter.size, self.area
        picture = self.painter.paint(self.yak)
        x, y = self.place(right - w + round(14 * self.scale - self.away), bottom - h, w, h)
        self.pet_window.show(picture, x, y, self.alpha)
        self.drag(picture, x, y)

    def place(self, x, y, w, h):
        """Where the owner left it, never under the taskbar or off the screen."""
        left, top, right, bottom = self.area
        return (max(left, min(right - w + round(14 * self.scale), x + self.moved[0])),
                max(top, min(bottom - h, y + self.moved[1])))

    def drag(self, picture, x, y):
        """Clicks pass through everywhere except on the yak itself, where it can be picked up."""
        px, py = self.root.winfo_pointerxy()
        dx, dy = int(px - x), int(py - y)
        over = 0 <= dx < picture.width and 0 <= dy < picture.height and picture.getpixel((dx, dy))[3] > 40
        down = self.button_down()
        if down and not self.was_down and over:
            self.grab = px - self.moved[0], py - self.moved[1]
        elif not down and self.grab:
            self.grab = None
            appstate.home().mkdir(parents=True, exist_ok=True)
            write_json(appstate.home() / "yak-place.json", {"moved": self.moved})
        if self.grab:
            self.moved = [px - self.grab[0], py - self.grab[1]]
        self.was_down = down
        solid = getattr(self.pet_window, "solid", None)
        if solid:
            solid(bool(over or self.grab))

    def paint_bubble(self, now, step):
        s = self.state
        kind = "listening" if s["listening"] else None
        if not kind and now < max(s["until"], self.talk_until):
            kind = "reply" if s["reply"] else "thinking" if s["heard"] else None
        if kind:
            self.words = kind, s["reply"], s["heard"]
        # a spring: it pops up a little past its size, then settles
        for _ in range(4):
            self.pop_v += ((1 if kind else 0) - self.pop) * 420 * step / 4 - self.pop_v * min(1, 30 * step / 4)
            self.pop += self.pop_v * step / 4
        if not self.words or (not kind and self.pop < 0.02):
            self.words = None
            return self.bubble_window.hide()
        picture = bubble.draw(*self.words, now, self.scale)
        size = 0.86 + 0.14 * self.pop
        if abs(size - 1) > 0.004:
            picture = picture.resize((round(picture.width * size), round(picture.height * size)))
        pad, (_, _, right, bottom) = bubble.PAD * self.scale * size, self.area
        x = max(self.area[0], min(right - picture.width + pad, right - self.away + self.moved[0] - 20 * self.scale - picture.width + pad))
        y = bottom + self.moved[1] - 246 * self.scale - picture.height + pad + 14 * self.scale * (1 - self.pop)
        self.bubble_window.show(picture, x, max(y, self.area[1]), min(1, max(0, self.pop)))

    def draw(self):
        while not self.events.empty():
            change = self.events.get()
            if "draw" in change:
                ink.draw(self.canvas, change.pop("draw"), self.root)
                continue
            if "point" in change:  # where Yak is about to click
                self.goal, self.goal_until = change.pop("point"), time.time() + 2.5
                continue
            if change.get("listening"):
                change.update(heard="", reply="")
            if change.get("reply"):
                self.talk_until = time.time() + min(12, 1 + len(change["reply"]) / 15)
            self.state.update(change, until=time.time() + 8)
        now = time.time()
        if now - self.read_at > 0.5:
            self.rows, self.read_at = agents(self.app), now
            self.watch()
        step = min(0.1, now - self.last)
        self.paint_yak(now)
        self.paint_bubble(now, step)
        self.paint_cursors(now)
        self.root.after(max(5, 33 - round((time.time() - now) * 1000)), self.draw)

    def run(self):
        self.draw()
        self.root.mainloop()
