"""Runs the real app against a pretend Ollama, so no model is needed."""

import http.client
import json
import sys
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import uvicorn

sys.path.insert(0, str(Path(__file__).parent.parent))

import chatbot
import main
import security


# Pretends to be Ollama and remembers what it was asked.
class PretendOllama(BaseHTTPRequestHandler):
    seen = []
    hung_up = threading.Event()

    # Answers the "which models do you have" question.
    def do_GET(self):
        self.reply(json.dumps({"models": [{"name": chatbot.MODEL}]}).encode())

    # Streams a short answer, or an endless one when asked for it.
    def do_POST(self):
        chat = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.seen.append(chat)
        lines = [json.dumps({"message": {"content": word}}).encode() + b"\n" for word in ("Hello ", "there")]
        if chat["messages"][-1]["content"] != "endless":
            return self.reply(b"".join(lines))
        self.send_response(200)
        self.end_headers()
        try:
            for _ in range(200):
                self.wfile.write(lines[0])
                self.wfile.flush()
                time.sleep(0.05)
        except OSError:
            self.hung_up.set()

    # Sends one complete reply.
    def reply(self, body):
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    # Keeps the test output quiet.
    def log_message(self, *args):
        pass


# Checks the chat, the privacy promise and the safety rules.
class AppTests(unittest.TestCase):
    # Starts the pretend Ollama and the real app once for all tests.
    @classmethod
    def setUpClass(cls):
        cls.ollama = ThreadingHTTPServer(("127.0.0.1", 0), PretendOllama)
        cls.ollama.daemon_threads = True
        threading.Thread(target=cls.ollama.serve_forever, daemon=True).start()
        cls.ollama_url = f"http://127.0.0.1:{cls.ollama.server_port}"
        config = uvicorn.Config(main.app, host="127.0.0.1", port=0, log_level="error", server_header=False)
        cls.server = uvicorn.Server(config)
        cls.thread = threading.Thread(target=cls.server.run, daemon=True)
        cls.thread.start()
        while not cls.server.started:
            time.sleep(0.05)
        cls.port = cls.server.servers[0].sockets[0].getsockname()[1]

    # Stops both servers at the end.
    @classmethod
    def tearDownClass(cls):
        cls.server.should_exit = True
        cls.thread.join(5)
        cls.ollama.shutdown()
        cls.ollama.server_close()

    # Gives every test a fresh start.
    def setUp(self):
        chatbot.OLLAMA_URL = self.ollama_url
        main.rate_limiter = security.RateLimiter()
        PretendOllama.seen.clear()
        PretendOllama.hung_up.clear()

    # Sends one request and returns the status, headers and text.
    def call(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        try:
            connection.request(method, path, body, headers or {})
            response = connection.getresponse()
            return response.status, response.headers, response.read().decode()
        finally:
            connection.close()

    # Asks the chatbot something in the same way the page does.
    def ask(self, content="Hi", role="user", headers=None, **extra):
        body = json.dumps({"messages": [{"role": role, "content": content}], **extra})
        return self.call("POST", "/api/chat", body, {"Content-Type": "application/json", **(headers or {})})

    # A normal question should get the full answer.
    def test_answer_is_streamed_back(self):
        status, _, text = self.ask()
        self.assertEqual((status, text), (200, "Hello there"))
        self.assertEqual(PretendOllama.seen[0]["messages"][0]["role"], "system")

    # One visitor should never see traces of another.
    def test_nothing_is_remembered_between_visitors(self):
        self.ask("my secret")
        self.ask("second visitor")
        self.assertNotIn("my secret", json.dumps(PretendOllama.seen[1]))

    # Every page should carry each safety header exactly once.
    def test_every_page_has_security_headers(self):
        for path in ("/", "/static/script.js", "/api/status", "/missing"):
            headers = self.call("GET", path)[1]
            for name, value in security.SECURITY_HEADERS.items():
                self.assertEqual(headers.get_all(name), [value], f"{name} on {path}")

    # The page should keep its code in files, or the browser will block it.
    def test_page_has_no_inline_code(self):
        page = self.call("GET", "/")[2]
        for risky in ("<style", " style=", "onclick=", "<script>"):
            self.assertNotIn(risky, page)

    # Only our own page should be able to use the chat.
    def test_other_websites_cannot_send_questions(self):
        self.assertEqual(self.ask(headers={"Origin": "https://evil.example"})[0], 403)
        self.assertEqual(self.ask(headers={"Sec-Fetch-Site": "cross-site"})[0], 403)
        self.assertEqual(self.ask(headers={"Origin": f"http://127.0.0.1:{self.port}"})[0], 200)

    # The app should only answer to its own address.
    def test_unknown_host_is_refused(self):
        self.assertEqual(self.call("GET", "/", headers={"Host": "evil.example"})[0], 400)

    # Visitors should not be able to add rules or swap the model.
    def test_visitors_cannot_change_the_instructions(self):
        self.assertEqual(self.ask(role="system")[0], 422)
        self.assertEqual(self.ask(model="another-model")[0], 422)
        self.assertEqual(PretendOllama.seen, [])

    # An error should not show what the person typed.
    def test_errors_do_not_repeat_private_text(self):
        status, _, text = self.ask("private" * 1000)
        self.assertEqual(status, 422)
        self.assertNotIn("private", text)

    # Invisible characters should be gone before the model reads the text.
    def test_hidden_characters_are_removed(self):
        self.ask("he\u200bllo\u202e\U000e0041")
        self.assertEqual(PretendOllama.seen[0]["messages"][-1]["content"], "hello")
        self.assertEqual(self.ask("\u200b \u202e")[0], 422)

    # A giant message should be stopped early.
    def test_huge_requests_are_refused(self):
        self.assertEqual(self.ask("x" * (security.MAX_BODY_BYTES + 1))[0], 413)

    # Asking too fast should be blocked.
    def test_too_many_questions_are_refused(self):
        main.rate_limiter = security.RateLimiter(limit=2)
        self.assertEqual([self.ask()[0] for _ in range(3)], [200, 200, 429])

    # People should know what to do when Ollama is off.
    def test_missing_ollama_gives_a_clear_message(self):
        chatbot.OLLAMA_URL = "http://127.0.0.1:9"
        for _ in range(2):
            status, _, text = self.ask()
            self.assertEqual(status, 503)
            self.assertIn("Ollama is not running", text)

    # Closing the tab should stop the model and free the place.
    def test_leaving_the_page_stops_the_answer(self):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        body = json.dumps({"messages": [{"role": "user", "content": "endless"}]})
        connection.request("POST", "/api/chat", body, {"Content-Type": "application/json"})
        response = connection.getresponse()
        response.read(5)
        response.close()
        connection.close()
        self.assertTrue(PretendOllama.hung_up.wait(5))
        self.assertEqual(self.ask()[0], 200)

    # The code and hidden pages should not be downloadable.
    def test_files_outside_the_static_folder_stay_private(self):
        for path in ("/main.py", "/static/../main.py", "/static/%2e%2e/main.py", "/docs", "/openapi.json"):
            self.assertEqual(self.call("GET", path)[0], 404, path)


if __name__ == "__main__":
    unittest.main()
