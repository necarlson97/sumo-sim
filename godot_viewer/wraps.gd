extends Node3D
## Thick bandage wraps on the segments either side of a joint a wrestler hurt
## (sumo/injuries.py: a joint driven hard past the end of its range in a bout).
## Visual only. A knee injury wraps the bottom of the thigh and the top of the
## shin; a shoulder or hip only the arm's or thigh's top (the other side is
## trunk, under the mawashi). Back and neck injuries are recorded but not drawn.
##
## Each wrap is a short tube hugging one end of a segment's capsule, closed over
## that end by a rounded cap (the capsule's hemisphere, grown by the cloth), so
## the wraps above and below a joint overlap over it like one continuous
## wrapping. The ankle's lower wrap cups the heel of the foot's box. Built once
## in the geom's own mesh frame and parented beside it, so they pose with the
## body. "near" is the end nearer the segment's joint, which sits at its part's
## origin. (Wraps that bend with the joint, a bridge rebuilt every frame between
## two open sleeves, are shelved unfinished on branch wraps-bent-bridge.)
##
##   var wraps := Wraps.new(); add_child(wraps)
##   wraps.setup(geoms, Wraps.areas_now(wrestler_id))      # or the replay's meta "wraps"
##
## `geoms` maps geom kind ("thigh_l", ...) to [MeshInstance3D, replay geom], as
## body_hair.gd's. Freeing the node takes the wraps with it. Viewer flag
## --wraps-all=knee_l,elbow_r,... wraps those areas on everyone (previews).

const Roster = preload("res://roster_data.gd")
const Ledger = preload("res://canon_ledger.gd")
const Style = preload("res://style.gd")

## injury area (injuries.py AREA, without the side) -> [[geom kind, end], ...]
const SITES := {
	"knee": [["thigh", "far"], ["shin", "near"]],
	"ankle": [["shin", "far"], ["foot", "near"]],
	"elbow": [["upper_arm", "far"], ["forearm", "near"]],
	"wrist": [["forearm", "far"]],      # (no wrist joint in the sim: scenes' own injuries, stare_down.gd)
	"shoulder": [["upper_arm", "near"]],
	"hip": [["thigh", "near"]],
}
const LENGTH := 0.45          # of a capsule's straight part a wrap covers
const MAX_LENGTH := 0.11      # m
const FOOT_LENGTH := 0.32     # of the foot's length
const THICK := 0.22           # cloth thickness, as a share of the limb's radius
const THICK_RANGE := Vector2(0.012, 0.022)   # m
const AROUND := 32
const ALONG := 10
const CAP := 8                # rings round the cap
const CLOTH := Color(0.95, 0.93, 0.87)

var meshes: Array[MeshInstance3D] = []


## Wrap `areas` ("knee_l", "elbow_r", ...; others are skipped) on the body whose
## geoms are `geoms`, replacing any wrapped before.
func setup(geoms: Dictionary, areas: Array) -> void:
	clear()
	for arg in OS.get_cmdline_user_args():      # preview: wrap these areas on everyone
		if arg.begins_with("--wraps-all="):
			areas = Array(arg.trim_prefix("--wraps-all=").split(","))
	for area in areas:
		var a := str(area)
		var side := a.substr(a.length() - 2) if a.ends_with("_l") or a.ends_with("_r") else ""
		var base := a.trim_suffix(side)
		var sites: Array = SITES.get(base, [])
		for site in sites:
			var kind: String = site[0] + side
			if geoms.has(kind):
				_wrap(geoms[kind], site[1] == "near")


## The areas wrestler `id` has wrapped now (canon_ledger.gd now(): between
## basho, the morning after the latest one), or at instant `at` (canon_time.gd).
static func areas_now(id: String, at := Vector2(NAN, NAN)) -> Array:
	var led = Ledger.shared()
	return led.injured_at(id, led.now() if is_nan(at.x) else at)


## What a bout replay's wrestler wore: meta "wraps" {"east": [...], "west": [...]},
## matched by name to meta "east" / "west".
static func areas_in_replay(meta: Dictionary, name: String) -> Array:
	var w: Dictionary = meta.get("wraps", {})
	for side in ["east", "west"]:
		if str(meta.get(side, "")) == name:
			return w.get(side, [])
	return []


func clear() -> void:
	for mi in meshes:
		if is_instance_valid(mi):
			mi.queue_free()
	meshes.clear()


func _exit_tree() -> void:
	clear()


# ---------------------------------------------------------------------- building

