"""Studio shell, compact contextual inspector and shared visual style."""
from PySide6.QtCore import Qt, QSize, QRectF
from PySide6.QtGui import QFont, QPixmap, QPainter, QIcon, QColor
from PySide6.QtWidgets import (QWidget, QFrame, QLineEdit, QPushButton, QCheckBox, QScrollArea,
    QComboBox, QSpinBox, QSlider, QFontComboBox, QHBoxLayout, QVBoxLayout, QGridLayout,
    QStackedWidget, QSizePolicy, QLabel, QLayout)
from app_widgets import button,label
from style_picker import StylePicker
from panel_art import network_arrow
from model import TYPES, MONITOR_TYPES, EXTRA_SENSORS, NETWORK, MEMORY_TYPES

STUDIO_VERSION='0.5.1-b2'

STYLE = """
QWidget {background:#101319; color:#e2e8f2; font-family:"Microsoft YaHei"; font-size:13px}
QWidget#plain,QLabel,QCheckBox,QSlider,QFrame#card QWidget#plain {background:transparent}
QLabel#brand {font-family:"Segoe UI";font-size:21px;font-weight:700;color:#f5f8ff}
QLabel#heading {font-size:20px;font-weight:600}
QLabel#title {font-size:15px;font-weight:600;color:#f0f5ff}
QLabel#muted {color:#98a6ba;font-size:12px}
QLabel#tag {color:#86e5cc;background:#203833;border-radius:5px;padding:4px 7px;font-size:11px}
QFrame#card, QWidget#props {background:#191e27;border:1px solid #29303c;border-radius:13px}
QFrame#card QCheckBox {background:transparent}
QFrame#divider {background:#2a323f;border:0}
QPushButton {background:#272f3c;color:#e0e8f5;border:1px solid #303a49;border-radius:7px;padding:6px 11px;min-height:18px}
QPushButton#nav {background:transparent;color:#b1bfd3;border:1px solid transparent;padding:8px 17px}
QPushButton:hover, QPushButton#nav:hover {background:#313e4e}
QPushButton:pressed {background:#202634}
QPushButton:checked,QPushButton#nav:checked {background:#203c38;color:#8eedce;border-color:#29544a}
QPushButton#primary {background:#84e6c6;color:#102623;font-weight:600;border-color:#84e6c6}
QPushButton#primary:hover {background:#a3f3d9}
QPushButton#primary:pressed {background:#60c4a6}
QPushButton:disabled,QListWidget::item:disabled {color:#667589}
QPushButton#fold {background:transparent;text-align:left;padding:3px 0;border:none;color:#c6d1e1;font-weight:600}
QPushButton#fold:hover {color:#82e6c5}
QLineEdit,QSpinBox,QComboBox,QFontComboBox {background:#10151d;border:1px solid #303847;border-radius:6px;padding:5px 8px;min-height:20px;selection-background-color:#317163}
QSpinBox::up-button,QSpinBox::down-button {width:14px;background:#263344;border-radius:3px}
QLineEdit:focus,QSpinBox:focus,QComboBox:focus {border-color:#69cfb0}

QComboBox QAbstractItemView,QMenu {background:#202733;selection-background-color:#2c504a;outline:none}
QMenu::item {padding:6px 20px}
QMenu::item:selected {background:#30504a}
QScrollArea,QScrollArea>QWidget>QWidget {border:0}
QScrollBar:vertical {background:transparent;width:7px;margin:0}
QScrollBar::handle:vertical {background:#414c5e;border-radius:3px;min-height:30px}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0}
QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical {background:transparent}
QSplitter::handle {background:transparent}
QListWidget {border:0;background:#191e27;outline:none}
QListWidget::item {padding:5px 7px;margin:1px 0;border-radius:6px}
QListWidget::item:hover {background:#252f3d}
QListWidget::item:selected {background:#233f3c;color:#9ef1d5}
QGraphicsView {border:1px solid #272f3b;background:#0c0f15;border-radius:12px}
QSlider::groove:horizontal {height:4px;background:#344052;border-radius:2px}
QSlider::sub-page:horizontal {background:#65ceb0;border-radius:2px}
QSlider::handle:horizontal {background:#8deaca;width:12px;margin:-4px 0;border-radius:6px}
QCheckBox {spacing:7px}
QCheckBox::indicator {width:14px;height:14px}
QCheckBox::indicator:unchecked {border:1px solid #536179;border-radius:4px;background:#131820}
QCheckBox::indicator:checked {border:1px solid #5cd1ac;border-radius:4px;background:#238366}
QCheckBox::indicator:disabled {border:1px solid #344354;background:#202932}

QToolTip {background:#253143;color:#edf6ff;border:1px solid #42516c}
"""

def symbol(glyph,color='#a7b7cd'):
    pix=QPixmap(36,36)
    pix.fill(Qt.transparent)
    p=QPainter(pix)
    font=QFont('Segoe MDL2 Assets')
    font.setPixelSize(30)
    p.setFont(font)
    p.setPen(QColor(color))
    p.drawText(pix.rect(),Qt.AlignCenter,glyph)
    p.end()
    return QIcon(pix)

