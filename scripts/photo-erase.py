#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "scipy", "numba", "pillow"]
# ///
"""Remove people or objects from a photo, filling the gap from the photo itself.

  grid      zoomed crop with a pixel grid for reading coordinates; --spec draws the masks
  fill      fill the spec's "remove" shapes into a new file; the original is never touched
  selftest  fill a synthetic photo and check the result

Spec (JSON). Coordinates are pixels of the photo as displayed (EXIF orientation applied).
  remove   shapes to erase: the object, with a few pixels of margin
  keep     shapes never changed or copied, such as a person who overlaps the object
  avoid    shapes never copied into the gap, such as a sign, a face or a landmark
  edges    [[x1, y1], [x2, y2]] straight lines the fill must continue, such as a kerb
  shadows  {"area": shape, "surface": shape, "max_gain": 1.35}: lift a soft cast shadow in
           area to the brightness of the surface around it
  crop     [x0, y0, x1, y1] region the fill draws from (default: around the remove shapes)
  guide    {"y": 0.3, "x": 0.01, "edge": 25}: how strongly copied patches stay level, stay
           near, and stay on their own side of each edge
A shape is a polygon [[x, y], ...], {"rect": [x0, y0, x1, y1]} or {"line": [[x, y], ...], "width": 5}.
"""
import argparse
import json
import os
import sys
import time

import numba as nb
import numpy as np
from PIL import ExifTags, Image, ImageDraw, ImageOps
from scipy import ndimage, sparse
from scipy.sparse.linalg import spsolve

R = 3
SPEC_KEYS = {'remove', 'keep', 'avoid', 'edges', 'shadows', 'crop', 'guide'}


def shape_mask(shape, size):
    m = Image.new('L', size, 0)
    d = ImageDraw.Draw(m)
    if isinstance(shape, dict) and 'rect' in shape:
        d.rectangle(shape['rect'], fill=255)
    elif isinstance(shape, dict) and 'line' in shape:
        d.line([tuple(p) for p in shape['line']], fill=255, width=int(shape.get('width', 5)))
    elif isinstance(shape, list) and len(shape) >= 3:
        d.polygon([tuple(p) for p in shape], fill=255)
    else:
        sys.exit(f'bad shape {json.dumps(shape)[:80]}: use a polygon [[x, y], ...], '
                 '{"rect": [x0, y0, x1, y1]} or {"line": [[x, y], ...], "width": n}')
    return np.asarray(m) > 0


def masks_of(shapes, size):
    m = np.zeros(size[::-1], bool)
    for s in shapes:
        m |= shape_mask(s, size)
    return m


def read_spec(path):
    with open(path) as f:
        spec = json.load(f)
    extra = set(spec) - SPEC_KEYS
    if extra:
        sys.exit(f'unknown spec keys {sorted(extra)}; allowed: {sorted(SPEC_KEYS)}')
    return spec


def load(path):
    src = Image.open(path)
    up = ImageOps.exif_transpose(src)
    return up.convert('RGB'), up.getexif(), src.info.get('icc_profile')


def save(arr, path, exif=None, icc=None):
    kw = {}
    if exif is not None and len(exif):
        kw['exif'] = exif
    if icc:
        kw['icc_profile'] = icc
    if path.lower().endswith(('.jpg', '.jpeg')):
        kw.update(quality=95, subsampling=0)
    Image.fromarray(arr.round().clip(0, 255).astype(np.uint8)).save(path, **kw)


def window(hole, crop, H, W):
    ys, xs = np.nonzero(hole)
    if crop:
        x0, y0, x1, y1 = crop
        if xs.min() < x0 or ys.min() < y0 or xs.max() >= x1 or ys.max() >= y1:
            sys.exit('"crop" must contain every "remove" shape')
    else:
        m = max(64, int(0.5 * max(np.ptp(ys), np.ptp(xs))))
        x0, y0, x1, y1 = xs.min() - m, ys.min() - m, xs.max() + 1 + m, ys.max() + 1 + m
    return max(0, int(x0)), max(0, int(y0)), min(W, int(x1)), min(H, int(y1))


