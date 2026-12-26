"""Independent scalar reference, known colour pairs and mock-only USB traces."""
import random
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from device import DeviceWorker,encode_frame,QImage
from diagnostics import safe_usb

HEAD=b'\xff\0\0\0\0\x16\x83\xc0'
TAIL=b'\xff\xc0'+bytes(6)

def reference(raw,flip):
    yuv=bytearray(HEAD)
    bgr=bytearray(HEAD)
    def y(r,g,b):
        return 16+((66*r+129*g+25*b+128)//256)
    for x in (range(959,-1,-1) if flip else range(960)):
        for row in (range(0,360,2) if flip else range(359,0,-2)):
            pos=(row*960+x)*3
            other=pos+(2880 if flip else -2880)
            r,g,b=raw[pos:pos+3]
            R,G,B=raw[other:other+3]
            u=128+((-38*(r+R)-74*(g+G)+112*(b+B)+256)//512)
            v=128+((112*(r+R)-94*(g+G)-18*(b+B)+256)//512)
            yuv.extend((u,y(r,g,b),v,y(R,G,B)))
            bgr.extend((b,g,r,B,G,R))
    return bytes(yuv)+TAIL, HEAD+bytes(bgr[8:]).replace(b'\xff',b'\xfe')+TAIL


class Profiles(unittest.TestCase):
    def test_both_profiles_all_pixels_and_orientation(self):
        data=random.Random(501).randbytes(360*960*3)
        im=QImage(data,960,360,2880,QImage.Format_RGB888)
        for flip in (False,True):
            yuv,bgr=reference(data,flip)
            self.assertTrue(encode_frame(im,flip,5)==yuv)
            self.assertTrue(encode_frame(im,flip,6)==bgr)
            self.assertNotIn(255,yuv[8:-8])

    def test_colour_card(self):
        img=QImage(960,360,QImage.Format_RGB32)
        img.fill(0xff000000)
        img.setPixel(0,359,0xffffffff)
        for i,c in enumerate([0xffff0000,0xff00ff00,0xff0000ff]):
            for j in (357,356):
                img.setPixel(0,j-2*i,c)
        f=encode_frame(img,port=5)
        self.assertEqual(len(f),691216)
        self.assertEqual(f[:8],HEAD)
        self.assertEqual(f[-8:],TAIL)
        self.assertEqual(f[8:24],bytes([128,235,128,16,90,82,240,82,
                                       54,144,34,144,240,41,110,41]))

    def test_unknown_port_never_starts(self):
        w=DeviceWorker()
        w.port=7
        w.command=MagicMock()
        with self.assertRaises(ValueError):w.initialize()
        w.command.assert_not_called()
        with self.assertRaises(ValueError):encode_frame(QImage(960,360,QImage.Format_RGB32),port=7)

    def test_broken_tail_not_committed(self):
        w=DeviceWorker()
        w.usb=MagicMock()
        w.port=5
        w.feature=MagicMock()
        w.usb.write.side_effect=[524288,166928,1]
        with self.assertRaises(RuntimeError):w.send(bytes(691216),1)
        w.feature.assert_not_called()
        self.assertEqual(w.count,0)

    def test_diagnostic_profiles_exclude_free_text(self):
        fields=['Video profile=UYVY/22/691216','Video profile=BGR888/11/1036816']
        self.assertEqual(safe_usb(fields+[fields[0]+' serial', 'Video profile=unknown']),tuple(fields))
