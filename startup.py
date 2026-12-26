"""Per-user login controls and the separate, bounded boot-time USB wait."""
import time
from PySide6.QtCore import QUrl,QSignalBlocker
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QCheckBox,QHBoxLayout
from app_widgets import button,label
from preferences import login_info

LOGIN_WAIT_SECONDS=90
LOGIN_FIRST_DELAY=5000
MANUAL_FIRST_DELAY=1500


class StartupControls:
    def build_startup_controls(self,layout):
        self.run_at_login=QCheckBox('随 Windows 启动（当前用户登录时）')
        self.login_badge=label('')
        self.login_badge.setWordWrap(False)
        self.login_hint=label('',True)
        self.repair_login=button('改用当前目录',self.migrate_login,True)
        self.login_settings=button('Windows 启动设置',self.open_login_settings)
        self.login_refresh=button('重新检查',self.refresh_login)
        row=QHBoxLayout()
        row.addWidget(self.run_at_login)
        row.addSpacing(6)
        row.addWidget(self.login_badge)
        row.addStretch()
        for widget in (self.repair_login,self.login_settings,self.login_refresh):
            row.addWidget(widget)
        layout.addLayout(row)
        layout.addWidget(self.login_hint)
        self.login_tray=QCheckBox('登录启动时直接进入托盘（手动打开仍显示主窗口）')
        self.login_tray.setChecked(self.options.get('login_tray',True))
        self.login_tray.toggled.connect(self.change_options)
        layout.addWidget(self.login_tray)
        self.run_at_login.toggled.connect(self.change_login)
        self.refresh_login()

    def refresh_login(self):
        status=self.login_snapshot=login_info(self.login)
        state=status.state
        current=state=='current'
        blocked=status.approval=='blocked'
        with QSignalBlocker(self.run_at_login):
            self.run_at_login.setChecked(current)
        self.run_at_login.setEnabled(state in ('current','missing'))
        self.repair_login.setVisible(state=='moved')
        self.login_refresh.setVisible(self.login is not None)
        self.login_settings.setVisible(self.login is not None)
        badge,hint={
            'current':('已登记','登录时启动当前目录的 Studio。若没有启动，请检查 Windows 启动设置。'),
            'missing':('未登记','开启后，当前用户登录 Windows 时将运行此目录的 Studio。'),
            'moved':('指向其他目录','登录启动仍指向另一份 Studio。点击「改用当前目录」只更新启动路径，保留方案和连接设置。'),
            'foreign':('同名项冲突','无法确认同名启动项属于 Studio，已保留原值。请在 Windows 启动设置中核对。'),
            'error':('读取失败','无法读取当前用户的启动项，请稍后重新检查。'),
            'unavailable':('','仅正式运行完整 EXE 时可登记登录启动项。'),
        }[state]
        if blocked:
            badge='系统可能已禁用' if current else '其他目录 · 可能已禁用'
            hint=('当前目录已登记。' if current else '请先改用当前目录。')+'请在 Windows 启动设置中确认 VK03Studio 已开启。'
        elif current and status.approval=='unknown':
            hint='已登记当前目录，无法确认系统是否允许启动。请在 Windows 启动设置中核对。'
        warn=blocked or state in ('moved','foreign','error')
        self.login_badge.setText(badge)
        self.login_badge.setVisible(bool(badge))
        color='#efc17d' if warn else '#84e6c6' if current else '#98a6ba'
        self.login_badge.setStyleSheet('color:'+color+';font-size:12px')
        self.login_hint.setText(hint)
        self.repair_login.setToolTip(('已登记  '+status.value.removesuffix(' --login').strip('"')+'\n当前程序  '+self.login.exe) if state=='moved' else '')
        if hasattr(self,'startup_notice'):
            self.startup_notice.setText(('登录启动指向其他目录' if state=='moved' else '请检查登录启动项')+'  ›')
            self.startup_notice.setVisible(warn and self.pages.currentIndex()!=2)

    def open_login_settings(self):
        if not QDesktopServices.openUrl(QUrl('ms-settings:startupapps')):
            self.login_hint.setText('请手动打开 Windows 设置 → 应用 → 启动，查找 VK03Studio。')

    def migrate_login(self):
        if self.login_snapshot.state=='moved':
            self.change_login(True)

    def change_login(self,enabled):
        if self.login is None:
            return
        try:
            self.login.set(enabled,expected=self.login_snapshot.value)
        except (OSError,ValueError) as exc:
            self.refresh_login()
            self.login_hint.setText('登录启动设置失败：'+str(exc))
            return
        self.refresh_login()
        self.message('登录启动已改用当前目录' if enabled else '已取消当前目录的登录启动')

    def schedule_startup(self):
        if not (self.auto_connect.isChecked() and self.manual_disconnect):
            return
        if self.load_error or self.options_error or self.device or self.quitting:
            return
        self.manual_disconnect=False
        self.attempts_left=4
        self.startup_pending=True
        self.login_deadline=time.monotonic()+LOGIN_WAIT_SECONDS if self.from_login else None
        self.schedule_retry('登录后等待设备…' if self.from_login else '即将自动连接…',
                            LOGIN_FIRST_DELAY if self.from_login else MANUAL_FIRST_DELAY)

    def end_startup(self):
        self.startup_pending=False
        self.login_deadline=None

    def retry_login_usb(self,worker):
        if self.login_deadline is None or worker.issue!='PNP-MISSING':
            return False
        remaining=self.login_deadline-time.monotonic()
        if remaining<=0.15:
            self.device_detail.setText(self.last_error+'\n登录后等待设备超时，已暂停。可在设备就绪后手动连接。')
            self.message('登录后等待 USB 超时，请在「设备」页检查连接。')
            return False
        self.waiting_usb=True
        self.schedule_retry('登录后等待 USB…',min(5000,max(1,int(remaining*1000))))
        self.device_detail.setText(self.last_error+'\n登录后正在等待 Windows 识别设备，点击「取消连接」可停止。')
        return True

