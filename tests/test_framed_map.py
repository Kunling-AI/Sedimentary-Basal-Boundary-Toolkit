"""Framed raster registration. No paper, online chart or local OCR installation required."""
import sys
import unittest
from pathlib import Path
from PIL import Image, ImageDraw
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from navigation import framed_map as fm
from navigation.survey_location import search_plan
from services.route_scale import segment_km
from services.joint_export import analysis_allows
from services.automatic_endpoints import binding


class FrameTests(unittest.TestCase):
    def setUp(self):
        self.xs=[50,350,650]
        self.ys=[50,355,660]
        self.labels=dict(x0='110°E',x1='111°',x2='112°',y0='12°',y1='11°',y2='10°',north='12°N')
        self.labels.update({'r0.0.-3':'AB01','r0.0.3':'ABO1'})
        self.controls=fm.controls_from_ticks(self.xs,self.ys,self.labels)
        self.info=dict(profile='AB01',start='NW',length_km=104,source={'page':4})
        self.data=dict(size=[700,700],controls=self.controls,observations=self.labels,
                       lines=[dict(width=4,angle=45,coverage=.98,ends=[[250,250],[450,450]])])

    def match(self,direction=None):
        return fm.match_line(self.data,self.info,[0,0,200,200],1,direction,segment_km)

    def test_caption_self_reference_excluded(self):
        pages=[dict(page=1,lines=[dict(text='图１ 海域构造区划',bbox=[0,0,40,20])]),
               dict(page=2,lines=[dict(text='图４ AB01测线平衡剖面',bbox=[0,0,40,20])])]
        p=search_plan(pages,'Fig4','AB01','图４ AB01测线平衡剖面 Ｆｉｇ．４ Balanced profile')
        self.assertEqual(p['location_references'],[])
        self.assertEqual([m['figure'] for m in p['candidate_maps']],['Fig1'])

    def test_length_and_start_belong_to_same_line(self):
        text='ＡＢ０１测线剖面长度１０４ｋｍ，西北端始于盆地。AB02测线剖面长度53km，东南端始于隆起。'
        pages=[dict(page=4,text=text)]
        self.assertEqual(fm.line_evidence(pages,'AB01')['length_km'],104)
        self.assertEqual(fm.line_evidence(pages,'AB02')['start'],'SE')
        self.assertIsNone(fm.line_evidence(pages,'AB0'))
        self.assertIsNone(fm.line_evidence([{'page':2}],'AB01'))
        self.assertEqual(fm.line_evidence([dict(page=6,text='Line AB01 is 104 km long and starts in the NW.')],'AB01')['start'],'NW')
        pages.append(dict(page=5,text='AB01测线全长50km，西北端始于盆地。'))
        self.assertIsNone(fm.line_evidence(pages,'AB01'))

    def test_missing_direction_or_bad_tick(self):
        for k,v in [('north',''),('y1','12°'),('x2','116°'),('x1','111°30′'),('x0','110')]:
            self.assertIsNone(fm.controls_from_ticks(self.xs,self.ys,{**self.labels,k:v}))

    def test_fit_and_safety(self):
        m,reason=self.match()
        self.assertIsNone(reason)
        route=m['estimate']
        self.assertEqual(len(route['route_points']),2)
        self.assertIsNone(route['point_interpolation'])
        self.assertEqual(route['coordinate_quality'],fm.QUALITY)
        self.assertLess(route['route_points'][0]['longitude_deg_e'],route['route_points'][1]['longitude_deg_e'])
        self.assertEqual(self.match({'left':'SE','right':'NW'})[1],'map_line_and_section_direction_disagree')
        self.info['length_km']=20
        self.assertEqual(self.match()[1],'survey_length_mismatch')
        self.data['lines'][0]['ends'][0]=[2,2]
        self.assertEqual(self.match()[1],'map_registration_failed')

    def test_wrong_and_ambiguous_identifiers(self):
        self.data['lines']*=2
        self.labels.update({'r1.0.-3':'AB01','r1.0.3':'AB01'})
        self.assertEqual(self.match()[1],'map_line_label_not_unique')
        self.info['profile']='AB02'
        self.assertIsNone(self.match()[0])

    def test_real_pixel_geometry_synthetic_frame(self):
        img=Image.new('RGB',(700,700),'white')
        pen=ImageDraw.Draw(img)
        pen.rectangle((50,50,650,660),outline='black',width=3)
        for x in [350]:
            for y,k in [(50,1),(660,-1)]:pen.line((x,y,x,y+k*18),fill='black',width=2)
        for x,k in [(50,1),(650,-1)]:pen.line((x,355,x+k*20,355),fill='black',width=2)
        pen.line((250,250,450,450),fill=(0,155,50),width=8)
        xs,ys=fm.frame(img)
        self.assertEqual((len(xs),len(ys)),(3,3))
        routes=list(fm.line_candidates(img,xs,ys))
        self.assertEqual(len(routes),1)
        np.testing.assert_allclose(routes[0]['ends'],[[250,250],[450,450]],atol=2)

    def test_only_full_span_and_only_endpoints(self):
        def span(x,y):return fm.accepts_span([dict(x_type='chainage_km',chainage_km=t) for t in [x,y]],104)
        self.assertTrue(span(.1,103.8))
        self.assertFalse(span(20,104))
        self.assertFalse(span(.1,84))
        self.assertFalse(span(0,float('nan')))
        record=dict(self.match()[0]['estimate'],navigation_method=fm.METHOD,record_id='check',
                    review_status='automatic_published_evidence',geometry_acceptable=True,
                    automatic_evidence_validated=True,resolved_profile_id='AB01')
        self.assertTrue(fm.valid_record(record))
        self.assertFalse(fm.valid_record(dict(record,coordinate_quality='published_exact')))
        self.assertTrue(analysis_allows(record,dict(status='approximate',record_id='check')))
        self.assertFalse(analysis_allows(record,dict(status='unresolved',record_id='check')))
        choices=[dict(point_id=str(i),node_id=str(i),pixel_x=i,pixel_y=2) for i in [1,2,3]]
        out=binding(choices,record)
        self.assertEqual([a['point_id'] for a in out['assignments']],['1','3'])
        self.assertFalse(out['geographic_interpolation'])


if __name__=='__main__':
    unittest.main()

