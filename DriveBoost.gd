extends Node

# The Long Drive 2026/12/25. No change to physics ticks, network traffic or save formats.
const ITEMS = "res://addons/tld_items/"
const HUMAN = "res://addons/alapok_human/human_model.gd"
const TYPES = {
	ITEMS+"tld_cacti.gd": "plants",
	HUMAN: "avatar",
	ITEMS+"tld_perf.gd": "perf", ITEMS+"tld_jerk_meter.gd": "jerk",
	ITEMS+"tld_dry_grass.gd": "grass", ITEMS+"tld_bottle_liquid.gd": "liquid",
	ITEMS+"tld_graphics.gd": "graphics"
}
var tracked := {}
var scheduled := {}
var timer := 0.0
var report := 0.0
var active := true
var hud: Label
var hud_time := 0.0
var pinned := false
var original_cap := -1
var original_vsync := -1
var plant_index := 0
var players := {}

func _unlock():
	# Do not change menu or background limits.
	if DisplayServer.get_name() == "headless":
		return
	if not get_window().has_focus() or get_tree().current_scene != get_node_or_null("/root/TldWorld"):
		_restore_limit()
		return
	if Engine.max_fps > 0 and Engine.max_fps < 240:
		original_cap = Engine.max_fps
		Engine.max_fps = 240
	var mode := DisplayServer.window_get_vsync_mode()
	if mode != DisplayServer.VSYNC_DISABLED:
		original_vsync = mode
		DisplayServer.window_set_vsync_mode(DisplayServer.VSYNC_DISABLED)

func _restore_limit():
	if original_cap >= 0 and Engine.max_fps == 240:
		Engine.max_fps = original_cap
	if original_vsync >= 0 and DisplayServer.window_get_vsync_mode() == DisplayServer.VSYNC_DISABLED:
		DisplayServer.window_set_vsync_mode(original_vsync)
	original_cap = -1
	original_vsync = -1

func _ready():
	if str(ProjectSettings.get_setting("application/config/version")) != "2026/12/25":
		print("[DriveBoost] Unsupported version. Disabled.")
		set_process(false)
		set_physics_process(false)
		set_process_input(false)
		return
	process_physics_priority = -1000
	process_priority = 90
	get_tree().node_added.connect(_added)
	print("[DriveBoost] Physics active. F10: stats, Ctrl+F10: toggle.")

func _added(n: Node):
	var script: Script = n.get_script()
	if script == null:
		return
	if script.resource_path == "res://addons/alapok_net/net_body.gd":
		n.ready.connect(_watch.bind(n), CONNECT_ONE_SHOT)
		return
	var kind = TYPES.get(script.resource_path)
	if kind != null:
		n.ready.connect(_register.bind(n, kind), CONNECT_ONE_SHOT)

func _register(n: Node, kind: String):
	if tracked.has(n):
		return
	tracked[n] = {"kind":kind, "saved":{}}
	if kind == "avatar":
		players[n] = true
	n.tree_exiting.connect(_remove.bind(n), CONNECT_ONE_SHOT)
	timer = 0.0

func _remove(n: Node):
	if tracked.has(n):
		_restore(n)
		tracked.erase(n)
		players.erase(n)
	if tracked.is_empty():
		_reset_view()

func _change(obj: Object, saved: Dictionary, key: String, value):
	if obj.get(key) == value:
		return
	if not saved.has(key):
		saved[key] = obj.get(key)
	obj.set(key, value)

func _restore(n: Node):
	var state: Dictionary = tracked[n]
	_release(n)
	for key in state.saved:
		n.set(key, state.saved[key])
	state.saved.clear()
	if state.get("listener", false):
		var cb := Callable(n, "_on_added")
		if not get_tree().node_added.is_connected(cb):
			get_tree().node_added.connect(cb)
		state.listener = false
	if state.has("mode"):
		n.process_mode = state.mode
		state.erase("mode")

func _reset_view():
	_restore_limit()

