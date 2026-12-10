"""
小红书内容抓取主脚本
基于 Playwright 实现，支持扫码登录、搜索、抓取正文和评论区。

选择器基于 2026-02-26 实际 DOM 分析验证。
"""

import sys
import os
import json
import time
import random
import argparse
import hashlib
import signal
import unicodedata
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse
from dotenv import load_dotenv

# 导入同目录下的选择器
from xhs_selectors import XHSSelectors as S

from playwright.sync_api import sync_playwright, Page, TimeoutError as PwTimeout

# Windows 兼容：强制 UTF-8 输出
if sys.platform == "win32":
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

# 加载环境变量
load_dotenv()

STATE_NAME = "xiaohongshu"


def _state_dir() -> Path:
    """本机状态目录：LLM_SKILLS_STATE_DIR → 仓库根 .local/ → ~/.llm-skills/local/，末级 xiaohongshu 由 scraper 与 fetch 共用。"""
    base = os.getenv("LLM_SKILLS_STATE_DIR")
    if base:
        return Path(base) / STATE_NAME
    for parent in Path(__file__).resolve().parents:
        if parent == Path.home():
            break
        if (parent / ".git").exists():
            return parent / ".local" / STATE_NAME
    return Path.home() / ".llm-skills" / "local" / STATE_NAME


AUTH_STATE_PATH = _state_dir() / "xhs_auth.json"


def build_cookie_fingerprint(path: Path) -> dict:
    resolved = path.resolve()
    fingerprint = {
        "path": str(resolved),
        "exists": resolved.exists(),
    }
    if not resolved.exists():
        return fingerprint

    stat = resolved.stat()
    fingerprint["mtime"] = stat.st_mtime
    fingerprint["size"] = stat.st_size
    fingerprint["sha256"] = hashlib.sha256(resolved.read_bytes()).hexdigest()
    return fingerprint


def format_cookie_fingerprint(fingerprint: dict) -> str:
    if not fingerprint.get("exists"):
        return f"path={fingerprint['path']} exists=False"
    return (
        f"path={fingerprint['path']} exists=True "
        f"mtime={fingerprint['mtime']:.6f} size={fingerprint['size']} "
        f"sha256={fingerprint['sha256']}"
    )


