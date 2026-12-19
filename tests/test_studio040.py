import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import MagicMock, patch
import sys
os.environ['QT_QPA_PLATFORM']='offscreen'
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app import Studio,QApplication,STYLE

APP=QApplication.instance() or QApplication([])
APP.setStyle('Fusion')
APP.setStyleSheet(STYLE)
WINDOW=dict(status='Window',title='Test song - Artist',source='cloudmusic')

class InteractionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.w=Studio(self.tmp.name,False)
        self.w.show()
        self.w.poll.stop()
        self.w.frame_timer.stop()
        self.w.bridge=MagicMock()
        self.w.use_template('轮盘快捷')
        self.widget=self.w.doc['widgets'][0]
        self.w.receive_state({'media':WINDOW})
        APP.processEvents()

    def tearDown(self):
        self.w.quitting=True
        self.w.autosave.stop()
        self.w.tray.hide()
        self.w.close()
        self.w.deleteLater()
        APP.processEvents()
        self.tmp.cleanup()

    def tap(self,x,y):
        v=self.widget
        for phase in ('down','up'):
            self.w.gesture(phase,v['x']+v['w']*x,v['y']+v['h']*y)

    def test_touch_toggle_and_safe_window_routing(self):
        self.tap(.5,.74)
        self.tap(.87,.18)
        self.w.bridge.post.assert_not_called()
        self.assertTrue(self.w.music_controls(self.widget))
        for i,name in enumerate(('previous','toggle','next')):
            self.tap((i+.5)/3,.78)
            self.w.bridge.post.assert_called_with('media.'+name,{'player':'auto','window':'cloudmusic'})
        self.tap(.87,.18)
        self.assertFalse(self.w.music_controls(self.widget))
        self.tap(.87,.18)
        self.w.music_panel=(self.widget['id'],time.monotonic()-1)
        self.tap(.5,.75)
        self.assertEqual(self.w.bridge.post.call_count,3)

    def test_smtc_and_library(self):
        self.w.receive_state({'media':dict(status='Playing',title='Another',position=18)})
        self.tap(.88,.18)
        self.tap(.5,.8)
        self.w.bridge.post.assert_called_once_with('media.toggle',{'player':'auto'})
        self.w.show_page(1)
        APP.processEvents()
        self.assertGreater(self.w.library_list.count(),0)
        self.assertFalse(self.w.library_list.item(0).icon().isNull())

    def test_compact_inspector(self):
        w=self.w
        w.resize(1120,720)
        for i in range(5):
            w.layers.setCurrentRow(i)
            APP.processEvents()
            APP.processEvents()
            self.assertEqual(w.property_scroll.horizontalScrollBar().maximum(),0)
            self.assertEqual(w.sections['wheel'].isVisible(),i==3)
            self.assertEqual(w.sections['icon'].isVisible(),i==4)
            self.assertEqual(w.target.isVisible(),i==4)
            self.assertTrue(w.fields['x'].isVisible())
            self.assertEqual(w.fields['x'].parent(),w.fields['y'].parent())
            self.assertEqual(w.font_field.parent(),w.color_button.parent())
            self.assertEqual(w.font_field.parent(),w.fields['size'].parent())
        w.layers.setCurrentRow(1)
        APP.processEvents()
        self.assertEqual(w.property_scroll.verticalScrollBar().maximum(),0)

