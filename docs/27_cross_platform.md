# Installation and platform support

Use a writable directory and Python 3.10 or later. Python 3.12 is recommended. Each installation gets its own `.venv` with the dependencies in `requirements.txt` and `requirements-test.txt`. Internet access is required for the initial installation.

## Platform launchers

The following commands work from the repository root and from all three extracted packages. Release ZIPs also include shorter launchers at the top level. For a ZIP, run the top-level install script once, then use the start script for subsequent sessions.

| System | Install | Start | Run checks |
|---|---|---|---|
| Windows | `platforms/windows/install.cmd` | `platforms/windows/start.cmd` | `platforms/windows/check.cmd` |
| macOS | `sh platforms/macos/install.command` | `sh platforms/macos/start.command` | `sh platforms/macos/check.command` |
| Linux | `sh platforms/linux/install.sh` | `sh platforms/linux/start.sh` | `sh platforms/linux/check.sh` |

### Windows

Install Python with support for the Python launcher or add Python to PATH. Double-click the Windows install script and then the start script. Windows uses its native OCR engine when available. It also supports encrypted API key storage through DPAPI.

### macOS

With Homebrew, run `brew install python@3.12 tesseract`. For additional OCR languages, run `brew install tesseract-lang`. Run the macOS commands above in Terminal. Using `sh` works even if the ZIP extractor did not preserve execution permissions.

### Linux

On Ubuntu or Debian with Python 3.10 or later, install the prerequisites before running the Linux scripts.

```sh
sudo apt update
sudo apt install python3 python3-venv python3-pip tesseract-ocr tesseract-ocr-eng
```

For Simplified Chinese, add `tesseract-ocr-chi-sim`. On other distributions, use the equivalent packages.

## Local service and OCR

The server listens on the loopback interface. The default port is 8899. Use the address printed at startup. On macOS and Linux, pass `--no-browser` for a terminal-only session or `--port 8900` to specify a port. Stop the foreground server with Ctrl+C.

Tesseract must be available on PATH for macOS and Linux OCR. English is the default. For mixed English and Simplified Chinese text, install both language packs and run `TOOLKIT_OCR_LANG=eng+chi_sim sh platforms/linux/start.sh` or use the equivalent macOS launcher. See the [Tesseract installation guide](https://tesseract-ocr.github.io/tessdoc/Installation.html). Review labels and calibration because OCR engines can produce different results.

Local point editing works without OCR. PDF previews use pdftoppm when available and fall back to pypdfium2. On macOS and Linux, optional API keys stay in memory for the current session.

## Diagnostics and packaging

Run `.venv/bin/python tools/manage.py doctor` on macOS or Linux, or `.venv/Scripts/python.exe tools/manage.py doctor` on Windows. Install Node.js to include the front-end checks. The test report is written to `runtime/tests/test_results.json`.

To build the three source ZIPs, run `python tools/build_platform_packages.py --output ../dist`. Choose an output directory outside the repository. The packages omit local job history, virtual environments, caches and credentials.
