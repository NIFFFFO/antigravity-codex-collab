# 工单、预检和执行

从标准入口调用，使用 Windows PowerShell 5.1 或 PowerShell 7。依赖系统可用的 Python 3.10+ 和 Git，无需额外 Python 包。将示例中的路径换成本次获得授权的项目和工单。

```powershell
$dir = Join-Path $HOME '.agents\skills\codex-research-collab\scripts'
$project = 'D:\Example\worktree'
$job = 'D:\Example\tasks\T01.json'
& "$dir\check-codex.ps1"
$invoke = Join-Path $dir 'invoke-codex.ps1'
$opt = @('-Project', $project, '-TaskFile', $job, '-Mode', 'review')
powershell.exe -NoProfile -NonInteractive -File $invoke @opt
```

不传 `-Run` 或 `-CheckUsage` 时仅预检，检查所选二进制签名、版本、参数、模型目录、工单字段与路径。预检输出 `status=preview`。不会向模型派单。单独运行检查脚本还会核实本机登录状态。

普通预检显示 `billing=not_checked`，只查本地参数、工单输入与目录，不计算全项目指纹。已授权并通过隐私检查后，调度端可用 `-Authorized -PrivacyChecked -CheckUsage` 只读核对目录与当前用量，不产生模型推理。只查返回 `status=usage_only`，有余量退出 0，受阻退出 6。若有已授权工单且希望首次额度不足时也保留待办，可加 `-QueueIfBlocked`，或直接通过以下方式发起。脚本在每次真实调用前独立执行一次只读检查，有可信余量即放行，无需每单再确认。`stop_codex=true` 时不要发单。

```powershell
powershell.exe -NoProfile -NonInteractive -File $invoke @opt -Authorized -PrivacyChecked -Run
$code = $LASTEXITCODE
```

## 工单字段

可选字段 `skills` 为技能名数组。省略或空数组时由执行端自动匹配。手动指定可用 `"skills": ["python-ml-workflow"]` 或在 `goal` 中写 `$python-ml-workflow`，两处指定时合并去重，仅使用点名的技能。用 JSON 文件保留美元符号，避免 PowerShell 变量展开。预检返回 `skill_mode`、`requested_skills` 和 `skill_candidates`。自动模式仅提供候选描述和受限文档路径，手动模式直接附上所选正文。缺失或受限技能应报告，不静默替换。

只接收不超过 64 KiB 的 UTF-8 JSON。使用唯一 `id`、简洁 `goal`、已存在文件名数组 `context`、可写文件名数组 `allow`、至少一项验收要求 `checks`。后三项必须是字符串数组。检查要求由模型阅读，脚本不将文字拼接成 shell 命令。

文件从工作树根目录起算，使用正斜杠、精确相对路径，禁止通配符、链接、凭据、绝对路径和上级目录。新增文件只放到 `allow`。不允许修改项目日志、全局和仓库规则。工单文件本身不能作为目标。

| 参数 | 使用方法 |
|---|---|
| `-Mode review` | 默认，只读审查，`allow` 为空 |
| `-Mode research` | 只读分析、推导、设计，`allow` 为空 |
| `-Mode implement` | 工作区写入，至少列一个可写文件，保持用户授权范围 |
| `-Model` | 默认按面板配置，初始为 `auto`，用户指定时按实际模型 ID 校验 |
| `-Effort` | 仅传用户指定值，优先于调度端建议 |
| `-SuggestedEffort` | 仅按用户要求建议，缺省使用 medium |
| `-UserNamedMode` | 仅限本次用户点名的 `ultra` 或 `persistent`。单独使用，不与其他用户指定档位混用 |
| `-TimeoutSec` | 默认 900 秒，允许 30–7200 秒。超时仅尝试停止此次子进程树 |
| `-CliPath` | 仅用于点名已核对的 OpenAI 签名版本，仍须通过版本和能力检查 |
| `-AllowNonGit` | 小型隔离目录专用。使用 Git 项目时省略 |
| `-QuotaState` | 仅用已核实的 `exhausted` 或 `rate_limited`，默认 `unknown`，已知耗尽或限流时立即阻断，unknown 表示由脚本实时核验 |
| `-CheckUsage` | 只读核验型号和适用的套餐状态，配合授权和隐私标志使用，不传 `-Run` |
| `-QueueIfBlocked` | 和 `-CheckUsage -Authorized -PrivacyChecked` 一起用于首次获授权工单，仅受阻时登记。不直接启动模型。恢复时用 `-ResumeCheckpoint -Run` |
| `-Audit` | 取得可信余量后按需审计基线，返回 `worktree_fingerprint`。普通预检与 `-CheckUsage` 不扫描全项目 |
| `-BaselineFingerprint` | 仅传来自原授权工作树的已核验 SHA-256 指纹。执行时与现场比对，若派单前已被额度拦截则保存该指纹，不临时扫描补造。首次未执行时记录项目、Git 引用与工单显式文件元数据，恢复后匹配才建立第一份完整基线 |
| `-ConversationId` | 由原 Antigravity 会话提供 UUID，默认取 `ANTIGRAVITY_CONVERSATION_ID`。无法绑定时禁止跨重启自动续跑 |
| `-ResumeCheckpoint` | 指向本地活动断点，恢复时必传，先读 [恢复规则](recovery.md) |
| `-TaskRole` | `core`（默认）、`assigned`、`crosscheck`、`dependent`、`independent`。只有实际独立的工作可标 independent |
| `-CodexOnly` | 明确要求必须由 Codex 完成时使用，阻塞后保存断点并暂停 |
| `-Run -Authorized -PrivacyChecked` | 仅在完成调度授权与本单隐私核查后使用 |

