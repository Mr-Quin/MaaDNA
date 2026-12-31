<div align="center">
  <img src="docs/banner.jpg" alt="MaaDNA，《二重螺旋》自动化工具">
  <p><b>把重复的日常，交给 MaaDNA</b></p>
  <p>简体中文 · <a href="README_en.md">English</a> · <a href="https://github.com/Mr-Quin/MaaDNA/releases">下载</a> · <a href="docs/usage.md">使用说明</a></p>
</div>

MaaDNA 是基于 [MaaFramework](https://github.com/MaaXYZ/MaaFramework) 开发的《二重螺旋》自动化工具。排好任务，点击运行，刷关、领取奖励和更新持有清单都会自动完成。

## 能做什么

- **自动完成日常**：按你排好的顺序逐项执行。自带「日常」和「刷密函」两个工作流，步骤可以随意增减。
- **挑战关卡**：委托密函、夜航手册、扼守、探险和沉浸式戏剧，也能按缺口刷取魔之楔，还有自动钓鱼。
- **领取奖励**：历练、协会、吟游诗集、声名、铸造、成就和活动奖励，一次领取。
- **查缺补漏**：读取角色、武器和魔之楔的持有情况，再按缺口购买密函、铸造武器、解锁角色和溯源。
- **无人值守**：到点自动运行，每一步都有耗时、结果和截图。
- **远程控制**：在另一台 Windows 电脑或 Mac 上，控制运行游戏的电脑。

MaaDNA 通过识别画面和模拟键鼠操作游戏，不读取游戏内存，也不修改游戏文件。购买、铸造和解锁默认只列出计划，由你决定是否执行。它不会使用月石、月石晶胚或现金，也不会抽卡。

## 开始使用

1. 打开《二重螺旋》Windows 官服客户端并登录，将语言设为简体中文，窗口比例设为 16:9。
2. [下载](https://github.com/Mr-Quin/MaaDNA/releases)最新的 `MaaDNA-win-x86_64-<版本>.zip`，解压到空文件夹。
3. 右键单击 `MaaDNA.exe`，选择「以管理员身份运行」。
4. 在「开始使用」页点击「开始检查」，通过后打开「日常」，确认步骤后运行。

更详细的步骤、更新方法和常见问题见[安装说明](docs/install.md)。

## 使用前须知

- **有封号风险。** 游戏官方[禁止使用第三方工具](https://dna.yingxiong.com/#/news/list?id=14453&type=2523)，风险由你自行承担。检测到反作弊提示时，MaaDNA 会立即停止并锁定，只有你能解除。
- **自带的工作流会消耗物品。** 「日常」和「刷密函」都会使用委托密函，「日常」还会提交「惠赠」所需的物品。不需要时，请关闭「挑战委托密函」步骤，或在「领取奖励」中取消勾选「声名」。
- **运行时请勿操作鼠标。** 按 F11 可随时停止。
- **部分功能仍在完善。** 标有「实验性」的功能尚未在游戏中充分测试。

## 更多

[安装与常见问题](docs/install.md) · [使用说明](docs/usage.md) · [远程控制](docs/remote.md) · [智能体操作](docs/agents.md) · [参与开发](docs/development.md)

## 致谢与许可

界面基于 [MXU](https://github.com/MaaXYZ/MXU) 修改，文字识别模型来自 [MaaCommonAssets](https://github.com/MaaXYZ/MaaCommonAssets)，物品数据来自 [DNA Builder](https://github.com/pa001024/dna-builder)。项目源自 [ok-duet-night-abyss](https://github.com/BnanZ0/ok-duet-night-abyss) v1.6.8，现已重写并独立维护，请勿向原作者反馈本项目的问题。自动钓鱼的核心逻辑由 B 站用户 @无敌大蜜瓜 编写。

采用 [AGPL-3.0](LICENSE) 许可证，第三方组件见 [NOTICE.md](NOTICE.md)。本项目与游戏官方无关。图标和横幅为 AI 生成的同人图，角色「皎皎」的版权归游戏开发商所有。
