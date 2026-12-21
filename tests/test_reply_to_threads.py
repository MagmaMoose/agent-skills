import importlib.util
import json
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "reply-to-threads.py"
_SPEC = importlib.util.spec_from_file_location("reply_to_threads", _SCRIPT)
rtt = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(rtt)


def _thread(*bodies, resolved=False):
    return {"isResolved": resolved, "comments": {"nodes": [{"body": b} for b in bodies]}}


def _actions(replies, threads, limit=50):
    return [(reply.get("thread_id"), action) for reply, action, _ in rtt.plan(replies, threads, limit)]


def test_each_open_thread_gets_one_reply_and_nothing_starts_a_new_one():
    threads = {"T1": _thread("Use a lock."), "T2": _thread("Old.", resolved=True), "T3": _thread("x")}
    replies = [
        {"thread_id": "T1", "body": "Fixed in abc."},
        {"thread_id": "T1", "body": "And this."},
        {"thread_id": "T2", "body": "Fixed."},
        {"thread_id": "T9", "body": "Fixed."},
        {"thread_id": "T3", "body": "  "},
    ]
    assert _actions(replies, threads) == [
        ("T1", "post"),
        ("T1", "skip"),
        ("T2", "skip"),
        ("T9", "skip"),
        ("T3", "skip"),
    ]


def test_a_reply_already_in_the_thread_is_resolved_not_posted_again():
    threads = {"T1": _thread("Bug.", "Fixed  in\nabc.")}
    assert _actions([{"thread_id": "T1", "body": "Fixed in abc."}], threads) == [("T1", "resolve")]
    unresolved = [{"thread_id": "T1", "body": "Fixed in abc.", "resolve": False}]
    assert _actions(unresolved, threads) == [("T1", "skip")]


def test_replies_past_the_limit_wait_for_the_next_run():
    threads = {"T1": _thread("a"), "T2": _thread("b")}
    replies = [{"thread_id": "T1", "body": "x"}, {"thread_id": "T2", "body": "y"}]
    assert _actions(replies, threads, limit=1) == [("T1", "post"), ("T2", "skip")]


def test_a_failing_thread_is_reported_and_the_rest_still_go_out(tmp_path, monkeypatch, capsys):
    replies = tmp_path / "replies.json"
    replies.write_text(
        json.dumps(
            [
                {"thread_id": "T1", "body": "Fixed in abc."},
                {"thread_id": "T2", "body": "Done before."},
                {"thread_id": "T3", "body": "Fixed."},
                {"thread_id": "T4", "body": "Gone."},
                {"thread_id": "T5", "body": "Noted.", "resolve": False},
            ]
        )
    )
    threads = {
        "T1": _thread("Bug."),
        "T2": _thread("Done before."),
        "T3": _thread("Bug."),
        "T5": _thread("Why?"),
    }
    monkeypatch.setattr(rtt, "_threads", lambda owner, repo, pr: threads)
    calls = []

    def gh(query, **variables):
        calls.append(("reply" if query is rtt._REPLY else "resolve", variables["threadId"]))
        if variables["threadId"] == "T3":
            raise RuntimeError("HTTP 502")
        return {"data": {"addPullRequestReviewThreadReply": {"comment": {"url": "https://x/1"}}}}

    monkeypatch.setattr(rtt, "_gh", gh)

    assert rtt.main(["--repo", "o/r", "--pr", "7", "--replies", str(replies)]) == 1
    assert calls == [
        ("reply", "T1"),
        ("resolve", "T1"),
        ("resolve", "T2"),
        ("reply", "T3"),
        ("reply", "T5"),
    ]
    out, err = capsys.readouterr()
    assert "skipped T4" in out
    assert "failed T3: HTTP 502" in err


def test_a_dry_run_posts_nothing(tmp_path, monkeypatch, capsys):
    replies = tmp_path / "replies.json"
    replies.write_text(json.dumps([{"thread_id": "T1", "body": "Fixed."}]))
    monkeypatch.setattr(rtt, "_threads", lambda owner, repo, pr: {"T1": _thread("Bug.")})
    monkeypatch.setattr(rtt, "_gh", lambda *a, **k: pytest.fail("a dry run called gh"))

    assert rtt.main(["--repo", "o/r", "--pr", "7", "--replies", str(replies), "--dry-run"]) == 0
    assert "would post T1" in capsys.readouterr().out


def test_a_replies_file_that_is_not_a_list_stops_before_any_call(tmp_path, monkeypatch, capsys):
    replies = tmp_path / "replies.json"
    replies.write_text(json.dumps({"thread_id": "T1"}))
    monkeypatch.setattr(rtt, "_threads", lambda *a: pytest.fail("read threads for a bad file"))

    assert rtt.main(["--repo", "o/r", "--pr", "7", "--replies", str(replies)]) == 1
    assert "JSON array" in capsys.readouterr().err


def test_gh_types_numbers_and_leaves_out_unset_values(monkeypatch):
    seen = []

    def run(args, **kwargs):
        seen.append(args)
        return rtt.subprocess.CompletedProcess(args, 0, stdout='{"data": {}}', stderr="")

    monkeypatch.setattr(rtt.subprocess, "run", run)
    assert rtt._gh("Q", owner="o", pr=7, after=None) == {"data": {}}
    assert seen == [["gh", "api", "graphql", "-f", "query=Q", "-f", "owner=o", "-F", "pr=7"]]


def test_gh_raises_what_gh_printed(monkeypatch):
    failed = rtt.subprocess.CompletedProcess([], 1, stdout="", stderr="HTTP 401\n")
    monkeypatch.setattr(rtt.subprocess, "run", lambda args, **kwargs: failed)
    with pytest.raises(RuntimeError, match="HTTP 401"):
        rtt._gh("Q")


def test_threads_reads_every_page(monkeypatch):
    pages = iter(
        [
            {"nodes": [{"id": "T1"}], "pageInfo": {"hasNextPage": True, "endCursor": "c1"}},
            {"nodes": [{"id": "T2"}], "pageInfo": {"hasNextPage": False, "endCursor": None}},
        ]
    )
    cursors = []

    def gh(query, **variables):
        cursors.append(variables["after"])
        return {"data": {"repository": {"pullRequest": {"reviewThreads": next(pages)}}}}

    monkeypatch.setattr(rtt, "_gh", gh)
    assert set(rtt._threads("o", "r", 7)) == {"T1", "T2"}
    assert cursors == [None, "c1"]
