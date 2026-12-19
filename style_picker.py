"""Selected component style previews, drawn with the device renderer."""
from types import SimpleNamespace
from PySide6.QtCore import Qt, QPointF, QRectF, QSize
from PySide6.QtGui import QColor, QPainter, QImage
from PySide6.QtWidgets import QComboBox, QListView, QStyledItemDelegate, QStyle
from model import PANEL_STYLES, widget
from canvas import WidgetItem
import panel_art


def sample_image(item,style):
    kind=item['type']
    sample=widget(kind,0,0)
    sample.update(widget_style=style,fill_color=item['fill_color'],color=item['color'])
    if item.get('vertical'):
        sample.update(vertical=True,w=64,h=270)
    if kind=='text':
        sample['name']=item['name'] or '自定义文字'
    data=dict(volume=62,memory=65,memory_used=20.8,memory_total=32,cpu=46,gpu=57,
              cpu_temp=49,gpu_temp=52,upload=2370000,download=42860000,cpu_power=62,
              gpu_power=115,cpu_fan=1070,gpu_fan=1230,ram_temp=42,
              media={'title':'初夏晚风','artist':'示例歌手','status':'Playing'})
    host=SimpleNamespace(doc={'brightness':75},values=data,wheel_hidden=set(),images={},
                         collapsed=False,touch_active=None,animation_time=1.35,music_controls=lambda v:False)
    image=QImage(2*sample['w'],2*sample['h'],QImage.Format_ARGB32_Premultiplied)
    image.fill(Qt.transparent)
    painter=QPainter(image)
    try:
        painter.scale(2,2)
        WidgetItem(sample,host).paint(painter,None)
    finally:
        painter.end()
    if kind=='memory_ball':
        return image.copy(52,48,256,256)
    return image


class StyleRow(QStyledItemDelegate):
    def sizeHint(self, option, index):
        return QSize(224,68)

    def paint(self,p,option,index):
        p.save()
        r=QRectF(option.rect)
        p.setRenderHint(QPainter.Antialiasing)
        current=index.data(Qt.UserRole)==self.parent().currentData()
        hover=option.state & (QStyle.State_Selected|QStyle.State_MouseOver)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor('#24433e' if current else '#303b4c' if hover else '#1c2431'))
        p.drawRoundedRect(r.adjusted(3,2,-3,-2),7,7)
        p.setPen(QColor('#93f1d0' if current else '#e5edf9'))
        p.drawText(r.adjusted(13,0,0,0),Qt.AlignLeft|Qt.AlignVCenter,index.data())
        self.parent().draw_sample(p,index.data(Qt.UserRole),r.adjusted(52,5,-32,-5))
        if current:
            p.setPen(panel_art.stroke(QColor('#87e6c4'),2))
            x,y=r.right()-17,r.center().y()
            p.drawPolyline([QPointF(x-5,y),QPointF(x-1,y+4),QPointF(x+6,y-4)])
        p.restore()


class StylePicker(QComboBox):
    def __init__(self):
        super().__init__()
        self.widget_id=None
        self.samples={}
        self.setAccessibleName('组件样式')
        self.setToolTip('仅更改当前组件。预览使用示例数据，自定义图标优先显示。')
        self.setStyleSheet('QComboBox { combobox-popup: 0; }')
        self.setFixedHeight(32)
        self.setView(QListView())
        self.setItemDelegate(StyleRow(self))
        self.view().setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.view().setSpacing(0)
        for key,name in PANEL_STYLES.items():
            self.addItem(name,key)

    def set_widget(self,item,style):
        self.widget_id=item['id']
        self.blockSignals(True)
        self.setCurrentIndex(self.findData(style))
        self.blockSignals(False)
        self.samples={key:sample_image(item,key) for key in PANEL_STYLES}
        self.update()

    def draw_sample(self,p,style,rect):
        image=self.samples.get(style)
        if image is None:
            return
        p.save()
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        small=image.scaled(rect.size().toSize(),Qt.KeepAspectRatio,Qt.SmoothTransformation)
        p.drawImage(round(rect.center().x()-small.width()/2),round(rect.center().y()-small.height()/2),small)
        p.restore()

    def paintEvent(self,event):
        p=QPainter(self)
        try:
            p.setRenderHint(QPainter.Antialiasing)
            edge='#75dcbc' if self.hasFocus() else '#445770' if self.underMouse() else '#323e50'
            p.setPen(QColor(edge))
            p.setBrush(QColor('#101720'))
            r=QRectF(self.rect()).adjusted(.5,.5,-.5,-.5)
            p.drawRoundedRect(r,7,7)
            p.setPen(QColor('#b2bfd2'))
            p.drawText(r.adjusted(10,0,0,0),Qt.AlignLeft|Qt.AlignVCenter,'组件样式')
            p.setPen(QColor('#96eacb'))
            p.drawText(r.adjusted(73,0,0,0),Qt.AlignLeft|Qt.AlignVCenter,self.currentText())
            if self.currentData():
                self.draw_sample(p,self.currentData(),r.adjusted(109,4,-31,-4))
            p.setPen(panel_art.stroke(QColor('#bdcddd'),1.7))
            x,y=r.right()-16,r.center().y()
            p.drawPolyline([QPointF(x-4,y-2),QPointF(x,y+2),QPointF(x+4,y-2)])
        finally:
            p.end()

    def wheelEvent(self,event):
        if self.view().isVisible():
            super().wheelEvent(event)
        else:
            event.ignore()

