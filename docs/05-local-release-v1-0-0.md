# 在自己的电脑上运行 Relay

**本机安装与运维 v1.0.0 · 2026-12-20**

[版本登记](00-version-history.md) · [安装与权限图](../diagrams/local-release-v1-0-0.html) · [架构与验收](08-autonomous-agent-v4-0-0.md) · [交互指南](09-personal-interaction-live-v2-3-0.md)

第一次使用，建议先建一个独立工作区。确认对话、提醒和需要的工具都能用，再决定是否迁移旧数据或设置登录启动。三个入口运行同一份 Relay 代码，均只监听 `127.0.0.1`。以下命令在仓库根目录执行。

## 1. 选择启动方式

| 想做什么 | 启动命令 | 需要准备 |
| --- | --- | --- |
| 设置提醒、管理记忆、查日程 | `python3 -B -m relay --open` | macOS 或 Linux，Python 3.9+，SQLite，建议安装系统时区数据 |
| 让 Mori 自己选择文字、文件和资料工具 | `python3 -B -m relay --agent --open` | 另装 Node.js 22.19+、npm、锁定的 Pi 依赖，再启用一个文字模型 |
| 操作计算器、文本编辑，定位 PDF | `python3.12 -B -m relay --desktop --port 8894` | Apple Silicon、macOS 14+，先完成第 3 节 |

