"""VK03 Studio: independent desktop editor and direct USB output."""
import sys,os,copy,uuid,time,shutil,logging
from pathlib import Path
from PySide6.QtWidgets import QGridLayout
from PySide6.QtCore import QEvent,Slot,QPointF,Qt,QTimer,QRectF,QUrl,QStandardPaths,QLockFile
from PySide6.QtGui import QImage,QPainter,QPixmap,QColor,QFont,QIcon,QImageReader,QAction,QFontDatabase
from PySide6.QtWidgets import QApplication,QMainWindow,QWidget,QHBoxLayout,QVBoxLayout,QLabel,QPushButton,QStackedWidget,QGraphicsView,QFormLayout,QSpinBox,QSlider,QLineEdit,QCheckBox,QComboBox,QFontComboBox,QFileDialog,QColorDialog,QMessageBox,QListWidget,QScrollArea,QSplitter,QFrame,QSystemTrayIcon,QMenu,QSizePolicy,QLayout
from PySide6.QtMultimedia import QMediaPlayer,QVideoSink
from model import inherited_style,widget_style,TYPES,widget,document,validate,save,load,copy_style,copy_monitor_style,MONITOR_TYPES,MEMORY_TYPES
from canvas import PanelScene,WidgetItem
from device import DeviceWorker
from sleep_cycle import SleepCycle
from startup import StartupControls
from preferences import Login, DEFAULTS, load_options, save_options
from system_bridge import SystemBridge
from playback import WindowPlayback
from projects import export_bundle,import_bundle
ROOT=Path(getattr(sys,'_MEIPASS',Path(__file__).parent))
from diagnostics import Attempt,make_report
from report_dialog import ReportDialog
from studio_ui import panel, STUDIO_VERSION, STYLE, Workbench, layer_icon, brand_icon, caption, symbol
from app_widgets import button, label
from library import LibraryMixin, LayoutStore
from editor_tools import EditorTools
from wheel_menu import WheelActions, wheel_members, center
import math
from model import EXTRA_SENSORS, NETWORK
from telemetry import SensorFilter, NetworkMeter
from hardware import SensorReader, Readings
from sensor_access import BoardSession,driver_state,is_admin
from board_service import BoardService
from PySide6.QtGui import QDesktopServices

RETRY_DELAYS=(3000,6000,12000)


def vendor_running():
    import psutil
    try:
        return any((proc.info.get('name') or '').lower() in
                   ('mythcool.exe','mythtool.exe','myth.cool.exe')
                   for proc in psutil.process_iter(['name']))
    except (psutil.Error,OSError):
        return None


class FitView(QGraphicsView):
    def drawBackground(self,painter,rect):
        # Draw alignment dots only in the editor, never on the USB output.
        painter.save()
        painter.resetTransform()
        if not hasattr(self,'grid_tile'):
            self.grid_tile=QPixmap(20,20)
            self.grid_tile.fill(QColor('#0d1119'))
            tile=QPainter(self.grid_tile)
            tile.setPen(QColor('#29313e'))
            tile.drawPoint(10,10)
            tile.end()
        painter.drawTiledPixmap(self.viewport().rect(),self.grid_tile)
        painter.restore()
        super().drawBackground(painter,rect)

    def drawForeground(self,painter,rect):
        super().drawForeground(painter,rect)
        page=self.mapFromScene(self.scene().sceneRect()).boundingRect()
        if page.top()<44:return
        painter.save()
        painter.resetTransform()
        painter.setPen(QColor('#8b9ab1'))
        f=QFont('Microsoft YaHei')
        f.setPixelSize(12)
        painter.setFont(f)
        painter.drawText(16,26,'画布预览')
        painter.drawText(self.viewport().width()-60,26,f'{self.transform().m11()*100:.0f}%')
        painter.restore()


    def fit(self):self.fitInView(self.scene().sceneRect().adjusted(-24,-24,24,24),Qt.AspectRatioMode.KeepAspectRatio)
    def resizeEvent(self,e):super().resizeEvent(e);self.fit()
    def showEvent(self,e):super().showEvent(e);self.fit()

