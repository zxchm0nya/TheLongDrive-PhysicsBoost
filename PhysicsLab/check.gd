extends "res://tests/tld_net/tld_net_tests.gd"

func _ready():
	var expected_dir := OS.get_environment("APPDATA").replace("\\", "/").path_join("profile")
	if OS.get_user_data_dir().replace("\\", "/").simplify_path().to_lower() != expected_dir.simplify_path().to_lower():
		print("FAIL profile isolation")
		get_tree().quit(5)
		return
	print("PROFILE isolated")
	process_mode=PROCESS_MODE_ALWAYS
	Engine.max_fps=65
	client_mode=OS.get_environment("MODE")=="client"
	print("PATCH ",load("res://addons/alapok_net/net_body.gd").get_script_constant_map().has("DB_REVISION")," CLIENT ",client_mode)
	call_deferred("_begin_lab")

func _begin_lab():
	PORT=39846
	Settings.set_value("net/port",PORT)
	Settings.set_value("net/join_port",PORT)
	Settings.set_value(Net.NAME_SETTING, "Client" if client_mode else "Host")
	Settings.set_value(Net.PASSWORD_SETTING,"")
	if client_mode:
		await _run_client()
		return
	seed(887220)
	var db_seed: GDScript = load("res://addons/tld_items/tld_seed.gd")
	db_seed.set("chosen_seed",887220)
	get_tree().change_scene_to_file(WORLD)
	await get_tree().scene_changed
	print("HOST_SEED ",world().world_seed)
	await _seconds(4)
	if OS.get_environment("LAB_RENDER")=="solo":
		await _sample()
		print("FINISH solo failures []")
		get_tree().quit(0)
		return
	var back=load(get_script().resource_path.get_base_dir()+"/loop.gd").new()
	back.id="benchlocal"
	Net.add_backend(back)
	var err=await Net.host("benchlocal")
	print("HOST ",err)
	if not await _wait_for(func():return Net.players.size()>=2,55.0):
		print("FAIL connect")
		get_tree().quit(4)
		return
	for p in Net.players:
		if p!=1:_client_peer=p
	check("client character",await _wait_for(func():return Net.player_node(_client_peer)!=null))
	await _seconds(4.0)
	check("client answers",await ask("ping",[],40.0)=="pong")
	check("shared objects",await _their_things())
	var empties=0
	var solids=0
	for n in world().get_children():
		if n.get_script() and n.get_script().resource_path.ends_with("/tld_cacti.gd"):
			for k in n._cells:
				var cell=n._cells[k]
				if cell.get("body")!=null:
					solids+=1
					if cell.shown.is_empty():empties+=1
	print("COLLIDERS ",solids," empty ",empties)
	if OS.get_environment("LAB_RENDER")=="drive":
		await _sample()
		_drive_run=true
	if OS.get_environment("LAB_RENDER") in ["client","host"]:
		if OS.get_environment("LAB_RENDER") == "host":
			await _sample()
		else:
			check("benchmark",await ask("sample",[],80.0)==true)
		var id = await ask("idle_object")
		if id != null and int(id) != 0 and Net.entities.has(id):
			var body = Net.entities[id].body
			print("PUSH ",body.name)
			body.apply_central_impulse(Vector3.UP * 4.0 * body.mass)
			check("wake on movement",await ask("woke",[id])==true)
			print("WAKE attempted")
		else:
			print("WAKE unavailable")
		print("FINISH ",passed," failures ",failed)
		_finish(0 if failed.is_empty() else 1)
		return
	await _t_start_car()
	if OS.get_environment("LAB_RENDER")=="link":
		print("FINISH ",passed," failures ",failed)
		_finish(0 if failed.is_empty() else 1)
		return
	await _t_look()
	await _t_tyre_of("car05_full",false)
	print("HANDOVER begin ", Time.get_ticks_msec(), " failures ", failed.size())
	_lab_handover = true
	_lab_record_seats()
	await _t_car_handover()
	_lab_record_seats()
	_lab_handover = false
	print("HANDOVER end ", Time.get_ticks_msec(), " failures ", failed.size())
	await _t_car_cargo()
	if _drive_run and _drive_times.size()>0:
		_drive_times.sort()
		print("DRIVE frames ",_drive_times.size()," seconds ",_driving_us*0.000001," fps ",1000000.0*_drive_times.size()/_driving_us," p99_ms ",_drive_times[int(_drive_times.size()*0.99)]*0.001)
		_drive_run=false
	print("FINISH ",passed," failures ",failed)
	_finish(0 if failed.is_empty() else 1)

