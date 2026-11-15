"""Survey-origin geometry, evidence gates, persistence and authenticated routes.

Synthetic controls test numerics only. No test claims coordinates for Yu Fig.1b.
"""
from pathlib import Path
import base64
import csv
import hashlib
import io
import json
import math
import sys
import tempfile
import types
import unittest
import numpy as np
from PIL import Image

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from navigation.geometry import locate,mercator,inverse
from navigation.pdf_context import inspect_pdf
from navigation.store import RecordStore
from services.state import State
from server.handler import Handler

TEST_ROOT=ROOT/'runtime/tests/navigation';TEST_ROOT.mkdir(parents=True,exist_ok=True)


def controls():
    return [dict(x=x,y=y,longitude=lon,latitude=lat,label='Synthetic landmark '+str(i),coordinate_source='test_fixture')
            for i,(x,y,lon,lat) in enumerate([(100,100,-1,1),(900,100,1,1),(900,700,1,-1),(100,700,-1,-1)])]


class GeometryTests(unittest.TestCase):
    def test_known_grid_zero_coordinates_and_direction_reversal(self):
        result=locate(controls(),{'x':500,'y':400},1000,800)
        self.assertTrue(result['geometry_acceptable'])
        self.assertAlmostEqual(result['longitude_deg_e'],0,places=7)
        self.assertAlmostEqual(result['latitude_deg_n'],0,places=7)
        reverse=[dict(c,x=1000-c['x']) for c in controls()]
        other=locate(reverse,{'x':500,'y':400},1000,800)
        self.assertAlmostEqual(other['longitude_deg_e'],0,places=7)
        self.assertIsNone(other['absolute_position_accuracy_m'])

    def test_rotated_affine_grid(self):
        points=[(20,20),(900,10),(920,740),(30,700),(400,120)]
        center=mercator(124,29);matrix=np.array([[110,15],[-20,-130]])
        gcps=[]
        for x,y in points:
            lon,lat=inverse(*(center+matrix@np.array([x-500,y-400])))
            gcps.append(dict(x=x,y=y,longitude=lon,latitude=lat))
        out=locate(gcps,{'x':500,'y':400},1000,800,max_error_m=1000)
        self.assertAlmostEqual(out['longitude_deg_e'],124,places=6)
        self.assertAlmostEqual(out['latitude_deg_n'],29,places=6)
        self.assertTrue(out['geometry_acceptable'])
        self.assertLess(out['leave_one_out_max_m'],.01)

    def test_bad_match_and_extrapolation_remain_candidates(self):
        wrong=controls();wrong[-1]['latitude']+=.4
        self.assertIn('registration_error_exceeds_threshold',locate(wrong,{'x':500,'y':400},1000,800)['issues'])
        self.assertIn('start_outside_control_hull',locate(controls(),{'x':20,'y':50},1000,800)['issues'])

    def test_degenerate_duplicate_unbounded_or_nonfinite_inputs_rejected(self):
        with self.assertRaises(ValueError):locate(controls()[:3],{'x':500,'y':400},1000,800)
        repeated=controls();repeated[-1]=repeated[0]
        with self.assertRaises(ValueError):locate(repeated,{'x':500,'y':400},1000,800)
        line=[dict(x=100+i*100,y=100+i*100,longitude=i,latitude=i) for i in range(4)]
        with self.assertRaises(ValueError):locate(line,{'x':500,'y':400},1000,800)
        for p in [dict(x=float('nan'),y=2),dict(x=True,y=5),dict(x=1000,y=2)]:
            with self.assertRaises(ValueError):locate(controls(),p,1000,800)
        wrong=controls();wrong[0]['latitude']=86
        with self.assertRaises(ValueError):locate(wrong,{'x':500,'y':400},1000,800)


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=TEST_ROOT)
        self.root=Path(self.temp.name).resolve();self.assertTrue(self.root.is_relative_to(TEST_ROOT.resolve()))
        self.state=State(self.root);self.nav=self.state.navigation
        self.ident='a'*24;image_dir=self.root/'previews'/self.ident;image_dir.mkdir(parents=True)
        image=image_dir/'page.png';Image.new('RGB',(1000,800),'white').save(image)
        ref={'reference_id':self.ident,'reference_page':1,'source_name':'synthetic-map-for-tests',
             'image_path':str(image),'source_path':str(ROOT/'examples/inputs/paper.pdf'),
             'image_url':'/previews/'+self.ident+'/page.png','source_sha256':'test-only',
             'image_sha256':hashlib.sha256(image.read_bytes()).hexdigest(),
             'width':1000,'height':800,'job_id':'auto-example','document_clues':{'test_fixture':True}}
        file=self.nav._reference_path(self.ident);file.parent.mkdir(parents=True);file.write_text(json.dumps(ref),encoding='utf-8')
        self.payload={'reference_id':self.ident,'controls':controls(),'start':{'x':500,'y':400},
                      'paper_id':'Yu2026','profile_id':'Fig9','target_section_ids':['section_02'],'provider_id':'openseamap',
                      'direction_confirmed':True,'chart_reviewed':True,
                      'direction_evidence':'Synthetic orientation evidence for an automated integration test only.'}

    def tearDown(self):
        self.state.close();self.temp.cleanup()

    def test_save_sidecar_does_not_mutate_existing_point_tables(self):
        table=next((ROOT/'results/current/section_02').glob('*_restored_basement_*.csv'))
        before=table.read_bytes()
        record=self.nav.save(self.payload)
        self.assertEqual(record['coordinate_role'],'modern_original_survey_start')
        self.assertEqual(record['review_status'],'user_reviewed_registration_estimate')
        self.assertFalse(record['official_enc'])
        self.assertNotIn('source_path',json.dumps(record['reference']))
        for name in ['record.json','profile_start.csv','profile_start.geojson','location_overlay.png']:
            self.assertTrue(self.nav.download(record['record_id'],name).is_file())
        with self.nav.download(record['record_id'],'profile_start.csv').open(encoding='utf-8-sig',newline='') as stream:
            row=next(csv.DictReader(stream));self.assertEqual(float(row['longitude_deg_e']),0)
        geo=json.loads(self.nav.download(record['record_id'],'profile_start.geojson').read_text(encoding='utf-8'))
        self.assertEqual(geo['geometry']['coordinates'],[0,0])
        with self.nav.export_records().open(encoding='utf-8-sig',newline='') as stream:
            exported=list(csv.DictReader(stream))
        self.assertEqual(len(exported),1)
        self.assertEqual(exported[0]['record_id'],record['record_id'])
        self.assertEqual(before,table.read_bytes())
        self.assertEqual(self.state.public(self.state.jobs['auto-example'])['modern_survey_start']['record_id'],record['record_id'])
        again=RecordStore(self.nav.store.root)
        self.assertEqual(again.get(record['record_id'])['profile_id'],'Fig9')
        self.assertFalse(any(p.name.endswith('.pending') for p in self.nav.store.root.iterdir()))

    def test_multiple_profiles_do_not_share_a_single_origin(self):
        first=self.nav.save(self.payload)
        second=dict(first,profile_id='another_profile',longitude_deg_e=.5)
        self.nav.store.add(second)
        public=self.state.public(self.state.jobs['auto-example'])
        self.assertEqual(len(public['modern_survey_starts']),2)
        self.assertNotIn('modern_survey_start',public)
        self.assertIsNone(self.nav.for_job('auto-example'))

    def test_save_requires_direction_evidence_reasonable_geometry_and_matching_identity(self):
        for update in [dict(direction_confirmed=False),dict(chart_reviewed=False),dict(direction_evidence='ok'),
                       dict(start={'x':20,'y':30}),dict(profile_id='F2'),dict(provider_id='china_msa')]:
            with self.subTest(update=update),self.assertRaises(ValueError):self.nav.save(dict(self.payload,**update))
        self.assertFalse(self.nav.listing()['records'])
        with self.assertRaises(ValueError):self.nav.download('../bad','record.json')
        record=self.nav.save(self.payload)
        with self.assertRaises(ValueError):self.nav.download(record['record_id'],'../../private/model_api.json')

    def route(self,path,payload=None,token=True,host='127.0.0.1',origin=None):
        h=object.__new__(Handler);h.server=types.SimpleNamespace(state=self.state,server_port=8892)
        h.path=path;h.headers={'Host':host}
        if token:h.headers['X-App-Token']=self.state.token
        if origin:h.headers['Origin']=origin
        seen={};h.reply=lambda v,status=200:seen.update(status=status,value=v)
        h.file=lambda p,download=False:seen.update(file=str(p),exists=Path(p).is_file(),download=download)
        if payload is None:h.do_GET()
        else:
            raw=json.dumps(payload).encode();h.rfile=io.BytesIO(raw);h.headers['Content-Length']=str(len(raw));h.do_POST()
        return seen

    def test_authenticated_routes_and_downloads(self):
        self.assertTrue(self.route('/geolocation')['exists'])
        self.assertEqual(self.route('/api/navigation/records',token=False)['status'],403)
        self.assertEqual(self.route('/api/navigation/estimate',self.payload,token=False)['status'],403)
        self.assertEqual(self.route('/api/navigation/estimate',self.payload,origin='https://foreign.example')['status'],403)
        self.assertEqual(self.route('/api/navigation/estimate',self.payload)['status'],200)
        record=self.route('/api/navigation/save',self.payload)['value']
        url=record['downloads']['profile_start.csv']
        self.assertEqual(self.route(url,token=False)['status'],403)
        self.assertTrue(self.route(url+'?download=1')['download'])
        self.assertEqual(self.route('/runtime/geolocation/records/'+record['record_id']+'/record.json')['status'],404)
        self.assertEqual(self.route('/api/navigation/records/../record.json')['status'],404)
        self.assertEqual(self.route('/api/navigation/providers',host='foreign.example')['status'],403)

    def test_pdf_clues_and_actual_reference_render(self):
        clue=inspect_pdf(ROOT/'examples/inputs/paper.pdf')
        self.assertEqual(clue['recommended_page'],2)
        self.assertEqual(clue['automatic_coordinate_status'],'requires_geographic_control_points')
        loaded=self.nav.load({'use_example':True,'job_id':'auto-example'})
        self.assertEqual(loaded['reference_page'],2)
        self.assertNotIn('longitude_deg_e',loaded)
        self.assertNotIn('source_path',loaded)
        image=self.root/loaded['image_url'].lstrip('/')
        self.assertTrue(image.is_file())
        with self.assertRaises(ValueError):self.nav.page({'reference_id':loaded['reference_id'],'page':0})
        with self.assertRaises(ValueError):self.nav.load({'pdf':{'name':'x.pdf','data':'eA=='},'job_id':'auto-example'})


if __name__=='__main__':unittest.main(verbosity=2)
