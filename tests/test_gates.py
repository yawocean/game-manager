import sys

from gm import cli, gates
from gm.util import git


def test_gates_run_on_the_committed_files_and_anything_wrong_blocks(tmp_path):
    repo = tmp_path / "game"
    repo.mkdir()
    git(repo, "init", "-q")
    git(repo, "config", "user.email", "t@t")
    git(repo, "config", "user.name", "t")
    (repo / "a.txt").write_text("good")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "one")
    (repo / "a.txt").write_text("edited but not committed")
    look = f'"{sys.executable}" -c "import sys; sys.exit(open(\'a.txt\').read() != \'good\')"'
    assert cli.main(["--repo", str(repo), "gate", "add", look]) == 0
    assert gates.commands(repo) == [look] and gates.check(repo, "HEAD") == []
    gates.save(repo, [look, "no-such-tool-here"])
    assert len(gates.check(repo, "HEAD")) == 1
    cli.main(["--repo", str(repo), "gate", "clear"])
    assert gates.commands(repo) == []
