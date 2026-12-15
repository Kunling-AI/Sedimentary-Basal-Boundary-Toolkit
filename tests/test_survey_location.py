"""Source survey correspondence without inventing geographic coordinates."""
import hashlib,json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from reportlab.pdfgen.canvas import Canvas
import pdfplumber

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from navigation.survey_location import caption,figure_id,search_plan,label_matches,match_map
from navigation.reference_selection import select_references,yu_candidates
from navigation.regional_estimate import regional_sketch_route,PDF_SHA
from services.survey_location import SurveyLocationService,caption_identifier
from navigation.raster_survey import straight_strokes,unrotate_box
from PIL import Image,ImageDraw
import numpy as np


def row(text,y):return dict(text=text,bbox=[30,y,570,y+10])
def label(text,x,y,source='pdf_text'):return dict(text=text,x0=x,top=y,x1=x+25,bottom=y+10,source=source)
def path(points,color=[0,0,0],**kw):return dict(points=points,color=color,fill=False,**kw)
def page(paths,words=None):return dict(page=1,width=600,height=800,survey_paths=paths,words=words or [])


class MatchingTests(unittest.TestCase):
    def test_chinese_map_caption_with_missing_text_layer_number_is_still_searched(self):
        pages=[dict(page=3,lines=[row('图 东海陆架盆地区域位置与构造单元',600)]),
            dict(page=8,lines=[row('图8 X4测线剖面恢复',600)])]
        plan=search_plan(pages,'Fig8','X4')
        self.assertEqual([(c['page'],c['figure']) for c in plan['candidate_maps']],[(3,'')])

    def test_reverse_location_reference_does_not_search_restoration_figures_as_maps(self):
        pages=[dict(page=3,lines=[row('Fig. 2. Total seismic data coverage and well locations.',600)]),
            dict(page=14,lines=[row('Fig.19. Sequential restoration of Line 1. See Figure 2 for location.',600)])]
        plan=search_plan(pages,'Fig19','Line 1')
        self.assertEqual(plan['location_references'],['Fig2'])
        self.assertEqual([(c['page'],c['figure']) for c in plan['candidate_maps']],[(3,'Fig2')])
    def test_location_cross_reference_takes_precedence_over_general_map_mentions(self):
        pages=[dict(page=1,lines=[row('Fig. 1. Structural map. Locations of profiles in Figs. 4-6.',600)]),
               dict(page=2,lines=[row('Fig. 3. Location map.',600)]),
               dict(page=9,lines=[row('Fig. 9. Balanced cross-section',600),row('(location shown in Fig. 1b).',612)])]
        result=search_plan(pages,'Fig9','Fig9',profile_page=9)
        self.assertEqual(result['location_references'],['Fig1b'])
        self.assertEqual([(c['page'],c['figure']) for c in result['candidate_maps']],[(1,'Fig1b')])
        self.assertFalse(result['extent_match_required'])

    def test_only_exact_figure_and_line_labels_match_including_bounded_ocr_prefix_repair(self):
        self.assertTrue(label_matches('Fig. 9','Fig9'))
        self.assertTrue(label_matches('F i 2 · 9','Fig9',True))
        for text in ['Fig19','Fig9a','F9','F2','Fig. 9 and Fig. 6','Fig. g']:
            self.assertFalse(label_matches(text,'Fig9',True),text)
        self.assertTrue(label_matches('86w206','86w206'))
        self.assertFalse(label_matches('F2','F2'))

    def test_chapter_figure_references_keep_full_number_and_quoted_panel(self):
        pages = [
            dict(page=2, lines=[row('图 3-2 区域位置及测线',600), row('图 3-3 测线布置',612)]),
            dict(page=3, lines=[row('图 3-6 区域位置及测线',600)]),
            dict(page=7, lines=[row('图 3-12 G680测线恢复，位置见图 ３－６b。',600)]),
        ]
        self.assertEqual(figure_id('图 ３－６b'), 'Fig3-6b')
        self.assertEqual(caption(pages,'Fig3-12',7),pages[2]['lines'][0]['text'])
        plan = search_plan(pages,'Fig3-12','G680',profile_page=7)
        self.assertEqual(plan['location_references'],['Fig3-6b'])
        self.assertEqual([(c['page'],c['figure']) for c in plan['candidate_maps']],[(3,'Fig3-6b')])
        self.assertTrue(label_matches('图 ３－６b','Fig3-6b'))
        for target in ['Fig3','Fig3-2','Fig3-9','Fig3-6a']:
            self.assertFalse(label_matches('图 3-6b',target),target)

    def test_source_identification_keeps_bends_and_rejects_faults_and_competing_paths(self):
        points=[[100,200],[220,230],[350,300]]
        item=page([path(points),path([[80,290],[360,290]],[.9,.1,.1])])
        found,reason=match_map(item,'Fig9',[label('Fig9',355,295)],dict(left='NW',right='SE'))
        self.assertIsNone(reason);self.assertEqual(found['path_pdf_points'],points)
        self.assertTrue(found['direction_confirmed']);self.assertFalse(found['geographic_coordinates_inferred'])
        item['survey_paths'].append(path([[110,210],[350,299]]))
        self.assertEqual(match_map(item,'Fig9',[label('Fig9',355,295)])[1],'path_ambiguous')
        self.assertEqual(match_map(page([path(points)]),'Fig9',[label('Fig9',355,295),label('Fig9',80,190)])[1],'label_ambiguous')

    def test_unoriented_endpoints_do_not_claim_start_end_or_geographic_fix(self):
        found,_=match_map(page([path([[350,300],[100,200]])]),'Fig9',[label('Fig9',355,295)])
        self.assertFalse(found['direction_confirmed'])
        self.assertNotIn('longitude_deg_e',found)
        self.assertEqual(match_map(page([path([[350,300],[100,200]],dashed=True)]),'Fig9',[label('Fig9',355,295)])[1],'path_missing')


