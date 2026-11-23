# Task Reviewer Checklist & Prompt Template

默认由主窗口 Agent 按下文审查标准直接对照只读 `git diff` 完成审查；启用独立审查 subagent 时，按以下完整模板派发。

```
Subagent (general-purpose):
  description: "Review Task N (spec + quality)"
  model: [MODEL — 默认 inherit]
  prompt: |
    Review Task N ([BASE_SHA]..[HEAD_SHA]) read-only. Do not mutate working tree, index, or HEAD; spawn no subagents.
    Read [BRIEF_FILE], [REPORT_FILE], and diff ([DIFF_FILE] or git diff).
    Global constraints: [GLOBAL_CONSTRAINTS]

    Rules:
    - Treat [REPORT_FILE] as unverified claims; verify against the diff.
    - Inspect outside the diff only for concrete named risks; run a focused test only on specific doubt.

    Check:
    1. Spec Compliance: Missing / Extra / Misunderstood requirements; mark items unverifiable from diff as ⚠️.
    2. Code Quality (cite file:line): separation of concerns, error handling, DRY, real test assertions & edge cases, file/interface size.

    Severity:
    - Critical: wrong behavior, security issue
    - Important: missed requirement, fragile logic, empty tests (label plan-forced defects as Important plan-mandated)
    - Minor: polish, broader coverage

    Output directly (acknowledge strengths first; no preamble/closing):
    ### Spec Compliance
    ✅/❌ + ⚠️ items
    ### Strengths
    ### Issues
    #### Critical / Important / Minor
    (file:line, issue, why, fix)
    ### Assessment
    **Task quality:** Approved | Needs fixes
    **Reasoning:** 1-2 sentences
```
