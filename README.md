# ![Relay · 本机优先的个人助理](docs/assets/relay-banner.svg)

<p align="center">
  <a href="#快速开始">快速开始</a> ·
  <a href="#让-mori-跟进一件事">主动跟进</a> ·
  <a href="#接入应用和-agent">应用与 Agent</a> ·
  <a href="#数据和权限">数据和权限</a> ·
  <a href="docs/00-version-history.md">项目文档</a>
</p>

**Relay 是一款运行在你电脑上的个人助理。** 它叫 **Mori**（墨粒）。在同一条对话里，你可以让它记住习惯、留意日程变化、请其他 Agent 核对预算。聊到一半换了话题，随时可以从「进展」找回之前的结果。

你习惯在火车出发前一小时收到提醒。这回，你让 Mori 留意飞书日历里明早的车次。睡前，日历上的发车时间变了。

> **Mori**　明早的车提前了 40 分钟。
>
> 飞书日历　~~08:20~~ → **07:40**
>
> 原来的提醒在 07:20，离发车只剩 20 分钟。按你的习惯，要把提醒改到 06:40 吗？
>
> **改到 06:40**　·　**保留 07:20**　·　查看依据

这次决定只影响本机提醒。飞书日历和长期偏好都会保持原样。

## 快速开始

在 macOS 或 Linux 上准备好 **Python 3.9+** 和 Git。下面的例子只用 Python 标准库，无需 Node.js、模型或 API Key。

```sh
git clone https://github.com/leesieg/relay.git personal-Agent
cd personal-Agent
python3 -m relay --open
```

浏览器会打开 [本机工作区](http://127.0.0.1:8765)。macOS 也可以双击仓库里的 `Relay.command`。试着逐条发给 Mori，第二句之前可以刷新一次页面。

| 你说 | 可以验证什么 |
| --- | --- |
| `记住：坐火车提前一小时提醒我` | 在「我的 → 记忆与偏好」里找到这条习惯 |
| `查记忆：坐火车` | 刷新后仍能查到刚才的原话 |
| `1分钟后提醒我带身份证` | 「日程」里多了一条提醒，到点后回到对话 |
| `我的日程` | 直接在对话里查看接下来的安排 |

关闭网页后，Relay 仍会运行。按 `Ctrl+C` 停止服务。电脑睡眠或服务停止时，提醒可能延迟到恢复后送达。

## 让 Mori 跟进一件事

用已登录的飞书 CLI（`lark-cli`）就能试试开头的例子。也可以选一场会，给自己留出准备时间。

1. 在 **我的 → 连接的应用 → 飞书日历** 核对账号，选择只读时长，开启未来七天的日程同步。
2. 在 **日程** 里选中一条有明确开始时间和唯一标识的未来安排，选择刚才保存的偏好，或填写提前分钟数。点 **确认提醒并留意变化**。
3. 在 **进展** 里查看 Mori 正在留意的安排。授权有效且服务在线时，约每五分钟检查一次。同一安排的开始时间发生变化后，你可以查看依据、调整本机提醒或保留原时间。改完还能撤销。

同一次变化只提示一次。你可以在「我的 → 通知与隐私」设置安静时段和打扰上限。Mori 只核对日历记录，实际出行请以车票为准。

## 接入应用和 Agent

| 想做的事 | 从哪里开始 | 需要准备 |
| --- | --- | --- |
| 对照群消息和文档，找出变更 | 点输入框的 **＋**，选「群消息及引用文档」，再问「哪些日期变了？」 | 飞书只读授权、本机模型 |
| 留意含关键词的新邮件 | 在 **我的 → 连接的应用** 选择来源，到 **日程** 设置关注词和截止时间 | 飞书邮箱或[通用邮件与日历连接器](docs/05-local-release.md#4-接入真实事件) |
| 请其他 Agent 提意见 | 附上文本，发 `@codex 找出这份计划里遗漏的步骤`，核对原文后授权 | 在「我的 → 可用的 Agent」检查 Codex CLI |
| 算一笔账，写进文档 | 「用计算器算 136 × 27，把算式和结果写进新的文本编辑文档并保存。」在 **进展** 核对文件内容 | macOS 桌面版、设备授权 |
| 独立复核一份结果 | 打开交付详情，点 **交给 DSH 复核**，先编辑要发送的文字，再确认本次委托 | 桌面版、DeepSeek 文字授权、DSH CLI |

<details>
<summary><strong>启用 macOS 桌面版与 Pi Agent Core</strong></summary>

桌面版目前依赖独立的 `super-agent` 仓库。仅克隆 Relay 可以使用上面的基础功能。运行以下命令前，先确认两个目录相邻，且配套环境已准备好。

```text
├── personal-Agent/                         # 本仓库
└── super-agent/
    └── scripts/probe/freefall-vision.mjs   # 桌面桥接入口
```

需要 Node.js 22.19+、npm，以及配套的 Freefall、Swift 客户端、llama.cpp 和本地模型。在 `personal-Agent` 根目录安装锁定的依赖并启动独立工作区。

```sh
npm ci --prefix relay/pi --ignore-scripts
python3 -B -m relay --desktop --home .relay/acceptance-v11 --port 8894
```

打开 [桌面工作区](http://127.0.0.1:8894/?relay=10#chat)。这条命令使用单独的数据目录，基础版的对话和偏好留在原处。不要用同一数据目录同时启动两个服务。

Mori 管理记忆、跟进和授权，Pi Agent Core 负责调用模型和工具。你可以只用本机模型，也可以在「我的 → 可用的 Agent → DSH Worker → 配置接入」保存 DeepSeek 密钥。配置后首选 DeepSeek Flash，在「我的 → 模型与数据」确认使用范围和费用。

</details>

## 数据和权限

- **本机存储**　服务只监听 `127.0.0.1`。默认工作区 `~/.relay/` 保存对话、附件、记忆和审批记录，也可能包含凭据。请勿公开这个目录或把服务直接暴露到公网。
- **读取应用**　飞书按授权期限只读访问。通过资料选择器提交的飞书正文仅交给本机模型。持续同步需单独开启。
- **操作电脑**　云端文字、目标窗口数据和设备操作分别授权。当前操作范围限于计算器和 Relay 新建的文本编辑测试文档，执行时可随时停止。
- **委托和费用**　交给 DSH 前需逐次核对原文。发送给 DeepSeek 准备复核时就可能产生费用，之后取消委托也无法撤回已发出的请求。

## 深入了解

[产品目标](docs/01-product-plan-v1-1-0.md) · [交互指南](docs/09-personal-interaction-live-v2-2-0.md) · [使用与运维](docs/05-local-release.md) · [架构设计](docs/08-autonomous-agent-v3-1-0.md) · [离线架构图](diagrams/autonomous-agent-v3-1-0.html) · [版本记录](docs/00-version-history.md)

<details>
<summary><strong>开发者 · 运行回归测试</strong></summary>

在仓库根目录执行。完整回归需要 Node.js 22.19+ 和 Pi 依赖。测试使用临时工作区。

```sh
npm ci --prefix relay/pi --ignore-scripts
python3 -B -m unittest discover -s tests
node tests/test_personal_projection.mjs
node tests/test_workspace_projection.mjs
```

</details>