class XHSScraper:
    def __init__(
        self,
        max_posts: int = 10,
        search_strategy: list = None,
        seen_ids_path: str = "",
        hyperlinks: bool = False,
        safe_mode: bool = False,
        speed_mode: bool = False,
    ):
        # 强制有头模式：在无 DISPLAY 时报错退出
        if sys.platform != 'win32' and not os.environ.get('DISPLAY'):
            print("[✗] 检测到无 DISPLAY 环境变量", file=sys.stderr, flush=True)
            print("    请先启动虚拟显示器:", file=sys.stderr, flush=True)
            print("    Xvfb :99 -screen 0 1920x1080x24 &", file=sys.stderr, flush=True)
            print("    export DISPLAY=:99", file=sys.stderr, flush=True)
            sys.exit(1)

        self.max_posts = max_posts  # 无上限
        self.search_strategy = search_strategy if search_strategy is not None else []
        self.seen_ids_path = Path(seen_ids_path) if seen_ids_path else None
        self.hyperlinks = hyperlinks
        self.safe_mode = safe_mode
        self.speed_mode = speed_mode
        self.auth_state_path = AUTH_STATE_PATH
        self.search_verified = False
        self.debug_dir = None
        self.dropped_id_mismatch = 0

        # 启动模式横幅
        if self.speed_mode:
            print("[⚡] 极速模式 — 保留轻微随机延时", flush=True)
        elif self.safe_mode:
            print("[🛡️] 安全模式 — 延迟增大，模拟人类阅读节奏", flush=True)

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _sleep(lo=3, hi=8):
        """静态方法：保持原有行为（用于外部调用兼容）"""
        time.sleep(random.uniform(lo, hi))

    def _do_sleep(self, lo=3, hi=8):
        """实例方法：极速模式使用 10% 延时，安全模式增大延迟+阅读停顿"""
        if self.speed_mode:
            time.sleep(random.uniform(lo, hi) * 0.1)
            return
        if self.safe_mode:
            lo_safe = lo * 2.5
            hi_safe = hi * 2.5 + random.uniform(0, 2)
            time.sleep(random.uniform(lo_safe, hi_safe))
            if random.random() < 0.10:
                reading_pause = random.uniform(5, 15)
                print(f"    [safe-mode] reading pause {reading_pause:.1f}s", flush=True)
                time.sleep(reading_pause)
        else:
            time.sleep(random.uniform(lo, hi))

    def _print_cookie_fingerprint(self, stage: str):
        fingerprint = build_cookie_fingerprint(self.auth_state_path)
        print(f"COOKIE_FINGERPRINT[{stage}] {format_cookie_fingerprint(fingerprint)}", flush=True)
        return fingerprint

    @staticmethod
    def _txt(page: Page, sel: str, default: str = "") -> str:
        loc = page.locator(sel)
        if loc.count() > 0:
            return loc.first.text_content().strip()
        return default

    def _load_seen_ids(self) -> set:
        if not self.seen_ids_path:
            return set()

        self.seen_ids_path.parent.mkdir(parents=True, exist_ok=True)
        if not self.seen_ids_path.exists():
            self.seen_ids_path.touch()
            return set()

        content = self.seen_ids_path.read_text(encoding="utf-8")
        return {line.strip() for line in content.splitlines() if line.strip()}

    def _append_seen_ids(self, new_ids: set):
        if not self.seen_ids_path or not new_ids:
            return

        payload = "".join(f"{note_id}\n" for note_id in sorted(new_ids))
        with self.seen_ids_path.open("a", encoding="utf-8") as f:
            f.write(payload)

    @staticmethod
    def _parse_int(value: str, default: int = 0) -> int:
        """将字符串转换为整数，失败返回默认值"""
        try:
            text = str(value).strip().replace(",", "")
            if not text:
                return default
            multiplier = 1
            if text.endswith("万"):
                multiplier = 10000
                text = text[:-1]
            elif text.lower().endswith("k"):
                multiplier = 1000
                text = text[:-1]
            return int(float(text) * multiplier)
        except (ValueError, TypeError):
            return default

    @staticmethod
    def _normalize_comment_text(text: str) -> tuple[str, bool]:
        normalized = (text or "").strip()
        if normalized.startswith('\":\"'):
            return normalized[3:].lstrip(), True
        if normalized.startswith(":"):
            return normalized[1:].lstrip(), True
        return normalized, False

    @staticmethod
    def _note_id_from_url(url: str) -> str:
        """从详情 URL 中提取 note id；搜索列表页返回空。"""
        parts = [part for part in urlparse(url or "").path.split("/") if part]
        for marker in ("explore", "item", "search_result"):
            if marker in parts:
                index = parts.index(marker) + 1
                if index < len(parts):
                    return parts[index]
        return ""

    @staticmethod
    def _normalize_fingerprint_text(value: str) -> str:
        return "".join(
            char for char in (value or "")
            if not char.isspace() and unicodedata.category(char) != "Cf"
        )

    @classmethod
    def _content_fingerprint(cls, post: dict) -> str:
        payload = "".join((
            cls._normalize_fingerprint_text(post.get("author", "")),
            cls._normalize_fingerprint_text(post.get("title", "")),
            cls._normalize_fingerprint_text(post.get("content", ""))[:300],
        ))
        return hashlib.sha1(payload.encode("utf-8")).hexdigest()

    @classmethod
    def _deduplicate_posts(cls, posts: list[dict]) -> tuple[list[dict], int]:
        unique = []
        seen = set()
        for post in posts:
            fingerprint = cls._content_fingerprint(post)
            if fingerprint in seen:
                continue
            seen.add(fingerprint)
            unique.append(post)
        return unique, len(posts) - len(unique)

    def _save_results(self, all_posts: list, output_file: str, keywords: list):
        """保存抓取结果到文件"""
        if not all_posts or not output_file:
            return

        unique_posts, dropped_duplicate = self._deduplicate_posts(all_posts)

        output_data = {
            "search_time": time.strftime("%Y-%m-%d %H:%M:%S"),
            "keywords": keywords,
            "search_strategy": self.search_strategy,
            "dedup": {
                "posts_scraped": len(all_posts),
                "posts_unique": len(unique_posts),
                "dropped_duplicate": dropped_duplicate,
                "dropped_id_mismatch": self.dropped_id_mismatch,
            },
            "posts": unique_posts,
        }
        out = json.dumps(output_data, ensure_ascii=False, indent=2)
        Path(output_file).parent.mkdir(parents=True, exist_ok=True)
        Path(output_file).write_text(out, encoding="utf-8")
        print(
            f"\n[✓] 原始 {len(all_posts)} 篇，去重后 {len(unique_posts)} 篇 "
            f"(重复 {dropped_duplicate}，ID 不匹配 {self.dropped_id_mismatch}) → {output_file}",
            flush=True,
        )

        # 生成 id_url_map.json（超链接启用时）
        if self.hyperlinks:
            id_url_map = {}
            for post in unique_posts:
                post_id = post.get("post_id", "")
                url = post.get("url", "")
                if post_id and url:
                    id_url_map[post_id] = url

            if id_url_map:
                output_dir = Path(output_file).parent
                map_file = output_dir / "id_url_map.json"
                map_file.write_text(
                    json.dumps(id_url_map, ensure_ascii=False, indent=2),
                    encoding="utf-8"
                )
                print(f"[✓] ID-URL 映射 → {map_file}", flush=True)

    def _save_debug_screenshot(self, page: Page, label: str):
        if self.debug_dir is None:
            return
        try:
            self.debug_dir.mkdir(parents=True, exist_ok=True)
            label = "".join(c if c.isalnum() or c in " _-" else "_" for c in label)
            path = self.debug_dir / f"xhs_debug_{label}_{time.time_ns()}.png"
            page.screenshot(path=str(path))
            print(f"[DEBUG] 截图已保存: {path}", flush=True)
        except Exception:
            pass

    def _handle_captcha_verification(self, page: Page) -> str | None:
        """
        处理风控验证码页面：
        1. 等待二维码加载完成
        2. 截图保存
        3. 返回截图路径供用户扫码
        """
        captcha_screenshot = _state_dir() / "xhs_captcha_qr.png"
        captcha_screenshot.parent.mkdir(parents=True, exist_ok=True)

        try:
            # 等待二维码图片加载完成（最长等待 10 秒）
            page.wait_for_selector(S.QR_CODE_IMAGE, state="visible", timeout=10000)

            # 额外等待确保图片完全渲染
            page.wait_for_timeout(500)

            # 截取二维码区域
            qr_element = page.locator(S.QR_CODE_IMAGE)
            if qr_element.count() > 0:
                qr_element.first.screenshot(path=str(captcha_screenshot))
            else:
                page.screenshot(path=str(captcha_screenshot))

            print(f"[✓] 验证码二维码已保存: {captcha_screenshot}", flush=True)
            return str(captcha_screenshot)
        except Exception as e:
            # 降级：截图整个页面
            print(f"[!] 二维码截图失败，降级截图整个页面: {e}", flush=True)
            page.screenshot(path=str(captcha_screenshot))
            return str(captcha_screenshot)

    # ------------------------------------------------------------------
    # 入口
    # ------------------------------------------------------------------
    def _launch_browser(self, pw):
        """本次搜索共用一个浏览器窗口。"""
        launch_kw = {"headless": False, "args": ["--start-minimized"]}
        if sys.platform == 'win32':
            launch_kw["channel"] = "msedge"

        browser = pw.chromium.launch(**launch_kw)

        ctx_kw = {
            "viewport": {"width": 1280, "height": 800},
            "locale": "zh-CN",
            "timezone_id": "Asia/Shanghai",
        }

        # Cookie
        ctx = None
        fingerprint = self._print_cookie_fingerprint("fetch-before-load")
        if self.auth_state_path.exists():
            try:
                ctx = browser.new_context(storage_state=str(self.auth_state_path), **ctx_kw)
                print(f"[*] Cookie 已加载: {self.auth_state_path}", flush=True)
            except Exception as e:
                print(f"[!] Cookie 加载失败: {e}", flush=True)
        else:
            print(f"[!] Cookie 文件不存在: {fingerprint['path']}", flush=True)
        if ctx is None:
            ctx = browser.new_context(**ctx_kw)

        page = ctx.new_page()
        return browser, ctx, page

    def run(self, keywords: list, output_file: str = ""):
        self.debug_dir = Path(output_file).resolve().parent / "debug" if output_file else None
        with sync_playwright() as pw:
            # 1) 搜索 + 抓取（strategy 优先，回收策略兜底）
            all_posts = []
            seen = self._load_seen_ids()
            new_seen_ids = set()

            # SIGTERM 处理器：TaskStop 时尽量保存已抓取数据
            def _on_sigterm(signum, frame):
                if all_posts and output_file:
                    self._save_results(all_posts, output_file, keywords)
                    self._append_seen_ids(new_seen_ids)
                sys.exit(0)
            signal.signal(signal.SIGTERM, _on_sigterm)
            remaining_total = self.max_posts

            # 构建 keyword→limit 映射（从 search_strategy）
            strategy_limits = {}
            if self.search_strategy:
                for item in self.search_strategy:
                    kw = item.get("keyword", "")
                    limit = item.get("limit") or item.get("posts_count") or item.get("count")
                    if kw and limit:
                        strategy_limits[kw] = int(limit)

            browser, ctx, page = self._launch_browser(pw)
            self.search_verified = False
            try:
                for idx, kw in enumerate(keywords):
                    if remaining_total <= 0:
                        break
                    # 优先使用 strategy 配置的 limit，否则均分
                    if kw in strategy_limits:
                        quota = min(strategy_limits[kw], remaining_total)
                    else:
                        remaining_kws = len(keywords) - idx
                        quota = remaining_total // remaining_kws
                        if remaining_total % remaining_kws != 0:
                            quota += 1

                    if idx > 0 and not self.speed_mode:
                        gap = random.uniform(8, 18) if self.safe_mode else random.uniform(3, 8)
                        print(f"[*] 切换关键词前等待 {gap:.1f}s", flush=True)
                        time.sleep(gap)

                    print(f"\n[*] 搜索关键词: {kw}  (配额 {quota}, 总剩余 {remaining_total})", flush=True)

                    if not self._open_search(page, kw):
                        continue
                    try:
                        posts = self._search_keyword(page, kw, quota, seen, new_seen_ids)
                        all_posts.extend(posts)
                        remaining_total -= len(posts)  # 回收：实际抓到的扣减，未用完的自动流入后续
                        # 每个关键词完成后立即写入检查点，防止中途终止丢失数据
                        if all_posts and output_file:
                            self._save_results(all_posts, output_file, keywords)
                            self._append_seen_ids(new_seen_ids)
                    except Exception as e:
                        print(f"[!] 关键词 '{kw}' 抓取失败: {e}", flush=True)
                        self._save_debug_screenshot(page, f"keyword_error_{kw[:10]}")
                        # 异常时也保存已有数据
                        if all_posts and output_file:
                            self._save_results(all_posts, output_file, keywords)
                            self._append_seen_ids(new_seen_ids)
                        continue  # 继续下一个关键词
            finally:
                ctx.close()
                browser.close()
                # 无论是否异常，都保存已抓取的数据
                if all_posts:
                    self._save_results(all_posts, output_file, keywords)
                    self._append_seen_ids(new_seen_ids)
                elif output_file:
                    print(f"\n[!] 未抓取到任何帖子", flush=True)
            if not self.search_verified:
                raise RuntimeError("全部关键词均未显示可见的笔记结果，登录验证未通过")

    def _is_not_logged_in(self, page: Page) -> bool:
        """
        检测是否处于未登录状态（需要强制登录才能继续）。

        注意：小红书页面经常会有"扫码关注作者"、"扫码下载APP"等二维码，
        以及"登录后关注"等按钮，这些并不意味着用户未登录。
        只有出现遮罩层 + 登录弹窗的组合，才是真正的强制登录状态。
        """
        # 1. URL 检测
        url_lower = page.url.lower()
        if "website-login/error" in url_lower:
            # 风控限速，不是真正的未登录
            error_msg = ""
            if "error_msg=" in page.url:
                import urllib.parse
                qs = urllib.parse.parse_qs(urllib.parse.urlparse(page.url).query)
                error_msg = urllib.parse.unquote(qs.get("error_msg", [""])[0])
            print(f"[!] 检测到风控限速跳转: {error_msg or page.url}", flush=True)
            self._save_debug_screenshot(page, "rate_limit")
            if not self.speed_mode:
                print("[!] 等待 30 秒，请查看浏览器页面...", flush=True)
                time.sleep(30)
            return True

        # 2. 风控验证码页面检测（二次扫码验证）
        if "website-login/captcha" in url_lower:
            print(f"[!] 检测到风控验证码页面: {page.url}", flush=True)

            # 等待并截取二维码
            qr_path = self._handle_captcha_verification(page)

            if qr_path:
                # 输出标准事件，供编排层识别
                print(f"NEED_CAPTCHA:{qr_path}", flush=True)

            # 轮询等待用户扫码完成
            print("[!] 请查看截图扫码验证，验证完成后将自动继续...", flush=True)
            for i in range(60):  # 最长等待 180 秒
                time.sleep(3)
                current_url = page.url.lower()

                # 检测1: URL 跳转到正常页面（搜索结果、帖子等）
                if any(x in current_url for x in ["search_result", "/explore/", "/discovery/"]):
                    print("[✓] 验证完成（URL跳转），继续抓取...", flush=True)
                    return False

                # 检测2: 离开 captcha 页面
                if "captcha" not in current_url:
                    print("[✓] 验证完成（离开captcha），继续抓取...", flush=True)
                    return False

                # 检测3: 二维码元素消失（扫码成功）
                try:
                    qr_element = page.locator(S.QR_CODE_IMAGE)
                    if qr_element.count() == 0 or not qr_element.first.is_visible():
                        print("[✓] 验证完成（二维码消失），继续抓取...", flush=True)
                        # 等待页面跳转
                        page.wait_for_timeout(1000)
                        return False
                except Exception:
                    print("[✓] 验证完成（元素异常），继续抓取...", flush=True)
                    return False

            print("[✗] 验证超时", flush=True)
            return True

        if "login" in url_lower:
            print(f"[!] 检测到登录页跳转: {page.url}", flush=True)
            self._save_debug_screenshot(page, "login_redirect")
            # 等待用户扫码验证
            print("[!] 请在浏览器窗口中扫码验证，扫码完成后将自动继续...", flush=True)
            # 等待最多 120 秒，每 3 秒检查一次是否已离开登录页
            for _ in range(40):
                time.sleep(3)
                if "login" not in page.url.lower():
                    print("[✓] 验证完成，继续抓取...", flush=True)
                    return False
            print("[✗] 验证超时", flush=True)
            return True

        try:
            # 2. 检测验证码/风控页面
            captcha_indicators = [
                "text=请完成验证",
                "text=滑动验证",
                ".captcha-verify",
                "#captcha",
            ]
            for sel in captcha_indicators:
                loc = page.locator(sel)
                if loc.count() > 0 and loc.first.is_visible():
                    print(f"[!] 检测到风控验证页: {sel}", flush=True)
                    self._save_debug_screenshot(page, "captcha")
                    if not self.speed_mode:
                        print("[!] 等待 30 秒，请查看浏览器页面...", flush=True)
                        time.sleep(30)
                    return True

            # 3. 检测强制登录弹窗：遮罩层 + 登录弹窗同时出现
            # 这才是真正的"未登录需要登录"状态
            login_modal = page.locator(S.LOGIN_MODAL)
            overlay = page.locator(S.LOGIN_OVERLAY)

            modal_visible = login_modal.count() > 0 and login_modal.first.is_visible()
            overlay_visible = overlay.count() > 0 and overlay.first.is_visible()

            if modal_visible and overlay_visible:
                self._save_debug_screenshot(page, "login_modal")
                if not self.speed_mode:
                    print("[!] 等待 30 秒，请查看浏览器页面...", flush=True)
                    time.sleep(30)
                return True

            # 4. 备用检测：登录弹窗内有明显的"登录"标题且可见
            # 避免误判普通的登录引导按钮
            login_title = page.locator(S.LOGIN_MODAL_TITLE)
            if modal_visible and login_title.count() > 0:
                if login_title.first.is_visible():
                    self._save_debug_screenshot(page, "login_title")
                    if not self.speed_mode:
                        print("[!] 等待 30 秒，请查看浏览器页面...", flush=True)
                        time.sleep(30)
                    return True

        except Exception:
            pass

        return False

    @staticmethod
    def _exit_not_logged_in():
        print("[✗] 检测到登录态异常或风控拦截，请检查 Cookie 或稍后重试", flush=True)
        sys.exit(1)

    # ------------------------------------------------------------------
    # 搜索
    # ------------------------------------------------------------------
    def _open_search(self, page: Page, keyword: str) -> bool:
        query = urlencode({"keyword": keyword, "source": "web_search_result_notes"})
        url = f"https://www.xiaohongshu.com/search_result?{query}"
        page.goto(url, wait_until="domcontentloaded")
        modal = page.locator(f"{S.LOGIN_MODAL}:visible")
        cards = page.locator(f"{S.POST_CARD}:visible {S.POST_LINK}[href]:visible")
        try:
            modal.or_(cards).first.wait_for(timeout=15000)
        except PwTimeout:
            if self._is_not_logged_in(page):
                self._exit_not_logged_in()
            return False

        scanned = modal.first.is_visible()
        if scanned:
            qr_path = self.auth_state_path.with_name(f"xhs_qr_login_{os.getpid()}.png")
            qr_path.parent.mkdir(parents=True, exist_ok=True)
            modal.locator(S.QR_CODE_IMAGE).first.wait_for(timeout=15000)
            modal.first.screenshot(path=qr_path)
            print(f"NEED_LOGIN:{qr_path}", flush=True)
            try:
                modal.first.wait_for(state="hidden", timeout=180000)
            finally:
                qr_path.unlink(missing_ok=True)
            page.goto(url, wait_until="domcontentloaded")
            modal.or_(cards).first.wait_for(timeout=20000)

        if self._is_not_logged_in(page):
            self._exit_not_logged_in()
        result_url = urlparse(page.url)
        if (modal.first.is_visible() or not cards.first.is_visible()
                or result_url.path != "/search_result"
                or parse_qs(result_url.query).get("keyword") != [keyword]):
            raise RuntimeError("当前搜索页未通过登录验证")
        if scanned or not self.search_verified:
            self.auth_state_path.parent.mkdir(parents=True, exist_ok=True)
            page.context.storage_state(path=str(self.auth_state_path))
            self.search_verified = True
            print("LOGIN_SUCCESS" if scanned else "LOGIN_OK", flush=True)
        return True

    def _search_keyword(self, page: Page, keyword: str, limit: int, seen: set, new_seen_ids: set) -> list:
        self._do_sleep(2, 4)

        # 边滚动边点击策略：解决虚拟滚动导致元素不在 DOM 中的问题
        # 关键：每次只处理一个帖子，然后重新获取当前可见元素
        results = []
        processed_ids = set()  # 本次搜索已处理的 note_id（用于去重）
        consecutive_empty_scrolls = 0  # 连续无新内容的滚动次数
        max_empty_scrolls = 3  # 连续 3 次无新内容则停止

        print(f"  开始边滚动边抓取，目标 {limit} 篇", flush=True)

        while len(results) < limit:
            # 只快照 href，不保留按 DOM 位置绑定的 Locator。
            # 瀑布流重排后，nth(i) 可能已经指向另一张卡片。
            link_hrefs = page.locator(S.POST_LINK).evaluate_all(
                "(links) => links.map(link => link.getAttribute('href')).filter(Boolean)"
            )
            target_href = None
            target_note_id = None
            target_url = None

            for href in link_hrefs:
                note_id = self._note_id_from_url(href)
                # 找到第一个未处理的帖子
                if note_id and note_id not in processed_ids and note_id not in seen:
                    full_url = ("https://www.xiaohongshu.com" + href) if href.startswith("/") else href
                    target_href = href
                    target_note_id = note_id
                    target_url = full_url
                    break

            # 如果没有找到未处理的帖子，滚动加载更多
            if target_href is None:
                consecutive_empty_scrolls += 1
                if consecutive_empty_scrolls >= max_empty_scrolls:
                    print(f"  连续 {max_empty_scrolls} 次无新内容，停止抓取", flush=True)
                    break
                # 滚动尝试加载更多
                page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                if self.speed_mode:
                    time.sleep(1)
                elif self.safe_mode:
                    time.sleep(random.uniform(4, 7))
                else:
                    time.sleep(2)
                continue
            else:
                consecutive_empty_scrolls = 0  # 有新内容，重置计数器

            # 处理这一个帖子
            print(f"  [{len(results)+1}/{limit}] {target_url[:60]}…", flush=True)

            try:
                data = None
                id_matched = False
                actual_id = ""
                for attempt in range(2):
                    prev_id = self._note_id_from_url(page.url)
                    # 每次尝试都按完整 href 重新定位，禁止复用重排前的位置 Locator。
                    target_el = page.locator(
                        f"{S.POST_LINK}[href={json.dumps(target_href)}]"
                    ).first
                    target_el.scroll_into_view_if_needed()
                    self._do_sleep(0.3, 0.8)
                    href_before_click = target_el.get_attribute("href") or ""
                    if href_before_click != target_href:
                        raise RuntimeError(
                            f"点击前卡片 href 发生变化: {target_href} -> {href_before_click}"
                        )
                    target_el.click()
                    data, actual_id, id_matched = self._extract_post_after_click(
                        page,
                        target_note_id,
                        target_url,
                        prev_id,
                    )
                    if id_matched:
                        break
                    self._close_detail(page)
                    if attempt == 0:
                        print("    [!] 详情未切换到目标帖子，重试一次", flush=True)

                if id_matched:
                    self._close_detail(page)

                if not id_matched:
                    self.dropped_id_mismatch += 1
                    print(
                        f"ID_MISMATCH:{target_note_id}:{actual_id or 'unknown'}",
                        flush=True,
                    )

                if data:
                    results.append(data)
                    processed_ids.add(target_note_id)
                    new_seen_ids.add(target_note_id)
                    seen.add(target_note_id)
                else:
                    # 提取失败也标记为已处理，避免重复尝试
                    processed_ids.add(target_note_id)

            except Exception as e:
                print(f"    [!] 点击操作失败: {e}", flush=True)
                self._save_debug_screenshot(page, f"click_fail_{len(results)}")
                processed_ids.add(target_note_id)  # 标记为已处理
                # 尝试关闭弹窗
                try:
                    self._close_detail(page)
                except:
                    pass

            self._do_sleep(2, 5)

        print(f"  抓取完成: {len(results)} 篇", flush=True)
        return results

    # ------------------------------------------------------------------
    # 帖子提取（点击导航版）
    # ------------------------------------------------------------------
    def _close_detail(self, page: Page):
        close_btn = page.locator(S.CLOSE_BUTTON)
        if close_btn.count() > 0 and close_btn.first.is_visible():
            close_btn.first.click()
        else:
            page.keyboard.press("Escape")
        # 功能性等待：轻微随机延时不能替代弹窗状态同步。
        page.wait_for_selector(S.POST_DETAIL_CONTAINER, state="hidden", timeout=5000)

    def _actual_note_id(self, page: Page) -> str:
        note_id = self._note_id_from_url(page.url)
        if note_id:
            return note_id
        detail_links = page.locator(S.POST_DETAIL_LINK)
        if detail_links.count() > 0:
            return self._note_id_from_url(detail_links.first.get_attribute("href") or "")
        return ""

    def _wait_for_target_note(
        self,
        page: Page,
        target_note_id: str,
        prev_id: str,
        timeout_ms: int = 5000,
    ) -> tuple[bool, str]:
        deadline = time.monotonic() + timeout_ms / 1000
        actual_id = ""
        while time.monotonic() < deadline:
            actual_id = self._actual_note_id(page)
            if actual_id == target_note_id and actual_id != prev_id:
                return True, actual_id
            page.wait_for_timeout(100)
        return False, actual_id

    def _extract_post_after_click(
        self,
        page: Page,
        target_note_id: str,
        card_url: str,
        prev_id: str,
    ) -> tuple[dict | None, str, bool]:
        id_matched, actual_id = self._wait_for_target_note(page, target_note_id, prev_id)
        if not id_matched:
            return None, actual_id, False
        try:
            page.wait_for_selector(S.POST_DETAIL_CONTAINER, timeout=10000)
            if self._is_not_logged_in(page):
                self._exit_not_logged_in()
            self._do_sleep(1, 2)
        except PwTimeout:
            if self._is_not_logged_in(page):
                self._exit_not_logged_in()
            print("    [!] 帖子加载超时，跳过", flush=True)
            self._save_debug_screenshot(page, "post_timeout_click")
            return None, actual_id, True
        actual_url = page.url
        if self._note_id_from_url(actual_url) != actual_id:
            actual_url = f"https://www.xiaohongshu.com/explore/{actual_id}"
        return self._extract_post_data(page, actual_url, card_url), actual_id, True

    # ------------------------------------------------------------------
    # 帖子提取
    # ------------------------------------------------------------------
    def _extract_post(self, page: Page, url: str) -> dict | None:
        try:
            page.goto(url, wait_until="domcontentloaded")
            if self._is_not_logged_in(page):
                self._exit_not_logged_in()
            page.wait_for_selector(S.POST_DETAIL_CONTAINER, timeout=10000)
            self._do_sleep(1, 2)
        except PwTimeout:
            if self._is_not_logged_in(page):
                self._exit_not_logged_in()
            print("    [!] 帖子加载超时，跳过", flush=True)
            self._save_debug_screenshot(page, "post_timeout")
            return None
        return self._extract_post_data(page, page.url or url, url)

    def _extract_post_data(self, page: Page, url: str, card_url: str = "") -> dict | None:
        title = self._txt(page, S.POST_TITLE)
        content = self._txt(page, S.POST_CONTENT)
        author = self._txt(page, S.POST_AUTHOR)
        date = self._txt(page, S.POST_DATE)
        likes = self._txt(page, S.LIKE_COUNT, "0")
        collects = self._txt(page, S.COLLECT_COUNT, "0")
        chat = self._txt(page, S.COMMENT_COUNT, "0")

        # 评论
        comments = self._extract_comments(page)

        post_id = self._note_id_from_url(url)
        canonical_url = f"https://www.xiaohongshu.com/explore/{post_id}" if post_id else url

        result = {
            "title":        title,
            "content":      content,
            "author":       author,
            "date":         date,
            "likes":        self._parse_int(likes),
            "collects":     self._parse_int(collects),
            "comments_count": self._parse_int(chat),
            "comments_captured": len(comments),
            "comments":     comments,
            "post_id":      post_id,
            "url":          canonical_url,
            "card_url":     card_url,
        }

        return result

    def _extract_comments(self, page: Page) -> list[dict]:
        comments = []
        try:
            # 等待评论区加载（功能性等待，极速模式下也需要）
            try:
                page.wait_for_selector(f"{S.COMMENT_CONTAINER} {S.COMMENT_ITEM}", timeout=2000)
            except PwTimeout:
                # 可能真的没有评论，直接返回空
                return comments

            # 展开更多评论（最多 2 次）
            for _ in range(2):
                more = page.locator(S.MORE_COMMENTS_BUTTON)
                if more.count() > 0 and more.first.is_visible():
                    more.first.click()
                    # 等待新评论加载（功能性等待，极速模式下也需要）
                    try:
                        page.wait_for_timeout(800)
                    except Exception:
                        pass
                else:
                    break

            items = page.locator(f"{S.COMMENT_CONTAINER} {S.COMMENT_ITEM}").all()
            for item in items:
                content = item.locator(".content")
                if content.count() == 0:
                    continue
                text, is_reply = self._normalize_comment_text(content.first.text_content() or "")
                if not text:
                    continue
                author = item.locator(".author .name")
                like = item.locator(S.COMMENT_LIKE_COUNT)
                comments.append({
                    "text": text,
                    "author": (author.first.text_content() or "").strip() if author.count() else "",
                    "likes": self._parse_int(
                        (like.first.text_content() or "0").strip() if like.count() else "0"
                    ),
                    "is_reply": is_reply,
                })
        except Exception:
            pass
        return comments


