"""Above every window, click-through: the yak pet with a speech bubble, and one labelled cursor per
busy agent. The cursors show activity; agents do not move the real mouse. The pet speaks up on its
own only while you are in another window."""
import math, queue, time

from . import config, ink, pet, scheduler

CLEAR = "#010203"  # this colour is see-through
CELL = 7  # pixels between the yak's dots
COLORS = ("#4c9dff", "#35d07f", "#ffb020", "#c084fc", "#f87171", "#22d3ee")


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
        self.pose, self.shown, self.said = None, [], None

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
        if lines and not self.state["listening"] and not self.in_yak():
            line = " ".join(lines[:3])
            self.post(heard="", reply=line)
            self.say(line)

    def yak(self, now, mood):
        """Move the yak's dots. Each is made once; after that only what changed is touched."""
        c, x0, y0 = self.canvas, self.w - CELL * (pet.WIDTH + 2), self.h - CELL * pet.HEIGHT - 60
        self.pose = pet.ease(self.pose, pet.pose(now, mood))
        for i, (x, y, size, color) in enumerate(pet.dots(now, held=self.pose)):
            half = round(size * CELL - 1) / 2 if size > 0.15 else 0
            left, top = round(x0 + x * CELL - half), round(y0 + y * CELL - half)
            box = (left, top, left + 2 * half, top + 2 * half) if half else (-9, -9, -9, -9)
            if i == len(self.shown):
                self.shown.append((c.create_oval(box, fill=color, outline=color), box, color))
                continue
            item, old_box, old_color = self.shown[i]
            if box != old_box:
                c.coords(item, *box)
            if color != old_color:
                c.itemconfig(item, fill=color, outline=color)
            self.shown[i] = (item, box, color)

    def bubble(self, said):
        c, self.said = self.canvas, said
        c.delete("bubble")
        if not said:
            return
        right, middle = self.w - CELL * (pet.WIDTH + 2) - 62, self.h - CELL * pet.HEIGHT + 10
        text = c.create_text(right, middle, text=said, anchor="e", width=400, fill="#fff3e2",
                             font=("Segoe UI", 12), tags="bubble")
        x0, y0, x1, y1 = c.bbox(text)
        x0, y0, x1, y1 = x0 - 16, y0 - 11, x1 + 16, y1 + 11
        points = []  # a doubled point keeps the sides straight; a single one is rounded off
        for x, y, ax, ay, bx, by in ((x0, y0, 0, 14, 14, 0), (x1, y0, -14, 0, 0, 14),
                                     (x1, y1, 0, -14, -14, 0), (x0, y1, 14, 0, 0, -14)):
            points += [x + ax, y + ay] * 2 + [x, y] + [x + bx, y + by] * 2
        look = {"fill": "#2b1329", "outline": "#c65c34", "tags": "bubble"}
        c.tag_lower(c.create_polygon(points, smooth=True, **look), text)
        # dots leading to the yak; while it listens, the sound waves are there instead
        for x, r in () if self.state["listening"] else ((x1 + 9, 4), (x1 + 19, 2.5)):
            c.create_oval(x - r, middle - r, x + r, middle + r, **look)

    def draw(self):
        while not self.events.empty():
            change = self.events.get()
            if "draw" in change:
                ink.draw(self.canvas, change.pop("draw"), self.root)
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
        c, s = self.canvas, self.state
        mood = ("listening" if s["listening"] else "talking" if now < self.talk_until
                else "thinking" if s["heard"] and not s["reply"] else "idle")
        self.yak(now, mood)
        said = ""
        if s["listening"] or now < max(s["until"], self.talk_until):
            said = "Listening…" if s["listening"] else s["reply"][-220:] or s["heard"][:120]
        if said != self.said:
            self.bubble(said)
        c.delete("agent")
        c.delete("me")
        if s["listening"] or now < self.talk_until:  # Yak's own cursor, beside yours
            px, py = self.root.winfo_pointerxy()
            x, y = px + 26, py + 22
            c.create_polygon(x, y, x, y + 20, x + 5, y + 15, x + 9, y + 23, x + 13, y + 21, x + 9, y + 14,
                             x + 15, y + 14, fill="#ff9457", outline="white", tags="me")
            c.create_text(x + 24, y + 22, text="Yak", anchor="w", fill="#ff9457", font=("Segoe UI", 10, "bold"), tags="me")
        for i, (label, state) in enumerate(self.rows[:6]):
            color = "#ffb020" if state == "waiting" else COLORS[i % len(COLORS)]
            x = self.w - 260 + 14 * math.sin(now * 2 + i)
            y = 90 + i * 56 + 8 * math.cos(now * 3 + i)
            c.create_polygon(x, y, x, y + 20, x + 5, y + 15, x + 9, y + 23, x + 13, y + 21, x + 9, y + 14,
                             x + 15, y + 14, fill=color, outline="white", tags="agent")
            text = c.create_text(x + 24, y + 22, text=f"{label[:28]} · {state}", anchor="w", fill="white",
                                 font=("Segoe UI", 9), tags="agent")
            c.tag_lower(c.create_rectangle(c.bbox(text), fill="#1b1d25", outline=color, tags="agent"), text)
        self.root.after(33, self.draw)

    def run(self):
        self.draw()
        self.root.mainloop()
