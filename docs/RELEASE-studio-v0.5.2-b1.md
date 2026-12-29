## VK03 Studio 0.5.2-b1 · PawnIO 开机自动采集测试版

专门给每次开机都需要右键授权的朋友。已安装 PawnIO 的用户可以选择一次授权安装独立服务，后续让它随 Windows 自动采集。这个选项默认关闭，原来的临时授权依然保留。

### 下载与测试

1. 使用 Windows 10/11 x64，先导出重要方案，从托盘退出旧版 Studio。建议下载 **[安装版 EXE](https://github.com/bondwang666-k9999w11/vk03-home-panel/releases/download/studio-v0.5.2-b1/VK03Studio-0.5.2-Setup-win64.exe)**。也可下载 **[便携版 ZIP](https://github.com/bondwang666-k9999w11/vk03-home-panel/releases/download/studio-v0.5.2-b1/VK03Studio-0.5.2-preview-win64.zip)**，完整解压到新文件夹。
2. 核对窗口左上角版本为 **0.5.2-b1**。前往「设置 → 硬件监控」，确认 PawnIO 已运行，保持「启用内置采集」开启。
3. 勾选 **开机自动启用高级硬件监控（PawnIO）**，核对 Windows 授权窗口中的 `StudioBoardSetup.exe` 和路径。等待显示「自动启动 · 服务采集中」，确认 CPU 温度等读数。无需给 Studio 主程序设置管理员运行。
4. 如希望登录后小屏自动显示，请另在「设备」页勾选「随 Windows 启动」和「启动后自动连接屏幕」。只测试采集时无需连接小屏。
5. 方便时重启电脑，直接观察读数是否恢复，先不要右键授权。若没有恢复，请反馈设置页的服务状态和脱敏诊断报告。

**测试范围**　已通过离线测试与模拟读数验证。首次安装服务和重启后的实际表现待实机验证。具体可读项目取决于硬件和驱动。

**关闭与卸载**　启用后会以系统权限安装本机服务，本机其他用户也能读取监控数据。即使使用便携版，退出 Studio 后服务仍会运行。取消勾选并确认管理员授权可移除服务，也可在 Windows 已安装的应用中单独卸载「VK03 Studio 高级硬件监控」。保留 PawnIO 驱动和个人方案。

[使用说明](https://github.com/bondwang666-k9999w11/vk03-home-panel/blob/studio-v0.5.2-b1/docs/USAGE.md) · [问题反馈](https://github.com/bondwang666-k9999w11/vk03-home-panel/issues)

### English

This preview adds an optional Windows service for automatic PawnIO monitoring. Install PawnIO first, then enable **开机自动启用高级硬件监控（PawnIO）** under Settings → Hardware monitoring and approve `StudioBoardSetup.exe` once. Studio can run as a standard user. App startup and screen connection remain separate settings.

The service runs as LocalSystem even after Studio exits. Local users can read its hardware measurements. Uncheck the option to remove it or uninstall **VK03 Studio 高级硬件监控** separately in Windows. The same applies to portable builds. Session-only access remains available. Real installation and reboot behavior still need field testing.
