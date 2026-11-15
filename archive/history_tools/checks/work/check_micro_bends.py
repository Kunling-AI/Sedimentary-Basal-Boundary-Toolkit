from pathlib import Path
import sys,json
import numpy as np
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'outputs/sediment_bottom_app/engine'))
import run_agent,point_table
source=root/'outputs/中心定位与断层约束修正版';out=root/'work/micro_bends';out.mkdir(exist_ok=True)
batch=json.loads((source/'batch.json').read_text(encoding='utf-8'));report=[]
for section in batch['sections']:
    ident=section['id'];before=source/ident;after=out/ident;after.mkdir(exist_ok=True)
    config=json.loads((before/'job.json').read_text(encoding='utf-8'));config.update(image=str((before/config['image']).resolve()),out=str(after.resolve()))
    path=after/'job.json';path.write_text(json.dumps(config,ensure_ascii=False,indent=2),encoding='utf-8');run_agent.run_job(path)
    new=json.loads((after/'graph.json').read_text(encoding='utf-8'));old=json.loads((before/'graph.json').read_text(encoding='utf-8'))
    m=json.loads((after/'run_metadata.json').read_text(encoding='utf-8'));a=new['automatic_preparation']
    row={'section':ident,'before_points':len(old['nodes']),'after_points':len(new['nodes']),
         'before_pending':len(old['pending']),'after_pending':len(new['pending']),'after_missing':m['unexplained_missing_trace_count'],
         'bounded_faults':a['constrained_fault_count'],'fault_candidates':len(a['fault_junctions'])}
    if ident=='section_02':
        gt=json.loads((root/'outputs/agent_example_v2/graph.json').read_text(encoding='utf-8'))
        original_frame=np.array([100,65,1396,796]);frame=np.array(config['frame_px'])
        def aligned(nodes):
            p=np.array([[n['pixel_x'],n['pixel_y']] for n in nodes]);return (p-original_frame[:2])*(frame[2:]-frame[:2])/(original_frame[2:]-original_frame[:2])+frame[:2]
        native=aligned(gt['nodes']);tips=aligned([n for n in gt['nodes'] if n['point_kind']=='source_endpoint'])
        for label,graph in [('before',old),('after',new)]:
            xy=np.array([[n['pixel_x'],n['pixel_y']] for n in graph['nodes']]);d=[]
            for block in np.array_split(xy,max(1,len(xy)//100)):d.extend(np.linalg.norm(block[:,None]-native[None],axis=2).min(1))
            tip=np.linalg.norm(tips[:,None]-xy[None],axis=2).min(1)
            row[label+'_native_distance_px']={'median':float(np.median(d)),'p95':float(np.quantile(d,.95)),'max':float(max(d))}
            row[label+'_endpoint_distance_px']={'median':float(np.median(tip)),'p95':float(np.quantile(tip,.95)),'max':float(tip.max())}
    report.append(row);print(json.dumps(row),flush=True)
(out/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
