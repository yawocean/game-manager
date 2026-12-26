"""One branch + worktree per worker, plus integration. Nothing here force-removes anything."""
from .util import git


def pin_base(repo, ref="main") -> str:
    return git(repo, "rev-parse", f"{ref}^{{commit}}")


def add(cfg, job: str, name: str, base: str):
    branch = f"gm/{job}/{name}"
    path = cfg.state / "worktrees" / job / name
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        git(cfg.repo, "worktree", "add", "-q", "-b", branch, str(path), base)
    return branch, path


def remove_if_clean(cfg, path) -> bool:
    """Dirty worktrees are kept; git itself refuses to remove them without --force."""
    if git(path, "status", "--porcelain"):
        return False
    git(cfg.repo, "worktree", "remove", str(path))
    return True
