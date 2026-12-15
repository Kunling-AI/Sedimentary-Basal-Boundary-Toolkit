"""Differential tests against the preserved geometry engine and run isolation."""
from pathlib import Path
import sys
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from services.results import preparation_tools
from services.geometry_acceleration import accelerated_geometry

core = preparation_tools().validated


class GeometryAccelerationTests(unittest.TestCase):
    def test_interface_decisions_match_at_corners_edges_and_probe_thresholds(self):
        rng = np.random.default_rng(108)
        region = rng.random((24,29)) > .45
        region[2:8,3:20] = True
        samples = [[0,0],[-.5,12],[28,23],[28.5,23.5],[3.5,7.5]]
        samples += rng.uniform([-2,-2],[31,26],(180,2)).tolist()
        normals = [None, [0.,1.], [1.,0.], [2**-.5,-2**-.5]]
        for options in [core.DEFAULTS,dict(core.DEFAULTS,probe_px=.75,boundary_tolerance_px=1.25)]:
            expected = [core.point_is_interface(region,p,options,n) for p in samples for n in normals]
            with accelerated_geometry(core):
                actual = [core.point_is_interface(region,p,options,n) for p in samples for n in normals]
            self.assertEqual(expected,actual)

    def test_active_lists_preserve_source_order_and_fresh_runs_rebuild(self):
        a = dict(id='a',points_px=[[0,2],[3,4],[3,8],[6,5]])
        b = dict(id='b',points_px=[[1,7],[5,2]],preferred=True)
        original = core.all_vector_hits
        calls = [([a,b],3.),([b,a],2.),([],0.),([a],3.),([b],5.),([a,b],-1.)]
        expected = [original(active,x,0,12) for active,x in calls]
        with accelerated_geometry(core):
            actual = [core.all_vector_hits(list(active),x,0,12) for active,x in calls]
        self.assertEqual(expected,actual)
        a['points_px'][1][1] = 6
        with accelerated_geometry(core):
            self.assertEqual(original([a],2,0,12),core.all_vector_hits([a],2,0,12))
        self.assertIs(core.all_vector_hits,original)

    def test_engine_functions_are_restored_after_failure(self):
        hits, interface = core.all_vector_hits, core.point_is_interface
        with self.assertRaisesRegex(RuntimeError,'failed input'):
            with accelerated_geometry(core):
                raise RuntimeError('failed input')
        self.assertIs(core.all_vector_hits,hits)
        self.assertIs(core.point_is_interface,interface)


if __name__ == '__main__':
    unittest.main()
