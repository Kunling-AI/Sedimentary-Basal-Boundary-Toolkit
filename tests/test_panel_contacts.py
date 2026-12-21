"""Regression tests for narrow mask slits and label-covered PDF contacts."""
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'src'))
from paper_import.selected_restorations import _retain_fault_fill
from paper_import.word_strokes import in_panel, word_strokes
from services.annotation_ink import recover_contacts


class MaskTests(unittest.TestCase):
    def test_fault_mask_only_and_no_bridging_a_step_or_blank(self):
        region = np.zeros((28,53),bool)
        region[1:21,1:51] = True
        fill = region.copy()
        fault = np.zeros_like(region)
        for x in (5,15,25,35):
            region[:,x:x+2] = False
            fault[14:23,x:x+2] = True
            fill[14:,x:x+2] = False
        fault[:,15:17] = False
        fill[:,25:27] = False
        region[20,37] = False
        before = region.copy()
        self.assertEqual(_retain_fault_fill(region,fill,fault,[0,1,52,27]), [5,6])
        self.assertTrue(np.array_equal(np.flatnonzero(np.any(region!=before,axis=0)), [5,6]))
        self.assertTrue(region[1:21,5:7].all())
        self.assertFalse(region[21:,5:7].any())


class WordTests(unittest.TestCase):
    def setUp(self):
        self.curve = dict(stroke=True,fill=False,x0=5,x1=45,top=30,bottom=30,
                          path=[('m',(45,30)),('c',(43,30),(37,30),(5,30))])
        self.sources = [dict(points_px=[[2,20],[8,20]]),dict(points_px=[[21,20],[35,20]])]
        self.region = np.zeros((40,40),bool)
        self.region[2:20,:] = True
        self.floor = ~self.region
        self.mask = np.zeros_like(self.region)
        self.mask[11:25,9:21] = True
        self.target = np.zeros_like(self.region)
        self.frame = np.zeros_like(self.region)

    def strokes(self, *curves):
        page = SimpleNamespace(lines=[],curves=list(curves or [self.curve]))
        words = word_strokes(page, [[15,22,25,34]], 1,1)
        return in_panel({'word_strokes_px':words}, [5,10], [1,1,37,37])

    def recover(self, strokes, arrows=()):
        return recover_contacts(strokes,self.sources,self.region,self.floor,self.region,
                                self.target,self.mask,self.frame,arrows)

    def test_reversed_cubic_keeps_both_glyph_and_exposed_flanks(self):
        result = self.recover(self.strokes())
        self.assertEqual((result[0]['first_column'],result[0]['last_column']), (9,20))
        np.testing.assert_allclose(self.sources[-1]['points_px'], [[x,20] for x in range(8,22)])
        self.assertFalse(self.mask[20,:].any())
        self.assertTrue(self.mask[19,9:21].all() and self.mask[21,9:21].all())
        self.assertTrue(self.target[20,8:22].all())

    def test_cubic_follows_original_stroke_instead_of_a_chord(self):
        path=[('m',(5,30)),('c',(9,22),(22,26),(45,30))]
        curve = self.strokes(dict(self.curve,path=path,top=22))[0]
        self.assertLess(min(curve['ys']),17)
        self.assertEqual(self.recover([curve]), [])

    def test_ambiguous_or_partial_strokes_keep_gap(self):
        original = self.mask.copy()
        self.assertEqual(self.recover(self.strokes(self.curve,self.curve)), [])
        for changes in (dict(dash=([2,3],0)),dict(fill=True),dict(path=[]),
                        dict(path=[('m',(17,30)),('l',(45,30))]),
                        dict(path=self.curve['path']+[('h',)])):
            self.assertFalse(self.strokes(dict(self.curve,**changes)))
        self.assertEqual(self.recover(self.strokes(),[[11,8,20,30]]), [])
        self.frame[20,15]=True
        self.assertEqual(self.recover(self.strokes()), [])
        np.testing.assert_array_equal(self.mask,original)

    def test_no_extension_without_two_flanks_and_outer_contact(self):
        self.assertEqual(self.recover([]), [])
        self.floor[21,13]=False
        self.assertEqual(self.recover(self.strokes()), [])
        self.floor[21,13]=True
        self.sources.pop()
        self.assertEqual(self.recover(self.strokes()), [])
        self.assertFalse(self.target.any())


if __name__ == '__main__':
    unittest.main()
