"""Read-only MCP for a CSV file or an explicitly authorized public forecast grid."""
import argparse
import csv
from datetime import date,datetime,timedelta
import http.client
import re
import threading
import time
from urllib.parse import urlencode
from zoneinfo import ZoneInfo
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import math
import os
from pathlib import Path
import stat
import sys

SPEC={"name":"night_forecast","description":"按地点查本人提供的夜间最低温预报，日期为当地日期。",
      "inputSchema":{"type":"object","properties":{"query":{"type":"string"}},"required":["query"],
                     "additionalProperties":False},"annotations":{"readOnlyHint":True,"openWorldHint":False}}


METEO="Open-Meteo · "
CREDIT="根据 Open-Meteo 逐小时气温计算 · https://open-meteo.com/ · CC BY 4.0"


def hourly_lows(data):
    """A complete night is 18:00 through 05:59 in the grid's time zone, including DST."""
    if data["hourly_units"]["temperature_2m"]!="°C":
        raise ValueError
    zone=ZoneInfo(data["timezone"])
    hours,values=data["hourly"]["time"],data["hourly"]["temperature_2m"]
    if not isinstance(hours,list) or not isinstance(values,list) or not 24<=len(hours)<=120 or len(values)!=len(hours):
        raise ValueError
    for i,t in enumerate(hours):
        if type(t) is not int or not 0<t<4102444800 or i and t-hours[i-1]!=3600:
            raise ValueError
    groups={}
    for t,v in zip(hours,values):
        local=datetime.fromtimestamp(t,zone)
        if local.hour>=18 or local.hour<6:
            night=(local-timedelta(hours=6)).date()
            groups.setdefault(night,[]).append((t,v))
    nights=[]
    for night,pairs in sorted(groups.items()):
        start=datetime(night.year,night.month,night.day,18,tzinfo=zone)
        end=start+timedelta(hours=12)
        count=(end.timestamp()-start.timestamp())/3600
        if (len(pairs)==count and all(type(v) in (float,int) and -100<=v<=80 for _,v in pairs)):
            nights.append(dict(date=night.isoformat(),low=min(v for _,v in pairs)))
    if not nights:
        raise ValueError
    return nights


class PublicGrid:
    """The query is only a local alias. Nothing from a message can change the HTTPS request."""
    def __init__(self,place,lat,lon):
        if not re.fullmatch(r"[\w ·-]{1,32}",place) or place!=place.strip():
            raise ValueError("请给公共预报点一个简短别名。")
        def coord(raw,limit):
            if not re.fullmatch(r"-?\d{1,3}(?:\.\d{1,2})?",raw) or abs(float(raw))>limit:
                raise ValueError("请使用城市公共坐标，最多两位小数。")
            return f"{float(raw):.2f}"
        lat,lon=coord(lat,90),coord(lon,180)
        self.name=METEO+place+" · "+lat+","+lon
        self.place=place
        self.request="/v1/forecast?"+urlencode(dict(latitude=lat,longitude=lon,hourly="temperature_2m",
                             timezone="auto",forecast_days=3,timeformat="unixtime"))
        self.lock=threading.Lock()
        self.valid_until=0
        self.retry_at=0
        self.nights=None

    def read(self,place):
        if place!=self.place:
            raise ValueError
        with self.lock:
            now=time.monotonic()
            if now>=self.valid_until:
                if now<self.retry_at:
                    raise ValueError
                self.retry_at=now+60
                conn=http.client.HTTPSConnection("api.open-meteo.com",timeout=9)
                try:
                    conn.request("GET",self.request,headers={"Accept":"application/json","User-Agent":"Relay-forecast/1.0"})
                    response=conn.getresponse()
                    body=response.read(65537)
                    if response.status!=200 or len(body)>65536:
                        raise ValueError
                    self.nights=hourly_lows(json.loads(body))
                    self.valid_until=now+1200
                except (http.client.HTTPException,RecursionError,OverflowError):
                    raise ValueError from None
                finally:
                    conn.close()
            return dict(place=place,unit="C",nights=self.nights)


