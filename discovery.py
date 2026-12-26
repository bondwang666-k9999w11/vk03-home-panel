"""Strict single-screen selection. Enumeration never configures or resets a device."""
import ctypes
from contextlib import ExitStack
from dataclasses import dataclass
from panel_match import Ambiguous, paired_devices

DISPLAY = (0x345F, 0x9132)
TOUCH = (0x374A, 0xA401)
CHIP = (0xB7, 0x16, 0x0A)
PORT = 6
# MS912C video outputs use different screen-enable bits and opposite polarity.
# Tuple: register, mask, active high. A known port alone never authorizes a write.
OUTPUTS = {6:(0xF005,0x10,True), 5:(0xF507,0x02,False)}


class ConnectionIssue(RuntimeError):
    def __init__(self, code, message, retry=False):
        super().__init__(f'[{code}] {message}')
        self.retry = retry
        self.code = code


def present_usb():
    """Only count present USB nodes. Do not persist device instance IDs."""
    cm = ctypes.WinDLL('cfgmgr32.dll')
    size = ctypes.c_ulong()
    present = 0x100  # CM_GETIDLIST_FILTER_PRESENT
    for _ in range(3):
        rc = cm.CM_Get_Device_ID_List_SizeW(ctypes.byref(size), None, present)
        if rc:
            break
        buf = ctypes.create_unicode_buffer(size.value)
        rc = cm.CM_Get_Device_ID_ListW(None, buf, size.value, present)
        if rc == 0:
            return frozenset(x.upper() for x in buf[:].split('\0')
                             if x.upper().startswith(('USB\\VID_345F&PID_9132\\',
                                                      'USB\\VID_374A&PID_A401\\')))
        if rc != 0x1A:  # CR_BUFFER_SMALL, e.g. a device arrived
            break
    raise ConnectionIssue('PNP', f'Windows 设备列表暂不可用（{rc}），请稍后重试。', True)


def counts(nodes):
    return tuple(sum(node.startswith(f'USB\\VID_{vid:04X}&PID_{pid:04X}\\') for node in nodes)
                 for vid,pid in (DISPLAY,TOUCH))


def node_summary(nodes,phase='PnP'):
    displays,touches=counts(nodes)
    return f'{phase} display={displays} touch={touches}'


def check_nodes(nodes,log=None):
    displays,touches=counts(nodes)
    if displays and touches:
        return
    if log:
        log(node_summary(nodes))
    if max(displays,touches)>1:
        raise ConnectionIssue('MULTIPLE','检测到多个同型号显示或触摸设备，无法唯一配对。请只接一块 VK03。')
    missing=('显示和触摸设备均未出现' if not displays and not touches else
             '仅发现触摸设备，缺少显示设备 345F:9132' if not displays else
             '仅发现显示设备，缺少触摸设备 374A:A401')
    raise ConnectionIssue('PNP-MISSING',f'Windows 枚举不完整，{missing}。请检查设备管理器。主板 9 针接线请关机断电后核对。', True)


def hid_candidates(rows, control, log):
    # hidapi can expose several collections for a single physical device.
    name = '控制' if control else '触摸'
    expected = (0xFF00, 1) if control else (0x0D, 4)
    vid,pid=DISPLAY if control else TOUCH
    matches = {}
    for row in rows:
        mi = row.get('interface_number', -1)
        usage = row.get('usage_page'), row.get('usage')
        log(f'{name} HID: interface={mi} usage={usage}')
        if row.get('vendor_id',vid)!=vid or row.get('product_id',pid)!=pid:
            continue
        if row.get('path') and usage == expected and (not control or mi in (0, -1)):
            matches[row['path']] = row
    if len(matches) != 1:
        code = 'CONTROL' if control else 'TOUCH'
        if not rows:
            raise ConnectionIssue(code, f'未发现{name} HID 接口。请检查设备状态并退出其他控制软件。', True)
        raise ConnectionIssue(code, f'{name} HID 共 {len(rows)} 个，符合已验证特征的有 {len(matches)} 个，无法唯一匹配。')
    return next(iter(matches))


def check_signature(read, log):
    signatures = []
    for _ in range(2):
        chip = tuple(read(0xF000 + i) for i in range(3))
        port = read(0x31)
        signatures.append((chip, port))
        log(f'MS912C chip={bytes(chip).hex(" ").upper()} port={port}')
    if signatures[0] != signatures[1]:
        raise ConnectionIssue('UNSTABLE', '两次读取的芯片或端口不一致。请退出其他控制软件，检查 USB 连接后重试。')
    if chip != CHIP:
        raise ConnectionIssue('CHIP', f'芯片标识 {bytes(chip).hex(" ").upper()} 不在已验证范围，已停止连接。请反馈诊断结果。')
    if port not in OUTPUTS:
        raise ConnectionIssue('PORT', f'芯片匹配，但屏幕端口标识为 {port}，没有匹配的输出配置。未初始化，请反馈诊断结果。')
    return port


