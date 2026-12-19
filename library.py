"""Separate layouts. The legacy 0.2.x scene stays untouched for rollback."""
import copy
import os
import re
import uuid
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import QSize, Qt, QRectF
from PySide6.QtGui import QPixmap, QPainter, QIcon, QImageReader
from PySide6.QtWidgets import (QAbstractItemView, QHBoxLayout, QInputDialog, QListWidget,
                               QListWidgetItem, QMessageBox, QVBoxLayout, QWidget)
from canvas import PanelScene, WidgetItem
from wheel_menu import wheel_members
from model import document, load, save
from projects import import_bundle


class LayoutStore:
    def __init__(self, data):
        self.root = data / 'layouts'
        self.root.mkdir(exist_ok=True)
        self.marker = self.root / 'active.txt'
        self.legacy = data / 'scene.json'

    def current(self):
        if self.marker.exists():
            key = self.marker.read_text(encoding='ascii').strip()
            if not re.fullmatch(r'[0-9a-f]{32}', key):
                raise ValueError('方案索引无效')
            path = self.root / (key + '.json')
            if not path.is_file():
                raise ValueError('找不到当前方案，请从方案库另选')
            return path
        doc = load(self.legacy) if self.legacy.exists() else document()
        path = self.add(doc)
        self.activate(path)
        return path

    def activate(self, path):
        if path.parent != self.root or not re.fullmatch(r'[0-9a-f]{32}\.json',path.name):
            raise ValueError('方案路径无效')
        load(path)
        tmp = self.marker.with_suffix('.tmp')
        tmp.write_text(path.stem, encoding='ascii')
        os.replace(tmp, self.marker)

    def entries(self):
        for path in sorted(self.root.glob('*.json'), key=lambda p:p.stat().st_mtime, reverse=True):
            if not re.fullmatch(r'[0-9a-f]{32}\.json',path.name):
                continue
            try:
                yield path, load(path)
            except (OSError,ValueError,TypeError):
                yield path, None

    def add(self, doc, name=None):
        doc = copy.deepcopy(doc)
        base = (name or doc['name']).strip()[:64] or '未命名方案'
        names = {d['name'] for _, d in self.entries() if d}
        title, index = base, 2
        while title in names:
            title = f'{base} ({index})'
            index += 1
        doc['name'] = title
        path = self.root / (uuid.uuid4().hex + '.json')
        save(path,doc)
        return path


def thumbnail(doc, values):
    host = SimpleNamespace(wheel_hidden=wheel_members(doc),doc=doc, values=values, images={}, touch_active=None,
                           collapsed=False, animation_time=0, music_controls=lambda v:True)
    scene = PanelScene(host)
    scene.exporting = True
    media = Path(doc['media'])
    if media.suffix.lower() in {'.webp','.png','.jpg','.jpeg','.bmp','.gif'} and media.is_file():
        reader = QImageReader(str(media))
        if reader.size().isValid():
            reader.setScaledSize(reader.size().scaled(960,360,Qt.KeepAspectRatio))
            scene.frame = reader.read()
    if not doc['background_only']:
        for v in doc['widgets']:
            if v['icon']:
                host.images[v['icon']] = QPixmap(v['icon'])
            scene.addItem(WidgetItem(v, host))
    pix = QPixmap(384,144)
    painter = QPainter(pix)
    try:
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        scene.render(painter,QRectF(0,0,384,144),scene.sceneRect())
    finally:
        painter.end()
        scene.clear()
    return QIcon(pix)


