# Sedimentary Basal Boundary Toolkit

A local toolkit for importing paper PDFs and figures, extracting sedimentary basal boundaries from restored geological sections, reviewing points and connections, and exporting coordinate tables. Part of the Kunling-AI organization.

## Downloads

One release contains three platform packages sharing the same core source. Choose your operating system:

| Platform | Source distribution (~67 MB) | Install after extraction | Start |
|---|---|---|---|
| Windows | [Windows ZIP](https://github.com/Kunling-AI/Sedimentary-Basal-Boundary-Toolkit/releases/download/v2026.11.15/sedimentary-basal-boundary-toolkit-windows.zip) | Double-click `install.cmd` | Double-click `start.cmd` |
| macOS | [macOS ZIP](https://github.com/Kunling-AI/Sedimentary-Basal-Boundary-Toolkit/releases/download/v2026.11.15/sedimentary-basal-boundary-toolkit-macos.zip) | `sh install.command` | `sh start.command` |
| Linux | [Linux ZIP](https://github.com/Kunling-AI/Sedimentary-Basal-Boundary-Toolkit/releases/download/v2026.11.15/sedimentary-basal-boundary-toolkit-linux.zip) | `sh install.sh` | `sh start.sh` |

Run shell commands from the extracted directory. These source distributions require Python 3.10+ (3.12 recommended) and internet access for first-time dependency installation. macOS/Linux OCR additionally requires Tesseract.

[All releases and assets](https://github.com/Kunling-AI/Sedimentary-Basal-Boundary-Toolkit/releases). Expand **Assets** to see all three packages. GitHub's automatic **Source code (zip / tar.gz)** links provide a generic source snapshot; use a platform ZIP above for the root-level install/start shortcuts.

## Running from a Git clone or source snapshot

All three platforms share the same core source and Python requirements. These are source distributions, not standalone binaries.

| Platform | Install | Start |
|---|---|---|
| Windows | `platforms/windows/install.cmd` | `platforms/windows/start.cmd` |
| macOS | `sh platforms/macos/install.command` | `sh platforms/macos/start.command` |
| Linux | `sh platforms/linux/install.sh` | `sh platforms/linux/start.sh` |

Run commands from the repository root. Python 3.10+ is required (3.12 recommended). macOS/Linux OCR requires Tesseract on PATH; English is the default language. Use `TOOLKIT_OCR_LANG=eng+chi_sim` with the corresponding language data installed for bilingual OCR. PDF preview falls back to pypdfium2 without requiring Poppler. API keys are kept in session memory on macOS/Linux; optional encrypted persistence uses Windows DPAPI only.

The corresponding `check` scripts run the existing checks. `tools/manage.py doctor` reports dependency availability. Pass `--no-browser` for a local headless session and `--port` to select a port. Local validation was performed on Windows; the CI workflow is configured for all three operating systems, and its actual results must be checked separately.

See [platform installation details](docs/27_cross_platform.md). Build three source ZIPs with `python tools/build_platform_packages.py --output ../dist` (outside this repository).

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
