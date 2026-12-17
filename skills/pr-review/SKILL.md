---
name: pr-review
description: Review a GitHub PR end to end for correctness, security, repository conventions, tests, and produce one consolidated review.
---

Use the shared MagmaMoose PR review workflow.

Read and follow, once each:
- `shared/pr-review.md`
- The target repository's `CLAUDE.md`, `AGENTS.md` and `CONTRIBUTING.md`, its
  `.github/copilot-instructions.md` and `.github/instructions/*.instructions.md`, as the PR's
  base branch has them (the rubric's step 1f)
- Relevant `README.md` files

Treat target-repository hard rules as blockers, and enforce no rule the repository does not
state itself.

Expected input:
- PR number, PR URL, branch name, or enough context to identify the pull request.

Expected behavior:
- Inspect the PR diff and relevant surrounding code.
- Check correctness, security, repository conventions, tests, and maintainability.
- Prefer actionable comments over vague feedback.
- Avoid duplicate comments.
- Produce one consolidated review summary, submitted as exactly one review (never a second).
- Include a clear verdict, following the shared policy: `APPROVE` when clean, `REQUEST_CHANGES` on a blocking finding, else `COMMENT`.
