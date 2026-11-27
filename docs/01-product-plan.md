# Relay：串联多 Agent 的主动式 Super Agent 产品方案

> **机制部分已收敛**：§5–§9 由 [02-core-mechanisms.md](02-core-mechanisms.md) 取代，冲突时以 02 为准；产品定义、指标、路线图仍有效。
> **信息架构已更新**：§4.1 的一级入口以 [03-schedule-and-inbox.md](03-schedule-and-inbox.md) 为准（对话 · 日程 · 收件箱 · 提议 · 团队 · 记忆）。
>
> v0.1 · 2026-11-25 · 配套：[框架图](../diagrams/architecture.html) · [产品原型](../prototype/index.html) · [参考资料要点](references-digest.md)

## 0. 结论先行

**Relay 是一个常驻在你电脑（或云服务器）上的「总管」Agent。** 你只跟它（默认叫 Mori / 墨粒）说话。它把事情分给最合适的 Agent，比如 Devin 写代码、Grok 查实时舆情、GPT 做推理和写作、DSH 本地 Worker 操作文件和浏览器，盯着进度，再把结果交回原来那段对话。它还盯着你的日历、邮件、IM 和你托付给它的事，**只有需要你的时候才开口**。

三个关键决策：

1. **内核直接沿用 DSH 的领域模型**（Source → Trigger → Eval → Ticket → Assignment → Executor → Channel），不另起一套。Relay 对它做两处扩展：① Source 从「GitHub/飞书」扩到个人生活和工作的全部来源；② Executor 从「单一 DSH Worker」扩成 **Agent Fabric**，用统一的 Adapter 接入任意外部 Agent。
2. **「派给谁」放进 Eval 的 Decision 里**，作为 accept 的一个属性（`executor`），不新增「路由器」概念。这样授权和派单在同一个事务里完成，审计链也只有一条。
3. **主动性分三档逐级放开**：托付（你说「盯着」）→ 规则（你写的或它学到的，默认 `observe` 只记录）→ 自动（验证过的规则升到 `auto`）。不可逆、对外、花钱的动作永远走审批。

我的判断：这个产品最难的不是「接更多 Agent」，而是**注意力预算**，也就是什么时候该开口、说多少。所以北极星指标定为「被采纳的主动交付数」，同时用「打扰率」做护栏，不看调用量。

---

## 1. 问题：用户现在是人肉总线

重度 AI 用户手上同时有 Devin、ChatGPT、Grok、Claude Code、各种本地 Agent，但：

| 现状痛点 | 本质 | 对用户的代价 |
| --- | --- | --- |
| 每个 Agent 一个入口，先想「该找谁」 | 用户在做**路由** | 决策疲劳，常常找错 |
| 换一个 Agent 就要重讲一遍背景 | 用户在做**记忆总线** | 重复劳动，上下文丢失 |
| 异步任务跑完了不知道，得自己回去看 | 用户在做**轮询** | 结果迟到或被遗忘 |
| 没人替你盯着：航班变动、股价异动、客户回复 | 用户在做**闹钟** | 错过时间窗口 |
| 多个 Agent 结论打架，口径过期没人更正 | 用户在做**质检** | 基于错误信息做决定 |

**从零设计的答案**：一个入口、一份记忆、一条收件箱。系统来路由、记忆、轮询和盯梢，用户只做两件事：**提要求、做决定**。

## 2. 产品定义

- **一句话**：你只跟 Mori 说话，Mori 调度所有 Agent，替你盯着生活和工作，只在需要你时开口。
- **目标用户（首批）**：同时用 3 个以上 AI 工具的知识工作者，比如产品经理、独立开发者、投资研究、自由职业者。已经付费订阅多个 Agent，痛点最强。
- **核心场景**：
  1. **工作委派**：「修一下 demo 仓库的登录 bug」→ Devin 开 PR → 你审阅。
  2. **信息盯梢**：「今晚盯一下英特尔，盘前和盘中」→ Grok 和行情源定时巡检 → 只有实质消息才推送 → 收盘自动停止。
  3. **生活事务**：「明早大雾，帮我改签」→ DSH 本地 Worker 用你已登录的浏览器查航班 → 改签前弹审批卡。
  4. **多 Agent 协作**：「周五给投资人的 demo 准备好」→ 拆成 3 个子任务（GPT 写叙事、Devin 修 bug、Grok 查竞品动态）→ 汇总交付。
  5. **主动发现**：日历改期 + 航班信息 → Mori 推断「需要改签」→ 先问你。
