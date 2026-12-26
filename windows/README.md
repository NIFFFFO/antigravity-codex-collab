# Antigravity × Codex 协作工具 · Windows v1.1.0 RC3

在 Antigravity 里把代码审查、研究分析或指定文件的修改交给 Codex。也可以在 Codex 里请 Gemini 独立复核一段脱敏文本。两端各用自己的登录账号。普通任务默认独立完成，开关只控制派单权限。社区项目，与 Google、OpenAI 无官方隶属关系。

## 从哪里开始

解压到本机非同步目录。双击 `preview.cmd` 可单独试用界面，预览写入 %LOCALAPPDATA%\CollabPanelPreview，不会改动正式设置。双击 `setup.cmd`，首次使用选 **1** 看计划，选 **2** 安装，已安装未改动的 v1.0.0 选 **3** 升级。安装后重开客户端，双击桌面「AI 协作开关」。首次安装默认独立模式，不会自动开始推理。

| 面板模式 | 从 Antigravity 发起 | 从 Codex 发起 |
| --- | --- | --- |
| 独立使用 | 关闭 | 关闭 |
| Antigravity 主导 | Codex 审查、研究或按清单修改 | 关闭 |
| Codex 主导 | 关闭 | Gemini 只读文本审查 |
| 双向协作 | 可用 | 可用 |

模式点击立即生效，模型需点「保存模型设置」。开关按 Windows 用户生效，关闭后拦截新派单和正向自动恢复，不终止已运行的进程，不撤销客户端已有提醒。受委派执行端不能再次派单。

## 安装条件

