# MXU 补丁

本目录下有五个适用于 MXU v2.13.1 的补丁，以及 MaaDNA 界面的源码文件夹 `ui/`。部分补丁修改了相同的文件，需按文件名顺序应用。

`ui/` 包含 MaaDNA 界面的源码，构建时复制到 MXU 源码的 `src/maadna`。

`hotkeys.patch` 将开始任务和停止任务的全局快捷键分开注册。在原版 MXU 中，若开始任务的快捷键已被其他程序占用，停止任务的快捷键也无法使用。

`web-guard.patch` 限制访问网页界面的请求来源。原版 MXU 的网页界面接受来自任意网站的请求，网站可借此运行本机程序。应用补丁后，网页界面只接受来自 MXU 自身页面和非浏览器客户端的请求。未开启「允许局域网访问」时，主机名仅可使用 `localhost`、`127.0.0.1` 或 `[::1]`。开启后，还可使用 IP 地址和局域网内的电脑名称。

`defaults.patch` 修改默认设置，关闭网页界面，启用全局快捷键。由于 MaaFramework 出错时保存的截图未遮挡账号信息，应用补丁后，MaaFramework 默认不在出错时保存截图。

`tray.patch` 为 MXU 添加启动参数 `--tray`。使用该参数启动时，MXU 仅在系统托盘中显示图标，不弹出窗口，也不会触发「开机自动执行」。左键单击托盘图标可打开窗口。关闭窗口后，MXU 返回系统托盘，不退出程序。

`web-remote.patch` 将主界面替换为 `ui/` 中的界面，只保留简体中文，去掉不再使用的页面入口，在窗口右上角添加电脑选择菜单并支持管理远程电脑，同时将网页界面的任务启停操作交由 MXU 主窗口处理。在原版 MXU 中，网页界面负责运行前置程序、建立连接和启动任务，若中途断开连接，任务便无法启动。应用补丁后，网页界面只向主窗口发送请求，即使主窗口已隐藏到系统托盘，也能启动和停止任务。若 MXU 已在运行，再次使用 `--autostart` 启动时，现有实例会启动任务。定时任务改用系统计时器，窗口隐藏后仍可按时执行。

1. 在 Windows 上安装 Node.js、pnpm、Rust 和 MSVC 构建工具。
2. 打开 PowerShell，下载 MXU v2.13.1 的源码并进入源码目录。

   ```powershell
   git clone --branch v2.13.1 --depth 1 https://github.com/MaaXYZ/MXU.git
   cd MXU
   ```

3. 将以下命令中的路径替换为本仓库中 `tools/mxu/` 的实际路径，应用这些补丁。

   ```powershell
   git apply (Get-ChildItem "C:\MaaDNA\tools\mxu\*.patch" | Sort-Object Name).FullName
   ```

4. 将本仓库 `tools/mxu/ui` 文件夹复制到 MXU 源码目录下的 `src\maadna`。

   ```powershell
   Copy-Item "C:\MaaDNA\tools\mxu\ui" -Destination ".\src\maadna" -Recurse
   ```

5. 将本仓库 `icons` 文件夹中的 `icon.png` 和 `icon.ico` 复制到 MXU 源码目录下的 `src-tauri\icons`，覆盖原文件，使构建后的程序使用 MaaDNA 的图标。

   ```powershell
   Copy-Item "C:\MaaDNA\icons\icon.png", "C:\MaaDNA\icons\icon.ico" -Destination ".\src-tauri\icons" -Force
   ```

6. 安装依赖并构建 MXU。

   ```powershell
   pnpm install
   pnpm tauri build --no-bundle
   ```

7. 将生成的 `src-tauri/target/release/mxu.exe` 压缩为 ZIP 文件。运行 `tools/install.py` 时，将该压缩包的路径传给 `--mxu`。

在 Mac 上安装 Node.js、pnpm、Rust 和 Xcode 命令行工具后，按步骤 2 在终端中下载并进入 MXU 源码目录。将下列命令中的 `~/MaaDNA` 替换为本仓库的实际路径，应用相同的补丁、复制界面源码和图标并构建 MXU。运行 `tools/install.py` 时，直接将生成的 `src-tauri/target/release/bundle/macos/mxu.app` 的路径传给 `--mxu`，无需压缩。

```sh
repo=~/MaaDNA
git apply "$repo/tools/mxu/"*.patch
cp -R "$repo/tools/mxu/ui" src/maadna
cp "$repo/icons/icon.png" "$repo/icons/icon.ico" ./src-tauri/icons/
pnpm install
pnpm tauri build --bundles app --no-sign
```

MXU 和这些补丁均采用 AGPL-3.0 许可证。
