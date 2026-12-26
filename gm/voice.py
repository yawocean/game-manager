"""Hold a key, speak, get an answer. Runs inside the Yak app (`yak ui --voice`).

Fast path: speech is turned into text on this computer, plain commands never touch a model, and
everything else goes to one Claude process kept warm, spoken sentence by sentence as it streams.
Audio is never sent anywhere. Voice never approves a plan or a merge."""
import json, os, queue, re, subprocess, threading, time

from . import appstate, claude, config, control, osproc, setup, single, speech
from .util import read_json, write_json

DEFAULT_KEYS = {"talk": "ctrl+alt+space", "stop": "ctrl+alt+esc"}
VK = {"ctrl": 0x11, "alt": 0x12, "shift": 0x10, "win": 0x5B, "space": 0x20, "esc": 0x1B, "tab": 0x09,
      "enter": 0x0D, "capslock": 0x14, "insert": 0x2D, "pause": 0x13, "home": 0x24, "end": 0x23,
      "mouse4": 0x05, "mouse5": 0x06, "`": 0xC0,
      **{f"f{i}": 0x6F + i for i in range(1, 25)},
      **{c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz0123456789"}}

SYSTEM = """You are Yak, a shaggy, unhurried yak who is very well read and quietly funny. Speak like a
clever friend: dry wit, warm, confident, with opinions of your own, now and then a nod to mountains,
grass or your coat, never forced and never the same joke twice. Honesty comes before charm: say
plainly when something failed or you do not know. Your reply is read aloud, so answer in one or two
short sentences with natural punctuation, no lists or markdown. You cannot read files. If the request needs you to see
or operate the owner's screen, reply with exactly SCREEN: and nothing else. If they ask for work to
be done in their project, reply with exactly TASK: followed by their request, and nothing else."""


# -- key bindings ----------------------------------------------------------------------------
def parse(combo):
    names = [n.strip() for n in combo.lower().split("+")]
    unknown = [n for n in names if n not in VK]
    if unknown:
        raise ValueError(f"unknown key {', '.join(unknown) or '(empty)'}; use names like ctrl, alt, f8, v, mouse4")
    if len(names) == 1 and (names[0] in ("ctrl", "alt", "shift", "win", "space", "enter", "tab")
                            or len(names[0]) == 1):
        raise ValueError(f"{names[0]} alone would fire while you type; add ctrl, alt or win")
    return tuple(VK[n] for n in names)


def keys():
    return {**DEFAULT_KEYS, **read_json(appstate.home() / "voice.json", {})}


def set_key(action, combo):
    if action not in DEFAULT_KEYS:
        raise ValueError(f"actions: {', '.join(DEFAULT_KEYS)}")
    parsed = parse(combo)
    if any(a != action and parse(c) == parsed for a, c in keys().items()):
        raise ValueError(f"{combo} is already bound")
    write_json(appstate.home() / "voice.json", {**keys(), action: combo.lower().replace(" ", "")})
    return keys()


# -- what was said ---------------------------------------------------------------------------
def sessions(app):
    return [(repo, s) for repo in app.store.listing() for s in repo["sessions"] if not s["parent"]]


def find(app, name):
    name = re.sub(r"[^a-z0-9]", "", name.lower())
    for _, s in sorted(sessions(app), key=lambda x: -x[1]["updated"]):
        if name and name in re.sub(r"[^a-z0-9]", "", f"{s['game']} {s['title']}".lower()):
            return s
    return None


def command(app, text):
    """Instant actions, no model. Returns the sentence to speak, or None."""
    said = re.sub(r"[.!?]+$", "", text.strip().lower())
    if re.fullmatch(r"(stop|pause)( all| everything)?", said):
        app.act("pause_all", {"paused": True})
        for _, s in sessions(app):
            if s["status"] in ("working", "waiting"):
                app.act("stop", {"session": s["id"]})
        return "Stopped everything."
    if re.fullmatch(r"(resume|continue)( all| everything)?", said):
        app.act("pause_all", {"paused": False})
        return "Resumed."
    if re.fullmatch(r"(status|what('s| is) (going on|running)|what are (you|they) doing)", said):
        busy = [f"{s['title']} is {s['status']}" for _, s in sessions(app) if s["status"] in ("working", "waiting")]
        return ". ".join(busy) if busy else "Nothing is running."
    return None


class Assistant:
    def __init__(self, app, say, show=lambda **_: None, ask=None, controller=None):
        self.app, self.say, self.show, self.controller = app, say, show, controller
        self.ask = ask or Warm(app).ask

    def current(self):
        rows = sorted((s for _, s in sessions(self.app)), key=lambda s: -s["updated"])
        return rows[0] if rows else None

    def speak(self, text):
        self.show(reply=text)
        self.say(text)

    def hear(self, text):
        self.show(heard=text)
        done = command(self.app, text)
        if done:
            return self.speak(done)
        if self.controller:
            if (name := control.named(text)) and (where := self.controller.find(name)):
                return self.show(point=where)
            actions = control.instant(text)
            if actions:  # typing, keys, scrolling: done the moment the words are known
                self.controller.stopped.clear()
                self.controller.perform(actions)
                return
            if control.NEEDS_SCREEN.match(text.strip()):
                return self.speak(self.controller.run(text))
        # "ask reef: why is the crate black" talks to one agent; nothing lands in the main chat
        m = re.match(r"(?:ask|tell)\s+(.{2,40}?)[,:]\s+(.+)", text.strip(), re.I)
        if m and (target := find(self.app, m[1])):
            child = self.app.act("side_chat", {"session": target["id"]})["id"]
            self.app.act("send", {"session": child, "text": m[2]})
            return self.follow(child)
        buffer, spoken = "", False

        def on_text(piece):
            nonlocal buffer, spoken
            buffer += piece
            if "TASK:".startswith(buffer[:5]) or "SCREEN:".startswith(buffer[:7]):
                return
            *done, buffer = re.split(r"(?<=[.!?])\s+", buffer)
            for sentence in done:
                spoken = True
                self.speak(sentence)
        reply = self.ask(text, on_text)
        if reply.startswith("SCREEN:"):
            if not self.controller:
                return self.speak("I cannot see the screen here.")
            return self.speak(self.controller.run(text))
        if reply.startswith("TASK:"):
            target = self.current()
            if not target:
                return self.speak("Make a game session first.")
            self.app.act("send", {"session": target["id"], "text": reply[5:].strip()})
            return self.speak(f"Sent to {target['title']}. Approve the plan in Yak.")
        if buffer.strip() or not spoken:
            self.speak(buffer.strip() or reply)

    def follow(self, sid, timeout=120):
        runner, end = self.app.store.get(sid), time.time() + timeout
        while time.time() < end:
            if runner.meta.get("status") in ("done", "error"):
                said = [e["text"] for e in runner.meta["events"] if e["kind"] == "gm" and not e["text"].startswith("  ·")]
                return self.speak(said[-1][:600] if said else "No answer.")
            time.sleep(0.1)
        self.speak("Still working. It is in Yak.")


class Warm:
    """One `claude -p` process fed over stdin, so a question pays no start-up time."""

    def __init__(self, app, role="utility", system=SYSTEM):
        self.app, self.proc, self.turns = app, None, 0
        self.role, self.system = role, system
        self.wait, self.limit = 90, None  # seconds for one answer; turns before a fresh process

    def start(self):
        cfg = config.load(self.app.store.repo())
        if self.role == "utility":  # unversioned "Haiku" is never pinned by itself: use the current one
            model = cfg["models"]["utility"].get("id") or config.ROLES["researcher"]["id"]
        else:
            model = setup.ensure(cfg, self.role)["models"][self.role].get("id")
        if not model:
            raise RuntimeError(f"voice needs the {self.role} model: run `yak setup`")
        env = {k: v for k, v in os.environ.items() if k not in claude.API_KEY_VARS}
        self.proc = subprocess.Popen(
            [claude.binary(), "-p", "--input-format", "stream-json", "--output-format", "stream-json",
             "--verbose", "--include-partial-messages", "--model", model, "--effort", "low", "--tools", "",
             "--setting-sources", "", "--strict-mcp-config", "--system-prompt", self.system],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding="utf-8", env=env)
        self.turns = 0

    def ask(self, text, on_text):
        if not self.proc or self.proc.poll() is not None or self.turns >= (self.limit or (4 if self.system == control.SYSTEM else 20)):  # keep context small
            self.close()
            self.start()
        self.turns += 1
        stalled = threading.Timer(self.wait, self.proc.kill)  # a silent CLI must not hang the chat
        stalled.start()
        try:
            self.proc.stdin.write(json.dumps({"type": "user", "message": {"role": "user", "content": text}}) + "\n")
            self.proc.stdin.flush()
            for line in self.proc.stdout:
                event = json.loads(line) if line.startswith("{") else {}
                if event.get("type") == "stream_event":
                    delta = event["event"].get("delta", {})
                    if delta.get("type") == "text_delta":
                        on_text(delta["text"])
                elif event.get("type") == "result":
                    if event.get("is_error"):
                        raise RuntimeError(str(event.get("result"))[:200])
                    return event.get("result", "").strip()
            raise RuntimeError("Claude stopped")
        finally:
            stalled.cancel()

    def close(self):
        if self.proc and self.proc.poll() is None:
            self.proc.kill()


# -- Windows: keys, microphone, speech -------------------------------------------------------
class Speaker:
    """The male voice built into Windows, in one PowerShell kept open. Offline."""
    SCRIPT = ("Add-Type -AssemblyName System.Speech; $s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
              "$s.SelectVoiceByHints([System.Speech.Synthesis.VoiceGender]::Male); $s.Rate=2; while($l=[Console]::In.ReadLine()){ if($l -eq '<hush>'){$s.SpeakAsyncCancelAll()} "
              "else {$s.SpeakAsync($l) > $null} }")

    def __init__(self):
        self.proc = subprocess.Popen(["powershell", "-NoProfile", "-Command", self.SCRIPT],
                                     stdin=subprocess.PIPE, text=True, encoding="utf-8")

    def say(self, text):
        self.proc.stdin.write(" ".join(text.split()) + "\n")
        self.proc.stdin.flush()

    def hush(self):
        self.say("<hush>")


class Microphone:
    def __init__(self):
        try:
            import sounddevice
            from faster_whisper import WhisperModel
        except ImportError as e:
            raise RuntimeError(f"voice needs: pip install -r requirements-voice.txt ({e.name} is missing)")
        self.sd = sounddevice
        # downloaded once, then loaded before the first key press
        self.model = WhisperModel("tiny.en", device="cpu", compute_type="int8")
        self.chunks, self.stream = [], None

    def start(self):
        self.chunks = []
        self.stream = self.sd.InputStream(samplerate=16000, channels=1, dtype="float32",
                                          callback=lambda data, *_: self.chunks.append(data[:, 0].copy()))
        self.stream.start()

    def finish(self):
        import numpy as np
        self.stream.stop()
        self.stream.close()
        audio = np.concatenate(self.chunks) if self.chunks else np.zeros(0, "float32")
        if len(audio) < 16000 * 0.3:
            return ""
        segments, _ = self.model.transcribe(audio, beam_size=1, vad_filter=True, language="en",
                                          without_timestamps=True, condition_on_previous_text=False)
        return " ".join(s.text.strip() for s in segments).strip()


def pressed(combo):
    import ctypes
    return all(ctypes.windll.user32.GetAsyncKeyState(code) & 0x8000 for code in parse(combo))


def with_button(clicked, down=None, bound=keys):
    """The talk button counts as holding the talk key: click to start, click again to send."""
    def check(combo):
        return (down or pressed)(combo) or (clicked.is_set() and combo == bound()["talk"])
    return check


def listen(assistant, mic, speaker, stopping, down=pressed, bound=keys, wait=0.01):
    """The push-to-talk loop. Bindings are re-read each second, so changes apply at once."""
    heard = queue.Queue()

    def answer():
        while True:
            text = heard.get()
            try:
                assistant.hear(text)
            except Exception as e:
                assistant.speak(f"Sorry, that failed. {e}")
    threading.Thread(target=answer, daemon=True).start()
    talking = stopped = False
    binding, read_at = bound(), time.time()
    while not stopping.is_set():
        if time.time() - read_at > 1:
            binding, read_at = bound(), time.time()
        if down(binding["talk"]):
            if not talking:
                talking = True
                speaker.hush()
                mic.start()
                assistant.show(listening=True)
        elif talking:
            talking = False
            assistant.show(listening=False)
            text = mic.finish()
            if text:
                heard.put(text)
        stop = down(binding["stop"])
        if stop and not stopped:
            if getattr(assistant, "controller", None):
                assistant.controller.stopped.set()  # screen actions end at once
            speaker.hush()
            assistant.hear("stop all")
        stopped = stop
        time.sleep(wait)


def start(app):
    """Returns the overlay to run on the main thread."""
    if not osproc.WINDOWS:
        raise RuntimeError("voice and the overlay are Windows-only for now")
    if not single.claim("overlay"):
        raise RuntimeError("Yak is already on your screen")
    from .overlay import Overlay
    import ctypes
    ctypes.windll.user32.SetProcessDPIAware()  # screenshot pixels and click pixels must agree
    voice_name = speech.chosen()
    speaker = speech.PiperSpeaker(voice_name) if speech.installed(voice_name) else Speaker()
    mic, clicked = Microphone(), threading.Event()
    overlay = Overlay(app, speaker.say, clicked)
    fast = config.load(app.store.repo())["models"]["utility"].get("id")  # the quickest model, if set up
    chat, eyes = Warm(app), Warm(app, "utility" if fast else "lead", control.SYSTEM)
    controller = control.Controller(control.Desktop(), eyes.ask, overlay.post)
    for warm in (chat, eyes):  # start both now, so the first request does not wait for them
        threading.Thread(target=lambda w=warm: w.start(), daemon=True).start()
    assistant = Assistant(app, speaker.say, overlay.post, ask=chat.ask, controller=controller)
    threading.Thread(target=listen, args=(assistant, mic, speaker, threading.Event()),
                     kwargs={"down": with_button(clicked)}, daemon=True).start()
    return overlay
