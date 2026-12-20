"""Follow-specific coverage, incremental evidence and user-authorized sensor checks."""
from datetime import datetime
import hashlib
import json
import secrets

from . import feishu, journal, mcp, forecast_mcp
from .continuity import SECRET


UNCOVERED="来源没有完整覆盖，等待重新核对。"


def coverage(e,w):
    return e.one("SELECT * FROM watch_coverage WHERE follow=?",w["id"])


def ready(e,w):
    info=coverage(e,w)
    return not info or not info["next_check"] or info["next_check"]<=e.now


def update(e,w,generation,*,rows=(),gap="",failure="",cursor=""):
    fid=w["id"]
    old=coverage(e,w)
    if not old or old["generation"]!=generation:
        old={}
    failed=old.get("failures",0)+1 if failure else 0
    previous=old.get("covered_to") or w["created"]
    missing=(old.get("gap") or previous) if gap or failure else None
    start=old.get("covered_from") or w["created"]
    last=old.get("covered_to") if failure or gap else e.now
    reason=failure or gap
    if failed and e.now-previous>=1800:
        reason="检查已中断。"+reason
    delay=min(1800,60*2**min(6,failed-1)) if failed else 300
    e.q("""INSERT OR REPLACE INTO watch_coverage
        (follow,generation,checked,covered_from,covered_to,next_check,failures,gap,problem,count,cursor)
        VALUES(?,?,?,?,?,?,?,?,?,?,?)""",fid,generation,e.now,start,last,min(e.now+delay,w["due"]),failed,
        missing,reason,len(rows),journal.digest(cursor) if cursor else "")
    if reason:
        e.withdraw_watch(fid,UNCOVERED)


def page_set(e,w,check):
    """Exhaust every bounded search window, not just the first N items."""
    first=feishu.search(w["app"],w["title"],e.now,groups_only=True)
    pages=[first]
    items=list(first)
    cursor=getattr(first,"cursor",None)
    seen=set()
    gap=""
    for _ in range(23):
        if not cursor:
            break
        if not isinstance(cursor,str) or cursor in seen or len(cursor)>1024:
            gap="来源分页重复或不完整，不能确认已查全。"
            break
        check()
        seen.add(cursor)
        page=feishu.search(w["app"],w["title"],e.now,groups_only=True,cursor=cursor)
        items+=list(page)
        pages.append(page)
        cursor=getattr(page,"cursor",None)
    if cursor or any(getattr(p,"incomplete",False) for p in pages):
        gap="来源没有提供完整历史，无法保证覆盖此时段。"
    return items,gap,cursor


