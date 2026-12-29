"""Optional user-approved board sampling. Studio stays at its current integrity level."""
import ctypes as ct
from ctypes import wintypes as wt
import hashlib
import logging
import os
from pathlib import Path
import threading
import uuid
import winreg
import psutil
from PySide6.QtCore import QObject,QTimer,Signal,Qt
from PySide6.QtNetwork import QLocalServer
from hardware import parse_line

BOARD_FIELDS={'cpu_temp','cpu_power','cpu_fan','ram_temp'}


def driver_state():
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,r'SYSTEM\CurrentControlSet\Services\PawnIO'):
            pass
    except FileNotFoundError:
        return 'missing'
    except OSError:
        return 'unknown'
    try:
        state=psutil.win_service_get('PawnIO').status()
        if state in ('running','stopped'):
            return state
    except (psutil.Error,OSError):
        pass
    return 'installed'


def is_admin():
    return bool(ct.windll.shell32.IsUserAnAdmin())


def checked_executable(root):
    from _sensor_pins import PINS
    directory=Path(root).absolute()/'sensors'
    if directory.is_symlink() or directory.is_junction():
        raise ValueError('Unexpected sensor directory')
    if not {'StudioSensors.exe','StudioSensors.exe.config','LibreHardwareMonitorLib.dll'}<=PINS.keys():
        raise ValueError('Incomplete sensor manifest')
    for name,expected in PINS.items():
        path=directory/name
        if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest()!=expected:
            raise ValueError('Unexpected helper file: '+name)
    return directory/'StudioSensors.exe'


class ShellInfo(ct.Structure):
    _fields_=[('cbSize',wt.DWORD),('fMask',wt.ULONG),('hwnd',wt.HWND),
              ('lpVerb',wt.LPCWSTR),('lpFile',wt.LPCWSTR),('lpParameters',wt.LPCWSTR),
              ('lpDirectory',wt.LPCWSTR),('nShow',ct.c_int),('hInstApp',wt.HINSTANCE),
              ('lpIDList',wt.LPVOID),('lpClass',wt.LPCWSTR),('hkeyClass',wt.HKEY),
              ('dwHotKey',wt.DWORD),('hIcon',wt.HANDLE),('hProcess',wt.HANDLE)]


def request_uac(root,token,window):
    # Only the fixed first-party helper is launched, never a path from a layout.
    return _run_elevated(checked_executable(root),'--board '+uuid.UUID(hex=token).hex,window)


def _run_elevated(exe,parameters,window,*,wait=False):
    """Only called for a checked helper after an explicit user action, off the UI thread."""
    shell=ct.WinDLL('shell32',use_last_error=True)
    kernel=ct.WinDLL('kernel32',use_last_error=True)
    ole=ct.WinDLL('ole32')
    initialized=ole.CoInitializeEx(None,6)>=0
    shell.ShellExecuteExW.argtypes=[ct.POINTER(ShellInfo)]
    shell.ShellExecuteExW.restype=wt.BOOL
    kernel.GetProcessId.argtypes=[wt.HANDLE]
    kernel.GetProcessId.restype=wt.DWORD
    kernel.CloseHandle.argtypes=[wt.HANDLE]
    info=ShellInfo()
    info.cbSize=ct.sizeof(info)
    info.fMask=0x40|0x100|0x400 # NOCLOSEPROCESS | NOASYNC | FLAG_NO_UI
    info.hwnd=window
    info.lpVerb='runas'
    info.lpFile=str(exe)
    info.lpDirectory=str(exe.parent)
    info.lpParameters=parameters
    info.nShow=1
    try:
        if not shell.ShellExecuteExW(ct.byref(info)):
            raise ct.WinError(ct.get_last_error())
        if wait:
            kernel.WaitForSingleObject.argtypes=[wt.HANDLE,wt.DWORD]
            kernel.WaitForSingleObject.restype=wt.DWORD
            kernel.GetExitCodeProcess.argtypes=[wt.HANDLE,ct.POINTER(wt.DWORD)]
            result=kernel.WaitForSingleObject(info.hProcess,120000)
            if result==258:
                raise TimeoutError('Service setup timeout')
            code=wt.DWORD()
            if result!=0 or not kernel.GetExitCodeProcess(info.hProcess,ct.byref(code)):
                raise ct.WinError(ct.get_last_error())
            return code.value
        pid=kernel.GetProcessId(info.hProcess)
        if not pid:
            raise ct.WinError(ct.get_last_error())
        return pid
    finally:
        if info.hProcess:
            kernel.CloseHandle(info.hProcess)
        if initialized:
            ole.CoUninitialize()


