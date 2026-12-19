"""Flat vector set for Studio. Geometry and touch targets match panel_art."""
import math
from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QColor, QPainterPath
from model import volume_wave_count
from panel_art import stroke, tint, ball_fill_level, water_surface


def tile(p, w, h, opacity, kind):
    p.save()
    p.setOpacity(p.opacity()*opacity)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor('#0e1b29'))
    p.drawRoundedRect(QRectF(0,0,w,h),18,18)
    p.restore()


def button_symbol(p, kind, ink, show_label, collapsed=False, pending=0):
    p.save()
    p.translate(52,40 if show_label else 52)
    p.setBrush(Qt.NoBrush)
    if kind in ('shutdown','restart'):
        off=kind=='shutdown'
        accent=QColor('#ff807b' if off else '#6be6c0')
        if pending>0:
            p.setPen(stroke(tint(accent,52),3))
            p.drawEllipse(QPointF(),30,30)
            p.setPen(stroke(accent,3))
            p.drawArc(QRectF(-30,-30,60,60),90*16,-round(5760*pending))
        p.setPen(stroke(accent,4.3))
        if off:
            p.drawArc(QRectF(-19,-17,38,38),125*16,290*16)
            p.drawLine(QPointF(0,-21),QPointF(0,-1))
        else:
            p.drawArc(QRectF(-19,-19,38,38),36*16,306*16)
            p.drawPolyline([QPointF(16,-22),QPointF(16,-10),QPointF(4,-10)])
    elif kind=='shortcut':
        p.setPen(Qt.NoPen)
        for x,y in [(-19,-19),(2,-19),(-19,2),(2,2)]:
            p.setBrush(tint(ink,255 if x==y else 170))
            p.drawRoundedRect(QRectF(x,y,17,17),5,5)
    else:
        if collapsed:
            p.rotate(180)
        p.setPen(stroke(ink,4))
        p.drawPolyline([QPointF(-15,0),QPointF(0,-14),QPointF(15,0)])
        p.setPen(Qt.NoPen)
        for y,r,alpha in ((6,17,230),(14,12,140)):
            p.setBrush(tint(ink,alpha))
            p.drawRoundedRect(QRectF(-r,y,2*r,4),2,2)
    p.restore()


def slider_icon(p, kind, vertical, ink, value, muted):
    p.save()
    p.translate(32 if vertical else 248,19 if vertical else 13)
    p.setBrush(Qt.NoBrush)
    p.setPen(stroke(ink,2))
    if kind=='volume':
        p.drawPolyline([QPointF(x,y) for x,y in (
            (-12,-3.6),(-8,-3.6),(-2,-8.5),(-2,8.5),(-8,3.6),(-12,3.6),(-12,-3.6))])
        waves=volume_wave_count(value,muted)
        if not waves:
            for dy in (2.6,-2.6):
                p.drawLine(QPointF(4,dy),QPointF(9,-dy))
        for r in (4,8,12)[:waves]:
            p.drawArc(QRectF(-r,-r,2*r,2*r),-45*16,90*16)
    else:
        p.drawEllipse(QPointF(),5.5,5.5)
        for i in range(8):
            p.drawLine(QPointF(0,-9),QPointF(0,-12 if i%2==0 else -10.7))
            p.rotate(45)
    p.restore()


