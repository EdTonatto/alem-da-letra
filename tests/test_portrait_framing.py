import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from studio import video


class PortraitFramingTests(unittest.TestCase):
    def sample(self,x=0,y=0):
        n=video.BORDER_SAMPLE
        return b"".join(bytes((180,100,70)) if x<=i<n-x and y<=j<n-y else b"\0\0\0"
                        for j in range(n) for i in range(n))

    def test_detect_only_persistent_symmetrical_matte(self):
        self.assertEqual(video.black_border_margins(self.sample(16,24)),(16,24))
        self.assertEqual(video.black_border_margins(self.sample()),(0,0))
        self.assertIsNone(video.black_border_margins(bytes(video.BORDER_SAMPLE**2*3)))
        with patch.object(video,"ffmpeg",side_effect=[self.sample(0,24),self.sample(),self.sample(0,24)]):
            self.assertEqual(video.portrait_video_filter(Path("."),"test.mp4",[0,1,2]),video.CANVAS)
        with patch.object(video,"ffmpeg",side_effect=[self.sample(0,24),self.sample(0,24)]):
            self.assertTrue(video.portrait_video_filter(Path("."),"test.mp4",[0,1]).startswith("crop="))

    @unittest.skipUnless(shutil.which("ffmpeg"),"FFmpeg required")
    def test_landscape_and_anamorphic_sources_fill_portrait_canvas(self):
        with tempfile.TemporaryDirectory() as tmp:
            for source in ["color=red:s=320x180", "color=red:s=180x320,setsar=2"]:
                raw=video.ffmpeg(["-f","lavfi","-i",source,"-vf",video.CANVAS,
                                  "-frames:v","1","-threads","1","-pix_fmt","rgb24","-f","rawvideo","pipe:1"],Path(tmp))
                self.assertEqual(len(raw),1080*1920*3)
                for pixel in (raw[:3],raw[-3:]):
                    self.assertGreater(pixel[0],200)
                    self.assertLess(pixel[1],50)
