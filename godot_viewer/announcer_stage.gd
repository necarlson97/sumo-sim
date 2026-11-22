extends Node3D
## Base for the announcer's scenes (announcer_scenes/*.tscn), each picked by
## `[scene: NAME]` (announcer_scenes/NAME.tscn). A scene holds:
##
##   cam_<name>        Marker3D: where `[cam: name]` puts the camera. With a
##                     "target" Vector3 in its metadata it is aimed at that
##                     point (in the scene's frame) when the scene loads, else
##                     its own rotation counts. "fov" metadata sets the field of
##                     view (default 45). cam_default (or the first cam_*) is
##                     where each visit to the scene starts.
##                     A "from" String names another cam_ marker and makes this
##                     one a move: `[cam: name]` cuts to that start and travels
##                     here over "time" s (default 8; `[cam: name, S]` overrides,
##                     `, cut` lands here at once), at a steady speed with eased
##                     ends, turning like a pan-tilt head. An "orbit" Vector3
##                     swings it round that point instead of straight across.
##   announcer_<name>  Marker3D: where `[announcer: name]` teleports the
##                     announcer (feet at its origin, facing its +Z, scaled by
##                     its scale). A "face" Vector3 in the metadata turns it to
##                     face that point; "on_floor": true drops it to the floor
##                     under the replay (the dohyo's foot, or 0).
##                     announcer_default (or the first) is the start.
##   look_<name>       Marker3D: a point `[look: name]` can name.
##   Replay            optional: main.tscn's replay viewer, embedded, which the
##                     director loads and clocks from the [load:] / [play] /
##                     [speed:] cues. It may sit in a SubViewport (projector).
##   Show              optional: where a show goes (below). A SubViewport with
##                     its own world (the projector's screen, the backdrop)
##                     or a Node3D in the scene itself (dohyo_iri).
##
## Shows: `[load: world_map]` (any godot_viewer .tscn) puts a whole Godot scene
## in the replay's slot, instanced under the stage's Show, and the slot's clock
## cues drive it. Before it enters the tree the director sets, where the show
## has them:
##   embedded := true        don't read the command line (show_args instead),
##                           never quit, don't loop or emit `finished`, no input
##   shared_world := true    it's in the stage's own world (a Node3D Show): leave
##                           out its sky, sun and camera, and its full-screen UI
##   show_args               PackedStringArray, "--k=v" from [load: x, k=v]
## A show with `set_show_time(t)` is clocked: the director calls it every frame
## with the show's time, so pause, speed, seek, scrubbing and renders work
## (it should then not advance itself). `show_length()` lets [loop: on] wrap.
## Anything else runs free: paused with process_mode, restarted from 0 when
## the clock goes back, deaf to speed and forward seeks.
## In a shared world, `cam_show` follows the show's first Camera3D.
##
## Scenes whose Replay is in their own world (not behind a SubViewport) also get
## the wrestler-following cameras of announcer_cams.gd (cam_first_person_a,
## cam_equilateral_front, ...), moved every frame by update_cams(); a scene's
## own marker of the same name wins. They also get the crowd cameras
## (`cam_crowd`, `cam_crowd_east`, ...: announcer_cams.gd crowd_view), each made
## the first time it's asked for, per seed (the director names them
## crowd_east__SEED), waiting at the default camera while nobody is seated.
##
## [look:] also knows cam, bout / wrestlers (between the wrestlers' pelvises),
## gyoji, and none / ahead. Scenes override look_point() to redirect them
## (the projector looks at its screen for the bout).

const DohyoShape = preload("res://dohyo_shape.gd")
const Style = preload("res://style.gd")
const Cams = preload("res://announcer_cams.gd")

@export var transparent := false       # draw on a transparent background (overlays)
@export var lighting := true           # add the house sky (or clear colour, when transparent) and sun
@export var paper_grain := true        # the director's paper grain over everything (unless transparent)

var _dyn_cams := {}                    # name -> Marker3D moved by update_cams()
var _crowd_cams := {}                  # name -> {m: Marker3D, i: spectator (-1 none), head (crowd frame), key: what it was picked for}
var show_node: Node = null             # the show on this stage, if any
var _show_cam: Marker3D = null         # cam_show, following its camera (shared world)


