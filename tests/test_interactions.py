import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import Qt, QPoint
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton
from app import Studio, STYLE
from preferences import Login, load_options, save_options

APP = QApplication.instance() or QApplication([])
APP.setStyle('Fusion')
APP.setStyleSheet(STYLE)


class EditorTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.reg = MagicMock()
        self.values = {}
        def query(key, name):
            if name not in self.values:
                raise FileNotFoundError()
            return self.values[name], 1
        self.reg.QueryValueEx.side_effect = query
        self.reg.SetValueEx.side_effect = lambda key, name, _, kind, data: self.values.update({name: data})
        self.reg.DeleteValue.side_effect = lambda key, name: self.values.pop(name)
        self.login = Login(r'D:\玩家 面板\VK03Studio.exe', self.reg)
        self.open_window()

    def open_window(self):
        self.w = Studio(self.directory.name, False, self.login)
        self.w.show()
        APP.processEvents()
        self.w.poll.stop()
        self.w.frame_timer.stop()

    def close_window(self):
        self.w.quitting = True
        self.w.connect_timer.stop()
        self.w.autosave.stop()
        self.w.tray.hide()
        self.w.close()
        self.w.deleteLater()
        APP.processEvents()

    def tearDown(self):
        self.close_window()
        self.directory.cleanup()

    def test_drag_rename_save_reopen(self):
        w = self.w
        view = w.view.viewport()
        v = w.doc['widgets'][4]
        original = v['x'], v['y']
        start = w.view.mapFromScene(*[float(z + 35) for z in original])
        end = start + QPoint(26, 15)
        QTest.mousePress(view, Qt.LeftButton, Qt.NoModifier, start)
        QTest.mouseMove(view, end, 20)
        QTest.mouseRelease(view, Qt.LeftButton, Qt.NoModifier, end)
        APP.processEvents()
        moved = v['x'], v['y']
        self.assertIs(w.selected(), v)
        self.assertNotEqual(original, moved)
        fields = tuple(w.fields[k].value() for k in ('x', 'y'))
        w.name_field.setFocus()
        w.name_field.selectAll()
        QTest.keyClicks(w.name_field, 'Browser')
        save = next(b for b in w.findChildren(QPushButton) if b.text() == '保存方案')
        QTest.mouseClick(save, Qt.LeftButton)
        APP.processEvents()
        self.close_window()
        self.open_window()
        saved = self.w.doc['widgets'][4]
        print('drag', original, '->', moved, 'fields', fields, 'saved', (saved['x'], saved['y']))
        self.assertEqual((saved['x'], saved['y'], saved['name']), (*moved, 'Browser'))
        self.assertEqual(fields, moved)

    def test_startup_matrix(self):
        for login in (True, False):
            for connect in (False, True):
                with self.subTest(login=login, connect=connect):
                    self.w.run_at_login.setChecked(login)
                    self.w.auto_connect.setChecked(connect)
                    self.w.auto_reconnect.setChecked(False)
                    self.close_window()
                    self.open_window()
                    w = self.w
                    self.assertEqual(w.run_at_login.isChecked(), login)
                    self.assertEqual(self.values.get('VK03Studio'), r'"D:\玩家 面板\VK03Studio.exe" --login' if login else None)
                    self.assertEqual(w.auto_connect.isChecked(), connect)
                    self.assertFalse(w.auto_reconnect.isChecked())
                    w.schedule_startup()
                    self.assertEqual(w.connect_timer.isActive(), connect)
                    with patch.object(w, 'start_device') as start, patch('psutil.process_iter', return_value=[]):
                        if connect:
                            w.connect_timer.stop()
                            w.reconnect_device()
                        self.assertEqual(start.call_count, int(connect))

    def test_cancel_and_failure(self):
        w = self.w
        w.auto_connect.setChecked(True)
        w.schedule_startup()
        w.auto_connect.setChecked(False)
        self.assertFalse(w.connect_timer.isActive())
        self.assertTrue(w.manual_disconnect)
        self.reg.SetValueEx.side_effect = PermissionError('denied')
        w.run_at_login.setChecked(True)
        self.assertFalse(w.run_at_login.isChecked())
        self.assertIn('denied', w.login_hint.text())
        with patch('app.save_options', side_effect=PermissionError('denied')):
            w.auto_connect.setChecked(True)
            self.assertFalse(w.auto_connect.isChecked())
        self.assertFalse(load_options(self.directory.name)['auto_connect'])

    def test_no_login_overwrite_when_removing_other_version(self):
        self.values['VK03Studio'] = '"other.exe" --login'
        self.login.set(False)
        self.assertEqual(self.values['VK03Studio'], '"other.exe" --login')

    def test_diagnostic_end_keeps_error(self):
        w = self.w
        with patch('device.enumerate_match', side_effect=RuntimeError('simulated error')), \
             patch('usb.backend.libusb0.get_backend', return_value=object()):
            w.diagnose_device()
            self.assertTrue(w.device.wait(3000))
            APP.processEvents()
            self.assertIsNone(w.device)
            self.assertIn('simulated error', w.device_detail.text())
            self.assertFalse(w.connect_timer.isActive())


if __name__ == '__main__':
    unittest.main()
