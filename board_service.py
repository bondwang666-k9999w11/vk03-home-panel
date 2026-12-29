"""Opt-in, machine-wide board sampler. Only explicit UI clicks may request elevation."""
import ctypes
from dataclasses import dataclass
import hashlib
import json
import logging
from pathlib import Path
import threading
import time
import winreg

import psutil
from PySide6.QtCore import QObject, Qt, Signal

from sensor_access import _run_elevated, board_data


NAME='VK03StudioBoard'
KEY=rf'SYSTEM\CurrentControlSet\Services\{NAME}'
OWNER='VK03StudioBoard-v1'
MAX_AGE=6
LABELS={
    'checking':'正在检查服务',
    'off':'未安装',
    'unknown':'无法查询服务状态',
    'foreign':'同名服务或路径不匹配',
    'stopped':'服务已停止',
    'starting':'服务正在启动',
    'waiting':'等待驱动或采集器就绪',
    'stale':'读数已过期',
    'invalid':'读数校验失败',
    'empty':'服务运行中，暂未读到受支持的传感器',
    'ready':'服务采集中',
    'paused':'服务运行中，此 Studio 未接收读数',
}

ERRORS={
    2:'参数无效，请使用同一版本的 Studio。',
    5:'未获得管理员权限。',
    10:'缺少 PawnIO，请先查看驱动指引。',
    11:'已有同名服务、安装目录或权限异常。请在 Windows 已安装的应用中核对高级硬件监控。',
    12:'高级监控安装文件不完整。',
    13:'服务未能正常启动。请检查 Windows 服务和系统事件日志。',
    14:'服务未完全移除。请在 Windows 已安装的应用中检查「VK03 Studio 高级硬件监控」。',
    15:'无法写入受保护的安装位置，请检查磁盘空间和系统策略。',
}


@dataclass(frozen=True)
class Snapshot:
    state: str
    automatic: bool=False
    pid: int=0
    seq: int=0
    stamp: float=0
    data: dict|None=None

    @property
    def installed(self):
        return self.state not in ('checking','off','unknown','foreign')

    @property
    def summary(self):
        if not self.installed:
            return LABELS[self.state]
        return ('自动启动' if self.automatic else '系统已关闭自动启动')+' · '+LABELS[self.state]


def decode_sample(raw,pid,automatic,now_ms,now):
    """Bind each frame to the live SCM process. Never renew a stale sample on a redraw."""
    if not isinstance(raw,str) or len(raw)>8192:
        raise ValueError('Invalid service value')
    obj=json.loads(raw)
    if not isinstance(obj,dict) or any(type(obj.get(k)) is not int for k in ('pid','utc_ms','seq')):
        raise ValueError('Invalid service envelope')
    if pid<=0 or obj['pid']!=pid or obj['seq']<=0:
        raise ValueError('Unexpected process or sequence')
    age=(now_ms-obj['utc_ms'])/1000
    if not -1<=age<MAX_AGE:
        return Snapshot('stale',automatic,pid)
    state,data=board_data(json.dumps(obj.get('sample')))
    if state=='starting':
        return Snapshot('starting',automatic,pid)
    if not data['sources']:
        return Snapshot('empty',automatic,pid)
    data['sources']={k:'服务 · '+v.removeprefix('内置 · ') for k,v in data['sources'].items()}
    return Snapshot('ready',automatic,pid,obj['seq'],now-max(0,age),data)


def _value(key,name):
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,key,0,winreg.KEY_READ|winreg.KEY_WOW64_64KEY) as handle:
        return winreg.QueryValueEx(handle,name)[0]


