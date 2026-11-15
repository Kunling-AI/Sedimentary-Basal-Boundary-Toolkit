"""Audited reference priority and eligibility; metadata alone never validates a map."""
import re

VERSION='reference-priority-v1'


def select_references(map_caption, bibliography, candidates):
    cited = re.findall(r'\b([A-Z][a-z]+)\s+et\s+al\.?\s*\(?((?:19|20)\d{2})', map_caption)
    searches=[]
    for author,year in dict.fromkeys(cited):
        # A DOI is only attached when author, year and DOI occur in the same
        # bibliography entry. Never borrow the next entry's identifier.
        entries=re.split(r'\n(?=[A-Z][a-z]+,)',bibliography)
        entry=next((s for s in entries if re.match(re.escape(author)+r',',s) and year in s),'')
        doi=re.search(r'10\.\d{4,9}/[^\s<>]+',entry)
        searches.append(dict(author=author,year=year,query=f'{author} {year} location structural map',
                             doi=doi[0].rstrip('.,;)') if doi else None,priority='original_cited_source'))
    rows=[]
    for original in candidates:
        row=dict(original)
        directly_cited=any(row.get('author','').casefold()==a.casefold() and str(row.get('year'))==y for a,y in cited)
        row['priority']=0 if directly_cited else 1 if row.get('publication_status')=='peer_reviewed' else 2
        reasons=[]
        if not row.get('map_inspected'):reasons.append('map_not_inspected')
        if not row.get('covers_region'):reasons.append('coverage_unconfirmed')
        if not row.get('same_panel_readable_graticule'):reasons.append('no_readable_graticule_in_matching_panel')
        if not row.get('common_features'):reasons.append('no_verified_common_feature')
        row['rejection_reasons']=reasons;row['eligible']=not reasons
        rows.append(row)
    rows.sort(key=lambda r:(r['priority'],-r.get('independent_control_count',0),r.get('id','')))
    eligible=[r for r in rows if r['eligible']]
    selected=eligible[0] if eligible else None
    return dict(version=VERSION,searches=searches,candidates=rows,selected_id=selected['id'] if selected else None,
                selection_mode='audited_candidate_catalog',live_internet_search=False,
                registration_mode='independent_controls' if selected and selected.get('independent_control_count',0)>=4 else 'regional_scale_anchor' if selected else 'unresolved',
                note='原图引用来源优先，正式出版来源次之；未核对图件或同一图幅没有经纬网的候选不能直接填坐标。')


def yu_candidates():
    # These images were inspected individually; coordinates/ticks from one
    # panel must never be assigned to an ungridded neighbouring panel.
    return [
        dict(id='jiang2020',author='Jiang',year=2020,publication_status='peer_reviewed',
             url='https://doi.org/10.3799/dqkx.2019.292',map_inspected=False,
             reason='原图直接引用来源，尚未取得可核对图件。'),
        dict(id='nature2020',year=2020,publication_status='peer_reviewed',
             url='https://www.nature.com/articles/s41598-020-76481-9/figures/1',
             map_inspected=True,covers_region=True,same_panel_readable_graticule=False,
             reason='带经纬度的区域小图与详细构造图不是同一图幅。'),
        dict(id='zhang2018',author='Zhang',year=2018,publication_status='peer_reviewed',
             url='https://doi.org/10.1016/j.marpetgeo.2018.09.014',
             map_inspected=True,covers_region=True,same_panel_readable_graticule=False,
             reason='已检查区域构造图，匹配构造图没有可读经纬网。'),
        dict(id='cui2023',author='Cui',year=2023,publication_status='preprint',
             url='https://www.researchsquare.com/article/rs-3507638/v1',map_inspected=True,
             covers_region=True,same_panel_readable_graticule=True,common_features=['Haijiao uplift northeastern salient'],
             independent_control_count=1,reason='仅能支持一个概化构造锚点的粗定位。')]
