import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
os.environ['QT_QPA_PLATFORM']='offscreen'
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6.QtWidgets import QLabel,QPushButton,QCheckBox
from app import QApplication,Studio,STYLE
from playback import track
from preferences import load_options

APP=QApplication.instance() or QApplication([])
APP.setStyle('Fusion')
APP.setStyleSheet(STYLE)


class ArtistTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.options=Path(self.tmp.name)/'options.json'
        self.options.write_text(json.dumps(dict(lyrics_online=True,netease_lyrics=True,
            player='netease',auto_connect=True,auto_reconnect=False,sleep_off=True)))
        self.w=Studio(self.tmp.name,False)
        self.w.poll.stop()
        self.w.frame_timer.stop()
        self.w.use_template('轮盘快捷')
        self.v=self.w.doc['widgets'][0]

    def tearDown(self):
        self.w.quitting=True
        self.w.autosave.stop()
        self.w.tray.hide()
        self.w.close()
        self.w.deleteLater()
        APP.processEvents()
        self.tmp.cleanup()

    def show(self,**media):
        self.w.receive_state(dict(media=media,sources={}))
        return self.w.render_frame().copy(self.v['x'],self.v['y']+74,270,50)

    def test_window_and_session_metadata(self):
        for sep in (' - ',' – ',' — ',' | '):
            self.assertEqual(track(dict(status='Window',title='歌名'+sep+'歌手')),('歌名','歌手'))
        self.assertEqual(track(dict(title='A - B',artist='Artist')),('A - B','Artist'))
        self.assertEqual(track(dict(title='A - B',fallback='window',artist='C')),('A','C'))
        self.assertEqual(track(dict(title='Title',artist=None)),('Title',''))

    def test_same_artist_same_pixels_and_no_network(self):
        with patch('urllib.request.urlopen',side_effect=AssertionError) as network:
            first=self.show(status='Window',source='cloudmusic',title='歌名 - 示例歌手')
            self.assertEqual(first,self.show(status='Playing',title='不同歌曲',artist='示例歌手'))
            self.assertNotEqual(first,self.show(status='Playing',title='歌名',artist='其他歌手'))
            empty=self.show(status='Playing',title='歌名')
            self.assertNotEqual(first,empty)
            self.assertEqual(empty,self.show(status='Window',source='QQMusic',title='另一首'))
            network.assert_not_called()

    def test_controls_return_to_artist(self):
        artist=self.show(status='Window',source='cloudmusic',title='歌名 - 示例歌手')
        self.w.execute_widget(self.v,.87,.17)
        self.assertTrue(self.w.music_controls(self.v))
        self.assertNotEqual(artist,self.w.render_frame().copy(self.v['x'],self.v['y']+74,270,50))
        self.w.music_panel=(self.v['id'],time.monotonic()-1)
        self.assertEqual(artist,self.w.render_frame().copy(self.v['x'],self.v['y']+74,270,50))

    def test_settings_legacy_flags_ignored(self):
        self.w.show_page(3)
        text=' '.join(w.text() for t in (QLabel,QCheckBox,QPushButton) for w in self.w.findChildren(t))
        for token in ('歌词','LRCLIB','校准至此处','重新匹配'):
            self.assertNotIn(token,text)
        self.assertIn('播放器设置',text)
        self.assertEqual(self.w.player_choice.currentData(),'netease')
        self.w.change_options()
        self.assertEqual(json.loads(self.options.read_text()),dict(auto_connect=True,
                          auto_reconnect=False,sleep_off=True,player='netease'))
        self.assertEqual(load_options(self.tmp.name),json.loads(self.options.read_text()))

