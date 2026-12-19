import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from relay.connect import Bridge, telegram_pass


class Telegram(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        path = Path(home.name)
        (path / "source-token").write_text("fixture-only")
        self.b = Bridge(path, 8765, "fixture")
        self.addCleanup(self.b.lock.close)
        self.addCleanup(self.b.db.close)
        self.b.set("updates", 10)
        self.b.set("published", 1)

    def run_pass(self):
        telegram_pass(self.b, "fixture", "42", True)

    @patch("relay.connect.urlopen")
    def test_wrong_workspace_stops_before_polling_or_mirroring(self, request):
        state = {"session":"other-session","workspace_proof":"wrong",
                 "outbox":[{"id":2,"body":"other","exit":"send","purpose":"result"}]}
        request.return_value = io.BytesIO(json.dumps(state).encode())
        with self.assertRaisesRegex(SystemExit, "工作区"):
            self.run_pass()
        request.assert_called_once()
        self.assertEqual(self.b.get("published"),"1")
        self.assertEqual(self.b.get("updates"),"10")

    def poll(self, code, request):
        updates = [{"update_id":n,"message":{"chat":{"type":"private","id":42},
                    "from":{"id":42},"text":text}} for n,text in [(10,"无效的个人正文"),(11,"有效")]]
        state = {"outbox":[{"id":2,"body":"回执","exit":"send","purpose":"result"}]}
        request.side_effect = [io.BytesIO(json.dumps({"ok":True,"result":result}).encode())
                               for result in (updates, {})]
        error = HTTPError("http://127.0.0.1/",code,"rejected",None,None)
        with patch.object(self.b,"state",return_value=state), patch.object(
                self.b,"message",side_effect=[error,None]) as message:
            self.run_pass()
            return message

    @patch("relay.connect.urlopen")
    def test_invalid_message_does_not_block_next_message_or_mirror(self, request):
        with patch("sys.stderr",new_callable=io.StringIO) as log:
            message = self.poll(400, request)
        self.assertEqual(message.call_args.args[0],"有效")
        self.assertEqual(self.b.get("updates"),"12")
        self.assertEqual(self.b.get("published"),"2")
        self.assertIn("10",log.getvalue())
        self.assertNotIn("无效的个人正文",log.getvalue())

    @patch("relay.connect.urlopen")
    def test_transient_or_session_error_keeps_cursor(self, request):
        for code in (403,429,500):
            with self.subTest(code=code), self.assertRaises(HTTPError):
                self.poll(code,request)
            self.assertEqual(self.b.get("updates"),"10")
            self.assertEqual(self.b.get("published"),"1")
