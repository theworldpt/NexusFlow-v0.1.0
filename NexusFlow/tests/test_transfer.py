import io
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import transfer as t


class Response(io.BytesIO):
    status = 206

    def getheader(self, key, default=None):
        return self.headers.get(key, default)


class Fake:
    data = bytes(range(256)) * 320
    calls = []
    code = 206
    wrong = False

    def __init__(self, *args):
        pass

    def request(self, method, target, headers):
        a, b = map(int, headers["Range"][6:].split("-"))
        b = min(b, len(self.data) - 1)
        self.calls.append((a, b))
        self.r = Response(self.data[a:b+1])
        self.r.status = self.code
        self.r.headers = {"Content-Range": f"bytes {a+int(self.wrong)}-{b}/{len(self.data)}",
                          "ETag": '"demo"'}

    def getresponse(self):
        return self.r

    def close(self):
        pass


class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dest = Path(self.tmp.name) / "test.bin"
        self.stop = threading.Event()
        self.url = "https://files.nexus-cdn.com/example?test=local-only"
        Fake.calls.clear()
        self.enterContext(patch.object(t, "Connection", Fake))
        self.enterContext(patch.object(t, "nodes", lambda _: ["a", "b"]))
        self.enterContext(patch.object(t, "BLOCK", 16384))

    def fetch(self, n=3, report=lambda *a: None):
        return t.download(self.url, self.dest, n, "", self.stop, report)

    def test_parallel(self):
        self.assertTrue(self.fetch())
        self.assertEqual(self.dest.read_bytes(), Fake.data)
        self.assertEqual(list(self.dest.parent.iterdir()), [self.dest])

    def test_resume(self):
        self.assertFalse(self.fetch(1, lambda _, n, s: self.stop.set() if n else None))
        self.assertNotIn("local-only", Path(str(self.dest)+".progress.json").read_text())
        self.stop.clear()
        Fake.calls.clear()
        self.url += "-renewed"
        self.assertTrue(self.fetch())
        self.assertNotIn((0, 16383), Fake.calls)
        self.assertEqual(self.dest.read_bytes(), Fake.data)

    def test_changed_content(self):
        self.assertFalse(self.fetch(1, lambda _, n, s: self.stop.set() if n else None))
        self.stop.clear()
        with patch.object(Fake, "data", Fake.data[::-1]), self.assertRaises(t.DownloadError):
            self.fetch()

    def test_refuse_overwrite(self):
        self.dest.write_bytes(b"keep")
        with self.assertRaises(t.DownloadError):
            self.fetch()
        self.assertEqual(self.dest.read_bytes(), b"keep")

    def test_status(self):
        for code in [200, 302, 403, 429, 503]:
            with patch.object(Fake, "code", code), self.assertRaises(t.DownloadError):
                self.fetch()

    def test_bad_range(self):
        with patch.object(Fake, "wrong", True), self.assertRaises(t.DownloadError):
            self.fetch()

    def test_zip(self):
        self.dest = self.dest.with_suffix(".zip")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("example.txt", b"abc")
        with patch.object(Fake, "data", buf.getvalue()):
            self.assertTrue(self.fetch())

    def test_invalid_zip(self):
        self.dest = self.dest.with_suffix(".zip")
        with self.assertRaises(t.DownloadError):
            self.fetch()
        self.assertFalse(self.dest.exists())

    def test_url(self):
        for link in ["http://files.nexus-cdn.com/f?q", "https://example.org/a?b",
                     "https://files.nexus-cdn.com@example.org/a?b", "https://files.nexus-cdn.com/a"]:
            with self.assertRaises(t.DownloadError):
                t.validate(link)

    def test_multiple_mods(self):
        folder = self.dest.parent
        names = []
        for path, payload in [("first", b"7z\xbc\xaf\x27\x1c" + b"a"*50123),
                              ("second", b"Rar!\x1a\x07" + b"b"*98213)]:
            with patch.object(Fake, "data", payload):
                self.assertTrue(t.download("https://files.nexus-cdn.com/"+path+"?test=demo",
                                           folder, 4, "", self.stop, lambda *a: None,
                                           on_path=names.append))
                self.assertEqual(names[-1].read_bytes(), payload)
        self.assertEqual([p.suffix for p in names], [".7z", ".rar"])

    def test_name(self):
        header = "attachment; filename=old.zip; filename*=UTF-8''%E6%A8%A1%E7%BB%84.7z"
        self.assertEqual(t.archive_name("/a", header, b""), "模组.7z")
        self.assertEqual(t.archive_name("/a", 'attachment; filename="../../CON.rar"', b""), "_CON.rar")
        self.assertEqual(t.archive_name("/a", 'attachment; filename="evil.cmd"', b""), "evil.cmd.bin")
        self.assertEqual(t.archive_name("/Mod%20A.zip", "", b""), "Mod A.zip")

    def test_same_name(self):
        self.dest.write_bytes(b"keep")
        self.url = "https://files.nexus-cdn.com/test.bin?test=demo"
        self.dest = self.dest.parent
        self.assertTrue(self.fetch())
        self.assertEqual((self.dest/"test.bin").read_bytes(), b"keep")
        self.assertEqual((self.dest/"test (1).bin").read_bytes(), Fake.data)

    def test_independent_resume(self):
        folder = self.dest.parent
        self.dest = folder
        for path in ("A.7z", "B.7z"):
            self.stop.clear()
            self.url = "https://files.nexus-cdn.com/" + path + "?test=demo"
            self.assertFalse(self.fetch(1, lambda _, n, s: self.stop.set() if n else None))
        self.stop.clear()
        self.url = "https://files.nexus-cdn.com/A.7z?test=fresh"
        Fake.calls.clear()
        self.assertTrue(self.fetch())
        self.assertNotIn((0, 16383), Fake.calls)
        self.assertTrue((folder/"B.7z.part").exists())
        self.assertEqual((folder/"A.7z").read_bytes(), Fake.data)
