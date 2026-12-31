<div align="center">
  <img src="docs/images/banner.png" alt="MaaDNA，《二重螺旋》自动化工具">
  <p>简体中文 · <a href="README_en.md">English</a> · <a href="https://github.com/Mr-Quin/MaaDNA/releases">下载</a> · <a href="docs/usage.md">使用说明</a></p>
</div>

MaaDNA 是基于 [MaaFramework](https://github.com/MaaXYZ/MaaFramework) 开发的《二重螺旋》自动化工具。排好任务，点击运行，刷关、领取奖励和更新持有清单都会自动完成。

## 功能

### 工作流

自带「日常」和「刷密函」两个工作流，步骤可以增减、排序和单独设置，也可以定时运行。支持委托密函、夜航手册和沉浸式戏剧等关卡，还能领取奖励、购买密函、铸造武器和钓鱼。

![「日常」工作流和可添加的步骤](docs/images/workflow.png)

### 持有清单

从游戏中读取角色、武器、魔之楔和材料，列出缺少的和重复的，购买密函和刷取魔之楔时会参考这份清单。

![武器的持有清单](docs/images/inventory.png)

### 运行

显示每一步的进度和剩余时间，可以跳过后面的步骤。结果和截图保存在运行记录中。

支持从另一台 Windows 电脑或 Mac 上[远程控制](docs/remote.md)。

MaaDNA 通过识别画面和模拟键鼠操作游戏，不读取游戏内存，也不修改游戏文件。

## 开始使用

1. 打开《二重螺旋》Windows 官服客户端并登录，将语言设为简体中文，窗口比例设为 16:9。
2. [下载](https://github.com/Mr-Quin/MaaDNA/releases)最新的 `MaaDNA-win-x86_64-<版本>.zip`，解压到空文件夹。
3. 右键单击 `MaaDNA.exe`，选择「以管理员身份运行」。
4. 在「开始使用」页点击「开始检查」，通过后打开「日常」，确认步骤后运行。

![「开始使用」页](docs/images/start.png)

更详细的步骤、更新方法和常见问题见[安装说明](docs/install.md)。

## 使用前须知

- **有封号风险。** 游戏官方[禁止使用第三方工具](https://dna.yingxiong.com/#/news/list?id=14453&type=2523)，风险由你自行承担。
- **自带的工作流会消耗物品。** 「日常」和「刷密函」都会使用委托密函，「日常」还会提交「惠赠」所需的物品。不需要时，请关闭「挑战委托密函」步骤，或在「领取奖励」中取消勾选「声名」。
- **运行时请勿操作鼠标。** 按 F11 可随时停止。
- **部分功能仍在完善。** 标有「实验性」的功能尚未在游戏中充分测试。

## 更多

[安装与常见问题](docs/install.md) · [使用说明](docs/usage.md) · [远程控制](docs/remote.md) · [智能体操作](docs/agents.md) · [参与开发](docs/development.md)

## 致谢与许可

界面基于 [MXU](https://github.com/MaaXYZ/MXU) 修改，文字识别模型来自 [MaaCommonAssets](https://github.com/MaaXYZ/MaaCommonAssets)，物品数据来自 [DNA Builder](https://github.com/pa001024/dna-builder)。项目源自 [ok-duet-night-abyss](https://github.com/BnanZ0/ok-duet-night-abyss) v1.6.8，现已重写并独立维护，请勿向原作者反馈本项目的问题。

采用 [AGPL-3.0](LICENSE) 许可证，第三方组件见 [NOTICE.md](NOTICE.md)。本项目与游戏官方无关。
