# Antigravity 调用 Codex CLI

## 协作规则

| 场景 | 执行规则 |
| --- | --- |
| 启动协作 | 两端默认独立工作。用户明确要求跨工具协作后，Antigravity 才按授权调度，无需逐单确认。 |
| 模型 | 新工单默认 `-Model auto`，按签名 CLI 的可见目录选择可识别的最新稳定通用旗舰。明确点名优先。续跑沿用原模型和档位。目录有歧义或不支持所需档位时停单，保留原配置。 |
| 推理强度 | 用户明确指定优先，Antigravity 在授权范围内的建议次之，默认 High。常规范围为 Low、Medium、High、Extra High（`xhigh`）、Max。Ultra 和 Persistent 需要用户对本次任务明确点名。 |
| 执行边界 | `review`、`research` 只读。`implement` 仅允许写授权清单中的文件。个人信息、凭据和敏感材料限本机，在线工单只使用经隐私检查的内容。Codex 只接单，Antigravity 统一复核差异、测试和 Git 交付。 |
| 套餐保护 | 只用实时核实的套餐余量。额度耗尽、状态不明或已知收费时停单。禁止自动使用重置卡、付费 Credits、充值、购买或切换付费 API。预检无法预留额度，并发和单次请求跨限仍存在服务端自动抵扣风险。 |
| 额度耗尽 | 先在原会话报告断点、继续项、挂起项和可信重置时间。Antigravity 可继续授权内的独立工作，核心、指定 Codex、双模型复核和相关依赖挂起。 |
| 本机恢复 | 原会话使用一次性 `schedule`。复核时仍耗尽且有更晚的可信重置时间，可按新时间再约一次。客户端启动用 Sidecar，休眠恢复用有待办时才注册的 Windows 电源事件，三个入口共用本机断点和执行锁。核实额度、授权、基线、依赖、原进程停写和防重后才恢复。无固定轮询、系统计划任务或云端托管。 |

## 在另一台 Windows 电脑部署

1. 安装 Antigravity 桌面客户端、Python 3.10+、Git 和 OpenAI 签名的 Codex CLI。当前启动器要求 CLI 至少 0.177.1，且支持 `exec --no-subagents --ephemeral --json`。在新机用 ChatGPT 账户登录 Codex。签名与版本合格的 CLI 可位于 Codex 本地安装目录或 PATH。 [Codex CLI 官方安装和登录说明](https://learn.chatgpt.com/docs/cli)
2. 把 ZIP 拷到新机的非同步目录并解压。在解压后的部署目录打开 PowerShell，用同一个本机 Python 执行以下三条命令。默认命令只输出路径和备份计划。`--install` 写入技能、两端最小规则和 Sidecar 配置。配置会使用实际 Python 路径。
3. 在 Antigravity 的 **Automations** 中启用「科研协作断点检查」，再在方便时重开客户端。首次启动无待办时，Sidecar 一次检查后退出。未启用 Sidecar 时可正常手动派单，客户端重新启动时的自动断点检查依赖它。 [Antigravity Sidecar 文档](https://antigravity.google/docs/sidecars/)
4. 新开 Antigravity 会话，让它对部署包内的合成示例运行只读预检。输出应显示 `status=preview`、`model_source=auto`、`effort=high`、`billing=not_checked`、`worker_started=false`。以下 `--verify` 已通过同一个入口执行这项预检，也会核对 CLI 签名与 ChatGPT 登录。

```powershell
python.exe -I -B -S -X utf8 .\deploy.py
python.exe -I -B -S -X utf8 .\deploy.py --install
python.exe -I -B -S -X utf8 .\deploy.py --verify
```

若 `python.exe` 未加入 PATH，将命令开头换成 `& '新机上 Python 的完整路径'`。若新机已有统一的 Skills 存放目录，给预检与安装都加上 `--skills-root 'E:\AgentSkills'`，路径按实际修改。技能的两个客户端共享入口始终为 `~/.agents/skills/codex-research-collab`。已有 Skills Junction 时复用其目标。新建时有 `D:\AgentSkills` 则使用该目录，否则使用 `%LOCALAPPDATA%\AgentSkills`。断点统一留在 `%LOCALAPPDATA%\CodexResearchCollab\collab-state-v1`，每台电脑创建自己的新工单。

安装遇到同名 Skill、Sidecar 或已有协作规则会停止。若目标机已配置协作，请先对照包内规则片段和原机配置逐项合并。安装会备份现有 `GEMINI.md`、`AGENTS.md`，在末尾用注释标记追加协作段落。回退时先关闭 Automations 中的该 Sidecar，移除本次安装的 Sidecar、共享入口和对应技能目录。两份规则仅还原安装追加的段落，保留其后修改。已授权待办先在原会话处理。

## 首次调用

普通询问或拟方案无需派单。授权示例可以这样写。

> 这次允许 Antigravity 和 Codex 协作。请让 Codex 对合成示例做只读审查，自动选择模型，使用默认强度，只用套餐额度。派单前先给出预检回执。

`-CheckUsage` 只核对型号和套餐，不启动推理。`-Run` 会启动在线 Codex，须先完成授权和隐私核验。实际派单和恢复按随包 Skill 进行。到点唤醒后仍需验证额度恢复。 [Antigravity 一次性定时器](https://antigravity.google/docs/commands/schedule/) · [OpenAI App Server](https://learn.chatgpt.com/docs/app-server)

- [共享技能及使用入口](codex-research-collab/SKILL.md)
- [参数、工单和调用示例](codex-research-collab/references/delegation.md)
- [接管、断点和预约规则](codex-research-collab/references/recovery.md)
