import json, threading, urllib.error, urllib.request
from http.server import ThreadingHTTPServer

import pytest

from gm import brain, contracts, setup, ui
from gm.util import git


@pytest.fixture
def game(tmp_path):
    repo = tmp_path / "game"
    setup.init(repo)
    git(repo, "config", "user.name", "t")
    git(repo, "config", "user.email", "t@t.invalid")
    return repo


def test_seed_is_clean_and_graph_has_links(game):
    assert brain.lint(game) == []
    g = brain.graph(game)
    assert len(g["nodes"]) == 6 and ["ingest", "llm-wiki"] in g["edges"]


def test_job_record_grows_graph_and_leaves_tree_clean(game):
    t = contracts.Task(id="a", brief="crate", owned_paths=("assets/",), artifacts=("assets/crate.blend",),
                       criteria=("c",), if_blocked="x")
    brain.record_job(game, "crate-1", "export_prop", [t], "merged")
    assert ["crate", "job-crate-1"] in brain.graph(game)["edges"] or ["crate", "crate-1"] in brain.graph(game)["edges"]
    assert git(game, "status", "--porcelain", "--untracked-files=no") == ""


def test_lint_finds_broken_and_raw_is_immutable(game, tmp_path):
    brain.write_page(game, "concepts", "x", "X", "s", "[[nowhere]]")
    assert any("broken link [[nowhere]]" in m for m in brain.lint(game))
    src = tmp_path / "karpathy-llm-wiki.md"
    src.write_text("different")
    with pytest.raises(FileExistsError):
        brain.add_raw(game, src)


def test_app_requires_token_and_local_host(game):
    app = ui.App(game)
    server = ThreadingHTTPServer(("127.0.0.1", 0), ui.handler(app))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"

    def get(path, **headers):
        try:
            with urllib.request.urlopen(urllib.request.Request(base + path, headers=headers)) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, b""
    assert get("/api/graph")[0] == 403
    assert get("/api/graph", **{"X-Token": app.token, "Host": "evil.example"})[0] == 403
    status, body = get("/api/graph", **{"X-Token": app.token})
    assert status == 200 and json.loads(body)["nodes"]
    assert b"no page" in get("/api/page?id=../../gm.toml", **{"X-Token": app.token})[1]
    server.shutdown()


def test_failed_job_creates_no_asset_page(game):
    t = contracts.Task(id="a", brief="b", owned_paths=("assets/",), artifacts=("assets/ghost.blend",),
                       criteria=("c",), if_blocked="x")
    brain.record_job(game, "g-1", "export_prop", [t], "failed")
    assert "ghost" not in brain.pages(game) and brain.lint(game) == []
