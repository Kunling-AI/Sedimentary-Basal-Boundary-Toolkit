from pathlib import Path
root=Path(__file__).resolve().parents[1];p=root/'outputs/sediment_bottom_app/index.html';s=p.read_text(encoding='utf-8')
old="const job=await api('/api/jobs',{method:'POST'"
# Preflight before reading/uploading selected files. The running process may be
# older than the HTML that it serves from disk.
anchor="if(!payload.use_example){if(previewNeedsCrop)"
assert anchor in s
s=s.replace(anchor,"if(!offline){const boot=await api('/api/bootstrap');checkService(boot,payload.mode);token=boot.token}if(!payload.use_example){if(previewNeedsCrop)",1)
s=s.replace("function failed(e){busy=false;$('run').disabled=false;error(e.message);status('连接或运行失败',e.message,'failed')}","function failed(e){busy=false;$('run').disabled=serviceMismatch;error(e.message);status(serviceMismatch?'本地服务需要更新':'连接或运行失败',e.message,'failed')}")
s=s.replace("const boot=await api('/api/bootstrap');token=boot.token;", "const boot=await api('/api/bootstrap');checkService(boot);token=boot.token;",1)
old="catch(e){error('请通过“启动页面.cmd”打开工作台。直接打开 HTML 文件无法运行本地提取。');status('服务未连接','请运行同目录的启动页面.cmd','failed')}"
new="catch(e){if(e.code==='service_version_mismatch'){failed(e)}else{error('本地服务未连接，请双击“打开底界提取页面.cmd”重新打开。');status('服务未连接',e.message,'failed')}}"
assert old in s;s=s.replace(old,new,1);p.write_text(s,encoding='utf-8')