class LibraryMixin:
    def build_schemes(self):
        from app_widgets import button, label
        page = QWidget()
        layout = QVBoxLayout(page)
        title = label('我的方案')
        title.setObjectName('heading')
        row = QHBoxLayout()
        row.addWidget(title)
        row.addStretch()
        row.addWidget(button('导入 .vk03', self.import_scene, True))
        row.addWidget(button('导出所选方案', lambda:self.export_scene(self.library_path())))
        layout.addLayout(row)
        layout.addWidget(label('双击打开方案。导入会生成独立副本，快捷目标需逐项确认。视频缩略图仅展示组件布局。',True))
        self.library_list = QListWidget()
        self.library_list.setIconSize(QSize(192,72))
        self.library_list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.library_list.itemDoubleClicked.connect(lambda *_: self.library_action('open'))
        layout.addWidget(self.library_list,1)
        row = QHBoxLayout()
        for text, key in [('打开方案','open'),('复制','copy'),('重命名','rename'),('删除','remove')]:
            row.addWidget(button(text,lambda _,k=key:self.library_action(k),key=='open'))
        row.addStretch()
        layout.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(label('从模板新建'))
        for text in ('轮盘快捷','影音快捷','日常控制','轻量监控','纯背景'):
            row.addWidget(button('＋ '+text, lambda _,t=text:self.use_template(t)))
        row.addStretch()
        layout.addLayout(row)
        self.pages.addWidget(page)

    def refresh_library(self, selected=None):
        self.library_list.clear()
        for path, stored in self.store.entries():
            doc = self.doc if path == self.config else stored
            item = QListWidgetItem()
            if doc:
                tag = '正在使用   ·   ' if path == self.config else ''
                item.setText(f"{doc['name']}\n{tag}{len(doc['widgets'])} 个组件   ·   {doc['fps']} FPS")
                item.setIcon(thumbnail(doc, self.values))
            else:
                item.setText('方案文件损坏，原文件已保留')
            item.setData(Qt.UserRole, str(path))
            self.library_list.addItem(item)
            if path == (selected or self.config):
                self.library_list.setCurrentItem(item)

    def library_path(self):
        item = self.library_list.currentItem()
        return Path(item.data(Qt.UserRole)) if item else self.config

    def switch_layout(self, path):
        if path != self.config:
            self.crop_save.stop()
            self.autosave.stop()
            if not self.load_error and not self.save_doc():
                return
            doc = load(path)
            self.store.activate(path)
            self.config, self.doc, self.load_error = path, doc, ''
            self.history, self.future = [copy.deepcopy(doc)], []
            self.power_armed = self.touch_active = self.screen_message = None
            self.collapsed = False
            self.volume_pending = None
            self.rebuild()
            self.load_media()
            self.frame_timer.setInterval(round(1000/doc['fps']))
        self.show_page(0)
        self.message('当前方案 · ' + self.doc['name'])

    def library_action(self, action):
        path = self.library_path()
        try:
            if action == 'open':
                self.switch_layout(path)
                return
            if action == 'remove':
                if path == self.config:
                    self.message('请先切换到其他方案，再删除此方案。')
                    return
                if QMessageBox.question(self,'移出方案库','将所选方案移到本地回收目录？素材会保留。') == QMessageBox.Yes:
                    trash = self.store.root / 'trash'
                    trash.mkdir(exist_ok=True)
                    path.rename(trash / path.name)
                    self.refresh_library()
                return
            doc = self.doc if path == self.config else load(path)
            if action == 'copy':
                path = self.store.add(doc, doc['name'] + ' 副本')
            if action == 'rename':
                name, ok = QInputDialog.getText(self,'重命名','方案名称',text=doc['name'])
                if not ok or not name.strip():
                    return
                name = name.strip()[:64]
                if any(p != path and d and d['name'] == name for p,d in self.store.entries()):
                    raise ValueError('名称已使用，请换一个名称。')
                save(path,dict(doc,name=name))
                if path == self.config:
                    for entry in [self.doc, *self.history, *self.future]:
                        entry['name'] = name
                    self.layout_name.setText(name)
            self.refresh_library(path)
        except (OSError, ValueError) as exc:
            self.message('操作失败：'+str(exc))

    def use_template(self, name):
        try:
            self.switch_layout(self.store.add(document(name)))
        except (OSError, ValueError) as exc:
            self.message('新建失败：'+str(exc))

    def import_as_new(self, source):
        doc = import_bundle(source,self.data)
        new = self.store.add(doc)
        self.show_page(1,new)
        self.message('已导入为独立方案，双击打开。当前布局没有改变。')
        return new

