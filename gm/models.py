"""Resolve owner-requested model labels against the provider catalog. Never substitute."""
import os

EFFORTS = ("low", "medium", "high", "xhigh", "max")
# what the app offers. The CLI is still held to the one asked for: an unavailable model is an error.
CHOICES = {"claude-opus-5-6": "Opus 5.6", "claude-sonnet-5-6": "Sonnet 5.6", "claude-haiku-5-5": "Haiku 5.5",
           "claude-fable-5-2": "Fable 5.2", "claude-opus-5-5": "Opus 5.5", "claude-sonnet-5-5": "Sonnet 5.5"}


class ModelCallsDisabled(RuntimeError):
    pass


def calls_enabled() -> bool:
    return os.environ.get("GM_MODEL_CALLS") != "disabled"


def fetch_catalog():
    """[{id, display_name}] or (None, reason). Listing models is not an inference call."""
    if not calls_enabled():
        return None, "model calls disabled"
    try:
        import anthropic
    except ImportError:
        return None, "anthropic SDK not installed"
    try:
        return [{"id": m.id, "display_name": m.display_name}
                for m in anthropic.Anthropic().models.list()], None
    except Exception as e:  # no credentials, network refused, ...
        return None, f"catalog unavailable: {type(e).__name__}"


def resolve(roles: dict, catalog, reason=None) -> dict:
    out = {}
    for role, want in roles.items():
        r = {"label": want["label"], "effort": want["effort"], "id": None, "available": False}
        if want["effort"] not in EFFORTS:
            r["why"] = f"unknown effort {want['effort']!r}"
        elif catalog is None:
            r["why"] = reason or "no provider catalog"
        else:
            pinned = want.get("id")
            names = {f"claude {want['label']}".lower(), want["label"].lower()}
            hits = [m for m in catalog
                    if (m["id"] == pinned if pinned else m["display_name"].lower() in names)]
            if len(hits) == 1:
                r.update(id=hits[0]["id"], available=True)
            else:
                near = [m["id"] for m in catalog
                        if want["label"].split()[0].lower() in m["id"]]
                r["why"] = f"no exact match; owner may pin one of {near}"
        out[role] = r
    return out
