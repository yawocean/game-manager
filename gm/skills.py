"""The owner's Claude Code skills. The CLI loads them itself (--setting-sources user);
this only lists them for the app."""
import os, re
from pathlib import Path


def _describe(path, source):
    head = path.read_text(errors="replace")[:4000]
    block = head.split("---")[1] if head.startswith("---") and head.count("---") >= 2 else ""
    field = lambda k: (re.search(rf"^{k}:\s*[\"']?(.+?)[\"']?\s*$", block, re.M) or [None, ""])[1]
    return {"name": field("name") or path.parent.name, "description": field("description")[:140],
            "source": source}


def installed(repo):
    home = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    found = {}
    for root, source in ((home / "skills", "yours"), (home / "plugins", "plugin"),
                         (Path(repo) / ".claude" / "skills", "repo")):
        for path in sorted(root.rglob("SKILL.md")) if root.is_dir() else []:
            skill = _describe(path, source)
            found.setdefault(skill["name"], skill)
    return sorted(found.values(), key=lambda s: s["name"])
