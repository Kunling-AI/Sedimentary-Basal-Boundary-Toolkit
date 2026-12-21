"""User-selected balanced sections, measured on the embedded figures of three exact PDFs."""
from dataclasses import dataclass
from math import ceil, floor
import json

import numpy as np
from PIL import Image


REN = '26b283f3c9fe1e747ddc71078d2cccf24de98198df1a00edc669c996711cdbe7'
WEI = 'e857836e10f3074a8d1b53e7cd79f33cac92fb35ea2b474a425eb7309bb368b0'
LIU = '793f412c20d17e4037dde4831dc91bf9bf96b9b1cb32fe85d3ca24ab0c250b57'
METHOD = 'source_checked_restoration_panels'


@dataclass(frozen=True)
class Figure:
    figure_id: str
    profile: str
    size: tuple
    unit: str
    # Native image pixels: panel left, zero row, right, bottom, second printed tick row and value.
    frames: tuple
    labels: tuple = ()
    ruler: tuple = ()  # native x endpoints and kilometres
    ruler_first_only: bool = False
    image_index: int = 0


XIHU = ('现今', '三潭组沉积前', '柳浪组沉积前', '玉泉组沉积前', '龙井组沉积前', '花港组沉积前', '平湖组沉积前')
TAIWAN = ('上新世-第四纪', '中新世', '中始新世晚期', '中始新世中期', '中始新世早期', '早始新世', '古新世')

SELECTIONS = {
    REN: {
        54: (Figure('Fig3-12a', 'G680', (700, 1051), 's', (
            (22,34,630,194,169,4), (22,234,623,360,335,3), (22,403,633,528,504,3),
            (22,568,640,659,635,2), (22,699,662,797,767,2), (22,838,678,929,905,2),
            (22,970,674,1050,1037,2)), XIHU, (40,92,10)),
             Figure('Fig3-12b', '93QY5', (669,1060), 's', (
            (17,31,601,192,192,5), (17,223,594,351,320,3), (17,383,604,508,480,3),
            (17,539,610,650,637,3), (17,681,632,798,780,3), (17,830,647,935,928,3),
            (19,964,643,1059,1047,2.5)), XIHU, image_index=1)),
        56: (Figure('Fig3-13', 'Line 7', (1153,1388), 's', (
            (40,37,1139,356,336,6), (40,417,1146,622,615.5,4), (40,678,1146,865,852,3.5),
            (40,919,1148,1084,1065.5,3), (40,1145,1151,1259,1242.5,2), (40,1307,1130,1387,1379,1.5)),
            ('现今图','梅山组沉积后','三亚组沉积后','陵水组沉积后','崖城组沉积后','始新统沉积后')),),
        58: (Figure('Fig3-14', 'Line 5', (1153,1543), 'km', (
            (53,54,1151,310,281,12), (53,395,1148,621,621,12), (53,704,1141,930,930,12),
            (53,1009,1141,1159,1159,8), (53,1234,1141,1358,1348,6), (53,1429,1095,1542,1504,4)),
            ('粤海组+万山组+第四系沉积期','韩江组沉积期','珠江组沉积期','珠海组沉积期','恩平组沉积期','文昌组沉积期'),
            (116,129.5,4)),),
    },
    WEI: {
        5: (Figure('Fig4', 'TX01', (1654,2197), 'm', (
            (80,92,1644,410,410,8000), (80,436,1644,754,754,8000), (80,777,1640,1095,1095,8000),
            (80,1121,1621,1439,1439,8000), (80,1469,1614,1707,1707,6000),
            (80,1749,1581,1940,1908.5,4000), (80,1981,1542,2140,2140,4000)), TAIWAN, (80,1625,55)),),
        6: (Figure('Fig5', 'TX02', (1713,2464), 'm', (
            (92,153,1703,573,513.5,6000), (92,599,1703,1019,959,6000), (92,1047,1694,1431,1407.5,6000),
            (92,1461,1665,1822,1822,6000), (92,1854,1574,2119,2094.5,4000), (92,2149,1505,2390,2389.5,4000)),
            (TAIWAN[0], TAIWAN[1], *TAIWAN[3:]), (92.5,1621,75)),),
    },
    LIU: {
        8: tuple(Figure('Fig6'+letter, 'D01', (828,1358), 'm', (frame,)) for letter,frame in zip('bdf', (
            (76,325,817,426,425,-10000), (79,788,819,893,892.5,-10000), (78,1249,818,1351,1350.5,-10000)))),
        9: tuple(Figure('Fig7'+letter, 'D02', (828,1367), 'm', (frame,)) for letter,frame in zip('bdf', (
            (76,339,768,426,416.5,-10000), (76,802,767,893,882.5,-10000), (76,1268,767,1357,1347.5,-10000)))),
    },
}
PAPER_IDS = {REN:'Ren2015', WEI:'Wei2018', LIU:'Liu2017'}


