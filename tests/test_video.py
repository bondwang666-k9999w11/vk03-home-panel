"""Decode the two-color fixture with an isolated event loop and no USB or audio."""
import os
import sys
import unittest
from pathlib import Path
os.environ['QT_QPA_PLATFORM']='offscreen'
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import QEventLoop, QTimer, QUrl
from PySide6.QtWidgets import QApplication
from PySide6.QtMultimedia import QMediaPlayer, QVideoSink


class VideoTests(unittest.TestCase):
    def test_decode(self):
        app=QApplication.instance() or QApplication([])
        loop=QEventLoop()
        player=QMediaPlayer()
        sink=QVideoSink()
        player.setVideoSink(sink)
        colors=set()
        errors=[]

        def frame(v):
            if v.isValid():
                im=v.toImage()
                colors.add(im.pixelColor(im.width()//2,im.height()//2).name())
                if len(colors)>=2:
                    loop.quit()

        sink.videoFrameChanged.connect(frame)
        player.errorOccurred.connect(lambda *args:errors.append(player.errorString()))
        timer=QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(loop.quit)
        timer.start(4200)
        try:
            player.setSource(QUrl.fromLocalFile(str(Path(__file__).parent/'fixtures/two-colors.avi')))
            player.play()
            loop.exec()
        finally:
            timer.stop()
            player.stop()
            player.setVideoSink(None)
        self.assertGreaterEqual(len(colors),2,errors)


if __name__=='__main__':
    unittest.main()
