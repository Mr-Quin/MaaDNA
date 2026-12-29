[English](README_en.md) | [简体中文](README.md)

<div align="center">
  <img src="icons/icon.png" alt="MaaDNA" width="160">
  <h1>MaaDNA</h1>
</div>

MaaDNA is an automation tool for Duet Night Abyss (二重螺旋) built on [MaaFramework](https://github.com/MaaXYZ/MaaFramework). It uses [MXU](https://github.com/MaaXYZ/MXU) as its interface and runs daily tasks in the order you specify.

**The interface is available only in Simplified Chinese. The Simplified Chinese official-server client for Windows is required.**

The app recognizes images and text in game screenshots and interacts with the game only through simulated keyboard and mouse input. It does not read game memory or modify game files.

MaaDNA is still in development. For installation instructions, see [Installation](#installation).

## Supported tasks

| Task | Description |
| --- | --- |
| 挑战委托密函 (Commission Letters) | Spend letters on 无尽委托 (Endless Commissions). When no suitable commission is available, the task can end or wait for the hourly refresh |
| 更新密函清单 (Update Letter Counts) | Open 商店 → 委托密函 (Shop → Commission Letters) and save letter counts, character 溯源 levels, weapon 熔炼 levels, and which characters and weapons you own to `inventory/inventory.json` on this computer. A full scan takes a few minutes and makes no purchases |
| 更新铸造清单 (Update Crafting List) | Open 铸造 (Forging) and read the 武器 (weapon) and 材料 (material) recipes: 设计稿 (blueprints) held, copies owned, and materials held and needed. The result goes to the same `inventory/inventory.json`. The log lists weapons you do not own but can craft now, how many of them the shared materials are enough for, and what the other recipes still need. The first run also looks up material names, so it takes longer. It only reads and never crafts |
| 更新角色和武器清单 (Update Characters and Weapons) | Open 陈列室 (Showroom) and read every character and weapon: name, whether you own it, and its 溯源 or 熔炼 level. The log lists the ones you do not own. Takes about a minute and only reads |
| 更新魔之楔清单 (Update Demon Wedges) | Open 魔之匣 and look at every 魔之楔 (Demon Wedge), about 600 including the ones you never collected. Saves how many you hold, how many you can craft, and where each one comes from, then reads in 整备 how far each gold one has been raised past +5 (增幅, 0 to 5). Takes 15 to 25 minutes, or about 5 when 范围 is set to 仅增幅. It never crafts, buys or changes equipment |
| 购买密函 (Buy Letters) | Buy letters for 10 委托密函线索 (Commission Letter Clues) each. By default, 执行方式 (Mode) is set to 只列出计划 (Preview only). The app opens each planned letter, sets the quantity, cancels, and logs the plan |
| 铸造武器 (Craft Weapons) | Go through the 武器 tab of 铸造 and start crafting each weapon whose 设计稿 (blueprint), parts and shared materials are all held. When only shared materials (爆弹 or 利刃药剂) are missing, craft those first, down the whole recipe tree. By default, 执行方式 (Mode) is set to 只列出计划 (Preview only): the app opens each confirmation window, checks it, cancels, and logs the list. Crafting takes a few hours; 领取奖励 collects the result. It never uses speed-up items |
| 解锁角色和溯源 (Unlock Characters and 溯源) | Look in 整备 for characters with a ! and enough 思绪片段 (character pieces), then unlock the character (追忆) or its next 溯源 level, up to the sixth. By default, 执行方式 (Mode) is set to 只列出计划 (Preview only). An unlock cannot be undone, and the game asks for no confirmation |
| 获取角色和武器 (Get Characters and Weapons) | Work toward the characters and weapons you choose: craft or unlock what is ready, buy letters for the rest, run commissions with them, and check again after each run. By default, 执行方式 (Mode) is set to 只列出计划 (Preview only) |
| 挑战夜航手册 (Night Flight Manual) | Run a stage by level and row number |
| 刷取魔之楔 (Farm Demon Wedges) | Use the 魔之楔 list to run the Night Flight Manual stages that drop the ones you lack, or the ones you name, and check how many you hold after each run. Without a complete list, it reads one first, which takes 10 to 20 minutes |
| 挑战扼守或探险委托 (Commissions) | Run 扼守 (Defense) or 探险 (Exploration) commissions. You can specify the enemy element |
| 挑战沉浸式戏剧 (Immersive Theater) | Progress through 勇者征程 (Hero's Journey) one floor at a time. Open its team setup or results screen first |
| 挑战狩月人之阶 (Moon Hunter's Steps) | Run 狩月人之阶 (Moon Hunter's Steps). Each run costs a ticket. Open its team setup or results screen first |
| 传送到指定地点 (Teleport) | Open the map and teleport to the point you choose, 冰湖城外围广场 (the Icelake city square) by default. The point must be unlocked |
| 自动钓鱼 (Auto Fishing) | Cast, reel in, and play the fish automatically without 悠闲 (Leisure). Walk to a fishing spot first |
| 领取奖励 (Claim Rewards) | Claim rewards from 历练 (Trials), 协会 (Guild), 吟游诗集 (Songbook), 声名 (Reputation), 铸造 (Forging), 成就 (Achievements), 陈列室 (Showroom), 魔之匣 (Demon Wedge collection), and events |
| 实时辅助 (Live Helpers) | Automatically pick up items, skip roguelike dialogue, unlock mechanisms, and cast skills while you play |
| 发送测试通知 (Send Test Notification) | Send a test message to the notification address you entered, to check that it arrives |
| 智能体操作 (Agent Control) | Allow agents that support MCP to view the game screen and operate the game |

Four tasks spend things earned in the game: 购买密函 spends clues within the limits you set, 铸造武器 spends blueprints, materials and coins, 解锁角色和溯源 spends 思绪片段, and 获取角色和武器 can spend all of these and letters, within its own limits. Each only lists its plan until you select 直接购买 (Buy directly), 直接铸造 (Craft directly), 直接解锁 (Unlock directly) or 直接执行 (Run directly). The app never uses 月石, 月石晶胚, or real money, makes no gacha pulls, and claims only free event rewards. **When claiming Reputation rewards, the app submits the items required for 惠赠 (Gifts).**

## Requirements

- Use the official-server Windows client for Duet Night Abyss and set the game language to Simplified Chinese.
- Set the game window's aspect ratio to 16:9.
- Run MaaDNA as administrator.

The game window can stay in the background during menu navigation. The app brings it to the foreground when moving the character or turning the camera. For each click, the app moves the mouse pointer to the target and immediately returns it to its original position. **Do not use the mouse for other tasks while automation is running.**

Press F11 to stop tasks and F10 to start them. In new installations these are global hotkeys, so they also work while the game window is in the foreground. You can change the keys or turn 全局快捷键 (Global hotkeys) on or off under 设置 → 快捷键 (Settings → Hotkeys). If you reuse an app folder from an earlier build, its hotkey settings are kept and you need to turn on 全局快捷键 yourself.

If another program already uses a key, it cannot be a global hotkey, and 设置 → 快捷键 shows a message saying so. Choose other keys there, such as Ctrl+F10 and Ctrl+F11. In the official MXU build, the stop key also stops working when the start key is taken; the patches in [tools/mxu](tools/mxu/README.md) fix this.

实时辅助 is an exception. You can use the mouse normally to play the game. This task works only when the game window is in the foreground and pauses while you hold down a mouse button. The app briefly takes control of the pointer to unlock maze mechanisms or select dialogue options.

Use automation tools at your own risk. If MaaDNA detects an anti-cheat warning, it immediately stops and locks all tasks. Once you have confirmed that the game is working normally, click 解除锁定 (Unlock) in the red bar before running anything else.

## Installation

Download the ZIP archive you need from the [GitHub releases page](https://github.com/Mr-Quin/MaaDNA/releases). If there are no releases yet, [build from source](#building-from-source).

- `MaaDNA-win-x86_64-<version>.zip` is for Windows. Extract it into an empty folder, right-click `MaaDNA.exe`, and select 以管理员身份运行 (Run as administrator). The program is unsigned. If Windows displays a warning on first launch, click 更多信息 → 仍要运行 (More info → Run anyway).
- `MaaDNA-macos-arm64-<version>.zip` is for Macs with Apple silicon. The game cannot run on a Mac, so the Mac version supports only [remote control](#remote-control).
- `MaaDNA-win-x86_64-<version>.json` lets MaaDNA verify the package during remote installation. You do not need to download it.

On a Mac, extract the archive and move `MaaDNA.app` to 应用程序 (Applications) before opening it. Opening it from 下载 (Downloads) results in an invalid path error. The app lacks an Apple Developer signature, so macOS blocks it the first time you open it. Go to 系统设置 → 隐私与安全性 (System Settings → Privacy & Security) and click 仍要打开 (Open Anyway). The first time you connect, click 允许 (Allow) when macOS asks for local network access.

## Building from source

1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) on Windows and download the full source code of this repository.
2. Download the Windows ZIP archive from the [MXU releases page](https://github.com/MaaXYZ/MXU/releases). Leave it zipped. The official build runs the tasks, but with MXU's own interface: it has no 持有清单 (Inventory) page and no [remote control](#remote-control), and its stop key fails when another program holds the start key. To build the interface described here, see [tools/mxu](tools/mxu/README.md) (Chinese).
3. Download the PP-OCRv5 Simplified Chinese model from [MaaCommonAssets](https://github.com/MaaXYZ/MaaCommonAssets/tree/main/OCR/ppocr_v5/zh_cn). Keep the entire `zh_cn` folder, including `det.onnx`, `rec.onnx`, and `keys.txt`.
4. (Optional) Run `uv run tools/icons.py` once in the repository root. It downloads about 275 game icons (1.3 MB) from the open source project [DNA Builder](https://github.com/pa001024/dna-builder) into `assets/icons`. The artwork belongs to the game's makers, so it is not in this repository. Without it, the 持有清单 page shows the first character of each name instead.

Open PowerShell in the repository root. Replace the two paths below with the actual paths to the ZIP archive and model folder, then run the command.

```powershell
uv run --managed-python --no-project --python 3.12 python tools/install.py --mxu "C:\Downloads\MXU.zip" --ocr "C:\Downloads\zh_cn"
```

Once the build finishes, right-click `install\MaaDNA.exe` and select 以管理员身份运行 (Run as administrator).

Throughout this guide, the app folder means the folder containing `MaaDNA.exe`. By default, this is `install` in the repository root.

To create the Windows package and its matching JSON verification file, add `--package dist` to the end of the `tools/install.py` command above. When you use this option, the folder specified by `--out` must be empty.

To package the Mac version, build `MXU.app` on a Mac following the [MXU build instructions](tools/mxu/README.md) (Chinese). Then run the following command in the repository root. The ZIP archive appears in the `dist` folder.

```sh
uv run --managed-python --no-project --python 3.12 python tools/install.py --mxu <path-to-MXU.app>
```

The `Build` workflow on GitHub runs all the builds. When you push a tag starting with `v`, the workflow creates a draft release that you need to publish manually.

## Running tasks

Open the game, choose a workflow under 工作流 (Workflows) on the left, check its steps, and click the 运行 (Run) button at the top. The steps run from top to bottom. Steps that are switched off are skipped.

- Click + between two steps, or 添加步骤 (Add step) at the end, to add a step from the panel on the right. The panel has a search box, and describes the step you point at.
- Each step shows its current settings. A chip such as 消耗密函 (uses letters) marks steps that consume items, and the line below the Run button lists everything the workflow will consume.
- Click a step to change its options, run only that step, copy it, or move it. You can also drag steps.
- A step runs after the one above it, however that one ended. To change this, click the step and use 添加条件 (Add condition) under 运行条件 (Run conditions): choose an earlier step and one or more of its results. For example, run 刷取魔之楔 only when 挑战委托密函 ends with 没有合适的委托 (no suitable commission). A step runs only if all its conditions are met. Otherwise it is left out and the later steps go on.
- During a run, each step shows its progress, elapsed time and an estimate based on recent runs. 跳过 (Skip) leaves out a step that has not started. 中止并继续下一步 (Abort and continue) ends the current step early and goes on with the next one; inside a mission it asks first, then leaves the mission, and unsettled rewards are lost. Steps set to buy, craft or unlock cannot be aborted.
- The + next to 工作流 creates an empty workflow, imports one from a file, or restores one you deleted. Right-click a workflow to copy, export, rename, or delete it.
- 设置定时 (Set a schedule), next to the Run button, opens 运行方式, where you set when the workflow runs and which programs open before it.

There are two presets, marked 预设 in the list. You can edit them, and 恢复预设 (Restore preset) in the right-click menu brings back the original. Presets you have not edited follow new versions. Task lists saved by earlier versions appear in the same list as ordinary workflows.

- 日常 (Dailies) runs 挑战委托密函, 刷取魔之楔, and 领取奖励, then teleports to 冰湖城外围广场. Add 铸造武器 or 解锁角色和溯源 yourself if you want them. Both only list their plan until you change that option.
- 刷密函 (Letter farming) runs 更新铸造清单, then 购买密函, which by default only lists what it would buy, and finally 挑战委托密函, using letters for characters and weapons below their maximum level first.

The 设备状态 (Device status) panel on the right shows whether the game is open, its screen, and recent messages. You can collapse it. 持有清单 (Inventory) shows each character's 溯源 level, and the level and number of copies you hold of each weapon and 魔之楔. Its 概览与建议 (Overview and suggestions) tab says what you can craft now and where to get what you lack, and is rebuilt after every list update. 更新清单 (Update lists) on that page reads all four lists, which takes about 35 minutes, and the arrow next to it reads just one. 工具 (Tools) holds 实时辅助, 智能体操作, and 解除反作弊锁定, which are not part of any workflow.

If the game shows an anti-cheat message, everything stops and stays locked. A red bar appears on every page until you check the game and click 解除锁定 (Unlock).

### Step settings

All tasks that run stages share the settings under 设置 → 战斗 (Settings → Combat). There you can configure 自动技能 1 (Auto skill 1) through 自动技能 4 (Auto skill 4), including each skill's 释放间隔（秒） (Cast interval in seconds) and 释放后等待（秒） (Wait after casting in seconds). You can also choose which 委托手册 (Commission Manual) to use and how to select 密函奖励 (Letter Rewards). The app reads skill keybindings directly from the game.

For 购买密函, the default 自动选择 (Auto-select) scans your inventory first. It prioritizes characters and weapons you do not own, then those closest to their maximum level. If 更新铸造清单 ran within the last 24 hours, it stops buying letters for unowned weapons whose 设计稿 and own parts are complete, and buys first for the ones that lack fewer. 武器范围 (Weapon scope) defaults to 未拥有 (Unowned). With 指定名称 (Specify names), the app goes straight to the letters in the order you list them. It skips letters whose counts it cannot read.

The following settings determine how long tasks run and when they stop.

- **挑战委托密函** stops when it reaches 最多局数 (Maximum runs) or runs out of letters. 无合适委托时 (When no suitable commission is available) has three choices.
  - 结束任务 (End the task) ends the task immediately.
  - 等到下次刷新 (Wait for the next refresh) waits for the next hourly refresh, for up to about an hour.
  - 一直等待 (Keep waiting) checks again after every hourly refresh until a suitable commission appears or you stop the task. Later steps wait until then.

  使用密函 (Letters to use) decides which kind each run starts with when you hold several. When that kind runs out, the game moves on to another by itself. 游戏内顺序 (In-game order) uses the one the game lists first. 未满级优先 (Below maximum level first) goes by your inventory, so run 更新密函清单, or 购买密函 with 自动选择, once beforehand. 指定名称优先 (Named first) follows the names you enter and falls back to the others when none of them is held. 仅指定名称 (Named only) never uses any other letter. Each run uses one named kind and leaves when it is used up, so a run can be shorter than 每局轮次, and the task ends when no named letter is held. It checks the first 8 kinds in each column.
- **购买密函** counts letters you already have toward 每种补到（张） (Target per letter). 最多使用线索 caps spending per run, and 保留线索 sets the minimum balance. After each purchase, the app reopens the letter and stops if the count differs from the expected total.
- **铸造武器** makes weapons you do not own by default. With 指定名称 (Specify names), it makes one of each weapon you list, owned or not. 最多铸造 (Maximum) defaults to 5. Every weapon needs 2 爆弹 or 2 利刃药剂. When they run out, the app works down the recipe tree and crafts what is missing, for example 爆弹 from 金砂, 排斥结晶, 固定支架 and 冷却液, and 金砂 or 排斥结晶 before that if needed. It starts only when the materials you hold cover everything the weapon needs, and prepares materials for at most 最多铸造 weapons per run. 爆弹 and 利刃药剂 take 15 minutes each, the others 10 minutes a run. The task does not wait for them: run it again once they are done and it continues from there, which can take several runs. Set 材料不足时 (When shared materials run out) to 跳过 (Skip) to craft only weapons that are ready. In 直接铸造 the task claims finished crafts first.
- **解锁角色和溯源** handles 追忆, 溯源, or both. It leaves the seventh level alone.
- **获取角色和武器** reads your characters and weapons first, which takes about a minute, and the letter list too on its first run. It crafts or unlocks whatever is ready, then tops up one target's letters to 每局轮次 (Rounds per run), runs a commission with only those letters, and checks again. 自动选择 (Auto-select) goes for what you do not own first, then characters with a high 溯源 level, and never crafts a weapon you own. 指定名称 (By name) follows your order when choosing whose commission to run, and also crafts weapons you own below the maximum level. 最多完成 (Maximum results), 1 by default, counts each weapon crafted, character unlocked and 溯源 level, and also a weapon whose shared materials were started. Run the task again once those materials are done. It also stops at 最多局数 (Maximum runs), and 最多使用线索 and 保留线索 limit the clues. Blueprints and parts drop at random, so a run can end without a result. Crafting a weapon takes hours, and the task does not wait for it. In 直接执行 it claims finished crafts first.
- **挑战夜航手册, 刷取魔之楔, and 挑战扼守或探险委托** use 每局轮次 (Rounds per run) to determine how many rounds to complete before extracting. Enemies in Commissions get stronger each round, so choose a round count your team can handle. Enemy strength stays the same across rounds in Night Flight Manual.
- **刷取魔之楔** reads the 魔之楔 list by itself when there is none or it is incomplete. 等级上限 (Highest stage level), Lv.65 by default, keeps it to stages of that level and below. After a lost run, it leaves that level and everything above it alone for the rest of the task and tries lower ones. Lost runs do not count toward 最多局数. The log lists the 魔之楔 that only drop above the limit. With 目标 (Target) set to 自动选择 (Auto-select), it picks the Night Flight Manual stage that can drop the most kinds of 魔之楔 you lack, leaving out those that crafting can already cover. With 指定名称 (By name), it farms only the ones you enter, and logs how to get any that do not drop there. Before the first run and after each one, it checks how many you hold in 魔之匣. When you get a kind you never collected before, it reads that whole category again, which can take a few minutes. It ends once you have everything, or at 最多局数 (Maximum runs).
- **挑战夜航手册, 挑战扼守或探险委托, and 挑战狩月人之阶** have 局数 (Runs), which can be 指定 (Set number) or 不限 (Unlimited).
- **挑战沉浸式戏剧** has 层数 (Floors), which can be 指定 (Set number) or 不限 (Unlimited). You can also set how often to retry each floor: 挑战失败重试 after a failed challenge and 开战失败重试 when combat fails to start.
- **实时辅助**, under 工具 (Tools), runs until you stop it. Choose what it does with 选择辅助功能 (Choose helpers). 自动释放技能 (Auto-cast skills) uses the skills configured under 战斗 and casts them only when it detects combat in a stage. It does not move the character or turn the camera.

With 不限, a step runs until you stop it, and the steps after it do not run.

### Unattended dailies

To automate everything from launching the game to closing it, set up a workflow as follows.

1. Click 设置定时 (Set a schedule). Under 运行前打开的程序 (Programs opened before a run), add commands that close programs using the GPU and then launch the game.
2. Give each step a stop condition.
3. At the end, add steps from 等待和系统操作 (Waiting and system actions) that close the game and start any other programs you need.
4. Under 定时运行 (Schedule), choose the days and times. The computer must be on and MaaDNA open.

Run the following command in the app folder to start a workflow automatically.

```powershell
.\MaaDNA.exe --autostart -i "<工作流名称>" -q
```

Replace `<工作流名称>` with the workflow's name. If this command launches MaaDNA, `-q` makes it exit when the tasks finish. If MaaDNA is already running, even in the system tray, the command starts the workflow in the running app, which stays open after the tasks finish.

You can also set a trigger time in Windows Task Scheduler, select `MaaDNA.exe` as the program, enter `--autostart -i "<工作流名称>" -q` as the arguments, and check 使用最高权限运行 (Run with highest privileges).

### Notification when a run ends

Enter an address in 设置 → 通知 → 通知地址 (Settings → Notification → Notification address), and the app sends each task's result there when the workflow ends. Leave it empty to send nothing. Nothing is sent when you stop it yourself, but a stop caused by an anti-cheat message is sent. If a scheduled run or one started with `--autostart` cannot start, or the task process dies during a run, the reason is sent too. The message holds task names, start and end times, results, and each task's last log message. It never holds screenshots or account information.

If the game is waiting at the sign-in screen during a run, the app tells you right away: a dialog in the main window, a system notification, and a message to the notification address if you entered one. It waits about 10 minutes and carries on once you have signed in. If nobody signs in, the task fails, and later tasks in the same run neither remind you again nor wait that long.

This works with ntfy, Bark, ServerChan, Discord, and similar services. If the address contains `{title}` and `{message}`, the app fills them in and opens it, for example `https://api.day.app/<key>/{title}/{message}`. Otherwise, it sends plain text by POST, which suits ntfy, for example `https://ntfy.sh/<topic>`. For Discord, create a webhook in the channel's settings and paste its address unchanged. The app recognizes it, and cuts messages at Discord's limit of 2,000 characters. Click 发送测试通知 (Send a test notification) next to it to check it. Treat the address like a password and do not share it. The app's debug logs contain it.

### Checking on a run and stopping it remotely

Run these in the app folder. They also work after signing in to the computer over SSH.

```powershell
.\python\python.exe agent\mcp.py status
.\python\python.exe agent\mcp.py stop
```

`status` shows the running task, each task's result, how long ago the last step was recorded, and whether the game is running. When nothing is running, it shows the last run. `stop` stops the running task and cancels the rest of the workflow. The game stays open. If a waiting step is running, the stop takes effect when that wait ends. Agents that support MCP can do both as well, without the 智能体操作 task.

### Web interface

MXU's web interface is disabled by default. You can find it under Web 服务 (Web service) in settings. Starting MaaDNA through [remote control](#remote-control) enables it automatically. Unless you turn on 允许局域网访问 (Allow LAN access), the web interface accepts connections only from the computer running MaaDNA.

With LAN access enabled, other devices on the network must enter an access code (访问码) to open the web interface. The code is under 允许局域网访问 in the Web 服务 section of settings. Click 复制链接 (Copy link) and open that link on another device to sign in without typing the code. Each browser signs in once. 重置 (Reset) changes the code and signs out every device. The computer running MaaDNA itself and remote control connections need no code.

The web interface can run programs on that computer, and signed-in devices can see the run history with its game screenshots. MXU built with the patches in this repository rejects requests from other websites, but other programs on the same computer can still use the web interface. The page uses unencrypted HTTP, so someone on the same network could intercept the code. **Do not enable LAN access on a network you do not trust.**

### Viewing run history

运行记录 (Run history) keeps the last 50 runs of each workflow. Open a run to see, for each step, the time, the message, and the game screenshot of every action. Click a screenshot to enlarge it. This also works when you control a remote PC. When a step fails, its card in the workflow shows why, and 查看当时画面 (View the screen) shows the game at that moment.

The same content is in the `traces` folder under the app folder. Open `traces/<日期>-<时间>-<任务名>/trace.html` (date, time, and task name) in a browser. Traces are stored only on the computer that runs the game. The 300 most recent are kept, up to 2 GB, and runs whose traces were removed show only the log. **Screenshots in traces mask the UID, the chat line at the bottom of menus, and the name card on the main menu. In the open world and inside missions, only the UID is masked. They may still show character names or other personal information, so check them and redact personal information before sharing them publicly.**

导出日志 (Export logs) in MXU packs the logs, configuration, and debug images from the `config` and `debug` folders. They may include text recognized on the game screen, your character ID, agent connection details, and the notification address. The app deletes files older than 7 days in the `debug` folder each time a run starts. **Send the exported archive only to developers you trust. Do not upload it publicly.**

### Known issues

On some Exploration maps, the character cannot automatically reach the mechanism. When this happens, the app leaves the stage and retries. It stops the task after abandoning eight consecutive runs. Leaving the stage this way does not consume Commission Letters.

## Remote control

The game and MaaDNA run on a remote Windows PC. Your local computer (Mac or Windows) displays only the MaaDNA interface. From there, you can edit workflows, start and stop them, and view logs, live screenshots, and the 持有清单 (Inventory) page.

1. On the remote PC, enable OpenSSH Server and set up SSH key authentication. The account you use for SSH must be the one currently signed in to Windows and must have administrator rights.
2. On your local computer, connect to the remote PC once with `ssh` in a terminal to check and confirm the host key fingerprint.
3. [Install](#installation) and open MaaDNA on your local computer, then open the computer menu in the upper-right corner of the window and select 添加远程电脑 (Add remote computer).
4. Enter the SSH 地址 (SSH address), such as `me@my-pc`. The 名称 (Name) field is optional. In most cases, leave 程序目录 (App folder) empty. Click 保存 (Save), then click 控制 (Control) next to the PC.

When you select a remote PC from that menu, MaaDNA connects automatically and shows the remote PC's MaaDNA below the title bar. The next time you open MaaDNA, it connects to the last computer you selected.

Until a computer that can run the game is selected, you can still use every page. Only the Run button is unavailable, with the reason below it. If a connection fails, the reason and 重新连接 (Reconnect) appear there too.

Select 本机 (This computer) to disconnect without interrupting tasks on the remote PC. On a Mac, which cannot run the game, that entry is greyed out, and 断开 (Disconnect) takes its place. 管理远程电脑 (Manage remote computers) at the bottom of the menu lets you add, edit, or remove remote PCs.

Keep the remote PC on and stay signed in to Windows. If the network connection drops, MaaDNA reconnects automatically. Global hotkeys work only on the remote PC.

### Running tasks remotely

The remote PC starts and runs tasks. Once you click the Run button on your local computer, the workflow starts even if you immediately disconnect or quit MaaDNA locally. The remote PC still opens the programs set under 运行前打开的程序 and checks whether the screen is locked.

Scheduled tasks use the remote PC's clock. Allow for any time zone difference when setting the schedule. Scheduled tasks still run when MaaDNA is in the system tray.

### Remote installation and updates

If you leave 程序目录 (App folder) empty, MaaDNA on your local computer looks for a running copy on the remote PC, then checks which copy the MaaDNA scheduled task points to, and finally looks for the copy it installed automatically. It checks only copies belonging to the current SSH user. To use a separate installation, enter the full path to the folder containing `MaaDNA.exe` on the remote PC.

If no copy is found, MaaDNA on your local computer downloads the Windows package matching its own version from GitHub, verifies its checksum, and transfers it over SSH. It installs MaaDNA in `%LOCALAPPDATA%\Programs\MaaDNA` and creates a scheduled task named MaaDNA. This task has no schedule. It starts MaaDNA on the Windows desktop with administrator privileges only when your local computer requests it.

If the automatically installed copy is older than your local version, MaaDNA updates it when you connect, preserving your settings and lists. Separate installations are never updated automatically.

- If MaaDNA is idle in the system tray, it closes before the update and reopens afterward without interrupting the game.
- If a task is running or the MaaDNA window is open, MaaDNA connects without updating and displays a notice at the top of the window.
- If the update fails, MaaDNA continues using the previous version and displays the reason at the top of the window.

If MaaDNA is not running on the remote PC when you connect, your local copy enables MXU's web interface before starting MaaDNA on the remote PC. If MaaDNA is already running with the web interface disabled, quit it on the remote PC and reconnect.

The MaaDNA scheduled task starts the app in the system tray without opening a window or triggering 手动启动时也自动执行 (Also run automatically on manual launch). Click the tray icon to open the window. Closing the window only hides MaaDNA in the tray. To quit, right-click the icon and select 退出 (Exit).

To remove the automatically installed copy, delete the `%LOCALAPPDATA%\Programs\MaaDNA` folder on the remote PC and delete the MaaDNA task in Windows Task Scheduler.

## Agent control

Claude Code, Codex, and other agents that support MCP can use MaaDNA to view the game screen and operate the game.

Open the game first, then start 智能体操作 on the 工具 (Tools) page. **Agents can operate the game only while this task is running. Stop the task to revoke access.**

### Connecting via MCP

Add a server that communicates over standard input and output (stdio) to your agent's MCP configuration. MaaDNA includes its own Python environment, so you do not need to install Python separately.

If the agent and MaaDNA run on the same computer, use the following command in the app folder.

```powershell
python\python.exe agent\mcp.py
```

If MaaDNA runs on another computer, you can use SSH to run the same command there.

```powershell
ssh <电脑名称> "<程序目录>\python\python.exe" "<程序目录>\agent\mcp.py"
```

For example, with Claude Code and MaaDNA installed in `C:\Downloads\MaaDNA`, run the following command to connect locally.

```powershell
claude mcp add maadna -- "C:\Downloads\MaaDNA\python\python.exe" "C:\Downloads\MaaDNA\agent\mcp.py"
```

To connect over SSH, replace `<电脑名称>` with the name of the computer running MaaDNA or its host alias in your SSH configuration. Use the paths on that computer.

```powershell
claude mcp add maadna -- ssh <电脑名称> "C:\Downloads\MaaDNA\python\python.exe" "C:\Downloads\MaaDNA\agent\mcp.py"
```

When 智能体操作 is stopped, the agent can still list the MCP tools, check on a run, and stop it. Calling any other tool returns a message saying that the task is not running.

### Sessions and recordings

A session lasts from the time an agent starts operating the game until it finishes. Only one agent can operate the game at a time. Sessions end automatically after 10 minutes of inactivity.

After a session ends, 智能体操作 continues waiting for new sessions. Stop it when you no longer need agent control.

The app saves a recording of each session in the `recordings` folder under the app folder. Each recording includes the actions taken, the reasons for them, and screenshots before and after each action. Only the 50 most recent recordings are kept. Recordings cannot yet be converted into presets automatically.

### Restrictions and privacy

The app uses on-screen text to block actions such as making purchases, topping up, redeeming items, discarding items, and signing out. It also blocks buttons that use up items (使用, 提交, 升级, 突破, 强化), refuses to confirm dialogs that say something will be consumed, and does not click when it cannot read any text on the screen. Log in and update the game yourself when needed. Text recognition can miss prompts, so keep an eye on the game during sessions.

**Game screenshots and on-screen text are sent to the agent's service provider.** The app masks information such as your account UID and filters out text recognized in those areas. Screenshots and text may still contain other personal information.

## Contributing

[AGENTS.md](AGENTS.md) describes what each layer does and how to turn a manual operation into a task.

### Directory structure

| Path | Contents |
| --- | --- |
| [assets/interface.json](assets/interface.json) | MXU controller, resource, task group, and app entry point configuration |
| [assets/tasks](assets/tasks) | Tasks, options, global settings, and presets |
| [assets/resource/base/pipeline](assets/resource/base/pipeline) | Pipeline JSON definitions for menu navigation (`Interface`), reward collection (`Claim`), stage progression (`Mission`), and Immersive Theater, Moon Hunter, fishing, and teleporting (`Play`) |
| [agent/custom](agent/custom) | Custom MaaFramework recognition and actions |
| [agent/mcp.py](agent/mcp.py) | MCP entry point for agents connecting to MaaDNA |
| [src/device](src/device) | Screenshots and input. The only layer in `src` that calls MaaFramework directly |
| [src/nav](src/nav) | Game menu navigation and map teleporting |
| [src/walk](src/walk) | Minimap recognition and character movement |
| [src/run](src/run) | Combat during a single run |
| [src/play](src/play) | Immersive Theater, Moon Hunter, fishing, and mechanisms |
| [src/remote](src/remote) and [agent/remote.py](agent/remote.py) | The remote control client and the program that starts MaaDNA on the remote PC |
| [src/session](src/session) | Agent sessions, action restrictions, recordings, and the MCP protocol |
| [tools](tools) | Build and resource validation scripts |

Pipeline nodes whose names start with `__` are private to the file that defines them.

### Tests

The project requires Python 3.12 or later. Install dependencies from the repository root.

```powershell
uv sync
```

Run one test file at a time. For example, to run `tests/test_job.py`, use the following command.

```powershell
uv run python -m unittest tests.test_job
```

OCR tests require the PP-OCRv5 Simplified Chinese model. Place the [model used for the build](https://github.com/MaaXYZ/MaaCommonAssets/tree/main/OCR/ppocr_v5/zh_cn) in the directory shown below. Tests that require the model fail if it is missing.

```text
assets/resource/base/model/ocr/
├── det.onnx
├── rec.onnx
└── keys.txt
```

### Pre-commit checks

Run the following commands from the repository root.

```powershell
uvx ruff check .
uvx ruff format .
python tools/check.py
python .github/check_repo.py
```

`tools/check.py` checks references to nodes, images, custom actions, recognition methods, tasks, and options, as well as the validation rules and default values of input fields. To also validate JSON files against MaaFramework's schemas, pass the path to the `tools` directory in the MaaFramework source tree.

```powershell
uv run --with jsonschema --with referencing python tools/check.py "C:\Downloads\MaaFramework\tools"
```

`.github/check_repo.py` checks the repository for local paths, email addresses, private network addresses, files generated at runtime, and unregistered binary files.

Do not commit game screenshots. If you need to add an image, check it for personal information before staging it with `git add -f`. Then run `python .github/check_repo.py --accept` to register it.

## Disclaimer

This project is for learning and personal use only. Using this tool may result in an account ban. Use it at your own risk.

> **Note: From the [Duet Night Abyss Fair Play Declaration](https://dna.yingxiong.com/#/news/list?id=14453&type=2523) (translated from Chinese):**
>
> > "Any use of cheats, third-party tools, or other behavior that undermines fair play is strictly prohibited."
> > "Once verified, the operations team will take measures based on severity and frequency, including deducting illicit gains and suspending or permanently banning game accounts, to protect fair play for players."

## Origin and license

[MaaDNA](https://github.com/Mr-Quin/MaaDNA) is based on [BnanZ0/ok-duet-night-abyss](https://github.com/BnanZ0/ok-duet-night-abyss) v1.6.8, has since been rewritten, and is maintained independently. The two projects are not affiliated. Do not report issues with this project to the original author.

Thanks to the original project author and all contributors. The core auto-fishing logic was written by @无敌大蜜瓜 on Bilibili.

This project is built on [MaaFramework](https://github.com/MaaXYZ/MaaFramework). Thanks to the following open-source projects for their support.

- [MaaFramework](https://github.com/MaaXYZ/MaaFramework) provides the automation framework.
- [MXU](https://github.com/MaaXYZ/MXU) provides the user interface.
- [MaaCommonAssets](https://github.com/MaaXYZ/MaaCommonAssets) provides the OCR model.
- [DNA Builder](https://github.com/pa001024/dna-builder) provides the item data and icons.

Licensed under AGPL-3.0. See [LICENSE](LICENSE). [NOTICE.md](NOTICE.md) lists the third-party components in the packages and their licenses.