func _release(n: Node):
	if scheduled.erase(n):
		n.set_process(true)

func _limit(n: Node, hz: float):
	if hz <= 0:
		_release(n)
	elif scheduled.has(n):
		scheduled[n].period = 1.0 / hz
	elif n.is_processing():
		n.set_process(false)
		scheduled[n] = {"period":1.0 / hz, "dt":0.0}

func _tune():
	var cam := get_viewport().get_camera_3d()
	var graphics := false
	for n in tracked:
		var s: Dictionary = tracked[n]
		match s.kind:
			"perf", "jerk":
				if not s.has("mode"):
					s.mode = n.process_mode
					n.process_mode = Node.PROCESS_MODE_DISABLED
					var cb := Callable(n, "_on_added")
					if s.kind == "perf" and get_tree().node_added.is_connected(cb):
						get_tree().node_added.disconnect(cb)
						s.listener = true
			"graphics":
				graphics = true
			"plants":
				# Keep the streamer's own near-field queue running during travel.
				if not scheduled.has(n) and n.is_processing():
					_limit(n, 12.0)
					scheduled[n].plant = true
					scheduled[n].phase = plant_index * 0.004
					plant_index = (plant_index + 1) % 10
			"grass":
				_limit(n, 15.0)
			"liquid":
				var far := cam != null and cam.global_position.distance_squared_to(n.global_position) > 144.0
				_limit(n, 5.0 if far else 0.0)
			"avatar":
				var hz := 0.0
				if cam != null and is_instance_valid(n.controller) and n.controller.remote:
					var d2 := cam.global_position.distance_squared_to(n.controller.global_position)
					if d2 > 3600.0:
						hz = 10.0
					elif d2 > 400.0:
						hz = 20.0
					elif d2 > 64.0:
						hz = 30.0
				_limit(n, hz)
				if scheduled.has(n):
					_change(n, s.saved, "slower_far", false)
				elif s.saved.has("slower_far"):
					n.slower_far = s.saved.slower_far
					s.saved.clear()
	if graphics:
		_unlock()
	else:
		_reset_view()

func _process(delta: float):
	if hud != null:
		hud_time -= delta
		hud.visible = pinned or hud_time > 0
		if hud.visible and Engine.get_process_frames() % 6 == 0:
			hud.text = " DriveBoost %s  |  %d FPS  |  cap %s  |  %d asleep (%d vehicles) " % ["ON" if active else "OFF", Engine.get_frames_per_second(), str(Engine.max_fps) if Engine.max_fps else "off", parked.size() + resting.size(), parked_cars + resting.size()]
	if not active:
		return
	timer -= delta
	if timer <= 0:
		timer = 0.25
		_tune()
	for n in scheduled:
		if not n.can_process() or n.is_processing():
			continue
		var job: Dictionary = scheduled[n]
		job.dt += delta
		if job.has("plant"):
			# Serve queued near cells, colliders and current interactions on every frame.
			if n._queue.is_empty() and n._solid_queue.is_empty() and n._pressing.is_empty():
				var interval: float = job.period if n._far_queue.is_empty() else 0.028
				if job.dt < interval + job.phase:
					continue
				job.phase = 0.0
		if job.has("plant") or job.dt >= job.period:
			n.call("_process", job.dt)
			job.dt = 0.0

	report += delta
	if report >= 30.0:
		print("[DriveBoost] fps=", Engine.get_frames_per_second(), " tracked=", tracked.size(), " limited=", scheduled.size(), " sleeping=", parked.size(), " cars=", parked_cars, " resting=", resting.size())
		report = 0.0