- **非目标（v1 不做）**：自研大模型；替代任何一家 Agent 的专业能力；团队/企业多租户；自动交易、自动付款。

## 3. 设计原则

| 原则 | 来源 | 在 Relay 里的具体约束 |
| --- | --- | --- |
| 用最少的注意力换最多的价值 | DSH 000 | 每条消息必须满足「你必须行动」或「你能用上结果」之一；做事过程中保持安静 |
| 前台接话，后台做事 | DSH 笔记 | 前台 3 秒内确认接办；长任务一律转后台，主对话不阻塞 |
| 交付三态分开 | DSH 笔记 | 执行完成、Outbox 已发布、客户端已显示是三个状态，各自可观测、可重试 |
| 一次只问一个具体问题 | DSH 000 | 问题以结构化卡片呈现（选项 + 默认值），不埋在长报告里 |
| 先安静，再赢得注意力 | Always-on | 新规则默认 `observe`，用户确认「这条该发」后才升级 |
| 记得自己说过什么 | Always-on / DSH 笔记 | `reported.md` 记录已告知内容；口径过期主动更正，不重复推送 |
| 少概念 | DSH 001 | 新需求优先做成现有概念的属性或提示词，不新增实体 |
| 用户的数据留在用户的设备 | Linger | 记忆、凭据、附件默认本地存储；外发给哪个 Agent 由隐私级别决定 |

## 4. 核心体验

### 4.1 信息架构（6 个一级入口，按使用频率排序）

| 入口 | 用户目标 | 关键设计 |
| --- | --- | --- |
| **对话** | 提要求、看结果 | 唯一主界面。委派卡片、进度条、结果卡、审批卡都在原对话里，按时间顺序排列 |
| **需要我** | 处理待决事项 | 只列「卡在你这里」的事：待审批、待回答、待审阅。没事时整页空白，写着「没有需要你处理的事」 |
| **任务** | 掌握后台全貌 | 按阶段分组（沿用 DSH：待回答 / 待审阅 / 受阻 / 进行中 / 排队 / 等待触发），每张卡标明哪个 Agent 在做 |
| **关注** | 管理托付和定时 | 每项都写明盯什么、盯到什么时候、什么情况才告诉你；安静时段 |
| **Agents** | 管理执行者 | 已连接的 Agent、能力、隐私级别、本月花费、成功率、派单偏好 |
| **记忆** | 校正它对你的理解 | 「我的规则」（含每条规则怎么学来的）、给助理的指令、实体 wiki |

### 4.2 一条消息的完整旅程（路线 A / B）

```mermaid
sequenceDiagram
  autonumber
  participant U as 用户（任意端）
  participant IB as Inbox
  participant FD as 前台 Main Session（Mori）
  participant TK as Ticket
  participant AG as Executor（Devin/Grok/GPT/DSH）
  participant OB as Outbox
  U->>IB: 消息 → Trigger（去重、合并连发）
  IB->>FD: worker 取出，run 开始
  alt 路线 A：直接回复
    FD->>OB: answer
  else 路线 B：交给后台
    FD->>TK: accept(executor=Devin, mandate)
    FD->>OB: acknowledgement「收到，交给 Devin，预计…」
    TK->>AG: Assignment / task.request
    AG-->>IB: task.progress（只更新任务卡，不打扰）
    U->>IB: 「顺便把注册也看一下」
    IB->>TK: Subscription 命中 → 同一 task_id 追加 Input
    AG-->>IB: task.result（结论 + 附件引用）
    IB->>FD: 研判是否值得发、怎么说
    FD->>OB: result（正文 + 附件）
  end
  OB->>U: Dispatcher 按节奏 / 安静时段投递到原对话
  U-->>OB: 已读回执（客户端已显示）
```

### 4.3 「为什么我收到这条」

每条主动消息都能展开一条溯源链：**来源事件 → 命中的规则 → 研判结论 → 由谁执行 → 何时发布**。这条链是建立信任的关键，也给用户一个最短路径去纠正它：在溯源面板里直接点「这类不用告诉我」，当晚 Dreaming 生效。

