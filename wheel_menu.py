"""Radial shortcut overlay. Coordinates are always in the 960 x 360 scene."""
import math
import time
from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import QColor, QPen, QPainter, QPainterPath, QFont, QRadialGradient, QFontMetrics
from model import widget

HOLD = .18
RADIUS = 110
LIMIT = 8


def linked(doc, wheel):
    shortcuts = {v['id']:v for v in doc['widgets'] if v['type']=='shortcut'}
    return [shortcuts[key] for key in wheel['slots'] if key in shortcuts]


def wheel_members(doc):
    return {item['id'] for w in doc['widgets'] if w['type']=='wheel' and w['wheel_only']
            for item in linked(doc,w)}


def center(v):
    return (v['x'] + v['w']/2,v['y'] + v['h']/2)


def ring_center(v):
    x,y=center(v)
    return max(166,min(794,x)),max(166,min(194,y))


def points(v,n):
    x,y=ring_center(v)
    shift=0
    ox,oy=center(v)
    if n and math.hypot(ox-x,oy-y)>58:
        # Keep the original hub in a gap when a screen edge pushes the dial inward.
        step=math.tau/n
        shift=math.atan2(ox-x,y-oy)%step-step/2
    return [(x+RADIUS*math.sin(shift+math.tau*i/n), y-RADIUS*math.cos(shift+math.tau*i/n))
            for i in range(n)]


def pick(v,entries,x,y,start):
    if math.dist((x,y),start)<24 or math.dist((x,y),center(v))<min(30,min(v['w'],v['h'])*.45):
        return None
    cx,cy=ring_center(v)
    if not 63<=math.hypot(x-cx,y-cy)<=157:
        return None
    for i,(px,py) in enumerate(points(v,len(entries))):
        delta=math.atan2(y-cy,x-cx)-math.atan2(py-cy,px-cx)
        if abs(math.remainder(delta,math.tau))<math.pi/len(entries)-.018:
            return entries[i]
    return None


def circle(p,x,y,r,fill,outline=None,width=1):
    p.setBrush(fill)
    p.setPen(QPen(outline,width) if outline else Qt.NoPen)
    p.drawEllipse(QPointF(x,y),r,r)


def caption(p,v,x,y,width,height,content,pixels,color,bold=False):
    font=QFont(v['font'])
    font.setPixelSize(pixels)
    font.setBold(bold)
    p.setFont(font)
    p.setPen(color)
    text=QFontMetrics(font).elidedText(content,Qt.ElideRight,int(width)-2)
    p.drawText(QRectF(x-width/2,y-height/2,width,height),Qt.AlignCenter,text)


def hub(p,v,x,y,r,held=False):
    accent=QColor(v['fill_color'])
    p.save()
    p.translate(x,y)
    p.scale(r/44,r/44)
    shade=QRadialGradient(QPointF(0,0),44)
    shade.setColorAt(0,QColor(31,52,70,round(v['opacity']*255)))
    shade.setColorAt(1,QColor(12,19,32,round(v['opacity']*255)))
    circle(p,0,0,41,shade,QColor(255,255,255,65),1.2)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(accent,2.4,Qt.SolidLine,Qt.RoundCap))
    for a in range(0,360,90):
        p.drawArc(QRectF(-36,-36,72,72),(a+24)*16,42*16)
    p.setPen(Qt.NoPen)
    for i,(dx,dy) in enumerate([(-16,-16),(3,-16),(-16,3),(3,3)]):
        p.setBrush(accent if i==1 or held else QColor('#ecf4ff'))
        p.drawRoundedRect(QRectF(dx,dy,13,13),4,4)
    p.restore()


