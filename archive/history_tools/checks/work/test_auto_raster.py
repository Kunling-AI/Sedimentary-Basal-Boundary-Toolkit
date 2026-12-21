from pathlib import Path
import sys,json
import numpy as np
from PIL import Image,ImageDraw
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'outputs/sediment_bottom_app/engine'))
import run_agent,auto_prepare
work=root/'work/automatic_tests';work.mkdir(exist_ok=True)
config={'mode':'auto-raster','image':'C:/Users/example/Desktop/Lang2026_jiang/Lang2026_5_picture.jpg',
        'crop_px':[98,63,1400,799],'out':str(root/'outputs/auto_crop_example'),'coordinate_units':'pixel',
        'name':'裁剪截图自动候选 · 未标定物理深度'}
(work/'real.json').write_text(json.dumps(config,ensure_ascii=False,indent=2),encoding='utf-8')
print(run_agent.run_job(work/'real.json'))
out=root/'outputs/auto_crop_example';graph=json.loads((out/'graph.json').read_text(encoding='utf-8'))
meta=json.loads((out/'run_metadata.json').read_text(encoding='utf-8'))
assert graph['nodes'] and all(n['depth_km'] is None and n['distance_km'] is None for n in graph['nodes'])
assert all(abs(n['source_pixel_x']-n['pixel_x']-98)<1e-8 for n in graph['nodes'])
assert meta['automatic_preparation']['automatic_region_requires_review'] and not meta['physical_calibrated']
gt=json.loads((root/'outputs/agent_example_v2/graph.json').read_text(encoding='utf-8'))
reference=np.array([[n['pixel_x'],n['pixel_y']] for n in gt['nodes']])
estimated=np.array([[n['source_pixel_x'],n['source_pixel_y']] for n in graph['nodes']])
distances=[]
for block in np.array_split(estimated,max(1,len(estimated)//100)):
    distances.extend(np.sqrt(((block[:,None,:]-reference[None,:,:])**2).sum(axis=2)).min(axis=1).tolist())
report={'real_image_points':len(estimated),'median_distance_to_native_reference_px':float(np.median(distances)),
        'p95_distance_to_native_reference_px':float(np.quantile(distances,.95)),'max_distance_px':max(distances),
        'automatic_preparation':meta['automatic_preparation'],'pixel_only_physical_fields_null':'passed',
        'crop_to_source_coordinates':'passed'}
(work/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(report,ensure_ascii=False))