### 4.4 多端

- **桌面端**（macOS / Windows / Linux）：完整功能，内核默认跑在本机。
- **手机端**：远程访问本机或云端内核（经加密隧道），主要用来对话、审批和看结果。
- **IM 端**（飞书 / Telegram / 企业微信，做成 Source + Channel）：不想装 App 的用户也能用。
- 内核也可以部署在云服务器镜像上，比如腾讯云、阿里云，满足 7×24 在线。

## 5. 系统架构

完整框架图见 [diagrams/architecture.html](../diagrams/architecture.html)。

```mermaid
flowchart TB
  subgraph Touch[触点]
    D[桌面端] & M[手机端] & IMc[IM 机器人] & V[语音]
  end
  subgraph Src[Sources 事件源]
    S1[用户消息] & S2[日历/邮件/IM] & S3[文件夹/网页/行情] & S4[Timer Source] & S5[Agent 回报]
  end
  subgraph Kernel[Relay Kernel · 基于 DeepSeek Harness]
    IB[(Inbox)] --> W[Worker 单活]
    W --> FD[前台 Main Session<br/>Gate → Assess → Route]
    FD --> ENG[Engine<br/>Ticket · Mandate · Assignment · Subscription]
    POL[Policy<br/>规则 · accept mode · 审批级别] -.-> FD
    MEM[(Memory<br/>instructions · notes · reported · progress · wiki)] <--> FD
    TM[(Timers)] --> IB
    ENG --> OB[(Outbox)] --> DSP[Dispatcher<br/>节奏 · 安静时段 · 合并]
    DRM[Dreaming 夜间整理] --> MEM & POL
  end
  subgraph Fabric[Agent Fabric · Executor Adapters]
    A1[Devin] & A2[Grok] & A3[GPT] & A4[DSH 本地 Worker] & A5[Claude Code / Codex] & A6[本地模型]
  end
  subgraph Trust[数据与安全]
    CP[凭据代理] & ST[(SQLite 状态库)] & AR[(附件库)] & AU[审计日志]
  end
  Touch --> S1
  Src --> IB
  ENG -->|Assignment| Fabric
  Fabric -->|task.progress / result / question| IB
  DSP --> Touch
  Fabric -.经由.-> CP
```

### 5.1 为什么基于 DeepSeek Harness

- DSH 已经实现了 Session、工具、后台作业、子 Agent、会话 inbox，以及 dsh-superagent 的 Engine、Passes、Outbox 和 Notices。**主动式 Agent 最难的「事件 → 研判 → 授权 → 执行 → 回写」闭环已经验证过**。
- dsh-superagent 的领域模型本来就与具体 Source/Executor 解耦（文档 001「What is reusable」）：概念和规则可复用，Source、Policy 内容、Executor、Channel 属于部署。Relay 正好只替换后四者。
- 风险：dsh-superagent 是研究原型，官方声明「非生产就绪」。对策见 §11。

### 5.2 DSH 概念 → Relay 映射

| DSH 概念 | dsh-superagent 中 | Relay 中 | 变化 |
| --- | --- | --- | --- |
| Source | GitHub、飞书 | 用户消息（各端）、日历、邮件、IM、文件夹、网页/行情 Watch、Timer、Agent 回报 | 扩展实现，不改概念 |
| Trigger / Thread | Issue、PR、话题 | 一段对话、一封邮件线程、一个日程、一个 Watch | 同 |
| Eval | 是否接活 | 是否接活 + **派给谁**（Decision 新增 `executor`、`fallback`） | 属性扩展 |
| Mandate | 范围、强度、规则 | 增加 **动作级别上限**（L0–L3，见 §8）和**数据外发级别** | 属性扩展 |
| Ticket | 一个仓库任务 | 任意事项；可有父 Ticket（多 Agent 协作） | 属性扩展 `parent_id` |
| Assignment | DSH Worker 会话 | 任意 Executor Adapter 的一次执行 | 实现扩展 |
| Subscription | PR 后续评论流入任务 | 追加需求、邮件回复、日程变更流入同一任务 | 同 |
| Channel | 话题回复、PR 评论 | 原对话（任意端）、邮件草稿、IM | 同 |
| Policy / accept mode | off / observe / auto | 同，并且**按规则粒度**设置 | 粒度细化 |
| Executor | DSH Worker | **Agent Fabric**（§6） | 核心扩展 |
| —（Always-on 原语） | 部分 | Timers、Memory、Dreaming、Outbox Dispatcher 节奏控制 | 新增**基础设施**，非领域概念 |

