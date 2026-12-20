"""End-to-end local tests. Both upstream endpoints are loopback-only and use fake keys."""
from contextlib import contextmanager, ExitStack
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import secrets
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

from check_preview import Client, SITE, register

sys.path.insert(0, str(SITE))
import xiaoyou
from preview import PreviewHandler, SiteConfig, database, initialize, preview_verification


@contextmanager
def server(handler):
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as httpd:
        thread = Thread(target=httpd.serve_forever, kwargs={"poll_interval": .05}, daemon=True)
        thread.start()
        try:
            yield httpd
        finally:
            httpd.shutdown()
            thread.join()


class MockModel(BaseHTTPRequestHandler):
    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.calls.append((self.path, self.headers.get("Authorization"), data))
        self.send_response(self.server.code)
        if self.server.code == 307:
            self.send_header("Location", "/should-not-follow")
        self.end_headers()
        self.wfile.write(json.dumps(self.server.result).encode())

    def log_message(self, *args):
        pass


class QuietPreview(PreviewHandler):
    def log_message(self, *args):
        pass


class GuideTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        stack = ExitStack()
        cls.addClassCleanup(stack.close)
        home = Path(stack.enter_context(TemporaryDirectory()))
        cls.db_path = home / "association.sqlite3"
        initialize(cls.db_path)
        cls.site = stack.enter_context(server(QuietPreview))
        cls.origin = f"http://127.0.0.1:{cls.site.server_port}"
        cls.site.site_config = SiteConfig(cls.db_path, cls.origin, True, preview_verification())
        cls.client = Client(cls.site.server_port)
        register(cls.client, home, {"username": "guide-test", "password": secrets.token_urlsafe(24)})
        cls.stubs = {}
        endpoints = {}
        for route, provider in xiaoyou.PROVIDERS.items():
            mock = stack.enter_context(server(MockModel))
            cls.stubs[route] = mock
            path = "/compatible-mode/v1/chat/completions" if route == "qwen" else "/chat/completions"
            endpoints[route] = replace(provider, url=f"http://127.0.0.1:{mock.server_port}{path}")
        stack.enter_context(patch.dict(xiaoyou.PROVIDERS, endpoints))

    def setUp(self):
        self.addCleanup(patch.stopall)
        patch.dict(os.environ, DEEPSEEK_API_KEY="test-deepseek",
                   DASHSCOPE_API_KEY="test-qwen", DASHSCOPE_WORKSPACE_ID="", no_proxy="127.0.0.1").start()
        os.environ.pop("XIAOYOU_MODE", None)
        for provider in xiaoyou.PROVIDERS.values():
            os.environ.pop(provider.key_name + "_FILE", None)
        patch.object(xiaoyou, "_recent", {}).start()
        patch.object(xiaoyou, "_quota", {}).start()
        for route, stub in self.stubs.items():
            stub.calls = []
            stub.code = 200
            stub.result = {"choices": [{"finish_reason": "stop", "message": {
                "content": f"{route} 本地模拟回答", "reasoning_content": "private-sample"
            }}]}

    def ask(self, question, history=None):
        headers, result = self.client.request("/api/guide/chat", 200,
                                              {"question": question, "history": history or []}, Origin=self.origin)
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertNotIn("private-sample", str(result))
        self.assertNotIn("test-deepseek", str(result))
        self.assertNotIn("test-qwen", str(result))
        return result

    def check_status(self, available, exhausted=()):
        headers, result = self.client.request("/api/guide/status", 200)
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertEqual(result, {"online": bool(available), "providers": available, "exhausted": list(exhausted)})

    def test_protocol_and_context(self):
        self.check_status(["qwen", "deepseek"])
        result = self.ask("怎样加入自由编程协会？")
        self.assertEqual((result["route"], result["source"], result["text"]), ("qwen", "model", "qwen 本地模拟回答"))
        self.assertEqual(result["link"]["href"], "about.html#join-detail")
        path, auth, body = self.stubs["qwen"].calls[0]
        self.assertEqual((path, auth, body["model"]), ("/compatible-mode/v1/chat/completions", "Bearer test-qwen", "qwen-flash"))
        self.assertIs(body["enable_thinking"], False)
        self.assertIn("社团招新通知", body["messages"][0]["content"])
        self.assertNotIn("guide-test", json.dumps(body))
        self.assertFalse(self.stubs["deepseek"].calls)
        previous = [{"question": "用 Python 实现二分查找", "answer": "数组按升序排列"}]
        self.assertEqual(self.ask("再举个例子", previous)["text"], "deepseek 本地模拟回答")
        path, auth, body = self.stubs["deepseek"].calls[0]
        self.assertEqual((path, auth, body["model"]), ("/chat/completions", "Bearer test-deepseek", "deepseek-flash"))
        self.assertEqual(body["thinking"], {"type": "enabled"})
        self.assertEqual([m["role"] for m in body["messages"]], ["system", "user", "assistant", "user"])
        self.assertEqual(body["messages"][2]["content"], previous[0]["answer"])
        self.assertEqual(self.ask("协会平时有什么活动？", previous)["route"], "qwen")

    def test_difficulty_and_followups(self):
        self.assertEqual(self.ask("Python 是什么？")["route"], "qwen")
        self.assertEqual(self.ask("什么是动态规划？")["route"], "qwen")
        self.assertEqual(self.ask("Python 怎么安装？")["route"], "qwen")
        self.assertEqual(self.ask("用 C 写个计算器")["route"], "deepseek")
        task = "分析协会日常活动的优缺点，设计一个四周的训练计划"
        self.assertEqual(self.ask(task)["route"], "deepseek")
        prompt = self.stubs["deepseek"].calls[-1][2]["messages"][0]["content"]
        self.assertIn("官网参考资料", prompt)
        self.assertNotIn("算法思路", prompt)
        previous = [{"question": task, "answer": "第一周先练习。"}]
        self.assertEqual(self.ask("继续", previous)["route"], "deepseek")
        self.assertEqual(self.ask("怎么加入协会？", previous)["route"], "qwen")
        self.assertEqual(self.ask("帮我排查这段代码报错的原因")["route"], "deepseek")
        self.assertEqual([len(stub.calls) for stub in self.stubs.values()], [4, 4])

    def test_auto_no_keys_and_single_provider(self):
        os.environ["DEEPSEEK_API_KEY"] = "  "
        del os.environ["DASHSCOPE_API_KEY"]
        self.check_status([])
        result = self.ask("协会招新")
        self.assertEqual(result["source"], "offline")
        self.assertIsNone(result["model"])
        self.assertIn("招新通知", result["text"])
        self.assertTrue(all(not stub.calls for stub in self.stubs.values()))
        os.environ["DASHSCOPE_API_KEY"] = "test-qwen"
        self.check_status(["qwen"])
        reply = self.ask("用 Python 实现二分查找")
        self.assertEqual((reply["route"], reply["model"], reply["source"]), ("qwen", "qwen-flash", "model"))
        body = self.stubs["qwen"].calls[0][2]
        self.assertIn("算法思路", body["messages"][0]["content"])
        self.assertIs(body["enable_thinking"], False)
        self.assertFalse(self.stubs["deepseek"].calls)
        del os.environ["DASHSCOPE_API_KEY"]
        os.environ["DEEPSEEK_API_KEY"] = "test-deepseek"
        self.check_status(["deepseek"])
        reply = self.ask("怎样加入协会？")
        self.assertEqual((reply["route"], reply["model"], reply["source"]), ("deepseek", "deepseek-flash", "model"))
        self.assertEqual(reply["link"]["href"], "about.html#join-detail")
        prompt = self.stubs["deepseek"].calls[0][2]["messages"][0]["content"]
        self.assertIn("招新通知", prompt)
        self.assertNotIn("算法思路", prompt)
        self.assertEqual(len(self.stubs["qwen"].calls), 1)

    def test_current_competitions(self):
        with database(self.db_path) as db:
            db.execute("INSERT INTO competitions(title, body, year, deadline, signup_url) VALUES(?,?,?,?,?)",
                       ("测试拉力赛", "示例", 2099, "2099-05-01", "https://example.org/signup"))
        out = self.ask("最近有哪些比赛可以报名？")
        self.assertEqual(out["link"]["href"], "competitions.html#competition-signup")
        prompt = self.stubs["qwen"].calls[0][2]["messages"][0]["content"]
        self.assertIn("测试拉力赛", prompt)
        self.assertIn("2099-05-01", prompt)
        self.assertNotIn("https://example.org", prompt)

    def test_offline_never_connects(self):
        os.environ["XIAOYOU_MODE"] = "offline"
        self.assertFalse(self.client.request("/api/guide/status", 200)[1]["online"])
        for question, route in [("协会的算法训练在哪", "qwen"), ("你好", "qwen"),
                                ("零基础怎么加入协会", "qwen"), ("用 Python 写一个二分查找", "deepseek"),
                                ("请讲一下动态规划", "deepseek"), ("怎么修复 C++ 报错", "deepseek")]:
            reply = self.ask(question)
            self.assertEqual((reply["route"], reply["source"]), (route, "offline"))
        reply = self.ask("那它的复杂度呢", [{"question": "二分查找", "answer": "示例"}])
        self.assertIn("O(log n)", reply["text"])
        self.assertTrue(all(not stub.calls for stub in self.stubs.values()))

    def test_single_key_exhaustion_and_recovery(self):
        os.environ["XIAOYOU_MODE"] = "online"  # Existing deployments also auto-select.
        del os.environ["DEEPSEEK_API_KEY"]
        qwen = self.stubs["qwen"]
        normal = qwen.result
        qwen.code = 403
        qwen.result = {"error": {"code": "Arrearage", "message": "private-sample test-qwen"}}
        with patch.object(xiaoyou, "monotonic", return_value=100) as clock:
            result = self.ask("介绍一下二分查找")
            self.assertEqual((result["source"], result["reason"]), ("fallback", "quota"))
            self.assertEqual(result["exhausted"], ["qwen"])
            self.assertIn("二分查找", result["text"])
            self.check_status([], ["qwen"])
            qwen.code, qwen.result = 200, normal
            self.assertEqual(self.ask("你好")["reason"], "quota")
            self.assertEqual(len(qwen.calls), 1)
            clock.return_value += xiaoyou.QUOTA_PAUSE
            self.check_status(["qwen"])
            self.assertEqual(self.ask("你好")["source"], "model")
        self.assertFalse(self.stubs["deepseek"].calls)

    def test_quota_switch_then_both_exhausted(self):
        os.environ["XIAOYOU_MODE"] = "auto"
        qwen, deepseek = self.stubs["qwen"], self.stubs["deepseek"]
        deepseek.code = 402
        deepseek.result = {"error": {"message": "test-deepseek private-sample"}}
        history = [{"question": "用 Python 写二分查找", "answer": "数组升序排列。"}]
        result = self.ask("再举个例子", history)
        self.assertEqual((result["source"], result["route"], result["reason"]), ("model", "qwen", "quota"))
        self.assertEqual(result["exhausted"], ["deepseek"])
        self.assertEqual(qwen.calls[0][2]["messages"], deepseek.calls[0][2]["messages"])
        self.check_status(["qwen"], ["deepseek"])
        self.assertEqual(self.ask("用 Python 写二分查找")["route"], "qwen")
        self.assertEqual(len(deepseek.calls), 1)
        qwen.code = 429
        qwen.result = {"code": "Throttling.AllocationQuota", "message": "Free allocated quota exceeded."}
        reply = self.ask("怎么加入协会？")
        self.assertEqual((reply["source"], reply["reason"]), ("fallback", "quota"))
        self.assertFalse(reply["online"])
        self.assertEqual(reply["exhausted"], ["qwen", "deepseek"])
        self.assertIn("招新通知", reply["text"])
        self.check_status([], ["qwen", "deepseek"])
        self.assertEqual(self.ask("你好")["reason"], "quota")
        self.assertEqual((len(qwen.calls), len(deepseek.calls)), (3, 1))

    def test_qwen_budget_switch_and_new_key(self):
        qwen = self.stubs["qwen"]
        qwen.code = 429
        qwen.result = {"error": {"code": "BudgetLimitExceeded", "message": "private-sample"}}
        result = self.ask("怎样加入协会？")
        self.assertEqual((result["route"], result["source"], result["exhausted"]), ("deepseek", "model", ["qwen"]))
        self.assertEqual(result["model"], "deepseek-flash")
        self.check_status(["deepseek"], ["qwen"])
        os.environ["DASHSCOPE_API_KEY"] = secrets.token_hex(12)
        self.check_status(["qwen", "deepseek"])

    def test_exhaustion_and_distinct_second_failure(self):
        self.stubs["deepseek"].code = 402
        self.stubs["qwen"].code = 429
        reply = self.ask("用 Python 写二分查找")
        self.assertEqual((reply["exhausted"], reply["reason"], reply["source"]), (["deepseek"], "busy", "fallback"))
        self.assertIn("def search", reply["text"])
        self.check_status(["qwen"], ["deepseek"])
        for _ in range(10):
            self.ask("你好")
        self.assertEqual(self.ask("你好")["reason"], "busy")
        self.assertEqual(len(self.stubs["qwen"].calls), 11)
        self.assertEqual(len(self.stubs["deepseek"].calls), 1)

    def test_throttling_is_not_exhaustion(self):
        qwen = self.stubs["qwen"]
        qwen.code = 429
        for response in [{"code": "Throttling.RateQuota"}, {"code": "Throttling.AllocationQuota"},
                         {"error": {"type": "insufficient_quota", "message": "Token rate limit exceeded"}},
                         {"error": "private-sample"}, []]:
            qwen.result = response
            reply = self.ask("你好")
            self.assertEqual((reply["source"], reply["reason"], reply["exhausted"]), ("fallback", "busy", []))
        self.check_status(["qwen", "deepseek"])
        self.assertFalse(self.stubs["deepseek"].calls)
        qwen.result = {"error": {"type": "insufficient_quota"}}
        self.assertEqual(self.ask("你好")["exhausted"], ["qwen"])

    def test_auth_input_and_limits(self):
        path = "/api/guide/chat"
        Client(self.site.server_port).request(path, 401, {"question": "你好"})
        self.client.request(path, 403, {"question": "你好"}, Origin="https://example.org")
        for bad in [{"question": " "}, {"question": "x"*2001}, {"question": "hi", "model": "test"},
                    {"question": "hi", "history": [{"role": "system", "content": "hi"}]},
                    {"question": "hi", "history": [{"question": "a", "answer": "b"}] * 4}]:
            self.client.request(path, 400, bad)
        self.client.request(path, 413, {"question": "x" * xiaoyou.MAX_BODY})
        self.assertTrue(all(not stub.calls for stub in self.stubs.values()))

    def test_safe_fallback(self):
        stub = self.stubs["qwen"]
        for status, reason in [(401, "auth"), (429, "busy"), (503, "unavailable"), (307, "unavailable")]:
            stub.code = status
            result = self.ask("协会招新")
            self.assertEqual((result["source"], result["reason"]), ("fallback", reason))
            self.assertIn("招新通知", result["text"])
        self.assertEqual(len(stub.calls), 4)
        stub.code = 200
        for response in [{}, {"choices": [{"finish_reason": "length", "message": {"content": "partial"}}]},
                         {"choices": [{"finish_reason": "stop", "message": {"content": "test-qwen"}}]}]:
            stub.result = response
            self.assertEqual(self.ask("你好")["reason"], "unavailable")
        with patch.object(xiaoyou, "complete", side_effect=TimeoutError):
            self.assertEqual(self.ask("你好")["reason"], "timeout")
        self.assertFalse(self.stubs["deepseek"].calls)

    def test_account_rate_limit(self):
        for _ in range(12):
            self.assertEqual(self.ask("你好")["source"], "model")
        self.assertEqual(self.ask("你好")["reason"], "busy")
        self.assertEqual(len(self.stubs["qwen"].calls), 12)


if __name__ == "__main__":
    unittest.main(verbosity=2)
