import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

SKILL_DIR = os.path.dirname(os.path.realpath(__file__))
if SKILL_DIR not in sys.path:
    sys.path.insert(0, SKILL_DIR)

import cast  # noqa: E402


MOCK_AGENT_SOURCE = r"""
import json
import os
import sys

mode = sys.argv[1]
rest = sys.argv[2:]

if mode == "agy":
    print(json.dumps({"response": json.dumps({"args": rest, "cwd": os.getcwd()})}))
    sys.exit(0)

if mode == "codex":
    out_path = rest[rest.index("-o") + 1]
    prompt = sys.stdin.read()
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(json.dumps({"args": rest, "prompt": prompt}, ensure_ascii=False))
    print("session id: mock-codex-1", file=sys.stderr)
    for arg in rest:
        if arg.startswith("sandbox_mode="):
            print("sandbox: " + json.loads(arg.split("=", 1)[1]), file=sys.stderr)
        elif arg.startswith("model_reasoning_effort="):
            print("reasoning effort: " + json.loads(arg.split("=", 1)[1]), file=sys.stderr)
    sys.exit(0)

if mode == "claude":
    prompt = sys.stdin.read()
    print(json.dumps({"is_error": False, "result": json.dumps({"args": rest, "prompt": prompt}), "session_id": "mock-claude-1"}))
    sys.exit(0)

if mode == "claude-dirty-fail":
    target = os.path.join(os.getcwd(), "dirty.txt")
    with open(target, "w", encoding="utf-8") as f:
        f.write("mutated before fail\n")
    print(json.dumps({"is_error": True, "result": "boom"}))
    sys.exit(1)

if mode == "acp":
    decisions = []
    for raw in sys.stdin:
        msg = json.loads(raw)
        mid = msg.get("id")
        method = msg.get("method")
        if method == "initialize":
            sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": mid, "result": {"protocolVersion": 1, "agentCapabilities": {"loadSession": True}}}) + "\n")
        elif method == "session/new":
            sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": mid, "result": {"sessionId": "mock-acp-1", "configOptions": []}}) + "\n")
        elif method == "session/prompt":
            req_read = {
                "jsonrpc": "2.0",
                "id": 901,
                "method": "session/request_permission",
                "params": {
                    "toolCall": {"kind": "read", "title": "read file"},
                    "options": [
                        {"kind": "allow_once", "optionId": "allow-read"},
                        {"kind": "reject_once", "optionId": "reject-read"},
                    ],
                },
            }
            sys.stdout.write(json.dumps(req_read) + "\n")
            sys.stdout.flush()
            decisions.append(("read", json.loads(sys.stdin.readline())["result"]["outcome"]))

            req_edit = {
                "jsonrpc": "2.0",
                "id": 902,
                "method": "session/request_permission",
                "params": {
                    "toolCall": {"kind": "edit", "title": "edit file"},
                    "options": [
                        {"kind": "allow_once", "optionId": "allow-edit"},
                        {"kind": "reject_once", "optionId": "reject-edit"},
                    ],
                },
            }
            sys.stdout.write(json.dumps(req_edit) + "\n")
            sys.stdout.flush()
            decisions.append(("edit", json.loads(sys.stdin.readline())["result"]["outcome"]))

            chunk = {
                "jsonrpc": "2.0",
                "method": "session/update",
                "params": {"update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": json.dumps(decisions)}}},
            }
            sys.stdout.write(json.dumps(chunk) + "\n")
            sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": mid, "result": {"stopReason": "end_turn"}}) + "\n")
        sys.stdout.flush()
"""


class CastTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.config_file = os.path.join(self.root, "state", "config.json")
        self.mock_script = os.path.join(self.root, "mock_agent.py")
        with open(self.mock_script, "w", encoding="utf-8") as f:
            f.write(MOCK_AGENT_SOURCE)
        self.repo = os.path.join(self.root, "repo")
        os.makedirs(self.repo, exist_ok=True)
        self.old_env = os.environ.get("AGENT_CAST_CONFIG")
        os.environ["AGENT_CAST_CONFIG"] = self.config_file

    def tearDown(self) -> None:
        if self.old_env is None:
            os.environ.pop("AGENT_CAST_CONFIG", None)
        else:
            os.environ["AGENT_CAST_CONFIG"] = self.old_env
        self.tmp.cleanup()

    def _init_git(self, with_commit: bool = True) -> None:
        subprocess.run(["git", "init", self.repo], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(["git", "-C", self.repo, "config", "user.email", "test@example.com"], check=True)
        subprocess.run(["git", "-C", self.repo, "config", "user.name", "Tester"], check=True)
        readme = os.path.join(self.repo, "a.txt")
        with open(readme, "w", encoding="utf-8") as f:
            f.write("v1\n")
        if with_commit:
            subprocess.run(["git", "-C", self.repo, "add", "a.txt"], check=True)
            subprocess.run(["git", "-C", self.repo, "commit", "-m", "init"], check=True, stdout=subprocess.DEVNULL)

    def _add_member(self, name: str, kind: str, mode: str) -> None:
        cast.member([name, kind, "--", sys.executable, self.mock_script, mode])

    def _invoke(self, fn, argv):
        out, err = io.StringIO(), io.StringIO()
        code = 0
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                fn(argv)
            except cast.Fail as exc:
                cast.say(str(exc))
                code = exc.code
            except SystemExit as exc:
                code = int(exc.code) if exc.code is not None else 0
        return code, out.getvalue(), err.getvalue()

    def _agy_launch(self, folder, resume=None, prompt="核对文件"):
        member = {"kind": "agy", "cmd": [sys.executable, self.mock_script, "agy"]}
        env = dict(os.environ, LOCALAPPDATA=self.root)
        with mock.patch.object(os, "environ", env), tempfile.TemporaryFile("w+", dir=self.root) as log:
            result = cast.call_agy(
                member, "gemini-4-neon-high", "", folder, prompt, False, resume, log, time.time() + 30
            )
        return json.loads(result["answer"])

    @unittest.skipUnless(os.name == "nt", "Windows WSL 共享路径")
    def test_agy_windows_wsl_launch(self) -> None:
        for folder, resume in [
            (r"\\wsl$\Ubuntu\home\开发 项目", None),
            ("//WSL.Localhost/Ubuntu/home/repo", "previous"),
            (r"\\?\UNC\wsl$\Ubuntu\home\repo", "previous"),
            (r"\\?\UNC\wsl.localhost\Ubuntu\home\repo", None),
        ]:
            with self.subTest(folder=folder):
                result = self._agy_launch(folder, resume)
                args = result["args"]
                self.assertEqual(os.path.dirname(result["cwd"]), os.path.realpath(self.root))
                self.assertFalse(os.path.exists(result["cwd"]))
                self.assertEqual(args[args.index("--add-dir") + 1], folder)
                self.assertIn(folder, args[args.index("-p") + 1])
                self.assertEqual(args[args.index("--model") + 1], "gemini-4-neon-high")
                if resume:
                    self.assertEqual(args[args.index("--conversation") + 1], resume)

    @unittest.skipUnless(os.name == "nt", "Windows WSL 共享路径")
    def test_agy_wsl_launch_failure_cleans_up(self) -> None:
        with mock.patch.object(cast, "_run_subprocess", side_effect=cast.Fail("启动失败")) as launch:
            with self.assertRaises(cast.Fail):
                self._agy_launch(r"\\wsl$\Ubuntu\repo", prompt="A" * (cast.MAX_CLI_PROMPT_BYTES + 1))
        self.assertFalse(os.path.exists(launch.call_args.kwargs["cwd"]))
        self.assertEqual(os.listdir(cast.tmp_dir()), [])

    def test_agy_local_launch(self) -> None:
        result = self._agy_launch(self.repo)
        self.assertTrue(os.path.samefile(result["cwd"], self.repo))
        self.assertNotIn("--add-dir", result["args"])
        self.assertEqual(result["args"][result["args"].index("-p") + 1], "核对文件")
        for path in (r"\\server\share\repo", r"\\wsl.localhost.example\share", r"C:\wsl$\repo"):
            self.assertFalse(cast._agy_wsl_project(path))

    def test_readonly_codex_and_claude(self) -> None:
        self._init_git(with_commit=True)
        self._add_member("codex", "codex", "codex")
        self._add_member("claude", "claude", "claude")

        code, out, _ = self._invoke(cast.run, ["review", self.repo, "审查", "--to", "codex"])
        self.assertEqual(code, 0)
        payload = json.loads(out.splitlines()[0])
        self.assertIn('sandbox_mode="read-only"', payload["args"])

        code, out, _ = self._invoke(cast.run, ["work", self.repo, "干活", "--to", "codex"])
        self.assertEqual(code, 0)
        payload = json.loads(out.splitlines()[0])
        self.assertIn('sandbox_mode="workspace-write"', payload["args"])

        code, out, _ = self._invoke(cast.run, ["review", self.repo, "审查", "--to", "claude"])
        self.assertEqual(code, 0)
        payload = json.loads(out.splitlines()[0])
        idx = payload["args"].index("--permission-mode")
        self.assertEqual(payload["args"][idx + 1], "plan")

    def test_readonly_acp_permission_filtering(self) -> None:
        self._init_git(with_commit=True)
        self._add_member("acp-bot", "acp", "acp")

        code, out, _ = self._invoke(cast.run, ["review", self.repo, "只读审查", "--to", "acp-bot"])
        self.assertEqual(code, 0)
        decisions = dict(json.loads(out.splitlines()[0]))
        self.assertEqual(decisions["read"].get("optionId"), "allow-read")
        self.assertEqual(decisions["edit"].get("optionId"), "reject-edit")

        code, out, _ = self._invoke(cast.run, ["work", self.repo, "可写派活", "--to", "acp-bot"])
        self.assertEqual(code, 0)
        decisions = dict(json.loads(out.splitlines()[0]))
        self.assertEqual(decisions["read"].get("optionId"), "allow-read")
        self.assertEqual(decisions["edit"].get("optionId"), "allow-edit")

    def test_fail_after_file_modification_alerts_and_keeps_log(self) -> None:
        self._init_git(with_commit=True)
        self._add_member("dirty-bot", "claude", "claude-dirty-fail")

        code, _, err = self._invoke(cast.run, ["review", self.repo, "审查", "--to", "dirty-bot"])
        self.assertEqual(code, 2)
        self.assertIn("dirty.txt", err)
        self.assertIn("失败前改动了这些文件", err)
        logs = os.listdir(cast.logs_dir())
        self.assertEqual(len(logs), 1)

    def test_resume_attaches_latest_diff_and_no_diff_flag(self) -> None:
        self._init_git(with_commit=True)
        self._add_member("codex", "codex", "codex")

        with open(os.path.join(self.repo, "a.txt"), "w", encoding="utf-8") as f:
            f.write("v2-first\n")
        code, out, _ = self._invoke(cast.run, ["review", self.repo, "第一轮", "--to", "codex"])
        self.assertEqual(code, 0)
        self.assertIn("v2-first", json.loads(out.splitlines()[0])["prompt"])

        with open(os.path.join(self.repo, "a.txt"), "w", encoding="utf-8") as f:
            f.write("v3-second\n")
        code, out, _ = self._invoke(
            cast.run, ["review", self.repo, "第二轮复审", "--resume", "codex:mock-codex-1"]
        )
        self.assertEqual(code, 0)
        self.assertIn("v3-second", json.loads(out.splitlines()[0])["prompt"])

        code, out, _ = self._invoke(
            cast.run, ["review", self.repo, "跳过改动", "--resume", "codex:mock-codex-1", "--no-diff", "--force"]
        )
        self.assertEqual(code, 0)
        self.assertNotIn("v3-second", json.loads(out.splitlines()[0])["prompt"])

    def test_git_init_without_commit_guards(self) -> None:
        self._init_git(with_commit=False)
        self._add_member("codex", "codex", "codex")

        code, out, _ = self._invoke(cast.run, ["review", self.repo, "无头提交审查", "--to", "codex"])
        self.assertEqual(code, 0)
        self.assertIn("a.txt", json.loads(out.splitlines()[0])["prompt"])

        code, _, err = self._invoke(cast.run, ["work", self.repo, "派活", "--to", "codex"])
        self.assertEqual(code, 1)
        self.assertIn("未提交改动", err)

    def test_lightweight_show_log_cleanup_and_rounds_trim(self) -> None:
        self._init_git(with_commit=True)
        self._add_member("codex", "codex", "codex")

        code, out, _ = self._invoke(cast.show, [])
        self.assertEqual(code, 0)
        self.assertNotIn("【讲给用户听】", out)
        self.assertIn("show --guide", out)

        code, out, _ = self._invoke(cast.show, ["--guide"])
        self.assertEqual(code, 0)
        self.assertIn("【讲给用户听】", out)

        code, _, _ = self._invoke(cast.run, ["ask", self.repo, "随便问", "--to", "codex"])
        self.assertEqual(code, 0)
        self.assertEqual(os.listdir(cast.logs_dir()), [])

        for i in range(105):
            cast.note_success("codex", f"codex:s{i}", 1)
        st = cast.load_state()
        self.assertEqual(len(st["rounds"]), 100)
        self.assertNotIn("codex:s0", st["rounds"])
        self.assertIn("codex:s104", st["rounds"])