class Studio(Workbench, WheelActions, LibraryMixin, EditorTools, SleepCycle, StartupControls, QMainWindow):
    def __init__(self,data_dir=None,start_bridge=True,login=None,*,from_login=False):
        super().__init__()
        for fontname in ('msyh.ttc','segoeui.ttf','segmdl2.ttf'):
            fontpath=Path(os.environ.get('SystemRoot',r'C:\Windows'))/'Fonts'/fontname
            if fontpath.is_file():QFontDatabase.addApplicationFont(str(fontpath))
        self.setWindowTitle('VK03 Studio · 独立控制面板');self.resize(1440,880);self.setMinimumSize(1120,720)
        self.data=Path(data_dir or QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation));self.data.mkdir(parents=True,exist_ok=True);self.store = LayoutStore(self.data)
        self.load_error = ''
        self.collapsed = False
        self.preview_id=None
        self.config = self.store.root / (uuid.uuid4().hex + '.json')
        try:
            self.config = self.store.current()
            self.doc = load(self.config)
        except Exception as exc:
            self.load_error = str(exc)
            self.doc = document()
        self.values={'volume':0,'muted':False,'media':{},'cpu':None,'memory':None};self.images={};self.device=None;self.bridge=None;self.rebuilding=False;self.touch_active=None;self.power_armed=None;self.last_volume=0;self.volume_hold=0;self.volume_pending=None;self.history=[copy.deepcopy(self.doc)];self.future=[];self.quitting=False;self.manual_disconnect=True
        self.animation_time=time.monotonic();self.movie=None;self.player=QMediaPlayer(self);self.sink=QVideoSink(self);self.player.setVideoSink(self.sink);self.player.setLoops(QMediaPlayer.Loops.Infinite);self.sink.videoFrameChanged.connect(self.video_frame);self.player.errorOccurred.connect(lambda *_:self.message('视频无法播放：'+self.player.errorString()))
        self.net_meter=NetworkMeter()
        self.sensors=Readings()
        self.sensor_reader=SensorReader(ROOT,self)
        self.sensor_reader.samples.connect(self.receive_sensors)
        self.sensor_reader.notice.connect(self.monitor_notice)
        self.sensor_live=start_bridge
        self.board=BoardSession(ROOT,self)
        self.board.samples.connect(self.board_samples)
        self.board.changed.connect(self.refresh_access)
        self.app_admin=is_admin()
        self.board_service=BoardService(ROOT,self,start_bridge)
        self.board_service.changed.connect(self.service_changed)
        self.board_service.samples.connect(self.service_samples)
        self.sensor_reader.gpu_only=self.app_admin and start_bridge
        self.driver_status=driver_state()
        self.snapshot_time=0
        self.init_power()
        self.login = login
        self.from_login=from_login
        self.end_startup()
        self.options_error = ''
        try:
            self.options = load_options(self.data)
        except (ValueError, OSError) as exc:
            self.options = DEFAULTS.copy()
            self.options_error = f'启动设置读取失败，已关闭自动连接：{exc}'
        self.reconnect_armed = False
        self.attempts_left = 0
        self.connect_timer = QTimer(self)
        self.connect_timer.setSingleShot(True)
        self.connect_timer.timeout.connect(self.reconnect_device)
        self.last_error = ''
        self.last_attempt = self.last_failure = self.last_loss = None
        self.retry_count = 0
        self.waiting_usb = self.recovery_paused = False
        self.send_rate = None
        self.window_state=WindowPlayback()
        self.music_panel = None
        self.build_ui();self.rebuild();self.load_media();self.build_tray();self.autosave=QTimer(self);self.autosave.setSingleShot(True);self.autosave.timeout.connect(self.save_doc)
        self.sync_sensor_menu()
        self.frame_timer=QTimer(self);self.frame_timer.setTimerType(Qt.PreciseTimer);self.frame_timer.timeout.connect(self.tick);self.frame_timer.start(round(1000/self.doc['fps']));self.poll=QTimer(self);self.poll.timeout.connect(self.refresh_state);self.poll.start(1000)
        if start_bridge:self.bridge=SystemBridge(ROOT);self.bridge.snapshot.connect(self.receive_state);self.bridge.error.connect(self.message);self.bridge.post('state.get',{'player':self.player_choice.currentData()})
        import psutil
        psutil.cpu_percent()
        if start_bridge:
            self.board_service.poll(self.builtin.isChecked())
        if start_bridge and self.builtin.isChecked():
            self.sensor_reader.start()
        if self.options_error:self.message(self.options_error)
        if self.load_error:self.message('原配置无法载入，暂以默认方案打开；原文件未覆盖：'+self.load_error)
        for key,fn in [('Ctrl+S',self.save_from_editor),('Ctrl+Z',self.undo),('Ctrl+Y',self.redo)]:
            a=QAction(self);a.setShortcut(key);a.triggered.connect(fn);self.addAction(a)
    def changeEvent(self,event):
        super().changeEvent(event)
        if (event.type()==QEvent.ActivationChange and self.isActiveWindow()
                and hasattr(self,'startup_notice') and not self.quitting):
            self.refresh_login()

    def show_page(self,i,selected=None):
        self.pages.setCurrentIndex(i)
        if hasattr(self,"startup_notice"):self.refresh_login()
        if i==1:self.refresh_library(selected)
        if i==3:self.check_driver()
        for n,b in enumerate(self.nav_buttons):b.setChecked(n==i)
    def build_editor(self):
        page=QWidget()
        layout=QVBoxLayout(page)
        layout.setContentsMargins(0,0,0,0)
        layout.setSpacing(10)
        row=QHBoxLayout()
        row.addWidget(caption('当前方案','muted'))
        self.layout_name=caption(self.doc['name'])
        self.layout_name.setMaximumWidth(181)
        row.addWidget(self.layout_name)
        row.addStretch()
        for text,fn,icon in [('撤销',self.undo,'\ue7a7'),('重做',self.redo,'\ue7a6'),
                             ('导入',self.import_scene,'\ue8b5'),('导出',lambda:self.export_scene(),'\ue8b6')]:
            b=button(text,fn)
            b.setIcon(symbol(icon))
            row.addWidget(b)
        row.addWidget(button('保存方案',self.save_from_editor,True))
        layout.addLayout(row)
        split=QSplitter(Qt.Horizontal)
        layout.addWidget(split,1)
        left=QFrame()
        left.setObjectName('card')
        left.setMinimumWidth(190)
        left.setMaximumWidth(268)
        ll=QVBoxLayout(left)
        ll.setContentsMargins(12,14,12,12)
        ll.setSpacing(9)
        ll.addWidget(caption('组件与图层'))
        self.kind_select=QComboBox()
        for key,(name,*_) in TYPES.items():
            self.kind_select.addItem(layer_icon(key),name,key)
        ll.addWidget(self.kind_select)
        ll.addWidget(button('＋  添加组件',self.add_widget))
        self.layers=QListWidget()
        self.layers.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.layers.currentRowChanged.connect(self.layer_selected)
        ll.addWidget(self.layers,1)
        for pair in [(('上移',lambda:self.reorder(-1)),('下移',lambda:self.reorder(1))),
                     (('复制',self.duplicate),('删除',self.remove_widget))]:
            r=QHBoxLayout()
            for text,fn in pair:r.addWidget(button(text,fn))
            ll.addLayout(r)
        split.addWidget(left)
        center=QWidget()
        cl=QVBoxLayout(center)
        cl.setContentsMargins(0,0,0,0)
        cl.setSpacing(10)
        self.scene=PanelScene(self)
        self.scene.selectionChanged.connect(self.scene_selected)
        self.view=FitView(self.scene)
        self.view.setRenderHints(QPainter.Antialiasing|QPainter.SmoothPixmapTransform)
        cl.addWidget(self.view,1)
        bg=QFrame()
        bg.setObjectName('card')
        bl=QVBoxLayout(bg)
        bl.setContentsMargins(14,12,14,12)
        row=QHBoxLayout()
        row.addWidget(caption('画布背景'))
        self.media_label=label('渐变纯色背景',True)
        self.media_label.setWordWrap(False)
        self.media_label.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        row.addWidget(self.media_label,1)
        row.addWidget(button('图片 / GIF / 视频',self.choose_background))
        row.addWidget(button('清除',self.clear_background))
        bl.addLayout(row)
        row=QHBoxLayout()
        row.addWidget(button('底色',self.choose_bg_color))
        self.fit=QComboBox()
        self.fit.addItem('填满屏幕（裁剪）','cover')
        self.fit.addItem('完整显示（留白）','contain')
        self.fit.currentIndexChanged.connect(self.change_fit)
        row.addWidget(self.fit,1)
        self.fps=QComboBox()
        self.fps.addItem('15 FPS',15)
        self.fps.addItem('30 FPS',30)
        self.fps.currentIndexChanged.connect(self.change_fps)
        row.addWidget(self.fps)
        bl.addLayout(row)
        self.pure=QCheckBox('仅播放背景')
        self.pure.setToolTip('保留所有图层，暂停组件的显示与触摸')
        self.pure.toggled.connect(self.change_pure)
        self.setup_crop(bl)
        cl.addWidget(bg)
        split.addWidget(center)
        self.build_inspector(split)
        self.pages.addWidget(page)
    def build_device(self):
        page=self.device_scroll=QScrollArea()
        page.setWidgetResizable(True)
        page.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        content=QWidget()
        page.setWidget(content)
        page_layout=QVBoxLayout(content)
        page_layout.setSizeConstraint(QLayout.SetMinimumSize)
        l=panel(page_layout,'设备连接   ·   VK03   /   960 × 360')
        l.setSpacing(7)
        l.addWidget(label('请先退出 MythTool 和其他 VK03 面板。诊断仅读取接口和芯片信息，不初始化屏幕。', True))
        self.device_detail = label('尚未连接。编辑与保存方案无需连接设备。')
        self.device_detail.setTextFormat(Qt.TextFormat.PlainText)
        self.device_detail.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Minimum)
        self.device_detail.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        l.addWidget(self.device_detail)
        row = QHBoxLayout()
        self.device_action = button('连接屏幕', self.connect_device)
        self.diagnose = button('连接诊断', self.diagnose_device)
        row.addWidget(self.device_action)
        row.addWidget(self.diagnose)
        self.export_report=button('导出诊断报告',self.show_report,True)
        self.export_report.setToolTip('预览并保存本次运行的脱敏报告，无需断开屏幕')
        row.addWidget(self.export_report)
        l.addLayout(row)
        row.addStretch()
        l=panel(page_layout,'启动与重连')
        l.setSpacing(7)
        self.build_startup_controls(l)
        connect_row=QHBoxLayout()
        connect_row.setSpacing(28)
        self.auto_connect = QCheckBox('启动后自动连接屏幕')
        self.auto_reconnect = QCheckBox('连接中断后自动重连')
        for box, key in ((self.auto_connect, 'auto_connect'), (self.auto_reconnect, 'auto_reconnect')):
            box.setChecked(self.options[key])
            box.toggled.connect(self.change_options)
            connect_row.addWidget(box)
        connect_row.addStretch()
        l.addLayout(connect_row)
        l.addWidget(label('自动连接适用于手动打开和登录启动。关闭此项后，仍可手动连接。', True))
        self.sleep_off=QCheckBox('系统睡眠时关闭小屏显示，唤醒后恢复（实验）')
        self.sleep_off.setChecked(self.options['sleep_off'])
        self.sleep_off.toggled.connect(self.change_options)
        l.addWidget(self.sleep_off)
        self.sleep_summary=label('仅在小屏已连接时发送熄屏指令。实际背光取决于设备和 USB 供电。',True)
        self.sleep_summary.setVisible(self.sleep_off.isChecked())
        l.addWidget(self.sleep_summary)
        l=panel(page_layout,'小屏方向与亮度')
        self.rotate_180=QCheckBox('画面和触摸一起翻转 180°（适用于倒装的 VK03-M）')
        self.rotate_180.setChecked(self.options.get('rotate_180',False))
        self.rotate_180.toggled.connect(self.change_options)
        l.addWidget(self.rotate_180)
        l.addWidget(label('断开后可切换方向，连接时生效。编辑预览始终保持正向。',True))
        l.setSpacing(7)
        self.brightness = QSlider(Qt.Orientation.Horizontal)
        self.brightness.setRange(10, 100)
        self.brightness.sliderReleased.connect(self.change_brightness)
        l.addWidget(self.brightness)
        l.addWidget(label('10–100% · 软件调暗，不改变屏幕背光', True))
        self.stats = label('输出：未连接', True)
        l.addWidget(self.stats)
        page_layout.addStretch()
        self.pages.addWidget(page)

    def show_report(self):
        dialog=ReportDialog(self,lambda:make_report(self,ROOT,STUDIO_VERSION))
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def change_options(self,*_):
        connect, reconnect = self.auto_connect.isChecked(), self.auto_reconnect.isChecked()
        try:
            player=self.player_choice.currentData()
            rotation=self.rotate_180.isChecked()
            tray_login=self.login_tray.isChecked()
            save_options(self.data, connect, reconnect, self.sleep_off.isChecked(), player, self.builtin.isChecked(),
                         rotate_180=rotation,login_tray=tray_login)
            self.options.update(rotate_180=rotation,login_tray=tray_login)
            if self.builtin.isChecked()!=self.options.get('built_in_sensors',True):
                self.options['built_in_sensors']=self.builtin.isChecked()
                self.sensor_retry.setEnabled(self.builtin.isChecked())
                if self.sensor_live:
                    self.board_service.poll(self.builtin.isChecked(),force=True)
                if self.builtin.isChecked():
                    if self.sensor_live:self.sensor_reader.start()
                else:
                    self.board.stop()
                    self.sensor_reader.stop()
                    self.board_service.last=None
                    self.sensors.discard('service')
                    self.receive_sensors({})
                    self.monitor_notice('内置采集已关闭，使用已有的外部数据源。')
            self.refresh_access()
            self.options.update(auto_connect=connect, auto_reconnect=reconnect, sleep_off=self.sleep_off.isChecked(),player=player)
            self.message('设置已保存')
            if self.bridge:
                self.bridge.post('state.get',{'player':player})
        except OSError as exc:
            for box, key in ((self.auto_connect, 'auto_connect'), (self.auto_reconnect, 'auto_reconnect')):
                box.blockSignals(True)
                box.setChecked(self.options[key])
                box.blockSignals(False)
            for box,key,default in ((self.rotate_180,'rotate_180',False),(self.login_tray,'login_tray',True)):
                box.blockSignals(True)
                box.setChecked(self.options.get(key,default))
                box.blockSignals(False)
            self.builtin.blockSignals(True)
            self.builtin.setChecked(self.options.get('built_in_sensors',True))
            self.builtin.blockSignals(False)
            self.sleep_off.blockSignals(True)
            self.sleep_off.setChecked(self.options['sleep_off'])
            self.sleep_off.blockSignals(False)
            self.player_choice.setCurrentIndex(self.player_choice.findData(self.options.get('player','auto')))
            self.message('连接设置保存失败：' + str(exc))
            return
        self.sleep_summary.setVisible(self.sleep_off.isChecked())
        if not self.sleep_off.isChecked() and (self.wake_pending or self.wake_retry):
            self.disconnect_device()
        if self.startup_pending and not connect:
            self.disconnect_device()
        elif self.connect_timer.isActive() and not self.wake_retry and not (reconnect if self.reconnect_armed else connect):
            self.disconnect_device()

    def build_about(self):
        page=QWidget()
        page_layout=QVBoxLayout(page)
        content=QWidget()
        scroll=QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(content)
        page_layout.addWidget(scroll)
        page_layout=QVBoxLayout(content)
        layout=panel(page_layout,'媒体播放器')
        self.player_choice=QComboBox()
        for text,key in [('自动 · 优先正在播放的会话','auto'),('Windows 当前会话','system'),
                         ('网易云音乐','netease'),('QQ 音乐','qq')]:
            self.player_choice.addItem(text,key)
        self.player_choice.setCurrentIndex(self.player_choice.findData(self.options.get('player','auto')))
        self.player_choice.activated.connect(self.change_options)
        layout.addWidget(self.player_choice)
        self.media_info=label('正在查询 Windows 媒体会话…',True)
        layout.addWidget(self.media_info)
        layout=panel(page_layout,'硬件监控')
        row=QHBoxLayout()
        self.builtin=QCheckBox('启用内置采集')
        self.builtin.setChecked(self.options.get('built_in_sensors',True))
        self.builtin.toggled.connect(self.change_options)
        row.addWidget(self.builtin)
        row.addStretch()
        self.driver_badge=caption('PawnIO','tag')
        row.addWidget(self.driver_badge)
        self.driver_link=button('驱动指引',self.driver_guide)
        self.sensor_retry=button('重新检测',self.retry_sensors)
        self.sensor_retry.setEnabled(self.builtin.isChecked())
        self.grant=button('授权采集',self.toggle_board,True)
        row.addWidget(self.driver_link)
        row.addWidget(self.sensor_retry)
        row.addWidget(self.grant)
        layout.addLayout(row)
        self.access_note=label('',True)
        self.access_note.setTextFormat(Qt.PlainText)
        layout.addWidget(self.access_note)
        self.auto_board=QCheckBox('开机自动启用高级硬件监控（PawnIO）')
        self.auto_board.clicked.connect(self.toggle_service)
        layout.addWidget(self.auto_board)
        self.service_note=label('',True)
        self.service_note.setTextFormat(Qt.PlainText)
        layout.addWidget(self.service_note)
        self.refresh_access()
        self.hardware_note=label('正在检测传感器…' if self.builtin.isChecked() else '内置采集已关闭，使用已有的外部数据源。',True)
        self.hardware_note.setTextFormat(Qt.PlainText)
        layout.addWidget(self.hardware_note)
        self.media_info.setTextFormat(Qt.PlainText)
        grid=QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(10)
        grid.setContentsMargins(0,8,0,8)
        self.sensor_rows={}
        for i,key in enumerate(('cpu_temp','gpu_temp','cpu_power','gpu_power','cpu_fan','gpu_fan','ram_temp','gpu')):
            r,c=i//2,3*(i%2)
            title=caption(TYPES[key][0],'muted')
            value=caption('—')
            source=caption('等待读数','muted')
            source.setTextFormat(Qt.PlainText)
            source.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
            grid.addWidget(title,r,c)
            grid.addWidget(value,r,c+1)
            grid.addWidget(source,r,c+2)
            grid.setColumnMinimumWidth(c+1,100)
            grid.setColumnStretch(c+2,1)
            self.sensor_rows[key]=(value,source)
        layout.addLayout(grid)
        layout.addWidget(label('CPU 和内存占用由 Windows 提供。CPU 温度等需要 PawnIO、相应权限和硬件支持。内存取最高温度，风扇 0 RPM 表示读数为零，— 表示暂无数据。',True))
        layout=panel(page_layout,f'VK03 Studio   /   {STUDIO_VERSION} 独立预览版')
        layout.addWidget(label('只使用已验证的屏幕和已有驱动。电源操作须在 2.5 秒内点按两次。关闭窗口后驻留托盘，右键托盘图标退出。',True))
        actions=QHBoxLayout()
        actions.addWidget(button('打开配置文件夹',lambda:os.startfile(str(self.data))))
        actions.addWidget(button('导出诊断报告',self.show_report))
        actions.addStretch()
        layout.addLayout(actions)
        page_layout.addStretch()
        self.pages.addWidget(page)

    def check_driver(self):
        self.driver_status=driver_state()
        self.refresh_access()

    def refresh_access(self):
        state=self.driver_status
        badges={'running':'正在运行','missing':'未安装','stopped':'未运行',
                'installed':'已安装 · 运行状态未知','unknown':'状态未知'}
        self.driver_badge.setText('PawnIO · '+badges[state])
        active=bool(self.board.token)
        enabled=self.builtin.isChecked()
        service=self.board_service
        info=service.info
        busy=service.pending is not None
        self.auto_board.setText('开机自动启用高级硬件监控（PawnIO）' if not info.installed or info.automatic
                                else '已安装高级硬件监控（取消勾选可卸载）')
        self.auto_board.setChecked(info.installed)
        self.auto_board.setEnabled(not busy and (info.installed or
            (enabled and info.state=='off' and state in ('running','installed') and not (active and not self.board.socket))))
        if busy:
            text=('正在安装' if service.pending else '正在卸载')+'高级监控服务，请核对 Windows 授权窗口中的 StudioBoardSetup.exe。'
        elif info.installed:
            text=info.summary+'。取消勾选可卸载本机服务。'
            if not enabled:
                text+='当前已暂停接收，后台服务不受影响。'
            if info.state=='stopped' or not info.automatic:
                text+='可在 Windows 服务中检查「VK03 Studio 高级硬件监控」，或卸载后重新启用。'
        elif info.state=='off':
            text='首次启用需管理员授权。服务随系统启动，退出 Studio 后仍采集。取消勾选可卸载。'
            if active and not self.board.socket:
                text='请先完成或取消本次授权。'
        else:
            text=info.summary+'。请稍后重新检测。'
        self.service_note.setText(('' if busy or not service.error else service.error+' ')+text)
        self.grant.setText(('结束授权' if self.board.socket else '取消等待') if active else '授权采集')
        self.grant.setVisible(active or (not busy and info.state=='off' and not self.app_admin and state in ('running','installed')))
        self.grant.setEnabled(enabled and not busy and (active or info.state=='off'))
        self.sensor_retry.setEnabled(enabled and not active and not busy)
        self.sensor_retry.setToolTip('请先结束本次授权' if active else '重新检查驱动并刷新基础采集')
        self.driver_link.setText('安装指引' if state=='missing' else '驱动指引')
        if not enabled:
            note='已关闭此 Studio 的内置采集。'
        elif busy or info.installed:
            note='高级监控由 Windows 服务提供，Studio 无需以管理员身份运行。' if state in ('running','installed') else '请按驱动指引检查 PawnIO 状态。'
        elif info.state!='off':
            note='正在核对高级监控服务。' if info.state=='checking' else '暂不启用重复采集。'
        elif self.board.message and (active or state in ('running','installed')):
            note=self.board.message
        elif state=='missing':
            note='CPU 温度等需要 PawnIO。点击「安装指引」查看步骤，安装后重新检测。'
        elif state=='stopped':
            note='已安装驱动但尚未运行。请按驱动指引排查后重新检测。'
        elif state=='unknown':
            note='无法确认驱动状态，请稍后重新检测。'
        elif self.app_admin:
            note='Studio 正以管理员身份运行。建议以后普通启动，再单独授权采集器。'
        else:
            note='点击「授权采集」可临时读取 CPU、主板和内存传感器，退出 Studio 后结束。'
        self.access_note.setText(note)
        if hasattr(self,'tray_access'):
            self.tray_access.setVisible(not self.grant.isHidden())
            self.tray_access.setEnabled(self.grant.isEnabled())
            self.tray_access.setText('硬件监控 · '+self.grant.text())

    def service_samples(self,data,stamp):
        if data and self.builtin.isChecked():
            self.sensors.accept('service',data,stamp)
        else:
            self.sensors.discard('service')
        self.refresh_sensors()

    def service_changed(self):
        service=self.board_service
        if service.info.state=='ready' and self.driver_status in ('missing','stopped','unknown'):
            self.driver_status=driver_state()
        if service.info.installed and self.board.token:
            self.board.stop()
        # Even if Studio itself was started as admin, never open the board twice.
        gpu_only=self.app_admin and (service.pending is not None or service.info.state!='off')
        if gpu_only!=self.sensor_reader.gpu_only:
            self.sensor_reader.gpu_only=gpu_only
            if self.sensor_live and self.builtin.isChecked() and not self.quitting:
                self.sensor_reader.start()
        self.refresh_access()

    def toggle_service(self,enable):
        # A click requests a change. Only the verified Windows state sets the tick.
        self.refresh_access()
        if not self.auto_board.isEnabled() or enable==self.board_service.info.installed:
            return
        if enable:
            title='启用开机自动采集'
            text=('安装「VK03 Studio 高级硬件监控」Windows 服务？\n\n'
                  '它以系统权限随电脑启动，读取 CPU 温度、功耗、风扇及内存温度。本机用户可以读取这些数据。'
                  '退出 Studio 后服务仍运行，取消勾选可卸载。\n\n'
                  '请在 Windows 授权窗口中核对 StudioBoardSetup.exe。不会保存密码，也不会更改 PawnIO 驱动。')
        else:
            title='关闭开机自动采集'
            text=('停止并卸载本机的高级硬件监控服务？所有用户都将停止自动采集。'
                  '保留 PawnIO 驱动、个人方案和其他设置，之后仍可临时授权。')
        if QMessageBox.question(self,title,text,QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:
            return
        if enable:
            self.check_driver()
            if self.driver_status not in ('running','installed') or not self.builtin.isChecked():
                return
        self.board_service.change(enable,int(self.winId()),self.builtin.isChecked())

    def retry_sensors(self):
        if not self.builtin.isChecked() or self.board.token or self.board_service.pending is not None:
            return
        self.board.message=''
        self.board_service.error=''
        self.check_driver()
        if self.sensor_live:self.board_service.poll(True,force=True)
        self.sensor_reader.start()

    def toggle_board(self):
        if self.board.token:
            self.board.stop('本次授权已结束。需要时可再次授权采集。' if self.board.pid else
                            '已停止等待。若 Windows 授权窗口仍然打开，请选择「否」。')
            return
        if (not self.builtin.isChecked() or self.app_admin or self.board_service.pending is not None
                or self.board_service.info.state!='off'):
            return
        self.board.message=''
        self.check_driver()
        if self.driver_status in ('running','installed'):
            self.board.start(int(self.winId()))

    def board_samples(self,data):
        if data and self.builtin.isChecked():
            self.sensors.accept('board',data,time.monotonic())
        else:
            self.sensors.discard('board')
        self.refresh_sensors()

    def driver_guide(self):
        self.check_driver()
        dialog=QMessageBox(self)
        dialog.setWindowTitle('PawnIO 驱动指引')
        dialog.setText(self.driver_badge.text())
        dialog.setTextFormat(Qt.PlainText)
        hints={
            'missing':'从 PawnIO 官网选择 Download Now，核对来源后按安装向导完成安装。',
            'stopped':'驱动已安装但没有运行。若安装程序提示重启，请先保存工作并重启。仍未运行时请查看官方说明。',
            'running':'驱动已在运行，无需重复安装。',
            'installed':'系统已登记驱动，但当前权限无法查询运行状态。可以先尝试授权采集。',
            'unknown':'当前无法确认驱动状态。请检查系统权限，先不要重复安装。'}
        dialog.setInformativeText(hints[self.driver_status]+
            '\n\n1. 安装或更新驱动后回到本页，点「重新检测」。'
            '\n2. 临时采集请点「授权采集」（StudioSensors.exe）。如需开机自动采集，请勾选高级监控并核对 StudioBoardSetup.exe。'
            '\n3. 等待硬件初始化。若某项仍显示 —，请检查设备支持或其他监控工具是否占用。'
            '\n\nStudio 不会自动安装驱动，也不会保存管理员凭据。')
        link=dialog.addButton('打开 PawnIO 官网 ↗',QMessageBox.ActionRole)
        check=dialog.addButton('重新检测',QMessageBox.AcceptRole)
        check.setEnabled(self.builtin.isChecked() and not self.board.token)
        cancel=dialog.addButton('关闭',QMessageBox.RejectRole)
        dialog.setDefaultButton(cancel)
        dialog.exec()
        if dialog.clickedButton()==link:
            if not QDesktopServices.openUrl(QUrl('https://pawnio.eu/')):
                self.message('无法打开浏览器，请访问 https://pawnio.eu/')
        elif dialog.clickedButton()==check:
            self.retry_sensors()

    def monitor_notice(self,note):
        if self.hardware_note.text()!=note:
            self.hardware_note.setText(note)
            logging.info('Hardware monitor: %s',note)

    def receive_sensors(self,data):
        if data and self.builtin.isChecked():
            self.sensors.accept('native',data,time.monotonic())
        else:
            self.sensors.discard('native')
        self.refresh_sensors()

    def refresh_sensors(self):
        self.values.update(self.sensors.combined(time.monotonic()))
        self.sync_sensor_menu()
        for k in SensorFilter.limits:
            value=self.values.get(k)
            unit=EXTRA_SENSORS[k][1] if k in EXTRA_SENSORS else '%' if k=='gpu' else '°C'
            source=self.sensors.sources.get(k,'')
            precision=0 if unit in ('RPM','%') else 1
            display=f'{value:.{precision}f} {unit}' if value is not None else ('正在采样' if source else '—')
            reading,origin=self.sensor_rows[k]
            reading.setText(display)
            origin.setToolTip(source)
            origin.setText(source or '暂无来源')
            origin.setStyleSheet('color:#86e5cc' if source.startswith(('内置','服务')) else '')
        self.scene.update()

    def sync_sensor_menu(self):
        for k in EXTRA_SENSORS:
            item=self.kind_select.model().item(self.kind_select.findData(k))
            available=self.values.get(k) is not None
            item.setEnabled(available)
            item.setText(TYPES[k][0] if available else TYPES[k][0]+' · 暂无数据')
        if self.values.get('gpu_fan') is not None and self.sensors.sources.get('gpu_fan','').startswith('NVML'):
            self.kind_select.model().item(self.kind_select.findData('gpu_fan')).setText('GPU 风扇 · 目标')

    def update_sources(self,data):
        music=data.get('media') or {}
        if music.get('available'):
            state='已连接 · '+str(music.get('source',''))+'  /  '+str(music.get('status',''))
        elif music.get('status')=='Window':
            source='网易云音乐' if music.get('source')=='cloudmusic' else 'QQ 音乐'
            label_state={True:'播放中',False:'已暂停'}.get(music.get('playing'),'状态未知')
            state=f'{source} · {label_state}'
            if music.get('source')=='cloudmusic':
                state+=' · 请保持网易云默认全局快捷键 Ctrl + Alt + P / ← / → 开启'
        elif any(e.get('component')=='media' for e in data.get('errors',[])):
            state='读取 Windows 媒体会话失败，请检查系统权限。'
        else:
            state='未找到匹配会话，请在播放器中启用系统媒体控制并播放一首歌曲。'
        self.media_info.setText(state)

    def present_at_start(self):
        if (self.from_login and self.login_tray.isChecked() and not self.options_error
                and not self.load_error and QSystemTrayIcon.isSystemTrayAvailable()
                and self.tray.isVisible()):
            # A never-shown widget still needs an HWND for WM_POWERBROADCAST.
            self.winId()
            return
        self.show()

    def restore_window(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def build_tray(self):
        icon=brand_icon();self.setWindowIcon(icon);self.tray=QSystemTrayIcon(icon,self);menu=QMenu();menu.addAction('打开 VK03 Studio',self.restore_window);menu.addAction('保存方案',self.save_doc);self.tray_access=menu.addAction('硬件监控',self.toggle_board);self.refresh_access();menu.addSeparator();menu.addAction('退出',self.quit_app);self.tray.setContextMenu(menu);self.tray.setToolTip('VK03 Studio');self.tray.activated.connect(lambda reason:self.restore_window() if reason==QSystemTrayIcon.ActivationReason.DoubleClick else None);self.tray.show()
    def message(self,text):
        if 'CloudMusic hotkeys' in str(text) or 'Keyboard busy' in str(text):
            text='请松开按键并检查网易云全局快捷键'
            self.screen_message=(text,time.monotonic()+2)
        if 'Player did not acknowledge' in str(text):
            text='播放器未响应，请检查媒体控制设置'
            self.screen_message=(text,time.monotonic()+2)
        if hasattr(self,'notice'):self.notice.setText(str(text))
        logging.info(str(text))
    def selected(self):
        items=self.scene.selectedItems();return items[0].v if items else None
    def rebuild(self,selected=None):
        self.music_panel=None
        self.preview_id=None
        self.touch_active=None
        self.wheel_hidden=wheel_members(self.doc)
        if not any(v['type']=='drawer' for v in self.doc['widgets']):
            self.collapsed=False
        self.layout_name.setToolTip(self.doc['name'])
        self.layout_name.setText(self.layout_name.fontMetrics().elidedText(self.doc['name'],Qt.ElideRight,168))
        self.rebuilding=True;self.sync_crop();self.scene.guides=[];self.scene.clear();self.layers.clear();self.images={}
        for i,v in enumerate(self.doc['widgets']):
            if v['icon']:
                image=QPixmap(v['icon'])
                if not image.isNull():self.images[v['icon']]=image
            item=WidgetItem(v,self);item.setZValue(i);item.setVisible(not self.doc['background_only']);self.scene.addItem(item);self.layers.addItem(v['name'] if v['name']==TYPES[v['type']][0] else v['name']+'  ·  '+TYPES[v['type']][0])
            self.layers.item(i).setIcon(layer_icon(v['type']))
            if v['id'] in self.wheel_hidden:
                item.setAcceptedMouseButtons(Qt.NoButton)
                self.layers.item(i).setText('轮盘  ·  '+v['name'])
                self.layers.item(i).setToolTip('轮盘快捷项 · 点击可编辑')
            if v['id']==selected:item.setSelected(True);self.layers.setCurrentRow(i)
        self.fit.blockSignals(True);self.fit.setCurrentIndex(0 if self.doc['fit']=='cover' else 1);self.fit.blockSignals(False);self.fps.blockSignals(True);self.fps.setCurrentIndex(0 if self.doc['fps']==15 else 1);self.fps.blockSignals(False);self.pure.blockSignals(True);self.pure.setChecked(self.doc['background_only']);self.pure.blockSignals(False);self.brightness.setValue(self.doc['brightness']);self.rebuilding=False;self.show_properties();self.scene.update()
    def scene_selected(self):
        if self.rebuilding or self.quitting:return
        self.preview_id=None
        v=self.selected();self.layers.blockSignals(True);self.layers.setCurrentRow(next((i for i,w in enumerate(self.doc['widgets']) if v and w['id']==v['id']),-1));self.layers.blockSignals(False);self.show_properties()
    def layer_selected(self,index):
        if self.rebuilding:return
        self.preview_id=None
        self.scene.blockSignals(True);self.scene.clearSelection()
        if 0<=index<len(self.doc['widgets']):
            wanted=self.doc['widgets'][index]['id']
            for item in self.scene.items():
                if item.v['id']==wanted:item.setSelected(True)
        self.scene.blockSignals(False);self.show_properties()
    def show_properties(self):
        self.rebuilding=True;v=self.selected();self.selection_name.setText(v['name'] if v else '选择一个组件')
        if v:
            for key,box in self.fields.items():box.setValue(round((1-v[key])*100) if key.endswith('alpha') or key=='opacity' else round(v[key]))
            self.fill_color_button.setEnabled(v['type'] in {'volume','brightness','wheel'}|MEMORY_TYPES);self.fill_color_button.setStyleSheet('QPushButton {background:'+v.get('fill_color','#a397ec')+';}');self.name_field.setText(v['name']);self.font_field.setCurrentFont(QFont(v['font']));self.show_text.setChecked(v['show_text']);self.glow.setEnabled(v['type'] in MONITOR_TYPES);self.glow.setChecked(v.get('glow',False));self.transparent.setChecked(v['transparent']);self.target.setText(v['target']);self.color_button.setStyleSheet('QPushButton {background:'+v['color']+';}')
        self.style_picker.setVisible(v is not None)
        if v:
            self.style_picker.set_widget(v,widget_style(self.doc,v))
        self.show_tools(v)
        self.rebuilding=False
    def commit_drag(self):
        # Qt moves all selected items together. Commit once, without rebuilding
        # the scene inside a mouse event or resetting unrelated property fields.
        changed = False
        for item in self.scene.selectedItems():
            v = item.v
            x = min(960 - v['w'], round(item.x()))
            y = min(360 - v['h'], round(item.y()))
            if (v['x'], v['y']) != (x, y):
                v.update(x=x, y=y)
                changed = True
            item.setPos(x, y)
        current = self.selected()
        if current:
            for key in ('x', 'y'):
                self.fields[key].setValue(round(current[key]))
        if changed:
            self.commit()

    def apply_properties(self,*_):
        if self.rebuilding:return
        v=self.selected()
        if not v:return
        for key,box in self.fields.items():v[key]=1-box.value()/100 if key.endswith('alpha') or key=='opacity' else box.value()
        if v['type']=='shortcut' and self.target.text()!=v['target']:
            v.update(target=self.target.text().strip(),target_locked=False)
            if v.get('auto_icon'):
                v.update(icon='',auto_icon=False)
            if not v['icon']:
                self.extract_icon(v)
        v['x']=min(v['x'],960-v['w']);v['y']=min(v['y'],360-v['h']);v.update(name=self.name_field.text()[:100],font=self.font_field.currentFont().family(),show_text=self.show_text.isChecked(),glow=self.glow.isChecked(),transparent=self.transparent.isChecked());self.commit(True,v['id'])
    def commit(self,rebuild=False,selected=None):
        try:validate(self.doc)
        except Exception as e:self.message(str(e));return
        if self.history[-1]!=self.doc:self.history.append(copy.deepcopy(self.doc));self.history=self.history[-60:];self.future=[]
        if rebuild:self.rebuild(selected)
        self.autosave.start(700);self.message('已修改 · 自动保存中')
    def save_from_editor(self):
        focus = QApplication.focusWidget()
        if focus and self.props.isAncestorOf(focus):
            focus.clearFocus()
        self.save_doc()

    def save_doc(self):
        try:
            if self.load_error:
                self.config = self.store.add(self.doc)
                self.store.activate(self.config)
                self.load_error = ''
            else:
                save(self.config,self.doc)
            self.message('方案已保存')
            return True
        except Exception as e:self.message('保存失败：'+str(e))
    def undo(self):
        if len(self.history)<2:return
        selected=(self.selected() or {}).get('id')
        self.future.append(self.history.pop());self.doc=copy.deepcopy(self.history[-1]);self.rebuild(selected);self.load_media();self.frame_timer.setInterval(round(1000/self.doc['fps']));self.autosave.start(700)
    def redo(self):
        if not self.future:return
        selected=(self.selected() or {}).get('id')
        self.doc=copy.deepcopy(self.future.pop());self.history.append(copy.deepcopy(self.doc));self.rebuild(selected);self.load_media();self.frame_timer.setInterval(round(1000/self.doc['fps']));self.autosave.start(700)
    def add_widget(self):
        kind=self.kind_select.currentData()
        if len(self.doc['widgets'])>=80:
            self.message('每个方案最多添加 80 个组件。')
            return
        if kind in EXTRA_SENSORS and self.values.get(kind) is None:
            self.message('尚未读取到稳定数据，请检查设置页。')
            return
        v=widget(kind,32,32)
        if kind=='wheel':
            v.update(x=432,y=132,slots=self.preset_ids())
        if kind=='gpu_fan' and self.sensors.sources.get(kind,'').startswith('NVML'):
            v['name']='GPU 风扇目标'
        self.doc['widgets'].append(v);self.doc['background_only']=False;self.commit(True,v['id'])
    def duplicate(self):
        v=self.selected()
        if not v:return
        if len(self.doc['widgets'])>=80:self.message('每个方案最多添加 80 个组件。');return
        n=copy.deepcopy(v);n['id']=uuid.uuid4().hex;n['x']=min(960-n['w'],n['x']+20);n['y']=min(360-n['h'],n['y']+20);self.doc['widgets'].append(n);self.commit(True,n['id'])
    def remove_widget(self):
        v=self.selected()
        if v:
            for w in self.doc['widgets']:
                if w['type']=='wheel' and v['id'] in w['slots']:
                    w['slots'].remove(v['id'])
            self.doc['widgets'].remove(v)
            self.commit(True)
    def reorder(self,delta):
        v=self.selected()
        if not v:return
        i=self.doc['widgets'].index(v);j=i+delta
        if 0<=j<len(self.doc['widgets']):self.doc['widgets'][i],self.doc['widgets'][j]=self.doc['widgets'][j],self.doc['widgets'][i];self.commit(True,v['id'])
    def reuse_style(self):
        v=self.selected();family={'shortcut','shutdown','restart'}
        if not v:return
        monitors=NETWORK if v['type'] in NETWORK else set(EXTRA_SENSORS) if v['type'] in EXTRA_SENSORS else MONITOR_TYPES
        if v['type'] in monitors:
            for target in self.doc['widgets']:
                if target['type'] in monitors:copy_monitor_style(v,target)
        elif v['type'] in family:
            for target in self.doc['widgets']:
                if target['type'] in family:copy_style(v,target)
        else:self.message('可复用CPU/GPU四项的文字样式，或快捷/电源按钮的外观');return
        self.commit(True,v['id'])
    def choose_text_color(self):
        v=self.selected()
        if v:
            c=QColorDialog.getColor(QColor(v['color']),self,'文字颜色')
            if c.isValid():v['color']=c.name();self.commit(True,v['id'])
    def choose_fill_color(self):
        v=self.selected()
        if v and v['type'] in {'volume','brightness','wheel'}|MEMORY_TYPES:
            c=QColorDialog.getColor(QColor(v.get('fill_color','#a397ec')),self,'进度填充颜色')
            if c.isValid():v['fill_color']=c.name();self.commit(True,v['id'])
    def choose_target(self):
        p,_=QFileDialog.getOpenFileName(self,'选择程序、文件或快捷方式')
        if p:self.target.setText(p);self.apply_properties()
    def choose_folder(self):
        p=QFileDialog.getExistingDirectory(self,'选择文件夹')
        if p:self.target.setText(p);self.apply_properties()
    def import_asset(self,path):
        p=Path(path);folder=self.data/'assets';folder.mkdir(exist_ok=True);target=folder/(uuid.uuid4().hex+p.suffix.lower());shutil.copy2(p,target);return str(target)
    def choose_icon(self):
        v=self.selected()
        if not v or v['type'] not in ('shortcut','shutdown','restart'):self.message('请选择一个按钮');return
        p,_=QFileDialog.getOpenFileName(self,'选择按钮图片','','图片 (*.png *.jpg *.jpeg *.webp *.bmp *.gif)')
        if p:
            try:
                reader=QImageReader(p);size=reader.size()
                if size.width()*size.height()>36000000:raise ValueError('图片尺寸过大')
                image=reader.read()
                if image.isNull():raise ValueError('无法读取图片')
                side=min(image.width(),image.height());image=image.copy((image.width()-side)//2,(image.height()-side)//2,side,side).scaled(512,512,Qt.AspectRatioMode.IgnoreAspectRatio,Qt.TransformationMode.SmoothTransformation);folder=self.data/'assets';folder.mkdir(exist_ok=True);target=folder/(uuid.uuid4().hex+'.png');image.save(str(target));v.update(icon=str(target),auto_icon=False,icon_size=100);self.commit(True,v['id'])
            except Exception as e:self.message(str(e))
    def clear_icon(self):
        v=self.selected()
        if v:v.update(icon='',auto_icon=False);self.commit(True,v['id'])
    def choose_background(self):
        p,_=QFileDialog.getOpenFileName(self,'选择背景','','图片与视频 (*.png *.jpg *.jpeg *.webp *.bmp *.gif *.mp4 *.mkv *.mov *.webm *.avi *.m4v)')
        if p:
            try:self.doc['media']=self.import_asset(p);self.reset_crop();self.load_media();self.commit()
            except Exception as e:self.message(str(e))
    def choose_bg_color(self):
        c=QColorDialog.getColor(QColor(self.doc['background']),self,'背景颜色')
        if c.isValid():self.doc['background']=c.name();self.commit();self.scene.update()
    def clear_background(self):self.doc['media']='';self.load_media();self.commit()
    def load_media(self):
        from PySide6.QtGui import QMovie
        self.player.stop()
        if self.movie:self.movie.stop();self.movie.deleteLater();self.movie=None
        self.scene.frame=None;p=self.doc['media'];self.media_label.setText(Path(p).name if p else '渐变纯色背景')
        if not p:return
        if not Path(p).is_file():self.message('背景素材丢失，请重新选择');return
        suffix=Path(p).suffix.lower()
        if suffix=='.gif':self.movie=QMovie(p);self.movie.frameChanged.connect(lambda _:self.update_gif());self.movie.start()
        elif suffix in ('.mp4','.mkv','.mov','.webm','.avi','.m4v'):self.player.setSource(QUrl.fromLocalFile(p));self.player.play()
        else:self.scene.frame=QImage(p)
        self.scene.update()
    def update_gif(self):self.scene.frame=self.movie.currentImage();self.scene.update()
    def video_frame(self,frame):
        if self.doc['media'] and self.player.source().toLocalFile() and Path(self.player.source().toLocalFile())==Path(self.doc['media']) and frame.isValid():self.scene.frame=frame.toImage();self.scene.update()
    def change_widget_style(self,index):
        if self.rebuilding:
            return
        v=self.selected()
        style=self.style_picker.itemData(index)
        if not v or v['id']!=self.style_picker.widget_id or not style or widget_style(self.doc,v)==style:
            return
        if style==inherited_style(self.doc,v['type']):
            v.pop('widget_style',None)
        else:
            v['widget_style']=style
        self.scene.update()
        self.commit()

    def change_fit(self,*_):
        if not self.rebuilding:self.doc['fit']=self.fit.currentData();self.scene.update();self.commit()
    def change_fps(self,*_):
        if not self.rebuilding:self.doc['fps']=self.fps.currentData();self.frame_timer.setInterval(round(1000/self.doc['fps']));self.commit()
    def change_pure(self,value):
        if not self.rebuilding:self.doc['background_only']=value;self.commit(True)
    def change_brightness(self):self.doc['brightness']=self.brightness.value();self.scene.update();self.commit()
    def export_scene(self,path=None):
        try:
            doc = self.doc if path is None or path==self.config else load(path)
            import re
            base = re.sub(r'[^\w .()（）-]', '_', doc['name'])[:64]
            p,_=QFileDialog.getSaveFileName(self,'导出方案',base+'.vk03','VK03 方案 (*.vk03)')
            if p:
                if any(v['target'] for v in doc['widgets']):
                    choice=QMessageBox.question(self,'分享与备份','是否保留快捷目标？分享给他人建议选“否”，移除本机路径和网址。',QMessageBox.Yes|QMessageBox.No|QMessageBox.Cancel,QMessageBox.No)
                    if choice==QMessageBox.Cancel:return
                    if choice==QMessageBox.No:
                        doc=copy.deepcopy(doc)
                        for v in doc['widgets']:v['target']=''
                export_bundle(p,doc)
                self.message('方案与素材已导出')
        except Exception as exc:self.message('导出失败：'+str(exc))
    def import_scene(self):
        p,_=QFileDialog.getOpenFileName(self,'导入为新方案','','VK03 方案 (*.vk03)')
        if p:
            try:self.import_as_new(p)
            except Exception as exc:self.message('导入失败：'+str(exc))
    def render_frame(self):
        image=QImage(960,360,QImage.Format.Format_RGB888);image.fill(QColor(self.doc['background']));p=QPainter(image);p.setRenderHint(QPainter.RenderHint.Antialiasing);self.scene.exporting=True
        try:self.scene.render(p,QRectF(0,0,960,360),QRectF(0,0,960,360))
        finally:self.scene.exporting=False;p.end()
        return image
    def tick(self):
        self.animation_time=time.monotonic()
        if self.touch_active and self.touch_active['kind']=='wheel' and self.touch_active.get('moved'):
            self.wheel_event('hover',*self.touch_active['point'])
        if self.isVisible() and self.pages.currentIndex()==0:self.scene.update()
        if self.device and not self.wake_pending and not self.suspended and self.device.stage=='持续传输' and not self.device.stop_flag.is_set() and self.device.isRunning():
            self.device.submit(self.render_frame())
            now=time.monotonic()
            dt=now-self.rate_time
            if dt>=1:
                rate=(self.device.count-self.rate_count)/dt
                self.send_rate=rate
                self.rate_time,self.rate_count=now,self.device.count
                self.stats.setText(f'目标 {self.doc["fps"]} FPS   ·   发送 {rate:.1f} FPS   ·   编码与传输 {self.device.last_send_ms:.1f} ms/帧')
        if self.volume_pending is not None and time.monotonic()-self.last_volume>.065:
            n=self.volume_pending;self.volume_pending=None;self.last_volume=time.monotonic()
            if self.bridge:self.bridge.post('volume.set',{'value':n})
    def refresh_state(self):
        import psutil
        if self.sensor_live:self.board_service.poll(self.builtin.isChecked())
        memory=psutil.virtual_memory();self.values.update(cpu=psutil.cpu_percent(),memory=memory.percent,memory_used=(memory.total-memory.available)/2**30,memory_total=memory.total/2**30)
        try:self.values.update(self.net_meter.sample())
        except (OSError,psutil.Error):self.values.update(upload=None,download=None)
        if self.snapshot_time and time.monotonic()-self.snapshot_time>6:
            self.sensors.discard("fallback")
            self.values['media']={}
            self.sync_sensor_menu()
            self.snapshot_time=0
            self.media_info.setText('等待媒体会话…')
        self.refresh_sensors()
        if self.bridge:
            self.bridge.post('state.get',dict(player=self.player_choice.currentData(),**self.sensors.skip(time.monotonic())))
        self.scene.update()
    def receive_state(self,data):
        if 'sources' in data:
            if data.get('preference',self.player_choice.currentData())!=self.player_choice.currentData():
                data=dict(data,media=None)
            self.snapshot_time=time.monotonic()
            self.sensors.accept('fallback',data,self.snapshot_time)
            self.refresh_sensors()
        if 'media' in data:
            media=self.window_state.observe(data['media'] or {},time.monotonic())
            data=dict(data,media=media)
        if 'sources' in data:
            self.update_sources(data)
        current=self.values.get('media') or {}
        if current.get('status')=='Window' and data.get('window_toggle') and data['window_toggle']==current.get('source'):
            playing=self.window_state.accept_toggle(time.monotonic())
            self.values['media']=dict(current,playing=playing)
        for k in ('volume','muted','media'):
            if k in data and not (k=='volume' and (time.monotonic()<self.volume_hold or self.volume_pending is not None or self.touch_active and self.touch_active.get('kind')=='volume')):self.values[k]=data[k]
        self.scene.update()
    def connection_controls(self, text, busy):
        self.connect_button.setText(text)
        self.device_action.setText(text)
        self.diagnose.setEnabled(not busy)
        self.rotate_180.setEnabled(not busy)

    def schedule_retry(self, text, delay):
        self.device_status(text)
        self.connection_controls('取消连接', True)
        self.connect_timer.start(delay)

    def connect_device(self):
        if self.wake_pending or self.device or self.connect_timer.isActive():
            self.disconnect_device()
            return
        if QMessageBox.question(self,'连接 VK03','请确认已完全退出 MythTool 和其他 VK03 面板，再连接屏幕。现在连接？') != QMessageBox.StandardButton.Yes:
            return
        self.manual_disconnect = False
        self.attempts_left = 0
        self.retry_count=0
        self.recovery_paused=False
        self.start_device()

    def diagnose_device(self):
        if self.wake_pending or self.device or self.connect_timer.isActive():
            return
        self.manual_disconnect = False
        self.start_device(diagnostic=True)

    def start_device(self, diagnostic=False):
        if self.quitting or self.manual_disconnect or self.device or self.wake_pending:
            return
        self.connect_timer.stop()
        conflict=vendor_running()
        if conflict is not False:
            self.disconnect_device(wake_failed=True)
            self.device_error('检测到原厂软件已运行，请从托盘退出原厂软件后再连接或诊断。' if conflict
                              else '[PROCESS] 无法核对其他屏幕程序状态，已暂停连接。请稍后重试。')
            return
        self.last_error = ''
        self.send_rate=None
        self.clear_touch_state()
        if not diagnostic:
            try:
                first=self.render_frame()
            except Exception:
                self.disconnect_device(wake_failed=True)
                self.device_error('[FRAME] 首帧绘制失败，未访问小屏。请检查画面设置。')
                return
        worker = DeviceWorker(self, diagnostic=diagnostic)
        worker.rotate_180=self.rotate_180.isChecked()
        worker.wait_for_usb=self.waiting_usb
        self.rate_time,self.rate_count=time.monotonic(),0
        self.device = worker
        worker.status.connect(self.device_status,Qt.QueuedConnection)
        worker.gesture.connect(self.device_gesture,Qt.QueuedConnection)
        worker.finished.connect(self.device_finished,Qt.QueuedConnection)
        if not diagnostic:
            worker.submit(first)
        self.device_status('正在诊断…' if diagnostic else '正在连接设备…')
        self.connection_controls('取消诊断' if diagnostic else '断开屏幕', True)
        worker.start()

    @Slot(str,float,float)
    def device_gesture(self, phase, x, y):
        if self.device and self.sender() is self.device and not self.suspended and not self.wake_pending and not self.quitting and not self.manual_disconnect:
            if self.device.stop_flag.is_set():
                self.clear_touch_state()
                return
            self.gesture(phase, x, y)

    @Slot(str)
    def device_status(self, text):
        self.device_badge.setText('●  ' + text)
        if (text != '未连接' or not self.last_error) and not (self.last_error and text.startswith('等待')):
            self.device_detail.setText(text)
        if text.startswith('已连接') and not self.manual_disconnect and not self.wake_pending:
            self.end_startup()
            if self.wake_retry:
                self.note_power('restored')
            self.waiting_usb=False
            self.reconnect_armed = True
            self.wake_retry=False
            self.attempts_left = 0

    @Slot(str)
    def device_error(self, text):
        self.last_error = text
        if self.device is None:
            self.last_attempt=self.last_failure=Attempt.capture(None,text)
        self.message(text)
        self.device_detail.setText(text)

    def clear_touch_state(self):
        self.touch_active=self.power_armed=self.volume_pending=None
        self.screen_message=self.music_panel=None
        self.volume_hold=0
        self.scene.update()

    def retry_interrupted(self,worker):
        # Missing Windows nodes require no hardware access. Preserve the retry budget
        # while waiting for both nodes, even after a long physical disconnection.
        if worker.stable_stream:
            self.retry_count=0
        self.waiting_usb=worker.issue=='PNP-MISSING'
        if self.waiting_usb:
            self.schedule_retry('等待 USB 设备…',8000)
            self.device_detail.setText(self.last_error+'\n每 8 秒检查一次 Windows 设备列表。可点击「取消连接」停止等待。')
            return True
        if self.retry_count>=len(RETRY_DELAYS):
            self.recovery_paused=True
            self.device_detail.setText(self.last_error+'\n连续重连未能稳定出图，已暂停。请导出诊断报告，检查后再手动连接。')
            self.device_badge.setText('●  重连已暂停')
            return False
        delay=RETRY_DELAYS[self.retry_count]
        self.retry_count+=1
        self.schedule_retry(f'等待重连 {self.retry_count}/{len(RETRY_DELAYS)}',delay)
        self.device_detail.setText(self.last_error+f'\n将在 {delay//1000} 秒后重新校验设备。可点击「取消连接」停止。')
        return True

    @Slot()
    def device_finished(self):
        worker = self.sender()
        if worker is None or worker is not self.device:
            return
        # QThread.finished can precede native thread-local cleanup. Join the old
        # worker before retiring its QObject or arranging another USB open.
        worker.wait()
        # Collect the final result once, on the GUI thread. No interleaving
        # of worker failure, disconnected and finished callbacks.
        if worker.error_text and not self.manual_disconnect:
            self.device_error(worker.error_text)
        self.device_status('未连接')
        self.last_attempt=Attempt.capture(worker,self.last_error,finished=True,
                                          cancelled=self.manual_disconnect,rate=self.send_rate)
        if self.last_attempt.error:
            self.last_failure=self.last_attempt
            if worker.issue in ('DISPLAY','EARLY-LOSS','STREAM','TOUCH-LOST'):
                self.last_loss=self.last_attempt
        self.device = None
        worker.deleteLater()
        self.connection_controls('连接屏幕', False)
        self.clear_touch_state()
        self.stats.setText('输出：未连接')
        if self.quitting:
            self.quit_app()
            return
        if self.manual_disconnect:
            self.reconnect_armed = False
            return
        if self.wake_pending:
            self.suspend_finished(worker)
            return
        self.waiting_usb=False
        if worker.diagnostic:
            self.device_detail.setText('\n'.join(worker.report))
        elif self.wake_retry:
            if worker.retryable and self.retry_wake(worker):
                return
            self.note_power('stopped')
        elif worker.retryable:
            if self.reconnect_armed and self.auto_reconnect.isChecked():
                if self.retry_interrupted(worker):
                    return
            if self.login_deadline is not None and worker.issue=='PNP-MISSING':
                if self.retry_login_usb(worker):
                    return
            elif not self.reconnect_armed and self.attempts_left and self.auto_connect.isChecked():
                self.attempts_left -= 1
                self.schedule_retry('等待设备就绪…', 4000)
                return
        self.end_startup()
        self.manual_disconnect = True
        self.wake_retry=False
        self.reconnect_armed = False
        self.attempts_left = 0

    def reconnect_device(self):
        if self.quitting or self.manual_disconnect or self.device or self.wake_pending:
            return
        if not self.wake_retry and not (self.auto_reconnect if self.reconnect_armed else self.auto_connect).isChecked():
            self.disconnect_device()
            return
        self.start_device()

    def nativeEvent(self,event_type,message):
        if sys.platform=='win32' and hasattr(self,'sleep_off') and bytes(event_type)==b'windows_generic_MSG':
            from ctypes.wintypes import MSG
            msg=MSG.from_address(int(message))
            if msg.message==0x218:
                self.power_event(msg.wParam)
        return super().nativeEvent(event_type,message)

    def disconnect_device(self,*,wake_failed=False):
        self.end_startup()
        self.interaction_timer.stop()
        if self.wake_pending or self.wake_retry:
            self.note_power('stopped' if wake_failed else 'cancelled')
        self.suspended=self.wake_pending=self.paused_retry=False
        self.waiting_usb=False
        self.connect_timer.stop()
        self.manual_disconnect = True
        self.wake_retry=False
        self.reconnect_armed = False
        self.attempts_left = 0
        self.last_error = ''
        if self.device:
            self.device.stop()
            self.connection_controls('正在断开…', True)
        else:
            self.connection_controls('连接屏幕', False)
            self.device_status('未连接')
        self.clear_touch_state()

    def gesture(self,phase,x,y):
        if phase=='cancel':
            self.clear_touch_state()
            return
        if self.doc['background_only']:return
        if phase=='down':
            self.touch_active=None
            for v in reversed(self.doc['widgets']):
                if v['id'] in self.wheel_hidden or (v.get('in_drawer') and self.collapsed):continue
                if v['type']=='wheel':
                    if math.dist((x,y),center(v))<=min(v['w'],v['h'])/2:
                        self.wheel_press(v,x,y)
                        return
                    continue
                if v['x']<=x<=v['x']+v['w'] and v['y']<=y<=v['y']+v['h']:
                    nx=(x-v['x'])/v['w'];ny=(y-v['y'])/v['h']
                    vertical=v.get('vertical',False)
                    self.touch_active={'id':v['id'],'kind':v['type'],'widget':v,
                        'range':v['type'] in ('volume','brightness') and (ny>=.14 if vertical else ny>.45),
                        'mute':v['type']=='volume' and (ny<.14 if vertical else nx>.85 and ny<.45),'start':(nx,ny)}
                    break
        a=self.touch_active
        if not a:return
        if a['kind']=='wheel':
            self.wheel_event(phase,x,y)
            return
        v=a['widget'];nx=(x-v['x'])/v['w'];ny=(y-v['y'])/v['h']
        if a['range']:
            ratio=(233-ny*270)/190 if v.get('vertical') else (nx*270-8)/251
            n=round(max(0,min(100,ratio*100)))
            if a['kind']=='volume':self.values['volume']=n;self.volume_pending=n;self.volume_hold=time.monotonic()+.8
            else:self.doc['brightness']=max(10,n);self.brightness.setValue(max(10,n))
        if phase=='up':
            self.touch_active=None
            if a['kind']=='brightness' and a['range']:self.commit()
            if not a['range'] and 0<=nx<=1 and 0<=ny<=1 and abs(nx-a['start'][0])+abs(ny-a['start'][1])<.25:self.execute_widget(v,nx,ny,a['mute'])
        self.scene.update()
    def music_controls(self,v):
        media=self.values.get('media') or {}
        if not media.get('title'):
            return media.get('status')!='Window'
        return bool(self.music_panel and self.music_panel[0]==v['id'] and self.music_panel[1]>time.monotonic())

    def execute_widget(self,v,x,y,mute=False):
        kind=v['type']
        if kind=='volume' and mute:
            if self.bridge:self.bridge.post('volume.muteToggle')
        elif kind=='music':
            music=self.values.get('media') or {}
            if x>=.78 and y<=.34 and music.get('title'):
                self.music_panel=None if self.music_controls(v) else (v['id'],time.monotonic()+6)
            elif .62<y<.95 and self.music_controls(v):
                payload={'player':self.player_choice.currentData()}
                if music.get('status')=='Window':
                    if music.get('source') not in ('cloudmusic','QQMusic'):return
                    payload['window']=music['source']
                index=min(2,max(0,int(x*3)))
                if self.bridge:
                    self.bridge.post(['media.previous','media.toggle','media.next'][index],payload)
                self.music_panel=(v['id'],time.monotonic()+6)
            else:
                self.music_panel=None
            self.scene.update()
        elif kind=='drawer':
            self.collapsed=not self.collapsed
            self.scene.update()
        elif kind=='shortcut':
            if v.get('target_locked'):
                self.message('请先在编辑器确认导入的快捷目标。')
                return
            from urllib.parse import urlsplit
            target=v['target']
            try:
                if target.startswith(('https://','http://')):
                    url=urlsplit(target)
                    if not url.hostname or url.username or url.password:raise ValueError('网址不正确')
                elif not Path(target).is_absolute() or not Path(target).exists():raise ValueError('快捷目标不存在')
                os.startfile(target)
            except Exception as e:self.message(str(e))
        elif kind in ('shutdown','restart'):
            now=time.monotonic()
            if not self.power_armed or self.power_armed[0]!=v['id'] or now-self.power_armed[1]>2.5:
                self.power_armed=(v['id'],now);self.message('请在2.5秒内再次点按小屏同一按钮确认'+v['name']);self.screen_message=('再次点按确认'+v['name'],now+2.5);return
            self.power_armed=None;self.screen_message=None
            if self.bridge:self.bridge.post('system.'+kind,{'confirmed':True})
    def closeEvent(self,event):
        if not self.quitting and QSystemTrayIcon.isSystemTrayAvailable():event.ignore();self.hide();self.tray.showMessage('VK03 Studio','已在托盘后台运行，右键图标可退出。');return
        if self.device:
            event.ignore()
            self.quit_app()
            return
        self.scene.blockSignals(True);event.accept()
    def quit_app(self):
        self.quitting=True
        if not self.load_error:self.save_doc()
        self.frame_timer.stop();self.poll.stop();self.crop_save.stop();self.disconnect_device();self.player.stop()
        if self.device:return
        self.board.stop()
        self.sensor_reader.close()
        if self.bridge:self.bridge.close()
        self.tray.hide();QApplication.instance().quit()

def main():
    app=QApplication(sys.argv);app.setOrganizationName('VK03Community');app.setApplicationName('VK03Studio');app.setStyle('Fusion');app.setStyleSheet(STYLE)
    data=None
    if '--data-dir' in sys.argv:data=sys.argv[sys.argv.index('--data-dir')+1]
    folder=Path(data or QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation));folder.mkdir(parents=True,exist_ok=True)
    lock=QLockFile(str(folder/'studio.lock'))
    from_login='--login' in sys.argv and '--smoke-test' not in sys.argv and data is None
    if not lock.tryLock(100):
        if lock.error()==QLockFile.LockFailedError:
            if not from_login:
                QMessageBox.information(None,'VK03 Studio','Studio 已在运行，请从系统托盘打开。若要切换版本，请先从托盘退出旧版，再打开新版。')
        else:
            QMessageBox.warning(None,'VK03 Studio','无法锁定用户配置目录，请检查目录的读写权限。')
        return
    logging.basicConfig(filename=str(folder/'studio.log'),level=logging.INFO,encoding='utf8',format='%(asctime)s %(message)s')
    last_report=[None,0.]
    def failure(kind,value,tb):
        import traceback
        now=time.monotonic()
        signature=(kind,str(value)[:120])
        if signature==last_report[0] and now-last_report[1]<10:
            return
        last_report[:]=[signature,now]
        logging.error(''.join(traceback.format_exception(kind,value,tb)))
        # A modal dialog inside QGraphicsItem.paint triggers another paint.
        window=app.activeWindow()
        if isinstance(window,Studio):
            window.message('界面异常，详情已写入 studio.log。')
        elif not app.topLevelWidgets():
            QMessageBox.critical(None,'VK03 Studio','启动失败，详情已写入 studio.log。')
    sys.excepthook=failure
    smoke='--smoke-test' in sys.argv
    login = Login() if getattr(sys, 'frozen', False) and not smoke and data is None else None
    window = Studio(folder, start_bridge=not smoke, login=login, from_login=from_login)
    app.aboutToQuit.connect(window.board.stop)
    app.aboutToQuit.connect(window.sensor_reader.close)
    window.present_at_start()
    if not smoke and data is None:
        logging.info('Studio %s opened: login=%s auto_connect=%s', STUDIO_VERSION, '--login' in sys.argv, window.auto_connect.isChecked())
        window.schedule_startup()
    if smoke:
        def smoke_finish():
            import json
            from device import encode_frame
            try:
                preview=window.render_frame()
                preview.save(str(folder/'smoke-panel.png'))
                window.grab().save(str(folder/'smoke-window.png'))
                sizes=[len(encode_frame(preview,port=p)) for p in (5,6)]
                result=dict(ok=sizes==[691216,1036816],pages=window.pages.count(),
                            widgets=len(window.doc['widgets']),hardwareOpened=window.device is not None,
                            frameBytes=sizes,version=STUDIO_VERSION)
                (folder/'smoke.json').write_text(json.dumps(result),encoding='utf8')
            finally:
                window.quit_app()
        QTimer.singleShot(600,smoke_finish)
    result=app.exec();lock.unlock();sys.exit(result)
if __name__=='__main__':main()
