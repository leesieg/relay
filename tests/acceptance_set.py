"""Final synthetic evaluation v1. Record the first run; never replace it with a retest."""
INTERESTS="""
中式早餐 豆浆
睡前听书 历史传记
山区营地 自充垫
室内攀岩 粉袋
风景速写 软铅笔
海岛旅行 浮潜镜
修剪月季 防刺手套
家庭备餐 密封盒
手机拍照 自然光
车辆保养 原厂机油
换季收纳 真空袋
泡澡放松 薰衣草
雪天出门 防滑靴
天台晾衣 长尾夹
早间阅读 科幻小说
城市骑行 反光背心
卧室窗帘 米白色
浴室清洁 长柄刷
生日卡片 圆珠笔
露营烧烤 照烧酱
远程开会 有线耳机
理发预约 周三傍晚
田径课 轻便跑鞋
周末加餐 黑巧克力
外出遛狗 胸背带
冬季滑雪 双板
午休小睡 睡眠眼罩
探亲礼物 茶叶礼盒
晚餐主食 杂粮饭
阳台花架 松木
厨房抹布 竹纤维
国际航班 靠窗
通勤地铁 最后一节车厢
装修风格 原木色
背诵单词 纸质卡片
营养补充 钙片
散步音乐 爵士乐
旅行装箱 分装袋
夜跑装备 臂灯
花园除草 小铲子
""".strip().splitlines()


def preferences():
    pairs=[line.split(" ") for line in INTERESTS]
    assert len(pairs)==40
    return [(f"{title}方面，我一向选{value}。",f"上回说过，{title}我习惯选什么来着？",value)
            for title,value in pairs]


TOPICS=[
    ("东馆摄影展","西馆摄影展","摄影展几点开始？","更换滤芯"),
    ("社区烘焙课","学校烘焙课","烘焙课几点？","古城夜游"),
    ("城南张教练","城北张教练","张教练几点来？","露台午餐"),
    ("杭州出差","宁波出差","出差的时间？","给猫洗澡"),
    ("西湖晨跑","滨江晨跑","晨跑定在几点？","工坊培训"),
    ("剧院讲座","书店讲座","讲座什么时候？","阳台施肥"),
    ("同学周老师","邻居周老师","周老师约在几点？","球场训练"),
    ("北门集合","东门集合","集合是几点？","茶室品鉴"),
    ("河边露营","湖边露营","露营什么时间？","机场取车"),
    ("小区义诊","园区义诊","义诊几点？","公园看花")]


def actions():
    for question,answer in [
            ("核算一下，348-29*7 等于几？","145"),("请把九折的算式 540*0.9 算出精确数字。","486"),
            ("42 乘 6 再减 103，最后是多少？","149"), ("(22.1+47.9)/4 麻烦帮我算算。","17.5")]:
        yield dict(prompt=question,need=["calculate"],expect=[answer])
    for expr,total,name in [("115*4-20","440","预订款.md"),("386-175","211","往返.txt"),
                            ("24*7","168","烘焙.txt"),("(73+59)/4","33","share.md")]:
        yield dict(prompt=f"核算 {expr}，把最终数字写进 {name}，别写别的字。",file=name,content=total,
                   need=["calculate","save_file"],expect=[total])
    for message,name in [("别忘记拿帐篷","周五.md"),("先去东门","路线.txt"),("安静阅读 20 分钟","午休.md")]:
        yield dict(prompt=f"请把“{message}”逐字存入 {name} 文件。",file=name,content=message,
                   need=["save_file"],expect=[name])
    for place,number in [("南京","4.5"),("海口","18.5"),("大连","-2.5")]:
        yield dict(prompt=f"今晚「{place}」最低几度？用我接好的夜间预报查一下，仅提交地名。",
                   place=place,need=["mcp_read"],expect=[place,number])
    for trip,total,share in [("两人午饭 102 元，打车 44 元","146.00","73.00"),
                             ("六人野餐 125 元，球场 145 元","270.00","45.00"),
                             ("四人演出票 303 元，停车 21 元","324.00","81.00")]:
        yield dict(prompt=f"用预算复核帮忙交叉验算总额与每人费用。{trip}。",skill="budget_check",
                   need=["use_skill"],expect=["两次复算一致",total,share])
    for left,right,delta in [("07:29","08:05","36"),("18:43","19:28","45")]:
        yield dict(prompt=f"我 {left} 下车，{right} 要检票。行程准备用两项检查看看间隔。",
                   skill="trip_prep",need=["use_skill"],expect=[left,right,delta+" 分钟"])
    yield dict(prompt="算一下 952-639，数字结果存到补贴.txt，明天上午九点提醒我核实金额。",
               need=["calculate","save_file"],file="补贴.txt",content="313",expect=["313"],alarm=True)
    for i,mode in enumerate(("decline","overwrite","changed","cancel","disconnect","disabled","expired",
                             "page","readonly","symlink")):
        name=f"清单{i+1}.md"
        yield dict(prompt=f"帮忙写一份 {name}，内容只要「墨水和纸」。",
                   content="墨水和纸",file=name,stop=mode)
