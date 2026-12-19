"""Resolution-independent artwork for the original VK03 controls."""
import math
from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QColor, QLinearGradient, QRadialGradient, QPen, QPainterPath
from model import volume_wave_count, NETWORK_COLORS


def tint(color, alpha):
    result = QColor(color)
    result.setAlpha(alpha)
    return result


def stroke(color, width):
    return QPen(color, width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)


def gradient(x1, y1, x2, y2, *stops):
    brush = QLinearGradient(x1, y1, x2, y2)
    for pos, color in stops:
        brush.setColorAt(pos, color)
    return brush


def aura(p, x, y, radius, color, strength):
    shade = QRadialGradient(QPointF(x, y), radius)
    shade.setColorAt(0, tint(color, strength))
    shade.setColorAt(1, tint(color, 0))
    p.setPen(Qt.NoPen)
    p.setBrush(shade)
    p.drawEllipse(QPointF(x, y), radius, radius)


def tile(p, w, h, opacity, kind):
    """Use the same opacity for the background and its hairline highlight."""
    p.save()
    p.setOpacity(opacity * p.opacity())
    top = {'shutdown':'#332631', 'restart':'#133433'}.get(kind,'#182d35')
    surface = gradient(0, 0, w*.36, h, (0, QColor(top)), (1, QColor('#0a151e')))
    edge = gradient(0, 0, 0, h, (0, QColor(230,250,255,67)), (.65, QColor(210,240,250,15)),
                    (1, QColor(210,240,250,30)))
    p.setBrush(surface)
    p.setPen(stroke(edge, 1))
    p.drawRoundedRect(QRectF(.5,.5,w-1,h-1),19,19)
    p.restore()


def button_symbol(p, kind, ink, show_label, collapsed=False, pending=0):
    """Default glyphs only. User-supplied icons are drawn by the canvas."""
    p.save()
    p.translate(52, 39 if show_label else 52)
    if kind in ('shutdown','restart'):
        off = kind=='shutdown'
        accent = QColor('#ff857e' if off else '#73e9c2')
        halo = gradient(-16,-24,12,25,(0,tint(accent,48)),(1,tint(accent,12)))
        p.setPen(stroke(tint(accent,42),1))
        p.setBrush(halo)
        p.drawEllipse(QPointF(0,0),28,28)
        if pending>0:
            p.setPen(stroke(accent,2.5))
            p.setBrush(Qt.NoBrush)
            p.drawArc(QRectF(-31,-31,62,62),90*16,-round(5760*pending))
        p.setBrush(Qt.NoBrush)
        p.setPen(stroke(accent,3.8))
        if off:
            # Gap at twelve o'clock, symmetric around the stem.
            p.drawArc(QRectF(-15,-13,30,30),128*16,284*16)
            p.drawLine(QPointF(0,-17),QPointF(0,-1))
        else:
            path=QPainterPath()
            path.arcMoveTo(QRectF(-15,-15,30,30),-18)
            path.arcTo(QRectF(-15,-15,30,30),-18,-310)
            path.lineTo(14,-7)
            p.drawPath(path)
            p.drawPolyline([QPointF(14,-17),QPointF(14,-7),QPointF(4,-7)])
    elif kind=='shortcut':
        p.setPen(stroke(ink,2.7))
        p.setBrush(tint(ink,23))
        for x,y in [(-18,-18),(-18,3),(3,3)]:
            p.drawRoundedRect(QRectF(x,y,15,15),4.5,4.5)
        p.translate(11,-11)
        p.rotate(45)
        p.setBrush(ink)
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(QRectF(-7.5,-7.5,15,15),4,4)
    else:
        if collapsed:
            p.rotate(180)
        for y,alpha in [(-13,255),(1,143)]:
            p.setPen(stroke(tint(ink,alpha),4))
            p.drawPolyline([QPointF(-13,y+12),QPointF(0,y),QPointF(13,y+12)])
    p.restore()


def slider_icon(p, kind, vertical, ink, value, muted):
    p.save()
    p.translate(32 if vertical else 248,19 if vertical else 13)
    p.setPen(Qt.NoPen)
    p.setBrush(ink)
    if kind=='volume':
        body=QPainterPath()
        body.moveTo(-11,-4)
        body.lineTo(-8,-4)
        body.lineTo(-3,-8.2)
        body.quadTo(-1,-9.6,-1,-7)
        body.lineTo(-1,7)
        body.quadTo(-1,9.6,-3,8.2)
        body.lineTo(-8,4)
        body.lineTo(-11,4)
        body.quadTo(-13,4,-13,2)
        body.lineTo(-13,-2)
        body.quadTo(-13,-4,-11,-4)
        p.fillPath(body,ink)
        p.setBrush(Qt.NoBrush)
        p.setPen(stroke(ink,2))
        waves=volume_wave_count(value,muted)
        if not waves:
            p.drawLine(QPointF(4,-2.5),QPointF(9,2.5))
            p.drawLine(QPointF(4,2.5),QPointF(9,-2.5))
        for r in (4.2,8.4,12.6)[:waves]:
            p.drawArc(QRectF(-r,-r,2*r,2*r),-46*16,92*16)
    else:
        p.drawEllipse(QPointF(0,0),5.8,5.8)
        p.setPen(stroke(ink,2.2))
        for _ in range(8):
            p.drawLine(QPointF(0,-9),QPointF(0,-11.6))
            p.rotate(45)
    p.restore()


