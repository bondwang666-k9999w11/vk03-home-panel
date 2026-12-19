"""0.4.2 artwork adapted to the common panel drawing interface."""
import math
from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QColor, QPen, QPainterPath, QLinearGradient
from model import volume_wave_count
from panel_art import stroke, ball_fill_level, water_surface


def tile(p, w, h, opacity, kind):
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(10,27,25,round(opacity*255)))
    p.drawRoundedRect(QRectF(0,0,w,h),16,16)
    p.restore()


def button_symbol(p, kind, ink, show_label, collapsed=False, pending=0):
    p.save()
    p.setBrush(Qt.NoBrush)
    if kind=='shortcut':
        p.setPen(QPen(ink,2.5))
        for x,y in ((33,24),(55,24),(33,46),(55,46)):
            p.drawRoundedRect(QRectF(x,y,16,16),4,4)
    elif kind=='drawer':
        sign=1 if collapsed else -1
        p.setPen(stroke(ink,3))
        for x in (32,53):
            p.drawLine(QPointF(x,41-8*sign),QPointF(x+10,41+3*sign))
            p.drawLine(QPointF(x+10,41+3*sign),QPointF(x+20,41-8*sign))
    else:
        accent=QColor('#ffaaa6' if kind=='shutdown' else '#8ce5c3')
        if pending:
            p.setPen(stroke(accent,2))
            p.drawArc(QRectF(22,12,60,60),90*16,-round(pending*5760))
        p.setPen(stroke(accent,3.5))
        p.drawArc(QRectF(30,20,44,44),40*16,280*16)
        if kind=='shutdown':
            p.setPen(stroke(ink,3.5))
            p.drawLine(QPointF(52,17),QPointF(52,39))
        else:
            p.setPen(stroke(ink,3))
            p.drawLine(QPointF(72,17),QPointF(73,32))
            p.drawLine(QPointF(73,32),QPointF(59,32))
    p.restore()


def slider_icon(p, kind, vertical, ink, value, muted):
    p.save()
    if vertical:
        p.translate(-216,7)
    p.setBrush(Qt.NoBrush)
    if kind=='volume':
        p.setPen(stroke(ink,2))
        pts=[(236,10),(241,10),(246,5),(246,20),(241,15),(236,15),(236,10)]
        for a,b in zip(pts,pts[1:]):
            p.drawLine(QPointF(*a),QPointF(*b))
        waves=volume_wave_count(value,muted)
        if not waves:
            p.setPen(stroke(ink,1.6))
            p.drawLine(QPointF(252,10),QPointF(257,15))
            p.drawLine(QPointF(257,10),QPointF(252,15))
        p.setPen(stroke(ink,1.8))
        for r in (4,8,12)[:waves]:
            p.drawArc(QRectF(248-r,12.5-r,r*2,r*2),-50*16,100*16)
    else:
        p.setPen(QPen(ink,1.7))
        p.drawEllipse(QRectF(242,6,12,12))
        for angle in range(0,360,45):
            a=math.radians(angle)
            p.drawLine(QPointF(248+9*math.cos(a),12+9*math.sin(a)),
                       QPointF(248+13*math.cos(a),12+13*math.sin(a)))
    p.restore()


def rail(p, bounds, fraction, accent, vertical=False, knob=True, active=False):
    p.save()
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor('#d7d2f4'),1.5))
    if not knob:
        p.setBrush(QColor(255,255,255,20))
        p.setPen(QPen(QColor(210,230,225,100),1))
    margin=2 if vertical else 1
    p.drawRoundedRect(bounds.adjusted(-margin,-1,margin,1),7,7)
    p.setPen(Qt.NoPen)
    p.setBrush(accent)
    fill=QRectF(bounds)
    if vertical:
        fill.adjust(-1,0,1,0)
        fill.setTop(fill.bottom()-fill.height()*fraction)
    else:
        fill.setWidth(fill.width()*fraction)
    p.drawRoundedRect(fill,6,6)
    p.restore()


def liquid_ball(p, accent, ratio, stamp, ink):
    circle=QRectF(30,28,120,120)
    path=QPainterPath()
    path.addEllipse(circle)
    p.save()
    p.setClipPath(path,Qt.IntersectClip)
    p.fillRect(circle,QColor(255,255,255,22))
    level=88+60*ball_fill_level(ratio)
    gradient=QLinearGradient(0,28,0,148)
    gradient.setColorAt(0,accent.lighter(125))
    gradient.setColorAt(1,accent.darker(140))
    if ratio>=100:
        p.fillRect(circle,gradient)
    elif ratio>0:
        for amplitude,wavelength,speed,offset,alpha,shift in (
                (5,135,1.6,.7,.28,-1.8),(4,108,-1.2,2.3,.40,0),(3.3,122,.8,4.1,.88,1.3)):
            surface=water_surface(level+shift*math.sin(math.pi*ratio/100),ratio,stamp,
                                  amplitude,wavelength,speed,offset)
            water=QPainterPath(surface)
            water.lineTo(153,151)
            water.lineTo(27,151)
            water.closeSubpath()
            p.save()
            p.setOpacity(alpha*p.opacity())
            p.fillPath(water,gradient)
            rim=accent.lighter(155)
            rim.setAlpha(110)
            p.setPen(QPen(rim,.9))
            p.drawPath(surface)
            p.restore()
    p.restore()
    p.save()
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor(220,250,238,140),1.5))
    p.drawEllipse(circle)
    p.restore()


def memory_dial(p, accent, ratio, valid, ink):
    p.save()
    dial=QRectF(42,46,136,136)
    p.setBrush(Qt.NoBrush)
    p.setPen(stroke(QColor(255,255,255,32),9))
    p.drawArc(dial,225*16,-270*16)
    if ratio>0:
        p.setPen(stroke(accent,9))
        p.drawArc(dial,225*16,round(-270*ratio/100*16))
    for i in range(11):
        a=math.radians(225-27*i)
        r=54 if i%5==0 else 57
        p.setPen(QPen(QColor(220,244,235,160),1.2))
        p.drawLine(QPointF(110+r*math.cos(a),114-r*math.sin(a)),
                   QPointF(110+62*math.cos(a),114-62*math.sin(a)))
    if valid:
        a=math.radians(225-2.7*ratio)
        p.setPen(stroke(ink,2.5))
        p.drawLine(QPointF(110-9*math.cos(a),114+9*math.sin(a)),
                   QPointF(110+49*math.cos(a),114-49*math.sin(a)))
        p.setBrush(accent)
        p.setPen(Qt.NoPen)
        p.drawEllipse(QPointF(110,114),5,5)
    p.restore()