def relight(img, area, surface, real, ref_ok, u, max_gain, log):
    lum = img.mean(2)
    ref = surface & real & ref_ok
    fit = ref & ~ndimage.binary_dilation(area, iterations=max(1, round(6 * u)))
    if fit.sum() < 50:
        sys.exit('a shadow "surface" needs real pixels outside its "area" to measure the light')
    yy, xx = np.indices(lum.shape)
    ys, xs = np.nonzero(fit)
    Y, X = (yy - ys.mean()) / (100 * u), (xx - xs.mean()) / (100 * u)
    basis = np.stack([np.ones_like(X), X, Y, X * X, X * Y, Y * Y], -1)
    sel = fit
    for _ in range(2):  # the refit drops outliers such as road markings
        coef = np.linalg.lstsq(basis[sel], lum[sel], rcond=None)[0]
        res = lum - basis @ coef
        sel = fit & (np.abs(res) < 2.5 * res[fit].std())
    ref &= res < 2.5 * res[fit].std()
    blur = lambda a: ndimage.gaussian_filter(a, 6 * u)
    low = blur(lum * ref) / np.maximum(blur(ref.astype(np.float64)), 1e-6)
    gain = np.clip(basis @ coef / np.maximum(low, 1), 1, max_gain)
    gain = 1 + (gain - 1) * ndimage.gaussian_filter(area.astype(np.float64), 4 * u)
    m = (ref | area) & real
    img[m] *= gain[m][:, None]
    log(f'shadow: gain max {gain.max():.2f}, mean over area {gain[area].mean():.3f}')


def down(img, hole, keep, avoid, guides):
    h2, w2 = hole.shape[0] // 2, hole.shape[1] // 2
    blk = lambda a: a[:h2 * 2, :w2 * 2].reshape(h2, 2, w2, 2, *a.shape[2:])
    k = blk((~hole & ~keep).astype(np.float64))
    im = (blk(img) * k[..., None]).sum((1, 3)) / np.maximum(k.sum((1, 3)), 1e-9)[..., None]
    # majority, not any: a thin real strip between two holes must survive the coarse levels
    hole2 = blk(hole.astype(np.float64)).mean((1, 3)) >= 0.5
    keep2 = (blk(keep.astype(np.float64)).mean((1, 3)) >= 0.5) & ~hole2
    return im, hole2, keep2, blk(avoid).any((1, 3)), blk(guides).mean((1, 3))


@nb.njit(cache=True)
def seed(s):
    np.random.seed(s)


@nb.njit(cache=True, fastmath=True)
def pdist(img, valid, guides, gw, ty, tx, sy, sx, r):
    acc = 0.0
    cnt = 0
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            if valid[ty + dy, tx + dx]:
                for c in range(3):
                    t = img[ty + dy, tx + dx, c] - img[sy + dy, sx + dx, c]
                    acc += t * t
                cnt += 1
    acc /= max(cnt, 1)
    for k in range(gw.shape[0]):
        t = guides[ty, tx, k] - guides[sy, sx, k]
        acc += gw[k] * t * t
    return acc


@nb.njit(cache=True)
def recompute(img, valid, guides, gw, tys, txs, nnf, D, r):
    for i in range(tys.shape[0]):
        D[i] = pdist(img, valid, guides, gw, tys[i], txs[i], nnf[i, 0], nnf[i, 1], r)


@nb.njit(cache=True)
def try_src(img, valid, srcok, guides, gw, ty, tx, sy, sx, r, h, w):
    if sy < 0 or sy >= h or sx < 0 or sx >= w or not srcok[sy, sx]:
        return 1e30
    return pdist(img, valid, guides, gw, ty, tx, sy, sx, r)


