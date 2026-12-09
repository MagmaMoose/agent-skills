# Photo erase workflow

You are removing people or objects from a photo, such as a passer-by, a photobomber, a bike or a
sign, and filling the gap from the rest of the same photo. The deliverable is a new image file that
looks as if the thing was never there.

The fill copies texture from elsewhere in the photo (PatchMatch). It does not generate anything, so
it carries on grass, sky, paths, water, walls and foliage well and cannot invent what the object
hid: a face, text, or one particular building. When the gap needs that, say so before you start
rather than hand over a smear.

Only edit photos the user owns or has the right to edit. Never remove a watermark, credit or
signature from someone else's image, and never alter a photo that serves as a record, such as a
receipt, an ID, evidence or a news photo.

## The tool

`photo-erase.py` does the pixel work. Resolve it from `${CLAUDE_PLUGIN_ROOT}/scripts/`,
`.claude/scripts/` or `scripts/`. There is no fallback without it: say so and stop.

Run it with `uv run`. Its dependencies (NumPy, SciPy, Numba, Pillow) are declared inside the
script, and uv fetches them into a throwaway environment, so nothing is installed. The first run
downloads about 100 MB and compiles for a few seconds. If uv is missing, ask before installing it.

```bash
uv run scripts/photo-erase.py grid IMAGE OUT.png X0 Y0 X1 Y1 [--spec SPEC.json]
uv run scripts/photo-erase.py fill IMAGE SPEC.json OUT.jpg
uv run scripts/photo-erase.py selftest
```

- `grid` writes a zoomed crop of the box with a labelled pixel grid, so you can read coordinates
  off the photo. With `--spec` it paints the masks: remove red, keep blue, avoid yellow, shadow
  area magenta, shadow surface outlined in cyan, edges green, and the fill window as a white box.
- `fill` writes the result to a new file and refuses to overwrite the original. It keeps the EXIF
  data and colour profile and bakes in the rotation.
- `selftest` fills a synthetic photo and checks the result. Run it if a fill looks broken in a way
  the spec can't explain.

Coordinates are pixels of the photo as displayed, with its EXIF rotation applied. `--help`
documents every spec field.

## Steps

1. **Get the original file.** An image pasted into the chat is often a downscaled copy. Claude
   Code keeps pasted images in an `images/` folder under its temp directory for the session; use
   that only when the user has no original. Convert HEIC first, for example
   `sips -s format jpeg IN.heic --out IN.jpg` on macOS.
2. **Look at the whole photo, then zoom.** Run `grid` on the whole photo, then at 4-8x on each
   object to remove. List every part of it: wheels and spokes, feet, hair, straps, a lead or a
   pram, its shadow, its reflection.
3. **Write the spec**, a JSON file in a scratch directory:
   - `remove`: a polygon per object, 2-4 px outside its edge so no outline is left behind.
   - `keep`: everyone and everything that must not change. Trace it tightly where it touches a
     `remove` shape, because only `remove` minus `keep` is filled. Elsewhere a rough polygon is
     fine.
   - `avoid`: anything that would look duplicated if it were copied into the gap: a landmark, a
     sign, a face, road markings, a distinctive tree.
   - `edges`: every straight line that runs through a `remove` shape: a path edge, a kerb, a
     horizon or treeline, a wall corner, a fence. Give two points on the line, outside the gap
     where you can.
   - `shadows`: a soft cast shadow that falls outside the object on a plain surface. `area`
     covers the shadow. `surface` covers the same surface around it (the same asphalt, not the
     grass beside it), with plenty of lit pixels outside the area. A small or hard-edged shadow
     is simpler to add to `remove`.
4. **Check the masks.** Run `grid --spec` on the whole photo and at 4-8x along every boundary.
   The white box is the window the fill copies from. Everything in it that is not `keep` or
   `avoid` can turn up in the gap, so every other person and landmark inside it needs one or the
   other. Fix the spec until red covers all of each object and nothing more.
5. **Fill.** It takes a few seconds for a phone-sized image and about ten seconds at 12 MP.
6. **Inspect the result** with `grid` on the output, at 1x as the user will see it and at 4-8x
   around each filled area, next to the same crops of the original. Look for:
   - leftovers: a wheel rim, a foot, an outline, a shadow;
   - straight lines that bend or step where they cross the gap;
   - a tone step or seam at the edge of the gap;
   - repeated texture, or a copied object such as a second tower or half a face;
   - damage to anything in `keep`.
7. **Fix the spec, not the pixels,** and fill again (see the table below). Two or three rounds
   is normal.
8. **Hand over** a new file next to the original, named like `IMG_1234-edited.jpg`, in the same
   format. When `fill` prints that the result keeps the GPS location, tell the user, since it
   matters if they share the photo. Say what size you worked at and anything you could not fix.

## Fixes

| What you see | Change |
| --- | --- |
| A line bends or steps across the gap | Add it to `edges` |
| Sky or another surface spills across a horizon or treeline | Add the horizon to `edges` |
| A copy of a landmark, sign, face or marking in the gap | Add the original to `avoid` |
| Pieces of a person in the gap | Add that person to `keep` |
| Texture from far away, or from the wrong surface | Set a tighter `crop` holding only the right material |
| Part of the object still visible | Grow the `remove` polygon there |
| The subject's outline eaten or haloed | Trace `keep` more tightly at that spot |
| A soft shadow left around the gap | Add a `shadows` entry, or grow `remove` |
| Fill rows drift up or down in a level scene | Raise `guide.y` (default 0.3) |

The fill is seeded, so the same photo and spec give the same result. A defect that a small spec
change moves around, such as a treeline that breaks in one run and holds in the next, needs a
guide (`edges`) rather than another run.

## Rules

- Never overwrite the original or edit it in place.
- Never remove anything the user did not ask about. If something else looks like it should go,
  ask.
- Never call it done without inspecting the result zoomed in.
- Never hand over a fill that reads as a smear or a copy. Say what the tool can't do instead.
