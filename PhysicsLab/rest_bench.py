"""Alternate the old and candidate sleeping-replica guard inside one Godot process."""
import argparse
import csv
import statistics
import subprocess
from pathlib import Path
from textwrap import indent

from probe import HERE, run, sleep_probe

BASE = "d4f1b1193d5ab45f2cbaa745f7c8e5a7e3751c69"


def variant(name, source):
    body = sleep_probe(source).split("class Replica")[0].split("\n", 1)[1]
    return f"class {name} extends RefCounted:\n" + indent(body.expandtabs(4), "    ")


def script(base, new):
    vehicle = sleep_probe(base).split("class Replica")[1].split("func _initialize")[0]
    return ("extends SceneTree\n" + variant("Before", base) + variant("After", new)
            + "class Replica" + vehicle + """
class Prop extends Node3D:
    var sleeping = false
    var freeze = false
    var can_sleep = false
    var linear_velocity = Vector3.ZERO
    var angular_velocity = Vector3.ZERO

const DT = 1.0 / 60
const CALLS = 100000

func measure(guard, count):
    var start = Time.get_ticks_usec()
    for i in count:
        if not guard._db_can_rest(DT):
            return -1
    return Time.get_ticks_usec() - start

func _initialize():
    call_deferred("exercise")

func exercise():
    for kind in ["prop", "vehicle"]:
        var a = Before.new()
        var b = After.new()
        for guard in [a,b]:
            guard.rigid = Prop.new() if kind == "prop" else Replica.new()
            root.add_child(guard.rigid)
        for i in 1200:
            for guard in [a,b]:
                match i % 400:
                    110: guard.rigid.set_meta("keep_physics", true)
                    115: guard.rigid.remove_meta("keep_physics")
                    230:
                        if kind == "vehicle": guard.rigid._riders = 1
                        else: guard._holder_id = 1
                    235:
                        if kind == "vehicle": guard.rigid._riders = 0
                        else: guard._holder_id = 0
            var x = a._db_can_rest(DT)
            var y = b._db_can_rest(DT)
            if (x != y or a._db_probe != b._db_probe or a._db_idle != b._db_idle
                or a._db_napping != b._db_napping or a.rigid.can_sleep != b.rigid.can_sleep
                or a.rigid.sleeping != b.rigid.sleeping or (i % 400 in [110,230] and y)):
                print("FAIL ", kind, " step ", i)
                quit(1)
                return
        measure(a, 10000)
        measure(b, 10000)
        for pair in 12:
            var reverse = pair % 2 == 1
            var first = measure(b if reverse else a, CALLS)
            var second = measure(a if reverse else b, CALLS)
            if mini(first, second) <= 0:
                quit(2)
                return
            print("ROW ", kind, ",", pair, ",", "BA" if reverse else "AB", ",", CALLS,
                ",", second if reverse else first, ",", first if reverse else second)
        a.rigid.free()
        b.rigid.free()
    print("PROBE_OK")
    quit()
""").expandtabs(4)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--godot", default="godot")
    parser.add_argument("--control", action="store_true")
    parser.add_argument("--csv", type=Path)
    args = parser.parse_args()
    base = subprocess.check_output(["git", "show", BASE + ":PhysicsLab/transform.py"],
                                   text=True, cwd=HERE, encoding="utf-8")
    # Rebuild the rejected experiment in memory only.
    new = base if args.control else base.replace('("_db_vehicle_idle")', '(&"_db_vehicle_idle")')
    raw = run(script(base, new), args.godot)
    rows = [line[4:].split(",") for line in raw.splitlines() if line.startswith("ROW ")]
    for kind in ("prop", "vehicle"):
        group = [row for row in rows if row[0] == kind]
        if [int(row[1]) for row in group] != list(range(12)):
            raise RuntimeError("missing measurements")
        print(kind, "median us", [statistics.median(int(r[i]) for r in group) for i in (4, 5)],
              "paired %", statistics.median(100 * (int(r[5]) / int(r[4]) - 1) for r in group),
              "wins", sum(int(r[5]) < int(r[4]) for r in group))
    if args.csv:
        with args.csv.open("x", encoding="utf-8", newline="") as out:
            writer = csv.writer(out, lineterminator="\n")
            writer.writerow(["body", "pair", "order", "calls_each", "base_us", "candidate_us"])
            writer.writerows(rows)
