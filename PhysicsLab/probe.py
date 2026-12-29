"""Run only our transform fragments on synthetic Godot nodes. No game required."""
import argparse
import ast
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent


def fragment(source, start, end):
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            body = node.value
            if start in body and end in body:
                return body[body.index(start):body.index(end, body.index(start))]
    raise ValueError(f"Missing patch fragment {start}")


def run(script, engine="godot"):
    with tempfile.TemporaryDirectory() as work:
        Path(work, "project.godot").write_text('config_version=5\n')
        Path(work, "probe.gd").write_text(script, encoding="utf-8")
        proc = subprocess.run([engine, "--headless", "--path", work, "--script", "probe.gd"],
                              cwd=work, text=True, capture_output=True, timeout=90)
        if proc.returncode or proc.stderr or "PROBE_OK" not in proc.stdout:
            raise RuntimeError(proc.stdout + proc.stderr)
        return proc.stdout


def sleep_probe(source):
    rest = fragment(source, "const DB_REVISION", "func _enter_tree")
    idle = fragment(source, "func _db_vehicle_idle", "func _nap")
    return """extends SceneTree
var rigid
var _saved = {"sleep": true}
var _has_net = true
var _holder_id = 0
var _parked_id = 0
var _parked_saved = {}
var _carrier
var _net_lv = Vector3.ZERO
var _net_av = Vector3.ZERO
var _net_pos = Vector3.ZERO
var _net_rot = Quaternion.IDENTITY
""" + rest + """
class Replica extends Node3D:
    var can_sleep = false
    var sleeping = false
    var freeze = false
    var linear_velocity = Vector3.ZERO
    var angular_velocity = Vector3.ZERO
    var _remote = true
    var _terrain_wait = false
    var _load_frozen = false
    var _under_hold = false
    var _riders = 0
    var _near_it = false
    var horn_button = false
    var horn_on = false
    var _load_hold = 0.0
    var _using = []
    var occupant
    func driver(): return occupant
    func is_pushed(): return false
    func _may_nap(): return true
""" + "".join("    " + line for line in idle.splitlines(True)) + """
func _initialize():
    call_deferred("exercise")

func exercise():
    for event in ["driver", "passenger", "use", "near", "carried", "attached", "physics", "push", "owner", "shift"]:
        rigid = Replica.new()
        root.add_child(rigid)
        for i in 120:
            _db_can_rest(1.0 / 60)
        if not _db_napping or not rigid.sleeping:
            print("FAIL setup ", event)
            quit(2)
            return
        match event:
            "driver": rigid.occupant = self
            "passenger": rigid._riders = 1
            "use": rigid._using.append(1)
            "near": rigid._near_it = true
            "carried": rigid.set_meta("carried_by", 1)
            "attached": rigid.set_meta("attached_to", 1)
            "physics": rigid.set_meta("keep_physics", true)
            "push": rigid.sleeping = false
            "owner": rigid._remote = false
            "shift": _db_wake()
        if _db_can_rest(1.0 / 60) or _db_napping or rigid.can_sleep or rigid.sleeping:
            print("FAIL stale sleep ", event)
            quit(1)
            return
        print("PASS ", event)
        rigid.free()
    print("PROBE_OK")
    quit()
"""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--godot", default="godot")
    args = parser.parse_args()
    current = (HERE / "transform.py").read_text(encoding="utf-8")
    print(run(sleep_probe(current).expandtabs(4), args.godot))


if __name__ == "__main__":
    main()
