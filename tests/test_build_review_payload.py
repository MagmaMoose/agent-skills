import importlib.util
import json
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "build-review-payload.py"
_SPEC = importlib.util.spec_from_file_location("build_review_payload", _SCRIPT)
brp = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(brp)

BLOCKER, SHOULD_FIX, NIT = "\u26d4", "\U0001f7e1", "\U0001f4ac"


def test_only_the_prose_under_the_title_counts_toward_the_word_limit():
    body = (
        f"{SHOULD_FIX} **Retry loses the token**\n"
        "The retry drops `Authorization` so the second call is anonymous.\n"
        "```suggestion\nheaders = dict(headers)\n```\n"
        "Commit title: keep the token on retry\n"
        "<!-- nievah:finding abc -->"
    )
    assert brp.comment_words(body) == 9


def test_a_comment_over_the_word_limit_is_refused(tmp_path):
    comments = tmp_path / "comments.json"
    long_body = "**Title**\n" + " ".join(["word"] * (brp.COMMENT_MAX_WORDS + 1))
    comments.write_text(json.dumps([{"path": "a.py", "line": 1, "body": long_body}]))
    with pytest.raises(ValueError, match=f"{brp.COMMENT_MAX_WORDS + 1} words"):
        brp._load_comments(str(comments))


@pytest.mark.parametrize(
    ("comment", "rank"),
    [
        ({"severity": "Should-fix", "body": f"{BLOCKER} **x**"}, 1),
        ({"severity": "blocking", "body": "x"}, 0),
        ({"body": f"  {BLOCKER} **Data loss**"}, 0),
        ({"body": f"{NIT} tidy"}, 2),
        ({"body": "nit: tidy"}, 2),
        ({"body": f"**Title**\nas the {BLOCKER} above"}, 0),
        ({"body": "plain"}, 1),
    ],
)
def test_severity_comes_from_the_field_then_the_leading_marker(comment, rank):
    assert brp._rank(comment) == rank


@pytest.mark.parametrize(
    ("body", "title"),
    [
        (f"{BLOCKER} **Token leaks to logs**\nmore", "Token leaks to logs"),
        (f"{SHOULD_FIX} " + " ".join(f"w{i}" for i in range(14)), " ".join(f"w{i}" for i in range(12)) + "\u2026"),
        (f"{BLOCKER} `only code`", "(see the diff)"),
    ],
)
def test_a_title_is_the_bold_lead_or_the_first_words(body, title):
    assert brp._title({"body": body}) == title


def test_the_index_lists_the_worst_first_and_skips_what_the_body_lists():
    comments = [
        {"path": "a.py", "line": 3, "body": f"{NIT} **Name it better**"},
        {"path": "b.py", "start_line": 1, "line": 4, "body": f"{BLOCKER} **Drops the token**"},
        {"path": "c.py", "line": 9, "body": f"{SHOULD_FIX} **Retry is unbounded**"},
        {"path": "d.py", "start_line": 5, "line": 5, "body": f"{SHOULD_FIX} **Leaks a handle**"},
    ]
    body = f"**Bottom line:** fix the token.\n\n- {SHOULD_FIX} Retry is unbounded \u00b7 `c.py:9`"
    assert brp.findings_index(comments, body).split("\n") == [
        f"- {BLOCKER} **Drops the token** \u00b7 `b.py:1-4`",
        f"- {SHOULD_FIX} **Leaks a handle** \u00b7 `d.py:5`",
        f"- {NIT} **Name it better** \u00b7 `a.py:3`",
    ]


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (
            "## Review\n\n**Bottom line:** two fixes.\nBoth small.\n\nDetails.",
            "## Review\n\n**Bottom line:** two fixes.\nBoth small.\n\n- x\n\nDetails.",
        ),
        ("## Review\n\nLooks fine.\n\nMore.", "## Review\n\nLooks fine.\n\n- x\n\nMore."),
        ("**Bottom line:** ok", "**Bottom line:** ok\n\n- x"),
        ("## Review", "## Review\n\n- x"),
        ("", "- x"),
    ],
)
def test_the_index_goes_under_the_bottom_line_or_the_first_paragraph(body, expected):
    assert brp.with_index(body, "- x") == expected


def test_build_puts_the_index_in_the_body_and_check_accepts_the_result(tmp_path, capsys):
    (tmp_path / "body.md").write_text("**Bottom line:** one blocker.\n\nDetails.")
    (tmp_path / "c1.md").write_text(f"{BLOCKER} **Drops the token**\nThe retry is anonymous.")
    comments = tmp_path / "comments.json"
    comments.write_text(json.dumps([{"path": "b.py", "line": 4, "body_file": "c1.md"}]))
    out = tmp_path / "payload.json"
    argv = ["build", "--commit-id", "abc", "--event", "COMMENT", "--body-file"]
    argv += [str(tmp_path / "body.md"), "--comments-file", str(comments), "--output", str(out)]

    assert brp.main(argv) == 0
    payload = json.loads(out.read_text())
    assert payload["body"] == (
        f"**Bottom line:** one blocker.\n\n- {BLOCKER} **Drops the token** \u00b7 `b.py:4`\n\nDetails."
    )
    assert payload["comments"][0]["body"].startswith(f"{BLOCKER} **Drops the token**")
    assert brp.main(["check", str(out)]) == 0

    (tmp_path / "body.md").write_text("Line one\\nline two")
    assert brp.main(argv) == 1
    assert "literal" in capsys.readouterr().err
