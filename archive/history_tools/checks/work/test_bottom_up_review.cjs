// Deterministic checks of the local review page's event and CSV logic.
// This does not claim that an actual browser UI was visually tested.
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const page=fs.readFileSync('outputs/sediment_bottom_app/example/bottom_review.html','utf8');
const source=page.split('<script>')[1].split('</script>')[0];
const elements={};
for(const id of ['visible','alpha','zoom','dots','edit','reset','download','readout']){
  elements[id]={checked: ['visible'].includes(id),value: id==='alpha'?'0.95':'1',
    events:{},addEventListener(k,f){this.events[k]=f;}};
}
const calls={lines:0,points:0,colors:[]};
const context={drawImage(){},beginPath(){},lineTo(){calls.lines++},moveTo(){},stroke(){},arc(){calls.points++},fill(){calls.colors.push(this.fillStyle)}};
const canvas={events:{},style:{},getContext(){return context;},
  addEventListener(k,f){this.events[k]=f;},getBoundingClientRect(){return {left:0,top:0,width:1443,height:813};},setPointerCapture(){}};
elements.canvas=canvas;
class FakeImage{constructor(){this.width=1443;this.height=813;}}
class FakeBlob{constructor(chunks,opts){this.text=chunks.join('');globalThis.lastBlob=this;}}
const env={Image:FakeImage,document:{getElementById:id=>elements[id],createElement:()=>({click(){}})},
  Blob:FakeBlob,URL:{createObjectURL:()=>'',revokeObjectURL(){}},setTimeout:f=>f(),assert,console,calls};
vm.runInNewContext(source+`
assert.equal(segments.length,1);
assert.equal(segments.reduce((n,s)=>n+s.points.length,0),1371);
draw();
assert.equal(canvas.width,1443);assert.equal(canvas.height,813);
const first=coordinate(segments[0].points[0]);
assert(Math.abs(first.s)<0.00001);assert(Math.abs(first.z-2.051811)<0.00001);
for(const [line,points] of [[false,true],[false,false],[true,false],[true,true]]){
 document.getElementById('visible').checked=line;document.getElementById('dots').checked=points;
 calls.lines=0;calls.points=0;calls.colors=[];draw();
 assert.equal(calls.lines,line?1370:0);assert.equal(calls.points,points?1371:0);
 assert(calls.colors.every(color=>color==='#c026d3'));
}
document.getElementById('visible').checked=false;document.getElementById('dots').checked=false;
document.getElementById('edit').checked=true;calls.points=0;draw();assert.equal(calls.points,1371);
const initialPoint=segments[0].points[2].slice();
document.getElementById('edit').checked=true;
canvas.events.pointerdown({clientX:initialPoint[0],clientY:initialPoint[1],pointerId:1});
canvas.events.pointermove({clientX:initialPoint[0],clientY:initialPoint[1]+2});
canvas.events.pointerup({});
assert(Math.abs(segments[0].points[2][1]-initialPoint[1]-2)<0.001);
document.getElementById('reset').onclick();
assert(Math.abs(segments[0].points[2][1]-initialPoint[1])<0.001);
document.getElementById('download').onclick();
console.log('PASS: one connected polyline; 1371 points; coordinate readout; point edit; reset; CSV download callback');
`,env);
assert(globalThis.lastBlob.text.startsWith('\ufeffpolyline_id'));
assert.equal(globalThis.lastBlob.text.split('\r\n').length,1372);
console.log('PASS: UTF-8 BOM and 1371 exported CSV records');