def fallback_icon(p,entry,px,py,ink):
    # Built-in Windows symbols; never load executable icons on the paint path.
    name=(entry['name']+' '+entry['target']).lower()
    options=[(('音乐','music','spotify'),'\ue8d6'),(('浏览','chrome','edge','firefox'),'\ue774'),
             (('游戏','steam','game'),'\ue7fc'),
             (('聊天','微信','wechat','qq'),'\ue8bd'),(('日历','calendar'),'\ue787'),
             (('视频','video'),'\ue714'),(('设置','settings'),'\ue713'),
             (('图片','photo'),'\ueb9f'),(('http://','https://'),'\ue71b')]
    if any(part in name for part in ('文件','folder','explorer')):
        p.save()
        p.translate(px,py)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(ink,1.7,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))
        path=QPainterPath()
        path.moveTo(-12,-7)
        for a,b in [(-10,-9),(-4,-9),(-1,-6),(10,-6),(12,-4),(12,8),(10,10),(-10,10),(-12,8)]:
            path.lineTo(a,b)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(-12,-3,12,-3)
        p.restore()
        return
    glyph=next((symbol for keys,symbol in options if any(k in name for k in keys)),'\ue8a7')
    font=QFont('Segoe MDL2 Assets')
    font.setPixelSize(25)
    p.setFont(font)
    p.setPen(ink)
    p.drawText(QRectF(px-20,py-19,40,38),Qt.AlignCenter,glyph)


def paint_overlay(p,host,wheel,entries,chosen,preview=False):
    x,y=ring_center(wheel)
    accent=QColor(wheel['fill_color'])
    p.save()
    if not preview:
        t=max(0,min(1,(time.monotonic()-host.touch_active['since']-HOLD)/.11))
        scale=1-.12*(1-t)**3
        p.translate(x,y)
        p.scale(scale,scale)
        p.translate(-x,-y)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    shade=QRadialGradient(QPointF(x,y),168)
    shade.setColorAt(0,QColor('#101926'))
    shade.setColorAt(.91,QColor(6,13,23,236))
    shade.setColorAt(1,QColor(7,14,22,0))
    circle(p,x,y,168,shade)
    circle(p,x,y,158,QColor(10,16,27,240),QColor(211,238,255,80))
    for i,(entry,(px,py)) in enumerate(zip(entries,points(wheel,len(entries)))):
        selected=entry is chosen
        ready=bool(entry['target']) and not entry.get('target_locked')
        angle=math.degrees(math.atan2(y-py,px-x))
        half=180/len(entries)-1
        shape=QPainterPath()
        shape.arcMoveTo(QRectF(x-155,y-155,310,310),angle-half)
        shape.arcTo(QRectF(x-155,y-155,310,310),angle-half,half*2)
        shape.arcTo(QRectF(x-65,y-65,130,130),angle+half,-half*2)
        shape.closeSubpath()
        gradient=QRadialGradient(QPointF(x,y),155)
        gradient.setColorAt(.4,accent.darker(115) if selected else QColor('#1a2636'))
        gradient.setColorAt(1,accent.lighter(112) if selected else QColor('#253649'))
        p.setPen(Qt.NoPen)
        p.setBrush(gradient)
        p.drawPath(shape)
        ink=QColor('#0b2028' if accent.lightness()>132 else '#ffffff') if selected else QColor('#f1f6ff' if ready else '#abbace')
        image=host.images.get(entry['icon'])
        if image and not image.isNull():
            p.save()
            clip=QPainterPath()
            rect=QRectF(px-16,py-27,32,32)
            clip.addRoundedRect(rect,7,7)
            p.setClipPath(clip)
            p.setOpacity(entry['icon_alpha'])
            side=min(image.width(),image.height())
            p.drawPixmap(rect,image,QRectF((image.width()-side)/2,(image.height()-side)/2,side,side))
            p.restore()
        else:
            fallback_icon(p,entry,px,py-11,ink if selected or not ready else accent.lighter(110))
        caption(p,wheel,px,py+16,62,20,entry['name'] or f'快捷 {i+1}',14,ink,selected)
    circle(p,x,y,60,QColor('#101a28'),QColor(215,243,255,35))
    if chosen:
        position=points(wheel,len(entries))[entries.index(chosen)]
        angle=math.degrees(math.atan2(y-position[1],position[0]-x))
        p.setPen(QPen(accent,3,Qt.SolidLine,Qt.RoundCap))
        p.drawArc(QRectF(x-60,y-60,120,120),round((angle-12)*16),24*16)
    if chosen:
        action='松开启动' if chosen['target'] else '尚未配置'
        if chosen.get('target_locked'):action='目标已锁定'
        title=chosen['name']
    else:
        title='滑向图标' if entries else '暂无快捷项'
        action='预览模式' if preview else '松开取消'
    caption(p,wheel,x,y-10,112,26,title,18,QColor('#f4fcfa'),True)
    caption(p,wheel,x,y+15,96,20,action,14,accent)
    p.restore()


