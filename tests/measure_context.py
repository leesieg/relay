"""Offline measurement of what the model would receive, without starting a provider."""
import json
import tempfile
import time
from pathlib import Path
from uuid import uuid4
from unittest.mock import Mock, patch

from relay.autonomy import MoriEngine
from relay.model_gateway import Gateway


def measure(count, cloud=False):
    with tempfile.TemporaryDirectory() as tmp, patch("relay.model_gateway.post",side_effect=AssertionError("offline")):
        g = Gateway()
        b = Mock(local_target="offline",screen_target="test",association=False)
        e = MoriEngine(Path(tmp),b,gateway=g,isolated=False)
        try:
            e.client.page="offline"
            version="local"
            if cloud:
                e.command("model",dict(provider="deepseek",version="local",text=True,visual=False,
                                      source="temporary",key=uuid4().hex))
                version=g.current("offline").version

            def ask(msg):
                e.command("chat",dict(mori=True,text=msg,model_version=version,request_id=uuid4().hex))
                item=e.claim()
                if not item:
                    return ""
                run=e.runs[item["id"]]
                context=run.policy.system
                with e.tx():
                    e.finish(item["id"],"已收到。",True,attempt=item["attempt"])
                return context

            ask("记住：每次出行都带琥珀色背包")
            for i in range(count-1):
                ask("记住：菜单"+str(i)+"多放薄荷")
            ask("周六去青岛，八点出发")
            ask("帮我写晚餐菜单")
            started=time.monotonic()
            context=ask("周六几点走？我应该带什么颜色的背包？")
            return dict(dataset="continuity-1",mode="cloud_text" if cloud else "local",
                        saved=count,trip="八点" in context,preference="琥珀色" in context,
                        irrelevant="多放薄荷" in context,requests=0,
                        assembly_ms=round((time.monotonic()-started)*1000,1))
        finally:
            e.db.close()


if __name__=="__main__":
    for count in (1,5,6,100):
        print(json.dumps(measure(count)))
    print(json.dumps(measure(1,True)))