def apply(e,w,rows,account,gap,cursor):
    generation=account["generation"]
    fid=w["id"]
    if gap:
        update(e,w,generation,rows=rows,gap=gap,cursor=cursor)
        e.q("UPDATE subscription SET error=? WHERE follow=?",gap,fid)
        return
    old=coverage(e,w) or {}
    start=old.get("gap") or old.get("covered_to") or w["created"]
    if old.get("gap") or e.now-start>600:
        e.q("INSERT OR REPLACE INTO missed_checks VALUES(?,?,?,?)",fid,start,e.now,
            "只补查了当前仍能检索的摘要，无法核实期间已撤回的内容。")
    previous=set(json.loads(w["previous"] or "[]"))
    recent=[]
    verified=set()
    for row in sorted(reversed(rows),key=lambda r:r["time"] or 0):
        identity=hashlib.sha256(row["token"].encode()).hexdigest()
        signature=journal.digest([row["title"],bool(row.get("withdrawn")),row.get("version")])
        stamp=row["time"] or e.now
        prior=e.one("SELECT * FROM watch_versions WHERE follow=? AND identity=?",fid,identity)
        if prior and stamp<prior["stamp"]:
            continue
        if prior and prior["version"]==signature:
            if prior["state"]=="current":
                verified.add(f"{fid}:{identity}:{prior['serial']}")
            if stamp>prior["stamp"]:
                e.q("UPDATE watch_versions SET stamp=? WHERE follow=? AND identity=?",stamp,fid,identity)
            continue
        serial=(prior["serial"]+1) if prior else 1
        state="withdrawn" if row.get("withdrawn") else "current"
        e.q("INSERT OR REPLACE INTO watch_versions VALUES(?,?,?,?,?,?)",
            fid,identity,signature,stamp,state,serial)
        recent.append(identity)
        if not prior and identity in previous:
            continue
        if not (row["time"]>=w["created"] if row["time"] else w["previous"]):
            continue
        key=f"{fid}:{identity}:{serial}"
        if state=="withdrawn":
            # Retractions are scoped to one source item, not all matches in the same watch.
            if e.q("""DELETE FROM watch_facts WHERE follow=? AND event IN
                     (SELECT id FROM inbox WHERE source='feishu' AND dedup LIKE ?)""",
                   fid,f"{fid}:{identity}:%").rowcount:
                e.withdraw_watch(fid,"原线索已撤回，不再推送。")
            continue
        e.watch_update(w,"feishu",key,row["title"],stamp,remote=True)
    # Keep the original notice and quiet-hours policy. Only the latest identical
    # source version can restore a held digest item after a coverage outage.
    if verified:
        item=e.one("""SELECT i.id,i.dedup,o.id AS notice FROM watch_facts g
                 JOIN inbox i ON i.id=g.event JOIN outbox o ON o.event=i.id
                 WHERE g.follow=? AND i.source='feishu' AND o.purpose='alert' AND o.published IS NULL
                 AND o.exit='silent' AND o.reason=? AND o.digest IS NULL""",fid,UNCOVERED)
        if item and item["dedup"] in verified:
            reason="已重新查到同一条更新，留到简报"
            e.q("UPDATE outbox SET exit='digest',reason=? WHERE id=?",reason,item["notice"])
            e.q("UPDATE inbox SET outcome='进简报',reason=? WHERE id=?",reason,item["id"])
    update(e,w,generation,rows=rows)
    e.q("UPDATE subscription SET previous=?,last=?,error='' WHERE follow=?",
        json.dumps(recent[-192:] or ["baseline"]),e.now,fid)
    e.q("UPDATE connections SET synced=?,error='' WHERE generation=?",e.now,generation)


def register_weather(e,fid,data):
    from .toolbox import connection
    rule=data.get("weather")
    cfg=connection(e,"mcp")
    if e.one("SELECT 1 FROM tool_switches WHERE name='mcp_read' AND enabled=0"):
        raise ValueError("MCP 工具已暂停，请先允许读取。")
    if not cfg or cfg["tool"]!="night_forecast" or cfg["revision"]!=rule.get("via"):
        raise ValueError("请先接入并确认只读夜间预报 MCP 服务。")
    place=rule.get("place")
    threshold=rule.get("threshold")
    if (rule.get("confirm") is not True or not isinstance(place,str) or not 1<=len(place.strip())<=80
            or SECRET.search(place) or type(threshold) not in (int,float) or not -60<=threshold<=60
            or rule.get("every")!=300 or data.get("app") or data.get("kind")!="watch"):
        raise ValueError("请确认地点、最低温阈值、期限和每五分钟一次的只读范围。")
    e.q("INSERT INTO weather_rules VALUES(?,?,?,?,NULL,NULL,?)",fid,place.strip(),threshold,
        cfg["revision"],secrets.token_hex(16))


def active_weather(e,w):
    from .toolbox import connection
    cfg=connection(e,"mcp")
    if (not cfg or cfg["revision"]!=w["via"] or
            not e.one("""SELECT 1 FROM weather_rules b JOIN follows f ON f.id=b.follow
                      WHERE b.follow=? AND b.revision=? AND f.due>? AND f.status='active'""",
                      w["id"],w["revision"],e.now) or
            e.one("SELECT 1 FROM tool_switches WHERE name='mcp_read' AND enabled=0")):
        raise ValueError("预报来源、任务或授权有变化。")
    return cfg


