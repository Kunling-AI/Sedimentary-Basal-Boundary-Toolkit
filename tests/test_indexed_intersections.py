"""Ordered equivalence and a reproducible vector-query microbenchmark."""
from copy import deepcopy
import json
import math
from pathlib import Path
import random
import sys
import time
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(ROOT / 'src/engine'))
from services.indexed_intersections import VectorIntersectionIndex
import validated_bottom as core


def source(points, identity='trace', **metadata):
    return dict(id=identity, points_px=points, **metadata)


def realistic_sources(source_count=7, point_count=2201):
    traces = []
    for line in range(source_count):
        points = []
        for index in range(point_count):
            x = index * 1.2
            y = 90 + line * 65 + 14 * math.sin(index / 31 + line) + 3 * math.sin(index / 5)
            if index and index % 131 == 0:
                x = points[-1][0]
                y += 2.5
            elif index and index % 173 == 0:
                x -= 5.5
            points.append([x, y])
        traces.append(source(points, f'segment_{line}', source_path_id=f'path_{line // 2}',
                             source_subpath_id=f'subpath_{line}', preferred=line % 3 == 0))
    return traces


class IndexedIntersectionTests(unittest.TestCase):
    def equivalent(self, sources, columns, top=-1000, bottom=1000):
        index = VectorIntersectionIndex(sources)
        for x in columns:
            with self.subTest(x=x):
                self.assertEqual(index.hits(x, top, bottom), core.all_vector_hits(sources, x, top, bottom))
        return index

    def test_empty_and_single_point_sources(self):
        self.equivalent([], [0, 1, -1, 0])
        self.equivalent([source([[0, 2]]), source(np.empty((0, 2)), 'empty')], [0, 2, -2])

    def test_crossings_overlap_direction_order_and_per_source_deduplication(self):
        sources = [
            source([[0, 0], [4, 4], [0, 4], [4, 0], [0, 0], [0, 5], [0, 5]],
                   'first', source_path_id='path', source_subpath_id='subpath', preferred=True),
            source([[4, 0], [0, 4], [0, 0], [4, 4]], 'second'),
            source([[0, 0], [4, 0], [0, 0]], 'third'),
        ]
        index = self.equivalent(sources, [0, 1, 2, 4, 3, 2, -1, 0, 4, 4])
        self.assertEqual([hit['source_segment_id'] for hit in index.hits(2, -100, 100)],
                         ['first', 'first', 'first', 'second', 'third'])
        self.assertEqual([hit['pixel_y'] for hit in index.hits(0, -100, 100)],
                         [0.0, 4.0, 5.0, 4.0, 0.0, 0.0])

    def test_vertical_thresholds_degenerate_segments_and_boundary_tolerances(self):
        sources = [
            source([[0, 1], [0, 9], [0, 1], [0, 1 + 4e-8]], 'vertical'),
            source([[0, 2], [9e-11, 7], [2e-10, 3], [1, 3]], 'near_vertical'),
            source([[0, 4], [0, 4 + 5e-13], [1, 4]], 'degenerate'),
            source([[0, -1e-8], [1, -1e-8], [1, 10 + 1e-8], [0, 10 + 1e-8]], 'y_limits'),
            source([[2, 3], [3, 6]], 'x_limits'),
        ]
        columns = [-1.000001e-8, -1e-8, -9.99999e-9, 0, 9e-11, 1e-10, 2e-10,
                   1, 1 + 1e-8, 2 - 1e-8, 2, 3, 3 + 1e-8, 3 + 1.000001e-8]
        self.equivalent(sources, columns + columns[::-1] + [0, 0], top=0, bottom=10)

    def test_rounding_seen_is_per_source_and_after_y_clipping(self):
        sources = [
            source([[0, -5e-8], [2, -5e-8], [0, 4e-8], [2, 4e-8], [0, 8e-8], [2, 8e-8]], 'a'),
            source([[0, 4e-8], [2, 4e-8]], 'b'),
        ]
        index = self.equivalent(sources, [1, 0, 2, 1], top=0, bottom=1)
        self.assertEqual([hit['pixel_y'] for hit in index.hits(0, 0, 1)], [4e-8, 8e-8, 4e-8])

    def test_random_polylines_arbitrary_query_order_match_exactly(self):
        generator = random.Random(279)
        for case in range(15):
            sources = []
            for trace in range(generator.randrange(1, 8)):
                points = [[generator.uniform(-30, 30), generator.uniform(-20, 20)]]
                for i in range(generator.randrange(15, 75)):
                    previous = points[-1]
                    if i % 13 == 0:
                        points.append(previous.copy())
                    elif i % 11 == 0:
                        points.append([previous[0], generator.uniform(-20, 20)])
                    else:
                        points.append([generator.uniform(-30, 30), generator.uniform(-20, 20)])
                sources.append(source(points, f'{case}:{trace}', preferred=trace % 2 == 0))
            columns = [generator.uniform(-35, 35) for _ in range(30)]
            columns += [point[0] for trace in sources for point in trace['points_px'][::15]]
            columns += columns[:4]
            generator.shuffle(columns)
            self.equivalent(sources, columns, top=-11.25, bottom=13.5)

    def test_source_snapshot_and_returned_records_are_independent(self):
        points = np.array([[0.0, 1.0], [2.0, 3.0], [2.0, 5.0]])
        sources = [source(points, ['original'], preferred={'value': True})]
        expected = deepcopy(core.all_vector_hits(sources, 2, 0, 10))
        index = VectorIntersectionIndex(sources)
        points[:] = 999
        sources[0]['id'].append('changed')
        sources[0]['preferred']['value'] = False
        sources.append(source([[0, 0], [3, 3]], 'extra'))
        self.assertEqual(index.hits(2, 0, 10), expected)
        first = index.hits(2, 0, 10)
        first[0]['source_segment_id'].append('external')
        first[0]['preferred']['value'] = False
        first[0]['normal'][0] = 999
        self.assertEqual(index.hits(2, 0, 10), expected)

    def test_nonfinite_x_and_source_coordinates_match(self):
        sources = [source([[0, 1], [2, 3], [float('nan'), 4], [5, 6]], 'broken'),
                   source([[-2, 3], [3, 4]], 'valid')]
        self.equivalent(sources, [float('nan'), float('inf'), -float('inf'), 1, 2, -2])

    def test_realistic_fixture_microbenchmark(self):
        sources = realistic_sources()
        columns = np.linspace(0, 2640, 401).tolist()
        start = time.perf_counter()
        expected = [core.all_vector_hits(sources, x, 0, 1000) for x in columns]
        oracle_seconds = time.perf_counter() - start
        start = time.perf_counter()
        index = VectorIntersectionIndex(sources)
        build_seconds = time.perf_counter() - start
        start = time.perf_counter()
        actual = [index.hits(x, 0, 1000) for x in columns]
        query_seconds = time.perf_counter() - start
        self.assertEqual(actual, expected)
        print('INDEXED_INTERSECTIONS_BENCHMARK ' + json.dumps({
            'source_count': len(sources), 'segment_count': sum(len(s['points_px']) - 1 for s in sources),
            'columns': len(columns), 'hit_count': sum(map(len, actual)),
            'oracle_seconds': round(oracle_seconds, 6), 'index_build_seconds': round(build_seconds, 6),
            'index_query_seconds': round(query_seconds, 6),
            'query_speedup': round(oracle_seconds / query_seconds, 3),
            'including_build_speedup': round(oracle_seconds / (build_seconds + query_seconds), 3),
        }, sort_keys=True))


if __name__ == '__main__':
    unittest.main()