class ReferenceTests(unittest.TestCase):
    def test_original_source_first_but_ineligible_images_never_supply_coordinates(self):
        result=select_references('Basement after Jiang et al. (2020).','',yu_candidates())
        self.assertEqual(result['candidates'][0]['id'],'jiang2020')
        self.assertEqual(result['searches'][0]['author'],'Jiang')
        self.assertEqual(result['selected_id'],'cui2023')
        nature=next(c for c in result['candidates'] if c['id']=='nature2020')
        self.assertIn('no_readable_graticule_in_matching_panel',nature['rejection_reasons'])
        self.assertEqual(result['registration_mode'],'regional_scale_anchor')
        upgraded=yu_candidates();upgraded[0].update(map_inspected=True,covers_region=True,same_panel_readable_graticule=True,common_features=['A','B','C','D'],independent_control_count=4)
        result=select_references('After Jiang et al. (2020).','',upgraded)
        self.assertEqual(result['selected_id'],'jiang2020');self.assertEqual(result['registration_mode'],'independent_controls')

    def test_endpoint_estimate_does_not_require_profile_extent_matching(self):
        result=regional_sketch_route(PDF_SHA,'Fig9','Fig9')
        self.assertFalse(result['evidence']['extent_match_required'])
        self.assertEqual(result['evidence']['endpoint_scope'],'regional_map_endpoints')
        self.assertFalse(any('109' in value for value in result['evidence']['limitations']))


class RasterTests(unittest.TestCase):
    def test_caption_disambiguation_requires_two_observed_numeric_groups_and_unique_id(self):
        caption='Three lines called 86w206, 96w181 and 85d202.'
        self.assertIsNotNone(caption_identifier('86评206','86w206',caption))
        self.assertIsNone(caption_identifier('86评208','86w206',caption))
        self.assertIsNone(caption_identifier('86评206','86w206',caption+' Also 86e206.'))
        self.assertIsNone(caption_identifier('86评206','86w206','No original line identifiers.'))

    def test_scanned_magenta_survey_is_a_candidate_without_pdf_vector_paths(self):
        im=Image.new('RGB',(500,400),'white');draw=ImageDraw.Draw(im)
        for x in range(20,480,18):draw.line((x,20,x,380),fill=(180,160,55),width=1)
        draw.rectangle((4,4,495,395),outline='black',width=2)
        draw.line((50,60,420,300),fill=(150,0,130),width=2)
        draw.line([(20,30),(30,90),(12,130),(45,190),(25,240)],fill=(0,0,130),width=2)
        paths=straight_strokes(np.asarray(im),minimum_length=110)
        expected=[np.array([50,60]),np.array([420,300])]
        matches=[p for p in paths if min(max(np.linalg.norm(np.asarray(p['points_px'][i])-expected[i]) for i in (0,1)),
            max(np.linalg.norm(np.asarray(p['points_px'][i])-expected[1-i]) for i in (0,1)))<4]
        self.assertEqual(len(matches),1)
        route=matches[0];candidate=page([dict(points=route['points_px'],color=[.6,0,.5],fill=False,raster_evidence=route['raster_evidence'])])
        found,reason=match_map(candidate,'X4',[label('X4',425,297)])
        self.assertIsNone(reason);self.assertEqual(found['method'],'caption_label_raster_path')
        self.assertNotIn('longitude_deg_e',found)
        self.assertEqual(match_map(candidate,'F2',[label('F2',425,297)])[1],'label_missing')

    def test_rotation_back_transform_keeps_map_geometry(self):
        original=(400,200);rotated=(374,448)
        box=unrotate_box([rotated[0]/2-10,rotated[1]/2-5,rotated[0]/2+10,rotated[1]/2+5],original,rotated,60)
        self.assertAlmostEqual((box[0]+box[2])/2,(original[0]-1)/2+np.cos(np.pi/3)*.5-np.sin(np.pi/3)*.5,places=6)
        self.assertGreater(box[3]-box[1],15)

    def test_competing_raster_paths_are_not_assigned_by_label_alone(self):
        observed=dict(method='continuous_raster_stroke',coverage=.99)
        candidates=page([dict(points=[[100,200],[350,300]],color=[.6,0,.5],fill=False,raster_evidence=observed),
            dict(points=[[102,201],[351,301]],color=[.6,0,.5],fill=False,raster_evidence=observed)])
        self.assertEqual(match_map(candidates,'X4',[label('X4',353,297)])[1],'path_ambiguous')


