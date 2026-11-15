const fs=require('fs'),vm=require('vm'),assert=require('assert');
const folder=process.argv[2]||require('path').resolve(__dirname,'../results/native_reference');const page=fs.readFileSync(folder+'/bottom_review.html','utf8'),source=page.split('<script>')[1].split('</script>')[0];
const actual=JSON.parse(fs.readFileSync(folder+'/graph.json','utf8'));
const elements={},calls={lines:0,points:0,colors:[]};
for(const id of ['visible','dots','pending','edit','zoom','pair','reset','download','downloadEdges','downloadGraph','readout','autoNotice','identityNotice'])elements[id]={checked:id==='visible'||id==='pending',value:'1',events:{},addEventListener(k,f){this.events[k]=f}};
const ctx={drawImage(){},beginPath(){},moveTo(){},lineTo(){calls.lines++},stroke(){},setLineDash(){},arc(){calls.points++},fill(){calls.colors.push(this.fillStyle)}};
const canvas={style:{},events:{},getContext:()=>ctx,getBoundingClientRect:()=>({left:0,top:0,width:1443,height:813}),setPointerCapture(){},addEventListener(k,f){this.events[k]=f}};elements.canvas=canvas;
class FakeImage{constructor(){this.width=1443;this.height=813}set src(v){if(this.onload)this.onload()}}
let lastBlob;
class Blob{constructor(parts){this.text=parts.join('');lastBlob=this}}
const env={Image:FakeImage,document:{getElementById:id=>elements[id],createElement:()=>({click(){}})},Blob,URL:{createObjectURL:()=>'',revokeObjectURL(){}},setTimeout:f=>f(),console,assert,calls,expected:actual};
vm.createContext(env);
vm.runInContext(source+`
assert.equal(graph.nodes.length,expected.nodes.length);
if(graph.review_reason_labels){const flagged=graph.nodes.find(n=>n.review_reasons?.length);if(flagged){canvas.events.pointermove({clientX:flagged.pixel_x,clientY:flagged.pixel_y});assert(document.getElementById('readout').textContent.includes('待核对：'));assert(projectRows().some(r=>r.notes.includes('待核对原因：')))}}
document.getElementById('pending').checked=false;
for(const [line,points] of [[false,true],[false,false],[true,false],[true,true]]){
 document.getElementById('visible').checked=line;document.getElementById('dots').checked=points;
 calls.lines=0;calls.points=0;calls.colors=[];draw();
 assert.equal(calls.lines,line?expected.edges.length:0);assert.equal(calls.points,points?expected.nodes.length:0);
 assert(calls.colors.every(color=>color==='#c026d3'));
}
const n=graph.nodes[0];const oldY=n.pixel_y;document.getElementById('edit').checked=true;
canvas.events.pointerdown({clientX:n.pixel_x,clientY:n.pixel_y,pointerId:1});
canvas.events.pointermove({clientX:n.pixel_x,clientY:n.pixel_y+2});canvas.events.pointerup({});
assert.equal(n.pixel_y,oldY+2);assert(graph.edges.some(e=>e.status==='pending_moved'));
document.getElementById('reset').onclick();assert.equal(graph.nodes[0].pixel_y,oldY);
const e=graph.edges[0],map=nodeMap(),a=map[e.from_node],b=map[e.to_node];
document.getElementById('pair').onclick();
canvas.events.pointerdown({clientX:a.pixel_x,clientY:a.pixel_y,pointerId:2});
canvas.events.pointerdown({clientX:b.pixel_x,clientY:b.pixel_y,pointerId:3});
assert(graph.edges.some(e=>e.status==='manual_confirmed'));assert.equal(records().length,expected.nodes.length);
document.getElementById('reset').onclick();
const pendingEdge=graph.pending[0]||graph.edges[0],pmap=nodeMap(),pa=pmap[pendingEdge.from_node],pb=pmap[pendingEdge.to_node];
document.getElementById('pair').onclick();
canvas.events.pointerdown({clientX:pb.pixel_x,clientY:pb.pixel_y,pointerId:4});
canvas.events.pointerdown({clientX:pa.pixel_x,clientY:pa.pixel_y,pointerId:5});
assert(graph.edges.some(e=>e.status==='manual_confirmed'&&e.from_node===pendingEdge.from_node&&e.to_node===pendingEdge.to_node));
assert(!graph.pending.some(e=>e.from_node===pendingEdge.from_node&&e.to_node===pendingEdge.to_node));
assert.equal(records().length,expected.nodes.length);
document.getElementById('download').onclick();
`,env);
assert(lastBlob.text.startsWith(actual.point_table_spec?'\ufeffpaper_id,':'\ufeffnode_id,'));assert.equal(lastBlob.text.split('\r\n').length,actual.nodes.length+1);
if(actual.point_table_spec)vm.runInContext(`const rows=projectRows();assert.equal(rows.length,expected.nodes.length);assert.equal(rows[0].point_id,'p0001');assert(rows.every(r=>r.longitude_deg_e==null&&r.latitude_deg_n==null));`,env);
vm.runInContext("document.getElementById('downloadEdges').onclick()",env);assert(lastBlob.text.includes('manual_confirmed'));
if(actual.point_table_spec)vm.runInContext(`document.getElementById('reset').onclick();graph.nodes[0].pixel_y+=2;graph.nodes[0].manual_modified=true;assert(projectRows()[0].notes.includes('人工移动'));`,env);
vm.runInContext("document.getElementById('downloadGraph').onclick()",env);assert.equal(JSON.parse(lastBlob.text).nodes.length,actual.nodes.length);if(actual.calibration.physical_calibrated===false){const data=JSON.parse(lastBlob.text);assert(data.nodes.every(n=>n.depth_km===null&&n.distance_km===null));assert(data.nodes.every(n=>Math.abs(n.source_pixel_x-n.pixel_x-(actual.image_provenance.crop_origin_px?.[0]||0))<1e-7))}
console.log('PASS v2 review: independent points/lines, pending rendering, edit invalidation, manual pairing, complete CSV/JSON exports.');
