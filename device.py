"""MS912C USB transport, based on the existing user-authored VK03 protocol.
Import is passive. Only an explicit DeviceWorker.start() opens hardware.
"""
import struct, time, queue, threading, os, logging
from contextlib import ExitStack
from panel_match import panel_prefix
from discovery import OUTPUTS, PORT, ConnectionIssue, enumerate_match, check_signature, present_usb, check_nodes, node_summary
from pathlib import Path
from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QImage, QTransform


# UYVY profile based on the MCVKC03 port 5 observations in vk-cool-lite
# f40161a (see licenses/vk-cool-lite-MIT.txt). The port 6 path is independent.
def uyvy_body(rgb):
    from PIL import Image, ImageMath
    # Work on pairs in *physical* scan order. Use signed 32-bit sums so the
    # two pixels share chroma before rounding (limited-range BT.601).
    def pairs(channel):
        even, odd = (Image.frombytes('L',(180,960),rgb[i::6])
                     for i in (channel,channel+3))
        return ImageMath.lambda_eval(lambda c: c['even']+c['odd'], even=even, odd=odd)
    r,g,b = map(pairs,(0,1,2))
    def chroma(cr,cg,cb):
        return ImageMath.lambda_eval(
            lambda c: (c['r']*cr+c['g']*cg+c['b']*cb+(128<<9)+256)>>9,
            r=r,g=g,b=b).convert('L').tobytes()
    out=bytearray(360*960*2)
    out[0::4]=chroma(-38,-74,112)
    out[2::4]=chroma(112,-94,-18)
    # Pillow rounds positive matrix results to nearest, including the 0.5 tie.
    out[1::2]=Image.frombytes('RGB',(360,960),rgb).convert(
        'L',(66/256,129/256,25/256,16)).tobytes()
    return bytes(out)


def encode_frame(image,rotate_180=False,port=PORT):
    if image.width()!=960 or image.height()!=360:raise ValueError('Expected 960x360')
    if port not in (5,6):raise ValueError('Unknown output profile')
    fmt=QImage.Format.Format_RGB888 if port==5 else QImage.Format.Format_BGR888
    physical=image.transformed(QTransform().rotate(-90 if rotate_180 else 90)).convertToFormat(fmt)
    body=bytes(physical.constBits())
    if len(body)!=360*960*3:raise ValueError('Unexpected image stride')
    if port==5:
        body=uyvy_body(body)
        if len(body)!=360*960*2 or b'\xff' in body:
            raise ValueError('Invalid UYVY payload')
    header=bytearray(struct.pack('<I',255)+b'\0\0\0\0');header[5]=360>>4;header[6]=((360&15)<<4)|(960>>8);header[7]=960&255
    return bytes(header)+body.replace(b'\xff',b'\xfe')+bytes([255,192,0,0,0,0,0,0])


def touch_point(data,rotate_180=False):
    if len(data)<7: return None
    if data[1]==0:return ('up',None)
    x=data[3]|data[4]<<8;y=data[5]|data[6]<<8
    if x>4095 or y>4095:return None
    if rotate_180:x,y=4095-x,4095-y
    return ('contact',(y*959/4095,(4095-x)*359/4095))

