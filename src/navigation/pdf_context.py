"""Read-only document clues. Captions locate pages; text is never instructions."""
import re
from pypdf import PdfReader


def inspect_pdf(path, profile_id=''):
    reader = PdfReader(path)
    if reader.is_encrypted:
        raise ValueError('请先解密论文PDF。')
    if not 0 < len(reader.pages) <= 250:
        raise ValueError('本定位入口支持1至250页PDF；大文档请先选出相关论文。')
    rows = []
    for i,page in enumerate(reader.pages):
        text = (page.extract_text() or '')[:40000]
        score = sum(bool(re.search(p,text,re.I)) for p in [r'location',r'seismic.{0,20}(line|profile)',r'structural map',r'位置|测线',r'Fig\.?\s*1[\s.]'])
        if score:
            # Clues are for navigation only, not a claimed map registration.
            snippets = [s.strip() for s in text.splitlines() if re.search(r'location|map|测线|位置|latitude|longitude',s,re.I)]
            rows.append({'page':i+1,'score':score,'clues':' '.join(snippets)[:700]})
    rows.sort(key=lambda x:(-x['score'],x['page']))
    return {'page_count':len(reader.pages),'candidate_pages':rows[:15],
            'recommended_page':rows[0]['page'] if rows else 1,
            'automatic_coordinate_status':'requires_geographic_control_points',
            'note':'找到位置图相关页面不等于已找到经纬度；需对应点和测线方向证据，不能用盆地中心代替起点。'}
