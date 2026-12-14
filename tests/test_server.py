"""Local browser contract. No external HTTP requests, credentials or weights."""

import json
import threading
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer

from serve import ROOT, Local, byte_range


class ReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Local)
        cls.server.host = f"127.0.0.1:{cls.server.server_port}"
        cls.server.agent = None
        worker = threading.Thread(target=cls.server.serve_forever, daemon=True)
        worker.start()
        cls.addClassCleanup(cls.server.server_close)
        cls.addClassCleanup(worker.join, 2)
        cls.addClassCleanup(cls.server.shutdown)

    def request(self, path, *, method="GET", headers=None, body=None):
        client = HTTPConnection(self.server.host, timeout=3)
        try:
            client.request(method, path, body=body, headers=headers or {})
            response = client.getresponse()
            return response.status, response.headers, response.read()
        finally:
            client.close()

    def test_replay_does_not_need_a_model(self):
        self.assertEqual(self.request("/?case=swap")[0], 200)
        self.assertIsNone(json.loads(self.request("/ready")[2])["model"])
        self.assertEqual(self.request("/agent", method="POST")[0], 404)
        self.assertEqual(self.request("/data/spans.json", method="HEAD")[2], b"")

    def test_docs_are_the_only_public_directory(self):
        for path in ["/%2e%2e/get_model.py", "/..%5Cserve.py", "/private/"]:
            self.assertEqual(self.request(path)[0], 404)
        self.assertEqual(self.request("/", headers={"Host": "invalid.example"})[0], 403)

    def test_single_ranges_for_seeking(self):
        self.assertEqual(byte_range("bytes=20-", 100), (20, 100))
        self.assertEqual(byte_range("bytes=-20", 100), (80, 100))
        self.assertEqual(byte_range("bytes=0-0", 100), (0, 1))
        self.assertEqual(byte_range("bytes=3-470", 100), (3, 100))
        self.assertIsNone(byte_range("bytes=0-3,6-8", 100))
        for header in ["bytes=-0", "bytes=2-1", "bytes=100-"]:
            with self.assertRaises(ValueError):
                byte_range(header, 100)
        path = ROOT / "demo.mp4"
        with path.open("rb") as f:
            prefix = f.read(40)
        status, headers, body = self.request(
            "/demo.mp4", headers={"Range": "bytes=4-39"}
        )
        self.assertEqual((status, body), (206, prefix[4:]))
        self.assertEqual(headers["Content-Range"], f"bytes 4-39/{path.stat().st_size}")
        self.assertEqual(headers["Content-Type"], "video/mp4")
        self.assertEqual(
            self.request("/demo.mp4", headers={"Range": "bytes=4-2"})[0], 416
        )

    def test_only_the_local_app_can_submit_a_question(self):
        class StandIn:
            @staticmethod
            def check(values):
                return {"method": "offline"}

        self.server.agent = StandIn()
        self.addCleanup(setattr, self.server, "agent", None)
        headers = {"Content-Type": "application/json"}
        data = dict(method="POST", body=b"{}", headers=headers)
        self.assertEqual(self.request("/agent", **data)[0], 403)
        headers["Origin"] = "https://invalid.example"
        self.assertEqual(self.request("/agent", **data)[0], 403)
        headers["Origin"] = "http://" + self.server.host
        self.assertEqual(self.request("/agent", **data)[0], 200)
        headers["Content-Type"] = "text/plain"
        self.assertEqual(self.request("/agent", **data)[0], 403)
