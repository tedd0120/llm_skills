# Lucide 图标搜索与接入

## 检索与选型

1. 先检查项目已有图标及封装，沿用相同的动作与对象语义。
2. 将界面需求提炼为英文动作或实体关键词（如“时间/历史”对应 `clock`、`history`、`timer`）。
3. 在 [Lucide 官方图标目录](https://lucide.dev/icons) 搜索并预览候选，比较语义与小尺寸辨识度。
4. 官网检索不可用或需核对源码时，查阅 [lucide-icons/lucide 仓库](https://github.com/lucide-icons/lucide) 的 `icons/` 目录核实图标名称。
5. 仅搜索图标时，交付准确的导出名称、官方页面链接及推荐理由；品牌标志使用项目自有资源，Lucide 不提供品牌 Logo。

## 接入与验证

- 核对项目 `package.json` 与锁文件中已安装的 `lucide-react` 版本，确认所选图标在本地版本中存在对应导出。
- React 项目按名称静态导入所需图标，缺少依赖时沿用项目包管理器安装 `lucide-react`：
  ```tsx
  import { Clock } from "lucide-react";

  <Clock className="size-4" />
  ```
- 尺寸通过 Tailwind 类（`size-4`、`size-5`）或 `size` 属性控制，颜色默认继承 `currentColor`。
- 纯图标交互按钮必须提供 `aria-label`；装饰性图标配置 `aria-hidden="true"`。
- 验证所选图标在当前主题与目标尺寸下清晰可辨，且导出名可通过项目类型检查。
