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
##
## Scenes whose Replay is in their own world (not behind a SubViewport) also get
## the wrestler-following cameras of announcer_cams.gd (cam_first_person_a,
## cam_equilateral_front, ...), moved every frame by update_cams(); a scene's
## own marker of the same name wins.
##
## [look:] also knows cam, bout / wrestlers (between the wrestlers' pelvises),
## gyoji, and none / ahead. Scenes override look_point() to redirect them
## (the projector looks at its screen for the bout).

const DohyoShape = preload("res://dohyo_shape.gd")
const Style = preload("res://style.gd")
const Cams = preload("res://announcer_cams.gd")

@export var transparent := false       # draw on a transparent background (overlays)
@export var lighting := true           # add the house sky (or clear colour, when transparent) and sun

var _dyn_cams := {}                    # name -> Marker3D moved by update_cams()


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
	return find_child("%s_%s" % [kind, name.replace("-", "_")], true, false) as Node3D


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
