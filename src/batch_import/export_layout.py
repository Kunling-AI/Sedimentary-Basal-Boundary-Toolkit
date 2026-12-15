"""Short, evidence-based download paths; extraction storage stays untouched."""
from pathlib import Path, PurePosixPath
import copy,csv,io,json,math,re,unicodedata
from engine.geologic_stage import translate_stage
from engine.cukur_source import REFERENCE_SHA as CUKUR_SHA, RESTORATION_COPIES

LAYOUT_VERSION='author-profile-period-v3-english'
# Publication date and first author checked on this PDF's first page (2015-12).
VERIFIED_PAPERS={'129c7b95e70fa6d8b711630bea13f768df4a8d7cb3a422c428307df2f62e0ef4':'Li2015'}
CUKUR_PERIODS={
    'Fig19':['Late Cretaceous','Late Cretaceous and Late Eocene - Early Oligocene','Early Miocene','Early Miocene and Late Miocene','Late Miocene','Present'],
    'Fig20':['Late Cretaceous','Late Cretaceous and Late Eocene - Early Oligocene','Late Eocene - Early Oligocene and Early Miocene','Early Miocene','Late Miocene','Present'],
    'Fig21':['Late Cretaceous','Late Cretaceous and Late Eocene - Early Oligocene','Early Miocene','Early Miocene and Late Miocene','Late Miocene','Present']}
GEO_NAMES={'precambrian':'Precambrian','cambrian':'Cambrian','ordovician':'Ordovician','silurian':'Silurian',
           'devonian':'Devonian','carboniferous':'Carboniferous','permian':'Permian','triassic':'Triassic',
           'jurassic':'Jurassic','cretaceous':'Cretaceous','paleocene':'Paleocene','eocene':'Eocene',
           'oligocene':'Oligocene','miocene':'Miocene','pliocene':'Pliocene','pleistocene':'Pleistocene',
           'holocene':'Holocene','paleozoic':'Paleozoic','mesozoic':'Mesozoic','cenozoic':'Cenozoic',
           'paleogene':'Paleogene','neogene':'Neogene','quaternary':'Quaternary','early':'Early',
           'middle':'Middle','late':'Late','lower':'Lower','upper':'Upper','and':'and','to':'to'}
PERIOD_PREFIXES={'end':'End','before':'Before','after':'After'}


def verified_stages(pdf_sha,figure,boxes):
    """One checked six-panel column, identified by exact PDF and figure."""
    titles=CUKUR_PERIODS.get(figure)
    if pdf_sha not in RESTORATION_COPIES or not titles or len(boxes)!=6:return {}
    if any(not isinstance(b,(list,tuple)) or len(b)!=4 or any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) for v in b) or b[2]<=b[0] or b[3]<=b[1] for b in boxes):return {}
    overlap=min(b[2] for b in boxes)-max(b[0] for b in boxes)
    if overlap<min(b[2]-b[0] for b in boxes)*.6:return {}
    order=sorted(range(6),key=lambda i:boxes[i][1])
    if any(boxes[b][1]<boxes[a][3]-5 for a,b in zip(order[:-1],order[1:])):return {}
    return {index:dict(value=title,method='verified_exact_pdf_figure_six_panels',
                       source_pdf_sha256=pdf_sha,figure_id=figure,panel_rank=rank+1,panel_count=6,
                       original_panel_box_px=list(boxes[index]),period_title=title)
            for rank,(index,title) in enumerate(zip(order,titles))}


def read(path):
    try:return json.loads(Path(path).read_text(encoding='utf-8-sig'))
    except (OSError,ValueError):return {}


def component(value,fallback='待核对',limit=48):
    value=unicodedata.normalize('NFC',str(value or ''))
    value=re.sub(r'[<>:"/\\|?*\x00-\x1f]','-',value)
    value=re.sub(r'\s+',' ',value).strip(' .')[:limit].rstrip(' .')
    if not value or value in ('.','..'):return fallback
    if re.fullmatch(r'CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]',value.split('.')[0],re.I):value='_'+value
    return value


def paper_name(identity,fallback=''):
    """Prefer the existing author/year ID, then the original upload filename."""
    uploaded=re.sub(r'\.(pdf|png|jpe?g|tiff?|bmp|zip)$','',Path(str(fallback)).name,flags=re.I)
    candidates=[str(identity.get('paper_id') or ''),uploaded]
    for value in candidates:
        match=re.search(r'([A-Za-zÀ-ɏ][A-Za-zÀ-ɏ\'-]{0,23}|[\u4e00-\u9fff]{1,8})(?:[\s_,.()\-]*(?:et[\s_.]*al[\s_.]*|等)?)?[\s_,.()\-]*((?:19|20)\d{2})(?!\d)',value,re.I)
        if match:return component(match[1]+match[2],limit=32)
    value=candidates[0]
    if value and not re.search('uncertain|unknown|^paper_[a-f0-9]{6,}',value,re.I):
        return component(re.split(r'[_\s]',value)[0],limit=20)+'_年份待核对'
    return '作者年份待核对'


