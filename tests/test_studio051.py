"""Offline checks only. Do not open a real screen, register a login or request UAC."""
import os,sys,tempfile,unittest,json
from pathlib import Path
from unittest.mock import patch
os.environ['QT_QPA_PLATFORM']='offscreen'
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app import Studio,QApplication,QSystemTrayIcon
from device import encode_frame,touch_point
from preferences import load_options
from PySide6.QtGui import QImage,QColor
from PySide6.QtCore import QEvent

APP=QApplication.instance() or QApplication([])


class Direction(unittest.TestCase):
    def test_pixels_and_touch_use_same_transform(self):
        image=QImage(960,360,QImage.Format_RGB888)
        image.fill(0)
        points=[(0,0),(959,0),(0,359),(959,359),(367,101)]
        for i,(x,y) in enumerate(points):
            image.setPixelColor(x,y,QColor(i+1,43,97))
        for rotated in [False,True]:
            frame=encode_frame(image,rotated)
            for i,(x,y) in enumerate(points):
                px,py=(y,959-x) if rotated else (359-y,x)
                pos=8+(py*360+px)*3
                self.assertEqual(frame[pos:pos+3],bytes([97,43,i+1]))
                packet=b'\0\1\0'+round(px*4095/359).to_bytes(2,'little')+round(py*4095/959).to_bytes(2,'little')
                phase,(tx,ty)=touch_point(packet,rotated)
                self.assertEqual(phase,'contact')
                self.assertAlmostEqual(x,tx,delta=.13)
                self.assertAlmostEqual(y,ty,delta=.13)

    def test_invalid_touch_and_release(self):
        self.assertEqual(touch_point(bytes(7),True),('up',None))
        self.assertIsNone(touch_point(bytes([0,1,0,0,16,0,0]),True))

class Preferences(unittest.TestCase):
    def setUp(self):
        self.tmp=self.enterContext(tempfile.TemporaryDirectory())
        self.uac=self.enterContext(patch('sensor_access.request_uac'))
        self.enterContext(patch('app.is_admin',return_value=False))
        self.enterContext(patch('app.driver_state',return_value='running'))
        self.w=Studio(self.tmp,False,from_login=True)
        self.w.frame_timer.stop()
        self.w.poll.stop()

    def tearDown(self):
        w=self.w
        w.quitting=True
        w.device=None
        w.board.stop()
        w.tray.hide()
        w.close()
        w.deleteLater()
        APP.sendPostedEvents(None,QEvent.DeferredDelete)
        APP.processEvents()

    def test_tray_does_not_show_or_elevate(self):
        with patch.object(QSystemTrayIcon,'isSystemTrayAvailable',return_value=True):
            self.w.present_at_start()
            self.assertFalse(self.w.isVisible())
            self.assertTrue(self.w.tray.isVisible())
            self.assertTrue(self.w.tray_access.isVisible())
            self.uac.assert_not_called()
            self.w.restore_window()
            self.assertTrue(self.w.isVisible())

    def test_tray_unavailable(self):
        with patch.object(QSystemTrayIcon,'isSystemTrayAvailable',return_value=False):
            self.w.present_at_start()
            self.assertTrue(self.w.isVisible())

    def test_manual_launch(self):
        self.w.from_login=False
        with patch.object(QSystemTrayIcon,'isSystemTrayAvailable',return_value=True):
            self.w.present_at_start()
            self.assertTrue(self.w.isVisible())

    def test_settings_survive_and_worker_snapshots_direction(self):
        w=self.w
        w.login_tray.setChecked(False)
        w.rotate_180.setChecked(True)
        w.auto_connect.setChecked(True)
        options=load_options(self.tmp)
        self.assertTrue(options['rotate_180'])
        self.assertFalse(options['login_tray'])
        self.assertTrue(options['auto_connect'])
        self.assertNotIn('rotate_180',w.doc)
        w.manual_disconnect=False
        with patch('app.vendor_running',return_value=False),patch('app.DeviceWorker') as worker:
            w.start_device()
            self.assertIs(worker.return_value.rotate_180,True)
            self.assertFalse(w.rotate_180.isEnabled())
            worker.return_value.start.assert_called_once()
        self.uac.assert_not_called()

    def test_save_rollback(self):
        with patch('app.save_options',side_effect=OSError('full')):
            self.w.rotate_180.setChecked(True)
            self.w.login_tray.setChecked(False)
            self.assertFalse(self.w.rotate_180.isChecked())
            self.assertTrue(self.w.login_tray.isChecked())

    def test_bool_fields_only(self):
        for key in ('rotate_180','login_tray'):
            (Path(self.tmp)/'options.json').write_text(json.dumps({key:'false'}))
            with self.assertRaises(ValueError):load_options(self.tmp)
