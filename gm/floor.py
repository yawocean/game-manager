"""Who is on the office floor right now and what each one is doing: the Lead, game sessions, side
chats and workers. Read-only, no model calls; everything shown comes from session events, plans,
the scheduler and what workers logged."""
import json, os, re, time

from . import config, reports, scheduler
from .util import read_json

ACTIVE = ("queued", "granted", "running")
LEAVES = 300        # seconds a finished worker stays at its desk
RECENT = 86400      # side chats and scheduled runs go home after a day
MAIL = 60           # seconds a message stays news
WORKSHOP = "workshop"
STATION = {"Read": "shelf", "Write": "shelf", "Edit": "shelf", "Glob": "shelf", "Grep": "shelf", "NotebookEdit": "shelf",
           "Bash": "terminal", "WebFetch": "web", "WebSearch": "web", "TodoWrite": "board", "Plan": "board", "Proof": "board"}


def words(text, most=280):
    text = " ".join(text.split())
    return text if len(text) <= most else text[:most - 1] + "…"


def last_event(path):
    """The last whole line a worker logged; reads only the end of the file."""
    try:
        with open(path, "rb") as f:
            f.seek(max(0, os.fstat(f.fileno()).st_size - 4096))
            lines = f.read().splitlines()
    except OSError:
        return {}
    for line in reversed(lines):
        try:
            return json.loads(line)
        except ValueError:  # half written, or cut by the seek
            continue
    return {}


def session_tool(events):
    """What a busy session is doing: its last tool line, or the engine step it reported."""
    text = events[-1]["text"] if events else ""
    m = re.match(r"  · (\w+) ?(.*)", text)
    if m and m[1][0].isupper():
        return m[1], m[2]
    if text.startswith("  ["):
        return "Plan", ""
    if text.startswith("proving"):
        return "Proof", ""
    return "", ""


def sessions(store, repo, now):
    out, mail = [], []
    for r in list(store.runners.values()):
        m = r.meta
        status = r.status()
        side = bool(m.get("parent"))
        parent = store.runners.get(m.get("parent"))  # a side chat sits in the room of the game it is about
        if m["repo"] != repo or ((side or m.get("scheduled")) and status not in ("working", "waiting")
                                 and now - m["updated"] > RECENT):
            continue
        events = list(m["events"])
        said = [e["text"] for e in events if e["kind"] in ("gm", "ask") and not e["text"].startswith("  ")]
        asked = [e["text"] for e in events if e["kind"] == "you"]
        tool, target = session_tool(events) if status == "working" else ("", "")
        me = "s:" + m["id"]
        out.append({"id": me, "kind": "side" if side else "session", "name": m["title"], "role": "side chat" if side else "Lead session",
                    "room": m.get("game") or (parent and parent.meta.get("game")) or WORKSHOP, "status": status, "tool": tool, "target": words(target, 90),
                    "says": words(said[-1]) if said else "", "asked": words(asked[-1], 160) if asked else "",
                    "question": r.question or "", "session": m["id"], "branch": m.get("agent") or "", "updated": m["updated"]})
        for i, e in enumerate(events):
            if now - e.get("t", 0) > MAIL:
                continue
            note = e["text"].startswith("  · passed to the Lead")
            pair = ("owner", me) if e["kind"] == "you" else (me, "owner") if e["kind"] == "ask" else (me, "s:" + m["parent"]) if note and side else None
            if pair:
                mail.append({"id": f"{me}:{i}", "from": pair[0], "to": pair[1], "t": e["t"], "text": words(e["text"], 90)})
    return out, mail


