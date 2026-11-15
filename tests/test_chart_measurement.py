"""Synthetic coordinates only: chart measurement, binding and final CSV."""
import copy,csv,io,json,sys,tempfile,unittest
from pathlib import Path
from PIL import Image
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from services.state import State
from services.joint_export import section_fingerprint,matched_record
from test_joint_export import FIELDS

class MeasurementTests(unittest.TestCase):
    def setUp(self):
        base=ROOT/'runtime/tests/chart_measurement';base.mkdir(parents=True,exist_ok=True);self.tmp=tempfile.TemporaryDirectory(dir=base)
        self.root=Path(self.tmp.name);self.state=State(self.root);self.out=self.root/'output';self.out.mkdir();self.job='measured_test'
        self.state.jobs[self.job]=dict(id=self.job,out=self.out,status='done');self.identity=dict(paper_id='Synthetic2020',profile_id='Test-Line',figure_id='Fig1',source_stage='present')
        self.graph=dict(nodes=[dict(node_id='N'+str(i),pixel_x=20.+i*40,pixel_y=50.,needs_review=False) for i in range(5)],edges=[dict(from_node='N'+str(i),to_node='N'+str(i+1),status='validated',accepted=True) for i in range(4)],pending=[])
        (self.out/'graph.json').write_text(json.dumps(self.graph));(self.out/'job.json').write_text(json.dumps(dict(name='Synthetic only')))
        Image.new('RGB',(240,100),'white').save(self.out/'input.png');self.csv=self.out/'synthetic.csv'
        with self.csv.open('w',encoding='utf-8-sig',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=FIELDS);writer.writeheader();writer.writerows(dict(self.identity,point_id='p'+str(i+1),depth_km='2.5',chainage_km=str(i),notes='node_id=N'+str(i)) for i in range(5))
        (self.out/'point_table_export.json').write_text(json.dumps(dict(spec=dict(filename=self.csv.name,identity=self.identity))))
        self.before={p:p.read_bytes() for p in self.out.iterdir() if p.is_file()}
        picks=self.state.postprocessing.public(self.job,'root')['choices']
        self.payload=dict(job_id=self.job,section_key='root',geometry_fingerprint=section_fingerprint(self.out),coordinate_source='chart_pick',evidence='Synthetic chart locations and direction checked',confirmed=True,
            points=[dict(picks[i],point_role=role,longitude_deg_e=lon,latitude_deg_n=lat) for i,role,lon,lat in [(0,'start',-2.,1.),(2,'turn',-1.,1.1),(4,'end',0.,1.2)]])
    def tearDown(self):self.state.close();self.tmp.cleanup()
    def rows(self):
        folder,manifest=self.state.joint_exports.prepare(self.job)
        with (folder/manifest['tables'][0]['archive_path']).open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
    def test_measurement_saves_all_route_vertices_into_only_corresponding_rows(self):
        result=self.state.navigation.measure(self.payload);self.assertTrue(result['point_navigation_summary']['complete']);self.assertEqual(len(result['route_markers']),3)
        rows=self.rows();self.assertEqual(len(rows[0]),17)
        for index,row in enumerate(rows):
            self.assertEqual(row['depth_km'],'2.5');self.assertEqual(row['chainage_km'],str(index))
            if index in (0,2,4):self.assertTrue(row['longitude_deg_e']);self.assertEqual(row['navigation_method'],'chart_direct_measurement')
            else:self.assertEqual(row['longitude_deg_e'],'');self.assertEqual(row['latitude_deg_n'],'')
        self.assertEqual(rows[2]['longitude_deg_e'],'-1.00000000');self.assertIn('route_point_role=turn',rows[2]['notes'])
        record=self.state.navigation.store.get(result['measurement_record_id']);self.assertIsNone(record['estimated_registration_error_m']);self.assertTrue((self.state.navigation.store.folder(record['record_id'])/'location_overlay.png').is_file())
        self.assertTrue(all(p.read_bytes()==raw for p,raw in self.before.items()))
    def test_known_coordinates_work_without_external_map_or_source_pdf(self):
        self.payload['coordinate_source']='known_coordinates';self.state.navigation.measure(self.payload)
        self.assertEqual(self.rows()[0]['navigation_method'],'user_supplied_verified_coordinates')
    def test_invalid_input_and_stale_node_positions_do_not_create_records(self):
        variants=[]
        p=copy.deepcopy(self.payload);p['confirmed']=False;variants.append(p)
        p=copy.deepcopy(self.payload);p['geometry_fingerprint']='old';variants.append(p)
        p=copy.deepcopy(self.payload);p['points']=p['points'][:-1];variants.append(p)
        for field,value in [('point_id','foreign'),('point_id','p1'),('longitude_deg_e',float('nan')),('latitude_deg_n',91),('pixel_x',99),('longitude_deg_e',True)]:
            p=copy.deepcopy(self.payload);p['points'][1][field]=value;variants.append(p)
        p=copy.deepcopy(self.payload);p['points'][1].update(longitude_deg_e=-2.,latitude_deg_n=1.);variants.append(p)
        for p in variants:
            with self.assertRaises(ValueError):self.state.navigation.measure(p)
        self.assertFalse(self.state.navigation.store.listing())
    def test_scope_and_source_fingerprint_prevent_reusing_unrelated_positions(self):
        result=self.state.navigation.measure(self.payload);record=self.state.navigation.store.get(result['measurement_record_id'])
        self.assertIsNone(matched_record([record],'another_job',self.identity,'','',self.out))
        self.assertIsNone(matched_record([record],self.job,self.identity,'section_02','',self.out))
        Image.new('RGB',(240,100),'black').save(self.out/'input.png')
        self.assertIsNone(matched_record([record],self.job,self.identity,'','',self.out));self.assertFalse(self.state.postprocessing.public(self.job,'root')['point_navigation_summary']['complete'])
    def test_geometry_review_invalidates_old_row_bindings(self):
        self.state.navigation.measure(self.payload);graph=copy.deepcopy(self.graph);graph['nodes'][0].update(pixel_y=55.,manual_modified=True)
        self.state.postprocessing.save('review',dict(job_id=self.job,section_key='root',nodes=graph['nodes'],edges=graph['edges'],pending=[],confirmed=True))
        self.assertTrue(all(not r['longitude_deg_e'] for r in self.rows()))

    def test_confirming_points_without_moving_preserves_coordinate_bindings(self):
        self.state.navigation.measure(self.payload)
        self.state.postprocessing.save('review',dict(job_id=self.job,section_key='root',nodes=self.graph['nodes'],edges=self.graph['edges'],pending=[],confirmed=True))
        self.assertTrue(self.state.postprocessing.public(self.job,'root')['point_navigation_summary']['complete'])
        self.assertEqual(sum(bool(r['longitude_deg_e']) for r in self.rows()),3)

if __name__=='__main__':unittest.main(verbosity=2)
