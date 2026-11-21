@tool
extends "res://venues/venue_part.gd"
## A square lighting truss hung over the ring (a rectangular torus of box
## truss: four tube chords per side, zigzag lacing on every face, a cube node
## at each corner), on cables up to `hang_to`, with spotlight cans on its
## inner bottom chords aimed at the clay. `spots` of them are real
## SpotLight3Ds (the toon shaders end their pools crisply: look_reach), the
## rest are just cans. Every lit can shares one `light` colour (the bulb, a
## little hotter, the lens halo, the beam, the pool it casts and the ash it
## catches). The lens halo is crisp rings that show as the lens turns to the
## camera (spot_lens.gdshader, `halo`); the beam (spot_beam.gdshader) is a
## see-through tint of the cone (`beam_alpha`) with halftone dots near the can
## full size down to `dots_full_above` m over the clay, shrinking to nothing by `dots_above` m; the SpotLight3D casts a hard-edged
## pool of the same cone (the toon shaders end it crisply, look_reach, and
## leave its shadows unlit), so wrestlers cut shadows into the coloured ring.
## Two of the lit cans follow the wrestlers (plan(), update(): A and B each
## get the one aimed nearest where they start), slowly and within
## `follow_limit` of rest; the others go dark (`static_spots` keeps them lit,
## still). The bulb is near white (`bulb_white`) with a bloom (spot_glow).
## beams() hands the cones to other parts (drifting ash lights up in them).
## This node's origin is the ring's middle at the floor.

const BeamShader = preload("res://venues/spot_beam.gdshader")
const LensShader = preload("res://venues/spot_lens.gdshader")
const GlowShader = preload("res://venues/spot_glow.gdshader")
const LENS_AT := 0.25          # m down the can's axis to its lens
const LENS_R := 0.165          # m: the lens's radius
const ReplayGeoms = preload("res://replay_geoms.gd")
const FOLLOW_H := 1.0 / 30.0   # s between a follow path's aims
const CLAY_Y := 0.5            # m: the clay's top in this node's frame (its origin on the floor)

@export var half := 4.6:               # m: the truss's centreline, half its width
	set(v):
		half = v
		changed()
@export var height := 11.0:            # m above the floor
	set(v):
		height = v
		changed()
@export var depth := 0.55:             # m: the truss's square section
	set(v):
		depth = v
		changed()
@export var hang_to := Vector2(5.6, 15.4):   # cables run up to this apothem and height (0: none)
	set(v):
		hang_to = v
		changed()
@export var cans_per_side := 4:
	set(v):
		cans_per_side = v
		changed()
@export var aim_y := 0.6:              # m above the floor ... at the clay (the floor is 0.5 below the clay)
	set(v):
		aim_y = v
		changed()
@export var aim_spread := 1.6:         # m: each can aims this far toward its own side of the ring
	set(v):
		aim_spread = v
		changed()
@export var spots := 4:                # how many cans really light (one per side's middle pair, ...)
	set(v):
		spots = v
		changed()
@export var light := Color("feb95e"):   # every lit can's colour (the fire's tip)
	set(v):
		light = v
		changed()
@export var spot_energy := 0.15:
	set(v):
		spot_energy = v
		changed()
@export var spot_angle := 7.0:         # degrees: the cone's half angle (the beam drawn and the pool cast)
	set(v):
		spot_angle = v
		changed()
@export var beam_alpha := 0.125:       # the beam's tint (0: no beam drawn)
	set(v):
		beam_alpha = v
		changed()
@export var beam_lighten := 0.5:       # the beam (tint and dots) this far toward white: the value of the light it casts on the pale clay
	set(v):
		beam_lighten = v
		changed()
@export var dots_alpha := 0.8:         # the halftone dots near the can (0: none)
	set(v):
		dots_alpha = v
		changed()
@export var dots_full_above := 6.0:    # m over the clay down to which the dots keep their full size
	set(v):
		dots_full_above = v
		changed()
@export var dots_above := 3.0:         # m over the clay where the dots have shrunk to nothing
	set(v):
		dots_above = v
		changed()
