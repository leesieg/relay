"""Optional 14-day manual scorecard. No connection to Relay, accounts or personal content."""
import argparse
import csv
from datetime import date,timedelta
from decimal import Decimal
import json
import re


FIELDS=("日期","应交付","按约完成且有凭据","其中无需重述或催问","重复交代次数","催问次数",
        "误打扰","漏报","有效建议","主动取消","未到期","费用元")
DAYS=14


def template(stream,start):
    out=csv.writer(stream)
    out.writerow(FIELDS)
    for n in range(DAYS):
        out.writerow([(start+timedelta(days=n)).isoformat()]+[""]*(len(FIELDS)-1))


def score(stream):
    rows=csv.reader(stream)
    if tuple(next(rows,[]))!=FIELDS:
        raise ValueError("表头不匹配，请使用本版生成的表。")
    sums=[0]*(len(FIELDS)-2)
    fee=Decimal(0)
    days=0
    empty=[]
    prior=None
    for number,row in enumerate(rows,1):
        if number>DAYS or len(row)!=len(FIELDS):
            raise ValueError("行数或列数不匹配。")
        try:
            day=date.fromisoformat(row[0])
        except ValueError:
            raise ValueError(f"第 {number} 天需要填写有效日期。") from None
        if prior and (day-prior).days!=1:
            raise ValueError("日期必须连续，未观察的日期请保留整行空白。")
        prior=day
        if not any(row[1:]):
            empty.append(number)
            continue
        if (not all(re.fullmatch("[0-9]{1,7}",x) for x in row[1:-1])
                or not re.fullmatch(r"[0-9]{1,7}(?:\.[0-9]{1,6})?",row[-1])):
            raise ValueError(f"第 {number} 天请填完整非负计数和费用。未观察可只填日期。")
        counts=list(map(int,row[1:-1]))
        due,proof,unassisted=counts[:3]
        if not unassisted<=proof<=due:
            raise ValueError(f"第 {number} 天的完成数与应交付数不一致。")
        sums=[a+b for a,b in zip(sums,counts)]
        fee+=Decimal(row[-1])
        days+=1
    if days+len(empty)!=DAYS:
        raise ValueError("请保留模板中的全部十四行。")
    ratio=f"{100*sums[2]/sums[0]:.1f}%" if sums[0] else None
    return {"已观察天数":days,"缺记录天序":empty,"已观察合计":dict(zip(FIELDS[1:-1],sums)),
            "已观察费用元":str(fee),"无需重述或催问的成功委托占比":ratio,
            "是否满十四天":days==DAYS}


def main():
    p=argparse.ArgumentParser(description="仅统计手工填写的计数，不读取对话或调用模型。")
    p.add_argument("csv")
    p.add_argument("--create",type=date.fromisoformat,metavar="YYYY-MM-DD",help="按试用首日新建空表，已有文件不覆盖")
    a=p.parse_args()
    try:
        if a.create:
            with open(a.csv,"x",encoding="utf-8-sig",newline="") as f:
                template(f,a.create)
        else:
            with open(a.csv,encoding="utf-8-sig",newline="") as f:
                print(json.dumps(score(f),ensure_ascii=False,indent=2))
    except (OSError,ValueError,csv.Error) as exc:
        p.error(str(exc))


if __name__=="__main__":
    main()
