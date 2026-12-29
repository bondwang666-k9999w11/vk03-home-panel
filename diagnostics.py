"""Local support snapshots. Only explicitly typed/allowlisted fields leave the app."""
import copy
from dataclasses import dataclass
from datetime import datetime
import math
import re
import sys
import time

from sleep_cycle import POWER_NOTES
from preferences import login_info
from sensor_access import BOARD_FIELDS, checked_executable, driver_state

# Never include arbitrary exception messages, HID paths, or the contents of studio.log.
STAGES = {
    '加载驱动','枚举 USB 和 HID','打开控制 HID','读取芯片和端口','打开触摸 HID',
    '申请显示接口','准备首帧','初始化屏幕','发送首帧','开启画面','持续传输','睡眠熄屏'
}
ISSUES = {
    'PNP':'Windows 设备列表暂不可用。',
    'PNP-MISSING':'显示或触摸设备缺失，请检查设备管理器和 USB 接线。',
    'MULTIPLE':'发现多块同型号设备，无法唯一配对。',
    'LIBUSB':'无法加载 64 位 libusb0.dll，请核对兼容驱动。',
    'USB-DRIVER':'Windows 已发现屏幕，libusb0 未枚举到显示设备。',
    'USB-AMBIGUOUS':'USB 显示候选不唯一。',
    'ENDPOINT':'未找到唯一的 Bulk OUT 04 显示接口。',
    'CONTROL':'无法唯一匹配控制 HID。',
    'TOUCH':'无法唯一匹配触摸 HID。',
    'UNSTABLE':'两轮芯片或端口读数不一致。',
    'CHIP':'芯片标识不在已验证范围。',
    'PORT':'端口标识不在已验证范围。',
    'MODEL':'未能核对 VK03 360×960 型号，未初始化。',
    'CHANGED':'校验期间 USB 设备发生变化。',
    'FRAME':'首帧准备失败，未初始化屏幕。',
    'USB-ENUM':'Windows 已发现设备，USB 驱动枚举失败。',
    'HID-ENUM':'无法枚举 HID 接口。',
    'USB-CONFIG':'无法读取显示接口配置。',
    'CONTROL-OPEN':'无法打开控制 HID，请检查占用情况。',
    'TOUCH-OPEN':'无法打开触摸 HID，请检查占用情况。',
    'HID-READ':'未能完整读取芯片和端口，未初始化屏幕。',
    'CLAIM':'申请显示接口失败，未初始化屏幕。',
    'EARLY-LOSS':'开启画面后未能持续传输，已停止自动重试。请检查设备管理器。',
    'STREAM':'画面传输中断。',
    'SLEEP-TIMEOUT':'熄屏请求已过期，已取消后续指令。',
    'SLEEP-USB':'睡眠期间 USB 通信中断，无法确认熄屏状态。',
    'PROCESS':'无法检查程序占用，操作已暂停。',
    'DISPLAY':'屏幕初始化或首帧失败。若黑屏且原厂软件也无法识别，请停止重试，检查设备管理器。',
    'TOUCH-LOST':'触摸连接中断。',
    'CONFLICT':'检测到原厂程序，已暂停访问设备。',
    'FAILED':'该阶段遇到异常，已省略原始错误文本。',
}
USB_FIELDS = tuple(re.compile(expr,re.ASCII) for expr in (
    r'(?:PnP|After|Initial) display=\d{1,4} touch=\d{1,4}',
    r'After PnP unavailable',
    r'Video profile=(?:UYVY/22/691216|BGR888/11/1036816)',
    r'USB topology=(?:unique-siblings|count-mismatch|unresolved|hid-mismatch)',
    r'Panel model=(?:unverified|VK03-360x960)',
    r'PnP display=\d{1,4} touch=\d{1,4}; libusb=\d{1,4} HID control=\d{1,4} touch=\d{1,4}',
    r'USB interface=\d{1,3} alt=\d{1,3} endpoints=\[(?:\(\d{1,3}, [0-3]\)(?:, \(\d{1,3}, [0-3]\))*)?\]',
    r'(?:控制|触摸) HID: interface=-?\d{1,3} usage=\((?:\d{1,5}|None), (?:\d{1,5}|None)\)',
    r'MS912C chip=[A-F0-9]{2} [A-F0-9]{2} [A-F0-9]{2} port=\d{1,3}',
))


def safe_usb(lines):
    return tuple(line for line in lines if isinstance(line,str) and len(line)<=400
                 and any(expr.fullmatch(line) for expr in USB_FIELDS))[:64]


def issue_code(text):
    if not text:
        return ''
    if text.startswith('触摸连接中断'):
        return 'TOUCH-LOST'
    if text.startswith('检测到原厂软件已运行'):
        return 'CONFLICT'
    code=text.partition(']')[0].removeprefix('[')
    return code if code in ISSUES else 'FAILED'


def stamp():
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def number(value, maximum=1000000):
    return type(value) in (int,float) and 0<=value<=maximum and math.isfinite(value)


