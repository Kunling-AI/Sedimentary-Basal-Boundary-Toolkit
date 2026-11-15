const fs=require('fs'),vm=require('vm'),assert=require('assert');
const page=fs.readFileSync('outputs/sediment_bottom_app/index.html','utf8'),script=page.split('<script>')[1].split('</script>')[0];
const current={app:'sediment-bottom-local',app_build:page.match(/CLIENT_APP_BUILD='([^']+)'/)[1],engine_version:'all-intersections-validated-nearest-v3',supported_modes:['yu-fig9e','auto-paper','auto-raster'],token:'test',example_available:true};
const old={app:'sediment-bottom-local',engine_version:'all-intersections-validated-nearest-v2',token:'test',example_available:true};
async function check(initial,flip){
 const elements={},requests=[];let boot=initial,readCount=0;
 const ctx=new Proxy({},{get:()=>()=>{}});
 for(const m of page.matchAll(/id="([^"]+)"/g))elements[m[1]]={style:{},hidden:false,value:'',files:[],checked:false,classList:{toggle(){}},getContext:()=>ctx};
 for(const m of page.matchAll(/id="([^"]+)"[^>]*\bvalue="([^"]*)"/g))elements[m[1]].value=m[2];elements.inputType.value='auto-paper';
 class Image{};class FileReader{readAsDataURL(){readCount++;throw Error('No files should be read')}};
 const env={Image,FileReader,document:{getElementById:id=>elements[id]},window:{},location:{protocol:'http:'},setTimeout,console,
 fetch:async(url,options)=>{requests.push({url,options});assert.equal(url,'/api/bootstrap');return {ok:true,json:async()=>boot}}};
 vm.createContext(env);await vm.runInContext(script,env);
 if(flip){assert(!elements.run.disabled);boot=old}else{assert(elements.run.disabled);assert.equal(elements.serviceNotice.hidden,false);assert(elements.serviceNotice.textContent.includes('旧版'));assert(!elements.error.textContent.includes('HTML'))}
 const pdf={name:'paper.pdf'},image={name:'profile.jpg'};elements.pdf.files=[pdf];elements.imageFile.files=[image];
 await elements.run.onclick();assert.equal(readCount,0);assert(elements.run.disabled);assert.equal(elements.serviceNotice.hidden,false);
 assert(!requests.some(r=>r.options?.method==='POST'));assert.strictEqual(elements.pdf.files[0],pdf);assert.strictEqual(elements.imageFile.files[0],image);
}
(async()=>{await check(old);await check({...current,app_build:'older-build'});await check(current,true);await check({...current,supported_modes:['yu-fig9e']},true);console.log('PASS: old v2, outdated app build and service restart are detected before file reads or POST; selected files remain untouched.');})().catch(e=>{console.error(e);process.exitCode=1});
