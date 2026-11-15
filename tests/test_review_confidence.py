"""Retire automatic point alerts without altering coordinates or link review."""
from pathlib import Path
import copy,json,sys,tempfile,unittest
from unittest.mock import patch
from PIL import Image
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from services.review_confidence import classify,assess,annotate_notes
from services.profile_results import draw_geometry

class ManualPointPolicyTests(unittest.TestCase):
    def fixture(self):
        return dict(nodes=[dict(node_id='a',pixel_x=10.,pixel_y=20.,needs_review=True,position_review_marker=True,
            position_needs_review=True,review_reasons=['frame_contact','thin_ink_near_interface']),
            dict(node_id='b',pixel_x=40.,pixel_y=30.,needs_review=True,review_reasons=['connection_unconfirmed']),
            dict(node_id='c',pixel_x=60.,pixel_y=25.,manual_modified=True,review_reasons=['point_moved'])],
            edges=[dict(from_node='a',to_node='b',accepted=True,status='validated')],
            pending=[dict(from_node='b',to_node='c',accepted=False,status='pending_review')],display_bridges=[])

    def test_point_detection_disabled_for_all_risks_without_moving_or_deleting_points(self):
        graph=self.fixture();before=copy.deepcopy(graph);classify(graph)
        self.assertFalse(graph['point_review_enabled']);self.assertEqual(graph['point_editing_mode'],'manual_all_points')
        self.assertEqual(graph['position_review_regions'],[])
        for old,new in zip(before['nodes'],graph['nodes']):
            self.assertEqual((old['node_id'],old['pixel_x'],old['pixel_y']),(new['node_id'],new['pixel_x'],new['pixel_y']))
            self.assertFalse(new['position_needs_review']);self.assertFalse(new['position_review_marker']);self.assertFalse(new['review_marker'])
            self.assertEqual(new['position_status'],'manual_editable')
        self.assertEqual(graph['edges'],before['edges']);self.assertEqual(graph['pending'],before['pending'])
        self.assertIn('frame_contact',graph['nodes'][0]['historical_position_review']['reasons'])
        self.assertFalse(graph['nodes'][0]['needs_review']);self.assertTrue(graph['nodes'][2]['manual_modified'])
        self.assertFalse(graph['review_confidence_summary']['automatic_point_review'])

    def test_pending_and_display_links_still_require_confirmation(self):
        graph=self.fixture();graph['display_bridges']=[dict(from_node='a',to_node='c')];classify(graph)
        self.assertTrue(all(n['connection_needs_review'] for n in graph['nodes']))
        self.assertTrue(all(n['review_reasons']==['connection_unconfirmed'] for n in graph['nodes']))
        self.assertEqual(graph['review_confidence_summary']['connection_only_count'],3)

    def test_rejected_edges_stay_unconfirmed(self):
        graph=self.fixture();graph['edges'][0]['accepted']=False;classify(graph)
        self.assertTrue(graph['nodes'][0]['connection_needs_review']);self.assertFalse(graph['edges'][0]['accepted'])

    def test_assess_does_not_load_images_or_change_source_files(self):
        graph=self.fixture();original=copy.deepcopy(graph)
        base=ROOT/'runtime/tests/manual_policy';base.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=base) as tmp:
            folder=Path(tmp);file=folder/'graph.json';file.write_text(json.dumps(graph));raw=file.read_bytes()
            with patch('services.review_confidence.evidence',side_effect=AssertionError('point detector must stay disabled')):
                result=assess(folder,graph)
            self.assertEqual(graph,original);self.assertEqual(file.read_bytes(),raw);self.assertFalse(result['point_review_enabled'])

    def test_policy_is_idempotent_and_historical_reasons_are_retained(self):
        graph=self.fixture();classify(graph);before=copy.deepcopy(graph);classify(graph);self.assertEqual(graph,before)

    def test_notes_remove_retired_generated_warnings_but_keep_user_evidence(self):
        graph=classify(self.fixture());text='node_id=a; custom evidence. 本点位于待核对区域或未确认连接附近。 待核对原因：附近墨迹干扰。; point_position_review=true; connection_review=true; 点位待核对：旧异常; nearby_ink_warning_waived=local_source_evidence; 原邻近墨迹警告经局部图像证据复核消除'
        result=annotate_notes(text,graph['nodes'][0]);self.assertIn('custom evidence',result);self.assertNotIn('待核对原因',result)
        self.assertNotIn('point_position_review=true',result);self.assertIn('automatic_point_review=disabled',result);self.assertIn('connection_review=false',result)
        self.assertNotIn('旧异常',result);self.assertNotIn('原邻近墨迹警告',result)
        self.assertEqual(annotate_notes(result,graph['nodes'][0]),result)
        self.assertIn('connection_review=true',annotate_notes('node_id=b',graph['nodes'][1]))

    def test_png_never_draws_legacy_point_warning_rings(self):
        graph=self.fixture();graph.update(edges=[],pending=[]);source=Image.new('RGB',(100,80),'white')
        result=draw_geometry(source,graph)
        self.assertEqual(result.getpixel((10,17)),(255,255,255))
        self.assertEqual(result.getpixel((10,20)),(181,35,197))
        self.assertEqual(source.getpixel((10,20)),(255,255,255))

if __name__=='__main__':unittest.main(verbosity=2)
