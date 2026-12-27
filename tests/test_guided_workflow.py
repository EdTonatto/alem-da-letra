import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException, UploadFile
from studio import ai_routes as ai, media_routes as media, video_routes as videos, app
import io

class GuidedWorkflowTests(unittest.TestCase):
    def test_stage_validation_and_persistence(self):
        with tempfile.TemporaryDirectory() as td,patch.object(ai,"DATA",Path(td)),patch.object(media,"MEDIA",Path(td)/"media"):
            ident=uuid.uuid4();mid=uuid.uuid4();voice=uuid.uuid4()
            plan=dict(id=str(ident),kind="meaning",tracks=[dict(id="A")],script="roteiro",narration="fala")
            ai.save(plan)
            def review(step,selection=None,narration=None):
                return ai.review(ident,ai.Review(script="roteiro",narration="fala",wizard_step=step,media=selection or {},narration_job=narration))
            self.assertEqual(review("media")["wizard_step"],"media")
            with self.assertRaises(HTTPException):review("voice")
            with self.assertRaises(HTTPException):review("voice",{"A":mid})
            d=media.directory(mid);d.mkdir(parents=True)
            (d/"media.mp3").write_bytes(b"fixture")
            media.save(dict(id=str(mid),format="mp3",status="done"))
            self.assertEqual(review("voice",{"A":mid})["wizard_step"],"voice")
            with self.assertRaises(HTTPException):review("assembly",{"A":mid})
            with patch.object(app,"get_job",return_value={"status":"running"}),self.assertRaises(HTTPException):
                review("assembly",{"A":mid},voice)
            with patch.object(app,"get_job",return_value={"status":"done"}):
                self.assertEqual(review("assembly",{"A":mid},voice)["wizard_step"],"assembly")
            self.assertEqual(ai.load(ident)["narration_job"],str(voice))
            pid=uuid.uuid4()
            with patch.object(videos,"load",return_value={"video_type":"meaning"}):
                self.assertEqual(ai.link_project(ident,ai.ProjectLink(project_id=pid))["project_id"],str(pid))
                with self.assertRaises(HTTPException):ai.link_project(ident,ai.ProjectLink(project_id=uuid.uuid4()))
            plan=ai.load(ident);plan["kind"]="ranking";plan["project_id"]=None;ai.save(plan)
            self.assertEqual(review("assembly",{"A":mid})["wizard_step"],"assembly")

    def test_import_user_media_no_external_access(self):
        with tempfile.TemporaryDirectory() as td,patch.object(media,"MEDIA",Path(td)/"media"):
            from studio import video
            video.ffmpeg(["-f","lavfi","-i","sine=frequency=440:duration=1","-c:a","libmp3lame","fixture.mp3"],Path(td))
            raw=(Path(td)/"fixture.mp3").read_bytes()
            with self.assertRaises(HTTPException):media.import_local(UploadFile(io.BytesIO(raw),filename="fixture.mp3"),False)
            with self.assertRaises(HTTPException):media.import_local(UploadFile(io.BytesIO(b"invalid"),filename="fixture.mp3"),True)
            with patch.object(media,"command",side_effect=AssertionError("Must not download")):
                j=media.import_local(UploadFile(io.BytesIO(raw),filename="fixture.mp3"),True)
            self.assertIsNone(j["url"]);self.assertEqual(j["status"],"done")
            self.assertEqual(media.ready_file(j["id"])[1].read_bytes(),raw)
