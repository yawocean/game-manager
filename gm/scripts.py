"""The scripts in a project, for the owner to read, send back, approve or remove. Approval records
which exact version was seen; an edited file needs looking at again. Removing moves to a trash
folder, never deletes. The engine, checks, rules and tests are not listed or touchable here."""
import re, shutil, time
from pathlib import Path

from . import config, loops
from .util import file_digest, git, read_json, write_json

KINDS = (".py", ".sh", ".ps1", ".js", ".ts", ".lua", ".gd", ".cs")
SKIP = {".git", ".gm", ".venv", "node_modules", "brain", "__pycache__", "dist", "build"}


def _guarded(cfg, rel):
    return any(rel == p or rel.startswith(p) for p in cfg["policy"]["protected_paths"])


def _files(cfg):
    stack = [cfg.repo]
    while stack:
        for p in sorted(stack.pop().iterdir()):
            if p.is_symlink() or p.name in SKIP:
                continue
            if p.is_dir():
                stack.append(p)
            elif p.suffix in KINDS and not _guarded(cfg, p.relative_to(cfg.repo).as_posix()):
                yield p


def listing(repo):
    cfg = config.load(repo)
    seen = read_json(cfg.state / "approved.json", {})
    files = []
    for p in _files(cfg):
        rel = p.relative_to(cfg.repo).as_posix()
        old = seen.get(rel)
        state = "new" if not old else "approved" if old == file_digest(p) else "changed since approval"
        files.append({"path": rel, "state": state, "kb": round(p.stat().st_size / 1024, 1),
                      "when": p.stat().st_mtime})
        if len(files) >= 400:
            break
    branches = []
    for name in git(cfg.repo, "branch", "--list", "gm/*", "--format=%(refname:short)", check=False).split():
        changed = git(cfg.repo, "diff", "--name-only", f"HEAD...{name}", check=False).split("\n")
        code = [c for c in changed if c.endswith(KINDS)]
        if code:
            branches.append({"branch": name, "files": code})
    rules = [{"name": p.stem, **read_json(p, {})} for p in sorted((cfg.repo / "rules").glob("*.json"))]
    return {"files": sorted(files, key=lambda f: -f["when"]), "branches": branches[:40], "rules": rules}


def resolve(repo, rel):
    """The file behind a listed path, and nothing else."""
    cfg = config.load(repo)
    path = (cfg.repo / rel).resolve()
    if not path.is_file() or path.suffix not in KINDS or cfg.repo.resolve() not in path.parents:
        raise ValueError("not a script in this project")
    clean = path.relative_to(cfg.repo.resolve()).as_posix()
    if _guarded(cfg, clean) or SKIP & set(Path(clean).parts):
        raise ValueError("that file belongs to the engine or its checks")
    return cfg, path, clean


def read(repo, rel):
    _, path, clean = resolve(repo, rel)
    return {"path": clean, "text": path.read_text(errors="replace")[:200_000]}


def approve(repo, rel):
    cfg, path, clean = resolve(repo, rel)
    seen = read_json(cfg.state / "approved.json", {})
    seen[clean] = file_digest(path)
    cfg.state.mkdir(parents=True, exist_ok=True)
    write_json(cfg.state / "approved.json", seen)
    return clean


def remove(repo, rel):
    cfg, path, clean = resolve(repo, rel)
    target = cfg.state / "trash" / f"{time.time_ns()}" / clean
    target.parent.mkdir(parents=True)
    shutil.move(path, target)
    return str(target)


def remove_loop(repo, loop_id):
    from . import brain
    kept = [x for x in loops.load(repo) if x["id"] != loop_id]
    brain.root(repo).mkdir(parents=True, exist_ok=True)
    write_json(brain.root(repo) / "loops.json", kept or [{"id": "empty", "title": "Empty loop", "nodes": [], "edges": []}])


def ask(rel, note):
    if not re.sub(r"\s", "", note):
        raise ValueError("say what should change")
    return f"Changes wanted in {rel} before I approve it. Assign a worker to make them:\n{note.strip()[:2000]}"
