"""Equivalent geometry queries scoped to one isolated extraction run.

The preserved engine remains the reference implementation. Source dictionaries
are stable during its column sweep, although each column gets a new active list.
No cache survives the run or shares image/region data with another extraction.
"""
from contextlib import contextmanager
import math

import numpy as np

from .indexed_intersections import VectorIntersectionIndex


_RING_NORMALS = np.array([[math.cos(t), math.sin(t)]
                          for t in np.linspace(0, math.pi, 16, endpoint=False)])
_RING_NORMALS.setflags(write=False)


@contextmanager
def accelerated_geometry(core):
    """Install only while the caller owns an isolated, synchronous engine run."""
    original_hits = core.all_vector_hits
    original_interface = core.point_is_interface
    indexes = {}

    def hits(sources, x, top, bottom):
        result = []
        for source in sources:
            key = id(source)
            cached = indexes.get(key)
            if cached is None:
                cached = (source, VectorIntersectionIndex([source]))
                indexes[key] = cached
            result.extend(cached[1].hits(x, top, bottom))
        return result

    def is_interface(region, point, options, normal=None):
        normals = (_RING_NORMALS if normal is None else
                   np.concatenate((np.asarray([normal], dtype=float), _RING_NORMALS)))
        return bool(core.interface_scores(region, np.repeat([point], len(normals), axis=0),
                                          normals, options).any())

    core.all_vector_hits = hits
    core.point_is_interface = is_interface
    try:
        yield
    finally:
        core.all_vector_hits = original_hits
        core.point_is_interface = original_interface
        indexes.clear()
