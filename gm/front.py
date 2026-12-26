"""The front desk: a small model kept running, so the owner gets an answer in seconds while the Lead
and workers carry on. It can only talk. Anything that needs work goes to the Lead."""
import threading

from . import config, scheduler, voice

SYSTEM = """You are Yak, the owner's assistant at the front desk. You cannot read files, run anything
or change anything. You get the recent chat and what the workers are doing, then the owner's new
message. If you can answer it truthfully from those (small talk, what is happening, who is doing
what, how to use Yak), answer in at most four short plain sentences. Otherwise, and for any request
to make, fix, check, look up or change something, reply with exactly TASK and nothing else. Never
claim work is done unless the chat says so. If unsure, reply TASK."""


class Front:
    def __init__(self, app, warm=None):
        self.warm = warm or voice.Warm(app, "utility", SYSTEM)
        self.lock = threading.Lock()

    def start(self):
        try:
            with self.lock:
                self.warm.start()
        except Exception as e:  # without it, messages simply go straight to the Lead
            print(f"front desk off: {e}", flush=True)

    def context(self, runner):
        said = [f"{'owner' if e['kind'] == 'you' else 'yak'}: {e['text'][:300]}" for e in list(runner.meta["events"])
                if e["kind"] in ("you", "gm") and not e["text"].startswith("  ")][-10:]
        try:
            jobs = scheduler.from_config(config.load(runner.meta["repo"])).snapshot()["jobs"]
            work = [f"{name}: {j.get('state')}" for name, j in list(jobs.items())[-8:]]
        except (OSError, ValueError):
            work = []
        lead = "the Lead is working on an earlier request" if runner.busy else "the Lead is free"
        return "Recent chat:\n" + "\n".join(said) + f"\nWorkers ({lead}):\n" + ("\n".join(work) or "none")

    def answer(self, runner, text):
        """What to say now, or None when the Lead has to take it."""
        try:
            with self.lock:
                reply = self.warm.ask(f"{self.context(runner)}\n\nOwner's new message:\n{text}", lambda piece: None)
        except Exception as e:
            print(f"front desk: {e}", flush=True)
            return None
        reply = (reply or "").strip()
        return None if not reply or reply.upper().startswith("TASK") else reply
