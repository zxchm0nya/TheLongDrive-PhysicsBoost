"""Measure the generated cargo query preparation, without dispatching a physics query."""
import argparse
import csv
import statistics
import subprocess
from pathlib import Path

from probe import HERE, fragment, run

BASE = "5d9db411e10ef1548b60074f1266e0e63962dda6"


def variant(name, source):
    body = fragment(source, "var _db_queries", "func _scan")
    return f"""
class {name} extends RefCounted:
    var vehicle: Node3D
""" + "".join("    " + line for line in body.splitlines(True))


def benchmark(before, after):
    return ("""extends SceneTree
class Layers:
    const PROPS = 123
""" + variant("BaselineQuery", before) + variant("Candidate", after) + """
var zones: Array[AABB] = []
const STEPS = 25000
func _initialize():
    call_deferred("exercise")

func measure(obj, steps):
    var begin = Time.get_ticks_usec()
    for i in steps:
        for index in zones.size():
            obj._db_zone(index, zones[index])
    return Time.get_ticks_usec() - begin

func exercise():
    var vehicle := Node3D.new()
    root.add_child(vehicle)
    var a = BaselineQuery.new()
    var b = Candidate.new()
    a.vehicle = vehicle
    b.vehicle = vehicle
    for i in 8:
        zones.append(AABB(Vector3(i, 2, -3), Vector3(1, 2, 3)))
    var ids = {}
    for step in 256:
        vehicle.global_position = Vector3(step, -step, 1) if step < 128 else Vector3(-10000, 0, step)
        vehicle.rotation.y = step * 0.01
        zones[step % 8] = AABB(Vector3(step, 3, 5), Vector3(2, 3, 1 + step))
        for index in range(1 + step % 8):
            var x = a._db_zone(index, zones[index])
            var y = b._db_zone(index, zones[index])
            if not ids.has(index): ids[index] = y.shape.get_rid()
            if (x.transform != y.transform or x.collision_mask != y.collision_mask
                    or x.shape.size != y.shape.size or ids[index] != y.shape.get_rid()):
                print("FAIL parity ", step, " ", index)
                quit(1)
                return
    print("PARITY_OK")
    measure(a, 2000)
    measure(b, 2000)
    for i in 12:
        var reverse = i % 2 == 1
        var first = measure(b if reverse else a, STEPS)
        var second = measure(a if reverse else b, STEPS)
        print("ROW ", i, ",", "BA" if reverse else "AB", ",", STEPS * zones.size(),
            ",", second if reverse else first, ",", first if reverse else second)
    vehicle.free()
    print("PROBE_OK")
    quit()
""").expandtabs(4)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--godot", default="godot")
    parser.add_argument("--csv", type=Path)
    parser.add_argument("--control", action="store_true")
    args = parser.parse_args()
    base = subprocess.check_output(["git", "show", BASE + ":PhysicsLab/transform.py"],
                                   text=True, cwd=HERE, encoding="utf-8")
    current = (HERE / "transform.py").read_text(encoding="utf-8")
    output = run(benchmark(base, base if args.control else current), args.godot)
    print(output)
    rows = [line[4:].split(",") for line in output.splitlines() if line.startswith("ROW ")]
    if len(rows) != 12 or "PARITY_OK" not in output:
        raise RuntimeError("Incomplete benchmark")
    if args.csv:
        with args.csv.open("x", encoding="utf-8", newline="") as out:
            writer = csv.writer(out, lineterminator="\n")
            writer.writerow(["pair", "order", "calls_each", "base_us", "candidate_us"])
            writer.writerows(rows)
    medians = [statistics.median(int(row[col]) for row in rows) for col in (3, 4)]
    print("median us", medians, "paired median delta %",
          statistics.median(100 * (int(r[4]) / int(r[3]) - 1) for r in rows))


if __name__ == "__main__":
    main()