@dataclass(frozen=True)
class Attempt:
    when: str
    status: str
    stage: str
    facts: tuple
    error: str
    timing: str

    @classmethod
    def capture(cls,worker,error='',*,finished=False,cancelled=False,rate=None):
        code=issue_code(error)
        if worker is None:
            return cls(stamp(),'设备访问暂停','启动检查',(),code,'')
        lines=tuple(worker.report)
        stage=worker.stage if worker.stage in STAGES else '未知阶段'
        kind='连接诊断' if worker.diagnostic else '屏幕连接'
        timing=''
        if code:
            status='失败'
        elif worker.diagnostic and '校验通过，未初始化、未发送画面。' in lines:
            status='校验通过，未初始化、未发送画面'
        elif finished:
            status=POWER_NOTES.get(worker.sleep_result,
                '已断开' if worker.count else '已取消' if cancelled else '已结束')
        else:
            status='已连接' if stage=='持续传输' else '进行中'
        if not worker.diagnostic and worker.count and number(worker.count,10**12):
            timing=f'已发送 {worker.count} 帧'
            if number(rate,1000):
                timing+=f'  ·  实测 {rate:.1f} FPS'
            if number(worker.last_send_ms) and worker.last_send_ms>0:
                timing+=f'  ·  编码与传输 {worker.last_send_ms:.1f} ms/帧'
        return cls(stamp(),kind+' / '+status,stage,safe_usb(lines),code,timing)

    def lines(self):
        result=[f'{self.when}  ·  {self.status}  ·  阶段 {self.stage}']
        if self.error:
            result.append(f'[{self.error}] {ISSUES[self.error]}')
        if self.timing:
            result.append(self.timing)
        for line in self.facts:
            if line.startswith('After '):
                line='异常后 Windows 设备计数  ·  '+line[6:]
            elif line.startswith('Initial '):
                line='首次 Windows 设备计数  ·  '+line[8:]
            result.append(line)
        return result


SENSORS = {
    'cpu_temp':('CPU 温度','°C'), 'gpu_temp':('GPU 温度','°C'),
    'cpu_power':('CPU 功耗','W'), 'gpu_power':('GPU 功耗','W'),
    'cpu_fan':('CPU 风扇','RPM'), 'gpu_fan':('GPU 风扇','RPM'),
    'ram_temp':('内存温度','°C'), 'gpu':('GPU 占用','%'),
}
DRIVER = {'missing':'未安装','unknown':'状态未知','running':'正在运行',
          'stopped':'未运行','installed':'已安装，运行状态未知'}


def source_label(tag):
    # Provider names may include arbitrary sensor aliases. Never export those aliases.
    for prefix,name in (('服务 · ','高级监控服务'),('内置 · ','内置采集'),('NVML','NVML 目标转速'),
                        ('NVIDIA','NVIDIA'),('LibreHardwareMonitor/','LibreHardwareMonitor WMI'),
                        ('OpenHardwareMonitor/','OpenHardwareMonitor WMI'),('WMI','WMI')):
        if isinstance(tag,str) and tag.startswith(prefix):
            return name
    return '备用来源'


def access_status(w):
    if not w.builtin.isChecked():
        return '内置采集已关闭'
    service=w.board_service
    if service.pending is not None:
        return '正在安装服务' if service.pending else '正在卸载服务'
    if service.info.state!='off':
        return '已连接高级监控服务' if service.info.state=='ready' else service.info.summary
    if w.app_admin:
        return '主程序已有管理员权限'
    board=w.board
    if board.token:
        if board.socket is not None:
            return '已连接独立采集器'
        return '等待采集器连接' if board.pid else '等待 Windows 授权'
    for prefix,state in (('已取消授权','已取消授权'),('已停止等待','已停止等待'),('本次授权已结束','已结束授权'),
                         ('采集器文件','文件校验失败'),('无法建立','本地通道不可用'),('Windows 未能','启动失败'),
                         ('采集器已断开','采集器已断开'),('采集器未连接','采集器连接失败'),
                         ('等待授权或采集超时','授权或采集超时'),('采集数据异常','采集数据异常')):
        if board.message.startswith(prefix):
            return state
    return '未授权'


def reader_state(w):
    if not w.builtin.isChecked():
        return '已关闭'
    note=w.hardware_note.text()
    for prefix,state in (('采集器启动失败','启动失败'),('采集器超时','采集超时'),
                         ('采集器退出','意外退出'),('正在识别','正在初始化')):
        if note.startswith(prefix):
            return state
    return '运行中' if w.sensor_reader.process is not None else '未运行'


def windows_version():
    win=sys.getwindowsversion()
    if win.product_type==1 and win.major==10:
        family='Windows 11' if win.build>=22000 else 'Windows 10'
    else:
        family='Windows'
    return f'{family}  ·  内核 {win.major}.{win.minor}  Build {win.build}'


