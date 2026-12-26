"""Synthetic power notifications and USB transports only. Never suspend Windows."""
import ctypes
from ctypes.wintypes import MSG
import gc
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import MagicMock,patch

os.environ['QT_QPA_PLATFORM']='offscreen'
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6.QtTest import QTest
from PySide6.QtCore import QEvent
from app import QApplication,QMainWindow,Studio,ROOT,STUDIO_VERSION
from device import DeviceWorker
from discovery import ConnectionIssue
from diagnostics import make_report
from sleep_cycle import POWER_NOTES

APP=QApplication.instance() or QApplication([])


def eventually(check,timeout=2500):
    end=time.monotonic()+timeout/1000
    while not check() and time.monotonic()<end:
        QTest.qWait(10)
    if not check():
        raise AssertionError('Qt signal did not arrive')


def fake_screen(worker):
    worker.stage='持续传输'
    worker.count=12
    worker.command=MagicMock()
    worker.read=MagicMock(side_effect=[0x39,0x29])
    worker.write=MagicMock()
    worker.read_touch=MagicMock()
    worker.prepare=MagicMock()
    worker.send=MagicMock()


class SleepWorkerTests(unittest.TestCase):
    def setUp(self):
        self.w=DeviceWorker()
        fake_screen(self.w)
        self.enterContext(patch('device.present_usb',return_value=frozenset()))

    def test_pending_frame_is_not_sent_and_bit_is_checked(self):
        w=self.w
        w.frames.put_nowait(object())
        self.assertTrue(w.request_sleep())
        self.assertFalse(w.request_sleep())
        w.run()
        self.assertEqual(w.sleep_result,'confirmed')
        w.write.assert_called_once_with(0xf005,0x29)
        self.assertEqual(w.read.call_count,2)
        w.send.assert_not_called()
        self.assertFalse(w.reader.is_alive())

    def test_bit_remains_enabled_no_second_write(self):
        w=self.w
        w.read.side_effect=[0x39,0x39]
        w.request_sleep()
        w.run()
        self.assertEqual(w.sleep_result,'unconfirmed')
        self.assertEqual(w.write.call_count,1)
        self.assertFalse(w.retryable)

    def test_stale_request_never_blanks_screen(self):
        w=self.w
        w.request_sleep()
        w.sleep_until=time.monotonic()-1
        w.run()
        self.assertEqual(w.issue,'SLEEP-TIMEOUT')
        w.command.assert_not_called()
        w.write.assert_not_called()

    def test_wake_during_register_read_prevents_late_write(self):
        w=self.w
        def resume(_):
            w.expire_sleep()
            return 0x31
        w.read.side_effect=resume
        w.request_sleep()
        w.run()
        self.assertEqual(w.issue,'SLEEP-TIMEOUT')
        w.write.assert_not_called()

    def test_poll_loop_also_honors_cancel(self):
        w=self.w
        del w.command
        w.feature=MagicMock(side_effect=lambda _:w.expire_sleep())
        w.request_sleep()
        w.run()
        self.assertEqual(w.issue,'SLEEP-TIMEOUT')
        w.read.assert_not_called()
        w.write.assert_not_called()

    def test_usb_removed_during_sleep(self):
        w=self.w
        w.command.side_effect=OSError('unplugged')
        w.request_sleep()
        w.run()
        self.assertEqual(w.issue,'SLEEP-USB')
        self.assertEqual(w.sleep_result,'failed')
        self.assertFalse(w.retryable)
        w.write.assert_not_called()

    def test_sleep_before_first_successful_stream_frame_keeps_fault_guard(self):
        w=self.w
        w.count=1
        def fail():
            w.request_sleep()
            raise OSError('first stream frame failed')
        w.stream=fail
        w.run()
        self.assertEqual(w.issue,'EARLY-LOSS')
        self.assertFalse(w.retryable)

    def test_port5_reads_active_low_without_port6_transfer_stop(self):
        w=self.w
        w.port=5
        w.read.side_effect=[0x94,0x96]
        w.request_sleep()
        w.run()
        w.write.assert_called_once_with(0xf507,0x96)
        self.assertEqual(w.sleep_result,'confirmed')
        self.assertEqual([c.args[0] for c in w.command.call_args_list],[[166,5,0]])

    def test_no_transfer_stop_if_resume_arrives_during_output_write(self):
        w=self.w
        w.write.side_effect=lambda *_:w.expire_sleep()
        w.request_sleep()
        w.run()
        w.command.assert_called_once_with([166,5,0],0xc555,.01)
        self.assertEqual(w.issue,'SLEEP-TIMEOUT')

    def test_stopped_worker_rejects_request(self):
        self.w.stop()
        self.assertFalse(self.w.request_sleep())
        self.assertFalse(self.w.sleep_event.is_set())


class PowerTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.conflict=self.enterContext(patch('app.vendor_running',return_value=False))
        self.enterContext(patch('device.present_usb',return_value=frozenset()))
        self.enterContext(patch('discovery.present_usb',return_value=frozenset()))
        self.enterContext(patch('usb.backend.libusb0.get_backend',return_value=None))
        self.enterContext(patch('device.enumerate_match',side_effect=AssertionError('No real USB')))
        self.enterContext(patch('diagnostics.driver_state',return_value='running'))
        self.enterContext(patch('diagnostics.checked_executable'))
        self.w=w=Studio(tmp.name,False)
        w.frame_timer.stop()
        w.poll.stop()
        w.sleep_off.setChecked(True)
        w.auto_connect.setChecked(False)
        w.auto_reconnect.setChecked(False)

    def tearDown(self):
        w=self.w
        if isinstance(w.device,DeviceWorker):
            w.device.stop()
            w.device.wait(3000)
        w.device=None
        w.connect_timer.stop()
        w.quitting=True
        w.board.stop()
        w.sensor_reader.close()
        w.tray.hide()
        w.close()
        w.deleteLater()
        # There is no app.exec() in these tests. Flush deferred Qt destruction on
        # the GUI thread before creating another window or starting a USB worker.
        APP.sendPostedEvents(None,QEvent.DeferredDelete)
        gc.collect()
        APP.processEvents()

    def live(self,configure=None):
        w=self.w
        w.connect_timer.stop()
        w.manual_disconnect=False
        def setup(worker,stack):
            fake_screen(worker)
            if configure:
                configure(worker)
        with patch.object(DeviceWorker,'prepare',setup):
            w.start_device()
            worker=w.device
            eventually(lambda: w.reconnect_armed and not w.wake_retry)
            return worker

    def suspended_worker(self):
        worker=self.live()
        self.w.power_event(4)
        eventually(lambda:self.w.device is None)
        self.assertTrue(self.w.suspended)
        self.assertFalse(self.w.connect_timer.isActive())
        return worker

    def attempt(self,code,retryable=True):
        w=self.w
        self.assertTrue(w.connect_timer.isActive())
        def failed(worker,stack):
            worker.stage='枚举 USB 和 HID'
            raise ConnectionIssue(code,'simulated failure',retryable)
        with patch.object(DeviceWorker,'prepare',failed):
            w.connect_timer.stop()
            w.reconnect_device()
            eventually(lambda:w.device is None)

    def test_off_disconnected_and_diagnostic_never_connect(self):
        w=self.w
        w.power_event(4)
        w.power_event(18)
        w.power_event(7)
        self.assertFalse(w.connect_timer.isActive())
        w.device=DeviceWorker(diagnostic=True)
        w.manual_disconnect=False
        w.power_event(4)
        self.assertFalse(w.device.sleep_event.is_set())
        self.assertFalse(w.suspended)
        w.device.diagnostic=False
        w.device.stage='持续传输'
        w.sleep_off.setChecked(False)
        w.power_event(4)
        w.power_event(7)
        self.assertFalse(w.device.sleep_event.is_set())
        self.assertFalse(w.connect_timer.isActive())

    def test_native_messages_deduplicated_and_touch_cleared(self):
        w=self.w
        worker=self.live()
        w.power_armed=('shutdown',123)
        w.volume_pending=40
        w.music_panel=('music',1)
        msg=MSG()
        msg.message=0x218
        with patch.object(QMainWindow,'nativeEvent',return_value=(False,0)),patch.object(w,'schedule_retry',wraps=w.schedule_retry) as schedule:
            for code in (4,4,18,7,18):
                msg.wParam=code
                w.nativeEvent(b'windows_generic_MSG',ctypes.addressof(msg))
            eventually(lambda:w.connect_timer.isActive())
            schedule.assert_called_once()
        self.assertIsNone(w.volume_pending)
        self.assertIsNone(w.power_armed)
        self.assertIsNone(w.music_panel)
        self.assertTrue(w.wake_retry)
        self.assertEqual([args.args[0] for args in worker.command.call_args_list],[[166,5,0],[166,4,0]])
        self.assertEqual(worker.write.call_count,1)

    def test_background_resume_waits_for_input_without_usb(self):
        w=self.w
        self.suspended_worker()
        with patch('sleep_cycle.last_input',side_effect=[11,11,12]):
            w.power_event(18)
            w.power_event(18)
            w.check_interaction()
            self.assertTrue(w.suspended)
            self.assertTrue(w.interaction_timer.isActive())
            self.assertFalse(w.connect_timer.isActive())
            w.check_interaction()
            self.assertFalse(w.interaction_timer.isActive())
            self.assertTrue(w.connect_timer.isActive())
            self.assertTrue(w.wake_retry)

    def test_background_resume_cancel_and_repeat_suspend(self):
        w=self.w
        self.suspended_worker()
        w.power_event(18)
        w.power_event(4)
        self.assertFalse(w.interaction_timer.isActive())
        w.power_event(18)
        w.disconnect_device()
        w.power_event(7)
        self.assertFalse(w.interaction_timer.isActive())
        self.assertFalse(w.connect_timer.isActive())

    def test_old_worker_finishes_before_resume(self):
        w=self.w
        self.suspended_worker()
        w.power_event(7)
        self.assertFalse(w.suspended)
        self.assertFalse(w.wake_pending)
        self.assertTrue(w.wake_retry)
        self.assertEqual(w.connect_timer.interval(),1500)
        self.assertFalse(w.auto_connect.isChecked())
        self.assertFalse(w.auto_reconnect.isChecked())

    def test_release_required_before_reopen(self):
        w=self.w
        w.manual_disconnect=False
        w.device=MagicMock()
        w.device.request_sleep.return_value=True
        w.device.wait.return_value=False
        w.device.sleep_result='pending'
        w.power_event(4)
        w.device.wait.assert_called_once_with(1200)
        w.device.expire_sleep.assert_called_once()
        w.power_event(18)
        w.power_event(7)
        self.assertTrue(w.wake_pending)
        self.assertFalse(w.connect_timer.isActive())
        with patch('app.DeviceWorker') as new:
            w.reconnect_device()
            w.diagnose_device()
            new.assert_not_called()
        w.device=None
        w.resume_output()
        self.assertTrue(w.connect_timer.isActive())

    def test_unplug_wait_does_not_exhaust_retries(self):
        w=self.w
        def unplug(worker):
            worker.command.side_effect=OSError('unplugged')
        self.live(unplug)
        w.power_event(4)
        eventually(lambda:w.device is None)
        self.assertEqual(w.last_failure.error,'SLEEP-USB')
        w.power_event(18)
        w.power_event(7)
        for _ in range(7):
            self.attempt('PNP-MISSING')
            self.assertTrue(w.waiting_usb)
            self.assertEqual(w.connect_timer.interval(),8000)
        self.assertEqual(w.attempts_left,4)
        self.live()
        self.assertFalse(w.waiting_usb)
        self.assertFalse(w.wake_retry)
        report=make_report(w,ROOT,STUDIO_VERSION)
        self.assertIn(POWER_NOTES['failed'],report)
        self.assertIn(POWER_NOTES['restored'],report)

    def test_cancel_and_late_resume(self):
        w=self.w
        self.suspended_worker()
        w.connect_device()
        w.power_event(18)
        w.power_event(7)
        self.assertFalse(w.wake_pending)
        self.assertFalse(w.connect_timer.isActive())
        self.assertTrue(w.manual_disconnect)

    def test_turn_off_while_waiting(self):
        w=self.w
        self.suspended_worker()
        w.power_event(18)
        w.power_event(7)
        self.attempt('PNP-MISSING')
        w.sleep_off.setChecked(False)
        self.assertTrue(w.manual_disconnect)
        self.assertFalse(w.waiting_usb)
        self.assertFalse(w.connect_timer.isActive())
        self.assertFalse(w.wake_retry)

    def test_never_bypass_unverified_port_or_display_error(self):
        w=self.w
        for code in ('PORT','CHIP','DISPLAY','EARLY-LOSS','MULTIPLE'):
            self.suspended_worker()
            w.power_event(18)
            w.power_event(7)
            self.attempt(code,False)
            self.assertFalse(w.connect_timer.isActive())
            self.assertFalse(w.wake_retry)
            self.assertTrue(w.manual_disconnect)
            self.assertEqual(w.power_history[-1][1],'stopped')

    def test_transient_driver_failure_remains_bounded(self):
        w=self.w
        self.suspended_worker()
        w.power_event(18)
        w.power_event(7)
        for _ in range(5):
            self.attempt('USB-DRIVER')
        self.assertFalse(w.connect_timer.isActive())
        self.assertTrue(w.manual_disconnect)

    def test_conflicting_vendor_on_resume(self):
        w=self.w
        self.suspended_worker()
        w.power_event(18)
        w.power_event(7)
        self.conflict.return_value=True
        with patch('app.DeviceWorker') as new:
            w.reconnect_device()
            new.assert_not_called()
        self.assertFalse(w.connect_timer.isActive())
        self.assertEqual(w.last_failure.error,'CONFLICT')
        self.assertEqual(w.power_history[-1][1],'stopped')

    def test_pending_startup_keeps_original_permission_and_budget(self):
        w=self.w
        w.auto_connect.setChecked(True)
        w.schedule_startup()
        w.attempts_left=2
        w.power_event(4)
        self.assertTrue(w.paused_retry)
        self.assertFalse(w.connect_timer.isActive())
        w.power_event(18)
        w.power_event(7)
        self.assertTrue(w.connect_timer.isActive())
        self.assertFalse(w.wake_retry)
        self.assertEqual(w.attempts_left,2)
        w.power_event(4)
        w.auto_connect.setChecked(False)
        w.power_event(18)
        w.power_event(7)
        self.assertFalse(w.connect_timer.isActive())

    def test_repeated_sleep_cycles_and_privacy(self):
        w=self.w
        for _ in range(5):
            self.suspended_worker()
            w.power_event(18)
            w.power_event(7)
            self.assertTrue(w.connect_timer.isActive())
        self.assertEqual(len(w.power_history),12)
        w.power_history.append(('12:00:00','UNKNOWN-PRIVATE-TEXT'))
        report=make_report(w,ROOT,STUDIO_VERSION)
        self.assertNotIn('UNKNOWN-PRIVATE-TEXT',report)
        self.assertIn(POWER_NOTES['confirmed'],report)
        self.assertNotIn('已熄屏',report)

