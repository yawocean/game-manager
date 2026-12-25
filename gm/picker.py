"""What the folder and repository picker shows. Folder names only, never file contents."""
import json, shutil, subprocess
from pathlib import Path


def folders(where=""):
    path = Path(where or Path.home()).expanduser().resolve()
    if not path.is_dir():
        raise ValueError(f"no folder at {path}")
    rows = []
    try:
        for p in sorted(path.iterdir(), key=lambda p: p.name.lower()):
            if not p.name.startswith((".", "$")) and p.is_dir():
                rows.append({"name": p.name, "path": str(p), "repo": (p / ".git").exists()})
    except PermissionError:
        pass
    return {"path": str(path), "parent": "" if path.parent == path else str(path.parent),
            "folders": rows[:500], "usable": path != Path.home() and path.parent != path}


def github(run=subprocess.run):
    """The owner's repositories through their own `gh` sign-in, when they have it."""
    if not shutil.which("gh"):
        return {"repos": [], "note": "Install the GitHub CLI and run `gh auth login` to list your repositories."}
    done = run(["gh", "repo", "list", "--limit", "200", "--json", "nameWithOwner,url,isPrivate,updatedAt"],
               capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL)
    if done.returncode:
        return {"repos": [], "note": "GitHub did not answer. Run `gh auth login`, then try again."}
    return {"repos": [{"name": r["nameWithOwner"], "url": r["url"], "private": r["isPrivate"]}
                      for r in sorted(json.loads(done.stdout), key=lambda r: r["updatedAt"], reverse=True)], "note": ""}
