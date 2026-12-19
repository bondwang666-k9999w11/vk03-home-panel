"""No real consent prompts, installs, or hardware access in these tests."""
import ctypes
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import MagicMock, patch
os.environ['QT_QPA_PLATFORM']='offscreen'
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6.QtTest import QTest
from app import QApplication,Studio
from sensor_access import board_data,checked_executable,driver_state

APP=QApplication.instance() or QApplication([])


def event(**changes):
    values={'cpu_temp':52,'ram_temp':45,'gpu_temp':91,'gpu':90}
    obj=dict(values=values,sources={key:'test' for key in values},admin=True,pawn=True,state='ok')
    obj.update(changes)
    return json.dumps(obj).encode()


class AccessChecks(unittest.TestCase):
    def test_driver_states(self):
        with patch('sensor_access.winreg.OpenKey') as key, patch('sensor_access.psutil.win_service_get') as svc:
            key.side_effect=FileNotFoundError()
            self.assertEqual(driver_state(),'missing')
            key.side_effect=PermissionError()
            self.assertEqual(driver_state(),'unknown')
            svc.assert_not_called()
            key.side_effect=None
            for status in ('stopped','running'):
                svc.return_value.status.return_value=status
                self.assertEqual(driver_state(),status)
            svc.side_effect=PermissionError()
            self.assertEqual(driver_state(),'installed')

    def test_files_verified_before_consent(self):
        with tempfile.TemporaryDirectory() as root:
            folder=Path(root)/'sensors'
            folder.mkdir()
            files=['StudioSensors.exe','StudioSensors.exe.config','LibreHardwareMonitorLib.dll']
            for name in files:
                (folder/name).write_bytes(b'fixture')
            manifest={name:hashlib.sha256(b'fixture').hexdigest() for name in files}
            with patch.dict(sys.modules,{'_sensor_pins':types.SimpleNamespace(PINS=manifest)}):
                self.assertEqual(checked_executable(root),folder/files[0])
                (folder/files[2]).write_bytes(b'mismatch')
                with self.assertRaises(ValueError):
                    checked_executable(root)

    def test_board_input_only(self):
        state,sample=board_data(event())
        self.assertEqual(state,'ok')
        self.assertEqual(set(sample),{'cpu_temp','ram_temp','sources'})
        self.assertEqual(set(sample['sources']),{'cpu_temp','ram_temp'})
        for invalid in (event(admin=False),event(pawn=False),event(admin=1),b'[]'):
            with self.assertRaises(ValueError):
                board_data(invalid)


class AccessUI(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.uac=self.enterContext(patch('sensor_access.request_uac',return_value=100))
        self.driver=self.enterContext(patch('app.driver_state',return_value='running'))
        self.enterContext(patch('app.is_admin',return_value=False))
        self.open_url=self.enterContext(patch('app.QDesktopServices.openUrl'))
        self.w=w=Studio(tmp.name,False)
        # CI and sandbox accounts may not be allowed to create Windows named pipes.
        self.listen=self.enterContext(patch.object(w.board.listener,'listen',return_value=True))
        w.poll.stop()
        w.frame_timer.stop()
        w.show_page(3)
        w.receive_sensors(dict(gpu_temp=47,sources={'gpu_temp':'GPU'}))

    def tearDown(self):
        w=self.w
        w.board.stop()
        w.sensor_reader.close()
        w.quitting=True
        w.tray.hide()
        w.close()
        w.deleteLater()
        APP.processEvents()

    def test_no_prompt_when_pipe_creation_fails(self):
        self.listen.return_value=False
        self.w.grant.click()
        self.assertIn('无法建立本地采集通道',self.w.access_note.text())
        self.assertEqual(self.w.values['gpu_temp'],47)
        self.uac.assert_not_called()

    def test_prompt_only_on_explicit_request(self):
        w=self.w
        self.assertFalse(w.grant.isHidden())
        for state in ('missing','stopped','unknown'):
            self.driver.return_value=state
            w.check_driver()
            self.assertTrue(w.grant.isHidden())
            w.toggle_board()
        self.driver.return_value='running'
        w.app_admin=True
        w.check_driver()
        self.assertTrue(w.grant.isHidden())
        w.toggle_board()
        self.uac.assert_not_called()
        self.open_url.assert_not_called()

    def test_guide_does_not_auto_install_or_open(self):
        self.driver.return_value='missing'
        with patch('app.QMessageBox.exec',return_value=0):
            self.w.driver_guide()
        self.assertEqual(self.w.driver_link.text(),'安装指引')
        self.open_url.assert_not_called()
        self.uac.assert_not_called()

    def test_cancel_or_missing_files_leaves_gpu(self):
        w=self.w
        for exc,expected in ((ctypes.WinError(1223),'已取消授权'),(ValueError(),'校验失败')):
            self.uac.side_effect=exc
            w.grant.click()
            for _ in range(60):
                QTest.qWait(15)
                if not w.board.token:
                    break
            self.assertIn(expected,w.access_note.text())
            self.assertFalse(w.board.listener.isListening())
            self.assertTrue(w.sensor_retry.isEnabled())
            self.assertEqual(w.values['gpu_temp'],47)

    def test_stop_before_consent_ignores_late_callback(self):
        w=self.w
        w.grant.click()
        token=w.board.token
        self.assertTrue(token)
        self.assertFalse(w.sensor_retry.isEnabled())
        w.grant.click()
        w.board.on_launch(token,101,'')
        QTest.qWait(30)
        self.assertIsNone(w.board.pid)
        self.assertFalse(w.board.token)
        self.assertFalse(w.board.listener.isListening())
        self.assertEqual(w.grant.text(),'授权采集')

    def test_timed_out_channel_and_explicit_disable(self):
        w=self.w
        _,sample=board_data(event())
        w.board.token='test'
        w.board.samples.emit(sample)
        self.assertIsNone(w.values['ram_temp'])
        w.board.samples.emit(sample)
        self.assertEqual(w.values['ram_temp'],45)
        self.assertEqual(w.values['gpu_temp'],47)
        w.board.expired()
        self.assertIsNone(w.values['ram_temp'])
        self.assertIsNone(w.values['cpu_temp'])
        self.assertEqual(w.values['gpu_temp'],47)
        w.board.token='test'
        w.board.samples.emit(sample)
        w.builtin.setChecked(False)
        self.assertFalse(w.board.token)
        self.assertIsNone(w.values['cpu_temp'])
        self.assertFalse(w.grant.isEnabled())
        self.uac.assert_not_called()

    def test_reject_other_process(self):
        session=self.w.board
        session.pid=800
        session.token='test'
        sock=MagicMock()
        with patch.object(session.listener,'hasPendingConnections',side_effect=[True,False]), \
             patch.object(session.listener,'nextPendingConnection',return_value=sock), \
             patch('sensor_access.pipe_client',return_value=801):
            session.accept()
        sock.abort.assert_called_once()
        self.assertIsNone(session.socket)