# ======================================================================
# CLI
# ======================================================================
if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="小红书帖子抓取工具 — Playwright + msedge"
    )
    parser.add_argument("--keywords", required=True,
                        help="搜索关键词，多个用逗号分隔")
    parser.add_argument("--max-posts", type=int, required=True,
                        help="最多抓取帖子数 (无上限)")
    parser.add_argument("--output", default="",
                        help="JSON 输出文件路径")
    parser.add_argument("--search-strategy", default="",
                        help="搜索策略 JSON 字符串，包含 keyword、posts_count、intent")
    parser.add_argument("--seen-ids", default="",
                        help="跨调用去重文件路径（每行一个 note_id）")
    parser.add_argument("--hyperlinks", action="store_true",
                        help="启用超链接功能，生成 id_url_map.json")
    parser.add_argument("--safe-mode", action="store_true",
                        help="安全模式：延迟增大 2.5-3x + 随机阅读停顿，降低风控风险")
    parser.add_argument("--speed-mode", action="store_true",
                        help="极速模式：使用正常模式 10%% 的轻微随机延时（仍可能触发风控）")

    args = parser.parse_args()
    kws = [k.strip() for k in args.keywords.split(",") if k.strip()]

    # 解析 search_strategy 参数
    search_strategy = []
    if args.search_strategy:
        try:
            search_strategy = json.loads(args.search_strategy)
            if not isinstance(search_strategy, list):
                print("[!] search_strategy 必须是数组格式", flush=True)
                sys.exit(1)
        except json.JSONDecodeError as e:
            print(f"[!] search_strategy JSON 格式错误: {e}", flush=True)
            sys.exit(1)

    scraper = XHSScraper(
        max_posts=args.max_posts,
        search_strategy=search_strategy,
        seen_ids_path=args.seen_ids,
        hyperlinks=args.hyperlinks,
        safe_mode=args.safe_mode,
        speed_mode=args.speed_mode,
    )
    scraper.run(keywords=kws, output_file=args.output)
