"""Panel evidence, source-coordinate priority and conservative duplicate selection."""
from pathlib import Path
import csv
import hashlib
import json
import math
import re
from .time_depth import parse_ticks
from .results import table_tools

VERSION = 'depth-first-panel-policy-v1'


def figure_lines(figure, field='figure_text_lines_pt'):
    scale_x, scale_y = figure.get('render_scale', [1, 1])
    origin_x, origin_y = figure.get('crop_bbox_px', [0, 0])[:2]
    return [dict(text=str(line['text']), x0=line['x0'] * scale_x - origin_x,
                 x1=line['x1'] * scale_x - origin_x,
                 top=line['top'] * scale_y - origin_y,
                 bottom=line['bottom'] * scale_y - origin_y,
                 vertical_order=line.get('vertical_order',0))
            for line in figure.get(field, [])]


def axis_reading(lines, box, domain, *, framed=False):
    left, top, right, bottom = box
    width, height = right - left, bottom - top
    candidates = []
    for side in ('left', 'right'):
        margin = max(45, width * .16)
        band = [line for line in lines if top - 6 <= (line['top'] + line['bottom']) / 2 <= bottom + 6
                and ((left - margin <= line['x0'] and line['x1'] <= left + 3) if side == 'left'
                     else (right - 3 <= line['x0'] and line['x1'] <= right + margin))]
        # Keep a rotated title together even when the numeric labels are
        # interleaved with it in PDF reading order. Never reverse tick digits.
        horizontal = [w for w in band if not w.get('vertical_order')]
        titles = [' '.join(w['text'] for w in horizontal)]
        for order in (-1,1):
            vertical = [w for w in band if w.get('vertical_order')==order]
            vertical.sort(key=lambda w:(round(w['x0']),order*w['top']))
            titles.append(' '.join(w['text'] for w in vertical))
        text = ' | '.join(titles)
        if domain == 'depth':
            match = re.search(r'(?:depth|深度|深さ)\s*(?:[/（(]|in\s*)?\s*(km|m|千米|米)(?![A-Za-z])', text, re.I)
            if not match:
                continue
            unit = 'km' if match[1].lower() in ('km', '千米') else 'm'
        else:
            if re.search(r'\bOWT\b|one.way|reduced|折合|单程', text, re.I):
                continue
            match = re.search(r'(?:\bTWT\b|\bTWTT\b|two.way\s*(?:travel\s*)?time|双程(?:走时|旅行时|时间))\s*[/（(]?\s*(ms|sec|s|毫秒|秒)(?![A-Za-z])', text, re.I)
            if not match:
                continue
            unit = 'ms' if match[1].lower() in ('ms', '毫秒') else 's'
        ticks = [[(line['top'] + line['bottom']) / 2, float(line['text'])] for line in horizontal
                 if re.fullmatch(r'-?\d+(?:\.\d+)?', line['text'].strip())]
        try:
            ticks, fit, error = parse_ticks(ticks, minimum=3)
        except ValueError:
            continue
        if fit[0] <= 0 or ticks[-1][0] - ticks[0][0] < height * .35:
            continue
        reading=dict(unit=unit, ticks=ticks, side=side, source='source_pdf_panel_axis_text',
                     linear_fit=fit, fit_max_error=error)
        # Digit centres can be a few pixels below the top stroke. Only adjust
        # a printed zero next to a confirmed frame, never a nonzero first tick.
        if framed and ticks[0][1]==0 and abs(ticks[0][0]-top)<=min(6,.2*(ticks[1][0]-ticks[0][0])):
            shift=top+fit[1]/fit[0]
            reading['label_ticks']=ticks
            reading['ticks']=[[y+shift,v] for y,v in ticks]
            reading['linear_fit']=[fit[0],-top*fit[0]]
            reading['zero_reference']='printed_zero_at_top_frame'
        candidates.append(reading)
    if not candidates:
        return None
    anchor = candidates[0]
    divisor = 1000 if anchor['unit'] in ('m', 'ms') else 1
    for other in candidates[1:]:
        other_divisor = 1000 if other['unit'] in ('m', 'ms') else 1
        for position in (top, bottom):
            first = (anchor['linear_fit'][0] * position + anchor['linear_fit'][1]) / divisor
            second = (other['linear_fit'][0] * position + other['linear_fit'][1]) / other_divisor
            if abs(first - second) > max(.01, abs(first) * .02):
                return None
    return anchor


