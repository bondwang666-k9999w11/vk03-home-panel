import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock,patch
os.environ['QT_QPA_PLATFORM']='offscreen'
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app import QApplication,Studio,STYLE
from model import document,widget,validate,load
from projects import export_bundle,import_bundle
from wheel_menu import center,ring_center,points,pick,linked,wheel_members

APP=QApplication.instance() or QApplication([])
APP.setStyle('Fusion')
APP.setStyleSheet(STYLE)

class WheelTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.w=Studio(self.tmp.name,False)
        self.w.show()
        self.w.frame_timer.stop()
        self.w.poll.stop()
        self.w.bridge=MagicMock()
        self.w.use_template('轮盘快捷')
        self.wheel=self.w.doc['widgets'][3]
        self.keys=linked(self.w.doc,self.wheel)
        for i,v in enumerate(self.keys):
            v.update(target='https://example.org/'+str(i))
        self.w.rebuild(self.wheel['id'])
        self.patcher=patch('os.startfile')
        self.launch=self.patcher.start()
        self.addCleanup(self.patcher.stop)
        APP.processEvents()

    def tearDown(self):
        self.w.quitting=True
        self.w.autosave.stop()
        self.w.tray.hide()
        self.w.close()
        self.w.deleteLater()
        APP.processEvents()
        self.tmp.cleanup()

    def press(self):
        self.w.gesture('down',*center(self.wheel))
        self.assertEqual(self.w.touch_active['kind'],'wheel')
        self.w.touch_active['since']-=1

    def test_select_each_slot_once(self):
        for i,p in enumerate(points(self.wheel,len(self.keys))):
            self.press()
            self.w.gesture('move',*p)
            self.assertIs(self.w.touch_active['chosen'],self.keys[i])
            self.w.gesture('up',*p)
            self.w.gesture('up',*p)
            self.assertIsNone(self.w.touch_active)
            self.launch.assert_called_with(self.keys[i]['target'])
            self.assertEqual(self.launch.call_count,i+1)

    def test_short_tap_center_outside_and_cancel(self):
        p=points(self.wheel,6)[0]
        self.w.gesture('down',*center(self.wheel))
        self.w.gesture('move',*p)
        self.w.gesture('up',*p)
        for phase,end in [('up',center(self.wheel)),('up',(939,33)),('cancel',p)]:
            self.press()
            self.w.gesture('move',*p)
            self.w.gesture(phase,*end)
            self.assertIsNone(self.w.touch_active)
        self.launch.assert_not_called()

    def test_slide_then_hold(self):
        self.w.gesture('down',*center(self.wheel))
        p=points(self.wheel,6)[4]
        self.w.gesture('move',*p)
        self.assertIsNone(self.w.touch_active['chosen'])
        self.w.touch_active['since']-=1
        self.w.tick()
        self.assertIs(self.w.touch_active['chosen'],self.keys[4])
        self.w.gesture('up',*p)
        self.launch.assert_called_once_with(self.keys[4]['target'])

    def test_hidden_and_no_underlying_touch(self):
        self.w.gesture('down',*center(self.keys[0]))
        self.w.gesture('up',*center(self.keys[0]))
        self.launch.assert_not_called()
        self.w.doc['widgets'].insert(0,widget('shutdown',428,18))
        self.w.rebuild()
        self.press()
        self.w.gesture('move',50,240)
        self.w.gesture('move',480,70)
        self.w.gesture('up',480,70)
        self.w.bridge.post.assert_not_called()
        self.assertIsNone(self.w.power_armed)
        self.launch.assert_called_once_with(self.keys[0]['target'])

    def test_shortcut_must_be_unlocked(self):
        for i in (0,1):
            if i==0:self.keys[i]['target_locked']=True
            else:self.keys[i]['target']=''
            self.press()
            p=points(self.wheel,6)[i]
            self.w.gesture('move',*p)
            self.w.gesture('up',*p)
        self.launch.assert_not_called()

    def test_screen_edges(self):
        for n in range(1,9):
            entries=list(range(n))
            for x,y in [(0,0),(864,264),(0,264),(864,0),(432,132),(432,0),(432,264),(45,52)]:
                self.wheel.update(x=x,y=y)
                for i,(px,py) in enumerate(points(self.wheel,n)):
                    self.assertTrue(40<=px<=920 and 40<=py<=320)
                    self.assertEqual(pick(self.wheel,entries,px,py,center(self.wheel)),i,(n,x,y,px,py))
                self.assertIsNone(pick(self.wheel,entries,*center(self.wheel),center(self.wheel)))

    def test_editor_preview_not_sent(self):
        self.w.doc['widgets']=[self.wheel,*self.keys]
        self.w.rebuild(self.wheel['id'])
        idle=self.w.render_frame()
        self.w.wheel_preview(True)
        APP.processEvents()
        self.assertEqual(idle,self.w.render_frame())
        self.w.wheel_preview(False)
        self.press()
        self.assertNotEqual(idle,self.w.render_frame())
        self.w.gesture('cancel',0,0)
        self.assertEqual(idle,self.w.render_frame())

    def test_persist_import_delete_undo(self):
        self.w.change_slot(0,self.keys[2]['id'])
        self.w.save_doc()
        d=load(self.w.config)
        self.assertEqual(d['widgets'][3]['slots'][0],self.keys[2]['id'])
        path=self.w.data/'wheel.vk03'
        export_bundle(path,d)
        imported=import_bundle(path,self.w.data)
        self.assertTrue(all(v['target_locked'] for v in linked(imported,imported['widgets'][3])))
        self.w.layer_selected(6)
        self.w.remove_widget()
        self.assertEqual(len(self.wheel['slots']),5)
        validate(self.w.doc)
        self.w.undo()
        self.assertEqual(len(wheel_members(self.w.doc)),6)

    def test_switch_legacy_and_new(self):
        w=self.w
        w.use_template('影音快捷')
        w.layer_selected(2)
        w.configure_wheel('wheel')
        self.assertEqual(len(w.wheel_hidden),1)
        w.add_wheel_entry()
        self.assertEqual(len(w.wheel_hidden),2)
        w.layer_selected(2)
        w.configure_wheel('drawer')
        self.assertEqual(len(w.wheel_hidden),0)
        self.assertEqual(w.selected()['type'],'drawer')
        w.kind_select.setCurrentIndex(w.kind_select.findData('wheel'))
        w.add_widget()
        self.assertEqual(len(w.wheel_hidden),2)

    def test_no_power_ids_or_duplicates(self):
        v=widget('restart')
        self.w.doc['widgets'].append(v)
        for slots in [[v['id']],['missing'],[self.keys[2]['id']]*2]:
            self.wheel['slots']=slots
            with self.assertRaises(ValueError):validate(self.w.doc)

    def test_window_only_never_controls_unrelated_session(self):
        self.w.receive_state({'sources':{},'media':{'status':'Window','title':'Song - Artist','source':'cloudmusic'}})
        self.assertIn('网易云',self.w.media_info.text())
        self.assertFalse(self.w.render_frame().isNull())
        self.w.execute_widget(self.w.doc['widgets'][0],.5,.76)
        self.w.bridge.post.assert_not_called()

if __name__=='__main__':unittest.main()
