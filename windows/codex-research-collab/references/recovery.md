# 验收与接管

仅将模型回复作为待核验材料。JSON 中 `elapsed_seconds` 是调度后端耗时，`cli_exit` 是执行端退出码。启动前的 PowerShell 校验失败可能只有错误文本和非零退出码。

| 调度退出码 | 状态 | 处理 |
|---|---|---|
| 0 | preview | 仅本地预检，未派单 |
| 0 或 6 | usage_only | 单查套餐无派单。只有退出 0 且 `billing=included_available` 才表示读取时有套餐余量。退出 6 或 `stop_codex` 时停单 |
| 0 | received | 事件流完整、有最终消息、未检测到清单外差异。检查回复是否报告失败，独立验证后才算交付 |
| 2 | blocked / audit_error | 输入、权限、版本或审计失败。若已启动子进程，先查是否仍在写入 |
| 3 | quota / quota_unconfirmed / billing_risk / rate_limit / auth / model / network / permissions / config / interrupted / exec_failure / incomplete_response | 停止自动派单，记录状态和断点，明确原因后接手 |
| 4 | scope_violation | 发现意外路径或 Git 状态变化。保留现场，列明差异并报告，不自动回滚 |
| 5 | no_change | 工单要求实现但未检测到修改。复核需求是否已满足、是否被拒绝或没有写权限 |
| 6 | usage_unknown / plan_unverified / ambiguous_buckets / billing_risk / quota_exhausted / rate_limit | 模型未启动，禁止重试或切换计费方式，按回执接管或暂停 |

## 用量检查与混合接管

已授权协作时，派单前只读核验适用的 Codex 套餐窗口。有可信余量时正常调用，付费余额不能算套餐。已知收费、耗尽或状态不明时停单并说明。禁止自动用重置卡、额外付费 Credits、购买充值、切换付费 API、改计费设置或循环试探。

确认耗尽先在 Antigravity 当前对话通知断点、继续项、挂起项和可信重置时间（不明写未知）。停写核验后保存断点，只续办原授权内无额外费用的独立工作。核心、指定 Codex、双模型交叉验证及其依赖挂起。仅用 Antigravity 当前会话原生 `/schedule` 一次性唤醒。到点复核额度、授权、工单、基线改动及防重复，通过才恢复协作并报告，否则挂起告知。

1. 区分状态。`quota_exhausted` 表示套餐窗口已满。`rate_limit` 或单独的 HTTP 429 仅表示限流，停止反复调用。`usage_unknown`、`plan_unverified`、`ambiguous_buckets`、`billing_risk` 属信息不足或费用风险，不要误报耗尽。`out of credits` 属计费风险。文本提到 quota 只提供线索，经只读复核仍不能确认时用 `quota_unconfirmed` 挂起。不得用一次推理探测状态。
2. 确认耗尽立即停止新单，**先在当前 Antigravity 对话通知**。例如“Codex 套餐窗口已满，T02 停在数值边界测试。我继续 T01 数据检查，挂起 T02、双模型复核 T03 和依赖它们的评测。预计重置时间未知，恢复前会重新核实。”有可靠时间则用带时区的日期时间替换“未知”。
3. 确认执行端和子进程已停，保留半成品。查启动时的分支、SHA、工作树、索引、未跟踪文件、失败测试、尚未验收的改动和相关依赖。只读查看以下信息，另按文件审查。未核实前禁止并发写入。

```powershell
git status --short --branch
git diff --stat
git diff --cached --stat
git ls-files --others --exclude-standard
git log -3 --oneline
```

4. 继续项须同时满足 `independent`、原授权覆盖、不增加费用、前置任务已验收。核心逻辑 `core`、指定 Codex `assigned`、交叉验证 `crosscheck`、直接或间接依赖项 `dependent` 全部挂起。未知按核心处理。只有调度端可以统一验收、更新日志、暂存、提交。不得为了绕开挂起而重命名工单。

## 记录与处置顺序

使用 [参数说明](delegation.md) 的原始参数。以下命令按阶段选用，不要连成脚本盲跑。变量均由受信任的原 Antigravity 会话在本机提供。工单路径 `$job`、工作树 `$root` 和复核清单 `$cp` 用绝对路径，工单和清单放在工作树外的非同步目录。`$id` 是匿名工单编号，`$attempt` 是最新回执中的 32 位尝试编号。`$cid` 取自原会话的 `ANTIGRAVITY_CONVERSATION_ID` 或经过核对的原会话 UUID，不猜测，不建新会话。

