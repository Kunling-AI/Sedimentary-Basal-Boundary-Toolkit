import sys,json
from pathlib import Path
from PIL import Image,ImageDraw
import numpy as np
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'outputs/sediment_bottom_app/engine'))
import validated_bottom as core
from pypdf import PdfReader
out=root/'outputs/agent_example_v2'; work=root/'work/frame_check';work.mkdir(exist_ok=True)
config=json.loads((out/'job.json').read_text(encoding='utf-8'))
im=Image.open(config['image']).convert('RGB')
sources,region,boundary,cal,roi,info=core.prepare_pdf(config,out,im,core.DEFAULTS)
graph=json.loads((out/'graph.json').read_text(encoding='utf-8'))
right=[n for n in graph['nodes'] if n['pixel_x']>1380]
print(json.dumps({'roi':roi,'right_nodes':[{k:n.get(k) for k in ['node_id','pixel_x','pixel_y','source_segment_id','point_kind']} for n in right],
                 'right_sources':[s for s in sources if max(p[0] for p in s['points_px'])>1390]},indent=2))
for side,box in [('right',(1290,50,1410,440)),('left',(90,55,150,230))]:
    panels=[]
    for path in [Path(config['image']),out/'bottom_overlay.png',out/'sediment_region_mask.png',out/'prepared_boundary_mask.png']:
        panels.append(Image.open(path).convert('RGB').crop(box).resize(((box[2]-box[0])*3,(box[3]-box[1])*3)))
    canvas=Image.new('RGB',(sum(p.width for p in panels),panels[0].height),'white')
    x=0
    for p in panels:canvas.paste(p,(x,0));x+=p.width
    canvas.save(work/(side+'.png'))
