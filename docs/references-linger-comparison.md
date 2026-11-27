# Relay 与 Linger：从“提醒我”到“替我办完”

**结论：Linger 在接入工作现场、跨来源记忆和实际操作电脑上领先，也更接近能分发给陌生用户的产品。Relay 已是能自用的单用户应用，最值得保留的是可核对的授权、低打扰规则和交付记录。下一步不是追平 Linger 的工具数量，而是让 Mori 能独立办完一件真实事务，并证明它不会为没价值的事打扰你。**

比较日期：2026-11-27。Relay 看当前运行代码，不把离线 demo 或方案路线图算作交付。Linger 看固定 [main 快照][tree]，公开桌面版则单独看 [0.1.11 Beta 发布][release]：两者不是同一提交。下文的“支持”指存在可追踪的执行路径，不等于我用真实账户验证过每种集成。

## 一、业务能力：用同一件事比较

假设明天要见客户，对方今晚发邮件说：“合同金额改了，请更新会前材料。”

| 用户要完成的事 | Relay 当前能做什么 | Linger 当前能做什么 | 差异对用户意味着什么 |
| --- | --- | --- | --- |
| 发现变化、决定要不要告诉我 | 读 IMAP、iCalendar、事件接口等；按来源、类型、时限和规则分道。用户主动登记的关键词命中会通知；普通来信不做跨源语义判断 | 授权后为 Gmail、Outlook、Google Calendar、Slack 提及等安装监听；按事项状态去重，把已学规则、待跟进事项交给 Another Me 研判。非紧急事件受静默时段和每日门槛约束。见[研判][L1]、[监听][L1b] | Mori 可预测地盯住“合同”这个词；Linger 有依据去判断“一封信是否影响明天的会”。后者更有用，也依赖模型判断正确 |
| 找出上次谈妥的金额和依据 | 手动笔记、用户指令和按任务/时间切出的对话摘录；FTS5 可用时做中英文词项检索。当前摘录主要来自用户侧消息，不会自动把这封来信编成客户页 | [共享个人 Wiki][L2] 按客户、联系人、项目、主题、会议组织，另外有各 Agent 的私有记忆；[校验候选更新的来源][L2b]，[原始材料与总结分开排序][L2c] | Relay 能找“我让它记住什么”；Linger 更接近回答“我们上次怎么定的、根据哪封信、后来改过没有”。**Linger 当前的这条检索路径也不是靠 embedding 或重排模型** |
| 让几位成员一起更新材料 | 显式 `@` 多位成员后分别审批、并行回答、按署名拼接回报。可给同一任务追加要求；不会因追加内容悄悄更改已经获批的输入 | [Room 协作协议][L3] 有负责人、接收方、汇报对象和修订号；前台 Meta 可把长任务交给独立会话的 AlterEgo，[追加、等待审批、停止并收回报告][L3b] | “让 GPT 和 Grok 分别给意见”Relay 已能做；“研究员先查，写作者据此更新同一份材料，主助理验收”不是当前 Relay 的汇总能力 |
| 把正文变成可用的工作成果 | 成员主要交付文本；可附小型 UTF-8 材料、下载 Markdown。实际对外动作有两个窄接口：SMTP 发信、从已有分支创建草稿 PR。**生成草案与提交是两步**，不是模型已替你发信或改仓 | 有文档工作区、文件、桌面与浏览器操作以及多种连接器。[连接器审批][L4] 区分发送、普通草稿和需审查的写入；桌面输入有[执行日志][L4b]和[平台差异][L4c] | Linger 的能力上限是进入工作现场做事，不只是给一段文字。Relay 的范围窄，但批准邮件前能精确看到收件人和正文；两者都不能由“代码存在”推断一次办成 |
| 以后少打扰我，但不要漏掉关键事 | Inbox 决定何时处理，Outbox 决定发送、进简报还是静默；明确反馈先变观察规则，用户采纳才自动生效。审批、到点提醒、托付关注有例外。当前有空队列误打扰，见下节 | 不是毫无限制地“让模型随时开口”：[事件入口][L1] 有安静时段、每日额度和紧急例外；[夜间模型][L5] 用主动输出及其后续回复产生线索和版本化规则 | **两边都做低打扰。** Relay 的差异是把“为什么发、为什么没发、哪版内容获批”直接交给用户核对；Linger 更强调从自然对话里学习，不要求用户总去点反馈按钮 |
| 装到我的设备并持续使用 | Python 标准库 + SQLite + 浏览器；提醒、规则和记忆不需模型账户。用 Ollama 要自行准备服务与模型；外部成员、邮箱和 IM 要单独配置。手机适配不等于已有远程账号产品 | [三平台桌面 Beta][release]，也能自托管；有[本地模型安装/加载、BYOK][L6]、运行时接入和队列调度，还提供[会议录音、转录及语音][L6b]。部分能力要外部连接器或语音服务凭据 | Relay 的基础启动成本低；Linger 降低的是**装好以后连接工作环境**的摩擦，代价是更多组件、硬件和运维前提。“可本地推理”不代表所有功能离线或免费 |