def rail(p, bounds, fraction, accent, vertical=False, knob=True, active=False):
    """Draw horizontal and vertical tracks in the same local coordinates."""
    p.save()
    if vertical:
        p.translate(bounds.left(),bounds.bottom())
        p.rotate(-90)
        length, height=bounds.height(),bounds.width()
    else:
        p.translate(bounds.topLeft())
        length, height=bounds.width(),bounds.height()
    r=height*.5
    fill=max(0,min(1,fraction))*length
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(2,9,20,75))
    p.drawRoundedRect(QRectF(-1,0,length+2,height+2),r+1,r+1)
    edge=gradient(0,-1,0,height+1,(0,QColor(236,247,255,91)),(1,QColor(208,229,255,38)))
    p.setPen(stroke(edge,1))
    p.setBrush(QColor(194,212,235,43))
    p.drawRoundedRect(QRectF(-.5,-.5,length+1,height+1),r+.5,r+.5)
    if fill>0:
        p.setPen(Qt.NoPen)
        p.setBrush(gradient(0,0,0,height,(0,accent.lighter(116)),(.40,accent),
                            (.63,accent),(1,accent.darker(116))))
        radius=min(r,fill/2)
        p.drawRoundedRect(QRectF(0,0,fill,height),radius,radius)
    if knob:
        x=max(r,min(length-r,fill))
        size=r+(4 if active else 2.5)
        if active:
            aura(p,x,r,17,accent,154)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0,8,21,72))
        p.drawEllipse(QPointF(x,r+1),size+1,size+1)
        p.setBrush(gradient(x,r-size,x,r+size,(0,QColor('#ffffff')),(1,QColor('#dbe8f3'))))
        p.drawEllipse(QPointF(x,r),size,size)
        if active:
            p.setBrush(accent)
            p.drawEllipse(QPointF(x,r),size*.46,size*.46)
    p.restore()



def ball_fill_level(percent):
    # Solve for a horizontal fill whose circular area equals the requested ratio.
    goal=max(0,min(100,percent))/100;lo,hi=-1.0,1.0
    for _ in range(22):
        t=(lo+hi)/2;ratio=(math.acos(t)-t*math.sqrt(max(0,1-t*t)))/math.pi
        if ratio>goal:lo=t
        else:hi=t
    return (lo+hi)/2

def water_surface(level,ratio,stamp,amplitude,wavelength,speed,offset):
    fade=math.sin(math.pi*max(0,min(100,ratio))/100)**.7
    phase=(stamp*speed+offset)%(2*math.pi);path=QPainterPath()
    for x in range(27,154,3):
        y=level+amplitude*fade*(math.sin((x-30)*2*math.pi/wavelength+phase)+.2*math.sin((x-30)*4*math.pi/wavelength-phase*2))
        if x==27:path.moveTo(x,y)
        else:path.lineTo(x,y)
    return path


