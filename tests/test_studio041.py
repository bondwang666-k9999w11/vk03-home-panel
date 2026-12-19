import os
import sys
import tempfile
import unittest
from pathlib import Path
os.environ['QT_QPA_PLATFORM']='offscreen'
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app import QApplication, Studio, STYLE
from playback import WindowPlayback

APP=QApplication.instance() or QApplication([])
APP.setStyle('Fusion')
APP.setStyleSheet(STYLE)
TRACK=dict(status='Window',source='cloudmusic',title='Sample - Artist',playing=True,audio=2)

class ServiceTests(unittest.TestCase):
    def test_debounce_and_new_track(self):
        state=WindowPlayback()
        self.assertTrue(state.observe(TRACK,0)['playing'])
        quiet=dict(TRACK,playing=False,audio=1)
        self.assertTrue(state.observe(quiet,1)['playing'])
        self.assertFalse(state.observe(quiet,2)['playing'])
        self.assertTrue(state.accept_toggle(2.1))
        self.assertTrue(state.observe(quiet,2.5)['playing'])
        self.assertFalse(state.observe(dict(quiet,title='Changed - Test'),2.6)['playing'])
        self.assertTrue(state.observe(TRACK,3)['playing'])

class PanelTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.w=Studio(self.tmp.name,False)
        self.w.poll.stop()
        self.w.frame_timer.stop()
        self.w.use_template('轮盘快捷')
        self.w.receive_state({'media':TRACK})
        self.v=self.w.doc['widgets'][0]
        self.w.execute_widget(self.v,.87,.17)

    def tearDown(self):
        self.w.quitting=True
        self.w.autosave.stop()
        self.w.tray.hide()
        self.w.close()
        self.w.deleteLater()
        APP.processEvents()
        self.tmp.cleanup()

    def test_icon_is_pause_or_play(self):
        def symbol():
            frame=self.w.render_frame()
            x,y=self.v['x']+135,self.v['y']+99
            return tuple(frame.pixelColor(x+d,y).green()>160 for d in (-5,0,5))
        self.assertEqual(symbol(),(False,True,False))
        self.w.receive_state({'window_toggle':'cloudmusic'})
        self.assertEqual(symbol(),(False,False,False))
        self.w.receive_state({'media':TRACK})
        self.assertEqual(symbol(),(False,False,False))
        self.w.receive_state({'window_toggle':'cloudmusic'})
        self.assertEqual(symbol(),(False,True,False))