func _ready() -> void:
	if lighting:
		var env := WorldEnvironment.new()
		env.environment = Style.environment(transparent)
		add_child(env)
		add_child(Style.sun())
	for m in _markers():
		var n: Node3D = m
		if n.name.begins_with("cam_") and n.has_meta("target"):
			_aim(n, n.get_meta("target"), false)
		elif n.name.begins_with("announcer_") and n.has_meta("face"):
			_aim(n, n.get_meta("face"), true)
	var host := replay_host()
	if host and _same_world(host):
		for n in Cams.names():
			if marker("cam", n) == null:
				var m := Marker3D.new()
				m.name = "cam_" + n
				add_child(m)
				_dyn_cams[n] = m


func _same_world(host: Node) -> bool:
	var n := host.get_parent()
	while n and n != self:
		if n is SubViewport:
			return false
		n = n.get_parent()
	return true


## Move the wrestler-following cameras to the replay's current time (the
## director calls this after setting the replay's clock). With no two
## wrestlers on show they wait at the default camera.
func update_cams() -> void:
	_update_show_cam()
	for n in _crowd_cams:
		_update_crowd_cam(n)
	if _dyn_cams.is_empty():
		return
	var host := replay_host() as Node3D
	var sol: Dictionary = Cams.solve(host) if host.visible else {}
	var fallback := default_marker("cam")
	for n in _dyn_cams:
		var m: Marker3D = _dyn_cams[n]
		if sol.has(n):
			var c: Array = sol[n]
			var o: Vector3 = host.to_global(c[0])
			var tg: Vector3 = host.to_global(c[1])
			if o.distance_to(tg) > 1e-4:
				m.global_transform = Transform3D(Basis(), o).looking_at(tg, Vector3.UP)
			m.set_meta("fov", c[2])
		elif fallback and fallback != m:
			m.global_transform = fallback.global_transform
			m.set_meta("fov", camera_fov(fallback))


func _aim(n: Node3D, target: Vector3, model_front: bool) -> void:
	var pos := n.position
	var tgt := target
	if model_front:
		tgt.y = pos.y         # announcers turn, they don't tip
	if pos.distance_to(tgt) < 1e-4:
		return
	var s := n.scale
	n.transform = Transform3D(Basis(), pos).looking_at(tgt, Vector3.UP, model_front)
	n.scale = s


func _markers() -> Array:
	var out: Array = []
	var stack: Array = [self]
	while not stack.is_empty():
		var n: Node = stack.pop_back()
		for c in n.get_children():
			stack.append(c)
			if c is Node3D and (c.name.begins_with("cam_") or c.name.begins_with("announcer_") or c.name.begins_with("look_")):
				out.append(c)
	return out


## The marker `<kind>_<name>`, or null. A "-" in `name` reads as "_" (middle-left).
func marker(kind: String, name: String) -> Node3D:
	var n := name.replace("-", "_")
	var m := find_child("%s_%s" % [kind, n], true, false) as Node3D
	if m == null and kind == "cam" and _crowd_marker(n):
		m = _crowd_cams[n]["m"]
	return m


## Make crowd camera `name` (announcer_cams.gd crowd_split) if it is one and the
## replay is on the set itself. Is there one now?
func _crowd_marker(name: String) -> bool:
	if _crowd_cams.has(name):
		return true
	if Cams.crowd_split(name).is_empty():
		return false
	var host := replay_host()
	if host == null or not _same_world(host):
		return false
	var m := Marker3D.new()
	m.name = "cam_" + name
	add_child(m)
	_crowd_cams[name] = {"m": m, "i": -1, "key": null}
	_update_crowd_cam(name)
	return true


func _update_crowd_cam(name: String) -> void:
	var c: Dictionary = _crowd_cams[name]
	var m: Marker3D = c["m"]
	var host := replay_host() as Node3D
	var crowd := host.get_node_or_null("Crowd") as Node3D if host else null
	var seated := crowd != null and crowd.has_method("seated") and host.visible and crowd.get("collider_version") != null
	var key = [crowd, crowd.get("collider_version")] if seated else null
	if key != c["key"]:
		# (re)pick when the crowd is built again (a venue, another head count)
		c["key"] = key
		var sp: Array = Cams.crowd_split(name)
		var i := Cams.crowd_pick(host, crowd, sp[0], sp[1]) if seated else -1
		c["i"] = i
		c["head"] = crowd.seated()[i]["head"] if i >= 0 else Vector3.ZERO
		if seated and i < 0 and not (crowd.seated() as Array).is_empty():
			push_warning("announcer: only shimpan seated: no spectator for cam_%s" % name)
	if c["i"] >= 0:
		var v: Array = Cams.crowd_view(host, crowd, c["head"])
		var o: Vector3 = host.to_global(v[0])
		var tg: Vector3 = host.to_global(v[1])
		if o.distance_to(tg) > 1e-4:
			m.global_transform = Transform3D(Basis(), o).looking_at(tg, Vector3.UP)
		m.set_meta("fov", v[2])
		return
	var fallback := default_marker("cam")
	if fallback and fallback != m:
		m.global_transform = fallback.global_transform
		m.set_meta("fov", camera_fov(fallback))


