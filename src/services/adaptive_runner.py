"""Isolated process adapter for adaptive auto-raster preparation.

Injection is confined to this child process. Native/vector/manual-mask jobs keep
their original preparation path; equivalent indexed queries accelerate the
preserved engine without changing its sampling or validation rules.
"""
from pathlib import Path
import sys
if __package__ in (None,''):sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from services.results import preparation_tools
from services.adaptive_preparation import prepare,audit_nodes,REVISION,REVIEW_LABELS
from services.exposed_basement import finalize,emit_full
from services.geometry_acceleration import accelerated_geometry
from services import annotation_ink
from PIL import Image
import numpy as np

def main():
    tools=preparation_tools();original=tools.validated.run
    def audited(config,base,out,calibration):
        if config.get('auto_report',{}).get('exposed_only'):return emit_full(config,base,out,calibration)
        if (config.get('image_provenance',{}).get('source_kind')=='automatic_pdf_figure_and_panel'
                and config.get('auto_report') and not config.get('auto_annotation_exclusion_mask')):
            with Image.open(Path(base)/config['image']) as image:
                rgb=np.asarray(image.convert('RGB'))
            mask,report=annotation_ink.detect(rgb,config['roi_px'],config.get('annotation_boxes_px',()))
            path=Path(out)/'auto_annotation_exclusion_mask.png'
            annotation_ink.save_mask(path,mask)
            config=dict(config,auto_annotation_exclusion_mask=str(path.resolve()),auto_report=dict(config['auto_report'],annotation_filter=report))
        with accelerated_geometry(tools.validated):
            meta=original(config,base,out,calibration)
        if config.get('auto_report',{}).get('revision')==REVISION:meta=audit_nodes(config,base,out,meta)
        return finalize(config,base,out,meta,calibration)
    tools.region.prepare=prepare;tools.validated.run=audited;tools.validated.REVIEW_REASONS.update(REVIEW_LABELS)
    tools.agent.main()

if __name__=='__main__':main()
