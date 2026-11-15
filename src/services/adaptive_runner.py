"""Isolated process adapter for adaptive auto-raster preparation.

Injection is confined to this child process. Native/vector/manual-mask jobs keep
using the preserved geometry engine and its exact original preparation path.
"""
from pathlib import Path
import sys
if __package__ in (None,''):sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from services.results import preparation_tools
from services.adaptive_preparation import prepare,audit_nodes,REVISION,REVIEW_LABELS

def main():
    tools=preparation_tools();original=tools.validated.run
    def audited(config,base,out,calibration):
        meta=original(config,base,out,calibration)
        if config.get('auto_report',{}).get('revision')==REVISION:meta=audit_nodes(config,base,out,meta)
        return meta
    tools.region.prepare=prepare;tools.validated.run=audited;tools.validated.REVIEW_REASONS.update(REVIEW_LABELS)
    tools.agent.main()

if __name__=='__main__':main()
