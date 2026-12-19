"""Verify source continuity independently of gain and real FFmpeg mix."""
import array
import math
import shutil
import tempfile
import unittest
import wave
from pathlib import Path

from studio import video
from test_music_fades import segment, strength
from test_video import wav_bytes

RATE = video.SAMPLE_RATE

def timeline(segments, music_duration=12):
    return video.validate_timeline({"segments":segments,"notes":""},
                                   {"music":music_duration,"narration":10})[0]

def marker_music(path, seconds):
    # Distinct constant per second makes the chosen source directly observable.
    with wave.open(str(path),"wb") as f:
        f.setnchannels(2); f.setsampwidth(2); f.setframerate(RATE)
        for second in range(seconds):
            f.writeframes(array.array("h",[1000*(second+1),1000*(second+1)]*RATE).tobytes())

def at(wav, t):
    with wave.open(str(wav),"rb") as f:
        f.setpos(round(t*RATE))
        return array.array("h",f.readframes(1))[0]

def seg(kind,a,b,start,end):
    v=segment(kind,a,b,start,end)
    v["music_start"]=0  # old GPT plan restarts every voice
    return v

class MusicContinuityTests(unittest.TestCase):
    def test_first_middle_and_last_voice_connect_to_selected_song_cuts(self):
        tl=timeline([seg("narration",0,2,0,2),seg("music",4,5,2,3),
            seg("narration",2,3,3,4),seg("narration",3,5,4,6),
            seg("music",10,11,6,7),seg("narration",5,6,7,8)])
        runs=video.music_bed_runs(tl,12*RATE)
        self.assertEqual(len(runs),5) # consecutive voices share a clock
        self.assertEqual(runs[0]["source"],2*RATE)
        self.assertEqual(runs[2]["source"],5*RATE)
        self.assertEqual(runs[2]["next_source"],7*RATE)
        self.assertEqual(runs[4]["source"],11*RATE)
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            marker_music(d/"music.wav",12)
            out=video.make_music_bed(d,tl)
            self.assertEqual(at(out,.2),3000) # pre-roll for 4s source highlight
            self.assertEqual(at(out,2.2),5000) # exact first selected music
            self.assertEqual(at(out,3.2),6000) # continuation after highlight
            self.assertEqual(at(out,5.8),10000) # pre-roll for second highlight
            self.assertEqual(at(out,6.2),11000) # exact second highlight
            self.assertEqual(at(out,7.2),12000) # continuation after last highlight
            run=runs[2]
            center=(run["fade_start"]+run["fade_end"])/2/RATE
            t=3+center
            a=1000*(math.floor(5+center)+1)
            b=1000*(math.floor(7+center)+1)
            self.assertAlmostEqual(at(out,t),(a+b)/2,delta=5)
            with wave.open(str(out),"rb") as f:
                self.assertEqual(f.getnframes(),8*RATE)

    def test_no_jump_when_source_already_continuous(self):
        tl=timeline([seg("music",2,3,0,1),seg("narration",0,2,1,3),
                     seg("music",5,6,3,4)])
        runs=video.music_bed_runs(tl,12*RATE)
        self.assertEqual(runs[1]["source"],3*RATE)
        self.assertNotIn("next_source",runs[1])
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp);marker_music(d/"music.wav",12)
            out=video.make_music_bed(d,tl)
            with wave.open(str(d/"music.wav"),"rb") as f, wave.open(str(out),"rb") as result:
                f.setpos(2*RATE)
                self.assertEqual(result.readframes(4*RATE),f.readframes(4*RATE))

    def test_narration_only_uses_one_clock_and_wraps_when_unavoidable(self):
        tl=timeline([seg("narration",0,2,0,2),seg("narration",2,4,2,4)],music_duration=3)
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp);marker_music(d/"music.wav",3)
            out=video.make_music_bed(d,tl)
            self.assertEqual(at(out,1.5),2000)
            self.assertEqual(at(out,2.5),3000)
            self.assertLess(abs(at(out,2.9999)),100)
            self.assertLess(abs(at(out,3.0001)),100)
            self.assertEqual(at(out,3.5),1000)
            with wave.open(str(out),"rb") as f:self.assertEqual(f.getnframes(),4*RATE)

    def test_early_highlight_has_bounded_preroll(self):
        tl=timeline([seg("narration",0,3,0,3),seg("music",.5,1.5,3,4)],music_duration=4)
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp);marker_music(d/"music.wav",4)
            out=video.make_music_bed(d,tl)
            self.assertEqual(at(out,2.8),1000)
            self.assertEqual(at(out,3.2),1000)
            self.assertEqual(at(out,3.7),2000)
            with wave.open(str(out),"rb") as f:self.assertEqual(f.getnframes(),4*RATE)

    @unittest.skipUnless(shutil.which("ffmpeg"),"FFmpeg required")
    def test_real_mix_uses_anchored_music_not_old_start(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            # 0–2s: 200 Hz, 2–4s: 400 Hz, 4–6s: 600 Hz.
            with wave.open(str(d/"music.wav"),"wb") as f:
                f.setnchannels(2);f.setsampwidth(2);f.setframerate(RATE)
                for hz in (200,400,600):
                    raw=array.array("h")
                    for n in range(2*RATE):
                        sample=round(1500*math.sin(2*math.pi*hz*n/RATE))
                        raw.extend([sample,sample])
                    f.writeframesraw(raw.tobytes())
            (d/"narration.upload").write_bytes(wav_bytes(4,700))
            video.normalize("narration.upload","narration.wav",d)
            tl=timeline([seg("narration",0,2,0,2),seg("music",4,5,2,3)],music_duration=6)
            def mix(mode):
                path=video.mix_audio(d,{"music_volume":.1,"music_fade_seconds":.5,"music_bed_mode":mode},tl,lambda _:None)
                with wave.open(str(path),"rb") as f:
                    self.assertEqual(f.getnframes(),3*RATE)
                    return array.array("h",f.readframes(f.getnframes()))[::2]
            continuous=mix("continuous")
            manual=mix("manual")
            # Continuous mode runs source 2–4s under voice, instead of 0–2s.
            self.assertGreater(strength(continuous,.4,1.4,400),strength(continuous,.4,1.4,200)*10)
            self.assertGreater(strength(manual,.4,1.4,200),strength(manual,.4,1.4,400)*10)
            # The exact sung excerpt and speech remain at the same video times.
            self.assertGreater(strength(continuous,2.6,2.9,600),500)
            self.assertAlmostEqual(strength(continuous,.4,1.4,700),strength(manual,.4,1.4,700),delta=3)