def horizontal_reading(lines, box):
    left, top, right, bottom = box
    width, height = right - left, bottom - top
    candidates = []
    for position in (bottom, top):
        band = [line for line in lines if left - 8 <= (line['x0'] + line['x1']) / 2 <= right + 8
                and ((bottom - 3 <= line['top'] <= bottom + max(45, height * .18)) if position == bottom
                     else (top - max(45, height * .18) <= line['bottom'] <= top + 3))]
        if not re.search(r'(?:distance|chainage|距离|里程)\s*[/（(]?\s*km(?![A-Za-z])', ' '.join(line['text'] for line in band), re.I):
            continue
        ticks = [[(line['x0'] + line['x1']) / 2, float(line['text'])] for line in band
                 if re.fullmatch(r'-?\d+(?:\.\d+)?', line['text'].strip())]
        try:
            ticks, fit, error = parse_ticks(ticks, minimum=3)
        except ValueError:
            continue
        if ticks[-1][0] - ticks[0][0] >= width * .35:
            candidates.append(dict(unit='km', ticks=ticks, linear_fit=fit, fit_max_error=error,
                                   source='source_pdf_panel_distance_ticks'))
    if not candidates:
        return None
    candidate = candidates[0]
    slope, intercept = candidate['linear_fit']
    for other in candidates[1:]:
        other_slope, other_intercept = other['linear_fit']
        if any(abs((slope-other_slope)*x+intercept-other_intercept) > max(.01, abs(slope)*width*.015) for x in (left,right)):
            return None
    return candidate


def enrich_calibration(figure, box, calibration):
    depth, scale, original = calibration
    evidence = dict(original)
    lines = figure_lines(figure)
    words = figure_lines(figure, 'axis_words_pt')
    def read_vertical(domain):
        if words:
            reading=axis_reading(words,box,domain,framed=bool(figure.get('native_frames_pt')))
            if reading:return reading
        return axis_reading(lines,box,domain)
    native_depth = read_vertical('depth')
    native_time = read_vertical('time')
    native_horizontal = horizontal_reading(lines, box)
    axis_source = 'source_pdf_panel_axis_text' if figure.get('text_source', 'pdf_text') == 'pdf_text' else 'local_ocr_panel_axis_text_requires_review'
    for reading in (native_depth, native_time, native_horizontal):
        if reading:
            reading['source'] = axis_source
    if native_depth:
        divisor = 1000 if native_depth['unit'] == 'm' else 1
        depth = [[position, value / divisor] for position, value in native_depth['ticks']]
        evidence.update(accepted_depth_ticks=depth, depth_ticks_read=depth, depth_origin_source='source_pdf_panel_depth_ticks',
                        depth_unit_km_confirmed=True, depth_axis_source_unit=native_depth['unit'],
                        depth_axis_unit_source=native_depth['source'],
                        depth_calibration_method='source_pdf_panel_depth_ticks', native_depth_axis=native_depth)
    if native_time:
        evidence['native_time_axis'] = native_time
        evidence['printed_time_axis'] = dict(unit=native_time['unit'], source=native_time['source'],
                                             ticks_figure_px=native_time['ticks'])
    if native_horizontal:
        ticks = native_horizontal['ticks']
        slope, intercept = native_horizontal['linear_fit']
        scale = dict(scale_bar_px=[ticks[0][0], ticks[-1][0]], scale_bar_km=abs(ticks[-1][1] - ticks[0][1]), km_per_px=abs(slope),
                     x_origin_px=-intercept / slope, source=native_horizontal['source'])
        evidence.update(accepted_scale=scale, horizontal_axis_reading=native_horizontal)
    if depth and evidence.get('depth_unit_km_confirmed'):
        evidence['measurement_domain'] = 'depth'
    elif evidence.get('printed_time_axis') or any(re.search(r'\bTWT\b|\bTWTT\b|双程', patch.get('text', ''), re.I)
                                                for patch in evidence.get('patches', []) if patch.get('kind') == 'unit'):
        evidence['measurement_domain'] = 'time'
    else:
        evidence['measurement_domain'] = 'unknown'
    evidence['measurement_policy'] = 'published_depth_first_otherwise_time; conversion_after_explicit_confirmation'
    return depth, scale, evidence


