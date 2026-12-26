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


def test_each_session_has_its_own_desk_that_knows_its_work(tmp_path):
    from gm import config
    from gm.util import write_json
    setup.init(tmp_path / "game")
    app = ui.App(tmp_path / "game")
    a, b = (app.store.runners[app.act("new_session", {"game": g})["id"]] for g in ("Pony", "Reef"))
    write_json(config.load(tmp_path / "game").state / "plans" / "j-1.json", {"tasks": [
        {"id": "saddle", "role": "fixer", "brief": "Fix the saddle.\n\ntechnical", "owned_paths": ["assets/pony/x"]}]})
    desk = front.Front(app)
    assert desk.desk(a.meta["id"])[0] is not desk.desk(b.meta["id"])[0]
    assert desk.desk(a.meta["id"]) is desk.desk(a.meta["id"])
    said = desk.context(a)
    assert "Fix the saddle." in said and "project pony" in said and "Latest commits" in said
