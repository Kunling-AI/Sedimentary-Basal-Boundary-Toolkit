from pathlib import Path
root=Path(__file__).resolve().parents[1]/'沉积底界工具合集'
path=root/'src/app.py';s=path.read_text(encoding='utf-8-sig')
s=s.replace('import mimetypes','import mimetypes\nimport html')
s=s.replace("import point_table\n", "import point_table\nsys.path.insert(0,str(ROOT))\nfrom model_api.config import ModelSettings\nfrom model_api.providers import PROVIDERS\nfrom model_api.client import respond, stamp\n")
s=s.replace("self.token=secrets.token_urlsafe(24); self.jobs={}; self.lock=threading.Lock()",
"""self.token=secrets.token_urlsafe(24); self.jobs={}; self.lock=threading.Lock()
        self.model_api=ModelSettings(self.data/'private/model_api.json')
        self.model_lock=threading.Lock()""")
marker='    def upload(self,directory,key,item):'
s=s.replace(marker,'''    def model_request(self,payload,test=False):
        if not self.model_lock.acquire(blocking=False):
            raise ValueError('已有一个模型请求正在进行，请等待完成后再试。')
        settings=None
        try:
            settings,key=self.model_api.credentials()
            result=respond(settings,key,'请只回复：连接成功。' if test else payload.get('prompt',''),
                           None if test else payload.get('image'))
            self.model_api.mark('ok','文本调用成功；图像能力需用支持视觉的模型另行试用。',stamp(),settings)
            return dict(result,settings=self.model_api.public())
        except ValueError as error:
            if settings is not None:self.model_api.mark('error',str(error),stamp(),settings)
            raise
        finally:
            self.model_lock.release()

'''+marker)
s=s.replace("if path=='/': return self.file(ROOT/'index.html')",'''if path=='/': return self.file(ROOT/'web/hub.html')
        if path in ('/extract','/extract/'):return self.file(ROOT/'index.html')
        if path=='/model-api':return self.file(ROOT/'web/model_api.html')
        assets={'/assets/toolkit.css':'toolkit.css','/assets/hub.js':'hub.js','/assets/model-api.js':'model_api.js'}
        if path in assets:return self.file(ROOT/'web'/assets[path])
        if path=='/api/toolkit':return self.reply(read_json(PROJECT_ROOT/'config/tool_catalog.json'))
        if path=='/api/model/providers':return self.reply({'providers':PROVIDERS})
        if path=='/api/model/settings':
            if self.headers.get('X-App-Token')!=self.state.token:
                return self.reply({'error':'请从工具合集页面读取配置。'},403)
            return self.reply(self.state.model_api.public())
        if path.startswith('/view/'):
            relative=path[len('/view/'):]
            catalog=read_json(PROJECT_ROOT/'config/tool_catalog.json')
            allowed=set(catalog['readable_files'])
            target=(PROJECT_ROOT/relative).resolve()
            if relative not in allowed or not target.is_relative_to(PROJECT_ROOT) or not target.is_file():
                return self.reply({'error':'此文件不在公开阅读清单中。'},404)
            source=html.escape(target.read_text(encoding='utf-8-sig'))
            title=html.escape(relative)
            page=('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
                  '<link rel="stylesheet" href="/assets/toolkit.css"><title>'+title+'</title><body>'
                  '<main class="shell"><nav><a href="/">工具总览</a><a href="/extract">底界提取</a>'
                  '<a href="/model-api">模型 API</a></nav><h1>'+title+'</h1><pre class="source">'+source+'</pre></main></body></html>')
            raw=page.encode('utf-8');self.send_response(200)
            self.send_header('Content-Type','text/html; charset=utf-8');self.send_header('Content-Length',str(len(raw)))
            self.send_header('X-Content-Type-Options','nosniff');self.send_header('Cache-Control','no-store')
            self.end_headers();self.wfile.write(raw);return''')
s=s.replace("'app_build':APP_BUILD,","'app_build':APP_BUILD,\n                              'toolkit':True,'project_root':str(PROJECT_ROOT),\n                              'model_api':self.state.model_api.public(),")
s=s.replace("if self.path not in ('/api/jobs','/api/pdf-preview'): return self.reply({'error':'地址不存在'},404)",
"""model_routes=('/api/model/settings','/api/model/test','/api/model/message','/api/model/clear')
        if self.path not in ('/api/jobs','/api/pdf-preview')+model_routes:return self.reply({'error':'地址不存在'},404)""")
s=s.replace("if not 0<length<110*1024*1024: raise ValueError('输入文件总量过大或为空。')",
"""limit=16*1024*1024 if self.path in model_routes else 110*1024*1024
            if not 0<length<limit:raise ValueError('输入总量过大或为空。')""")
s=s.replace("payload=json.loads(self.rfile.read(length))\n            if self.path=='/api/pdf-preview':",
"""payload=json.loads(self.rfile.read(length))
            if not isinstance(payload,dict):raise ValueError('请求内容必须是 JSON 对象。')
            if self.path=='/api/model/settings':return self.reply(self.state.model_api.save(payload))
            if self.path=='/api/model/clear':return self.reply(self.state.model_api.clear())
            if self.path in ('/api/model/test','/api/model/message'):
                return self.reply(self.state.model_request(payload,test=self.path.endswith('/test')))
            if self.path=='/api/pdf-preview':""")
s=s.replace("parser.add_argument('--port',type=int,default=8877)","parser.add_argument('--port',type=int,default=8892)")
path.write_text(s,encoding='utf-8')
path=root/'src/index.html';s=path.read_text(encoding='utf-8-sig')
s=s.replace('<header><div class="mark">','<nav style="padding:10px 30px;background:#18363f;display:flex;gap:24px"><a style="color:white" href="/">工具总览</a><a style="color:white" href="/extract">底界提取</a><a style="color:white" href="/model-api">模型 API 设置</a></nav><header><div class="mark">')
s=s.replace('打开底界提取页面.cmd','打开工具合集.cmd').replace('启动页面.cmd','打开工具合集.cmd')
s=s.replace('src="example-data.js"','src="/example-data.js"')
path.write_text(s,encoding='utf-8')
# Keep the known app identity while assigning a separate build and port.
(root/'打开工具合集.cmd').write_text('@echo off\r\npowershell.exe -NoProfile -ExecutionPolicy Bypass -File \"%~dp0start.ps1\"\r\n',encoding='ascii')
print('Integrated toolkit navigation, optional model settings and server-side calls.')

