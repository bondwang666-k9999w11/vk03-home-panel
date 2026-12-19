from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QColor, QPen, QBrush, QFont, QPainter, QLinearGradient, QPixmap, QImage, QPainterPath
from PySide6.QtWidgets import QGraphicsScene, QGraphicsItem
from datetime import datetime
import time, math
import classic_art, flat_art, panel_art
ART={"classic":classic_art,"flat":flat_art,"relief":panel_art}
from model import widget_style, NETWORK_COLORS
from PySide6.QtGui import QFontMetricsF
from panel_art import network_arrow
from panel_art import ball_fill_level, water_surface
from model import MONITOR_TYPES, MEMORY_TYPES, EXTRA_SENSORS, NETWORK
from telemetry import speed_text
from wheel_menu import hub, paint_overlay, linked, HOLD
from functools import lru_cache
from PIL import Image, ImageFilter

@lru_cache(maxsize=128)
def glow_image(value,family,pixels,color,alpha,width,height,align):
    pad=7;image=QImage(math.ceil(width)+pad*2,math.ceil(height)+pad*2,QImage.Format.Format_RGBA8888);image.fill(Qt.GlobalColor.transparent)
    painter=QPainter(image);painter.setRenderHint(QPainter.RenderHint.TextAntialiasing);font=QFont(family);font.setPixelSize(pixels);painter.setFont(font);ink=QColor(color);ink.setAlphaF(alpha);painter.setPen(ink);painter.drawText(QRectF(pad,pad,width,height),align,value);painter.end()
    source=Image.frombytes('RGBA',(image.width(),image.height()),bytes(image.constBits()));blurred=source.filter(ImageFilter.GaussianBlur(2.4));blurred.putalpha(blurred.getchannel('A').point(lambda a:round(a*.65)));raw=blurred.tobytes()
    return QImage(raw,blurred.width,blurred.height,blurred.width*4,QImage.Format.Format_RGBA8888).copy()

@lru_cache(maxsize=256)
def speed_pixels(family,requested,value,bold=False):
    # Keep both digits and units visible, even with a large font or fixed KB/s.
    f=QFont(family)
    if bold:f.setWeight(QFont.DemiBold)
    for pixels in range(min(requested,46),5,-1):
        f.setPixelSize(pixels)
        metrics=QFontMetricsF(f)
        if metrics.horizontalAdvance(value)<=197 and metrics.height()<=46:
            return pixels
    return 6


class PanelScene(QGraphicsScene):
    def __init__(self,studio):
        super().__init__(0,0,960,360);self.studio=studio;self.exporting=False;self.frame=None;self.guides=[]
    def drawBackground(self,p,rect):
        color=QColor(self.studio.doc['background']);p.fillRect(self.sceneRect(),color)
        if self.frame is not None and not self.frame.isNull():
            image=self.frame;target=self.sceneRect();source=QRectF(image.rect());scale=max(960/image.width(),360/image.height()) if self.studio.doc['fit']=='cover' else min(960/image.width(),360/image.height())
            doc=self.studio.doc
            scale*=doc['zoom']/100
            w,h=image.width()*scale,image.height()*scale
            target=QRectF((960-w)/2+abs(960-w)*doc['pan_x']/200,(360-h)/2+abs(360-h)*doc['pan_y']/200,w,h)
            p.save()
            p.setClipRect(self.sceneRect())
            p.drawImage(target,image,source)
            p.restore()
        else:
            g=QLinearGradient(0,360,960,0);g.setColorAt(0,color.darker(140));g.setColorAt(1,color.lighter(170));p.fillRect(self.sceneRect(),g)
    def drawForeground(self,p,rect):
        if not self.exporting and self.guides:
            p.save()
            guide=QPen(QColor('#68fbd3'),1,Qt.PenStyle.DashLine)
            guide.setCosmetic(True)
            p.setPen(guide)
            for axis,n in self.guides:
                if axis=='x':p.drawLine(QPointF(n,0),QPointF(n,360))
                else:p.drawLine(QPointF(0,n),QPointF(960,n))
            p.restore()
        active=self.studio.touch_active
        if active and active['kind']=='wheel' and time.monotonic()-active['since']>=HOLD:
            paint_overlay(p,self.studio,active['widget'],active['entries'],active['chosen'])
        elif not self.exporting and getattr(self.studio,'preview_id',None):
            wheel=next((v for v in self.studio.doc['widgets'] if v['id']==self.studio.preview_id and v['type']=='wheel'),None)
            if wheel:
                paint_overlay(p,self.studio,wheel,linked(self.studio.doc,wheel),None,True)
        message=getattr(self.studio,'screen_message',None)
        if message and time.monotonic()<message[1]:
            p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor(12,25,28,235));p.drawRoundedRect(QRectF(290,294,380,48),12,12);p.setPen(QColor('#f3fff8'));f=QFont('Microsoft YaHei');f.setPixelSize(22);p.setFont(f);p.drawText(QRectF(290,294,380,48),Qt.AlignmentFlag.AlignCenter,message[0])
        alpha=1-self.studio.doc['brightness']/100
        if alpha:p.fillRect(self.sceneRect(),QColor(0,0,0,round(alpha*255)))

