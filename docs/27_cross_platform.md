# Windows / macOS / Linux

三个平台共用同一套 Python 核心代码、网页、示例和 `requirements.txt`。平台差异集中在 `platforms/` 的安装、启动及检查入口，不复制三份源码，也不附带可跨系统复制的虚拟环境。这些是源码发行包，需要首次安装依赖，并非独立的 EXE、DMG 或 AppImage。

| 系统 | 安装 | 启动 | 检查 |
|---|---|---|---|
| Windows | 双击 `platforms/windows/install.cmd` | 双击 `platforms/windows/start.cmd` | 双击 `platforms/windows/check.cmd` |
| macOS | `sh platforms/macos/install.command` | `sh platforms/macos/start.command` | `sh platforms/macos/check.command` |
| Linux | `sh platforms/linux/install.sh` | `sh platforms/linux/start.sh` | `sh platforms/linux/check.sh` |

在仓库根目录运行上述命令。Mac 的 `.command` 也可在赋予执行权限后双击运行：`chmod +x platforms/macos/*.command`。下载 ZIP 如果未保留执行权限，使用表中的 `sh` 命令即可。路径包含空格也可以使用。Windows 原来的中文 CMD 入口仍可用。

## Python 与系统依赖

需要 Python 3.10 或更新版本，建议 Python 3.12。安装脚本在当前项目创建 `.venv`，通过该环境的 pip 安装运行和检查依赖，不使用系统全局 pip。首次安装需要联网。不同操作系统/CPU 架构需要各自重新创建 `.venv`，不要复制 Windows 的 `.venv` 给 Mac 或 Linux。pip 会为当前系统和 CPU 选择相应 wheel；没有 wheel 的旧系统或非主流架构可能需要自行安装编译依赖。

macOS（已安装 Homebrew）：

```sh
brew install python@3.12 tesseract
# 需要中文 OCR 时：
brew install tesseract-lang
sh platforms/macos/install.command
sh platforms/macos/start.command
```

Linux（Ubuntu/Debian，使用发行版 Python 3.10+）：

```sh
sudo apt update
sudo apt install python3 python3-venv python3-pip tesseract-ocr tesseract-ocr-eng
# 需要中文 OCR 时：
sudo apt install tesseract-ocr-chi-sim
sh platforms/linux/install.sh
sh platforms/linux/start.sh
```

其他 Linux 发行版请安装对应的 Python、venv、Tesseract 和语言包，然后使用同样的 `.sh` 入口。Linux 桌面需要浏览器；无桌面环境可用 `sh platforms/linux/start.sh --no-browser` 并在本机访问输出的 localhost 地址。服务仅监听 `127.0.0.1`。

## OCR、PDF 与 API 密钥

Windows 优先使用系统 OCR，失败且已安装 Tesseract 时可回退；macOS/Linux 使用 PATH 中的 `tesseract`。默认识别英文，中文/英文混排可运行：

```sh
TOOLKIT_OCR_LANG=eng+chi_sim sh platforms/linux/start.sh
# macOS 对应将入口改为 platforms/macos/start.command
```

未安装 Tesseract 时仍可进行本地点位编辑；扫描页、轴刻度等 OCR 功能会报告不可用，不将缺失识别结果当作成功。OCR 后端不同可能产生不同文字和标定候选，仍需人工核对。Tesseract 的安装与 TSV 接口见[官方安装说明](https://tesseract-ocr.github.io/tessdoc/Installation.html)和[命令行文档](https://tesseract-ocr.github.io/tessdoc/Command-Line-Usage.html)。

PDF 预览可直接使用 Python 依赖中的 pypdfium2；已安装 Poppler 时继续使用 pdftoppm。Mac/Linux 无需 Windows PowerShell 或 Codex。

Windows 可选 DPAPI 加密保存 API 密钥；macOS/Linux 使用会话内密钥，重启后重新输入，未加入明文永久保存。

## 诊断与独立发行包

安装后使用 `.venv/bin/python tools/manage.py doctor` 检查运行环境（Windows 使用 `.venv/Scripts/python.exe`）。启动参数支持 `--no-browser` 和 `--port 8894`；端口占用时自动尝试后续九个端口。进程在终端前台运行，按 Ctrl+C 停止。

在仓库根目录运行 `python tools/build_platform_packages.py --output ../dist` 生成 Windows、macOS、Linux 三个 ZIP。三个包包括相同源码和参考资料，根目录分别带有本系统的 `install`、`start`、`check` 快捷入口。输出必须放在仓库目录外，以免重复打包。GitHub Actions 的检查流程也会生成三个可下载的发行包。

当前本地验证环境为 Windows。跨平台适配有自动化回归测试；仓库包含 Windows/macOS/Linux 的 CI 配置。CI 的实际运行结果应以 GitHub Actions 页面为准，不能把配置存在视为三个系统都已实机通过。
