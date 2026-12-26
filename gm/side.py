"""Side chat: the owner talks straight to one agent. Read-only, and nothing in it is a result to
review: decisions travel to the Lead as short notes on its next turn, so no extra Lead call."""
from . import claude, config
from .util import git

SYSTEM = """You are one agent in a software workspace, talking directly with the owner about your
work. Answer briefly. You can read files but change nothing. Do not ask the owner to review or
approve anything. If they decide or ask for something the Lead must act on, put it in
note_for_lead as one short sentence; otherwise leave it empty."""

SCHEMA = {"type": "object", "required": ["reply", "note_for_lead"], "additionalProperties": False,
          "properties": {"reply": {"type": "string"}, "note_for_lead": {"type": "string"}}}


def worktrees(repo):
    """branch -> directory, for the branches workers have checked out."""
    out, path = {}, None
    for line in git(repo, "worktree", "list", "--porcelain").splitlines():
        if line.startswith("worktree "):
            path = line[9:]
        elif line.startswith("branch refs/heads/gm/"):
            out[line[len("branch refs/heads/"):]] = path
    return out


def reply(meta, text):
    cfg = config.load(meta["repo"])
    role = "builder" if meta.get("agent") else "lead"
    m = cfg["models"][role]
    if not m.get("id"):
        raise RuntimeError(f"{role} ({m['label']}) is not set up: run `gm setup`")
    cwd = worktrees(cfg.repo).get(meta.get("agent"), cfg.repo)
    about = f"You work on branch {meta['agent']}.\n" if meta.get("agent") and not meta.get("side_session") else ""
    r = claude.run(about + text, cwd=cwd, model=m["id"], effort="low", system=SYSTEM,
                   tools=("Read", "Glob", "Grep"), allowed=("Read", "Glob", "Grep"), schema=SCHEMA,
                   resume=meta.get("side_session"), ledger=cfg.state / "usage.jsonl", role=f"side-{role}")
    if not r.ok or not r.data:
        raise RuntimeError(r.error or "no answer")
    meta["side_session"] = r.session_id
    return r.data


def with_notes(meta, line):
    """Prefix the Lead's next turn with what the owner told agents in side chats."""
    if line.startswith("/") or not meta.get("notes"):
        return line
    notes, meta["notes"] = meta["notes"], []
    return "From the owner's side chats:\n" + "".join(f"- {n}\n" for n in notes) + "\n" + line
