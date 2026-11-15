from pathlib import Path
import sys,json,math
import numpy as np
from PIL import Image,ImageDraw,ImageFont
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'outputs/sediment_bottom_app/engine'))
import run_agent
source=root/'outputs/sediment_bottom_app/data/20261018_091120_6e3db9be/results'
out=root/'work/fault_refinement';out.mkdir(exist_ok=True)
batch=json.loads((source/'batch.json').read_text(encoding='utf-8'));report=[]
for section in batch['sections']:
    ident=section['id'];before=source/ident;after=out/ident;after.mkdir(exist_ok=True)
    config=json.loads((before/'job.json').read_text(encoding='utf-8'));config['out']=str(after.resolve())
    path=after/'job.json';path.write_text(json.dumps(config,ensure_ascii=False,indent=2),encoding='utf-8')
    run_agent.run_job(path)
    old=json.loads((before/'graph.json').read_text(encoding='utf-8'));new=json.loads((after/'graph.json').read_text(encoding='utf-8'))
    nm=json.loads((after/'run_metadata.json').read_text(encoding='utf-8'));om=section['summary']
    report.append({'section':ident,'before_points':len(old['nodes']),'after_points':len(new['nodes']),
        'before_x_range':[min(n['pixel_x'] for n in old['nodes']),max(n['pixel_x'] for n in old['nodes'])],
        'after_x_range':[min(n['pixel_x'] for n in new['nodes']),max(n['pixel_x'] for n in new['nodes'])],
        'before_pending':len(old['pending']),'after_pending':len(new['pending']),
        'before_missing':om['unexplained_missing_trace_count'],'after_missing':nm['unexplained_missing_trace_count'],
        'refinement':nm['automatic_preparation']['corner_refinement']})
    if ident=='section_02':
        # Independent native PDF-derived points from this same source panel.
        gt=json.loads((root/'outputs/agent_example_v2/graph.json').read_text(encoding='utf-8'))
        native=np.array([[n['pixel_x'],n['pixel_y']] for n in gt['nodes']]);frame=gt['automatic_preparation'] if False else [100,65,1396,796]
        target_frame=config['frame_px'];native=(native-[frame[0],frame[1]])*[(target_frame[2]-target_frame[0])/(frame[2]-frame[0]),(target_frame[3]-target_frame[1])/(frame[3]-frame[1])]+target_frame[:2]
        endpoints=np.array([[n['pixel_x'],n['pixel_y']] for n in gt['nodes'] if n['point_kind']=='source_endpoint'])
        endpoints=(endpoints-frame[:2])*[(target_frame[2]-target_frame[0])/(frame[2]-frame[0]),(target_frame[3]-target_frame[1])/(frame[3]-frame[1])]+target_frame[:2]
        for title,graph in [('before',old),('after',new)]:
            xy=np.array([[n['pixel_x'],n['pixel_y']] for n in graph['nodes']]);dist=[]
            for block in np.array_split(xy,max(1,len(xy)//100)):dist.extend(np.sqrt(((block[:,None]-native[None])**2).sum(2)).min(1).tolist())
            tip=np.sqrt(((endpoints[:,None]-xy[None])**2).sum(2)).min(1)
            report[-1][title+'_native_distance_px']={'median':float(np.median(dist)),'p95':float(np.quantile(dist,.95)),'max':max(dist)}
            report[-1][title+'_endpoint_distance_px']={'count':len(tip),'median':float(np.median(tip)),'p95':float(np.quantile(tip,.95)),'max':float(tip.max())}
font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',18)
montage=Image.new('RGB',(1600,500*3),'white');d=ImageDraw.Draw(montage)
for index,ident in enumerate(['section_02','section_04','section_06']):
    for j,(folder,label) in enumerate([(source,'修改前'),(out,'修改后')]):
        im=Image.open(folder/ident/'bottom_overlay.png').convert('RGB');im.thumbnail((780,450))
        montage.paste(im,(j*800,index*500+35));d.text((j*800+10,index*500+5),label+' '+ident,font=font,fill='#18363f')
montage.save(out/'before_after.png')
(out/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps([{k:v for k,v in r.items() if k!='refinement'} for r in report],ensure_ascii=False))
