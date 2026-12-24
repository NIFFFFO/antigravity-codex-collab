# Antigravity × Codex CLI · Windows 协作工具

让 **Google Antigravity（反重力）** 按需调用 **OpenAI Codex CLI**。你在 Antigravity 里说明目标和权限，Codex 接收一张范围明确的工单。Antigravity 负责检查差异、运行测试、处理断点并汇报结果。

A Windows Agent Skill for delegating code review, research and scoped edits from Google Antigravity to OpenAI Codex CLI. Includes a PowerShell launcher, model selection, subscription checks and local checkpoint recovery. Independent community project.

**[下载 Windows 部署包](https://github.com/NIFFFFO/antigravity-codex-collab/raw/refs/heads/main/antigravity-codex-collab-windows.zip)** · [English quick start](#english-quick-start) · [安装脚本](windows/deploy.py) · [协作规则](windows/codex-research-collab/SKILL.md) · [故障排查](#故障排查)

## 先看一个例子

假设你想检查一个求平均值的函数在输入为空时会发生什么。完成安装后，在 Antigravity 中打开部署包的 `demo` 文件夹，发送以下请求。

> 这次请使用 codex-research-collab 和 Codex 协作。对示例 src/metrics.py 做只读审查，找出空输入的最小反例。先只运行预检，告诉我选择了哪个模型、推理强度和沙箱。先不要启动在线推理。

预检只核对本机环境、模型目录和任务参数。确认范围后，若愿意消耗在线推理额度，可继续发送下面的授权。

> 现在允许执行上面的只读审查，仅使用已核验的套餐余量。请独立复现 Codex 给出的反例，把实际结果和修复建议分开列出。

| 任务 | 模式 | 典型交付 |
| --- | --- | --- |
| 代码审查 | `review` | 只读定位问题，给出最小复现、证据和风险 |
| 科研分析 | `research` | 只读核查假设、推导、消融设计和实验边界 |
| 局部实现 | `implement` | 在授权的任务分支修改指定文件，返回差异和验证结果 |

日常对话默认独立进行。只有明确要求协作才派单。受委派的 Codex 不递归启动其他 Agent。这个项目由社区维护，与 Google、OpenAI 无官方隶属关系。

## 安装前准备

| 依赖 | 要求和检查方法 |
| --- | --- |
| [Antigravity 桌面应用](https://antigravity.google/) | 在本机完成登录。启动恢复使用桌面端的 Automations |
| [Codex CLI](https://learn.chatgpt.com/docs/cli) | 用 ChatGPT 账户登录。脚本检查 OpenAI 数字签名、最低版本 0.177.1，以及 `exec` 对 `--no-subagents`、`--ephemeral`、`--json` 的支持 |
| [Python for Windows](https://www.python.org/downloads/windows/) | 3.10 或更高版本，使用长期保留的 `python.exe`。仅依赖标准库 |
| [Git for Windows](https://git-scm.com/downloads/win) | `git --version` 应能找到 git.exe，合成示例也会检查 Git |
| PowerShell | Windows PowerShell 5.1 可用。也可从 PowerShell 7 启动安装器。建议使用本地 NTFS 目录 |

**隐私和用量**　正式的 `-Run` 会调用在线服务。请先准备脱敏、独立的工作区，并检查上级目录的规则、工具和可读取文件。只读沙箱仍能读取内容。写入清单由工单约束和事后审计共同检查，文件系统层面仍有工作区写权限。请避免在含密钥、个人资料或受限研究数据的目录试用。[权限与隔离](windows/codex-research-collab/references/permissions.md)

## 安装与验收

### 1. 下载并校验

下载上方的独立 ZIP。在下载目录打开 PowerShell，执行下面的命令。脚本会在校验失败、解压目录已存在或下载文件缺失时停止。

```powershell
$ErrorActionPreference = 'Stop'
$zip = Join-Path $PWD 'antigravity-codex-collab-windows.zip'
$expected = 'ef5c31b8ad31beaca0e38d182adc0af220c975ef63f2ed72a87bacc4e946f616'
if ((Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash -ne $expected) {
    throw 'SHA-256 mismatch'
}
$dest = Join-Path $env:LOCALAPPDATA 'AntigravityCodexSetup'
if (Test-Path -LiteralPath $dest) { throw 'Choose a fresh extraction folder' }
Expand-Archive -LiteralPath $zip -DestinationPath $dest
Set-Location -LiteralPath $dest
```

使用 GitHub 绿色 **Code → Download ZIP** 时，解压后进入 `windows` 子目录即可找到同一份安装文件。上面的 SHA-256 只对应独立部署包。直接克隆仓库的用户请先将 `windows` 复制到 Git 工作树外的本地目录，方便 `--verify` 用独立的非 Git 示例验收。

### 2. 查看计划，再安装

在有 `deploy.py` 的目录执行第一行，核对输出的技能位置、规则文件、Python 和 Sidecar 路径。确认后逐行运行安装和验收。

```powershell
python.exe -I -B -S -X utf8 .\deploy.py
python.exe -I -B -S -X utf8 .\deploy.py --install
python.exe -I -B -S -X utf8 .\deploy.py --verify
```

如需指定技能存放目录，给预检和安装两行都加上 `--skills-root 'E:\AgentSkills'`，按本机路径调整。用完整路径启动 Python 时，命令开头可以写成 `& 'C:\Tools\Python\python.exe'`。Sidecar 会记录安装时的解释器路径。

| 安装对象 | 本机位置或处理方法 |
| --- | --- |
| 共享 Skill 入口 | `~/.agents/skills/codex-research-collab`。两端共用一份文件 |
| Skill 实体目录 | 优先复用已有 Skills Junction。否则优先选已有的 `D:\AgentSkills`，再选 `%LOCALAPPDATA%\AgentSkills` |
| 全局规则 | 先备份已有文件，再向 `~/.gemini/GEMINI.md` 和 `~/.codex/AGENTS.md` 追加标记段。可预览 [Antigravity 片段](windows/antigravity.md) 和 [Codex 片段](windows/codex.md) |
| 启动检查 | `~/.gemini/config/sidecars/codex-research-resume/sidecar.json` |
| 本机断点 | `%LOCALAPPDATA%\CodexResearchCollab\collab-state-v1`，按需生成。含本机路径与会话标识，请留在本机 |

### 3. 验证安装

`--verify` 核对安装内容、规则、Sidecar、签名和登录状态，再运行一次合成工单预检。成功时显示模型 ID 和 `high`。若想查看完整回执，可在解压目录执行以下命令。

```powershell
$skill = Join-Path $HOME '.agents\skills\codex-research-collab'
powershell.exe -NoProfile -NonInteractive -File "$skill\scripts\invoke-codex.ps1" -Project "$PWD\demo" -TaskFile "$skill\templates\review.json" -Mode review -AllowNonGit
```

| 回执 | 含义 |
| --- | --- |
| `status=preview`、`worker_started=false` | 已完成预检，执行端尚未运行 |
| `model_source=auto`、`effort=high` | 已按目录选型并应用默认推理强度 |
| `sandbox=read-only`、`allow=[]` | 本次示例只读 |
| `billing=not_checked` | 预检没有读取余额。正式派单前会单独核验套餐 |

### 4. 启用本机恢复

打开 Antigravity 桌面端的 **Automations**，启用「科研协作断点检查」或 `codex-research-resume`。保存当前工作后重新打开应用。启动时没有有效待办，检查进程就会退出。仅验证配置文件无法证明桌面端已触发或原会话已收到通知。[Sidecar 官方说明](https://antigravity.google/docs/sidecars/)

<details>
<summary>也可以把部署工作交给 Antigravity，点击展开提示词</summary>

> 请在这台 Windows 电脑部署 antigravity-codex-collab。找到我下载的 antigravity-codex-collab-windows.zip，核对仓库 README 给出的 SHA-256，在独立的本地非同步目录解压。阅读 deploy.py、规则片段与 Skill，检查依赖和 ChatGPT 登录。允许在本机按安装器计划备份并追加协作规则、安装共享技能和配置 Sidecar。已有同名配置时先说明冲突，保留原件。依次执行预检、--install、--verify，核对 Automations 的启用状态。仅使用合成示例预检，不启动在线模型或真实定时器。需要登录时由我操作。报告实际安装位置、模型、档位、测试结果以及仍未验证的功能。

</details>

## 日常使用

**模型和强度**　新单默认 `-Model auto`。根据签名 CLI 的可见目录、稳定旗舰标识和数字版本选型。目录可能滞后，也没有统一的性能排名。需要可复现的实验时，明确指定模型 ID 和档位。断点沿用原单选择。若型号不可用、档位不受支持或选型有歧义，调度器停止并说明。

| 优先级 | 如何指定 |
| --- | --- |
| 用户明确指定 | `-Model` 和 `-Effort`。例如 `-Effort xhigh` |
| Antigravity 建议 | `-SuggestedEffort` 可用 low、medium、high、xhigh、max |
| 未指定 | 默认 high |
| 特殊模式 | Ultra 或 Persistent 必须由用户当次点名，通过 `-UserNamedMode` 请求，受防递归策略、模型能力和超时约束 |

**实施工单**　先检查分支和工作树，使用独立任务分支。为每个问题创建唯一工单 ID，列出上下文、可写文件和验收标准。将工单存放在工作树外。调度端收到 `received` 后仍需独立复跑测试、审查意外改动并完成 Git 交付。[调用参数](windows/codex-research-collab/references/delegation.md) · [只读工单](windows/codex-research-collab/templates/review.json) · [实施模板](windows/codex-research-collab/templates/implement.json)

**研究协作**　可以先把问题、证据和验收口径写成 [研究摘要](windows/codex-research-collab/templates/CONTEXT_BRIEF.md)，再用 [设计提纲](windows/codex-research-collab/templates/design-spec.md) 固定假设，交付时保留 [实验结果](windows/codex-research-collab/templates/experiment-summary.md) 和 [设计差异](windows/codex-research-collab/templates/DESIGN_DELTA.md)。

## 套餐与断点恢复

1. 正式派单前只读核验适用的套餐窗口。已授权且通过隐私检查的工单可以用 `-CheckUsage` 单独查量。只在可验证的套餐余量内启动。已知收费、额度不足或无法确认时停单。工具不自动兑换重置卡、充值或改用付费 API。
2. 预检无法预留额度。并发消耗或单次请求跨限时，服务端仍可能抵扣付费余额。请根据自己的账户计费设置决定能否接受这一风险。
3. 确认耗尽后，Antigravity 在原会话说明断点、独立工作和挂起项。核心任务、指定 Codex 的任务、双模型交叉验证及其依赖一起挂起。
4. 原会话可按可信重置时间设置一次性 `schedule`。复核仍耗尽且出现更晚的可信时间时才续约。应用启动 Sidecar 和按需注册的 Windows 休眠恢复事件共用同一份断点和锁。系统不会主动唤醒电脑。
5. 到点先查状态和额度，再核对工作区、原授权、依赖、停写和重复领取。通过才继续。原会话不可达或网络未就绪时保留断点。完整处理流程见 [恢复手册](windows/codex-research-collab/references/recovery.md) 和 [一次性定时器文档](https://antigravity.google/docs/commands/schedule/)。

## 故障排查

| 表现 | 处理方法 |
| --- | --- |
| 找不到合格 CLI | 运行 `& "$HOME\.agents\skills\codex-research-collab\scripts\check-codex.ps1"`。核对 OpenAI 签名、版本和参数，检查 PATH 及 Codex 本机安装目录 |
| 找不到 Python | 用安装时的 Python 完整路径检查版本，核对 Sidecar 的 `command` 是否仍指向有效的 python.exe |
| 已有同名配置 | 先运行 `--verify` 判断是否已装好。若版本不同，比较本地规则、备份和已有 Skill，保留自定义改动 |
| 校验失败 | 重新下载并校验独立 ZIP。使用源码时保留文件字节及换行格式，避免修改 `windows/README.md` 或清单 |
| 要求 Git 根目录 | 在真实项目中选择仓库根目录。独立示例请放在所有 Git 仓库之外 |
| `usage_unknown`、`plan_unverified` 或 `ambiguous_buckets` | 核对账户类型、网络和套餐窗口。暂停派单，勿用真实推理探测余额 |
| `billing_risk` | 检查付费限制及是否配置 API 密钥或自定义服务地址，避免把值粘贴到 Issue |
| `scope_violation` | 保留现场，核对分支、索引、实际文件差异及授权范围 |
| 重开后没有通知 | 检查 Automations 启用状态、原会话是否可达、agentapi.bat 和客户端环境。只有满足恢复条件的待办才会触发通知 |

**回退**　先在原会话处理未完成的工单并取消相关预约，再停用该 Sidecar。核对安装计划，移除本次创建的 Sidecar 目录及对应 Skill 入口。若入口为 Junction，先分清链接和实体目录，保留其他技能。两份规则仅移除 `codex-research-collab:begin` 至 `codex-research-collab:end` 标记段。原文件备份位于同目录的 `*.pre-collab-*.bak`。保留安装后的其他改动。

## English quick start

1. Install the Antigravity desktop app, Git for Windows, Python 3.10+ and a signed OpenAI Codex CLI. Sign in with ChatGPT.
2. [Download the standalone Windows ZIP](https://github.com/NIFFFFO/antigravity-codex-collab/raw/refs/heads/main/antigravity-codex-collab-windows.zip). Compare its SHA-256 with the value above. Extract outside a Git repository in a local folder that is not synced to the cloud.
3. Review `deploy.py`. Run the three Python commands above in order to preview paths, install the shared skill and verify a synthetic review. The installer backs up existing global rules before appending its own sections.
4. Enable `codex-research-resume` in Antigravity **Automations** for startup checks. Try “Use codex-research-collab to preview a read-only Codex review of demo/src/metrics.py. Show the model, effort and sandbox. Stop before inference.”
5. Real jobs use online inference and can consume your plan allowance. Use sanitized workspaces. Quota checks cannot reserve capacity or guarantee zero charges. Recovery depends on the original conversation, local permissions and fresh quota checks.

**反馈**　欢迎通过 [Issues](https://github.com/NIFFFFO/antigravity-codex-collab/issues) 提交可复现的问题，请附 Windows、Python、CLI 版本、脱敏错误码和最小合成示例。请删除工单正文、私人路径、账户信息、令牌和完整日志。
