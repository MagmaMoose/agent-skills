---
description: Remove people or objects from a photo and fill the gap from the rest of the photo, with masks read off zoomed pixel grids, guides for straight lines and a zoomed check of every fill
argument-hint: "[the photo, and what to remove from it]"
---

Remove things from a photo using the shared MagmaMoose photo erase workflow.

**First, read the full workflow.** It covers the spec, the mask check, how to inspect a fill and
the fix for each kind of defect. It lives at the first of these paths that exists (check in
order):

1. `.claude/shared/photo-erase.md` (headless runs, installed into the clone)
2. `${CLAUDE_PLUGIN_ROOT}/shared/photo-erase.md` (installed as a plugin)
3. `shared/photo-erase.md` (working inside the agent-skills checkout)

`photo-erase.py` is resolved the same way: `${CLAUDE_PLUGIN_ROOT}/scripts/`, `.claude/scripts/`
or `scripts/`. Run it with `uv run`. Without it there is no fallback: say so and stop.

The two things that most often go wrong, so do them deliberately:

- **Copy sources nobody marked.** Everything inside the fill window that isn't `keep` or `avoid`
  can be copied into the gap. Check the white window box with `grid --spec` and mark every other
  person and landmark in it. Put every straight line through the gap, horizons included, in
  `edges`.
- **Calling it done from the thumbnail.** Inspect every filled area zoomed in, next to the
  original, and fix the spec until nothing is left behind.

Never overwrite the original, and only remove what the user asked about.

Photo and request: $ARGUMENTS
