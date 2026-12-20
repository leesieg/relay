"""A firing is identified by (follow, UTC instant). Recurring schedules retain local wall time."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def available():
    try:
        for name in ("America/New_York","Asia/Shanghai","UTC"):
            ZoneInfo(name)
        return True
    except ZoneInfoNotFoundError:
        return False


def zone(name):
    try:
        if not isinstance(name,str) or not 0<len(name)<96:
            raise ValueError
        return ZoneInfo(name)
    except ZoneInfoNotFoundError:
        if not available():
            raise ValueError("缺少系统时区数据，请安装 tzdata 后重试。") from None
        raise ValueError("请选择有效的时区，例如 Asia/Shanghai。") from None
    except ValueError:
        raise ValueError("请选择有效的时区，例如 Asia/Shanghai。") from None


def weekday_start(due,name):
    dt=datetime.fromtimestamp(due,zone(name) if name else None)
    if dt.weekday()<5:
        return due
    return following_time(due,due,"weekdays",dict(timezone=name,local_clock=dt.strftime("%H:%M:%S")))


def register(e,fid,due,name):
    tz=zone(name) if name else None
    dt=datetime.fromtimestamp(due,tz)
    e.q("""INSERT INTO timer_clock(follow,timezone,local_clock,weekday)
        VALUES(?,?,?,?)""",fid,name or "",dt.strftime("%H:%M:%S"),dt.weekday())


def following_time(now,anchor,cadence,clock):
    tz=zone(clock["timezone"]) if clock["timezone"] else None
    base=datetime.fromtimestamp(now,tz).date()
    wall=datetime.strptime(clock["local_clock"],"%H:%M:%S").time()
    anchor_day=datetime.fromtimestamp(anchor,tz).date()
    # Skip a second fold of the same local day. Across a spring gap use the first
    # representable minute, keeping the original regular hour on subsequent days.
    day=max(base,anchor_day+timedelta(days=1))
    for _ in range(10):
        if not (cadence=="weekly" and day.weekday()!=clock["weekday"] or
                cadence=="weekdays" and day.weekday()>=5):
            planned=datetime.combine(day,wall,tzinfo=tz)
            for minute in range(181):
                target=planned+timedelta(minutes=minute)
                stamp=int(target.timestamp())
                if datetime.fromtimestamp(stamp,tz).replace(tzinfo=None)==target.replace(tzinfo=None):
                    if stamp>now:
                        return stamp
                    break
        day+=timedelta(days=1)
    raise ValueError("未找到下一次有效本地时间。")


def fired(e,f,eid):
    clock=e.one("SELECT * FROM timer_clock WHERE follow=?",f["id"])
    if not clock:
        register(e,f["id"],f["due"],None)
        clock=e.one("SELECT * FROM timer_clock WHERE follow=?",f["id"])
    skipped=0
    if f["cadence"] in ("daily","weekly","weekdays"):
        next_time=f["due"]
        while skipped<366 and next_time<e.now:
            try:
                next_time=following_time(next_time,next_time,f["cadence"],clock)
            except ValueError:
                # This firing already has an absolute due time. Record a gap when
                # scheduling its successor below, without blocking unrelated timers.
                break
            if next_time<=e.now:
                skipped+=1
    e.q("UPDATE timer_clock SET checked=?,delivered=?,missed=? WHERE follow=?",e.now,eid,skipped,f["id"])
    return clock


def advance(e,f,clock,anchor,observed):
    try:
        due=following_time(observed,anchor,f["cadence"],clock)
    except ValueError as exc:
        e.q("INSERT OR REPLACE INTO timer_issues VALUES(?,?,?,?,?)",
            f["id"],anchor,observed,e.now+600,str(exc))
        return
    e.q("DELETE FROM timer_issues WHERE follow=?",f["id"])
    e.q("UPDATE appointments SET anchor=? WHERE follow=?",due,f["id"])
    e.q("UPDATE follows SET due=? WHERE id=?",due,f["id"])


def retry(e):
    for f in e.rows("""SELECT f.id,f.cadence,i.anchor,i.observed,c.timezone,c.local_clock,c.weekday
                    FROM timer_issues i JOIN timer_clock c USING(follow) JOIN follows f ON f.id=c.follow
                    WHERE f.status='active' AND i.recheck<=?""",e.now):
        # Resume from the observed firing. A late next occurrence is then handled
        # by the regular missed-window logic, never by replaying the delivered one.
        advance(e,f,f,f["anchor"],f["observed"])
