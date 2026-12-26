import pytest

from gm import demo, improve
from gm.util import git


def test_same_mistake_dedupes_and_recurrence_reopens(sandbox):
    a = improve.capture(sandbox, "proof", "r", "boom at /tmp/a/x.py line 3 commit abcdef1234")
    b = improve.capture(sandbox, "proof", "r", "boom at /tmp/b/y.py line 9 commit 99999abcde")
    assert a["id"] == b["id"] and b["count"] == 2
    improve.defer(sandbox, a["id"], "owner call")
    assert not improve.open_incidents(sandbox)
    improve.capture(sandbox, "proof", "r", "boom at /tmp/c/z.py line 1 commit 1234567aaa")
    assert improve.open_incidents(sandbox)


def test_stop_hook_blocks_once(sandbox):
    assert improve.hook(sandbox, "stop", {})[0] == 0
    improve.hook(sandbox, "failure", {"tool_name": "Bash", "error": "Exit code 1",
                                      "tool_input": {"command": "blender -b x API_KEY=abc123"}})
    code, msg = improve.hook(sandbox, "stop", {})
    assert code == 2 and "gm resolve" in msg
    assert "abc123" not in str(improve.all_incidents(sandbox))
    assert improve.hook(sandbox, "stop", {"stop_hook_active": True})[0] == 0


def test_ordinary_command_failure_ignored(sandbox):
    improve.hook(sandbox, "failure", {"tool_name": "Bash", "tool_input": {"command": "ls nope"}})
    assert not improve.all_incidents(sandbox)


def test_regression_fix_needs_fail_then_pass_and_no_loosening(sandbox):
    pytest.importorskip("pytest")
    repo = sandbox.repo
    (repo / "tools/calc.py").write_text("def add(a, b):\n    return a - b\n")
    demo.commit(repo, "bug")
    before = git(repo, "rev-parse", "HEAD")
    inc = improve.capture(sandbox, "run", "calc", "add is wrong")
    (repo / "tests").mkdir()
    (repo / "tests/test_calc.py").write_text(
        "import sys\nsys.path.insert(0, 'tools')\nfrom calc import add\n\n"
        "def test_add():\n    assert add(1, 2) == 3\n")
    with pytest.raises(ValueError, match="does not pass"):
        improve.resolve(sandbox, inc["id"], "regression", test="tests/test_calc.py", before=before)
    (repo / "tools/calc.py").write_text("def add(a, b):\n    return a + b\n")
    improve.resolve(sandbox, inc["id"], "regression", test="tests/test_calc.py", before=before)
    assert improve.pitfalls(repo)
    demo.commit(repo, "fix")
    fixed = git(repo, "rev-parse", "HEAD")
    with pytest.raises(ValueError, match="before the fix"):  # test that never failed proves nothing
        improve.resolve(sandbox, inc["id"], "regression", test="tests/test_calc.py", before=fixed)
    (repo / "tests/test_calc.py").write_text("def test_add():\n    pass\n")
    with pytest.raises(PermissionError):
        improve.resolve(sandbox, inc["id"], "refactor", test="tests/test_calc.py", before=fixed)


def test_slowdown_is_recorded(sandbox):
    for _ in range(5):
        improve.observe(sandbox, "run", "x", 10, True)
    improve.observe(sandbox, "run", "x", 40, True)
    assert improve.open_incidents(sandbox)[0]["kind"] == "repeated-steps"
