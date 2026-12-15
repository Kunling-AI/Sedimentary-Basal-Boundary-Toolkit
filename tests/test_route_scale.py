import sys,unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from services.route_scale import geographic_scale


class RouteScaleTests(unittest.TestCase):
    def setUp(self):
        self.navigation=dict(coordinates_validated=True,binding_coordinates_reviewed=True,binding_method='user_reviewed_route_vertex_binding')
        self.record=dict(record_id='example',route_points=[dict(point_role='start',longitude_deg_e=179,latitude_deg_n=0),dict(point_role='end',longitude_deg_e=-179,latitude_deg_n=0)])
        self.markers=[dict(route_order=0,pixel_x=120),dict(route_order=1,pixel_x=20)]

    def test_short_arc_across_dateline_and_reversed_endpoints(self):
        scale,notice=geographic_scale(self.record,self.navigation,self.markers,[10,3]);self.assertIn('可能被低估',notice)
        self.assertAlmostEqual(scale['map_length_km'],222.39,places=2)
        self.assertAlmostEqual(scale['linear_fit_km'][0],2.2239,places=4)
        self.assertAlmostEqual(scale['linear_fit_km'][1],-22.239,places=3)

    def test_incomplete_ambiguous_and_unreviewed_are_not_scales(self):
        for record,navigation,markers,origin in [
            (self.record,self.navigation,self.markers,None),(self.record,self.navigation,self.markers[:1],[0,0]),
            (self.record,dict(self.navigation,binding_coordinates_reviewed=False),self.markers,[0,0]),
            (self.record,dict(self.navigation,approximate=True),self.markers,[0,0]),
            (self.record,self.navigation,[dict(p,pixel_x=25) for p in self.markers],[0,0]),
            (dict(self.record,route_points=self.record['route_points'][:1]),self.navigation,self.markers,[0,0]),
            (dict(self.record,route_points=[dict(p,longitude_deg_e=400) for p in self.record['route_points']]),self.navigation,self.markers,[0,0])]:
            with self.subTest(record=record,navigation=navigation,markers=markers,origin=origin):
                scale,notice=geographic_scale(record,navigation,markers,origin);self.assertIsNone(scale);self.assertTrue(notice)
