from pathlib import Path
import re, difflib
if not __debug__:
 raise RuntimeError("Transform matching requires assertions. Disable -O and PYTHONOPTIMIZE.")
original=Path("src/addons")
out=Path("modified")
out.mkdir(exist_ok=True)
diff=[]
def load(rel):
 global s,path,base
 path=rel+".gd"
 s=base=(original/path).read_text(encoding="utf-8-sig")
def sub(old,new,n=1):
 global s
 assert s.count(old)==n, (old,s.count(old))
 s=s.replace(old,new)
def after(sig,code):
 sub(sig,sig+"\n"+code)
def finish():
 target=out/path
 target.parent.mkdir(exist_ok=True,parents=True)
 target.write_text(s,encoding="utf-8")
 assert [x for x in s.splitlines() if x.startswith("@rpc")] == [x for x in base.splitlines() if x.startswith("@rpc")]
 diff.extend(difflib.unified_diff(base.splitlines(True),s.splitlines(True),fromfile='src/addons/'+path,tofile='modified/'+path,n=2))

load('alapok_net/net_body')
sub('func _enter_tree() -> void :','''# Only locally simulated replicas can enter this state. No packet changes.
const DB_REVISION := 1
var _db_idle := 0.0
var _db_napping := false
var _db_pos := Vector3.ZERO
var _db_rot := Quaternion.IDENTITY
var _db_probe := 0.0

func _db_wake() -> void:
	_db_probe = 0.0
	_db_idle = 0.0
	if not _db_napping:
		return
	_db_napping = false
	if rigid != null and not _saved.is_empty():
		rigid.can_sleep = false
		if not rigid.freeze:
			rigid.sleeping = false

func _db_changed() -> bool:
	return (_holder_id != 0 or _parked_id != 0 or _net_lv.length_squared() > 0.0001
		or _net_av.length_squared() > 0.0001 or _db_pos.distance_squared_to(_net_pos) > 0.000025
		or absf(_db_rot.dot(_net_rot)) < 0.999995)

func _db_can_rest(dt: float) -> bool:
	if _db_napping:
		# Local interaction can change before the next network snapshot.
		if (rigid.sleeping and not rigid.freeze and _holder_id == 0 and _parked_id == 0
			and _carrier == null and _parked_saved.is_empty()
			and not rigid.has_meta(&"carried_by") and not rigid.has_meta(&"tld_worn")
			and not rigid.has_meta(&"attached_to") and not rigid.has_meta(&"keep_physics")
			and (not rigid.has_method("_db_vehicle_idle") or rigid.call("_db_vehicle_idle"))):
			return true
		_db_wake()
	_db_probe += dt
	if _db_probe < 0.2:
		return false
	var elapsed := minf(_db_probe, 0.25)
	_db_probe = 0.0
	if (not _has_net or not _saved.get("sleep", false) or rigid.freeze
		or _holder_id != 0 or _parked_id != 0 or _carrier != null or not _parked_saved.is_empty()
		or _net_lv.length_squared() > 0.0001 or _net_av.length_squared() > 0.0001
		or rigid.linear_velocity.length_squared() > 0.0004 or rigid.angular_velocity.length_squared() > 0.0004
		or rigid.global_position.distance_squared_to(_net_pos) > 0.0004
		or rigid.has_meta(&"carried_by") or rigid.has_meta(&"tld_worn")
		or rigid.has_meta(&"attached_to") or rigid.has_meta(&"keep_physics")
		or (rigid.has_method("_db_vehicle_idle") and not rigid.call("_db_vehicle_idle"))):
		_db_idle = 0.0
		return false
	if _db_idle == 0.0 or _db_changed():
		_db_pos = _net_pos
		_db_rot = _net_rot
		_db_idle = elapsed
		return false
	_db_idle += elapsed
	if _db_idle < 1.4:
		return false
	_db_napping = true
	rigid.can_sleep = true
	rigid.sleeping = true
	return true

func _enter_tree() -> void :''')
for fn in ['func _authority_changed(remote: bool) -> void :','func _pushed_here(impulse: Vector3, offset: Vector3) -> void :','func nudge(impulse: Vector3, offset: Vector3) -> void :','func receive_push(impulse: Vector3, offset: Vector3) -> void :','func on_origin_shift(offset: Vector3) -> void :']:
 after(fn,'	_db_wake()')
