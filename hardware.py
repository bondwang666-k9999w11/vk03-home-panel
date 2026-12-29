"""Studio sensor subprocess, independent of the UI and the media bridge."""
from pathlib import Path
import json
import logging
import math
from PySide6.QtCore import QObject, QProcess, QTimer, Signal
from telemetry import SensorFilter


class Readings:
    """Confirm sources separately, so two UI refreshes never count as two samples."""
    def __init__(self):
        self.filters={key:SensorFilter() for key in ('native','fallback','board','service')}
        self.cache={}
        self.sources={}

    def accept(self, key, data, now):
        self.cache[key]=(now,self.filters[key].sample(data))

    def discard(self,key):
        self.cache.pop(key,None)
        self.filters[key]=SensorFilter()

    def combined(self,now):
        values=dict.fromkeys(SensorFilter.limits)
        self.sources={}
        for key in ('fallback','native','board','service'):
            if key not in self.cache:
                continue
            stamp,fields=self.cache[key]
            if now-stamp>6:
                self.discard(key)
                continue
            for k,tag in self.filters[key].sources.items():
                if fields[k] is not None or values[k] is None:
                    values[k]=fields[k]
                    self.sources[k]=tag
        return values

    def skip(self,now):
        fields={}
        for key in ('native','board','service'):
            if key in self.cache:
                stamp,readings=self.cache[key]
                if now-stamp<=6:
                    fields.update({k:v for k,v in readings.items() if v is not None})
        if not fields:
            return {}
        return dict(skip_gpu=all(fields.get(k) is not None for k in ('gpu','gpu_temp','gpu_power')),
                    skip_wmi=all(fields.get(k) is not None for k in SensorFilter.limits))


def parse_line(raw):
    event=json.loads(raw)
    if not isinstance(event,dict) or event.get('state') not in ('starting','ok','partial'):
        raise ValueError('Invalid monitor event')
    sources=event.get('sources')
    values=event.get('values')
    if not isinstance(values,dict) or not isinstance(sources,dict):
        raise ValueError('Invalid sensor list')
    data={'sources':{}}
    for key,(low,high) in SensorFilter.limits.items():
        v=values.get(key)
        name=sources.get(key)
        if type(v) not in (float,int) or not math.isfinite(v) or not low<=v<=high:
            continue
        if (key.endswith('_temp') or key.endswith('_power')) and v<=0:
            continue
        if not isinstance(name,str) or not name or len(name)>80 or not name.isprintable():
            continue
        data[key]=v
        data['sources'][key]='内置 · '+{'DIMM Max':'内存最高温度','GPU Fan Max':'显卡风扇最高转速','CPU Package':'CPU 封装','CPU Fan':'CPU 风扇','GPU Package':'显卡功耗','GPU Core':'显卡核心'}.get(name,name)
    return event['state'],event.get('admin') is True,event.get('pawn') is True,data


class SensorReader(QObject):
    samples=Signal(dict)
    notice=Signal(str)
    def __init__(self,root,parent):
        super().__init__(parent)
        self.exe=Path(root)/'sensors'/'StudioSensors.exe'
        self.process=None
        self.restart=None
        self.gpu_only=False
        self.admin=False
        self.pawn=None
        self.stopping=False
        self.watch=QTimer(self)
        self.watch.setSingleShot(True)
        self.watch.timeout.connect(self.timeout)

    def start(self):
        if self.process is not None:
            self.stop()
            self.restart=True
            return
        self.stopping=False
        pr=self.process=QProcess(self)
        pr.setWorkingDirectory(str(self.exe.parent))
        pr.readyReadStandardOutput.connect(self.read)
        pr.finished.connect(self.finished)
        pr.errorOccurred.connect(self.error)
        self.notice.emit('检测内置传感器中…')
        self.watch.start(30000)
        pr.start(str(self.exe),['--gpu-stream' if self.gpu_only else '--stream'])

    def error(self,err):
        if err==QProcess.FailedToStart:
            self.notice.emit('采集器启动失败，请检查程序包、系统安全记录和 .NET Framework 4.7.2。')
            self.finished(-1)

    def read(self):
        pr=self.process
        while pr and pr.canReadLine():
            raw=bytes(pr.readLine(8193))
            if self.stopping:
                continue
            try:
                state,self.admin,self.pawn,data=parse_line(raw)
            except (ValueError,TypeError,OverflowError):
                logging.warning('Invalid StudioSensors sample')
                continue
            if state=='starting':
                self.watch.start(30000)
                self.notice.emit('正在识别处理器、显卡和主板…')
                continue
            self.watch.start(15000)
            self.samples.emit(data)
            n=len(data['sources'])
            if not self.pawn:
                note='采集器尚未识别 PawnIO，请按驱动指引检查后重新检测。'
            elif self.gpu_only:
                note='基础采集运行中，高级监控由独立服务提供。'
            elif not self.admin:
                note='普通权限 · 显卡和基础监控运行中。'
            elif 'cpu_temp' not in data:
                note='未读到 CPU 温度，请检查 PawnIO 运行状态及硬件支持。'
            elif state=='partial':
                note='部分传感器不可用，已保留可用读数。'
            else:
                note='CPU 温度已接入 · 未提供的项目使用备用来源。'
            self.notice.emit((f'内置采集 {n} / 8 项   ·   ' if self.admin and not self.gpu_only else '')+note)

    def stop(self):
        self.restart=None
        self.watch.stop()
        if self.process:
            self.stopping=True
            self.process.closeWriteChannel()
            self.watch.start(3500)

    def timeout(self):
        if self.process:
            if not self.stopping:
                self.notice.emit('采集器超时，已切换备用来源。可重新检测。')
                self.stopping=True
            self.process.kill()

    def finished(self,code,*_):
        self.watch.stop()
        pr,self.process=self.process,None
        if pr:
            pr.deleteLater()
        self.samples.emit({})
        retry=self.restart
        if not self.stopping:
            if code!=-1:
                self.notice.emit('采集器退出，已使用备用来源。请重新检测。')
                logging.warning('StudioSensors exited with code %s',code)
        self.stopping=False
        self.restart=None
        if retry is not None:
            self.start()

    def close(self):
        self.stop()
        pr=self.process
        if pr and not pr.waitForFinished(2200):
            pr.kill()
            pr.waitForFinished(700)