def forecast(e,w):
    def check():
        with e.lock:
            active_weather(e,w)
    with e.lock:
        cfg=active_weather(e,w)
    nights=forecast_mcp.parse_nights(mcp.read(cfg,w["place"],check),w["place"])
    tonight=datetime.fromtimestamp(e.now).date().isoformat()
    if tonight not in nights:
        raise ValueError("缺少今晚可核对的预报。")
    low=nights[tonight]
    condition=low<w["threshold"]
    key=tonight+(":low" if condition else ":normal")
    with e.tx():
        check()
        if not ready(e,w):
            return
        fid=w["id"]
        prior=coverage(e,w) or {}
        start=prior.get("gap") or prior.get("covered_to") or w["created"]
        # A new snapshot cannot tell us what the forecast said during an outage.
        if prior.get("gap") or e.now-start>600:
            e.q("INSERT OR REPLACE INTO missed_checks VALUES(?,?,?,?)",fid,start,e.now,
                "该时段的预报无法补查，当前只核验最新值。")
        update(e,w,w["via"],rows=nights)
        e.q("INSERT OR REPLACE INTO weather_readings VALUES(?,?,?,?)",fid,tonight,low,e.now)
        text=(f"{w['title']} · {w['place']} 今晚预报最低 {low:g}°C，低于你设置的 {w['threshold']:g}°C。"
              "请在入夜前确认是否需要防护。依据为已选预报来源。")
        if cfg["server"].startswith(forecast_mcp.METEO):
            text+="\n"+forecast_mcp.CREDIT
        if key==w["last_known"]:
            if not condition:
                return
            previous=e.one("""SELECT o.id,o.published,o.exit FROM watch_facts g JOIN outbox o ON g.event=o.event
                               WHERE g.follow=? AND o.purpose='alert'""",fid)
            if previous and previous["published"] is not None:
                return
            if previous and previous["exit"]=="digest":
                e.q("UPDATE outbox SET body=? WHERE id=? AND published IS NULL",text,previous["id"])
                return
        e.withdraw_watch(w["id"],"已取得更新的预报。")
        if condition:
            eid=e.event("watch.hit",w["title"],"mori.weather",secrets.token_hex(16),
                        thread="watch-"+str(w["id"]),follow=w["id"],due=w["due"])
            oid=e.emit(eid,"alert",text,active=True)
            e.q("INSERT OR REPLACE INTO watch_facts VALUES(?,?,?,?)",w["id"],journal.digest(key),e.now,eid)
            end=datetime.fromtimestamp(e.now).replace(hour=23,minute=59,second=59)
            window(e,oid,w["id"],w["revision"],min(w["due"],int(end.timestamp())),False)
            e.q("UPDATE weather_rules SET last_alert=? WHERE follow=?",key,w["id"])
        else:
            e.q("DELETE FROM watch_facts WHERE follow=?",w["id"])
        e.q("UPDATE weather_rules SET last_known=? WHERE follow=?",key,w["id"])


def weather_tick(e):
    with e.lock:
        rows=e.rows("""SELECT f.*,w.* FROM weather_rules w JOIN follows f ON f.id=w.follow
           WHERE f.status='active' AND f.due>?""",e.now)
    for row in rows:
        with e.lock:
            if not ready(e,row):
                continue
        try:
            forecast(e,row)
        except (ValueError,TypeError,KeyError,OSError):
            with e.tx():
                if e.one("SELECT 1 FROM follows WHERE id=? AND status='active'",row["id"]):
                    update(e,row,row["via"],failure="本次预报未能核验，不能确认是否低于阈值。")


