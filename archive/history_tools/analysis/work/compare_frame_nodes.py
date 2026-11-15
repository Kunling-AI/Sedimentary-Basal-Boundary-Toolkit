import json
from pathlib import Path
root=Path(__file__).resolve().parents[1]
old=json.loads((root/'outputs/sediment_bottom_app/example/graph.json').read_text(encoding='utf-8'))
new=json.loads((root/'outputs/agent_example_v2/graph.json').read_text(encoding='utf-8'))
def key(n):return round(n['pixel_x'],7),round(n['pixel_y'],7)
before={key(n):n for n in old['nodes']};after={key(n):n for n in new['nodes']}
for category,records in [('removed',[before[k] for k in before.keys()-after.keys()]),('added',[after[k] for k in after.keys()-before.keys()])]:
    print(category)
    for n in sorted(records,key=key):print({k:n.get(k) for k in ['pixel_x','pixel_y','source_segment_id','point_kind']})
