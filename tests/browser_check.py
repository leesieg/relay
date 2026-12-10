"""Run with: uv run --with playwright python tests/browser_check.py"""
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def check(home):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    proc = subprocess.Popen([sys.executable, "-m", "relay", "--port", str(port), "--home", home], cwd=ROOT,
                            env={**os.environ, "DEEPSEEK_API_KEY": "", "DEEPSEEK_BASE_URL": "", "OPENAI_API_KEY": ""})
    try:
        for _ in range(80):
            try:
                with urlopen(url, timeout=1): break
            except OSError: time.sleep(.1)
        errors=[]
        with sync_playwright() as pw:
            chrome="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
            browser=pw.chromium.launch(executable_path=chrome if Path(chrome).exists() else None,headless=True)
            page=browser.new_page(viewport={"width":1440,"height":900})
            page.on("pageerror",lambda exc: errors.append(str(exc)))
            page.goto(url,wait_until="networkidle")
            expect(page.locator(".welcome h1")).to_be_visible()
            page.get_by_label("消息",exact=True).fill("2秒后提醒我起身喝水")
            page.get_by_role("button",name="发送",exact=True).click()
            expect(page.locator(".bubble",has_text="到时间了：起身喝水")).to_be_visible(timeout=10000)
            page.locator('[data-nav="memory"]').click()
            page.locator('[data-mem="long"]').click()
            page.get_by_role("button",name="新建记忆").click()
            page.locator('[name="body"]').fill("周报先写决策")
            page.get_by_role("button",name="保存记忆").click()
            expect(page.locator("[data-note]")).to_contain_text("周报先写决策")
            page.reload(wait_until="networkidle")
            page.locator('[data-mem="long"]').click()
            expect(page.locator("[data-note]")).to_contain_text("周报先写决策")
            page.locator('[data-nav="schedule"]').click()
            expect(page.locator(".cal-dh")).to_have_count(7)
            page.locator('[data-open="newfollow"]').click()
            page.locator('[name="kind"]').select_option("watch")
            page.locator('[name="title"]').fill("合同")
            page.get_by_role("button",name="登记跟进").click()
            page.locator(".watch-pill").click()
            expect(page.locator("#sheet-title")).to_have_text("合同")
            page.get_by_role("button",name="关闭",exact=True).click()
            token=(Path(home)/"source-token").read_text().strip()
            res=page.request.post(url+"/api/events",headers={"Authorization":"Bearer "+token},data={
                "kind":"mail.in","source":"验收","text":"合同已回签","key":"real-browser-check"})
            assert res.ok
            page.locator('[data-nav="inbox"]').click()
            expect(page.locator(".ibx-t").filter(has_text="合同已回签").first).to_be_visible()
            page.locator('[data-nav="chat"]').first.click()
            page.get_by_label("消息",exact=True).fill("@gpt 整理交付")
            page.get_by_role("button",name="发送",exact=True).click()
            page.get_by_role("button",name="不再处理").click()
            expect(page.locator(".bubble").filter(has_text="已取消")).to_be_visible()
            page.get_by_label("消息",exact=True).fill("@dsh 整理要点")
            page.get_by_role("button",name="发送",exact=True).click()
            page.get_by_role("button",name="配置 DSH Worker").click()
            page.get_by_label("DeepSeek API Key",exact=True).fill("browser-local-fixture")
            page.get_by_role("button",name="保存到本机").click()
            expect(page.locator("#dshStatus")).to_contain_text("密钥已保存")
            page.get_by_role("button",name="返回原任务",exact=False).click()
            page.get_by_role("button",name="重新准备审批").click()
            state=page.request.get(url+"/api/state").json()
            if state["agents"]["dsh"]["cli"]:
                expect(page.locator(".bubble").filter(has_text="要交给 DSH Worker 处理吗")).to_be_visible()
            assert "browser-local-fixture" not in str(state)
            page.locator('#side [data-nav="team"]').click()
            page.get_by_role("button",name="配置接入").click()
            expect(page.get_by_label("更换 DeepSeek API Key")).to_have_value("")
            page.once("dialog",lambda d:d.accept())
            page.get_by_role("button",name="移除本机密钥").click()
            expect(page.locator("#dshStatus")).to_have_text("已移除本机密钥。")
            page.get_by_role("button",name="关闭",exact=True).click()
            for w in (1440,390):
                page.set_viewport_size({"width":w,"height":844})
                for name in ("schedule","inbox","ideas","team","memory","chat"):
                    if w==390:page.locator("#main [data-menu]").click()
                    page.locator(f'#side [data-nav="{name}"]').click()
                    if name=="schedule":
                        expect(page.locator(".cal-dh")).to_have_count(3 if w==390 else 7)
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (w,name)
            if os.getenv("RELAY_SCREENSHOT"):
                page.screenshot(path=os.environ["RELAY_SCREENSHOT"])
            assert not errors,errors
            browser.close()
    finally:
        proc.terminate()
        proc.wait(timeout=5)


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as home:
        check(home)
    print("Desktop/mobile flows passed; no real provider calls.")
