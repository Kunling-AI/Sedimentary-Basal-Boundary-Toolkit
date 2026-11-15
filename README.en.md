# Sedimentary Basal Boundary Toolkit

A local toolkit for importing paper PDFs and figures, extracting sedimentary basal boundaries from restored geological sections, reviewing points and connections, and exporting coordinate tables. Part of the Kunling-AI organization.

## Quick start on Windows

1. Install Python (3.12 recommended).
2. Double-click `首次使用_安装依赖.cmd` to install dependencies into a local virtual environment. Internet access is required for this step.
3. Double-click `打开工具合集.cmd` to launch the local web application. The default port search starts at 8894; use the URL printed by the launcher.
4. Import a PDF, ZIP archive, or figure and inspect the extracted sections and boundary points before exporting.

You can also open `index.html` for offline navigation and examples. Backend and model API features require the local server. API credentials are optional for local point editing and must be configured by each user.

## Included material

- `src/`: web application, PDF import, extraction engine, review tools, navigation, and optional model API integration.
- `docs/`: detailed Chinese documentation and maintenance notes.
- `examples/`: sample PDFs, figures, and relative-path job configurations.
- `results/`: bundled reference outputs for inspection and reproducibility.
- `tests/` and `tools/`: existing checks, integrity validation, and packaging utilities.
- `workflows/`, `config/`, and `skills/`: command-line workflows, application configuration, and bundled workflow documentation.

Runtime logs, local jobs, virtual environments, caches, and private credentials are excluded from this repository. They are created locally when needed. Sample documents and reference figures retain their original provenance recorded in the bundled documentation.

## Checks

Run `运行检查.cmd` to execute the included checks. For the standalone delivery integrity check, run `python -B tools/verify_delivery.py` from this directory. Node.js is used by the frontend checks.

See [the Chinese guide](README.md) for detailed capabilities, limitations, and version history. Ambiguous geographic or depth evidence is left unresolved; extracted results require review.
