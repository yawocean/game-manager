import argparse, json, os, sys, time

from . import checks, config, contracts, engine, evidence, improve, merge, models, pool, review, scheduler, worktrees
from .util import read_json


def show(obj):
    print(json.dumps(obj, indent=2, default=str))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="gm", description="proof-driven agent workspace for Blender")
    ap.add_argument("--repo", default=".")
    ap.add_argument("--config", default=os.environ.get("GM_CONFIG"))
    sub = ap.add_subparsers(dest="cmd", required=True)

    def cmd(name, help, *args):
        p = sub.add_parser(name, help=help)
        for flags, kw in args:
            p.add_argument(*flags, **kw)

    a = lambda *f, **k: (f, k)
    cmd("plan", "validate a task graph", a("file"))
    cmd("dispatch", "run a plan in parallel worktrees, then integrate and prove",
        a("file"), a("--job", required=True), a("--recipe", required=True), a("--target", default="main"))
    cmd("run", "run a recipe (cached)", a("recipe"), a("--commit", default="HEAD"))
    cmd("dry-run", "show steps and cache key", a("recipe"), a("--commit", default="HEAD"))
    cmd("verify", "review a proof packet against a commit", a("packet"), a("commit"))
    cmd("evidence", "produce a proof packet", a("recipe"), a("--base", default="main"), a("--commit", default="HEAD"))
    cmd("accept", "owner: accept a recipe result for replay", a("recipe"), a("--commit", default="HEAD"))
    cmd("replay", "rerun an accepted recipe with model calls disabled", a("recipe"), a("--commit", default="HEAD"))
    cmd("models", "resolve requested model labels against the provider")
    cmd("agents", "write .claude/agents for models that resolve")
    cmd("status", "scheduler state")
    cmd("watchdog", "reconcile leases", a("--once", action="store_true"))
    cmd("pause", "Pause All")
    cmd("resume", "resume")
    cmd("stop", "stop one branch", a("branch"))
    cmd("takeover", "hold a branch for the owner", a("branch"), a("--release", action="store_true"))
    cmd("digest", "shipped / prevented / rules / exceptions")
    cmd("improve", "open failures, fix status, step timings")
    cmd("resolve", "close an incident with proof", a("id"), a("how", choices=["lint", "regression", "refactor", "recipe"]),
        a("--test"), a("--before"), a("--rule"), a("--recipe"))
    cmd("defer", "hand an incident to the owner", a("id"), a("--why", required=True))
    cmd("hook", "Claude Code hook entry", a("which", choices=["failure", "stop"]))
    cmd("init", "scaffold a game repo")
    cmd("setup", "check which models your subscription serves; consent for workers")
    cmd("chat", "the harness: one chat with the Lead")
    cmd("ui", "the harness as a local web app with the second-brain graph",
        a("--port", type=int, default=8765), a("--no-browser", action="store_true"),
        a("--window", action="store_true", help="open as its own app window"),
        a("--voice", action="store_true", help="hold-to-talk and the overlay (Windows)"))
    cmd("app", "Yak in its own window",
        a("--voice", action="store_true", help="talk button, hold-to-talk and overlay (Windows)"))
    cmd("shortcut", "put a Yak icon on the Windows desktop")
    cmd("font", "get SF Mono from Apple, or use a file you have: font [path.otf]", a("file", nargs="?"))
    cmd("gate", "checks work must pass here: gate [list|clear|roblox|add \"command\"]",
        a("what", nargs="?", default="list", choices=["list", "clear", "roblox", "add"]), a("command_line", nargs="?"))
    cmd("access", "full: Lead and workers edit and run anything without asking: access [full|limited]",
        a("level", nargs="?", choices=["full", "limited"]))
    cmd("mcp", "apps the Lead and workers may use: mcp [on|off]", a("mode", nargs="?", choices=["on", "off"]))
    cmd("pointer", "may Yak borrow your pointer when nothing else works: pointer borrow|own", a("mode", choices=["borrow", "own"]))
    cmd("voice", "list Yak's voices, or pick one: voice en_GB-alan-medium",
        a("name", nargs="?"))
    cmd("keys", "show or change the voice keys, e.g. keys talk=ctrl+shift+v",
        a("set", nargs="*", metavar="action=keys"))
    cmd("brain", "second brain", a("action", choices=["lint", "index", "graph"]))
    cmd("demo", "run the acceptance demo in a fresh sandbox", a("dir"))
    args = ap.parse_args(argv)

    if args.cmd == "demo":
        from . import demo
        return demo.main(args.dir, args.config)
    if args.cmd == "init":
        from . import setup
        print("created:", setup.init(args.repo) or "nothing, already set up")
        return 0
    cfg = config.load(args.repo, args.config)
    if args.cmd == "setup":
        from . import setup
        setup.setup(cfg)
        return 0
    if args.cmd == "chat":
        from .harness import Harness
        return Harness(args.repo).repl()
    if args.cmd == "ui":
        from . import ui
        return ui.serve(args.repo, args.port, not args.no_browser, args.window, args.voice)
    if args.cmd in ("app", "shortcut"):
        from . import desktop
        if args.cmd == "app":
            return desktop.serve(args.repo, args.voice)
        print(desktop.shortcut(args.repo))
        return 0
    if args.cmd == "gate":
        from . import gates
        now = gates.commands(args.repo)
        if args.what == "add" and not args.command_line:
            raise SystemExit('give the command: gate add "pytest -q"')
        if args.what != "list":
            now = [] if args.what == "clear" else gates.PRESETS["roblox"] if args.what == "roblox" else [*now, args.command_line]
            gates.save(args.repo, now)
        show({"gates": now})
        return 0
    if args.cmd == "access":
        from . import freedom
        if args.level:
            freedom.switch(args.level == "full")
        show({"access": "full" if freedom.on() else "limited"})
        return 0
    if args.cmd == "mcp":
        from . import mcp
        if args.mode:
            mcp.switch(args.mode == "on")
        show({"on": mcp.on(), "apps": sorted(mcp.servers("."))})
        return 0
    if args.cmd == "pointer":
        from . import appstate
        from .util import write_json
        appstate.home().mkdir(parents=True, exist_ok=True)
        write_json(appstate.home() / "pointer.json", {"borrow": args.mode == "borrow"})
        return 0
    if args.cmd == "font" and not args.file:
        from . import fonts
        show({"font": str(fonts.fetch())})
        return 0
    if args.cmd == "font":
        import shutil
        from pathlib import Path
        from . import appstate
        source = Path(args.file)
        if source.suffix.lower() not in (".otf", ".ttf"):
            raise SystemExit("give an .otf or .ttf file")
        target = appstate.home() / "fonts" / f"sfmono{source.suffix.lower()}"
        shutil.rmtree(target.parent, ignore_errors=True)
        target.parent.mkdir(parents=True)
        shutil.copy(source, target)
        show({"font": str(target)})
        return 0
    if args.cmd == "voice":
        from . import speech
        if args.name:
            speech.use(args.name)
        show({n: d + (" (in use)" if n == speech.chosen() else "") for n, d in speech.VOICES.items()})
        return 0
    if args.cmd == "keys":
        from . import voice
        for pair in args.set:
            voice.set_key(*pair.partition("=")[::2])
        show(voice.keys())
        return 0
    if args.cmd == "brain":
        from . import brain
        if args.action == "index":
            brain.index(cfg.repo)
        else:
            show(brain.lint(cfg.repo) if args.action == "lint" else brain.graph(cfg.repo))
        return 0

    if args.cmd == "hook":
        try:
            code, message = improve.hook(cfg, args.which, json.load(sys.stdin))
        except Exception as e:  # a broken hook must not wedge the session
            code, message = 0, f"gm hook error: {e}"
        if message:
            print(message, file=sys.stderr)
        return code

    if args.cmd == "plan":
        show([t.__dict__ for t in contracts.load_plan(read_json(args.file))])
    elif args.cmd == "dispatch":
        tasks = contracts.load_plan(read_json(args.file))
        base = worktrees.pin_base(cfg.repo, args.target)
        res = pool.dispatch(cfg, scheduler.from_config(cfg), args.job, tasks, base)
        if not all(r["ok"] for r in res.values()):
            show(res)
            return 1
        cand = merge.integrate(cfg, args.job, [res[t.id]["branch"] for t in tasks], args.target)
        packet = evidence.produce(cfg, args.job, args.recipe, base, cand["candidate"])
        scope = [p for t in tasks for p in t.owned_paths]
        show({"packet": str(packet / "summary.md"), **merge.admit(cfg, cand, packet, scope)})
    elif args.cmd in ("run", "dry-run"):
        r = engine.cached_run(cfg, args.recipe, args.commit, dry_run=args.cmd == "dry-run")
        r.pop("normalized", None)
        show(r)
        return 0 if r.get("verdict", "PASS") == "PASS" else 1
    elif args.cmd == "verify":
        r = review.review(cfg, args.packet, worktrees.pin_base(cfg.repo, args.commit))
        show(r)
        return 0 if r["verdict"] == "PASS" else 1
    elif args.cmd == "evidence":
        out = evidence.produce(cfg, "manual", args.recipe,
                               worktrees.pin_base(cfg.repo, args.base), args.commit)
        print(evidence.summary(read_json(out / "packet.json")))
        print(out)
    elif args.cmd == "accept":
        r = engine.cached_run(cfg, args.recipe, args.commit)
        if r["verdict"] != checks.PASS:
            print(f"not accepted: {r['verdict']}")
            return 1
        engine.accept(cfg, args.recipe, r)
        print("accepted")
    elif args.cmd == "replay":
        os.environ["GM_MODEL_CALLS"] = "disabled"
        r = engine.replay(cfg, args.recipe, args.commit)
        show(r)
        return 0 if r["same"] else 1
    elif args.cmd in ("models", "agents"):
        catalog, why = models.fetch_catalog()
        res = models.resolve(cfg["models"], catalog, why)
        show(res)
        if args.cmd == "agents":
            write_agents(cfg, res)
    elif args.cmd == "status":
        s = scheduler.from_config(cfg)
        snap = s.snapshot()
        show({"capacity": s.capacity, "free": s.free(snap), "paused": snap["paused"],
              "jobs": snap["jobs"]})
    elif args.cmd == "watchdog":
        s = scheduler.from_config(cfg)
        while True:
            for kind, job in s.tick():
                print(kind, job)
                if kind == "stalled":
                    merge.raise_exception(cfg, "stalled", job, "no progress; owner decides")
            if args.once:
                break
            time.sleep(cfg["scheduler"]["watchdog_interval_s"])
    elif args.cmd in ("pause", "resume"):
        scheduler.from_config(cfg).pause_all(args.cmd == "pause")
    elif args.cmd == "stop":
        show(scheduler.from_config(cfg).stop(args.branch))
    elif args.cmd == "takeover":
        scheduler.from_config(cfg).takeover(args.branch, args.release)
    elif args.cmd == "improve":
        show(improve.report(cfg))
    elif args.cmd == "resolve":
        show(improve.resolve(cfg, args.id, args.how, test=args.test, before=args.before,
                             rule=args.rule, recipe=args.recipe))
    elif args.cmd == "defer":
        improve.defer(cfg, args.id, args.why)
    elif args.cmd == "digest":
        show(merge.digest_report(cfg))
    return 0


