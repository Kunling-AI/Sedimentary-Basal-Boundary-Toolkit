"""PDF-only selection, layout, ZIP queue and provenance-route regression checks."""
from pathlib import Path
import csv,io,json,sys,tempfile,threading,time,types,unittest,zipfile
from unittest import mock
from PIL import Image
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from paper_import.captions import classify,find_captions,infer_crop,native_frames,align_frame,open_frame_panels,native_text_lines
from paper_import.discovery import discover,needs_local_ocr,orient_objects
from paper_import.twt_figures import HSU_2021_SHA, HSU_FIG4, HSU_FIGURE_SIZE, ZHU_2019_SHA, ZHU_FIG10, hsu_panel_boxes, verified_figure, panel_calibrations
from services.interpreted_basement import prepare as prepare_interpreted_basement, prepare_orange_z
from services.results import preparation_tools
from batch_import.pairing import make_tasks
from batch_import.manager import BatchManager
from services.state import State
from server.handler import Handler
TEST_ROOT=ROOT/'runtime/tests/pdf_import';TEST_ROOT.mkdir(parents=True,exist_ok=True)

class FakeState:
    def __init__(self,root):self.data=Path(root);self.jobs={};self.calls=[]
    def run_pdf(self,pdf,directory,name,ident):
        self.calls.append(name)
        if 'bad' in name:raise ValueError('Simulated invalid PDF; later papers must continue')
        out=directory/'results';(out/'section_01').mkdir(parents=True)
        (out/'section_01/table.csv').write_text('paper_id,depth_km\nexample,1\n')
        (out/'section_01/point_table_export.json').write_text(json.dumps({'spec':{'filename':'table.csv'}}))
        (out/'batch.json').write_text(json.dumps({'section_count':1,'success_count':1,'sections':[]}))
        job={'id':ident,'out':out,'status':'done','message':'PDF-only candidate created'};self.jobs[ident]=job;return job
    def public(self,job):return {'section_count':1,'success_count':1}

