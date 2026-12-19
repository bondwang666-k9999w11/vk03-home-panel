"""Support reports use synthetic device events, never physical hardware or a real clipboard."""
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import MagicMock,patch

os.environ['QT_QPA_PLATFORM']='offscreen'
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app import QApplication,ROOT,STUDIO_VERSION,Studio
from device import DeviceWorker
from diagnostics import Attempt,make_report,safe_usb
from discovery import ConnectionIssue
from report_dialog import ReportDialog

APP=QApplication.instance() or QApplication([])
SECRET=r'C:\Users\PrivateName\Documents\music.mp3?token=SecretValue'
USB=['PnP display=1 touch=1; libusb=1 HID control=1 touch=1',
     'USB interface=3 alt=0 endpoints=[(4, 2)]',
     '控制 HID: interface=0 usage=(65280, 1)','触摸 HID: interface=0 usage=(13, 4)',
     'MS912C chip=B7 16 0A port=6','MS912C chip=B7 16 0A port=6']


class DiagnosticTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        self.enterContext(patch('app.is_admin',return_value=False))
        self.driver=self.enterContext(patch('diagnostics.driver_state',return_value='running'))
        self.files=self.enterContext(patch('diagnostics.checked_executable'))
        self.w=w=Studio(tmp.name,False)
        w.poll.stop()
        w.frame_timer.stop()

    def tearDown(self):
        w=self.w
        w.quitting=True
        w.board.stop()
        w.sensor_reader.close()
        w.tray.hide()
        w.close()
        w.deleteLater()
        APP.processEvents()

    def report(self):
        return make_report(self.w,ROOT,STUDIO_VERSION)

    def test_preview_is_passive_even_with_no_device(self):
        with patch('app.DeviceWorker') as worker,patch('sensor_access.request_uac') as grant, \
             patch('report_dialog.ReportDialog.exec',return_value=0) as show, \
             patch('report_dialog.save_text') as write:
            self.w.export_report.click()
            show.assert_called_once()
            self.assertIn('尚无连接记录',self.report())
            worker.assert_not_called()
            grant.assert_not_called()
            write.assert_not_called()

    def test_privacy_allowlist(self):
        w=self.w
        worker=DeviceWorker(diagnostic=True)
        worker.stage=SECRET
        worker.report=USB+[SECRET,'SN:DEVICE-SERIAL-1234',USB[1]+'\n'+SECRET,
                           '控制 HID: interface=0 usage=(1, 2) '+SECRET]
        w.last_attempt=Attempt.capture(worker,'[PORT] '+SECRET,finished=True)
        w.last_failure=w.last_attempt
        w.doc.update(name=SECRET,media=SECRET)
        w.values['media']={'title':SECRET,'source':SECRET}
        w.load_error=w.options_error=SECRET
        w.login=MagicMock(command=SECRET)
        w.login.current.return_value=SECRET
        w.board.message=SECRET
        w.hardware_note.setText('启动错误 '+SECRET)
        w.receive_state(dict(sources={'cpu_temp':'LibreHardwareMonitor/'+SECRET},cpu_temp=51))
        text=self.report()
        self.assertIn('LibreHardwareMonitor WMI',text)
        self.assertIn('[PORT]',text)
        self.assertEqual(text.count('MS912C chip='),2)
        self.assertEqual(safe_usb(worker.report),tuple(USB))
        for word in ('PrivateName','SecretValue','C:\\','DEVICE-SERIAL','music.mp3'):
            self.assertNotIn(word,text)

    def test_failure_kept_after_successful_diagnostic(self):
        def failing(worker,stack):
            worker.stage='枚举 USB 和 HID'
            worker.log(USB[0])
            raise ConnectionIssue('USB-DRIVER',SECRET)
        def success(worker,stack):
            worker.stage='读取芯片和端口'
            for line in USB:
                worker.log(line)
        w=self.w
        for fn in (failing,success):
            with patch.object(DeviceWorker,'prepare',fn):
                w.diagnose_device()
                self.assertTrue(w.device.wait(2000))
                APP.processEvents()
                self.assertIsNone(w.device)
        text=self.report()
        self.assertIn('校验通过',text)
        self.assertIn('上一次失败记录',text)
        self.assertIn('[USB-DRIVER]',text)
        self.assertIn('枚举 USB 和 HID',text)
        self.assertNotIn('SecretValue',text)

    def test_live_output_no_reprobe(self):
        w=self.w
        worker=DeviceWorker()
        worker.report=USB
        worker.stage='持续传输'
        worker.count=50
        worker.last_send_ms=33.3
        w.send_rate=28.4
        w.device=worker
        try:
            with patch.object(worker,'prepare') as prepare,patch.object(worker,'stop') as stop:
                text=self.report()
                self.assertIn('已连接',text)
                self.assertIn('实测 28.4 FPS',text)
                self.assertIn('33.3 ms/帧',text)
                self.assertIn('触摸 HID',text)
                prepare.assert_not_called()
                stop.assert_not_called()
        finally:
            w.device=None

    def test_missing_driver_authorization_and_stale_values(self):
        w=self.w
        self.driver.return_value='missing'
        self.assertIn('CPU 温度    —  ·  PawnIO 未安装',self.report())
        self.driver.return_value='running'
        w.board.message='已取消授权，基础监控仍可用。'
        self.assertIn('CPU 温度    —  ·  已取消授权',self.report())
        w.receive_sensors({'gpu_fan':0,'sources':{'gpu_fan':'内置 · 显卡风扇最高转速'}})
        self.assertIn('等待下一次采样确认',self.report())
        w.receive_sensors({'gpu_fan':0,'sources':{'gpu_fan':'内置 · 显卡风扇最高转速'}})
        self.assertIn('0 RPM',self.report())
        w.sensors.accept('board',dict(cpu_temp=88,sources={'cpu_temp':'内置 · CPU 封装'}),time.monotonic()-9)
        self.assertNotIn('88.0 °C',self.report())
        self.assertIn('board',w.sensors.cache)
        self.files.side_effect=ValueError(SECRET)
        self.assertIn('文件缺失或校验失败',self.report())
        self.assertNotIn('PrivateName',self.report())

    def test_non_usb_error_and_login_failure(self):
        self.w.login=MagicMock()
        self.w.login.current.side_effect=OSError(SECRET)
        self.w.device_error('检测到原厂软件已运行，已暂停自动连接。')
        text=self.report()
        self.assertIn('[CONFLICT]',text)
        self.assertIn('无法读取',text)
        self.assertNotIn('PrivateName',text)
        worker=DeviceWorker()
        for error,expected in (('[DISPLAY] '+SECRET,'[DISPLAY]'),
                               ('触摸连接中断：'+SECRET,'[TOUCH-LOST]'),(SECRET,'[FAILED]')):
            text='\n'.join(Attempt.capture(worker,error).lines())
            self.assertIn(expected,text)
            self.assertNotIn('PrivateName',text)

    def test_preview_exact_save_and_explicit_copy(self):
        dialog=ReportDialog(self.w,self.report)
        self.assertTrue(dialog.preview.isReadOnly())
        before=dialog.preview.toPlainText()
        self.driver.return_value='missing'
        target=self.folder/'诊断 报告'
        with patch('report_dialog.QFileDialog.getSaveFileName',return_value=(str(target),'')):
            dialog.save_button.click()
        self.assertEqual(target.with_suffix('.txt').read_text(encoding='utf-8-sig'),before)
        dialog.refresh()
        self.assertIn('PawnIO 未安装',dialog.preview.toPlainText())
        with patch('report_dialog.QApplication.clipboard') as clip:
            dialog.copy_report()
            clip.return_value.setText.assert_called_once_with(dialog.preview.toPlainText())
        dialog.close()

    def test_cancel_overwrite_and_write_error(self):
        dialog=ReportDialog(self.w,self.report)
        target=self.folder/'old.txt'
        target.write_text('keep')
        with patch('report_dialog.QFileDialog.getSaveFileName') as choose, \
             patch('report_dialog.QMessageBox.question',return_value=0), \
             patch('report_dialog.save_text') as write:
            choose.return_value=('','')
            dialog.save_report()
            choose.return_value=(str(target.with_suffix('')),'')
            dialog.save_report()
            write.assert_not_called()
            choose.return_value=(str(target),'')
            write.side_effect=OSError(SECRET)
            dialog.save_report()
            self.assertIn('保存失败',dialog.note.text())
            self.assertNotIn('PrivateName',dialog.note.text())
        self.assertEqual(target.read_text(),'keep')
        dialog.close()

