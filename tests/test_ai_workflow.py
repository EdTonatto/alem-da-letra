import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from studio import ai_routes as ai, app, video_routes

class AIWorkflowTests(unittest.TestCase):
    def test_normalize_all_types(self):
        url="https://www.youtube.com/watch?v=abcdefghijk"
        a=dict(title="Faixa fictícia",artist="Artista fictício",year=2000,youtube_url=url)
        b=dict(a,title="Outra faixa",youtube_url=None)
        base=dict(title="Projeto",script="Roteiro editorial",narration="Narração limpa",description="Descrição")
        meaning=ai.normalize(dict(base,tracks=[a]),"meaning",set())
        self.assertIsNone(meaning["tracks"][0]["youtube_url"])
        sample=ai.normalize(dict(base,tracks=[a,b],relationship="comparison"),"sample",{url})
        self.assertEqual(sample["tracks"][0]["youtube_url"],url)
        self.assertEqual(sample["metadata"]["b"]["title"],"Outra faixa")
        ranking=ai.normalize(dict(base,kit=dict(format="alem-da-letra-ranking",version=1,title="Top",tracks=[
            dict(rank=1,track_id="M01",title=a["title"],artist=a["artist"],year=2000,duration=8,anchor="Refrão",youtube_url=url,source_start=31,clip_start=25)
        ])),"ranking",{url})
        self.assertIsNone(ranking["kit"]["tracks"][0]["source_start"])
        self.assertEqual(ranking["narration"],"")
        q=ai.normalize(dict(base,kit=dict(title="Quiz",outro="Siga e compartilhe o desafio",questions=[
            dict(question="Qual é a faixa?",options=["A","B","C","D"],correct_index=1,answer_voice="A resposta é B!",music=dict(title="B",artist="Fictício",section="Refrão",seconds=5,youtube_url=url,source_start=30))
        ])),"quiz",{url})
        self.assertEqual(q["kit"]["retention_profile"],"high")
        self.assertIn("A resposta é B!",q["narration"])
        self.assertEqual(q["tracks"][0]["id"],"M01")
        self.assertTrue(all(e.get("source_start") is None for e in q["kit"]["events"] if e["type"]=="music"))

    def test_confirmation_persistence_and_import(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(ai,"DATA",Path(tmp)), patch.object(app,"DATA",Path(tmp)), patch.object(video_routes,"PROJECTS",Path(tmp)/"videos"), patch.dict("os.environ",{"OPENAI_API_KEY":"test"}):
            raw=dict(title="Top",script="",description="",narration="",kit=dict(format="alem-da-letra-ranking",version=1,title="Top",tracks=[dict(rank=1,track_id="M01",title="Faixa",artist="Fictício",year=2000,duration=6,anchor="Refrão")]))
            plan=ai.normalize(raw,"ranking",set())
            with TestClient(app.app,base_url="http://127.0.0.1:8767") as client,patch.object(ai,"request_plan",return_value=(plan,{"input_tokens":10,"output_tokens":5})) as provider:
                headers={"X-Studio-Client":"local"}
                data=dict(kind="ranking",prompt="Ranking teste")
                self.assertEqual(client.post("/api/ai/drafts",json=data,headers=headers).status_code,400)
                provider.assert_not_called()
                response=client.post("/api/ai/drafts",json=dict(data,confirm_usage=True),headers=headers)
                self.assertEqual(response.status_code,201,response.text)
                id=response.json()["id"]
                self.assertEqual(client.get("/api/ai/drafts").json()[0]["id"],id)
                first=client.post(f"/api/ai/drafts/{id}/import",headers=headers)
                self.assertEqual(first.status_code,200,first.text)
                second=client.post(f"/api/ai/drafts/{id}/import",headers=headers)
                self.assertEqual(first.json()["project_id"],second.json()["project_id"])
                self.assertEqual(client.post(f"/api/ai/drafts/{id}/bind",json={},headers=headers).status_code,400)
