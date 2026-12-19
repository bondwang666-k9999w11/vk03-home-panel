import copy
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ['QT_QPA_PLATFORM']='offscreen'
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6.QtGui import QColor, QPixmap
from app import QApplication, Studio
from model import document, widget, validate, load
from library import thumbnail
from projects import export_bundle, import_bundle

APP=QApplication.instance() or QApplication([])


class PanelStyleTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.w=w=Studio(self.tmp.name,False)
        w.poll.stop()
        w.frame_timer.stop()
        w.values.update(volume=73,memory=61,memory_used=19.5,memory_total=32)
        w.animation_time=1.3

    def tearDown(self):
        self.w.quitting=True
        self.w.autosave.stop()
        self.w.tray.hide()
        self.w.close()
        self.w.deleteLater()
        APP.processEvents()
        self.tmp.cleanup()

    def test_legacy_and_invalid(self):
        d=document()
        self.assertNotIn('panel_style',validate(d))
        self.w.layers.setCurrentRow(1)
        self.assertEqual(self.w.style_picker.currentData(),'relief')
        for style in ['other',False,{},None]:
            with self.assertRaises(ValueError):
                validate(dict(d,panel_style=style))

    def test_live_switch_and_undo(self):
        w=self.w
        w.layers.setCurrentRow(1)
        key=w.selected()['id']
        w.doc['widgets'][1]['fill_color']='#f93890'
        w.commit()
        before=copy.deepcopy(w.doc)
        original=w.render_frame().copy(32,180,270,64)
        w.style_picker.setCurrentIndex(w.style_picker.findData('flat'))
        self.assertFalse(w.style_picker.currentData()=='relief')
        self.assertTrue(w.style_picker.currentData()=='flat')
        self.assertEqual(key,w.selected()['id'])
        expected=copy.deepcopy(before)
        expected['widgets'][1]['widget_style']='flat'
        self.assertEqual(w.doc,expected)
        self.assertTrue(w.autosave.isActive())
        flat=w.render_frame().copy(32,180,270,64)
        self.assertNotEqual(original,flat)
        self.assertEqual(flat.pixelColor(35,44).name(),'#f93890')
        w.style_picker.setCurrentIndex(w.style_picker.findData('flat'))
        w.undo()
        self.assertEqual(w.doc,before)
        self.assertTrue(w.style_picker.currentData()=='relief')
        self.assertEqual(w.render_frame().copy(32,180,270,64),original)
        w.redo()
        self.assertTrue(w.style_picker.currentData()=='flat')
        self.assertEqual(w.render_frame().copy(32,180,270,64),flat)
        w.style_picker.setCurrentIndex(w.style_picker.findData('relief'))
        self.assertEqual(w.doc,before)

    def test_style_is_per_layout_and_portable(self):
        w=self.w
        current=w.config
        w.layers.setCurrentRow(1)
        old=copy.deepcopy(w.doc)
        w.style_picker.setCurrentIndex(w.style_picker.findData('flat'))
        w.use_template('影音快捷')
        w.layers.setCurrentRow(5)
        self.assertTrue(w.style_picker.currentData()=='relief')
        self.assertEqual(load(current)['widgets'][1]['widget_style'],'flat')
        w.switch_layout(current)
        w.layers.setCurrentRow(1)
        self.assertTrue(w.style_picker.currentData()=='flat')
        bundle=Path(self.tmp.name)/'demo.vk03'
        export_bundle(bundle,w.doc)
        self.assertEqual(import_bundle(bundle,self.tmp.name)['widgets'][1]['widget_style'],'flat')
        self.assertEqual(load(w.store.add(w.doc))['widgets'][1]['widget_style'],'flat')
        a=thumbnail(w.doc,w.values).pixmap(384,144).toImage()
        b=thumbnail(old,w.values).pixmap(384,144).toImage()
        self.assertNotEqual(a,b)

    def test_custom_icons_music_and_wheel_unaffected(self):
        w=self.w
        w.use_template('轮盘快捷')
        w.doc['widgets']=[v for v in w.doc['widgets'] if v['type'] not in ('volume','clock')]
        w.doc['widgets'].append(dict(widget('shortcut',770,50),icon='custom',icon_alpha=.5,in_drawer=False))
        w.rebuild()
        pix=QPixmap(50,60)
        pix.fill(QColor('#ee9944'))
        w.images['custom']=pix
        w.layers.setCurrentRow(len(w.doc['widgets'])-1)
        before=w.render_frame().copy()
        w.style_picker.setCurrentIndex(w.style_picker.findData('flat'))
        self.assertEqual(w.render_frame(),before)

    def test_flat_water_and_slider_extremes(self):
        w=self.w
        w.doc['widgets']=[widget('memory_ball',0,0),dict(widget('volume',200,30),vertical=True,w=64,h=270)]
        w.rebuild()
        for i in (0,1):
            w.layers.setCurrentRow(i)
            w.style_picker.setCurrentIndex(w.style_picker.findData('flat'))
        for level in (0,50,100):
            w.values.update(memory=level,volume=level)
            a=w.render_frame().copy()
            w.animation_time+=2
            self.assertEqual(a==w.render_frame(),level!=50)
            y=30+233-max(7,min(183,round(190*level/100)))
            self.assertEqual(a.pixelColor(232,y).name(),w.doc['widgets'][1]['fill_color'])

    def test_flat_power_confirmation_ring(self):
        w=self.w
        w.doc['widgets']=[widget('shutdown',0,0),widget('restart',200,0)]
        w.rebuild()
        for i in (0,1):
            w.layers.setCurrentRow(i)
            w.style_picker.setCurrentIndex(w.style_picker.findData('flat'))
        for x in (0,200):
            w.power_armed=w.screen_message=None
            before=w.render_frame().copy(x,0,104,104)
            w.gesture('down',x+52,50)
            w.gesture('up',x+52,50)
            self.assertIsNotNone(w.power_armed)
            self.assertNotEqual(before,w.render_frame().copy(x,0,104,104))

