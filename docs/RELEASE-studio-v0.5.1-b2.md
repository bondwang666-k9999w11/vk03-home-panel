## VK03 Studio 0.5.1-b2 · Windows 10/11 x64

**VK03TOU、432×864 或找不到屏幕的朋友，欢迎帮忙测试。** 只需 [下载免安装屏幕诊断工具](https://github.com/bondwang666-k9999w11/vk03-home-panel/releases/download/studio-v0.5.1-b2/VK03-ScreenProbe-1.0.0-win64.exe)。无需安装 Studio 或关闭原厂软件。

打开后选择机箱型号和原厂分辨率，核对预览，点「保存 TXT」。请通过原反馈渠道发回报告，并注明原厂显示、触摸是否正常以及是否同时连接水冷屏。若未列出对应设备，可以主动勾选「包含其他 USB 设备」，请先删去无关项。工具不自动上传。**432×864 目前仅收集适配信息，不能用 Studio 强制推屏。**

[图解诊断步骤](https://github.com/bondwang666-k9999w11/vk03-home-panel/blob/studio-v0.5.1-b2/docs/SCREEN-PROBE.md) · [使用与升级](https://github.com/bondwang666-k9999w11/vk03-home-panel/blob/studio-v0.5.1-b2/docs/USAGE.md) · [English](https://github.com/bondwang666-k9999w11/vk03-home-panel/blob/studio-v0.5.1-b2/README.en.md)

### 下载选择

| 附件 | 用途 |
| --- | --- |
| **VK03-ScreenProbe-1.0.0-win64.exe** | 独立屏幕诊断工具，双击即可运行 |
| **VK03Studio-0.5.1-Setup-win64.exe** | Studio 安装向导，已有用户先导出重要方案并从托盘退出旧版 |
| **VK03Studio-0.5.1-preview-win64.zip** | Studio 便携版，完整解压到新目录。已用过早期 0.5.1 测试包的用户建议选这一项 |
| VK03Studio-0.5.1-source.zip | Studio 源码。独立工具源码在本页 Source code 的 tools 目录中 |
| SHA256SUMS.txt | 以上四个文件的 SHA-256 校验值 |

### 这次更新

- **识别和传输**。MCVKC03 360×960 的 port=5 改用 UYVY 4:2:2，单独设置初始化与开关屏，需对应用户实测。port=6 保留 BGR888，已完成单机连接、推送、断开和重连测试。感谢 [vk-cool-lite 的适配记录](https://github.com/aie1123/vk-cool-lite/blob/f40161a/VK03.md#适配依据与边界)。
- **多屏保护**。按 Windows 设备树配对，无法唯一匹配时停止。B360 共存尚待实机验证。
- **倒装屏幕**。断开后在「设备 → 小屏方向与亮度」选择翻转 180°。触摸同步翻转，设置保存在本机。
- **登录与硬件监控**。启用登录启动后默认进入托盘。托盘右键可授权本次采集，退出 Studio 后授权结束。
- **睡眠熄屏**。系统后台唤醒时等待交互再恢复。实验开关默认关闭，背光持续熄灭仍需实机确认。

请核对 Studio 左上角版本为 **0.5.1-b2**。实际连接小屏前请退出 MythTool 和其他屏幕控制软件。仅运行诊断工具时无需退出。

### English

The standalone **Screen Probe** collects local Windows device metadata without opening the display or changing drivers. Select the model and resolution, review the report and save a TXT file to share manually. Other USB peripherals are opt-in. Support for driving 432×864 screens is still under investigation.

Studio Beta 2 separates port 5 UYVY from port 6 BGR888, checks multi-device pairing, rotates touch and display together, adds tray startup and improves experimental sleep handling. Port 5 and B360 coexistence still need field testing. Back up layouts and quit other controllers before connecting.
