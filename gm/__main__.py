import os, subprocess, sys

if os.name == "nt" and not sys.flags.utf8_mode:  # Windows would read and write cp1252
    raise SystemExit(subprocess.call([sys.executable, "-X", "utf8", "-m", "gm", *sys.argv[1:]],
                                     env={**os.environ, "PYTHONUTF8": "1"}))

from .cli import main

raise SystemExit(main())
