# 10 · Mori 的 Agent Harness 选型

**v1.0.0 · 2026-12-19 · 技术评估，未决定迁移**

[职责与接入关系图](../diagrams/harness-selection-v1-0-0.html) · [现行架构](08-autonomous-agent-v1-1-0.md) · [版本索引](00-version-history.md)

## 结论

**可以直接复用 DeepSeek Harness 的完整执行循环。建议先保留现有 Mori，下一轮用 Pi Agent Core 做通用循环的首选对照，用 DSH SDK 做完整运行时的对照。** 只为修好简报，沿用现有架构最省事。要覆盖更多模型、工具和长期任务，才值得换掉循环。两种候选都还没有接管正式 Relay。

| 要解决的事 | 建议 | 用户能感知的差异 |
| --- | --- | --- |
| 截断、漏证据、重复提醒 | 先统一 Relay 的交付检查 | 回答不完整时保留原任务，说明缺什么，避免误报完成 |
| 本地私有资料、云模型、桌面混用 | 优先试 Pi Agent Core，模型和工具继续经过 Mori | 仍在一个对话里，资料不会因换执行者自动改发云端 |
| 快速接入一个能用工具、能续接的 DeepSeek 执行者 | 试 DSH SDK 加受限 MCP 服务 | 可接续较长的工作。需要单独解决历史留存、费用和权限继承 |
| 只需一次 DeepSeek 文字分析 | 保留现有 headless 接入 | 不为短任务引入第二份长期会话 |

这里的 **Harness** 指负责一轮任务中反复请求模型、处理工具调用、回传结果和判断何时停止的软件。模型决定下一步，Harness 驱动执行，Mori 判断能否做、结果能否交付。选用 DeepSeek 模型和选用 DSH 可以分开决定。

## 1 · 先看 Relay 现在究竟用了什么

| 入口 | 当前路径 | 已有优势与缺口 |
| --- | --- | --- |
| 普通对话、计算与桌面任务 | [MoriEngine](../relay/autonomy.py) 调用 [Loop](../relay/mori.py)，通过 [模型网关](../relay/model_gateway.py) 或本机桥接模型，桌面动作交给 Freefall | 工具参数、调用 ID、已做动作和最多 7 次规划已有检查。循环、事件和异常处理要自己维护 |
| 飞书群消息及引用文档 | [选择来源](../relay/personal.py) 限定本机分析，[本机桥接](../relay/desktop.py) 生成结构化简报，[校验器](../relay/brief.py) 核对引文 | 走专用分析路径，未经过通用 Loop 或 DSH。专用校验比通用文本更严格 |
| 明确派给 DSH | [执行器](../relay/adapters.py) 每次创建临时目录运行 `dsh headless`，加载 [只读文本配置](../relay/text-only.yml) | 已有进程隔离、超时、退出码和工具痕迹检查。当前只收最终文本，退出后不保留 DSH 会话 |
| 日程、后台跟进与交付 | [任务引擎](../relay/engine.py) 管理任务、尝试次数、收件、投递和提醒 | 这些状态跨多个执行者和多天存在，生命周期超过单轮对话 |

**上次简报为何失败。** 本机通用文本桥 `scripts/probe/freefall-vision.mjs` 的输出上限是 1,024 tokens。收到 `length` 会在正文后加提示，普通文本路径仍可能交付这段文字。长文档旁边的短群消息也可能被模型忽略。改成限定字段、调整材料位置和分别校验两处引文后，上一轮本机复核通过。现有引文校验允许回退到最长公共片段，能证明摘录来自某份材料，仍需判断它是否支持结论。那次复核没有更换 Harness，不能据此推断哪个框架更快。

## 2 · 两个首选的接入成本

### DeepSeek Harness 可以复用到哪里

[官方架构](https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/architecture.md)把循环、工具、模型适配、会话等做成 Cordis 插件。可按需求逐层采用。