func _client_do(cmd: String, args: Array) -> Variant:
	if cmd=="sample":
		await _sample()
		return Net.is_online()
	if cmd=="idle_object":
		for ent in Net.entities.values():
			if ent.has_method("_db_wake") and ent._db_napping and ent.rigid.sleeping and not ent.rigid is Vehicle:
				return ent.net_id
		return 0
	if cmd=="woke":
		var e=Net.entities[args[0]]
		return await _wait_for(func():return not e._db_napping and e.rigid.linear_velocity.length()>0.05,3.0)
	return await super(cmd,args)

func _sample():
	DisplayServer.window_set_vsync_mode(DisplayServer.VSYNC_DISABLED)
	var source_camera=get_viewport().get_camera_3d()
	var camera=Camera3D.new()
	camera.fov=source_camera.fov
	camera.near=source_camera.near
	camera.far=source_camera.far
	camera.cull_mask=source_camera.cull_mask
	camera.environment=source_camera.environment
	camera.attributes=source_camera.attributes
	add_child(camera)
	camera.global_position=Vector3(4.633301,12.45305,3.449347)
	camera.global_rotation=Vector3(-0.23,-0.274,0.0)
	camera.make_current()
	var end=Time.get_ticks_msec()+17000
	while Time.get_ticks_msec()<end:
		Engine.max_fps=240
		await get_tree().process_frame
	print("CAMERA active ",get_viewport().get_camera_3d()==camera," fov ",camera.fov)
	print("SCENE ",world().world_seed," ",DisplayServer.window_get_size()," viewport ",get_viewport().size," shadow ",world().get_node("Sun").shadow_enabled," cam ",camera.global_position," angle ",camera.global_rotation," physics ",Engine.physics_ticks_per_second," driver ",RenderingServer.get_current_rendering_driver_name())
	for pass_i in 3:
		var first_draw=Engine.get_frames_drawn()
		var times=PackedInt64Array()
		var start_ms := int(Time.get_unix_time_from_system() * 1000)
		var lab_invalid := false
		var cpu=0.0
		var active=0.0
		var st=Time.get_ticks_usec()
		var last=st
		while last-st<7000000:
			Engine.max_fps=240
			await get_tree().process_frame
			var now=Time.get_ticks_usec()
			times.append(now-last)
			if Engine.physics_ticks_per_second != 60 or Engine.max_fps != 240 or get_viewport().get_camera_3d()!=camera:
				lab_invalid = true
			last=now
			cpu+=Performance.get_monitor(Performance.TIME_PHYSICS_PROCESS)*1000.0
			active+=Performance.get_monitor(Performance.PHYSICS_3D_ACTIVE_OBJECTS)
		if lab_invalid:
			print("FAIL physics rate, cap or camera")
		if DisplayServer.window_get_vsync_mode()!=DisplayServer.VSYNC_DISABLED:
			print("FAIL vsync")
		print("WINDOW ", pass_i, " ", start_ms, " ", times.size())
		for offset in range(0, times.size(), 64):
			print("FRAMES ", pass_i, " ", offset, " ", ",".join(PackedStringArray(Array(times.slice(offset,offset+64)))))
		times.sort()
		print("DRAWN ",Engine.get_frames_drawn()-first_draw," steps ",times.size())
		if get_viewport().get_camera_3d()!=camera:
			print("FAIL camera")
		var resting=0
		var vehicles=0
		for ent in Net.entities.values():
			if ent.has_method("_db_wake") and ent._db_napping:
				resting+=1
				if ent.rigid is Vehicle:vehicles+=1
		print("RESULT %d fps %.2f p99_ms %.3f physics_ms %.3f active %.1f asleep %d cars %d peers %d" % [pass_i,times.size()*1000000.0/(last-st),times[int(times.size()*0.99)]*0.001,cpu/times.size(),active/times.size(),resting,vehicles,Net.players.size()])
	if OS.get_environment("LAB_PROFILE")=="1":
		await _measure_hooks()
	source_camera.make_current()
	camera.queue_free()