@nb.njit(cache=True)
def pm_pass(img, valid, srcok, guides, gw, tys, txs, tidx, nnf, D, r, reverse, maxrad):
    h, w = valid.shape
    nT = tys.shape[0]
    step = -1 if reverse else 1
    for ii in range(nT):
        i = nT - 1 - ii if reverse else ii
        ty, tx = tys[i], txs[i]
        by, bx, bd = nnf[i, 0], nnf[i, 1], D[i]
        j = tidx[ty, tx - step]
        if j >= 0:
            sy, sx = nnf[j, 0], nnf[j, 1] + step
            dd = try_src(img, valid, srcok, guides, gw, ty, tx, sy, sx, r, h, w)
            if dd < bd:
                by, bx, bd = sy, sx, dd
        j = tidx[ty - step, tx]
        if j >= 0:
            sy, sx = nnf[j, 0] + step, nnf[j, 1]
            dd = try_src(img, valid, srcok, guides, gw, ty, tx, sy, sx, r, h, w)
            if dd < bd:
                by, bx, bd = sy, sx, dd
        rad = min(max(h, w), maxrad)
        while rad >= 1:
            sy = by + np.random.randint(-rad, rad + 1)
            sx = bx + np.random.randint(-rad, rad + 1)
            dd = try_src(img, valid, srcok, guides, gw, ty, tx, sy, sx, r, h, w)
            if dd < bd:
                by, bx, bd = sy, sx, dd
            rad //= 2
        nnf[i, 0], nnf[i, 1], D[i] = by, bx, bd


@nb.njit(cache=True)
def vote(img, hole, tys, txs, nnf, D, r, sigma2):
    h, w = hole.shape
    acc = np.zeros((h, w, 3))
    ws = np.zeros((h, w))
    for i in range(tys.shape[0]):
        ty, tx, sy, sx = tys[i], txs[i], nnf[i, 0], nnf[i, 1]
        wt = np.exp(-D[i] / (2.0 * sigma2)) + 1e-30
        for dy in range(-r, r + 1):
            for dx in range(-r, r + 1):
                a, b = ty + dy, tx + dx
                if hole[a, b]:
                    for c in range(3):
                        acc[a, b, c] += wt * img[sy + dy, sx + dx, c]
                    ws[a, b] += wt
    for a in range(h):
        for b in range(w):
            if hole[a, b] and ws[a, b] > 0:
                for c in range(3):
                    img[a, b, c] = acc[a, b, c] / ws[a, b]