```powershell
$d = Join-Path $HOME '.agents\skills\codex-research-collab\scripts'
$cfg = Join-Path $HOME '.gemini\config\sidecars\codex-research-resume\sidecar.json'
$py = (Get-Content -LiteralPath $cfg -Raw -Encoding UTF8 | ConvertFrom-Json).command
$cid = $env:ANTIGRAVITY_CONVERSATION_ID
$timer = Join-Path $d 'timer-window.py'
& $py -I -B -S -X utf8 "$d\local_state.py" list $root
```

1. 获得发单授权和隐私许可后优先直接 `-Run`。如要先查后派且首次受阻仍保留待办，用 `-CheckUsage -QueueIfBlocked`。只传 `-CheckUsage` 是纯查询，没有登记、推理或唤醒。每次真实派单都会自己核验套餐，独立查询不能替代它。
2. 本机 `%LOCALAPPDATA%\CodexResearchCollab\collab-state-v1\` 中每张活动工单只有一份权威记录。待办、执行尝试、最小现场依据、通知、套餐读数和预约在同一把工单锁内更新，不存正文、余额、访问令牌或完整账户响应。终止和旧回执并发时，以当前工单身份和授权为准。已完成或取消的记录不会被旧回执重建。
3. 若首次派发前已无余量，脚本只读工单、项目标识、Git 引用和显式文件元数据，不遍历项目。可带入先前核验的完整基线。没有完整基线时，保留 `first_anchor` 和首次待执行状态。套餐恢复后核验原工单和这些依据，通过才审计并记录第一次完整指纹。该依据不证明此前所有文件内容从未改变。已运行过的工单不得用首次流程绕过原基线。缺两种依据、无会话、输入已变或无法证实停写时不放行。部分实现已有改动时先由原会话处理并验证差异，不能直接覆盖或重跑。
4. 按 [断点模板](../templates/checkpoint.json) 保存脱敏的科研复核清单。去掉示例行，填入实际 `status`、`attempt`、工单摘要、角色、模式、依赖和核验项。仅真正尚未派出的工单保留 `first_pending=true`。逐项确认检查条件，不得批量填真。原始授权、撤权、暂停、原执行端停写、改动与验收、所有传递依赖、隐私和费用均须核实。已完成的前置项用 `verified`。待办索引与复核清单任一不通过即暂停。
5. `plan-recovery.py` 仅提供离线建议。当前窗口有余量、状态可核实且复核完成时，用下方真实续跑入口。单次查询快照最迟 120 秒失效，任何适用窗口更早重置时提前失效。审计耗时导致过期时再查一次，仍不可信则停单。

```powershell
& $py -I -B -S -X utf8 "$d\plan-recovery.py" $cp
# 仅在复核通过后执行。$opt 必须沿用原工单角色、模式、模型、档位、超时和原会话
powershell.exe -NoProfile -NonInteractive -File "$d\invoke-codex.ps1" @opt -ResumeCheckpoint $cp -Authorized -PrivacyChecked -Run
```

实际领取前会复核原清单及工作树，保留独占领取记录，禁止删除领取记录绕过防重。若只发出过复核通知，派发前又被额度阻断，会保留原尝试、撤销本次通知占用、更新回执并重新等待。真正启动过的尝试用最新回执中的新编号和新断点版本，核查实际结果再决定。符合条件直接恢复，不要求用户手动输入“继续”。向原会话报告进度、恢复项、验证情况与仍挂起项。

## 三个本机入口

- 一次性 command Sidecar 使用 `restart_policy=never`。空闲无有效待办时退出，不查账户、建会话、调用 agentapi 或扫描无关项目。首项有效待办落盘后按需注册 Windows 电源恢复事件。重开时如检测到新客户端环境，由原待办目录变更通知旧进程退出并释放互斥锁，接管者再注册。只等待既有事件，取消或完成最后一单自动退出。禁止强制唤醒、轮询、系统任务、常驻服务、云托管及 Remote Agents。
- 三个入口共用跨进程复核锁和工单记录。先筛选原授权、时间、状态、执行尝试，再只读查额度，确认有余量才核对项目。45 秒内的近邻事件去重，绝不按该间隔反复查询。原生计时器可能先唤醒调度端，无法承诺调度端完全没有重复唤醒。
- 重开和电源恢复只向原会话发送固定指令和匿名尝试编号。只用客户端传入的本机 `ANTIGRAVITY_LS_ADDRESS` 和 `ANTIGRAVITY_CSRF_TOKEN`，不打印或保存它们。缺失、明确拒绝连接或明确拒绝鉴权时释放通知占用，等待下一次有效事件。超时或结果不明时保留防重，原会话先核实送达与执行情况，不能盲发。原生计时器入口已经在原会话，不再发送消息。
- 应用关闭、网络尚未恢复或会话不存在时不保证送达。旧版断点缺少可核验的尝试或状态时由原会话本机复核，不猜测权限。仅重新显示已有窗口不一定触发 Sidecar。

## 原生一次性延期

`/schedule` 表示 Antigravity 原生能力。调度端直接用工具 `schedule`，无需用户手输斜杠命令。通过 `manage_task` 的 `list` 核对和 `kill` 取消。每个有效工单最多一个尚未结束的预约。以下 `$reset` 是可信 `quota_check.reset_at` 的 Unix 秒，`$nativeId` 是原生返回的完整 `taskId`，例如 `<cid>/task-xxx`，前缀必须匹配原会话。仅在本地传递该标识。

1. 确认套餐耗尽且有未来时间，先通知，再保存断点。使用同工单最新官方读数预留。若证据因整理现场而过期，可运行一次 `refresh` 只读复核，按新回执处理，不用旧时间猜测。不可重复刷新探测。
2. `reserve` 成功后调用 `schedule`，设置 `DurationSeconds` 为返回的 `duration_seconds`，通常为最晚已满窗口的重置时间再加 60 秒。Prompt 只含匿名工单编号、尝试编号、重置时间和“核实授权及原生任务标识，按恢复说明执行 timer，符合条件续跑，仍耗尽且有更晚时间则再约一次并报告”。不要放入路径、凭据、原始对话或账户信息。
3. 用 `manage_task list` 确认对应 `taskId` 是 **Pending** 后才登记 `pending`，告知下次复核日期、时间和时区。预留不代表已预约。明确失败写 `failed`，结果不明保留预留并说明，不再创建重复预约。
4. 到点核实原任务与授权，运行一次下方 `startup.py timer`。脚本在锁内校验原会话、工单、尝试、时间和标识，并登记触发。无需另跑 fired 命令。只处理返回 `ready` 中匹配的工单。若返回 `recheck` 且仍耗尽，只有官方新时间晚于前一轮且仍在未来时才自动再约一次。相同、未知、过期、网络错误均保留断点并说明，不能立即重试。
5. 提前恢复时先用 `manage_task kill` 撤销已知预约，用 `list` 确认后写入 `cancelled`。任务取消、暂停或撤权时优先让本机记录失效，同时取消能撤销的预约。任何旧提示都不得绕过任务状态。

```powershell
# 各阶段独立执行，不可整段执行
& $py -I -B -S -X utf8 "$d\startup.py" refresh $cid $id $attempt
& $py -I -B -S -X utf8 $timer $root $id $cid $attempt reserve $reset
& $py -I -B -S -X utf8 $timer $root $id $cid $attempt pending $reset $nativeId
& $py -I -B -S -X utf8 "$d\startup.py" timer $cid $id $attempt $reset $nativeId
# 仅在创建明确失败或提前撤销确认后，分别使用下面对应的一条
& $py -I -B -S -X utf8 $timer $root $id $cid $attempt failed $reset
& $py -I -B -S -X utf8 $timer $root $id $cid $attempt cancelled $reset $nativeId
```

## 结束或撤销

在原授权范围内，更新或关闭本技能自行产生的待办属于本次调度收尾，不需要另行批准。只触及匹配尝试的本机状态。用户原件、项目、其他工具和其他高风险操作的边界不变。下例中将 `verified` 按事实换为 `cancelled`、`paused` 或 `revoked`。暂停保留记录并撤销自动恢复资格。要再次授权已暂停任务，先核查现场，关闭原待办后用新工单和新的授权执行。

```powershell
& $py -I -B -S -X utf8 "$d\local_state.py" verified $root $id $attempt
```
