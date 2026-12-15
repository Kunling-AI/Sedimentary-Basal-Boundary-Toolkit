# Extraction workflows

The web application coordinates batch imports, section tracing, route checks and combined exports. After starting the server, open the extraction view at `/extract`.

- `run.py` passes a job or batch configuration to the adaptive runner and geometry engine.
- `run_pdf.py` starts from a PDF, locates figures, crops and splits sections, and extracts boundary candidates.

Use the web application for the complete navigation and joint export workflow. The command-line entry points cover extraction. See the [example configurations](../examples/jobs/) for input formats. A regular retry runs the paper or image task again.