因此不要用“谁接的模型多”判断两者。Relay 的 Devin、DSH、GPT、Grok 等是不同能力与约束的执行适配器；Linger 的 Claude Code、Codex、Pi、Antigravity 是运行时，后面还可以配置模型来源。这两列不是同一种计数。

## 二、代码成熟度：哪里已经有工程证据

| 判断维度 | Relay | Linger | 判断 |
| --- | --- | --- | --- |
| 小范围正确性 | SQLite 事务、来源去重、请求幂等、审批版本绑定、重启不盲目重放；执行结束、发布、客户端实际显示分开。已有相应回归测试 | 有持久化队列、[任务输入修订和执行尝试][L3b]及状态对账；[连接器审批][L7]按动作摘要复用未过期决定，明确区分“没执行”和“结果未知” | Relay 不是纯原型；Linger 也不是“能力丰富但没做审批”。两者都有可信设计，后者覆盖更多运行时和故障阶段 |
| 模块与数据演进 | 单进程、单库、两个后台执行线程，便于单人定位。`Engine` 同时负责路由、学习、调度、审批和读模型；启动主要靠建表和索引补建，未见版本化迁移链 | React/Vite、Go TeamHub 与 Computer Daemon、TS 服务、PostgreSQL；OpenAPI/AsyncAPI 契约与代码生成、编号迁移、模块级测试。仓库有 46 个 TeamHub 迁移 SQL 文件，含一个 baseline [L8] | Linger 更能承受多人并行改动和跨版本升级。Relay 眼下需要的是迁移和边界测试，不是拆成同样多的服务 |
| 测试与发布门槛 | 本次重跑 **16/16** 单测和独立浏览器走查；覆盖重启提醒、旧审批、未知结果不重放、DSH CLI 本地协议等。当前目录没有 Git 元数据，未发现随代码提交的 CI、签名发行包或自动更新链 | 固定提交的[公开 push CI][ci] 有 **14/14 jobs 成功**。按明确文件名口径统计有 **2,120 个测试文件**，不是 2,120 个通过用例。[CI 配置][L9]注明 node-services、voice、集成、容器、E2E 等重型套件不在这组快检内 | Relay 的证据支持“在这台机器上可复现”；Linger 有更强的回归和发布纪律，但不能把绿色 CI 等同全量端到端稳定 |
| 安装、更新、支持 | macOS 双击启动，macOS/Linux 命令行运行；数据库备份是停机复制。当前没有自动迁移回归、常驻托管和线上运行数据能证明长期稳定 | [三平台发布页][release]给出校验和，代码[校验更新清单签名][L10]；macOS 签名公证，Windows 安装包该版仍未签名。项目自己标为 Beta | **Linger 更接近可对外发行的桌面 Beta，Relay 更接近可自用的本机 MVP**。这不是对两者 SLA、安全性或模型质量的评级 |

### 两个最值得先处理的 Relay 发现