sub('	if not _has_net:\n		_has_net = true','''	if _db_napping and (_db_changed() or (rigid.has_method("_db_vehicle_idle") and not rigid.call("_db_vehicle_idle"))):
		_db_wake()
	if not _has_net:
		_has_net = true''')
after('		_parked_rel = state[7][1]', '''	if _parked_id != 0 or _holder_id != 0:
		if not is_processing():
			set_process(true)''')
after('	if vb and _parked_saved.is_empty():', '''		# Apply interpolated cargo positions before default-priority readers.
		process_priority = -1''')
after('	elif vb == null and not _parked_saved.is_empty():','		process_priority = 0')
a=s.index('func _process(dt:')
b=s.index('	var vb: = _parked_vehicle()',a)
s=s[:b]+'''	if _holder_id == 0 and _parked_id == 0 and _carrier == null and _carried.is_empty() and _parked_saved.is_empty():
		set_process(false)
		return
'''+s[b:]
a=s.index('func _physics_process(dt:')
b=s.index('	if rigid.has_meta(&"tld_worn"):',a)
s=s[:b]+'''	if _db_can_rest(dt):
		return
'''+s[b:]
# With a sleeping body and matching pose, avoid constructing the outgoing state until the ordinary heartbeat.
sub('	_full_t -= dt\n	var state: = super (dt)','''	_full_t -= dt
	if (sync and rigid != null and rigid.sleeping and _idle_t > dt
		and _last_sent.size() == 8 and not rigid.has_method("get_net_extra")
		and _last_sent[4] == 0 and not _last_sent[6] and _last_sent[7] is Array
		and _last_sent[7].size() == 2 and _last_sent[7][0] == 0
		and not rigid.has_meta(&"carried_by") and not rigid.has_meta(&"carried_fixed")
		and not rigid.has_meta(&"parked_in") and not rigid.has_meta(&"attached_to")
		and _last_sent[0] == rigid.global_position and _last_sent[2] == rigid.linear_velocity
		and _last_sent[3] == rigid.angular_velocity and _last_sent[1] == rigid.global_basis.get_rotation_quaternion()):
		if (Net.send_tick + net_id) % FAR_EVERY == 0 or not is_far():
			_idle_t -= dt
		return []
	var state: = super (dt)''')
sub('	rigid.linear_velocity = rigid.linear_velocity.lerp(lv, blend) if soft\\'+'\n	else rigid.linear_velocity.lerp(lv, 1.0 - exp( - dt * velocity_smoothing))','''	var db_alpha := blend if soft else 1.0 - exp(-dt * velocity_smoothing)
	rigid.linear_velocity = rigid.linear_velocity.lerp(lv, db_alpha)''')
sub('	rigid.angular_velocity = rigid.angular_velocity.lerp(av, blend) if soft\\'+'\n	else rigid.angular_velocity.lerp(av, 1.0 - exp( - dt * velocity_smoothing))','	rigid.angular_velocity = rigid.angular_velocity.lerp(av, db_alpha)')
finish()

load('alapok_vehicle/vehicle')
sub('func _nap(dt: float) -> bool:', '''var _db_shape_query: PhysicsShapeQueryParameters3D
var _db_shape: BoxShape3D

func _db_vehicle_idle() -> bool:
	return (_remote and not freeze and not _terrain_wait and not _load_frozen and not _under_hold
		and _riders == 0 and not _near_it and not horn_button and not horn_on
		and _load_hold <= 0.0 and driver() == null and not is_pushed() and _using.is_empty()
		and not has_meta(&"carried_by") and not has_meta(&"on_deck") and not has_meta(&"on_pallet")
		and not has_meta(&"parked_in") and _may_nap())

func _nap(dt: float) -> bool:''')
after('func _nap(dt: float) -> bool:\n	step_dt = dt','''	if sleeping and _remote and _db_vehicle_idle():
		_nap_dt += dt
		_nap_t -= dt
		if _nap_t > 0.0:
			return true
		_nap_t = NAP_EVERY
		step_dt = _nap_dt
		_nap_dt = 0.0
		return false''')
