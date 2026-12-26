"""The app: one chat with the Lead. The Lead proposes a plan; this Python executes it."""
import collections, contextlib, contextvars, json, re, shutil, sys, tempfile, threading, time
from pathlib import Path

from . import freedom, gates, setup, brain, claude, config, contracts, evidence, improve, incidents, merge, pool, scheduler
from . import worktrees
from .util import git, read_json, under, write_json


def obj(**props):
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


TEXT, LIST = {"type": "string"}, {"type": "array", "items": {"type": "string"}}
# one at a time per project: commits and merges. Workers themselves run side by side.
GIT = collections.defaultdict(threading.RLock)


TURN = contextvars.ContextVar("yak_turn", default=None)


class Revision:
    """A work request and the specific generation allowed to publish it."""
    def __init__(self, original, updates=()):
        self.original, self.updates = original, updates
        self.cancelled = threading.Event()
        self.lock = threading.RLock()
        self.branches = set()

    def supersede(self):
        with self.lock:
            self.cancelled.set()
            return tuple(self.branches)

    def prompt(self):
        return (self.original if not self.updates else
                "Continue the active task with the owner's latest correction. Acknowledge the exact "
                "change first, keep unrelated requirements, and replace the old plan as needed. "
                "If the owner asks a question, answer it without changing the requirements. "
                "The previous workers may have partial work in their existing worktrees; do not "
                "merge or assume that work passed.\n\nOriginal task:\n" + self.original +
                "\n\nLatest instructions (last one takes priority):\n" + "\n".join(self.updates))


SOLO_SYSTEM = """You are working directly in the owner's project with every tool. Do the task yourself,
quickly. For anything repetitive (checking, converting, building, placing many things) write a small
Python script under tools/, run it, and keep it for next time; look there first. Finish with a few
plain sentences on what changed and how you checked it."""


LEAD_SCHEMA = obj(reply=TEXT, job=TEXT, recipe=TEXT, tasks={"type": "array", "items": obj(
    id=TEXT, brief=TEXT, role={"type": "string", "enum": ["builder", "fixer", "researcher", "utility", "workflow"]},
    deps=LIST, owned_paths=LIST, artifacts=LIST, criteria=LIST, if_blocked=TEXT)})
LEAD_SYSTEM = """You are the Lead. The owner talks only to you. You cannot edit or run anything: you
read the repo and either answer (tasks = []) or propose a task graph the Python engine will run.
Each task: self-contained brief with pinned inputs, owned_paths (directories end in /; one writer per
asset; never two writers of one .blend), artifacts (only files the worker itself writes, inside
owned_paths; the engine runs the recipe afterwards and makes its outputs), acceptance criteria and what to do
if blocked. Define criteria before work starts. Independent tasks run in parallel. recipe = the name
of an existing recipes/<name>.json that proves the result. Your memory is the second brain: read
brain/wiki/index.md first, then only the pages you need, cite them as [[name]], and put what a worker
needs into its brief. Prefer the fewest tasks and model calls:
if an existing recipe or script does it, say so. Never ask the owner to relay messages.
Roles: builder (strongest) designs and writes new systems; fixer repairs and changes existing code;
researcher reads the project, docs and the web and writes findings to notes/<job>-<task id>.md, which
is its artifact. When something is unknown, make a researcher task and let the builder or fixer task
depend on it. owned_paths may be any folder of this project, e.g. src/ in a Roblox game.
For conversation, answer what the owner actually asked, in clear prose. Explain concrete findings,
tradeoffs and what you did or checked when relevant. Do not give a terse generic acknowledgment in
place of the answer, claim progress you cannot observe, or promise completion without evidence.
Begin every brief with a first paragraph the owner can follow with no coding knowledge ("explain like
I am five"): three or four short sentences on what will be made or fixed, why it matters in the game,
and how we will know it worked. No file names or jargon there. Then a blank line, then the full
technical brief, with the detail a worker needs.
Each task id is one plain word saying what it does (lowercase), such as visuals, combat or docs; never
t1 or t2. Be fast: one worker for a small job, more only for work that is truly independent. Tell
workers to reuse the scripts in tools/, and for repetitive work to write one there and run it rather
than doing it by hand. Workers must never write under brain/: ask for notes in notes/, and the engine files them
into the second brain (the graph the owner sees). Workers run in the background while you keep talking with the owner, so a new request can
become new workers at once."""
FIX_SCHEMA = obj(note=TEXT, resolutions={"type": "array", "items": obj(
    incident=TEXT, how={"type": "string", "enum": ["lint", "regression", "refactor", "defer"]},
    test=TEXT, rule_json=TEXT, bad_args=LIST, why=TEXT)})
