**VK03 Studio 0.5.0 RC1 · Windows 10/11 x64 · 960 × 360**

[图文更新公告](https://github.com/bondwang666-k9999w11/vk03-home-panel/blob/studio-v0.5.0-rc1/docs/UPDATE-0.5.0.md) · [使用及升级教程](https://github.com/bondwang666-k9999w11/vk03-home-panel/blob/studio-v0.5.0-rc1/docs/USAGE.md) · [English](https://github.com/bondwang666-k9999w11/vk03-home-panel/blob/studio-v0.5.0-rc1/README.en.md)

![VK03 Studio 0.5.0 RC1](https://raw.githubusercontent.com/bondwang666-k9999w11/vk03-home-panel/studio-v0.5.0-rc1/docs/images/rc1/01.png)

### 下载哪个文件？

| 下载项 | 适合谁 |
| --- | --- |
| **VK03Studio-0.5.0-Setup-win64.exe** | 推荐。自选安装路径、创建快捷方式、支持原目录升级 |
| **VK03Studio-0.5.0-preview-win64.zip** | 便携版。完整解压到新目录，打开 VK03Studio.exe |
| VK03Studio-0.5.0-source.zip / Source code | 开发者使用，无法直接启动 |
| SHA256SUMS.txt | 核对三个发布附件 |

### 这次更新了什么？

1. 内置硬件监控。可单独授权采集器，读取硬件支持的温度、功耗和风扇转速。
2. 设备和设置页均可导出本次运行的诊断报告，复制或保存 TXT。
3. 区分显示和触摸接口，等待分批识别。可恢复的掉线分阶段重连，异常时暂停。
4. 系统睡眠时尝试熄屏，唤醒后重新校验。实验功能，默认关闭，实际背光表现取决于硬件。
5. 登录启动、启动后连接、断线重连可以分别设置，支持检查旧启动路径。
6. 新安装向导无需 F 盘。旧版 Studio 可覆盖升级，替换或登记失败时尝试回滚。

从上次 GitHub 版 0.2.1 升级，还能体验快捷轮盘、网易云音乐控制、三种组件样式混搭、上下行网速、独立方案导入和背景取景。

**升级前**请导出重要 .vk03 方案，从托盘退出旧版 Studio。只有完整的旧版 Studio 目录可原地升级。勿覆盖原厂、原厂扩展版或 HA 版。连接前请退出其他控制程序，保留兼容的 64 位 libusb0 驱动。部分读数需 PawnIO、相应硬件和授权。

**验证范围**　193 项自动化测试和 3 组 PowerShell 测试通过。已用发布资源离线测试新装、0.4.5 覆盖升级、失败回滚、启动和卸载。系统登记及快捷方式使用模拟验证。仍需真实登录、不同主板和睡眠唤醒反馈。VK03-M 未验证。黑屏后原厂也无法识别的情况请停止重试并保存报告。

### English

This community release candidate adds an integrated sensor helper, local diagnostics, staged reconnection, experimental sleep blanking, separate startup options and a per-user installer. Download **Setup-win64.exe** or extract the complete **preview-win64.zip** into a new directory. Export your layouts and exit Studio from the tray before upgrading. Keep the existing compatible USB driver and exit competing controllers. Some sensors need PawnIO and explicit permission. VK03-M remains unverified.