@nb.njit(cache=True)
def up_nnf(tys, txs, tidx_c, nnf_c, srcok, srclist):
    n = tys.shape[0]
    h, w = srcok.shape
    hc, wc = tidx_c.shape
    out = np.empty((n, 2), np.int64)
    for i in range(n):
        ty, tx = tys[i], txs[i]
        cy, cx = min(ty // 2, hc - 1), min(tx // 2, wc - 1)
        ok = False
        for dy in (0, -1, 1):
            for dx in (0, -1, 1):
                if ok:
                    break
                yy, xx = cy + dy, cx + dx
                if yy < 0 or yy >= hc or xx < 0 or xx >= wc:
                    continue
                j = tidx_c[yy, xx]
                if j < 0:
                    continue
                sy = ty + 2 * (nnf_c[j, 0] - yy)
                sx = tx + 2 * (nnf_c[j, 1] - xx)
                if 0 <= sy < h and 0 <= sx < w and srcok[sy, sx]:
                    out[i, 0], out[i, 1] = sy, sx
                    ok = True
        if not ok:
            k = np.random.randint(srclist.shape[0])
            out[i, 0], out[i, 1] = srclist[k, 0], srclist[k, 1]
    return out


def level_sets(hole, keep, avoid):
    h, w = hole.shape
    inner = np.zeros((h, w), bool)
    inner[R:h - R, R:w - R] = True
    size = 2 * R + 1
    near = ndimage.maximum_filter(hole, size=size)
    vfrac = ndimage.uniform_filter((~keep).astype(np.float64), size=size)
    tmask = near & inner & (vfrac >= 0.3)
    srcok = ndimage.minimum_filter(~hole & ~keep & ~avoid, size=size) & inner
    tys, txs = np.nonzero(tmask)
    tidx = -np.ones((h, w), np.int64)
    tidx[tys, txs] = np.arange(len(tys))
    return tys.astype(np.int64), txs.astype(np.int64), tidx, srcok, np.argwhere(srcok).astype(np.int64)


def harmonic(img, hole, keep, iters=3000):
    im = img.copy()
    im[hole] = img[~hole & ~keep].mean(0)
    wmask = (~keep).astype(np.float64)
    for _ in range(iters):
        s = np.zeros_like(im)
        c = np.zeros(hole.shape)
        for ax, sh in ((0, 1), (0, -1), (1, 1), (1, -1)):
            s += np.roll(im * wmask[..., None], sh, ax)
            c += np.roll(wmask, sh, ax)
        im[hole] = (s / np.maximum(c, 1e-9)[..., None])[hole]
    return im


def membrane(known_img, fill, hole, keep, win, log, clampv=45):
    """Spread the tone step at the fill's border over the fill (Laplace, kept pixels no-flux)."""
    H, W = hole.shape
    known = ~hole & ~keep
    border = known & ndimage.binary_dilation(hole, structure=np.ones((3, 3)))
    box = lambda a: ndimage.uniform_filter(a, 2 * win + 1, mode='nearest')

    def nmean(im, m):
        num = np.stack([box(im[..., c] * m) for c in range(3)], -1)
        return num / np.maximum(box(m.astype(np.float64)), 1e-9)[..., None]

    diff = np.clip(nmean(known_img, known) - nmean(fill, hole), -clampv, clampv)
    hy, hx = np.nonzero(hole)
    n = len(hy)
    idx = np.full(hole.shape, -1, np.int64)
    idx[hy, hx] = np.arange(n)
    rows, cols, deg, rhs = [], [], np.zeros(n), np.zeros((n, 3))
    for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        y2, x2 = hy + dy, hx + dx
        ok = (y2 >= 0) & (y2 < H) & (x2 >= 0) & (x2 < W)
        y2, x2 = y2.clip(0, H - 1), x2.clip(0, W - 1)
        inh, inb = ok & hole[y2, x2], ok & border[y2, x2]
        rows.append(np.nonzero(inh)[0])
        cols.append(idx[y2[inh], x2[inh]])
        rhs[inb] += diff[y2[inb], x2[inb]]
        deg += inh | inb
    r, c = np.concatenate(rows), np.concatenate(cols)
    A = sparse.csr_matrix((-np.ones(len(r)), (r, c)), shape=(n, n)) + sparse.diags(deg + 1e-4)
    corr = spsolve(A.tocsc(), rhs).reshape(n, 3)
    out = fill.copy()
    out[hy, hx] += corr
    log(f'tone match: |correction| mean {np.abs(corr).mean():.1f}, max {np.abs(corr).max():.1f}')
    return out


def erase(full, remove, keep, avoid, spec, log=print):
    """Return a copy of full (H x W x 3 float) with remove minus keep filled from the rest."""
    H, W = remove.shape
    hole = remove & ~keep
    if not hole.any():
        sys.exit('nothing to fill: every "remove" pixel is inside "keep"')
    u = max(H, W) / 1000  # guide units are per-mille of the long side, so weights hold at any size
    out = full.copy()
    for s in spec.get('shadows', []):
        area, surf = shape_mask(s['area'], (W, H)), shape_mask(s['surface'], (W, H))
        if not area.any() or not surf.any():
            sys.exit('a shadow "area" or "surface" lies outside the photo')
        ys, xs = np.nonzero(area | surf)
        w = np.s_[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
        relight(out[w], area[w], surf[w], ~hole[w] & ~keep[w], ~avoid[w], u,
                s.get('max_gain', 1.35), log)

    x0, y0, x1, y1 = window(hole, spec.get('crop'), H, W)
    log(f'window {x0},{y0}-{x1},{y1}: everything in it outside "keep" and "avoid" may be copied')
    sl = np.s_[y0:y1, x0:x1]
    img, hole0, keep0, avoid0 = out[sl].copy(), hole[sl], keep[sl], avoid[sl]
    yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float64)
    g = spec.get('guide', {})
    chans, gw = [yy / u, xx / u], [g.get('y', 0.3), g.get('x', 0.01)]
    for (px, py), (qx, qy) in spec.get('edges', []):
        side = ((xx - px) * (qy - py) - (yy - py) * (qx - px)) / (np.hypot(qx - px, qy - py) * u)
        chans.append(side.clip(-10, 10))
        gw.append(g.get('edge', 25.0))
    gw = np.array(gw, np.float64)

    levels = 1 + max(0, int(np.rint(np.log2(max(ndimage.distance_transform_edt(hole0).max(), 1) / 6))))
    # above ~1200 px a 7x7 patch sees texture, not structure: those levels only refine locally
    fine = max(0, int(np.ceil(np.log2(u / 1.2))))
    levels = max(levels, fine + 1)
    while levels > 1 and min(hole0.shape) >> (levels - 1) < 8 * R:
        levels -= 1
    fine = min(fine, levels - 1)
    seed(7)
    np.random.seed(7)
    pyr = [(img, hole0, keep0, avoid0, np.stack(chans, -1))]
    for _ in range(levels - 1):
        pyr.append(down(*pyr[-1]))
    t0, prev = time.time(), None
    for lv in range(levels - 1, -1, -1):
        im, h, k, a, gd = pyr[lv]
        im = im.copy()
        tys, txs, tidx, srcok, srclist = level_sets(h, k, a)
        if not len(srclist):
            sys.exit('no pixels left to copy from: shrink "keep" or "avoid", or widen "crop"')
        if prev is None:
            im = harmonic(im, h, k)
            nnf = srclist[np.random.randint(len(srclist), size=len(tys))].copy()
        else:
            pim, ptidx, pnnf = prev
            ys = np.minimum(np.arange(h.shape[0]) // 2, pim.shape[0] - 1)
            xs = np.minimum(np.arange(h.shape[1]) // 2, pim.shape[1] - 1)
            im[h] = pim[ys][:, xs][h]
            nnf = up_nnf(tys, txs, ptidx, pnnf, srcok, srclist)
        D = np.zeros(len(tys))
        iters, maxrad = (3, 4) if lv < fine else ((10, 15, 20, 30)[min(lv - fine, 3)], 1 << 30)
        for it in range(iters + 1 if len(tys) else 0):
            recompute(im, ~k, gd, gw, tys, txs, nnf, D, R)
            if it:
                pm_pass(im, ~k, srcok, gd, gw, tys, txs, tidx, nnf, D, R, False, maxrad)
                pm_pass(im, ~k, srcok, gd, gw, tys, txs, tidx, nnf, D, R, True, maxrad)
            vote(im, h, tys, txs, nnf, D, R, max(np.percentile(D, 75), 1.0))
        log(f'level {lv}: {h.shape[1]}x{h.shape[0]}, {len(tys)} patches to fill, '
            f'{len(srclist)} to copy from, {time.time() - t0:.1f}s')
        prev = (im, tidx, nnf)

    raw = img.copy()
    raw[hole0] = prev[0][hole0]
    fixed = membrane(img, raw, hole0, keep0, max(2, round(4 * u)), log)
    out[sl] = img
    out[sl][hole0] = fixed[hole0]
    return out


def grid(a):
    im, _, _ = load(a.image)
    W, H = im.size
    x0, y0, x1, y1 = max(0, a.x0), max(0, a.y0), min(W, a.x1), min(H, a.y1)
    if x1 <= x0 or y1 <= y0:
        sys.exit(f'box {a.x0},{a.y0}-{a.x1},{a.y1} is outside the {W}x{H} photo')
    spec = read_spec(a.spec) if a.spec else {}
    rgb = np.asarray(im.crop((x0, y0, x1, y1)), dtype=np.float64)
    hole_all = None
    if spec:
        cut = lambda m: m[y0:y1, x0:x1]
        remove, keep_all, avoid = (masks_of(spec.get(k, []), (W, H)) for k in ('remove', 'keep', 'avoid'))
        hole_all = remove & ~keep_all
        hole, keep, avoid = cut(hole_all), cut(keep_all), cut(avoid)
        for m, col in ((hole, (255, 0, 0)), (keep, (0, 80, 255)), (avoid & ~hole & ~keep, (255, 220, 0))):
            rgb[m] = rgb[m] * 0.55 + np.array(col) * 0.45
        for s in spec.get('shadows', []):
            area, surf = cut(shape_mask(s['area'], (W, H))), cut(shape_mask(s['surface'], (W, H)))
            rgb[area] = rgb[area] * 0.6 + np.array((255, 0, 255)) * 0.4
            rgb[surf & ~ndimage.binary_erosion(surf)] = (0, 255, 255)
    sc = a.scale or min(10.0, 1200 / max(x1 - x0, y1 - y0))
    view = Image.fromarray(rgb.round().astype(np.uint8)).resize(
        (max(1, round((x1 - x0) * sc)), max(1, round((y1 - y0) * sc))),
        Image.NEAREST if sc >= 1 else Image.LANCZOS)
    step = a.step or next((s for s in (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500) if s * sc >= 40), 1000)
    pad = 40
    canvas = Image.new('RGB', (view.width + pad, view.height + pad), 'white')
    canvas.paste(view, (pad, pad))
    d = ImageDraw.Draw(canvas)
    X, Y = (lambda x: pad + (x - x0) * sc), (lambda y: pad + (y - y0) * sc)
    for x in range(-(-x0 // step) * step, x1, step):
        major = x % (2 * step) == 0
        d.line([(X(x), pad), (X(x), canvas.height)], fill=(255, 0, 255) if major else (255, 255, 0))
        if major:
            d.text((X(x) - 10, 4), str(x), fill='black')
    for y in range(-(-y0 // step) * step, y1, step):
        major = y % (2 * step) == 0
        d.line([(pad, Y(y)), (canvas.width, Y(y))], fill=(255, 0, 255) if major else (255, 255, 0))
        if major:
            d.text((2, Y(y) - 5), str(y), fill='black')
    for (px, py), (qx, qy) in spec.get('edges', []):
        d.line([(X(px), Y(py)), (X(qx), Y(qy))], fill=(0, 200, 0), width=2)
    if hole_all is not None and hole_all.any():
        wx0, wy0, wx1, wy1 = window(hole_all, spec.get('crop'), H, W)
        d.rectangle([X(wx0), Y(wy0), X(wx1), Y(wy1)], outline=(255, 255, 255), width=2)
    canvas.save(a.out)
    print(f'wrote {a.out}: box {x0},{y0}-{x1},{y1} of {W}x{H} at {sc:.2f}x, '
          f'lines every {step} px, labels every {2 * step} px')


def fill(a):
    if os.path.realpath(a.out) == os.path.realpath(a.image):
        sys.exit('write the result to a new file; the original stays untouched')
    spec = read_spec(a.spec)
    if not spec.get('remove'):
        sys.exit('the spec needs at least one "remove" shape')
    im, exif, icc = load(a.image)
    t0 = time.time()
    size = im.size
    out = erase(np.asarray(im, dtype=np.float64), *(masks_of(spec.get(k, []), size)
                                                     for k in ('remove', 'keep', 'avoid')), spec)
    save(out, a.out, exif, icc)
    print(f'wrote {a.out} ({size[0]}x{size[1]}) in {time.time() - t0:.1f}s')
    if exif.get_ifd(ExifTags.IFD.GPSInfo):
        print('note: the result keeps the GPS location stored in the original')


def selftest(_):
    H, W = 300, 400
    yy, xx = np.mgrid[:H, :W]
    below = (xx * 80 - yy * 400 + 120 * 400) < 0  # path below the edge (0,120)-(400,200), grass above
    noise = ndimage.gaussian_filter(np.random.default_rng(0).normal(0, 25, (H, W, 3)), (1.2, 1.2, 0))
    truth = np.where(below[..., None], [120.0, 120, 125], [70.0, 140, 60]) + noise
    person = (xx >= 140) & (xx < 175) & (yy >= 110) & (yy < 260)
    sign = (xx >= 240) & (xx < 262) & (yy >= 70) & (yy < 92)
    truth[person], truth[sign] = (30, 40, 160), (250, 230, 0)
    shadow = np.exp(-((xx - 310) / 35.0) ** 2 - ((yy - 250) / 16.0) ** 2) * below
    photo = truth * (1 - 0.25 * shadow)[..., None]
    photo[((xx - 190) ** 2 + (yy - 158) ** 2 < 36 ** 2) & ~person] = (200, 30, 40)
    t = np.linspace(0, 2 * np.pi, 24, endpoint=False)
    spec = {
        'remove': [np.stack([190 + 40 * np.cos(t), 158 + 40 * np.sin(t)], 1).tolist()],
        'keep': [{'rect': [140, 110, 174, 259]}],
        'avoid': [{'rect': [238, 68, 263, 93]}],
        'edges': [[[0, 120], [400, 200]]],
        'shadows': [{'area': {'rect': [262, 222, 358, 282]},
                     'surface': [[0, 126], [400, 206], [400, 300], [0, 300]]}],
    }
    out = erase(photo, *(masks_of(spec[k], (W, H)) for k in ('remove', 'keep', 'avoid')), spec,
                log=lambda *_: None)
    filled = masks_of(spec['remove'], (W, H)) & ~person
    grass = lambda im: im[..., 1] - im[..., 0] > 25
    side = (grass(out) == grass(truth))[filled].mean()
    core = shadow > 0.5
    lift = out[core].mean() / truth[core].mean()
    failures = [msg for ok, msg in (
        (np.array_equal(out[person], photo[person]), 'a "keep" pixel changed'),
        (side > 0.95, f'only {side:.0%} of the fill is on the right side of the edge'),
        ((out[filled][:, 0] - out[filled][:, 1]).max() < 100, 'the removed object shows through'),
        (out[filled][:, 2].min() > 25, 'the "avoid" sign was copied into the fill'),
        (abs(lift - 1) < 0.04, f'shadow left at {lift:.0%} of the lit surface'),
    ) if not ok]
    if failures:
        sys.exit('selftest failed: ' + '; '.join(failures))
    print(f'selftest ok: {side:.1%} of the fill on the right side of the edge, shadow lifted to {lift:.1%}')


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest='cmd', required=True)
    g = sub.add_parser('grid', help='zoomed crop with a pixel grid, optionally with the spec drawn on it')
    g.add_argument('image')
    g.add_argument('out')
    for k in ('x0', 'y0', 'x1', 'y1'):
        g.add_argument(k, type=int)
    g.add_argument('--scale', type=float, help='zoom factor (default: about 1200 px across, at most 10x)')
    g.add_argument('--step', type=int, help='grid spacing in photo pixels (default: about 40 px on screen)')
    g.add_argument('--spec', help='draw the spec: remove red, keep blue, avoid yellow, shadow area '
                                  'magenta, shadow surface cyan outline, edges green')
    f = sub.add_parser('fill', help='fill the spec\'s remove shapes from the rest of the photo')
    f.add_argument('image')
    f.add_argument('spec')
    f.add_argument('out')
    sub.add_parser('selftest', help='fill a synthetic photo and check the result')
    a = p.parse_args()
    {'grid': grid, 'fill': fill, 'selftest': selftest}[a.cmd](a)


if __name__ == '__main__':
    main()
