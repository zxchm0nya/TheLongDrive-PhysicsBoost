"""Exercise the CLI scripts on an artificial embedded package in a private directory."""
import hashlib
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

from pack import SOURCE_SHA256, PATCH_PATHS, Package, un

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

    @unittest.skipUnless(sys.platform == "linux" and shutil.which("pwsh"), "Linux pwsh fixture")
    def test_build_entry(self):
        # Exercise the real PowerShell entry, process boundaries and assembly.
        # The test tool only checks invocation. The fixture already contains
        # artificial scripts and bytecode, so no recovery or compilation occurs.
        lab = self.work / "project"
        lab.mkdir()
        source = self.work / "input copy"
        source.mkdir()
        exe = source / "TheLongDrive.exe"
        shutil.copyfile(self.work / "source.bin", exe)
        for lib in ("libgodotsteam.windows.template_release.x86_64.dll",
                    "libwebrtc_native.windows.template_release.x86_64.dll", "steam_api64.dll"):
            (source / lib).write_bytes(b"fixture")
        for folder in ("compiled", "verify", "modified"):
            shutil.copytree(self.work / folder, lab / folder)
        for filename in ("rebuild.ps1", "gdre.ps1", "pack.py", "assemble.py", "validate.py"):
            code = (HERE / filename).read_text(encoding="utf-8")
            (lab / filename).write_text(code.replace(SOURCE_SHA256, self.digest), encoding="utf-8")
        (lab / "transform.py").write_text("print('synthetic transform')\n")
        (lab / "tools").mkdir()
        fake = lab / "tools/gdre_tools.exe"
        fake.write_text("""#!/usr/bin/env python3
import os, sys
from pathlib import Path
assert Path(os.environ["APPDATA"]) == Path.cwd() / "gdre-profile"
assert os.environ["LOCALAPPDATA"] == os.environ["APPDATA"]
assert sys.argv[1] == "--headless"
if sys.argv[2].startswith("--recover="):
    assert sys.argv[2][10:] == os.environ["PHYSICSLAB_SOURCE_EXE"]
    assert sys.argv[-1] == "--output=src"
else:
    assert len(set(arg for arg in sys.argv if arg.startswith("--compile="))) == 10
    assert sys.argv[-2] == "--bytecode=ebc36a7"
with open("calls", "a") as out:
    print(sys.argv[-1],file=out)
""")
        fake.chmod(0o700)
        command = """
$ErrorActionPreference='Stop'
$env:PHYSICSLAB_SOURCE_EXE='sentinel'
$env:APPDATA='untouched'
$location=$PWD.Path
./project/rebuild.ps1 -SourceDir './input copy'
if ($env:APPDATA -ne 'untouched' -or $env:PHYSICSLAB_SOURCE_EXE -ne 'sentinel' -or $location -ne $PWD.Path) {throw 'leaked state'}
"""
        def build():
            return subprocess.run(["pwsh", "-NoProfile", "-Command", command], cwd=self.work,
                                  text=True, capture_output=True, timeout=30)
        result = build()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((lab / "calls").read_text().splitlines(),
                         ["--output=src", "--output=verify", "--output=compiled"])
        self.assertIn("Unchanged records: 1", (lab / "build/validation.txt").read_text())
        self.assertEqual(hashlib.sha256(exe.read_bytes()).hexdigest(), self.digest)
        exe.write_bytes(b"unknown")
        self.assertNotEqual(build().returncode, 0)
        self.assertEqual(len((lab / "calls").read_text().splitlines()), 3)


if __name__ == "__main__":
    unittest.main()