FIX_SYSTEM = """You are the Workflow Engineer in an isolated improvement worktree. For each incident
choose the narrowest lasting fix. lint: give rule_json {"id","version":1,"field","value","tolerance",
"fix"} and bad_args for the fixture generator (it accepts --name --scale --size --rig --loop-break);
the engine proves it. regression or refactor: edit code and ADD a pytest file under tests/, give its
path in test. Outside your control or a matter of taste: defer with why. You cannot run commands.
Never remove or weaken a check, rule or test, and never edit gm.toml or game/manifest.json."""


class Harness:
    def __init__(self, repo, ask=input, say=print):
        self.cfg = config.load(repo)
        self.ask, self.say = ask, say
        self.auto = False
        self.game = ""                        # one session, one game
        self.last_reply = ""
        self.jobs = []                        # branches of the jobs in flight, for Stop
        self.background, self.crews = False, []
        self.lock = contextlib.nullcontext()  # the app serializes jobs per repo
        self.session = read_json(self.cfg.state / "lead.json", {}).get("session")

    def current(self):
        turn = TURN.get()
        return turn is None or not turn.cancelled.is_set()

    def apply_current(self, action):
        """Serialize publication with a correction, not the slow work or its proof."""
        turn = TURN.get()
        with turn.lock if turn else contextlib.nullcontext():
            return action() if self.current() else None

    def report(self, kind, **payload):
        pass  # the desktop attaches its own structured event sink

    # -- chat -------------------------------------------------------------------------------
    def model(self, role):
        self.cfg = setup.ensure(self.cfg, role, self.say)
        m = self.cfg["models"][role]
        if not m.get("id"):
            raise RuntimeError(f"{role}: {m['label']} did not answer on your subscription. Pick another model in the bar under the chat box.")
        return m["id"], m["effort"]

    def engine_status(self):
        """What the Python engine has been doing, so the Lead can answer for its workers."""
        jobs = list(scheduler.from_config(self.cfg).snapshot()["jobs"].items())[-8:]
        lines = [f"{name}: {j.get('state')}" for name, j in jobs]
        lines += [f"needs you: {e['kind']} {e['subject']}: {e['detail'][:200]}"
                  for e in merge.digest_report(self.cfg)["exceptions"][-4:]]
        lines += [f"failure: {i['requirement']}: {i['reproduction'][-200:]}"
                  for i in improve.open_incidents(self.cfg)[-3:]]
        return "\n".join(lines) or "no worker has run yet"

    def lead(self, message):
        model, effort = self.model("lead")
        message = f"[Engine status, newest last. Worker logs are under .gm/guests/.]\n{self.engine_status()}\n\n{message}"
        where = brain.root(self.cfg.repo).relative_to(self.cfg.repo).as_posix()
        if self.game:
            message = (f"[This session is only for the game '{self.game}'. Its assets go under "
                       f"assets/{self.game}/ (code goes where the project keeps it). Its second brain is {where}/; do not read other games' brains.]\n"
                       + message)
        elif where != "brain":
            message = f"[Your second brain for this session is {where}/.]\n" + message

        self.say("Reading the project and planning the next step…")

        def show(_, tool, args):
            self.say(f"  · {tool} {args.get('file_path') or args.get('pattern') or ''}")

        r = claude.run(message, cwd=self.cfg.repo, model=model, effort=effort, system=LEAD_SYSTEM,
                       tools=("Read", "Glob", "Grep"), allowed=("Read", "Glob", "Grep"),
                       schema=LEAD_SCHEMA, resume=self.session, on_event=show, skills=True, connect=True,
                       ledger=self.cfg.state / "usage.jsonl", role="lead")
        if r.session_id:
            self.session = r.session_id
            write_json(self.cfg.state / "lead.json", {"session": self.session})
        if r.usage:
            self.report("usage", input_tokens=r.usage.get("input_tokens", 0),
                        output_tokens=r.usage.get("output_tokens", 0),
                        cache_read_input_tokens=r.usage.get("cache_read_input_tokens", 0),
                        seconds=round(r.seconds, 2), model=r.served)
        if not r.ok or not r.data:
            raise RuntimeError(r.error or "Lead returned no structured answer")
        return r.data

    def branch(self):
        return git(self.cfg.repo, "rev-parse", "--abbrev-ref", "HEAD")

    def merging(self):
        """The owner is in the middle of a merge: leave the folder alone."""
        return bool(git(self.cfg.repo, "rev-parse", "-q", "--verify", "MERGE_HEAD", check=False))

    def commit(self, why):
        """Full access: save whatever is in the project, so workers start from it and nothing is lost."""
        with GIT[str(self.cfg.repo)]:
            if freedom.on() and not self.merging() and git(self.cfg.repo, "status", "--porcelain"):
                try:
                    git(self.cfg.repo, "add", "-A")
                    git(self.cfg.repo, "commit", "-q", "-m", f"Yak: {why}")
                    self.say("committed your project")
                except RuntimeError as e:  # a file git cannot take must not stop the whole request
                    improve.capture(self.cfg, "commit", "project", str(e))
                    self.say(f"I could not save a commit ({str(e).strip().splitlines()[-1][:160]}), "
                             "so workers start from your last one.")

    def turn(self, message):
        answer = self.lead(message)
        if not self.current():
            return "superseded"
        self.apply_current(lambda: self.commit(message.strip().splitlines()[0][:60] if message.strip() else "changes"))
        for attempt in (1, 2):
            if not self.current():
                return "superseded"
            self.say(answer["reply"])
            self.last_reply = answer["reply"]
            if not answer["tasks"]:
                return None
            try:
                tasks = self.tasks(answer)
                break
            except (ValueError, TypeError) as e:
                improve.capture(self.cfg, "plan", "lead", f"invalid plan: {e}", kind="invalid-state")
                if attempt == 2:
                    raise
                answer = self.lead(f"The engine rejected that plan: {e}. Send a corrected one.")
        self.say("Here is who is doing what:\n" + "\n".join(
            f"- **{t.role}**: {' '.join(t.brief.strip().split(chr(10) * 2)[0].split())}" for t in tasks))
        for t in tasks:
            self.say(f"  [{t.id}] {t.role} writes {', '.join(t.owned_paths)}\n      proof: {'; '.join(t.criteria)}")
        if not (self.auto or freedom.on()) and self.ask("Run this plan? [y/N] ").strip().lower() != "y":
            return None
        if not self.current():
            return "superseded"
        if self.background and freedom.on():  # nothing will be asked, so the chat need not wait
            here = contextvars.copy_context()  # keeps this session's brain in the new thread
            worker = threading.Thread(target=here.run, args=(self.finish, answer, tasks), daemon=True)
            self.crews = [t for t in self.crews if t.is_alive()] + [worker]
            worker.start()
            self.say("They have started. Keep talking to me while they work.")
            return "started"
        with self.lock:
            if getattr(self.lock, "stopped", bool)():  # Stop landed between the plan and the workers
                return None
            outcome = self.execute(answer["job"], answer["recipe"], tasks)
        if self.current() and outcome != "superseded":
            self.record(answer, tasks, outcome)
        return outcome

    def running(self):
        return any(t.is_alive() for t in self.crews)

    def finish(self, answer, tasks):
        """A crew in the background: run it, say how it went, write it down."""
        try:
            outcome = self.execute(answer["job"], answer["recipe"], tasks)
            if not self.current() or outcome == "superseded":
                return
            self.record(answer, tasks, outcome)
            self.say(f"Done with {', '.join(t.id for t in tasks)}: {outcome}. "
                     "Click a worker on the Floor to read its report and see its screenshots.")
        except claude.UsageLimit as e:
            self.say(f"subscription usage limit reached, stopping here: {e}")
        except Exception as e:
            if not self.current():
                return
            improve.capture(self.cfg, "crew", answer["job"], str(e))
            self.say(f"error: {e}")

    def record(self, answer, tasks, outcome):
        try:
            brain.record_job(self.cfg.repo, f"{answer['job']}-{int(time.time()) % 100000}",
                             answer["recipe"], tasks, outcome)
        except Exception as e:  # memory must never turn a shipped job into a failed one
            improve.capture(self.cfg, "brain", "record", str(e))

    def tasks(self, plan):
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,40}", plan["job"]):
            raise ValueError("job must be a short lowercase-hyphen name")
        if not (self.cfg.repo / "recipes" / f"{plan['recipe']}.json").is_file():
            raise ValueError(f"no recipe named {plan['recipe']!r}")
        outside = [p for t in plan["tasks"] for p in t.get("owned_paths", [])
                   if self.game and p.startswith("assets/") and not p.startswith(f"assets/{self.game}/")]
        if outside:
            raise ValueError(f"outside this session's game (assets/{self.game}/): {', '.join(outside)}")
        return contracts.load_plan({"tasks": [
            {**t, "command": ["{python}", "-m", "gm.worker"], "timeout_s": 1800,
             "resources": {"cpu": 1, "ram_mb": 2048, "vram_mb": 0}} for t in plan["tasks"]]})

    # -- execution: no model decides anything below this line --------------------------------
    def execute(self, job, recipe, tasks):
        if not self.cfg["pool"]["allow_model_credentials"] and freedom.on():
            self.cfg.data["pool"]["allow_model_credentials"] = True  # full access already covers workers
        if not self.cfg["pool"]["allow_model_credentials"]:
            raise RuntimeError("workers are not allowed yet: run `python -m gm access full`, or `gm setup`")
        for t in tasks:
            self.model(t.role)
        job = f"{job}-{time.time_ns() % 10**12}"
        write_json(self.cfg.state / "plans" / f"{job}.json",
                   {"recipe": recipe, "tasks": [t.__dict__ for t in tasks]})
        sched = scheduler.from_config(self.cfg)
        branches = [f"gm/{job}/{t.id}" for t in tasks]
        if not self.apply_current(lambda: self.register(branches)):
            return "superseded"
        # like Claude Code, on whatever branch you are on
        target = self.branch()
        self.apply_current(lambda: self.commit("before workers"))
        base = worktrees.pin_base(self.cfg.repo, target)
        try:
            res = pool.dispatch(self.cfg, sched, job, tasks, base, say=self.say,
                                cancelled=lambda: not self.current())
        except KeyboardInterrupt:
            for t in tasks:
                sched.stop(f"gm/{job}/{t.id}")
            self.say("stopped; worktrees and guest files kept")
            return "stopped"
        if not self.current():
            return "superseded"
        errors = {k: r["error"] for k, r in res.items() if not r["ok"]}
        if errors:
            self.say("failed: " + json.dumps(errors, indent=2)[:1500])
            return "failed"
        with GIT[str(self.cfg.repo)]:
            return self.land(job, recipe, tasks, res, base, target)

    def register(self, branches):
        self.jobs = [*self.jobs, *branches]
        turn = TURN.get()
        if turn:
            turn.branches.update(branches)
        return True

    def land(self, job, recipe, tasks, res, base, target):
        """Combine, check and merge one crew's work."""
        if not self.current():
            return "superseded"
        try:
            cand = merge.integrate(self.cfg, job, [res[t.id]["branch"] for t in tasks], target)
        except RuntimeError as e:
            self.say(f"cannot integrate: {e}")
            return "failed"
        rows = []
        raw = git(self.cfg.repo, "diff", "--numstat", "--no-renames", "-z",
                  cand["target_sha"], cand["candidate"])
        for line in raw.rstrip("\0").split("\0") if raw else ():
            added, deleted, path = line.split("\t", 2)
            rows.append({"path": path, "added": int(added) if added != "-" else None,
                         "deleted": int(deleted) if deleted != "-" else None})
        if self.current():
            self.report("changes", files=rows, commit=cand["candidate"], branch=cand["branch"])
        if gates.commands(self.cfg.repo):
            self.say("running your pass gates…")
            failed = gates.check(self.cfg.repo, cand["candidate"])
            if failed:
                improve.capture(self.cfg, "gate", job, failed[0][:400])
                self.say("blocked by pass gates:\n" + "\n".join(failed)[-1500:])
                return "blocked"
        if not any(p.startswith(("assets/", "recipes/")) for t in tasks for p in t.owned_paths):
            return self.offer(cand, bool(gates.commands(self.cfg.repo)))
        self.say("proving the combined commit…")
        packet = evidence.produce(self.cfg, job, recipe, base, cand["candidate"])
        scope = [p for t in tasks for p in t.owned_paths]
        # your standing yes: a passing proof merges; anything protected is still left for you
        changed = git(self.cfg.repo, "diff", "--name-only", "--no-renames", cand["target_sha"], cand["candidate"]).splitlines()
        standing = freedom.on() and not any(under(p, self.cfg["policy"]["protected_paths"]) for p in changed)
        out = self.apply_current(lambda: merge.admit(self.cfg, cand, packet, scope, owner_approved=standing))
        if out is None:
            return "superseded"
        verdict = read_json(packet / "packet.json")["verdict"]
        self.report("proof", verdict=verdict, packet=packet.name)
        self.say(f"proof {verdict}: {packet / 'summary.md'}\npreview: {packet / 'preview.png'}")
        if out["admitted"]:
            self.say("merged")
            return "merged"
        self.say("not merged: " + "; ".join(out["reasons"]))
        if out["reasons"] == ["report-only: eligible, not merged"]:
            if self.ask("Proof passed. Merge it? [y/N] ").strip().lower() == "y":
                done = self.apply_current(lambda: merge.admit(self.cfg, cand, packet, scope, owner_approved=True))
                if done is None:
                    return "superseded"
                self.say("merged" if done["admitted"] else f"refused: {done['reasons']}")
                return "merged" if done["admitted"] else "refused"
            return "eligible"
        return "blocked"

    def offer(self, cand, gated):
        """Code work has no Blender proof. It reaches the project only if the owner says so."""
        commit = cand["candidate"]
        changed = git(self.cfg.repo, "diff", "--name-only", "--no-renames", cand["target_sha"], commit).splitlines()
        held = [p for p in changed if under(p, self.cfg["policy"]["protected_paths"])]
        if held:
            self.say(f"not merged: it changes protected files ({', '.join(held)}). Commit {commit[:12]}.")
            return "blocked"
        state = "Your pass gates passed." if gated else "Nothing checked this: no pass gates are set for this project."
        self.say(f"{state}\nChanged: {', '.join(changed)}")
        if not freedom.on() and self.ask(f"{state} Merge into your project? [y/N] ").strip().lower() != "y":
            self.say(f"not merged; the work is in commit {commit[:12]}")
            return "eligible"
        if self.merging() or cand.get("target") not in (None, self.branch()):
            self.say(f"not merged: you are mid-merge or switched branches. The work is in commit {commit[:12]}.")
            return "refused"
        try:
            if self.apply_current(lambda: (git(self.cfg.repo, "merge", "--no-edit", "-q", commit), True)[1]) is None:
                return "superseded"
        except RuntimeError as e:  # your own uncommitted or conflicting edits are never overwritten
            git(self.cfg.repo, "merge", "--abort", check=False)
            self.say(f"could not merge without touching your edits: {e}\nThe work is in commit {commit[:12]}.")
            return "refused"
        self.say("merged")
        return "merged"

    # -- self-improvement --------------------------------------------------------------------
    def improve(self):
        pending = improve.open_incidents(self.cfg)[:5]
        if not pending:
            self.say("no unhandled failures")
            return []
        model, effort = self.model("workflow")
        name = f"fix-{int(time.time()) % 100000}"
        base = worktrees.pin_base(self.cfg.repo, self.branch())
        _, wt = worktrees.add(self.cfg, "improve", name, base)
        brief = [{k: i[k] for k in ("id", "requirement", "reproduction", "count", "suggested")}
                 for i in pending]
        r = claude.run(f"Incidents:\n{json.dumps(brief, indent=2)}", cwd=wt, model=model,
                       effort=effort, system=FIX_SYSTEM, tools=("Read", "Write", "Edit", "Glob", "Grep"),
                       allowed=("Read", "Glob", "Grep"), schema=FIX_SCHEMA, skills=True,
                       ledger=self.cfg.state / "usage.jsonl", role="workflow")
        if not r.ok or not r.data:
            raise RuntimeError(r.error or "no structured answer")
        self.say(r.data["note"])
        # judged in the worktree, incidents stay in the main state directory
        judge = config.Config(self.cfg.data, self.cfg.path, wt, self.cfg.state)
        fixed, known = [], {i["id"] for i in pending}
        for fix in r.data["resolutions"]:
            iid = fix["incident"]
            if iid not in known:
                continue
            try:
                if fix["how"] == "defer":
                    improve.defer(self.cfg, iid, fix["why"])
                    self.say(f"  {iid}: deferred to you: {fix['why']}")
                    continue
                if fix["how"] == "lint":
                    rule = {**json.loads(fix["rule_json"]), "incident": iid}
                    if not re.fullmatch(r"[a-z0-9_]+", rule["id"]) or (wt / "rules" / f"{rule['id']}.json").exists():
                        raise ValueError("rule id must be new and simple")
                    incidents.propose_rule(judge, rule, fix["bad_args"], [],
                                           sorted((wt / "assets").glob("*.blend")))
                    improve.resolve(judge, iid, "lint", rule=rule["id"])
                else:
                    improve.resolve(judge, iid, fix["how"], test=fix["test"], before=base)
                fixed.append(iid)
                self.say(f"  {iid}: {fix['how']} proven")
            except Exception as e:  # unproven fixes don't count
                self.say(f"  {iid}: rejected: {e}")
        if fixed and self._land(wt, base, name):
            brain.record_lessons(self.cfg.repo)
            return fixed
        for iid in fixed:  # not landed => not fixed
            improve._update(self.cfg, lambda items, iid=iid: items[iid].update(status="open"))
        return []

    def _land(self, wt, base, name):
        git(wt, "add", "-A")
        git(wt, "commit", "-q", "-m", f"improve: {name}")
        self.say(git(wt, "diff", "--stat", base, "HEAD"))
        if self.ask(f"Improvement proven in {wt}. Merge it? [y/N] ").strip().lower() != "y":
            return False
        try:
            merge._advance(self.cfg, self.branch(), git(wt, "rev-parse", "HEAD"), base)
        except RuntimeError as e:
            self.say(f"not merged: {e}")
            return False
        merge.journal(self.cfg, "shipped", candidate=name, rollback_to=base, target=self.branch())
        return True

    # -- second brain -------------------------------------------------------------------------
    def ingest(self, source):
        repo = self.cfg.repo
        if not brain.root(repo).is_dir():
            raise RuntimeError("no brain/ yet: run `gm init`")
        raw = brain.add_raw(repo, source)
        model, effort = self.model("workflow")
        before = brain.raw_digests(repo)
        r = claude.run(f"Ingest raw/{raw.name} following CLAUDE.md.", cwd=brain.root(repo),
                       model=model, effort=effort, tools=("Read", "Write", "Edit", "Glob", "Grep"),
                       allowed=("Read", "Glob", "Grep"), ledger=self.cfg.state / "usage.jsonl",
                       role="brain")
        if brain.raw_digests(repo) != before:
            raise RuntimeError("ingest changed raw/; not committed. Check `git status`")
        if not r.ok:
            raise RuntimeError(r.error)
        brain.index(repo)
        brain.log(repo, "ingest", raw.name)
        brain.commit(repo, f"ingest {raw.name}")
        self.say(r.text)
        self.say("\n".join(brain.lint(repo)) or "wiki lint: clean")

    def keep(self, title):
        """File the Lead's last answer back into the wiki (no model call)."""
        if not title or not self.last_reply:
            raise RuntimeError("usage: /keep <title>, after an answer")
        repo = self.cfg.repo
        name = brain.write_page(repo, "concepts", brain.slug(title), title,
                                self.last_reply.strip().splitlines()[0][:150], self.last_reply)
        brain.index(repo)
        brain.log(repo, "query", title)
        brain.commit(repo, f"keep {name}")
        self.say(f"saved [[{name}]]")

    # -- REPL --------------------------------------------------------------------------------
    def do(self, task):
        """One Claude with every tool, straight in the project: no plan, no copies. The quick way."""
        if not task:
            return self.say("Say what to do after /do.")
        if not freedom.on():
            return self.say("error: /do needs full access: run `python -m gm access full`")
        model, effort = self.model("fixer")
        where = self.cfg.state / "solo.json"
        self.commit("before /do")
        r = claude.run(task, cwd=self.cfg.repo, model=model, effort=effort, system=SOLO_SYSTEM, skills=True,
                       connect=True, resume=read_json(where, {}).get("session"),
                       on_event=lambda _, tool, args: self.say(f"  · {tool} {args.get('file_path') or args.get('pattern') or ''}"),
                       ledger=self.cfg.state / "usage.jsonl", role="solo")
        if r.session_id:
            write_json(where, {"session": r.session_id})
        self.commit(f"/do {task[:50]}")
        self.say(r.text if r.ok else f"error: {r.error}")

    def command(self, line):
        name, _, arg = line[1:].partition(" ")
        sched = scheduler.from_config(self.cfg)
        if name in ("quit", "exit"):
            return False
        if name == "help":
            self.say("/do TASK  /ingest FILE  /keep TITLE  /lint  /improve  /fails  /usage  /status  /digest  /auto  /stop BRANCH  /pause  /resume  /new  /quit")
        elif name == "do":
            self.do(arg.strip())
        elif name == "ingest":
            self.ingest(arg.strip())
        elif name == "keep":
            self.keep(arg.strip())
        elif name == "lint":
            self.say("\n".join(brain.lint(self.cfg.repo)) or "wiki lint: clean")
        elif name == "improve":
            self.improve()
        elif name == "fails":
            self.say(json.dumps(improve.report(self.cfg), indent=2))
        elif name == "usage":
            self.say(json.dumps(claude.usage(self.cfg.state), indent=2))
        elif name == "status":
            self.say(json.dumps(sched.snapshot()["jobs"], indent=2))
        elif name == "digest":
            self.say(json.dumps(merge.digest_report(self.cfg), indent=2, default=str))
        elif name == "auto":
            self.auto = not self.auto
            self.say(f"run plans without asking: {self.auto} (merging still asks)")
        elif name in ("pause", "resume"):
            sched.pause_all(name == "pause")
            self.say("all workers paused" if name == "pause" else "workers resumed")
        elif name == "stop":
            self.say(str(sched.stop(arg.strip())))
        elif name == "new":
            self.session = None
            (self.cfg.state / "lead.json").unlink(missing_ok=True)
            self.say("the Lead starts fresh; the second brain is kept")
        else:
            self.say("unknown command; /help")
        return True

    def handle(self, line):
        """One line from the owner, terminal or app. False means quit."""
        try:
            if line.startswith("/"):
                return self.command(line)
            outcome = self.turn(line)
            pending = len(improve.open_incidents(self.cfg))
            if self.current() and outcome and outcome != "superseded" and pending:
                if self.auto or self.ask(f"{pending} unhandled failure(s). Fix them now? [Y/n] ").strip().lower() != "n":
                    self.improve()
        except claude.UsageLimit as e:
            self.say(f"subscription usage limit reached, stopping here: {e}")
        except Exception as e:
            self.say(f"error: {e}")
        return True

    def repl(self):
        self.say(f"gm · {self.cfg.repo} · /help")
        while True:
            try:
                line = self.ask("\n> ").strip()
                if line and not self.handle(line):
                    return 0
            except (EOFError, KeyboardInterrupt):
                return 0
