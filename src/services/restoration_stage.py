"""Resolve restoration time from panel evidence, separately from horizon age."""
import re
from batch_import.export_layout import ExportLayout,period_title
from .results import table_tools
from engine.geologic_stage import translate_stage

VERSION='restoration-stage-evidence-v2-translated'


def unresolved(value):
    return not str(value or '').strip() or bool(re.search(r'uncertain|unknown|待核[对实]|未[知明]',str(value),re.I))


def resolve_all(out,pdf_sha):
    layout=ExportLayout(out);result={};tables=table_tools()
    for key,item in layout.sections.items():
        config=item['config'];identity=item['identity'];original=identity.get('source_stage','')
        label=config.get('restoration_stage') or (config.get('automatic_calibration') or {}).get('stage_label_ocr','')
        evidence=config.get('export_metadata',{}).get('source_stage_evidence') or {}
        manual=evidence.get('method')=='user_reviewed' and evidence.get('confirmed') is True and not unresolved(original)
        verified=item.get('source_stage_evidence')
        if manual:decision=dict(evidence,value=original,method='user_reviewed')
        elif verified and pdf_sha==verified['source_pdf_sha256']:decision=dict(verified)
        elif not unresolved(original):decision=dict(value=original,method='supplied_stage')
        else:
            parsed=tables.stage(label)
            decision=dict(value=parsed,method='panel_label' if not unresolved(parsed) else 'unresolved',
                          reason='' if not unresolved(parsed) else '本剖面缺少完整可识别的时期标签，且不满足已核实图件映射条件。')
        translated=translate_stage(decision['value'])
        if translated:decision.update(value=translated,translated_from=decision['value'])
        decision.update(algorithm=VERSION,section_key=key or 'root',original_source_stage=original,original_label=label,
                        resolved=not unresolved(decision['value']),figure_id=item['figure'])
        decision['period_title']=period_title(decision['value']) if decision['resolved'] else '时期待核实'
        decision['filename_token']=tables.token(decision['value'],'stage_uncertain')
        if verified and pdf_sha!=verified['source_pdf_sha256']:decision['mapping_rejected_reason']='actual_source_pdf_hash_mismatch'
        result[key]=decision
    return result


def apply_rows(rows,decision):
    for row in rows:
        previous=row.get('source_stage','')
        if decision['resolved']:
            row['source_stage']=decision['value']
            notes=re.sub(r'阶段尚未核实；原始标签：[^。;]*[。;]?', '',row.get('notes',''))
            if previous!=decision['value']:notes+='; original_source_stage='+str(previous)
            row['notes']=notes+'; source_stage_status=resolved; source_stage_method='+decision['method']+'; source_stage_evidence=source_stage_evidence.json'
        else:
            row['source_stage']='stage_uncertain'
            row['notes']=row.get('notes','')+'; source_stage_status=unresolved; source_stage_evidence=source_stage_evidence.json'
    return rows
