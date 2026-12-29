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
    previous = -1
    for point in points:
        require(previous < point["unix_ms"] <= point["end_ms"], "telemetry order or clock change")
        previous = point["end_ms"]
    points = [p for p in points if start <= p["unix_ms"] and p["end_ms"] <= start + duration * 1000]
    require(points, "no complete telemetry samples inside window")
    data = {"sensor_samples": len(points)}
    missing = {issue for p in points for issue in p.get("unavailable", [])}

    def readings(values, label):
        present = [v for v in values if v is not None]
        require(all(type(v) in (int, float) and math.isfinite(v) and v >= 0 for v in present),
                f"invalid sensor reading in {label}")
        if len(present) != len(points):
            missing.add(label)
        return present

    for key in ("cpu_pct", "gpu_engine_pct", "gpu_dedicated_bytes"):
        keys = sorted(set.union(*(set(p[key]) for p in points)))
        if not keys or (key == "cpu_pct" and ("_Total" not in keys or len(keys) < 2)):
            missing.add(key)
        data[key] = {}
        data[key + "_counts"] = {}
        for k in keys:
            samples = readings([p[key].get(k) for p in points], key)
            data[key + "_counts"][k] = len(samples)
            if samples:
                data[key][k] = statistics.mean(samples)
    data["process_ram_peak_bytes"] = max(readings([p["process_ram_bytes"] for p in points], "process RAM"))
    available = readings([p.get("available_mb") for p in points], "available RAM")
    data["available_ram_min_mb"] = min(available, default=None)
    data["sensor_gaps"] = ", ".join(sorted(missing))
    if missing:
        print(f"WARNING: incomplete telemetry at {start}: {data['sensor_gaps']}", file=sys.stderr)
    return data


def windows(lines, visual):
    rows = []
    samples = None
    for line in lines:
        if line.startswith("WINDOW "):
            _, index, start, count = line.split()
            require(samples is None and int(index) == len(rows), "window order")
            if rows:
                previous = rows[-1]
                # UTC is recorded to milliseconds. Allow rounding at the boundary.
                require(int(start) + 1 >= previous["start_ms"] + previous["seconds"] * 1000,
                        "overlapping windows or clock change")
            samples = []
            drawn = False
        elif line.startswith("FRAMES "):
            _, number, offset, raw = line.split()
            require(samples is not None and number == index and int(offset) == len(samples), "frame gap")
            samples.extend(map(int, raw.split(",")))
        elif line.startswith("DRAWN "):
            _, frames, label, steps = line.split()
            require(samples is not None and not drawn and label == "steps" and len(samples) == int(count),
                    "invalid draw marker")
            require(steps == count, "step count mismatch")
            drawn = True
        elif line.startswith("RESULT "):
            fields = line.split()
            values = dict(zip(fields[::2], fields[1::2], strict=True))
            require(len(values) * 2 == len(fields), "duplicate result fields")
            require(samples is not None and drawn and values["RESULT"] == index and
                    len(samples) == int(count), "incomplete frame data")
            require(visual == "solo" or values["peers"] == "2", "lost peer")
            row = frame_stats(samples)
            require(row["seconds"] >= 7 and abs(row["fps"] - float(values["fps"])) < .011 and
                    abs(row["p99_ms"] - float(values["p99_ms"])) < .0011, "frame summary mismatch")
            physics = float(values["physics_ms"])
            require(math.isfinite(physics) and physics >= 0, "invalid physics monitor")
            row.update(drawn_frames=int(frames), drawn_fps=int(frames) / row["seconds"],
                       window=int(index), start_ms=int(start), physics_ms=physics,
                       asleep=int(values["asleep"]), peers=int(values["peers"]))
            rows.append(row)
            samples = None
    require(samples is None and len(rows) == 3, "expected three complete samples")
    require(all(row["drawn_frames"] > 0 for row in rows), "no frames drawn")
    return rows


def handover(host):
    """Require ordered host-side evidence in addition to the inherited test result."""
    events = [line for line in host if line.startswith(("HANDOVER ", "FINISH "))]
    require(len(events) >= 5 and events[-1].startswith("FINISH "), "handover trace incomplete")
    begin = re.fullmatch(r"HANDOVER begin (\d+) failures 0", events[0])
    end = re.fullmatch(r"HANDOVER end (\d+) failures 0", events[-2])
    require(begin and end, "handover boundary missing or failed")
    previous = int(begin[1])
    observed_host = transferred = False
    for line in events[1:-2]:
        seat = re.fullmatch(r"HANDOVER seats (\d+) ([-SD])([-SD])", line)
        require(seat and previous <= int(seat[1]) <= int(end[1]), "handover event order")
        previous = int(seat[1])
        if seat[2] == "D" and seat[3] != "D":
            observed_host = True
        if observed_host and seat[2] != "D" and seat[3] == "D":
            transferred = True
    require(transferred, "handover unconfirmed: need host then client driving")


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
        handover(host)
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
