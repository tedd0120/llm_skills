---
name: subagent-task-runner
description: 按实现计划串行派发内置 subagent 执行任务；默认由主窗口 Agent 担任监督者与审查者，执行者 subagent 默认继承主 Agent 模型与参数，每任务后审查，全部完成后整体审查。
---

# Subagent Task Runner

按实现计划串行派发内置 subagent 执行任务（实现 → 审查 → 至多一轮修复复审），全部完成后做一次整体审查与统一修复。

## 默认策略与职责边界

跳过开场确认，直接按以下默认策略执行；仅当用户指令明确指定覆盖项时变更并写入账本：

- **分支与模型**：默认在当前分支工作；派生 subagent 默认继承主 Agent 模型与参数（`inherit`）。任务实际复杂度超出预期时，经用户确认后再为该任务升级模型。
- **职责隔离**：主窗口 Agent（controller）担任监督者与审查者，严禁直接修改业务代码；所有实现与修复均派发执行者 subagent 完成。执行者使用完整工具集，不得自行派生子 agent。
- **审查模式**：默认关闭独立审查 subagent，由主窗口 Agent 直接用只读 `git diff` / `git log` 对照 `brief`、`report` 完成审查，无需生成 `review-package`。仅当用户明确要求独立审查时，生成 `review-package` 并派发只读审查 subagent（仅允许读文件与只读 Git 查询）。
- **自主推进与停顿条件**：任务间不停下来询问。仅在不可逆操作、安全敏感操作、影响共享状态的副作用（`push` / `merge` / `publish`）或计划彻底无法前进时停下。遇歧义与冲突自主裁决，在账本记录 `Ruling: <决定> — <原因> — <判断错误的代价>`。
- **文件传递**：`brief`、`report` 及按需生成的 `review-package` 均通过文件路径传递。

## 脚本调用

`scripts/workspace`、`scripts/task-brief`、`scripts/review-package` 为 Bash 脚本。准备阶段先解析 `bash` 路径并全程复用：POSIX 用 `command -v bash`；PowerShell 先查 `Get-Command bash.exe`，缺失时依次检查 `git.exe` 所在 Git for Windows 根目录下的 `bin\bash.exe`、`usr\bin\bash.exe`，以及 `%ProgramFiles%\Git\bin\bash.exe`、`%LOCALAPPDATA%\Programs\Git\bin\bash.exe`。

## 准备

1. 按默认或用户指定的分支策略就位。
2. 运行 `scripts/workspace PLAN_FILE` 解析工作目录（`plan.md` → 同级 `runner/`；其他文件 → `<repo-root>/.task-runner/<plan-basename>/`；仓库指引另有规定时从其规定）。
3. 检查 `<workspace>/progress.md`：首行匹配当前计划且已有 `Task <N>: complete` 时跳过已完成任务；否则新建账本（首行 `# Ledger — plan: <plan file path>`），记录生效模型、审查模式与各任务 todo。
4. 通读计划及引用的 spec（spec 为权威依据），扫描任务间共享文件、接口矛盾与全局约束冲突，将冲突表写入账本并先行裁决。

## 任务循环

同质小任务可合并为一个执行者派发；其余任务按序串行执行：

1. **派发实现者**：记录 `BASE = git rev-parse HEAD`，运行 `scripts/task-brief PLAN_FILE N` 生成 brief，按 [references/implementer.md](references/implementer.md) 派发执行者（传入任务背景、brief 路径、前置决定与裁决、report 路径），记录其 agent ID。
2. **处理报告**：
   - `DONE` → 进入审查。
   - `DONE_WITH_CONCERNS` → 正确性/范围问题先处理，观察性问题记录后进入审查。
   - `NEEDS_CONTEXT` / `BLOCKED` → 补充信息、拆解或裁决后恢复/重派；需换强模型时先征得用户确认。
3. **审查任务（评审1）**：按 [references/reviewer.md](references/reviewer.md) 判定 **Spec Compliance** 与 **Code Quality**。
   - 默认模式：主窗口直接运行 `git log --oneline BASE..HEAD`、`git diff --stat BASE..HEAD`、`git diff -U10 BASE..HEAD` 审查，不预设免检项，仅对存在具体疑问的环节补跑针对性测试；若存在 ⚠️ 无法从 diff 验证的条目，由主窗口补充核查仓库文件或测试。
   - 独立审查模式：运行 `scripts/review-package PLAN_FILE BASE HEAD`，派发审查 subagent。
4. **修复与复审（执行2 → 评审2）**：仅当 Spec ❌ 或存在 Critical / Important findings 时触发，每阶段至多一轮。记录 `FIX_BASE = git rev-parse HEAD`，恢复原实现者（或携带 `brief`、`report`、findings 派新实现者）修复。返回后按 [references/re-reviewer.md](references/re-reviewer.md) 只验证 findings 是否解决及 `FIX_BASE..HEAD` 有无新问题（默认主窗口直看 `git diff`；独立审查模式生成 `review-package` 并派复审 subagent）。Minor findings 记入账本留待最终阶段。
5. **收尾推进**：评审通过记 `Task <N>: complete (commits <base7>..<head7>, review clean)`；评审2 仍未通过则强制推进，将未解决 findings 逐条记入账本并标为 `carry-to-final`，附 `Ruling:` 说明。

## 最终审查与收尾

1. **整体审查**：取 `MERGE_BASE = git merge-base main HEAD`（按实际主分支调整），按上述审查模式检查 `MERGE_BASE..HEAD` 全量提交及账本中所有 Minor 与 `carry-to-final` 条目。
2. **统一修复与复审**：若存在 findings 或遗留条目，记录 `FIX_BASE = git rev-parse HEAD`，派 **一个** 执行者 subagent 统一修复全部条目，完成后做最终限定复审。仍未解决的条目逐条裁决写入账本。
3. **交付收尾**：在最终回复中列出账本全部 `Ruling:` 裁决（附判断错误的代价）与当前分支状态，由用户决定后续合并方式；按仓库指引移出留存材料或执行 `rm -rf <workspace>` 清理本计划工作目录。
