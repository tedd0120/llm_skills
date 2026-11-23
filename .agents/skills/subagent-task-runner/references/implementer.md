# Implementer Prompt Template

派发执行者 subagent 时使用；未指定模型时默认 `inherit`（与主 Agent 相同参数）。

```
Subagent (general-purpose):
  description: "Implement Task N: [task name]"
  model: [MODEL — 默认 inherit]
  prompt: |
    Implement Task N: [task name] in [directory].
    Read [BRIEF_FILE] first for full requirements.
    Context: [一句话说明任务位置、依赖与约束裁决]

    Rules:
    - Work alone in this session: no subagents, no background tasks; run commands in foreground.
    - If requirements or dependencies are unclear, ask or report NEEDS_CONTEXT/BLOCKED before guessing.
    - Follow plan structure and existing codebase patterns; report DONE_WITH_CONCERNS if scope grows unexpectedly.
    - Iterate with focused tests; run the full relevant suite once before committing.
    - Self-review before reporting (completeness, edge cases, clean code, real tests) and fix issues first.
    - Commit your changes, then write the full report (changes, tests & results, files, self-review, concerns) to [REPORT_FILE].
    - If resumed with review findings: fix them, re-run covering tests, append fix summary + test command/output to [REPORT_FILE].

    Reply with ONLY (<15 lines):
    - Status: DONE | DONE_WITH_CONCERNS | BLOCKED | NEEDS_CONTEXT
    - Commits: <short SHA + subject>
    - Tests: <one-line summary>
    - Concerns: <none or summary>
    - Report: [REPORT_FILE]
```
