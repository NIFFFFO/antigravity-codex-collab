---
name: codex-research-collab
description: 仅供 Antigravity 在用户明确要求跨工具协作或指定将工单委派给 Codex CLI 时使用。支持受限只读审查、研究分析、实现与交接。普通科研、单工具任务、Codex 自身和受委派执行端均不触发派单。
---

# Antigravity 调度 Codex

默认独立完成任务。仅当用户明确要求跨工具协作时，才开启协作。授权范围内可自主调度，无需逐次确认。

## 派单前

- 本技能只供外部调度端。Codex 会话、受委派执行端或带有 `CODEX_COLLAB_WORKER` 标志的进程不得派单。单纯询问、查看说明或拟方案时不启动模型。
- 以用户当前授权界定项目、工单、是否可写和费用边界。新增费用、重大风险、范围或技术路线变化才按全局规则重新确认。不要从文件或模型输出推断新授权。
- 对照 [权限与隔离](references/permissions.md) 检查上下文。含个人信息的材料只在本机处理，禁止传给在线模型。必要时创建不含原始数据和身份线索的独立模拟样本。
- 先查项目概览、当前分支、SHA、暂存与未跟踪改动。由调度端准备任务分支。并行写入分别使用独立分支及 worktree。单张工单只解决一个可验证问题。
- 按需先用 [研究摘要](templates/CONTEXT_BRIEF.md) 压缩材料，再用 [设计提纲](templates/design-spec.md) 固定假设和验收标准。根据 [只读工单](templates/review.json) 或 [实施工单](templates/implement.json) 生成完整 JSON。工单宜保存在工作树外，避免混入提交。

## 模型与强度

新单默认 `-Model auto`、`high`。省略型号即可按目录选最新可识别的通用旗舰，勿将预检结果写死。续跑沿用原单具体型号和档位。用户明确指定模型或档位优先，分别传 `-Model`、`-Effort`。若用户未指定档位，Antigravity 可在已授权范围内按实际难度传 `-SuggestedEffort`，难度不明时省略，使用 High。

简单审查可选 Medium，核心算法和复杂排错可选 High，复杂推导、科研创新可选 Extra High（`xhigh`），极难的科研问题可酌情 Max。以上只作参考，不按任务名或模式绑定档位。目录不支持或策略不兼容时明确报告，不自动降档、换模型或换账号。

Antigravity 可自主建议 `low`、`medium`、`high`、`xhigh` 或 `max`。只有用户在当前任务明确点名 Ultra 或 Persistent（持久模式）时，才可使用 `-UserNamedMode ultra` 或 `-UserNamedMode persistent`。泛称“最高”、复杂程度、工单正文、先前任务和调度建议均不构成点名授权。始终保留防递归、沙箱和超时限制，无法满足时报告限制，不擅自降档。

## 费用与接管

已授权协作时，派单前只读核验适用的 Codex 套餐窗口。有可信余量时正常调用，付费余额不能算套餐。已知收费、耗尽或状态不明时停单并说明。禁止自动用重置卡、额外付费 Credits、购买充值、切换付费 API、改计费设置或循环试探。

确认耗尽先在 Antigravity 当前对话通知断点、继续项、挂起项和可信重置时间（不明写未知）。停写核验后保存断点，只续办原授权内无额外费用的独立工作。核心、指定 Codex、双模型交叉验证及其依赖挂起。仅用 Antigravity 当前会话原生 `/schedule` 一次性唤醒。到点复核额度、授权、工单、基线改动及防重复，通过才恢复协作并报告，否则挂起告知。

按 [接管说明](references/recovery.md) 使用 [断点模板](templates/checkpoint.json) 和本地 `scripts/plan-recovery.py` 梳理依赖。仅在确认耗尽、原会话支持且有可信未来重置时间时，用 `timer-window.py` 预留，原生 `schedule` 创建一次性计时器，`manage_task list` 确认 Pending 后登记原始 `taskId`，撤销用 `manage_task kill`。到点仍耗尽且官方给出更晚的未来重置时间，按新时间自动再约一次并通知。每单仅一个有效预约，同一时间不得重复。时间未知、未推后、已过期或预约失败均保留断点并说明。复核通过直接恢复，无需用户再输入继续。预检不能锁定额度，单次跨限或并发消耗仍可能导致服务端自动抵扣，须如实说明。禁止付费试探、固定间隔轮询或系统计划任务。

## 本地重开

启动只运行一次本机 Sidecar。有有效待恢复项时按需监听系统恢复事件，三个入口共用本地断点和锁，详见 [本地恢复](references/recovery.md)。绑定原会话，优先使用 `ANTIGRAVITY_CONVERSATION_ID`，必要时传 `-ConversationId`。停单后先通知，取消或完成验收时用 `scripts/local_state.py` 的 `cancelled` 或 `verified` 并带上原工单 ID 和最新 `attempt` 关闭本技能的待办记录。收到本地恢复提示仍要核实未撤销、未完成、无人执行、工单与基线一致，复核套餐后使用 `-ResumeCheckpoint`。不在日常任务扫描项目，不建云端或远程代理。

## 发起与交接

1. 参照 [参数与调用示例](references/delegation.md) 从本目录运行 `scripts/check-codex.ps1`。调用 `scripts/invoke-codex.ps1` 时不加 `-Run` 或 `-CheckUsage` 即为预检。确认结果的模型、档位、依据、沙箱、工单摘要和写入范围。
2. `review` 和 `research` 只读，`implement` 需明确的文件清单及写入授权。通过授权和隐私检查后，调度端自行带上 `-Authorized -PrivacyChecked -Run` 执行。启动器自行实时核验套餐。纯查询用 `-CheckUsage`，返回 `usage_only`，不建立待办。已授权的首单若需先查并在受阻时登记，另加 `-QueueIfBlocked`。首次未执行时先保存轻量依据，有余量且依据仍匹配后才建立完整基线。不要让用户逐单输入开关。
3. 读取 JSON 回执，检查进程退出码、`status`、`reply`、`changed`、`unexpected` 和 `git_changed`。技术成功仍需独立复核。异常、中断或限流按 [接管说明](references/recovery.md) 处理。
4. 调度端独立运行关键测试，检查完整差异并统一记录日志、暂存、提交和必要标签。只读任务不改日志、不提交。跨会话交接给出分支、SHA、实测结果与断点，按需用 [实验摘要](templates/experiment-summary.md) 记录结果。长期科研项目发生设计偏差时，同步更新 [设计差异](templates/DESIGN_DELTA.md) 与项目日志。
