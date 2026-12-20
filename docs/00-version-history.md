# Relay 文档与图版本记录

**项目首要目标是让 Mori 成为理解一个人、能长期主动跟进的个人助理。** 正式桌面工作区已接入 Pi Agent Core。详见[产品目标与选型](#产品目标与选型)和 [Mori 开发路线](#mori-开发路线)。

## 当前架构

**v4.0.0 · 2026-12-20 · 正式代码与技术验证，待本人体验验收**　[08 Mori 架构与验收](08-autonomous-agent-v4-0-0.md) · [整体架构图](../diagrams/autonomous-agent-v4-0-0.html)

延续 Pi Agent Core，增加本机记忆筛选、授权背景、主动跟进、回执恢复、独立安装与本人私聊。按[开发路线](#mori-开发路线)登记十二个开发包的真实依赖、首测与复测结果。另见[当前整体交互](#当前整体交互)和[安装与恢复](#安装与恢复)。

## 文件基线

首次收录于 2026-12-19。未带版本的旧文件按收录日标识。摘要以文件原始字节计算，变更时保留旧行、追加新版本，并更新上面的当前入口。校验命令为 `python3 -B -m unittest discover -s tests -p test_document_versions.py`。

| 文件 | 版本 | 登记日 | 状态与用途 | SHA-256 |
| --- | --- | --- | --- | --- |
| [architecture.html](../diagrams/architecture.html) | 基线 | 2026-12-19 | 历史框架图 | `5a5443de424c6a9aa110db43cbcc40ca7adbc25b1c426e4d64aba076eecfdabe` |
| [autonomous-agent-v1-0-0.html](../diagrams/autonomous-agent-v1-0-0.html) | v1.0.0 | 2026-12-19 | 历史架构，已由 v1.1.0 替代 | `94e0148702a9520825a30b3359654bc61f2663f1d2e8c5b21dbc5e18f84a3da8` |
| [01-product-plan.md](01-product-plan.md) | v0.1 | 2026-12-19 | 历史方案，定位与目标由产品方案 v1.0.0 替代 | `3fa1b134604d247aec0aac7e3aeacfc8a3269686bf81d053b74a56b84be4429a` |
| [02-core-mechanisms.md](02-core-mechanisms.md) | v0.2 | 2026-12-19 | 部分替代，见上文 | `4f8047389b41ac6809250abbab1cc6f167dbf1aa8aaeccc5302c877030a9f84a` |
| [03-schedule-and-inbox.md](03-schedule-and-inbox.md) | v0.3 | 2026-12-19 | 沿用 | `f18e9a54c003ca143766d1b066020d9d98e43f0b23a6d65bbf81d7dff6dbdd4a` |
| [04-persona.md](04-persona.md) | v0.5 | 2026-12-19 | 沿用 | `ed4b06fca0996209a3f68d20e9398de10801859a34d9d1dc3189936cc05571e0` |
| [05-local-release.md](05-local-release.md) | 基线 | 2026-12-19 | 历史说明，启动与接入由手册 v1.0.0 替代，旧成员配置供查阅 | `bf1a0cbb41fd30dec3c12c6061cc1f8ae01217e5bcce2c4b539e4146db233468` |
| [06-frontend-standard.md](06-frontend-standard.md) | 基线 | 2026-12-19 | 沿用 | `11880090b6e3e4b955208043344304cf090f3c1d7fb0ca96d000c4adca2e799c` |
| [07-conversation-proposal.md](07-conversation-proposal.md) | 基线 | 2026-12-19 | 沿用 | `138e05e3827af508ad0a1b2fd85a9e254d48cfde9b468bd4da8893747b9af742` |
| [08-autonomous-agent-v1-0-0.md](08-autonomous-agent-v1-0-0.md) | v1.0.0 | 2026-12-19 | 历史架构，已由 v1.1.0 替代 | `68bf2a525a965e74769228382622d92dc7caf36296358f716d3009809190ff5d` |
| [references-digest.md](references-digest.md) | 基线 | 2026-12-19 | 既有参考 | `fdc76e10f3d5c27ef08439c100bd74b2d6ce099c9ea2b2d376bb7cc63b902330` |
| [references-linger-comparison.md](references-linger-comparison.md) | 基线 | 2026-12-19 | 既有参考 | `24fd240c9d820d5c38d57eeb60bf3e3afe85dc72a2c8993e64d8488b11450f9a` |
| [08-autonomous-agent-v1-1-0.md](08-autonomous-agent-v1-1-0.md) | v1.1.0 | 2026-12-19 | 历史架构，云端模型与本机执行分工由 v2.0.0 沿用 | `d902f44233b588842dd00beb65e4be838ee6b97ffc30eeb6e53d36b374f74bd1` |
| [autonomous-agent-v1-1-0.html](../diagrams/autonomous-agent-v1-1-0.html) | v1.1.0 | 2026-12-19 | 历史架构，云端模型与本机执行分工由 v2.0.0 沿用 | `bb77460229894b2e24c391a3b9245af998e580f83aca1b931519047e7822fa63` |
| [09-personal-interaction-v1-0-0.md](09-personal-interaction-v1-0-0.md) | v1.0.0 | 2026-12-19 | 历史提案，导航由交互 v1.1.0 替代 | `58d583d85038e6b8e363af71968722637b7ccea0318188275651912ca308cbda` |
| [personal-interaction-v1-0-0.html](../diagrams/personal-interaction-v1-0-0.html) | v1.0.0 | 2026-12-19 | 历史交互稿，保留连接与记忆示例 | `e220a2fc862d9fbf3fc24d55b1e61b96a892e64127efcbd9ba8167c569e8cf2b` |
| [09-personal-interaction-v1-1-0.md](09-personal-interaction-v1-1-0.md) | v1.1.0 | 2026-12-19 | 交互 v1.2.0 沿用任务、日程与搜索，更新连续对话 | `2bae3df98ca54b3ec6c3f44bb8dcdc2660b98b7588b4207e693ed1d85e3cf624` |
| [personal-interaction-v1-1-0.html](../diagrams/personal-interaction-v1-1-0.html) | v1.1.0 | 2026-12-19 | 配套用户旅程图，展示同一事项的不同入口 | `03c1ea103a6b924511ea4bb76ab8e255d1cfe870b92d7731903722b266ec5773` |
| [10-harness-selection-v1-0-0.md](10-harness-selection-v1-0-0.md) | v1.0.0 | 2026-12-19 | 首次评估，比较现有循环、Pi 与 DSH 的复用边界 | `8242fe8b7a5f4bdd0050ab95f50785a8ee69b190d8e114256df1570649afc118` |
| [harness-selection-v1-0-0.html](../diagrams/harness-selection-v1-0-0.html) | v1.0.0 | 2026-12-19 | 选型配图，展示 Mori、执行引擎与模型及工具的分工 | `e7d5c0af00e26dcaf6291e7a3e05425c9b6bdfbe728a3951b84e55871f01d499` |
| [10-harness-selection-v1-1-0.md](10-harness-selection-v1-1-0.md) | v1.1.0 | 2026-12-19 | 评估更新，从个人助理的持续跟进与低打扰补充框架选型 | `9d0a05cd2fcec04a7ee522bfad539ec995b94e2f01bb690ee72fd2755687a823` |
| [harness-selection-v1-1-0.html](../diagrams/harness-selection-v1-1-0.html) | v1.1.0 | 2026-12-19 | 选型配图，展示用户入口、后台变化、长期事项及执行与提醒 | `4b665b28fa1f94c4a81dbf706bb7e00ca48c3a75e5e7a0f4105885d8a5963170` |
| [09-personal-interaction-v1-2-0.md](09-personal-interaction-v1-2-0.md) | v1.2.0 | 2026-12-19 | 历史交互，v2.0.0 替代事项对话入口并沿用主动跟进 | `845067eec3926a768daf687aa75ea017dbd448a3b203159cafdfc88acddc15e4` |
| [personal-interaction-v1-2-0.html](../diagrams/personal-interaction-v1-2-0.html) | v1.2.0 | 2026-12-19 | 历史配图，入口由交互 v2.0.0 替代 | `1f71bec75061bcf31efcc62c93e58685ab16b8719a7473dcc3de0050c80741ce` |
| [08-autonomous-agent-v2-0-0.md](08-autonomous-agent-v2-0-0.md) | v2.0.0 | 2026-12-19 | 历史架构，事项与上下文由 v3.0.0 沿用 | `e8871fdf0d706d69df39d91c159fbc9f9e37f0f16d210d469f94a56a85dac502` |
| [autonomous-agent-v2-0-0.html](../diagrams/autonomous-agent-v2-0-0.html) | v2.0.0 | 2026-12-19 | 历史框架图，已由 v3.0.0 替代 | `a1a493108d7d6812cf564d8f89fdd3c9c5bd951b79aaeaf7c606f17084a0b660` |
| [09-personal-interaction-v2-0-0.md](09-personal-interaction-v2-0-0.md) | v2.0.0 | 2026-12-19 | 历史交互，一条时间线，逐条搜索和单条隐私控制 | `a18754e996d57d51996995d08850c674091f0f7a9de59bac52d0b53108bab292` |
| [personal-interaction-v2-0-0.html](../diagrams/personal-interaction-v2-0-0.html) | v2.0.0 | 2026-12-19 | 历史使用示意，消息、延迟交付和提醒放在同一条时间线 | `71c1c5f22bc8c5e02e214186cff1bed8f18fb2edf9de0d35ef7204f572d626df` |
| [10-harness-selection-v1-2-0.md](10-harness-selection-v1-2-0.md) | v1.2.0 | 2026-12-19 | 选型依据与改造估算，正式决策见产品方案 v1.0.0 | `33de6da7bcb066a182ba772385c435d21711a0665c1bb98f1ecabbf83cea1217` |
| [harness-selection-v1-2-0.html](../diagrams/harness-selection-v1-2-0.html) | v1.2.0 | 2026-12-19 | 配套对比图，保留的职责、三条路线与投入区间 | `2852deae89dffc2d19a5c3a46a290c455e63be9cf25bfba80330751cec408395` |
| [01-product-plan-v1-0-0.md](01-product-plan-v1-0-0.md) | v1.0.0 | 2026-12-19 | 历史选型，目标由 v1.1.0 沿用 | `17a72f9510f339094652b5e0dfe405f47e30d8a7c4abd67bf6dce3e745934426` |
| [product-plan-v1-0-0.html](../diagrams/product-plan-v1-0-0.html) | v1.0.0 | 2026-12-19 | 历史目标图，已由 v1.1.0 替代 | `f23442c04ff7d745c5f850396c9db5bf381e21089adc7eb8b90db89bf1921d31` |
| [01-product-plan-v1-1-0.md](01-product-plan-v1-1-0.md) | v1.1.0 | 2026-12-19 | 当前产品目标，沿用五项核心能力，更新 Pi 实施状态 | `b356d4b6721164efa331463360c48c05fe716d683cf60035c849f6ffe0e36a72` |
| [product-plan-v1-1-0.html](../diagrams/product-plan-v1-1-0.html) | v1.1.0 | 2026-12-19 | 当前目标与职责图，连接整体架构 | `2076c6b424743c6bf9f350c60b28d7f23396d499658fb28cd925267858417b89` |
| [08-autonomous-agent-v3-0-0.md](08-autonomous-agent-v3-0-0.md) | v3.0.0 | 2026-12-19 | 历史架构，Pi 驱动单次任务，Relay 掌握记忆、主动跟进、权限与核验 | `9c0fa096d1974f0bf09feb713c5c6a0988f0d5060a79df218b984859fbda65e7` |
| [autonomous-agent-v3-0-0.html](../diagrams/autonomous-agent-v3-0-0.html) | v3.0.0 | 2026-12-19 | 历史框架图，长期服务、执行进程、模型、应用和外部 Agent | `6f5bdf83e8bcb19d7ad77eaccb292f563dd13cca2450fe18f4844109e203ff8a` |
| [08-autonomous-agent-v3-1-0.md](08-autonomous-agent-v3-1-0.md) | v3.1.0 | 2026-12-19 | 历史架构，已由 v4.0.0 替代 | `325de343887d514ea06bfda848f479873969c5ae9fb9d958edec9079657e0955` |
| [autonomous-agent-v3-1-0.html](../diagrams/autonomous-agent-v3-1-0.html) | v3.1.0 | 2026-12-19 | 历史框架图，已由 v4.0.0 替代 | `a1411976ac2bc70311426db12233848f7d366e4144d65383d4827725d7abedee` |
| [09-personal-interaction-v2-1-0.md](09-personal-interaction-v2-1-0.md) | v2.1.0 | 2026-12-19 | 历史交互，主模型授权与 DSH 单次原文审批 | `ba27ee3770dfe7b0ee5c5ffa320d58071050025eb0ec666e99ce603fb543e12b` |
| [personal-interaction-v2-1-0.html](../diagrams/personal-interaction-v2-1-0.html) | v2.1.0 | 2026-12-19 | 历史使用示意，单一入口与本页授权 | `e2f6fd1e834a5b19f085a3bd60bf5e956ad9ca51bb9976cbc56fbae9b3a7f466` |
| [09-personal-interaction-v2-2-0.md](09-personal-interaction-v2-2-0.md) | v2.2.0 | 2026-12-19 | 交互评审稿，主界面与主动决定 | `734e82ecec1a0ef863f170393b861aebb6165f445a0233b6ac8ec1c3b1c8d71c` |
| [personal-interaction-v2-2-0.html](../diagrams/personal-interaction-v2-2-0.html) | v2.2.0 | 2026-12-19 | 评审图，持续对话与四种查看方式 | `cb6cee025c7fb129fe1eaf3248918babdbb3229ff66c3abe552000e354dad5c7` |
| [09-personal-interaction-live-v2-2-0.md](09-personal-interaction-live-v2-2-0.md) | v2.2.0 | 2026-12-19 | 历史交互，已由 v2.3.0 替代 | `28c488b88db855766c9f729738dfca2fb8c1892de266a10b56d1107a7328c327` |
| [personal-interaction-live-v2-2-0.html](../diagrams/personal-interaction-live-v2-2-0.html) | v2.2.0 | 2026-12-19 | 历史界面关系图，已由 v2.3.0 替代 | `a3fbc10b44922d2dec1ea0ca7258df1f0fbd08e4007db6c64f4d134c08c52cae` |
| [11-mori-roadmap-v1-0-0.md](11-mori-roadmap-v1-0-0.md) | v1.0.0 | 2026-12-20 | 开发路线首版，五项目标、十二包实施与验收计划 | `6a7e3bcd7f6c45b388f4dad6efa7940290401295b07c250468800aba43d3a7d5` |
| [mori-roadmap-v1-0-0.html](../diagrams/mori-roadmap-v1-0-0.html) | v1.0.0 | 2026-12-20 | 目标架构与分阶段开发包，设计稿 | `d0bd9abc254e838c8de1686870c0ceb5291bec06f1d385784cc1234886e888ab` |
| [05-local-release-v1-0-0.md](05-local-release-v1-0-0.md) | v1.0.0 | 2026-12-20 | 当前手册，三种启动方式、独立安装与备份恢复 | `810768109d78d5dca114a3942a58e3f6b27d7e259a90be93b6716759bae9db65` |
| [local-release-v1-0-0.html](../diagrams/local-release-v1-0-0.html) | v1.0.0 | 2026-12-20 | 安装与权限图，模型、接入范围及回退 | `395b8bdb0be8930d612ff95b00c47d277d9eb2b0cf0ec8f73bacadd136806ab9` |
| [08-autonomous-agent-v4-0-0.md](08-autonomous-agent-v4-0-0.md) | v4.0.0 | 2026-12-20 | 当前架构，五项目标与十二个开发包的实施和验收 | `7199e83cc2031b095c0375278f8a69ab6ede278bd3dd49980b64d1be6cb68b62` |
| [autonomous-agent-v4-0-0.html](../diagrams/autonomous-agent-v4-0-0.html) | v4.0.0 | 2026-12-20 | 当前框架图，持续入口、模型、工具、成员和工作区 | `ffcfd42efbba04c35c03315f7022ca31df66374b733debb8f5f64582d5f86fbd` |
| [09-personal-interaction-live-v2-3-0.md](09-personal-interaction-live-v2-3-0.md) | v2.3.0 | 2026-12-20 | 当前交互，个人依据、主动建议、工具交付和私聊 | `f806fce10de5db5e91a12b2c9129ff09fda796d31a9266cf9e86e829ebd08110` |
| [personal-interaction-live-v2-3-0.html](../diagrams/personal-interaction-live-v2-3-0.html) | v2.3.0 | 2026-12-20 | 当前界面关系图，统一入口、授权与结果 | `abc25c69dfb996e9447dea10ebf08fcee1318fbf53bf6b854c7f7743b2b7e612` |

## 安装与恢复

**v1.0.0 · 2026-12-20 · 正式使用说明**　[05 在自己的电脑上运行 Relay](05-local-release-v1-0-0.md) · [安装与权限图](../diagrams/local-release-v1-0-0.html)

替代[原运维手册](05-local-release.md)的启动、模型接入、桌面组件与手机渠道说明。保留旧版作为配置参考。记录无相邻项目的安装、隔离试用、常驻、备份和故障回退。

## Mori 开发路线

**v1.0.0 · 2026-12-20 · 原始计划，已按包实施**　[11 开发方案](11-mori-roadmap-v1-0-0.md) · [目标架构与开发包地图](../diagrams/mori-roadmap-v1-0-0.html)

基线是架构 v3.1.0 与交互 v2.2.0。保留评审时的十二包排期和放行门槛，完成情况与待验事项见[架构 v4.0.0](08-autonomous-agent-v4-0-0.md)和[交互 v2.3.0](09-personal-interaction-live-v2-3-0.md)。

## 产品目标与选型

**v1.1.0 · 2026-12-19 · 正式工作区已接入，待人工验收**　[01 首要目标与验收](01-product-plan-v1-1-0.md) · [目标与职责图](../diagrams/product-plan-v1-1-0.html)

继承 v1.0.0 的五项首要目标，更新部署状态、当前架构与验证证据。以下为选型时的历史记录。

**v1.0.0 · 2026-12-19 · 历史决策，已在架构 v3.0.0 落地**　[01 首要目标与验收](01-product-plan-v1-0-0.md) · [目标与职责图](../diagrams/product-plan-v1-0-0.html)

本版替代 01 v0.1 中的产品定位、首要目标、指标优先级及与本版冲突的内核说明。10 号评估 v1.2.0 中推荐的 Pi Agent Core 已正式选定，后续验证用于判断迁移质量和上线时机。当时正式版按 08 v2.0.0 架构运行。

## 历史架构

**v3.1.0 · 2026-12-19 · 已由 v4.0.0 替代**　[08 Mori、Pi 与 DeepSeek](08-autonomous-agent-v3-1-0.md) · [整体架构图](../diagrams/autonomous-agent-v3-1-0.html)

在 v3.0.0 的 Pi 执行循环上接入 DeepSeek 首选模型和 DSH 独立文字委托。验证了计算器、跨应用写入并回读、真实 DSH 交付。主模型、视觉规划与该委托共享本页 DeepSeek 预算。

**v3.0.0 · 2026-12-19 · 已由 v3.1.0 替代**　[08 Mori 与 Pi Agent Core](08-autonomous-agent-v3-0-0.md) · [整体架构图](../diagrams/autonomous-agent-v3-0-0.html)

Pi Agent Core 1.10.0 替代 v2.0.0 的 Python 通用执行循环。个人理解、主动跟进、权限、预算与结果核验仍由 Relay 负责。沿用交互 v2.0.0。新增的任务编号标记用于防止服务重启后重放失去上下文的任务。

**v2.0.0 · 2026-12-19 · 历史版本，由架构 v3.0.0 替代**　[08 持续的个人助理](08-autonomous-agent-v2-0-0.md) · [整体框架图](../diagrams/autonomous-agent-v2-0-0.html)

前台维护一条消息时间线，后台负责判断事项、保护上下文、管理委托和回执。本版替代 v1.1.0 中的入口与上下文职责分配，继承原有模型网关、工具权限、桌面执行和投递机制。旧版的实测记录仍以其登记日期为准。

## Harness 选型评估

**v1.2.0 · 2026-12-19 · 替换可行性与成本评估，未切换运行架构**　[10 技术评估](10-harness-selection-v1-2-0.md) · [替换范围与成本图](../diagrams/harness-selection-v1-2-0.html)

按已接入的 v2.0.0 架构重新核对执行路径。更新 v1.1.0 对通用执行循环的建议及工作量，沿用其长期跟进分析和 v1.0.0 的隔离验证记录。以下为历史评估。

**v1.1.0 · 2026-12-19 · 主动式个人助理评估，未切换运行架构**　[10 技术评估](10-harness-selection-v1-1-0.md) · [候选架构图](../diagrams/harness-selection-v1-1-0.html)

取代 v1.0.0 的整体选型优先级，沿用单轮执行实测。补充跨事项连续性、提醒去重的合成复现与外部常驻框架对照。未修改现行架构及交互。以下为历史评估。

**v1.0.0 · 2026-12-19 · 隔离验证完成，未切换运行架构**　[10 技术评估](10-harness-selection-v1-0-0.md) · [职责与接入关系图](../diagrams/harness-selection-v1-0-0.html)

首次对照 Pi Agent Core 与 DeepSeek Harness SDK，登记本机 CLI、工具权限、停止原因和会话续接的验证边界。本评估不替代 08 架构或 09 交互。

## 当前整体交互

**v2.3.0 · 2026-12-20 · 已接入正式代码，待人工验收**　[09 持续对话、跟进和交付](09-personal-interaction-live-v2-3-0.md) · [界面关系图](../diagrams/personal-interaction-live-v2-3-0.html)

替代 v2.2.0。沿用持续的 Mori 入口，补充记忆依据、更正与例外、主动关注、工具和文件的单次确认、私聊和权限撤销。真实账号和日常体验由本人验收。

## 交互评审稿

**v2.2.0 · 2026-12-19 · 评审时快照，现已由同版实施记录承接**　[09 界面评估](09-personal-interaction-v2-2-0.md) · [界面关系图](../diagrams/personal-interaction-v2-2-0.html) · [离线交互原型](../prototype/personal-interaction-v2-2-0.html)

以行程变更和预算交付评估首页优先级、依据、撤销及外部复核。实施状态以上方正式版记录为准。原型 SHA-256 为 `0556c8bdbb0c08272ea07625a221655d96dd18508edf113e72d0bde904d1d07c`。

## 历史整体交互

**v2.2.0 · 2026-12-19 · 已由 v2.3.0 替代**　[09 持续对话与真实交付](09-personal-interaction-live-v2-2-0.md) · [界面关系图](../diagrams/personal-interaction-live-v2-2-0.html)

替代 v2.1.0。保留持续消息和按页授权，进展、日程、搜索和个人设置按需展开。加入指定日程的本地提醒联动、已核验的交付回读和逐条外部复核。原评审文件保持不变。

**v2.1.0 · 2026-12-19 · 已由 v2.2.0 替代**　[09 Mori 与模型授权](09-personal-interaction-v2-1-0.md) · [使用方式图](../diagrams/personal-interaction-v2-1-0.html)

沿用持续时间线和后台关联。新增首次发送时的主模型选择、窗口数据授权提示和逐次外部委托确认。

**v2.0.0 · 2026-12-19 · 已由 v2.1.0 替代**　[09 和 Mori 持续交谈](09-personal-interaction-v2-0-0.md) · [使用方式图](../diagrams/personal-interaction-v2-0-0.html)

替代交互 v1.2.0 的分事项阅读、选择上下文和独立聊天入口。草稿和阅读位置与后台归属解耦，任务及日程回看具体消息，搜索定位实际命中，保留单条隐私控制。

**v1.2.0 · 2026-12-19 · 正式工作区已接入，待人工验收**　[跨事项理解与主动跟进](09-personal-interaction-v1-2-0.md) · [交互与运行关系图](../diagrams/personal-interaction-v1-2-0.html)

落实 10 号评估 v1.1.0 的首批交互变化。替代交互 v1.1.0 的对话切换和跟进处理，沿用其导航与应用授权。保留 08 号架构。历史快照、原型和选型评估中的实测结论均以各自登记时间为准。

**v1.1.0 · 2026-12-19 · 正式工作区已接入，待人工验收**　[试用离线原型](../prototype/personal-interaction-v1-1-0.html) · [交互要求](09-personal-interaction-v1-1-0.md) · [用户旅程图](../diagrams/personal-interaction-v1-1-0.html)

替代交互提案 v1.0.0 中的「最近」入口。恢复日程直达，任务按是否需要决定和处理进展组织，全局搜索找回对话与结果。沿用上版交办、记忆和连接方案。本版替代 03、06、07 中冲突的导航与信息呈现要求。原有审批边界、时间视图与按原问题交付继续有效。飞书只读接入和通用连接器的运行条件见 [README](../README.md)。应用写入、外部服务可用性和真实数据验证按各自权限独立确认。

配套原型单独登记。任务与日程 v1.1.0，2026-12-19，使用虚构样例和页内状态，替代上版对应交互演示。SHA-256 为 `e8e917cc23eea14cfc7fcde8020d93cb86de0035613dabce967b68b87e6eda03`。
