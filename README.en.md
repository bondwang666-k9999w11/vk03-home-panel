# VK03 Studio 0.5.2-b1

[简体中文](README.md) · [Download](https://github.com/bondwang666-k9999w11/vk03-home-panel/releases/tag/studio-v0.5.2-b1) · [Illustrated announcement in Chinese](docs/UPDATE-0.5.0.md)

An independent Windows control panel for the Valkyrie VK03 touchscreen. Combine local hardware monitoring, media controls, touch shortcuts, a radial launcher and custom image, GIF or video backgrounds. This is a community project. The Home Assistant edition stays on [main](https://github.com/bondwang666-k9999w11/vk03-home-panel/tree/main).

![Studio editor](docs/images/editor.png)

## Screen identification

[Download VK03 Screen Probe](https://github.com/bondwang666-k9999w11/vk03-home-panel/releases/download/studio-v0.5.1-b2/VK03-ScreenProbe-1.0.0-win64.exe) · [Visual guide in Chinese](docs/SCREEN-PROBE.md)

For VK03TOU, 432×864 panels or missing devices, run this standalone Windows x64 tool without installing Studio. Choose the model and resolution, review the preview and save the TXT file. Other USB IDs are opt-in. No automatic upload or device commands. Studio does not drive 432×864 panels yet.

## Installation

Use Windows 10 or 11 x64, a verified VK03 in landscape orientation (960 × 360) and the existing compatible 64-bit libusb0 driver. VK03-M is unverified. Exit MythTool and other display controllers from the tray before connecting. This release does not install USB drivers or firmware.

- **Installer** — run VK03Studio-0.5.2-Setup-win64.exe. Choose a writable local directory. No F drive is required.
- **Portable** — extract VK03Studio-0.5.2-preview-win64.zip into a new directory and start VK03Studio.exe. Keep the entire folder together.
- **Upgrades** — export important .vk03 layouts, quit Studio from the tray and select the previous intact Studio directory in Setup. Keep other editions separate. If the path changed, review login startup under Device. To uninstall, exit Studio and run uninstall.exe in its directory. Installed copies are also listed in Windows Settings.

## 0.5.2 Beta 1 · Optional automatic hardware monitoring

In Settings → Hardware monitoring, enable **开机自动启用高级硬件监控（PawnIO）**. With PawnIO installed, approve `StudioBoardSetup.exe` once to install the machine-wide service. It starts at boot, can run after Studio closes, and exposes hardware readings to local users. This also applies to the portable edition. Leave it off for session-only access. Uncheck it to uninstall the service, or remove **VK03 Studio 高级硬件监控** separately in Windows Installed Apps.

Boot behavior still needs confirmation on real PCs. [Test guide](docs/RELEASE-studio-v0.5.2-b1.md)

## Screen compatibility

Port 5 now uses UYVY for verified MCVKC03 360×960 profiles and awaits device testing. Port 6 keeps BGR888. Ambiguous multi-screen matches stop before initialization. Screen and touch rotation can be reversed together. Login startup can go straight to the tray. B360 coexistence and sustained backlight shutoff are still unconfirmed.

The built-in sensor helper needs .NET Framework 4.7.2 or newer. Some temperatures, power readings and fan speeds require compatible hardware, PawnIO and explicit elevation for the helper. Device diagnostics now include a local report. Login startup, automatic connection and reconnection are separate options. Sleep blanking is experimental, off by default and dependent on firmware and USB power.

Check reports for private data before sharing. If the screen goes black and the original controller cannot detect it either, stop retrying and save your report before quitting.

[Build instructions](docs/BUILD.md) · [User guide in Chinese](docs/USAGE.md) · [Third-party notices](THIRD_PARTY_NOTICES.txt) · [License](LICENSE)