1. **空收件箱也会主动打扰用户，已复现。** 在独立临时库把时钟从 09:00 推到 11:00，没有任何来信，`tick()` 产生一条 `send / alert / 整理收件箱`，主动预算从 0 变为 1；另一个空库从 07:59 推到 08:00，也出现 `send / 每日简报`。原因是系统先插入 pending 的 `timer.fire`，随即清扫**所有** pending 线程，把触发清扫的 Timer 本身也当普通来信投递，之后再写一条静默结果。不是 UI 文案问题。见 [Relay 调度器](../relay/engine.py) 489–509 行。验收标准：空清扫、空简报均不得新增已发布消息，也不得消耗预算；有真实积压时只交付真实内容。
2. **历史越多，一点变化带回的数据越多，已量测。** 前端可见时约每 2 秒轮询，有 ETag，没变化走 304；**变化时仍重建整个工作区快照**。临时库投递短 `feed.item`：1,000 件时紧凑 JSON 为 575,664 字节，5,000 件时为 2,903,664 字节，后者本机一次构建和序列化约 209 ms。不是网络延迟或吞吐基准；它证明的是回包随无关历史一起增长。见 [状态读取](../relay/engine.py) 608–619 行和 [HTTP 缓存](../relay/server.py) 53–69 行。优先给收件箱/对话做游标分页与增量读取，再接入高频来源。

## 三、建议怎么走

| 顺序 | 投入 | 做到什么才算过关 |
| --- | --- | --- |
| **先守住承诺** | 修空 Timer 误发；给现有内核和浏览器验收建立 CI；建立首个版本化数据库迁移及升级回归 | 空工作区不抢注意力；从上一版用户库升级后，已批准动作不会重复提交、已登记提醒仍在 |
| **再打穿一个业务场景** | 选“客户改约 → 关联旧约定 → 生成带依据的改期邮件草稿 → 用户批准 → 展示提交结果”。复用已有邮件入口、审批和 SMTP，不新增泛化电脑操控 | 用户不用复制来信、重讲背景或把草稿搬到另一个表单；金额/日期能回到原文核对，失败区分“未执行”和“结果未知” |
| **最后补会积累的能力** | 借鉴 Linger 的原始证据与总结分开、实体页有来源、修订留历史；先做“客户/项目”一类。用一周脱敏来信回放测漏报、误报和修改草稿次数 | 客户改口后能找出“旧值、新值、哪封信改的”；低打扰变成回放可测的指标，而不是提示词承诺 |

**不建议现在复制整套 Linger 架构，也不建议直接换皮。** 单用户 Relay 不需要为了看起来成熟而引入 Go 服务、PostgreSQL、语音栈和模型安装器。另有实际许可边界：Linger 顶层是**附加条件的 Apache 2.0**，对向第三方提供托管服务、修改前端标识/版权信息有限制；第三方组件另有条款。学习设计与复制代码、基于其前端对外发行是不同决定，后者应先核对 [LICENSE][license]。

## 核验边界与依据

- **Relay 快照**：本机 `relay/` 非缓存文件、`tests/*.py`、`Relay.command` 共 22 个文件。按相对路径排序，依次对 `路径 + NUL + 原始内容 + NUL` 求 SHA-256：`1b0498afdd83c8c33db16127ffde3dc07119c159f4397d749e24856c3a0bae3c`。本次只写对比报告，不修改运行代码。业务依据：[内核](../relay/engine.py)、[成员适配](../relay/adapters.py)、[对外动作](../relay/actions.py)、[持续连接器](../relay/connect.py)、[测试](../tests/test_engine.py)。
- **Linger 快照**：GitHub 完整文件树（未截断）和固定提交源码抽查，SHA `a35e409f29a22fb8aa319fd0d82280ff48632001`。桌面 v0.1.11 对应 `43c02e4`，不把之后合入 main 的改动倒算进安装包。测试文件统计只计 `.test.[cm]?[jt]s(x)`、`.spec.[jt]s(x)`、`_test.go` 这类后缀，不拿文件数算覆盖率。
- **实跑口径不对称**：Relay 跑了单测和桌面/手机宽度的 Playwright 流程，均用临时库；另做空队列和状态大小探针。Linger 核对公开 CI，并本地直接调用固定版[交付证据校验函数][L11]，三个合成输入分别验证正确发布、缺失、重复；这**不是**跑了 Linger 全套测试或桌面应用。本机 Node 25，而该仓库要求 Node `>=26.5 <27`，PATH 未发现 Go/Docker。没有实测两边第三方账户、真实发送、模型效果、推理速度或长期故障率；不采信 README 的性能宣传作为结论。

