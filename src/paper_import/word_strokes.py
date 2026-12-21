"""Native PDF strokes under short labels, sampled in rendered page pixels."""
import math

import numpy as np


def _sample(path, sx, sy, xs):
    """Evaluate one open, single-valued line or cubic path at each column."""
    if (not path or path[0][0] != 'm' or len(path) > 2048
            or any(op[0] not in ('l', 'c') for op in path[1:])):
        return None
    start = path[0][1]
    direction = 1 if path[-1][-1][0] > start[0] else -1
    ys = np.full(len(xs), np.nan)
    for op in path[1:]:
        coords = np.array((start, *op[1:]), dtype=float) * [sx, sy]
        start = op[-1]
        if direction < 0:
            coords = coords[::-1]
        if np.any(np.diff(coords[:, 0]) < 0) or coords[-1, 0] <= coords[0, 0]:
            return None
        inside = (xs >= coords[0, 0]) & (xs <= coords[-1, 0])
        if not inside.any():
            continue
        x = xs[inside]
        if op[0] == 'l':
            ys[inside] = np.interp(x, coords[:, 0], coords[:, 1])
            continue
        # Cubic Bézier parameter is not generally proportional to x.
        a, b, c, d = coords
        lo, hi = np.zeros(len(x)), np.ones(len(x))
        for _ in range(28):
            t = (lo + hi) / 2
            u = 1 - t
            left = u**3*a[0] + 3*u*u*t*b[0] + 3*u*t*t*c[0] + t**3*d[0] < x
            lo, hi = np.where(left, t, lo), np.where(left, hi, t)
        ys[inside] = u**3*a[1] + 3*u*u*t*b[1] + 3*u*t*t*c[1] + t**3*d[1]
    return ys if np.isfinite(ys).all() else None


def word_strokes(page, words, sx, sy):
    """Collect only local, solid strokes extending past both sides of a label."""
    if not words or len(words) > 512:
        return []
    shapes = [s for s in page.curves + page.lines
              if s.get('stroke') and not s.get('fill') and s.get('path')
              and not (s.get('dash') and s['dash'][0])]
    if len(shapes) * len(words) > 500000:
        return []
    result = []
    for x0, y0, x1, y1 in words:
        left, right = math.floor(x0*sx)-2, math.ceil(x1*sx)+1
        if not 4 <= right-left <= 50:
            continue
        xs = np.arange(left, right+1)
        for obj in shapes:
            if (obj['x0']*sx > left or obj['x1']*sx < right
                    or obj['top'] > y1 or obj['bottom'] < y0):
                continue
            ys = _sample(obj['path'], sx, sy, xs)
            if (ys is None or np.max(np.abs(np.diff(ys))) > 1.5
                    or ys[1:-1].max() > math.ceil(y1*sy)+1
                    or ys[1:-1].min() < math.floor(y0*sy)-1):
                continue
            result.append(dict(x=left, ys=ys.tolist()))
            if len(result) > 512:
                return []
    return result


def in_panel(figure, origin, frame):
    ox, oy = origin
    left, top, right, bottom = frame
    return [dict(x=s['x']-ox, ys=[y-oy for y in s['ys']])
            for s in figure.get('word_strokes_px', ())
            if left < s['x']-ox and s['x']-ox+len(s['ys']) <= right
            and top < min(s['ys'])-oy and max(s['ys'])-oy < bottom]
