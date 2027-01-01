# 第三方组件声明

MaaDNA 采用 AGPL-3.0 许可证，许可证全文见安装包中的 `LICENSE`；源代码见 <https://github.com/Mr-Quin/MaaDNA>，安装包对应同名版本标签。

安装包包含以下第三方组件。

| 组件 | 版本 | 许可证 | 版权 | 安装包 |
| --- | --- | --- | --- | --- |
| [ok-duet-night-abyss](https://github.com/BnanZ0/ok-duet-night-abyss) | v1.6.8 | AGPL-3.0 | BnanZ0 及贡献者 | Windows、Mac |
| [MXU](https://github.com/MaaXYZ/MXU) | v2.13.1 | AGPL-3.0 | MistEO 及贡献者 | Windows、Mac |
| [DNA Builder](https://github.com/pa001024/dna-builder) | 09db1077d36020021b4c7af529103fbd75117176 | MIT | Copyright (c) 2025-2026 pa001024 | Windows、Mac |
| [Python](https://www.python.org/) | 3.12 | PSF-2.0 | Python Software Foundation | Windows、Mac |
| [MaaCommonAssets](https://github.com/MaaXYZ/MaaCommonAssets) | dabcd4681ac990dc4361de26416d986abd80e4aa | MIT | Copyright (c) 2023 MAA | Windows |
| [maafw](https://github.com/MaaXYZ/MaaFramework) | 6.0.0 | LGPL-3.0 | MaaXYZ 及贡献者 | Windows |
| [numpy](https://github.com/numpy/numpy) | 2.5.5 | BSD-3-Clause | Copyright (c) 2005-2025, NumPy Developers | Windows |
| [opencv-python-headless](https://github.com/opencv/opencv-python) | 4.14.0.94 | MIT、Apache-2.0 | Olli-Pekka Heinisuo、OpenCV 团队 | Windows |
| [strenum](https://github.com/irgeek/StrEnum) | 0.5.0 | MIT | Copyright (c) 2019 James C Sinclair | Windows |

## 说明

- **ok-duet-night-abyss**：MaaDNA 基于该项目改写，部分识别模板来自该项目。
- **MXU**：安装包中的界面程序基于 MXU 修改而成，修改于 2026 年，修改内容和构建方法见源代码中的 `tools/mxu` 文件夹。编译进该程序的 Rust 和 npm 组件及其许可证见 `THIRD-PARTY.txt`。
- **DNA Builder**：`src/inventory/catalog.json` 中的物品数据整理自该项目。安装包带有 `icons` 文件夹时，其中的图标也下载自该项目，图标版权归游戏开发商所有。
- **Python**：包含 [OpenSSL](https://www.openssl.org/)（Apache-2.0）、[SQLite](https://www.sqlite.org/)（公有领域）、[XZ Utils](https://tukaani.org/xz/)（0BSD）、[bzip2](https://sourceware.org/bzip2/)（bzip2-1.0.6）、[libffi](https://github.com/libffi/libffi)（MIT）和 [Tcl/Tk](https://www.tcl-lang.org/)（TCL）等组件。
- **MaaCommonAssets**：`resource/base/model/ocr` 中的文字识别模型为 PP-OCRv5，来自 [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR)，采用 Apache-2.0 许可证，版权归 PaddlePaddle Authors 所有。
- **maafw**：即 MaaFramework，位于 `maafw` 文件夹，未作修改，可替换为其他兼容版本。该文件夹还包含其使用的 [ONNX Runtime](https://github.com/microsoft/onnxruntime)（MIT，Copyright (c) Microsoft Corporation）、[FastDeploy](https://github.com/MaaXYZ/FastDeploy)（Apache-2.0）、[OpenCV](https://github.com/opencv/opencv)（Apache-2.0）、[Dawn](https://github.com/google/dawn)（BSD-3-Clause）、[DirectX Shader Compiler](https://github.com/microsoft/DirectXShaderCompiler)（NCSA）和 Microsoft DirectML，以及微软 Visual C++ 运行库。
- **游戏素材**：游戏名称、角色、图标等游戏素材的版权归游戏开发商所有。本项目与游戏官方无关。

## 许可证全文

- AGPL-3.0：见安装包中的 `LICENSE`。
- MXU 中的 Rust 和 npm 组件：见 `THIRD-PARTY.txt`，其中包含 MIT、Apache-2.0、MPL-2.0 等许可证的全文。
- Python：Windows 版见 `python/LICENSE.txt`，Mac 版见 `python/lib/python3.12/LICENSE.txt`。
- maafw、numpy、opencv-python-headless、strenum：见 `python/Lib/site-packages` 中以各组件名称开头的 `.dist-info` 文件夹。其中，maafw 的文件夹包含 LGPL-3.0 全文，numpy 的文件夹包含 GPL-3.0 全文，opencv-python-headless 的文件夹包含 Apache-2.0 和 LGPL-2.1 全文。
- 安装包的 `licenses` 文件夹中包含 Dawn、DirectX Shader Compiler、bzip2、libffi 和 Tcl/Tk 的许可证全文，以及 OpenSSL、FastDeploy 和 PaddleOCR 所用的 Apache-2.0 许可证全文（`Apache-2.0.txt`）。
- DNA Builder、MaaCommonAssets 和 ONNX Runtime 均采用 MIT 许可证，版权声明见上文，全文如下。

```text
MIT License

Copyright (c) 2025-2026 pa001024

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
