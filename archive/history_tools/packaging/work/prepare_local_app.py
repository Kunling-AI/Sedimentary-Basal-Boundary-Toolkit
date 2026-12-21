from pathlib import Path
import csv
import json
import shutil
import zipfile
from PIL import Image

root=Path(__file__).resolve().parents[1]
app=root/'outputs/sediment_bottom_app'
engine=app/'engine'; engine.mkdir(exist_ok=True)
for name in ['run_agent.py','extract_bottom_up.py','extract_fig9e.py']:
    shutil.copyfile(root/'outputs/sediment-bottom-agent/scripts'/name,engine/name)
example=app/'example'; example.mkdir(exist_ok=True)
for source in (root/'outputs/agent_example').iterdir():
    if source.is_file(): shutil.copyfile(source,example/source.name)
Image.open('C:/Users/example/Desktop/Lang2026_jiang/Lang2026_5_picture.jpg').convert('RGB').save(example/'source_preview.png')
shutil.copyfile(root/'outputs/agent_jobs/yu_fig9e.json',example/'job.json')
with zipfile.ZipFile(example/'result.zip','w',zipfile.ZIP_DEFLATED) as archive:
    for source in example.iterdir():
        if source.is_file() and source.name!='result.zip': archive.write(source,source.name)
page=(app/'index.html').read_text(encoding='utf-8')
page=page.replace("const base='/results/'+job.id+'/';", "const base=offline?'example/':'/results/'+job.id+'/';")
page=page.replace("frame.src='/results/'+loadedJob+'/bottom_review.html'", "frame.src=offline?'example/bottom_review.html':'/results/'+loadedJob+'/bottom_review.html'")
page=page.replace('`<a href="${base+f}?download=1">', '`<a download href="${base+f}${offline?\'\':\'?download=1\'}">')
page=page.replace("const ticks=c.depth_ticks;", "const ticks=c.depth_ticks;importedTicks=ticks;importedTickFields=JSON.stringify([ticks[0],ticks[ticks.length-1]]);importedReference=c.depth_reference;")
(app/'index.html').write_text(page,encoding='utf-8')
meta=json.loads((example/'run_metadata.json').read_text(encoding='utf-8'))
keys=['continuous_point_count','regular_trace_count','regular_detected_count','regular_missing_count',
      'constructed_connection_count','geographic_start','depth_range_km','distance_range_km','review_status']
with (example/'bottom_continuous.csv').open(encoding='utf-8-sig',newline='') as stream:
    points=[{k:r.get(k,'') for k in ['point_id','pixel_x','pixel_y','distance_km','depth_km',
                       'point_kind','source_segment_id','connector_id']} for r in csv.DictReader(stream)]
demo={'job':{'id':'example','status':'done','phase':'示例预览',
       'message':'可查看与修正示例；运行新提取请双击启动页面.cmd。',
       'summary':{k:meta.get(k) for k in keys},'files':[p.name for p in example.iterdir() if p.is_file()]},'points':points}
(app/'example-data.js').write_text('window.DEMO='+json.dumps(demo,ensure_ascii=False,separators=(',',':'))+';',encoding='utf-8')
(root/'work/app_ui_check.js').write_text(page.split('<script>',1)[1].split('</script>',1)[0],encoding='utf-8')
print('engine and example ready')
