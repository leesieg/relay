"""Import real events without granting the source access to the desktop API."""
import argparse
import hashlib
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from email import policy
from email.parser import BytesParser
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def mail(raw, source):
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    part = msg.get_body(preferencelist=("plain",))
    body = part.get_content() if part else "（没有纯文本正文）"
    key = str(msg.get("Message-ID") or digest(raw))
    refs = str(msg.get("References") or msg.get("In-Reply-To") or key).split()
    return {"kind": "mail.in", "key": digest(key.encode()), "thread": digest(refs[0].encode()),
            "source": source, "text": (f"{msg.get('From', '未知发件人')} · {msg.get('Subject', '无主题')}\n{body}")[:16000]}


def calendar(raw, source):
    content = re.sub(r"\r?\n[ \t]", "", raw.decode("utf-8-sig")).replace("\r\n", "\n")
    for match in re.finditer(r"^BEGIN:VEVENT\n(.*?)^END:VEVENT\s*$", content, re.M | re.S):
        event = match.group(1)
        fields = {}
        for line in re.sub(r"^BEGIN:VALARM\n.*?^END:VALARM\n?", "", event, flags=re.M | re.S).splitlines():
            name, sep, value = line.partition(":")
            if sep:
                fields[name.split(";")[0]] = (name, value)
        def val(k):
            return fields.get(k, ("", ""))[1]
        start = val("DTSTART")
        summary = val("SUMMARY").replace("\\,", ",").replace("\\n", "\n")
        uid = val("UID") or digest(event.encode())
        data = {"kind": "calendar.change", "source": source, "key": digest(event.encode()),
                "thread": digest((uid + val("RECURRENCE-ID")).encode()),
                "text": f"{summary or '日历事件'} · {start}\n{val('LOCATION')} {val('STATUS')}".strip()}
        if start:
            try:
                fmt = "%Y%m%d" if len(start) == 8 else "%Y%m%dT%H%M%S"
                dt = datetime.strptime(start.rstrip("Z"), fmt)
                tz = re.search(r';TZID="?([^";]+)', fields["DTSTART"][0])
                if start.endswith("Z"):
                    dt = dt.replace(tzinfo=timezone.utc)
                elif tz:
                    dt = dt.replace(tzinfo=ZoneInfo(tz[1]))
                if 0 < dt.timestamp() < 4102444800:
                    data["due"] = int(dt.timestamp())
            except (ValueError, ZoneInfoNotFoundError):
                pass  # Preserve an unknown floating time as source text, not invented urgency.
        yield data


def read_events(path, source):
    if path.stat().st_size > 12_000_000:
        raise ValueError("单个文件不能超过 12 MB。")
    raw = path.read_bytes()
    ext = path.suffix.lower()
    if ext == ".eml":
        return [mail(raw, source or "邮件导入")]
    if ext == ".ics":
        events = list(calendar(raw, source or "日历导入"))
        if not events:
            raise ValueError("未找到 VEVENT 日历事件。")
        return events
    if ext == ".json":
        obj = json.loads(raw)
        return obj if isinstance(obj, list) else [obj]
    raise ValueError("仅接受 .eml、.ics、.json")


def main():
    parser = argparse.ArgumentParser(description="把真实邮件、日历或事件 JSON 送入 Relay；不会移动或删除源文件。")
    parser.add_argument("path", type=Path, help="文件或收件目录")
    parser.add_argument("--watch", action="store_true", help="每 10 秒读取新增或修改的文件")
    parser.add_argument("--source", help="在收件箱里使用的来源名称")
    parser.add_argument("--home", default=os.getenv("RELAY_HOME", str(Path.home() / ".relay")))
    parser.add_argument("--port", type=int, default=int(os.getenv("RELAY_PORT", "8765")))
    args = parser.parse_args()
    cache = {}
    while True:
        try:
            token = (Path(args.home).expanduser() / "source-token").read_text().strip()
            paths = sorted(p for p in args.path.iterdir() if p.suffix.lower() in (".eml", ".ics", ".json") and p.is_file()) if args.path.is_dir() else [args.path]
            for p in paths:
                changed = p.stat().st_mtime_ns
                if cache.get(p) == changed:
                    continue
                events = read_events(p, args.source)
                for event in events:
                    req = Request(f"http://127.0.0.1:{args.port}/api/events", json.dumps(event).encode(),
                                  {"Content-Type": "application/json", "Authorization": "Bearer " + token})
                    with urlopen(req, timeout=10) as response:
                        response.read()
                cache[p] = changed
                print(f"{p.name}：已投递 {len(events)} 件（重复项由内核忽略）", flush=True)
        except (OSError, URLError, ValueError) as exc:
            print(f"导入未完成：{exc}", file=sys.stderr)
            if not args.watch:
                return 1
        if not args.watch:
            return 0
        time.sleep(10)


if __name__ == "__main__":
    raise SystemExit(main())