@export var dots_cell := 0.06:         # m between dots, on the beam's surface
	set(v):
		dots_cell = v
		changed()
@export var static_spots := false:     # the lit cans that follow nobody stay lit (off: only the two following ones light)
	set(v):
		static_spots = v
		changed()
@export var bulb_white := 0.85:        # the bulb and its halo this far from the light's colour toward white
	set(v):
		bulb_white = v
		changed()
@export var glow := 0.5:               # the bulb's bloom (0: none)
	set(v):
		glow = v
		changed()
@export var glow_size := 1.6:          # m: its radius
	set(v):
		glow_size = v
		changed()
@export var halo := 0.85:               # the lens halo's opacity (0: none)
	set(v):
		halo = v
		changed()
@export var follow_limit := 15.0:      # degrees: how far a following spot turns from where it rests (0: none follow)
	set(v):
		follow_limit = v
		changed()
@export var follow_lag := 1.6          # s: how slowly a following spot eases toward its wrestler
@export_group("Roles")
@export var steel := "light"
@export var can_role := "shade"


var _spots: Array = []      # the lit cans: pivot, rest basis, at, aim, dir, back, follow (-1, 0 A, 1 B), path


func _make(v: Node) -> void:
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var h := depth * 0.5
	var r := 0.035
	for side in 4:
		var b := Basis(Vector3.UP, PI * 0.5 * side)
		# the side runs along x at z = -half, from -half to half (between the corner nodes)
		var x0 := -half + h
		var x1 := half - h
		var chord := []
		for cy in [-h, h]:
			for cz in [-h, h]:
				chord.append(Vector2(cy, cz))
				VenueMesh.tube_into(st, b * Vector3(x0, height + cy, -half + cz), b * Vector3(x1, height + cy, -half + cz), r * 1.4, 6)
		var n := maxi(int(round((x1 - x0) / depth)), 2)
		# lacing on the four faces: top, bottom, inner, outer
		for face in [[Vector2(h, -h), Vector2(h, h)], [Vector2(-h, -h), Vector2(-h, h)], [Vector2(-h, h), Vector2(h, h)], [Vector2(-h, -h), Vector2(h, -h)]]:
			for k in n:
				var xa := lerpf(x0, x1, float(k) / n)
				var xb := lerpf(x0, x1, float(k + 1) / n)
				var pa: Vector2 = face[k % 2]
				var pb: Vector2 = face[(k + 1) % 2]
				VenueMesh.tube_into(st, b * Vector3(xa, height + pa.x, -half + pa.y), b * Vector3(xb, height + pb.x, -half + pb.y), r, 5)
		# the corner node
		var corner := b * Vector3(-half, height, -half)
		VenueMesh.box_into(st, corner, Vector3(h + 0.04, 0, 0), Vector3(0, h + 0.04, 0), Vector3(0, 0, h + 0.04))
	var mesh := st.commit()
	var mi := put_mesh(mesh, _toon(v, steel, 0.0), Transform3D.IDENTITY, 0.008, v)
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	# cables
	if hang_to != Vector2.ZERO:
		var cs := SurfaceTool.new()
		cs.begin(Mesh.PRIMITIVE_TRIANGLES)
		for side in 4:
			var b := Basis(Vector3.UP, PI * 0.5 * side)
			var corner := b * Vector3(-half, height + h + 0.04, -half)
			var top := b * (Vector3(-1, 0, -1).normalized() * hang_to.x / cos(PI / 12.0)) + Vector3(0, hang_to.y, 0)
			VenueMesh.tube_into(cs, corner, top, 0.018, 5)
		var cm := put_mesh(cs.commit(), _toon(v, "shade", 0.0))
		cm.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_spots.clear()
	for c in _cans():
		_can(v, c[0], c[1], c[2])


