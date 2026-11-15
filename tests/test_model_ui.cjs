const fs = require('fs'), path = require('path'), vm = require('vm'), assert = require('assert');
const root = path.resolve(__dirname, '..');
class Element {
  constructor(id) { this.id=id;this.value='';this.textContent='';this.children=[];this.handlers={};this.hidden=false;this.checked=false;this.disabled=false;this.files=[]; }
  addEventListener(name,fn){this.handlers[name]=fn}
  appendChild(child){this.children.push(child)}
  append(...items){this.children.push(...items)}
  replaceChildren(){this.children=[]}
}
const tick=()=>new Promise(resolve=>setImmediate(resolve));
function elementsFor(file) {
  const text=fs.readFileSync(file,'utf8'), elements={};
  for(const hit of text.matchAll(/id="([^"]+)"/g))elements[hit[1]]=new Element(hit[1]);
  return elements;
}
(async()=>{
  const elements=elementsFor(root+'/src/web/model_api.html');
  let stored={provider:'qwen',base_url:'https://example.com/v1',model:'',protocol:'chat_completions',timeout_seconds:60,max_output_tokens:1024,has_key:false,remember_key:false,can_remember_key:true,connection:{state:'unconfigured',message:'未配置'}};
  const providers=[{id:'qwen',name:'千问',base_url:'https://example.com/v1',model:'test-model',protocol:'chat_completions',docs:'https://example.com/docs',note:'示例'},{id:'custom',name:'自定义',base_url:'',model:'',protocol:'chat_completions',docs:'',note:''}];
  const calls=[];let failTest=false;
  const fetch=async(url,options={})=>{
    const body=options.body?JSON.parse(options.body):undefined;calls.push({url,body,headers:options.headers});
    let value;
    if(url==='/api/bootstrap')value={token:'local-test-token'};
    else if(url==='/api/model/providers')value={providers};
    else if(url==='/api/model/settings'&&!body)value=stored;
    else if(url==='/api/model/settings'){
      assert.equal(options.headers['X-App-Token'],'local-test-token');
      stored={...stored,...body,has_key:!!body.api_key||stored.has_key,connection:{state:'untested',message:'已保存'}};
      delete stored.api_key;value=stored;
    }else if(url==='/api/model/test'||url==='/api/model/message'){
      if(failTest)return {ok:false,json:async()=>({error:'API 返回 HTTP 401：密钥无效。'})};
      stored={...stored,connection:{state:'ok',message:'调用成功'}};
      value={answer:'测试回答',model:'test-model',elapsed_ms:42,usage:{total_tokens:10},settings:stored};
    }else if(url==='/api/model/clear'){stored={...stored,has_key:false,remember_key:false,connection:{state:'unconfigured',message:'已清除'}};value=stored;}
    else throw Error(url);
    return {ok:true,json:async()=>JSON.parse(JSON.stringify(value))};
  };
  class FileReader{readAsDataURL(file){this.result='data:image/png;base64,'+file.data;queueMicrotask(()=>this.onload())}}
  const context={document:{getElementById:id=>elements[id],createElement:tag=>new Element(tag)},fetch,FileReader,JSON,Number,String,Error,Promise,console};
  vm.createContext(context);vm.runInContext(fs.readFileSync(root+'/src/web/model_api.js','utf8'),context);await tick();await tick();
  assert.equal(elements.provider.children.length,2);assert(!calls.some(c=>c.body));
  assert(elements.connectionLabel.textContent.includes('未配置'));
  elements.apiKey.value='ui-test-only';elements.model.value='test-model';
  elements.settingsForm.handlers.submit({preventDefault(){}});await tick();await tick();
  assert.equal(elements.apiKey.value,'');assert.equal(calls.filter(c=>c.url==='/api/model/settings'&&c.body).length,1);
  assert(!calls.some(c=>c.url==='/api/model/test'));assert(!stored.api_key);
  await elements.testConnection.handlers.click();await tick();
  assert(calls.some(c=>c.url==='/api/model/test'&&Object.keys(c.body).length===0));
  assert.equal(elements.trialOutput.textContent,'测试回答');
  elements.trialPrompt.value='解释这张图';elements.trialImage.files=[{name:'tiny.png',size:4,data:'dGVzdA=='}];
  await elements.sendTrial.handlers.click();await tick();
  const message=calls.find(c=>c.url==='/api/model/message');assert.equal(message.body.prompt,'解释这张图');assert.equal(message.body.image.data,'dGVzdA==');
  assert(!('api_key' in message.body));assert.equal(elements.apiKey.value,'');
  failTest=true;await elements.testConnection.handlers.click();await tick();
  assert(elements.connectionDetail.textContent.includes('401'));assert(!elements.testConnection.disabled);
  await elements.clearSettings.handlers.click();await tick();assert(elements.keyStatus.textContent.includes('尚未保存'));
  elements.provider.value='custom';elements.provider.handlers.change();assert.equal(elements.baseUrl.value,'');assert.equal(elements.apiKey.value,'');
  // Read the actual functional catalog through the navigation script.
  const hubElements=elementsFor(root+'/src/web/hub.html');
  const catalog=JSON.parse(fs.readFileSync(root+'/config/tool_catalog.json','utf8'));
  const hubContext={document:{getElementById:id=>hubElements[id],createElement:tag=>new Element(tag)},fetch:async url=>({ok:true,json:async()=>url==='/api/toolkit'?catalog:{project_root:'test-root',model_api:{has_key:false,connection:{state:'unconfigured'}}}}),Promise,Error,console};
  vm.createContext(hubContext);vm.runInContext(fs.readFileSync(root+'/src/web/hub.js','utf8'),hubContext);await tick();await tick();
  assert.equal(hubElements.toolGroups.children.length,10);assert.equal(hubElements.toolCount.textContent,catalog.groups.reduce((n,g)=>n+g.tools.length,0));
  hubElements.toolSearch.value='断层';hubElements.toolSearch.handlers.input();assert(hubElements.toolGroups.children.length>0&&hubElements.toolGroups.children.length<10);
  hubElements.toolSearch.value='no-such-tool';hubElements.toolSearch.handlers.input();assert.equal(hubElements.noTools.hidden,false);
  console.log('PASS model UI: no automatic model calls, save/test/image/clear/error controls, no key in trial payload, catalog search.');
})().catch(error=>{console.error(error);process.exitCode=1});
