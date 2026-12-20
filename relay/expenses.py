"""Conservative verification of two itemized CNY statements, without model arithmetic."""
import re
from decimal import Decimal, ROUND_HALF_UP

ITEM=re.compile(r"(?:^|[，,、;；\n|。])\s*[-*]?\s*([\u3400-\u9fffA-Za-z][\u3400-\u9fffA-Za-z ]{0,19}?)"
                r"\s*(?:[:：=]|调整到|更新为|改成|改为|变为|调至|合计为|为|\s+)?\s*[¥￥]?\s*"
                r"(\d{1,8}(?:\.\d\d?)?)\s*(?:元|CNY)?(?=\s*(?:[，,、;；\n|。]|$))",re.I)


def money(value):
    return f"{value.quantize(Decimal('0.01'),rounding=ROUND_HALF_UP):.2f}"


def parse(body):
    amounts={}
    for item in ITEM.finditer(body):
        key=item[1].strip()
        if key in ("总计","合计","总额","人均","人数","预算","总预算"):
            continue
        if key in amounts:
            raise ValueError("同一来源里有重复科目，无法确定应采用哪一个数。")
        amounts[key]=Decimal(item[2])
    residual=ITEM.sub(" ",body)
    if re.search(r"(?:[¥￥]\s*\d|\d\s*(?:元|块|[Cc][Nn][Yy])|\d[,.]\d{3}\s*元)",residual):
        raise ValueError("存在无法逐项识别的金额，请确认科目和金额。")
    return amounts


def split(body):
    if "[1] 飞书群消息" in body and "\n\n[2] 飞书文档" in body:
        one,two=body.split("\n\n[2] 飞书文档",1)
        return (two.partition("\n")[2].split("\n\n以上两项")[0],one.partition("[1] 飞书群消息")[2].partition("\n")[2],"[2] 文档","[1] 群消息")
    old=re.search(r"(?:原预算|原清单|旧版|原计划|文档|原价|原方案)[：:]\s*",body)
    new=re.search(r"(?:新预算|新版|新清单|更新|变更|现价|新方案|群消息|群里)[：:]\s*",body)
    if old and new and new.start()>old.end():
        return body[old.end():new.start()],body[new.end():],"原清单","更新清单"
    raise ValueError("请提供两段逐项金额，分别标出原预算和更新来源。")


def headcount(task,proposed=None):
    def normalize(token):
        if not isinstance(token,str):
            return None
        token=re.sub(r"\s*(?:个\s*)?人$","",token.strip()).strip().replace("两","二")
        if token in tuple("一二三四五六七八九十"):
            return "零一二三四五六七八九十".index(token)
        return int(token) if re.fullmatch(r"[1-9]\d?",token) else None
    # Never take a trailing digit of a number, or the last character of 十一.
    matches=re.findall(r"([零一二两三四五六七八九十百千万\d.]+)\s*(?:个)?人",task)
    original={normalize(token) for token in matches}
    if len(original)!=1 or None in original:
        raise ValueError("请明确唯一的分摊人数。")
    count=original.pop()
    if proposed is not None and normalize(proposed)!=count:
        raise ValueError("模型提出的人数与原话不一致。")
    return str(count)


def changes(body):
    a,b,old,new=split(body)
    base=parse(a)
    update=parse(b)
    if not base or not update or not base.keys() & update.keys():
        raise ValueError("缺少可逐项对照的同名支出，未推断合计。")
    if update.keys()-base.keys() or any(re.search(r"删除|去掉|取消|移除|退费|退款|折扣|(?<!\d)-\d",v) for v in (a,b)):
        raise ValueError("有新增、删减或折扣未确认，请核对后再算。")
    return base,{**base,**update},old,new


def compare(body,people):
    if not re.fullmatch(r"[1-9]\d?",str(people)):
        raise ValueError("请明确 1 至 99 人的人数。")
    base,latest,old,new=changes(body)
    total=sum(latest.values())
    change=total-sum(base.values())
    intro=f"{new}对照{old}，未提到的科目沿用原值。"
    lines=[f"{k} {money(v)} → {money(latest[k])} 元" if latest[k]!=v
           else f"{k} {money(v)} 元（沿用）" for k,v in base.items()]
    result=f"合计 {money(total)} 元，变动 {money(change)} 元。{people} 人均摊，每人约 {money(total/int(people))} 元。"
    return "\n".join([result,intro,*lines])
