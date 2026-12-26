import time

from gm import front, setup, ui


class Warm:
    def __init__(self, reply):
        self.reply, self.asked = reply, []

    def ask(self, text, on_text):
        self.asked.append(text)
        return self.reply


def wait(check):
    for _ in range(200):
        if check():
            return True
        time.sleep(0.02)
    return False


def test_talk_is_answered_at_once_and_work_goes_to_the_lead(tmp_path, monkeypatch):
    setup.init(tmp_path / "game")
    app = ui.App(tmp_path / "game")
    runner = app.store.runners[app.act("new_session", {"game": "Pony"})["id"]]
    handed = []
    monkeypatch.setattr(runner, "queue", handed.append)
    texts = lambda: [e["text"] for e in runner.meta["events"]]
    app.store.front = front.Front(app, Warm("Two workers are on it."))
    runner.send("how is it going?")
    assert wait(lambda: "Two workers are on it." in texts()) and not handed
    app.store.front = front.Front(app, Warm("TASK"))
    runner.send("fix the saddle")
    assert wait(lambda: handed == ["fix the saddle"]) and any(t.startswith("On it") for t in texts())
