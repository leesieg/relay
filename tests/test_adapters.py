import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from unittest.mock import patch

from relay import adapters, dsh


class DshCredentials(unittest.TestCase):
    @patch.dict(os.environ, {"DEEPSEEK_API_KEY": "", "DEEPSEEK_BASE_URL": ""})
    def test_saved_key_reaches_only_the_worker_and_survives_restart(self):
        with tempfile.TemporaryDirectory() as home:
            cfg = dsh.Config(home)
            cfg.save("fixture-workspace-key")
            restored = dsh.Config(home)
            self.assertEqual(restored.status()["key_source"], "workspace")
            self.assertEqual(restored.path.stat().st_mode & 0o777, 0o600)
            self.assertNotIn(restored.key, json.dumps(restored.status()))
            cli = Path(home) / "dsh"
            cli.write_text(f"#!{sys.executable}\nimport os,sys\nassert os.environ['DEEPSEEK_API_KEY']=='fixture-workspace-key'\n"
                           "sys.stdout.buffer.write(b'\\xff' if sys.stdin.read()=='invalid bytes' else b'accepted')\n")
            cli.chmod(0o700)
            with patch("relay.dsh.executable", return_value=str(cli)):
                self.assertEqual(adapters.generate("dsh", "text", restored), "accepted")
                with self.assertRaisesRegex(ValueError, "UTF-8"):
                    adapters.generate("dsh", "invalid bytes", restored)
            self.assertEqual(os.environ["DEEPSEEK_API_KEY"], "")
            with patch.dict(os.environ, {"DEEPSEEK_BASE_URL": "https://custom.invalid/anthropic"}):
                self.assertFalse(restored.key)
                with self.assertRaisesRegex(ValueError, "自定义端点"):
                    restored.verify()
                with patch.dict(os.environ, {"DEEPSEEK_API_KEY": "fixture-env-key"}):
                    self.assertEqual(restored.key, "fixture-env-key")
                    self.assertEqual(restored.status()["key_source"], "environment")
            restored.forget()
            self.assertFalse(dsh.Config(home).key)

    @patch.dict(os.environ, {"DEEPSEEK_API_KEY": "test-model-list", "DEEPSEEK_BASE_URL": ""})
    @patch("relay.dsh.build_opener")
    def test_verify_only_lists_models_and_sanitizes_failures(self, opener):
        check = dsh.Config()
        send = opener.return_value.open
        send.return_value.__enter__.return_value.read.return_value = b'{"data":[{"id":"test"}]}'
        check.verify()
        request = send.call_args.args[0]
        self.assertEqual((request.full_url, request.get_method(), request.data),
                         ("https://api.deepseek.com/models", "GET", None))
        self.assertEqual(request.get_header("Authorization"), "Bearer test-model-list")
        send.side_effect = HTTPError(request.full_url, 401, "test-model-list", {}, None)
        with self.assertRaisesRegex(ValueError, "401") as caught:
            check.verify()
        self.assertNotIn("test-model-list", str(caught.exception))


class TextReports(unittest.TestCase):
    def test_protocol_is_not_confused_with_unicode_or_quoted_examples(self):
        example = '<｜DSML｜function_calls>'
        self.assertTrue(dsh.tool_transcript("我先检查。\n"+example))
        self.assertTrue(dsh.tool_transcript('<||DSML|| invoke name="demo">'))
        self.assertFalse(dsh.tool_transcript("中文回答 ☕，反引号里的示例：`"+example+"`。"))
        self.assertFalse(dsh.tool_transcript("这是文档示例：\n```xml\n"+example+"\n```"))


@unittest.skipUnless(shutil.which("dsh"), "DSH CLI not installed")
class HarnessContract(unittest.TestCase):
    def test_actual_dsh_cli_to_loopback_provider(self):
        calls = []
        question = "请用中文确认：明天几点见？"
        answer = "明天上午十点见。☕"
        leaked = "我先检查一下。\n\n<｜｜DSML｜｜ calls>\n<｜｜DSML｜｜ invoke name=\"sample\">\n</｜｜DSML｜｜ invoke>\n</｜｜DSML｜｜ calls>"

        class Provider(BaseHTTPRequestHandler):
            def log_message(self,*args):
                pass

            def do_POST(self):
                calls.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                events = [
                    {"type":"message_start","message":{"role":"assistant","usage":{"input_tokens":5}}},
                    {"type":"content_block_start","index":0,"content_block":{"type":"text","text":""}},
                    {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":answer if len(calls)==1 else leaked}},
                    {"type":"content_block_stop","index":0},
                    {"type":"message_delta","delta":{"stop_reason":"end_turn"},"usage":{"output_tokens":2}},
                    {"type":"message_stop"},
                ]
                data="".join(f"event: {e['type']}\ndata: {json.dumps(e,ensure_ascii=False)}\n\n" for e in events).encode()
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
                    self.assertEqual(adapters.generate("dsh",question),answer)
                    with self.assertRaisesRegex(ValueError,"没有执行"):
                        adapters.generate("dsh",question)
            finally:
                server.shutdown()
            self.assertEqual(len(calls),2,"one request per explicit invocation; no automatic retry")
            self.assertIn(question,json.dumps(calls[0]["messages"],ensure_ascii=False))
            self.assertNotIn("You are a coding agent",str(calls[0]["system"]))
            self.assertIn("text-only",str(calls[0]["system"]))
            self.assertFalse(calls[0].get("tools"),"text-only DSH must not expose tools")
            self.assertLessEqual(calls[0]["max_tokens"],2400)


class Destination(unittest.TestCase):
    def test_last_moment_model_change_fails_before_network(self):
        with patch.dict(os.environ,{"RELAY_GPT_MODEL":"first"}):
            target=adapters.target("gpt")
        with patch.dict(os.environ,{"RELAY_GPT_MODEL":"second"}), patch("relay.adapters.urlopen") as send:
            with self.assertRaisesRegex(ValueError,"模型服务"):
                adapters.generate("gpt","测试",approved_target=target)
            send.assert_not_called()