def forecast(source,place):
    if not isinstance(place,str) or not 0<len(place)<=100:
        raise ValueError
    if isinstance(source,PublicGrid):
        return source.read(place)
    fd=os.open(source,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as stream:
        st=os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or st.st_size>262144:
            raise ValueError
        data=stream.read(262145)
    if len(data)>262144:
        raise ValueError
    rows=csv.DictReader(io.StringIO(data.decode("utf-8-sig")))
    if rows.fieldnames!=["place","date","low_c"]:
        raise ValueError
    values={}
    for row in rows:
        if row["place"]!=place:
            continue
        night=date.fromisoformat(row["date"]).isoformat()
        value=float(row["low_c"])
        if night in values or not math.isfinite(value) or not -100<=value<=80:
            raise ValueError
        values[night]=value
    if not values or len(values)>31:
        raise ValueError
    return dict(place=place,unit="C",nights=[dict(date=k,low=values[k]) for k in sorted(values)])


def parse_nights(raw,place):
    """Treat MCP results as untrusted data. A date can have only one numeric reading."""
    try:
        data=json.loads(raw)
        rows=data["nights"]
        if (data["place"]!=place or data["unit"]!="C" or not isinstance(rows,list)
                or not 1<=len(rows)<=31):
            raise ValueError
        readings={}
        for r in rows:
            day=date.fromisoformat(r["date"]).isoformat()
            low=r["low"]
            if type(low) not in (int,float) or not -100<=low<=80 or day in readings:
                raise ValueError
            readings[day]=low
        return dict(sorted(readings.items()))
    except (TypeError,IndexError,KeyError,ValueError,RecursionError):
        raise ValueError("预报地点、单位、日期或温度无法核对。") from None


def describe(raw,place,server=""):
    nights=parse_nights(raw,place)
    label="（当地 18 时至次日 6 时）" if server.startswith(METEO) else "（本机来源）"
    return (place+" · 夜间最低温预报"+label+"\n"+"\n".join(f"{k}　{v:g}°C" for k,v in nights.items())
            +("\n"+CREDIT if server.startswith(METEO) else ""))


def respond(req,source):
    method=req.get("method")
    if "id" not in req:
        return
    reply=dict(jsonrpc="2.0",id=req["id"])
    online=isinstance(source,PublicGrid)
    if method=="initialize":
        name=source.name if online else "Relay forecast CSV"
        result=dict(protocolVersion="2025-11-25",serverInfo={"name":name,"version":"1.0"},
                    capabilities={"tools":{}})
    elif method=="tools/list":
        spec=dict(SPEC,annotations=dict(readOnlyHint=True,openWorldHint=True),
                  description="仅请求已批准的 Open-Meteo 公共坐标，别名在本机核对。") if online else SPEC
        result=dict(tools=[spec])
    elif method=="tools/call" and req.get("params",{}).get("name")==SPEC["name"]:
        try:
            args=req["params"]["arguments"]
            if set(args)!={"query"}:
                raise ValueError
            text=json.dumps(forecast(source,args["query"]),ensure_ascii=False)
            result=dict(content=[dict(type="text",text=text)],isError=False)
        except (KeyError,ValueError,TypeError,OSError,csv.Error):
            reason="请检查公共预报点的别名、时区数据或网络。" if online else "缺少该地点的有效预报或文件格式错误。"
            result=dict(content=[dict(type="text",text=reason)],isError=True)
    else:
        return dict(reply,error={"code":-32601,"message":"Method not found"})
    return dict(reply,result=result)


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def do_POST(self):
        if (self.path!="/mcp" or self.headers.get("Origin") or
                self.headers.get("Host")!=f"127.0.0.1:{self.server.server_port}"):
            return self.send_error(403)
        try:
            n=int(self.headers["Content-Length"])
            if not 0<n<=8192:
                raise ValueError
            result=respond(json.loads(self.rfile.read(n)),self.server.source)
        except (ValueError,TypeError,AttributeError,RecursionError):
            return self.send_error(400)
        data=json.dumps(result).encode() if result else b""
        self.send_response(200 if result else 202)
        self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("csv",type=Path,nargs="?")
    parser.add_argument("--open-meteo",nargs=3,metavar=("ALIAS","LAT","LON"),
                        help="公共点别名、纬度、经度。仅适用于个人非商业用途。")
    parser.add_argument("--allow-public-forecast",action="store_true",
                        help="仅在查询时向 api.open-meteo.com 请求固定坐标的逐时气温，缓存 20 分钟。")
    parser.add_argument("--port",type=int,help="本机 HTTP 端口，默认仅提供 stdio")
    args=parser.parse_args()
    source=args.csv
    if args.open_meteo:
        if args.csv or not args.allow_public_forecast or args.port is None:
            parser.error("联网来源需单独指定 --port 与 --allow-public-forecast，不能同时传入文件。")
        try:
            source=PublicGrid(*args.open_meteo)
        except ValueError as exc:
            parser.error(str(exc))
    elif not args.csv or args.allow_public_forecast:
        parser.error("请选择本机预报文件或明确允许一个固定公共预报点。")
    if args.port is not None:
        if not 0<=args.port<=65535:
            parser.error("端口超出范围。")
        with ThreadingHTTPServer(("127.0.0.1",args.port),Handler) as server:
            server.source=source
            print(f"http://127.0.0.1:{server.server_port}/mcp",flush=True)
            server.serve_forever()
    else:
        for raw in sys.stdin.buffer:
            if len(raw)>8192:
                return
            response=respond(json.loads(raw),args.csv)
            if response:
                print(json.dumps(response,ensure_ascii=False),flush=True)


if __name__=="__main__":
    main()
