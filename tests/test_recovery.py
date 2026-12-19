"""No hardware I/O. Drive the actual queued Qt signal and retry paths with failed workers."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch,MagicMock

os.environ['QT_QPA_PLATFORM']='offscreen'
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app import QApplication,Studio,ROOT,STUDIO_VERSION,vendor_running
from device import DeviceWorker
from model import widget
from discovery import ConnectionIssue
from diagnostics import make_report

APP=QApplication.instance() or QApplication([])


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.conflict=self.enterContext(patch('app.vendor_running',return_value=False))
        self.enterContext(patch('device.present_usb',return_value=frozenset()))
        self.enterContext(patch('discovery.present_usb',return_value=frozenset()))
        self.enterContext(patch('usb.backend.libusb0.get_backend',return_value=object()))
        self.enterContext(patch('device.enumerate_match',side_effect=AssertionError('no enumeration')))
        self.enterContext(patch('diagnostics.driver_state',return_value='running'))
        self.enterContext(patch('diagnostics.checked_executable'))
        self.w=w=Studio(tmp.name,False)
        w.poll.stop()
        w.frame_timer.stop()
        w.manual_disconnect=False

    def tearDown(self):
        w=self.w
        w.connect_timer.stop()
        w.quitting=True
        w.board.stop()
        w.sensor_reader.close()
        w.tray.hide()
        w.close()
        w.deleteLater()
        APP.processEvents()

    def run_attempt(self,kind='STREAM',stable=False,on_started=None):
        w=self.w
        def prepare(worker,stack):
            if kind=='DISPLAY':
                worker.stage='初始化屏幕'
                raise OSError('startup error')
            if kind in ('STREAM','EARLY-LOSS','TOUCH-LOST'):
                worker.count=1 if kind=='EARLY-LOSS' else 11
                return
            worker.stage='枚举 USB 和 HID'
            raise ConnectionIssue(kind,'simulated',kind in ('PNP-MISSING','USB-DRIVER'))
        def stream(worker):
            worker.stage='持续传输'
            worker.status.emit('已连接 · 960 × 360')
            worker.stable_stream=stable
            if kind=='TOUCH-LOST':
                worker.touch_lost=True
                worker.stop_flag.set()
                return
            raise OSError('link interrupted')
        with patch.object(DeviceWorker,'prepare',prepare),patch.object(DeviceWorker,'stream',stream):
            if w.connect_timer.isActive():
                w.connect_timer.stop()
                w.reconnect_device()
            else:
                w.start_device()
            self.assertIsNotNone(w.device)
            if on_started:
                on_started()
            self.assertTrue(w.device.wait(3000))
            APP.processEvents()
        self.assertIsNone(w.device)
        self.assertEqual(w.last_attempt.error,kind)

    def test_short_streams_do_not_reset_budget(self):
        w=self.w
        for attempt,delay in enumerate((3000,6000,12000),start=1):
            self.run_attempt()
            self.assertTrue(w.connect_timer.isActive())
            self.assertEqual(w.connect_timer.interval(),delay)
            self.assertEqual(w.retry_count,attempt)
        self.run_attempt()
        self.assertFalse(w.connect_timer.isActive())
        self.assertTrue(w.recovery_paused)
        self.assertTrue(w.manual_disconnect)
        self.assertIn('已暂停',w.device_detail.text())
        self.assertIn('已暂停自动重试',make_report(w,ROOT,STUDIO_VERSION))

    def test_stable_stream_allows_another_recovery(self):
        self.run_attempt()
        self.run_attempt('TOUCH-LOST')
        self.assertEqual(self.w.retry_count,2)
        self.run_attempt(stable=True)
        self.assertEqual(self.w.retry_count,1)
        self.assertEqual(self.w.connect_timer.interval(),3000)

    def test_wait_for_usb_cancel_keeps_root_cause(self):
        w=self.w
        self.run_attempt()
        for _ in range(5):
            self.run_attempt('PNP-MISSING')
            self.assertTrue(w.waiting_usb)
            self.assertEqual(w.retry_count,1)
            self.assertEqual(w.connect_timer.interval(),8000)
        text=make_report(w,ROOT,STUDIO_VERSION)
        self.assertIn('[PNP-MISSING]',text)
        self.assertIn('[STREAM]',text)
        self.assertIn('异常后 Windows 设备计数',text)
        w.connect_device()
        self.assertFalse(w.connect_timer.isActive())
        self.assertFalse(w.waiting_usb)
        self.assertTrue(w.manual_disconnect)

    def test_physical_return_resumes_and_keeps_previous_loss(self):
        w=self.w
        self.run_attempt()
        self.run_attempt('PNP-MISSING')
        def stream(worker):
            worker.stage='持续传输'
            worker.status.emit('已连接 · 960 × 360')
            worker.count=120
            worker.stop_flag.wait(3)
        with patch.object(DeviceWorker,'prepare',return_value=None),patch.object(DeviceWorker,'stream',stream):
            w.connect_timer.stop()
            w.reconnect_device()
            worker=w.device
            try:
                from PySide6.QtTest import QTest
                for _ in range(40):
                    QTest.qWait(10)
                    if not w.waiting_usb:
                        break
                self.assertTrue(worker.wait_for_usb)
                self.assertFalse(w.waiting_usb)
                self.assertTrue(w.reconnect_armed)
                text=make_report(w,ROOT,STUDIO_VERSION)
                self.assertIn('已连接',text)
                self.assertIn('[STREAM]',text)
                self.assertIn('[PNP-MISSING]',text)
            finally:
                w.disconnect_device()
                self.assertTrue(worker.wait(4000))
                APP.processEvents()
        self.assertFalse(w.connect_timer.isActive())
        self.assertIsNone(w.device)

    def test_hard_failure_does_not_retry_on_reconnect(self):
        w=self.w
        self.run_attempt()
        self.run_attempt('PORT')
        self.assertTrue(w.manual_disconnect)
        self.assertFalse(w.connect_timer.isActive())
        self.assertIn('[PORT]',w.device_detail.text())

    def test_early_loss_is_separate_from_normal_disconnect(self):
        self.run_attempt('EARLY-LOSS')
        self.assertFalse(self.w.connect_timer.isActive())
        self.assertIn('EARLY-LOSS',make_report(self.w,ROOT,STUDIO_VERSION))

    def test_automatic_start_does_not_retry_display_fault(self):
        w=self.w
        w.auto_connect.setChecked(True)
        w.attempts_left=4
        self.run_attempt('DISPLAY')
        self.assertFalse(w.connect_timer.isActive())
        self.assertEqual(w.last_loss.stage,'初始化屏幕')
        self.assertEqual(w.attempts_left,0)

    def test_startup_missing_is_bounded(self):
        w=self.w
        w.auto_connect.setChecked(True)
        w.attempts_left=4
        for _ in range(5):
            self.run_attempt('PNP-MISSING')
        self.assertTrue(w.manual_disconnect)
        self.assertFalse(w.connect_timer.isActive())
        self.assertFalse(w.waiting_usb)

    def test_disable_reconnect_or_manual_disconnect_cancels_timer(self):
        w=self.w
        self.run_attempt()
        w.auto_reconnect.setChecked(False)
        self.assertFalse(w.connect_timer.isActive())
        self.assertTrue(w.manual_disconnect)
        w.reconnect_device()
        self.assertIsNone(w.device)

    def test_touch_lost_clears_pending_actions(self):
        w=self.w
        w.auto_reconnect.setChecked(False)
        def holding_wheel():
            w.wheel_press(widget('wheel',0,0),25,25)
            w.power_armed=('power',1)
            w.volume_pending=65
            w.screen_message=('提示',1)
            w.music_panel=('music',1)
        self.run_attempt('TOUCH-LOST',on_started=holding_wheel)
        for field in ('power_armed','volume_pending','touch_active','screen_message','music_panel'):
            self.assertIsNone(getattr(w,field))
        self.assertFalse(w.connect_timer.isActive())

    def test_render_failure_cannot_leave_half_created_worker(self):
        with patch.object(self.w,'render_frame',side_effect=ValueError('paint')),patch('app.DeviceWorker') as worker:
            self.w.start_device()
            worker.assert_not_called()
        self.assertIsNone(self.w.device)
        self.assertTrue(self.w.manual_disconnect)
        self.assertEqual(self.w.last_attempt.error,'FRAME')

    def test_conflict_before_reconnect_stops_worker(self):
        self.run_attempt()
        self.conflict.return_value=True
        w=self.w
        with patch('app.DeviceWorker') as worker:
            w.connect_timer.stop()
            w.reconnect_device()
            worker.assert_not_called()
        self.assertEqual(w.last_failure.error,'CONFLICT')
        self.assertFalse(w.connect_timer.isActive())

    def test_manual_and_diagnosis_conflict_guard(self):
        w=self.w
        with patch('app.DeviceWorker') as worker:
            for mode in (True,False):
                self.conflict.return_value=True
                w.manual_disconnect=False
                w.start_device(diagnostic=mode)
                self.assertEqual(w.last_failure.error,'CONFLICT')
                self.assertTrue(w.manual_disconnect)
            worker.assert_not_called()
        with patch('psutil.process_iter',return_value=[MagicMock(info={'name':'MythCool.exe'})]):
            self.assertTrue(vendor_running())

    def test_reenable_after_official_program_closed(self):
        w=self.w
        self.conflict.return_value=True
        w.start_device()
        self.assertTrue(w.manual_disconnect)
        self.conflict.return_value=False
        w.manual_disconnect=False
        self.run_attempt('STREAM')
        self.assertTrue(w.connect_timer.isActive())

