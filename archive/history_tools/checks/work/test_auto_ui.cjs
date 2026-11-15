const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path');
const root=path.resolve(__dirname,'..'),page=fs.readFileSync(root+'/outputs/sediment_bottom_app/index.html','utf8'),script=page.split('<script>')[1].split('</script>')[0];
const batch=JSON.parse(fs.readFileSync(root+'/outputs/automatic_paper_example/batch.json','utf8'));
const nodes=JSON.parse(fs.readFileSync(root+'/outputs/automatic_paper_example/section_01/graph.json','utf8'));
const ctx=new Proxy({},{get:(o,k)=>o[k]||(()=>{})});
class Element{constructor(id){this.id=id;this.style={};this.hidden=false;this.checked=false;this.files=[];this._value='';this.children=[];this.classList={toggle(){}};this.previousElementSibling={textContent:id}}
set value(v){this._value=String(v)}get value(){return this._value}getContext(){return ctx}getBoundingClientRect(){return {left:0,top:0,width:790,height:520}}appendChild(x){this.children.push(x)}replaceChildren(){this.children=[]}toDataURL(){return 'data:image/png;base64,Y3JvcA=='} }
const elements={};for(const m of page.matchAll(/id="([^"]+)"/g))elements[m[1]]=new Element(m[1]);for(const m of page.matchAll(/id="([^"]+)"[^>]*\bvalue="([^"]*)"/g))elements[m[1]].value=m[2];
elements.inputType.value='auto-paper';elements.showLine.checked=true;
class PreviewImage{constructor(){this.width=0}set src(v){this.width=790;this.height=520;queueMicrotask(()=>this.onload())}}
class FileReader{readAsDataURL(file){this.result='data:application/octet-stream;base64,'+file.data;queueMicrotask(()=>this.onload())}}
let submitted;const requests=[];
const fetch=async(url,options)=>{requests.push(url);let value;
if(url==='/api/bootstrap')value={app:'sediment-bottom-local',app_build:page.match(/CLIENT_APP_BUILD='([^']+)'/)[1],engine_version:'all-intersections-validated-nearest-v3',supported_modes:['yu-fig9e','auto-paper','auto-raster'],token:'test',example_available:true,existing_example:null};
else if(url==='/api/jobs'&&options){submitted=JSON.parse(options.body);value={id:'batch',status:'running'}}
else if(url==='/api/jobs/batch')value={...batch,id:'batch',status:'done',files:['result.zip']};
else if(url.endsWith('/graph.json'))value=nodes;else throw Error(url);
return {ok:true,json:async()=>value}};
const env={window:{},document:{getElementById:id=>elements[id],createElement:tag=>new Element(tag)},Image:PreviewImage,FileReader,location:{protocol:'http:'},fetch,setTimeout,queueMicrotask,URL:{createObjectURL:()=>'',revokeObjectURL(){}},console,Math,JSON,Number,Error,Promise};
vm.createContext(env);
(async()=>{await vm.runInContext(script,env);await new Promise(r=>setTimeout(r,0));
assert.equal(elements.advancedParameters.hidden,true);assert(!elements.sedimentRow&&!elements.maskRow&&!elements.candidateRow);assert.deepEqual([...page.matchAll(/<option value="([^"]+)"/g)].map(m=>m[1]),['auto-paper','auto-raster']);assert.equal(elements.pdfControls.hidden,true);
elements.pdf.files=[{name:'paper.pdf',data:'cGRm'}];elements.imageFile.files=[{name:'figure.png',data:'aW1hZ2U='}];
await elements.run.onclick();assert(submitted);assert.equal(submitted.mode,'auto-paper');assert.deepEqual(Object.keys(submitted.files).sort(),['image','pdf']);assert(!submitted.settings.roi_px&&!submitted.settings.calibration);
assert.equal(elements.batchResults.hidden,false);assert(elements.batchResults.children[0].textContent.includes('6'));
assert(elements.batchResults.children.some(e=>e.textContent==='下载各剖面点坐标表'&&e.href.endsWith('/point_tables.zip?download=1')));
assert(elements.downloads.innerHTML.includes(batch.sections[0].summary.point_table.filename));
assert(requests.includes('/results/batch/section_01/graph.json'));elements.openReview.onclick();assert.equal(elements.reviewFrame.src,'/results/batch/section_01/bottom_review.html');
await elements.batchResults.children[2].onclick();assert(requests.includes('/results/batch/section_02/graph.json'));
console.log('PASS v3 UI: only PDF and image required; advanced fields hidden; batch result tabs, section review and whole ZIP available.');
})().catch(e=>{console.error(e);process.exitCode=1});
