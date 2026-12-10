# Relay · Super Agent 产品方案项目

一个独立 Super Agent 产品（代号 **Relay**，默认主助理名 **Mori**（中文可呼唤「墨粒」，见 docs/04-persona.md））的方案设计仓库：串联 Devin / Grok / GPT / DSH 等 Agent，主动承接日常生活与工作事项，内核基于 DeepSeek Harness（DSH）。

当前阶段：**本机单用户产品实现**。以当前磁盘上的 Mori v0.5 原型为交互基线；原型保留作设计参考，不作为运行时的数据源。

## 目录约定

| 路径 | 放什么 | 命名 |
| --- | --- | --- |
| `docs/` | 方案文档、调研摘要、决策记录 | `NN-主题.md`（按阅读顺序编号）；调研类用 `references-*.md` |
| `diagrams/` | 框架图、流程图（HTML 可直接打开） | `kebab-case.html` |
| `prototype/` | 可交互产品原型，单文件 HTML，零外部依赖 | 入口固定 `index.html` |
| `relay/` | SQLite 内核、本机 HTTP 服务、执行器与权限配置 | Python 标准库；按职责命名 |
| `relay/web/` | 浏览器客户端、从原型移植的视觉资产 | 入口 `index.html`；不加载演示脚本 |
| `relay/web/marks/` | 随产品离线分发的成员识别图标 | 小写品牌名；来源与许可记入 `NOTICE.md`，只保留实际使用的图标 |
| `tests/` | 内核与接口回归；浏览器走查 | `test_*.py`；仅使用临时数据目录 |
| `docs/screenshots/` | README 引用的运行截图 | 在隔离工作区实拍，不用个人数据；界面大改后重拍 |

- 新增文档先想清楚放哪一层，不新建顶层目录；确需新增，先改本文件。
- 原型和框架图必须离线可打开（不依赖 CDN / Google Fonts），字体用系统字体栈。
- 过期方案不删，在文首标注 `> 已废弃：见 xx.md`，下一次大版本整理时清理。
- `python3 -m relay` 启动本机服务；`python3 -m unittest discover -s tests` 验证。仅监听回环地址，不自动部署。
- 根目录 `Relay.command` 是 macOS 双击启动入口；`README.md` 只放快速开始，接入与运维细节放 `docs/05-local-release.md`。
- 默认数据在 `~/.relay/`，可用 `RELAY_HOME` 隔离；数据和凭据不进仓库。测试不读取个人数据库、不触发真实付费调用。用户历史不自动清理。

## 术语（全项目统一，沿用 DSH 领域模型）

Source（事件源）· Trigger（事件）· Thread（线索）· Eval（研判）· Mandate（授权）· Ticket（任务）· Assignment（派单）· Subscription（订阅）· Channel（回写通道）· Policy（规则）· Executor（执行者，即各家 Agent）· Inbox / Outbox · Timer · Memory · Dreaming。

新概念必须先证明无法作为现有概念的属性，才能加入（DSH 000 Philosophy：Few concepts）。

## 设计准则

核心机制以 `docs/02-core-mechanisms.md` 为准：统一 Inbox、统一 Outbox、前后台交接、事件跟进、主动性与低打扰，记忆为底座。

1. 注意力预算优先：每条消息、每个设置都要证明价值大于它占用的注意力。
2. 两道闸分开：Inbox 权重管「要不要唤醒前台」，Outbox 管「要不要打扰用户」。用户消息固定 P0，不参与打分。
3. 提示词管表达，代码管底线：安静时段、频率上限、必达消息、事实保真由 Dispatcher 强制执行。
4. 静默必须留痕；承诺必须登记为 Timer / Subscription。
5. 前后台交接用「分级 + 预算 + 自动升级」，不依赖前台一次判准。
6. 交付三态分开：执行完成 ≠ Outbox 已发布 ≠ 客户端已显示。
7. 主动行为默认 `observe`，验证后才升到 `auto`；不可逆 / 对外 / 花钱的动作一律审批。

## 验证

- 文档：mermaid 块能渲染、链接可点。
- HTML：开发者负责代码、资源和接口检查；视觉与交互由用户在浏览器中人工验收，不用浏览器自动化或截图比对代替。
- 运行时界面遵循 `docs/06-frontend-standard.md`；需要样例时使用隔离工作区，不在个人数据中造验收样例。
