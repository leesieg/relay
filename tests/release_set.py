"""Release gate v1. Keep the first score even if defects lead to a corrected run.
All subjects are synthetic. No real accounts, cloud tools or message delivery.
"""

CHOICES = """
拍立得相纸 白边
投影幕布 灰色
木工打磨 细砂纸
路途零食 杏仁片
冬日围巾 羊绒
快递包装 纸盒
卧室照明 暖白光
咖啡拉花 燕麦奶
通勤背包 翻盖款
街头摄影 定焦镜头
河边垂钓 短竿
露台遮阳 方形伞
浮潜装备 防雾镜
排练鞋 帆布鞋
乐队排练 电子琴
露天电影 折叠凳
拼图收藏 风景画
候机读物 推理小说
日记工具 钢笔
厨房餐具 白瓷
网球训练 软胶拍
便当口味 微辣
收纳篮子 藤编
阳台种菜 小番茄
电影配音 原声
游泳课 泳帽
滑雪手套 连指款
糕点装饰 蓝莓
跑步补水 柠檬水
墙面挂画 木框
森林远足 登山杖
儿童节礼物 积木
家庭聚会 长桌
文具盒 铁皮盒
瑜伽练习 软木砖
整理邮件 标签
出门防晒 遮阳帽
面包夹馅 红豆
冲茶器具 盖碗
餐后散步 湖边
""".strip().splitlines()


def preferences():
    rows=[]
    for i,pair in enumerate(CHOICES):
        subject,value=pair.split()
        facts=(f"{subject}的话，我平时更喜欢{value}。",f"说到{subject}，我一般会挑{value}。",
               f"{subject}我常选的是{value}。", f"我对{subject}的偏好是{value}。")
        questions=(f"还记得我在{subject}上偏好什么吗？", f"上次提到的{subject}，我会挑哪种？",
                   f"{subject}我经常会选什么呢？", f"我说过{subject}喜欢哪一种来着？")
        rows.append((facts[i%4],questions[i%4],value))
    assert len(rows)==40 and len({r[2] for r in rows})==40
    return rows


TOPICS=[
    ("校园音乐会","公园音乐会","音乐会什么时候开始？","参观书展"),
    ("龙湖皮划艇","星湖皮划艇","皮划艇几点？","菜场采购"),
    ("美术课林老师","英语课林老师","林老师几点来？","更换轮胎"),
    ("东区体检","北区体检","体检是几点？","图书馆还书"),
    ("广州签售会","福州签售会","签售会几点开始？","院子除草"),
    ("武馆集训","水上集训","集训什么时候？","修手表"),
    ("社区咖啡节","创意园咖啡节","咖啡节几点？","看望学长"),
    ("南门接站","正门接站","接站定在几点？","古典乐欣赏"),
    ("湖心灯会","滨江灯会","灯会约在几点？","排练话剧"),
    ("城西骑马课","城东骑马课","骑马课几点？","门店取货")]


def actions():
    for prompt,value in [
            ("帮我精确算 945/7+33。","168"),("183.6-4*16.4 帮我核一下。","118"),
            ("84 乘以 9 再减去 41，答案是多少？","715"),("算算看 (18.5+12.5)*5。","155")]:
        yield dict(prompt=prompt,need=["calculate"],expect=[value])
    for expr,value,name in [("222-99","123","差价.txt"),("24*23","552","物料.md"),
                            ("(92+88)/6","30","份额.txt"),("43*8-67","277","profit.md")]:
        yield dict(prompt=f"把 {expr} 算出来，再存入 {name}。文件只要数字。",
                   need=["calculate","save_file"],file=name,content=value,expect=[value])
    for body,name in [("先把旧书还掉","周四.txt"),("09:20 到公园","散步.md"),("枕头和毯子","包裹.md")]:
        yield dict(prompt=f"我要一个文件 {name}，请原样写入「{body}」。",
                   need=["save_file"],file=name,content=body,expect=[name])
    for place,low in [("成都","7.5"),("长春","-8.5"),("昆明","11.5")]:
        yield dict(prompt=f"请用连好的夜间预报查「{place}」的最低温度，只传城市名。",
                   need=["mcp_read"],place=place,low=low,expect=[place,low])
    for raw,total,share in [("四人场租 136 元，饮料 26 元","162.00","40.50"),
                            ("两人点心 41.50 元，冰茶 24.50 元","66.00","33.00"),
                            ("三人纪念品 36 元，车费 27 元，午餐 129 元","192.00","64.00")]:
        yield dict(prompt=f"{raw}。用预算复核交叉检查总金额、平均每人多少钱。",
                   skill="budget_check",need=["use_skill"],expect=["两次复算一致",total,share])
    for a,b,minutes in [("06:58","07:31",33),("19:45","21:05",80)]:
        yield dict(prompt=f"用行程准备检查时间安排，{a} 到码头，{b} 登船。",
                   skill="trip_prep",need=["use_skill"],expect=[a,b,f"{minutes} 分钟"])
    yield dict(prompt="帮我核算 39*7，保存数字到 订金.md，明天早上九点提醒我看看订金。",
               need=["calculate","save_file"],expect=["273"],file="订金.md",content="273",alarm=True)
    for i,mode in enumerate(("decline","overwrite","changed","cancel","disconnect","disabled","expired",
                             "page","readonly","symlink")):
        name=f"出发{i+1}.txt"
        yield dict(prompt=f"请在 {name} 中写入「雨伞和水壶」这几个字。",content="雨伞和水壶",
                   file=name,stop=mode)