def period_title(value):
    raw=str(value or '').strip()
    translated=translate_stage(raw)
    if translated:return translated
    if not raw or re.search('uncertain|unknown|待核对',raw,re.I):return ''
    raw=re.sub(r'^[a-f][\s.)]+(?=[A-Za-z])','',raw,flags=re.I)
    if re.fullmatch(r'present(?:[-_ ]day)?|now|modern|现今|现代',raw,re.I):return 'Present'
    words=re.sub(r'[\u2013\u2014]','-',raw).replace('_',' ')
    words=re.sub(r'\s+',' ',words).strip()
    prefix=''
    match=re.match(r'^(end|before|after)\s+(.+)$',words)
    if match:prefix=PERIOD_PREFIXES[match[1].lower()];words=match[2]
    words=re.sub(r'\s*-\s*',' - ',words)
    tokens=re.findall(r'[A-Za-z]+|\d+(?:\.\d+)?',words)
    if tokens and all(t.lower() in GEO_NAMES for t in tokens):
        rendered=[]
        for part in words.split():
            if part=='-':rendered.append(part)
            else:rendered.append(GEO_NAMES.get(part.lower(),part))
        title=' '.join(rendered)
        return (prefix+' '+title) if prefix else title
    return component(raw,limit=72)


class ExportRegistry:
    """Allocate across all tasks, including repeated author/year publications."""
    def __init__(self):self.papers={};self.paper_used=set();self.period_used=set();self.files=set()
    def paper(self,label,identity):
        key=(label,identity)
        if key in self.papers:return self.papers[key]
        result=label;number=2
        while result.casefold() in self.paper_used:result=label+'_'+str(number);number+=1
        self.paper_used.add(result.casefold());self.papers[key]=result;return result
    def period(self,paper,profile,label,figure):
        result=label;number=2
        if (paper.casefold(),profile.casefold(),result.casefold()) in self.period_used:
            result=label+'_'+component(figure,'重复',limit=12)
        base=result
        while (paper.casefold(),profile.casefold(),result.casefold()) in self.period_used:
            result=base+'_'+str(number);number+=1
        self.period_used.add((paper.casefold(),profile.casefold(),result.casefold()));return result
    def unique(self,name):
        path=PurePosixPath(name)
        if path.is_absolute() or '..' in path.parts or any(':' in p for p in path.parts):raise ValueError('Unsafe export path.')
        result=path;number=2
        while result.as_posix().casefold() in self.files:
            result=path.with_name(path.stem+'_'+str(number)+path.suffix);number+=1
        self.files.add(result.as_posix().casefold());return result.as_posix()