var _lab_handover := false
var _lab_seats := ""
var _drive_run=false
var _last_us=0
var _driving_us=0
var _drive_times=[]

func _lab_record_seats() -> void:
	var seats := ""
	for actor in [me(), Net.player_node(_client_peer)]:
		if not is_instance_valid(actor) or not is_instance_valid(actor.seat):
			seats += "-"
		elif is_instance_valid(actor.seat.vehicle) and actor.seat.vehicle.driver() == actor:
			seats += "D"
		else:
			seats += "S"
	if seats != _lab_seats:
		print("HANDOVER seats ", Time.get_ticks_msec(), " ", seats)
		_lab_seats = seats

func _process(dt: float) -> void:
	super(dt)
	if _lab_handover:
		_lab_record_seats()
	if not _drive_run:return
	Engine.max_fps=240
	var now=Time.get_ticks_usec()
	var pl=me()
	if pl and is_instance_valid(pl.seat) and is_instance_valid(pl.seat.vehicle) and pl.seat.vehicle.linear_velocity.length_squared()>4.0:
		if _last_us>0:
			_drive_times.append(now-_last_us)
			_driving_us+=now-_last_us
		_last_us=now
	else:
		_last_us=0

class ClockNode extends Node:
	var total=0
	var last=0
	var ticks=0
	var prev
	func _mark():
		last=Time.get_ticks_usec()
		if prev:
			total+=last-prev.last
			ticks+=1
	func _process(_dt):_mark()
	func _physics_process(_dt):_mark()

func _measure_hooks():
	var grouped={}
	var monitors={}
	for n in world().find_children("*","Node",true,false)+[world()]+get_tree().root.get_children():
		if not n.get_script() or n==self:continue
		for physics in [true,false]:
			if not (n.is_physics_processing() if physics else n.is_processing()):continue
			var pri=n.process_physics_priority if physics else n.process_priority
			var key=("P" if physics else "F")+str(pri)+" "+n.get_script().resource_path.get_file()
			if not grouped.has(key):grouped[key]=[]
			grouped[key].append(n)
	var keys=grouped.keys()
	keys.sort_custom(func(a,b):return int(a.get_slice(" ",0).substr(1))<int(b.get_slice(" ",0).substr(1)))
	var index=-3000
	for key in keys:
		var physics=key.begins_with("P")
		var before=ClockNode.new()
		var after=ClockNode.new()
		for c in [before,after]:
			add_child(c)
			c.set_process(not physics)
			c.set_physics_process(physics)
			c.process_priority=index
			c.process_physics_priority=index
			index+=2
		after.prev=before
		monitors[key]=after
		for n in grouped[key]:
			if physics:n.process_physics_priority=index-3
			else:n.process_priority=index-3
	await get_tree().create_timer(6.0).timeout
	keys.sort_custom(func(a,b):return monitors[a].total>monitors[b].total)
	for k in keys.slice(0,40):
		var c=monitors[k]
		print("PROF ",k," n=",grouped[k].size()," us ",int(c.total*1.0/maxi(1,c.ticks))," ticks ",c.ticks)