## Every can: [at, aim, lit], in this node's frame (the middle cans of each side light first).
func _cans() -> Array:
	var h := depth * 0.5
	var order := []
	for k in cans_per_side:
		order.append(k)
	order.sort_custom(func(a, b): return absf(a - (cans_per_side - 1) * 0.5) < absf(b - (cans_per_side - 1) * 0.5))
	var lit := 0
	var lit_ids := {}
	for k in order:
		for side in 4:
			if lit < spots:
				lit_ids[side * 100 + k] = true
				lit += 1
	var out := []
	for side in 4:
		var b := Basis(Vector3.UP, PI * 0.5 * side)
		for k in cans_per_side:
			var x := lerpf(-half + 0.9, half - 0.9, (k + 0.5) / cans_per_side)
			var at := b * Vector3(x, height - h - 0.32, -half + h * 0.5)
			var aim := b * Vector3(x * 0.35, aim_y, -aim_spread)
			out.append([at, aim, lit_ids.has(side * 100 + k)])
	return out


## The lit cans' beams, in world space: [apex, axis (unit), half angle (rad),
## length (m)]. The apex is the cone's point behind the lens (_apex_back).
func beams() -> Array:
	var out := []
	var g := global_transform
	var back := _apex_back()
	if not _spots.is_empty():
		for sp in _spots:
			if not sp.get("on", true):
				continue
			var pv: Node3D = sp["pivot"]
			var dir := -(pv.transform.basis.y).normalized()
			var at: Vector3 = sp["at"]
			var apex := at + dir * (LENS_AT - back)
			out.append([g * apex, (g.basis * dir).normalized(), deg_to_rad(spot_angle), at.distance_to(sp["aim"]) - LENS_AT + back + 0.6])
		return out
	for c in _cans():
		if not c[2]:
			continue
		var at: Vector3 = c[0]
		var dir := ((c[1] as Vector3) - at).normalized()
		var apex := at + dir * (LENS_AT - back)
		out.append([g * apex, (g.basis * dir).normalized(), deg_to_rad(spot_angle), at.distance_to(c[1]) - LENS_AT + back + 0.6])
	return out


## How far behind the lens the cone's point is, so the cone is the lens's width
## there: the light sits at that point, so the pool it casts and the beam drawn
## from the lens are the same cone.
func _apex_back() -> float:
	return LENS_R / tan(deg_to_rad(spot_angle))


func light_color(_v: Node = null) -> Color:
	return light


