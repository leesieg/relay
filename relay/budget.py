"""Optional multi-process CNY ledger. Stores only aggregate usage and open reservations."""
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from uuid import uuid4


class NoCapacity(ValueError):
    """Refused before dispatch. Never use for failures after reserving a request."""


class Budget:
    def __init__(self, path, limit):
        self.file = Path(path).expanduser().resolve()
        if type(limit) is not int or limit <= 0:
            raise ValueError("费用上限必须为正的微元数。")
        self.file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with closing(self.connect()) as con, con:
            con.execute("CREATE TABLE IF NOT EXISTS limits(id INTEGER PRIMARY KEY, cap INTEGER NOT NULL)")
            con.execute("""CREATE TABLE IF NOT EXISTS usage(
                id TEXT PRIMARY KEY, stamp INTEGER NOT NULL, held INTEGER NOT NULL,
                paid INTEGER, input INTEGER, output INTEGER)""")
            con.execute("INSERT OR IGNORE INTO limits VALUES(1,?)", (limit,))
            if con.execute("SELECT cap FROM limits WHERE id=1").fetchone()[0]!=limit:
                raise ValueError("同一账本不允许更改额度。")
        self.limit = limit

    def connect(self):
        return sqlite3.connect(str(self.file), timeout=10)

    def reserve(self, amount):
        if type(amount) is not int or amount <= 0:
            raise ValueError("预算预留无效。")
        ref = uuid4().hex
        with closing(self.connect()) as con, con:
            con.execute("BEGIN IMMEDIATE")
            total = con.execute("SELECT coalesce(sum(coalesce(paid,held)),0) FROM usage").fetchone()[0]
            if total+amount>self.limit:
                raise NoCapacity("本次总预算不足，尚未发送请求。")
            con.execute("INSERT INTO usage(id,stamp,held) VALUES(?,?,?)", (ref,int(time.time()),amount))
        return ref

    def settle(self, ref, inp, out):
        if any(type(v) is not int or v<0 for v in (inp,out)) or not inp:
            raise ValueError("计量不完整，继续保留预算。")
        with closing(self.connect()) as con, con:
            if not con.execute("UPDATE usage SET paid=?,input=?,output=? WHERE id=? AND paid IS NULL",
                               (inp*2+out*8,inp,out,ref)).rowcount:
                raise ValueError("请求未预留或已结算。")

    def status(self):
        with closing(self.connect()) as con:
            counts = con.execute("""SELECT count(*),coalesce(sum(input),0),coalesce(sum(output),0),
                coalesce(sum(paid),0),coalesce(sum(CASE WHEN paid IS NULL THEN held ELSE 0 END),0)
                FROM usage""").fetchone()
        return dict(zip(("requests","input","output","estimate","pending"),counts),limit=self.limit)