func _input(e):
	if e is InputEventKey and e.pressed and not e.echo and e.keycode == KEY_F10 and not e.alt_pressed:
		get_viewport().set_input_as_handled()
		if hud == null:
			var layer := CanvasLayer.new()
			layer.layer = 110
			add_child(layer)
			hud = Label.new()
			hud.position = Vector2(12, 48)
			hud.mouse_filter = Control.MOUSE_FILTER_IGNORE
			hud.add_theme_constant_override("outline_size", 6)
			layer.add_child(hud)
		if not e.ctrl_pressed:
			pinned = not pinned
			hud_time = 0.0
			return
		hud_time = 3.0
		active = not active
		if not active:
			_wake_all()
			for n in tracked:
				_restore(n)
			_reset_view()
		timer = 0.0
		print("[DriveBoost] Active: ", active)


# Client replicas can sleep when their host state stops changing.
# On the host, coalesce only parked vehicle callbacks after Godot puts the body to sleep.
class Replica:
	var body: RigidBody3D
	var vehicle: bool
	var since := 0
	var anchor: Vector3
	var rotation: Quaternion
	var paused_car := false
	var asleep := false
	var owner: int

var replicas := {}
var parked := {}
var vehicles := {}
var resting := {}
var parked_cars := 0
var next_scan := 0
var waking: Array[Node] = []

func _watch(n: Node):
	var b := n.get_parent() as RigidBody3D
	if b == null or replicas.has(n):
		return
	var r := Replica.new()
	r.body = b
	r.vehicle = b.has_method("_wheels") and b.has_method("_may_nap")
	replicas[n] = r
	if r.vehicle:
		vehicles[n] = r
	b.sleeping_state_changed.connect(_sleep_changed.bind(n))
	n.owner_changed.connect(_authority_changed.bind(n))
	n.tree_exiting.connect(_forget.bind(n), CONNECT_ONE_SHOT)

func _sleep_changed(n: Node):
	var r: Replica = replicas.get(n)
	if r != null and not r.body.sleeping:
		_wake(n)

func _authority_changed(_peer, n: Node):
	_wake(n)
	if replicas.has(n):
		replicas[n].since = 0

func _forget(n: Node):
	_wake(n)
	var r: Replica = replicas[n]
	if is_instance_valid(r.body):
		r.body.sleeping_state_changed.disconnect(_sleep_changed.bind(n))
	n.owner_changed.disconnect(_authority_changed.bind(n))
	vehicles.erase(n)
	replicas.erase(n)

func _wake(n: Node):
	if resting.erase(n):
		var local: Replica = replicas[n]
		if is_instance_valid(local.body):
			local.body.set_physics_process(true)
		local.since = 0
		return
	var r: Replica = parked.get(n)
	if r == null:
		return
	parked.erase(n)
	r.asleep = false
	r.since = 0
	var b := r.body
	if r.paused_car:
		parked_cars -= 1
		if is_instance_valid(b):
			b.set_physics_process(true)
		r.paused_car = false
	# On ownership transfer the game restores its own settings.
	if not is_instance_valid(b) or n._saved.is_empty() or n.is_local_owner():
		return
	n.set_physics_process(true)
	b.can_sleep = false
	if not b.freeze:
		b.sleeping = false

func _wake_all():
	for n in resting.keys():
		_wake(n)
	for n in parked.keys():
		_wake(n)
	for r in replicas.values():
		r.since = 0

func _car_idle(b) -> bool:
	return (not b._riders and b._using.is_empty() and not b._terrain_wait
		and not b._load_frozen and not b.get("engine_on") and not b.get("cranking")
		and not b.get("ignition") and not b.get("lights_on")
		and b.driver() == null and b._may_nap())

func _near_player(pos: Vector3, eye: Vector3, limit2: float) -> bool:
	if pos.distance_squared_to(eye) < limit2:
		return true
	for avatar in players:
		var actor = avatar.controller
		if is_instance_valid(actor) and actor.global_position.distance_squared_to(pos) < limit2:
			return true
	return false

