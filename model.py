"""VK03 Studio document model. No hardware or user-panel imports."""
from pathlib import Path
import json, uuid, math, copy, os

TYPES = {'music': ('媒体控制', 270, 128), 'volume': ('系统音量', 270, 64), 'brightness': ('画面亮度', 270, 64), 'shortcut': ('快捷方式', 104, 104), 'shutdown': ('关机', 104, 104), 'restart': ('重启', 104, 104), 'clock': ('时间日期', 220, 86), 'cpu': ('CPU 占用', 170, 80), 'memory': ('内存占用', 170, 80), 'gpu': ('GPU 占用', 170, 80), 'cpu_temp': ('CPU 温度', 170, 80), 'gpu_temp': ('GPU 温度', 170, 80), 'memory_bar': ('内存 · 条形', 280, 94), 'memory_ball': ('内存 · 水球', 180, 186), 'memory_gauge': ('内存 · 仪表盘', 220, 186), 'text': ('自定义文字', 180, 64)}

EXTRA_SENSORS = {
    'cpu_power': ('CPU 功耗', 'W'), 'gpu_power': ('GPU 功耗', 'W'),
    'cpu_fan': ('CPU 风扇', 'RPM'), 'gpu_fan': ('GPU 风扇', 'RPM'),
    'ram_temp': ('内存温度', '°C'),
}
NETWORK_COLORS = {'upload':'#ffae69','download':'#58ddf7'}
NETWORK = set(NETWORK_COLORS)
UNITS = ('自动', 'KB/s', 'MB/s', 'GB/s', 'Kbps', 'Mbps', 'Gbps')
TYPES.update({'wheel': ('快捷轮盘',96,96),'drawer': ('快捷栏开关', 104, 104),
              'upload': ('上行网速', 204, 74), 'download': ('下行网速', 204, 74)})
TYPES.update({k: (name, 190, 80) for k, (name, _) in EXTRA_SENSORS.items()})
MONITOR_TYPES={'cpu','gpu','cpu_temp','gpu_temp'}
MEMORY_TYPES={'memory_bar','memory_ball','memory_gauge'}

def extras(kind, legacy=False):
    if kind == 'wheel':
        return {'slots':[], 'wheel_only':True}
    if kind == 'clock':
        return {'align': 'right' if legacy else 'center'}
    if kind in ('volume', 'brightness'):
        return {'vertical': False}
    if kind in NETWORK:
        return {'unit': '自动'}
    if kind in ('shortcut', 'shutdown', 'restart'):
        result = {'icon_size': 100, 'auto_icon': False}
        if kind == 'shortcut':
            result.update(in_drawer=True, target_locked=False)
        return result
    return {}


def widget(kind, x=32, y=32):
    name, w, h = TYPES[kind]
    return dict(**extras(kind), id=uuid.uuid4().hex, type=kind, name=name, x=x, y=y, w=w, h=h, font='Microsoft YaHei', size=20, color='#eef9f5', text_alpha=1.0, show_text=True, opacity=0.76, icon='', icon_alpha=1.0, glow=False, fill_color='#78dfb0' if kind in MEMORY_TYPES or kind=='wheel' else '#a397ec', target='', transparent=kind in MONITOR_TYPES|MEMORY_TYPES|NETWORK|set(EXTRA_SENSORS) or kind in ('wheel', 'volume', 'brightness', 'clock', 'cpu', 'memory', 'text'))

