import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
from engine.annotation_geometry import crosses_exclusion
from services.annotation_ink import detect, panel_text_boxes


def draw_arrow(draw, start, end, color, solid):
    a,b = np.array(start),np.array(end)
    axis = (b-a)/np.linalg.norm(b-a)
    normal = np.array([-axis[1],axis[0]])
    wings = [b-12*axis+sign*6*normal for sign in (-1,1)]
    tip = [tuple(np.rint(p).astype(int)) for p in [wings[0],b,wings[1]]]
    draw.line([start,end],fill=color,width=2)
    if solid:
        draw.polygon(tip,fill=color)
    else:
        draw.line(tip,fill=color,width=2)


class AnnotationTests(unittest.TestCase):
    def test_directions_and_geological_negatives(self):
        image = Image.new('RGB',(260,160),'white')
        draw = ImageDraw.Draw(image)
        arrows = [((18,18),(68,18),'black',True),((76,78),(76,29),'red',False),
                  ((150,22),(115,54),'blue',True),((206,29),(235,60),'black',False)]
        for a,b,color,solid in arrows:
            draw_arrow(draw,a,b,color,solid)
        draw.line((14,78,22,143),fill='red',width=3)
        draw.polygon([(40,93),(104,93),(104,111)],fill=(60,100,200))
        for x in range(130,220,12):
            draw.line((x-3,110,x+3,110),fill='black')
            draw.line((x,107,x,113),fill='black')
        mask,report = detect(np.asarray(image),[0,0,259,159])
        self.assertEqual(report['arrow_count'],4,report)
        self.assertFalse(mask[82:,:].any())
        for a,b,_,_ in arrows:
            self.assertTrue(mask[a[1],a[0]] and mask[b[1],b[0]])

    def test_raster_text_and_two_distinct_pdf_words(self):
        image = Image.new('RGB',(220,120),'white')
        draw = ImageDraw.Draw(image)
        from PIL import ImageFont
        draw.text((12,12),'FAULT',font=ImageFont.load_default(size=20),fill='black',spacing=3)
        boxes = panel_text_boxes({'render_scale':[2,3],
            'annotation_words_pt':[[15,30,21,35],[37,30,45,35],[130,30,150,35]]},
            [10,30],[5,5,210,115])
        self.assertEqual(boxes,[[20,60,32,75],[64,60,80,75]])
        mask, report = detect(np.asarray(image),[0,0,219,119],boxes)
        self.assertGreater(report['raster_text_run_count'],0)
        self.assertTrue(mask[12:40,12:80].any())
        self.assertTrue(mask[66,26] and mask[66,70])
        self.assertFalse(mask[66,46])

    def test_light_arrow_on_dark_fill_and_grazing_line(self):
        image=Image.new('RGB',(110,70),(52,70,90))
        draw_arrow(ImageDraw.Draw(image),(20,40),(80,22),'white',False)
        mask,report=detect(np.asarray(image),[0,0,109,69])
        self.assertEqual(report['arrow_count'],1)
        self.assertTrue(mask[40,20] and mask[22,80])
        mask[:]=False
        mask[12,12]=True
        self.assertTrue(crosses_exclusion(mask,(11.49,12.49),(12.49,13.39)))

    def test_automatic_pdf_vector_candidates_reject_overprinted_hits(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp)
            image=Image.new('RGB',(90,70),'white')
            draw=ImageDraw.Draw(image)
            draw.rectangle((0,0,89,29),fill=(110,168,210))
            draw_arrow(draw,(28,10),(28,53),'red',True)
            image.save(base/'input.png')
            region=Image.new('L',image.size)
            ImageDraw.Draw(region).rectangle((0,0,89,29),fill=255)
            region.save(base/'region.png')
            (base/'paths.json').write_text(json.dumps({'boundaries':[{'id':'basal','points_px':[[3,29.5],[86,29.5]]}]}))
            config=dict(mode='vector-candidates',image='input.png',out='out',roi_px=[0,0,89,69],step_px=1,
                candidates='paths.json',sediment_mask='region.png',coordinate_units='pixel',
                image_provenance={'source_kind':'automatic_pdf_figure_and_panel'},auto_report={'method':'printed'},
                annotation_boxes_px=[[60,25,65,35]],export_metadata={'paper_id':'Test','figure_id':'Fig1'})
            (base/'job.json').write_text(json.dumps(config))
            proc=subprocess.run([sys.executable,'-X','utf8','-B',str(ROOT/'src/services/adaptive_runner.py'),
                                '--job',str(base/'job.json')],capture_output=True,text=True,encoding='utf-8',timeout=60)
            self.assertEqual(proc.returncode,0,proc.stderr)
            out=base/'out'
            with (out/'all_intersections.csv').open(encoding='utf-8-sig') as f:
                rows={round(float(row['pixel_x'])):row['status'] for row in csv.DictReader(f)}
            for x in [28,62]:self.assertEqual(rows[x],'excluded_annotation')
            for x in [15,40,75]:self.assertEqual(rows[x],'valid_interface')

    def test_worker_exports_visible_fault_contacts_and_breaks_at_overprints(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp)
            image=Image.new('RGB',(260,160),'white')
            draw=ImageDraw.Draw(image)
            bottom=[(6,66),(116,66),(116,92),(253,92)]
            draw.polygon([(6,6),(253,6),*reversed(bottom)],fill=(102,171,207))
            draw.line(bottom,fill=(25,25,25),width=1)
            draw.rectangle((5,5,254,154),outline=(160,160,160))
            draw_arrow(draw,(55,44),(55,85),'red',True)
            draw.text((172,86),'F1',fill='black')
            image.save(base/'input.png')
            config=dict(mode='auto-raster',image='input.png',out='out',roi_px=[5,5,254,154],
                        frame_px=[5,5,254,154],coordinate_units='pixel',step_px=1,
                        annotation_boxes_px=[[172,86,185,100]],
                        export_metadata=dict(paper_id='Test',figure_id='Fig1',profile_id='A',
                            source_stage='test',source_type='restored_section',horizon_type='uncertain_boundary'))
            (base/'job.json').write_text(json.dumps(config))
            proc=subprocess.run([sys.executable,'-X','utf8','-B',str(ROOT/'src/services/adaptive_runner.py'),
                                 '--job',str(base/'job.json')],capture_output=True,text=True,encoding='utf-8',timeout=60)
            self.assertEqual(proc.returncode,0,proc.stderr)
            out=base/'out'
            graph=json.loads((out/'graph.json').read_text('utf-8'))
            report=graph['automatic_preparation']['annotation_filter']
            self.assertEqual((report['arrow_count'],report['pdf_word_count']),(1,1))
            with Image.open(out/'auto_annotation_exclusion_mask.png') as im:mask=np.asarray(im)>0
            points={n['node_id']:(n['pixel_x'],n['pixel_y']) for n in graph['nodes']}
            for x,y in points.values():self.assertFalse(mask[round(y),round(x)])
            for x,y in [(40,66),(72,66),(115,66),(117,92),(162,92),(201,92)]:
                self.assertTrue(any(abs(x-px)<3 and abs(y-py)<2 for px,py in points.values()),(x,y))
            for edge in graph['edges']+graph['pending']+graph['display_bridges']:
                self.assertFalse(crosses_exclusion(mask,points[edge['from_node']],points[edge['to_node']]))
            with next(out.glob('Test_*.csv')).open(encoding='utf-8-sig') as stream:
                self.assertEqual(len(list(csv.DictReader(stream))),len(points))


if __name__ == '__main__':
    unittest.main()
