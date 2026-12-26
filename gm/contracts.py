"""Typed task graph. An invalid plan cannot be constructed."""
import re
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Task:
    id: str
    brief: str                       # what to build; inputs and pinned versions in `inputs`
    owned_paths: tuple               # single writer per path
    artifacts: tuple                 # artifact contract: files that must exist afterwards
    criteria: tuple                  # acceptance, defined BEFORE the worker starts
    if_blocked: str
    command: tuple = ()              # scripted worker; empty => model worker
    role: str = "builder"
    deps: tuple = ()
    inputs: dict = field(default_factory=dict)
    resources: dict = field(default_factory=lambda: {"cpu": 1, "ram_mb": 1024, "vram_mb": 0})
    timeout_s: int = 900

    def __post_init__(self):
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", self.id):
            raise ValueError(f"bad task id {self.id!r}")
        for name in ("brief", "owned_paths", "artifacts", "criteria", "if_blocked"):
            if not getattr(self, name):
                raise ValueError(f"task {self.id}: {name} is required")
        for p in self.owned_paths:
            if p.startswith("/") or ".." in p.split("/") or p.startswith(".git"):
                raise ValueError(f"task {self.id}: unsafe owned path {p!r}")
        for a in self.artifacts:
            if not any(a == p or (p.endswith("/") and a.startswith(p)) for p in self.owned_paths):
                raise ValueError(f"task {self.id}: artifact {a!r} is outside owned_paths; list only files "
                                 "this worker writes (the engine produces recipe outputs itself)")


def overlaps(a: str, b: str) -> bool:
    return a == b or (a.endswith("/") and b.startswith(a)) or (b.endswith("/") and a.startswith(b))


def load_plan(raw: dict) -> list[Task]:
    """Validate and return tasks in dependency order."""
    tasks = [Task(**{k: tuple(v) if isinstance(v, list) else v for k, v in t.items()})
             for t in raw["tasks"]]
    by_id = {t.id: t for t in tasks}
    if len(by_id) != len(tasks):
        raise ValueError("duplicate task id")
    order, seen = [], {}

    def visit(t):
        if seen.get(t.id) == "visiting":
            raise ValueError(f"dependency cycle at {t.id}")
        if t.id in seen:
            return
        seen[t.id] = "visiting"
        for d in t.deps:
            if d not in by_id:
                raise ValueError(f"task {t.id}: unknown dependency {d}")
            visit(by_id[d])
        seen[t.id] = "done"
        order.append(t)

    for t in tasks:
        visit(t)
    for i, a in enumerate(tasks):
        for b in tasks[i + 1:]:
            clash = [(x, y) for x in a.owned_paths for y in b.owned_paths if overlaps(x, y)]
            if clash:
                raise ValueError(f"{a.id} and {b.id} both write {clash[0][0]}: one writer per asset")
    return order
