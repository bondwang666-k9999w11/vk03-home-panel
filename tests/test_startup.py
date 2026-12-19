"""Start fresh Qt processes with a fake per-user registry and no USB/HA access."""
import json
import gc
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import nullcontext
from unittest.mock import patch
import winreg

os.environ['QT_QPA_PLATFORM']='offscreen'
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import QEvent
from app import QApplication,Studio,ROOT,STUDIO_VERSION
from preferences import Login,login_info,VALUE,RUN_KEY,APPROVED_KEY,load_options
from diagnostics import make_report
from device import DeviceWorker
from discovery import ConnectionIssue

APP=QApplication.instance() or QApplication([])
NEW=r'D:\用户 甲\新目录\VK03Studio.exe'
OLD=r'F:\旧程序\Studio 0.4.5\VK03Studio.exe'


class Registry:
    HKEY_CURRENT_USER=object()
    KEY_QUERY_VALUE=1
    KEY_SET_VALUE=2
    REG_SZ=winreg.REG_SZ
    def __init__(self):
        self.run=None
        self.kind=self.REG_SZ
        self.approval=None
        self.writes=[]
        self.deny_read=False
        self.deny_write=False
        self.ignore=False

    def OpenKey(self,user,key):
        assert user is self.HKEY_CURRENT_USER and key in (RUN_KEY,APPROVED_KEY)
        if self.deny_read:
            raise PermissionError('read denied')
        return nullcontext(key)

    def CreateKeyEx(self,user,key,_,access):
        assert key==RUN_KEY and access==3
        if self.deny_write:
            raise PermissionError('write denied')
        return self.OpenKey(user,key)

    def QueryValueEx(self,key,name):
        assert name==VALUE
        data=self.run if key==RUN_KEY else self.approval
        if data is None:
            raise FileNotFoundError
        return data,self.kind if key==RUN_KEY else winreg.REG_BINARY

    def SetValueEx(self,key,name,unused,kind,data):
        assert key==RUN_KEY and name==VALUE and kind==self.REG_SZ
        self.writes.append(data)
        if not self.ignore:
            self.run=data

    def DeleteValue(self,key,name):
        assert key==RUN_KEY and name==VALUE
        self.writes.append(None)
        self.run=None


def close(w):
    w.quitting=True
    w.autosave.stop()
    w.connect_timer.stop()
    w.tray.hide()
    w.board.stop()
    w.sensor_reader.close()
    w.close()
    w.deleteLater()
    # There is no app.exec() in these tests. Flush deferred Qt destruction on
    # the GUI thread before creating another window or starting a USB worker.
    APP.sendPostedEvents(None,QEvent.DeferredDelete)
    gc.collect()
    APP.processEvents()


def probe(folder):
    root=Path(folder)
    reg=Registry()
    reg.run=json.loads((root/'fake_run.json').read_text(encoding='utf-8'))
    with patch('app.DeviceWorker') as device:
        w=Studio(folder,False,Login(NEW,reg),from_login=bool(reg.run))
        w.frame_timer.stop()
        w.poll.stop()
        w.schedule_startup()
        result=dict(registered=w.run_at_login.isChecked(),connect=w.auto_connect.isChecked(),
                    scheduled=w.connect_timer.isActive(),delay=w.connect_timer.interval(),
                    name=w.doc['name'],writes=reg.writes)
        close(w)
        device.assert_not_called()
    print(json.dumps(result))


class LoginTests(unittest.TestCase):
    def setUp(self):
        self.reg=Registry()
        self.login=Login(NEW,self.reg)

    def test_quoted_path_case_and_remove(self):
        self.login.set(True)
        self.assertEqual(self.reg.run,f'"{NEW}" --login')
        self.reg.run=self.reg.run.replace('Studio.exe','STUDIO.EXE')
        self.assertEqual(login_info(self.login).state,'current')
        self.login.set(False)
        self.assertIsNone(self.reg.run)

    def test_do_not_take_over_unrecognized_commands(self):
        for item in ('',r'"D:\Other.exe" --login',f'"{OLD}" --login --other',r'..\VK03Studio.exe --login',345):
            self.reg.run=item
            self.assertEqual(login_info(self.login).state,'foreign')
            with self.assertRaises(ValueError):
                self.login.set(True)
            self.login.set(False)
            self.assertEqual(self.reg.run,item)
        self.reg.kind=winreg.REG_EXPAND_SZ
        self.reg.run=self.login.command
        self.assertEqual(login_info(self.login).state,'foreign')
        self.assertFalse(self.reg.writes)

    def test_migration_explicit_and_stale_snapshot(self):
        self.reg.run=Login(OLD,self.reg).command
        info=login_info(self.login)
        self.assertEqual(info.state,'moved')
        with self.assertRaises(ValueError):
            self.login.set(True)
        self.reg.run=self.reg.run.replace('0.4.5','0.4.4')
        with self.assertRaises(ValueError):
            self.login.set(True,expected=info.value)
        self.assertFalse(self.reg.writes)

    def test_approval_is_read_only_and_conservative(self):
        self.reg.run=self.login.command
        for marker,result in ((2,'allowed'),(3,'blocked'),(7,'blocked'),(99,'unknown')):
            self.reg.approval=bytes([marker])+bytes(11)
            self.assertEqual(login_info(self.login).approval,result)
        self.reg.approval=b'\x03'
        self.assertEqual(login_info(self.login).approval,'unknown')
        self.assertFalse(self.reg.writes)

    def test_validation_rejects_path_over_260_utf16_units(self):
        long=Login('D:\\'+'🌊'*125+'\\VK03Studio.exe',self.reg)
        self.assertLess(len(long.command),260)
        with self.assertRaises(ValueError):
            long.set(True)
        self.assertFalse(self.reg.writes)

    def test_write_must_be_verified(self):
        self.reg.ignore=True
        with self.assertRaises(OSError):
            self.login.set(True)
        self.assertIsNone(self.reg.run)


class StartupTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.reg=Registry()
        self.login=Login(NEW,self.reg)
        self.enterContext(patch('app.vendor_running',return_value=False))
        self.enterContext(patch('diagnostics.driver_state',return_value='running'))
        self.enterContext(patch('diagnostics.checked_executable'))
        self.enterContext(patch('device.enumerate_match',side_effect=AssertionError('unexpected USB access')))
        self.enterContext(patch('device.present_usb',return_value=frozenset()))
        self.enterContext(patch('discovery.present_usb',return_value=frozenset()))

    def window(self,from_login=False):
        w=Studio(self.root,False,self.login,from_login=from_login)
        self.addCleanup(close,w)
        w.poll.stop()
        w.frame_timer.stop()
        return w

    def test_fresh_process_matrix(self):
        for startup in (False,True):
            for connect in (False,True):
                with self.subTest(startup=startup,connect=connect):
                    w=Studio(self.root,False,self.login)
                    w.run_at_login.setChecked(startup)
                    w.auto_connect.setChecked(connect)
                    w.doc['name']='保留的布局'
                    w.save_doc()
                    close(w)
                    (self.root/'fake_run.json').write_text(json.dumps(self.reg.run),encoding='utf-8')
                    proc=subprocess.run([sys.executable,'-X','utf8',__file__,'--probe',str(self.root)],
                                        capture_output=True,encoding='utf-8',timeout=30)
                    self.assertEqual(proc.returncode,0,proc.stderr)
                    result=json.loads(proc.stdout.strip().splitlines()[-1])
                    self.assertEqual(result['registered'],startup)
                    self.assertEqual(result['connect'],connect)
                    self.assertEqual(result['scheduled'],connect)
                    self.assertEqual(result['name'],'保留的布局')
                    self.assertEqual(result['writes'],[])
                    if connect:
                        self.assertEqual(result['delay'],5000 if startup else 1500)

    def test_move_keeps_layout_assets_and_settings(self):
        old=Login(OLD,self.reg)
        old.set(True)
        first=Studio(self.root,False,old)
        first.auto_connect.setChecked(True)
        first.auto_reconnect.setChecked(False)
        first.sleep_off.setChecked(True)
        first.doc['name']='旧版自定义'
        first.save_doc()
        close(first)
        assets=self.root/'assets'
        assets.mkdir(exist_ok=True)
        (assets/'sample.bin').write_bytes(b'keep')
        def snapshot():
            return {file.relative_to(self.root):file.read_bytes() for file in self.root.rglob('*') if file.is_file()}
        before=snapshot()
        w=self.window()
        self.assertFalse(w.startup_notice.isHidden())
        w.startup_notice.click()
        self.assertEqual(w.pages.currentIndex(),2)
        self.assertFalse(w.repair_login.isHidden())
        self.assertEqual(self.reg.run,old.command)
        w.repair_login.click()
        self.assertTrue(w.run_at_login.isChecked())
        self.assertTrue(w.repair_login.isHidden())
        self.assertEqual(self.reg.run,self.login.command)
        old.set(False)
        self.assertEqual(self.reg.run,self.login.command)
        self.assertTrue(w.auto_connect.isChecked())
        self.assertFalse(w.auto_reconnect.isChecked())
        self.assertTrue(w.sleep_off.isChecked())
        self.assertEqual(w.doc['name'],'旧版自定义')
        self.assertEqual(snapshot(),before)

    def test_minimum_width_and_long_diagnostics(self):
        from app import STYLE
        from PySide6.QtTest import QTest
        self.reg.run=Login(OLD,self.reg).command
        w=self.window()
        w.setStyleSheet(STYLE)
        w.resize(1120,720)
        w.show_page(2)
        w.sleep_off.setChecked(True)
        w.show()
        for count in (7,32):
            w.device_detail.setText(('MS912C chip=B7 16 0A port=6'+chr(10))*count+'校验通过')
            QTest.qWait(50)
            self.assertGreaterEqual(w.device_detail.height(),w.device_detail.heightForWidth(w.device_detail.width()))
            self.assertEqual(w.device_scroll.horizontalScrollBar().maximum(),0)
        self.assertGreater(w.device_scroll.verticalScrollBar().maximum(),0)
        self.assertIn(OLD,w.repair_login.toolTip())
        self.assertIn(NEW,w.repair_login.toolTip())

    def test_disabled_hint_and_settings_link(self):
        self.reg.run=self.login.command
        self.reg.approval=bytes([3])+bytes(11)
        w=self.window()
        self.assertTrue(w.run_at_login.isChecked())
        self.assertIn('禁用',w.login_badge.text())
        with patch('startup.QDesktopServices.openUrl',return_value=True) as settings:
            w.login_settings.click()
            self.assertEqual(settings.call_args.args[0].toString(),'ms-settings:startupapps')
        self.reg.approval=bytes([2])+bytes(11)
        w.login_refresh.click()
        self.assertNotIn('禁用',w.login_badge.text())
        self.assertFalse(self.reg.writes)

    def test_failed_migration_rechecks_registry(self):
        self.reg.run=Login(OLD,self.reg).command
        self.reg.deny_write=True
        w=self.window()
        w.repair_login.click()
        self.assertIn('失败',w.login_hint.text())
        self.assertEqual(w.login_snapshot.state,'moved')
        self.reg.deny_read=True
        w.login_refresh.click()
        self.assertFalse(w.run_at_login.isEnabled())
        self.assertTrue(w.repair_login.isHidden())
        self.reg.deny_read=False
        w.login_refresh.click()
        self.assertFalse(w.repair_login.isHidden())

    def test_diagnostics_exclude_both_directories(self):
        self.reg.run=Login(OLD,self.reg).command
        self.reg.approval=bytes([7])+bytes(11)
        w=self.window(True)
        text=make_report(w,ROOT,STUDIO_VERSION)
        self.assertIn('其他目录',text)
        self.assertIn('可能已被 Windows 禁用',text)
        self.assertIn('登录启动参数',text)
        self.assertNotIn('用户 甲',text)
        self.assertNotIn('旧程序',text)
        self.assertFalse(self.reg.writes)

    def attempt(self,w,code,retry):
        def fail(worker,stack):
            worker.stage='枚举 USB 和 HID'
            raise ConnectionIssue(code,'simulated',retry)
        with patch.object(DeviceWorker,'prepare',fail):
            w.connect_timer.stop()
            w.reconnect_device()
            self.assertTrue(w.device.wait(2000))
            APP.processEvents()
        self.assertIsNone(w.device)

    def test_login_missing_pnp_wait_and_timeout(self):
        w=self.window(True)
        w.auto_connect.setChecked(True)
        w.schedule_startup()
        for _ in range(6):
            self.attempt(w,'PNP-MISSING',True)
            self.assertTrue(w.waiting_usb)
            self.assertTrue(w.connect_timer.isActive())
        self.assertEqual(w.attempts_left,4)
        w.login_deadline=time.monotonic()-1
        self.attempt(w,'PNP-MISSING',True)
        self.assertTrue(w.manual_disconnect)
        self.assertFalse(w.connect_timer.isActive())
        self.assertIn('超时',w.device_detail.text())

    def test_login_aborts_on_unverified_screen(self):
        w=self.window(True)
        w.auto_connect.setChecked(True)
        w.schedule_startup()
        self.attempt(w,'PORT',False)
        self.assertTrue(w.manual_disconnect)
        self.assertIsNone(w.login_deadline)
        self.assertFalse(w.connect_timer.isActive())

    def test_cancel_auto_connect_does_not_remove_login(self):
        w=self.window(True)
        w.run_at_login.setChecked(True)
        w.auto_connect.setChecked(True)
        w.schedule_startup()
        self.attempt(w,'PNP-MISSING',True)
        w.auto_connect.setChecked(False)
        self.assertFalse(w.startup_pending)
        self.assertFalse(w.connect_timer.isActive())
        self.assertTrue(self.login.enabled())
        self.assertFalse(load_options(self.root)['auto_connect'])

    def test_invalid_preferences_never_connect(self):
        (self.root/'options.json').write_text('{',encoding='utf8')
        w=self.window(True)
        w.schedule_startup()
        self.assertTrue(w.options_error)
        self.assertFalse(w.connect_timer.isActive())
        self.assertFalse(self.reg.writes)


if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='--probe':
        probe(sys.argv[2])
    else:
        unittest.main()