sub('	_nap_t = maxf(_nap_t + NAP_EVERY, 0.0)','''	# Parked authoritative cars still run the normal character and ground checks.
	_nap_t = maxf(_nap_t + (NAP_EVERY if _riders > 0 or _terrain_wait or lights_on else 0.18), 0.0)''')
sub('	_wheel_q.exclude = _ray_exclude\n	for w in wheels:', '''	_wheel_q.exclude = _ray_exclude
	var db_gravity := get_gravity() if sim else Vector3.ZERO
	var gd := db_gravity.normalized() if db_gravity.length_squared() > 0.0001 else Vector3.DOWN
	for db_index in wheels.size():
		var w := wheels[db_index]''')
sub('		var gd: = get_gravity().normalized() if get_gravity().length() > 0.01 else Vector3.DOWN','')
a=s.index('				var q2: = PhysicsRayQueryParameters3D.create',s.index('func _wheels('))
b=s.index('					var k: = wheels.find(w)',a)
s=s[:a]+'''				_wheel_q.from = origin
				_wheel_q.to = origin - up * (suspension_length + w.radius + REMOTE_REACH)
				if space.intersect_ray_into(_wheel_q, _wheel_hit):
'''+s[b:]
sub('var k: = wheels.find(w)','var k := db_index',2)
sub('		var sand_g: = grip * fs * ground * tyre_k * wet_grip(hpos)','		var db_wet := wet_grip(hpos)\n		var sand_g: = grip * fs * ground * tyre_k * db_wet')
sub('		g *= wet_grip(hpos)','		g *= db_wet')
a=s.index('	var q: = PhysicsShapeQueryParameters3D.new()',s.index('func _characters('))
b=s.index('	q.transform =',a)
s=s[:a]+'''	if _db_shape_query == null:
		_db_shape_query = PhysicsShapeQueryParameters3D.new()
		_db_shape = BoxShape3D.new()
		_db_shape_query.shape = _db_shape
	var q := _db_shape_query
	var db_size := _body_box.size + Vector3(1.2, 2.5, 1.2)
	if _db_shape.size != db_size:
		_db_shape.size = db_size
'''+s[b:]
sub('''	var q: = PhysicsShapeQueryParameters3D.new()
	var box: = BoxShape3D.new()
	box.size = _body_box.size
	q.shape = box''','''	if _db_cargo_q == null:
		_db_cargo_q = PhysicsShapeQueryParameters3D.new()
		_db_cargo_box = BoxShape3D.new()
		_db_cargo_q.shape = _db_cargo_box
	if _db_cargo_box.size != _body_box.size:
		_db_cargo_box.size = _body_box.size
	var q := _db_cargo_q''')
sub('func _find_cargo() -> void :','''var _db_cargo_q: PhysicsShapeQueryParameters3D
var _db_cargo_box: BoxShape3D

func _find_cargo() -> void :''')
finish()

load('alapok_vehicle/vehicle_cargo')
after('	process_physics_priority = -9','	process_priority = -1')
after('func _carry(dt: float) -> void :','''	if riding.is_empty():
		return''')
sub('func _scan(dt: float) -> void :','''var _db_queries: Array[PhysicsShapeQueryParameters3D] = []
var _db_zone_boxes: Array[BoxShape3D] = []
var _db_touch := PhysicsShapeQueryParameters3D.new()

func _db_zone(index: int, zone: AABB) -> PhysicsShapeQueryParameters3D:
	if index == _db_queries.size():
		var query := PhysicsShapeQueryParameters3D.new()
		_db_zone_boxes.append(BoxShape3D.new())
		query.shape = _db_zone_boxes[index]
		query.collision_mask = Layers.PROPS
		_db_queries.append(query)
	var q := _db_queries[index]
	var box := _db_zone_boxes[index]
	if box.size != zone.size:
		box.size = zone.size
	q.transform = vehicle.global_transform * Transform3D(Basis(), zone.get_center())
	return q

func _scan(dt: float) -> void :''')
for loop in ['zones()', 'boxes']:
 sub('	for z: AABB in '+loop+''':
		var q: = PhysicsShapeQueryParameters3D.new()
		var box: = BoxShape3D.new()
		box.size = z.size
		q.shape = box
		q.transform = vehicle.global_transform * Transform3D(Basis(), z.get_center())
		q.collision_mask = Layers.PROPS''','''	var db_index := 0
	for z: AABB in '''+loop+''':
		var q := _db_zone(db_index, z)
		db_index += 1''')
