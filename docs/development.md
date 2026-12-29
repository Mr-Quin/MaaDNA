# 开发与构建

本页说明如何从源码构建 MaaDNA、参与开发、运行测试和提交前检查。各层的职责以及如何把手动操作做成自动化任务见 [AGENTS.md](../AGENTS.md)。

## 从源码构建

1. 在 Windows 上安装 [uv](https://docs.astral.sh/uv/getting-started/installation/)，下载本仓库的完整源码。
2. 从 [MXU 发布页](https://github.com/MaaXYZ/MXU/releases)下载 Windows 版 ZIP 压缩包，无需解压。MaaDNA 的界面全部由补丁提供。MXU 官方压缩包仍可运行任务，但界面是 MXU 原来的，没有「持有清单」页，无法使用[远程控制](remote.md)，停止任务的快捷键也可能失效。如需使用完整界面和上述功能，请参阅 [MXU 补丁](../tools/mxu/README.md)。
3. 从 [MaaCommonAssets](https://github.com/MaaXYZ/MaaCommonAssets/tree/main/OCR/ppocr_v5/zh_cn) 下载 PP-OCRv5 简体中文模型。请保留整个 `zh_cn` 文件夹，其中应包含 `det.onnx`、`rec.onnx` 和 `keys.txt`。
4. （可选）在仓库根目录执行一次 `uv run tools/icons.py`，从开源项目 [DNA Builder](https://github.com/pa001024/dna-builder) 下载约 275 个游戏图标（共约 1.3 MB）到 `assets/icons`。图标的版权归游戏开发商所有，本仓库不包含这些图标。若跳过此步，「持有清单」页会用各项名称的第一个字代替图标。

在仓库根目录打开 PowerShell，将以下命令中的两个路径替换为压缩包和模型文件夹的实际路径后执行。

```powershell
uv run --managed-python --no-project --python 3.12 python tools/install.py --mxu "C:\Downloads\MXU.zip" --ocr "C:\Downloads\zh_cn"
```

构建完成后，右键单击 `install\MaaDNA.exe`，选择「以管理员身份运行」。

下文中的「程序目录」指 `MaaDNA.exe` 所在的文件夹，默认为仓库根目录下的 `install`。

如需生成 Windows 安装包和同名的 JSON 校验文件，请在上述 `tools/install.py` 命令末尾加上 `--package dist`。此时，`--out` 指定的文件夹必须为空。安装包不包含 `config`、`debug`，因此更新不会覆盖玩家的设置。

如需打包 Mac 版，请在 Mac 上按 [MXU 构建说明](../tools/mxu/README.md)构建 `MXU.app`，然后在仓库根目录执行以下命令。生成的压缩包位于 `dist` 文件夹中。

```sh
uv run --managed-python --no-project --python 3.12 python tools/install.py --mxu <MXU.app 路径>
```

GitHub 上的 `Build` 工作流会完成全部构建。推送以 `v` 开头的标签时，工作流会创建草稿版本，需手动发布。发布时请同时上传 Windows 安装包和同名的 `.json` 文件；连接未安装 MaaDNA 的远程电脑时，会按本机版本下载这两个文件。

## 参与开发

[AGENTS.md](../AGENTS.md) 介绍了各层的职责，以及如何把手动操作做成自动化任务。

### 目录结构

| 路径 | 内容 |
| --- | --- |
| [assets/interface.json](../assets/interface.json) | MXU 的控制器、资源、任务分组和程序入口配置 |
| [assets/tasks](../assets/tasks) | 任务、选项、全局设置和预设 |
| [assets/resource/base/pipeline](../assets/resource/base/pipeline) | 以 Pipeline JSON 定义的菜单操作（`Interface`）、奖励领取（`Claim`）、关卡流程（`Mission`），以及沉浸式戏剧、狩月人、钓鱼和传送（`Play`） |
| [agent/custom](../agent/custom) | MaaFramework 自定义识别和动作 |
| [agent/mcp.py](../agent/mcp.py) | 智能体接入 MaaDNA 的 MCP 入口 |
| [src/device](../src/device) | 截图与输入，`src` 中唯一直接调用 MaaFramework 的一层 |
| [src/nav](../src/nav) | 游戏菜单导航和地图传送 |
| [src/walk](../src/walk) | 小地图识别与角色移动 |
| [src/run](../src/run) | 单局战斗 |
| [src/play](../src/play) | 沉浸式戏剧、狩月人、钓鱼和机关 |
| [src/remote](../src/remote)、[agent/remote.py](../agent/remote.py) | 远程控制客户端，以及在远程电脑上启动 MaaDNA 的程序 |
| [src/session](../src/session) | 智能体会话、操作限制、录制和 MCP 协议 |
| [tools](../tools) | 构建与资源检查脚本 |

Pipeline 中以 `__` 开头的节点仅供所在文件内部使用。

### 测试

项目使用 Python 3.12 或更高版本。在仓库根目录安装依赖。

```powershell
uv sync
```

每次运行一个测试文件。例如，运行 `tests/test_job.py`。

```powershell
uv run python -m unittest tests.test_job
```

文字识别相关的测试需要 PP-OCRv5 简体中文模型。请将[构建时使用的模型](https://github.com/MaaXYZ/MaaCommonAssets/tree/main/OCR/ppocr_v5/zh_cn)放到以下目录，缺少模型时相关测试会失败。

```text
assets/resource/base/model/ocr/
├── det.onnx
├── rec.onnx
└── keys.txt
```

CI 中每个测试文件单独运行，配置见 `.github/workflows/tests.yml`。`tools/mxu/` 下的改动会在应用补丁的 MXU 源码目录中测试，配置见 `.github/workflows/window.yml`，命令见 [tools/mxu/README.md](../tools/mxu/README.md)。

### 提交前检查

在仓库根目录运行以下命令。

```powershell
uvx ruff check .
uvx ruff format .
python tools/check.py
python .github/check_repo.py
```

`tools/check.py` 检查节点、图片、自定义动作、识别、任务和选项的引用，以及输入项的校验规则和默认值。若需同时检查 JSON 文件是否符合 MaaFramework 的格式要求，可传入 MaaFramework 源码中 `tools` 目录的路径。

```powershell
uv run --with jsonschema --with referencing python tools/check.py "C:\Downloads\MaaFramework\tools"
```

`.github/check_repo.py` 检查仓库中是否包含本机路径、邮箱地址、内网地址、程序运行时生成的文件或未登记的二进制文件。

请勿提交游戏截图。确需添加图片时，请先确认图片中不含个人信息，再用 `git add -f` 添加图片，然后运行 `python .github/check_repo.py --accept` 登记。
