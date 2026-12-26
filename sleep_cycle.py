"""Sleep hand-off between Windows notifications, USB release and the existing retry timer."""
import ctypes
from PySide6.QtCore import QTimer
from collections import deque
from datetime import datetime

SUSPEND=4
USER_RESUME=7
AUTO_RESUME=18


def last_input():
    # Session-local input time only. Do not capture keys, mouse coordinates or text.
    data=(ctypes.c_uint32*2)(8,0)
    return data[1] if ctypes.windll.user32.GetLastInputInfo(ctypes.byref(data)) else None

POWER_NOTES={
    'suspend':'已收到睡眠通知，正在关闭小屏显示',
    'paused':'睡眠前暂停连接任务，未发送熄屏指令',
    'confirmed':'已读回显示关闭标志，实际背光状态需实机确认',
    'unconfirmed':'已发送熄屏指令，未确认显示关闭标志',
    'failed':'熄屏期间 USB 通信中断，未确认显示状态',
    'expired':'熄屏超时，已取消未执行的指令',
    'background':'系统自动唤醒，等待用户操作后再恢复小屏',
    'wake':'已收到交互唤醒通知',
    'release':'等待旧连接释放，暂不打开新连接',
    'verify':'正在等待唤醒后的设备校验',
    'continue':'唤醒后继续原连接任务',
    'usb':'正在等待显示和触摸设备重新出现',
    'retry':'接口暂未就绪，稍后重新校验',
    'restored':'唤醒后校验通过，已重新启动画面和触摸线程',
    'stopped':'恢复已暂停，请查看连接提示和诊断报告',
    'cancelled':'已取消唤醒恢复',
}


class SleepCycle:
    def init_power(self):
        self.suspended=False      # Windows suspend received, no resume yet
        self.wake_pending=False   # wait for both resume and the old worker's finished signal
        self.paused_retry=False   # resume a previous timer without granting a new connection
        self.wake_retry=False     # restoring an explicitly enabled sleep cycle
        self.power_history=deque(maxlen=12)
        self.interaction_timer=QTimer(self)
        self.interaction_timer.setInterval(750)
        self.interaction_timer.timeout.connect(self.check_interaction)
        self.resume_stamp=None

    def check_interaction(self):
        if self.quitting or self.manual_disconnect or not self.suspended:
            self.interaction_timer.stop()
            return
        stamp=last_input()
        if stamp is not None and self.resume_stamp is not None and stamp!=self.resume_stamp:
            self.power_event(USER_RESUME)
        elif stamp is not None:
            self.resume_stamp=stamp

    def note_power(self,code):
        if code not in POWER_NOTES:
            return
        if self.power_history and self.power_history[-1][1]==code:
            return
        now=datetime.now().strftime('%H:%M:%S')
        self.power_history.append((now,code))
        self.sleep_summary.setText(f'{now}  ·  {POWER_NOTES[code]}')
        self.sleep_summary.setVisible(self.sleep_off.isChecked())

    def power_event(self,event):
        if self.quitting or self.manual_disconnect:
            return
        if event==SUSPEND:
            self.interaction_timer.stop()
            if not self.sleep_off.isChecked() or self.suspended:
                return
            if self.wake_pending:
                # Another suspend before the previous worker was released.
                self.suspended=True
                self.note_power('paused')
                return
            worker=self.device
            if worker is None and not self.connect_timer.isActive():
                return
            live=worker is not None and worker.request_sleep()
            if not live and worker is not None and worker.diagnostic:
                # A read-only diagnostic is never converted to a display session.
                return
            self.paused_retry=self.connect_timer.isActive() or (
                not live and (self.wake_retry or self.reconnect_armed or self.attempts_left>0))
            if not live and not self.paused_retry:
                # An unfinished manual connection was never authorized for auto-retry.
                self.disconnect_device()
                self.note_power('cancelled')
                return
            self.connect_timer.stop()
            self.suspended=self.wake_pending=True
            self.clear_touch_state()
            self.connection_controls('取消恢复',True)
            self.note_power('suspend' if live else 'paused')
            if worker is not None:
                if not live:
                    # Do not send display commands to an unverified candidate.
                    worker.stop()
                elif not worker.wait(1200):
                    worker.expire_sleep()
                    if worker.sleep_result=='pending':
                        self.note_power('expired')
            return
        if event==AUTO_RESUME and self.suspended:
            # Windows maintenance can wake a PC without anyone at the desktop.
            if self.device is not None:
                self.device.expire_sleep()
            if not self.interaction_timer.isActive():
                self.resume_stamp=last_input()
                self.interaction_timer.start()
                self.note_power('background')
            return
        if event==USER_RESUME and self.suspended:
            self.interaction_timer.stop()
            self.suspended=False
            self.note_power('wake')
            if self.device is not None:
                self.device.expire_sleep()
                self.note_power('release')
            else:
                self.resume_output()

    def suspend_finished(self,worker):
        if worker.sleep_result in ('confirmed','unconfirmed','failed','expired'):
            self.note_power(worker.sleep_result)
        if worker.issue and not worker.retryable and worker.issue not in ('SLEEP-USB','SLEEP-TIMEOUT'):
            # Do not resurrect a failed signature, ambiguous match or display fault on wake.
            self.suspended=self.wake_pending=self.paused_retry=self.wake_retry=False
            self.end_startup()
            self.manual_disconnect=True
            self.reconnect_armed=False
            self.attempts_left=0
            self.note_power('stopped')
            return
        if self.suspended:
            self.connection_controls('取消恢复',True)
        else:
            self.resume_output()

    def resume_output(self):
        if not self.wake_pending or self.suspended or self.device is not None:
            return
        self.wake_pending=False
        if self.manual_disconnect or self.quitting:
            return
        if self.paused_retry:
            self.paused_retry=False
            allowed=self.auto_reconnect if self.reconnect_armed else self.auto_connect
            if not self.wake_retry and not allowed.isChecked():
                self.disconnect_device()
                self.note_power('cancelled')
                return
            self.note_power('continue')
        else:
            self.reconnect_armed=False
            self.retry_count=0
            self.attempts_left=4
            self.wake_retry=True
            self.note_power('verify')
        self.schedule_retry('唤醒后重新校验…',1500)

    def retry_wake(self,worker):
        if worker.issue=='PNP-MISSING':
            # A returning device may take longer than the normal startup retry window.
            self.waiting_usb=True
            self.note_power('usb')
            self.schedule_retry('等待 USB 设备…',8000)
            self.device_detail.setText(self.last_error+'\n每 8 秒检查一次设备列表。点击「取消连接」可停止等待。')
            return True
        if self.attempts_left>0:
            self.attempts_left-=1
            self.note_power('retry')
            self.schedule_retry('等待设备就绪…',4000)
            return True
        return False

