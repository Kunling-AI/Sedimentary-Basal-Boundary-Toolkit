"""List current tools without running extraction or calling a model."""
from pathlib import Path
import argparse,json
ROOT=Path(__file__).resolve().parents[1]
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('keyword',nargs='?',default='');p.add_argument('--json',action='store_true');a=p.parse_args()
    data=json.loads((ROOT/'config/tool_catalog.json').read_text(encoding='utf-8'));rows=[]
    for group in data['groups']:
        for tool in group['tools']:
            if a.keyword.lower() in (' '.join([group['title'],*tool.values()])).lower():rows.append(dict(group=group['title'],**tool))
    if a.json:print(json.dumps(rows,ensure_ascii=False,indent=2))
    else:
        for row in rows:print(row['group']+' | '+row['name']+' | '+row['path'])
if __name__=='__main__':main()
