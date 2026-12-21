from pathlib import Path
import sys,json
from PIL import Image
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'outputs/sediment_bottom_app/engine'))
import auto_paper
work=root/'work/automatic_tests';im=Image.open('C:/Users/example/Desktop/Lang2026_jiang/Lang2026_5_picture.jpg')
boxes,method=auto_paper.detect_panels(im);print('screenshot boxes',boxes,method)
depth,scale,report=auto_paper.infer_calibration(im,boxes[0],work,0)
print(json.dumps(report,ensure_ascii=False))
preview=json.loads((work/'pdf_preview.json').read_text(encoding='utf-8'))
page=Image.open(preview['local_path']);boxes,method=auto_paper.detect_panels(page)
print('PDF page boxes',boxes,method)
assert len(boxes)==6
job={'mode':'auto-paper','image':preview['local_path'],'out':str(root/'outputs/automatic_paper_example'),
     'pdf':'C:/Users/example/Desktop/Lang2026_jiang/文献/files/63/Yu 等 - 2026 - Structural styles and growth of inversion structures in the Xihu Depression, East China Sea Shelf Ba.pdf',
     'image_provenance':{'pdf_page':9,'render_dpi':300}}
(work/'paper.json').write_text(json.dumps(job,ensure_ascii=False,indent=2),encoding='utf-8')
