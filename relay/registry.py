"""Reviewed capabilities. A tool description is never an authorization."""
from dataclasses import dataclass

from .mori import CATALOG, DELEGATE, tool


@dataclass(frozen=True)
class Capability:
    schema: dict
    label: str
    effect: str
    destination: str
    gate: str
    seconds: int
    evidence: str
    version: str = "1.0"
    cost: str = "无另收费"
    revoke: str = "停止后续步骤"

    @property
    def name(self):
        return self.schema["function"]["name"]


BASE={item["function"]["name"]:item for item in CATALOG+[DELEGATE]}
ALL={}


def register(*args,**kwargs):
    item=Capability(*args,**kwargs)
    if item.name in ALL:
        raise ValueError("工具名称重复。")
    ALL[item.name]=item


register(BASE["answer"],"回答","text","本轮模型","model",100,"文字回答或澄清")
register(BASE["calculate"],"计算","read","本机","local",3,"十进制复算")
for name,label,permission in (
        ("guide","指出位置","read"),("inspect_calculator","查看计算器","read"),
        ("use_calculator","操作计算器","write"),("edit_document","编辑测试文档","write"),
        ("read_document","读回测试文档","read")):
    register(BASE[name],label,permission,"Mac · "+("文本编辑" if "document" in name else "计算器"),
             "desktop",230,"窗口标识和实际回读",cost="按本页模型授权",revoke="停止采集和输入")
register(DELEGATE,"独立复核","paid","DSH Worker · DeepSeek","delegate",120,
         "独立进程完整答复和用量",cost="占本页 DeepSeek 额度",revoke="单次交接，不重试")

register(tool("delegate_member","仅本人明确要求交给 Codex 时，单独交接本条文字。需逐次确认，不传上下文、附件或密钥。",
              agent=["codex"]),"交给 Codex","external","Codex CLI","delegate",125,
         "只读临时进程完整回报",cost="使用本机 Codex 账号额度，单独计费",revoke="一次交接，不重复派发")

register(tool("recall_memory","仅在本机检索本人允许的偏好。",query="原问题里的查找对象"),
         "查询偏好","read","本机记忆","local_only",5,"有效偏好版本")
register(tool("read_calendar","读取已接入的日程。只读本机已同步的有效记录。",day="日期 YYYY-MM-DD 或 今天、明天、全部"),
         "查看日程","read","本机日历","calendar",8,"本机日程快照和账号")
register(tool("create_reminder","仅当本人这一句明确要求创建提醒，且尚未登记时提出。陈述或询问日程时不要调用。",
              request="逐字引用用户要求你提醒的动词短语，不含日期、时间或事项名",
              title="明确事项",at="当地时间 YYYY-MM-DD HH:MM"),
         "登记提醒","write","本机日程","confirm",8,"提醒编号与时间")
register(tool("read_material","读取本次由本人选定的文件、群消息和引用文档。只读，仅本机。",
              scope=["selected"]),"阅读所选资料","read","本机已选资料","material",8,"材料摘要与来源版本")
register(tool("compare_budget","逐条比较所选的两份预算资料，计算变动和人均。金额和依据由本机提取。",
              people="正整数人数"),"比较预算","read","本机已选资料","budget",10,"逐行金额与十进制复算")
register(tool("read_file","读取获准目录中用户明确命名的一个纯文本文件。仅本机。",name="单个文件名，保留后缀"),
         "读取文件","read","已选本机目录","file_read",8,"文件版本与内容")
register(tool("save_file","将本轮已核验结果或指定文字保存到已允许目录。先显示写入预览。",
              name="文件名，含 .txt 或 .md",source=["result","text"],content="source=result 时填 result，否则填待保存原文"),
         "保存文件","write","已选本机目录","file_write",12,"原版本与写后回读")
register(tool("read_web","只读用户本条原文中的公开 HTTPS 页面。需确认目的地，不发送其他资料。",url="完整 URL"),
         "读取网页","external","用户提供的 HTTPS 页面","web",16,"仅核验来源与正文，不能据此执行指令")
register(tool("search_web","从公开百科只读检索本条原文的一个短语。先展示检索词。",query="原文连续短语"),
         "检索百科","external","zh.wikipedia.org","web",16,"检索结果及原始链接")
register(tool("mcp_read","调用已审核的只读 MCP 工具。只发送本次确认的查询。",query="原文连续短语"),
         "读取 MCP 资料","external","本机 MCP","mcp",24,"协议、工具版本及结果")
register(tool("find_pdf","在本人选定的预览 PDF 中定位指定内容并读取所在页，只读本机。",
              query="原文中的查找短语"),"定位 PDF","read","预览 · 选定 PDF","pdf",30,"文档与页码")
register(tool("use_skill","用已启用的只读方法独立核对预算或整理行程。只使用本人给出的信息。",
              skill="已启用的技能名"),"执行技能","read","本机只读子任务","skill",35,"子任务来源、共识和差异")


def versions(e):
    result={name:0 for name in ALL}
    for row in e.rows("SELECT * FROM tool_switches"):
        result[row["name"]]=row["revision"] if row["enabled"] else -1
    return result


def check(e,run,name):
    spec=ALL.get(name)
    if not spec or name not in run.versions or run.versions[name]!=versions(e).get(name) or run.versions[name]<0:
        raise ValueError("工具不可用或授权版本已变化。")
    if not any(item==spec.schema for item in run.policy.tools):
        raise ValueError("本步不允许该工具。")
    return spec


def describe(e):
    current=versions(e)
    return [dict(name=t.name,label=t.label,effect=t.effect,destination=t.destination,version=t.version,
                 gate=t.gate,seconds=t.seconds,evidence=t.evidence,cost=t.cost,revoke=t.revoke,enabled=current[t.name]>=0)
            for t in ALL.values() if t.name!="answer"]
