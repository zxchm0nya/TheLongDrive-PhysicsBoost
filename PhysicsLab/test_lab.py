"""Contract tests. All executables, logs, settings and sensor values here are synthetic."""
from contextlib import redirect_stderr
from io import StringIO
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from results import audit, compare, frame_stats

HERE = Path(__file__).resolve().parent


class Lab(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.a = self.fixture("a")
        self.b = self.fixture("b")

    def fixture(self, name):
        run = self.root / name
        run.mkdir()
        (run / "meta.json").write_text(json.dumps(dict(visual="client", sha=name*64, stock=False,
                                                      telemetry=False, diagnostic=False, hashes={'video':'fixed'})))
        (run / "exits.ok").write_text("ok")
        for role in ("host", "client"):
            (run / f"{role}.err").touch()
        (run / "host.out").write_text("PROFILE isolated\nPATCH true CLIENT false\nHOST_SEED 887220\n"
                                      "HOST 0\nWAKE attempted\nFINISH 5 failures []\n")
        lines = ["PROFILE isolated", "PATCH true CLIENT true", "CAMERA active true fov 75",
                 "SCENE 887220 (1920, 1080) viewport (1920, 1080) shadow true physics 60 driver synthetic"]
        for i in range(3):
            lines.append(f"WINDOW {i} {i*8000} 700")
            for j in range(0, 700, 64):
                lines.append(f"FRAMES {i} {j} " + ",".join(["10000"] * min(64, 700-j)))
            lines.extend(["DRAWN 700 steps 700", f"RESULT {i} fps 100 p99_ms 10 physics_ms 2 asleep 1 peers 2"])
        (run / "client.out").write_text("\n".join(lines))
        return run

    def update(self, **kw):
        file = self.a / "meta.json"
        file.write_text(json.dumps({**json.loads(file.read_text()), **kw}))

    def test_stats(self):
        data = frame_stats([10_000]*99 + [50_000])
        self.assertEqual((data["low1_fps"], data["p95_ms"], data["p99_ms"]), (20, 10, 50))
        self.assertEqual(len(compare([self.a, self.b])), 6)

    def test_runtime_failures(self):
        for log, failure in [("host.err", "ERROR: buffer_update"), ("client.err", "SCRIPT ERROR"),
                             ("host.out", "FAIL seat"), ("client.out", "FAIL camera")]:
            with self.subTest(log=log):
                path = self.a / log
                original = path.read_text()
                path.write_text(original + "\n" + failure)
                with self.assertRaisesRegex(ValueError, "runtime failure"):
                    audit(self.a)
                path.write_text(original)

    def test_reject_bad_samples(self):
        path = self.a / "client.out"
        text = path.read_text()
        for bad in ("FRAMES 0 64", "physics 60 ", "PROFILE isolated", "DRAWN 700", "peers 2"):
            with self.subTest(bad=bad):
                path.write_text(text.replace(bad, bad[:-1] + "0" if bad != "DRAWN 700" else "DRAWN 0"))
                with self.assertRaises(ValueError):
                    audit(self.a)

    def test_settings_and_renderer(self):
        self.update(hashes={"video": "different"})
        with self.assertRaisesRegex(ValueError, "incompatible"):
            compare([self.a, self.b])
        self.update(diagnostic=True)
        with self.assertRaisesRegex(ValueError, "diagnostic"):
            audit(self.a)

    def test_handover(self):
        self.update(visual="none")
        with self.assertRaisesRegex(ValueError, "handover"):
            audit(self.a)
        host = self.a / "host.out"
        template = host.read_text()
        begin = "HANDOVER begin 123 failures 0"
        before = "HANDOVER seats 124 D-"
        after = "HANDOVER seats 300 -D"
        end = "HANDOVER end 500 failures 0"
        for trace in ([begin, end], [begin, before, end], [begin, after, end],
                      [end, before, after, begin], [begin, before, after, end, end],
                      [begin, before, after.replace("300", "90"), end]):
            with self.subTest(trace=trace):
                host.write_text(template.replace("FINISH", "\n".join(trace) + "\nFINISH"))
                with self.assertRaisesRegex(ValueError, "handover"):
                    audit(self.a)
        host.write_text(template.replace("FINISH", "\n".join([begin, before, after, end]) + "\nFINISH"))
        audit(self.a)

    def test_invalid_windows(self):
        path = self.a / "client.out"
        text = path.read_text()
        for source, replacement in [("WINDOW 1 8000", "WINDOW 1 4000"),
                                    ("DRAWN 700 steps 700", "DRAWN 700 steps 700\nDRAWN 700 steps 700"),
                                    ("DRAWN 700 steps 700", "DRAWN 700 invalid 700"),
                                    ("RESULT 0 fps 100", "RESULT 0 fps 1 fps 100")]:
            with self.subTest(replacement=replacement):
                path.write_text(text.replace(source, replacement))
                with self.assertRaises(ValueError):
                    audit(self.a)

    def test_sensor_alignment(self):
        self.update(telemetry=True)
        points = [dict(unix_ms=i, end_ms=i+100, cpu_pct={"_Total": 20, "0": 30},
                       gpu_engine_pct={"3D": 44}, gpu_dedicated_bytes={"0": 1024},
                       process_ram_bytes=i, available_mb=128) for i in (1000, 6990, 8200, 16100)]
        (self.a / "sensors.jsonl").write_text("\n".join(map(json.dumps, points)))
        rows = audit(self.a)[2]
        self.assertEqual([r["process_ram_peak_bytes"] for r in rows], [1000, 8200, 16100])

    def test_sensor_gaps(self):
        self.update(telemetry=True)
        points = [dict(unix_ms=i, end_ms=i+50, cpu_pct={"_Total": 25, "0": 32},
                       gpu_engine_pct={"3D": 0}, gpu_dedicated_bytes={"0": 8000},
                       process_ram_bytes=500, available_mb=200) for i in (100, 1200, 8100, 16100)]
        points[1]["cpu_pct"]["0"] = None
        points[1]["gpu_engine_pct"] = {}
        points[1]["available_mb"] = None
        file = self.a / "sensors.jsonl"
        file.write_text("\n".join(map(json.dumps, points)))
        with redirect_stderr(StringIO()) as err:
            rows = audit(self.a)[2]
        self.assertIn("incomplete telemetry", err.getvalue())
        self.assertEqual(rows[0]["gpu_engine_pct_counts"], {"3D": 1})
        self.assertEqual(rows[0]["gpu_engine_pct"]["3D"], 0)
        self.assertEqual(rows[0]["cpu_pct"]["0"], 32)
        self.assertIn("available RAM", rows[0]["sensor_gaps"])
        self.assertEqual(rows[1]["sensor_gaps"], "")
        file.write_text("\n".join(map(json.dumps, reversed(points))))
        with self.assertRaisesRegex(ValueError, "telemetry order"):
            audit(self.a)
        points[0]["gpu_engine_pct"]["3D"] = float("nan")
        file.write_text("\n".join(map(json.dumps, points)))
        with self.assertRaisesRegex(ValueError, "invalid sensor"):
            audit(self.a)

    @unittest.skipUnless(shutil.which("pwsh"), "requires pwsh 7.4+")
    def test_powershell_entry(self):
        for file in ("test.ps1", "check.gd", "loop.gd", "telemetry.ps1"):
            shutil.copyfile(HERE / file, self.root / file)
        build = self.root / "build"
        build.mkdir()
        for name in ("TheLongDrive.exe", "libgodotsteam.windows.template_release.x86_64.dll",
                     "libwebrtc_native.windows.template_release.x86_64.dll", "steam_api64.dll"):
            (build / name).write_bytes(name.encode())
        sha = hashlib.sha256(b"TheLongDrive.exe").hexdigest()
        report = (HERE / "validation.txt").read_text().split("Physics SHA256")[0]
        (build / "validation.txt").write_text(report + "Physics SHA256 " + sha)
        cmd = ["pwsh", "-NoProfile", "-File", "test.ps1", "synthetic", "client", "-PrepareOnly"]
        def prepare(args):
            return subprocess.run(args, cwd=self.root, text=True, capture_output=True, timeout=20)
        result = prepare(cmd)
        self.assertEqual(result.returncode, 0, result.stderr)
        run = self.root / "runs/synthetic"
        for role in ("host", "client"):
            self.assertTrue((run / role / "profile").is_dir())
            self.assertEqual((run / role / "TheLongDrive.exe").read_bytes(), b"TheLongDrive.exe")
        self.assertNotEqual(prepare(cmd).returncode, 0)
        (build / "TheLongDrive.exe").write_bytes(b"stale")
        cmd[4] = "stale"
        self.assertNotEqual(prepare(cmd).returncode, 0)
        self.assertFalse((self.root / "runs/stale").exists())


if __name__ == "__main__":
    unittest.main()