def pipe_client(socket):
    kernel=ct.WinDLL('kernel32',use_last_error=True)
    kernel.GetNamedPipeClientProcessId.argtypes=[wt.HANDLE,ct.POINTER(wt.ULONG)]
    kernel.GetNamedPipeClientProcessId.restype=wt.BOOL
    pid=wt.ULONG()
    if kernel.GetNamedPipeClientProcessId(int(socket.socketDescriptor()),ct.byref(pid)):
        return pid.value
    return 0


def board_data(raw):
    state,admin,pawn,sample=parse_line(raw)
    if not admin or not pawn:
        raise ValueError('Missing board access')
    data={k:sample[k] for k in BOARD_FIELDS if k in sample}
    data['sources']={k:sample['sources'][k] for k in data}
    return state,data


class BoardSession(QObject):
    samples=Signal(dict)
    changed=Signal()
    launched=Signal(str,object,str)

    def __init__(self,root,parent):
        super().__init__(parent)
        self.root=root
        self.token=''
        self.pid=None
        self.socket=None
        self.message=''
        self.listener=QLocalServer(self)
        self.listener.setSocketOptions(QLocalServer.UserAccessOption)
        self.listener.newConnection.connect(self.accept)
        self.launched.connect(self.on_launch,Qt.QueuedConnection)
        self.watch=QTimer(self)
        self.watch.setSingleShot(True)
        self.watch.timeout.connect(self.expired)

    def start(self,window):
        if self.token:
            return
        token=uuid.uuid4().hex
        if not self.listener.listen('VK03Studio-'+token):
            self.stop('无法建立本地采集通道，基础监控仍可用。')
            return
        self.token=token
        self.message='请在 Windows 授权窗口核对 StudioSensors.exe。'
        self.watch.start(90000)
        self.changed.emit()
        def launch():
            pid=0
            result=''
            try:
                pid=request_uac(self.root,token,window)
            except (ImportError,ValueError,FileNotFoundError):
                result='采集器文件缺失或校验失败，请使用完整的同版本文件。'
            except OSError as e:
                result='已取消授权，基础监控仍可用。' if getattr(e,"winerror",None)==1223 else 'Windows 未能启动采集器，请检查安全记录。'
            except Exception:
                logging.exception('Board access request failed')
                result='授权未完成，基础监控仍可用。'
            try:
                self.launched.emit(token,pid,result)
            except RuntimeError:
                pass  # The user closed the application during consent.
        threading.Thread(target=launch,daemon=True).start()

    def on_launch(self,token,pid,error):
        if not self.token or token!=self.token:
            return
        if not pid:
            self.stop(error)
            return
        self.pid=pid
        self.watch.start(12000)
        self.message='等待采集器连接…'
        self.changed.emit()
        self.accept()

    def accept(self):
        if not self.pid or not self.token:
            return
        while self.listener.hasPendingConnections():
            sock=self.listener.nextPendingConnection()
            if pipe_client(sock)!=self.pid:
                sock.abort()
                sock.deleteLater()
                continue
            self.socket=sock
            self.listener.close()
            sock.setReadBufferSize(16384)
            sock.readyRead.connect(self.read)
            sock.disconnected.connect(self.lost)
            self.watch.start(35000)
            self.read()
            return

    def read(self):
        sock=self.socket
        while sock is not None and sock==self.socket and sock.canReadLine():
            try:
                state,data=board_data(bytes(sock.readLine(8193)))
            except (ValueError,TypeError,OverflowError):
                self.stop('采集数据异常，已结束本次授权。')
                return
            if state=='starting':
                self.message='已授权，正在检测 CPU、主板和内存…'
                self.watch.start(35000)
            else:
                self.watch.start(15000)
                self.samples.emit(data)
                if 'cpu_temp' in data:
                    self.message='本次已授权 · CPU 温度已接入。退出 Studio 后授权结束。'
                else:
                    self.message='已授权，暂未读到 CPU 温度，请核对驱动和硬件支持。'
            self.changed.emit()

    def lost(self):
        if self.sender()==self.socket:
            self.stop('采集器已断开，基础监控仍可用。')

    def expired(self):
        if self.pid and not self.socket:
            self.stop('采集器未连接，请检查驱动和授权账户。基础监控仍可用。')
        else:
            self.stop('等待授权或采集超时，已恢复基础监控。')

    def stop(self,message=''):
        self.watch.stop()
        self.token=''
        self.pid=None
        self.message=message
        sock,self.socket=self.socket,None
        if sock:
            sock.abort()
            sock.deleteLater()
        while self.listener.hasPendingConnections():
            other=self.listener.nextPendingConnection()
            other.abort()
            other.deleteLater()
        self.listener.close()
        self.samples.emit({})
        self.changed.emit()