[tree]: https://github.com/simplexai-labs/linger/tree/a35e409f29a22fb8aa319fd0d82280ff48632001
[release]: https://github.com/simplexai-labs/linger/releases/tag/desktop-v0.1.11
[ci]: https://github.com/simplexai-labs/linger/actions/runs/46010767604
[license]: https://github.com/simplexai-labs/linger/blob/a35e409f29a22fb8aa319fd0d82280ff48632001/LICENSE
[L1]: https://github.com/simplexai-labs/linger/blob/a35e409f29a22fb8aa319fd0d82280ff48632001/apps/teamhub/internal/proactive/event.go#L118-L216
[L1b]: https://github.com/simplexai-labs/linger/blob/a35e409f29a22fb8aa319fd0d82280ff48632001/apps/teamhub/internal/proactive/listener.go#L30-L64
[L2]: https://github.com/simplexai-labs/linger/blob/a35e409f29a22fb8aa319fd0d82280ff48632001/docs/wiki-and-memory.md
[L2b]: https://github.com/simplexai-labs/linger/blob/a35e409f29a22fb8aa319fd0d82280ff48632001/apps/node-services/src/llm-wiki/wiki-candidate-validation.ts#L169-L209
[L2c]: https://github.com/simplexai-labs/linger/blob/a35e409f29a22fb8aa319fd0d82280ff48632001/apps/node-services/src/memory/knowledge-query.ts#L25-L48
[L3]: https://github.com/simplexai-labs/linger/blob/a35e409f29a22fb8aa319fd0d82280ff48632001/apps/teamhub/internal/collaboration/team_md.go#L12-L58
[L3b]: https://github.com/simplexai-labs/linger/blob/a35e409f29a22fb8aa319fd0d82280ff48632001/apps/teamhub/internal/taskexecution/delegated.go
[L4]: https://github.com/simplexai-labs/linger/blob/a35e409f29a22fb8aa319fd0d82280ff48632001/apps/teamhub-cli/src/connector-approval.ts
[L4b]: https://github.com/simplexai-labs/linger/blob/a35e409f29a22fb8aa319fd0d82280ff48632001/apps/computer/local-daemon/internal/linger/localtools/journal.go
[L4c]: https://github.com/simplexai-labs/linger/blob/a35e409f29a22fb8aa319fd0d82280ff48632001/docs/desktop-and-browser.md
[L5]: https://github.com/simplexai-labs/linger/blob/a35e409f29a22fb8aa319fd0d82280ff48632001/apps/node-services/src/memory/proactive-dreaming.ts#L263-L313
[L6]: https://github.com/simplexai-labs/linger/blob/a35e409f29a22fb8aa319fd0d82280ff48632001/docs/local-inference.md
[L6b]: https://github.com/simplexai-labs/linger/blob/a35e409f29a22fb8aa319fd0d82280ff48632001/docs/voice.md
[L7]: https://github.com/simplexai-labs/linger/blob/a35e409f29a22fb8aa319fd0d82280ff48632001/apps/teamhub/internal/typedcard/decision_connector_write.go#L68-L106
[L8]: https://github.com/simplexai-labs/linger/tree/a35e409f29a22fb8aa319fd0d82280ff48632001/apps/teamhub/migrations
[L9]: https://github.com/simplexai-labs/linger/blob/a35e409f29a22fb8aa319fd0d82280ff48632001/.github/workflows/ci.yml#L1-L16
[L10]: https://github.com/simplexai-labs/linger/blob/a35e409f29a22fb8aa319fd0d82280ff48632001/apps/desktop/src/main/update-manifest.ts#L66-L88
[L11]: https://github.com/simplexai-labs/linger/blob/a35e409f29a22fb8aa319fd0d82280ff48632001/scripts/local-runner-message-evidence.mjs#L85-L155
