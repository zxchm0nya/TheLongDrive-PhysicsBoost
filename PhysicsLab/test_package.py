"""Exercise the CLI scripts on an artificial embedded package in a private directory."""
import hashlib
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

from pack import PATCH_PATHS, Package, un

HERE = Path(__file__).resolve().parent


def script(payload):
    return b"GDSC" + bytes(8) + payload


def fixture(work):
    data = bytearray(b"synthetic prefix")
    base = len(data)
    data.extend(bytes(40))
    records = bytearray(struct.pack("<I", len(PATCH_PATHS) + 1))
    for path in [*sorted(PATCH_PATHS), "unchanged"]:
        encoded = path.encode()
        raw = script(bytes(1024))
        if path in PATCH_PATHS:
            name = Path(path).name
            source = work / "modified" / path.removeprefix("addons/")[:-1]
            source.parent.mkdir(parents=True, exist_ok=True)
            source.write_bytes(b"fixture")
            (work / "verify" / name).write_bytes(raw)
            (work / "compiled" / name).write_bytes(script(name.encode() * 8))
        records.extend(struct.pack("<I", len(encoded)) + encoded)
        records.extend(struct.pack("<QQ16sI", len(data) - base - 40, len(raw),
                                   hashlib.md5(raw).digest(), 0))
        data.extend(raw)
    struct.pack_into("<4sIIIIIQQ", data, base, b"GDPC", 4, 4, 8, 0, 2, 40, len(data) - base)
    data.extend(records)
    data.extend(struct.pack("<Q4s", len(data) - base, b"GDPC"))
    (work / "source.bin").write_bytes(data)
    return hashlib.sha256(data).hexdigest()


class BuildChecks(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        for folder in ("compiled", "verify", "build"):
            (self.work / folder).mkdir()
        self.digest = fixture(self.work)
        self.dest = self.work / "build" / "TheLongDrive.exe"

    def cli(self, name, ok=True, optimize=False):
        # Only the test process knows the synthetic package's path and digest.
        code = f"""
import sys, runpy
sys.path.insert(0, {str(HERE)!r})
import pack
pack.game = pack.Path("source.bin")
pack.SOURCE_SHA256 = {self.digest!r}
sys.argv = ["{name}.py", "build"]
runpy.run_path({str(HERE / (name + '.py'))!r})
"""
        flags = ["-O"] if optimize else []
        r = subprocess.run([sys.executable, *flags, "-c", code], cwd=self.work,
                           text=True, capture_output=True)
        self.assertEqual(r.returncode == 0, ok, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def test_roundtrip(self):
        self.cli("assemble")
        before = self.dest.read_bytes()
        self.assertIn("Unchanged records: 1", self.cli("validate"))
        self.cli("assemble")
        self.assertEqual(before, self.dest.read_bytes())
        self.assertEqual(hashlib.sha256((self.work / "source.bin").read_bytes()).hexdigest(),
                         self.digest)

    def test_tampering(self):
        self.cli("assemble")
        blob = self.dest.read_bytes()
        pkg = Package(self.dest)
        pkg.f.close()
        start, size, offset, *_ = pkg.d[sorted(PATCH_PATHS)[0]]
        for pos in (0, pkg.d["unchanged"][0], start + 12, start + size, offset + 16, offset + 32):
            with self.subTest(offset=pos):
                bad = bytearray(blob)
                bad[pos] ^= 1
                self.dest.write_bytes(bad)
                self.cli("validate", ok=False)

    def test_unknown_source(self):
        self.digest = "0" * 64
        self.assertIn("Unsupported input", self.cli("assemble", ok=False))
        self.assertFalse(self.dest.exists())

    def test_fail_closed(self):
        self.assertIn("assertions", self.cli("assemble", ok=False, optimize=True))
        next((self.work / "modified").rglob("*.gd")).unlink()
        self.assertIn("Unexpected patch set", self.cli("assemble", ok=False))
        self.assertFalse(self.dest.exists())

    def test_size_mismatch(self):
        self.cli("assemble")
        pkg = Package(self.dest)
        with pkg.f:
            blob = pkg.read(sorted(PATCH_PATHS)[0])
        with self.assertRaises(AssertionError):
            un(blob[:8] + struct.pack("<I", 1) + blob[12:])


if __name__ == "__main__":
    unittest.main()