class WheelActions:
    def wheel_preview(self,pressed):
        self.preview_id=self.selected()['id'] if pressed and self.selected() else None
        self.scene.update()

    def configure_wheel(self,mode):
        v=self.selected()
        if not v or v['type'] not in ('drawer','wheel'):return
        if mode=='drawer':
            v.update(type='drawer',name='快捷栏开关',transparent=False)
            v.pop('slots',None)
            v.pop('wheel_only',None)
        else:
            if v['type']=='drawer':
                v.update(type='wheel',name='快捷轮盘',wheel_only=True,transparent=True,fill_color='#7ce8c3')
            v['slots']=self.preset_ids()
        self.commit(True,v['id'])

    def preset_ids(self):
        entries=[item for item in self.doc['widgets'] if item['type']=='shortcut' and item.get('in_drawer')]
        entries.sort(key=lambda e:not bool(e['target']))
        return [item['id'] for item in entries[:LIMIT]]

    def change_slot(self,index,key):
        v=self.selected()
        if not v or v['type']!='wheel' or self.rebuilding:return
        ids=list(v['slots'])
        if key and key in ids:
            old=ids.index(key)
            if index<len(ids):
                ids[old],ids[index]=ids[index],ids[old]
            else:
                ids.append(ids.pop(old))
        elif index<len(ids):
            if key:ids[index]=key
            else:ids.pop(index)
        elif key:
            ids.append(key)
        v['slots']=ids
        self.commit(True,v['id'])

    def add_wheel_entry(self):
        v=self.selected()
        if not v or v['type']!='wheel':return
        if len(self.doc['widgets'])>=80 or len(v['slots'])>=LIMIT:
            self.message('轮盘最多 8 项，方案最多 80 个组件。')
            return
        i=len(v['slots'])
        item=widget('shortcut',36+115*(i%4),38+118*(i//4))
        item['name']=f'快捷 {i+1}'
        self.doc['widgets'].append(item)
        v['slots'].append(item['id'])
        self.commit(True,item['id'])
        self.message('请在右侧设置目标和图标，然后从图层列表选回快捷轮盘。')

    def wheel_press(self,v,x,y):
        self.power_armed=self.screen_message=None
        self.touch_active={'kind':'wheel','id':v['id'],'widget':v,'start':(x,y),'point':(x,y),
                           'since':time.monotonic(),'entries':linked(self.doc,v),'chosen':None}
        self.scene.update()

    def wheel_event(self,phase,x,y):
        a=self.touch_active
        v=a['widget']
        a['point']=(x,y)
        ready=time.monotonic()-a['since']>=HOLD
        chosen=pick(v,a['entries'],x,y,a['start']) if ready else None
        if phase=='up':
            self.touch_active=None
            if chosen and a.get('moved'):
                if not chosen['target'] or chosen.get('target_locked'):
                    self.screen_message=('请先在编辑器配置或确认快捷目标',time.monotonic()+1.4)
                elif chosen['type']=='shortcut' and any(chosen is t for t in self.doc['widgets']):
                    self.execute_widget(chosen,.5,.5)
        else:
            if phase=='move' and math.dist((x,y),a['start'])>=24:
                a['moved']=True
            a['chosen']=chosen
        self.scene.update()

