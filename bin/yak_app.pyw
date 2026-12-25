"""What the desktop shortcut runs (pythonw: no console, so output goes to a log)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from gm import appstate, cli  # noqa: E402

appstate.home().mkdir(parents=True, exist_ok=True)
sys.stdout = sys.stderr = open(appstate.home() / "yak.log", "a", encoding="utf-8", buffering=1)
raise SystemExit(cli.main(["--repo", sys.argv[1], "app", "--voice"]))
