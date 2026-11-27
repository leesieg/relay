# 参考资料要点（2026-11-25 整理）

> 只记录对 Relay 方案有直接影响的结论。原文链接见每节标题。

## 1. DSH Personal Agent 开发笔记（用户提供的 5 张图）

- 形态：电脑本机（macOS / Windows / Linux）或云服务器镜像运行 Agent，**手机端远程访问**。
- **前台接话，后台做事**：消息先登记为事件进 Inbox，前台决定走「路线 A 直接回复（写 Outbox）」或「路线 B 交给后台（登记 `task.request`，后台独立会话执行）」。
- 追加需求（「再单列一下容积率」）先进 Inbox，再**关联到同一个 task_id**，不另开任务。
- 结果交付三环节：`task.progress`（进度，不是结项）→ `task.result` 回到 Inbox（还没发给用户）→ Outbox 发布（正文 + 附件，客户端按顺序读回原对话）。
- 关键区分：**后台执行结束 ≠ Outbox 已发布 ≠ 客户端已显示**。
- 「关注一条消息」：说清楚盯什么、盯到什么时候（如英特尔盘前+盘中，至收盘停止）。
- 助理会主动**更正过时口径**（「我 20:42 说的临时 CEO……现在已被取代」）——记得自己说过什么（reported）。

## 2. Building always-on agents（Anthropic）

https://claude.com/resources/articles/building-always-on-agents

- 「Always-on」是体验描述；实际是**睡眠 + 短暂 run** 的循环。
- 五个原语：**Event inbox、Timers、Memory、Permissions、Outbox**。
- Inbox：持久化表 + 快速 ack 的 handler + 单 worker；按来源 ID 去重；批量合并连续消息；inbox 是唯一事实来源。
- Timers：follow-up（Agent 自设截止）与 schedule（周期任务）；scheduler 轮询到期 → 往 inbox 投事件，不直接跑。
- Memory：只存查不回来的东西；`instructions.md`、`index.md`、`reported.md` 每次加载，`notes/`、`progress/` 按需读；Dreaming 夜间整理。
- Permissions：凭据代理（Agent 不持有密钥）、auto mode 分类器、**deferred tool call**（挂起 → 卡片问用户 → 回答作为新事件恢复会话）。
- Outbox：run 结束三种方式——发消息 / 不发 / 请求审批；先安静，再逐步赢得注意力；用 eval 调消息频率。

## 3. dsh-superagent-prototype（DeepSeek）

https://github.com/deepseek-ai/dsh-superagent-prototype

- 定位：基于 **DeepSeek Harness** 的 bundle，监听 GitHub / 飞书，为一个仓库做主动式编码 Agent；研究原型，非正式产品。
- 哲学：**用最少的人类注意力，换最多的价值**。只在被请求或成文规则允许时行动；只在有人必须行动或能用上结果时说话；一次只问一个具体问题。
- 领域模型：Source → Trigger → Thread → Eval（gate + assessment）→ Decision（accept / stop / ignore / unavailable）→ Ticket（带 Mandate）→ Assignment → Executor；结果经 Channel 回写。Subscription 让后续讨论自动流到任务。
- 拒绝的概念值得照搬：不做跨 Source 身份映射实体、Eval 不自己调度延时事件（等待条件 = 一个普通 Source）、Ticket 状态不跟随会话。
- 授权：Strength（explicit / inferred / not admitted）、admission 表、**accept mode：off / observe（默认）/ auto**；Policy 版本化，变更通知相关 Ticket 但不撤销。
- 执行：每个 Ticket 一个 `worker-<id>` 会话 + 独立目录；并发槽位，给「人的消息」留一个额外槽；后台作业 30 分钟上限；阶段：待回答 / 待审阅 / 受阻·失败 / 排队 / 等待触发 / 进行中。
- 架构：Engine 是领域对象唯一写者；Passes 每 2 秒一轮；Outbox 单一写回执；Notices 把执行器报告转成主会话消息。

## 4. Linger（SimplexAI）

https://github.com/simplexai-labs/linger

- 完全本地运行的个人 Agent；本地 MoE 推理（PolyStrata），一条命令选最合适模型。
- **Wiki + memory**：每晚把邮件、聊天、会议整理成实体 wiki 页，所有 Agent 共享检索（「告诉一个，全员知道」）。
- **Proactive Another Me**：对每个事件判定「现在告诉 / 稍后跟进 / 静默」；22:00–08:00 安静时段；设置 follow-up 检查。
- **隐式强化**：同类反馈两次 → 变成规则（供应商发票 → 立即告知；快递 → 静默）；明确指令一次 Dreaming 即生效。
- Agent teams（一份 `team.md` 统一计划）、任务委派后台运行、模型调度（前台优先）、**Bring your own runtime**（Claude Code / Codex / Pi）、桌面与浏览器操作（Cua）。

## 5. 腾讯文档 `DU1FHR05venJ3dnZ6`

- 未能读取：页面返回 `canRead:false`，需要用户开放链接权限或导出内容后补充。

## 6. 交互设计参考：Muse / dots / Grok Bot（2026-11-25 补充）

- **Muse（Meta）**：https://muse.ai/blog/how-we-designed-muse
  - 一条长主对话，像发消息而不是用 AI 工具；可打断、可连发；项目复杂时开侧聊。
  - 主动消息门槛高，「必须真的有用、值得这次打扰」；后台做完先评估值不值得说。
  - 头像 + 三层状态：头像下一行写正在做什么 → 点开看活动日志（在做 / 做完 / 将做 / 已授权）→ 再看细节。
  - 确定性 UI 不可省：结构化审批卡（明确的同意 / 拒绝）、凭据安全存储；默认只在难以撤销的动作前停下，避免「横幅盲」。
  - Artifacts：行程、看板这类答案不该是一大段文字，而是富卡片。
  - Ideas 页：根据目标和对话主动生成「我能帮你做的事」，解决「不知道从哪开始」。
  - 自定义头像与名字是用户最喜欢的功能之一；记忆文件可读可改。
- **dots（OpenAI）**：https://learn.chatgpt.com/docs/dots
  - 可定制角色（形状、颜色、眼睛、配饰）+ 名字与 handle。
  - 「告诉我该盯什么、什么时候更新你」；不同类型的更新可以发到不同渠道。
  - 后台主动调研只读；需要登录时发私密登录请求；电脑可「接管 / 交还控制」。
- **Grok Bot（xAI）**：https://docs.x.ai/grok-bot/overview
  - 主 Bot（带星标）统筹整支 Bot 团队，「问它有什么新进展，它替所有 Bot 回答」。
  - 先提议再做（Offers first），危险动作前一定问；结果交给你批准、修改或退回。
  - 每日简报、例行任务（routine）；Bot 之间交接工作再带你进来。

**对 Relay 原型的直接影响**：消息式主界面 + 角色化 Dot；头像下的状态行做三层透明；审批与结果用确定性卡片和富卡片；新增「提议」页；Dot 作为主助理统筹 Devin / Grok / GPT 等成员。
