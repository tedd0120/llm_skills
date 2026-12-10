# 环境配置与故障排查

本文件为排障参考，仅在部署依赖或脚本运行报错时查阅。

## Cookie 与状态文件

`login_xhs.py` 与 `fetch_xhs.py` 固定使用同一份 Cookie 文件：

```text
<仓库根>/.local/xiaohongshu/xhs_auth.json
```

- 状态目录依次取 `LLM_SKILLS_STATE_DIR/xiaohongshu/`、脚本所在仓库根的 `.local/xiaohongshu/`、`~/.llm-skills/local/xiaohongshu/`，不依赖执行命令时的当前工作目录。
- 二维码截图保存在该状态目录。抓取进程在 `NEED_LOGIN` 事件中给出本次窗口的截图路径。

## 依赖安装

```bash
pip install -r .agents/skills/xiaohongshu-scraper/scripts/requirements.txt
```

## 系统环境与适配

- **Windows**：脚本默认优先使用系统 Edge（`channel="msedge"`），启动时带 `--start-minimized`，不抢占前台焦点。
- **Linux / WSL（无物理显示器）**：必须配置 Xvfb 虚拟屏幕。脚本强制使用有头模式，缺少 `DISPLAY` 环境变量将报错退出。
  ```bash
  sudo apt-get install -y xvfb libgbm1 libnss3 libatk-bridge2.0-0
  Xvfb :99 -screen 0 1920x1080x24 &
  export DISPLAY=:99
  ```

## 常见异常排查

| 现象 | 原因 | 处理方案 |
|:---|:---|:---|
| 检测到未登录 | 搜索页要求登录 | 使用抓取进程输出的二维码，在该窗口完成登录和搜索验证 |
| 风控拦截 | 触发小红书限流 | 脚本已内置随机延时，禁止人为移除延时；可改用安全模式 |
| 选择器失效 | 小红书前端 DOM 调整 | 检查并更新 `scripts/xhs_selectors.py` |
| 二维码超时 | 搜索窗口等待扫码超过 180 秒 | 重新启动本轮抓取，使用新进程输出的二维码 |