def locate(document, sha, out, first, last, limit, progress):
    candidates, files, pages = [], [], []
    targets = [(page, specs) for page, specs in SELECTIONS[sha].items() if first <= page <= last]
    for page_rank, (page_no, specs) in enumerate(targets):
        progress(dict(stage='discovery',current=page_rank,total=len(targets),unit='页',
                      detail=f'按选图定位 PDF 第 {page_no} 页'))
        page = document.pages[page_no-1]
        objects = sorted(page.images, key=lambda obj: obj['x0'])
        if len(objects) != 1 + max(spec.image_index for spec in specs):
            raise ValueError(f'第 {page_no} 页的图像数量与已核实原件不符。')
        page_name = f'pdf_page_{page_no:03d}.png'
        resolution = 72 * specs[0].size[0] / (objects[0]['x1'] - objects[0]['x0'])
        with page.to_image(resolution=resolution, antialias=True).original as rendered:
            image = rendered.convert('RGB')
        sx, sy = image.width / float(page.width), image.height / float(page.height)
        image.save(out/page_name)
        files.append(page_name)
        printed = page_no-15 if sha == REN else None
        pages.append(dict(page=page_no,printed_page=printed,text_source=METHOD,caption_count=len(specs)))
        for spec in specs:
            obj = objects[spec.image_index]
            if tuple(obj['srcsize']) != spec.size:
                raise ValueError(f'{spec.figure_id} 嵌入图分辨率与原件不符。')
            ox, oy = obj['x0'] * sx, obj['top'] * sy
            dx = (obj['x1'] * sx - ox) / spec.size[0]
            dy = (obj['bottom'] * sy - oy) / spec.size[1]
            def page_box(box):
                l,t,r,b = box
                return [floor(ox+l*dx),floor(oy+t*dy),ceil(ox+r*dx),ceil(oy+b*dy)]
            first_frame = spec.frames[0]
            native = (0, max(first_frame[1]-12,0), spec.size[0], min(first_frame[3]+22,spec.size[1])) if sha == LIU else (0,0,*spec.size)
            crop = page_box(native)
            def x(px): return ox + px*dx - crop[0]
            def y(px): return oy + px*dy - crop[1]
            panels = []
            for row,(left,top,right,bottom,tick,value) in enumerate(spec.frames):
                box = [round(x(left)),round(y(top)),round(x(right)),round(y(bottom))]
                start = 0 if row == 0 else spec.frames[row-1][3]+1
                preview = [0,max(0, floor(y(max(start, top-70)))),crop[2]-crop[0],
                           min(crop[3]-crop[1],ceil(y(bottom+(18 if sha == LIU else 3))))]
                if sha==WEI:
                    preview[1]=0 if row==0 else floor(y(top-12))
                    preview[3]=min(crop[3]-crop[1],ceil(y(bottom+11)))
                ruler = spec.ruler if row == 0 or not spec.ruler_first_only else ()
                xp = [[x(ruler[0]),0], [x(ruler[1]),ruler[2]]] if ruler else []
                label = spec.labels[row] if spec.labels else ''
                panels.append(dict(box=box,preview=preview,profile_id=spec.profile,source_label=label,
                                   x_ticks=xp,y_ticks=[[y(top),0],[y(tick),value]],y_unit=spec.unit,
                                   native_frame=[left,top,right,bottom],native_x_ruler=list(ruler),
                                   native_y_ticks=[[top,0],[tick,value]],native_image_size=list(spec.size)))
            selected = len(candidates) < limit
            caption = f'{spec.figure_id} · {spec.profile} · 平衡剖面'
            candidate = dict(figure_id=spec.figure_id, page=page_no,printed_page=printed,figure_kind='restored_section',
                caption=caption, selected=selected, selection_reason='按所选原图、嵌入图和面板逐一核对。',
                text_source=METHOD,crop_method=METHOD,selection_requires_review=True,selected_panels=panels,
                crop_bbox_px=crop,crop_bbox_pt=[crop[0]/sx,crop[1]/sy,crop[2]/sx,crop[3]/sy],
                rendered_page_size=list(image.size),render_scale=[sx,sy],render_dpi=72*sx,page_rotation_clockwise=0)
            if selected:
                filename=f'pdf_figure_{len(candidates)+1:03d}.png'
                image.crop(crop).save(out/filename)
                files.append(filename);candidate.update(image=filename,page_image=page_name)
            else:
                candidate.update(blocked=True,blocked_reason='figure_budget_exhausted',selection_reason='超过指定图件数。')
            candidates.append(candidate)
    return candidates, files, pages


