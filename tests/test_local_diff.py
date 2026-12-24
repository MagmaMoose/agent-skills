import subprocess
import sys
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "local-diff.py"


class Repo:
    def __init__(self, path: Path) -> None:
        self.path = path

    def git(self, *args: str) -> str:
        run = subprocess.run(
            ["git", *args], cwd=self.path, capture_output=True, text=True, check=True
        )
        return run.stdout

    def write(self, name: str, text: str) -> None:
        path = self.path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def commit(self, message: str) -> None:
        self.git("add", "-A")
        self.git("commit", "-qm", message)

    def run(self, *args: str, cwd: str = ".") -> tuple[int, str, str]:
        """The exit code, what it printed, and the diff it wrote."""
        run = subprocess.run(
            [sys.executable, str(_SCRIPT), *args],
            cwd=self.path / cwd,
            capture_output=True,
            text=True,
            check=False,
        )
        written = self.path / ".git" / "local-review.diff"
        return run.returncode, run.stdout + run.stderr, written.read_text() if written.exists() else ""


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A branch two edits ahead of main: one committed, then one of each kind that is not."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for name in ("GIT_CONFIG_GLOBAL", "GIT_INDEX_FILE", "GIT_DIR", "XDG_CONFIG_HOME"):
        monkeypatch.delenv(name, raising=False)
    (tmp_path / ".gitconfig").write_text(
        "[user]\n\tname = t\n\temail = t@example.invalid\n[init]\n\tdefaultBranch = main\n"
        "[core]\n\thooksPath = /dev/null\n"
    )
    (tmp_path / "repo").mkdir()
    made = Repo(tmp_path / "repo")
    made.git("init", "-q")
    made.write("app.py", "one = 1\n")
    made.write("gone.py", "old = True\n")
    made.write(".gitignore", "build/\n")
    made.commit("base")
    made.git("checkout", "-q", "-b", "feature")
    made.write("committed.py", "committed = 1\n")
    made.commit("feat: a commit")
    made.write("staged.py", "staged = 1\n")
    made.git("add", "staged.py")
    made.write("app.py", "one = 2\n")
    made.write("src/untracked file.py", "untracked = 1\n")
    made.write("build/out.js", "ignored\n")
    (made.path / "gone.py").unlink()
    return made


def test_it_covers_commits_edits_and_untracked_files_and_leaves_the_index_alone(repo):
    before = repo.git("status", "--porcelain")
    code, said, diff = repo.run()
    assert code == 0 and "everything since main" in said
    for added in ("+committed = 1", "+staged = 1", "+one = 2", "+untracked = 1"):
        assert added in diff
    assert "-old = True" in diff
    assert "ignored" not in diff
    assert "src/untracked file.py" in said
    assert repo.git("status", "--porcelain") == before


@pytest.mark.parametrize(
    ("args", "shows", "leaves_out"),
    [
        (["--uncommitted"], ["+staged = 1", "+one = 2", "+untracked = 1"], ["committed = 1"]),
        (["--staged"], ["+staged = 1"], ["committed = 1", "one = 2", "untracked = 1"]),
        (["--base", "HEAD"], ["+one = 2"], ["committed = 1"]),
        (["src"], ["+untracked = 1"], ["committed = 1", "one = 2"]),
    ],
)
def test_the_scope_can_be_narrowed(repo, args, shows, leaves_out):
    code, _said, diff = repo.run(*args)
    assert code == 0
    assert all(line in diff for line in shows)
    assert not any(line in diff for line in leaves_out)


def test_a_path_is_read_from_the_folder_it_runs_in(repo):
    _code, _said, diff = repo.run("untracked file.py", cwd="src")
    assert "+untracked = 1" in diff and "one = 2" not in diff


def test_a_credential_file_is_named_and_never_shown(repo):
    repo.write("config/.env", "TOKEN=hunter2\n")
    repo.write("certs/server.key", "hunter2\n")
    repo.git("add", "certs/server.key")
    repo.write(".env.example", "TOKEN=\n")
    _code, said, diff = repo.run()
    assert "hunter2" not in diff and "hunter2" not in said
    assert "config/.env (not tracked, not ignored)" in said
    assert "  certs/server.key\n" in said
    assert "+TOKEN=" in diff


def test_a_diff_driver_that_decrypts_is_not_run(repo):
    repo.write(".gitattributes", "*.enc diff=decrypt\n")
    repo.git("config", "diff.decrypt.textconv", "echo decrypted-secret; true")
    repo.write("values.enc", "ciphertext\n")
    _code, _said, diff = repo.run()
    assert "+ciphertext" in diff and "decrypted-secret" not in diff


def test_a_repository_with_no_commit_yet_shows_every_file(tmp_path, repo):
    (tmp_path / "new").mkdir()
    new = Repo(tmp_path / "new")
    new.git("init", "-q")
    new.write("a.py", "a = 1\n")
    code, said, diff = new.run()
    assert code == 0 and "uncommitted changes" in said and "+a = 1" in diff


def test_nothing_to_review_and_a_base_that_does_not_exist(repo):
    repo.commit("the rest")
    code, said, _diff = repo.run("--uncommitted")
    assert code == 0 and said == "Nothing to review: no uncommitted changes.\n"
    code, said, _diff = repo.run("--base", "nope")
    assert code != 0 and "merge-base failed" in said


@pytest.mark.parametrize(
    "name",
    [
        ".aws/credentials",
        "infra/prod.tfvars",
        "infra/terraform.tfstate",
        "infra/terraform.tfstate.backup",
        ".dockercfg",
        "web/.htpasswd",
        "gcp/service-account-prod.json",
        "k8s/secrets.yaml",
        "k8s/secrets.yml",
    ],
)
def test_common_credential_files_are_named_and_never_shown(repo, name):
    repo.write(name, "hunter2\n")
    _code, said, diff = repo.run()
    assert "hunter2" not in diff and "hunter2" not in said
    assert f"  {name} (not tracked, not ignored)" in said


def test_a_missing_base_branch_is_warned_about_not_skipped_quietly(repo):
    repo.git("branch", "-m", "main", "trunk")
    code, said, diff = repo.run()
    assert code == 0 and "warning: no base branch found" in said and "--base <ref>" in said
    assert "uncommitted changes" in said and "committed = 1" not in diff
    code, said, _diff = repo.run("--uncommitted")
    assert "warning" not in said
