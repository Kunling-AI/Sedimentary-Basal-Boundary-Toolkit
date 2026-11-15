"""Output contract and the explicit bridge to the unchanged legacy engine.

The engine uses sibling imports. Only this adapter adds that legacy directory to
sys.path; callers do not need to know its flat import layout.
"""
import json
import sys
from pathlib import Path
from toolkit_config import ENGINE

if str(ENGINE.parent) not in sys.path:
    sys.path.insert(0, str(ENGINE.parent))
import point_table as _tables

POINT_ALIASES = _tables.POINT_ALIASES
package_result = _tables.package_result

def read_json(path): return json.loads(Path(path).read_text(encoding='utf-8-sig'))

def point_table_file(out):
    manifest=out/'point_table_export.json'
    if not manifest.is_file():return None
    name=read_json(manifest).get('spec',{}).get('filename')
    return name if isinstance(name,str) and Path(name).name==name and name.endswith('.csv') else None


def figure_tools():
    """Reuse the unchanged engine panel detector/calibrator at this adapter."""
    import auto_paper
    return auto_paper


def table_tools():
    return _tables


def preparation_tools():
    """Explicit bridge for the adaptive worker; preserved engine modules stay immutable."""
    from types import SimpleNamespace
    import auto_prepare,centerline_geometry,validated_bottom,run_agent
    return SimpleNamespace(region=auto_prepare,geometry=centerline_geometry,validated=validated_bottom,agent=run_agent)
