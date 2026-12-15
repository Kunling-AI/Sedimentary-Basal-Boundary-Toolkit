"""Layer policy and real application-to-engine integration after restructuring."""
from pathlib import Path
import csv
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))
from check_architecture import check, dependency_errors, owner
from services.state import State
from toolkit_config import APP_BUILD, ENGINE_VERSION

TEST_ROOT = ROOT / "runtime/tests/structure"
TEST_ROOT.mkdir(parents=True, exist_ok=True)


class StructureTests(unittest.TestCase):
    def test_layer_dependencies(self):
        result = check()
        self.assertTrue(result["passed"], result["issues"])
        self.assertGreater(result["import_edges"], 0)

    def test_explicit_evidence_modules_do_not_expose_engine_dependencies(self):
        policy = json.loads((ROOT / "config/architecture.json").read_text(encoding="utf-8"))
        self.assertEqual(owner("src/engine/cukur_source.py", policy), "source_evidence")
        self.assertEqual(owner("src/engine/run_agent.py", policy), "engine")
        self.assertFalse(dependency_errors([("paper_import", "source_evidence", "fixture:1")], policy))
        self.assertTrue(dependency_errors([("paper_import", "engine", "fixture:2")], policy))

    def test_policy_rejects_reverse_dependency_and_cycle(self):
        policy = {"layers": [{"id": "web", "depends_on": ["service"]},
                             {"id": "service", "depends_on": []}]}
        self.assertTrue(dependency_errors([("service", "web", "example:1")], policy))
        policy["layers"][1]["depends_on"] = ["web"]
        self.assertTrue(any("cycle" in x for x in dependency_errors([], policy)))

    def test_old_entrypoint_and_new_configuration(self):
        spec = importlib.util.spec_from_file_location("structured_entry", ROOT / "src/app.py")
        app = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(app)
        self.assertIs(app.State, State)
        self.assertEqual(app.APP_BUILD, APP_BUILD)
        self.assertEqual(app.ENGINE_VERSION, ENGINE_VERSION)
        result = subprocess.run([sys.executable, "-B", str(ROOT / "src/app.py"), "--help"],
                                capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--data-dir", result.stdout)

    def test_real_bulk_task_reaches_unchanged_engine_and_standard_table(self):
        with tempfile.TemporaryDirectory(dir=TEST_ROOT) as tmp:
            folder = Path(tmp).resolve()
            self.assertTrue(folder.is_relative_to(TEST_ROOT.resolve()))
            state = State(folder)
            try:
                inputs = folder / "batches/integration/assets"
                inputs.mkdir(parents=True)
                image = inputs / "profile.jpg"
                shutil.copyfile(ROOT / "examples/inputs/native_fig9e.jpg", image)
                job = state.run_paths(image, None, folder / "batches/integration/attempt_1",
                                      "profile.jpg", "auto-raster", "integration")
                self.assertEqual(job["status"], "done", job.get("message"))
                graph = json.loads((job["out"] / "graph.json").read_text(encoding="utf-8"))
                self.assertTrue(graph["nodes"])
                sampling=state.postprocessing.settings(job,job['out'])['sampling']['parameters']
                self.assertEqual(sampling,dict(horizontal_step_px=2.5,vertical_step_px=2.5))
                table = job["out"] / graph["point_table_spec"]["filename"]
                with table.open(encoding="utf-8-sig", newline="") as stream:
                    reader = csv.DictReader(stream)
                    rows = list(reader)
                    self.assertEqual(len(reader.fieldnames), 17)
                self.assertEqual(len(rows), len(graph["nodes"]))
                self.assertTrue((job["out"] / "result.zip").is_file())
                self.assertTrue((job["out"] / "bottom_review.html").is_file())
                self.assertEqual(state.public(job)["status"], "done")
                (TEST_ROOT / "integration_record.json").write_text(json.dumps({
                    "mode": "auto-raster", "status": job["status"],
                    "point_count": len(graph["nodes"]), "pending_connections": len(graph["pending"]),
                    "csv_columns": len(reader.fieldnames), "csv_rows": len(rows),
                    "table_name": table.name, "review_file_created": True,
                    "result_zip_created": True, "fixture": "examples/inputs/native_fig9e.jpg",
                    "scope": "One known image validates application wiring, not general geological accuracy."
                }, ensure_ascii=False, indent=2), encoding="utf-8")
                # Rejected paths must not create a second registered task.
                with self.assertRaises(ValueError):
                    state.run_paths(image, None, folder / "outside-batch", "x", "auto-raster", "invalid")
                self.assertNotIn("invalid", state.jobs)
            finally:
                state.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
