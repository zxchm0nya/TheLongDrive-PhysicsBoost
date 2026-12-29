"""Check ordering of injected wake hooks, with a synthetic method body per event."""
import argparse
import ast

from probe import HERE, run, sleep_probe

EVENTS = {
    "_authority_changed": ["false", "true"],
    "_pushed_here": ["Vector3.RIGHT, Vector3.ZERO"],
    "nudge": ["Vector3.UP, Vector3.ZERO"],
    "receive_push": ["Vector3.LEFT, Vector3.ZERO"],
    "on_origin_shift": ["Vector3(4096,0,-4096)"],
}


def event_hooks(source):
    # Read the actual list and injected statement, fail on a changed contract.
    loop, = (n for n in ast.parse(source).body if isinstance(n, ast.For)
             and isinstance(n.target, ast.Name) and n.target.id == "fn")
    call, = loop.body
    if not isinstance(call, ast.Expr) or ast.unparse(call.value.func) != "after":
        raise ValueError("expected wake injection after a method signature")
    arg, statement = call.value.args
    if ast.unparse(arg) != "fn":
        raise ValueError("missing wake injection")
    methods = {}
    for signature in ast.literal_eval(loop.iter):
        key = signature.split("(")[0].split()[1]
        methods[key] = signature + "\n" + ast.literal_eval(statement) + "\n    observe()\n"
    if methods.keys() != EVENTS.keys():
        raise ValueError("unexpected wake hooks")
    return "".join(methods.values())


def exercise(source):
    prefix = sleep_probe(source).split("func _initialize():")[0]
    calls = [f"{method}({params})" for method, variants in EVENTS.items() for params in variants]
    cases = "".join(f"        {i}: {call}\n" for i, call in enumerate(calls))
    return (prefix + event_hooks(source) + """
const DT = 1.0 / 60.0
var clean = true
var observed = 0

func observe():
    observed += 1
    if _db_napping or _db_idle != 0.0 or rigid.sleeping or rigid.can_sleep:
        clean = false

func fire(which):
    match which:
""" + cases + """
func _initialize():
    call_deferred("exercise")

func exercise():
    var earliest = 999
    var latest = 0
    rigid = Replica.new()
    root.add_child(rigid)
    for event in 6:
        for phase in 13:
            _db_idle = 0.0
            _db_probe = 0.0
            for i in 39 + phase:
                _db_can_rest(DT)
            fire(event)
            var ticks = 0
            while not _db_napping and ticks < 120:
                ticks += 1
                _db_can_rest(DT)
            earliest = mini(earliest, ticks)
            latest = maxi(latest, ticks)
            if not _db_napping or not rigid.sleeping:
                clean = false
            fire(event)
            fire((event + 1) % 6)
    print("wake callbacks ", observed, " clean before body ", clean,
        " sleep ticks [", earliest, ", ", latest, "]")
    rigid.free()
    if not clean or observed != 234 or earliest < 84 or earliest != latest:
        print("FAIL wake order or stale pre-event time")
        quit(1)
        return
    print("PROBE_OK")
    quit()
""").expandtabs(4)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--godot", default="godot")
    args = parser.parse_args()
    print(run(exercise((HERE / "transform.py").read_text(encoding="utf-8")), args.godot))
