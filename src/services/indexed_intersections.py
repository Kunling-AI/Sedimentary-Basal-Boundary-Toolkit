"""Ordered vector intersections backed by an immutable interval index."""
from bisect import bisect_left, bisect_right
from copy import deepcopy
from dataclasses import dataclass
import math

import numpy as np


@dataclass(frozen=True, slots=True)
class _SourceSnapshot:
    points: np.ndarray
    delta: np.ndarray
    lengths: tuple
    metadata: dict


@dataclass(frozen=True, slots=True)
class _IntervalNode:
    center: float
    lower_values: tuple
    lower_ids: tuple
    upper_values: tuple
    upper_ids: tuple
    left: object
    right: object

    def collect(self, x, selected):
        if x < self.center:
            stop = bisect_right(self.lower_values, x)
            selected.extend(self.lower_ids[:stop])
            if self.left is not None:
                self.left.collect(x, selected)
        elif x > self.center:
            start = bisect_left(self.upper_values, x)
            selected.extend(self.upper_ids[start:])
            if self.right is not None:
                self.right.collect(x, selected)
        else:
            selected.extend(self.lower_ids)


def _build_intervals(ordered, lower, upper):
    if not ordered:
        return None
    center = lower[ordered[len(ordered) // 2]]
    left, right, crossing = [], [], []
    for index in ordered:
        if upper[index] < center:
            left.append(index)
        elif lower[index] > center:
            right.append(index)
        else:
            crossing.append(index)
    by_upper = sorted(crossing, key=upper.__getitem__)
    return _IntervalNode(
        center,
        tuple(lower[index] for index in crossing), tuple(crossing),
        tuple(upper[index] for index in by_upper), tuple(by_upper),
        _build_intervals(left, lower, upper),
        _build_intervals(right, lower, upper),
    )


class VectorIntersectionIndex:
    """Snapshot sources once; return the engine's original ordered hit records.

    The centered interval tree accepts columns in any order. Queries only visit
    intersecting segments and tree branches, then restore source/segment order
    before applying the original interpolation and per-source deduplication.
    """

    def __init__(self, sources):
        snapshots, segment_sources, segment_numbers = [], [], []
        lower, upper = [], []
        for source_index, source in enumerate(sources):
            points = np.array(source['points_px'], dtype=float, copy=True)
            a, b = points[:-1], points[1:]
            delta = b - a
            source_lower = np.minimum(a[:, 0], b[:, 0]) - 1e-8
            source_upper = np.maximum(a[:, 0], b[:, 0]) + 1e-8
            lengths = tuple(math.hypot(dx, dy) for dx, dy in delta)
            points.setflags(write=False)
            delta.setflags(write=False)
            snapshots.append(_SourceSnapshot(points, delta, lengths, deepcopy({
                'source_segment_id': source['id'],
                'source_path_id': source.get('source_path_id', ''),
                'source_subpath_id': source.get('source_subpath_id', ''),
                'preferred': source.get('preferred', False),
            })))
            for segment_index, (lo, hi) in enumerate(zip(source_lower, source_upper)):
                if math.isnan(lo) or math.isnan(hi):
                    continue
                segment_sources.append(source_index)
                segment_numbers.append(segment_index)
                lower.append(float(lo))
                upper.append(float(hi))
        self._sources = tuple(snapshots)
        self._segment_sources = tuple(segment_sources)
        self._segment_numbers = tuple(segment_numbers)
        ordered = sorted(range(len(lower)), key=lower.__getitem__)
        self._root = _build_intervals(ordered, lower, upper)

    def hits(self, x, top, bottom):
        if self._root is None or math.isnan(x):
            return []
        selected = []
        self._root.collect(x, selected)
        selected.sort()
        hits, seen, previous_source = [], set(), None
        for selected_index in selected:
            source_index = self._segment_sources[selected_index]
            if source_index != previous_source:
                seen = set()
                previous_source = source_index
            source = self._sources[source_index]
            i = self._segment_numbers[selected_index]
            a = source.points
            dx, dy = source.delta[i]
            if abs(dx) < 1e-10:
                if abs(x - a[i, 0]) > 1e-8:
                    continue
                ys = [a[i, 1], a[i + 1, 1]]
            else:
                t = (x - a[i, 0]) / dx
                ys = [a[i, 1] + t * dy]
            length = source.lengths[i]
            if length < 1e-12:
                continue
            for y in ys:
                if not top - 1e-8 <= y <= bottom + 1e-8 or round(float(y), 7) in seen:
                    continue
                seen.add(round(float(y), 7))
                metadata = deepcopy(source.metadata)
                hits.append({
                    'pixel_x': float(x), 'pixel_y': float(y),
                    'source_segment_id': metadata['source_segment_id'],
                    'source_path_id': metadata['source_path_id'],
                    'source_subpath_id': metadata['source_subpath_id'],
                    'normal': [-dy / length, dx / length],
                    'kind': 'coincident_vertical_endpoint' if abs(dx) < 1e-10 else 'vertical_intersection',
                    'preferred': metadata['preferred'],
                })
        return hits
