"""Compile the project test driver against synthetic interfaces and run its frame sampler."""
from probe import HERE, run
from textwrap import indent
from results import handover, windows

MOCK = """extends Node
class Vehicle extends RigidBody3D:
    var occupant
    func driver(): return occupant
class Seat extends RefCounted:
    var vehicle
class Actor extends RefCounted:
    var seat
class Net:
    const NAME_SETTING = ""
    const PASSWORD_SETTING = ""
    static var players = {1:1, 2:2}
    static var entities = {}
    static func add_backend(_b): pass
    static func host(_b): return 0
    static func player_node(_p): return players[2]
    static func is_online(): return true
class Settings:
    static func set_value(_key, _v): pass
var client_mode = false
var PORT = 0
var WORLD = ""
var world_seed = 887220
var _client_peer = 1
var passed = 0
var failed = []
func world(): return self
func me(): return Net.players[1]
func _run_client(): pass
func _seconds(_t): pass
func _wait_for(_cb,_seconds=0.0): return true
func check(_name,_result): pass
func ask(_cmd,_args=[],_seconds=0.0): return null
func _their_things(): return true
func _finish(_result): pass
func _t_start_car(): pass
func _t_look(): pass
func _t_tyre_of(_a,_b): pass
func _t_car_handover(): pass
func _t_car_cargo(): pass
func _client_do(_cmd,_args): return null
func _process(_dt): pass
"""


def main():
    driver = (HERE / "check.gd").read_text(encoding="utf-8").split("\n", 1)[1]
    # Replace only the bootstrap. Keep actual sample lengths and frame logging.
    driver = driver.replace("func _ready():", "func _unused_ready():")
    script = """extends SceneTree
func _initialize():
    call_deferred("exercise")

func exercise():
    var mock = GDScript.new()
    mock.source_code = %r
    if mock.reload() != OK:
        quit(2)
        return
    var lab = mock.Lab.new()
    root.add_child(lab)
    var vehicle = mock.Base.Vehicle.new()
    var host = mock.Base.Actor.new()
    var client = mock.Base.Actor.new()
    mock.Base.Net.players = {1:host, 2:client}
    print("HANDOVER begin 0 failures 0")
    vehicle.occupant = host
    var seat = mock.Base.Seat.new()
    seat.vehicle = vehicle
    host.seat = seat
    lab._lab_record_seats()
    host.seat = null
    lab._lab_record_seats()
    vehicle.occupant = client
    client.seat = seat
    lab._lab_record_seats()
    print("HANDOVER end ", Time.get_ticks_msec(), " failures 0")
    print("FINISH synthetic failures []")
    vehicle.free()
    var camera = Camera3D.new()
    lab.add_child(camera)
    camera.make_current()
    var sun = DirectionalLight3D.new()
    sun.name = "Sun"
    sun.shadow_enabled = true
    lab.add_child(sun)
    await lab._sample()
    print("PROBE_OK")
    quit()
""" % ("extends RefCounted\nclass Base:\n" + indent(MOCK, "    ") + "\nclass Lab extends Base:\n" + indent(driver.expandtabs(4), "    "))
    output = run(script)
    # Headless deliberately cannot pass the rendered-run check.
    lines = output.splitlines()
    handover(lines)
    print("PASS synthetic transition host -> empty -> client")
    if any(s.startswith("FAIL ") and s != "FAIL vsync" for s in lines):
        raise RuntimeError([s for s in lines if s.startswith("FAIL ")])
    try:
        windows(lines, "client")
    except ValueError as exc:
        if str(exc) != "no frames drawn":
            raise
    else:
        raise RuntimeError("expected headless run to be rejected")
    print("PASS headless rejected, sampler completed", sum(s.startswith("FRAMES ") for s in lines), "chunks")


if __name__ == "__main__":
    main()
