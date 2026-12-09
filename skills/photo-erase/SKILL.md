---
name: photo-erase
description: Remove people or objects from a photo and fill the gap from the rest of the same photo. Use when the user wants a passer-by, photobomber, cyclist, car, sign or other object taken out of a picture. Reads coordinates off zoomed pixel grids, writes a mask spec (remove, keep, avoid, straight edges, soft shadows), runs a PatchMatch fill with scripts/photo-erase.py and inspects every fill zoomed in before handing over a new file.
---

Use the shared MagmaMoose photo erase workflow.

Read and follow:
- `shared/photo-erase.md`

Expected input:
- The photo (the original file rather than a pasted thumbnail, when there is one) and what to
  remove from it.

## The two rules that carry most of the value

**Mark everything the fill must not copy.** The fill copies from a window around the gap.
Everything in it that is not `keep` or `avoid` can turn up in the gap, so every other person and
landmark inside the window gets one or the other, and every straight line through the gap,
horizons included, goes in `edges`.

**Judge the result zoomed in, not from the thumbnail.** Compare each filled area with the original
at 1x and at 4-8x. Fix defects by changing the spec and running the fill again.

Never overwrite the original, and only remove what the user asked about.
