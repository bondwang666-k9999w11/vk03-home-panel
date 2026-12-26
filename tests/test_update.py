import sys, os, tempfile, json, unittest, copy, time
from pathlib import Path
from unittest.mock import MagicMock, patch
from types import SimpleNamespace
os.environ['QT_QPA_PLATFORM']='offscreen'
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app import QApplication, Studio, STYLE, QMessageBox, Qt, QImage, QColor, QPainter
from device import DeviceWorker, encode_frame
from model import document,widget,load,save,validate
from projects import export_bundle
from library import LayoutStore
from telemetry import speed_text, NetworkMeter, SensorFilter
from PySide6.QtCore import QPoint
from PySide6.QtTest import QTest

APP=QApplication.instance() or QApplication([])
APP.setStyle('Fusion')
APP.setStyleSheet(STYLE)


class Logic(unittest.TestCase):
    def test_network(self):
        m=NetworkMeter()
        def nic(x,y):return SimpleNamespace(bytes_sent=x,bytes_recv=y)
        self.assertIsNone(m.sample(0,{'a':nic(100,200)})['upload'])
        self.assertEqual(m.sample(2,{'a':nic(2100,8200),'Loopback':nic(1,1),'b':nic(5,6)}),
                         dict(upload=1000,download=4000))
        self.assertEqual(m.sample(3,{'a':nic(0,12)})['upload'],0)
        self.assertIsNone(m.sample(50,{'a':nic(100,200)})['download'])
        self.assertEqual(speed_text(2e6,'Mbps'),'16.00 Mbps')
        self.assertEqual(speed_text(1e6),'1.00 MB/s')

    def test_filter_stale_or_spurious(self):
        f=SensorFilter()
        s={'cpu_fan':1200,'gpu_power':54,'gpu_fan':0,'ram_temp':999}
        self.assertIsNone(f.sample(s)['cpu_fan'])
        sample=f.sample(s)
        self.assertEqual(sample['gpu_fan'],0)
        self.assertEqual(sample['cpu_fan'],1200)
        self.assertIsNone(sample['ram_temp'])
        self.assertIsNone(f.sample({})['cpu_fan'])
        self.assertIsNone(f.sample(s)['cpu_fan'])

    def test_legacy(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            doc=document()
            doc['widgets'][0]['name']='旧布局'
            for key in ('zoom','pan_x','pan_y'):del doc[key]
            for v in doc['widgets']:
                for k in ('align','vertical','in_drawer','icon_size','auto_icon','target_locked'):
                    v.pop(k,None)
            legacy=root/'scene.json'
            legacy.write_text(json.dumps(doc))
            before=legacy.read_bytes()
            store=LayoutStore(root)
            p=store.current()
            d=load(p)
            self.assertEqual(d['widgets'][3]['align'],'right')
            self.assertEqual(d['widgets'][0]['name'],'旧布局')
            self.assertEqual(store.current(),p)
            d['name']='new'
            save(p,d)
            self.assertEqual(legacy.read_bytes(),before)
            self.assertEqual(len(list(store.entries())),1)

    def test_guard_options(self):
        for key,value in [('zoom',401),('pan_x','0'),('pan_y',110),('fps',60)]:
            d=document()
            d[key]=value
            with self.assertRaises(ValueError):validate(d)
        d=document()
        d['widgets'][1]['vertical']='no'
        with self.assertRaises(ValueError): validate(d)

    def test_sleep_guard_and_sequence(self):
        worker=DeviceWorker()
        self.assertFalse(worker.request_sleep())
        worker.stage='持续传输'
        worker.diagnostic=True
        self.assertFalse(worker.request_sleep())
        worker.diagnostic=False
        worker.read_touch=MagicMock()
        worker.command,worker.read,worker.write=MagicMock(),MagicMock(return_value=0x39),MagicMock()
        self.assertTrue(worker.request_sleep())
        worker.stream()
        self.assertEqual([x.args for x in worker.command.call_args_list],
                         [([166,5,0],0xc555,.01),([166,4,0],0xc555,.01)])
        worker.write.assert_called_once_with(0xf005,0x29)


class NewStudio(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.w=Studio(self.tmp.name,False)
        self.w.show()
        self.w.frame_timer.stop()
        self.w.poll.stop()
        self.w.bridge=MagicMock()
        APP.processEvents()

    def tearDown(self):
        self.w.quitting=True
        self.w.autosave.stop()
        self.w.crop_save.stop()
        self.w.connect_timer.stop()
        self.w.tray.hide()
        self.w.close()
        self.w.deleteLater()
        APP.processEvents()
        self.tmp.cleanup()

    def tap(self,v,x=.5,y=.5):
        px,py=v['x']+x*v['w'],v['y']+y*v['h']
        for phase in ('down','up'):self.w.gesture(phase,px,py)

    def test_import_isolation(self):
        w=self.w
        old=w.config
        w.doc['widgets'][0]['name']='unsaved'
        source=document()
        source['widgets'][4]['target']='https://example.org'
        archive=w.data/'layout.vk03'
        export_bundle(archive,source)
        new=w.import_as_new(archive)
        self.assertEqual(w.config,old)
        self.assertEqual(w.doc['widgets'][0]['name'],'unsaved')
        self.assertEqual(w.library_path(),new)
        self.assertEqual(w.store.current(),old)
        self.assertNotEqual(load(new)['name'],w.doc['name'])
        w.switch_layout(new)
        self.assertEqual(w.store.current(),new)
        self.assertEqual(load(old)['widgets'][0]['name'],'unsaved')
        with patch('os.startfile') as launch:
            self.tap(w.doc['widgets'][4])
            launch.assert_not_called()
            w.layer_selected(4)
            with patch('editor_tools.QMessageBox.question',return_value=QMessageBox.Yes):
                w.unlock_target()
            self.tap(w.doc['widgets'][4])
            launch.assert_called_once_with('https://example.org')
        w.switch_layout(old)
        self.assertEqual(w.doc['widgets'][0]['name'],'unsaved')
        self.assertEqual(len(w.history),1)

    def test_library_crud(self):
        w=self.w
        old=w.config
        w.use_template('影音快捷')
        w.show_page(1)
        self.assertNotEqual(old,w.config)
        w.library_action('copy')
        new=w.library_path()
        self.assertNotEqual(w.config,new)
        with patch('library.QInputDialog.getText',return_value=('旅行',True)):w.library_action('rename')
        self.assertEqual(load(new)['name'],'旅行')
        with patch('library.QMessageBox.question',return_value=QMessageBox.Yes):w.library_action('remove')
        self.assertFalse(new.exists())
        self.assertTrue((w.store.root/'trash'/new.name).is_file())
        self.assertTrue(old.exists())
        self.assertTrue(w.config.exists())

    def test_sliders(self):
        w=self.w
        for i in (1,2):
            w.layer_selected(i)
            w.change_orientation(1)
            v=w.selected()
            self.assertEqual((v['w'],v['h']),(64,270))
            self.assertLessEqual(v['y']+270,360)
            self.tap(v,y=43/270)
            self.assertEqual(w.values['volume'] if i==1 else w.doc['brightness'],100)
            self.tap(v,y=233/270)
            self.assertEqual(w.values['volume'] if i==1 else w.doc['brightness'],0 if i==1 else 10)
            if i==1:
                self.tap(v,y=.06)
                w.bridge.post.assert_called_with('volume.muteToggle')
            w.change_orientation(0)
            self.assertEqual(w.selected()['w'],270)

    def test_music_and_drawer(self):
        w=self.w
        w.use_template('影音快捷')
        media,drawer,shortcut=w.doc['widgets'][0],w.doc['widgets'][2],w.doc['widgets'][-1]
        w.receive_state({'media':None})
        w.render_frame()
        for x,action in ((.16,'previous'),(.5,'toggle'),(.84,'next')):
            self.tap(media,x,.75)
            w.bridge.post.assert_called_with('media.'+action,{'player':'auto'})
        shortcut['target']='https://example.org'
        before=w.render_frame().copy(332,204,104,104)
        self.tap(drawer)
        self.assertTrue(w.collapsed)
        self.assertNotEqual(before,w.render_frame().copy(332,204,104,104))
        with patch('os.startfile') as launch:
            self.tap(shortcut)
            launch.assert_not_called()
            self.tap(drawer)
            self.tap(shortcut)
            launch.assert_called_once_with('https://example.org')
        self.tap(drawer)
        w.doc['widgets'].remove(drawer)
        w.rebuild()
        self.assertFalse(w.collapsed)

    def test_guides(self):
        w=self.w
        w.doc=document('纯背景')
        w.doc['widgets']=[widget('shortcut',340,78)]
        w.rebuild()
        view=w.view.viewport()
        a=w.view.mapFromScene(380.,118.)
        b=w.view.mapFromScene(469.,169.)
        QTest.mousePress(view,Qt.LeftButton,Qt.NoModifier,a)
        QTest.mouseMove(view,b,20)
        self.assertTrue(w.scene.guides)
        self.assertEqual(w.scene.selectedItems()[0].x(),428)
        with_guides=w.render_frame()
        QTest.mouseRelease(view,Qt.LeftButton,Qt.NoModifier,b)
        self.assertFalse(w.scene.guides)
        self.assertEqual(w.render_frame(),with_guides)
        self.assertEqual(w.fields['x'].value(),428)

    def test_crop(self):
        w=self.w
        image=QImage(1920,360,QImage.Format_RGB888)
        image.fill(QColor('blue'))
        p=QPainter(image)
        p.fillRect(0,0,960,360,QColor('red'))
        p.end()
        w.doc['background_only']=True
        w.rebuild()
        w.scene.frame=image
        for n,color in [(100,'red'),(-100,'blue')]:
            w.crop_fields['pan_x'][1].setValue(n)
            self.assertEqual(w.render_frame().pixelColor(480,180),QColor(color))
        w.crop_fields['zoom'][0].setValue(175)
        w.finish_crop()
        w.save_doc()
        self.assertEqual(load(w.config)['zoom'],175)
        w.reset_crop()
        self.assertEqual(w.doc['pan_x'],0)
        self.assertEqual(w.doc['zoom'],100)

    def test_exe_icon(self):
        w=self.w
        w.layer_selected(4)
        w.target.setText(str(Path(os.environ['SystemRoot'])/'System32'/'notepad.exe'))
        w.apply_properties()
        v=w.selected()
        self.assertTrue(v['auto_icon'])
        self.assertTrue(Path(v['icon']).is_file())
        w.extra_change('icon_size',35)
        self.assertEqual(w.selected()['icon_size'],35)
        self.assertFalse(w.render_frame().isNull())

    def test_sensor_selection(self):
        w=self.w
        data={'gpu_power':44.0,'sources':{'gpu_power':'NVIDIA'},'media':None}
        item=w.kind_select.model().item(w.kind_select.findData('gpu_power'))
        self.assertFalse(item.isEnabled())
        w.receive_state(data)
        self.assertFalse(item.isEnabled())
        w.receive_state(data)
        self.assertTrue(item.isEnabled())
        w.receive_state({'sources':{}})
        self.assertFalse(item.isEnabled())
        self.assertIsNone(w.values['gpu_power'])

    def test_resume(self):
        w=self.w
        w.manual_disconnect=False
        w.sleep_off.setChecked(True)
        w.device=MagicMock()
        w.power_event(4)
        w.device.request_sleep.assert_called_once()
        self.assertTrue(w.suspended)
        w.device=None
        w.power_event(18)
        self.assertFalse(w.connect_timer.isActive())
        w.power_event(7)
        self.assertTrue(w.connect_timer.isActive())
        w.disconnect_device()
        self.assertFalse(w.connect_timer.isActive())
        self.assertFalse(w.wake_retry)

    def test_default_templates(self):
        w=self.w
        for name in ('日常控制','影音快捷','轻量监控','纯背景'):
            w.doc=validate(document(name))
            w.rebuild()
            self.assertEqual(len(encode_frame(w.render_frame())),1036816)
        w.doc['widgets']=[widget('cpu_fan'),widget('upload'),widget('gpu_power')]
        w.rebuild()
        w.values.update(cpu_fan=1220,upload=1520000,gpu_power=38)
        w.render_frame()


if __name__=='__main__':unittest.main()
