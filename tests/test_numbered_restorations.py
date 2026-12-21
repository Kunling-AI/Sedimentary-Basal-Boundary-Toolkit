from pathlib import Path
from types import SimpleNamespace
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from engine.figure_scale import apply_figure_scales
from paper_import.scale_bars import native_bars
from navigation import printed_grid
from navigation.automatic import line_ids
from navigation.survey_location import search_plan
from paper_import.captions import find_captions
from services.automatic_endpoints import binding
from services.pdf_document import two_stage_restoration,printed_stages


def word(text,x,y):
    return dict(text=text,x0=x-2,x1=x+2,top=y-4,bottom=y+4,upright=True)


class NumberedRestorations(unittest.TestCase):
    def test_wrapped_reference_and_number(self):
        lines=[dict(word(text,50,y),x1=250) for text,y in
               [('Fig.9 Balanced cross-section of basin (see',100),('Fig.1 for the location of line 1).',111)]]
        captions=find_captions(lines,300)
        self.assertEqual(len(captions),1)
        caption=captions[0]['caption']
        self.assertEqual(line_ids(caption),['Line 1'])
        page=dict(page=3,lines=[dict(text='Fig.1 (a) Tectonic map',bbox=[20,40,250,52])])
        self.assertEqual(search_plan([page],'Fig9','Line 1',caption)['candidate_maps'][0]['page'],3)
        self.assertEqual(line_ids('Fig.1 outline 4 (a)'),[])

    def test_only_two_confirmed_stages(self):
        frames=[[10,20,100,50],[10,75,100,100]]
        f=dict(figure_kind='restored_section',native_frames_pt=frames,
               figure_text_lines_pt=[word('Current profifile structure',30,12),word('After E deposition',30,70)])
        self.assertTrue(two_stage_restoration(f,frames))
        self.assertFalse(two_stage_restoration(dict(f,figure_kind='interpreted_time_section'),frames))
        self.assertFalse(two_stage_restoration(dict(f,figure_text_lines_pt=[]),frames))
        frames.append([10,125,100,150]);f['figure_text_lines_pt'].append(word('After K deposition',30,117))
        self.assertEqual(printed_stages(f,frames),['Present','After E deposition','After K deposition'])
        self.assertFalse(two_stage_restoration(f,frames))

    def test_bar_with_merged_digits(self):
        def segment(x,y,w,h):
            return dict(x0=x,x1=x+w,top=y,bottom=y+h,width=w,height=h,stroke=True)
        page=SimpleNamespace(lines=[segment(20,90,24,0)]+[segment(x,86,0,4) for x in (20,32,44)],
                             chars=[word(c,x,84) for c,x in zip('0510',[20,32,42,46])])
        bars=native_bars(page,[word('510',39,84),word('km',52,84)],[0,0,100,100],1,1)
        self.assertEqual(bars[0]['tick_labels_km'],[0,5,10])
        boxes=[[0,0,100,30],[0,40,100,60],[0,70,100,100],[120,0,220,30]]
        data=[(i,None,{}) for i in range(4)]
        shared=apply_figure_scales(data,boxes,bars)
        self.assertEqual(shared[0][1]['source_panel'],3)
        self.assertEqual(shared[1][0],1)
        self.assertIsNone(shared[3][1])
        data[1]=(1,dict(scale_bar_px=[1,20],scale_bar_km=50),{})
        self.assertIsNone(apply_figure_scales(data,boxes,bars)[0][1])

    def test_label_grid_and_ambiguity(self):
        chars=[dict(word(c,39+3*i,39+3*i),matrix=(.707,-.707,.707,.707,39+3*i,161-3*i))
               for i,c in enumerate('Line 7')]
        marks=[word(str(120+i)+'°'+('E' if i==2 else ''),10+50*i,125) for i in range(3)]
        marks.extend(word(str(32-i)+'°'+('N' if i==0 else ''),125,10+50*i) for i in range(3))
        page=dict(page=3,words=marks,numbered_labels=printed_grid.numbered_labels(chars),text='map',
                  survey_paths=[dict(dashed=False,points=[[90,90],[30,30]])])
        d=printed_grid.group_direction(dict(native_frames_pt=[[0,20,100,60]],axis_words_pt=[word('SE',90,14)]))
        estimate=printed_grid.match(page,'Line 7',d)['estimate']
        self.assertAlmostEqual(estimate['route_points'][0]['longitude_deg_e'],120.4)
        self.assertAlmostEqual(estimate['route_points'][1]['latitude_deg_n'],30.4)
        self.assertIsNone(printed_grid.match(page,'Line 1',d))
        self.assertIsNone(printed_grid.match(page,'Line 7',None))
        self.assertIsNone(printed_grid.match(dict(page,words=marks[1:]),'Line 7',d))
        page['survey_paths'].append(dict(dashed=False,points=[[90,91],[30,31]]))
        self.assertIsNone(printed_grid.match(page,'Line 7',d))

    def test_clipped_sediment_does_not_move_survey_start(self):
        record=dict(coordinate_quality=printed_grid.QUALITY,geometry_acceptable=True,
                    review_status='automatic_published_evidence',automatic_evidence_validated=True,
                    route_points=[dict(point_role=role,longitude_deg_e=120+i,latitude_deg_n=31-i)
                                  for i,role in enumerate(('start','end'))])
        choices=[dict(pixel_x=x,pixel_y=10,point_id=str(x),node_id=str(x)) for x in (200,400,998)]
        result=binding(choices,record,[0,0,1000,60])
        self.assertEqual([p['route_order'] for p in result['assignments']],[1])
