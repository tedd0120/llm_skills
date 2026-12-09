---
name: shadcn-ui-workflow
description: UI 设计或界面开发，包括新增、修改、替换或适配 shadcn/ui 组件、添加加载指示器与搜索 Lucide 图标；以官方 shadcn/ui（ui.shadcn.com/docs/components 与 github.com/shadcn-ui/ui）为准，结合 Loading UI 与 Lucide 图标完成选型、适配和验证。
---

# 通用 UI 组件工作流

## 最高设计原则

- Avoid unnecessary secondary labels and descriptions. Let the layout do the explaining.
- 任何场景下的提示类模块（弹窗提示、提示条、警告横幅、状态通知、进度指示与空态提示等）在出现、更新或消失时均保持零布局位移：采用脱离文档流的悬浮层或固定高度占位区承载，确保周围组件与窗口整体布局位置不变。

## 资源选型路由

| 需求场景 | 首选来源 | 官方入口 / 参考文档 |
| :--- | :--- | :--- |
| 常规基础控件与布局组件 | 官方 `shadcn/ui` | [ui.shadcn.com/docs/components](https://ui.shadcn.com/docs/components)、[github.com/shadcn-ui/ui](https://github.com/shadcn-ui/ui) |
| 专用加载指示器 | `Loading UI` | [references/loading-ui.md](references/loading-ui.md) |
| 搜索、新增或替换图标 | `Lucide` | [references/lucide-icons.md](references/lucide-icons.md) |

## 执行流程与核心约束

1. **定位与核对**
   - 遵循目标项目的代码检索规则，核对已有 UI 组件、样式入口、`components.json`、`package.json` 与锁文件，确认组件目录、路径别名、`cn` 工具与包管理器。
   - 只调整文案、间距或颜色时，直接修改现有组件并跳转至第 4 步验证。
   - 仅搜索图标时，读取 [references/lucide-icons.md](references/lucide-icons.md)，检索并交付候选图标名称、官方链接与推荐理由后结束流程。

2. **官方选型与按需引入**
   - 基础组件查阅 [shadcn/ui 官方组件](https://ui.shadcn.com/docs/components) 与 [shadcn-ui/ui 仓库](https://github.com/shadcn-ui/ui)，通过 `npx shadcn@latest add <组件名>` 安装并按需适配目标界面。
   - 加载指示器按 [references/loading-ui.md](references/loading-ui.md) 选型与引入；图标按 [references/lucide-icons.md](references/lucide-icons.md) 检索后从 `lucide-react` 静态导入。
   - 官方资料不可访问时如实说明，仅将本次实际读取的官方代码标注为官方源码。

3. **定制保护与最小适配**
   - 同名 `shadcn/ui` 组件已存在时，比对上游源码与本地修改后选择性合并，保留项目定制源码。
   - 引入组件后审查生成文件、CSS 入口、依赖与锁文件差异，保护既有的主题变量、`body` 样式与全局重置策略。
   - 将通用 UI 组件放入配置的 UI 目录，页面布局组合、业务状态与数据访问保留在业务层；调整基础组件前核对全部调用方，按项目语义令牌映射颜色、尺寸与字体变量。
   - 官方组件不满足需求时，明确功能缺口并采用最小自定义实现。

4. **验证与交付**
   - 运行 `package.json` 中相关的类型检查与构建命令。
   - 在项目支持的主题与视口尺寸下，实际验证受影响组件的默认、悬停、焦点、禁用及展开状态，以及各类提示模块显隐时的布局零位移。
   - 交付时说明采用的组件或图标、来源链接、本地适配点与验证结果，区分已验证项目与未验证项目。
