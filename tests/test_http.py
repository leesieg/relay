import http.client
import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer

from relay.engine import Engine
from relay.server import Handler


class Boundaries(unittest.TestCase):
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
            finally:
                server.shutdown()
                server.engine.db.close()
