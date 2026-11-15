from pathlib import Path
import re

root=Path(__file__).resolve().parents[1];path=root/'outputs/sediment_bottom_app/index.html'
page=path.read_text(encoding='utf-8')
page=page.replace('.metrics{display:grid;grid-template-columns:repeat(4,1fr);','.metrics{display:grid;grid-template-columns:repeat(5,1fr);')
page=page.replace('points=[];loadedJob=null;','points=[];loadedGraph=null;loadedJob=null;')
page=page.replace("'mask_threshold','connection_step_km']", "'mask_threshold','connection_step_km','validation','sediment_foreground']")
page=page.replace("if(url==='example/points.json')return {points:window.DEMO.points};", "if(url==='example/points.json')return {points:window.DEMO.points};if(url==='example/graph.json')return window.DEMO.graph;")
replacement="""async function renderJob(job){
 loadedJob=job.id;const summary=job.summary;$('metrics').hidden=false;
 $('pointCount').textContent=summary.continuous_point_count??'—';$('traceCount').textContent=summary.regular_trace_count??'—';
 $('missingCount').textContent=summary.regular_missing_count??'—';$('pendingCount').textContent=summary.pending_connection_count??'—';
 const geo=summary.geographic_start;$('geo').textContent=geo&&geo.longitude!=null?`${geo.longitude}, ${geo.latitude}`:'无可靠依据';
 const base=offline?'example/':'/results/'+job.id+'/';
 loadedGraph=job.files.includes('graph.json')?await api(base+'graph.json'):null;
 points=loadedGraph?loadedGraph.nodes:(await api(base+'points.json')).points;
 await loadImage(base+'source_preview.png');$('openReview').disabled=false;$('reviewFrame').style.display='none';$('canvasWrap').hidden=false;
 const files=[['bottom_points.csv','全部有效点 CSV'],['all_intersections.csv','逐道全部交点 CSV'],['connections.csv','有效连接 CSV'],['unresolved_connections.csv','待确认连接 CSV'],['bottom_overlay.png','叠加图 PNG'],['result.zip','全部结果 ZIP']];
 $('downloads').innerHTML=files.filter(([f])=>job.files.includes(f)).map(([f,t])=>`<a download href="${base+f}${offline?'':'?download=1'}">${t}</a>`).join('');status(job.phase,job.message,'done');
}
"""
page,count=re.subn(r'async function renderJob\(job\)\{.*?\n(?=async function monitor)',lambda _:replacement,page,flags=re.S)
assert count==1
page=page.replace("payload.settings=settings();await attach(payload,", "payload.settings=settings();await attach(payload,'sediment','sedimentFile',true);await attach(payload,")
path.write_text(page,encoding='utf-8')
(root/'work/app_ui_check.js').write_text(page.split('<script>',1)[1].split('</script>',1)[0],encoding='utf-8')
print('UI wired to v2 graph, region upload and pending links')
