"""Real waveform tests of transitions in the local FFmpeg mixer."""
import math
import shutil
import struct
import tempfile
import unittest
import wave
from pathlib import Path

from studio import video
from test_video import wav_bytes

def segment(kind, source_start, source_end, out_start, out_end, volume=None):
    return dict(type=kind,start=source_start,end=source_end,output_start=out_start,output_end=out_end,
                music_start=source_start if kind=="music" else 2.,music_volume=volume,captions=[])

def strength(samples,start,end,freq):
    data=samples[round(start*48000):round(end*48000)]
    real=sum(x*math.cos(2*math.pi*freq*i/48000) for i,x in enumerate(data))
    imag=sum(x*math.sin(2*math.pi*freq*i/48000) for i,x in enumerate(data))
    return math.hypot(real,imag)/len(data)

@unittest.skipUnless(shutil.which("ffmpeg"),"FFmpeg required")
class MusicFadeTests(unittest.TestCase):
    def mix(self, segments, fade=.5, volume=.025, keep_narration_windows=False):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            (d/"music.upload").write_bytes(wav_bytes(8,400))
            (d/"narration.upload").write_bytes(wav_bytes(5,700))
            durations={name:video.normalize(name+".upload",name+".wav",d) for name in ("music","narration")}
            timeline,total=video.validate_timeline({"segments":segments,"notes":""},durations)
            out=video.mix_audio(d,{"music_volume":volume,"music_fade_seconds":fade,"keep_narration_windows":keep_narration_windows},timeline,lambda _:None)
            with wave.open(str(out),"rb") as f:
                self.assertEqual(f.getnframes(),round(total*48000))
                self.assertEqual(f.getnchannels(),2)
                return struct.unpack("<"+"h"*(f.getnframes()*2),f.readframes(f.getnframes()))[::2]

    def test_real_fade_before_and_after_voice(self):
        segs=[segment("music",0,2,0,2),segment("narration",0,2,2,4),segment("music",4,6,4,6)]
        mixed=self.mix(segs)
        level=lambda a,b:strength(mixed,a,b,400)
        high=level(.7,1.2)
        # Music falls before the voice starts, then rises after the voice ends.
        self.assertGreater(level(1.54,1.60), .80*high)
        self.assertTrue(.25*high < level(1.72,1.78) < .75*high)
        self.assertLess(level(1.94,2.0),.12*high)
        self.assertLess(level(2.3,2.6),.06*high)
        self.assertLess(level(4.0,4.06),.12*high)
        self.assertTrue(.25*high < level(4.22,4.28) < .75*high)
        self.assertGreater(level(4.48,4.54),.90*high)
        # Narration remains unaffected during its window, absent outside.
        speak=strength(mixed,2.5,3.5,700)
        self.assertGreater(speak,high*.7)
        self.assertLess(strength(mixed,1.,1.4,700),speak*.02)
        self.assertLess(strength(mixed,4.6,5.,700),speak*.02)

    def test_fade_in_for_music_filling_short_voice(self):
        mixed=self.mix([segment("narration",0,1,0,2),segment("music",4,6,2,4)])
        level=lambda a,b:strength(mixed,a,b,400)
        self.assertLess(level(1.0,1.06),level(1.22,1.28)*.25)
        self.assertLess(level(1.22,1.28),level(1.6,1.9)*.75)
        self.assertGreater(level(1.6,1.9),level(2.2,2.5)*.9)

    def test_custom_volumes_and_short_window(self):
        mixed=self.mix([segment("music",0,1,0,1,.9),segment("music",1,1.2,1,1.2,.1),segment("music",1.2,2.2,1.2,2.2,.9)],fade=2.)
        level=lambda a,b:strength(mixed,a,b,400)
        self.assertGreater(level(.1,.2),level(.94,1.0)*4)
        self.assertGreater(level(1.8,2.),level(1.05,1.15)*4)
        self.assertEqual(len(mixed),round(2.2*48000))

    def test_zero_duration_retains_instant_volume_changes(self):
        mixed=self.mix([segment("music",0,1,0,1),segment("narration",0,1,1,2),segment("music",2,3,2,3)],fade=0)
        level=lambda a,b:strength(mixed,a,b,400)
        self.assertGreater(level(.9,.99),level(1.05,1.15)*15)
        self.assertGreater(level(2.03,2.09),level(1.85,1.95)*15)


    def test_tag_only_mode_keeps_music_low_in_narration_tail(self):
        mixed=self.mix([segment("narration",0,1,0,2),segment("music",4,6,2,4)],keep_narration_windows=True)
        level=lambda a,b:strength(mixed,a,b,400)
        self.assertLess(level(1.3,1.8),level(2.6,3.1)*.06)
        self.assertGreater(level(2.2,2.3),level(1.6,1.8)*5)
        self.assertLess(strength(mixed,1.3,1.8,700),strength(mixed,.2,.7,700)*.01)