sub('		var q: = PhysicsShapeQueryParameters3D.new()', '		var q := _db_touch')
finish()

load('tld_items/tld_cacti')
sub('func _process(dt: float) -> void :','''var _db_near: Array[Vector2] = []
var _db_far: Array[Vector2] = []
var _db_radius := -1.0
var _db_check := true

func _db_viewpoints() -> Array[Vector2]:
	var points: Array[Vector2] = []
	for v in _viewers():
		var w := FloatingOrigin.to_world_of(self, v.global_position)
		points.append(Vector2(w.x,w.z))
	return points

func _process(dt: float) -> void :''')
after('		_forest_seen = Forest.version','		_db_check = true\n		_db_far = []')
after('func _drop(k: Vector2i) -> void :','	_db_check = true')
sub('''	var near: Array[Vector2] = []
	for v in _viewers():
		var w: = FloatingOrigin.to_world_of(self, v.global_position)
		near.append(Vector2(w.x, w.z))''','''	var near := _db_viewpoints()
	for db_p in near:
		var w := Vector3(db_p.x,0.0,db_p.y)''',2)
after('	_t = 0.4\n	var want: = {}\n	var solid: = {}\n	var near := _db_viewpoints()', '''	if not _db_check and near == _db_near and _queue.is_empty() and _solid_queue.is_empty():
		return
	_db_check = false
	_db_near = near''')
after('	_far_t = 0.5\n	var want: = {}\n	var near := _db_viewpoints()', '''	var db_radius := VIEW.pieces(FAR_RANGE, FAR_CELL * 0.5)
	if near == _db_far and db_radius == _db_radius and _want_seen.size() == _want.size() and _want_seen.has_all(_want.keys()):
		return
	_db_far = near
	_db_radius = db_radius''')
sub('		var far: = VIEW.pieces(FAR_RANGE, FAR_CELL * 0.5)','		var far := db_radius')
after('func _far_tick(dt: float) -> void :','''	if _far_queue.is_empty() and _far_t > dt:
		_far_t -= dt
		return''')
sub('		var p: = Vector3(x, _height(x, z, gen), z)\n		var near: = false','		var p := Vector3(x, 0.0, z)\n		var near: = false')
sub('		if near or (big and bool(big.call("near", p, 7.0)))','''		if near:
			continue
		p.y = _height(x,z,gen)
		if (big and bool(big.call("near", p, 7.0)))''')
sub('		elif (_cells[k] as Dictionary).get("body") == null:', '''		elif (_cells[k] as Dictionary).get("body") == null and not (_cells[k].shown as Array).is_empty():''')
a=s.index('	var origin:',s.index('func _solid('))
s=s[:a]+'''	# Empty cells have no physics or interaction to register.
	if (cell.get("shown", []) as Array).is_empty():
		return
'''+s[a:]
sub('		var s: = xf.basis.get_scale().y\n		var wide: = xf.basis.get_scale().x\n		var cs:', '		var db_scale := xf.basis.get_scale()\n		var s := db_scale.y\n		var wide := db_scale.x\n		var cs:')
sub('				var d: = sqrt(cx * cx + cz * cz)\n				if d < RANGE:', '				var d := cx * cx + cz * cz\n				if d < RANGE * RANGE:')
sub('				if d < SOLID + CELL:', '				if d < (SOLID + CELL) * (SOLID + CELL):')
sub('				if m.distance_to(Vector2(w.x, w.z)) < far:', '				if m.distance_squared_to(Vector2(w.x, w.z)) < far * far:')
finish()

load('alapok_save/saves')
sub('''	return is_save_allowed() and ( not SaveScene.saveables(get_game_root()).is_empty()\\
	or collecting.get_connections().size() > 0)''','''	if not is_save_allowed():
		return false
	if collecting.get_connections().size() > 0:
		return true
	var root := get_game_root()
	if root == null or not root.is_inside_tree():
		return false
	var holders := root.get_tree().get_nodes_in_group(SaveScene.HOLDER_GROUP)
	for node in root.get_tree().get_nodes_in_group(SaveScene.GROUP):
		if node.is_queued_for_deletion() or not (node == root or root.is_ancestor_of(node)):
			continue
		if not node.has_method("save_data") or not node.has_method("load_data"):
			continue
		if not holders.any(func(h: Node) -> bool: return h.is_ancestor_of(node)):
			return true
	return false''')
