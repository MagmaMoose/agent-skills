#!/usr/bin/env python3
"""Reply to pull request review threads at most once each, and never outside a thread.

Reads a JSON array of ``{"thread_id": "PRRT_...", "body": "...", "resolve": true}`` and, for
each entry, posts the body as a reply in that review thread and resolves it. An entry is
skipped, never retried another way, when its thread is gone, already resolved, or already
holds a comment with the same text. It never opens a new thread: a reply that has no thread
to go to is reported, not posted.
"""

from __future__ import annotations

import argparse
import json
import subprocess  # nosec B404 - only ever runs the fixed `gh` argv below, never a shell
import sys
from pathlib import Path
from typing import Any

MAX_REPLIES = 50

_THREADS = """
query($owner:String!, $repo:String!, $pr:Int!, $after:String) {
  repository(owner:$owner, name:$repo) {
    pullRequest(number:$pr) {
      reviewThreads(first:100, after:$after) {
        pageInfo { hasNextPage endCursor }
        nodes { id isResolved comments(first:100) { nodes { body } } }
      }
    }
  }
}"""
_REPLY = """
mutation($threadId:ID!, $body:String!) {
  addPullRequestReviewThreadReply(input:{pullRequestReviewThreadId:$threadId, body:$body}) {
    comment { url }
  }
}"""
_RESOLVE = """
mutation($threadId:ID!) {
  resolveReviewThread(input:{threadId:$threadId}) { thread { isResolved } }
}"""


def _same(a: str, b: str) -> bool:
    return " ".join(a.split()) == " ".join(b.split())


def plan(replies: list[dict[str, Any]], threads: dict[str, dict[str, Any]], limit: int) -> list:
    """``(reply, action, reason)`` for each reply, where ``action`` is ``post``, ``resolve`` or ``skip``."""
    out: list[tuple[dict[str, Any], str, str]] = []
    answered: set[str] = set()
    for reply in replies:
        thread_id = str(reply.get("thread_id") or "")
        thread = threads.get(thread_id)
        body = str(reply.get("body") or "")
        if not body.strip():
            out.append((reply, "skip", "empty body"))
        elif thread is None:
            out.append((reply, "skip", "thread is gone; a new comment would start a new thread"))
        elif thread["isResolved"]:
            out.append((reply, "skip", "thread already resolved"))
        elif thread_id in answered:
            out.append((reply, "skip", "this run already replies to the thread"))
        elif any(_same(body, c["body"]) for c in thread["comments"]["nodes"]):
            if reply.get("resolve", True):
                # An earlier run posted the reply but failed to resolve: finish that, don't repost.
                answered.add(thread_id)
                out.append((reply, "resolve", "the thread already holds this reply"))
            else:
                out.append((reply, "skip", "the thread already holds this reply"))
        elif len(answered) >= limit:
            out.append((reply, "skip", f"over the limit of {limit} replies a run"))
        else:
            answered.add(thread_id)
            out.append((reply, "post", ""))
    return out


def _gh(query: str, **variables: Any) -> dict[str, Any]:
    args = ["gh", "api", "graphql", "-f", f"query={query}"]
    for name, value in variables.items():
        if value is not None:
            args += ["-F" if isinstance(value, int) else "-f", f"{name}={value}"]
    done = subprocess.run(args, capture_output=True, text=True, check=False)  # nosec B603 - fixed argv, no shell; values are passed as data
    if done.returncode != 0:
        raise RuntimeError(done.stderr.strip() or done.stdout.strip())
    return json.loads(done.stdout)


def _threads(owner: str, repo: str, pr: int) -> dict[str, dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    after = None
    while True:
        data = _gh(_THREADS, owner=owner, repo=repo, pr=pr, after=after)
        page = data["data"]["repository"]["pullRequest"]["reviewThreads"]
        found.update({node["id"]: node for node in page["nodes"]})
        if not page["pageInfo"]["hasNextPage"]:
            return found
        after = page["pageInfo"]["endCursor"]


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, help="OWNER/REPO")
    parser.add_argument("--pr", required=True, type=int)
    parser.add_argument("--replies", default=".git/triage-replies.json")
    parser.add_argument("--max", type=int, default=MAX_REPLIES)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    try:
        owner, repo = args.repo.split("/", 1)
        replies = json.loads(Path(args.replies).read_text(encoding="utf-8"))
        if not isinstance(replies, list):
            raise ValueError("the replies file must hold a JSON array")
        decisions = plan(replies, _threads(owner, repo, args.pr), args.max)
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1
    failed = 0
    for reply, action, reason in decisions:
        thread_id = reply.get("thread_id")
        if action == "skip":
            print(f"skipped {thread_id}: {reason}")
            continue
        if args.dry_run:
            print(f"would {action} {thread_id}")
            continue
        try:
            if action == "post":
                url = _gh(_REPLY, threadId=thread_id, body=reply["body"])
                print(f"replied {url['data']['addPullRequestReviewThreadReply']['comment']['url']}")
            if reply.get("resolve", True):
                _gh(_RESOLVE, threadId=thread_id)
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"failed {thread_id}: {exc}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
