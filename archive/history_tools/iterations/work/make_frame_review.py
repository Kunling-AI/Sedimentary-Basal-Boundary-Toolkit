from pathlib import Path
import csv,json
from PIL import Image,ImageDraw,ImageFont
root=Path(__file__).resolve().parents[1];out=root/'outputs/agent_example_v2';work=root/'work/frame_check'
snapshot=work/'before_graph.json'
if not snapshot.exists():snapshot.write_bytes((root/'outputs/sediment_bottom_app/example/graph.json').read_bytes())
before=json.loads(snapshot.read_text(encoding='utf-8'));after=json.loads((out/'graph.json').read_text(encoding='utf-8'))
key=lambda n:(round(n['pixel_x'],7),round(n['pixel_y'],7))
old={key(n):n for n in before['nodes']};new={key(n):n for n in after['nodes']}
removed=[old[k] for k in old.keys()-new.keys()];added=[new[k] for k in new.keys()-old.keys()]
assert len(removed)==14 and len(added)==1
assert all(n['pixel_x']>1357 for n in removed+added),'points elsewhere must not change'
rows=[]
for status,nodes in [('excluded',removed),('native_endpoint_added',added)]:
    for n in sorted(nodes,key=key):rows.append(dict(change=status,**{k:n[k] for k in ['pixel_x','pixel_y','source_segment_id','point_kind']}))
with (out/'frame_change_audit.csv').open('w',encoding='utf-8-sig',newline='') as stream:
    writer=csv.DictWriter(stream,list(rows[0]));writer.writeheader();writer.writerows(rows)
source=Image.open(out/'source_preview.png').convert('RGB')
def draw_graph(graph):
    im=source.copy();d=ImageDraw.Draw(im);by_id={n['node_id']:n for n in graph['nodes']}
    for e in graph['edges']:
        a,b=(by_id[e[k]] for k in ['from_node','to_node']);p=[(a['pixel_x'],a['pixel_y']),(b['pixel_x'],b['pixel_y'])]
        d.line(p,fill='white',width=4);d.line(p,fill='#00afe1',width=2)
    for n in graph['nodes']:
        if n['pixel_x']>1357:
            x,y=n['pixel_x'],n['pixel_y'];d.ellipse([x-1.3,y-1.3,x+1.3,y+1.3],fill='#c026d3')
    return im
box=(1325,55,1407,350);scale=3;w=(box[2]-box[0])*scale;h=(box[3]-box[1])*scale
canvas=Image.new('RGB',(w*3+40,h+66),'#f4f7f8');d=ImageDraw.Draw(canvas)
font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',20)
for index,(label,im) in enumerate([('原图',source),('修正前',draw_graph(before)),('修正后',draw_graph(after))]):
    x=10+index*(w+10);d.text((x+10,12),label,fill='#18363f',font=font)
    canvas.paste(im.crop(box).resize((w,h)),(x,50))
canvas.save(out/'frame_zoom_comparison.png')
report={'previous_valid_point_count':len(before['nodes']),'corrected_valid_point_count':len(after['nodes']),
        'excluded_incorrect_points':len(removed),'added_native_endpoint':len(added),
        'all_changes_inside_right_frame_neighborhood':True,'all_other_point_coordinates_unchanged':True}
(out/'frame_correction_check.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(report))
