"""Hard exclusions shared by sampling and connection repair."""
import math
from pathlib import Path

import numpy as np
from PIL import Image


def load_exclusion(path):
    if path is None:
        return None
    with Image.open(Path(path)) as image:
        mask = np.asarray(image.convert('L')) >= 128
    return mask if mask.any() else None


def crosses_exclusion(mask, a, b):
    if mask is None:
        return False
    x, y = a
    r, s = b
    left, right = sorted((round(x), round(r)))
    top, bottom = sorted((round(y), round(s)))
    if not mask[max(0,top):bottom+1,max(0,left):right+1].any():
        return False
    # Rounding selects a new pixel at each half-integer grid crossing.
    # Test the crossings as well as the open intervals between them, even
    # when a diagonal clips only a small corner of an excluded pixel.
    crossings = [[0.,1.]]
    for start,end in ((x,r),(y,s)):
        if start != end:
            lo,hi = sorted((start,end))
            grid = np.arange(math.ceil(lo-.5),math.floor(hi-.5)+1)+.5
            crossings.append((grid-start)/(end-start))
    times = np.unique(np.concatenate(crossings))
    times = np.r_[times,(times[:-1]+times[1:])*.5]
    xs = np.rint(x+(r-x)*times).astype(int)
    ys = np.rint(y+(s-y)*times).astype(int)
    inside = (xs>=0)&(xs<mask.shape[1])&(ys>=0)&(ys<mask.shape[0])
    return bool(mask[ys[inside],xs[inside]].any())
