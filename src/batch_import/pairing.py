"""Conservative PDF/image pairing; never resolve an ambiguous match by order."""
from pathlib import PurePosixPath
import re,unicodedata
def stem(path):
    return unicodedata.normalize('NFKC',PurePosixPath(path).stem).casefold().strip()
def prefixed(image,pdf):
    a,b=stem(image),stem(pdf)
    if a==b:return True
    if not a.startswith(b):return False
    tail=a[len(b):]
    return bool(tail and (tail[0] in '_- .（(' or re.match(r'^(fig(?:ure)?|图)\D*\d',tail)))
def choose(image,pdfs):
    exact=[p for p in pdfs if stem(p['relative_path'])==stem(image['relative_path'])]
    if len(exact)==1:return exact[0]['id'],'文件主名一致'
    parent=PurePosixPath(image['relative_path']).parent
    for folder in (parent,*parent.parents):
        local=[p for p in pdfs if PurePosixPath(p['relative_path']).parent==folder]
        if local:
            candidates=[p for p in local if prefixed(image['relative_path'],p['relative_path'])]
            if len(candidates)==1:return candidates[0]['id'],'同目录文件名对应'
            if len(local)==1:return local[0]['id'],'最近同目录 / 上级目录的唯一论文'
            return None,'同目录存在多份论文，请选择对应 PDF'
    candidates=[p for p in pdfs if prefixed(image['relative_path'],p['relative_path'])]
    if len(candidates)==1:return candidates[0]['id'],'文件名对应'
    if len(pdfs)==1:return pdfs[0]['id'],'本批次唯一论文'
    return None,'未找到唯一对应论文，请选择 PDF'
def make_tasks(assets,mode):
    pdfs=[a for a in assets if a['kind']=='pdf' and a['state']=='ready'];rows=[]
    if mode=='auto-pdf':
        return [{'id':'t_'+p['id'][2:],'image_id':None,'pdf_id':p['id'],'mode':mode,
                 'selected':True,'pair_reason':'仅论文PDF：自动查找恢复剖面图，无需额外图片',
                 'status':'ready','message':'','attempt':0,'job_id':None} for p in pdfs]
    for image in assets:
        if image['kind']!='image' or image['state']!='ready':continue
        pdf,reason=choose(image,pdfs)
        rows.append({'id':'t_'+image['id'][2:],'image_id':image['id'],'pdf_id':pdf,'mode':mode,
                     'selected':bool(pdf) or mode=='auto-raster','pair_reason':reason,
                     'status':'ready','message':'','attempt':0,'job_id':None})
    return rows
