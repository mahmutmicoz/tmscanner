import json
import os
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch

from PIL import Image

import tmscanner_web
from tmscanner_web import Oturum, Sunucu


class WebApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.server = Sunucu(Oturum(self.tmp.name))
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def call(self, path, body=None, raw=None, token=True, headers=None):
        hdrs = dict(headers or {})
        if token:
            hdrs["X-Token"] = self.server.anahtar
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        if body is not None:
            hdrs["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base + path, data=data, headers=hdrs, method="POST" if data is not None else "GET")
        with urllib.request.urlopen(req, timeout=30) as res:
            payload = res.read()
            return json.loads(payload) if res.headers.get_content_type() == "application/json" else payload

    def wait_job(self):
        for _ in range(200):
            state = self.call("/api/state")
            if not state["job"] or not state["job"]["running"]:
                return state
            time.sleep(0.05)
        self.fail("iş bitmedi")

    def upload_tif(self, name="uyap.tif", frames=2):
        path = os.path.join(self.tmp.name, name)
        images = [Image.new("RGB", (2480, 3507), c) for c in ("white", "lightgray", "skyblue")[:frames]]
        images[0].save(path, save_all=True, append_images=images[1:], dpi=(1, 1))
        with open(path, "rb") as f:
            res = self.call("/api/upload?name=" + urllib.request.quote(name), raw=f.read())
        self.call("/api/import", {"uploads": [res["upload"]]})
        return self.wait_job()

    def test_token_and_host_are_required(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self.call("/api/state", token=False)
        self.assertEqual(ctx.exception.code, 403)
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self.call("/api/state", headers={"Host": "evil.example"})
        self.assertEqual(ctx.exception.code, 403)

    def test_static_files_do_not_escape_folder(self):
        self.assertIn(b"TMScanner", self.call("/", token=False))
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self.call("/static/../../tmscanner_web.py", token=False)
        self.assertEqual(ctx.exception.code, 404)

    def test_upload_import_and_page_operations(self):
        state = self.upload_tif()
        self.assertIsNone(state["job"]["error"])
        ids = [p["id"] for p in state["pages"]]
        self.assertEqual(len(ids), 2)
        self.assertTrue(self.call(f"/api/thumb/{ids[0]}").startswith(b"\xff\xd8"))

        state = self.call("/api/pages/rotate", {"ids": [ids[0]], "angle": 90})
        self.assertEqual(state["pages"][0]["v"], 2)
        path = self.server.oturum.sayfa(ids[0])["path"]
        with Image.open(path) as img:
            self.assertEqual(img.size, (3507, 2480))

        state = self.call("/api/pages/order", {"ids": ids[::-1]})
        self.assertEqual([p["id"] for p in state["pages"]], ids[::-1])
        state = self.call("/api/pages/delete", {"ids": [ids[1]]})
        self.assertEqual([p["id"] for p in state["pages"]], [ids[0]])
        state = self.call("/api/undo", {})
        self.assertEqual(len(state["pages"]), 2)

    def test_unsupported_upload_rejected(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self.call("/api/upload?name=virus.sh", raw=b"echo")
        self.assertEqual(ctx.exception.code, 400)

    def test_export_writes_a4_pdf(self):
        self.upload_tif(frames=3)
        target = os.path.join(self.tmp.name, "cikti.pdf")
        with patch.object(tmscanner_web, "kaydet_penceresi", return_value=target):
            self.call("/api/export", {"format": "PDF", "range": "1,3"})
        state = self.wait_job()
        self.assertIsNone(state["job"]["error"])
        self.assertEqual(state["lastOutput"], target)
        info = subprocess.run(["pdfinfo", target], capture_output=True, text=True, check=True).stdout
        self.assertRegex(info, r"Pages:\s+2")
        self.assertIn("(A4)", info)

    def test_export_cancel_returns_quietly(self):
        self.upload_tif(frames=1)
        with patch.object(tmscanner_web, "kaydet_penceresi", return_value=""):
            self.assertEqual(self.call("/api/export", {"format": "PDF"}), {"cancelled": True})

    def test_session_survives_restart(self):
        self.upload_tif()
        again = Oturum(self.tmp.name)
        self.assertEqual(len(again.sayfalar), 2)
        self.call("/api/clear", {})
        self.assertEqual(len(Oturum(self.tmp.name).sayfalar), 0)


if __name__ == "__main__":
    unittest.main()
