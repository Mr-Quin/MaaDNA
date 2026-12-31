<div align="center">
  <img src="docs/banner.jpg" alt="MaaDNA, automation for Duet Night Abyss">
  <p><b>Hand your Duet Night Abyss dailies to MaaDNA</b></p>
  <p><a href="README.md">简体中文</a> · English · <a href="https://github.com/Mr-Quin/MaaDNA/releases">Download</a></p>
</div>

MaaDNA is an automation tool for Duet Night Abyss (二重螺旋), built on [MaaFramework](https://github.com/MaaXYZ/MaaFramework). Line up your tasks and press run, and it clears missions, claims rewards and keeps track of what you own.

The app and its detailed documentation are in Simplified Chinese.

## What it does

- **Finishes your dailies.** Steps run in the order you set. Two workflows are included, 日常 (Daily) and 刷密函 (Letter farming), and you can add or remove steps.
- **Plays missions.** Commission letters, Night Voyage, endless missions and Immersive Theatre. It can farm the demon wedges you lack, and fish.
- **Claims rewards.** Daily, guild, renown, forging, achievement and event rewards in one go.
- **Fills the gaps.** Reads which characters, weapons and wedges you own, then buys letters, crafts weapons and unlocks characters to match.
- **Runs unattended.** Start on a schedule. Every step keeps its time, result and screenshots.
- **Works remotely.** Control the gaming PC from another Windows PC or a Mac.

MaaDNA works by reading the screen and simulating mouse and keyboard input. It does not read game memory or change game files. Buying, crafting and unlocking only list a plan until you choose otherwise. It never uses premium currency or real money, and never pulls on banners.

## Getting started

1. Open the official Windows client, log in, set the game language to Simplified Chinese and the window to 16:9.
2. [Download](https://github.com/Mr-Quin/MaaDNA/releases) the newest `MaaDNA-win-x86_64-<version>.zip` and extract it into an empty folder.
3. Right-click `MaaDNA.exe` and run it as administrator.
4. On the 开始使用 (Getting started) page, click 开始检查 (Start check). When it passes, open 日常 (Daily), look over the steps and run it.

See the [installation guide](docs/install_en.md) for details, updating and troubleshooting.

## Before you use it

- **Your account may be banned.** The game forbids third-party tools, and the risk is yours. If an anti-cheat warning appears, MaaDNA stops and locks itself until you unlock it.
- **The included workflows use up items.** Both spend commission letters, and Daily also hands in the items that 惠赠 (Renown gifts) asks for. To avoid this, turn off the 挑战委托密函 step, or untick 声名 in 领取奖励.
- **Leave the mouse alone while it runs.** Press F11 to stop at any time.
- **Some features are experimental.** Those marked 实验性 have not been fully tested in the game.

## Credits and licence

The interface is a modified [MXU](https://github.com/MaaXYZ/MXU), with text recognition from [MaaCommonAssets](https://github.com/MaaXYZ/MaaCommonAssets) and item data from [DNA Builder](https://github.com/pa001024/dna-builder). MaaDNA grew out of [ok-duet-night-abyss](https://github.com/BnanZ0/ok-duet-night-abyss) v1.6.8 and has since been rewritten; please do not report its issues to the original author. The core auto-fishing logic is by @无敌大蜜瓜 on Bilibili.

Licensed under [AGPL-3.0](LICENSE); third-party components are listed in [NOTICE.md](NOTICE.md). Not affiliated with the game's developer. The icon and banner are AI-generated fan art; the character 皎皎 belongs to the game's developer.
