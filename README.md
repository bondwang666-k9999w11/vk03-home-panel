# VK03 Studio 0.5.2-b1

简体中文 · [English](README.en.md)　｜　[下载安装包](https://github.com/bondwang666-k9999w11/vk03-home-panel/releases/tag/studio-v0.5.2-b1)　·　[0.5.0 图文回顾](docs/UPDATE-0.5.0.md)　·　[使用教程](docs/USAGE.md)　·　[常见问题](docs/FAQ.md)

**给瓦尔基里 VK03 触摸屏用的独立 Windows 控制面板。** 自己搭配硬件监控、播放器、音量、快捷轮盘和动态背景。社区独立项目，无需 Home Assistant 或常驻 MythTool。

## VK03TOU、432×864 或设备识别失败？

**[直接下载屏幕诊断工具（单个 EXE）](https://github.com/bondwang666-k9999w11/vk03-home-panel/releases/download/studio-v0.5.1-b2/VK03-ScreenProbe-1.0.0-win64.exe)** · [看图操作](docs/SCREEN-PROBE.md)

只需要反馈硬件信息的用户，下载这一项即可。打开后选择机箱型号和原厂显示的分辨率，检查预览，点「保存 TXT」。无需安装 Studio、退出原厂软件或更换驱动。工具不会自动上传。432×864 目前只征集诊断，暂不支持推屏。

![Studio 屏幕编辑器](docs/images/editor.png)

## 第一次安装

1. 准备 Windows 10/11 x64、已验证的 VK03 横屏（960 × 360）和已有的兼容 64 位 libusb0 驱动。安装程序不替换 USB 驱动。VK03-M 可选 180° 翻转，仍须通过设备校验。
2. 到 [Release 附件](https://github.com/bondwang666-k9999w11/vk03-home-panel/releases/tag/studio-v0.5.2-b1) 下载 **VK03Studio-0.5.2-Setup-win64.exe**，按向导选择位置。想用便携版就选 **VK03Studio-0.5.2-preview-win64.zip**，完整解压后运行 VK03Studio.exe。源码包给开发者使用。
3. 先离线编辑并保存方案。从托盘退出其他占用小屏的程序，再点「连接屏幕」。实际触摸才会执行系统动作。不要用关机或重启按钮试触控。
4. 进入「设置 → 硬件监控」。部分温度、功耗和转速读数需要硬件支持、PawnIO 和采集授权。首次使用请看[完整指南](docs/USAGE.md)。

**旧用户请先备份**　导出重要的 .vk03 方案，从托盘退出旧版 Studio。向导可识别完整的旧版 Studio 文件夹。若用 ZIP，请解压到新目录。原厂扩展版、MythTool 和 [HA 版](https://github.com/bondwang666-k9999w11/vk03-home-panel/tree/main) 请与 Studio 分目录存放，勿相互覆盖。

## 0.5.2-b1 · 开机自动采集（测试版）

在「设置 → 硬件监控」勾选 **开机自动启用高级硬件监控（PawnIO）**，首次确认安装 `StudioBoardSetup.exe`。此后高级监控服务随系统启动，Studio 仍可普通运行。原有的「授权采集」保留为临时选项。

此功能默认关闭，启用后会为本机安装独立服务。即使使用便携版，退出 Studio 后服务仍会运行。取消勾选可卸载服务。真实重启后的自动采集仍在征集测试反馈。[测试步骤与卸载说明](docs/RELEASE-studio-v0.5.2-b1.md)

## 上一版的屏幕与托盘改进

- MCVKC03 360×960 按端口区分传输。port=5 使用 UYVY，待对应批次实测。port=6 保留 BGR888，已完成单机连接、推送和断开重连测试。
- 多屏时检查设备树与接口归属，配对不唯一就停止。B360 共存仍需验证。
- 设备页新增画面和触摸一起翻转 180°，断开后设置。登录自启默认进入托盘，手动启动仍显示主窗口。
- 可从托盘授权本次硬件采集。睡眠熄屏仍为实验功能，系统后台唤醒时等待交互后恢复。

**反馈问题**　请先保留出错时的运行记录，在「设备 → 导出诊断报告」核对内容，再到 [Issues](https://github.com/bondwang666-k9999w11/vk03-home-panel/issues) 提交系统、型号、接线方式和复现步骤。若黑屏后原厂也找不到设备，请停止重复连接。请勿公开私人配置、账号凭据或完整日志。

[更新记录](CHANGELOG.md) · [源码构建与验证](docs/BUILD.md) · [第三方组件](THIRD_PARTY_NOTICES.txt) · [许可证](LICENSE)

本仓库的 Studio 在 vk03-studio 分支维护。[main 分支](https://github.com/bondwang666-k9999w11/vk03-home-panel/tree/main) 继续提供米家 / Home Assistant 面板。