class WidgetItem(QGraphicsItem):
    def __init__(self,v,studio):
        super().__init__();self.v=v;self.studio=studio;self.setFlags(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable|QGraphicsItem.GraphicsItemFlag.ItemIsMovable|QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges);self.setPos(v['x'],v['y']);self.setCursor(Qt.CursorShape.SizeAllCursor)
    def boundingRect(self):return QRectF(0,0,self.v['w'],self.v['h'])
    def itemChange(self,change,value):
        if change==QGraphicsItem.GraphicsItemChange.ItemPositionChange:
            return QPointF(max(0,min(960-self.v['w'],value.x())),max(0,min(360-self.v['h'],value.y())))
        return super().itemChange(change,value)
    def mouseMoveEvent(self,event):
        super().mouseMoveEvent(event)
        scene=self.scene()
        scene.guides.clear()
        if not self.studio.guides.isChecked() or len(scene.selectedItems())!=1:
            return
        peers=[i.sceneBoundingRect() for i in scene.items() if i is not self and i.isVisible()]
        for key,dim,axis,extent in [('x','w','x',960),('y','h','y',360)]:
            targets={0,extent/2,extent}
            for r in peers:
                targets.update((r.left(),r.center().x(),r.right()) if axis=='x' else (r.top(),r.center().y(),r.bottom()))
            pos=getattr(self,key)()
            delta,ref=min(((n-(pos+offset),n) for n in targets for offset in (0,self.v[dim]/2,self.v[dim])),
                          key=lambda pair:(abs(pair[0]),pair[1]))
            if abs(delta)<=4 and 0<=pos+delta<=extent-self.v[dim]:
                scene.guides.append((axis,ref))
                if axis=='x':self.setX(pos+delta)
                else:self.setY(pos+delta)
        scene.update()

    def mouseReleaseEvent(self,event):
        self.scene().guides.clear()
        self.scene().update()
        super().mouseReleaseEvent(event)
        self.studio.commit_drag()
    def paint(self,p,option,widget=None):
        v=self.v;w,h=v['w'],v['h'];kind=v['type'];p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if v['id'] in self.studio.wheel_hidden and (self.scene().exporting or not self.isSelected()):
            return
        if v.get('in_drawer') and self.studio.collapsed and self.scene().exporting:
            return
        # All internal coordinates scale with the component footprint.
        p.save();base={'music':(270,128),'volume':(270,64),'brightness':(270,64),'clock':(220,86),'cpu':(170,80),'memory':(170,80),'text':(180,64),'gpu':(170,80),'cpu_temp':(170,80),'gpu_temp':(170,80),'memory_bar':(280,94),'memory_ball':(180,186),'memory_gauge':(220,186)}.get(kind,(104,104))
        if kind=='wheel':base=(w,h)
        if v.get('vertical'):base=(64,270)
        if kind in NETWORK or kind in EXTRA_SENSORS:base=(204,80)
        p.scale(w/base[0],h/base[1]);bw,bh=base
        style=widget_style(self.studio.doc,v)
        art=ART[style]
        typography=kind in MONITOR_TYPES|set(EXTRA_SENSORS)|NETWORK|{'text','clock','memory','music'}
        if not v['transparent'] and kind!='wheel':
            if typography and style!='classic':
                art.tile(p,bw,bh,v['opacity'],kind)
            elif kind in ('shutdown','restart','shortcut','drawer') and not self.studio.images.get(v['icon']):
                art.tile(p,bw,bh,v['opacity'],kind)
            else:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(10,27,25,round(v['opacity']*255)))
                p.drawRoundedRect(QRectF(0,0,bw,bh),16,16)
        color=QColor(v['color']);color.setAlphaF(v['text_alpha']);font=QFont(v['font'],v['size']);font.setPixelSize(v['size'])
        def text(x,y,width,height,value,size=None,align=Qt.AlignmentFlag.AlignLeft|Qt.AlignmentFlag.AlignVCenter,*,pixels=None,ink=None):
            if not v['show_text']:return
            p.save()
            f=QFont(font)
            f.setPixelSize(pixels or (round(size*v['size']/20) if size else v['size']))
            title=kind in NETWORK and y==2
            if typography and not title and style=='flat' and (y>=25 or kind in ('text','clock')):
                f.setWeight(QFont.DemiBold)
            p.setFont(f)
            if typography and not title and style=='relief':
                p.setPen(QColor(0,8,24,round(195*v['text_alpha'])))
                p.drawText(QRectF(x+1,y+2,width,height),align,str(value))
            p.setPen(ink if ink is not None else color)
            if kind in MONITOR_TYPES|NETWORK|set(EXTRA_SENSORS) and v.get('glow',False) and v['text_alpha']>0:
                halo=glow_image(str(value),v['font'],f.pixelSize(),ink.name() if ink is not None else v['color'],v['text_alpha'],width,height,align);p.drawImage(QPointF(x-7,y-7),halo)
            p.drawText(QRectF(x,y,width,height),align,str(value));p.restore()
        if kind in ('shortcut','shutdown','restart'):
            image=self.studio.images.get(v['icon'])
            if image and not image.isNull():
                p.save()
                path=QPainterPath();path.addRoundedRect(QRectF(0,0,bw,bh),16,16);p.setClipPath(path);p.setOpacity(v['icon_alpha']);side=min(image.width(),image.height())
                length=104*v.get('icon_size',100)/100
                top=(104-length)/2
                if v['show_text'] and length<=72:top=(74-length)/2
                p.drawPixmap(QRectF((104-length)/2,top,length,length),image,QRectF((image.width()-side)/2,(image.height()-side)/2,side,side));p.restore()
            else:
                armed=getattr(self.studio,'power_armed',None)
                left=0
                if armed and armed[0]==v['id']:
                    left=max(0,min(1,1-(time.monotonic()-armed[1])/2.5))
                art.button_symbol(p,kind,QColor(v['color']),v['show_text'],pending=left)
            text(4,72,bw-8,26,v['name'],align=Qt.AlignmentFlag.AlignCenter)
            if v.get('target_locked'):
                p.setPen(QPen(QColor('#ffe299'),2))
                p.setBrush(QColor('#2f342c'))
                p.drawArc(QRectF(79,10,12,14),0,180*16)
                p.drawRoundedRect(QRectF(76,16,18,14),3,3)
        elif kind=='wheel':
            held=bool(self.studio.touch_active and self.studio.touch_active['id']==v['id'])
            if style=='relief':
                hub(p,v,w/2,h/2,min(w,h)/2,held)
            else:
                p.save()
                p.translate(w/2,h/2)
                p.scale(min(w,h)/96,min(w,h)/96)
                accent=QColor(v['fill_color'])
                p.setPen(panel_art.stroke(accent,2) if style=='classic' else Qt.NoPen)
                p.setBrush(QColor(14,27,41,round(255*v['opacity'])))
                p.drawEllipse(QPointF(),43,43)
                p.translate(-52,-52)
                art.button_symbol(p,'shortcut',accent if held or style=='flat' else QColor('#eef9f5'),False)
                p.restore()
        elif kind=='drawer':
            art.button_symbol(p,kind,QColor(v['color']),v['show_text'],self.studio.collapsed)
            text(2,66,100,30,('展开' if self.studio.collapsed else '收起') if v['name']=='快捷栏开关' else v['name'],16,Qt.AlignCenter)
        elif kind=='music':
            music=self.studio.values.get('media') or {}
            playing=music.get('playing',music.get('status')=='Playing')
            tag='正在播放' if playing else '已暂停' if music.get('status')=='Paused' else '媒体控制'
            if music.get('status')=='Window':
                tag='网易云音乐' if music.get('source')=='cloudmusic' else 'QQ 音乐'
            from playback import track
            from PySide6.QtGui import QFontMetrics
            controls=self.studio.music_controls(v)
            title,artist=track(music)
            if style!='classic' and v['show_text']:
                p.save()
                p.setOpacity(v['text_alpha'])
                art.rail(p,QRectF(16,31,54,3),1,QColor('#86e8cb'),knob=False)
                p.restore()
            text(16,9,186,24,tag,13)
            if title:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor('#86e8cb') if controls else QColor(255,255,255,30))
                p.drawRoundedRect(QRectF(211,6,50,31),15,15)
                ink=QColor('#0d3034') if controls else QColor(v['color'])
                p.setPen(QPen(ink,2.4,Qt.SolidLine,Qt.RoundCap))
                for i,height in enumerate((5,12,8,16,6)):
                    p.drawLine(QPointF(226+i*5,21.5-height/2),QPointF(226+i*5,21.5+height/2))
            text(16,37,238,34,QFontMetrics(font).elidedText(title or '暂无播放内容',Qt.ElideRight,235))
            if not controls:
                sub=QFont(font)
                sub.setPixelSize(round(v['size']*.8))
                text(16,76,238,33,QFontMetrics(sub).elidedText(artist,Qt.ElideRight,234),16)
            for i,x in enumerate((45,135,225) if controls else ()):
                p.setBrush(QColor(134,232,203,230) if i==1 else QColor(255,255,255,24))
                p.setPen(Qt.NoPen)
                p.drawRoundedRect(QRectF(x-35,79,70,41),15,15)
                ink=QColor('#0d3034') if i==1 else QColor(v['color'])
                p.setBrush(ink)
                if i!=1 or not playing:
                    sign=-1 if i==0 else 1
                    mid=x if i==1 else x-2*sign
                    p.drawPolygon([QPointF(mid-6*sign,91),QPointF(mid+6*sign,99.5),QPointF(mid-6*sign,108)])
                    if i!=1:p.drawRoundedRect(QRectF(x+8*sign-1.5,91,3,17),1,1)
                if i==1 and playing:
                    for dx in (-5,5):
                        p.drawRoundedRect(QRectF(x+dx-1.8,91,3.6,17),1,1)
        elif kind in ('volume','brightness'):
            value=self.studio.values.get('volume',0) if kind=='volume' else self.studio.doc['brightness'];value=value if isinstance(value,(int,float)) else 0
            vertical=v.get('vertical')
            active=self.studio.touch_active and self.studio.touch_active['id']==v['id']
            if vertical:
                text(0,240,64,26,str(round(value))+'%' if active else v['name'],14,Qt.AlignCenter)
            else:
                text(6,0,190,25,v['name'],16)
                if active:text(175,0,45,25,str(round(value)),16,Qt.AlignRight|Qt.AlignVCenter)
            art.slider_icon(p,kind,vertical,QColor(v['color']),value,self.studio.values.get('muted',False))
            bounds=QRectF(25,43,14,190) if vertical else QRectF(8,38,251,12)
            art.rail(p,bounds,value/100,QColor(v['fill_color']),vertical,active=bool(active))
        elif kind in NETWORK:
            if v['show_text']:
                network_arrow(p,kind,v['text_alpha'],style)
                text(30,2,172,24,v['name'],pixels=15)
                speed=speed_text(self.studio.values.get(kind),v['unit'])
                ink=QColor(NETWORK_COLORS[kind]) if color.name()=='#eef9f5' else QColor(color)
                ink.setAlphaF(v['text_alpha'])
                pixels=speed_pixels(v['font'],round(26*v['size']/20),speed,style=='flat')
                text(4,27,198,46,speed,pixels=pixels,ink=ink)
        elif kind in EXTRA_SENSORS:
            raw=self.studio.values.get(kind)
            caption='—' if raw is None else f'{raw:.0f} {EXTRA_SENSORS[kind][1]}'
            text(4,2,198,24,v['name'],15)
            text(4,27,198,46,caption,26)
        elif kind in MEMORY_TYPES:
            stats=self.studio.values;raw=stats.get('memory');valid=isinstance(raw,(int,float)) and math.isfinite(raw);ratio=max(0,min(100,raw)) if valid else 0
            used,total=stats.get('memory_used'),stats.get('memory_total');known=all(isinstance(n,(int,float)) and math.isfinite(n) and n>=0 for n in (used,total)) and total>0
            caption=f'{used:.1f} / {total:.1f} GB' if known else '— / — GB';percent=f'{ratio:.0f}%' if valid else '—';accent=QColor(v.get('fill_color','#78dfb0'));center=Qt.AlignmentFlag.AlignCenter
            if kind=='memory_bar':
                text(4,0,195,25,v['name'],15);text(200,0,76,25,percent,21,Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter)
                art.rail(p,QRectF(5,36,270,12),ratio/100,accent,knob=False)
                text(4,59,272,24,(f'已用 {used:.1f} GB  /  总量 {total:.1f} GB' if known else '已用 — GB  /  总量 — GB'),13)
            elif kind=='memory_ball':
                text(0,0,180,23,v['name'],14,center)
                art.liquid_ball(p,accent,ratio,getattr(self.studio,'animation_time',0),color if v['show_text'] else None)
                text(30,69,120,35,percent,29,center)
                text(0,157,180,25,caption,14,center)
            else:
                text(0,0,220,23,v['name'],14,center)
                art.memory_dial(p,accent,ratio,valid,QColor(v['color']))
                if art is ART['classic']:
                    text(68,136,84,25,percent,23,center)
                    text(0,164,220,22,caption,14,center)
                else:
                    text(69,121,82,31,percent,24,center)
                    text(0,157,220,25,caption,14,center)

        elif kind=='clock':
            align={'left':Qt.AlignLeft,'center':Qt.AlignHCenter,'right':Qt.AlignRight}[v['align']]|Qt.AlignVCenter
            now=datetime.now();text(0,0,bw,52,now.strftime('%H:%M:%S'),34,align);text(0,54,bw,24,now.strftime('%Y.%m.%d')+'  '+['周一','周二','周三','周四','周五','周六','周日'][now.weekday()],15,align)
        elif kind in ('cpu','memory','gpu','cpu_temp','gpu_temp'):
            value=self.studio.values.get(kind);text(0,0,bw,24,v['name'],15);text(0,26,bw,45,'—' if value is None else f'{value:.0f}'+('°C' if kind.endswith('_temp') else '%'),32)
        else:text(4,0,bw-8,bh,v['name'])
        if typography and v['show_text'] and style!='classic' and kind not in ('music','upload','download'):
            p.save()
            p.setOpacity(v['text_alpha'])
            if kind in ('clock','text'):
                start=4 if v.get('align','left')=='left' else (bw-44)/2 if v.get('align')=='center' else bw-48
                art.rail(p,QRectF(start,bh-6,44,3),1,QColor(v['color']),knob=False)
            else:
                p.setPen(Qt.NoPen)
                if style=='flat':
                    p.setBrush(QColor('#80e7c5'))
                    for i in range(3):
                        p.drawRoundedRect(QRectF(bw-24+i*6,16-i*4,3,5+i*4),1.4,1.4)
                else:
                    panel_art.aura(p,bw-14,13,12,QColor('#79ebc7'),125)
                    p.setBrush(QColor('#92f3d7'))
                    p.drawEllipse(QPointF(bw-14,13),4,4)
            p.restore()
        p.restore()
        if self.isSelected() and not self.scene().exporting:
            p.setPen(QPen(QColor('#77e5b9'),1.5,Qt.PenStyle.DashLine));p.setBrush(Qt.BrushStyle.NoBrush);p.drawRoundedRect(self.boundingRect().adjusted(1,1,-1,-1),12,12)
