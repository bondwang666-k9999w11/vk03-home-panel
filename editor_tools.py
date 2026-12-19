import uuid
from pathlib import Path
from PySide6.QtCore import Qt, QFileInfo, QSize
from PySide6.QtWidgets import (QFileIconProvider, QComboBox, QSpinBox, QCheckBox, QHBoxLayout,
                                QFormLayout, QSlider, QWidget, QMessageBox)
from app_widgets import button, label
from model import NETWORK, UNITS, EXTRA_SENSORS, MONITOR_TYPES, MEMORY_TYPES

BUTTONS = {'shortcut','shutdown','restart'}
SLIDERS = {'volume','brightness'}


class EditorTools:
    def setup_tools(self):
        from PySide6.QtWidgets import QGridLayout
        from studio_ui import NumericField
        pos=self.sections['layout']
        self.align_box=QComboBox()
        self.align_row=pos.add('对齐',self.align_box)
        for text,key in [('左对齐','left'),('居中','center'),('右对齐','right')]:
            self.align_box.addItem(text,key)
        self.align_box.activated.connect(lambda *_:self.extra_change('align',self.align_box.currentData()))
        self.orientation=QComboBox()
        self.orientation_row=pos.add('方向',self.orientation)
        self.orientation.addItems(['横向','竖向'])
        self.orientation.activated.connect(self.change_orientation)
        self.net_unit=QComboBox()
        self.unit_row=pos.add('单位',self.net_unit)
        self.net_unit.addItems(UNITS)
        self.net_unit.activated.connect(lambda *_:self.extra_change('unit',self.net_unit.currentText()))
        action=self.sections['action']
        action.add(self.target)
        self.unlock=action.add(button('确认并启用导入的目标',self.unlock_target))
        self.browse=action.add(button('选择程序',self.choose_target),button('文件夹',self.choose_folder))
        self.group_box=action.add(QCheckBox('跟随快捷栏开关'))
        self.group_box.clicked.connect(lambda b:self.extra_change('in_drawer',b))
        self.drawer_hint=action.add(label('轻触展开或收起关联的快捷方式。',True))
        self.to_wheel=action.add(button('改为长按轮盘',lambda:self.configure_wheel('wheel')))
        self.music_hint=action.add(label('轻触音乐卡片右上角的声波按钮可切歌或暂停，6 秒后恢复显示歌手。',True))
        self.to_music=action.add(button('播放器设置',lambda:self.show_page(3)))
        wheel=self.sections['wheel']
        preview=wheel.add(button('按住预览轮盘'))
        preview.pressed.connect(lambda:self.wheel_preview(True))
        preview.released.connect(lambda:self.wheel_preview(False))
        self.wheel_hide=wheel.add(QCheckBox('仅在轮盘中显示这些快捷方式'))
        self.wheel_hide.clicked.connect(lambda b:self.extra_change('wheel_only',b))
        self.wheel_boxes=[]
        cells=QWidget()
        cells.setObjectName('plain')
        grid=QGridLayout(cells)
        grid.setContentsMargins(0,0,0,0)
        for i in range(8):
            box=QComboBox()
            box.setToolTip(f'顺时针第 {i+1} 项 · 选择已用项可交换位置')
            box.activated.connect(lambda _,b=box,index=i:self.change_slot(index,b.currentData()))
            self.wheel_boxes.append(box)
            grid.addWidget(box,i//2,i%2)
        wheel.add(cells)
        wheel.add(label('顺时针排列，在左侧图层中编辑快捷项。',True))
        wheel.add(button('＋ 添加快捷项',self.add_wheel_entry),button('按快捷栏填入',lambda:self.configure_wheel('wheel')))
        wheel.add(button('改回点击式开关',lambda:self.configure_wheel('drawer')))
        icons=self.sections['icon']
        self.icon_size=NumericField()
        self.icon_size.setRange(10,100)
        self.icon_size.setSuffix(' %')
        self.icon_size.editingFinished.connect(lambda:self.extra_change('icon_size',self.icon_size.value()))
        icons.add('图标大小',self.icon_size)
        icons.add(button('选择图片',self.choose_icon),button('移除图片',self.clear_icon))
        self.extract_button=icons.add(button('从程序提取图标',self.extract_selected))
        self.reuse=button('样式套用到同类组件',self.reuse_style)

    def show_tools(self,v):
        kind=v['type'] if v else ''
        monitor=MONITOR_TYPES|set(EXTRA_SENSORS)|NETWORK
        if getattr(self,'last_selection',None)!=(v or {}).get('id'):
            self.property_scroll.verticalScrollBar().setValue(0)
        self.last_selection=(v or {}).get('id')
        self.empty_hint.setVisible(not v)
        self.sections['layout'].setVisible(bool(v))
        self.sections['font'].setVisible(bool(v))
        self.sections['surface'].setVisible(bool(v))
        self.sections['action'].setVisible(kind in ('shortcut','drawer','music'))
        self.sections['wheel'].setVisible(kind=='wheel')
        self.sections['icon'].setVisible(kind in BUTTONS)
        self.reuse.setVisible(kind in BUTTONS|monitor)
        if not v:return
        self.align_row.setVisible(kind=='clock')
        self.unit_row.setVisible(kind in NETWORK)
        self.fields['size'].setToolTip('网速数值字号 · 标题固定为 15 px' if kind in NETWORK else '字号')
        self.orientation_row.setVisible(kind in SLIDERS)
        for field in (self.group_box,self.browse,self.extract_button,self.target):
            field.setVisible(kind=='shortcut')
        self.unlock.setVisible(kind=='shortcut' and v.get('target_locked',False))
        for field in (self.music_hint,self.to_music):field.setVisible(kind=='music')
        for field in (self.drawer_hint,self.to_wheel):field.setVisible(kind=='drawer')
        self.glow.setVisible(kind in monitor)
        self.fill_row.setVisible(kind in SLIDERS|MEMORY_TYPES|{'wheel'})
        self.transparent.setVisible(kind!='wheel')
        self.alpha_rows['opacity'].setVisible(kind=='wheel' or not v['transparent'])
        self.name_field.setVisible(kind not in ('music','clock','wheel'))
        self.show_text.setVisible(kind!='wheel')
        self.alpha_rows['text_alpha'].setVisible(kind!='wheel')
        for field in (self.fields['size'],self.color_button):field.setVisible(kind!='wheel')
        if kind=='wheel':
            choices=[item for item in self.doc['widgets'] if item['type']=='shortcut']
            self.wheel_hide.setChecked(v['wheel_only'])
            for i,box in enumerate(self.wheel_boxes):
                box.clear()
                box.addItem(f'{i+1}  ·  空',None)
                for index,item in enumerate(choices):
                    mark=' · 锁定' if item['target_locked'] else ' · 未设置' if not item['target'] else ''
                    box.addItem(f"{i+1}  ·  {item['name']}{mark}",item['id'])
                box.setCurrentIndex(box.findData(v['slots'][i]) if i<len(v['slots']) else 0)
        self.align_box.setCurrentIndex(self.align_box.findData(v.get('align','center')))
        self.net_unit.setCurrentText(v.get('unit','自动'))
        self.orientation.setCurrentIndex(int(v.get('vertical',False)))
        self.group_box.setChecked(v.get('in_drawer',True))
        self.icon_size.setValue(v.get('icon_size',100))
        self.glow.setEnabled(True)

    def change_orientation(self,index):
        v = self.selected()
        if v and v['type'] in SLIDERS and v['vertical'] != bool(index):
            v['w'],v['h'] = max(40,v['h']),min(360,v['w'])
            v['x'] = min(v['x'],960-v['w'])
            v['y'] = min(v['y'],360-v['h'])
            self.extra_change('vertical',bool(index))

    def extra_change(self,key,value):
        v = self.selected()
        if not self.rebuilding and v and key in v and v[key]!=value:
            v[key]=value
            self.commit(True,v['id'])

    def unlock_target(self):
        v = self.selected()
        if not v or v['type']!='shortcut':
            return
        if QMessageBox.question(self,'确认快捷目标','仅启用可信目标。触摸将打开以下内容：\n'+v['target'],
                                QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes:
            self.extra_change('target_locked',False)

    def extract_selected(self):
        v = self.selected()
        if v and self.extract_icon(v):
            self.commit(True,v['id'])
        else:
            self.message('请选择本机可用的 EXE 或快捷方式。')

    def extract_icon(self,v):
        path = Path(v['target'])
        if (v.get('target_locked') or path.suffix.lower() not in ('.exe','.lnk') or
                not path.is_absolute() or str(path).startswith('\\\\') or not path.is_file()):
            return False
        try:
            icon=QFileIconProvider().icon(QFileInfo(str(path)))
            pix=icon.pixmap(QSize(256,256))
            folder=self.data/'assets'
            folder.mkdir(exist_ok=True)
            file=folder/(uuid.uuid4().hex+'.png')
            if not pix.isNull() and pix.save(str(file)):
                v.update(icon=str(file),auto_icon=True)
                if v['icon_size']==100:
                    v['icon_size']=56
                return True
        except OSError:
            pass
        return False

    def setup_crop(self,layout):
        row=QHBoxLayout()
        self.crop_button=button('缩放与裁剪',self.toggle_crop)
        self.crop_button.setCheckable(True)
        row.addWidget(self.crop_button)
        self.guides=QCheckBox('对齐参考线')
        self.guides.setChecked(True)
        row.addWidget(self.guides)
        row.addWidget(self.pure)
        row.addStretch()
        layout.addLayout(row)
        self.crop_controls=QWidget()
        form=QFormLayout(self.crop_controls)
        form.setContentsMargins(0,0,0,0)
        self.crop_fields={}
        for key,text,lo,hi in [('zoom','缩放',25,400),('pan_x','水平',-100,100),('pan_y','垂直',-100,100)]:
            slider=QSlider(Qt.Horizontal)
            slider.setRange(lo,hi)
            number=QSpinBox()
            number.setRange(lo,hi)
            number.setSuffix('%')
            slider.valueChanged.connect(number.setValue)
            number.valueChanged.connect(slider.setValue)
            number.valueChanged.connect(lambda n,k=key:self.update_crop(k,n))
            slider.sliderReleased.connect(self.finish_crop)
            slider.actionTriggered.connect(lambda *_:self.crop_save.start(250))
            number.editingFinished.connect(self.finish_crop)
            self.crop_fields[key]=(slider,number)
            row=QHBoxLayout()
            row.addWidget(slider,1)
            row.addWidget(number)
            form.addRow(text,row)
        from PySide6.QtCore import QTimer
        self.crop_save=QTimer(self)
        self.crop_save.setSingleShot(True)
        self.crop_save.timeout.connect(self.finish_crop)
        form.addRow(button('重置取景',self.reset_crop))
        layout.addWidget(self.crop_controls)
        self.crop_controls.hide()

    def toggle_crop(self,shown):
        self.crop_controls.setVisible(shown)
        self.view.fit()

    def sync_crop(self):
        for key,(_,number) in self.crop_fields.items():
            number.setValue(self.doc[key])

    def update_crop(self,key,value):
        if not self.rebuilding:
            self.doc[key]=value
            self.scene.update()
            self.crop_save.start(350)

    def finish_crop(self):
        self.crop_save.stop()
        if not self.rebuilding and self.history[-1]!=self.doc:
            self.commit()

    def reset_crop(self):
        self.doc.update(zoom=100,pan_x=0,pan_y=0)
        self.sync_crop()
        self.finish_crop()
        self.scene.update()

