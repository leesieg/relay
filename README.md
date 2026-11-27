# Relay · Mori

Relay 是一个本机优先的个人助理，默认助理名叫 Mori。它帮你盯提醒和来信，把适合的任务交给已接入的 Agent，并将回报带回原任务。提醒、对话和审批保存在本机；关闭网页后，只要服务还在运行，提醒和后台任务就会继续。

## 快速开始

克隆本仓库后，macOS 可双击 `Relay.command`；也可以在项目根目录运行：

```sh
python3 -m relay --open
```

打开 [本机工作区](http://127.0.0.1:8765)。需要 Python 3.9+ 和 macOS / Linux；基础运行不需 `pip install`、Node、云账户或 API Key。默认数据目录是 `~/.relay/`，不在仓库中。Git 同步的是程序和文档，不会把对话历史带到另一台设备。

**第一次试用**：在对话里发「1分钟后提醒我起身」，去日程里看登记记录，等提醒回到对话。再发「记住：周报先写结论」；刷新后发「查记忆：周报」，仍能找到。

**交给模型做事**：在「团队」查看本机实际检测到的成员。用 `@devin`、`@dsh`、`@gpt` 等指定成员，也可以附一份文本材料。打开审批卡，核对将要提交的原文；未批准不会产生外部模型调用。没有凭据时，Relay 会说明如何接入，不会编造结果。

运行本地回归测试：

```sh
python3 -m unittest discover -s tests -v
```

## 继续阅读

- [使用、接入、运行边界和验收手册](docs/05-local-release.md)
- [核心机制](docs/02-core-mechanisms.md) · [周历与收件箱](docs/03-schedule-and-inbox.md) · [Mori 形象](docs/04-persona.md)
- [离线设计 demo](prototype/index.html) 仍保留作对照，不是产品启动入口。