ROLE_PROMPTS = {
    "workflow": "Turn recurring failures into the narrowest lasting fix (see CLAUDE.md). Work in your "
                "own improvement worktree. Never edit rules or checks judging your current task.",
    "builder": "Build models, rigs and animation only inside your assigned tree and owned paths. "
               "Produce artifacts and evidence. Never approve your own work.",
    "utility": "Research, read docs, capture authorized screenshots, run recipes, draft small modules. "
               "Use `python -m gm run` instead of manual steps when a recipe exists.",
    "reviewer": "Judge acceptance criteria from the proof packet only (not the diff). Answer PASS, "
                "FAIL or INCONCLUSIVE per criterion with an artifact reference.",
}


def write_agents(cfg, resolved):
    out = cfg.repo / ".claude" / "agents"
    for role, prompt in ROLE_PROMPTS.items():
        m = resolved[role]
        path = out / f"gm-{role}.md"
        if not m["available"]:
            path.unlink(missing_ok=True)
            print(f"{role}: {m['label']} unavailable, agent not written", file=sys.stderr)
            continue
        out.mkdir(parents=True, exist_ok=True)
        path.write_text(f"---\nname: gm-{role}\ndescription: gm {role}\nmodel: {m['id']}\n"
                        f"effort: {m['effort']}\n---\n{prompt}\n")
    if resolved["lead"]["available"]:
        print(f"lead (your main chat): claude --model {resolved['lead']['id']} "
              f"--effort {resolved['lead']['effort']}")
