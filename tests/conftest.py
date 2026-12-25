import os, sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from gm import config, demo, engine  # noqa: E402


def blender_ok():
    cfg = config.load(config.TOOL_ROOT)
    return bool(cfg["blender"]["binary"]) or Path(cfg.blender_argv("x")[0]).exists()


needs_blender = pytest.mark.skipif(not blender_ok(), reason="no Blender configured")


@pytest.fixture(autouse=True)
def own_app_home(tmp_path_factory, monkeypatch):
    """Tests must never write into the owner's saved repos, sessions or voice choice."""
    monkeypatch.setenv("GM_HOME", str(tmp_path_factory.mktemp("gm-home")))


@pytest.fixture
def sandbox(tmp_path):
    return demo.make_sandbox(tmp_path / "repo", None)
