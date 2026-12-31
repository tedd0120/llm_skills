# 接入新 Agent、自定义场景与二次开发

项目版与全局版默认共用 `~/.llm-skills/local/agent-cast/config.json`，写入时使用同目录的 `.cast.lock`。成员的 `model` 和 `effort` 为所有场景提供默认值。场景设置可以覆盖成员默认值，单次调用参数优先级最高。

运行状态、日志、临时文件和自定义场景默认使用各自的状态目录。项目版使用仓库根目录的 `.local/agent-cast/`，全局版使用 `~/.llm-skills/local/agent-cast/`。

设置 `AGENT_CAST_CONFIG` 可指定配置文件，状态目录随之切换到该文件所在目录。仅设置 `LLM_SKILLS_STATE_DIR` 时，两个版本都使用其下的 `agent-cast/` 存放配置和运行状态。

## 成员是一条启动命令，不是固定模型

同一个命令行程序可以登记成多个成员。支持六种接入方式：

- `codex`：Codex 命令行。
- `claude`：Claude Code 命令行。
- `agy` 通过 `agy acp` 接入 Antigravity。已有成员只登记了 `agy` 时，脚本会自动补充 `acp` 子命令。
- `zcode`：智谱 ZCode 命令行。它不走 ACP，每次单轮执行并取回结果；模型在 ZCode 自己的设置里选。
- `openclaw`：OpenClaw 命令行。它的 ACP 需要后台常驻服务，因此改用无头单次运行命令；每次都是新一轮，不支持续聊。
- `acp`：其余支持 Agent Client Protocol 的工具或你自研的 Agent。脚本内置了轻量客户端，只要启动命令能在标准输入输出上提供 ACP 服务就能直接接入。

手动添加一个成员：

```bash
cast.py member <名字> <codex|claude|agy|zcode|openclaw|acp> [--] <启动命令…> [--model M] [--effort E] [--env-file F]
```

如果启动命令本身带有 `--model`、`--effort` 或 `--env-file` 参数，把启动命令放在 `--` 后面，避免被脚本误解析。

加完直接按需使用即可，也可以跑 `cast.py test <名字>` 试跑确认。`agents.json` 里登记了 `cast.py setup` 自动识别的清单，想让它自动认出新工具，往里加一条即可：`short` 是平时聊天时的简称，`login` 是它的登录子命令（没有可不写）。

**用同一个程序接其他模型**（例如把 Claude Code 或 OpenCode 接到国产模型或中转接口）：把需要的环境变量写进你自己保管的文件，一行一个 `KEY=VALUE`，用 `--env-file` 指过去并起一个新成员名，比如 `cast.py member claude-glm claude claude --env-file ~/.config/glm.env`。某个工具的登录态留不住时，也可以用同样的方式管理长期凭据。这个文件包含密钥，注意只保留本人可读权限。

**只读场景启用工具原生只读约束。** 只读场景下，Codex 使用 `sandbox_mode="read-only"`，Claude Code 使用 `--permission-mode plan`，ACP 会拒绝编辑与删除等非只读权限请求；只读场景无论正常结束还是异常退出，都会比对目录快照并在文件被改动时告警。可写场景则放行修改权限（Codex 使用 `workspace-write`，Claude 在 POSIX 上使用 `acceptEdits` 沙箱、Windows 使用 `bypassPermissions`）。

运行 `cast.py models <成员>` 可以查看该成员可选的模型和思考深度。

### Antigravity

用 `--to antigravity --model gemini-4-neon --effort low` 选择 Neon Low。也可以使用组合名称 `--model gemini-4-neon-low`。切换模型后，脚本根据 ACP 返回的选项校验思考深度。续聊时用 `--resume antigravity:<会话 ID>`。

AGY 使用本机已配置的 MCP 服务。对于发给客户端的授权请求，只读场景允许读取、搜索、获取、思考和列目录。AGY 把 MCP 调用归为执行操作，只读场景按服务名和工具名放行 `codegraph/codegraph_explore`。`work` 场景自动批准工具请求，优先选择单次授权。只在信任的项目中使用可写场景。

## 自定义场景

内置场景在技能的 `scenes/` 目录。自定义场景放在状态目录的 `scenes/` 子目录中。同名时优先使用自定义场景。

文件名就是场景名（小写字母、数字、连字符），格式如下：

```markdown
---
no: 6                 （可选：在引导列表里排第几）
name: 给人看的名字
say: 平时怎么触发，{who} 会替换成默认成员名，比如“让 {who} 看看这页文案”
gist: 一句话说明接下来会做什么
when: 什么时候用这个场景
access: read          （read 表示只看不改；write 表示允许改给它的目录）
exec: false           （可选：写 false 会交代它不要运行项目代码和测试，只靠阅读）
effort: high          （可选：默认思考深度）
max_rounds: 2         （可选：包含首轮在内最多几轮）
diff: true            （可选：任务没带改动内容时，自动附上未提交的改动）
prefer: codex claude  （可选：默认优先顺序，填成员名，未列出的排在后面）
task: 目标和为什么 怎样算做完 （可选：任务里需讲清的要素，空格隔开）
after: 拿到回答后的处理方式 （可选：脚本会在结果末尾提示给主助手）
---
派出去时放在任务最前面的说明：交代对方要做什么、按什么格式返回。

=== 再来一轮 ===
（可选）追问或复核时放在前面的说明。
```

只看不改、不提交、不再转派这些公共约束，脚本会根据 `access` 和 `exec` 自动拼到任务开头，场景文件里不用重复写。

比如你可以加一个只读的“审文案”场景，让另一个模型从普通读者的角度检查页面文字顺不顺口。

返回格式里要求标明“查过”还是“推测”、每个风险写清“怎么发生”、同根因问题合并成一条，是这套流程里最管用的三条约束。强模型不写也经常能做好，稍弱的模型少了这三条容易把一个小问题拆成好几条、评级偏高，自定义场景时建议保留。

## 模型和思考深度

默认不锁死模型，让各工具用自己的默认配置，模型更新改名时无需手动维护。场景里的 `effort` 只是默认建议：如果某个工具没有对应档位，会回退到它自己的默认；只有通过 `cast.py set` 明确指定的模型或深度才是硬要求，不匹配时会直接报错并列出可选项。

顺位、模型和深度都按“场景 + 成员”独立保存。只想临时改一次，调用 `cast.py run` 时带上 `--to <成员> --model M --effort E` 即可，不会改写保存的默认配置。

## 二次开发与改脚本本身

遇到新问题时，优先把逻辑修进脚本并补一条用模拟助手跑的测试，而不是往说明文档里堆叮嘱。在仓库根目录跑通下面测试即可：

```bash
python -m unittest discover -s .agents/skills/agent-cast -p "test_cast.py"
```

该测试使用模拟助手把只读权限、异常退出快照、复审 diff 等核心路径完整走一遍，不消耗真实额度。

可调节的环境变量：
- `AGENT_CAST_TIMEOUT`：单轮最长等待分钟数（默认 60）
- `AGENT_CAST_RETRY_COOLDOWN`：失败后冷却秒数（默认 300）
- `AGENT_CAST_HEARTBEAT`：等待期间心跳提示间隔秒数（默认 60）

## 关于接入持续集成审查

这个 skill 定位在本机开发时的按需多模型协作。如果要给仓库的每个合并请求自动做强制门禁审查，建议用独立的持续运行服务来做，不在这里展开。
