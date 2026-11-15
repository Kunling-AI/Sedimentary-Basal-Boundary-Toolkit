"""Source survey correspondence without inventing geographic coordinates."""
import hashlib,json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from reportlab.pdfgen.canvas import Canvas
import pdfplumber

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from navigation.survey_location import search_plan,label_matches,match_map
from navigation.reference_selection import select_references,yu_candidates
from navigation.regional_estimate import regional_sketch_route,PDF_SHA
from services.survey_location import SurveyLocationService


def row(text,y):return dict(text=text,bbox=[30,y,570,y+10])
def label(text,x,y,source='pdf_text'):return dict(text=text,x0=x,top=y,x1=x+25,bottom=y+10,source=source)
def path(points,color=[0,0,0],**kw):return dict(points=points,color=color,fill=False,**kw)
def page(paths,words=None):return dict(page=1,width=600,height=800,survey_paths=paths,words=words or [])


class MatchingTests(unittest.TestCase):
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


class ServiceTests(unittest.TestCase):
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
