[English](README_en.md) | [简体中文](README.md)

<div align="center">
  <img src="icons/icon.png" alt="MaaDNA" width="160">
  <h1>MaaDNA</h1>
</div>

MaaDNA automates Duet Night Abyss (二重螺旋) on Windows. It is built on [MaaFramework](https://github.com/MaaXYZ/MaaFramework) and uses [MXU](https://github.com/MaaXYZ/MXU) as its interface. It recognizes images and text in game screenshots and interacts with the game only through simulated keyboard and mouse input. It does not read game memory or modify game files.

**Risk:** Use automation at your own risk. It may lead to a game account ban. If the game shows an anti-cheat warning, MaaDNA stops immediately and locks all tasks. Confirm that the game is normal, then click 解除锁定 (Unlock) and confirm, or click 解除 next to 解除反作弊锁定 on the 工具 (Tools) page. Only the player can lift the lock.

The interface is available only in Simplified Chinese.

## Requirements

- Official-server Windows client for Duet Night Abyss, with the game language set to Simplified Chinese in the game's own settings. All game menus are then in Chinese.
- Game window aspect ratio 16:9, for example 1280×720. Do not maximize a windowed game.
- Run MaaDNA as administrator.
- Do not use the mouse for other tasks while a workflow runs. 实时辅助 (Live assist) on the 工具 (Tools) page is the exception: it helps while you play.
- F10 starts a task and F11 stops it, also while the game window is in front. Change them under 设置 → 快捷键 (Settings → Hotkeys).

## Installation

1. Download `MaaDNA-win-x86_64-<version>.zip` from the newest version on the [GitHub releases page](https://github.com/Mr-Quin/MaaDNA/releases). The file is under Assets; Source code is not the program.
2. Extract it into an empty folder.
3. Right-click `MaaDNA.exe` and select 以管理员身份运行 (Run as administrator). The app is unsigned; on the first launch, click 更多信息 → 仍要运行 (More info → Run anyway). Windows then asks whether an app from an unknown publisher may make changes; click Yes if you downloaded it from the page above.

`MaaDNA-macos-arm64-<version>.zip` is for Apple-silicon Macs. The game cannot run on macOS; the Mac version is for remote control only. See [docs/remote.md](docs/remote.md).

## First run

The first launch opens the 开始使用 (Getting started) page.

1. Open the game, log in and stay in the open world. Item 1 on the page then shows 已检测到游戏 (Game detected).
2. Click 开始检查 (Start check). MaaDNA opens and closes the game's main menu once and spends nothing. When it succeeds, the page shows 检查通过 (Check passed).
3. For a first real task that spends nothing, open 持有清单 (Inventory) on the left, click the arrow next to 更新清单 (Update lists) and choose 更新角色和武器清单 (Update characters and weapons). It takes about a minute.
4. Before running combat tasks, choose skills, commission manuals and letter rewards under 设置 → 战斗 (Settings → Combat).

To run a workflow, open it under 工作流 (Workflows) and click 运行 (Run) at the top of the page. The presets are 日常 (Daily) and 刷密函 (Letter farming). Both use up commission letters (密函), and Daily also hands in items unless you untick 声名 (Renown) in 领取奖励 (Claim rewards). The line below the run button lists what a run will use.

Buying letters, crafting weapons, unlocking characters and 获取角色和武器 (Get characters and weapons) only list a plan until you choose the option that spends. Features marked 实验性 are experimental: they have not been fully tested in the game.

## Updating

Do not skip the delete step: files left over from the old version can stop every task with 「资源加载失败」 (failed to load resources).

1. Quit MaaDNA, including its tray icon.
2. Download the new ZIP from GitHub Releases.
3. In the app folder (the one containing `MaaDNA.exe`), delete only the `agent`, `maafw`, `python`, `resource`, `src` and `tasks` folders. Keep the other folders: they hold your workflows, schedules, settings, lists and run history, which the ZIP does not include. You can copy the `config` folder elsewhere first as a backup.
4. Extract the new ZIP into that same folder, not into a subfolder, replacing files with the same name.
5. Run `MaaDNA.exe` as administrator again, then check the version under 设置 → 关于 (Settings → About) and your workflows.

## Troubleshooting

The reason for a failure is shown on the step and under 运行记录 (Run history).

| Message | What to do |
| --- | --- |
| 游戏窗口的宽高比不是 16:9 (window is not 16:9) | Choose a 16:9 resolution such as 1280×720 and do not maximize the window |
| 需要管理员权限 (administrator rights needed) | Close MaaDNA and run it as administrator |
| 未检测到游戏，请先打开并登录 (game not found) | Open the game, log in and run again |
| 无法打开目标界面 (could not open the target screen) | Set the game language to Simplified Chinese, return to the open world and run again |
| 检测到反作弊提示 (anti-cheat warning) | Confirm that the game is normal, then click 解除锁定 (Unlock) |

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