遵循 DSH 的「被拒绝概念」：**Watch 不是新概念**，它是一个带结束条件的 Source 实例（DSH：需要等待的条件就是一个普通 Source）；跨 Agent 的身份映射不建实体，写进提示词。

## 6. Agent Fabric：怎么串联各种 Agent

### 6.1 Executor Adapter 契约

每个外部 Agent 接入时实现同一组接口。内核只认这组接口，不关心对方是 API、CLI 还是浏览器：

```ts
interface ExecutorAdapter {
  card: CapabilityCard                         // 能力、隐私、成本、并发、延迟
  start(a: Assignment): Promise<ExternalRef>   // 发起执行，返回对方的会话/任务 ID
  deliver(ref: ExternalRef, input: Input): Promise<void>  // 追加需求、回答问题
  status(ref: ExternalRef): Promise<Status>    // 主动查询（兜底轮询）
  cancel(ref: ExternalRef, reason: string): Promise<void>
  // 回报统一转成 Trigger 写入 Inbox（Adapter 本身也是一个 Source）
  // task.progress | task.question | task.result | task.failed | task.blocked
}

interface CapabilityCard {
  skills: string[]          // coding.pr, research.realtime, writing.longform, browser.operate …
  privacy: 'local' | 'trusted-cloud' | 'public-cloud'
  maxActionLevel: 0 | 1 | 2 | 3
  cost: { unit: 'acu' | 'token' | 'none'; estimatePerTask?: number }
  concurrency: number
  latency: 'seconds' | 'minutes' | 'hours'
}
```

回报走 Inbox，不直接发给用户，这是交付三态的基础。外部 Agent 没有 webhook 的，由 Adapter 内置轮询 Source 兜底。

### 6.2 首批接入的 Agent

| Agent | 擅长（路由标签） | 接入方式（PoC 需验证） | 隐私 | 典型交付物 |
| --- | --- | --- | --- | --- |
| **Devin** | `coding.pr`、`coding.debug`、长时间工程任务 | Devin API（创建 session、发消息、查状态），结果是 PR 链接 | trusted-cloud | PR、分支、测试报告 |
| **Grok** | `research.realtime`、`social.x`、舆情和新闻 | xAI API（实时搜索） | public-cloud | 带来源的快讯、舆情摘要 |
| **GPT** | `reasoning`、`writing.longform`、多模态、`research.deep` | OpenAI API | public-cloud | 文稿、分析、图片 |
| **DSH 本地 Worker** | `files.local`、`browser.operate`、`shell`、私有数据处理 | DeepSeek Harness 原生 Executor Session | local | 本地文件、操作结果 |
| **Claude Code / Codex** | `coding.local`、仓库内快速修改 | 本地 CLI（Bring your own runtime） | local | diff、commit |
| **本地模型** | 敏感数据的摘要和分类、Dreaming | 本地推理（Linger 思路） | local | 内部使用，不直接交付 |

新增 Agent = 写一个 Adapter + 一张 Capability Card。不改内核。

### 6.3 路由：派给谁

前台在 Eval 的 accept 里给出 `executor`。决策分三步：

1. **硬过滤**：
   - 能力标签必须匹配。
   - 任务涉及的数据隐私级别不能超过 Agent 的级别。例如含身份证、合同原文的任务只能派给 `local`。
   - Mandate 的动作级别不能超过 Agent 的 `maxActionLevel`。
2. **打分**：能力匹配度 × 历史成功率（同类任务）× 用户偏好（记忆里学到的）÷ 预估成本和延迟。
3. **覆盖**：用户显式 `@Devin` 直接指定。高风险事实类问题（财经、医疗、口径）启用**交叉核对**：两个 Agent 独立给结论，前台合并，标注分歧。

派单理由（一句话）写进 Decision，在「为什么」溯源面板里展示。

### 6.4 多 Agent 协作（父子 Ticket）

复杂请求由前台拆成父 Ticket 和若干子 Ticket。拆解计划写进父 Ticket 目录的 `plan.md`，所有子 Agent 共读这一份（借鉴 Linger 的 `team.md`）。规则：

