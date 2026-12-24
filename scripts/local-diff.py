#!/usr/bin/env python3
"""Write the changes on this machine that the base branch does not have to a diff file.

Covers what `git diff` leaves out: commits not pushed yet, staged and unstaged edits together, and
new files git does not track. It works on a copy of the index, so what the user has staged stays as
it is. A file whose name says it holds a credential is named, never shown, and a repository's own
diff drivers are not run: one that decrypts would put the secret in the diff.
"""

from __future__ import annotations

import argparse
import fnmatch
import os
import shutil
import subprocess  # nosec B404 - only ever runs git with a fixed argv, never a shell
import sys
import tempfile
from pathlib import Path

CREDENTIAL_NAMES = (
    ".env",
    ".env.*",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    "*.jks",
    "*.keystore",
    "id_rsa",
    "id_dsa",
    "id_ecdsa",
    "id_ed25519",
    ".npmrc",
    ".pypirc",
    ".netrc",
    ".git-credentials",
    "kubeconfig",
    "*.kubeconfig",
    "credentials.json",
    "credentials",
    "*.tfvars",
    "*.tfvars.json",
    "*.tfstate",
    "*.tfstate.*",
    ".dockercfg",
    ".htpasswd",
    "service-account*.json",
    "secrets.y*ml",
)
ENV_TEMPLATES = {".env.example", ".env.sample", ".env.template", ".env.dist"}
DIFF = ("diff", "--no-ext-diff", "--no-textconv", "--no-color", "--no-relative")


def is_credential(path: str) -> bool:
    name = path.rsplit("/", 1)[-1].lower()
    return name not in ENV_TEMPLATES and any(fnmatch.fnmatch(name, p) for p in CREDENTIAL_NAMES)


def git(*args: str, env: dict[str, str] | None = None, check: bool = True) -> str:
    """git's output, or "" when it fails and ``check`` is off."""
    # core.quotePath=off: a path with an accent reads as it is spelled, in every command below.
    argv = ["git", "-c", "core.quotePath=off", *args]
    run = subprocess.run(argv, capture_output=True, env=env, check=False)  # nosec B603
    if run.returncode == 0:
        return run.stdout.decode(errors="surrogateescape")
    if check:
        sys.exit(f"git {args[0]} failed: {run.stderr.decode(errors='replace').strip()}")
    return ""


def default_base() -> str:
    """The remote's default branch as this clone last saw it, else a local one, else ""."""
    remote = git("symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD", check=False)
    for ref in (remote.strip(), "origin/main", "origin/master", "main", "master"):
        if ref and git("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}", check=False):
            return ref
    return ""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--base", help="the branch or commit to compare with (default: origin's)")
    scope.add_argument("--uncommitted", action="store_true", help="only what is not committed")
    scope.add_argument("--staged", action="store_true", help="only what is staged")
    parser.add_argument("paths", nargs="*", help="only these files or folders")
    args = parser.parse_args(argv)

    head = git("rev-parse", "--verify", "--quiet", "HEAD", check=False).strip()
    # Before the first commit there is nothing to compare with but the empty tree.
    start = head or git("hash-object", "-t", "tree", os.devnull).strip()
    what = "staged changes" if args.staged else "uncommitted changes"
    if head and not (args.uncommitted or args.staged):
        base = args.base or default_base()
        if base:
            start = git("merge-base", base, "HEAD").strip()
            what = f"everything since {base}"
        else:
            # Quiet here would read as "clean": the commits on this branch would go unreviewed.
            print(
                "warning: no base branch found, so commits are not included; "
                "pass --base <ref> to review them",
                file=sys.stderr,
            )

    with tempfile.TemporaryDirectory() as scratch:
        env = {**os.environ, "GIT_LITERAL_PATHSPECS": "0"}
        diff = [*DIFF, "--cached"] if args.staged else [*DIFF]
        if not args.staged:
            index = Path(git("rev-parse", "--git-path", "index").strip())
            env["GIT_INDEX_FILE"] = str(Path(scratch, "index"))
            if index.exists():
                shutil.copyfile(index, env["GIT_INDEX_FILE"])
            git("add", "--intent-to-add", "--", ":/", env=env)
        names = git(*diff, "--no-renames", "--name-only", "-z", start, "--", *args.paths, env=env)
        changed = [name for name in names.split("\0") if name]
        hidden = [name for name in changed if is_credential(name)]
        only = [*args.paths, *(f":(top,literal,exclude){name}" for name in hidden)]
        text = git(*diff, "--find-renames", start, "--", *only, env=env)
        stat = git(*diff, "--find-renames", "--stat=110", start, "--", *only, env=env)

    if not changed:
        print(f"Nothing to review: no {what}.")
        return 0
    out = Path(git("rev-parse", "--git-path", "local-review.diff").strip()).resolve()
    out.write_text(text, encoding="utf-8", errors="surrogateescape")
    print(f"Reviewing {what}, from {start[:12]}.")
    print(f"Diff: {out} ({len(text.splitlines())} lines)")
    if hidden:
        tracked = set(git("ls-files", "-z", "--", ":/").split("\0"))
        print("Credential files by name, not shown:")
        for name in hidden:
            print(f"  {name}" + ("" if name in tracked else " (not tracked, not ignored)"))
    print(stat, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
