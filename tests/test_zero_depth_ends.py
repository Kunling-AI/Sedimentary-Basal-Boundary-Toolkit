"""Endpoint taper tests use synthetic pixels. No paper-specific rules."""
import copy
import json
from pathlib import Path
import sys
import unittest

import numpy as np
from PIL import Image

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
import test_time_depth as fixtures
from services.zero_depth_ends import complete, zero_at_top

FRAME=[3,3,117,60]
TIME=dict(type='time',axis='y',unit='s',travel_time_kind='twt',calibrated=True,
          ticks_px=[[3,0],[23,1],[43,2]],linear_fit=[.05,-.15])


class ZeroEndTests(unittest.TestCase):
    def setUp(self):
        self.fixture=fixtures.PostprocessingTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)
        self.source=self.fixture.source
        self.service=self.fixture.state.postprocessing
        self.job=self.fixture.state.jobs[self.fixture.f.jid]
        self.g=copy.deepcopy(self.fixture.graph)
        for n,x,y in zip(self.g['nodes'],[25,60,96],[4,24,4]):
            n.update(pixel_x=x,pixel_y=y)
        self.im=np.full((64,121,3),255,dtype=np.uint8)
        self.im[3,3:118]=0
        self.mask=np.zeros(self.im.shape[:2],dtype=np.uint8)
        for x in range(25,97):
            b=4+min(x-25,96-x,20)
            self.mask[4:b+1,x]=255
            self.im[4:b+1,x]=(65,140,220)
            self.im[b,x]=0
        self.files()
        path=self.source/'job.json'
        settings=json.loads(path.read_text(encoding='utf-8-sig'))
        settings.update(frame_px=FRAME,roi_px=FRAME)
        path.write_text(json.dumps(settings),encoding='utf-8')
        (self.source/'graph.json').write_text(json.dumps(self.g),encoding='utf-8')

    def files(self):
        Image.fromarray(self.im).save(self.source/'input.png')
        Image.fromarray(self.mask).save(self.source/'sediment_region_mask.png')

    def result(self,axis=TIME,step=2.5):
        return complete(self.source,self.g,FRAME,{},lambda:axis,step)

    def save(self,kind,**params):
        return self.service.save(kind,dict(self.fixture.base,**params))

    def test_two_ends_exact_zero_and_inward_spacing(self):
        graph=self.result()
        self.assertEqual([r['side'] for r in graph['zero_depth_ends']['spans']],['L','R'])
        self.assertEqual(len(graph['nodes']),23)
        self.assertEqual(len(graph['edges']),20)
        self.assertEqual(graph['nodes'][0]['pixel_x'],3)
        self.assertEqual(graph['nodes'][-1]['pixel_x'],117)
        xs=[n['pixel_x'] for n in graph['nodes'] if n['node_id'].startswith('ZE_L')]
        self.assertLessEqual(max(np.diff(xs)),2.5)
        self.assertEqual(len(self.result(step=1)['nodes']),48)
        self.assertEqual(len(self.g['nodes']),3)
        self.assertIs(complete(self.source,graph,FRAME,{},lambda:TIME,2.5),graph)
        self.assertTrue(all(n['pixel_y']==3 for n in graph['nodes'] if n['node_id'].startswith('ZE_')))

    def test_no_axis_wrong_time_axis_or_nonzero_top(self):
        for a in [{},dict(TIME,calibrated=False),dict(TIME,travel_time_kind='owt'),
                  dict(TIME,axis='x'),dict(TIME,panel_origin_px=[3,8]),
                  dict(TIME,ticks_px=[[3,2],[23,3],[43,4]],linear_fit=[.05,1.85])]:
            self.assertIs(self.result(a),self.g)
        self.assertTrue(zero_at_top(dict(type='distance',depth_calibration=dict(
            ticks_px=[[3,0],[43,2]],linear_fit_km=[.05,-.15])),{},FRAME))

    def test_one_end_broken_other_end_occluded(self):
        self.im[3,10]=255
        self.files()
        self.assertEqual([s['side'] for s in self.result()['zero_depth_ends']['spans']],['R'])
        excluded=np.zeros_like(self.mask)
        excluded[3,105]=255
        Image.fromarray(excluded).save(self.source/'auto_annotation_exclusion_mask.png')
        self.assertIs(self.result(),self.g)

    def test_nothing_inserted_in_an_interior_gap(self):
        self.mask[:,47:72]=0
        self.files()
        result=self.result()
        self.assertEqual([n['node_id'] for n in result['nodes'] if 25<n['pixel_x']<96],['B'])

    def test_fault_at_tip_does_not_hide_the_zero_line_or_create_a_link(self):
        self.im[4,3:118]=0
        self.im[4:7,24:26]=(208,12,12)
        self.im[4:7,96:98]=(208,12,12)
        self.files()
        g=self.result()
        self.assertEqual([s['tip_x'] for s in g['zero_depth_ends']['spans']],[24,97])
        self.assertFalse(any(e.get('connection_kind')=='observed_tip_contact' for e in g['edges']))
        self.im[3,8]=255
        self.files()
        self.assertEqual([s['side'] for s in self.result()['zero_depth_ends']['spans']],['R'])

    def test_direct_depth_calibration_and_nonzero_reference(self):
        depth=dict(ticks_px=[[3,0],[43,2]],linear_fit_km=[.05,-.15])
        axis=dict(type='distance',depth_calibration=depth)
        self.assertEqual(self.result(axis)['zero_depth_ends']['added_count'],20)
        offset=dict(ticks_px=[[3,1],[43,3]],linear_fit_km=[.05,.85])
        self.assertIs(self.result(dict(axis,depth_calibration=offset)),self.g)

    def test_no_taper_no_mask_or_manual_geometry(self):
        self.g['nodes'][0]['manual_modified']=True
        self.assertIs(self.result(),self.g)
        self.g['nodes'][0].pop('manual_modified')
        self.mask[4:26,25:97]=255
        self.files()
        self.assertIs(self.result(),self.g)
        self.mask[:]=0
        self.files()
        self.assertIs(self.result(),self.g)

    def test_picks_export_even_without_velocity_and_respect_user_deletion(self):
        self.save('axis',type='time',unit='s',axis='y',ticks_px=TIME['ticks_px'],travel_time_kind='twt',
                  distance_ticks_px=[[3,0],[60,5.7],[117,11.4]],distance_unit='km')
        _,_,fields,rows=self.fixture.rows()
        self.assertEqual(len(fields),17)
        self.assertEqual([r['point_id'] for r in [rows[0],rows[-1]]],['zL0001','zR0001'])
        self.assertEqual([float(r['chainage_km']) for r in [rows[0],rows[-1]]],[0,11.4])
        self.assertTrue(all(r['twt_ms']==r['depth_km']=='0' for r in rows if r['point_id'].startswith('z')))
        self.assertTrue(all(r['depth_km']=='' for r in rows if r['point_id'].startswith('p')))
        g=self.service.effective_graph(self.job,self.source)
        removed=g['nodes'][0]['node_id']
        edges=[e for e in g['edges'] if removed not in [e['from_node'],e['to_node']]]
        view=self.save('review',nodes=g['nodes'][1:],deleted_node_ids=[removed],edges=edges,pending=[])
        self.assertEqual(len(view['choices']),22)
        self.assertNotIn('zL0001',[r['point_id'] for r in self.fixture.rows()[3]])
        self.assertEqual((self.source/self.fixture.name).read_bytes(),self.fixture.before)

    def test_density_change_replaces_derived_points_and_can_be_undone(self):
        self.save('axis',type='time',unit='s',axis='y',ticks_px=TIME['ticks_px'],travel_time_kind='twt')
        a=self.save('sampling',horizontal_step_px=1,vertical_step_px=1)
        self.assertEqual(len(a['choices']),48)
        b=self.save('sampling',horizontal_step_px=2.5,vertical_step_px=2.5)
        self.assertEqual(len(b['choices']),23)
        self.assertEqual(len(set(n['point_id'] for n in b['choices'])),23)
        self.assertEqual(len(self.save('sampling-undo')['choices']),48)