def panel(layout,title):
    card=QFrame()
    card.setObjectName('card')
    area=QVBoxLayout(card)
    area.setContentsMargins(16,14,16,14)
    area.setSpacing(9)
    area.addWidget(caption(title))
    layout.addWidget(card)
    return area


def brand_icon():
    image=QPixmap(64,64)
    image.fill(Qt.transparent)
    p=QPainter(image)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    for x,y in ((3,3),(35,3),(3,35),(35,35)):
        p.setBrush(QColor('#e8fff7' if x>y else '#75e1bd'))
        p.drawRoundedRect(QRectF(x,y,26,26),7,7)
    p.end()
    return QIcon(image)

def layer_icon(kind):
    if kind in NETWORK:
        pix=QPixmap(36,36)
        pix.fill(Qt.transparent)
        p=QPainter(pix)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(1.5,1.5)
        p.translate(-3,-2)
        network_arrow(p,kind,1)
        p.end()
        return QIcon(pix)
    code={'volume':'\ue767','brightness':'\ue706','clock':'\ue823','shortcut':'\ue8a7',
          'music':'\ue8d6','drawer':'\ue71d','wheel':'\ue91f','shutdown':'\ue7e8',
          'restart':'\ue777','text':'\ue8d2'}
    return symbol(code.get(kind,'\ue9d9'))

def caption(text,style='title'):
    field=label(text)
    field.setObjectName(style)
    field.setWordWrap(False)
    if style=='tag':field.setSizePolicy(QSizePolicy.Fixed,QSizePolicy.Fixed)
    return field

def strip(*items):
    host=QWidget()
    host.setObjectName('plain')
    row=QHBoxLayout(host)
    row.setContentsMargins(0,0,0,0)
    row.setSpacing(8)
    for field in items:
        if isinstance(field,str):
            head=caption(field,'muted')
            head.setFixedWidth(max(head.sizeHint().width(),16))
            row.addWidget(head)
        elif field is None:
            row.addStretch()
        else:
            row.addWidget(field)
    return host


class NumericField(QSpinBox):
    def paintEvent(self,event):
        super().paintEvent(event)
        painter=QPainter(self)
        painter.setPen(QColor('#b8cddd'))
        x=self.width()-8
        for sign in (-1,1):
            y=self.height()//2+sign*8
            painter.drawLine(x-3,y,x+3,y)
            if sign<0:
                painter.drawLine(x,y-3,x,y+3)
        painter.end()


class Section(QFrame):
    def __init__(self,title):
        super().__init__()
        self.setObjectName('plain')
        layout=QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        line=QFrame()
        line.setObjectName('divider')
        line.setFixedHeight(1)
        layout.addWidget(line)
        toggle=button('')
        toggle.setObjectName('fold')
        toggle.setCheckable(True)
        layout.addWidget(toggle)
        self.body=QWidget()
        self.body.setObjectName('plain')
        self.rows=QVBoxLayout(self.body)
        self.rows.setContentsMargins(0,0,0,4)
        self.rows.setSpacing(8)
        layout.addWidget(self.body)
        def change(opened):
            toggle.setText(('﹀  ' if opened else '﹥  ')+title)
            self.body.setVisible(opened)
        toggle.toggled.connect(change)
        toggle.setChecked(True)

    def add(self,*items):
        field=items[0] if len(items)==1 else strip(*items)
        self.rows.addWidget(field)
        return field


