# Sedimentary Basal Boundary Toolkit

Digitize the base of sedimentary units in geological and seismic cross sections. The toolkit traces a candidate boundary, overlays it on the original figure for review, and exports the corrected points as a CSV file for each section.

The application runs locally in your browser. You can process a paper PDF, a ZIP archive of papers, or a cropped figure. The interface is in Chinese. The extraction and review workflow runs without a model API key.

[Download the current source](https://github.com/Kunling-AI/Sedimentary-Basal-Boundary-Toolkit/archive/refs/heads/main.zip) · [Installation guide](docs/27_cross_platform.md) · [Example trace](results/current/section_02/bottom_overlay.png) · [Example CSV](results/current/section_02/Yu2026_Fig9e_Fig9_end_Liulang_Fm_restored_basement_chainage_km.csv)

## Quick start

Download and extract the source ZIP or clone the repository. Use a writable folder and Python 3.10 or later. We recommend Python 3.12.

Run the installer once with internet access. It creates a local Python environment in `.venv`. On Windows, double-click the files below. On macOS and Linux, run the commands from the repository root.

| Platform | Install | Start |
| --- | --- | --- |
| Windows | `platforms\windows\install.cmd` | `platforms\windows\start.cmd` |
| macOS | `sh platforms/macos/install.command` | `sh platforms/macos/start.command` |
| Linux | `sh platforms/linux/install.sh` | `sh platforms/linux/start.sh` |

If the browser does not open automatically, use the local address printed at startup. For text recognition on macOS and Linux, install Tesseract and the language packs for your figures. See the [platform guide](docs/27_cross_platform.md) for setup and diagnostics.

## From a figure to a point table

1. **Import a section.** For a first run, open the [sample figure](examples/inputs/whole_figure.jpg) in the image workflow. For a paper, import the PDF and review the selected figures and panels.
2. **Check the trace.** Compare the overlay with the source figure. Inspect fault crossings, gaps, and flagged connections. Move or reconnect points where the trace departs from the visible contact.
3. **Calibrate the axes.** Verify the plot origin and horizontal scale. If the vertical axis shows two-way travel time, check the velocity model and reference values before converting time to depth.
4. **Locate the survey line.** If a location map is available, check the proposed endpoints and match any known bends to points on the section.
5. **Export the reviewed points.** Save a 17-column CSV for each section or download a batch of results. New jobs and local settings are stored in `runtime/`.

The exported table records distance along the section in `chainage_km`, two-way travel time in `twt_ms`, and depth in `depth_km`. Where the figure lacks sufficient calibration or geographic evidence, the corresponding fields stay blank. Review estimated endpoints before using them as geographic coordinates.

## Worked example

The [reference results](results/current/) cover six panels from Figure 9 of [Yu et al. (2026)](https://doi.org/10.1016/j.marger.2026.207821). The [batch summary](results/current/batch_summary.csv) lists point counts, calibration status, and connections that need review. In [panel 9e](results/current/section_02/), compare the [source section](results/current/section_02/input.png) with the [trace overlay](results/current/section_02/bottom_overlay.png) and inspect the [three flagged connections](results/current/section_02/unresolved_connections.csv).

The example CSV uses the earlier 16-column format. Current exports include a separate `twt_ms` column for two-way travel time. See the [point table schema](src/engine/point_table.py).

## Version history

The `main` branch contains application build **v64**. It can follow a boundary beneath a short label when the PDF contains a continuous vector line, and extend a trace along a visible zero-depth line where sediment pinches out. It also estimates survey endpoints from supported location maps and flags uncertain matches for review.

The [v0.1 release](https://github.com/Kunling-AI/Sedimentary-Basal-Boundary-Toolkit/releases/tag/v0.1) contains the earlier Windows, macOS, and Linux packages. The [previous main branch snapshot](https://github.com/Kunling-AI/Sedimentary-Basal-Boundary-Toolkit/tree/archive-before-revision-4277db4) is available for reproducing earlier work.

## License

The toolkit code is distributed under the [Apache License 2.0](LICENSE). Third-party publications and figures retain their original copyright and licensing terms.

## Project team

This project is led by **Dr. Ze Liu**, who heads the [Kunling-AI](https://github.com/Kunling-AI) research group at Ocean University of China.

The principal contributors are **Chengzhi Jiang**, **Ze Liu**, and **Yixun You**.
