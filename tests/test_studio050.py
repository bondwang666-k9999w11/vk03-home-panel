import json, tempfile, unittest, os, sys, time
from pathlib import Path
os.environ['QT_QPA_PLATFORM']='offscreen'
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6.QtTest import QTest
from app import QApplication, Studio
from model import widget, document
from preferences import load_options
from hardware import Readings, parse_line
from telemetry import SensorFilter

APP=QApplication.instance() or QApplication([])


def packet(**values):
    event=dict(values=values, sources={k:'test' for k in values},state='ok',admin=True,pawn=True)
    return parse_line(json.dumps(event))[3]


class SamplingTests(unittest.TestCase):
    def test_input_rejection(self):
        self.assertEqual(packet(cpu_temp=0,ram_temp=999,gpu_fan=-1,cpu_power=0,gpu=True,
                                gpu_temp=float('nan'),gpu_power='0'),{'sources':{}})
        self.assertEqual(packet(gpu_fan=0)['gpu_fan'],0)
        for bad in ['[]','{','{"state":"ok"}']:
            with self.assertRaises(ValueError):
                parse_line(bad)

    def test_two_real_readings_and_expiry(self):
        s=Readings()
        s.accept('native',packet(cpu_temp=51,ram_temp=41),10)
        for t in (10.1,10.2,10.3):
            s.accept('fallback',{'sources':{}},t)
            self.assertIsNone(s.combined(t)['ram_temp'])
        s.accept('native',packet(cpu_temp=53,ram_temp=42),11)
        self.assertEqual(s.combined(11)['ram_temp'],42)
        self.assertIsNone(s.combined(18)['cpu_temp'])
        s.accept('native',packet(ram_temp=52),19)
        self.assertIsNone(s.combined(19)['ram_temp'])

    def test_suppression_and_failover(self):
        s=Readings()
        for t in (1,2):
            s.accept('native',packet(**{k:30 for k in SensorFilter.limits}),t)
        self.assertEqual(s.skip(2),dict(skip_gpu=True,skip_wmi=True))
        s.accept('fallback',dict(cpu_temp=50,sources={'cpu_temp':'WMI'}),6)
        self.assertEqual(s.combined(6)['cpu_temp'],30)
        self.assertEqual(s.combined(9)['cpu_temp'],50)
        self.assertEqual(s.sources['cpu_temp'],'WMI')
        self.assertEqual(s.skip(9),{})

    def test_empty_native_never_hides_backup(self):
        s=Readings()
        s.accept('fallback',dict(gpu_temp=49,sources={'gpu_temp':'NVIDIA'}),2)
        s.accept('native',packet(cpu_temp=44),2)
        self.assertEqual(s.combined(2)['gpu_temp'],49)
        self.assertEqual(s.sources['cpu_temp'],'内置 · test')


class StudioMonitorTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.w=w=Studio(self.tmp.name,False)
        w.frame_timer.stop()
        w.poll.stop()

    def tearDown(self):
        self.w.sensor_reader.close()
        self.w.quitting=True
        self.w.tray.hide()
        self.w.close()
        self.w.deleteLater()
        APP.processEvents()
        self.tmp.cleanup()

    def test_native_to_frame_and_settings(self):
        w=self.w
        self.assertIsNone(w.sensor_reader.process)
        w.doc=document('纯背景')
        w.doc['widgets']=[widget('cpu_temp',0,0)]
        w.rebuild()
        blank=w.render_frame().copy()
        w.receive_sensors(packet(cpu_temp=51,ram_temp=45))
        self.assertNotEqual(blank,w.render_frame())
        self.assertIn('51',w.sensor_rows['cpu_temp'][0].text())
        w.receive_state(dict(sources={},media={'status':'Playing','title':'Test'}))
        self.assertEqual(w.values['cpu_temp'],51)
        self.assertIsNone(w.values['ram_temp'])
        w.receive_sensors(packet(cpu_temp=51,ram_temp=44))
        self.assertEqual(w.values['ram_temp'],44)
        w.snapshot_time=time.monotonic()-10
        w.refresh_state()
        self.assertEqual(w.values['cpu_temp'],51)
        w.builtin.setChecked(False)
        self.assertEqual(w.render_frame(),blank)
        self.assertFalse(load_options(self.tmp.name)['built_in_sensors'])
        self.assertNotIn('built_in_sensors',w.doc)
        self.assertFalse(w.sensor_retry.isEnabled())

    def test_missing_exe(self):
        w=self.w
        w.sensor_reader.exe=Path(self.tmp.name)/'absent.exe'
        w.sensor_reader.start()
        QTest.qWait(120)
        self.assertIsNone(w.sensor_reader.process)
        self.assertIn('启动失败',w.hardware_note.text())
        w.receive_state(dict(cpu_temp=41,sources={'cpu_temp':'WMI'}))
        self.assertEqual(w.values['cpu_temp'],41)

