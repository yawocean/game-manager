"""Full access, the owner's switch: the Lead and workers edit and run anything, without asking.

Off until the owner turns it on on their own computer; a repository cannot turn it on."""
from . import appstate
from .util import read_json, write_json

NOTE = ("The owner has turned on full access: you may edit files and run commands yourself when that "
        "is the quickest way, despite anything above saying you cannot. Do not delete or overwrite "
        "work you did not make unless the request needs it, and say what you changed.")


def on():
    return read_json(appstate.home() / "access.json", {}).get("full", False) is True


def workers():
    """Workers are allowed unless the owner has switched to limited access."""
    return read_json(appstate.home() / "access.json", {}).get("full") is not False


def switch(value):
    appstate.home().mkdir(parents=True, exist_ok=True)
    write_json(appstate.home() / "access.json", {"full": bool(value)})