def window(e,notice,fid,revision,deadline,exception):
    e.q("INSERT OR REPLACE INTO attention_windows VALUES(?,?,?,?,?,NULL)",notice,fid,revision,deadline,int(exception))


def expire(e):
    for item in e.rows("""SELECT d.notice FROM attention_windows d JOIN follows f ON f.id=d.follow
           WHERE d.handled IS NULL AND (d.deadline<=? OR f.status!='active' OR f.due<=?)""",e.now,e.now):
        e.q("UPDATE attention_windows SET handled=? WHERE notice=?",e.now,item["notice"])
        e.q("""UPDATE outbox SET exit='silent',reason='决定时间已过，撤回旧建议'
              WHERE id=? AND published IS NULL""",item["notice"])


def stamp(t):
    return datetime.fromtimestamp(t).strftime("%m-%d %H:%M")


def describe(e,w):
    """Report only evidence already available on this device. Never poll on a status question."""
    fid=w["id"]
    span=coverage(e,w) or {}
    weather=e.one("""SELECT w.place,w.threshold,r.* FROM weather_rules w LEFT JOIN weather_readings r
                     ON r.follow=w.follow WHERE w.follow=?""",fid)
    if w["status"]=="paused" or w["app"] and (w["expires"] or 0)<=e.now:
        return "已暂停，请检查连接与授权。"
    if not weather and not w["app"]:
        return "仅检查已接入的本机来信。"+(w["update_body"] or "暂无可展示的匹配。")
    checked=span.get("checked") or w["last"]
    upto=span.get("covered_to") or w["last"]
    parts=[("上次检查 "+stamp(checked)) if checked else "尚未检查"]
    if span.get("gap"):
        parts.append("从 "+stamp(span["gap"])+" 起有缺口。"+span["problem"])
    if span.get("gap") or not upto or w["error"] or not 0<=e.now-upto<=600:
        parts.append("暂时无法判断变化。")
    elif weather:
        day=datetime.fromtimestamp(e.now).date().isoformat()
        if weather["night"]!=day:
            parts.append("还没有今晚可用的预报。")
        else:
            comparison="低于" if weather["low"]<weather["threshold"] else "没有低于"
            parts.append(f"{weather['place']} 今晚预报最低 {weather['low']:g}°C，{comparison}你设置的 {weather['threshold']:g}°C。")
            from .toolbox import connection
            if (connection(e,"mcp") or {}).get("server","").startswith(forecast_mcp.METEO):
                parts.append(forecast_mcp.CREDIT)
    else:
        parts.append(w["update_body"] or "暂无可展示的匹配，不能据此确认没有变化。")
    missed=e.one("SELECT * FROM missed_checks WHERE follow=? ORDER BY start DESC LIMIT 1",fid)
    if missed:
        parts.append("漏查 "+stamp(missed["start"])+" 至 "+stamp(missed["end"])+"。"+missed["reason"])
    when=span.get("next_check")
    if when and when<w["due"]:
        parts.append("下次计划 "+stamp(when) if when>e.now else "等待本轮检查")
    parts.append("关注至 "+stamp(w["due"]))
    return " · ".join(parts)


def state(e):
    return dict(coverage=e.rows("""SELECT follow,checked,covered_from,covered_to,next_check,failures,gap,
                    problem,count FROM watch_coverage ORDER BY follow"""),
                weather=e.rows("""SELECT w.follow,w.place,w.threshold,w.last_known,r.night,r.low,r.checked
                    FROM weather_rules w LEFT JOIN weather_readings r ON w.follow=r.follow"""),
                missed=e.rows("SELECT * FROM missed_checks ORDER BY start DESC LIMIT 80"),
                clocks=e.rows("""SELECT c.*,i.problem,i.recheck FROM timer_clock c
                                     LEFT JOIN timer_issues i USING(follow)"""),
                decisions=e.rows("SELECT * FROM attention_windows WHERE handled IS NULL AND deadline>?",e.now))
