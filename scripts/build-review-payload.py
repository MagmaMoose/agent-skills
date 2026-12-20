#!/usr/bin/env python3
"""Build and validate GitHub PR review payloads without hand-escaped Markdown."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any


VALID_EVENTS = {"APPROVE", "COMMENT", "REQUEST_CHANGES"}
COMMENT_MAX_WORDS = 100

_MARKERS = (("\u26d4", 0), ("\U0001f7e1", 1), ("\U0001f4ac", 2))
_DECLARED = {"blocking": 0, "blocker": 0, "should_fix": 1, "shouldfix": 1, "nit": 2}
_TITLE = re.compile(r"\*\*([^*\n]+?)\*\*")
_BULLET = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s")
_HEADING = re.compile(r"^\s*#{1,6}\s")
_FENCE = re.compile(r"^\s*(?:```|~~~)")
_INLINE_CODE = re.compile(r"`[^`]*`")
_HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_COMMIT_TITLE = re.compile(r"^\s*commit title\b", re.IGNORECASE)


def _read_text(path: str | Path) -> str:
    return Path(path).read_text(encoding="utf-8")


def _reject_literal_newlines(label: str, text: str) -> None:
    if "\\n" in text:
        raise ValueError(
            f"{label} contains literal '\\\\n'. Use real Markdown line breaks, "
            "not double-escaped newline sequences."
        )


def _prose(text: str) -> str:
    """``text`` without fenced code blocks and inline code spans."""
    kept: list[str] = []
    fenced = False
    for line in text.split("\n"):
        if _FENCE.match(line):
            fenced = not fenced
        elif not fenced:
            kept.append(_INLINE_CODE.sub("", line))
    return "\n".join(kept)


def comment_words(body: str) -> int:
    """Words of prose in an inline comment: not its title line, code, hidden marks or the
    commit title under a suggestion."""
    lines = _prose(_HTML_COMMENT.sub("", body)).split("\n")
    first = next((i for i, line in enumerate(lines) if line.strip()), None)
    counted = [
        line for i, line in enumerate(lines) if i != first and not _COMMIT_TITLE.match(line)
    ]
    return len(re.findall(r"\S+", "\n".join(counted)))


def _rank(comment: dict[str, Any]) -> int:
    """0 for a blocker, 1 for a should-fix, 2 for a nit: the ``severity`` field, else the marker
    the comment opens with, else any marker in it, else a should-fix."""
    declared = str(comment.get("severity") or "").strip().lower()
    declared = declared.replace("-", "_").replace(" ", "_")
    if declared in _DECLARED:
        return _DECLARED[declared]
    body = str(comment.get("body") or "")
    lead = body.lstrip()
    for marker, rank in _MARKERS:
        if lead.startswith(marker):
            return rank
    if lead.lower().startswith("nit:"):
        return 2
    return next((rank for marker, rank in _MARKERS if marker in body), 1)


def _where(comment: dict[str, Any]) -> str:
    path, start, line = comment.get("path"), comment.get("start_line"), comment.get("line")
    return f"{path}:{start}-{line}" if start not in (None, line) else f"{path}:{line}"


def _title(comment: dict[str, Any]) -> str:
    body = str(comment.get("body") or "")
    first = next((line for line in body.split("\n") if line.strip()), "")
    found = _TITLE.search(first)
    if found:
        return found.group(1).strip()
    words = re.sub(r"^[\s\u26d4\U0001f7e1\U0001f4ac]+", "", _prose(first)).split()
    if not words:
        return "(see the diff)"
    return " ".join(words[:12]) + ("\u2026" if len(words) > 12 else "")


def findings_index(comments: list[dict[str, Any]], body: str) -> str:
    """One line per inline comment, most severe first. One a bullet of ``body`` already lists at
    its location is not listed again."""
    listed = "\n".join(line for line in body.split("\n") if _BULLET.match(line))
    marks = {rank: marker for marker, rank in _MARKERS}
    ranked = sorted(range(len(comments)), key=lambda i: (_rank(comments[i]), i))
    return "\n".join(
        f"- {marks[_rank(comments[i])]} **{_title(comments[i])}** \u00b7 `{_where(comments[i])}`"
        for i in ranked
        if f"`{_where(comments[i])}`" not in listed
    )


def with_index(body: str, index: str) -> str:
    """``body`` with ``index`` after its bottom line, or after its first paragraph without one."""
    lines = body.split("\n")
    at = next(
        (i for i, line in enumerate(lines) if line.lstrip().startswith("**Bottom line")), None
    )
    if at is None:
        at = next(
            (i for i, line in enumerate(lines) if line.strip() and not _HEADING.match(line)), None
        )
    if at is None:
        return f"{body}\n\n{index}" if body.strip() else index
    end = at
    while end < len(lines) and lines[end].strip():
        end += 1
    lines[end:end] = ["", index]
    return "\n".join(lines)


def _load_comments(path: str | None) -> list[dict[str, Any]]:
    if not path:
        return []
    comments_path = Path(path)
    comments = json.loads(comments_path.read_text(encoding="utf-8"))
    if not isinstance(comments, list):
        raise ValueError("comments file must contain a JSON array")

    out: list[dict[str, Any]] = []
    for index, raw in enumerate(comments, start=1):
        if not isinstance(raw, dict):
            raise ValueError(f"comment {index} must be a JSON object")
        comment = dict(raw)
        body_file = comment.pop("body_file", None)
        if body_file:
            body_path = Path(body_file)
            if not body_path.is_absolute():
                body_path = comments_path.parent / body_path
            comment["body"] = body_path.read_text(encoding="utf-8")
        body = comment.get("body")
        if not isinstance(body, str) or not body.strip():
            raise ValueError(f"comment {index} must include non-empty body or body_file")
        _reject_literal_newlines(f"comment {index} body", body)
        words = comment_words(body)
        if words > COMMENT_MAX_WORDS:
            raise ValueError(
                f"comment {index} has {words} words of prose; keep each to {COMMENT_MAX_WORDS} "
                "(what breaks, the fix, and where else it occurs)"
            )
        out.append(comment)
    return out


def _validate_payload(payload: dict[str, Any]) -> None:
    event = payload.get("event")
    if event not in VALID_EVENTS:
        raise ValueError(f"event must be one of {sorted(VALID_EVENTS)}, got {event!r}")
    body = payload.get("body")
    if not isinstance(body, str) or not body.strip():
        raise ValueError("body must be a non-empty string")
    _reject_literal_newlines("review body", body)
    comments = payload.get("comments", [])
    if not isinstance(comments, list):
        raise ValueError("comments must be a JSON array")
    for index, comment in enumerate(comments, start=1):
        if not isinstance(comment, dict):
            raise ValueError(f"comment {index} must be a JSON object")
        comment_body = comment.get("body")
        if not isinstance(comment_body, str) or not comment_body.strip():
            raise ValueError(f"comment {index} must include non-empty body")
        _reject_literal_newlines(f"comment {index} body", comment_body)


def build(args: argparse.Namespace) -> None:
    body = _read_text(args.body_file)
    _reject_literal_newlines("review body", body)
    comments = _load_comments(args.comments_file)
    index = findings_index(comments, body)
    payload: dict[str, Any] = {
        "commit_id": args.commit_id,
        "event": args.event,
        "body": with_index(body, index) if index else body,
        "comments": comments,
    }
    _validate_payload(payload)
    Path(args.output).write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def check(args: argparse.Namespace) -> None:
    payload = json.loads(Path(args.payload).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("payload must be a JSON object")
    _validate_payload(payload)


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    build_parser = subparsers.add_parser("build", help="build a review payload")
    build_parser.add_argument("--commit-id", required=True)
    build_parser.add_argument("--event", required=True, choices=sorted(VALID_EVENTS))
    build_parser.add_argument("--body-file", required=True)
    build_parser.add_argument("--comments-file")
    build_parser.add_argument("--output", default=".git/review-pr.json")
    build_parser.set_defaults(func=build)

    check_parser = subparsers.add_parser("check", help="validate an existing payload")
    check_parser.add_argument("payload")
    check_parser.set_defaults(func=check)

    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    try:
        args = parse_args(argv)
        args.func(args)
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
