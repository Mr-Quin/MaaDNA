<div align="center">
  <img src="docs/images/banner.png" alt="MaaDNA, automation for Duet Night Abyss">
  <p><a href="README.md">简体中文</a> · English · <a href="https://github.com/Mr-Quin/MaaDNA/releases">Download</a></p>
</div>

MaaDNA is an automation tool for Duet Night Abyss (二重螺旋), built on [MaaFramework](https://github.com/MaaXYZ/MaaFramework). Line up your tasks and press run, and it clears missions, claims rewards and keeps track of what you own.

The app and its detailed documentation are in Simplified Chinese.

## Features

### Workflows

Two workflows are included, 日常 (Daily) and 刷密函 (Letter farming). Add, remove, reorder and configure their steps, or run them on a schedule. Steps cover missions such as commission letters, Night Voyage and Immersive Theatre, as well as claiming rewards, buying letters, crafting weapons and fishing.

![The Daily workflow and the steps you can add](docs/images/workflow.png)

### Inventory

Reads your characters, weapons, demon wedges and materials from the game, and shows what you lack and what you have spare. Buying letters and farming wedges take it into account.

![The weapon inventory](docs/images/inventory.png)

### Runs

See the progress and time left of each step, and skip the ones still to come. Results and screenshots are kept in the run history.

You can also [control the gaming PC](docs/remote.md) from another Windows PC or a Mac.

MaaDNA works by reading the screen and simulating mouse and keyboard input. It does not read game memory or change game files.

## Getting started

1. Open the official Windows client, log in, set the game language to Simplified Chinese and the window to 16:9.
2. [Download](https://github.com/Mr-Quin/MaaDNA/releases) the newest `MaaDNA-win-x86_64-<version>.zip` and extract it into an empty folder.
3. Right-click `MaaDNA.exe` and run it as administrator.
4. On the 开始使用 (Getting started) page, click 开始检查 (Start check). When it passes, open 日常 (Daily), look over the steps and run it.

![The Getting started page](docs/images/start.png)

See the [installation guide](docs/install_en.md) for details, updating and troubleshooting.

## Before you use it

- **Your account may be banned.** The game forbids third-party tools, and the risk is yours.
- **The included workflows use up items.** Both spend commission letters, and Daily also hands in the items that 惠赠 (Renown gifts) asks for. To avoid this, turn off the 挑战委托密函 step, or untick 声名 in 领取奖励.
- **Leave the mouse alone while it runs.** Press F11 to stop at any time.
- **Some features are experimental.** Those marked 实验性 have not been fully tested in the game.

## Credits and licence

The interface is a modified [MXU](https://github.com/MaaXYZ/MXU), with text recognition from [MaaCommonAssets](https://github.com/MaaXYZ/MaaCommonAssets) and item data from [DNA Builder](https://github.com/pa001024/dna-builder). MaaDNA grew out of [ok-duet-night-abyss](https://github.com/BnanZ0/ok-duet-night-abyss) v1.6.8 and has since been rewritten; please do not report its issues to the original author.

Licensed under [AGPL-3.0](LICENSE); third-party components are listed in [NOTICE.md](NOTICE.md). Not affiliated with the game's developer.