def inspect_service(receive=True):
    try:
        try:
            marker=_value(KEY,'VK03StudioOwner')
        except FileNotFoundError:
            # Distinguish an absent key from a foreign service without our marker.
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,KEY):
                    return Snapshot('foreign')
            except FileNotFoundError:
                return Snapshot('off')
        parent=_value(r'SOFTWARE\Microsoft\Windows\CurrentVersion','ProgramFilesDir')
        expected=Path(parent)/'VK03 Studio Sensors'/'StudioBoardService.exe'
        config=psutil.win_service_get(NAME).as_dict()
        if (marker!=OWNER or config['binpath'].casefold()!=f'"{expected}"'.casefold()
                or config['username'].casefold()!='localsystem'):
            return Snapshot('foreign')
        automatic=config['start_type']=='automatic'
        pid=config['pid']
        if config['status']!='running' or not pid:
            return Snapshot('starting' if config['status']=='start_pending' else 'stopped',automatic)
        if not receive:
            return Snapshot('paused',automatic,pid)
        try:
            raw=_value(KEY+r'\Readings','Sample')
        except FileNotFoundError:
            return Snapshot('waiting',automatic,pid)
        try:
            return decode_sample(raw,pid,automatic,time.time_ns()//1_000_000,time.monotonic())
        except (TypeError,ValueError,OverflowError,RecursionError):
            return Snapshot('invalid',automatic,pid)
    except (OSError,psutil.Error,TypeError,ValueError,AttributeError,KeyError):
        return Snapshot('unknown')


def manage(root,enable,window):
    """Verify and hold the exact helper open without write/delete sharing through consent."""
    from _sensor_pins import SETUP_SHA256
    import msvcrt, os
    from ctypes import wintypes as wt
    path=Path(root).absolute()/'sensors'/'StudioBoardSetup.exe'
    if (path.parent.is_symlink() or path.parent.is_junction() or path.is_symlink()
            or any(Path(str(path)+suffix).exists() for suffix in ('.config','.local','.manifest'))):
        raise ValueError('Unexpected setup path')
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.CreateFileW.argtypes=[wt.LPCWSTR,wt.DWORD,wt.DWORD,wt.LPVOID,wt.DWORD,wt.DWORD,wt.HANDLE]
    kernel.CreateFileW.restype=wt.HANDLE
    handle=kernel.CreateFileW(str(path),0x80000000,1,None,3,0,None)  # read, share read, open existing
    if handle==wt.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        fd=msvcrt.open_osfhandle(handle,os.O_BINARY)
    except Exception:
        kernel.CloseHandle(wt.HANDLE(handle))
        raise
    with open(fd,'rb') as source:
        if hashlib.file_digest(source,'sha256').hexdigest()!=SETUP_SHA256:
            raise ValueError('Unexpected service helper')
        return _run_elevated(path,'--install' if enable else '--remove',window,wait=True)


def request_change(root,enable,window):
    try:
        code=manage(root,enable,window)
        return '' if code==0 else ERRORS.get(code,f'操作未完成，安装助手返回 {code}。')
    except (ImportError,FileNotFoundError,ValueError):
        return '安装助手缺失或校验失败，请使用完整的同版本程序。'
    except TimeoutError:
        return '等待操作超时，请稍后重新检测服务状态。'
    except OSError as exc:
        if getattr(exc,'winerror',None)==1223:
            return '已取消管理员授权。'
        return 'Windows 无法启动安装助手，请检查程序权限与安全记录。'
    except Exception:
        logging.exception('Service setup failed')
        return '高级监控操作未完成。'


class BoardService(QObject):
    """One outstanding SCM request. No startup, timer or profile can install the service."""
    changed=Signal()
    samples=Signal(dict,float)
    finished=Signal(int,object,str)

    def __init__(self,root,parent,live):
        super().__init__(parent)
        self.root=root
        self.info=Snapshot('checking' if live else 'off')
        self.error=''
        self.pending=None
        self.reading=False
        self.serial=0
        self.next_read=0
        self.last=None
        self.finished.connect(self._finish,Qt.QueuedConnection)

    def poll(self,receive,force=False):
        if self.pending is not None or self.reading or (not force and time.monotonic()<self.next_read):
            return
        self._submit(receive,None,None)

    def change(self,enable,window,receive):
        if self.pending is not None or (enable and self.info.state!='off') or (not enable and not self.info.installed):
            return
        self.pending=enable
        self.error=''
        self.changed.emit()
        self._submit(receive,enable,window)

    def _submit(self,receive,enable,window):
        self.serial+=1
        serial=self.serial
        self.reading=True
        def work():
            error='' if enable is None else request_change(self.root,enable,window)
            try:
                snapshot=inspect_service(receive)
            except Exception:
                logging.exception('Service query failed')
                snapshot=Snapshot('unknown')
            try:
                self.finished.emit(serial,snapshot,error)
            except RuntimeError:
                pass  # Studio exited. Windows owns the service independently.
        threading.Thread(target=work,name='StudioBoardStatus',daemon=True).start()

    def _finish(self,serial,info,error):
        if serial!=self.serial:
            return
        self.reading=False
        was_pending=self.pending is not None
        if was_pending:
            if not error and (self.pending and not (info.installed and info.automatic)
                              or not self.pending and info.state!='off'):
                error='操作已结束，未能确认服务状态，请重新检测。'
            self.error=error
            self.pending=None
        self.next_read=time.monotonic()+(8 if info.state=='off' else 0)
        self.accept(info,force=was_pending)

    def accept(self,info,force=False):
        if info.state=='ready' and time.monotonic()-info.stamp>=MAX_AGE:
            info=Snapshot('stale',info.automatic,info.pid)
        if self.last and (info.state!='ready' or info.pid!=self.last[0]):
            self.last=None
            self.samples.emit({},0)
        if info.state=='ready' and (not self.last or info.seq>self.last[1]):
            self.last=(info.pid,info.seq)
            self.samples.emit(info.data,info.stamp)
        changed=force or (self.info.state,self.info.automatic)!=(info.state,info.automatic)
        self.info=info
        if changed:
            self.changed.emit()
