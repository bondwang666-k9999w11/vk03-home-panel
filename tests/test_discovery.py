import sys
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import MagicMock, patch
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from device import DeviceWorker
from discovery import DISPLAY, CHIP, PORT
from PySide6.QtGui import QImage

NODES = frozenset({r'USB\VID_345F&PID_9132\A', r'USB\VID_374A&PID_A401\B'})
CONTROL = dict(path=b'control', interface_number=0, usage_page=0xff00, usage=1)
TOUCH = dict(path=b'touch', interface_number=0, usage_page=13, usage=4)
GOOD = [*CHIP, PORT] * 2


def interface(number=3, addr=4, kind=2):
    obj = MagicMock(bInterfaceNumber=number, bAlternateSetting=0)
    obj.__iter__.return_value = [SimpleNamespace(bEndpointAddress=addr, bmAttributes=kind)]
    return obj


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        def replace(key, **kw):
            return self.stack.enter_context(patch(key, **kw))
        self.lib = replace('usb.backend.libusb0.get_backend', return_value=object())
        self.nodes = replace('discovery.present_usb', return_value=NODES)
        replace('device.present_usb', new=self.nodes)
        self.usb = MagicMock()
        self.usb.get_active_configuration.return_value = [interface(1, 0x84), interface()]
        self.find = replace('usb.core.find', return_value=[self.usb])
        self.dispose = replace('usb.util.dispose_resources')
        self.claim = replace('usb.util.claim_interface')
        self.controls = [dict(CONTROL, path=b'wrong', usage_page=1), CONTROL]
        self.touches = [dict(TOUCH, path=b'wrong', usage=1), TOUCH]
        replace('hid.enumerate', side_effect=lambda *ids: self.controls if ids == DISPLAY else self.touches)
        self.ctrl, self.touch = MagicMock(), MagicMock()
        self.hid = replace('hid.device', side_effect=[self.ctrl, self.touch])
        self.worker = DeviceWorker()
        self.worker.submit(QImage(960, 360, QImage.Format.Format_RGB888))
        self.worker.read = MagicMock(side_effect=GOOD + [0])
        for name in ('initialize', 'write', 'command', 'send', 'stream'):
            setattr(self.worker, name, MagicMock())
        self.errors = []
        self.worker.failure.connect(self.errors.append)

    def blocked(self, code):
        self.worker.run()
        self.assertEqual(len(self.errors), 1, self.worker.report)
        self.assertIn(code, self.errors[0])
        self.worker.initialize.assert_not_called()
        self.worker.write.assert_not_called()
        self.worker.send.assert_not_called()
        self.worker.stream.assert_not_called()

    def test_unique_nonfirst_match(self):
        self.worker.run()
        self.assertFalse(self.errors)
        self.assertTrue(self.find.call_args.kwargs['find_all'])
        self.ctrl.open_path.assert_called_once_with(b'control')
        self.touch.open_path.assert_called_once_with(b'touch')
        self.claim.assert_called_once_with(self.usb, 3)
        self.worker.initialize.assert_called_once()
        self.worker.send.assert_called_once()
        self.ctrl.close.assert_called_once()
        self.touch.close.assert_called_once()
        self.dispose.assert_called_once_with(self.usb)

    def test_diagnosis_only(self):
        self.worker.diagnostic = True
        del self.worker.read
        self.ctrl.send_feature_report.return_value = 9
        self.ctrl.get_feature_report.side_effect = [[0]*4+[n]+[0]*4 for n in GOOD]
        self.worker.run()
        self.assertFalse(self.errors)
        self.assertEqual([args.args[0][1:4] for args in self.ctrl.send_feature_report.call_args_list],
                         [bytes([181, a >> 8, a & 255]) for a in [0xf000, 0xf001, 0xf002, 0x31]] * 2)
        self.claim.assert_not_called()
        self.worker.initialize.assert_not_called()
        self.usb.write.assert_not_called()
        self.ctrl.close.assert_called_once()

    def test_no_driver(self):
        self.lib.return_value = None
        self.blocked('LIBUSB')

    def test_no_windows_display(self):
        self.nodes.return_value = frozenset()
        self.blocked('PNP-MISSING')
        self.assertTrue(self.worker.retryable)

    def test_only_one_driver_for_two_physical_devices(self):
        self.nodes.return_value = NODES | {r'USB\VID_345F&PID_9132\C'}
        self.blocked('MULTIPLE')
        self.hid.assert_not_called()

    def test_many_displays(self):
        self.find.return_value = [self.usb, MagicMock()]
        self.blocked('USB-AMBIGUOUS')
        self.assertEqual(self.dispose.call_count, 2)

    def test_missing_usb(self):
        self.find.return_value = []
        self.blocked('USB-DRIVER')

    def test_wrong_endpoint(self):
        self.usb.get_active_configuration.return_value = [interface(3, 4, 3)]
        self.blocked('ENDPOINT')

    def test_duplicate_control(self):
        self.controls.append(dict(CONTROL, path=b'second'))
        self.blocked('CONTROL')
        self.hid.assert_not_called()

    def test_touch_missing(self):
        self.touches.clear()
        self.blocked('TOUCH')

    def test_unverified_chip(self):
        self.worker.read.side_effect = [0, 22, 10, 6] * 2
        self.blocked('CHIP')
        self.assertEqual(self.worker.read.call_count, 8)
        self.assertFalse(self.worker.retryable)

    def test_unverified_port(self):
        self.worker.read.side_effect = [*CHIP, 7] * 2
        self.blocked('PORT')
        self.claim.assert_not_called()

    def test_unstable(self):
        self.worker.read.side_effect = GOOD[:-1] + [7]
        self.blocked('UNSTABLE')

    def test_short_write(self):
        del self.worker.read
        self.ctrl.send_feature_report.return_value = 2
        self.blocked('未完整发送')

    def test_truncated_hid(self):
        del self.worker.read
        self.ctrl.send_feature_report.return_value = 9
        self.ctrl.get_feature_report.return_value = [0, 1]
        self.blocked('读取不完整')

    def test_hot_swap(self):
        self.nodes.side_effect = [NODES, NODES, frozenset()]
        self.blocked('CHANGED')
        self.dispose.assert_called_once()

    def test_first_frame_failure_is_independent(self):
        self.worker.send.side_effect = OSError('failure during bulk transfer')
        self.worker.run()
        self.assertIn('发送首帧', self.errors[0])
        self.assertFalse(self.worker.retryable)
        self.worker.stream.assert_not_called()
        self.ctrl.close.assert_called_once()
        self.touch.close.assert_called_once()
        self.dispose.assert_called_once()


    def test_partial_then_both_still_checks_chip_twice(self):
        partial=frozenset({r'USB\VID_345F&PID_9132\A'})
        self.nodes.side_effect=[partial,NODES,NODES,NODES]
        self.worker.diagnostic=True
        with patch.object(self.worker.stop_flag,'wait',return_value=False):
            self.worker.run()
        self.assertFalse(self.errors)
        self.assertIn('Initial display=1 touch=0',self.worker.report)
        self.assertEqual(self.worker.read.call_count,8)
        self.worker.initialize.assert_not_called()

    def test_missing_display_only(self):
        self.nodes.return_value=frozenset({r'USB\VID_374A&PID_A401\B'})
        with patch.object(self.worker.stop_flag,'wait',return_value=False) as wait:
            self.blocked('仅发现触摸设备')
        self.assertEqual(wait.call_count,2)
        self.find.assert_not_called()

    def test_partial_replaced_not_allowed(self):
        self.nodes.side_effect=[frozenset({r'USB\VID_345F&PID_9132\REPLACED'}),NODES]
        with patch.object(self.worker.stop_flag,'wait',return_value=False):
            self.blocked('CHANGED')
        self.hid.assert_not_called()

    def test_cancel_during_partial_enumeration(self):
        self.nodes.return_value=frozenset({r'USB\VID_345F&PID_9132\A'})
        def cancel(_):
            self.worker.stop()
            return True
        with patch.object(self.worker.stop_flag,'wait',side_effect=cancel):
            self.worker.run()
        self.assertFalse(self.errors)
        self.find.assert_not_called()
        self.hid.assert_not_called()

    def test_waiting_only_checks_windows_if_absent(self):
        self.worker.wait_for_usb=True
        self.nodes.return_value=frozenset()
        self.blocked('显示和触摸设备均未出现')
        self.lib.assert_not_called()
        self.find.assert_not_called()
        self.hid.assert_not_called()

    def test_duplicate_touch_with_no_display_is_not_transient(self):
        self.nodes.return_value=frozenset({r'USB\VID_374A&PID_A401\B',r'USB\VID_374A&PID_A401\C'})
        self.blocked('MULTIPLE')
        self.assertFalse(self.worker.retryable)

    def test_hid_wrong_vendor_is_rejected(self):
        self.controls[1]=dict(CONTROL,vendor_id=0x1234)
        self.blocked('CONTROL')
        self.assertFalse(self.worker.retryable)

    def test_partial_driver_error_disposes_first_device(self):
        def failing():
            yield self.usb
            raise OSError('driver unavailable')
        self.find.return_value=failing()
        self.blocked('USB-ENUM')
        self.dispose.assert_called_once_with(self.usb)

    def test_control_busy(self):
        self.ctrl.open_path.side_effect=OSError('busy')
        self.blocked('CONTROL-OPEN')
        self.worker.read.assert_not_called()

    def test_touch_busy_disposes_control(self):
        self.touch.open_path.side_effect=OSError('busy')
        self.blocked('TOUCH-OPEN')
        self.ctrl.close.assert_called_once()
        self.claim.assert_not_called()

    def test_claim_failure(self):
        self.claim.side_effect=OSError('busy')
        self.blocked('CLAIM')
        self.ctrl.close.assert_called_once()
        self.touch.close.assert_called_once()

    def test_encoding_failure_cannot_disable_display(self):
        with patch('device.encode_frame',side_effect=ValueError('stride')):
            self.blocked('FRAME')
        self.assertFalse(self.worker.retryable)
        self.worker.command.assert_not_called()

    def test_activation_failure_records_only_pnp_counts(self):
        self.nodes.side_effect=[NODES,NODES,NODES,frozenset()]
        self.worker.write.side_effect=OSError('device vanished')
        self.worker.run()
        self.assertEqual(self.worker.issue,'DISPLAY')
        self.assertIn('After display=0 touch=0',self.worker.report)
        self.assertFalse(self.worker.retryable)
        self.worker.initialize.assert_called_once()
        self.worker.send.assert_called_once()
        self.worker.command.assert_not_called()
        self.worker.stream.assert_not_called()
        self.usb.reset.assert_not_called()

    def test_first_transmission_failure_stops(self):
        def early_loss():
            self.worker.stage='持续传输'
            self.worker.count=1
            raise OSError('vanished')
        self.worker.stream.side_effect=early_loss
        self.worker.run()
        self.assertEqual(self.worker.issue,'EARLY-LOSS')
        self.assertFalse(self.worker.retryable)
        self.assertIn('After display=1 touch=1',self.worker.report)

    def test_cancel_during_bulk_finishes_the_frame(self):
        del self.worker.send
        self.worker.usb=self.usb
        self.worker.control=self.ctrl
        self.ctrl.send_feature_report.return_value=9
        def usb_write(endpoint,chunk,timeout):
            self.worker.stop()
            return len(chunk)
        self.usb.write.side_effect=usb_write
        self.worker.send(bytes(0x80000+50),0)
        self.assertEqual([len(c.args[1]) for c in self.usb.write.call_args_list],[0x80000,50,0])
        self.assertEqual(self.worker.count,1)


    def test_returning_device_full_verification_and_bulk_frame(self):
        from device import encode_frame
        self.worker.wait_for_usb=True
        image=QImage(960,360,QImage.Format.Format_RGB888)
        image.fill(0xFFAA44)
        self.worker.submit(image)
        self.ctrl.send_feature_report.return_value=9
        self.usb.write.side_effect=lambda endpoint,chunk,timeout:len(chunk)
        del self.worker.send
        self.worker.run()
        self.assertFalse(self.errors)
        self.assertEqual(self.worker.read.call_count,9)
        self.assertEqual(self.worker.count,1)
        writes=self.usb.write.call_args_list
        self.assertEqual([c.args[0] for c in writes],[4,4,4])
        self.assertEqual(writes[-1].args[1],b'')
        self.assertEqual(b''.join(c.args[1] for c in writes),encode_frame(image))
        self.assertEqual(self.ctrl.send_feature_report.call_args.args[0],bytes([0,166,0,1,100,0,0,0,0]))
        self.worker.stream.assert_called_once()

    def test_returning_device_invalid_port_stays_disconnected(self):
        self.worker.wait_for_usb=True
        self.worker.read.side_effect=[*CHIP,9]*2
        self.blocked('PORT')
        self.claim.assert_not_called()
        self.assertFalse(self.worker.retryable)

    def test_initialization_error_even_if_pnp_check_fails(self):
        self.worker.initialize.side_effect=OSError('display failed')
        self.nodes.side_effect=[NODES,NODES,NODES,OSError('pnp unavailable')]
        self.worker.run()
        self.assertEqual(self.worker.issue,'DISPLAY')
        self.assertFalse(self.worker.retryable)
        self.assertIn('After PnP unavailable',self.worker.report)
        self.worker.send.assert_not_called()
        self.worker.write.assert_not_called()
        self.usb.reset.assert_not_called()

    def test_diagnostic_keeps_discrepant_driver_counts_without_opening(self):
        self.touches=[TOUCH]  # Two control candidates and one touch candidate.
        self.worker.diagnostic=True
        self.nodes.return_value=frozenset()
        self.blocked('PNP-MISSING')
        self.assertIn('PnP display=0 touch=0; libusb=1 HID control=2 touch=1',self.worker.report)
        self.usb.get_active_configuration.assert_not_called()
        self.hid.assert_not_called()
        self.claim.assert_not_called()


    def panel(self,port=5,model=b'MCVKC030360*0960'):
        self.worker.read.side_effect=[*CHIP,port]*2+[0xad,0xaf]
        self.ctrl.send_feature_report.return_value=9
        raw=(b'\x5a\xa5\x1b'+model+b'X1234').ljust(24,b'\0')
        self.ctrl.get_feature_report.side_effect=[b'\x00'+raw[i:i+8] for i in (0,8,16)]*2

    def multiple(self,serial='OTHER',same_hub=False):
        self.nodes.return_value=NODES|{r'USB\VID_345F&PID_9132\OTHER'}
        self.extra=MagicMock(serial_number=serial)
        self.usb.serial_number='A'
        self.find.return_value=[self.extra,self.usb]
        self.controls[0]=dict(CONTROL,path=b'cooler')
        self.touches=[TOUCH]
        api=self.enterContext(patch('panel_match.Parents')).return_value
        api.locate.side_effect=lambda name:name.split('\\')[-1]
        api.parent.side_effect={'A':1,'B':1,'OTHER':1 if same_hub else 2,
                                1:0,2:0,0:0,10:'A',20:'B',30:'OTHER'}.__getitem__
        api.interface.side_effect={b'control':10,b'touch':20,b'cooler':30}.__getitem__
        self.panel(6)

    def test_port5_readonly_double_model(self):
        self.panel()
        self.worker.diagnostic=True
        self.worker.run()
        self.assertFalse(self.errors,self.worker.report)
        self.assertIn('Panel model=VK03-360x960',self.worker.report)
        self.assertNotIn('X1234',str(self.worker.report))
        self.assertEqual([m.args[0] for m in self.ctrl.send_feature_report.call_args_list],
                         [bytes([0,245,0,31,n,0,0,0,0]) for n in (224,232,240)]*2)
        self.claim.assert_not_called()
        self.worker.initialize.assert_not_called()
        self.worker.write.assert_not_called()
        self.worker.send.assert_not_called()

    def test_port5_inverted_screen_switch_preserves_bits(self):
        self.panel()
        del self.worker.initialize
        self.worker.run()
        self.assertFalse(self.errors,self.worker.report)
        self.assertEqual([c.args for c in self.worker.write.call_args_list],
                         [(0xdeee,1),(0xf507,0xaf),(0xf507,0xad)])
        self.worker.stream.assert_called_once()

    def test_port5_full_init_and_followup(self):
        self.panel()
        del self.worker.initialize, self.worker.send
        self.usb.write.side_effect=lambda ep,chunk,timeout:len(chunk)
        img=QImage(960,360,QImage.Format_RGB32)
        img.fill(0xffffffff)
        self.worker.submit(img)
        self.worker.stream.side_effect=lambda:self.worker.send(img,0)
        with patch('device.time.sleep'):
            self.worker.run()
        self.assertFalse(self.errors,self.worker.report)
        self.assertIn('Video profile=UYVY/22/691216',self.worker.report)
        self.assertEqual([c.args[0] for c in self.worker.command.call_args_list],[
            [166,3,3],[166,7,1],[166,5,0],[166,4,0],[166,3,3],
            [166,1,1,104,3,192,34,0],[166,2,160,0,1,104,3,192],[166,4,1],[166,5,1]])
        payloads=[c.args[1] for c in self.usb.write.call_args_list]
        self.assertEqual(list(map(len,payloads)),[524288,166928,0]*2)
        self.assertEqual(payloads[0][8:12],bytes([128,235,128,235]))
        self.assertTrue(payloads[:3]==payloads[3:])
        self.assertEqual([c.args[0][1:4] for c in self.ctrl.send_feature_report.call_args_list[-2:]],
                         [bytes([166,0,1]),bytes([166,0,0])])

    def test_port6_unmodified_init_sequence(self):
        del self.worker.initialize
        self.worker.read.side_effect=GOOD+[0x31,0x21]
        with patch('device.time.sleep'):
            self.worker.run()
        self.assertFalse(self.errors,self.worker.report)
        self.assertIn('Video profile=BGR888/11/1036816',self.worker.report)
        self.assertEqual([c.args[0] for c in self.worker.command.call_args_list],[
            [166,3,3],[166,7,1],[166,5,0],[166,4,0],
            [166,1,1,104,3,192,17,0],[166,2,160,0,1,104,3,192],[166,4,1],[166,5,1]])
        self.assertEqual([c.args for c in self.worker.write.call_args_list],
                         [(0xdeee,1),(0xf005,0x21),(0xf005,0x31)])
        self.assertEqual(len(self.worker.send.call_args.args[0]),1036816)

    def test_bad_uyvy_stops_before_init(self):
        self.panel()
        with patch('device.uyvy_body',return_value=b'bad'):
            self.blocked('FRAME')
        self.worker.command.assert_not_called()

    def test_port5_wrong_panel_size_blocked(self):
        self.panel(model=b'MCVKC030480*0480')
        self.blocked('[MODEL]')
        self.assertFalse(self.worker.retryable)
        self.claim.assert_not_called()

    def test_port5_second_header_short(self):
        self.panel()
        self.ctrl.get_feature_report.side_effect=list(self.ctrl.get_feature_report.side_effect)[:3]+[b'\x00']
        self.blocked('[MODEL]')
        self.claim.assert_not_called()

    def test_port5_unconfirmed_interface(self):
        self.panel()
        self.usb.get_active_configuration.return_value=[interface(2)]
        self.blocked('[ENDPOINT]')
        self.ctrl.send_feature_report.assert_not_called()

    def test_port5_hotplug_before_model(self):
        self.panel()
        self.nodes.side_effect=[NODES,frozenset()]
        self.blocked('[CHANGED]')
        self.ctrl.send_feature_report.assert_not_called()

    def test_unique_siblings_cooler_is_first(self):
        self.multiple()
        self.worker.run()
        self.assertFalse(self.errors,self.worker.report)
        self.claim.assert_called_once_with(self.usb,3)
        self.ctrl.open_path.assert_called_once_with(b'control')
        self.extra.get_active_configuration.assert_not_called()
        self.touch.open_path.assert_called_once_with(b'touch')
        self.assertNotIn('OTHER',str(self.worker.report))

    def test_multi_cannot_guess_by_order_or_chip(self):
        self.multiple(same_hub=True)
        self.blocked('[MULTIPLE]')
        self.hid.assert_not_called()

    def test_multi_duplicate_serial_blocked(self):
        self.multiple(serial='A')
        self.blocked('[MULTIPLE]')
        self.hid.assert_not_called()

    def test_multi_port6_wrong_model(self):
        self.multiple()
        self.panel(6,b'MCVKA010480*0480')
        self.blocked('[MODEL]')
        self.claim.assert_not_called()

    def test_multi_missing_serial_never_selects(self):
        self.multiple()
        self.usb.serial_number=None
        self.blocked('[MULTIPLE]')
        self.hid.assert_not_called()

    def test_multi_stale_usb_descriptor_blocked(self):
        self.multiple(serial='STALE')
        self.blocked('[MULTIPLE]')
        self.assertIn('USB topology=unresolved',self.worker.report)
        self.hid.assert_not_called()

    def test_multi_changed_before_hid(self):
        self.multiple()
        self.nodes.side_effect=[self.nodes.return_value,NODES]
        self.blocked('[CHANGED]')
        self.hid.assert_not_called()

    def test_multi_hotplug_before_claim(self):
        self.multiple()
        nodes=self.nodes.return_value
        self.nodes.side_effect=[nodes,nodes,nodes,NODES]
        self.blocked('[CHANGED]')
        self.claim.assert_not_called()

if __name__ == '__main__':
    unittest.main()
