import http.client
import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest.mock import patch

from relay.engine import Engine
from relay.server import Handler


class Boundaries(unittest.TestCase):
    def test_bundled_marks_are_available_without_serving_the_directory(self):
        with ThreadingHTTPServer(("127.0.0.1",0),Handler) as server:
            threading.Thread(target=server.serve_forever,daemon=True).start()
            try:
                for name in ("dsh.png","devin.svg","openai.svg","grok.svg","claude-code.svg","ollama.svg","NOTICE.md"):
                    with self.subTest(name=name):
                        c=http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=2)
                        try:
                            c.request("GET","/marks/"+name)
                            res=c.getresponse()
                            data=res.read()
                            self.assertEqual(res.status,404 if name=="NOTICE.md" else 200)
                            if res.status==200:
                                png=name.endswith(".png")
                                self.assertEqual(res.getheader("Content-Type"),"image/png" if png else "image/svg+xml")
                                self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n" if png else b"<svg"))
                        finally:
                            c.close()
            finally:
                server.shutdown()

    @patch.dict("os.environ", {"DEEPSEEK_API_KEY": "", "DEEPSEEK_BASE_URL": ""})
    def test_source_desktop_and_origin_are_separate(self):
        with tempfile.TemporaryDirectory() as home, ThreadingHTTPServer(("127.0.0.1",0),Handler) as server:
            server.engine=Engine(home)
            server.session="desktop-test"
            server.source_token="source-test"
            threading.Thread(target=server.serve_forever,daemon=True).start()
            def request(method,path,headers=None,body=None):
                c=http.client.HTTPConnection("127.0.0.1",server.server_port)
                c.request(method,path,json.dumps(body) if body else None,headers or {})
                res=c.getresponse()
                result=(res.status,res.getheader("ETag"),res.read())
                c.close()
                return result
            try:
                self.assertEqual(request("GET","/api/state",{"Host":"other.invalid"})[0],403)
                self.assertEqual(request("GET","/api/state",{"Origin":"https://other.invalid"})[0],403)
                server.preview_origin="http://127.0.0.1:9000"
                self.assertEqual(request("GET","/api/state",{"Origin":server.preview_origin,"Sec-Fetch-Site":"cross-site"})[0],403)
                self.assertEqual(request("GET","/api/state",{"Origin":server.preview_origin,"Sec-Fetch-Site":"same-origin"})[0],200)
                status,tag,_=request("GET","/api/state")
                self.assertEqual(status,200)
                self.assertEqual(request("GET","/api/state",{"If-None-Match":tag})[0],304)
                headers={"Authorization":"Bearer source-test","Content-Type":"application/json"}
                self.assertEqual(request("POST","/api/chat",headers,{"text":"你好","request_id":"one"})[0],403)
                self.assertEqual(request("POST","/api/events",headers,{"kind":"im.in","source":"chat","key":"msg1","text":"声音测试"})[0],200)
                self.assertEqual(request("GET","/api/state",{"If-None-Match":tag})[0],200)
                self.assertFalse(server.engine.state()["tickets"])
                secret="fixture-private-dsh-credential"
                payload={"op":"save","key":secret}
                self.assertEqual(request("POST","/api/credentials/dsh",headers,payload)[0],403)
                desktop={"X-Relay-Session":"desktop-test","Content-Type":"application/json"}
                self.assertEqual(request("POST","/api/credentials/dsh",{**desktop,"Origin":"https://other.invalid"},payload)[0],403)
                _,old_tag,_=request("GET","/api/state")
                self.assertEqual(request("POST","/api/credentials/dsh",desktop,payload)[0],200)
                status,_,state=request("GET","/api/state",{"If-None-Match":old_tag})
                self.assertEqual(status,200)
                self.assertEqual(json.loads(state)["agents"]["dsh"]["key_source"],"workspace")
                self.assertNotIn(secret.encode(),state)
                self.assertNotIn(secret,"\n".join(server.engine.db.iterdump()))
                self.assertEqual(request("POST","/api/credentials/dsh",desktop,{"op":"save","key":" "})[0],400)
                self.assertEqual(server.engine.dsh.key,secret)
            finally:
                server.shutdown()
                server.engine.db.close()
