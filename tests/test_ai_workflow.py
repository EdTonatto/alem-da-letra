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
        self.assertEqual(ai.link("https://youtu.be/abcdefghijk?si=tracking",{url}),url)
        self.assertIsNone(ai.link("https://youtu.be/ABCDEFGHIJK",{url}))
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

class AIProviderTests(unittest.TestCase):
    def setUp(self):
        import httpx
        self.httpx=httpx
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data=patch.object(ai,"DATA",Path(self.tmp.name))
        self.data.start()
        self.addCleanup(self.data.stop)
        self.req=ai.Request(kind="meaning",prompt="Significado de faixa fictícia",confirm_usage=True)

    def response(self, content, **kw):
        return self.httpx.Response(200,json={"status":"completed","output":[{"type":"message","content":[{"type":"output_text","text":content}]}],**kw},headers={"x-request-id":"req_success"})

    def test_search_and_structured_generation_are_separate(self):
        import json
        research=self.httpx.Response(200,json={"status":"completed","output":[
            {"type":"web_search_call","action":{"sources":[{"url":"https://youtu.be/abcdefghijk"}]}},
            {"type":"message","content":[{"type":"output_text","text":"Notas factuais"}]}],
            "usage":{"input_tokens":10,"output_tokens":3}})
        raw={"title":"Plano","description":"Descrição","script":"Roteiro","narration":"Narração",
             "tracks":[{"title":"Faixa","artist":"Fictício","year":2020,"youtube_url":"https://www.youtube.com/watch?v=abcdefghijk"}]}
        with patch.object(ai.httpx,"post",side_effect=[research,self.response(json.dumps(raw),usage={"input_tokens":20,"output_tokens":5})]) as post:
            plan,tokens=ai.request_plan(self.req,"test-secret")
        first,second=[c.kwargs["json"] for c in post.call_args_list]
        self.assertIn("tools",first); self.assertNotIn("text",first)
        self.assertEqual(first["tool_choice"],"required")
        self.assertNotIn("tools",second)
        self.assertEqual(second["text"]["format"]["type"],"json_schema")
        self.assertTrue(second["text"]["format"]["strict"])
        self.assertEqual(plan["tracks"][0]["youtube_url"],raw["tracks"][0]["youtube_url"])
        self.assertEqual(len(tokens),2)
        self.assertEqual([e["stage"] for e in ai.diagnostics_log()["entries"] if e["status"]=="completed"],["Pesquisa web","Geração do roteiro","Validação local"])
        self.assertNotIn("test-secret",ai.diagnostic_path().read_text())
        self.assertNotIn(self.req.prompt,ai.diagnostic_path().read_text())

    def test_http400_parameter_and_request_id_redacted_no_retry(self):
        key="sk-proj-my-test-secret"
        failure=self.httpx.Response(400,json={"error":{"code":"unsupported_parameter","param":"tools[0].type","type":"invalid_request_error","message":"Cannot use Bearer "+key}},headers={"x-request-id":"req_example"})
        with patch.object(ai.httpx,"post",return_value=failure) as post:
            with self.assertRaises(ai.diag.PipelineError) as ctx:
                ai.request_plan(self.req,key)
        self.assertEqual(post.call_count,1)
        self.assertIn("Pesquisa web",str(ctx.exception))
        self.assertIn("tools[0].type",str(ctx.exception))
        self.assertIn("req_example",str(ctx.exception))
        self.assertNotIn(key,str(ctx.exception))
        entry=ai.diagnostics_log()["entries"][-1]
        self.assertEqual(entry["http"],400)
        self.assertEqual(entry["code"],"unsupported_parameter")
        self.assertNotIn(key,ai.diagnostic_path().read_text())

    def test_second_stage_failure_no_retry(self):
        failure=self.httpx.Response(400,json={"error":{"message":"Formato não suportado","param":"text.format","code":"unsupported_parameter"}})
        with patch.object(ai.httpx,"post",side_effect=[self.response("Notas"),failure]) as post:
            with self.assertRaisesRegex(ai.diag.PipelineError,"Geração do roteiro.*text.format"):
                ai.request_plan(self.req,"test")
        self.assertEqual(post.call_count,2)

    def test_all_schemas_are_strict(self):
        def check(node):
            if node.get("type")=="object":
                self.assertFalse(node["additionalProperties"])
                self.assertEqual(set(node["properties"]),set(node["required"]))
                for child in node["properties"].values():check(child)
            elif node.get("type")=="array":check(node["items"])
        for kind in ("meaning","sample","quiz","ranking"):
            check(ai.ai_schema.format_for(kind)["schema"])