class DeviceWorker(QThread):
    status=Signal(str);gesture=Signal(str,float,float);failure=Signal(str)
    def __init__(self,parent=None,diagnostic=False):
        super().__init__(parent);self.frames=queue.Queue(1);self.stop_flag=threading.Event();self.control=None;self.touch=None;self.usb=None;self.interface=None;self.reader=None;self.count=0
        self.diagnostic = diagnostic
        self.rotate_180 = False
        self.port = PORT
        self.retryable = False
        self.wait_for_usb = False
        self.issue = ''
        self.error_text = ''
        self.stream_started = None
        self.touch_lost = False
        self.stable_stream = False
        self.report = []
        self.stage = '加载驱动'
        self.initializing = False
        self.sleep_event = threading.Event()
        self.sleep_cancelled = threading.Event()
        self.sleep_until = 0.
        self.sleep_result = ''
        self.last_send_ms = 0.
    def log(self, line):
        self.report.append(line)
        logging.info('USB %s', line)
    def submit(self,image):
        try:self.frames.get_nowait()
        except queue.Empty:pass
        try:self.frames.put_nowait(image.copy())
        except queue.Full:pass
    def stop(self): self.stop_flag.set()
    def feature(self,data):
        packet = b'\0' + bytes(data[:8]).ljust(8, b'\0')
        if self.control.send_feature_report(packet) != len(packet):
            raise RuntimeError('HID 命令未完整发送')
    def read(self,address):
        self.feature([181,address>>8,address&255]);r=self.control.get_feature_report(0,9)
        if len(r)<9:raise RuntimeError('HID状态读取不完整')
        return r[4]
    def write(self,address,value):self.feature([182,address>>8,address&255,value&255])
    def command(self,data,register,pause=.02):
        self.feature(data);time.sleep(pause);end=time.monotonic()+2
        while time.monotonic()<end:
            if self.stage=='睡眠熄屏':
                self.check_sleep_window()
            if self.stop_flag.is_set() and not self.initializing:raise RuntimeError('连接已取消')
            if self.read(register)==0:return
            time.sleep(.005)
        raise RuntimeError('屏幕初始化等待超时')
    def switch_output(self,enabled):
        register,mask,active_high=OUTPUTS[self.port]
        value=self.read(register)
        if self.stage=='睡眠熄屏':
            self.check_sleep_window()
        self.write(register,value|mask if enabled==active_high else value&~mask)

    def initialize(self):
        if self.port not in OUTPUTS:
            raise ValueError('Unknown output profile')
        self.command([166,3,3],0xc558,.01);self.write(0xdeee,1);self.command([166,7,1],0xc454,.1);self.command([166,5,0],0xc555,.01)
        self.switch_output(False);self.command([166,4,0],0xc555);time.sleep(.05)
        if self.port==5:
            # Restart the transfer mode after stopping the old stream, before VIC 160.
            self.command([166,3,3],0xc558,.01)
        self.command([166,1,1,104,3,192,0x22 if self.port==5 else 0x11,0],0xc555)
        self.command([166,2,160,0,1,104,3,192],0xc557)
        self.command([166,4,1],0xc555)
    def send(self,image,fid):
        frame=image if isinstance(image,bytes) else encode_frame(image,self.rotate_180,self.port)
        if self.stop_flag.is_set() and not self.initializing:
            return
        # Never leave a partial frame solely because the UI requested a disconnect.
        offset=0
        while offset<len(frame):
            n=self.usb.write(4,frame[offset:offset+0x80000],timeout=1500)
            if not 0 < n <= min(0x80000,len(frame)-offset):raise RuntimeError('USB传输中断')
            offset+=n
        if self.usb.write(4,b'',timeout=1500)!=0:
            raise RuntimeError('USB 帧尾写入失败')
        self.feature([166,0,fid,100,0,0,0,0]);self.count+=1
    def read_touch(self):
        down=False;last=(0,0)
        try:
            while not self.stop_flag.is_set() and not self.reader_stop.is_set():
                packet=self.touch.read(64,20)
                if not packet:continue
                parsed=touch_point(packet,self.rotate_180)
                if not parsed:continue
                phase,point=parsed
                if phase=='up':
                    if down:self.gesture.emit('up',*last);down=False
                else:
                    last=point;self.gesture.emit('move' if down else 'down',*point);down=True
        except Exception:
            if not self.stop_flag.is_set() and not self.reader_stop.is_set() and not self.sleep_event.is_set():
                # Let the owning worker report one failure after both transports close.
                self.touch_lost = True
                self.stop_flag.set()
        finally:
            if down:self.gesture.emit('cancel',*last)
    def prepare(self, stack):
        if self.wait_for_usb:
            self.stage='枚举 USB 和 HID'
            check_nodes(present_usb(),self.log)
            self.stage='加载驱动'
        if self.stop_flag.is_set():
            return
        import hid, usb.core, usb.util, usb.backend.libusb0
        dll = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32/libusb0.dll'
        backend = usb.backend.libusb0.get_backend(find_library=lambda _: str(dll))
        if backend is None:
            nodes=present_usb()
            check_nodes(nodes,self.log)
            self.log(node_summary(nodes))
            raise ConnectionIssue('LIBUSB', '缺少或无法加载 64 位 libusb0.dll，请检查兼容驱动。')
        self.stage = '枚举 USB 和 HID'
        match = enumerate_match(stack, hid, usb, backend, self.log,self.stop_flag.wait,diagnostic=self.diagnostic)
        self.usb, self.interface = match.usb, match.interface
        if self.stop_flag.is_set():
            return
        if match.multiple and present_usb()!=match.nodes:
            raise ConnectionIssue('CHANGED','配对期间设备发生变化，未打开控制接口。',True)
        self.stage = '打开控制 HID'
        self.control = hid.device()
        try:
            self.control.open_path(match.control)
        except OSError as exc:
            raise ConnectionIssue('CONTROL-OPEN','无法打开控制 HID。请退出其他屏幕软件并检查设备状态。',True) from exc
        stack.callback(self.control.close)
        self.stage = '读取芯片和端口'
        try:
            self.port=check_signature(self.read, self.log)
            if self.port==5 or match.multiple:
                if not match.exact_endpoint:
                    raise ConnectionIssue('ENDPOINT','此输出需要接口 3 和唯一的 Bulk OUT 04。未初始化。')
                if present_usb()!=match.nodes:
                    raise ConnectionIssue('CHANGED','校验期间设备发生变化，未初始化。',True)
                for _ in range(2):
                    if not panel_prefix(self.control,self.stop_flag):
                        if self.stop_flag.is_set():
                            return
                        self.log('Panel model=unverified')
                        raise ConnectionIssue('MODEL','未能核对 VK03 360×960 型号。已停止连接，请导出诊断报告。')
                self.log('Panel model=VK03-360x960')
            self.log('Video profile=UYVY/22/691216' if self.port==5 else 'Video profile=BGR888/11/1036816')
        except ConnectionIssue:
            raise
        except (OSError,RuntimeError) as exc:
            raise ConnectionIssue('HID-READ',f'芯片或端口读取失败（{exc}），未初始化屏幕。请检查接线和软件占用。') from exc
        if present_usb() != match.nodes:
            raise ConnectionIssue('CHANGED', '校验期间设备发生变化，请重新连接。', True)
        if self.diagnostic or self.stop_flag.is_set():
            return
        self.stage = '打开触摸 HID'
        self.touch = hid.device()
        try:
            self.touch.open_path(match.touch)
        except OSError as exc:
            raise ConnectionIssue('TOUCH-OPEN','无法打开触摸 HID。请退出其他屏幕软件并检查设备状态。',True) from exc
        stack.callback(self.touch.close)
        self.stage = '申请显示接口'
        try:
            usb.util.claim_interface(self.usb, self.interface)
        except OSError as exc:
            raise ConnectionIssue('CLAIM','显示接口申请失败，未初始化屏幕。请核对驱动和软件占用。',True) from exc
        self.stage = '准备首帧'
        # Encoding can fail even for a correctly sized image. Finish it before display disable.
        try:
            first = encode_frame(self.frames.get(timeout=3),self.rotate_180,self.port)
        except queue.Empty as exc:
            raise ConnectionIssue('FRAME','等待首帧超时，未初始化屏幕。') from exc
        except Exception as exc:
            raise ConnectionIssue('FRAME','首帧编码失败，未初始化屏幕。请检查画面设置。') from exc
        if present_usb() != match.nodes:
            raise ConnectionIssue('CHANGED', '初始化前设备发生变化，请重新连接。', True)
        if self.stop_flag.is_set():
            return
        # Honour a disconnect at a frame boundary, not halfway through display enable.
        self.initializing = True
        try:
            self.stage = '初始化屏幕'
            self.initialize()
            self.stage = '发送首帧'
            self.send(first, 1)
            self.stage = '开启画面'
            self.switch_output(True)
            self.command([166, 5, 1], 0xc555, .01)
        finally:
            self.initializing = False

    def request_sleep(self):
        # Only a live, verified stream may handle display commands.
        if self.diagnostic or self.stage != '持续传输' or self.stop_flag.is_set() or self.sleep_event.is_set():
            return False
        self.sleep_until=time.monotonic()+1.0
        self.sleep_result='pending'
        self.sleep_event.set()
        try:
            self.frames.put_nowait(None)
        except queue.Full:
            pass
        return True

    def expire_sleep(self):
        # Never issue a delayed display-disable command on a resumed desktop.
        self.sleep_cancelled.set()

    def check_sleep_window(self):
        if (self.stop_flag.is_set() or self.sleep_cancelled.is_set()
                or time.monotonic()>=self.sleep_until):
            self.sleep_result='expired'
            raise ConnectionIssue('SLEEP-TIMEOUT','熄屏请求已过期，已停止后续指令。')

    def blank_display(self):
        self.stage = '睡眠熄屏'
        self.check_sleep_window()
        self.command([166,5,0],0xc555,.01)
        self.check_sleep_window()
        self.switch_output(False)
        # Port 5 uses video off + active-low gate. Keep the port 6 stop separate.
        if self.port==6:
            self.check_sleep_window()
            self.command([166,4,0],0xc555,.01)
        self.log('已发送睡眠关闭显示指令')
        # Read back the same enable bit used by initialize. This cannot verify backlight.
        self.check_sleep_window()
        register,mask,active_high=OUTPUTS[self.port]
        value=self.read(register)
        self.check_sleep_window()
        enabled=bool(value&mask)==active_high
        self.sleep_result='unconfirmed' if enabled else 'confirmed'

    def stream(self):
        self.stage = '持续传输'
        self.stream_started = time.monotonic()
        self.reader_stop = threading.Event()
        self.reader = threading.Thread(target=self.read_touch, daemon=True)
        self.reader.start()
        self.status.emit('已连接 · 960 × 360')
        fid = 0
        try:
            while not self.stop_flag.is_set():
                try:
                    image = self.frames.get(timeout=.5)
                except queue.Empty:
                    continue
                if self.sleep_event.is_set():
                    self.reader_stop.set()
                    self.blank_display()
                    break
                start=time.perf_counter()
                self.send(image, fid)
                elapsed=(time.perf_counter()-start)*1000
                self.last_send_ms=elapsed if not self.last_send_ms else .8*self.last_send_ms+.2*elapsed
                if not self.stop_flag.is_set() and time.monotonic()-self.stream_started>=30:
                    self.stable_stream=True
                fid ^= 1
        finally:
            self.reader_stop.set()
            self.reader.join(timeout=1)

    def report_issue(self,issue):
        self.issue=issue.code
        self.retryable=issue.retry
        self.log(str(issue))
        if issue.code in ('DISPLAY','EARLY-LOSS','STREAM','TOUCH-LOST'):
            # Post-failure observation only. Never reset hardware or issue recovery writes.
            try:
                self.log(node_summary(present_usb(),'After'))
            except Exception:
                self.log('After PnP unavailable')
        self.error_text=str(issue)
        self.failure.emit(self.error_text)

    def run(self):
        try:
            with ExitStack() as stack:
                self.prepare(stack)
                if self.stop_flag.is_set():
                    return
                if self.diagnostic:
                    self.log('校验通过，未初始化、未发送画面。')
                else:
                    self.stream()
            if self.touch_lost:
                self.report_issue(ConnectionIssue('TOUCH-LOST','触摸连接中断，请检查触摸设备状态。',True))
        except Exception as exc:
            if self.stage in ('初始化屏幕', '发送首帧', '开启画面'):
                issue=ConnectionIssue('DISPLAY',f'{self.stage}失败。已停止自动重试，请先导出诊断报告并检查设备管理器。')
            elif self.stop_flag.is_set() and not self.touch_lost:
                return
            elif isinstance(exc,ConnectionIssue) and exc.code=='SLEEP-TIMEOUT':
                issue=exc
            elif self.sleep_event.is_set() and (self.stage=='睡眠熄屏' or
                    (self.stage=='持续传输' and self.count>1)):
                self.sleep_result='failed'
                issue=ConnectionIssue('SLEEP-USB','睡眠时设备通信中断，无法确认显示是否已关闭。')
            elif self.touch_lost:
                issue=ConnectionIssue('TOUCH-LOST','触摸连接中断，请检查触摸设备状态。',True)
            elif isinstance(exc, ConnectionIssue):
                issue=exc
            elif self.stage=='持续传输':
                if self.count<=1:
                    issue=ConnectionIssue('EARLY-LOSS','开启画面后未能继续传输。已停止自动重试，请先导出诊断报告。')
                else:
                    issue=ConnectionIssue('STREAM','画面传输中断，请检查 USB 连接和其他屏幕软件。',True)
            else:
                issue=ConnectionIssue('FAILED',f'{self.stage}失败（{exc or type(exc).__name__}）。请检查驱动和连接。')
            self.report_issue(issue)
        finally:
            self.stop_flag.set()