def describe(figure, box, evidence):
    left, top, right, bottom = box
    local = [line['text'] for line in figure_lines(figure)
             if left <= (line['x0'] + line['x1']) / 2 <= right
             and top <= (line['top'] + line['bottom']) / 2 <= bottom]
    width, height = right - left, bottom - top
    margins = [line['text'] for line in figure_lines(figure)
               if left - max(45, width * .16) <= (line['x0'] + line['x1']) / 2 <= right + max(45, width * .16)
               and top - min(30, height * .08) <= (line['top'] + line['bottom']) / 2 <= bottom + min(30, height * .08)]
    text = ' '.join(margins)
    kind = figure.get('figure_kind', 'other_section')
    blocked = None
    caption = str(figure.get('caption', ''))
    panel_clauses = {}
    for match in re.finditer(r'\(([a-z])\)\s*(.*?)(?=\([a-z]\)|$)', caption, re.I):
        panel_clauses[match[1].lower()] = match[2]
    labels = {match[1].lower() for value in local for match in [re.fullmatch(r'\(?([a-z])\)', value.strip(), re.I)] if match}
    panel_caption = panel_clauses.get(next(iter(labels)), '') if len(labels) == 1 else ''
    if not panel_clauses:
        panel_caption = caption
    if re.search(r'\b(?:original|uninterpreted|raw)\s+seismic\s+(?:profile|section)|原始地震剖面|未解释地震剖面', panel_caption, re.I):
        kind = 'uninterpreted_reflection_panel'
        blocked = '原始反射纹理尚无已核实目标层位，请先指定解释线或人工种子。'
    if figure.get('selection_evidence', {}).get('mixed_section') and not panel_caption:
        blocked = '组合图含观测与示意或模拟面板，当前面板身份未读清，请先核对面板标签。'
    if re.search(r'\b(?:simulat(?:ed|ion)|numerical|analogue|analog)\b|数值模拟|砂箱|模拟实验', panel_caption, re.I):
        kind = 'simulation_panel'
        blocked = '面板为模拟或实验结果，请确认其用途后使用独立提取流程。'
    if re.search(r'\b(?:strain rate|plastic strain|velocity perturbation|ray hits|checkerboard)\b|应变率|塑性应变|速度扰动', text, re.I):
        kind = 'physical_property_or_model_panel'
        blocked = '面板表示物性或模型场，需指定数据用途及目标界面后再提取。'
    elif re.search(r'\bgravity\b.*\bmgal\b|重力.*异常|\bthinning\s*(?:factor|\()', text, re.I):
        kind = 'auxiliary_curve_panel'
        blocked = '面板为重力或减薄等辅助曲线，未作为沉积底界处理。'
    elif re.search(r'\b(?:reduced time|travel time fitting|record section)\b|折合走时|接收函数', text, re.I):
        kind = 'record_or_travel_time_panel'
        blocked = '面板为观测记录或走时图，需独立的数据提取方法。'
    return dict(schema=VERSION, figure_kind=figure.get('figure_kind'), panel_kind=kind,
                measurement_domain=evidence.get('measurement_domain', 'unknown'),
                target_status='requires_geological_identity_review', panel_text=local[:80],
                axis_margin_text=margins[:80],
                panel_caption=panel_caption,
                extraction_route='review_required' if blocked else 'verified_interpretation' if figure.get('time_figure') else 'visible_material_contact_candidate',
                blocked_reason=blocked, conversion_requires_confirmation=True)


def direct_depth_calibration(config):
    report = config.get('automatic_calibration') or {}
    if not report.get('depth_unit_km_confirmed') or not report.get('accepted_depth_ticks'):
        return None
    if table_tools().unsupported_depth_origin(report):
        return None
    provenance = config.get('image_provenance', {})
    crop = provenance.get('panel_crop_in_figure_px')
    if not crop and provenance.get('source_kind') == 'automatic_figure_split':
        crop = provenance.get('crop_origin_px')
    offset = (crop or [0, 0])[1]
    try:
        ticks, fit, error = parse_ticks([[float(position) - offset, value] for position, value in report['accepted_depth_ticks']])
    except (ValueError, TypeError):
        return None
    if fit[0] <= 0:
        return None
    return dict(source='source_printed_depth_ticks', unit='km', ticks_px=ticks,
                linear_fit_km=fit, fit_max_error=error, output_unit='km',
                coordinate_space='section_original_pixels', evidence=report.get('depth_calibration_method', 'accepted_source_axis'))