def document(template='日常控制'):
    widgets=[]
    if template=='日常控制':
        widgets=[widget('music',32,36),widget('volume',32,180),widget('brightness',32,258),widget('clock',708,26)]
        for i in range(6):
            v=widget('shortcut',342+i%3*116,82+i//3*120);v['name']='快捷 '+str(i+1);widgets.append(v)
    elif template=='影音快捷':
        widgets=[widget('music',208,44),widget('clock',694,42),widget('drawer',208,204),
                 widget('download',510,198),widget('upload',732,198)]
        for kind,x in [('volume',30),('brightness',110)]:
            widgets.append(dict(widget(kind,x,45),vertical=True,w=64,h=270))
        widgets.append(dict(widget('shortcut',332,204),name='快捷 1'))
    elif template=='轮盘快捷':
        wheel=widget('wheel',432,132)
        widgets=[widget('music',30,40),widget('volume',30,202),widget('clock',705,45),wheel]
        for i in range(6):
            slot=widget('shortcut',333+(i%3)*115,50+(i//3)*130)
            slot['name']=f'快捷 {i+1}'
            wheel['slots'].append(slot['id'])
            widgets.append(slot)
    elif template=='轻量监控':
        widgets=[widget('cpu',30,32),widget('memory',30,124),widget('clock',710,30)]
    return dict(version=1, name=template, fps=30, brightness=100, background='#123a31', media='', fit='cover', zoom=100, pan_x=0, pan_y=0, background_only=False, widgets=widgets)

# Omit the default from saved documents to keep 0.4.3 layouts unchanged.
PANEL_STYLES = {'classic': '经典', 'relief': '浮雕', 'flat': '扁平'}
DEFAULT_PANEL_STYLE = 'relief'
# Only these widgets used the scheme-wide selector in Studio 0.4.4.
LEGACY_STYLED = MEMORY_TYPES | {'volume','brightness','shutdown','restart','shortcut','drawer'}


def inherited_style(doc, kind):
    if kind in LEGACY_STYLED:
        return doc.get('panel_style',DEFAULT_PANEL_STYLE)
    return 'relief' if kind=='wheel' else 'classic'


def widget_style(doc, item):
    return item.get('widget_style',inherited_style(doc,item['type']))


def validate(data):
    if not isinstance(data,dict) or data.get('version')!=1: raise ValueError('不支持的方案格式')
    d=copy.deepcopy(data)
    style=d.get('panel_style',DEFAULT_PANEL_STYLE)
    if not isinstance(style,str) or style not in PANEL_STYLES:
        raise ValueError('不支持的组件风格')
    for key, default, lo, hi in [('zoom',100,25,400),('pan_x',0,-100,100),('pan_y',0,-100,100)]:
        n = d.setdefault(key,default)
        if type(n) is not int or not lo <= n <= hi:
            raise ValueError('背景取景参数不正确')
    if not isinstance(d.get('widgets'),list) or len(d['widgets'])>80: raise ValueError('组件数量不正确')
    if d.get('fps') not in (15,30): raise ValueError('帧率仅支持15或30')
    if not isinstance(d.get('brightness'),(int,float)) or not 10<=d['brightness']<=100: raise ValueError('亮度范围10–100')
    d['brightness']=round(d['brightness'])
    if d.get('fit') not in ('cover','contain'): raise ValueError('背景填充方式不正确')
    if not isinstance(d.get('background_only'),bool): raise ValueError('纯背景开关不正确')
    def color(v): return isinstance(v,str) and len(v)==7 and v[0]=='#' and all(c in '0123456789abcdefABCDEF' for c in v[1:])
    if not color(d.get('background')): raise ValueError('背景颜色不正确')
    for key in ('name','media'):
        if not isinstance(d.get(key),str) or len(d[key])>2048: raise ValueError('方案字段不正确')
    ids=set()
    for v in d['widgets']:
        if not isinstance(v,dict) or not isinstance(v.get('type'),str) or v.get('type') not in TYPES: raise ValueError('未知组件类型')
        if not isinstance(v.get('id'),str) or not v['id'] or v['id'] in ids: raise ValueError('组件编号重复')
        ids.add(v['id'])
        if 'widget_style' in v and (not isinstance(v['widget_style'],str) or v['widget_style'] not in PANEL_STYLES):
            raise ValueError('不支持的组件样式')
        defaults=extras(v['type'],legacy=True)
        for key in ('slots','wheel_only','align','unit','vertical','in_drawer','target_locked','auto_icon','icon_size'):
            if key not in defaults:
                v.pop(key,None)
        for key, default in defaults.items():
            if type(v.setdefault(key,default)) is not type(default):
                raise ValueError('组件扩展选项不正确')
        if v.get('align','right') not in ('left','center','right') or v.get('unit','自动') not in UNITS:
            raise ValueError('对齐或网速单位不正确')
        if not 10 <= v.get('icon_size',100) <= 100:
            raise ValueError('图标比例不正确')
        for key,lo,hi in [('x',0,959),('y',0,359),('w',40,960),('h',32,360),('size',10,80),('text_alpha',0,1),('opacity',0,1),('icon_alpha',0,1)]:
            n=v.get(key)
            if isinstance(n,bool) or not isinstance(n,(int,float)) or not math.isfinite(n) or not lo<=n<=hi: raise ValueError('组件尺寸或透明度不正确')
        if v['x']+v['w']>960.01 or v['y']+v['h']>360.01: raise ValueError('组件超出屏幕边界')
        for key in ('size','w','h','x','y'):
            v[key]=round(v[key])
        v['x']=min(v['x'],960-v['w'])
        v['y']=min(v['y'],360-v['h'])
        v.setdefault('glow',False)
        if not isinstance(v['glow'],bool):raise ValueError('光晕开关不正确')
        v.setdefault('fill_color','#a397ec')
        if not color(v['fill_color']): raise ValueError('滑条颜色不正确')
        if not color(v.get('color')): raise ValueError('文字颜色不正确')
        for key in ('name','font','target','icon'):
            if not isinstance(v.get(key),str) or len(v[key])>2048 or '\x00' in v[key]: raise ValueError('组件内容不正确')
        if not isinstance(v.get('show_text'),bool) or not isinstance(v.get('transparent'),bool): raise ValueError('显示选项不正确')
    shortcuts={v['id'] for v in d['widgets'] if v['type']=='shortcut'}
    for v in d['widgets']:
        if v['type']=='wheel':
            keys=v['slots']
            if len(keys)>8 or any(not isinstance(k,str) or k not in shortcuts for k in keys) or len(set(keys))!=len(keys):
                raise ValueError('轮盘仅能引用当前方案中的 1 至 8 个不同快捷方式，或保持空白。')
    return d

def save(path,data):
    d=validate(data);p=Path(path);p.parent.mkdir(parents=True,exist_ok=True);tmp=p.with_name(p.name+'.tmp');tmp.write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf8');os.replace(tmp,p)

def load(path):
    return validate(json.loads(Path(path).read_text(encoding='utf8')))

def copy_style(source,target):
    for key in ('w','h','font','size','color','text_alpha','show_text','opacity','transparent','icon_alpha','icon_size'):
        target[key]=copy.deepcopy(source[key])
    target['x']=min(target['x'],960-target['w']);target['y']=min(target['y'],360-target['h'])


def volume_wave_count(value,muted=False):
    if muted or value<=0:return 0
    return 1 if value<=30 else 2 if value<=70 else 3


def copy_monitor_style(source,target):
    if not any({source['type'],target['type']}<=group for group in (MONITOR_TYPES,NETWORK,set(EXTRA_SENSORS))):
        raise ValueError('只能复用同类监控组件的文字属性')
    for key in ('font','size','color','text_alpha','show_text','glow'):
        target[key]=copy.deepcopy(source.get(key,False) if key=='glow' else source[key])
