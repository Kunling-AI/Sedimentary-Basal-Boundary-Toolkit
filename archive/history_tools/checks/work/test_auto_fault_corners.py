from pathlib import Path
import sys,json
import numpy as np
from PIL import Image,ImageDraw
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'outputs/sediment_bottom_app/engine'))
import run_agent,auto_prepare
out=root/'work/fault_refinement_tests';out.mkdir(exist_ok=True)
frame=[8,8,231,171]
basal=[(8,54),(12,55),(17,108),(80,108),(80,142),(166,142),(166,120),(170,120),(219,98),(228,85),(231,40)]
polygon=[(8,8),(231,8)]+list(reversed(basal))
results=[];geometry=[]
for name,color in [('blue','#479ac8'),('grey','#777777'),('ochre','#bc9e43'),('ambiguous_black','#000000')]:
    folder=out/name;folder.mkdir(exist_ok=True);image=Image.new('RGB',(240,180),'white');d=ImageDraw.Draw(image)
    d.polygon(polygon,fill=color);d.line(basal,fill='black',width=1)
    tail_color='black' if name=='ambiguous_black' else '#ed1515'
    for a,b in [((12,20),(25,170)),((80,85),(80,169)),((230,18),(216,170))]:d.line([a,b],fill=tail_color,width=2)
    d.rectangle(frame,outline='black',width=2);image.save(folder/'source.png')
    config={'mode':'auto-raster','image':str(folder/'source.png'),'out':str(folder/'result'),'frame_px':frame,'roi_px':frame,'coordinate_units':'pixel'}
    path=folder/'job.json';path.write_text(json.dumps(config),encoding='utf-8');run_agent.run_job(path)
    graph=json.loads((folder/'result/graph.json').read_text(encoding='utf-8'));m=json.loads((folder/'result/run_metadata.json').read_text(encoding='utf-8'))
    xy=np.array([[n['pixel_x'],n['pixel_y']] for n in graph['nodes']]);geometry.append(xy[np.lexsort((xy[:,1],xy[:,0]))])
    assert m['all_valid_points_preserved']
    assert not any(x in (8,9,230,231) for x,y in xy),'actual frame ink became a bottom point'
    assert not any(75<=x<=85 and y>146 for x,y in xy),'extended fault tail was recorded as bottom'
    if name!='ambiguous_black':
        # The requested micro-hook cleanup may align a tip by at most 4 px.
        # Verify nearby visible endpoints survive within that explicit bound,
        # rather than requiring the previous binary contour's exact x span.
        raw=json.loads((folder/'result/auto_centerline_before_cleanup.json').read_text(encoding='utf-8'))['boundaries']
        tips=np.array([raw[0]['points_px'][0],raw[-1]['points_px'][-1]])
        assert all(np.linalg.norm(xy-p,axis=1).min()<=4.1 for p in tips),'visible edge endpoint lost beyond the cleanup bound'
        for p in [(17,108),(80,108),(80,142),(166,142),(166,120)]:
            assert np.linalg.norm(xy-p,axis=1).min()<=3,('corner not retained',name,p)
        refinement=m['automatic_preparation']['corner_refinement']
        assert refinement['recovered_pixel_count']+refinement['trimmed_ink_pixel_count']>0
    else:assert m['automatic_preparation']['corner_refinement']['ambiguous_colors']>0
    results.append({'case':name,'points':len(xy),'x_min':float(xy[:,0].min()),'x_max':float(xy[:,0].max())})
assert all(np.array_equal(geometry[0],g) for g in geometry[1:3]),'same filled geometry should not depend on a specific hue'
report={'cases':results,'visible_edge_points_retained':True,'fault_tails_not_recovered':True,'small_corners_recovered':True,'fill_hue_independent':True,'same_color_ambiguity_deferred':True}
(out/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8');print(json.dumps(report))