def calibration(panel):
    anchors = panel['x_ticks']
    scale = (dict(scale_bar_px=[p[0] for p in anchors],scale_bar_km=anchors[-1][1]-anchors[0][1],
                  source='source_pdf_panel_distance_ticks',x_origin_px=panel['box'][0]) if anchors else None)
    ticks = panel['y_ticks']
    unit = panel['y_unit']
    depth = None if unit == 's' else [[p,abs(v)/(1000 if unit=='m' else 1)] for p,v in ticks]
    evidence = dict(method=METHOD,accepted_scale=scale,accepted_depth_ticks=depth,
                    depth_unit_km_confirmed=depth is not None,stage_label_ocr=panel['source_label'],
                    preview_box_figure_px=panel['preview'], printed_y_unit=unit,printed_y_ticks=ticks,
                    source_panel=panel,measurement_domain='depth' if depth else 'time')
    if depth:
        evidence.update(depth_axis_source_unit=unit,depth_origin_source='source_pdf_panel_depth_ticks',
                        depth_calibration_method='source_pdf_panel_depth_ticks')
    else:
        evidence['source_time_note']='原图标秒，未标明单程或双程。'
    return depth,scale,evidence


def _retain_fault_fill(region, fill, fault, frame):
    """Keep a narrow fault from erasing a whole column of observed sediment.

    Restore mask coverage only. A covered contact supplies no new trace
    coordinates, and the separate candidate paths stay separate.
    """
    left,top,right,bottom=frame
    cols=np.flatnonzero(region[top:bottom,left+1:right].any(axis=0))+left+1
    restored=[]
    for near,far in zip(cols[:-1],cols[1:]):
        if not 2 <= far-near <= 3:
            continue
        profile=region[:,near]
        if not np.array_equal(profile,region[:,far]):
            continue
        edge=int(np.flatnonzero(profile)[-1])
        if edge-top < 12:
            continue
        gap=slice(near+1,far)
        # Require colour in every missing column and a red stroke over
        # the contact. Never close a white gap or a change in throw.
        if (np.all(fill[top+1:edge+1,gap].mean(axis=0) >= .6)
                and np.all(fault[edge-6:edge+1,gap].sum(axis=0) >= 5)
                and np.all(fault[edge-1:edge+1,gap].any(axis=0))):
            region[:,gap]=profile[:,None]
            restored.extend(range(int(near)+1,int(far)))
    return restored


def prepare_contact(image, frame, folder, sha):
    """Follow the bottom of the sediment fills. Faults and magmatic symbols have different inks."""
    red, green, blue = np.asarray(image.convert('RGB'),dtype=np.int16).transpose(2,0,1)
    if sha==LIU:
        fill = (green>150) & (((green-red>12) & (blue-red>18)) |
                             ((red>135) & (green-blue>38) & (red-blue>20)))
    elif sha==REN:
        fill = (red>162) & (green>113) & (green-blue>22) & (red>=green-12) & (red-green<104)
    else:
        fill = (green>100) & ((green-red>22) | ((red>175) & (green-blue>32) & (red-green<84)))
    left,top,right,bottom=frame
    roi=fill[top+1:bottom,left+1:right]
    # Isolated antialiasing pixels and red fault strokes do not establish a sediment edge.
    supported=roi & (np.pad(roi[:,1:],((0,0),(0,1))) | np.pad(roi[:,:-1],((0,0),(1,0))))
    exists=supported.any(axis=0)
    ys=bottom-1-np.argmax(supported[::-1],axis=0)
    runs=[];run=[]
    for i,valid in enumerate(exists):
        if not valid:
            run=[];continue
        y=float(ys[i])+.5
        if not run or abs(y-run[-1][1])>6:
            run=[];runs.append(run)
        run.append([left+1+i,y])
    region=np.zeros(fill.shape,bool);sources=[]
    for run in runs:
        if len(run)<3:continue
        for x,y in run:region[top:ceil(y),x]=True
        sources.append(dict(id=f'sediment_{len(sources)+1:03d}',points_px=run,coordinate_origin=METHOD))
    if not sources:
        raise ValueError('本面板没有可辨认的沉积填色下缘。')
    fault=(red>150) & (red-green>50) & (red-blue>50)
    restored=_retain_fault_fill(region,fill,fault,frame)
    mask=folder/'interpreted_sediment_mask.png';candidates=folder/'auto_centerline_candidates.json'
    Image.fromarray(region.astype('uint8')*255).save(mask)
    candidates.write_text(json.dumps(dict(boundaries=sources)),encoding='utf-8')
    return dict(mode='vector-candidates',sediment_mask=str(mask),candidates=str(candidates),
                validation=dict(maximum_trace_gap_px=1.1),
                auto_report=dict(method=METHOD,visible_columns=sum(len(s['points_px']) for s in sources),
                                 path_count=len(sources),mask_only_fault_columns_px=restored,
                                 automatic_region_requires_review=True))
