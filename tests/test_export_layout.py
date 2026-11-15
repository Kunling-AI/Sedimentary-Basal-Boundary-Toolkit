"""Download names group physical lines and preserve every period and source."""
from pathlib import Path,PurePosixPath
import csv,io,json,re,sys,tempfile,unittest,zipfile
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from batch_import.export_layout import ExportLayout,ExportRegistry,CUKUR_SHA,component,paper_name,period_title


class ExportLayoutTests(unittest.TestCase):
    def setUp(self):
        base=ROOT/'runtime/tests/export_layout';base.mkdir(parents=True,exist_ok=True)
        self.tmp=tempfile.TemporaryDirectory(dir=base);self.root=Path(self.tmp.name)
    def tearDown(self):self.tmp.cleanup()
    def section(self,out,key,paper='Wang2020',profile='X7',period='end_late_miocene',figure='Fig9',sha='fixture',y=0):
        folder=out/key;folder.mkdir(parents=True)
        identity=dict(paper_id=paper,profile_id=profile,source_stage=period,figure_id=figure)
        (folder/'job.json').write_text(json.dumps(dict(export_metadata=identity,image_provenance=dict(source_pdf_sha256=sha,source_figure_id=figure,panel_crop_in_figure_px=[0,y,100,y+80]))),encoding='utf-8')
        (folder/'point_table_export.json').write_text(json.dumps(dict(spec=dict(filename='very_long_original_table.csv',identity=identity))),encoding='utf-8')
        (folder/'very_long_original_table.csv').write_bytes(b'point_id,depth_km\np0001,1\n')
        return folder
    def test_short_author_year_and_windows_safe_components(self):
        self.assertEqual(paper_name({'paper_id':'Cukur2011'}),'Cukur2011')
        self.assertEqual(paper_name({},'Cukur et al. 2011 - A very long paper title'),'Cukur2011')
        self.assertEqual(paper_name({},'Cukur 等 - 2011 - Long title.pdf'),'Cukur2011')
        self.assertEqual(paper_name({'paper_id':'paper_uncertain'}),'作者年份待核对')
        self.assertEqual(component('CON'),'_CON');self.assertNotIn('/',component('../../X7'))
        self.assertLessEqual(len(component('a'*100)),48)
    def test_all_periods_share_one_profile_and_duplicate_periods_never_overwrite(self):
        self.section(self.root,'section_01');self.section(self.root,'section_02',period='present')
        self.section(self.root,'section_03',figure='Fig10')
        layout=ExportLayout(self.root)
        self.assertEqual(layout.path('section_01','点表.csv'),'Wang2020/X7/End Late Miocene/点表.csv')
        self.assertEqual(layout.path('section_02','点表.csv'),'Wang2020/X7/Present/点表.csv')
        self.assertEqual(layout.path('section_03','点表.csv'),'Wang2020/X7/End Late Miocene_Fig10/点表.csv')
        self.assertEqual({s['profile'] for s in layout.sections.values()},{'X7'})
        self.assertEqual(period_title('Late Eocene – Early Oligocene'),'Late Eocene - Early Oligocene')
        self.assertEqual(period_title('early_miocene_and_late_miocene'),'Early Miocene and Late Miocene')
        self.assertEqual(period_title('Present-day'),'Present')
    def test_same_author_year_other_publication_and_repeated_tasks_are_retained(self):
        registry=ExportRegistry();first=self.root/'one';second=self.root/'two';third=self.root/'three'
        self.section(first,'section_01',sha='first');self.section(second,'section_01',sha='second');self.section(third,'section_01',sha='first')
        layouts=[ExportLayout(p,registry=registry) for p in [first,second,third]]
        self.assertEqual([x.section('section_01')['paper'] for x in layouts],['Wang2020','Wang2020_2','Wang2020'])
        self.assertEqual(len({x.path('section_01','点表.csv') for x in layouts}),3)
    def test_verified_cukur_periods_require_exact_pdf_and_all_six_panels(self):
        for i in range(6):self.section(self.root,f'section_{i+1:02d}',paper='Cukur2011',profile='Line 1',period='stage_uncertain',figure='Fig19',sha=CUKUR_SHA,y=i*100)
        layout=ExportLayout(self.root)
        self.assertEqual(layout.section('section_02')['period'],'Late Cretaceous and Late Eocene - Early Oligocene')
        self.assertEqual(layout.section('section_06')['period'],'Present')
        self.assertFalse(any(re.search(r'[\u4e00-\u9fff]',x['period']) for x in layout.sections.values()))
        self.assertTrue(all(x['period_basis']=='verified_exact_pdf_figure_six_panels' for x in layout.sections.values()))
        job=self.root/'section_01/job.json';value=json.loads(job.read_text());value['image_provenance']['source_pdf_sha256']='other';job.write_text(json.dumps(value))
        guarded=ExportLayout(self.root)
        self.assertTrue(all(x['period_basis']!='verified_exact_pdf_figure_six_panels' for x in guarded.sections.values()))
    def test_joint_manifest_paths_resolve_and_source_content_is_preserved(self):
        source=self.section(self.root/'source','section_01');layout=ExportLayout(self.root/'source')
        joint=self.root/'joint';(joint/'section_01').mkdir(parents=True)
        table=joint/'section_01/very_long_original_table.csv';original=source/'very_long_original_table.csv';table.write_bytes(original.read_bytes())
        (joint/'profile_navigation.csv').write_text('profile_id,point_role\nX7,start\n')
        manifest=dict(tables=[dict(section_id='section_01',archive_path='section_01/very_long_original_table.csv',postprocessing_files=[])],navigation_files=[],analysis_files=[])
        target=self.root/'download.zip'
        with zipfile.ZipFile(target,'w') as archive:layout.write_joint(archive,joint,manifest)
        with zipfile.ZipFile(target) as archive:
            self.assertIsNone(archive.testzip());self.assertEqual(len(archive.namelist()),len(set(archive.namelist())))
            index=json.loads(archive.read('Wang2020/点表索引.json'))
            for entry in index['tables']:self.assertEqual(archive.read(entry['archive_path']),original.read_bytes())
            for name in archive.namelist():self.assertFalse(PurePosixPath(name).is_absolute());self.assertNotIn('..',PurePosixPath(name).parts)
            rows=list(csv.DictReader(io.StringIO(archive.read('Wang2020/导出目录.csv').decode('utf-8-sig'))))
            self.assertEqual(rows[0]['profile_id'],'X7');self.assertEqual(rows[0]['period'],'End Late Miocene')

if __name__=='__main__':unittest.main()