def rail(p, bounds, fraction, accent, vertical=False, knob=True, active=False):
    p.save()
    if vertical:
        p.translate(bounds.left(),bounds.bottom())
        p.rotate(-90)
        length,y=bounds.height(),bounds.width()/2
    else:
        p.translate(bounds.topLeft())
        length,y=bounds.width(),bounds.height()/2
    fill=max(0,min(1,fraction))*length
    p.setPen(Qt.NoPen)
    r=4 if knob else 5
    p.setBrush(QColor(215,230,249,60))
    p.drawRoundedRect(QRectF(0,y-r,length,2*r),r,r)
    if fill>0:
        p.setBrush(accent)
        p.drawRoundedRect(QRectF(0,y-r,fill,2*r),min(r,fill/2),r)
    if knob:
        x=max(y,min(length-y,fill))
        for f in (.25,.5,.75):
            if abs(f*length-x)>13:
                p.setBrush(QColor(8,19,31,76) if f*length<fill else QColor(247,251,255,130))
                p.drawEllipse(QPointF(f*length,y),1.45,1.45)
        p.setBrush(QColor('#f4f9ff'))
        size=11 if active else 8.5
        p.drawEllipse(QPointF(x,y),size,size)
        p.setBrush(accent)
        p.drawEllipse(QPointF(x,y),size*.63,size*.63)
    else:
        p.setBrush(QColor(10,21,32,135))
        for i in range(1,10):
            p.drawRect(QRectF(length*i/10-1,y-r,2,r*2))
    p.restore()


def liquid_ball(p, accent, ratio, stamp, ink):
    p.save()
    circle=QRectF(35,33,110,110)
    mask=QPainterPath()
    mask.addEllipse(circle)
    # Use a constant two-tone palette, including behind the percentage.
    dark_text=ink is not None and ink.lightness()<=140 and ink.alpha()>0
    base=QColor('#eaf4f9' if dark_text else '#0d1d2d')
    water=accent.lighter(145) if dark_text else accent.darker(181)
    p.fillPath(mask,base)
    p.save()
    p.setClipPath(mask,Qt.IntersectClip)
    if ratio>=100:
        p.fillPath(mask,water)
    elif ratio>0:
        y=88+55*ball_fill_level(ratio)
        for offset,speed,amplitude,fill in ((2.8,-1.35,5.5,tint(accent,153)),(0,1,4,water)):
            curve=water_surface(y,ratio,stamp,amplitude,112,speed,offset)
            # Separate the wave crests, tapering the gap at both endpoints.
            curve.translate(0,(-3.2 if offset else 2.0)*math.sin(math.pi*ratio/100))
            shape=QPainterPath(curve)
            shape.lineTo(153,146)
            shape.lineTo(27,146)
            shape.closeSubpath()
            p.fillPath(shape,fill)
            if offset==0:
                p.setPen(stroke(tint(accent,200),1.5))
                p.setBrush(Qt.NoBrush)
                p.drawPath(curve)
    p.restore()
    p.setBrush(Qt.NoBrush)
    p.setPen(stroke(tint(accent,63),3))
    ring=QRectF(30.5,28.5,119,119)
    p.drawEllipse(ring)
    if ratio>0:
        p.setPen(stroke(accent,3))
        p.drawArc(ring,90*16,-round(ratio*57.6))
        if ratio<100:
            angle=ratio*math.tau/100
            p.setPen(Qt.NoPen)
            p.setBrush(accent)
            p.drawEllipse(QPointF(90+59.5*math.sin(angle),88-59.5*math.cos(angle)),3.3,3.3)
    p.restore()


def memory_dial(p, accent, ratio, valid, ink):
    p.save()
    p.translate(110,103)
    p.save()
    p.rotate(-135)
    for i in range(41):
        major=i%5==0
        lit=valid and ratio>0 and i<=ratio*.4
        p.setPen(stroke(accent if lit else tint(ink,68),4.4 if major else 3))
        p.drawLine(QPointF(0,-68),QPointF(0,-50 if major else -57))
        p.rotate(6.75)
    p.restore()
    if valid:
        p.rotate(-135+2.7*ratio)
        p.setPen(stroke(ink,3.6))
        p.drawLine(QPointF(),QPointF(0,-44))
        p.setPen(Qt.NoPen)
        p.setBrush(ink)
        p.drawEllipse(QPointF(),6,6)
        p.setBrush(accent)
        p.drawEllipse(QPointF(),3,3)
    p.restore()

