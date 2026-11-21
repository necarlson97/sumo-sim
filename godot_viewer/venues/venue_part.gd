@tool
extends Node3D
## A venue prop (venue.gd "parts"): build(venue) makes its meshes as children
## (not saved with the scene), from the venue's palette, and remakes them when
## an exported setting changes (in the editor). Subclasses override _make(v)
## and call changed() from their setters.

const Style = preload("res://style.gd")
const VenueMesh = preload("res://venues/venue_mesh.gd")
const CameraCollide = preload("res://camera_collide.gd")

static var _cutaway := -1


## Whether parts cut themselves away round the camera (walls, stands and their
## crowd, roof sections, fire pits on the near side, a roof seen from above).
## Off unless `-- --cutaway` asks, so a camera can stand amongst the crowd;
## never in the editor. Every part with a camera cutaway checks this.
static func cutaway() -> bool:
	if _cutaway < 0:
		var on := false
		for a in OS.get_cmdline_user_args():
			if a == "--cutaway" or a == "--cutaway=1":
				on = true
		_cutaway = 1 if on and not Engine.is_editor_hint() else 0
	return _cutaway == 1


func build(v: Node) -> void:
	for c in get_children():
		if c.has_meta("built"):
			remove_child(c)
			c.queue_free()
	_make(v)


func _make(_v: Node) -> void:
	pass


## Settings changed: rebuild (the venue does it once it's ready).
func changed() -> void:
	if not is_inside_tree():
		return
	var v := _venue()
	if v:
		v.rebuild(self)


func _venue() -> Node:
	var p := get_parent()
	while p and not p.has_method("tone"):
		p = p.get_parent()
	return p


var into: Node3D = null      # while set, put() adds under this built child instead


## `node` added as a built child (dropped on the next build), or under `into`.
func put(node: Node3D, xf := Transform3D.IDENTITY) -> Node3D:
	node.transform = xf
	if into:
		into.add_child(node)
		return node
	node.set_meta("built", true)
	add_child(node)
	return node


## A mesh in `material`, added as a built child; `outline` (> 0): plus its
## averaged-normal hull outline in the venue's ink, for hard-edged meshes.
func put_mesh(mesh: Mesh, material: Material, xf := Transform3D.IDENTITY, outline := 0.0, v: Node = null) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	mi.mesh = mesh
	mi.material_override = material
	put(mi, xf)
	if outline > 0.0 and v:
		var o := VenueMesh.hull_outline(mesh, v.ink(), outline)
		mi.add_child(o)
	return mi


## A rounded box of size `size`, toon-shaded in `role`, outlined.
func put_box(v: Node, size: Vector3, role: String, xf := Transform3D.IDENTITY, round := 0.04, outline := 0.012) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	mi.mesh = Style.rounded_box(size * 0.5, round)
	mi.material_override = _toon(v, role, outline)
	return put(mi, xf)


## A lathe (venue_mesh.gd) toon-shaded in `role`, outlined.
func put_lathe(v: Node, profile: PackedVector2Array, role: String, xf := Transform3D.IDENTITY, outline := 0.012, segments := 32) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	mi.mesh = VenueMesh.lathe(profile, segments)
	mi.material_override = _toon(v, role, outline)
	return put(mi, xf)


## The toon material for `role` with an outline in the venue's ink.
func _toon(v: Node, role: String, outline: float) -> ShaderMaterial:
	var key := "%s/%s/%.4f" % [v.tone(role).to_html(), v.ink().to_html(), outline]
	if not _mats.has(key):
		var m: ShaderMaterial = Style.toon(v.tone(role), 0.0).duplicate()
		if outline > 0.0:
			var o := ShaderMaterial.new()
			o.shader = Style.shader("outline")
			o.set_shader_parameter("color", v.tone(role).darkened(0.35).lerp(v.ink(), 0.25))
			o.set_shader_parameter("width", outline)
			m.next_pass = o
		_mats[key] = m
	return _mats[key]

static var _mats := {}


## Camera colliders (camera_collide.gd) for this part, in its own frame.
func collide(shapes: Array, xforms: Array = []) -> void:
	if Engine.is_editor_hint():
		return
	var body := CameraCollide.add_collider(self, shapes, xforms)
	body.set_meta("built", true)
