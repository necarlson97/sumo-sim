@tool
extends "res://venues/venue_part.gd"
## The four walls of an indoor hall round this node's origin (the floor's
## middle): a wooden wainscot, plain panels above between posts, a beam along
## the top, the dark above. Openings in the east and west walls (the
## hanamichi) with a short curtain over each; `banner` hangs a tall crest
## curtain in the middle of the north wall; a paper lantern glows on every
## `lantern_every`th post.
##
## Cutaway: a wall between the camera and the hall's middle isn't drawn (each
## wall hides while the camera is outside its plane), so orbiting out past the
## walls looks in, as into a doll's house.

const BanzukeInk = preload("res://banzuke_ink.gd")

@export var half := Vector2(9.5, 9.0):     # m: half the hall's width (x) and depth (z), to the walls' inner faces
	set(v):
		half = v
		changed()
@export var height := 4.4:
	set(v):
		height = v
		changed()
@export var wainscot := 1.2:
	set(v):
		wainscot = v
		changed()
@export var post_gap := 3.0:
	set(v):
		post_gap = v
		changed()
@export var hanamichi := 2.2:              # m wide, east and west (0: none)
	set(v):
		hanamichi = v
		changed()
@export var banner := Vector2(3.4, 3.6):   # the north wall's crest curtain (0: none)
	set(v):
		banner = v
		changed()
@export var lantern_every := 2:
	set(v):
		lantern_every = v
		changed()
@export var panel := "light":
	set(v):
		panel = v
		changed()

var _sides: Array = []      # [Node3D, inward normal, a point on the wall]


func _make(v: Node) -> void:
	_sides.clear()
	var icon := BanzukeInk.stable_icon(v.stable_id)
	# north (-z), east (+x), south (+z), west (-x): each built along its own +X, facing +Z (in)
	var walls := [["north", Vector3(0, 0, -half.y), 0.0, half.x], ["east", Vector3(half.x, 0, 0), -PI / 2.0, half.y],
		["south", Vector3(0, 0, half.y), PI, half.x], ["west", Vector3(-half.x, 0, 0), PI / 2.0, half.y]]
	for w in walls:
		var side := Node3D.new()
		side.name = "Wall_" + w[0]
		put(side, Transform3D(Basis(Vector3.UP, w[2]), w[1]))
		var L: float = w[3]
		var gap := hanamichi * 0.5 if w[0] in ["east", "west"] and hanamichi > 0.0 else 0.0
		_wall(v, side, L, gap, w[0] == "north", icon)
		_sides.append([side, Basis(Vector3.UP, w[2]) * Vector3.BACK, w[1]])


