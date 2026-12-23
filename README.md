<h1 align="center">Sedimentary Basal Boundary Toolkit</h1>

<p align="center">
  Trace sedimentary boundaries in geological and seismic sections,<br>
  review the results against the original figures, and export coordinates to CSV.
</p>

<p align="center">
  <strong><a href="https://github.com/Kunling-AI/Sedimentary-Basal-Boundary-Toolkit/archive/refs/heads/main.zip">Download source</a></strong>
  &nbsp; · &nbsp; <a href="docs/27_cross_platform.md">Installation guide</a>
  &nbsp; · &nbsp; <a href="results/current/">Sample results</a>
  &nbsp; · &nbsp; <a href="https://github.com/Kunling-AI/Sedimentary-Basal-Boundary-Toolkit/releases">Releases</a>
</p>

## Quick start

Extract the source ZIP to a writable folder. Use **Python 3.10 or later** (3.12 recommended). The installer needs internet access once to set up a local environment.

| Platform | Install once | Start the app |
| --- | --- | --- |
| Windows | `platforms\windows\install.cmd` | `platforms\windows\start.cmd` |
| macOS | `sh platforms/macos/install.command` | `sh platforms/macos/start.command` |
| Linux | `sh platforms/linux/install.sh` | `sh platforms/linux/start.sh` |

On Windows, double-click the scripts. On macOS and Linux, run the commands from the project folder and install Tesseract if you need OCR.

The app runs locally in your browser. The interface is in Chinese. Extraction and review work without an API key.

## Workflow

1. **Import** a PDF, a ZIP archive of papers, or a [cropped section](results/current/section_02/input.png).
2. **Review** the trace against the original figure. Check fault crossings, gaps, and flagged connections.
3. **Calibrate** the axes and verify survey endpoints. For time sections, confirm the velocity model before converting two-way travel time to depth.
4. **Export** a 17-column CSV for each section. Fields without sufficient calibration or geographic evidence stay blank.

The [six-panel example](results/current/batch_summary.csv) uses Figure 9 from [Yu et al. (2026)](https://doi.org/10.1016/j.marger.2026.207821). Its archived tables predate the separate travel-time column in the [current CSV format](src/engine/point_table.py).

## Versions

**Current source** · The `main` branch includes build **v64**, with survey endpoint estimation, zero-depth tracing at pinch-outs, and recovery of boundaries beneath labels in vector PDFs.

**Earlier versions** · [v0.1 platform packages](https://github.com/Kunling-AI/Sedimentary-Basal-Boundary-Toolkit/releases/tag/v0.1) · [Previous main snapshot](https://github.com/Kunling-AI/Sedimentary-Basal-Boundary-Toolkit/tree/archive-before-revision-4277db4)

## License

The code is licensed under [Apache 2.0](LICENSE). Third-party publications and figures retain their original terms.

## Project team

This project is led by **Dr. Ze Liu**, head of the [Kunling-AI](https://github.com/Kunling-AI) research group at Ocean University of China.

**Principal contributors** · Chengzhi Jiang, Ze Liu, and Yixun You
