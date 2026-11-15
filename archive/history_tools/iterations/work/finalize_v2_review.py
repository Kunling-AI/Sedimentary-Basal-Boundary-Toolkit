from pathlib import Path
import json
import sys
from PIL import Image

root=Path(__file__).resolve().parents[1];engine=root/'outputs/sediment_bottom_app/engine'
path=engine/'validated_review.html';page=path.read_text(encoding='utf-8')
old="const [a,b]=picked;graph.edges="
new="let [a,b]=picked;const match=pendingEdges().find(e=>(e.from_node===a&&e.to_node===b)||(e.from_node===b&&e.to_node===a));if(match){a=match.from_node;b=match.to_node}else{const map=nodeMap();if(map[a].pixel_x>map[b].pixel_x||(map[a].pixel_x===map[b].pixel_x&&map[a].pixel_y>map[b].pixel_y))[a,b]=[b,a]}graph.edges="
assert page.count(old)==1;page=page.replace(old,new)
page=page.replace("graph.pending=graph.pending.filter(edge=>!(edge.from_node===a&&edge.to_node===b));", "graph.pending=graph.pending.filter(edge=>!((edge.from_node===a&&edge.to_node===b)||(edge.from_node===b&&edge.to_node===a)));")
page=page.replace("function records(){const map=nodeMap(),next=", "function records(){const reviewIds=new Set(pendingEdges().flatMap(e=>[e.from_node,e.to_node]));const map=nodeMap(),next=")
page=page.replace("rows.push({...n,polyline_id:","rows.push({...n,needs_review:reviewIds.has(n.node_id),polyline_id:")
path.write_text(page,encoding='utf-8')
sys.path.insert(0,str(engine));import validated_bottom as core
out=root/'outputs/agent_example_v2';graph=json.loads((out/'graph.json').read_text(encoding='utf-8'))
core.render(Image.open(out/'source_preview.png').convert('RGB'),graph,out)
print('review now accepts either click order and exports current review flags')