1. **CLI**。沿用现有隔离方案即可。希望获得诊断时可用 [headless 的 JSON 事件](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/bundle/headless/README.md)。适合一次派单，交互审批和断点接手能力有限。
2. **完整 SDK**。官方 [Python 客户端](https://github.com/deepseek-ai/deepseek-harness/blob/master/python/sdk/README.md) 和 [TypeScript 客户端](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/sdk/client/README.md) 通过标准输入输出上的 JSON-RPC 驱动 DSH 子进程。可收事件、续接会话、取得停止原因。完整配置支持客户端处理审批请求，需要并发接收请求并映射到 Mori 的授权。这里实测的是 `sdk-minimal`，没有验证完整配置的审批往返。
3. **自定义工具**。优先把已有能力包装成任务范围内的 [MCP 工具](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/mcp/mcp-client/README.md)。需要自定义模型协议或更深层策略时才考虑写 Cordis 插件。不要把整个文件系统、真实凭据或桌面控制权交给模型。

**部署差异。** 本机现用 CLI 是 `0.2.1-rc.5`，试验使用 [SDK 0.3.0rc2](https://pypi.org/project/deepseek-harness-sdk/0.3.0rc2/) 及同版本二进制运行时。后者要求 Python ≥ 3.10，本机默认 Python 3.9.7 无法原位导入。验证用了隔离的 3.12.13。SDK 发行包自带执行引擎，需锁定版本及目标平台，不能假定系统 CLI 与 SDK 同步。[DSH 上游](https://github.com/deepseek-ai/deepseek-harness)标注 MIT 许可，版本仍需回归。

**最大的改造量在边界。** 实测 DSH 的 DeepSeek 路径向本机模拟端点发送 Messages 请求，Relay 现有网关以 Chat Completions 为主。直接给子进程真实密钥将绕开 Mori 对每次模型请求的检查。正式接入前需证明请求转换、思考内容与工具 ID 回传、压缩和重试的计费、出站拦截都正确。每个授权范围要有独立工作目录、会话存储和销毁策略。会话恢复前重新检查来源和授权，SDK 恢复历史不能证明一次外部写入有没有发生。

### Pi 应该用哪一层

| Pi 组件 | 可直接复用 | 在 Mori 的取舍 |
| --- | --- | --- |
| [pi-ai](https://github.com/earendil-works/pi/blob/main/packages/ai/README.md) | 多家模型协议、流式事件和工具格式 | 仅用它仍需自己写循环。本机 DSH 安装里也有依赖 pi-ai 的适配器，这不足以证明 DSH 用的是 Pi 循环 |
| [pi-agent-core](https://github.com/earendil-works/pi/blob/main/packages/agent/README.md) | 模型循环、工具、上下文转换、执行前后钩子、取消、插话和继续生成 | **通用首选对照**。由 Mori 注入模型回调和工具，按任务选择能力，沿用现有任务库和模型授权 |
| [pi-coding-agent SDK](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/sdk.md) 与 [RPC](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/rpc.md) | 编程会话、持久化、压缩、扩展和资源加载 | 适合完整编程执行者。采用默认设置会引入额外会话和资源发现，做个人助理要逐项关闭或重配 |

选择 [`@earendil-works/pi-agent-core`](https://github.com/earendil-works/pi/blob/main/packages/agent/package.json) 1.10.0，MIT，要求 Node ≥ 22.19.0。本机 Node 25.6.1 可运行。建议作独立的本机 Node 子进程，用标准输入输出接收任务和返回事件，令 `streamFn` 回调 Mori 模型网关，不向子进程透传账号。用 `beforeToolCall` 拒绝越权请求，工具服务执行前再校验授权与目标。Pi [默认可并发执行工具](https://github.com/earendil-works/pi/blob/main/packages/agent/src/types.ts)，桌面和有副作用的调用显式串行。

代价是要维护跨进程消息、取消、超时、崩溃恢复、上下文压缩与消息转换。Pi Core 不会自动提供 Relay 的持久任务或费用控制。若接入后维护的桥接逻辑比原循环更复杂，保留原循环更合理。

## 3 · 隔离验证结果

2026-12-19，macOS，本机真实安装的 Harness，合成输入，模拟模型。Pi 用注入的模型事件，DSH 用 127.0.0.1 上的模拟 Messages 服务和 MCP 服务。两组使用不同协议，数值代表调用次数，不能用来排名模型质量、延迟或价格。

| 验证 | 实际观察 | 选型含义 |
| --- | --- | --- |
| Pi 五种情况 | 放行时执行 1 次，拒绝时 0 次，截断的工具调用 0 次。纯文本截断以 `length` 结束。用自定义 `finishTurn` 对不合格的正常回复再请求 1 次 | 适合嵌入已有授权与校验。是否缺证据、是否补答需要业务判断 |
| 当前 DSH CLI 配合 Relay 文本配置 | 纯文本和 JSON 各测正常、截断。工具数均为 0。正常退出 0，截断退出 1，截断时 stdout 仍有部分正文 | 现有非零退出检查有效。本机 JSON 在 `type=status, phase=turn_end` 事件给原因，`final` 仅有文本。上游说明已使用 `final.reason`，需按版本解析 |
| DSH SDK 默认精简配置 | 模型可见 `bash`、`read_image`。关闭持久终端、文件与工作目录工具后可见工具数为 0 | “精简”不保证只读。正式接入要检查实际工具清单。这里没执行终端或读图 |
| DSH SDK 受限配置加 MCP | 只读样例工具实际调用 1 次，下一轮模型收到工具结果。还自动出现列举资源、列举模板、读取资源 [三项通用工具](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/mcp/mcp-resources/README.md) | 已证明外部业务工具可以接通。资源服务端也要限制可见范围，启动时缺少必需工具应拒绝任务 |
| DSH SDK 三种配置各自重启后恢复 | 均找回上轮回答。正常为 `completed`，截断为 `max-tokens`，后者的 `final_response` 仍有文本 | 必须读停止原因。未验证宕机中断恢复、重复写入或跨版本兼容 |

验证代码和复现条件保存在相邻 super-agent 的 `scripts/probe/harness-evaluation.mjs` 与 `docs/probe-report.md`。没有连接真实飞书、云端模型、个人资料或桌面。没有测模型自主选工具、真实引文正确率、速度、费用和线上权限隔离。

另一个接入细节是 DSH 的配置补丁。现有配置项按 ID 修改，新增 MCP 客户端需要放在 `insert` 下。试验中直接追加顶层条目时，运行时能回答问题，模型却看不到工具。正式接入应在启动时核对必需工具和禁止工具，并在每次实际调用时检查授权。

## 4 · 用同一组标准比较

| 路线 | 通用循环维护 | 接入 Mori 授权和多模型 | 会话恢复 | 适用场景和主要成本 |
| --- | --- | --- | --- | --- |
| 现有自建 | 自己实现 | 已接入，边界直接 | 任务已落库，单轮内存状态需重建 | 短任务、修交付问题成本最低。长期需自己维护异常与工具协议 |
| Pi Core | 复用轻量循环 | 可注入模型与工具，需 Node 桥 | 自建持久化映射 | 私有资料、多模型和桌面混用。适配成本中等 |
| DSH SDK | 复用完整引擎 | 需约束配置、转换模型协议、封装 MCP | 原生恢复会话，需隔离存储 | DeepSeek 委派最直接。接管通用主循环的改造和版本风险更高 |
| [OpenCode](https://opencode.ai/docs/server/) · [SDK](https://opencode.ai/docs/sdk/) | 编程运行服务 | 可接会话、事件与权限接口 | 服务持有会话 | 适合作为项目执行者。引入独立服务及第二套权限和项目状态 |
| [Codex App Server](https://developers.openai.com/codex/app-server/) · [开源实现](https://github.com/openai/codex/tree/main/codex-rs/app-server) | 编程任务与双向协议 | 可处理命令及文件审批 | 可续接线程 | 适合升级现有 Codex 派单。自身线程和审批需映射回 Relay |
| [Hermes Agent](https://hermes-agent.nousresearch.com/docs/developer-guide/architecture) · [项目](https://github.com/NousResearch/hermes-agent) | 带完整个人助手服务 | 有工具、记忆、网关和定时任务 | 自有会话与记忆 | 可借鉴后台执行与记忆治理。整体接入将重复建设任务、日程与身份 |
| [OpenClaw](https://docs.openclaw.ai/concepts/agent-runtimes) | 可选择内嵌执行引擎或 CLI | 明确区分模型、供应商和运行时 | 产品层与运行时分工 | 可借鉴分层与能力协商。整套引入会与 Relay 的连接和会话重叠 |

Pi Core 和 DSH SDK 做了隔离验证，其余项目只核对上游资料。成本是相对于现有代码的工程判断。若需求转向 DeepSeek 单一模型、长会话与原生压缩优先，且能通过网关与权限测试，可以把 DSH SDK 提升为首选。

## 5 · Mori 必须保留哪些决定权

| 责任 | Mori 保留 | 可以交给 Harness |
| --- | --- | --- |
| 用户和任务 | 对话归属、原任务、委派对象、主动提醒、何时打扰、记忆增删 | 临时上下文、压缩建议、执行日志 |
| 资料及模型 | 资料授权、仅本机、外发白名单、逐次预算与实际用量 | 请求组装、事件转换、缓存统计 |
| 工具与桌面 | 任务范围、会话授权、目标窗口、撤销、幂等、动作后核验 | 提出调用、参数检查、调用顺序、工具结果回填 |
| 交付和恢复 | 是否答全、依据及时间、是否已执行、去重、原任务回写与提醒 | 停止原因、事件、候选答案和可选的会话引用 |

建议一项任务的一次尝试只让一个 Harness 主导。子任务可以派给独立执行者，限定目标、预算、可见资料和停止条件。Freefall 负责其获准窗口内的观察与动作，外层不再同时规划逐个按键。模型提出的动作必须经过实际工具服务复核。换模型、换执行者或恢复历史都不能扩大已获授权。

**以“对照文档和群消息后明天提醒我”为例。** Mori 先固定两份允许使用的材料和提醒时间。分析只走获准的本机模型。执行引擎产出结论、两条来源引用和下一步，Mori 核对停止原因、字段、引用来源和结论是否有支持。若截断或缺证据，在预算允许时最多补一次纯分析，不重做已经完成的动作。仍失败时明确标记未完成。独立的定时提醒按用户原意保留，依赖分析结果的提醒须待结果通过。投递和提醒分别去重，晚到的旧结果不能覆盖新尝试。

## 6 · 建议的决策门槛

1. **先用当前引擎建立基线。** 统一返回停止原因、候选正文、来源引用、工具回执、用量和尝试编号。按“正常完成、可补答、需用户决定、失败或取消”处理。先把输出问题单独测清。
2. **小范围对照。** 同一模型、同一任务、同一工具和预算，分别交给原循环、Pi Core 和受限 DSH。先验证协议转换一致，再比较结果。用合成双来源简报、只读查询、错误工具参数、授权撤销、恢复和重放、计算器与文本编辑等场景，每类至少 10 题，各跑 3 次。桌面回放与真实人工验收分开记录。涉及真实外发或付费另按范围授权。
3. **先过硬条件。** 任一越权读写、未批准外发、重复副作用、部分输出误报完成均淘汰。强制断开后检查已发未回的动作，只查回执或向用户确认，禁止盲目重放。
4. **再比较价值。** 记录首次正确交付率、补答后成功率、端到端 P50 / P95、每成功任务费用、人工干预次数。建议首次正确率提高至少 5 个百分点且 P95 与单次成功成本均不劣化超过 10%，或质量持平且维护负担有明确下降，再考虑切换。样本不足以区分时扩大同题对照。这些是建议门槛，尚无实测排名。
5. **回退。** 用内部配置选择执行引擎，先只读。未确认的外部动作冻结在原尝试，待核对后再处理。新任务可随时使用原循环，用户无需选择模式，旧任务和记忆仍由 Relay 持有。
