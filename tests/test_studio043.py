import os
import sys
import time
import tempfile
import unittest
from pathlib import Path

os.environ['QT_QPA_PLATFORM']='offscreen'
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6.QtGui import QColor, QPixmap
from app import QApplication, Studio
from model import document, widget

APP=QApplication.instance() or QApplication([])


class PanelArtTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.w=w=Studio(self.tmp.name,False)
        w.poll.stop()
        w.frame_timer.stop()
        w.doc=document('纯背景')
        w.doc['brightness']=100

    def tearDown(self):
        self.w.quitting=True
        self.w.autosave.stop()
        self.w.tray.hide()
        self.w.close()
        self.w.deleteLater()
        APP.processEvents()
        self.tmp.cleanup()

    def test_first_tap_ring_expires_without_second_tap(self):
        w=self.w
        for kind in ('shutdown','restart'):
            w.power_armed=None
            w.doc['widgets']=[v]=[widget(kind,20,20)]
            w.rebuild()
            def crop():
                return w.render_frame().copy(20,20,104,104)
            idle=crop()
            w.gesture('down',72,72)
            w.gesture('up',72,72)
            self.assertEqual(v['id'],w.power_armed[0])
            self.assertNotEqual(idle,crop())
            w.power_armed=(v['id'],time.monotonic()-3)
            w.screen_message=None
            self.assertEqual(idle,crop())

    def test_replacement_images_are_not_tinted(self):
        w=self.w
        w.doc['widgets']=[dict(widget(kind,x,20),icon='custom',show_text=False,
                                icon_alpha=1,icon_size=100)
                          for x,kind in zip((0,120,240),('shutdown','restart','shortcut'))]
        w.rebuild()
        img=QPixmap(80,50)
        img.fill(QColor('#cf518e'))
        w.images['custom']=img
        frame=w.render_frame()
        for x in (52,172,292):
            self.assertEqual(frame.pixelColor(x,72).name(),'#cf518e')

    def test_thumb_and_fill_in_both_orientations(self):
        w=self.w
        for vertical in (False,True):
            v=dict(widget('volume',0,0),vertical=vertical,fill_color='#28afcf',
                   w=64 if vertical else 270,h=270 if vertical else 64)
            w.doc['widgets']=[v]
            w.rebuild()
            for value in (0,50,100):
                w.values['volume']=value
                x,y=(32,233-max(7,min(183,round(190*value/100)))) if vertical else (
                    8+max(6,min(245,round(251*value/100))),44)
                w.touch_active=None
                self.assertGreater(w.render_frame().pixelColor(x,y).lightness(),210)
                w.touch_active={'id':v['id'],'kind':'volume'}
                self.assertEqual(w.render_frame().pixelColor(x,y).name(),'#28afcf')
                w.touch_active=None

    def test_hidden_water_text_has_no_shadow(self):
        w=self.w
        w.doc['widgets']=[v]=[dict(widget('memory_ball',0,0),show_text=False,color='#ffffff')]
        w.values.update(memory=50,memory_used=16,memory_total=32)
        w.animation_time=1.3
        w.rebuild()
        a=w.render_frame().copy()
        v['color']='#111111'
        self.assertEqual(a,w.render_frame())
        w.animation_time=2.4
        self.assertNotEqual(a,w.render_frame())

