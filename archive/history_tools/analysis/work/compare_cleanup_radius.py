from pathlib import Path
import sys,json
import numpy as np
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'outputs/sediment_bottom_app/engine'))
import run_agent,auto_prepare
source=root/'outputs/sediment_bottom_app/data/20261018_091120_6e3db9be/results/section_02'
out=root/'work/fault_radius';out.mkdir(exist_ok=True)
auto_prepare.refine_corners=lambda rgb,foreground,core,radius,contrast,frame_mask,background:(core,{'comparison':'opening only','recovered_pixel_count':0})
gt=json.loads((root/'outputs/agent_example_v2/graph.json').read_text(encoding='utf-8'))
native=np.array([[n['pixel_x']-97,(n['pixel_y']-65)*730/731+3] for n in gt['nodes']])
tips=np.array([[n['pixel_x']-97,(n['pixel_y']-65)*730/731+3] for n in gt['nodes'] if n['point_kind']=='source_endpoint'])
report=[]
for radius in [1,2,3]:
    config=json.loads((source/'job.json').read_text(encoding='utf-8'));folder=out/f'r{radius}';folder.mkdir(exist_ok=True)
    config.update(out=str(folder));config['automatic']=dict(config.get('automatic',{}),thin_line_radius_px=radius)
    path=folder/'job.json';path.write_text(json.dumps(config),encoding='utf-8');run_agent.run_job(path)
    graph=json.loads((folder/'graph.json').read_text(encoding='utf-8'))
    xy=np.array([[n['pixel_x'],n['pixel_y']] for n in graph['nodes']]);dist=[]
    for block in np.array_split(xy,max(1,len(xy)//100)):dist.extend(np.sqrt(((block[:,None]-native[None])**2).sum(2)).min(1).tolist())
    tip=np.sqrt(((tips[:,None]-xy[None])**2).sum(2)).min(1)
    report.append({'radius':radius,'points':len(xy),'pending':len(graph['pending']),
        'dist_median':float(np.median(dist)),'dist_p95':float(np.quantile(dist,.95)),'dist_max':max(dist),
        'tip_median':float(np.median(tip)),'tip_p95':float(np.quantile(tip,.95)),'tip_max':float(tip.max())})
(out/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8');print(json.dumps(report))
