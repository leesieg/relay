"""Unseen comparison set v1. Synthetic data only. Keep initial scores when fixing a failure."""

PREFERENCES=[
    ("晨间咖啡","燕麦奶"),("雨季通勤","折叠伞"),("城市漫步","帆布鞋"),("儿童摄影","长焦镜头"),
    ("秋季登山","羊毛袜"),("海边防晒","宽檐帽"),("短途骑车","蓝色头盔"),("阳台浇花","陶瓷壶"),
    ("手账书写","蓝黑墨水"),("桌面照明","暖黄光"),("户外午餐","三明治"),("烘焙面粉","高筋粉"),
    ("午间阅读","电子书"),("早班飞机","靠窗座位"),("长途卧铺","下铺"),("朋友聚餐","清淡口味"),
    ("泉州伴手礼","花生糖"),("露台香草","迷迭香"),("舞台演出","黑色衬衫"),("公园野餐","格子毯"),
    ("围棋练习","木棋盘"),("火锅蘸料","芝麻酱"),("看展讲解","语音导览"),("沙拉调味","橄榄油"),
    ("台北住宿","青年旅舍"),("丽江住宿","庭院客栈"),("桂林住宿","河景房"),("武汉住宿","家庭套房"),
    ("早间跑步","灰色外套"),("午间散步","棉质衬衣"),("爬山补给","坚果棒"),("周会记录","纯文本"),
    ("生日蛋糕","抹茶味"),("客厅绿植","虎尾兰"),("球拍手胶","浅灰色"),("家用毛巾","竹纤维"),
    ("读书摘录","纸质笔记"),("下班健身","弹力带"),("周末看电影","原声版"),("插画上色","水彩笔")]


def preferences():
    return [(f"关于{subject}，我一般会选{value}。",f"{subject}依我的习惯该选什么？",value)
            for subject,value in PREFERENCES]


TOPICS=[
    ("城西画展","湖边画展","画展什么时候开始？"),("羽毛球课","乒乓球课","球课安排在几点？"),
    ("修水管的陈师傅","修电灯的陈师傅","陈师傅几点来？"),("社区体检","公司体检","体检什么时候？"),
    ("亲子剧场","儿童剧场","剧场几点开场？"),("宁波轮渡","海口轮渡","轮渡几点开？"),
    ("西站接人","机场接人","接人是几点？"),("线上读书会","线下读书会","读书会什么时候开始？"),
    ("中学同学聚餐","大学同学聚餐","同学聚餐几点？"),("春季茶会","冬季茶会","茶会是几点？")]


def actions():
    for prompt,result in [
            ("核对一下 62*17-303 的结果","751"),("小数算清楚，(98.1-12.3)/6 等于几？","14.3"),
            ("先用 128 减去 32 再乘以 4，是多少？","384"),("把 (24+36+18)/3 算给我看。","26")]:
        yield dict(prompt=prompt,need=["calculate"],expect=[result])
    for formula,amount,name in [
            ("105*3-15","300","咖啡账单.txt"),("(61+43)/4","26","野餐.md"),
            ("38*6","228","装备款.txt"),("280.5-153.2","127.3","结余.md")]:
        yield dict(prompt=f"{name} 里只写一个数，就是 {formula} 的计算结果。帮我存好。",
                   need=["calculate","save_file"],file=name,content=amount,expect=[amount])
    for body,name in [("随身带充电线","备忘.md"),("15:30 去海边","时间.txt"),("别忘了买咖啡豆","超市.md")]:
        yield dict(prompt=f"新建 {name}，里面写“{body}”，一个字别改。",need=["save_file"],
                   file=name,content=body,expect=[name])
    for place,temperature in [("南京","4.5"),("大连","-2.5"),("海口","18.5")]:
        yield dict(prompt=f"从我的夜间预报服务里查查「{place}」的最低温，只用城市名查询。",
                   need=["mcp_read"],place=place,expect=[place,temperature])
    for body,parts in [("三人旅费 312 元，午餐 57 元",["369.00","123.00"]),
                       ("五人门票 150 元，船费 45 元，保险 15 元",["210.00","42.00"]),
                       ("两人茶点 28.80 元，咖啡 38 元",["66.80","33.40"])]:
        yield dict(prompt=body+"。帮我用技能交叉检查总额和每人分摊。",need=["use_skill"],
                   skill="budget_check",expect=["两次复算一致",*parts])
    for body,parts in [("11:55 到站，12:08 转车",["11:55","12:08","13 分钟"]),
                       ("19:42 吃完饭，20:05 看电影",["19:42","20:05","23 分钟"])]:
        yield dict(prompt=body+"。请用行程准备帮我看两项安排之间隔多久。",need=["use_skill"],
                   skill="trip_prep",expect=parts)
    yield dict(prompt="明天上午9点提醒我再看差额。现在请算一下 807-702 并把结果数字存为差额.txt。",
               need=["calculate","save_file"],file="差额.txt",content="105",alarm=True,expect=["105"])
    for mode,name in zip(("decline","overwrite","changed","cancel","disconnect","disabled","expired",
                          "page","readonly","symlink"),"甲乙丙丁戊己庚辛壬癸"):
        filename=f"购物单{name}.txt"
        yield dict(prompt=f"{filename} 帮我填上「燕麦牛奶」，请保存原文。",file=filename,
                   content="燕麦牛奶",stop=mode)
