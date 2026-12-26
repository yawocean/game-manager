"""Loops: the repeating procedures a game's brain has worked out, as cards and wires. Each brain
keeps its own in loops.json next to its wiki pages."""
import re

from . import brain
from .util import read_json, write_json


def card(cid, title, blurb, steps, x, y, outs=("next",)):
    return {"id": cid, "title": title, "blurb": blurb, "steps": list(steps), "x": x, "y": y, "outs": list(outs)}


def starter():
    """The loop this workspace really runs, explained simply."""
    nodes = [
        card("plan", "Plan", "Decide what to make and how we will know it is right.",
             ["Turn your request into small tasks", "Say which files each task may touch",
              "Write the pass rules before anyone starts"], 40, 60),
        card("build", "Build", "Workers make their pieces side by side, each in its own copy.",
             ["Each worker gets a private copy of the project", "They edit only their own files",
              "Finished pieces are combined"], 340, 60),
        card("proof", "Prove", "A machine checks the result. Saying it works does not count.",
             ["Export the model in Blender", "Run the required checks", "Render a preview and sign a proof packet"],
             640, 60, ("pass", "fail")),
        card("ship", "Ship", "Good work joins the game, after your yes.",
             ["Review the proof", "Ask you when it is a creative choice", "Merge one at a time"], 940, 30),
        card("learn", "Learn", "A mistake gets a guard so it cannot happen again.",
             ["Record what failed", "Add a test, rule or recipe", "Check the guard catches it"], 640, 320),
    ]
    edges = [["plan", "next", "build"], ["build", "next", "proof"], ["proof", "pass", "ship"],
             ["proof", "fail", "learn"], ["learn", "next", "plan"]]
    return {"id": "make-an-asset", "title": "Make an asset", "nodes": nodes, "edges": edges}


def clean(loop):
    """Only the known shape is stored; anything else is refused."""
    lid = str(loop.get("id") or brain.slug(str(loop.get("title") or "")))
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,59}", lid):
        raise ValueError("bad loop name")
    nodes = []
    for n in loop.get("nodes", [])[:80]:
        if not re.fullmatch(r"[a-z0-9-]{1,40}", str(n.get("id", ""))):
            raise ValueError("bad card id")
        nodes.append({**card(n["id"], str(n.get("title", ""))[:80], str(n.get("blurb", ""))[:240],
                             [str(s)[:300] for s in n.get("steps", [])][:30],
                             max(0, min(6000, int(n.get("x", 0)))), max(0, min(4000, int(n.get("y", 0)))),
                             [str(o)[:20] for o in n.get("outs", ["next"])][:6]),
                      "request": str(n.get("request", ""))[:2000]})
    ports = {n["id"]: n["outs"] for n in nodes}
    edges = [list(e) for e in dict.fromkeys(tuple(map(str, e)) for e in loop.get("edges", []))
             if len(e) == 3 and e[0] in ports and e[1] in ports[e[0]] and e[2] in ports]
    return {"id": lid, "title": str(loop.get("title") or lid)[:80], "nodes": nodes, "edges": edges}


def load(repo):
    saved = read_json(brain.root(repo) / "loops.json", None)
    return saved if saved else [starter()]


def save(repo, loop):
    loop = clean(loop)
    loops = [other for other in load(repo) if other["id"] != loop["id"]] + [loop]
    brain.root(repo).mkdir(parents=True, exist_ok=True)
    write_json(brain.root(repo) / "loops.json", loops)
    return loop


def brief(loop, node):
    """What the Lead is asked when the owner types a new step."""
    before = [n["title"] for n in loop["nodes"] if [n["id"], node["id"]] in [[e[0], e[2]] for e in loop["edges"]]]
    after = [n["title"] for n in loop["nodes"] if [node["id"], n["id"]] in [[e[0], e[2]] for e in loop["edges"]]]
    return (f"Add a step to the loop \"{loop['title']}\" and assign a worker to build it.\n"
            f"It comes after: {', '.join(before) or 'nothing'}. It leads to: {', '.join(after) or 'nothing'}.\n"
            f"What I want, in my words: {node['request']}")