- Windows、本地 NTFS 目录、Windows PowerShell 5.1、[Git for Windows](https://git-scm.com/downloads/win)、[Python 3.10+](https://www.python.org/downloads/windows/)，包含 pythonw 和 Tk。仅使用标准库。菜单要求 python.exe 在 PATH 中，也可以直接用完整解释器路径运行下方命令。
- 正向需要 [Antigravity](https://antigravity.google/) 和已用 ChatGPT 登录的 [Codex CLI](https://learn.chatgpt.com/docs/cli)。检查 OpenAI 签名、版本至少 0.177.1 和三个必要的 exec 参数。会搜索本地安装目录、PATH 和 Codex Windows 应用。
- 反向另需 [Antigravity CLI](https://antigravity.google/docs/install/) 和个人 Google 登录。使用 Google LLC 有效签名的 agy.exe。依次检查本机协作目录下的 bidirectional、用户 .local/bin 和 PATH。缺少反向 CLI 不影响正向使用。安装器不下载第三方程序、不代为登录、不更改系统 PATH。
- 「检查环境」仅检查两端 CLI 签名及基本参数，不验证账号额度或所选模型的可用性。

## 安装、升级和回退

在解压目录打开 PowerShell。按需要选择一条命令，不要依次执行全部命令。

```powershell
python.exe -I -B -S -X utf8 .\deploy.py                 # 只看首次安装计划
python.exe -I -B -S -X utf8 .\deploy.py --install       # 首次安装
python.exe -I -B -S -X utf8 .\deploy.py --upgrade       # 原版 1.0.0 → 1.1.0
python.exe -I -B -S -X utf8 .\deploy.py --verify-files  # 只核对安装文件、链接和规则
python.exe -I -B -S -X utf8 .\deploy.py --verify        # 另查 Codex 登录和合成示例预检
python.exe -I -B -S -X utf8 .\deploy.py --rollback      # 仅回退本安装器完成的升级
```

- 先关掉正在工作的两端、处理未结工单，已有开关时切到独立模式。升级校验旧版技能清单、规则标记和 Sidecar，不覆盖定制版、同名快捷方式或额外文件。规则段前后的个人内容保留。原安装的 Python 路径必须仍有效。升级后如改过技能或协作规则，回退也会停止。回退后 v1.0.0 没有面板开关，重新按原版协作规则工作。
- 安装位置默认为 `%LOCALAPPDATA%\AgentSkills`，首次安装可用 `--skills-root` 指定技能父目录。共享入口为 `~/.agents/skills/codex-research-collab` 和 `~/.gemini/config/skills/codex-research-collab`。会在 `~/.codex/AGENTS.md`、`~/.gemini/GEMINI.md` 中维护带注释标记的协作段。
- 规则备份在 `%LOCALAPPDATA%\CodexResearchCollab\backups`，升级前技能保留在安装目录旁的 `codex-research-collab.backup-v1.0.0`。面板设置、断点和额度检查记录只存本机。首次安装没有旧版本可回退。手工卸载前先停用自动化并处理待办，只移除本工具安装的入口、技能、Sidecar 和两端规则标记段，保留个人改动。
- 安装器写入 `~/.gemini/config/sidecars/codex-research-resume/sidecar.json`。需要启动时检查待办，可在 Antigravity 的 Automations 中自行启用「科研协作断点检查」。这不是手动派单的前提。

## 使用示例

**在 Antigravity 中先预检**

> 这次请与 Codex 协作，检查示例 src/metrics.py 对空输入的处理。只做只读预检，报告模型、推理强度和技能候选，不启动在线推理。

预检应返回 `status=preview`、`worker_started=false` 和 `billing=not_checked`。正式派单需明确授权和完成隐私检查。

**在 Codex 中请求独立审查**

> 这次请让 Gemini 只读复核下面这段脱敏代码，找出边界条件。你再验证它的建议，不修改文件。

反向支持直接传入文字，也支持 `--mode review`（代码审查）和 `--mode research`（研究分析）两种只读工单。只传经授权的脱敏文本，总计最多 64 KiB。工单的 `context` 列出的文件会按完整 UTF-8 正文发送，勿列入敏感材料。`allow` 必须为空，不接受反向技能委派。仅需部分内容时直接用文本输入。

在解压目录运行下面的命令仅预检示例，不发送文件正文。

```powershell
python.exe -I -B -S -X utf8 .\codex-research-collab\scripts\ask_antigravity.py --mode review --project .\demo --task .\codex-research-collab\templates\review.json
```

使用严格工具权限和单次会话参数，禁用额外 AI Credits，不进行反向自动续跑。没有有效签名、缺少登录、模型不在目录或额度数据不明时停止。收到的建议需由主会话核实。

## 模型和技能

- 新工单默认 Codex `auto` / `medium`，Gemini `gemini-4-neon-high`。两行分别选择模型和推理强度。Codex 模型来自本机缓存或内置候选，支持手动输入。Antigravity 可选 gemini-4-neon、gemini-helium 或填写不含强度后缀的模型名，强度单独选择，保存时自动组合。候选项不是账号可用性证明。反向要求所选型号属于已识别的 Gemini 共用额度组，无法确认时停止。明确点名的 Codex 参数优先，断点沿用原单。面板不改变两个客户端的独立聊天设置。
- 正向自动匹配本机 `~/.agents/skills` 和 `~/.codex/skills` 中的普通技能目录。可在目标中点名 `$python-ml-workflow`，或设置工单字段 `"skills": ["python-ml-workflow"]`。不自动信任单个技能的外部目录链接、重名技能、协作工具自身或带隐式禁用标志的技能。手动点名会附上对应技能文档，发出前需检查其中的隐私和授权。候选不代表模型确实使用了技能。技能不能解锁插件、网络或脚本执行。
- 在线调用会把工单或审查材料交给相应提供方。预检不预留额度，其他会话并发使用仍可能跨限。不要传入敏感数据。正向写入清单靠指令和差异审计约束，无法保证操作系统级逐文件隔离，请用独立工作树和干净的任务分支。反向严格工具策略也不能代替对本机 CLI 配置与上下文的审查。

详见 [协作规则](codex-research-collab/SKILL.md)、[工单参数](codex-research-collab/references/delegation.md)、[权限](codex-research-collab/references/permissions.md) 和 [断点恢复](codex-research-collab/references/recovery.md)。

## English quick start

Extract locally on Windows. Run `setup.cmd`, choose 1 to preview, 2 for a fresh install, or 3 to upgrade an unmodified v1.0.0. Restart your clients. Open the desktop switch and select the allowed direction. Each task still needs explicit authorization. Codex can perform scoped work. Gemini receives a text-only review request. The installer does not include either vendor's CLI or sign in for you.


## RC3 上下文控制

对自包含的只读问题，在目标或验收条件中写明“禁止调用任何工具”或“no tools”。当 context 和 allow 均为空且未点名技能时，Codex 跳过技能索引并关闭 shell，使用精简任务指令。涉及文件、写入或点名技能的工单保留原工作流程。Gemini 使用工作区内独立文本审查配置，需要支持 --agent 和自定义组件的 Antigravity CLI。若无法加载配置，停止并报告，不自动发起第二次请求。CLI 的 usage 字段用于观察单次调用开销，不代表最终账单。
