// Deterministic checks of the local review page's event and CSV logic.
// This does not claim that an actual browser UI was visually tested.
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const source=fs.readFileSync('work/review_check.js','utf8');
const elements={};
for(const id of ['visible','alpha','zoom','dots','edit','reset','download','readout']){
  elements[id]={checked: ['visible'].includes(id),value: id==='alpha'?'0.95':'1',
    events:{},addEventListener(k,f){this.events[k]=f;}};
}
const context={drawImage(){},beginPath(){},lineTo(){},moveTo(){},stroke(){},arc(){},fill(){}};
const canvas={events:{},style:{},getContext(){return context;},
  addEventListener(k,f){this.events[k]=f;},getBoundingClientRect(){return {left:0,top:0,width:1443,height:813};},setPointerCapture(){}};
elements.canvas=canvas;
class FakeImage{constructor(){this.width=1443;this.height=813;}}
class FakeBlob{constructor(chunks,opts){this.text=chunks.join('');globalThis.lastBlob=this;}}
const env={Image:FakeImage,document:{getElementById:id=>elements[id],createElement:()=>({click(){}})},
  Blob:FakeBlob,URL:{createObjectURL:()=>'',revokeObjectURL(){}},setTimeout:f=>f(),assert,console};
vm.runInNewContext(source+`
assert.equal(segments.length,1);
assert.equal(segments.reduce((n,s)=>n+s.points.length,0),1170);
draw();
assert.equal(canvas.width,1443);assert.equal(canvas.height,813);
const first=coordinate(segments[0].points[0]);
assert(Math.abs(first.s)<0.00001);assert(Math.abs(first.z-2.051811)<0.00001);
const initialPoint=segments[0].points[2].slice();
document.getElementById('edit').checked=true;
canvas.events.pointerdown({clientX:initialPoint[0],clientY:initialPoint[1],pointerId:1});
canvas.events.pointermove({clientX:initialPoint[0],clientY:initialPoint[1]+2});
canvas.events.pointerup({});
assert(Math.abs(segments[0].points[2][1]-initialPoint[1]-2)<0.001);
document.getElementById('reset').onclick();
assert(Math.abs(segments[0].points[2][1]-initialPoint[1])<0.001);
document.getElementById('download').onclick();
console.log('PASS: one connected polyline; 1170 points; coordinate readout; point edit; reset; CSV download callback');
`,env);
assert(globalThis.lastBlob.text.startsWith('\ufeffpolyline_id'));
assert.equal(globalThis.lastBlob.text.split('\r\n').length,1171);
console.log('PASS: UTF-8 BOM and 1170 exported CSV records');