def write_time_observations(folder, config):
    report = config.get('automatic_calibration', {})
    if report.get('measurement_domain') != 'time' or direct_depth_calibration(config):
        return
    printed = report.get('printed_time_axis')
    if not printed:
        return
    offset = (config.get('image_provenance', {}).get('panel_crop_in_figure_px') or [0, 0])[1]
    try:
        _, fit, _ = parse_ticks([[position - offset, value] for position, value in printed['ticks_figure_px']], minimum=3)
    except (KeyError, ValueError, TypeError):
        return
    spec = json.loads((folder / 'point_table_export.json').read_text(encoding='utf-8-sig'))['spec']
    filename = spec['filename']
    if Path(filename).name != filename:
        raise ValueError('点表文件名必须属于本剖面。')
    graph = json.loads((folder / 'graph.json').read_text(encoding='utf-8-sig'))
    nodes = {node['node_id']: node for node in graph['nodes']}
    with (folder / filename).open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.DictReader(stream)
        columns, rows = reader.fieldnames, list(reader)
    for row in rows:
        match = re.search(r'(?:^|\s)node_id=([^;\s]+)', row.get('notes', ''))
        node = nodes.get(match[1]) if match else None
        if node is None:
            continue
        value = fit[0] * node['pixel_y'] + fit[1]
        milliseconds = value * (1000 if printed['unit'] == 's' else 1)
        row.update(twt_ms=format(0 if abs(milliseconds) < 1e-9 else milliseconds, '.9g'))
        if row.get('depth_method') != 'direct_depth':
            row.update(depth_km='', depth_method='')
        row['notes'] = (row.get('notes', '') + '; measurement_source=published_time_axis; depth_conversion=awaiting_explicit_confirmation').strip('; ')
    with (folder / filename).open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def source_signature(folder):
    digest = hashlib.sha256(VERSION.encode())
    for name in ('job.json', 'graph.json', 'point_table_export.json', 'input.png', 'source_preview.png'):
        path = folder / name
        if path.is_file() and path.resolve().is_relative_to(folder.resolve()):
            digest.update(path.read_bytes())
    manifest = folder / 'point_table_export.json'
    if manifest.is_file():
        filename = json.loads(manifest.read_text(encoding='utf-8-sig')).get('spec', {}).get('filename', '')
        if filename and Path(filename).name == filename and (folder / filename).is_file():
            digest.update((folder / filename).read_bytes())
    return digest.hexdigest()


def preferred_specs(out, specs, changed_sections=()):
    path = Path(out) / 'batch.json'
    if not path.is_file():
        return specs
    decisions = {section['id']: section.get('measurement_selection', {})
                 for section in json.loads(path.read_text(encoding='utf-8-sig')).get('sections', [])}
    selected = []
    for spec in specs:
        decision = decisions.get(spec.parent.name, {})
        depth_key = decision.get('preferred_section_id', '')
        changed = spec.parent.name in changed_sections or depth_key in changed_sections
        signatures = decision.get('source_signatures', {})
        stale = any(not re.fullmatch(r'section_\d{2,4}', key) or source_signature(Path(out) / key) != signature
                    for key, signature in signatures.items())
        depth_path=Path(out)/depth_key/'job.json' if decision.get('preferred') is False and re.fullmatch(r'section_\d{2,4}',depth_key) else None
        unsupported_origin=False
        if depth_path and depth_path.is_file():
            depth_config=json.loads(depth_path.read_text(encoding='utf-8-sig'))
            unsupported_origin=table_tools().unsupported_depth_origin(depth_config.get('automatic_calibration') or {})
        if decision.get('preferred') is not False or changed or stale or unsupported_origin:
            selected.append(spec)
    return selected