finish()

load('alapok_terrain/terrain')
sub('''func _order_shells(w: Vector3) -> void :
	for k: Vector3i in _shown:
		var c: Dictionary = _chunks[k]
		if not c.get("shells", false):
			continue''','''var _db_shell_keys: Array[Vector3i] = []
var _db_dirty := true
var _db_last := Vector2.INF

func _order_shells(w: Vector3) -> void :
	var here := Vector2(w.x,w.z)
	if _db_dirty:
		_db_shell_keys.clear()
		for key: Vector3i in _shown:
			if _chunks[key].get("shells",false):
				_db_shell_keys.append(key)
		_db_dirty = false
	elif _db_last == here:
		return
	_db_last = here
	for k in _db_shell_keys:
		var c: Dictionary = _chunks[k]''')
for line in ['	_shown.clear()', '	_shown = now', '			c["shells"] = not (res[3] as Array).is_empty()']:
 after(line,re.match(r'\s*',line)[0]+'_db_dirty = true')
sub('		if _scatter:\n			var tsc: = Time.get_ticks_usec()','		var db_ground := world_height(w.x,w.z) if _scatter or _grass else 0.0\n		if _scatter:\n			var tsc: = Time.get_ticks_usec()')
sub('_scatter.update(w, world_height(w.x, w.z), _wo, dt)','_scatter.update(w, db_ground, _wo, dt)')
sub('_grass.update(w, _wo, w.y - world_height(w.x, w.z))','_grass.update(w, _wo, w.y - db_ground)')
finish()

load('tld_items/tld_physics_range')
sub('			if p and p.is_inside_tree():\n				_players.append(p.global_position)','			if p and p.is_inside_tree() and not p.global_position in _players:\n				_players.append(p.global_position)')
after('	var off: = b.has_meta(&"range_off")','''	# Inside the smallest activation radius none of the range transitions can apply.
	if not off and not b is Vehicle and d <= ON * ON:
		return''')
finish()

load('tld_items/tld_crows')
sub('_crow_step(g, c, dt, cam0)','_crow_step(g, c, dt, cam0, true)')
sub('_crow_step(g, c, dt, cam)','_crow_step(g, c, dt, cam, false)')
sub('''func _crow_step(g: Group, c: Crow, dt: float, cam: Camera3D) -> void :
	var p: = c.node.position
	if _client():
		_net_move(c, dt)
	else:
		_own_move(g, c, dt, p)''','''func _crow_step(g: Group, c: Crow, dt: float, cam: Camera3D, remote: bool) -> void :
	if remote:
		_net_move(c, dt)
	else:
		_own_move(g, c, dt, c.node.position)''')
sub('''		var w: = Vector3(1.0, 0.0, 0.3).normalized() * _wind() * 1.6 - global_basis * c.vel * 0.12''','''		var wind_now := _wind() if not far else 0.0
		var w := Vector3(1.0, 0.0, 0.3).normalized() * wind_now * 1.6 - global_basis * c.vel * 0.12 if not far else Vector3.ZERO
		var strength := wind_now + c.vel.length() * 0.05 if not far else 0.0''')
sub('"flutter_strength", _wind() + c.vel.length() * 0.05','"flutter_strength", strength')
finish()

load('tld_items/tld_metal_cursor')
sub('func _show(i: int) -> void :\n	Input.set_custom_mouse_cursor(ImageTexture.create_from_image(_frames[i]),','''var _db_frames := {}
func _show(i: int) -> void :
	if not _db_frames.has(i):
		_db_frames[i] = ImageTexture.create_from_image(_frames[i])
	Input.set_custom_mouse_cursor(_db_frames[i],''')
finish()

load('alapok_core/core_settings')
sub('Settings.define("video/fps_limit", _refresh_rate(web),','Settings.define("video/fps_limit", _refresh_rate(web) if web else maxi(300, _refresh_rate(web)),')
finish()
Path('changes.diff').write_text(''.join(diff),encoding='utf-8')
