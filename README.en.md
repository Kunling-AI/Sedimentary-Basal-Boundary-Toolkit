# Sedimentary Basal Boundary Toolkit

## Project team and version

Project lead: Ze Liu (刘泽), Kunling-AI. Principal contributors: 姜承志、刘泽、尤逸迅。

The `main` branch contains the revised v64 source. The previous main is preserved as `archive-before-revision-4277db4`. The v0.1 downloads below are from the earlier version.

Trace the base of sedimentary units in geological and seismic sections, check the trace against the source figure, and export a CSV point table for each section. The toolkit runs in a local browser and accepts paper PDFs, ZIP archives and cropped figures.

## Download v0.1

| System | Download | Install | Start |
|---|---|---|---|
| Windows | [Windows ZIP](https://github.com/Kunling-AI/Sedimentary-Basal-Boundary-Toolkit/releases/download/v0.1/sedimentary-basal-boundary-toolkit-windows.zip) | Double-click `install.cmd` | Double-click `start.cmd` |
| macOS | [macOS ZIP](https://github.com/Kunling-AI/Sedimentary-Basal-Boundary-Toolkit/releases/download/v0.1/sedimentary-basal-boundary-toolkit-macos.zip) | `sh install.command` | `sh start.command` |
| Linux | [Linux ZIP](https://github.com/Kunling-AI/Sedimentary-Basal-Boundary-Toolkit/releases/download/v0.1/sedimentary-basal-boundary-toolkit-linux.zip) | `sh install.sh` | `sh start.sh` |

Extract the ZIP to a writable directory. Install Python 3.10 or later (3.12 recommended), then run the installation step once with internet access. On macOS and Linux, run the commands in a terminal from the extracted directory. The installer creates a local Python environment.

For OCR on macOS or Linux, install Tesseract and the language data you need. The application interface and the detailed field guides are in Chinese.

[Installation guide](docs/27_cross_platform.md) · [Release notes](https://github.com/Kunling-AI/Sedimentary-Basal-Boundary-Toolkit/releases/tag/v0.1) · [Earlier releases](https://github.com/Kunling-AI/Sedimentary-Basal-Boundary-Toolkit/releases)

## What's new in v0.1

- **Panel coordinates.** The top-left corner of each plot defines the origin. Distance increases to the right and depth increases downward. Reviewers can move the origin without moving the traced points.
- **Depth and travel time.** The toolkit prefers depth values supported by the source figure. For time sections, it preserves two-way travel time until you confirm the velocity curve and reference values.
- **Boundary tracing.** The updated workflow handles exposed basement between sediment bodies, checks material contacts and preserves gaps where annotations hide the boundary.
- **Batch review.** Each paper shows its current processing stage and progress. The batch view loads history and status in parallel, and the extraction engine reuses geometry calculations.

## From a paper to a point table

1. Open the extraction view, import a PDF or ZIP, and select the papers to process. For a cropped section, use the image workflow.
2. Review the selected figures and compare each traced boundary with the original. Check flagged connections, adjust the plot origin and correct points where needed.
3. Review the horizontal scale and vertical axis. If the figure uses two-way travel time, confirm the conversion inputs before calculating depth.
4. Where a survey map is available, bind the start, bends and end of the route to the corresponding profile points.
5. Export the 17-column CSV tables or download the results grouped by section. Missing calibration or geographic evidence leaves the corresponding fields blank.

Extracted traces are candidates for review. A model API key is optional for local processing. Local jobs and settings live in `runtime/`. Keep that directory when upgrading and create a fresh environment for each operating system.

## Working with the repository

The three downloads share the same source tree. If you cloned the repository or downloaded GitHub's automatic source archive, use the [platform launchers](docs/27_cross_platform.md). The release ZIPs add shortcuts at the top level.

| Directory | Contents |
|---|---|
| [Examples](examples/) | Sample papers, figures and job configurations |
| [Reference results](results/current/) | Six sections with point tables and review data |
| [Workflows](workflows/) | Command-line entry points and their scope |
| [Source](src/) | Web interface, PDF import, extraction and navigation |
| [Tests](tests/) | Regression checks for the engine, exports and interface |
| [Documentation](docs/) | Detailed algorithm notes and operating instructions |

The source distribution dated December 15, 2026 identifies its application build as `20261128-panel-boundary-zero-v62`. The GitHub release tag is `v0.1`.