def depth_coverage(folder, rows):
    path = folder / 'graph.json'
    if not path.is_file():
        return []
    graph = json.loads(path.read_text(encoding='utf-8-sig'))
    spec=graph.get('point_table_spec') or {}
    offset=0.;direction=1
    if spec.get('coordinate_reference')=='panel_boundaries':
        config=json.loads((folder/'job.json').read_text(encoding='utf-8-sig'))
        report=config.get('automatic_calibration') or {};scale=report.get('accepted_scale') or {}
        original_zero=table_tools().printed_distance_origin(scale);frame=spec.get('frame_px')
        crop=config.get('image_provenance',{}).get('panel_crop_in_figure_px')
        if original_zero is None or not frame or not crop:return []
        fit=(report.get('horizontal_axis_reading') or {}).get('linear_fit')
        if not fit or not table_tools().number(fit[0]) or not spec.get('x_km_per_px'):return []
        original_slope=fit[0]
        offset=(spec['x_left_px']+crop[0]-original_zero)*original_slope
        direction=original_slope/spec['x_km_per_px']
    positions = {}
    for row in rows:
        match = re.search(r'(?:^|\s)node_id=([^;\s]+)', row.get('notes', ''))
        if match:
            positions[match[1]] = direction*float(row['chainage_km'])+offset
    if len(positions)!=len(rows):return []
    intervals = [(position, position) for position in positions.values()]
    for edge in graph.get('edges', []):
        if not edge.get('accepted', True) or edge.get('status') not in ('validated', 'manual_confirmed'):
            continue
        start, end = positions.get(edge.get('from_node')), positions.get(edge.get('to_node'))
        if start is not None and end is not None:
            intervals.append((min(start, end), max(start, end)))
    merged = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1] + 1e-8:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def select_depth_sources(out, sections):
    groups = {}
    for section in sections:
        if section.get('status') != 'done':
            continue
        folder = Path(out) / section['id']
        config = json.loads((folder / 'job.json').read_text(encoding='utf-8-sig'))
        identity = config.get('export_metadata', {})
        domain = config.get('automatic_calibration', {}).get('measurement_domain', 'unknown')
        section['measurement_selection'] = dict(preferred=True, domain=domain, reason='independent_source_or_identity_requires_review')
        values = [identity.get(key, '') for key in ('paper_id', 'profile_id', 'source_stage', 'horizon_type', 'horizon_name')]
        status = identity.get('metadata_evidence', {}).get('status', '')
        if any(not value or re.search(r'uncertain|unknown|待核', str(value), re.I) for value in values):
            continue
        if not status.startswith('verified_'):
            continue
        stage_evidence = identity.get('source_stage_evidence', {})
        if stage_evidence.get('value') != identity.get('source_stage') or not str(stage_evidence.get('method', '')).startswith('verified_'):
            continue
        horizontal = config.get('automatic_calibration', {}).get('horizontal_axis_reading', {})
        if horizontal.get('source') not in ('source_pdf_panel_axis_text', 'source_pdf_panel_distance_ticks'):
            continue
        key = (*values, section.get('source_figure_id'), section.get('source_pdf_page'))
        groups.setdefault(key, []).append((section, folder, domain))
    for members in groups.values():
        complete_depths = []
        for section, folder, domain in members:
            if domain != 'depth' or section['summary'].get('pending_connection_count', 0):
                continue
            spec = section['summary'].get('point_table', {})
            filename = spec.get('filename')
            if not filename or Path(filename).name != filename:
                continue
            with (folder / filename).open(encoding='utf-8-sig', newline='') as stream:
                rows = list(csv.DictReader(stream))
            if not rows or any(row.get('depth_method') != 'direct_depth' for row in rows):
                continue
            try:
                positions = [float(row['chainage_km']) for row in rows]
                depths = [float(row['depth_km']) for row in rows]
            except (KeyError, ValueError, TypeError):
                continue
            if not all(math.isfinite(value) for value in positions + depths):
                continue
            intervals = depth_coverage(folder, rows)
            if intervals:
                complete_depths.append((section, intervals))
        for section, folder, domain in members:
            if domain != 'time':
                continue
            filename = section['summary'].get('point_table', {}).get('filename')
            if not filename or Path(filename).name != filename:
                continue
            with (folder / filename).open(encoding='utf-8-sig', newline='') as stream:
                rows = list(csv.DictReader(stream))
            try:
                positions = [float(row['chainage_km']) for row in rows]
            except (KeyError, ValueError, TypeError):
                continue
            if not positions or not all(math.isfinite(value) for value in positions):
                continue
            time_intervals = depth_coverage(folder, rows)
            if not time_intervals:continue
            for depth_section, intervals in complete_depths:
                paths_covered = all(any(start - 1e-8 <= time_start and time_end <= end + 1e-8 for start, end in intervals)
                                    for time_start, time_end in time_intervals)
                if paths_covered:
                    section['measurement_selection'] = dict(preferred=False, domain='time',
                        preferred_section_id=depth_section['id'], reason='verified_same_profile_stage_horizon_with_complete_published_depth',
                        source_signatures={section['id']:source_signature(folder),
                                           depth_section['id']:source_signature(Path(out) / depth_section['id'])})
                    break
    return [dict(section_id=section['id'], **section['measurement_selection'])
            for section in sections if section.get('measurement_selection')]
