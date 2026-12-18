---
name: ccusage
description: 用 ccusage 查询用户指定的一个或多个供应商（如 AGY、Droid、Codex、Claude Code）的本机 Token 用量。按供应商合并各端和全部模型，分别展示近 7 天、近 30 天和全部历史，附查询时间和实际命令。
---

# 查询 Token 用量

将供应商名称对应到 ccusage 的客户端子命令。按用户指定的顺序查询，仅展示点名的供应商。用户未指定供应商时，询问要查询哪些供应商。

- `agy` 和 `antigravity` 对应 Antigravity，包含桌面端和 CLI。
- `droid` 和 `factory` 对应 Droid，包含各端使用的全部模型。
- Claude Code、Gemini CLI、GitHub Copilot CLI 分别使用 `claude`、`gemini`、`copilot`。其他客户端使用 ccusage 子命令名。

每次调用都运行本技能目录下的 [scripts/usage.py](scripts/usage.py)。需要 Python 3.10+、香港时区数据和本机可用的 ccusage 20（支持 PATH 和 npm 的 npx 缓存）。

例如，收到 `$ccusage agy droid` 时，从项目根目录执行

```powershell
python .agents/skills/ccusage/scripts/usage.py agy droid
```

将脚本输出的 Markdown 原样回复。首行显示香港查询时间，下一句列出实际查询命令。每个供应商独立一张表，依次展示近 7 天、近 30 天和全部历史。统计包含当天，以本机 ccusage 识别的 `totalTokens` 为准，已含缓存。保留默认数据目录，避免将查询范围限制到单个端。

若 ccusage 在标准错误中提示重复计数或记录缺失，在对应表格下方用一句话说明影响。查询失败时说明失败的命令和原因。仅在查询成功且对应时段没有记录时显示零。
