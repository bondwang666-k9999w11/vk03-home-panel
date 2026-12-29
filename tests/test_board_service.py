"""All service/SCM/UAC calls are mocked. Never touch installed services or physical sensors."""
import ctypes
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import types
import unittest
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM']='offscreen'
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import QEvent
from PySide6.QtTest import QTest
from app import QApplication, Studio, QMessageBox, ROOT, STUDIO_VERSION
import board_service as svc
from diagnostics import make_report

APP=QApplication.instance() or QApplication([])


def packet(pid=820,seq=1,ms=None,**override):
    values=dict(cpu_temp=54,ram_temp=46,cpu_fan=750,cpu_power=62,gpu_temp=101)
    sample=dict(state='ok',admin=True,pawn=True,values=values,sources={k:'CPU Package' for k in values})
    sample.update(override)
    return json.dumps(dict(pid=pid,seq=seq,utc_ms=ms if ms is not None else time.time_ns()//1_000_000,sample=sample))


def frame(seq=1,pid=820,**kwargs):
    now=time.time_ns()//1_000_000
    return svc.decode_sample(packet(pid,seq,now,**kwargs),pid,True,now,time.monotonic())


class ServiceProtocol(unittest.TestCase):
    def test_sample_scope_and_clock(self):
        info=frame()
        self.assertEqual(set(info.data),{'cpu_temp','ram_temp','cpu_power','cpu_fan','sources'})
        self.assertEqual(info.data['sources']['cpu_temp'],'服务 · CPU 封装')
        self.assertEqual(frame(state='starting').state,'starting')
        self.assertEqual(frame(values={'cpu_temp':-1,'gpu_temp':50}).state,'empty')
        for ms in (4000,11001):
            self.assertEqual(svc.decode_sample(packet(ms=ms),820,True,10000,10).state,'stale')
        self.assertAlmostEqual(svc.decode_sample(packet(ms=6000),820,True,10000,10).stamp,6)
        for raw in ('{}','[]',packet(seq=True),packet(pid=821),packet(admin=False),
                    packet(pawn=False),packet(seq=0),'x'*8193):
            with self.assertRaises(ValueError):
                svc.decode_sample(raw,820,True,time.time_ns()//1_000_000,10)

    def test_identity_and_boot_transitions(self):
        config=dict(binpath=r'"C:\Program Files\VK03 Studio Sensors\StudioBoardService.exe"',
                    username='LocalSystem',status='running',pid=820,start_type='automatic')
        registry={'VK03StudioOwner':svc.OWNER,'ProgramFilesDir':r'C:\Program Files','Sample':packet()}
        def value(path,name):
            if name=='Sample':
                self.assertEqual(path,svc.KEY+r'\Readings')
            if name not in registry:raise FileNotFoundError()
            return registry[name]
        with patch('board_service._value',side_effect=value) as read, patch('board_service.psutil.win_service_get') as get:
            query=get.return_value.as_dict
            query.return_value=config
            self.assertEqual(svc.inspect_service().state,'ready')
            get.assert_called_once_with('VK03StudioBoard')
            for key,bad in [('binpath',r'"D:\StudioBoardService.exe"'),('username','Other')]:
                with patch.dict(config,{key:bad}):
                    self.assertEqual(svc.inspect_service().state,'foreign')
            with patch.dict(registry,VK03StudioOwner='someone else'):
                self.assertEqual(svc.inspect_service().state,'foreign')
            with patch.dict(config,start_type='disabled',status='stopped',pid=None):
                info=svc.inspect_service()
                self.assertTrue(info.installed)
                self.assertFalse(info.automatic)
                self.assertEqual(info.state,'stopped')
            with patch.dict(config,status='start_pending'):
                self.assertEqual(svc.inspect_service().state,'starting')
            with patch.dict(config,pid=999):
                self.assertEqual(svc.inspect_service().state,'invalid')
            read.reset_mock()
            self.assertEqual(svc.inspect_service(False).state,'paused')
            self.assertNotIn('Sample',[args.args[1] for args in read.call_args_list])
            del registry['Sample']
            self.assertEqual(svc.inspect_service().state,'waiting')
            query.side_effect=PermissionError()
            self.assertEqual(svc.inspect_service().state,'unknown')

    def test_helper_pin_before_elevation_and_fixed_verbs(self):
        tmp=Path(self.enterContext(tempfile.TemporaryDirectory()))
        directory=tmp/'sensors'
        directory.mkdir()
        path=directory/'StudioBoardSetup.exe'
        path.write_bytes(b'fixture')
        pins=types.SimpleNamespace(SETUP_SHA256=hashlib.sha256(b'fixture').hexdigest())
        with patch.dict(sys.modules,{'_sensor_pins':pins}), patch('board_service._run_elevated',return_value=0) as run:
            for enable,verb in ((True,'--install'),(False,'--remove')):
                self.assertEqual(svc.request_change(tmp,enable,17),'')
                run.assert_called_with(path,verb,17,wait=True)
            run.reset_mock()
            path.write_bytes(b'changed')
            self.assertIn('校验失败',svc.request_change(tmp,True,17))
            path.write_bytes(b'fixture')
            (directory/'StudioBoardSetup.exe.config').write_text('unexpected')
            self.assertIn('校验失败',svc.request_change(tmp,True,17))
            run.assert_not_called()

    def test_setup_error_messages(self):
        with patch('board_service.manage') as change:
            for code in svc.ERRORS:
                change.return_value=code
                self.assertEqual(svc.request_change(ROOT,True,0),svc.ERRORS[code])
            change.side_effect=ctypes.WinError(1223)
            self.assertIn('已取消',svc.request_change(ROOT,True,0))
            change.side_effect=TimeoutError()
            self.assertIn('超时',svc.request_change(ROOT,True,0))


class ServiceUI(unittest.TestCase):
    def setUp(self):
        self.tmp=self.enterContext(tempfile.TemporaryDirectory())
        self.question=self.enterContext(patch('app.QMessageBox.question',return_value=QMessageBox.Yes))
        self.manage=self.enterContext(patch('board_service.manage',return_value=0))
        self.single=self.enterContext(patch('sensor_access.request_uac'))
        self.driver=self.enterContext(patch('app.driver_state',return_value='running'))
        self.enterContext(patch('app.is_admin',return_value=False))
        self.read=self.enterContext(patch('board_service.inspect_service',return_value=svc.Snapshot('off')))
        self.w=w=Studio(self.tmp,False,from_login=True)
        w.poll.stop()
        w.frame_timer.stop()
        w.show_page(3)
        self.service=w.board_service
        w.receive_sensors(dict(gpu_temp=41,sources={'gpu_temp':'GPU'}))

    def tearDown(self):
        w=self.w
        w.quitting=True
        w.board.stop()
        w.sensor_reader.close()
        w.tray.hide()
        w.close()
        w.deleteLater()
        APP.sendPostedEvents(None,QEvent.DeferredDelete)
        APP.processEvents()

    def wait(self):
        for _ in range(100):
            QTest.qWait(10)
            if not self.service.reading:return
        self.fail('mocked service query timed out')

    def test_first_install_and_remove(self):
        w=self.w
        self.assertFalse(w.auto_board.isChecked())
        self.read.return_value=frame()
        w.auto_board.click()
        self.assertFalse(w.auto_board.isEnabled())
        self.assertFalse(w.auto_board.isChecked())
        self.wait()
        self.assertTrue(w.auto_board.isChecked())
        self.assertTrue(w.grant.isHidden())
        self.assertFalse(w.tray_access.isVisible())
        self.assertEqual(w.values['cpu_temp'],54)
        self.assertIn('服务采集中',w.service_note.text())
        self.assertNotIn('auto_board',w.options)
        self.assertNotIn('auto_board',w.doc)
        w.toggle_board()
        self.single.assert_not_called()
        self.read.return_value=svc.Snapshot('off')
        w.auto_board.click()
        self.wait()
        self.assertFalse(w.auto_board.isChecked())
        self.assertFalse(w.grant.isHidden())
        self.assertIsNone(w.values['cpu_temp'])
        self.assertEqual(w.values['gpu_temp'],41)
        self.assertEqual([args.args[1] for args in self.manage.call_args_list],[True,False])

    def test_no_consent_or_failed_setup_never_fakes_success(self):
        w=self.w
        self.question.return_value=QMessageBox.No
        w.auto_board.click()
        self.manage.assert_not_called()
        self.assertFalse(w.auto_board.isChecked())
        self.question.return_value=QMessageBox.Yes
        for outcome,note in ((ctypes.WinError(1223),'已取消'),(13,'未能正常启动'),(0,'未能确认')):
            self.manage.side_effect=[outcome]
            w.auto_board.click()
            self.wait()
            self.assertIn(note,w.service_note.text())
            self.assertFalse(w.auto_board.isChecked())
            self.assertTrue(w.grant.isEnabled())
        self.read.return_value=frame()
        self.service.accept(self.read.return_value)
        self.manage.side_effect=ctypes.WinError(1223)
        w.auto_board.click()
        self.wait()
        self.assertTrue(w.auto_board.isChecked())
        self.assertIn('取消',w.service_note.text())

    def test_login_retry_and_disconnect_without_elevation(self):
        w=self.w
        for state in ('starting','waiting','ready','stopped','ready'):
            self.read.return_value=frame() if state=='ready' else svc.Snapshot(state,True)
            self.service.poll(True,force=True)
            self.wait()
            self.assertTrue(w.auto_board.isChecked())
            self.assertEqual(w.values['cpu_temp'],54 if state=='ready' else None)
            self.assertTrue(w.grant.isHidden())
        self.manage.assert_not_called()
        self.single.assert_not_called()
        self.question.assert_not_called()
        w.builtin.setChecked(False)
        self.assertIsNone(w.values['cpu_temp'])
        self.assertTrue(w.auto_board.isEnabled())  # still possible to uninstall
        self.assertTrue(w.auto_board.isChecked())
        self.manage.assert_not_called()

    def test_replayed_frames_expire_and_pid_change_resets_filter(self):
        w=self.w
        first=frame()
        self.service.accept(first)
        self.service.accept(first)
        self.assertIsNone(w.values['ram_temp'])
        self.service.accept(frame(2))
        self.assertEqual(w.values['ram_temp'],46)
        stamp=w.sensors.cache['service'][0]
        self.service.accept(first)
        self.assertEqual(w.sensors.cache['service'][0],stamp)
        self.service.accept(frame(1,821))
        self.assertIsNone(w.values['ram_temp'])
        w.board.stop()
        self.assertEqual(w.values['cpu_temp'],54)
        w.sensors.accept('fallback',dict(cpu_temp=47,sources={'cpu_temp':'WMI'}),time.monotonic())
        self.service.accept(svc.Snapshot('stale',True))
        self.assertEqual(w.values['cpu_temp'],47)
        self.assertEqual(w.values['gpu_temp'],41)

    def test_service_diagnostics_redact_process_and_error(self):
        self.service.accept(frame(pid=724589))
        self.service.error='private text'
        with patch('diagnostics.driver_state',return_value='running'):
            report=make_report(self.w,ROOT,STUDIO_VERSION)
        self.assertIn('服务采集中',report)
        self.assertIn('54.0 °C  ·  高级监控服务',report)
        self.assertNotIn('未授权',report)
        self.assertNotIn('724589',report)
        self.assertNotIn('private text',report)

    def test_blocked_driver_conflict_and_old_query(self):
        w=self.w
        for state in ('stopped','missing','unknown'):
            self.driver.return_value=state
            w.check_driver()
            self.assertFalse(w.auto_board.isEnabled())
        self.driver.return_value='running'
        w.check_driver()
        for state in ('foreign','unknown','checking'):
            self.service.accept(svc.Snapshot(state))
            self.assertFalse(w.auto_board.isEnabled())
        self.service._finish(self.service.serial-1,frame(),'')
        self.assertFalse(w.auto_board.isChecked())
        self.manage.assert_not_called()

    def test_admin_reserves_only_gpu_while_service_owns_board(self):
        w=self.w
        w.app_admin=True
        self.service.accept(frame())
        self.assertTrue(w.sensor_reader.gpu_only)
        self.service.accept(svc.Snapshot('off'))
        self.assertFalse(w.sensor_reader.gpu_only)
        self.manage.assert_not_called()