## Wrap geom `gm` at the end near its joint (or the far end).
func _wrap(gm: Array, near: bool) -> void:
	var skin: MeshInstance3D = gm[0]
	var g: Dictionary = gm[1]
	var size: Array = g["size"]
	# the joint (the part's origin) in the mesh's frame: which end is near it
	var joint := skin.transform.affine_inverse() * Vector3.ZERO
	var mesh: ArrayMesh
	match g["type"]:
		"capsule":
			var r: float = size[0]
			var h: float = size[1] / 2.0 - r
			var length := minf(LENGTH * 2.0 * h, MAX_LENGTH)
			var s := signf(joint.y) if near else -signf(joint.y)
			var axes := [Vector3.BACK, Vector3.RIGHT, Vector3.UP]     # cross-section z, x; along y (z × x = y)
			# the cap is the capsule's own hemisphere, centred where its straight part ends;
			# a tapered limb (a lathe "profile") is followed: its end's radius, the tube narrowing with it
			var taper := Callable()
			if g.has("profile"):
				var prof: Array = g["profile"]
				var yj := -h if Style._joint_down(g) else h        # the joint end's sphere centre (mesh y)
				var radius := func(axial: float) -> float:
					return _profile_r(prof, (s * axial - yj) * -signf(yj))
				r = radius.call(h)
				var r_end := r
				taper = func(axial: float) -> float: return radius.call(axial) / r_end
			mesh = _wrap_mesh(axes, Vector2(r, r), 2.0, s, h, length, r, _thick(r), taper)
		"box":
			var full := Vector3(size[0], size[1], size[2])
			var a := 0 if full.x >= full.y and full.x >= full.z else (1 if full.y >= full.z else 2)
			var b := (a + 1) % 3
			var c := (a + 2) % 3
			var along := Vector3.ZERO
			along[a] = 1.0
			var e1 := Vector3.ZERO
			e1[b] = 1.0
			var e2 := Vector3.ZERO
			e2[c] = 1.0
			var s := signf(joint[a]) if near else -signf(joint[a])
			var half := Vector2(full[b], full[c]) / 2.0
			# a cup over the heel: the cap starts `depth` short of the box's end and
			# closes just past it
			var depth := 0.8 * minf(half.x, half.y)
			var length := FOOT_LENGTH * full[a] - depth
			mesh = _wrap_mesh([e1, e2, along], half, 5.0, s, full[a] / 2.0 - depth, length, depth,
				_thick(minf(half.x, half.y)))
		_:
			return
	var mi := MeshInstance3D.new()
	mi.name = "Wraps"
	mi.mesh = mesh
	mi.transform = skin.transform
	mi.material_override = _material()
	skin.get_parent().add_child(mi)
	meshes.append(mi)


## Where a wrap at the joint end (`near`, or the far end) of geom `gm` lies, in
## its mesh's frame: {at (the wrap's joint end: where the straight part ends,
## or where the heel cup starts), dir (unit, from there back along the
## segment), length (how far the wrap reaches along it)}; {} for other shapes.
## For anything drawn the same size round a joint (swelling.gd).
static func site(gm: Array, near: bool) -> Dictionary:
	var skin: MeshInstance3D = gm[0]
	var g: Dictionary = gm[1]
	var size: Array = g["size"]
	var joint := skin.transform.affine_inverse() * Vector3.ZERO
	match g["type"]:
		"capsule":
			var r: float = size[0]
			var h: float = size[1] / 2.0 - r
			var s := signf(joint.y) if near else -signf(joint.y)
			return {"at": Vector3.UP * (s * h), "dir": Vector3.DOWN * s,
				"length": minf(LENGTH * 2.0 * h, MAX_LENGTH)}
		"box":
			var full := Vector3(size[0], size[1], size[2])
			var a := 0 if full.x >= full.y and full.x >= full.z else (1 if full.y >= full.z else 2)
			var along := Vector3.ZERO
			along[a] = 1.0
			var s := signf(joint[a]) if near else -signf(joint[a])
			var depth := 0.8 * minf(full[(a + 1) % 3], full[(a + 2) % 3]) / 2.0
			return {"at": along * (s * (full[a] / 2.0 - depth)), "dir": -along * s,
				"length": FOOT_LENGTH * full[a] - depth}
	return {}


## A lathe profile's radius ([[z, r], ...], z from the joint end's sphere centre) at `z`.
static func _profile_r(prof: Array, z: float) -> float:
	for i in range(1, prof.size()):
		var a: Array = prof[i - 1]
		var b: Array = prof[i]
		if z <= float(b[0]) or i == prof.size() - 1:
			var t := clampf((z - float(a[0])) / maxf(float(b[0]) - float(a[0]), 1e-6), 0.0, 1.0)
			return lerpf(float(a[1]), float(b[1]), t)
	return float(prof[0][1])


