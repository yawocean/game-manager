"""Scaffold a game repo and pin models that the subscription really serves."""
import re, shutil, tempfile
from pathlib import Path

from . import brain, claude, config, freedom, models
from .util import atomic_write, git

SIMPLE = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"],
          "additionalProperties": False}


def init(directory):
    """Adds what is missing; never overwrites a file you already have."""
    root, made = Path(directory).resolve(), []
    template = config.TOOL_ROOT / "sandbox_template"
    wanted = {"gm.toml": config.TOOL_ROOT / "gm.toml",
              "game/manifest.json": template / "game/manifest.json",
              "recipes/export_prop.py": template / "tools/export_prop.py",
              "recipes/export_prop.json": template / "tools/export_prop.json"}
    for rel, src in wanted.items():
        if not (root / rel).exists():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, root / rel)
            made.append(rel)
    for rel in ("assets/.keep", "rules/.keep"):
        if not (root / rel).parent.exists():
            (root / rel).parent.mkdir(parents=True)
            (root / rel).touch()
            made.append(rel)
    made += brain.init(root)
    ignore = root / ".gitignore"
    text = ignore.read_text() if ignore.exists() else ""
    if ".gm/" not in text.splitlines():
        ignore.write_text(text + ("" if text.endswith("\n") or not text else "\n") + ".gm/\n*.blend1\n")
        made.append(".gitignore")
    attributes = root / ".gitattributes"
    if not attributes.exists():  # same bytes on Windows and Unix, so file digests agree
        attributes.write_bytes(b"* text=auto eol=lf\n")
        made.append(".gitattributes")
    if not (root / ".git").exists():
        git(root, "init", "-q", "-b", "main")
    if not git(root, "config", "user.email", check=False):  # fresh PC: local to this repo only
        git(root, "config", "user.name", "Yak")
        git(root, "config", "user.email", "yak@localhost")
    unborn = not git(root, "rev-parse", "-q", "--verify", "HEAD", check=False)
    if unborn:  # an earlier init stopped before its first commit
        ours = [*wanted, "assets/.keep", "rules/.keep", "brain", ".gitignore", ".gitattributes"]
        git(root, "add", "--", *[p for p in ours if (root / p).exists()])
        git(root, "commit", "-q", "-m", "gm: scaffold")
    elif made:
        git(root, "add", "--", *made)
        git(root, "commit", "-q", "-m", "gm: scaffold")
    return made


def candidate_id(label):
    """'Family X.Y' -> the CLI's id spelling. Only a guess until the probe confirms it."""
    m = re.fullmatch(r"(\w+) (\d+)(?:\.(\d+))?", label.strip())
    return "-".join(["claude", m[1].lower(), m[2], *([m[3]] if m[3] else [])]) if m else None


def probe(cfg, model):
    with tempfile.TemporaryDirectory() as tmp:
        return claude.run("Return ok=true.", cwd=tmp, model=model, effort="low", schema=SIMPLE,
                          ledger=cfg.state / "usage.jsonl", role="setup", verify_model=False,
                          timeout=180)


def setup(cfg, ask=input, say=print):
    cfg.state.mkdir(parents=True, exist_ok=True)
    ids, seen = {}, {}
    for role, want in cfg["models"].items():
        model = want.get("id") or candidate_id(want["label"])
        if not model:
            alias = want["label"].lower()
            r = seen.get(alias) or seen.setdefault(alias, probe(cfg, alias))
            if not r.ok or ask(f"{role}: '{want['label']}' has no version; CLI serves {r.served}. "
                               "Pin it? [y/N] ").strip().lower() != "y":
                say(f"{role}: unavailable (not pinned)")
                continue
            ids[role] = r.served.split("[")[0]
            continue
        r = seen.get(model) or seen.setdefault(model, probe(cfg, model))
        if r.ok and r.served.split("[")[0] == model:
            ids[role] = model
            say(f"{role}: {want['label']} ok")
        else:
            say(f"{role}: {want['label']} unavailable ({r.error or 'served ' + r.served})")
    say("\nModel workers run as you: they can read your Claude login and any file you can. "
        "There is no VM boundary.")
    consent = ask("Allow model workers anyway? [y/N] ").strip().lower() == "y"
    lines = ["# written by `gm setup`; local to this machine", "[pool]",
             f"allow_model_credentials = {str(consent).lower()}"]
    for role, model in ids.items():
        lines += [f"[models.{role}]", f'id = "{model}"']
    atomic_write(cfg.state / "local.toml", "\n".join(lines) + "\n")
    return ids, consent


def ensure(cfg, role, say=print):
    """First use of a project in the app: check the models now instead of asking for `gm setup`.
    Workers are allowed only if the owner already said so: earlier for this project, or full access."""
    if cfg["models"][role].get("id") or not models.calls_enabled():
        return cfg
    say("First time in this project: checking your models (about a minute, only once)…")
    agreed = cfg["pool"]["allow_model_credentials"] or freedom.on()
    setup(cfg, say=say, ask=lambda q: "y" if agreed and q.startswith("Allow model workers") else "n")
    fresh = config.load(cfg.repo, cfg.path)
    fresh.state_dir = cfg.state_dir
    return fresh
