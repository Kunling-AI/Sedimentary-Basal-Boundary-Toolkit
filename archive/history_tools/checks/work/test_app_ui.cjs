const fs=require('fs'),vm=require('vm'),assert=require('assert');
const root=require('path').resolve(__dirname,'..');
const page=fs.readFileSync(root+'/outputs/sediment_bottom_app/index.html','utf8');
const script=page.split('<script>')[1].split('</script>')[0];
const drawn=[],arcs=[],fills=[];
const ctx=new Proxy({},{get:(target,key)=>key in target?target[key]:(...args)=>{
 if(key==='lineTo')drawn.push(args);if(key==='arc')arcs.push(args);if(key==='fill')fills.push(target.fillStyle)
}});
class Element{
  constructor(id){this.id=id;this.style={};this.hidden=false;this.checked=false;this.files=[];this._value='';this.classList={toggle:()=>{}};this.previousElementSibling={textContent:id};}
  set value(v){this._value=String(v)} get value(){return this._value}
  getContext(){return ctx} getBoundingClientRect(){return {left:0,top:0,width:721.5,height:406.5}}
}
const elements={};
for(const m of page.matchAll(/id="([^"]+)"/g))elements[m[1]]=new Element(m[1]);
for(const m of page.matchAll(/id="([^"]+)"[^>]*\bvalue="([^"]*)"/g))elements[m[1]].value=m[2];
elements.inputType.value='auto-raster';elements.showLine.checked=true;elements.useExample.checked=true;
class PreviewImage{constructor(){this.width=0} set src(v){this.width=1443;this.height=813;queueMicrotask(()=>this.onload())}}
const sandbox={document:{getElementById:id=>elements[id]},window:{},Image:PreviewImage,location:{protocol:'file:'},
  setTimeout,queueMicrotask,URL:{createObjectURL:()=> 'preview',revokeObjectURL:()=>{}},console,Math,JSON,Number,Error,Promise};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(root+'/outputs/sediment_bottom_app/example-data.js','utf8'),sandbox);
const actual=sandbox.window.DEMO.graph;
(async()=>{
 await vm.runInContext(script,sandbox);
 assert.equal(elements.pointCount.textContent,actual.nodes.length);
 assert.equal(elements.traceCount.textContent,1297);
 assert.equal(elements.canvas.width,1443);
 assert.equal(elements.openReview.disabled,false);
 assert(drawn.some(([x])=>x>1395),'right end must be drawn');
 assert.equal(elements.pendingCount.textContent,actual.pending.length);
 elements.showUncertain.checked=false;
 for(const [line,point] of [[false,true],[false,false],[true,false],[true,true]]){
  drawn.length=0;arcs.length=0;fills.length=0;
  elements.showLine.checked=line;elements.showPoints.checked=point;elements.showPoints.onchange();
  assert.equal(drawn.length,line?actual.edges.length:0,'line visibility independent of points');
  assert.equal(arcs.length,point?actual.nodes.length:0,'points visibility independent of line');
  assert(fills.every(color=>color==='#c026d3'),'points use distinct magenta');
  if(point)assert(arcs.some(([x])=>x>1395),'right endpoint is visible as a point');
 }
 elements.openReview.onclick();assert.equal(elements.reviewFrame.src,'example/bottom_review.html');
 elements.newMode.onclick();assert.equal(elements.generic.hidden,false);
 elements.pickRoi.onclick();elements.canvas.onclick({clientX:50,clientY:40});elements.canvas.onclick({clientX:650,clientY:380});
 assert.equal(elements.left.value,'100');assert.equal(elements.right.value,'1300');
 const job={roi_px:[100,65,1396,796],calibration:{x_origin_px:100,scale_bar_px:[685,801],scale_bar_km:10,
            depth_ticks:[[65,0],[420,6.1],[765,12]],depth_reference:'figure'},mode:'auto-raster',frame_px:[100,65,1396,796],frame_margin_px:3};
 elements.jobFile.files=[{text:async()=>JSON.stringify(job)}];await elements.jobFile.onchange();
 const settings=vm.runInContext('settings()',sandbox);
 assert.equal(settings.calibration.depth_ticks.length,3,'keep all imported calibration ticks');
 assert.equal(settings.calibration.depth_reference,'figure');assert.equal(settings.frame_margin_px,3);assert.deepEqual(Array.from(settings.frame_px),job.frame_px);
 elements.depthZ2.value='13';assert.equal(vm.runInContext('settings().calibration.depth_ticks.length',sandbox),2);
 elements.depthY1.value='';assert.throws(()=>vm.runInContext('settings()',sandbox),/参数必须/);
 await elements.run.onclick();assert(elements.error.textContent,'offline extraction must require launcher');
 console.log('UI behavior passed: independent line/point toggles, distinct point color, full right end, parameter import, offline launch guidance.');
})().catch(error=>{console.error(error);process.exitCode=1});