- 子 Ticket 结果回到父 Ticket，不直接发给用户。父 Ticket 汇总后发**一条**结果。
- 子 Ticket 之间的依赖写在 `plan.md` 里，前台按依赖顺序派单。
- 任一子 Ticket 受阻时，父 Ticket 进入「待回答」，只问一个问题。

## 7. 主动性：什么时候开口

### 7.1 三种主动来源

| 来源 | 例子 | 默认模式 |
| --- | --- | --- |
| **托付**（explicit） | 「盯英特尔到收盘」「周三提醒我跟进报价」 | 直接生效：用户亲口说的 |
| **规则**（rule） | 「客户回复邮件 → 立刻告诉我」「航班受天气影响 → 提前一晚告诉我」 | `observe`：先记录「本来会发什么」，用户看过再升 `auto` |
| **学习**（learned） | 两次说「快递别告诉我」→ 快递静默 | 由 Dreaming 生成，生成后告知用户一次，可撤销 |

### 7.2 每个事件的三选一

前台对每个非对话事件给出一个判定，沿用 Linger 的三分法：

- **现在告诉**：有截止时间、需要你行动，或者你明确要求立即告知的类别。
- **稍后跟进**：不急，进入每日简报，或者设一个 follow-up Timer 到点再看。
- **静默**：只记录。在「任务」或「记忆」里可查，不推送。

再叠加 Dispatcher 层的投递约束：安静时段（默认 22:00–08:00，只有 L3 紧急事项穿透）、合并（5 分钟内同主题的多条合成一条）、频率上限（每小时主动消息不超过 N 条，超出的进简报）。

### 7.3 学习闭环（Dreaming）

每晚运行一次（本地模型，零 token 成本）：

1. 读取当天所有主动消息及用户反应：已读未回、回复「不用」、追问、要求「早点告诉我」。
2. 同类反馈出现两次即生成规则；用户明确指令一次即生效。
3. 更新 `notes/`、合并实体 wiki、修正过期口径（写入 `reported.md`，下次对话主动更正）。
4. 第二天的第一条简报列出「我昨晚学到的变化」，每条可一键撤销。

## 8. 权限与安全

| 级别 | 动作 | 默认 |
| --- | --- | --- |
| **L0 只读** | 查资料、读日历、读邮件、读文件 | 自动 |
| **L1 可逆写入** | 本地文件草稿、新建分支、日程草稿 | 自动，结果里注明 |
| **L2 对外可见** | 发邮件、发 IM 消息、开 PR、提交评论 | **审批**；规则可单独放开（如「给自己发」） |
| **L3 不可逆 / 花钱** | 付款、改签、下单、删除、合并到主分支 | **永远审批**，不可被规则放开 |

- **Deferred tool call**：到 L2/L3 动作时，run 挂起并保存会话，审批卡进入「需要我」和原对话。用户的回答作为新事件进入 Inbox，再恢复会话。挂起期间 worker 继续处理别的事件。
- **凭据代理**：Agent 进程不持有密钥。所有对外请求经本地代理注入凭据，外部 Agent 只拿到完成任务所需的最小授权（如只读 token）。
- **注入防护**：Source 内容（邮件、网页、IM）和外部 Agent 的输出一律视为**数据而非指令**。它们不能改变 Policy、Mandate 和审批级别（DSH 002：消息只是决策的输入）。
- **外发最小化**：派给云端 Agent 前，按隐私级别脱敏，只发任务需要的上下文片段。
- **审计**：每个 Trigger → Decision → Assignment → 对外动作都有记录，可在溯源面板查看。

## 9. 数据模型（核心表）