class Workbench:
    def build_ui(self):
        root=QWidget()
        outer=QVBoxLayout(root)
        outer.setContentsMargins(16,12,16,10)
        outer.setSpacing(12)
        self.setCentralWidget(root)
        top=QHBoxLayout()
        mark=QLabel()
        mark.setPixmap(brand_icon().pixmap(26,26))
        top.addWidget(mark)
        top.addSpacing(3)
        top.addWidget(caption('VK03 Studio','brand'))
        top.addWidget(caption(STUDIO_VERSION,'tag'))
        top.addStretch()
        self.nav_buttons=[]
        self.pages=QStackedWidget()
        for i,(text,glyph) in enumerate([('屏幕编辑','\ue70f'),('方案库','\ue8a9'),('设备','\ue7f4'),('设置','\ue713')]):
            b=button(text,lambda _,index=i:self.show_page(index))
            b.setIcon(symbol(glyph))
            b.setCheckable(True)
            b.setObjectName('nav')
            self.nav_buttons.append(b)
            top.addWidget(b)
        top.addStretch()
        self.device_badge=caption('●  设备未连接','muted')
        top.addWidget(self.device_badge)
        self.connect_button=button('连接屏幕',self.connect_device)
        top.addWidget(self.connect_button)
        outer.addLayout(top)
        outer.addWidget(self.pages,1)
        self.build_editor()
        self.build_schemes()
        self.build_device()
        self.build_about()
        self.show_page(0)
        self.notice=label('预览仅供编辑，实际控制请在小屏上操作。',True)
        footer=QHBoxLayout()
        footer.addWidget(self.notice,1)
        self.startup_notice=button('',lambda:self.show_page(2))
        self.startup_notice.setStyleSheet('QPushButton {color:#efc17d; padding:1px 8px; min-height:16px}')
        footer.addWidget(self.startup_notice)
        self.refresh_login()
        footer.addWidget(caption('VK03   /   960 × 360','muted'))
        outer.addLayout(footer)

    def build_inspector(self,split):
        scroll=self.property_scroll=QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setMinimumWidth(290)
        scroll.setMaximumWidth(364)
        self.props=QWidget()
        self.props.setObjectName('props')
        stack=QVBoxLayout(self.props)
        stack.setContentsMargins(14,12,14,14)
        stack.setSpacing(10)
        self.style_picker=StylePicker()
        self.style_picker.currentIndexChanged.connect(self.change_widget_style)
        self.selection_name=caption('选择组件')
        self.selection_name.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        stack.addWidget(strip(self.selection_name,caption('属性','tag')))
        stack.addWidget(self.style_picker)
        self.empty_hint=label('在画布或左侧图层中选择一个组件，调整位置、外观和操作。',True)
        stack.addWidget(self.empty_hint)
        self.sections={}
        for key,name in [('layout','位置与尺寸'),('action','操作'),('wheel','轮盘快捷项'),
                         ('font','文字'),('surface','外观'),('icon','图标')]:
            self.sections[key]=Section(name)
            stack.addWidget(self.sections[key])
        self.fields={}
        for key,title,low,high in [('x','X',0,959),('y','Y',0,359),('w','宽',40,960),('h','高',32,360),('size','字号',10,80)]:
            box=NumericField()
            box.setRange(low,high)
            box.setAlignment(Qt.AlignCenter)
            box.setToolTip(title)
            box.editingFinished.connect(self.apply_properties)
            self.fields[key]=box
        pos=self.sections['layout']
        pos.add('X  ',self.fields['x'],'Y  ',self.fields['y'])
        pos.add('宽',self.fields['w'],'高',self.fields['h'])
        self.name_field=QLineEdit()
        self.name_field.setPlaceholderText('显示文字')
        self.name_field.editingFinished.connect(self.apply_properties)
        self.font_field=QFontComboBox()
        self.font_field.currentFontChanged.connect(lambda *_:self.apply_properties())
        self.color_button=button('',self.choose_text_color)
        self.color_button.setToolTip('文字颜色')
        self.fill_color_button=button('',self.choose_fill_color)
        self.fill_color_button.setToolTip('填充颜色')
        self.show_text=QCheckBox('显示文字')
        self.glow=QCheckBox('文字光晕')
        self.transparent=QCheckBox('透明底')
        for check in (self.show_text,self.glow,self.transparent):
            check.toggled.connect(self.apply_properties)
        font=self.sections['font']
        font.add(self.show_text,self.glow,None)
        font.add(self.name_field)
        font.add(self.font_field,self.fields['size'],self.color_button)
        self.fields['size'].setSuffix(' px')
        self.fields['size'].setFixedWidth(78)
        self.color_button.setFixedWidth(36)
        surface=self.sections['surface']
        self.fill_row=surface.add('填充颜色',self.fill_color_button)
        surface.add(self.transparent)
        self.alpha_rows={}
        for key,title,section in [('text_alpha','文字透明度',font),('opacity','底板透明度',surface),('icon_alpha','图片透明度',self.sections['icon'])]:
            box=QSlider(Qt.Horizontal)
            box.setRange(0,100)
            box.sliderReleased.connect(self.apply_properties)
            box.actionTriggered.connect(lambda *_ ,field=box: self.slider_change(field))
            self.fields[key]=box
            value=caption('0%','muted')
            value.setFixedWidth(37)
            value.setAlignment(Qt.AlignRight|Qt.AlignVCenter)
            box.valueChanged.connect(lambda n,l=value:l.setText(f'{n}%'))
            self.alpha_rows[key]=section.add(title,box,value)
        self.target=QLineEdit()
        self.target.setPlaceholderText('程序、文件夹或网址')
        self.target.editingFinished.connect(self.apply_properties)
        self.setup_tools()
        stack.addWidget(self.reuse)
        stack.addStretch()
        for child in self.props.findChildren(QWidget):
            if isinstance(child.parentWidget(),(QComboBox,QSpinBox)):continue
            if isinstance(child,(QPushButton,QLineEdit,QComboBox,QSpinBox)) and child.maximumWidth()>100:
                child.setMinimumWidth(0)
                child.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
                if isinstance(child,QComboBox):
                    child.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
                    child.setMinimumContentsLength(3)
        self.props.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        scroll.setWidget(self.props)
        split.addWidget(scroll)
        split.setHandleWidth(10)
        split.setChildrenCollapsible(False)
        split.setSizes([206,820,318])
        for i,n in enumerate([0,1,0]):
            split.setStretchFactor(i,n)

    def slider_change(self,field):
        if not field.isSliderDown():
            field.setValue(field.sliderPosition())
            self.apply_properties()

