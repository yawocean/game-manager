"""Scripted stand-in for a model worker that authors the export recipe."""
import shutil

from gm.pool import emit

for name in ("export_prop.py", "export_prop.json"):
    shutil.copyfile(f"tools/{name}", f"recipes/{name}")
    emit("wrote", path=f"recipes/{name}")