class PdfImportTests(unittest.TestCase):
    def temporary(self):
        temp=tempfile.TemporaryDirectory(dir=TEST_ROOT)
        self.assertTrue(Path(temp.name).resolve().is_relative_to(TEST_ROOT.resolve()));return temp
    def test_restored_caption_semantics_and_exclusions(self):
        for caption in ['Fig. 9. Balanced cross-section revealing tectonic inversion.','图 3. 地质恢复剖面及演化过程']:
            self.assertTrue(classify(caption)['selected'])
        for caption in ['Fig. 3. Schematic cross-sectional model of a normal fault.',
                        'Fig. 1. Restored paleogeographic map showing seismic profile locations.',
                        'Fig. 2. Unrestored cross-section.','Fig. 3. Unbalanced cross-section.','Fig. 4. Not restored cross-section.']:
            self.assertFalse(classify(caption)['selected'],caption)

    def test_non_restored_profiles_are_eligible(self):
        captions=[
            ('图 5 迎翠轩工区三维地震解释（T30拉平时间剖面，测线位置见图2a）','interpreted_time_section'),
            ('Fig. 5. Interpreted MCS profifiles of MGL0906-14.','seismic_section'),
            ('Fig. 4. NW-SE seismic profile showing modern structure.','seismic_section'),
            ('图 4 西湖凹陷地质剖面。','geological_section'),
            ('Fig. 3. Geological cross-section (see location map).','geological_section'),
            ('Fig. 7. Cross-section flattened on horizon T30.','flattened_section'),
            ('Fig. 6. Seismic profile (TWT in ms).','interpreted_time_section'),
        ]
        for caption,kind in captions:
            with self.subTest(caption=caption):
                result=classify(caption)
                self.assertTrue(result['selected'])
                self.assertFalse(result['selection_evidence']['restored'])
                self.assertEqual(result['figure_kind'],kind)
        for caption in [
            'Fig. 2. Location map of the seismic profiles used in this study.',
            'Fig. 2. Location map of the geological cross-sections.',
            'Fig. 8. Sediment thickness maps. The seismic profiles used are in Fig. 2.',
            'Fig. 3. Schematic seismic profile.',
            'Fig. 3. Bathymetric profile across a sediment wave field.',
        ]:
            with self.subTest(caption=caption):
                self.assertFalse(classify(caption)['selected'])

    def test_verified_time_interpretation_keeps_its_own_ticks_and_scale(self):
        self.assertEqual(verified_figure(ZHU_2019_SHA,15,'Fig10'),ZHU_FIG10)
        for source,page,figure in [('f'*64,15,'Fig10'),(ZHU_2019_SHA,18,'Fig12'),(ZHU_2019_SHA,14,'Fig10')]:
            self.assertIsNone(verified_figure(source,page,figure))
        frames=[[200,78,1991,642],[204,773,1990,1436]]
        panels=panel_calibrations(ZHU_FIG10,(2097,1467),frames)
        self.assertEqual([p['accepted_scale']['scale_bar_km'] for p in panels],[10,20])
        self.assertEqual([t[1] for t in panels[1]['printed_time_axis']['ticks_figure_px']],[1,2,3])
        with self.assertRaises(ValueError):panel_calibrations(ZHU_FIG10,(2097,1467),frames[::-1])

    def test_hsu_uses_only_the_printed_mcs808_1_diagram(self):
        self.assertEqual(verified_figure(HSU_2021_SHA,7,'Fig4'),HSU_FIG4)
        self.assertIsNone(verified_figure(HSU_2021_SHA,9,'Fig5'))
        self.assertIsNone(verified_figure('f'*64,7,'Fig4'))
        frame=hsu_panel_boxes(HSU_FIGURE_SIZE)
        self.assertEqual(frame,[[188,147,1569,558]])
        record,=panel_calibrations(HSU_FIG4,HSU_FIGURE_SIZE,frame)
        self.assertEqual(record['horizon_name'],'Z')
        self.assertEqual(record['accepted_scale']['scale_bar_km'],10)
        self.assertEqual([t[1] for t in record['printed_time_axis']['ticks_figure_px']],[4,5,6,7,8])
        self.assertEqual(record['printed_time_axis']['unit'],'s')
        self.assertLessEqual(record['preview_box_figure_px'][3],564)

    def test_orange_z_leaves_ambiguous_stroke_gaps_and_omits_the_legend(self):
        from PIL import ImageDraw
        image=Image.new('RGB',(201,101),'white')
        draw=ImageDraw.Draw(image)
        orange=(237,128,48)
        draw.line((11,50,79,50),fill=orange,width=3)
        draw.line((97,62,189,62),fill=orange,width=3)
        draw.line((121,48,127,48),fill=orange,width=3)  # two competing bands
        draw.line((150,82,180,82),fill=orange,width=3)  # legend
        draw.line((12,32,188,32),fill=(25,116,181),width=3)
        with self.temporary() as tmp:
            job=prepare_orange_z(image,[10,10,190,91],Path(tmp),[[145,78,187,87]])
            paths=json.loads(Path(job['candidates']).read_text('utf-8'))['boundaries']
        self.assertEqual([(p['points_px'][0][0],p['points_px'][-1][0]) for p in paths],
                         [(11,79),(97,120),(128,189)])
        self.assertTrue(all(y in (50,62) for p in paths for x,y in p['points_px']))
        self.assertLess(job['validation']['maximum_trace_gap_px'],2)
        graph={'nodes':[{'node_id':'A','pixel_x':79,'pixel_y':50},
                        {'node_id':'B','pixel_x':97,'pixel_y':62}],
               'automatic_preparation':job['auto_report']}
        preparation_tools().validated.add_display_metadata(graph)
        self.assertEqual(graph['display_bridges'],[])

    def test_interpreted_contact_uses_gray_body_and_leaves_overprint_gap(self):
        from PIL import ImageDraw
        im=Image.new('RGB',(301,161),'white');draw=ImageDraw.Draw(im)
        draw.rectangle((5,70,294,155),fill=(187,187,187))
        draw.line((7,42,291,42),fill='black',width=2)
        draw.line((91,24,104,130),fill=(200,20,20),width=4)
        draw.rectangle((155,59,188,83),fill='white');draw.text((160,65),'Tg',fill='black')
        with self.temporary() as tmp:
            job=prepare_interpreted_basement(im,[5,5,295,155],Path(tmp),[[153,58,190,86]])
            paths=json.loads(Path(job['candidates']).read_text('utf-8'))['boundaries']
        points=[p for path in paths for p in path['points_px']]
        self.assertEqual(len(paths),2)
        self.assertTrue(all(abs(y-70)<2 and (x<153 or x>=190) for x,y in points))
        self.assertLess(min(x for x,y in points),12)
        self.assertGreater(max(x for x,y in points),288)
    def test_restored_depth_model_with_numbered_line_is_a_profile_candidate(self):
        captions=[
            'Fig. 19. Sequential restoration of depth model of Line 1. Vertical exaggeration ~5x.',
            'Fig. 20. Sequential restoration of depth model of Line 2. Vertical exaggeration ~8x.',
            'Fig. 21. Sequential restoration of depth model of Line 3. Vertical exaggeration ~5x.',
        ]
        for caption in captions:
            result=classify(caption)
            self.assertTrue(result['selected'],caption)
            self.assertEqual(result['figure_kind'],'restored_section')
            self.assertTrue(result['selection_evidence']['restored'])
            self.assertFalse(result['selection_evidence']['section_expression'])
            self.assertTrue(result['selection_evidence']['restored_depth_model_line'])
        for caption in [
            'Fig. 3. Section restoration procedure.',
            'Fig. 5. Restoration method for a depth model.',
            'Fig. 2. Location map of Line 1 used for restoration of the depth model.',
            'Fig. 8. Depth model of Line 2 before interpretation.',
        ]:
            self.assertFalse(classify(caption)['selected'],caption)
    def test_glued_words_and_spaced_chinese_captions(self):
        for caption in ['Fig.10. Thebalancedcrosssectionofline96w181.',
                        '图 8 西 部 坳 陷 带 X4 测 线 平 衡 剖 面 恢 复']:
            self.assertTrue(classify(caption)['selected'],caption)
        self.assertFalse(classify('Fig.2. Structuralunits,welllocationsandseismiclines. Lines were used for balanced cross-section restoration.')['selected'])
        self.assertFalse(classify('Fig.6. Vertical/Obliqueslipmodeforthebalancedcrosssectionrestoration.')['selected'])
        self.assertFalse(classify('图 6 东海陆架盆地南部不整合面剥蚀厚度 Fig.6 Erosion thickness. 本文平衡剖面恢复。')['selected'])

    def test_partial_fonts_trigger_ocr_without_claiming_scanned_page(self):
        self.assertEqual(needs_local_ocr(800,[{'text':'图 西部坳陷带 测线平衡剖面恢复'}],True),'caption_numbers_missing_from_text_layer')
        self.assertIsNone(needs_local_ocr(800,[{'text':'图 8 西部坳陷带测线平衡剖面恢复'}],True))

    def test_bilingual_captions_are_one_figure(self):
        lines=[dict(text='图 9 平 衡 剖 面 恢 复',x0=150,x1=400,top=500,bottom=508),
               dict(text='Fig.9 Balanced section recovery.',x0=110,x1=450,top=516,bottom=524)]
        caps=find_captions(lines,595)
        self.assertEqual(len(caps),1);self.assertTrue(caps[0]['selected'])

    def test_chapter_figure_identifiers_and_references_are_preserved(self):
        for prefix,expected in [('图3-12','Fig3-12'),('Fig.3-12','Fig3-12'),
                                ('Figure3.12','Fig3.12'),('Fig. 3–12b','Fig3-12b')]:
            with self.subTest(prefix=prefix):
                text=prefix+' 地质恢复剖面，位置见图3-2和Figure3.4a。'
                lines=[dict(text=text,x0=30,x1=550,top=500,bottom=508)]
                candidate,=find_captions(lines,595)
                self.assertEqual(candidate['figure_id'],expected)
                self.assertTrue(candidate['selected'])
                self.assertEqual(candidate['referenced_figures'],['Fig3-2','Fig3.4a'])
        separate=find_captions([
            dict(text='Fig. 3-12. Geological section.',x0=30,x1=550,top=400,bottom=408),
            dict(text='Fig. 3-13. Geological section.',x0=30,x1=550,top=500,bottom=508)],595)
        self.assertEqual([candidate['figure_id'] for candidate in separate],['Fig3-12','Fig3-13'])

    def test_mixed_schematic_or_model_panels_keep_observed_section_candidates(self):
        for caption in [
            'Fig. 3. (a) Seismic profile across the basin. (b) Schematic tectonic model.',
            'Fig. 3. (a) Schematic model. (b) Geological cross-section through well A.',
            '图3-12 (a) 数值模拟结果；(b) 地质恢复剖面。',
            'Fig. 4. (a) Location map. (b) Seismic profile across the basin.',
        ]:
            with self.subTest(caption=caption):
                result=classify(caption)
                self.assertTrue(result['selected'])
                self.assertTrue(result['selection_evidence']['mixed_section'])
                self.assertIn('逐面板',result['selection_reason'])
        for caption in [
            'Fig. 3. Schematic geological cross-section.',
            'Fig. 3. Numerical model of geological cross-sections.',
            'Fig. 3. Simulated seismic profiles.',
            'Fig. 8. Sediment thickness maps. The seismic profiles used are in Fig. 2.',
            'Fig. 2. Structural units and well locations. Lines were used for balanced cross-section restoration.',
        ]:
            with self.subTest(caption=caption):
                self.assertFalse(classify(caption)['selected'])

    def test_short_centered_caption_keeps_full_width_native_image(self):
        line=dict(text='图 8 平衡剖面恢复',x0=220,x1=375,top=760,bottom=768)
        cap=find_captions([line],595)[0]
        obj=dict(object_type='image',x0=70,x1=525,top=375,bottom=754)
        box,_=infer_crop(cap,[obj],[],[cap],595,842)
        self.assertLess(box[0],70);self.assertGreater(box[2],525);self.assertLessEqual(box[1],375)

    def test_rotated_figure_geometry_is_recordable(self):
        obj=dict(x0=10,x1=90,top=20,bottom=180,pts=[(10,20),(90,180)])
        rotated=orient_objects([obj],100,200,90)[0]
        self.assertEqual([rotated[k] for k in ('x0','top','x1','bottom')],[20,10,180,90])
        self.assertEqual(orient_objects([rotated],200,100,270)[0]['pts'],obj['pts'])

    def test_open_bottom_axes_split_pastel_and_thin_stages_without_legend(self):
        from PIL import ImageDraw
        image=Image.new('RGB',(640,570),'white');draw=ImageDraw.Draw(image)
        for i,top in enumerate([35,165,295,425]):
            draw.line((60,top,600,top),fill='#888888',width=1)
            draw.line((60,top,60,top+95),fill='#888888',width=1)
            draw.line((600,top,600,top+95),fill='#888888',width=1)
            draw.rectangle((61,top+1,599,top+22),fill='#e5efe7')
            draw.polygon([(61,top+23),(599,top+23),(400,top+30),(250,top+70)],fill='#387cad')
        draw.rectangle((100,545,120,565),fill='blue');draw.rectangle((300,545,320,565),fill='red')
        boxes,method=open_frame_panels(image)
        self.assertEqual(len(boxes),4);self.assertIn('requires_review',method)
        self.assertTrue(all(abs(box[0]-60)<3 and abs(box[2]-600)<3 for box in boxes))
        self.assertTrue(all(box[3]<540 for box in boxes))

    def test_stacked_frames_split_when_horizontal_axes_have_label_gaps(self):
        from PIL import ImageDraw
        sys.path.insert(0,str(ROOT/'src/engine'));import auto_paper
        image=Image.new('RGB',(640,310),'white');draw=ImageDraw.Draw(image)
        for top,bottom in [(20,135),(170,285)]:
            draw.line((50,top,590,top),fill='black',width=2);draw.line((50,bottom,590,bottom),fill='black',width=2)
            draw.line((50,top,50,bottom),fill='black',width=2);draw.line((590,top,590,bottom),fill='black',width=2)
            draw.rectangle((280,top-2,315,top+3),fill='white');draw.text((283,top-8),'MB1',fill='black')
        boxes,method=auto_paper.detect_panels(image)
        self.assertEqual(len(boxes),2);self.assertNotIn('fallback',method)
        self.assertTrue(all(abs(b[0]-50)<4 and abs(b[2]-590)<4 for b in boxes))

    def test_six_stacked_depth_models_recover_missing_last_bottom(self):
        from PIL import ImageDraw
        sys.path.insert(0,str(ROOT/'src/engine'));import auto_paper
        image=Image.new('RGB',(720,1190),'white');draw=ImageDraw.Draw(image)
        for index in range(6):
            top=20+195*index;bottom=top+145
            draw.line((60,top,650,top),fill='black',width=2);draw.line((60,top,60,bottom),fill='black',width=2);draw.line((650,top,650,bottom),fill='black',width=2)
            if index<5:draw.line((60,bottom,650,bottom),fill='black',width=2)
        boxes,method=auto_paper.detect_panels(image)
        self.assertEqual(len(boxes),6);self.assertTrue(all(abs(round(actual)-expected)<=1 for actual,expected in zip([b[1] for b in boxes],[20,215,410,605,800,995])));self.assertIn('interrupted_axes',method)
        self.assertTrue(all(abs((b[3]-b[1])-145)<=3 for b in boxes))

    def test_depth_tick_fit_uses_printed_values_even_if_zero_is_outside_the_crop(self):
        sys.path.insert(0,str(ROOT/'src/engine'));import auto_paper
        self.assertIsNone(auto_paper.fit_depth_ticks([[560,2],[582,2],[733,4]],417,357))
        self.assertIsNone(auto_paper.fit_depth_ticks([[225.5,2],[235,2],[305,3]],70,275))
        self.assertEqual(auto_paper.fit_depth_ticks([[20,3],[120,4],[220,5]],20,200),[[20,3],[120,4],[220,5]])

    def test_reviewed_depth_units_are_fingerprint_and_figure_scoped(self):
        sys.path.insert(0,str(ROOT/'src/engine'));import auto_paper
        chinese='129c7b95e70fa6d8b711630bea13f768df4a8d7cb3a422c428307df2f62e0ef4'
        metres='82e7d789e3bce63ace82ef9bf76e71f3ce58fc47b0490632b0e1828775d86cee'
        self.assertEqual(auto_paper.known_depth_axis_unit(chinese,'Fig8'),'km')
        self.assertEqual(auto_paper.known_depth_axis_unit(chinese,'Fig9a'),'km')
        self.assertEqual(auto_paper.known_depth_axis_unit(metres,'Fig11'),'m')
        self.assertEqual(auto_paper.known_depth_axis_spec(chinese,'Fig8')['tick_step_km'],1.)
        self.assertEqual(auto_paper.known_depth_axis_spec(chinese,'Fig8')['scale_bar_km'],10.)
        self.assertEqual(auto_paper.known_depth_axis_spec(metres,'Fig11')['scale_bar_px'],[288,360])
        self.assertIsNone(auto_paper.known_depth_axis_unit(chinese,'Fig7'))
        self.assertIsNone(auto_paper.known_depth_axis_unit('0'*64,'Fig8'))

    def test_verified_horizontal_scales_are_exact_pdf_figure_scoped(self):
        sys.path.insert(0,str(ROOT/'src/engine'));import auto_paper
        cukur='c760621338f15a97fd126063eb697c6be2c5c41028f8ecd921b43db0740d61fc'
        self.assertEqual(auto_paper.known_depth_axis_spec(cukur,'Fig19')['scale_bar_km'],15.)
        self.assertEqual(auto_paper.known_depth_axis_spec(cukur,'Fig21')['tick_step_km'],1.)
        self.assertEqual(auto_paper.known_depth_axis_spec(cukur,'Fig20')['figure_size'],[2059,2649])
        self.assertIsNone(auto_paper.known_depth_axis_spec('0'*64,'Fig19'))

    def test_cukur_d0206_plot_ticks_survive_missing_ocr(self):
        from services.results import figure_tools
        from engine.cukur_source import D0206_SHA, D0206_FIGURES, checked_panels
        from batch_import.export_layout import CUKUR_PERIODS
        from paper_import.selected_restorations import calibration
        for figure, km in zip(D0206_FIGURES.values(), (15,20,10)):
            axis=figure_tools().known_depth_axis_spec(D0206_SHA,figure)
            panels=checked_panels(figure,axis['figure_size'],axis,CUKUR_PERIODS[figure])
            self.assertEqual(len(panels),6)
            for panel in panels:
                depth,scale,_=calibration(panel)
                self.assertEqual(depth[0],[panel['box'][1],0])
                self.assertGreater(depth[1][1],0)
                self.assertEqual(scale['scale_bar_km'],km)
            with self.assertRaises(ValueError):
                checked_panels(figure,(200,100),axis,CUKUR_PERIODS[figure])

    def test_printed_metre_depth_ticks_are_normalized_to_km(self):
        sys.path.insert(0,str(ROOT/'src/engine'));import auto_paper
        self.assertEqual(auto_paper.depth_ticks_in_km([[10,0],[110,2500],[210,5000]],'m'),
                         [[10.,0.],[110.,2.5],[210.,5.]])
        self.assertEqual(auto_paper.depth_ticks_in_km([[10,0],[110,2]],'km'),[[10.,0.],[110.,2.]])

    def test_depth_ticks_drawn_to_axis_right_are_read_and_converted(self):
        from PIL import ImageDraw
        sys.path.insert(0,str(ROOT/'src/engine'));import auto_paper
        image=Image.new('RGB',(400,240),'white');draw=ImageDraw.Draw(image)
        draw.line((80,20,80,220),fill='black',width=2)
        for y in (20,100,180):draw.line((80,y,92,y),fill='black',width=2)
        values=['0','0','1000','2000']
        def fake_ocr(canvas,out,name):
            return {'words':[{'text':value,'x':200,'y':row*100+25,'width':60,'height':25}
                             for row,value in enumerate(values)]}
        with self.temporary() as tmp, mock.patch.object(auto_paper,'ocr',side_effect=fake_ocr):
            depth,_,report=auto_paper.infer_calibration(image,[80,20,360,220],Path(tmp),1,{},'m')
        self.assertEqual([item[1] for item in depth],[0.,1.,2.])
        for actual,expected in zip([item[0] for item in depth],[20.,100.,180.]):
            self.assertLessEqual(abs(actual-expected),.5)
        self.assertEqual(report['depth_axis_source_unit'],'m')
        self.assertEqual(report['depth_axis_unit_source'],'verified_pdf_figure_hint')

    def test_regular_geometric_ticks_use_reviewed_step_without_fabricating_rows(self):
        sys.path.insert(0,str(ROOT/'src/engine'));import auto_paper
        ticks=auto_paper.geometric_depth_ticks([20.5,45,70,95,120,111],20,125,2.)
        self.assertEqual([value for _,value in ticks],[0.,2.,4.,6.,8.])
        self.assertIsNone(auto_paper.geometric_depth_ticks([20,80],20,125,2.))
        sparse=auto_paper.geometric_depth_ticks([20,60,180],20,190,2.,allow_sparse=True)
        self.assertEqual([value for _,value in sparse],[0.,2.,8.])

    def test_shared_figure_depth_scale_cannot_supply_a_missing_local_origin(self):
        sys.path.insert(0,str(ROOT/'src/engine'));import auto_paper
        boxes=[[10,10,500,310],[10,350,500,650],[10,700,500,1000]]
        yes={'depth_unit_km_confirmed':True};missing=(None,None,dict(yes))
        strong=([[10,0],[110,1],[210,2]],None,dict(yes))
        shared=auto_paper.shared_figure_depth_axis([strong,missing,missing],boxes)
        self.assertAlmostEqual(shared['depth_km_per_px'],.01);self.assertEqual(shared['source_panels'],[1])
        applied,shared=auto_paper.apply_shared_figure_depth_axis([strong,missing,missing],boxes)
        self.assertIsNone(applied[1][0]);self.assertIsNone(applied[1][2]['accepted_depth_ticks'])
        self.assertEqual(applied[1][2]['depth_origin_status'],'local_numeric_ticks_missing')
        self.assertEqual(applied[0][2]['depth_calibration_method'],'ocr_depth_ticks')
        weak=([[10,0],[210,2]],None,dict(yes))
        self.assertIsNone(auto_paper.shared_figure_depth_axis([weak,missing,missing],boxes))
        inconsistent=([[350,0],[450,2],[550,4]],None,dict(yes))
        self.assertIsNone(auto_paper.shared_figure_depth_axis([strong,inconsistent,missing],boxes))

    def test_caption_without_graphic_is_not_a_crop(self):
        lines=[{'text':'Fig. 8. Balanced cross-section.','x0':30,'x1':500,'top':500,'bottom':508}]
        caps=find_captions(lines,595);self.assertEqual(caps[0]['figure_id'],'Fig8')
        box,reason=infer_crop(caps[0],[],[],caps,595,794)
        self.assertIsNone(box);self.assertEqual(reason,'no_separate_graphical_region')
    def test_source_frame_recovers_nonflat_top_panel(self):
        shape={'x0':90,'x1':280,'top':310,'bottom':415,'width':190,'height':105,'stroke':True,'fill':False,
               'pts':[(90,415),(90,310),(280,310.2),(280,415)]}
        frames=native_frames([shape],[65,45,540,420],595,794)
        self.assertEqual(len(frames),1)
        invalid=dict(shape,pts=[(90,415),(120,310),(280,320),(270,390)])
        self.assertFalse(native_frames([invalid],[65,45,540,420],595,794))
    def test_frame_alignment_does_not_seed_detached_outer_antialiasing(self):
        from PIL import ImageDraw
        image=Image.new('RGB',(220,130),'white');draw=ImageDraw.Draw(image)
        draw.rectangle((10,10,210,120),outline='black',width=3)
        frame=align_frame(image,[10,10,210,121])
        self.assertLessEqual(frame[3],120)
        self.assertGreaterEqual(frame[3],118)
        self.assertLessEqual(max(abs(a-b) for a,b in zip(frame,[10,10,210,121])),4)

    def test_real_paper_selects_only_restoration_and_all_six_fig9_frames(self):
        with self.temporary() as tmp:
            events=[]
            report=discover(ROOT/'examples/inputs/paper.pdf',Path(tmp),progress=events.append)
            self.assertEqual(events[0]['current'],0)
            self.assertEqual(events[-1]['current'],report['page_count'])
            self.assertTrue(all(event['stage']=='discovery' and event['total']==report['page_count'] for event in events))
            self.assertEqual([(c['figure_id'],c['page'],c['figure_kind']) for c in report['selected_figures']],
                             [('Fig9',9,'restored_section')])
            interpretations=[item for item in report['candidates'] if item['figure_id'] in ('Fig4','Fig5','Fig6')]
            self.assertEqual(len(interpretations),3)
            self.assertTrue(all(not item['selected'] and 'image' not in item for item in interpretations))
            figure,=report['selected_figures']
            self.assertEqual(len(figure['native_frames_pt']),6)
            self.assertLess(figure['crop_bbox_pt'][0],75,'Depth-axis labels must not be clipped')
            self.assertTrue((Path(tmp)/figure['image']).is_file())
            self.assertTrue(report['profile_information_candidates'])
            self.assertEqual(len(report['candidates']),11)
            self.assertEqual(report['searched_page_range'],[1,report['page_count']])
            self.assertEqual(report['unsearched_page_ranges'],[])
            self.assertIn('figure_text_lines_pt',figure)
            box=figure['crop_bbox_pt']
            self.assertTrue(all(line['x1']>box[0] and line['x0']<box[2]
                                and line['bottom']>box[1] and line['top']<box[3]
                                for line in figure['figure_text_lines_pt']))

    def test_figure_text_lines_keep_only_geometry_inside_the_crop(self):
        from reportlab.pdfgen import canvas
        with self.temporary() as tmp:
            root=Path(tmp);pdf=root/'text.pdf';document=canvas.Canvas(str(pdf))
            document.setFillColorRGB(.8,.8,.6);document.rect(70,400,220,200,fill=1)
            document.setFillColorRGB(0,0,0)
            document.drawString(85,500,'Target Tg')
            document.drawString(40,700,'Unrelated paragraph above the figure.')
            document.drawString(40,375,'Fig. 3. Balanced geological cross-section across the basin.')
            document.showPage();document.save()
            report=discover(pdf,root/'results')
            figure,=report['selected_figures']
            self.assertEqual([line['text'] for line in figure['figure_text_lines_pt']],['Target Tg'])
            first,second=figure['annotation_words_pt']
            self.assertLess(first[2],second[0])

    def test_long_documents_report_bounded_and_resumable_search_ranges(self):
        from reportlab.pdfgen import canvas
        with self.temporary() as tmp:
            root=Path(tmp);pdf=root/'long.pdf';document=canvas.Canvas(str(pdf))
            for number in range(253):
                document.drawString(40,700,f'Page {number+1}: regular body text without any figure or section captions.')
                document.showPage()
            document.save()
            first=discover(pdf,root/'first')
            self.assertEqual(first['page_count'],253)
            self.assertEqual(first['searched_page_count'],250)
            self.assertEqual(first['searched_page_range'],[1,250])
            self.assertEqual(first['unsearched_page_ranges'],[[251,253]])
            self.assertTrue(first['search_incomplete'])
            self.assertIn('page_budget_exhausted',first['search_incomplete_reasons'])
            self.assertEqual(first['ocr_attempt_count'],0)
            continued=discover(pdf,root/'continued',page_start=251)
            self.assertEqual([page['page'] for page in continued['pages']],[251,252,253])
            self.assertEqual(continued['unsearched_page_ranges'],[[1,250]])
            bounded=discover(pdf,root/'bounded',page_start=2,page_end=4,max_pages=2)
            self.assertEqual(bounded['requested_page_range'],[2,4])
            self.assertEqual(bounded['searched_page_range'],[2,3])
            self.assertEqual(bounded['unsearched_page_ranges'],[[1,1],[4,253]])
            with self.assertRaises(ValueError):discover(pdf,root/'invalid',page_start=254)
            with self.assertRaises(ValueError):discover(pdf,root/'invalid',page_start=3,page_end=2)
            with self.assertRaises(ValueError):discover(pdf,root/'invalid',max_pages=0)

    def test_figure_budget_is_reported_as_incomplete_search(self):
        from reportlab.pdfgen import canvas
        with self.temporary() as tmp:
            root=Path(tmp);pdf=root/'restore.pdf';document=canvas.Canvas(str(pdf))
            for index, caption in enumerate((
                'Restored cross-sections and schematic simulation results.',
                'Seismic profiles: (a) interpreted seismic profile; (b) restored cross-section.',
                'Balanced geological cross-section across the basin.',
                'Back-stripped cross-section across the basin.',
            ),1):
                document.setFillColorRGB(.8,.8,.6);document.rect(70,400,220,200,fill=1)
                document.setFillColorRGB(0,0,0)
                document.drawString(40,375,f'Fig. {index}. {caption}')
                document.showPage()
            document.save()
            report=discover(pdf,root/'results',max_figures=1)
            self.assertEqual(report['selected_count'],1)
            self.assertEqual([item['figure_id'] for item in report['selected_figures']],['Fig3'])
            rejected=[item for item in report['candidates'] if item['figure_id'] in ('Fig1','Fig2')]
            self.assertEqual(len(rejected),2)
            self.assertTrue(all(not item['selected'] and 'image' not in item for item in rejected))
            self.assertTrue(report['search_incomplete'])
            self.assertIn('figure_budget_exhausted',report['search_incomplete_reasons'])
            self.assertTrue(any(candidate.get('blocked_reason')=='figure_budget_exhausted'
                                for candidate in report['candidates']))

    def test_verified_modern_time_figure_cannot_bypass_restoration_gate(self):
        from reportlab.pdfgen import canvas
        with self.temporary() as tmp:
            root=Path(tmp);pdf=root/'modern.pdf';document=canvas.Canvas(str(pdf))
            document.setFillColorRGB(.8,.8,.6);document.rect(70,400,220,200,fill=1)
            document.setFillColorRGB(0,0,0)
            document.drawString(40,375,'Fig. 4. NW-SE seismic profile showing modern structure.')
            document.showPage();document.save()
            with mock.patch('paper_import.discovery.verified_figure',return_value='verified_modern_panel'):
                report=discover(pdf,root/'results')
            self.assertEqual(report['selected_figures'],[])
            self.assertEqual(report['public_files'],[])
            self.assertEqual(report['candidates'][0]['figure_kind'],'interpreted_time_section')

    def test_pdf_only_tasks_never_require_or_guess_image_pairing(self):
        assets=[{'id':'f_a','kind':'pdf','state':'ready','relative_path':'A/paper.pdf'},
                {'id':'f_b','kind':'pdf','state':'ready','relative_path':'B/paper.pdf'},
                {'id':'f_c','kind':'image','state':'ready','relative_path':'unrelated.png'}]
        tasks=make_tasks(assets,'auto-pdf');self.assertEqual(len(tasks),2)
        self.assertTrue(all(t['image_id'] is None and t['selected'] for t in tasks))
        self.assertEqual([t['pdf_id'] for t in tasks],['f_a','f_b'])
    def test_pdf_only_zip_queue_continues_and_packages_pdf_names(self):
        with self.temporary() as tmp:
            state=FakeState(tmp);manager=BatchManager(state);buf=io.BytesIO()
            with zipfile.ZipFile(buf,'w') as archive:
                archive.writestr('bad_paper.pdf',b'%PDF-1.4\nnot-used-by-fake-executor')
                archive.writestr('good_paper.pdf',b'%PDF-1.4\nnot-used-by-fake-executor')
            data=buf.getvalue();b=manager.create({'mode':'auto-pdf','files':[{'name':'papers.zip','size':len(data)}]});asset=b['files'][0]
            try:
                manager.chunk(b['id'],asset['id'],0,data);manager.commit(b['id'],asset['id'])
                b=manager.plan(b['id'],{'mode':'auto-pdf'});self.assertEqual(len(b['tasks']),2)
                manager.start(b['id']);deadline=time.monotonic()+5
                while time.monotonic()<deadline:
                    b=manager.public(b['id'])
                    if not b['has_active']:break
                    time.sleep(.02)
                self.assertEqual(b['counts']['failed'],1);self.assertEqual(b['counts']['done'],1)
                self.assertEqual(len(state.calls),2)
                packed=manager.package(b['id'],'points');file=manager.download(b['id'],packed['url'].rsplit('/',1)[-1])
                with zipfile.ZipFile(file) as archive:
                    self.assertTrue(any(name.endswith('/点表.csv') for name in archive.namelist()))
                    self.assertFalse(any(name.endswith('.pdf') for name in archive.namelist()))
                    summary=archive.read('批次处理汇总.csv').decode('utf-8-sig')
                    self.assertIn('good_paper.pdf',summary)
                again=BatchManager(FakeState(tmp),worker=False)
                self.assertEqual(again.public(b['id'])['mode'],'auto-pdf')
            finally:manager.close()
    def test_source_png_routes_require_registered_manifest(self):
        with self.temporary() as tmp:
            state=State(tmp);out=Path(tmp)/'results';out.mkdir()
            try:
                (out/'pdf_discovery.json').write_text(json.dumps({'public_files':['pdf_page_009.png']}))
                for name in ['pdf_page_009.png','pdf_page_010.png']:(out/name).write_bytes(b'png-test')
                state.jobs['pdf-job']={'id':'pdf-job','status':'done','out':out}
                def get(name):
                    handler=object.__new__(Handler);handler.server=types.SimpleNamespace(state=state);handler.path='/results/pdf-job/'+name;handler.headers={'Host':'127.0.0.1'};seen={}
                    handler.file=lambda p,download=False:seen.update(file=str(p))
                    handler.reply=lambda v,status=200:seen.update(status=status)
                    handler.do_GET();return seen
                self.assertIn('file',get('pdf_page_009.png'))
                self.assertEqual(get('pdf_page_010.png')['status'],404)
                self.assertEqual(get('original.pdf')['status'],404)
                with self.assertRaises(ValueError):state.run_pdf(ROOT/'examples/inputs/paper.pdf',Path(tmp)/'outside','x','bad')
            finally:state.close()

if __name__=='__main__':unittest.main(verbosity=2)