@dataclass
class Match:
    usb: object
    interface: int
    control: bytes
    touch: bytes
    nodes: frozenset
    multiple: bool = False
    exact_endpoint: bool = False


def enumerate_match(stack: ExitStack, hid, usb, backend, log,wait=None,diagnostic=False):
    nodes = present_usb()
    # On startup Windows may publish the display and digitizer at different times.
    # Only wait for the missing half. Never select between duplicate or replaced nodes.
    if wait and counts(nodes) in ((1,0),(0,1)):
        log(node_summary(nodes,'Initial'))
        for delay in (.35,.65):
            if wait(delay):
                raise ConnectionIssue('CANCEL','连接已取消。')
            fresh=present_usb()
            if not nodes.issubset(fresh):
                raise ConnectionIssue('CHANGED','等待接口期间设备发生变化，请重新连接。',True)
            nodes=fresh
            if counts(nodes) not in ((1,0),(0,1)):
                break
    # Explicit diagnosis can compare Windows with driver counts even if Windows
    # lacks a node. Selection and all interface access still require a unique pair.
    if not diagnostic:
        check_nodes(nodes,log)
    displays=[]
    try:
        for dev in usb.core.find(find_all=True, idVendor=DISPLAY[0], idProduct=DISPLAY[1], backend=backend):
            stack.callback(usb.util.dispose_resources, dev)
            displays.append(dev)
    except OSError as exc:
        log(node_summary(nodes))
        raise ConnectionIssue('USB-ENUM','Windows 已找到设备，USB 驱动枚举失败。请检查兼容驱动。',True) from exc
    try:
        controls, touches = hid.enumerate(*DISPLAY), hid.enumerate(*TOUCH)
    except OSError as exc:
        log(node_summary(nodes))
        raise ConnectionIssue('HID-ENUM','无法枚举 HID 接口，请检查设备状态和软件占用。',True) from exc
    log(f'{node_summary(nodes)}; libusb={len(displays)} HID control={len(controls)} touch={len(touches)}')
    check_nodes(nodes)
    if not displays:
        raise ConnectionIssue('USB-DRIVER', 'Windows 已发现屏幕，但 libusb0 看不到 345F:9132。请核对显示接口的兼容驱动。', True)
    multiple=max(counts(nodes))>1
    if multiple:
        reason='count-mismatch'
        try:
            if len(displays)!=counts(nodes)[0]:
                raise Ambiguous
            reason='unresolved'
            selected,controls,touches=paired_devices(nodes, displays, controls, touches)
            if not controls or not touches:
                reason='hid-mismatch'
                raise Ambiguous
        except (OSError,AttributeError,ValueError,TypeError,NotImplementedError) as exc:
            log('USB topology='+reason)
            raise ConnectionIssue('MULTIPLE','多屏连接无法唯一对应同一 USB 集线器上的显示和触摸接口。未选择设备，请导出诊断报告。') from exc
        log('USB topology=unique-siblings')
        displays=[selected]
    if len(displays) != 1:
        raise ConnectionIssue('USB-AMBIGUOUS', '存在多个 USB 显示候选，无法安全配对，已停止。')
    dev = displays[0]
    interfaces = []
    exact=False
    try:
        config=dev.get_active_configuration()
    except OSError as exc:
        raise ConnectionIssue('USB-CONFIG','无法读取显示接口配置，请检查驱动和软件占用。',True) from exc
    for interface in config:
        endpoints = [(e.bEndpointAddress, e.bmAttributes & 3) for e in interface]
        log(f'USB interface={interface.bInterfaceNumber} alt={interface.bAlternateSetting} endpoints={endpoints}')
        if interface.bAlternateSetting == 0 and (4, 2) in endpoints:
            interfaces.append(interface.bInterfaceNumber)
            exact=interface.bInterfaceNumber==3 and endpoints==[(4,2)]
    if len(interfaces) != 1:
        raise ConnectionIssue('ENDPOINT', f'USB 显示接口匹配数 {len(interfaces)}（需要唯一 Bulk OUT 04），已停止。')
    return Match(dev, interfaces[0], hid_candidates(controls, True, log),
                 hid_candidates(touches, False, log), nodes, multiple, exact)
