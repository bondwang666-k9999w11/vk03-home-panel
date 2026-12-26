"""Per-user preferences. Never load startup settings from shared layouts."""
import json
import os
import ntpath
import re
from dataclasses import dataclass, field
from pathlib import Path
import sys
import winreg

RUN_KEY = r'Software\Microsoft\Windows\CurrentVersion\Run'
VALUE = 'VK03Studio'
DEFAULTS = {'auto_connect': False, 'auto_reconnect': True, 'sleep_off': False}


APPROVED_KEY = r'Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run'
_UNSET=object()
LOGIN_LABELS={
    'unavailable':'当前运行方式不支持登记',
    'missing':'未登记',
    'current':'已登记当前版本路径',
    'moved':'已登记其他目录的 Studio',
    'foreign':'同名启动项格式不匹配，未改动',
    'error':'无法读取登录启动项',
}


@dataclass(frozen=True)
class LoginInfo:
    state: str
    approval: str = 'unknown'
    value: object = field(default=None,repr=False)

    def summary(self):
        text=LOGIN_LABELS[self.state]
        if self.state in ('current','moved'):
            if self.approval=='blocked':
                text+='，可能已被 Windows 禁用'
            elif self.approval=='unknown':
                text+='，系统启用状态未知'
        return text


def login_info(login):
    if login is None:
        return LoginInfo('unavailable')
    try:
        current=login.current()
    except OSError:
        return LoginInfo('error')
    if current is None:
        return LoginInfo('missing')
    if not isinstance(current,str):
        return LoginInfo('foreign')
    if current.lower()==login.command.lower():
        state='current'
    elif re.fullmatch(r'"[a-z]:\\(?:[^"\\:/\x00-\x1f]+\\)*VK03Studio\.exe" --login',current,re.I):
        state='moved'
    else:
        return LoginInfo('foreign')
    return LoginInfo(state,login.approval(),current)


class Login:
    def __init__(self, exe=None, registry=winreg):
        self.reg = registry
        self.exe = str(exe or sys.executable)
        self.command = f'"{self.exe}" --login'

    def current(self):
        try:
            with self.reg.OpenKey(self.reg.HKEY_CURRENT_USER, RUN_KEY) as key:
                data,kind=self.reg.QueryValueEx(key, VALUE)
                # Never treat a different registry type as one of our commands.
                return data if kind==winreg.REG_SZ and isinstance(data,str) else ''
        except FileNotFoundError:
            return None

    def approval(self):
        # Optional Explorer hint, not a supported contract. Never write this key.
        try:
            with self.reg.OpenKey(self.reg.HKEY_CURRENT_USER, APPROVED_KEY) as key:
                data,kind=self.reg.QueryValueEx(key,VALUE)
        except FileNotFoundError:
            return 'absent'
        except OSError:
            return 'unknown'
        if kind==winreg.REG_BINARY and isinstance(data,bytes) and len(data)==12:
            flag=int.from_bytes(data[:4],'little')
            if flag in (3,7):
                return 'blocked'
            if flag in (2,6):
                return 'allowed'
        return 'unknown'

    def enabled(self):
        current=self.current()
        return isinstance(current,str) and current.lower()==self.command.lower()

    def set(self, enabled, *, expected=_UNSET):
        # Only a dedicated user action may migrate another Studio directory.
        before=login_info(self)
        if before.state=='error':
            raise OSError('无法读取登录启动项。')
        if not enabled and before.state!='current':
            return
        if enabled:
            if before.state=='foreign':
                raise ValueError('同名启动项不属于可识别的 Studio 命令，已保留。')
            if before.state=='moved' and expected is _UNSET:
                raise ValueError('其他目录已登记，请刷新后选择「改用当前目录」。')
            if not ntpath.isabs(self.exe) or ntpath.basename(self.exe).lower()!='vk03studio.exe' or '"' in self.exe:
                raise ValueError('请使用完整目录内的 VK03Studio.exe。')
            if len(self.command.encode('utf-16-le'))>520:
                raise ValueError('启动命令过长，请将程序移到较短的固定目录。')
        if expected is not _UNSET and before.value!=expected:
            raise ValueError('启动项已变更，请刷新后重试。')
        if enabled and before.state=='current':
            return
        with self.reg.CreateKeyEx(self.reg.HKEY_CURRENT_USER, RUN_KEY, 0,
                                  self.reg.KEY_SET_VALUE | self.reg.KEY_QUERY_VALUE) as key:
            if self.current()!=before.value:
                raise ValueError('启动项已变更，请刷新后重试。')
            if enabled:
                self.reg.SetValueEx(key, VALUE, 0, self.reg.REG_SZ, self.command)
            else:
                self.reg.DeleteValue(key, VALUE)
        if self.current() != (self.command if enabled else None):
            raise OSError('登录启动项写入后校验失败。')


def load_options(folder):
    file = Path(folder) / 'options.json'
    if not file.exists():
        return DEFAULTS.copy()
    data = json.loads(file.read_text(encoding='utf8'))
    if not isinstance(data, dict) or any(type(data.get(k, v)) is not bool for k, v in DEFAULTS.items()):
        raise ValueError('选项格式错误')
    opts={k: data.get(k, v) for k, v in DEFAULTS.items()}
    if data.get('player') in ('auto','system','netease','qq'):
        opts['player']=data['player']
    for name,default in (('rotate_180',False),('login_tray',True)):
        if name in data:
            if type(data[name]) is not bool:
                raise ValueError('选项格式错误')
            opts[name]=data[name]
    if data.get('built_in_sensors') is False:
        opts['built_in_sensors']=False
    return opts


def save_options(folder, connect, reconnect, sleep_off=False, player="auto",built_in_sensors=True,*,rotate_180=False,login_tray=True):
    path = Path(folder) / 'options.json'
    tmp = path.with_suffix('.tmp')
    data={'auto_connect':connect,'auto_reconnect':reconnect,'sleep_off':sleep_off,'player':player}
    if rotate_180:
        data['rotate_180']=True
    if not login_tray:
        data['login_tray']=False
    if not built_in_sensors:
        data['built_in_sensors']=False
    tmp.write_text(json.dumps(data),encoding='utf8')
    os.replace(tmp, path)
