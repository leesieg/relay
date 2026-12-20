"""An opt-in integration check using Open-Meteo's public Berlin sample point. No user accounts."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from uuid import uuid4

from relay.autonomy import MoriEngine
from relay.text_bridge import TextBridge
from relay import toolbox


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--allow-public-berlin",action="store_true",required=True)
    parser.parse_args()
    proc=subprocess.Popen([sys.executable,"-B","-m","relay.forecast_mcp","--open-meteo",
                       "Berlin","52.52","13.41","--allow-public-forecast","--port","0"],
                       stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,text=True)
    try:
        url=proc.stdout.readline().strip()
        if not url.startswith("http://127.0.0.1:"):
            raise ValueError("MCP 服务未启动。")
        with tempfile.TemporaryDirectory() as tmp:
            e=MoriEngine(Path(tmp),TextBridge(),isolated=False)
            e.client.page="test"
            def send(action,**options):
                return e.command(action,dict(request_id=uuid4().hex,**options))
            try:
                send("tools",op="connect",kind="mcp",confirm=True,url=url,tool="night_forecast")
                cfg=toolbox.connection(e,"mcp")
                assert cfg["server"]=="Open-Meteo · Berlin · 52.52,13.41"
                prompt="这周帮我留意阳台夜间低温，只有可能影响薄荷时才说"
                draft=send("chat",mori=True,text=prompt)
                assert draft["watch"] and not e.rows("SELECT * FROM weather_rules")
                rule=dict(place="Berlin",threshold=7,every=300,confirm=True,via=cfg["revision"])
                send("chat",mori=True,text=prompt,follow=dict(kind="watch",title="阳台薄荷",
                     due=e.now+3600,weather=rule))
                e.sync_apps()
                report=e.personal_state()["monitor"]
                row=report["weather"][0]
                if not row["night"] or report["coverage"][0]["gap"]:
                    raise ValueError(report["coverage"][0]["problem"])
                assert not e.runs and row["checked"]
                send("tools",op="disconnect",kind="mcp",revision=cfg["revision"])
                assert e.one("SELECT status FROM follows WHERE kind='watch'")["status"]=="paused"
                print(json.dumps(dict(source=cfg["server"],night=row["night"],low_c=row["low"],
                                     comparison=row["low"]<7,stopped=True,models=0)))
            finally:
                e.db.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        proc.stdout.close()


if __name__=="__main__":
    main()
