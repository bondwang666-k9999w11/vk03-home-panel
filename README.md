# VK03 Studio 0.5.0 RC1

简体中文 · [English](README.en.md)　｜　[下载安装包](https://github.com/bondwang666-k9999w11/vk03-home-panel/releases/tag/studio-v0.5.0-rc1)　·　[图文更新公告](docs/UPDATE-0.5.0.md)　·　[使用教程](docs/USAGE.md)　·　[常见问题](docs/FAQ.md)

**给瓦尔基里 VK03 触摸屏用的独立 Windows 控制面板。** 自己搭配硬件监控、播放器、音量、快捷轮盘和动态背景。社区独立项目，无需 Home Assistant 或常驻 MythTool。

![VK03 Studio 0.5.0 候选版](docs/images/rc1/01.png)

## 第一次安装

1. 准备 Windows 10/11 x64、已验证的 VK03 横屏（960 × 360）和已有的兼容 64 位 libusb0 驱动。安装程序不替换 USB 驱动。VK03-M 尚未验证。
2. 到 [Release 附件](https://github.com/bondwang666-k9999w11/vk03-home-panel/releases/tag/studio-v0.5.0-rc1) 下载 **VK03Studio-0.5.0-Setup-win64.exe**，按向导选择位置。想用便携版就选 **VK03Studio-0.5.0-preview-win64.zip**，完整解压后运行 VK03Studio.exe。源码包给开发者使用。
3. 先离线编辑并保存方案。从托盘退出其他占用小屏的程序，再点「连接屏幕」。实际触摸才会执行系统动作。不要用关机或重启按钮试触控。
4. 进入「设置 → 硬件监控」。部分温度、功耗和转速读数需要硬件支持、PawnIO 和本次授权。首次使用请看[完整指南](docs/USAGE.md)。

**旧用户请先备份**　导出重要的 .vk03 方案，从托盘退出旧版 Studio。向导可识别完整的旧版 Studio 文件夹。若用 ZIP，请解压到新目录。原厂扩展版、MythTool 和 [HA 版](https://github.com/bondwang666-k9999w11/vk03-home-panel/tree/main) 请与 Studio 分目录存放，勿相互覆盖。

## 这次更新

- 内置硬件采集器，可单独授权。没有有效读数时显示横线。
- 在设备页查看接口状态、导出诊断报告。可恢复的断线会分阶段重试。
- 登录启动、自动连屏、断线重连分别设置。睡眠熄屏默认关闭，是实验功能。
- 安装向导支持自定义路径、覆盖升级与失败回滚。便携版继续维护。

![0.5.0 离线启动，日常控制方案](docs/images/editor.png)

**反馈问题**　请先保留出错时的运行记录，在「设备 → 导出诊断报告」核对内容，再到 [Issues](https://github.com/bondwang666-k9999w11/vk03-home-panel/issues) 提交系统、型号、接线方式和复现步骤。若黑屏后原厂也找不到设备，请停止重复连接。请勿公开私人配置、账号凭据或完整日志。

[更新记录](CHANGELOG.md) · [源码构建与验证](docs/BUILD.md) · [第三方组件](THIRD_PARTY_NOTICES.txt) · [许可证](LICENSE)

本仓库的 Studio 在 vk03-studio 分支维护。[main 分支](https://github.com/bondwang666-k9999w11/vk03-home-panel/tree/main) 继续提供米家 / Home Assistant 面板。
