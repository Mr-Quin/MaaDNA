[English](README_en.md) | [简体中文](README.md)

<div align="center">
  <img src="icons/icon.png" alt="MaaDNA" width="160">
  <h1>MaaDNA</h1>
</div>

MaaDNA automates Duet Night Abyss (二重螺旋) on Windows. It is built on [MaaFramework](https://github.com/MaaXYZ/MaaFramework) and uses [MXU](https://github.com/MaaXYZ/MXU) as its interface. It recognizes images and text in game screenshots and interacts with the game only through simulated keyboard and mouse input. It does not read game memory or modify game files.

**Risk:** Use automation at your own risk. It may lead to a game account ban. If the game shows an anti-cheat warning, MaaDNA stops immediately and locks all tasks. Confirm that the game is normal, then click 解除锁定 (Unlock) and confirm, or click 解除 next to 解除反作弊锁定 on the 工具 (Tools) page. Only the player can lift the lock.

The interface is available only in Simplified Chinese.

## Requirements

- Official-server Windows client for Duet Night Abyss, with the game language set to Simplified Chinese.
- Game window aspect ratio 16:9, for example 1280×720. Do not maximize a windowed game.
- Run MaaDNA as administrator.
- Do not use the mouse for other tasks while a workflow runs. 实时辅助 is the exception.
- F10 starts a task and F11 stops it. Change keys or global hotkeys under 设置 → 快捷键.

## Installation

1. Download `MaaDNA-win-x86_64-<version>.zip` from the [GitHub releases page](https://github.com/Mr-Quin/MaaDNA/releases).
2. Extract it into an empty folder.
3. Right-click `MaaDNA.exe` and select 以管理员身份运行 (Run as administrator). The app is unsigned; on the first launch, click 更多信息 → 仍要运行 (More info → Run anyway).

`MaaDNA-macos-arm64-<version>.zip` is for Apple-silicon Macs. The game cannot run on macOS; the Mac version is for remote control only. See [docs/remote.md](docs/remote.md).

## First run

1. Open the game, log in, and confirm the game language is Simplified Chinese and the window ratio is 16:9.
2. Start MaaDNA. 设备状态 (Device status) on the right should show that the game is open.
3. In 工作流 (Workflows), click the + button and choose 新建空白工作流 (New blank workflow).
4. In the 添加步骤 (Add step) panel on the right, choose 传送到指定地点 (Teleport) under 日常和养成. If the panel is closed, click 添加步骤 to open it. This step spends nothing, and the teleport point must be unlocked.
5. Click the run button. When the step shows 已完成 (Done) and the character has teleported, the first safe run has succeeded.

You can then use the 日常 or 刷密函 presets, or add your own steps. Before running combat tasks, configure skills, the commission manual and letter rewards under 设置 → 战斗.

## Updating

Do not skip the delete step: files left over from the old version can stop every task with 「资源加载失败」 (failed to load resources).

1. Quit MaaDNA, including its tray icon.
2. Download the new ZIP from GitHub Releases.
3. In the app folder (the one containing `MaaDNA.exe`), delete only the `agent`, `maafw`, `python`, `resource`, `src` and `tasks` folders. Keep the other folders: they hold your settings, lists, run history and other personal data, which the ZIP does not include.
4. Extract the new ZIP into that folder, replacing files with the same name.

## Documentation

Detailed documentation is in Simplified Chinese.

- [docs/usage.md](docs/usage.md): workflows, every step option, inventory, schedules, notifications, run history
- [docs/remote.md](docs/remote.md): remote control and web interface
- [docs/agents.md](docs/agents.md): agent control and MCP
- [docs/development.md](docs/development.md): building from source, contributing, tests, pre-commit checks
- [docs/game-knowledge.md](docs/game-knowledge.md): game screens and notes
- [AGENTS.md](AGENTS.md): conventions for developers and agents

## Credits and licence

MaaDNA is based on [BnanZ0/ok-duet-night-abyss](https://github.com/BnanZ0/ok-duet-night-abyss) v1.6.8, has since been rewritten, and is maintained independently. The two projects are not affiliated; do not report issues with MaaDNA to the original author. The core auto-fishing logic was written by @无敌大蜜瓜 on Bilibili.

Built on [MaaFramework](https://github.com/MaaXYZ/MaaFramework). Thanks also to [MXU](https://github.com/MaaXYZ/MXU), [MaaCommonAssets](https://github.com/MaaXYZ/MaaCommonAssets) and [DNA Builder](https://github.com/pa001024/dna-builder) for the interface, OCR model and item data.

Licensed under AGPL-3.0. See [LICENSE](LICENSE) and [NOTICE.md](NOTICE.md) for third-party components and their licences.
