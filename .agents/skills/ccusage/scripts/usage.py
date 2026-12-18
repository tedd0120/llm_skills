import argparse
import json
import os
import shlex
import shutil
import subprocess
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from zoneinfo import ZoneInfo


ZONE = ZoneInfo("Asia/Hong_Kong")
ALIASES = {"agy": "antigravity", "factory": "droid"}
NAMES = {
    "antigravity": "AGY（Antigravity）", "droid": "Droid（Factory）",
    "claude": "Claude Code", "codex": "Codex", "gemini": "Gemini CLI",
    "opencode": "OpenCode", "copilot": "GitHub Copilot CLI", "amp": "Amp",
    "codebuff": "Codebuff", "hermes": "Hermes", "pi": "Pi", "goose": "Goose",
    "kilo": "Kilo", "kimi": "Kimi", "qwen": "Qwen", "openclaw": "OpenClaw",
    "grok": "Grok Build CLI", "zcode": "ZCode", "cline": "Cline", "dsh": "DeepSeek Harness",
}


def locate_ccusage():
    executable = shutil.which("ccusage")
    if executable:
        return executable
    npm = shutil.which("npm")
    if not npm:
        raise FileNotFoundError("未找到 ccusage 或 npm")
    cache = subprocess.check_output([npm, "config", "get", "cache"], text=True)
    filename = "ccusage.cmd" if os.name == "nt" else "ccusage"
    matches = list(Path(cache.strip()).glob(f"_npx/*/node_modules/.bin/{filename}"))
    if not matches:
        raise FileNotFoundError("请在 PATH 或 npx 缓存中提供 ccusage 20")
    return str(max(matches, key=lambda path: path.stat().st_mtime))


def display_command(command):
    if os.name == "nt":
        executable = command[0].replace("'", "''")
        return f"& '{executable}' " + " ".join(command[1:])
    return shlex.join(command)


def abbreviated(tokens):
    if tokens < 10_000:
        return f"{tokens:,}"
    unit, label = (100_000_000, "亿") if tokens >= 100_000_000 else (10_000, "万")
    value = (Decimal(tokens) / unit).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return f"{value:,.2f} {label}"


def usage_table(provider, report, today):
    daily = [(date.fromisoformat(row["date"]), row["totalTokens"]) for row in report["daily"]]
    total = report["totals"]["totalTokens"]
    if sum(tokens for _, tokens in daily) != total:
        raise ValueError(f"{provider} 每日用量之和与 ccusage 总量不一致")
    lines = [f"### {NAMES[provider]}", "", "| 统计周期 | Token 用量 | 折合 |", "|---|---:|---:|"]
    for days in (7, 30):
        start = today - timedelta(days=days - 1)
        amount = sum(tokens for day, tokens in daily if start <= day <= today)
        lines.append(f"| 近 {days} 天 | {amount:,} | {abbreviated(amount)} |")
    lines.append(f"| **全部历史** | **{total:,}** | **{abbreviated(total)}** |")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="按供应商查询本机 Token 用量")
    parser.add_argument("providers", nargs="+", type=str.lower, choices=[*NAMES, *ALIASES])
    args = parser.parse_args()
    providers = dict.fromkeys(ALIASES.get(name, name) for name in args.providers)
    executable = locate_ccusage()
    now = datetime.now(ZONE)
    commands, tables = [], []
    for provider in providers:
        command = [executable, provider, "daily", "-j", "-O", "--no-cost",
                   "-z", ZONE.key, "--until", now.date().isoformat()]
        raw = subprocess.check_output(command, env={**os.environ, "DO_NOT_TRACK": "1"})
        commands.append(f"`{display_command(command)}`")
        tables.append(usage_table(provider, json.loads(raw), now.date()))
    print(f"查询时间 {now:%Y-%m-%d %H:%M:%S}（香港时间）\n")
    print("本次查询使用了 " + "、".join(commands) + "。\n")
    print("\n\n".join(tables))


if __name__ == "__main__":
    main()