class ServiceTests(unittest.TestCase):
    def test_full_raster_search_does_not_repeat_expensive_endpoint_ocr(self):
        base=ROOT/'runtime/tests/survey_location';base.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=base) as temporary:
            service=SurveyLocationService(Path(temporary));p=page([path([[100,200],[350,300]])])
            p.update(lines=[row('Fig. 1. Location map.',600)],raster_maps=[[20,30,400,500]],raster_prepared=True)
            with patch.object(service,'map_page',return_value=p),patch.object(service,'raster_page',return_value=p),patch.object(service,'raster_labels',return_value=dict(labels=[],warnings=[])),patch.object(service,'ocr_labels',side_effect=AssertionError('full map already searched')):
                result,_=service.locate(Path(temporary)/'unopened.pdf','0'*64,[p],'Fig9','X4')
            self.assertEqual(result['status'],'unresolved');self.assertEqual(result['candidates'][0]['status'],'label_missing')

    def test_native_source_line_creates_auditable_overlay_cached_without_ocr(self):
        base=ROOT/'runtime/tests/survey_location';base.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=base) as temporary:
            root=Path(temporary);pdf=root/'source.pdf';c=Canvas(str(pdf),pagesize=(600,800))
            c.line(100,600,350,500);c.drawString(355,498,'Fig. 9')
            c.line(100,450,350,350);c.drawString(355,348,'Fig. 19')
            c.setStrokeColorRGB(.9,.1,.1);c.line(250,500,360,490);c.drawString(360,487,'F2')
            c.setFillColorRGB(0,0,0);c.drawString(30,100,'Fig. 1. Location map with survey lines.');c.showPage()
            c.drawString(30,100,'Fig. 9. Balanced section (location shown in Fig. 1b).');c.save()
            before=pdf.read_bytes();sha=hashlib.sha256(before).hexdigest();pages=[]
            with pdfplumber.open(pdf) as document:
                for i,p in enumerate(document.pages):
                    words=p.extract_words();lines=[]
                    for text in p.extract_text_lines():lines.append(dict(text=text['text'],bbox=[text['x0'],text['top'],text['x1'],text['bottom']]))
                    pages.append(dict(page=i+1,width=p.width,height=p.height,text=p.extract_text(),words=words,lines=lines))
            # Native words may separate Fig. and 9; the service must join local
            # word groups into labels rather than depending on one PDF token.
            service=SurveyLocationService(root)
            with patch.object(service,'ocr_labels',side_effect=AssertionError('native label should not require OCR')):
                result,overlay=service.locate(pdf,sha,pages,'Fig9','Fig9',profile_page=2,direction=dict(left='NW',right='SE'))
                self.assertEqual(result['status'],'matched',result)
                self.assertEqual(result['match']['page'],1)
                self.assertEqual(result['match']['path_pdf_points'],[[100,200],[350,300]])
                self.assertTrue(overlay.is_file());self.assertEqual(result['source_pdf_sha256'],sha)
                cached,_=service.locate(pdf,sha,pages,'Fig9','Fig9',profile_page=2,direction=dict(left='NW',right='SE'))
                self.assertEqual(cached,result)
            self.assertEqual(pdf.read_bytes(),before)


if __name__=='__main__':unittest.main()