static func _thick(r: float) -> float:
	return clampf(THICK * r, THICK_RANGE.x, THICK_RANGE.y)


## A wrap round one end of a segment: a tube round its cross-section (a
## superellipse with half-sizes `half`, power `n`: 2 a circle, higher squarer,
## for the foot's rounded box) in the plane of axes[0], axes[1], running along
## axes[2] toward the end on side `s` (+1 / -1), from `length` short of `cap_at`
## up to it, then closing over the end in a rounded cap reaching
## `cap_depth` further (a hemisphere, for a capsule), all standing `thick` off
## the skin. The open edge rolls back down to the skin as a lip. `taper`, if
## given, scales the tube's cross-section at each axial position (a tapered
## limb's radius there over its end's).
static func _wrap_mesh(axes: Array, half: Vector2, n: float, s: float, cap_at: float, length: float,
		cap_depth: float, thick: float, taper := Callable()) -> ArrayMesh:
	var e1: Vector3 = axes[0]
	var e2: Vector3 = axes[1]
	var ax: Vector3 = axes[2]
	# rings from the open edge to the cap's pole: [axial position, cross-section
	# scale, lift off the skin, normal's share along the axis (toward the end), v]
	var rings := []
	for j in ALONG + 1:
		var v := float(j) / ALONG
		var dv := 0.01
		var slope := thick * (_lip(v + dv) - _lip(v - dv)) / (2.0 * dv * length)
		var at := cap_at - (1.0 - v) * length
		var k := 1.0           # cross-section scale: a tapered limb's radius here over the end's
		if taper.is_valid():
			k = taper.call(at)
			slope += (taper.call(at + dv * length) - taper.call(at - dv * length)) * maxf(half.x, half.y) / (2.0 * dv * length)
		rings.append([at, k, thick * _lip(v), -slope, v])
	var arc := cap_depth + thick                       # the cap's reach along the axis
	for k in range(1, CAP + 1):
		var phi := float(k) / CAP * PI / 2.0
		rings.append([cap_at + arc * sin(phi), cos(phi), thick * cos(phi), sin(phi),
			1.0 + arc * phi / length])
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	for ring in rings:
		for i in AROUND + 1:
			var u := float(i) / AROUND
			var th := u * TAU
			var p2 := _superellipse(th, half, n)
			var q2 := _superellipse(th + 0.01, half, n)
			var tang := (q2 - p2).normalized()
			var out2 := Vector2(tang.y, -tang.x)                 # outward (counter-clockwise curve)
			var base := e1 * p2.x + e2 * p2.y
			var out := e1 * out2.x + e2 * out2.y
			var c: float = ring[1]
			var w: float = ring[3]
			st.set_uv(Vector2(u, ring[4]))
			st.set_normal((out * c + ax * s * w).normalized())
			st.add_vertex(base * c + out * float(ring[2]) + ax * s * float(ring[0]))
	for j in rings.size() - 1:
		for i in AROUND:
			var a := j * (AROUND + 1) + i
			var c := a + AROUND + 1
			# rings run toward the end, along +axis or -axis: keep the faces outward
			for idx in ([a, c, a + 1, a + 1, c, c + 1] if s > 0.0 else [a, a + 1, c, a + 1, c + 1, c]):
				st.add_index(idx)
	return st.commit()


## Height of the cloth along the open part, 0..1: up fast from the skin at the
## open edge (a rolled lip), then full thickness on to the cap.
static func _lip(v: float) -> float:
	return clampf(v / 0.12, 0.0, 1.0) ** 0.5 * 1.08 - 0.08


static func _superellipse(th: float, half: Vector2, n: float) -> Vector2:
	var c := cos(th)
	var s := sin(th)
	return Vector2(half.x * signf(c) * absf(c) ** (2.0 / n), half.y * signf(s) * absf(s) ** (2.0 / n))


static var _mat: ShaderMaterial


static func _material() -> ShaderMaterial:
	if _mat == null:
		_mat = ShaderMaterial.new()
		_mat.shader = Style.shader("wraps")
		_mat.set_shader_parameter("albedo", CLOTH)
		_mat.set_shader_parameter("shade", Style.SHADE)
		var o := ShaderMaterial.new()
		o.shader = Style.shader("outline")
		o.set_shader_parameter("color", CLOTH.darkened(0.55).lerp(Style.INK, 0.4))
		o.set_shader_parameter("width", 0.007)
		_mat.next_pass = o
	return _mat
