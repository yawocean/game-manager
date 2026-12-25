"""What the desktop shortcut runs (pythonw: no console, so output goes to a log)."""
import os, subprocess, sys
from pathlib import Path

if os.name == "nt":  # with no console of our own, each console child (claude, git) would open a black window
    _popen = subprocess.Popen.__init__

    def _quiet(self, *args, **kwargs):
        kwargs["creationflags"] = kwargs.get("creationflags", 0) | subprocess.CREATE_NO_WINDOW
        _popen(self, *args, **kwargs)

    subprocess.Popen.__init__ = _quiet

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from gm import appstate, cli  # noqa: E402

appstate.home().mkdir(parents=True, exist_ok=True)
sys.stdout = sys.stderr = open(appstate.home() / "yak.log", "a", encoding="utf-8", buffering=1)
raise SystemExit(cli.main(["--repo", sys.argv[1], "app", "--voice"]))