func _local_cars(dt: float, eye: Vector3, now: int):
	# A sleeping car remains in the solver. No forced sleep on the server.
	for n in vehicles:
		var r: Replica = vehicles[n]
		var b := r.body
		if not b.sleeping or b.freeze or not b.can_process() or b._remote or not b.is_inside_tree():
			r.since = 0
			if resting.has(n):
				_wake(n)
			continue
		if resting.has(n):
			if b.is_physics_processing() or _near_player(b.global_position, eye, 16.0) or not _car_idle(b):
				_wake(n)
				continue
			var elapsed: float = resting[n] + dt
			if elapsed >= 0.20:
				resting[n] = 0.0
				b.call("_physics_process", elapsed)
			else:
				resting[n] = elapsed
		elif now >= next_scan:
			if not b.is_physics_processing() or not _car_idle(b) or _near_player(b.global_position, eye, 25.0):
				r.since = 0
			elif r.since == 0:
				r.since = now
			elif now - r.since >= 1500:
				resting[n] = 0.0
				b.set_physics_process(false)

func _quiet(n) -> bool:
	return (n._has_net and not n._holder_id and not n._parked_id and n._carrier == null
		and n._push_sum.is_zero_approx() and n._net_lv.length_squared() < 0.0001
		and n._net_av.length_squared() < 0.0001)

func _consider(n, r: Replica, eye: Vector3, now: int):
	var b := r.body
	if (b.freeze or b.can_sleep or not n.can_process() or not n.is_physics_processing()
		or not n._saved.get("sleep", false) or n.is_local_owner() or not _quiet(n)):
		r.since = 0
		return
	var pos := b.global_position
	if (pos.distance_squared_to(eye) < 6.25 or b.linear_velocity.length_squared() > 0.0004
		or b.angular_velocity.length_squared() > 0.0004 or pos.distance_squared_to(n._net_pos) > 0.0004
		or (r.vehicle and (not b._remote or not _car_idle(b) or _near_player(pos, eye, 9.0)))):
		r.since = 0
		return
	if (r.since == 0 or r.anchor.distance_squared_to(n._net_pos) > 0.000025
		or absf(r.rotation.dot(n._net_rot)) < 0.999995):
		r.since = now
		r.anchor = n._net_pos
		r.rotation = n._net_rot
		return
	if now - r.since < 1200:
		return
	r.owner = n.owner_peer
	r.paused_car = r.vehicle and b.is_physics_processing()
	if r.paused_car:
		b.set_physics_process(false)
		parked_cars += 1
	# State reception and interpolation remain connected. Stop only the idle
	# correction tick, whose velocity writes would wake Godot every frame.
	n.set_physics_process(false)
	b.can_sleep = true
	b.sleeping = true
	r.asleep = true
	parked[n] = r

func _physics_process(dt: float):
	if not active or replicas.is_empty():
		return
	var camera := get_viewport().get_camera_3d()
	if camera == null:
		if not parked.is_empty() or not resting.is_empty():
			_wake_all()
		return
	var eye := camera.global_position
	var now := Time.get_ticks_msec()
	if not multiplayer.has_multiplayer_peer() or multiplayer.is_server():
		if not parked.is_empty():
			_wake_all()
		_local_cars(dt, eye, now)
		if now >= next_scan:
			next_scan = now + 250
		return
	if not resting.is_empty():
		_wake_all()
	for n in parked:
		var r: Replica = parked[n]
		var b := r.body
		if (not b.sleeping or b.freeze or n.is_physics_processing() or r.owner != n.owner_peer
			or b.global_position.distance_squared_to(eye) < 4.0 or not _quiet(n)
			or r.anchor.distance_squared_to(n._net_pos) > 0.000025
			or absf(r.rotation.dot(n._net_rot)) < 0.999995
			or (r.vehicle and (not b._remote or not _car_idle(b) or _near_player(b.global_position, eye, 6.25)))):
			waking.append(n)
	for n in waking:
		_wake(n)
	waking.clear()
	if now >= next_scan:
		next_scan = now + 250
		for n in replicas:
			var r: Replica = replicas[n]
			if not r.asleep:
				_consider(n, r, eye, now)