## A spotlight can at `at` aimed at `aim`, hung from a yoke. A lit one's
## can, lens, halo, beam and light hang on a pivot at `at` (beam down its -Y),
## which update() turns to follow a wrestler (plan()).
func _can(v: Node, at: Vector3, aim: Vector3, lit: bool) -> void:
	var dir := (aim - at).normalized()
	var x := dir.cross(Vector3.UP).normalized()
	if x.length() < 0.5:
		x = Vector3.RIGHT
	var z := x.cross(-dir)
	var b := Basis(x, -dir, z)        # the lathe's +Y points back up the beam
	var pivot := Node3D.new()
	put(pivot, Transform3D(b, at))
	into = pivot
	var can := put_lathe(v, PackedVector2Array([Vector2(0, 0.26), Vector2(0.12, 0.26), Vector2(0.15, 0.2), Vector2(0.17, -0.16),
		Vector2(0.2, -0.2), Vector2(0.2, -0.24), Vector2(0.0, -0.24)]), can_role, Transform3D.IDENTITY, 0.01, 16)
	can.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var lens := MeshInstance3D.new()
	lens.mesh = VenueMesh.lathe(VenueMesh.cylinder_profile(0.165, -0.255, -0.235, 0.005, 1), 16)
	if lit:
		var lm: StandardMaterial3D = v.glow_mat("paper")
		lm.albedo_color = light.lerp(Color.WHITE, bulb_white)   # the bulb, near white
		lens.material_override = lm
	else:
		lens.material_override = v.glow_mat("paper", 0.86)
	lens.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	put(lens)
	into = null
	# the yoke up to the truss's chord (it stays put)
	var yoke := put_box(v, Vector3(0.05, 0.36, 0.05), can_role, Transform3D(Basis(), at + Vector3(0, 0.2, 0)), 0.01, 0.0)
	yoke.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	if not lit:
		return
	var dist := at.distance_to(aim)
	var back := _apex_back()
	var sp := {"pivot": pivot, "rest": b, "at": at, "aim": aim, "dir": dir, "back": back,
		"follow": -1, "path": PackedVector3Array(), "lens": lens, "lit_mat": lens.material_override,
		"off_mat": v.glow_mat("paper", 0.86), "lit": []}
	_spots.append(sp)
	into = pivot
	var s := SpotLight3D.new()
	s.light_color = light_color(v)
	s.light_energy = spot_energy
	s.spot_range = (dist - LENS_AT + back) * 1.6
	s.spot_angle = spot_angle
	s.spot_angle_attenuation = 0.05     # flat to the rim: a hard-edged pool
	s.spot_attenuation = 0.0
	s.shadow_enabled = true
	s.shadow_opacity = 1.0
	s.shadow_normal_bias = 2.5    # no self-shadow speckle on curved bodies (their terminator comes from look_reach_at)
	s.light_specular = 0.25     # marks it capped: overlapping pools take the brightest, not the sum (look.gdshaderinc look_light)
	# at the cone's point behind the lens, looking down the pivot's -Y (the can and truss cast no shadows)
	put(s, Transform3D(Basis(Vector3.RIGHT, Vector3.FORWARD, Vector3.UP), Vector3(0, back - LENS_AT, 0)))
	sp["lit"].append(s)
	if glow > 0.0:
		var gq := MeshInstance3D.new()
		gq.mesh = QuadMesh.new()
		var gm := ShaderMaterial.new()
		gm.shader = GlowShader
		gm.set_shader_parameter("color", light.lerp(Color.WHITE, bulb_white))
		gm.set_shader_parameter("strength", glow)
		gm.set_shader_parameter("size", glow_size)
		gq.material_override = gm
		gq.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		gq.extra_cull_margin = glow_size * 2.0
		put(gq, Transform3D(Basis(Vector3.RIGHT, Vector3.BACK, Vector3.DOWN), Vector3(0, -0.262, 0)))
		sp["lit"].append(gq)
	if halo > 0.0:
		var q := MeshInstance3D.new()
		q.mesh = QuadMesh.new()
		var hm := ShaderMaterial.new()
		hm.shader = LensShader
		hm.set_shader_parameter("color", light.lerp(Color.WHITE, bulb_white * 0.9))   # the glare
		hm.set_shader_parameter("alpha", halo)
		hm.render_priority = 1     # over the bloom
		q.material_override = hm
		q.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		put(q, Transform3D(Basis(Vector3.RIGHT, Vector3.BACK, Vector3.DOWN), Vector3(0, -0.262, 0)))   # +Z down the beam
		sp["lit"].append(q)
	if beam_alpha > 0.0 or dots_alpha > 0.0:
		var L := dist - LENS_AT + 0.6
		var R := LENS_R + L * tan(deg_to_rad(spot_angle))
		var cone := MeshInstance3D.new()
		cone.mesh = VenueMesh.lathe(PackedVector2Array([Vector2(LENS_R, 0.0), Vector2(R, -L)]), 48)
		var m := ShaderMaterial.new()
		m.shader = BeamShader
		m.set_shader_parameter("color", light.lerp(Color.WHITE, beam_lighten))
		m.set_shader_parameter("alpha", beam_alpha)
		m.set_shader_parameter("dots_alpha", dots_alpha)
		var lens_y := (at + dir * LENS_AT).y
		m.set_shader_parameter("dots_reach", maxf(lens_y - (CLAY_Y + dots_above), 0.0) / maxf(-dir.y, 0.05))
		m.set_shader_parameter("dots_hold", maxf(lens_y - (CLAY_Y + dots_full_above), 0.0) / maxf(-dir.y, 0.05))
		m.set_shader_parameter("beam_length", L)
		m.set_shader_parameter("radius", R)
		m.set_shader_parameter("apex", LENS_R)
		m.set_shader_parameter("cell", dots_cell)
		cone.material_override = m
		cone.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		cone.extra_cull_margin = 2.0
		put(cone, Transform3D(Basis.IDENTITY, Vector3(0, -LENS_AT, 0)))
		sp["lit"].append(cone)
	into = null


# ------------------------------------------------------------------ following

