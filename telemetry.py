"""Network counters in bytes per second and optional hardware samples."""
import math
import time
import psutil

def speed_text(value,unit='自动'):
    if value is None:
        return '—'
    if unit=='自动':
        unit='GB/s' if value>=1e9 else 'MB/s' if value>=1e6 else 'KB/s'
    scaled=value*(8 if unit.endswith('bps') else 1)/{'K':1e3,'M':1e6,'G':1e9}[unit[0]]
    return f'{scaled:.2f} {unit}' if scaled<100 else f'{scaled:.0f} {unit}'


class NetworkMeter:
    def __init__(self):
        self.previous={}
        self.last=None

    def sample(self,now=None,counters=None):
        if counters is None:
            counters=psutil.net_io_counters(pernic=True,nowrap=False)
        now=time.monotonic() if now is None else now
        dt=now-self.last if self.last is not None else 0
        old=self.previous
        self.previous={k:(s.bytes_sent,s.bytes_recv) for k,s in counters.items()
                       if 'loopback' not in k.lower() and k!='lo'}
        self.last=now
        common=old.keys() & self.previous.keys()
        if not common or not 0<dt<=10:
            return {'upload':None,'download':None}
        return {key:sum(max(0,self.previous[k][i]-old[k][i]) for k in common)/dt
                for i,key in enumerate(('upload','download'))}


class SensorFilter:
    limits={'cpu_temp':(-30,150),'gpu_temp':(-30,150),'gpu':(0,100),
            'ram_temp':(-30,130),'cpu_fan':(0,30000),'gpu_fan':(0,30000),
            'cpu_power':(0,2000),'gpu_power':(0,2000)}
    def __init__(self):
        self.sources={}
    def sample(self,snapshot):
        result={}
        for key,(low,high) in self.limits.items():
            n=snapshot.get(key)
            tag=(snapshot.get('sources') or {}).get(key,'default')
            if type(n) in (int,float) and math.isfinite(n) and low<=n<=high:
                result[key]=n if self.sources.get(key)==tag or key in ('cpu_temp','gpu','gpu_temp') else None
                self.sources[key]=tag
            else:
                self.sources.pop(key,None)
                result[key]=None
        return result



class NvidiaFan:
    """GPU #0, fan #0. The NVML RPM signal is the requested speed, not a tachometer."""
    def __init__(self):
        import os, ctypes
        from pathlib import Path
        self.driver=None
        path=Path(os.environ.get('SystemRoot',r'C:\Windows'))/'System32'/'nvml.dll'
        if not path.is_file():
            return
        try:
            dll=ctypes.WinDLL(str(path))
            self.handle=ctypes.c_void_p()
            self.rpm=dll.nvmlDeviceGetFanSpeedRPM
            self.rpm.argtypes=[ctypes.c_void_p,ctypes.POINTER(ctypes.c_uint)]
            self.get_gpu=dll.nvmlDeviceGetHandleByIndex_v2
            self.get_gpu.argtypes=[ctypes.c_uint,ctypes.POINTER(ctypes.c_void_p)]
            if dll.nvmlInit_v2()==0:
                self.driver=dll
        except (AttributeError,OSError):
            pass

    def read(self):
        import ctypes
        if self.driver and not self.get_gpu(0,ctypes.byref(self.handle)):
            fields=(ctypes.c_uint*3)()
            fields[0]=(1<<24)|ctypes.sizeof(fields)
            if self.rpm(self.handle,fields)==0:
                return int(fields[2])
        return None

    def close(self):
        if self.driver:
            self.driver.nvmlShutdown()
            self.driver=None