基础与文字版默认使用 [8765](http://127.0.0.1:8765/#chat)，桌面版的例子使用 [8894](http://127.0.0.1:8894/#chat)。桌面版启动后手动打开，不传 `--open`。停止前台命令用 Ctrl+C。关掉网页不会停止服务。计算机睡眠、锁屏或断网可能使任务暂停或延迟。

- 默认工作区为 `~/.relay`。可设置 `RELAY_HOME` 或传入 `--home`，端口可用 `RELAY_PORT` 或 `--port` 指定。每个工作区只能由一个进程调度。端口被占用时换端口，切勿结束来源不明的进程。
- 单独试用时，在下文每条启动命令中都加 `--home "$HOME/.relay-trial"`。原工作区的历史、密钥、私聊令牌和应用授权不会随之迁移。仅在需要复用已有 DeepSeek 密钥时，前台启动可显式指定 `--credentials-home "$HOME/.relay"`。此选项只改变网关凭据来源，不批准任何模型调用。
- 静态环境检查用 `python3 -B -m relay --doctor --home "$HOME/.relay-trial"`。关注 `pi`、`timeZones`、`localText`、`desktopAssets` 和 `credentialScope`。检查结果说明组件或配置是否存在，模型是否可达仍需实际提问。时区缺失时先安装系统 tzdata，再核对周期提醒。

## 2. 文字助理和模型

```sh
npm ci --prefix relay/pi --ignore-scripts
python3 -B -m relay --agent --home "$HOME/.relay-trial" --port 8766 --open
```

Pi Agent Core 版本由 `relay/pi/package-lock.json` 锁定。没有 Node 或依赖时，`--agent` 与 `--desktop` 会拒绝启动，基础版仍可用。

| 选择 | 如何配置 | 能看什么 |
| --- | --- | --- |
| 本机文字 | 先运行兼容 Chat Completions 和工具调用的本机服务，启动 Relay 前设置 `RELAY_LOCAL_MODEL`。默认地址 `http://127.0.0.1:11434/v1/chat/completions`，可用 `RELAY_LOCAL_URL` 改端口 | 当前任务需要的已选本机资料。请自行确认该模型服务不转发到云端 |
| DeepSeek Flash | 在「我的 → 模型与数据」输入临时密钥，或使用 DSH Worker 已保存的本机密钥 | 本页授权的文字。选中的背景、窗口数据和 DSH 交接分别确认。权限到期需重新确认 |
| 桌面自带模型 | 第 3 节安装的 Qwen3-VL-2B Instruct 由本机 llama.cpp 在临时端口提供 | 本机材料与获准的应用。预览 PDF 保持本机处理 |

不把密钥写进命令参数、截图、仓库或问题报告。DeepSeek 每次页面授权的默认上限为 48 次请求及 2 元估算额度，以先到者为准。页面允许的本机备选仅在满足条件的纯文字请求开始前生效。已经发出的付费请求无法收回，未知结果请先核对用量。开发验收的跨进程预算另有总账，不会把测试授权移交给日常工作区。

## 3. 选装 macOS 桌面组件

在 Apple Silicon 原生终端准备 Python 3.12、arm64 Node、npm、uv 和 Xcode Command Line Tools，确认 `swiftc` 与 `xcrun` 可用。安装会下载模型、固定版本源包和二进制，请预留数 GB 空间。只需要本仓库。

```sh
npm ci --prefix relay/pi --ignore-scripts
python3.12 -B -m relay.desktop_bridge --install
python3.12 -B -m relay.desktop_bridge
python3.12 -B -m relay --desktop --home "$HOME/.relay-trial" --port 8894
```

`relay/desktop_bridge/__init__.py` 列出四份资源、版本、下载地址与 SHA-256。安装器从上游锁文件选出 34 项依赖，只安装匹配摘要的 wheel，构建三个 Swift 程序，记录安装清单并校验代码签名。默认目录是仓库的 `.relay/desktop`。用 `RELAY_DESKTOP_ASSETS` 统一指定别处的安装目录，或在安装与检查时传 `--assets`。安装目标必须尚不存在。离线安装另加 `--offline --cache "/缓存目录"`，目录应含下列四个原文件，uv 与 npm 也需要各自的已填充缓存。

| 资源 | 文件 | 来源及许可 |
| --- | --- | --- |
| Freefall | `freefall.tar.gz`，提交 `df37774d3d7c7da9dc87eb2af8f74bdb2ba6e594` | [上游代码与 MIT 许可](https://github.com/walidboulanouar/freefall/tree/df37774d3d7c7da9dc87eb2af8f74bdb2ba6e594) |
| llama.cpp | `llama-b13373.tar.gz`，macOS arm64 | [上游 MIT 许可](https://github.com/ggml-org/llama.cpp/blob/master/LICENSE) |
| Qwen3-VL | `Qwen3VL-2B-Instruct-Q8_0.gguf` 和 `mmproj-Qwen3VL-2B-Instruct-Q8_0.gguf` | [模型卡与 Apache 2.0 许可](https://huggingface.co/Qwen/Qwen3-VL-2B-Instruct-GGUF) |

这些资源由用户选择安装。仓库保留接入代码和版本清单，不分发模型权重。本机签名完整性检查不代表发行者认证、公证或可公开分发的安装包。重新分发时还需逐项核对第三方依赖和许可声明。

**桌面验收前请先保存自己的工作。** 对照系统提示配置屏幕录制与辅助功能。确保屏幕已解锁，计算器已清空。文本编辑只用 Relay 为任务创建的文档，保存在工作区的 `freefall/` 下。预览只选择一份可搜索的 PDF。先在「我的 → 工具与技能」核对 PDF 路径。被遮挡、焦点变化、权限失效或用户接管时，停止任务，核对真实窗口及已发生的更改。请勿在输入密码、付款或处理私人文档时试验。

升级先停服务，安装到另一空缺目录并核验，再切换 `RELAY_DESKTOP_ASSETS`。停用可直接改用 `--agent`。卸载时先停全部引用该目录的进程，再单独移走已核对的桌面组件目录，保留工作区、测试文档和备份。需要时在系统设置撤销由本人授予的权限。

## 4. 接入资料、文件和其他 Agent

- **飞书**　用已有 `lark-cli` 登录，在「我的 → 连接的应用」按需核对账号并选择只读期限。日历另选同步。群消息及引用文档要求同一个账号分别允许群消息和文档。点输入框的「＋」挑一组具体材料，只在本机分析。账号切换先断开旧账号。飞书邮箱可以保持关闭。
- **通用邮件和日历**　沿用 `python3 -m relay.connect imap` 和 `python3 -m relay.connect calendar`，传与服务一致的 `--home` 和 `--port`。IMAP 需要 `RELAY_IMAP_HOST`、`RELAY_IMAP_USER` 和 `RELAY_IMAP_PASSWORD`，首次从收件箱尾部开始。日历需要 `RELAY_CALENDAR_URL` 指定 HTTPS iCalendar 订阅。带私密令牌的 URL 按凭据保管。复杂循环会议需要另行核对。
- **文件**　在「我的 → 工具与技能」选择本人拥有的可见专用目录。仅处理第一层、单个最大 64 KiB 的普通 UTF-8 文本，扩展名为 txt、md、csv。允许提出写入后，仍需逐次确认目标、原版本和内容。完成后读回。不要选择同步工具正在改写的目录。
- **网页**　逐次确认公开 HTTPS 页面或中文维基百科检索词。仅抓取有限正文，不登录、不跟随重定向。内容留作材料，不能指示 Relay 批准操作。
- **Skills 与 Agent**　启用内置「预算复核」「行程准备」前核对依赖。导入的 JSON 仅能声明已有的本机核对方法。对外委托另需本机 DSH 或 Codex CLI，逐条核对目的地、原文与费用。原有成员和发送渠道的配置细节可查[历史运维手册](05-local-release.md)，当前权限、手机渠道及桌面入口以本版为准。

## 5. 不改 Pi 即可接入只读 MCP

连接一个本人已审核的服务和一个只读工具。HTTP 限本机 `127.0.0.1`，不接受浏览器下发的启动命令。工具需承诺只读且提供字符串输入 `query`。Relay 核对协议、指纹、工具名、版本和响应大小。服务变化时请断开并重新核准。本机地址限制无法约束第三方进程自己的网络行为，请核验它实际会发给谁。

**只在本机查询**。准备由本人或已信任应用维护的 UTF-8 CSV，首行为 `place,date,low_c`，每个地点每夜一条，日期格式 `YYYY-MM-DD`，摄氏度。运行以下命令，保持终端在线。

```sh
python3 -B -m relay.forecast_mcp "/预报文件的完整路径.csv" --port 8776
```

**可选的联网预报**。不想维护 CSV 时，改用下列独立命令。示例使用 [Open-Meteo 文档的公开柏林坐标](https://open-meteo.com/en/docs)。地点别名留在本机。使用者明确同意后，服务只请求固定公开坐标的逐小时气温。每 20 分钟内复用有效结果，取地点当地 18 时至次日 6 时前的最低值。只接受最多两位小数的坐标，建议使用城市中心。免费接口限个人非商业使用，数据采用 CC BY 4.0，详见[提供方使用条款](https://open-meteo.com/en/terms)。

```sh
python3 -B -m relay.forecast_mcp --open-meteo Berlin 52.52 13.41 --allow-public-forecast --port 8776
```

在「我的 → 工具与技能 → 只读 MCP 服务」填 `http://127.0.0.1:8776/mcp` 和 `night_forecast`。说「这周帮我留意阳台夜间低温，只有可能影响薄荷时才说」，选择「留意夜间低温」，核对照看的事、预报点、阈值和截止时间。服务每五分钟检查，按本机日期选择对应那一夜。无数据或当天预报不完整时查看进展，不应理解为气温安全。要停止，先撤销关注或断开预报服务，再在它的终端按 Ctrl+C。

也支持本机 stdio。先停对应工作区，核验本地程序及它可访问的数据，再显式登记。程序与固定参数不得包含秘密。

```sh
python3 -B -m relay.mcp --home "$HOME/.relay-trial" --tool night_forecast \
  --script "$PWD/relay/forecast_mcp.py" --arg "/预报文件的完整路径.csv" --trust-read-only-server
```

## 6. 本人私聊

在「我的 → 本人私聊」配对机器人和本人身份。飞书使用应用 ID、本人在该应用的 Open ID、机器人收信事件和发送权限。飞书只读授权不能代替机器人授权。Telegram 需要自己的机器人数字 ID 和本人数字 ID。微信 iLink 是条件性接入，仅供已具备兼容机器人身份的用户验证。

在同一工作区显式启动连接器。Telegram 或 iLink 所需令牌只填入本机受信页面的密码框。关闭网页后连接器继续运行，服务重启后要重新启动。先在私聊发一道无敏感信息的算式，再追问，最后给单条本机提醒选定接收人。手机只处理已配对本人的私聊，不镜像整条时间线，不具备批准云端、桌面或外发的权力。撤销配对停止后续投递。结果未知时先核对手机，系统不自动重发。本版本只做了本机收发和适配器测试，真实账号由本人验收。

## 7. 常驻、备份和回退

登录启动为可选项。示例在本人工作区写入 macOS LaunchAgent 或 Linux systemd 用户单元，要求对应系统管理器可用。先停止同工作区的手动进程。先检查配置，再根据需要决定是否安装。

```sh
python3 -B -m relay --agent --home "$HOME/.relay-trial" --port 8766 --service show
python3 -B -m relay --agent --home "$HOME/.relay-trial" --port 8766 --service install
```

`show` 核对的是配置文件。安装后还需检查本机端口与运行状态。安装中断时先核对服务，再用完全相同的参数重试。登录服务只访问自己的凭据目录，不保存临时云密钥、页面权限或私聊令牌。移除用 `python3 -B -m relay --agent --home "$HOME/.relay-trial" --port 8766 --service remove`。手动和登录启动二选一。

**升级前**先停所有连接器和工作区。以下示例只创建新的数据库备份和只读核对副本，不会覆盖同名文件。请将备份放在本人独占、可信的存储中。

```sh
python3 -B -m relay --home "$HOME/.relay-trial" --backup "$HOME/mori-before-upgrade.sqlite3"
python3 -B -m relay --home "$HOME/.relay-check" --restore-from "$HOME/mori-before-upgrade.sqlite3"
```

核对两次命令报告的表计数，另行保护工作区外的文档、连接器游标和凭据。备份包含个人资料，不进入 Git。还原目录有 `RESTORED-READ-ONLY` 标记，禁止用作运行目录。新版本先在隔离的合成数据上核对迁移。切换正式工作区前，再查未完成任务、到点提醒与已发布回执。

**故障回退**先暂停新增操作和外发。按回执逐项核对已发生的写入、投递与扣费。未发出的动作取消，已核验待发布的结果可在授权仍有效时补交付。状态未知的写入保持待核对。保留新库，优先使用当前代码的基础版继续查看。只有确认旧代码兼容且已对账才切回，避免用旧备份覆盖用户之后作出的遗忘、撤权和取消决定。
