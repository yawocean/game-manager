"""What a worker says it did, and the pictures it took. Its own account, not proof."""
import base64, re
from pathlib import Path

from .util import read_json

KINDS = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
MOST = 6 * 1024 * 1024  # bytes a picture may be


def folder(cfg, branch):
    """gm/<job>/<task> -> where that worker left its files."""
    m = re.fullmatch(r"gm/([a-z0-9][a-z0-9-]*)/([a-z0-9][a-z0-9-]*)", branch or "")
    if not m:
        raise ValueError("no such worker")
    return Path(cfg.state) / "guests" / m[1] / m[2] / "artifacts"


def shots(cfg, branch):
    home = folder(cfg, branch)
    return sorted(p.name for p in home.glob("*") if p.suffix.lower() in KINDS and not p.is_symlink()
                  and 0 < p.stat().st_size <= MOST)[:8]


def text(cfg, branch):
    path = folder(cfg, branch) / "report.md"
    return path.read_text(encoding="utf-8", errors="replace")[:4000] if path.is_file() else ""


def picture(cfg, branch, name):
    if name not in shots(cfg, branch):
        raise ValueError("no such picture")
    data = (folder(cfg, branch) / name).read_bytes()
    return {"src": f"data:{KINDS[Path(name).suffix.lower()]};base64,{base64.b64encode(data).decode()}"}
