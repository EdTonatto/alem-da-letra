import json
import tempfile
import unittest
import uuid
import wave
from pathlib import Path
from unittest.mock import patch
from studio import cloud_audio, cloud_sync, local_relay

class CloudAudioTests(unittest.TestCase):
    def test_registered_wav_range_and_metadata(self):
        pid=str(uuid.uuid4())
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            with wave.open(str(d/"music.wav"),"wb") as wav:
                wav.setparams((1,2,8000,0,"NONE","not compressed"))
                wav.writeframes(b"\x00\x00"*8000)
            p={"id":pid,"video_type":"meaning","music_tracks":[{"id":"A","name":"Synthetic"},{"id":"../x","name":"Invalid"}]}
            class WS:
                def __init__(self):self.messages=[]
                def send(self,x):self.messages.append(x)
            with patch.object(cloud_audio.vr,"folder",return_value=d),patch.object(cloud_audio.vr,"all_projects",return_value=[p]),patch.object(local_relay,"DATA",d):
                sources=cloud_audio.metadata(p)
                self.assertEqual(set(sources),{"A"})
                self.assertNotIn("path",sources["A"])
                self.assertEqual(sources,cloud_audio.metadata(p))
                ws=WS();session=local_relay.Session(ws);tid=str(uuid.uuid4())
                session.handle(json.dumps({"id":tid,"op":"open","kind":"project_audio","file_id":sources["A"]["id"],"range":"bytes=0-43"}))
                meta=json.loads(ws.messages[-1]);self.assertEqual(meta["mime"],"audio/wav")
                session.handle(json.dumps({"id":tid,"op":"read","limit":44}))
                self.assertEqual(ws.messages[-1][36:40],b"RIFF")
                session.handle(json.dumps({"id":tid,"op":"open","kind":"project_audio","file_id":str(uuid.uuid4()),"range":None}))
                self.assertEqual(json.loads(ws.messages[-1])["status"],404)
                session.close_all()

    def test_caption_edit_preserves_existing_options(self):
        pid=str(uuid.uuid4());timeline={"segments":[],"notes":""}
        p={"id":pid,"revision":7,"video_type":"meaning","music_volume":.12,"caption_settings":{"mode":"classic"}}
        t={"kind":"caption_edit","payload":{"id":pid,"revision":7,"edit":{"timeline":timeline,"caption_settings":{"mode":"pop","music_mode":"karaoke","font":"Verdana","size":72,"position":"middle","highlight":"#112233","words_per_group":4}}}}
        with patch.object(cloud_sync.video_routes,"load",return_value=p),patch.object(cloud_sync.video_routes,"save_timeline") as save:
            status,_=cloud_sync.action(t);self.assertEqual(status,"done")
            req=save.call_args.args[1]
            self.assertEqual(req.caption_settings.mode,"pop")
            self.assertEqual(req.caption_settings.music_mode,"karaoke")
            self.assertEqual(req.music_volume,.12)
            t["payload"]["edit"]["caption_settings"]["font"]="invalid"
            with self.assertRaises(ValueError):cloud_sync.action(t)

    def test_quiz_source_and_caption_settings(self):
        pid=str(uuid.uuid4());asset="audio-"+uuid.uuid4().hex
        p={"id":pid,"revision":3,"video_type":"quiz","quiz_ticks":False,"quiz_voice_gain":-4}
        t={"kind":"caption_edit","payload":{"id":pid,"revision":3,"edit":{"cuts":{},"caption_settings":{"captions":True,"karaoke":False,"theme":"arcade","renderer":"motion"}}}}
        with patch.object(cloud_sync.video_routes,"load",return_value=p),patch.object(cloud_sync.quiz_routes,"save") as save:
            cloud_sync.action(t);req=save.call_args.args[1]
            self.assertEqual(req.theme,"arcade");self.assertFalse(req.karaoke);self.assertFalse(req.ticks);self.assertEqual(req.voice_gain,-4)
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp);(d/(asset+".wav")).write_bytes(b"data")
            p["quiz_assets"]=[{"id":asset},{"id":"../private"}]
            with patch.object(cloud_audio.vr,"folder",return_value=d):
                self.assertEqual(set(cloud_audio.metadata(p)),{asset})

if __name__=="__main__":unittest.main()