def unavailable(key,driver,access,files_ok,reader):
    if access=='内置采集已关闭':
        return '内置采集已关闭，备用来源无数据'
    if not files_ok:
        return '请核对采集器文件'
    if key in BOARD_FIELDS:
        if driver in ('missing','stopped','unknown'):
            return 'PawnIO '+DRIVER[driver]
        if access not in ('主程序已有管理员权限','已连接独立采集器','已连接高级监控服务'):
            return access
    elif reader in ('启动失败','采集超时','意外退出','正在初始化'):
        return '基础采集器'+reader
    return '暂无有效读数，请检查初始化进度和硬件支持'


def switch(box):
    return '开' if box.isChecked() else '关'


def make_report(w,root,version):
    """Take a single immutable snapshot. No USB probe, log scraping or permission request."""
    reader=reader_state(w)
    driver=driver_state()
    access=access_status(w)
    try:
        checked_executable(root)
        files_ok=True
    except (ImportError,OSError,ValueError):
        files_ok=False
    now=time.monotonic()
    readings=copy.deepcopy(w.sensors)  # expire stale samples only in this snapshot
    fields=readings.combined(now)
    current=Attempt.capture(w.device,w.last_error,rate=w.send_rate) if w.device else w.last_attempt
    lines=[f'VK03 Studio {version}  ·  本地诊断报告  /  {stamp()}',
           f'{windows_version()}  ·  Studio {64 if sys.maxsize>2**32 else 32} 位',
           '目标设备 VK03  ·  960 × 360  ·  '+('管理员权限' if w.app_admin else '普通权限'),
           '', '【设备与连接】']
    lines.append('小屏翻转 180°  ·  '+switch(w.rotate_180))
    if w.wake_pending:
        lines.append('等待唤醒通知' if w.suspended else '等待旧连接释放')
    elif w.connect_timer.isActive():
        if w.login_deadline is not None and w.waiting_usb:
            lines.append('登录后等待 Windows 识别显示和触摸设备')
        elif w.waiting_usb:
            lines.append('正在等待 Windows 重新枚举显示和触摸设备')
        elif w.wake_retry:
            lines.append('等待唤醒后重新校验')
        elif w.reconnect_armed:
            lines.append(f'等待第 {w.retry_count} 次断线重连')
        else:
            lines.append('等待自动连接或唤醒恢复')
    elif w.recovery_paused:
        lines.append('连续重连未能稳定出图，已暂停自动重试')
    if current:
        if not w.device:
            lines.append('最近一次操作（当前未连接）')
        lines.extend(current.lines())
    else:
        lines.append('本次运行尚无连接记录。需要 USB 数据时，请先在「设备」页运行「连接诊断」。')
    if w.last_failure and w.last_failure!=current and not (w.device and current.error):
        lines+=['','【本次运行上一次失败记录】',*w.last_failure.lines()]
    if w.last_loss and w.last_loss not in (current,w.last_failure):
        lines+=['','【最近一次画面或触摸中断】',*w.last_loss.lines()]
    if w.power_history:
        lines+=['','【最近睡眠与唤醒记录】']
        lines.extend(t+'  ·  '+POWER_NOTES[code] for t,code in w.power_history
                     if code in POWER_NOTES and re.fullmatch(r'[0-9]{2}:[0-9]{2}:[0-9]{2}',t))
    lines+=['','【硬件监控】',
            f'PawnIO {DRIVER[driver]}  ·  采集器文件'+('校验通过' if files_ok else '缺失或校验失败'),
            f'基础采集器 {reader}  ·  高级采集 {access}',
            '开机高级监控  ·  '+w.board_service.info.summary]
    for key,name in (('cpu','CPU 占用'),('memory','内存占用')):
        value=w.values.get(key)
        if number(value,100):
            lines.append(f'{name}    {value:.0f} %  ·  Windows')
    for key,(name,unit) in SENSORS.items():
        value=fields.get(key)
        tag=readings.sources.get(key)
        if value is not None:
            digits=0 if unit in ('RPM','%') else 1
            desc=f'{value:.{digits}f} {unit}  ·  {source_label(tag)}'
        elif tag:
            desc='等待下一次采样确认  ·  '+source_label(tag)
        else:
            desc='—  ·  '+unavailable(key,driver,access,files_ok,reader)
        lines.append(name+'    '+desc)
    lines+=['','【启动与输出】','Windows 登录启动项  ·  '+login_info(w.login).summary(),
            '登录时进入托盘  ·  '+switch(w.login_tray),
            '本次启动  ·  '+('登录启动参数' if w.from_login else '普通启动'),
            f'自动连接 {switch(w.auto_connect)}  ·  断线重连 {switch(w.auto_reconnect)}  ·  睡眠熄屏 {switch(w.sleep_off)}']
    fps=w.doc.get('fps')
    if number(fps,240):
        lines.append(f'目标帧率 {fps} FPS')
    if w.load_error or w.options_error:
        lines.append('检测到方案或启动选项加载异常。')
    lines+=['','仅包含本次运行信息。未读取原始日志，未包含设备序列号、个人路径或媒体内容。']
    return '\n'.join(lines)
