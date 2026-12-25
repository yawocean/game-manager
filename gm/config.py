import os, tomllib
from dataclasses import dataclass
from pathlib import Path

from .util import digest

TOOL_ROOT = Path(__file__).resolve().parent.parent


@dataclass
class Config:
    data: dict
    path: Path
    repo: Path
    state_dir: Path | None = None

    @property
    def state(self) -> Path:
        return self.state_dir or self.repo / ".gm"

    @property
    def policy_digest(self) -> str:
        return digest({"policy": self.data["policy"], "limits": self.data["limits"]})

    def __getitem__(self, key):
        return self.data[key]

    def blender_argv(self, script, *args) -> list[str]:
        b = self.data["blender"]
        if b.get("binary"):
            return [b["binary"], "-b", "--factory-startup", "--python-exit-code", "1",
                    "--python", str(script), "--", *map(str, args)]
        py = Path(os.environ.get("GM_BLENDER_PYTHON") or b["python"])
        if not py.is_absolute():
            py = TOOL_ROOT / py
        if os.name == "nt" and py.parent.name == "bin" and not py.exists():
            py = py.parent.parent / "Scripts" / "python.exe"  # where a Windows venv keeps it
        return [str(py), "-B", str(script), "--", *map(str, args)]


def load(repo=".", path=None) -> Config:
    repo = Path(repo).resolve()
    path = Path(path) if path else repo / "gm.toml"
    if not path.exists():
        path = TOOL_ROOT / "gm.toml"
    data = tomllib.loads(path.read_text())
    local = repo / ".gm" / "local.toml"
    if local.exists():  # machine-local: model ids and worker consent only, never policy
        extra = tomllib.loads(local.read_text())
        for role, values in extra.get("models", {}).items():
            data["models"].get(role, {}).update({k: v for k, v in values.items() if k == "id"})
        if "allow_model_credentials" in extra.get("pool", {}):
            data["pool"]["allow_model_credentials"] = extra["pool"]["allow_model_credentials"]
    return Config(data, path, repo)