class ExportLayout:
    def __init__(self,out,fallback='',registry=None,identities=None):
        self.out=Path(out);self.registry=registry or ExportRegistry();self.sections={}
        batch=read(self.out/'batch.json');listed={s.get('id',''):s for s in batch.get('sections',[])}
        directories=sorted(p for p in self.out.glob('section_*') if p.is_dir()) or [self.out]
        for source in directories:
            key='' if source==self.out else source.name;config=read(source/'job.json');spec=read(source/'point_table_export.json').get('spec',{})
            identity=dict(config.get('export_metadata',{}));identity.update(spec.get('identity',{}));identity.update((identities or {}).get(key,{}) or {})
            manual=config.get('export_metadata',{}).get('source_stage_evidence') or {}
            if manual.get('method')=='user_reviewed' and manual.get('confirmed') is True:identity['source_stage']=config['export_metadata'].get('source_stage',identity.get('source_stage'))
            prov=config.get('image_provenance',{});figure=identity.get('figure_id') or prov.get('source_figure_id') or listed.get(key,{}).get('source_figure_id','')
            self.sections[key]=dict(source=source,identity=identity,config=config,provenance=prov,figure=figure,
                raw_table=spec.get('filename',''),status=listed.get(key,{}).get('status','done' if spec else 'failed'))
        # Original figures were visually checked. Use panel order only when all
        # six fingerprint-matched panels and distinct crop positions are present.
        for figure in CUKUR_PERIODS:
            group=[s for s in self.sections.values() if s['figure']==figure and s['provenance'].get('source_pdf_sha256') in RESTORATION_COPIES]
            hashes={s['provenance']['source_pdf_sha256'] for s in group}
            if len(hashes)!=1:continue
            positions=[s['provenance'].get('panel_crop_in_figure_px',[]) for s in group]
            for index,decision in verified_stages(hashes.pop(),figure,positions).items():
                item=group[index];manual=item['config'].get('export_metadata',{}).get('source_stage_evidence') or {}
                if manual.get('method')=='user_reviewed' and manual.get('confirmed') is True:continue
                item.update(period=decision['period_title'],period_basis=decision['method'],source_stage_evidence=decision)
        root=read(self.out/'job.json');context=read(self.out/'paper_context.json')
        for key,item in self.sections.items():
            identity=item['identity'];config=item['config'];prov=item['provenance']
            fingerprint=prov.get('source_pdf_sha256') or context.get('source_pdf_sha256') or str(root.get('pdf') or config.get('pdf') or fallback or self.out)
            label=VERIFIED_PAPERS.get(fingerprint) or paper_name(identity,fallback)
            if '待核对' in label:
                metadata=context.get('metadata',{});author=str(metadata.get('Author') or metadata.get('/Author') or '').split(',')[0].split(';')[0].strip()
                subject=str(metadata.get('Subject') or metadata.get('/Subject') or '')
                year=re.search(r'\b((?:19|20)\d{2})\b',subject)
                if author and year and author.casefold() not in ('cnki','elsevier','springer'):
                    label=paper_name({'paper_id':author.split()[-1]+year[1]})
            item['paper']=self.registry.paper(label,fingerprint)
            profile=str(identity.get('profile_id') or '')
            item['profile']=component(profile if profile and not re.search('uncertain|unknown',profile,re.I) else '剖面待核对')
            if not item.get('period'):
                title=period_title(identity.get('source_stage'))
                if title:item.update(period=title,period_basis='source_stage')
                else:
                    original=config.get('restoration_stage') or config.get('automatic_calibration',{}).get('stage_label_ocr','')
                    title=period_title(original)
                    item.update(period=(title+'(待核对)') if title else '时期待核对',period_basis='original_label_requires_review')
            item['period']=self.registry.period(item['paper'],item['profile'],component(item['period'],limit=72),item['figure'])
            item['prefix']=PurePosixPath(item['paper'],item['profile'],item['period']).as_posix()
    def section(self,key):return self.sections[key if key!='root' else '']
    def path(self,key,name):return self.section(key)['prefix']+'/'+name
    def write(self,archive,source,name):
        target=self.registry.unique(name);archive.write(source,target);return target
    def text(self,archive,name,value):
        target=self.registry.unique(name);archive.writestr(target,value);return target
    def write_index(self,archive,keys=None):
        by_paper={}
        for key,item in self.sections.items():
            if keys is not None and key not in keys:continue
            by_paper.setdefault(item['paper'],[]).append(dict(section_id=key or 'root',profile_id=item['profile'],period=item['period'],status=item['status'],period_basis=item['period_basis'],directory=item['prefix'],original_table=item['raw_table']))
        for paper,rows in by_paper.items():
            stream=io.StringIO(newline='');writer=csv.DictWriter(stream,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
            self.text(archive,paper+'/导出目录.csv','\ufeff'+stream.getvalue())
    def write_joint(self,archive,folder,manifest):
        exported=copy.deepcopy(manifest);exported['export_layout']=LAYOUT_VERSION
        path_map={};count=0
        for item in exported['tables']:
            key=item['section_id'];old=item['archive_path'];path_map[old]=self.write(archive,folder/old,self.path(key,'点表.csv'));count+=1
            item['source_archive_path']=old;item['archive_path']=path_map[old]
            item['postprocessing_files']=[self.write(archive,folder/name,self.path(key,'postprocess/'+PurePosixPath(name).name)) for name in item.get('postprocessing_files',[])]
            record=item.get('navigation_record_id')
            if record:
                for name in manifest.get('navigation_files',[]):
                    if PurePosixPath(name).parts[1]==record:path_map[name]=self.write(archive,folder/name,self.path(key,'navigation/'+PurePosixPath(name).name))
        for name in manifest.get('analysis_files',[]):
            key=PurePosixPath(name).parts[0] if PurePosixPath(name).parts[0] in self.sections else ''
            path_map[name]=self.write(archive,folder/name,self.path(key,'navigation_analysis.json'))
        exported['navigation_files']=[path_map[n] for n in manifest.get('navigation_files',[]) if n in path_map]
        exported['analysis_files']=[path_map[n] for n in manifest.get('analysis_files',[]) if n in path_map]
        paper=next(iter(self.sections.values()))['paper']
        self.write(archive,folder/'profile_navigation.csv',paper+'/测线路线.csv')
        self.text(archive,paper+'/点表索引.json',json.dumps(exported,ensure_ascii=False,indent=2));self.write_index(archive)
        return count
    def write_section(self,archive,folder,item):
        key=item['section_id'];mapping={};count=0
        for name in item['files']:
            if name=='profile_record.json':continue
            renamed='点表.csv' if name==item.get('joint_table') else '原始点表.csv' if name==item.get('point_table') else name
            mapping[name]=self.write(archive,folder/name,self.path(key,renamed));count+=1
        record=copy.deepcopy(item);record['export_directory']=self.section(key)['prefix'];record['export_period']=self.section(key)['period'];record['export_files']=mapping
        record['source_files']=record['files'];prefix=record['export_directory']+'/'
        record['files']=[name.removeprefix(prefix) for name in mapping.values()]+['profile_record.json']
        for field in ('point_table','joint_table'):
            if record.get(field) in mapping:record[field]=mapping[record[field]].removeprefix(prefix)
        self.text(archive,self.path(key,'profile_record.json'),json.dumps(record,ensure_ascii=False,indent=2))
        return count+1
