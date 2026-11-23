# Scoped Re-Review Checklist & Prompt Template

修复轮后用于限定复审。默认由主窗口 Agent 直接对照 `git diff FIX_BASE..HEAD` 完成复审；启用独立审查 subagent 时，按以下完整模板派发。

```
Subagent (general-purpose):
  description: "Re-review Task N fix round R"
  model: [MODEL — 默认 inherit]
  prompt: |
    Re-review fix round ([FIX_BASE_SHA]..[HEAD_SHA]) read-only. Do not mutate repo or spawn subagents.
    Read [BRIEF_FILE], appended fix report in [REPORT_FILE], and diff ([DIFF_FILE] or git diff).
    Findings to verify:
    [FINDINGS]

    Scope & Tests:
    - Verify only the listed findings and new breakage in the fix diff; list untouched-code issues under Out-of-Scope Observations (non-blocking).
    - Confirm fix report names covering tests with output; request/run focused test only on specific doubt.

    Output directly:
    ### Finding Verdicts
    **[finding]** — ADDRESSED | NOT ADDRESSED (file:line evidence)
    ### New Breakage in Fix Diff
    (Critical/Important/Minor with file:line, or "None")
    ### Out-of-Scope Observations
    (Non-blocking, or "None")
    ### Verdict
    All findings addressed, no new breakage | Findings remain open — [list]
```
