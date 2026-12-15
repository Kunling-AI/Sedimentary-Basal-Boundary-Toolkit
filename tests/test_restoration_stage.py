"""Restoration labels, evidence guards and old-result metadata corrections."""
import copy,json,sys,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'src'),str(ROOT/'src/engine')]
import point_table
from batch_import.export_layout import CUKUR_SHA,verified_stages,ExportLayout
from services.restoration_stage import resolve_all,apply_rows


class StageTests(unittest.TestCase):
    def test_direct_period_labels_panel_letters_and_legacy_formation_events(self):
        for raw,expected in [('EARLY MIOCENE','early_miocene'),('B EARLY MIOCENE','early_miocene'),('D) Early Miocene and Late Miocene','early_miocene_and_late_miocene'),('Late Eocene – Early Oligocene','late_eocene_-_early_oligocene'),('现今','present'),('F PRESENT','present'),('Late Cretaceous','late_cretaceous'),('晚始新世-早渐新世','Late Eocene - Early Oligocene'),('中 始 新 世 晚 期','Late part of the Middle Eocene'),('上 新 世 一 第 四 纪','Pliocene - Quaternary'),('梅山组沉积后','After deposition of the Meishan Formation'),('120 Ma','120_Ma'),('End Liulang Fm.','end_Liulang_Fm'),('Before Early Miocene','before_early_Miocene')]:
            self.assertEqual(point_table.stage(raw),expected,raw)
        for raw in ('D ARLY MIOCENE','EARLY MIOCENI','LATE EOCENE AND EAF','MB1','MB1 L. Cre.','12 km','300 ms','PRESEN','Rifting','10','stage_unknown'):
            self.assertEqual(point_table.stage(raw),'stage_uncertain',raw)

    def test_placeholder_does_not_block_a_readable_label_in_new_tables(self):
        graph=json.loads((ROOT/'results/native_reference/graph.json').read_text('utf-8'));meta=json.loads((ROOT/'results/native_reference/run_metadata.json').read_text('utf-8'))
        graph['restoration_stage']='C EARLY MIOCENE'
        spec=point_table.build_spec(dict(export_metadata=dict(source_stage='stage_uncertain')),graph,meta)
        self.assertEqual(spec['identity']['source_stage'],'early_miocene')
        context=point_table.section_context(dict(source_stage='stage_uncertain'),1,dict(stage_label_ocr='EARLY MIOCENE'))
        self.assertEqual(context['source_stage'],'early_miocene')

    def test_exact_six_panel_mapping_preserves_order_and_rejects_bad_layouts(self):
        boxes=[[0,i*100,100,i*100+80] for i in range(6)];order=[4,0,5,3,1,2];shuffled=[boxes[i] for i in order]
        mapping=verified_stages(CUKUR_SHA,'Fig19',shuffled)
        self.assertEqual(mapping[order.index(5)]['value'],'Present');self.assertEqual(mapping[order.index(2)]['value'],'Early Miocene')
        self.assertEqual(mapping[order.index(1)]['value'],'Late Cretaceous and Late Eocene - Early Oligocene')
        self.assertEqual(verified_stages('other','Fig19',boxes),{});self.assertEqual(verified_stages(CUKUR_SHA,'Fig99',boxes),{})
        for changed in (boxes[:5],boxes[:-1]+[boxes[0]],boxes[:3]+[[200,i*100,300,i*100+80] for i in range(3,6)],boxes[:-1]+[[0,450,100,550]],boxes[:-1]+[[0,500,float('nan'),580]]):
            self.assertEqual(verified_stages(CUKUR_SHA,'Fig19',changed),{})

    def test_existing_results_include_failed_panels_and_keep_manual_or_unknown_evidence(self):
        base=ROOT/'runtime/tests/stage';base.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=base) as tmp:
            out=Path(tmp);files=[]
            for i in range(6):
                p=out/f'section_{i+1:02d}';p.mkdir();config=dict(export_metadata=dict(figure_id='Fig19',paper_id='Cukur2011',source_stage='stage_uncertain',horizon_name='MB1'),restoration_stage='UNREADABLE',image_provenance=dict(source_pdf_sha256=CUKUR_SHA,source_figure_id='Fig19',panel_crop_in_figure_px=[0,i*100,100,i*100+80]))
                (p/'job.json').write_text(json.dumps(config));files.append((p/'job.json',(p/'job.json').read_bytes()))
                # First section failed extraction but still supplies a real panel position.
                if i:(p/'point_table_export.json').write_text(json.dumps(dict(spec=dict(identity=config['export_metadata']))))
            before=resolve_all(out,CUKUR_SHA)
            self.assertEqual(before['section_03']['value'],'Early Miocene');self.assertEqual(before['section_06']['value'],'Present');self.assertTrue(all(d['resolved'] for d in before.values()))
            self.assertTrue(all(p.read_bytes()==raw for p,raw in files))
            self.assertTrue(all(not d['resolved'] for d in resolve_all(out,'other').values()))
            p=out/'section_03/job.json';config=json.loads(p.read_text());config['export_metadata'].update(source_stage='late_miocene',source_stage_evidence=dict(method='user_reviewed',confirmed=True));p.write_text(json.dumps(config))
            result=resolve_all(out,CUKUR_SHA);self.assertEqual(result['section_03']['value'],'late_miocene');self.assertEqual(result['section_03']['method'],'user_reviewed')
            self.assertEqual(ExportLayout(out).section('section_03')['period'],'Late Miocene')

    def test_rows_change_only_time_metadata_and_keep_uncertainty_when_evidence_is_missing(self):
        rows=[dict(source_stage='stage_uncertain',point_id='p0001',depth_km='2.3',longitude_deg_e='122.5',latitude_deg_n='30.1',notes='my note. 阶段尚未核实；原始标签：ARLY MIOCENE。 node_id=N1')];original=copy.deepcopy(rows)
        decision=dict(resolved=True,value='Early Miocene',method='verified_exact_pdf_figure_six_panels')
        apply_rows(rows,decision);self.assertEqual(rows[0]['source_stage'],'Early Miocene');self.assertNotIn('阶段尚未核实',rows[0]['notes']);self.assertIn('my note',rows[0]['notes'])
        for k in ('point_id','depth_km','longitude_deg_e','latitude_deg_n'):self.assertEqual(rows[0][k],original[0][k])
        apply_rows(original,dict(resolved=False));self.assertEqual(original[0]['source_stage'],'stage_uncertain');self.assertIn('source_stage_status=unresolved',original[0]['notes'])

if __name__=='__main__':unittest.main(verbosity=2)
