from gm import improve


def test_later_step_failure_is_not_blamed_on_passing_pytest(sandbox):
    """Compound command: pytest passed, a later script crashed. Still recorded, correctly named."""
    improve.hook(sandbox, "failure", {
        "tool_name": "Bash", "tool_input": {"command": "pytest -q; python3 shot.py"},
        "error": "Exit code 1\n29 passed in 3s\nModuleNotFoundError: No module named 'x'"})
    assert [i["requirement"] for i in improve.open_incidents(sandbox)] == ["bash step-after-pytest succeeds"]


def test_real_pytest_failure_keeps_its_name(sandbox):
    improve.hook(sandbox, "failure", {"tool_name": "Bash", "tool_input": {"command": "pytest -q"},
                                      "error": "Exit code 1\n1 failed, 28 passed in 3s"})
    assert improve.open_incidents(sandbox)[0]["requirement"] == "bash pytest succeeds"
