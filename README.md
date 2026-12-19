# Relay · Mori

**项目首要目标是让 Mori 成为理解一个人、能长期主动跟进的个人助理。** Mori 要理解你的长期偏好，看懂不同事情之间的关系，判断何时主动关注、何时值得打扰你，并在授权范围内安全调用工具和外部 Agent。

[首要目标与验收标准](docs/01-product-plan-v1-1-0.md) · [目标与职责图](diagrams/product-plan-v1-1-0.html)

Relay 是一个本机优先的个人助理。它帮你盯提醒和来信，把适合的任务交给已接入的 Agent，并将结果带回原任务。提醒、对话和审批保存在本机。关闭网页后，只要服务还在运行，提醒和后台任务就会继续。

[当前架构方案](docs/08-autonomous-agent-v3-1-0.md) · [离线框架图](diagrams/autonomous-agent-v3-1-0.html) · [版本记录](docs/00-version-history.md)

正式工作区采用 [v2.2.0 交互](docs/09-personal-interaction-live-v2-2-0.md)。打开 Mori 就可以交办。进展、日程、搜索和个人设置按需展开，关闭后继续原来的对话。日程可以关联指定的飞书日历安排，时间变化时由你决定是否调整本机提醒。进展可以查看真实交付并单独提交复核。查看[界面关系图](diagrams/personal-interaction-live-v2-2-0.html)。

**正式桌面版的通用 Harness 已切换至 Pi Agent Core 1.10.0。** Pi 驱动问答和工具循环。Mori 继续管理长期记忆、主动跟进、权限和结果。已保存密钥时，DeepSeek Flash 是首选主模型。DSH 可通过 Pi 接受独立文字委托。选型依据见[执行循环选型评估](docs/10-harness-selection-v1-2-0.md)与[替换范围和成本图](diagrams/harness-selection-v1-2-0.html)。

历史版本的[任务与日程离线原型](prototype/personal-interaction-v1-1-0.html)使用虚构场景，不影响现有工作区。另见[交互要求](docs/09-personal-interaction-v1-1-0.md)和[用户旅程图](diagrams/personal-interaction-v1-1-0.html)。

## 快速开始

**基础版**　仅需提醒、资料管理和明确委托时，macOS 可双击 `Relay.command`；也可以在项目根目录运行：

```sh
python3 -m relay --open
```

打开 [本机工作区](http://127.0.0.1:8765)。需要 Python 3.9+ 和 macOS / Linux；基础运行不需 `pip install`、Node、云账户或 API Key。默认数据目录是 `~/.relay/`，不在仓库中。Git 同步的是程序和文档，不会把对话历史带到另一台设备。

**第一次试用**　在对话里发「1分钟后提醒我起身」，去日程里看登记记录，等提醒回到对话。再发「记住：周报先写结论」；刷新后发「查记忆：周报」，仍能找到。

**交给模型做事**　在「我的 → 可用的 Agent」查看本机实际检测到的成员。用 `@codex`、`@devin`、`@dsh`、`@gpt` 等指定成员，也可以附一份文本材料。打开审批卡，核对将要提交的原文；未批准不会产生外部模型调用。没有凭据时，Relay 会说明如何接入，不会编造结果。

接入 DeepSeek Harness 时打开「我的 → 可用的 Agent → DSH Worker → 配置接入」，检查 CLI 并保存开放平台的 API Key。无需重启，不要把密钥发进对话。

**在这台 Mac 验收完整的 Mori 与 Pi 执行循环**　相邻的 super-agent 需已准备 Freefall、Swift 客户端、llama.cpp 和本地模型。需 Node.js 22.19 或更高版本，本机使用 25.6.1。首次运行桌面版或全量测试前，在仓库根目录按锁文件安装一次依赖。

```sh
npm ci --prefix relay/pi --ignore-scripts
```

以下命令使用独立验收目录，保留该目录的既有记录。请先确认同一目录未被其他实例使用。

```sh
python3 -B -m relay --desktop --home .relay/acceptance-v11 --port 8894
```

打开 [桌面版](http://127.0.0.1:8894/?relay=10#chat)。对话、提醒和交付保存在指定目录。桌面授权仍按页面管理，限计算器与测试文档，模型与费用在「我的 → 模型与数据」查看。终端退出后不再执行提醒或检查。

第一次发送普通消息时选择本页授权范围。要让 DeepSeek 同时规划和核验桌面操作，勾选文字和目标窗口数据两项，首次操作时再确认设备范围。也可以选择仅用本机。单独请 DSH Worker 核对文字时，在原页面核对本次交接的原文。Pi 委托的 DSH、桌面推理和主模型共用本页 DeepSeek 预算。其他成员仍按各自接入方式和费用规则执行。

在「我的 → 连接的应用」检查已登录的飞书 CLI 身份。连接日历、文档、项目消息或邮箱时选择读取期限。邮箱需要当前身份有可用主邮箱。选资料时从输入框的「＋」进入，候选仅保留 30 分钟，正文只交给本机模型。飞书连接不调用写接口。可单独开启日历参考和冲突检查，或在日程添加消息或邮件关注。后台检查间隔约 5 分钟，关键词关注仅比较最近返回的一页。通用 IMAP 和 iCalendar 使用原有 relay.connect 连接器，页面会给出当前端口及目录。

**运行本地回归测试**

```sh
python3 -B -m unittest discover -s tests -v
node tests/test_personal_projection.mjs
```

## 历史界面

以下截图保留旧版工作区的运行记录。最新入口和信息结构见上方 v2.1.0 交互要求。

| 对话 | 日程 |
| --- | --- |
| ![对话](docs/screenshots/chat.png) | ![日程](docs/screenshots/schedule.png) |
| 提醒、承诺和审批都在对话里完成；交给外部成员前必须核对原文 | 周历：提醒、关注项、例行任务和安静时段，一眼看到 Mori 做过什么、接下来做什么 |

| 收件箱 | 团队 |
| --- | --- |
| ![收件箱](docs/screenshots/inbox.png) | ![团队](docs/screenshots/team.png) |
| 统一展示收到的每件事及其处理结果；没说的事留痕，可一键纠正 | 本机检测到的执行成员；派单开关和接入配置都在本机，不编造结果 |

## 继续阅读

- [使用、接入、运行边界和验收手册](docs/05-local-release.md)
- [前端规范与人工验收清单](docs/06-frontend-standard.md)
- [核心机制](docs/02-core-mechanisms.md) · [周历与收件箱](docs/03-schedule-and-inbox.md) · [Mori 形象](docs/04-persona.md)
- [离线设计 demo](prototype/index.html) 仍保留作对照，不是产品启动入口。