def workers(cfg, snap, store, now):
    """Tasks in flight or just finished. A plan that never started, or ended long ago, has nobody at a desk."""
    owner = {b: "s:" + r.meta["id"] for r in list(store.runners.values()) if r.harness for b in r.harness.jobs}
    events, out, mail = {}, [], []
    order = lambda item: int(item[0].rsplit("~", 1)[-1]) if "~" in item[0] else 0
    attempts = {j["branch"]: (jid, j) for jid, j in sorted(snap["jobs"].items(), key=order)}
    for i, e in enumerate(snap["events"]):
        events.setdefault(e["job"], []).append((i, e))
    for path in (cfg.state / "plans").glob("*.json"):
        tasks = read_json(path)["tasks"]
        jobs = {t["id"]: attempts.get(f"gm/{path.stem}/{t['id']}", (None, None))[1] for t in tasks}
        live = any(j and j["state"] in ACTIVE for j in jobs.values())
        for t in tasks:
            key, job = f"{path.stem}/{t['id']}", jobs[t["id"]]
            state = job["state"] if job else "planned"
            log = events.get(attempts.get(f"gm/{key}", (key, None))[0], [])
            since = log[-1][1]["t"] if log else 0
            branch = f"gm/{key}"
            report, pictures = reports.text(cfg, branch), reports.shots(cfg, branch)
            stays = RECENT if report else LEAVES  # one with something to show waits a day to be read
            if state == "stopped" or not (live if state == "planned" else state in ACTIVE or now - since < stays):
                continue  # one the owner fired leaves at once
            last = last_event(cfg.state / "guests" / path.stem / t["id"] / "artifacts" / "events.jsonl") if state == "running" else {}
            games = [p.split("/")[1] for p in t.get("owned_paths", []) if p.startswith("assets/") and p.count("/") > 1]
            why = next((e["why"] for _, e in reversed(log) if e.get("why") not in (None, "exit")), "")
            me = "w:" + branch
            out.append({"id": me, "kind": "worker", "name": t["id"], "role": t.get("role") or "worker", "room": games[0] if games else WORKSHOP,
                        "status": {"running": "working", "done": "done"}.get(state, "queued" if state in ("planned", "queued", "granted") else "error"),
                        "tool": str(last.get("tool", "")), "target": words(str(last.get("target", "")), 90), "says": words(why),
                        "asked": words(t.get("brief", "").strip().split("\n\n")[0], 600), "question": "", "session": owner.get(branch, "")[2:], "branch": branch,
                        "updated": max(since, last.get("t", 0)), "state": state, "report": report, "shots": pictures})
            for i, e in log:  # the brief goes out with the desk, the result comes back
                if now - e["t"] < MAIL and e["kind"] in ("granted", "done", "failed"):
                    pair = ("boss", me) if e["kind"] == "granted" else (me, "boss")
                    mail.append({"id": f"{key}:{i}", "from": pair[0], "to": pair[1], "t": e["t"], "text": e["kind"]})
    return out, mail


def build(store, repo):
    now = time.time()
    cfg = config.load(repo)
    snap = scheduler.from_config(cfg).snapshot()
    chats, mail = sessions(store, repo, now)
    hands, more = workers(cfg, snap, store, now)
    leads = sorted((s for s in chats if s["kind"] == "session"), key=lambda s: -s["updated"])
    boss = {}  # a worker answers to the session that sent it, else its game's, else the Lead
    for w in hands:
        w["session"] = w["session"] or next((s["session"] for s in leads if s["room"] == w["room"]), "")
        boss[w["id"]] = "s:" + w["session"] if w["session"] else "lead"
    for m in more:
        m["from"], m["to"] = (boss[m["to"]], m["to"]) if m["from"] == "boss" else (m["from"], boss[m["from"]])
    states = [s["status"] for s in leads]
    top = next((s for want in ("waiting", "working") for s in leads if s["status"] == want), leads[0] if leads else None)
    lead = {"id": "lead", "kind": "lead", "name": "Lead", "role": "runs the floor", "room": "", "tool": "", "target": "",
            "status": "waiting" if "waiting" in states else "working" if "working" in states or any(w["status"] == "working" for w in hands) else "idle",
            "says": top["says"] if top else "", "asked": top["asked"] if top else "", "question": top["question"] if top else "",
            "session": top["session"] if top else "", "about": top["name"] if top else "", "branch": "", "updated": top["updated"] if top else 0}
    people = [*sorted(chats, key=lambda s: (s["kind"] == "side", s["name"])), *sorted(hands, key=lambda w: w["branch"])][:48]
    for a in (lead, *people):
        a["station"] = STATION.get(a["tool"], "web" if "web" in a["tool"].lower() or "browser" in a["tool"].lower() else "") if a["status"] == "working" else ""
    rooms = []
    for key in sorted({a["room"] for a in people}, key=lambda k: (k == WORKSHOP, k)):
        mine = [a for a in people if a["room"] == key]
        rooms.append({"key": key, "name": key.replace("-", " ").title(), "people": len(mine)})
    return {"now": now, "paused": bool(snap["paused"]), "lead": lead, "rooms": rooms, "agents": people, "mail": sorted(mail + more, key=lambda m: m["t"])[-20:],
            "counts": {k: sum(a["status"] == s for a in people) for k, s in (("working", "working"), ("waiting", "waiting"), ("done", "done"), ("queued", "queued"), ("trouble", "error"))}}