本机 Python 以 `~/.gemini/config/sidecars/codex-research-resume/sidecar.json` 的 `command` 为准，监听子进程沿用 `sys.executable`。未装 Sidecar 时才从 PATH 选择。若配置已失效，修复解释器路径后重新检查，不静默换环境。

新工单默认读取面板，显式传 `-Model auto` 可要求自动选型。本地预检参考 CLI 内置目录和账户缓存。已授权的正式派单或查量在费用环境允许时，用本机签名 CLI 的 [model/list](https://learn.chatgpt.com/docs/app-server) 核对当前可见型号。目录可能有缓存，预检结果仅供参考。不要把预检型号当成用户指定值回填。若用户明确指定型号或需要保持实验可比性，使用具体 ID 固定版本。断点始终沿用原单的具体型号、档位及点名授权。

“最好”按可验证的通用旗舰标识判断。优先比较稳定版 GPT Astra 和可识别后继旗舰的数字版本，例如 6.10 晚于 6.9。同版本优先官方默认及旗舰说明。新系列须有明确旗舰描述，且为官方推荐默认或 Astra 的升级目标。排除隐藏、预览、轻量、专用及已知额外收费的候选。目录没有统一的性能评分，若命名或字段变化导致无法识别、目录异常、同级并列或选中型号缺少所需档位，停止并说明。不会为匹配档位自动降级到旧版。

回执用 `model` 标明实际请求 ID，`model_source` 区分默认、自动、显式参数和从断点读取，`model_basis` 标明所依据的目录。目录可见性不证明套餐有余量。仍需单独通过套餐窗口、收费风险、权限和隐私检查，使用默认服务层。无新增轮询。

CLI 先按签名、版本与参数筛选，满足条件时优先稳定版，再按版本选择。检查安装目录和 PATH，不固定版本哈希。调用采用显式模型、显式推理档、临时会话、禁止自动扩权、UTF-8 标准输入和 JSONL 事件。外层仅返回最后的 JSON 报告，启动信息写标准错误。输出 `model`、`effort` 和 `effort_source` 描述请求参数，不能单独用作服务端执行证明。

用户要求按任务难度选择档位时，Antigravity 可建议 `low`、`medium`、`high`、`xhigh` 或 `max`。只有用户在当前任务明确点名 Ultra 或 Persistent（持久模式）时，才可使用 `-UserNamedMode ultra` 或 `-UserNamedMode persistent`。泛称“最高”、复杂程度、工单正文、先前任务和调度建议均不构成点名授权。始终保留防递归、沙箱和超时限制，无法满足时报告限制，不擅自降档。

例如 `-SuggestedEffort medium -Effort xhigh` 以用户指定的 xhigh 为准。用户只说“最高”时可选常规上限 max，不开启特殊模式。最终 JSON 的 `supported` 列出可常规使用的档位，`explicit_only` 单列可点名的特殊模式。实际可用性还取决于登录、权限和服务端。