| 表 | 关键字段 | 说明 |
| --- | --- | --- |
| `triggers` | id, source, external_id(唯一), thread_ids, actor, payload, received_at, status | Inbox 本体，按 external_id 去重 |
| `threads` | id, source, channel_addrs, running_eval_id | 一段对话 / 邮件线程 / Watch |
| `decisions` | id, trigger_ids, outcome, strength, rules, **executor**, reason, policy_version | accept / stop / ignore / unavailable |
| `tickets` | id, parent_id, mandate, stage, short_name, channels | 阶段沿用 DSH 六态 |
| `assignments` | id, ticket_id, executor, external_ref, state, cost | 一次外部执行 |
| `subscriptions` | ticket_id, thread_id, kind(own/context) | 追加需求自动流入 |
| `timers` | id, kind(followup/schedule), due_at, rrule, until, payload | scheduler 到期往 Inbox 投事件 |
| `outbox` | id, ticket_id, purpose(ack/answer/result/attention), body, attachments, state(pending/published/displayed) | 交付三态在这里 |
| `agents` | id, adapter, card, enabled, stats | Capability Card 与统计 |
| 文件：`memory/` | `instructions.md`、`index.md`、`reported.md`、`notes/*`、`progress/*`、`wiki/*` | 记忆用文件存储，便于用户查看和编辑 |

## 10. 指标

- **北极星**：每周**被采纳的交付数**。采纳是指用户点开附件、批准、回复「好」，或没有撤销地使用了结果。
- **注意力护栏**：
  - 打扰率 = 用户标为「不需要」或忽略的主动消息 / 全部主动消息，目标 < 15%。
  - 平均每个 Ticket 的人工介入次数，越低越好，但审批不计入。
- **效率**：首次确认时延（< 3s）、从委派到结果的时长、一次成功率（无需返工）。
- **成本**：每个采纳交付的平均花费（ACU + token），按 Agent 拆分。
- **信任**：observe → auto 的升级率、规则撤销率。

## 11. 路线图

按能力递进，不按时间排期：

| 阶段 | 交付 | 验证什么 |
| --- | --- | --- |
| **M0 内核 PoC** | Fork dsh-superagent，替换 Source 为「桌面对话」，Executor 为「DSH Worker + GPT Adapter」；路线 A/B 和交付三态打通 | DSH 领域模型能否承载个人场景 |
| **M1 多 Agent** | 接入 Devin、Grok Adapter；路由硬过滤和打分；「任务」「Agents」页 | Adapter 契约是否够用；路由准确率 |
| **M2 主动** | Timers、Watch Source、日历/邮件 Source；规则 observe/auto；Outbox Dispatcher 节奏；「需要我」「关注」页 | 打扰率能否压到 15% 以下 |
| **M3 学习与多端** | Dreaming、实体 wiki、手机远程、IM 渠道、父子 Ticket 协作 | 采纳数周环比增长 |
| **M4 开放** | Adapter SDK，第三方 Agent 自助接入 | 生态 |

## 12. 风险与待验证

| 风险 | 影响 | 对策 |
| --- | --- | --- |
| dsh-superagent 是研究原型，非生产就绪 | 稳定性、后续维护 | 只复用领域模型和 Engine 思路，关键路径（Inbox/Outbox/Timers）自己补测试；跟进上游但不依赖上游节奏 |
| 外部 Agent API 能力、配额、条款各异 | 某些 Agent 接不深 | Adapter 分「深接入（API）」和「浅接入（浏览器代操作）」两档；条款不允许的不做 |
| 主动消息太吵 | 用户关通知，产品失效 | 默认 observe；频率上限；打扰率作为发布闸门 |
| 多 Agent 成本失控 | 用户账单不可预期 | 每个 Ticket 预算上限，超预算转「需要我」；月度预算看板 |
| 提示词注入经由邮件/网页触发危险动作 | 安全事故 | L2/L3 审批 + 内容即数据 + 凭据代理 |
| 结论冲突 / 口径过期 | 错误决策 | 交叉核对；`reported.md` + 主动更正 |
| 本地常驻耗电、离线 | 手机端不可用 | 云镜像部署选项；手机端显示内核在线状态和「离线期间积压 N 件」 |

## 13. 需要你决定的开放问题

1. **首发形态**：桌面端优先（贴近 DSH 笔记的形态），还是 IM 机器人优先（获客更快）？我建议桌面端优先，因为审批卡、溯源面板这类信任设计在 IM 里很难做好。
2. **内核部署默认值**：本机优先还是云镜像优先？这决定 7×24 主动能力的可靠性。
3. **付费模式**：用户自带各家 API Key / 订阅（BYO），还是 Relay 统一代付后加价？BYO 更可信，但上手门槛高。
4. 腾讯文档链接（`DU1FHR05venJ3dnZ6`）当前无读取权限。如果里面有必须遵循的约束，请开放权限后我补进方案。
