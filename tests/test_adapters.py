import json
import os
import shutil
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from relay import adapters


@unittest.skipUnless(shutil.which("dsh"), "DSH CLI not installed")
class HarnessContract(unittest.TestCase):
    def test_actual_dsh_cli_to_loopback_provider(self):
        calls = []

        class Provider(BaseHTTPRequestHandler):
            def log_message(self,*args):
                pass

            def do_POST(self):
                calls.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                events = [
                    {"type":"message_start","message":{"role":"assistant","usage":{"input_tokens":5}}},
                    {"type":"content_block_start","index":0,"content_block":{"type":"text","text":""}},
                    {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"contract response"}},
                    {"type":"content_block_stop","index":0},
                    {"type":"message_delta","delta":{"stop_reason":"end_turn"},"usage":{"output_tokens":2}},
                    {"type":"message_stop"},
                ]
                data="".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events).encode()
                self.send_response(200)
                self.send_header("Content-Type","text/event-stream")
                self.send_header("Content-Length",str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        with ThreadingHTTPServer(("127.0.0.1",0),Provider) as server:
            th=threading.Thread(target=server.serve_forever,daemon=True)
            th.start()
            try:
                env={"DEEPSEEK_API_KEY":"local-contract-only","DEEPSEEK_BASE_URL":f"http://127.0.0.1:{server.server_port}/mock",
                     "NO_PROXY":"127.0.0.1,localhost","HTTPS_PROXY":"http://127.0.0.1:1","HTTP_PROXY":"http://127.0.0.1:1"}
                with patch.dict(os.environ,env):
                    result=adapters.generate("dsh","Return the contract response.")
            finally:
                server.shutdown()
            self.assertEqual(result,"contract response")
            self.assertEqual(len(calls),1)
            self.assertFalse(calls[0].get("tools"),"text-only DSH must not expose tools")
            self.assertLessEqual(calls[0]["max_tokens"],2400)