## Picks a lit can for each wrestler (the one aimed nearest where they start;
## the rest stay put) and plans its aim over the replay: toward the clay under
## their pelvis, held within `follow_limit` of where it rests, eased very
## slowly (`follow_lag`). Closed form in the replay clock: a path of aims at
## FOLLOW_H steps that update() reads, so scrubbing and slowmo just work.
func plan(data: Dictionary, _win: Dictionary, _thuds: Array) -> void:
	for sp in _spots:
		sp["follow"] = -1
		sp["path"] = PackedVector3Array()
		(sp["pivot"] as Node3D).transform.basis = sp["rest"]
		_light(sp, true)
	var frames: Array = data.get("frames", [])
	var dt := float(data.get("dt", 0.02))
	var ws := ReplayGeoms.wrestlers(data)
	if frames.is_empty() or ws.size() < 2 or _spots.is_empty() or follow_limit <= 0.0:
		return
	ws.sort_custom(func(p, q): return str(p["prefix"]) < str(q["prefix"]))     # A, then B
	var inv := global_transform.affine_inverse()
	var taken := {}
	for wi in 2:
		var p0 := _pelvis(frames, dt, ws[wi]["pelvis"], 0.0, inv)
		var best := -1
		var best_d := INF
		for si in _spots.size():
			if taken.has(si):
				continue
			var aim: Vector3 = _spots[si]["aim"]
			var dd := Vector2(aim.x - p0.x, aim.z - p0.z).length()
			if dd < best_d:
				best_d = dd
				best = si
		if best < 0:
			break
		taken[best] = true
		var sp: Dictionary = _spots[best]
		sp["follow"] = wi
		var rest: Vector3 = sp["dir"]
		var apex: Vector3 = (sp["at"] as Vector3) + rest * (LENS_AT - float(sp["back"]))
		var lim := deg_to_rad(follow_limit)
		var T := (frames.size() - 1) * dt
		var n := int(ceil(T / FOLLOW_H)) + 1
		var path := PackedVector3Array()
		path.resize(n)
		var k := 1.0 - exp(-FOLLOW_H / maxf(follow_lag, 0.01))
		var d := Vector3.ZERO
		for i in n:
			var p := _pelvis(frames, dt, ws[wi]["pelvis"], i * FOLLOW_H, inv)
			var want := (Vector3(p.x, CLAY_Y, p.z) - apex).normalized()
			var ang := rest.angle_to(want)
			if ang > lim:
				want = rest.slerp(want, lim / ang)
			d = want if i == 0 else d.slerp(want, k).normalized()
			path[i] = d
		sp["path"] = path
	if not static_spots:
		for sp2 in _spots:
			_light(sp2, int(sp2["follow"]) >= 0)


## A lit can on or off: its light, glow, halo and beam shown, its bulb lit.
func _light(sp: Dictionary, on: bool) -> void:
	sp["on"] = on
	for n in sp["lit"]:
		(n as Node3D).visible = on
	(sp["lens"] as MeshInstance3D).material_override = sp["lit_mat"] if on else sp["off_mat"]


## Wrestler body k's position at t, in this node's frame.
func _pelvis(frames: Array, dt: float, k: int, t: float, inv: Transform3D) -> Vector3:
	var fa := ReplayGeoms.frame_at(frames, dt, t)
	var a: Array = frames[fa[0]]["p"][k]
	var b: Array = frames[fa[1]]["p"][k]
	var w := float(fa[2])
	return inv * Vector3(lerpf(a[0], b[0], w), lerpf(a[1], b[1], w), lerpf(a[2], b[2], w))


func update(t: float) -> void:
	for sp in _spots:
		var path: PackedVector3Array = sp["path"]
		if path.is_empty():
			continue
		var f := clampf(t / FOLLOW_H, 0.0, float(path.size() - 1))
		var i0 := int(floor(f))
		var d := path[i0].slerp(path[mini(i0 + 1, path.size() - 1)], f - i0).normalized()
		var q := Quaternion(sp["dir"] as Vector3, d)
		(sp["pivot"] as Node3D).transform.basis = Basis(q) * (sp["rest"] as Basis)
