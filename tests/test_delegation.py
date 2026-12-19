"""Offline checks for boundaries. Live delivery is tested with relay-pi-live.mjs."""
import json
import tempfile
import time
import unittest
from pathlib import Path

from relay import delegation, model_gateway as gw


class DelegationTests(unittest.TestCase):
    def test_only_reviewed_text_and_fixed_options_leave_the_machine(self):
        task = "核对两项合计"
        data = dict(stream=True, system="local-path", tools=[], dsh_session_log={"path":"local-path"},
                    messages=[dict(role="user", content=[dict(type="text", text=task),
                                                         dict(type="text", text="local-path")])])
        payload = json.loads(delegation.approved_payload(data,task))
        self.assertNotIn("local-path",json.dumps(payload))
        self.assertEqual(payload["model"],"deepseek-flash")
        self.assertEqual(payload["messages"],[dict(role="user",content=task)])
        self.assertNotIn("tools",payload)
        for update in (dict(messages=[]),dict(tools=[{"name":"shell"}]),dict(stream=False)):
            with self.assertRaises(ValueError):
                delegation.approved_payload({**data,**update},task)
        with self.assertRaises(ValueError):
            delegation.approved_payload(data,"不同的委托")
        with self.assertRaises(ValueError):
            delegation.stream_receipt(b"")

    def test_one_budget_for_planner_and_worker_and_no_retry_after_expiry(self):
        access = gw.Access("page",gw.PROVIDERS["deepseek"],False,"",time.monotonic()+30,ceiling=32000)
        with self.assertRaises(ValueError):
            access.reserve(100,gw.meter(access))
        access.key = "not-a-credential"
        planner, worker = gw.meter(access), gw.meter(access)
        access.reserve(20000,planner)
        with self.assertRaisesRegex(ValueError,"预算"):
            access.reserve(16000,worker)
        access.settle(20000,planner,1000,250)
        access.reserve(16000,worker)
        self.assertEqual((access.requests,access.charged),(2,20000))
        self.assertEqual((planner["requests"],worker["requests"]),(1,1))
        access.close()
        with self.assertRaises(ValueError):
            access.reserve(1,worker)

    def test_preferred_model_is_not_permission_to_upload(self):
        with tempfile.TemporaryDirectory() as home:
            root = Path(home)
            gateway = gw.Gateway(root,prefer_deepseek=True)
            self.assertEqual(gateway.describe("page")["primary"],gw.LOCAL)
            (root/"dsh-api.key").touch(mode=0o600)
            state = gateway.describe("page")
            self.assertEqual(state["primary"],"deepseek-flash")
            self.assertEqual(state["version"],"local")
            self.assertFalse(state["visual"])
            self.assertFalse(gateway.access)