## One wall along local X from -L to L (its inner face at z = 0, facing +Z),
## with an opening `gap` either side of the middle.
func _wall(v: Node, side: Node3D, L: float, gap: float, north: bool, icon: Texture2D) -> void:
	var spans := [[-L - 0.3, -gap], [gap, L + 0.3]] if gap > 0.0 else [[-L - 0.3, L + 0.3]]
	var top := height
	for s in spans:
		var a: float = s[0]
		var b: float = s[1]
		var w := b - a
		var cx := (a + b) * 0.5
		_box(v, side, Vector3(w, wainscot, 0.2), "wood", Vector3(cx, wainscot * 0.5, -0.1))
		_box(v, side, Vector3(w, 0.1, 0.24), "wood_light", Vector3(cx, wainscot, -0.08))
		_box(v, side, Vector3(w, top - wainscot, 0.12), panel, Vector3(cx, (top + wainscot) * 0.5, -0.12))
		_box(v, side, Vector3(w, 0.32, 0.3), "wood", Vector3(cx, top, -0.05))
	if gap > 0.0:
		# the opening's frame and its short curtain
		for x in [-gap, gap]:
			_box(v, side, Vector3(0.3, top + 0.2, 0.34), "wood", Vector3(x, (top + 0.2) * 0.5, -0.05))
		_box(v, side, Vector3(2.0 * gap, 0.8, 0.05), "strong", Vector3(0, top - 0.55, 0.02))
		_box(v, side, Vector3(0.05, 0.74, 0.07), "deep", Vector3(0, top - 0.56, 0.03))
		_box(v, side, Vector3(2.0 * gap + 0.3, 0.3, 0.3), "wood", Vector3(0, top, -0.05))
	# posts, a lantern on every lantern_every'th
	var n := int(floor(2.0 * L / post_gap))
	var k := 0
	for i in n + 1:
		var x := -L + 2.0 * L * i / maxf(n, 1)
		if gap > 0.0 and absf(x) < gap + 0.4:
			continue
		if north and banner.x > 0.0 and absf(x) < banner.x * 0.5 + 0.3:
			continue
		_box(v, side, Vector3(0.3, top + 0.2, 0.26), "wood", Vector3(x, (top + 0.2) * 0.5, 0.0))
		if lantern_every > 0 and k % lantern_every == 1 and absf(x) < L - 0.5:
			_lantern(v, side, Vector3(x, 2.7, 0.42))
		k += 1
	if north and banner.x > 0.0:
		_box(v, side, Vector3(banner.x, banner.y, 0.06), "strong", Vector3(0, top - banner.y * 0.5 - 0.1, 0.0))
		_box(v, side, Vector3(banner.x + 0.1, 0.14, 0.12), "gold", Vector3(0, top - 0.12, 0.02))
		_box(v, side, Vector3(banner.x, 0.16, 0.09), "deep", Vector3(0, top - banner.y - 0.02, 0.01))
		for x in [-banner.x * 0.5, banner.x * 0.5]:
			_box(v, side, Vector3(0.12, banner.y + 0.1, 0.1), "gold_deep", Vector3(x, top - banner.y * 0.5 - 0.1, 0.02))
		if icon:
			var q := QuadMesh.new()
			q.size = Vector2(1.9, 1.9)
			var m := StandardMaterial3D.new()
			m.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
			m.albedo_texture = icon
			m.albedo_color = v.tone("gold")
			m.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA_SCISSOR
			m.alpha_scissor_threshold = 0.5
			var crest := MeshInstance3D.new()
			crest.mesh = q
			crest.material_override = m
			crest.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			crest.position = Vector3(0, top - banner.y * 0.5 - 0.05, 0.04)
			side.add_child(crest)


func _box(v: Node, side: Node3D, size: Vector3, role: String, at: Vector3) -> void:
	var mi := MeshInstance3D.new()
	mi.mesh = Style.rounded_box(size * 0.5, minf(0.04, size.z * 0.4))
	mi.material_override = _toon(v, role, 0.014)
	mi.position = at
	side.add_child(mi)


## A round paper lantern hung off a post: glowing paper between dark caps.
func _lantern(v: Node, side: Node3D, at: Vector3) -> void:
	var prof := PackedVector2Array()
	for k in 11:
		var a := PI * k / 10.0
		prof.append(Vector2(0.22 * sin(a), -0.3 * cos(a)))
	var paper := MeshInstance3D.new()
	paper.mesh = VenueMesh.lathe(prof, 24)
	var m := StandardMaterial3D.new()
	m.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	m.albedo_color = v.tone("paper").lerp(v.tone("gold"), 0.35)
	paper.material_override = m
	paper.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	paper.position = at
	side.add_child(paper)
	for y in [0.28, -0.28]:
		var cap := MeshInstance3D.new()
		cap.mesh = VenueMesh.lathe(VenueMesh.cylinder_profile(0.12, -0.04, 0.04, 0.02), 16)
		cap.material_override = _toon(v, "deep", 0.008)
		cap.position = at + Vector3(0, y, 0)
		side.add_child(cap)
	var arm := MeshInstance3D.new()
	arm.mesh = Style.rounded_box(Vector3(0.025, 0.025, 0.21), 0.01)
	arm.material_override = _toon(v, "wood", 0.0)
	arm.position = at + Vector3(0, 0.36, -0.21)
	side.add_child(arm)


func _process(_delta: float) -> void:
	if not cutaway():
		return
	var vp := get_viewport()
	var cam := vp.get_camera_3d() if vp else null
	if cam == null:
		return
	var c := cam.global_position
	for s in _sides:
		var n: Vector3 = global_transform.basis * (s[1] as Vector3)
		var p: Vector3 = global_transform * (s[2] as Vector3)
		(s[0] as Node3D).visible = (c - p).dot(n) > -0.2
