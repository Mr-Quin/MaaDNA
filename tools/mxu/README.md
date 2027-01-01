# MXU 补丁

本目录包含把 MXU v2.13.1 改成 MaaDNA 界面所需的全部内容：

- `*.patch`：对 MXU 原有文件的修改。部分补丁修改了相同的文件，需按文件名顺序应用。
- `new/`：MXU 中没有的文件，路径与 MXU 源码一致。其中 `run_plan.rs` 和 `steps.rs` 负责决定并提交工作流的下一个步骤。
- `ui/`：MaaDNA 界面的源码，对应 MXU 源码的 `src/maadna`。
- `prepare.py`：将以上内容和 `icons` 文件夹中的图标放入 MXU 源码。

`hotkeys.patch` 将开始任务和停止任务的全局快捷键分开注册。在原版 MXU 中，若开始任务的快捷键已被其他程序占用，停止任务的快捷键也无法使用。

`web-guard.patch` 限制访问网页界面的请求来源。原版 MXU 的网页界面接受来自任意网站的请求，网站可借此运行本机程序。应用补丁后，网页界面只接受来自 MXU 自身页面和非浏览器客户端的请求。未开启「允许局域网访问」时，主机名仅可使用 `localhost`、`127.0.0.1` 或 `[::1]`。开启后，还可使用 IP 地址和局域网内的电脑名称。

`defaults.patch` 修改默认设置，关闭网页界面，启用全局快捷键。由于 MaaFramework 出错时保存的截图未遮挡账号信息，应用补丁后，MaaFramework 默认不在出错时保存截图。

`tray.patch` 为 MXU 添加启动参数 `--tray`。使用该参数启动时，MXU 仅在系统托盘中显示图标，不弹出窗口，也不会触发「开机自动执行」。左键单击托盘图标可打开窗口。关闭窗口后，MXU 返回系统托盘，不退出程序。

`web-remote.patch` 将主界面替换为 `ui/` 中的界面，只保留简体中文，去掉不再使用的页面入口，在窗口右上角添加电脑选择菜单并支持管理远程电脑，同时将网页界面的任务启停操作交由 MXU 主窗口处理。在原版 MXU 中，网页界面负责运行前置程序、建立连接和启动任务，若中途断开连接，任务便无法启动。应用补丁后，网页界面只向主窗口发送请求，即使主窗口已隐藏到系统托盘，也能启动和停止任务。若 MXU 已在运行，再次使用 `--autostart` 启动时，现有实例会启动任务。定时任务改用系统计时器，窗口隐藏后仍可按时执行。

程序内更新由 `ui/update.ts` 检查和下载，由 MXU 原有的安装程序替换文件。补丁使安装期间窗口保持响应，替换文件时退出会等到替换完成，下载只在连续 60 秒没有数据时超时。

`without-skins.patch` 去掉对 MXU 内置角色皮肤的引用。皮肤中的图片和短视频部分采用 CC BY-NC-SA 4.0 许可证，要求署名且不得商用，另有部分版权归属尚未核实或存在争议，因此 MaaDNA 不随包分发这些素材。`prepare.py` 删除皮肤图片、皮肤组件和 MaaDNA 不使用的 MXU 原版设置页面。

`new/src-tauri/src/web_access.rs` 负责检查访问码。局域网内的其他设备必须先提交访问码，来自本机的请求（包括远程控制的 SSH 隧道）不检查。访问码保存在用户文件夹的 `.config/MaaDNA/web-access`，不在 `config` 中，因此不会随「导出日志」打包。

1. 在 Windows 上安装 Node.js、pnpm、Rust 和 MSVC 构建工具。
2. 打开 PowerShell，下载 MXU v2.13.1 的源码并进入源码目录。

   ```powershell
   git clone --branch v2.13.1 --depth 1 https://github.com/MaaXYZ/MXU.git
   cd MXU
   ```

3. 将以下命令中的 `C:\MaaDNA` 替换为本仓库的实际路径，应用补丁并放入新增的文件、界面源码和图标。

   ```powershell
   python "C:\MaaDNA\tools\mxu\prepare.py" .
   ```

4. 安装依赖并构建 MXU。

   ```powershell
   pnpm install
   pnpm tauri build --no-bundle
   ```

5. 运行以下命令，生成 Rust 和 npm 组件的许可证列表。

   ```powershell
   python "C:\MaaDNA\tools\mxu\licenses.py" . src-tauri\target\release\THIRD-PARTY.txt
   ```

6. 将 `src-tauri/target/release` 中的 `mxu.exe` 和 `THIRD-PARTY.txt` 一起压缩为 ZIP 文件。运行 `tools/install.py` 时，将该压缩包的路径传给 `--mxu`。使用 `--package` 时，压缩包中必须包含 `THIRD-PARTY.txt`。

在 Mac 上安装 Node.js、pnpm、Rust 和 Xcode 命令行工具后，按步骤 2 在终端中下载并进入 MXU 源码目录。将下列命令中的 `~/MaaDNA` 替换为本仓库的实际路径，准备源码、构建 MXU，并生成 Rust 和 npm 组件的许可证列表。`THIRD-PARTY.txt` 为必需文件，路径必须为 `src-tauri/target/release/bundle/macos/mxu.app/Contents/Resources/THIRD-PARTY.txt`。运行 `tools/install.py` 时，直接将生成的 `src-tauri/target/release/bundle/macos/mxu.app` 的路径传给 `--mxu`，无需压缩。

```sh
python3 ~/MaaDNA/tools/mxu/prepare.py .
pnpm install
pnpm tauri build --bundles app --no-sign
python3 ~/MaaDNA/tools/mxu/licenses.py . src-tauri/target/release/bundle/macos/mxu.app/Contents/Resources/THIRD-PARTY.txt
```

修改 `new/`、`ui/` 或补丁后，在 MXU 源码目录中运行以下命令，与 GitHub 上的检查相同。标有 `ignore` 的测试需要 MaaFramework 的运行库，路径在 `MXU_TEST_MAA_LIBRARY` 中填写。

```sh
pnpm build
node --import tsx --test tests/scheduleService.test.ts $(cd ~/MaaDNA/tools/mxu/new && ls tests/*.test.ts)
cd src-tauri && cargo test --lib -- commands::run_plan commands::steps commands::run_history commands::types notice run_requests split_args web_access web_server
```

MaaDNA 的构建、运行要求与提交前检查见 [docs/development.md](../../docs/development.md)。

MXU 和这些补丁均采用 AGPL-3.0 许可证。
