"""Trusted checks over inspector facts. Candidate code never decides its own verdict.
Each check returns (status, expected, actual, fix)."""
import re
from pathlib import Path

from .util import read_json

PASS, FAIL, INCONCLUSIVE = "PASS", "FAIL", "INCONCLUSIVE"


def _bad(offenders, expected, fix):
    return (FAIL if offenders else PASS), expected, offenders or "ok", fix


def _meshes(f):
    return {n: o for n, o in f["objects"].items() if o["type"] == "MESH"}


def names(c):
    pat = c["limits"]["name_pattern"]
    return _bad([n for n in c["source"]["objects"] if not re.match(pat, n)], pat, "rename object")


def collections(c):
    ok = set(c["limits"]["allowed_collections"])
    return _bad({n: o["collections"] for n, o in c["source"]["objects"].items()
                 if set(o["collections"]) - ok}, sorted(ok), "move object to an allowed collection")


def origin(c):
    tol = c["limits"]["position_tolerance"]
    return _bad({n: o["location"] for n, o in c["source"]["objects"].items()
                 if any(abs(v) > tol for v in o["location"])}, "[0,0,0]", "move origin to world zero")


def tri_budget(c):
    total = sum(o["triangles"] for o in _meshes(c["export"]).values())
    cap = c["limits"]["max_triangles"]
    if not _meshes(c["export"]):
        return FAIL, f"1..{cap}", 0, "export contains no mesh"
    return _bad({"triangles": total} if total > cap else {}, f"<= {cap}", "decimate or raise budget")


def materials(c):
    return _bad({n: o["missing_textures"] or "no material" for n, o in _meshes(c["source"]).items()
                 if not o["materials"] or o["missing_textures"]},
                "material assigned, textures load", "assign material / relink texture")


def finite(c):
    ok = c["source"]["finite"] and c["export"]["finite"]
    return (PASS if ok else FAIL), True, ok, "remove NaN/inf transforms"


def manifest_objects(c):
    """What the game loads by name must exist in the exported file."""
    want = c["manifest"].get("objects", [])
    return _bad([n for n in want if n not in c["export"]["objects"]], want,
                "export these names or update the manifest (owner approval)")


def roundtrip(c):
    tol, src, exp = c["limits"]["position_tolerance"], _meshes(c["source"]), _meshes(c["export"])
    diff = {}
    if sorted(src) != sorted(exp):
        diff["meshes"] = {"source": sorted(src), "export": sorted(exp)}
    for n in set(src) & set(exp):
        if src[n]["triangles"] != exp[n]["triangles"]:
            diff[n] = "triangle count"
        elif any(abs(a - b) > tol for k in ("bbox_min", "bbox_max")
                 for a, b in zip(src[n][k], exp[n][k])):
            diff[n] = {"source": src[n]["bbox_max"], "export": exp[n]["bbox_max"]}
    return _bad(diff, f"export == source within {tol}", "fix export settings")


def bone_ids(c):
    want = c["manifest"].get("bones", [])
    got = sorted({b for o in c["export"]["objects"].values() for b in o.get("bones", [])})
    return _bad({} if got == sorted(want) else {"got": got}, sorted(want), "match published bone IDs")


def animation(c):
    spec, diff = c["manifest"].get("actions", {}), {}
    tol = c["limits"]["pose_tolerance"]
    for name, a in spec.items():
        got = c["source"]["actions"].get(name)
        if not got or name not in c["export"]["actions"]:
            diff[name] = "missing"
        elif got["frames"] != a["frames"]:
            diff[name] = {"frames": got["frames"]}
        elif a.get("loop") and got.get("loop_error", 1) > tol:
            diff[name] = {"loop_error": got.get("loop_error")}
    return _bad(diff, spec, "fix clip length or first/last pose")


BUILTIN = {f.__name__: f for f in (names, collections, origin, tri_budget, materials, finite,
                                   manifest_objects, roundtrip, bone_ids, animation)}


def lint(rule, facts):
    """Declarative rule: every object's `field` must equal `value` within `tolerance`."""
    tol = rule.get("tolerance", 0.0)
    off = {n: o[rule["field"]] for n, o in facts["objects"].items()
           if rule["field"] in o and o["type"] in rule.get("types", ["MESH", "ARMATURE"])
           and any(abs(a - b) > tol for a, b in zip(o[rule["field"]], rule["value"]))}
    fix = "; ".join(f"{n}.{rule['field']}: got {v}, want {rule['value']}. {rule['fix']}"
                    for n, v in off.items()) or rule["fix"]
    return (FAIL if off else PASS), rule["value"], off or "ok", fix


def load_rules(repo):
    return [read_json(p) for p in sorted(Path(repo, "rules").glob("*.json"))]


def run(ctx, required, rules=()):
    out = []
    for cid in sorted((set(required) | set(BUILTIN)) - {r['id'] for r in rules}):
        if cid not in BUILTIN:
            out.append({"id": cid, "required": True, "status": INCONCLUSIVE,
                        "expected": "a known check", "actual": "unknown", "fix": "", "version": 0})
            continue
        status, exp, act, fix = BUILTIN[cid](ctx)
        out.append({"id": cid, "required": cid in required, "status": status, "expected": exp,
                    "actual": act, "fix": fix, "version": 1})
    for rule in rules:
        status, exp, act, fix = lint(rule, ctx["source"])
        out.append({"id": rule["id"], "required": rule["id"] in required, "status": status,
                    "expected": exp, "actual": act, "fix": fix, "version": rule["version"]})
    return out


def verdict(results):
    req = [r["status"] for r in results if r["required"]]
    if FAIL in req:
        return FAIL
    return PASS if req and all(s == PASS for s in req) else INCONCLUSIVE
