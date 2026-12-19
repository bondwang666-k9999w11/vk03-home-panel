import os
import sys
import tempfile
import unittest
from pathlib import Path
from copy import deepcopy

os.environ['QT_QPA_PLATFORM']='offscreen'
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from app import QApplication, Studio
from model import widget, widget_style, validate, load, document, TYPES
from projects import export_bundle, import_bundle

APP=QApplication.instance() or QApplication([])


class MixedStyles(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.w=w=Studio(self.tmp.name,False)
        w.frame_timer.stop()
        w.poll.stop()
        w.values.update(volume=64,memory=60,upload=2100000,download=2100000)
        w.doc=dict(document('纯背景'),panel_style='flat',widgets=[
            widget('volume',0,0),widget('volume',300,0),widget('memory_ball',600,0)])
        w.history=[deepcopy(w.doc)]
        w.rebuild()

    def tearDown(self):
        self.w.quitting=True
        self.w.autosave.stop()
        self.w.tray.hide()
        self.w.close()
        self.w.deleteLater()
        APP.processEvents()
        self.tmp.cleanup()

    def test_choose_by_mouse_and_keep_other_instances(self):
        w=self.w
        w.resize(1120,720)
        w.show()
        QTest.qWait(20)
        menu=w.style_picker
        self.assertFalse(menu.isVisible())
        before=w.render_frame().copy()
        w.layers.setCurrentRow(0)
        self.assertTrue(menu.isVisible())
        QTest.mouseClick(menu,Qt.LeftButton)
        QTest.qWait(30)
        view=menu.view()
        self.assertTrue(view.isVisible())
        pos=view.visualRect(view.model().index(menu.findData('classic'),0)).center()
        QTest.mouseMove(view.viewport(),pos)
        QTest.qWait(APP.doubleClickInterval()+10)
        QTest.mouseClick(view.viewport(),Qt.LeftButton,pos=pos)
        QTest.qWait(120)
        self.assertEqual(menu.currentData(),'classic')
        after=w.render_frame()
        self.assertNotEqual(before.copy(0,0,270,64),after.copy(0,0,270,64))
        self.assertEqual(before.copy(270,0,690,360),after.copy(270,0,690,360))
        w.layers.setCurrentRow(1)
        self.assertEqual(menu.currentData(),'flat')
        w.layers.setCurrentRow(2)
        menu.setCurrentIndex(menu.findData('relief'))
        self.assertTrue(w.save_doc())
        doc=load(w.config)
        bundle=Path(self.tmp.name)/'mixed.vk03'
        export_bundle(bundle,doc)
        for d in [doc,import_bundle(bundle,self.tmp.name)]:
            self.assertEqual([widget_style(d,v) for v in d['widgets']],['classic','flat','relief'])
        w.undo()
        self.assertEqual(menu.currentData(),'flat')
        w.redo()
        self.assertEqual(menu.currentData(),'relief')

    def test_every_kind_has_distinct_previews(self):
        w=self.w
        w.doc['widgets']=[widget(kind,0,0) for kind in TYPES]
        w.rebuild()
        for i,kind in enumerate(TYPES):
            w.layers.setCurrentRow(i)
            with self.subTest(kind=kind):
                a,b,c=w.style_picker.samples.values()
                self.assertTrue(a!=b and b!=c and a!=c)
                self.assertEqual(w.style_picker.widget_id,w.doc['widgets'][i]['id'])

    def test_network_heading_stays_fixed(self):
        w=self.w
        for style in ('flat','classic','relief'):
            w.doc['widgets']=[dict(widget(k,i*250,0),widget_style=style,size=12)
                              for i,k in enumerate(('upload','download'))]
            w.rebuild()
            first=w.render_frame().copy()
            for v in w.doc['widgets']:
                v['size']=27
            second=w.render_frame()
            for x in [0,250]:
                self.assertEqual(first.copy(x,0,204,24),second.copy(x,0,204,24))
                self.assertNotEqual(first.copy(x,26,204,48),second.copy(x,26,204,48))
            self.assertNotEqual(first.copy(0,0,27,24),first.copy(250,0,27,24))
            w.layers.setCurrentRow(0)
            w.reuse_style()
            self.assertEqual(w.doc['widgets'][1]['widget_style'],style)

    def test_hidden_and_invalid(self):
        w=self.w
        w.doc['widgets']=[]
        w.rebuild()
        empty=w.render_frame().copy()
        for key in ('show_text','text_alpha'):
            w.doc['widgets']=[dict(widget('upload',0,0),**{key:False if key=='show_text' else 0})]
            w.rebuild()
            self.assertEqual(empty,w.render_frame())
        for invalid in [True,'bad',{},None]:
            w.doc['widgets'][0]['widget_style']=invalid
            with self.assertRaises(ValueError):
                validate(w.doc)

