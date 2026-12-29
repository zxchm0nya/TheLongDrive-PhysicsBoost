"""Audit a staged test run or compare two runs. Never overwrite historical CSVs."""
import argparse
import csv
import json
import math
import re
import statistics
import sys
from pathlib import Path


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def frame_stats(samples):
    ordered = sorted(samples)
    n = len(ordered)
    require(n and ordered[0] > 0, "invalid frame interval")
    return dict(frames=n, seconds=sum(ordered) / 1e6, fps=1e6 / statistics.mean(ordered),
                low1_fps=1e6 / statistics.mean(ordered[-math.ceil(n / 100):]),
                p95_ms=ordered[int(n * .95)] / 1000, p99_ms=ordered[int(n * .99)] / 1000)


def sensors(run, start, duration):
    points = [json.loads(line) for line in (run / "sensors.jsonl").read_text(encoding="utf-8-sig").splitlines()]
    points = [p for p in points if start <= p["unix_ms"] <= p["end_ms"] <= start + duration * 1000]
    require(points, "no complete telemetry samples inside window")
    data = {"sensor_samples": len(points)}
    for key in ("cpu_pct", "gpu_engine_pct", "gpu_dedicated_bytes"):
        keys = sorted(set.union(*(set(p[key]) for p in points)))
        if not keys or (key == "cpu_pct" and "_Total" not in keys):
            print(f"WARNING: {key} unavailable or incomplete", file=sys.stderr)
        data[key] = {k: statistics.mean(p[key][k] for p in points if p[key].get(k) is not None)
                     for k in keys if any(p[key].get(k) is not None for p in points)}
    data["process_ram_peak_bytes"] = max(p["process_ram_bytes"] for p in points)
    return data


def windows(lines, visual):
    rows = []
    samples = None
    for line in lines:
        if line.startswith("WINDOW "):
            _, index, start, count = line.split()
            require(samples is None and int(index) == len(rows), "window order")
            samples = []
            drawn = False
        elif line.startswith("FRAMES "):
            _, number, offset, raw = line.split()
            require(samples is not None and number == index and int(offset) == len(samples), "frame gap")
            samples.extend(map(int, raw.split(",")))
        elif line.startswith("DRAWN "):
            _, frames, _, steps = line.split()
            require(samples is not None and steps == count and int(frames) > 0, "no frames drawn")
            drawn = True
        elif line.startswith("RESULT "):
            fields = line.split()
            values = dict(zip(fields[::2], fields[1::2], strict=True))
            require(samples is not None and drawn and values["RESULT"] == index and
                    len(samples) == int(count), "incomplete frame data")
            require(visual == "solo" or values["peers"] == "2", "lost peer")
            row = frame_stats(samples)
            require(row["seconds"] >= 7 and abs(row["fps"] - float(values["fps"])) < .011 and
                    abs(row["p99_ms"] - float(values["p99_ms"])) < .0011, "frame summary mismatch")
            physics = float(values["physics_ms"])
            require(math.isfinite(physics) and physics >= 0, "invalid physics monitor")
            row.update(window=int(index), start_ms=int(start), physics_ms=physics,
                       asleep=int(values["asleep"]), peers=int(values["peers"]))
            rows.append(row)
            samples = None
    require(samples is None and len(rows) == 3, "expected three complete samples")
    return rows


def audit(run):
    meta = json.loads((run / "meta.json").read_text(encoding="utf-8-sig"))
    visual = meta["visual"]
    roles = ["host"] if visual == "solo" else ["host", "client"]
    logs = {}
    for role in roles:
        for ext in ("out", "err"):
            path = run / f"{role}.{ext}"
            lines = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
            for i, line in enumerate(lines, 1):
                if re.search(r"buffer_update|\bERROR\b|^FAIL\b|^SCRIPT ERROR|\bFATAL\b", line, re.I):
                    raise ValueError(f"{path.name}:{i} runtime failure, inspect local log")
                if re.search(r"\bWARN(?:ING)?\b", line, re.I):
                    print(f"WARNING: inspect {path.name}:{i}", file=sys.stderr)
            if ext == "out":
                logs[role] = lines
                marker = f"PATCH {str(not meta['stock']).lower()} CLIENT {str(role == 'client').lower()}"
                require(marker in lines and "PROFILE isolated" in lines, f"{role} profile or patch mismatch")
    require((run / "exits.ok").read_text().strip() == "ok", "missing clean process exits")
    host = logs["host"]
    finish = [line for line in host if line.startswith("FINISH ")]
    require("HOST_SEED 887220" in host and len(finish) == 1 and finish[0].endswith(" failures []"),
            "seed or finish mismatch")
    if visual != "solo":
        require("HOST 0" in host, "connection missing")
    if visual in ("drive", "none"):
        for event in ("begin", "end"):
            require(any(s.startswith(f"HANDOVER {event} ") and s.endswith(" failures 0") for s in host),
                    f"handover {event} missing or failed")
        if visual == "drive":
            require(any(s.startswith("DRIVE frames ") for s in host), "no driving frames")
    if visual in ("host", "client") and not meta["stock"]:
        require("WAKE attempted" in host, "no wake test target")
    require(not meta["diagnostic"], "separate rendering is diagnostic only")
    if visual in ("none", "link"):
        return meta, [], []
    lines = logs["client" if visual == "client" else "host"]
    scene = [s for s in lines if s.startswith(("CAMERA ", "SCENE "))]
    require(len(scene) == 2 and scene[0].startswith("CAMERA active true ") and
            scene[1].startswith("SCENE 887220 (1920, 1080) viewport (1920, 1080) shadow true ") and
            " physics 60 driver " in scene[1], "scene, camera or physics mismatch")
    rows = windows(lines, visual)
    for row in rows:
        if meta["telemetry"]:
            row.update(sensors(run, row["start_ms"], row["seconds"]))
    return meta, scene, rows


def compare(runs):
    checked = [audit(run) for run in runs]
    if len(checked) == 2:
        (a, scene_a, left), (b, scene_b, right) = checked
        require(a["sha"] != b["sha"], "identical EXEs")
        require("video" in a["hashes"], "comparison requires an explicit matching video preset")
        require(left and right and scene_a == scene_b and
                {k: v for k, v in a.items() if k not in ("sha", "stock")} ==
                {k: v for k, v in b.items() if k not in ("sha", "stock")}, "incompatible runs")
        require([r["peers"] for r in left] == [r["peers"] for r in right], "peer count mismatch")
        for key in ("fps", "low1_fps", "p95_ms", "p99_ms", "physics_ms"):
            x, y = [statistics.mean(r[key] for r in series) for series in (left, right)]
            print(f"{key} {x:.3f} -> {y:.3f}", file=sys.stderr)
    return [dict(tag=path.name, role=m["visual"], sha=m["sha"], **row)
            for path, (m, _, rows) in zip(runs, checked) for row in rows]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("run", type=Path)
    parser.add_argument("other", nargs="?", type=Path)
    args = parser.parse_args()
    rows = compare([args.run, args.other] if args.other else [args.run])
    if rows:
        writer = csv.DictWriter(sys.stdout, fieldnames=rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: json.dumps(v) if isinstance(v, dict) else v for k, v in row.items()})
    else:
        print("Functional run passed")