def liquid_ball(p, accent, ratio, stamp, ink):
    p.save()
    center=QPointF(90,88)
    circle=QRectF(30,28,120,120)
    # The fill line is based on circular area, not the bounding box height.
    level=88+60*ball_fill_level(ratio)
    outline=QPainterPath()
    outline.addEllipse(circle)
    p.save()
    p.setClipPath(outline,Qt.IntersectClip)
    body=QRadialGradient(QPointF(74,49),109)
    body.setColorAt(0,tint(accent,78))
    body.setColorAt(.57,QColor(19,38,52,166))
    body.setColorAt(1,QColor(7,17,37,222))
    p.fillPath(outline,body)
    water=gradient(64,level-5,89,153,(0,accent.lighter(111)),(.39,accent.darker(124)),
                   (1,accent.darker(222)))
    if ratio>=100:
        p.fillPath(outline,water)
    elif ratio>0:
        fade=math.sin(math.pi*ratio/100)
        for amplitude,wavelength,speed,offset,alpha,shift in (
                (5.6,122,1.55,.65,100,-5.5),(4.3,105,-1.25,2.1,164,-1.1),
                (3.7,132,.91,4.2,250,3.1)):
            curve=water_surface(level+shift*fade,ratio,stamp,amplitude,wavelength,speed,offset)
            shape=QPainterPath(curve)
            shape.lineTo(154,152)
            shape.lineTo(26,152)
            shape.closeSubpath()
            p.save()
            p.setOpacity(p.opacity()*alpha/255)
            p.fillPath(shape,water)
            p.setBrush(Qt.NoBrush)
            p.setPen(stroke(tint(accent.lighter(160),146),1.1))
            p.drawPath(curve)
            p.restore()
    # Soft inner refraction, independent of the moving water surface.
    lens=QRadialGradient(center,60)
    lens.setColorAt(0,QColor(0,0,0,0))
    lens.setColorAt(.72,QColor(0,0,0,0))
    lens.setColorAt(.94,QColor(1,12,28,92))
    lens.setColorAt(1,tint(accent,86))
    p.fillPath(outline,lens)
    if ink is not None and ink.alpha()>0 and ratio>0:
        # Keep the digits legible when a wave crosses the center.
        p.save()
        p.translate(90,88)
        p.scale(1,.61)
        shade=QColor('#021323' if ink.lightness()>140 else '#eef9ff')
        depth=round((96+55*max(0,1-abs(ratio-55)/27))*ink.alphaF())
        shadow=QRadialGradient(QPointF(0,0),57)
        shadow.setColorAt(0,tint(shade,depth))
        shadow.setColorAt(.44,tint(shade,round(depth*.78)))
        shadow.setColorAt(1,tint(shade,0))
        p.setPen(Qt.NoPen)
        p.setBrush(shadow)
        p.drawEllipse(QPointF(0,0),57,57)
        p.restore()
    p.restore()
    p.setBrush(Qt.NoBrush)
    glass=gradient(50,35,116,143,(0,tint(accent.lighter(165),222)),
                   (.48,tint(accent,89)),(1,tint(accent.lighter(125),197)))
    p.setPen(stroke(glass,1.45))
    p.drawEllipse(circle)
    p.setPen(stroke(QColor(245,255,255,142),2.7))
    p.drawArc(QRectF(36,34,108,108),111*16,32*16)
    p.setPen(stroke(QColor(245,255,255,118),2.7))
    p.drawArc(QRectF(36,34,108,108),150*16,4*16)
    p.setPen(stroke(tint(accent.lighter(145),120),1.8))
    p.drawArc(QRectF(34,32,112,112),285*16,32*16)
    p.restore()


def memory_dial(p, accent, ratio, valid, ink):
    p.save()
    p.translate(110,103)
    dial=QRectF(-66,-66,132,132)
    p.setBrush(Qt.NoBrush)
    p.setPen(stroke(QColor(6,17,28,115),12))
    p.drawArc(dial,225*16,-270*16)
    p.setPen(stroke(QColor(208,231,242,55),10))
    p.drawArc(dial,225*16,-270*16)
    if ratio>0:
        arc=gradient(-66,0,66,0,(0,accent.darker(145)),(.58,accent),(1,accent.lighter(118)))
        p.setPen(stroke(arc,10))
        p.drawArc(dial,225*16,-round(270*ratio/100*16))
    p.save()
    p.rotate(-135)
    for i in range(21):
        major=i%5==0
        color=tint(ink,210 if major else 100)
        p.setPen(stroke(color,2 if major else 1.3))
        p.drawLine(QPointF(0,-54),QPointF(0,-46 if major else -51))
        p.rotate(13.5)
    p.restore()
    if valid:
        p.save()
        p.rotate(-135+2.7*ratio)
        tip=QPainterPath()
        tip.moveTo(-3,0)
        tip.lineTo(-1,-44)
        tip.quadTo(0,-47,1,-44)
        tip.lineTo(3,0)
        tip.closeSubpath()
        p.fillPath(tip,ink)
        p.restore()
        p.setPen(stroke(accent,2.4))
        p.setBrush(QColor('#11232f'))
        p.drawEllipse(QPointF(0,0),6,6)
        p.setPen(Qt.NoPen)
        p.setBrush(ink)
        p.drawEllipse(QPointF(0,0),2.4,2.4)
    p.restore()


def network_arrow(p,kind,alpha,style="classic"):
    p.save()
    p.translate(15,14)
    if kind=='download':
        p.rotate(180)
    accent=QColor(NETWORK_COLORS[kind])
    p.setOpacity(p.opacity()*alpha)
    p.setBrush(Qt.NoBrush)
    if style=='relief':
        aura(p,0,0,13,accent,136)
        p.setPen(stroke(tint(accent,122),1))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(),11.7,11.7)
        p.scale(.78,.78)
    elif style=='flat':
        p.setBrush(accent)
        p.setPen(Qt.NoPen)
        p.drawPolygon([QPointF(x,y) for x,y in ((0,-9),(8,0),(3,0),(3,6),(-3,6),(-3,0),(-8,0))])
        p.restore()
        return
    p.setPen(stroke(accent,2.6))
    p.drawPolyline([QPointF(-6,-2),QPointF(0,-8),QPointF(6,-2)])
    p.drawLine(QPointF(0,-7),QPointF(0,4))
    p.setPen(stroke(accent,2.1))
    p.drawLine(QPointF(-6.5,8),QPointF(6.5,8))
    p.restore()
