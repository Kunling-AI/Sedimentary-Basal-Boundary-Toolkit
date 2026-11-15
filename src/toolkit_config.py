"""Read-only application identity, project paths and public output names."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = ROOT.parent
APPLICATION = json.loads((PROJECT_ROOT / "config/application.json").read_text(encoding="utf-8"))
APP_ID = APPLICATION["app_id"]
APP_BUILD = APPLICATION["app_build"]
ENGINE_VERSION = APPLICATION["engine_version"]
DEFAULT_PORT = APPLICATION["default_port"]
EXAMPLE_OUTPUT = PROJECT_ROOT / "results/native_reference"
AUTO_EXAMPLE_OUTPUT = PROJECT_ROOT / "results/current"
DEMO_DATA = PROJECT_ROOT / "examples/native-demo.js"
ENGINE = ROOT / "engine/run_agent.py"
PDF = PROJECT_ROOT / "examples/inputs/paper.pdf"
IMAGE = PROJECT_ROOT / "examples/inputs/native_fig9e.jpg"

FILES={'bottom_continuous.csv','first_intersection_columns.csv','connections.csv','bottom_overlay.png',
       'bottom_depth.svg','bottom_review.html','prepared_boundary_mask.png','run_metadata.json',
       'review_notes.md','source_preview.png','result.zip','job.json','graph.json','all_intersections.csv',
       'trace_summary.csv','bottom_points.csv','connection_attempts.csv','unresolved_connections.csv',
       'endpoint_audit.csv','sediment_region_mask.png','metadata.json','frame_guard_mask.png','frame_exclusion_audit.json',
       'automatic_preparation.json','auto_sediment_region.png','auto_boundary.png','auto_uncertain_mask.png'}
FILES.update({'batch.json','batch_summary.csv','batch_review.html','split_overview.png','paper_context.json'})
FILES.update({'point_table_export.json','point_tables.zip','point_tables_manifest.json','metadata_evidence.json'})

FILES.update({'pdf_discovery.json','pdf_discovery_review.html'})

FILES.update({'thin_layer_preparation.json','thin_layer_audit.json','thin_layer_point_audit.csv',
              'edge_audit.json','edge_point_audit.csv','thin_stroke_anchor_audit.json','auto_centerline_before_smoothing.json','raster_smoothing_audit.json'})
FILES.add('automatic_endpoint_binding.json')