## `<kind>_default`, else the first `<kind>_*` marker, else null.
func default_marker(kind: String) -> Node3D:
	var m := marker(kind, "default")
	if m:
		return m
	for c in _markers():
		if c.name.begins_with(kind + "_"):
			return c
	return null


func replay_host() -> Node:
	return find_child("Replay", true, false)


func show_host() -> Node:
	return find_child("Show", true, false)


## Does a show here get its own world (a SubViewport), or share the stage's?
func show_own_world() -> bool:
	var h := show_host()
	return h is SubViewport or (h != null and not _same_world(h))


## The director instanced `s` under show_host() (and calls show_detached()
## before freeing it). Stages showing it somewhere (the projector's screen)
## override these, calling super.
func show_attached(s: Node) -> void:
	show_node = s
	if show_own_world():
		return
	_show_cam = marker("cam", "show") as Marker3D
	if _show_cam == null:
		_show_cam = Marker3D.new()
		_show_cam.name = "cam_show"
		add_child(_show_cam)
	_update_show_cam()


func show_detached() -> void:
	show_node = null


func _update_show_cam() -> void:
	if _show_cam == null or show_node == null or not show_node.is_inside_tree():
		return
	var c := _first_camera(show_node)
	if c:
		_show_cam.global_transform = c.global_transform
		_show_cam.set_meta("fov", c.fov)


static func _first_camera(n: Node) -> Camera3D:
	for c in n.get_children():
		if c is Camera3D:
			return c
		var d := _first_camera(c)
		if d:
			return d
	return null


## How SubViewport `vp`'s 2D space lands on the window (Transform2D), or null
## when it isn't shown one to one (the projector's screen, in perspective):
## for [arrow:] at things inside it. Stages showing one flat override this.
func viewport_map(_vp: SubViewport):
	return null


## Where the announcer stands at marker `m` (global).
func announcer_xf(m: Node3D) -> Transform3D:
	var xf := m.global_transform
	if m.get_meta("on_floor", false):
		xf.origin.y = floor_y()
	return xf


## The floor round the replay's ground: the dohyo's foot, or 0 on a flat floor.
func floor_y() -> float:
	var host := replay_host()
	if host and host.get("ground") and str(host.ground.scene_file_path).ends_with("dohyo.tscn"):
		return -DohyoShape.value("clay_height")
	return 0.0


func camera_fov(m: Node3D) -> float:
	return float(m.get_meta("fov", 45.0))


## A world point for `[look: name]`, or null (look ahead).
func look_point(name: String, cam: Camera3D):
	match name:
		"", "none", "ahead":
			return null
		"cam", "camera":
			return cam.global_position if cam else null
		"bout", "wrestlers", "ring":
			var host := replay_host()
			if host and not (host.get("frames") as Array).is_empty():
				var p: Vector3 = host.follow_point()
				return (host as Node3D).to_global(Vector3(p.x, 0.8, p.z))
			var m := marker("look", "bout")
			return m.global_position if m else null
		"gyoji":
			var host := replay_host()
			var g: Node = host.get_node_or_null("Gyoji") if host else null
			var head = g.get("_head_mi") if g else null
			if head is Node3D and (head as Node3D).is_visible_in_tree():
				return (head as Node3D).global_position
			return look_point("bout", cam)
	var m := marker("look", name)
	return m.global_position if m else null


## A toon-shaded box prop, `size` metres, centred at `pos`.
func add_box(size: Vector3, pos: Vector3, color: Color, parent: Node = null) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	var b := BoxMesh.new()
	b.size = size
	mi.mesh = b
	mi.position = pos
	mi.material_override = Style.toon(color)
	(parent if parent else self).add_child(mi)
	return mi


## A toon-shaded flat panel (a quad facing +Z after `basis`).
func add_panel(size: Vector2, xf: Transform3D, color: Color, parent: Node = null) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	var q := QuadMesh.new()
	q.size = size
	mi.mesh = q
	mi.transform = xf
	mi.material_override = Style.toon(color, 0.0)
	(parent if parent else self).add_child(mi)
	return mi


## Called by the director every frame with the show time, after the replay's
## clock is set (for scene-specific motion: the projector's own camera, ...).
func stage_update(_t: float) -> void:
	pass
