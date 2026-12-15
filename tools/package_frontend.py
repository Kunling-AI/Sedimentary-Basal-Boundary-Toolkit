"""Rebuild the frontend handoff from current backend-served source files."""
from pathlib import Path
import hashlib,json,zipfile
ROOT=Path(__file__).resolve().parents[1]

def package():
    application=json.loads((ROOT/'config/application.json').read_text(encoding='utf-8'));base='http://127.0.0.1:'+str(application['default_port'])
    destination=ROOT.parent/'沉积底界前端_交付';destination.mkdir(exist_ok=True)
    mapping={'site/index.html':'src/web/hub.html','site/extract/index.html':'src/web/batch.html','site/profiles/index.html':'src/web/profiles.html','site/model-api/index.html':'src/web/model_api.html'}
    for output,source in [('toolkit.css','toolkit.css'),('hub.js','hub.js'),('batch.js','batch.js'),('model-api.js','model_api.js'),('chart-map.js','chart_map.js'),('geolocation.js','geolocation.js'),('geolocation.css','geolocation.css'),('route-binding.js','route_binding.js'),('route-measurement.js','route_measurement.js'),('point-editor.js','point_editor.js'),('postprocess.js','postprocess.js'),('profiles.js','profiles.js'),('profiles.css','profiles.css')]:mapping['site/assets/'+output]='src/web/'+source
    for output,source in mapping.items():
        target=destination/output;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes((ROOT/source).read_bytes())
    # Overwrite the obsolete standalone entry with a compatibility page; keep the old filename harmless.
    retired=destination/'site/single/index.html';retired.parent.mkdir(exist_ok=True);retired.write_text('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>入口已调整</title><h1>已改为按剖面查看结果</h1><p>独立单图核对已移除。</p><a href="/extract">进入批量提取</a></html>',encoding='utf-8')
    (destination/'README.md').write_text("""# 沉积底界前端交付

版本：20261113-focused-workspace-v41。

这份目录包含当前网页源码，需要配套Python后台，不能直接双击site下HTML完成提取。

在沉积底界工具合集中双击“打开工具合集.cmd”，当前运行链接为 http://127.0.0.1:8893/extract ，以启动器实际打开的地址为准。

- /extract：批量论文、文件夹或ZIP输入，任务内点击“按剖面查看结果”。
- /profiles?job=<任务编号>：每条剖面/阶段独立记录、点表、导航与原图/点连线对比。
- 起点查证随提取自动执行；独立/geolocation界面已移除。
- 结果按时间型TWT、距离型及待确认分组；全部点和连接可在逐剖面页面手动修改、删除并保存；删除可撤销，剩余点编号保持；时间型可在提取后导入层速度CSV转深度，起点/拐点坐标经对应关系核对写入相应点行。
- /model-api：可选模型设置。

独立“单图核对”模块已移除；site/single/index.html只保留入口调整提示，不再含上传和核对功能。

对比页可分别开关青色线、紫红点与红色待确认连线，并同步放大。各剖面可单独下载ZIP、最终17列CSV及上下对比PNG；薄层保护和左右边框核查随提取执行，旧任务可点击「重新计算」重新提取；自动查证状态和原因写入notes。未成功剖面保留原因和原图。

数据保存于后台的 runtime/profile_results/<job>/<版本>/<section>/。API密钥、用户论文与运行记录不包含在前端ZIP中。

对比只能帮助人工检查，不能证明地质解释与标定无误。原始提取表与应用后处理的最终表均为17列。depth_method、twt_ms位于depth_km之前；TWT未经速度换算时深度留空，无可靠横向尺度时chainage_km留空。

修改页面后运行 tools/package_frontend.py 可从src/web重新生成本交付目录和“沉积底界前端_源码.zip”。
""".replace('http://127.0.0.1:8893',base),encoding='utf-8')
    (destination/'开始使用.html').write_text(('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>打开沉积底界工具</title><h1>沉积底界提取工具</h1><p>先运行配套合集中的“打开工具合集.cmd”，再访问它打开的地址。</p><a href="http://127.0.0.1:8893/extract">打开当前批量提取网页</a><p>任务完成后点击“按剖面查看结果”。独立单图核对已移除。</p></html>').replace('http://127.0.0.1:8893',base),encoding='utf-8')
    geo=destination/'site/geolocation/index.html';geo.parent.mkdir(exist_ok=True);geo.write_text('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>起点定位已并入提取</title><p>测线起点会在提取过程中自动查证，并写入最终点表。无需单独定位。</p><a href="/extract">进入批量提取</a></html>',encoding='utf-8')
    files=[]
    for file in sorted(destination.rglob('*')):
        if file.is_file() and file.name!='frontend_manifest.json':
            relative=file.relative_to(destination).as_posix();files.append(dict(path=relative,bytes=file.stat().st_size,sha256=hashlib.sha256(file.read_bytes()).hexdigest(),source=mapping.get(relative)))
    build=json.loads((ROOT/'config/application.json').read_text('utf-8'))['app_build']
    (destination/'frontend_manifest.json').write_text(json.dumps(dict(schema='sediment-frontend-delivery-v1',build=build,requires_backend=True,files=files),ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    target=ROOT.parent/'沉积底界前端_源码.zip';temp=target.with_suffix('.partial')
    with zipfile.ZipFile(temp,'w',zipfile.ZIP_DEFLATED) as archive:
        for file in sorted(destination.rglob('*')):
            if file.is_file():archive.write(file,'沉积底界前端/'+file.relative_to(destination).as_posix())
    with zipfile.ZipFile(temp) as archive:assert archive.testzip() is None
    temp.replace(target);return dict(build=build,files=len(files),archive=str(target))

if __name__=='__main__':print(json.dumps(package(),ensure_ascii=False))
