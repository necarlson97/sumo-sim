extends Node3D
## The hip-height goal (a stage asking for a pelvis height: crouch_walk), drawn
## as level hoops round the hips, like hula hoops:
##
##   goal    at the asked-for height, in the gyoji's robe colour (the stage's ask,
##           as the referee's), with an arrow on each side of it (on screen, left
##           and right) saying which way the hips should go:
##             level        the hips are at the goal (green)
##             tilted up    the hips are too low, up to TILT_MAX at TILT_FULL x sigma (red)
##             tilted down  the hips are too high, likewise
##           Each arrow grows from the hoop's rim outward, tilting about it; its
##           colour runs green -> red with the reward's hold term, exp(-(error / sigma)^2).
##   bounds  thinner hoops at the asked-for height +- gap: the off-height cutoff
##           (crouch_walk off_gap). Hips past one for `grace` s in one go end the
##           episode.
##   hips    at the pelvis, ink coloured, and a clock while the hips are past a
##           bound: red fills it clockwise (seen from above) from straight in front
##           of the wrestler, full at `grace`, when the cutoff ends the episode.
##           Back inside the bounds, the clock starts over (empty).
##
## From the replay's "height_goal" (sumo/replay.py): {body (the pelvis), y (per
## frame, m, -1 = none asked), sigma (m), and with a cutoff gap (m) and grace (s)}.
## All hidden while nothing is asked (a lead-in); replays without a cutoff get no
## bounds and an empty clock.

const Style = preload("res://style.gd")

const RADIUS := 0.42          # m, the hoops' middle line
const TUBE := 0.016           # m, the goal hoop's thickness (radius)
const BOUND_TUBE := 0.008     # m, the bounds'
const HIPS_TUBE := 0.013      # m, the hips' hoop's
const HIPS_RADIUS := 0.40     # m: a little inside the others, so it reads when they line up
const ARROW_GAP := 0.05       # m between the rim and an arrow's tail
const ARROW_LEN := Vector2(0.16, 0.30)  # m, on target .. TILT_FULL off
const ARROW_R := 0.014        # m, shaft radius
const TILT_MAX := deg_to_rad(80.0)
const TILT_FULL := 2.0        # x sigma: error at which the arrows are fully tilted
const GOOD := Color("4fc46a")
const BAD := Color("ff5f4a")

const CLOCK_SHADER := """
shader_type spatial;
render_mode unshaded, cull_disabled;
uniform vec4 base : source_color;
uniform vec4 fill_color : source_color;
uniform float fill = 0.0;
varying vec3 lp;
void vertex() { lp = VERTEX; }
void fragment() {
	// 0 at local +X (the wrestler's front), growing toward +Z: clockwise from above
	float a = mod(atan(lp.z, lp.x), 6.28318530718) / 6.28318530718;
	ALBEDO = (a < fill ? fill_color : base).rgb;
}
"""

var dt := 0.02
var ys: Array = []
var sigma := 0.06
var gap := -1.0               # m, -1 = no cutoff
var grace := 1.0
var off: PackedFloat32Array   # per frame, s spent past a bound in one go (the stage's off_t)
var pelvis: Node3D
var hoop: MeshInstance3D
var bounds: Array = []        # [lower, upper] MeshInstance3D
var hips_hoop: MeshInstance3D
var _clock: ShaderMaterial
var arrows: Array = []        # [{root, mat, shaft, tip}], left then right


## False if the replay asks for no hip height (then nothing is built).
func setup(data: Dictionary, bodies: Array, robe: Color) -> bool:
	var hg = data.get("height_goal")
	if not hg is Dictionary:
		return false
	dt = data["dt"]
	ys = hg["y"]
	sigma = maxf(float(hg.get("sigma", 0.06)), 1e-3)
	pelvis = bodies[int(hg["body"])]
	hoop = _hoop(RADIUS, TUBE, _flat(robe))
	if hg.has("gap"):
		gap = float(hg["gap"])
		grace = maxf(float(hg.get("grace", 1.0)), 1e-3)
		for i in 2:
			bounds.append(_hoop(RADIUS, BOUND_TUBE, _flat(robe.lerp(Style.PAPER, 0.35))))
	_clock = ShaderMaterial.new()
	_clock.shader = Shader.new()
	_clock.shader.code = CLOCK_SHADER
	_clock.set_shader_parameter("base", Style.INK)
	_clock.set_shader_parameter("fill_color", BAD)
	hips_hoop = _hoop(HIPS_RADIUS, HIPS_TUBE, _clock)
	_count_off(data["frames"], int(hg["body"]))
	for side in 2:
		arrows.append(_arrow())
	return true


## The cutoff's clock per frame, as the stage counts it: dt more each frame the
## hips are more than `gap` off the asked-for height, back to 0 otherwise.
func _count_off(frames: Array, body: int) -> void:
	off.resize(ys.size())
	var acc := 0.0
	for i in ys.size():
		var y := float(ys[i])
		var past := false
		# (frame 0 is the reset, before any step the stage counts)
		if gap >= 0.0 and y >= 0.0 and i > 0 and i < frames.size():
			past = absf(float(frames[i]["p"][body][1]) - y) > gap
		acc = acc + dt if past else 0.0
		off[i] = acc


func _flat(c: Color) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	m.albedo_color = c
	return m


func _hoop(radius: float, tube: float, mat: Material) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	var torus := TorusMesh.new()
	torus.inner_radius = radius - tube
	torus.outer_radius = radius + tube
	torus.rings = 96
	torus.ring_segments = 10
	mi.mesh = torus
	mi.material_override = mat
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(mi)
	return mi


## An arrow along +Y from its tail at 0, unit length (scaled per frame), drawn
## over everything so the body never hides it.
func _arrow() -> Dictionary:
	var root := Node3D.new()
	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.no_depth_test = true
	mat.render_priority = 12
	var shaft := MeshInstance3D.new()
	var cyl := CylinderMesh.new()
	cyl.top_radius = ARROW_R
	cyl.bottom_radius = ARROW_R
	cyl.height = 1.0
	shaft.mesh = cyl
	var tip := MeshInstance3D.new()
	var cone := CylinderMesh.new()
	cone.top_radius = 0.0
	cone.bottom_radius = ARROW_R * 2.8
	cone.height = ARROW_R * 7.0
	tip.mesh = cone
	for mi in [shaft, tip]:
		(mi as MeshInstance3D).material_override = mat
		(mi as MeshInstance3D).cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		root.add_child(mi)
	add_child(root)
	return {"root": root, "mat": mat, "shaft": shaft, "tip": tip}


## The asked-for height at t (m), or -1 for none.
func _goal(t: float) -> float:
	if ys.is_empty():
		return -1.0
	var f := maxf(t, 0.0) / dt
	var i := clampi(int(f), 0, ys.size() - 1)
	var j := mini(i + 1, ys.size() - 1)
	var a := float(ys[i])
	var b := float(ys[j])
	if a < 0.0 or b < 0.0:
		return a if f - i < 0.5 else b
	return lerpf(a, b, f - i)


func update(t: float) -> void:
	if hoop == null:
		return
	var goal := _goal(t)
	var on := goal >= 0.0
	for mi in [hoop, hips_hoop] + bounds:
		(mi as Node3D).visible = on
	for a in arrows:
		(a["root"] as Node3D).visible = on
	if not on:
		return
	var hips := pelvis.global_position
	var centre := Vector3(hips.x, goal, hips.z)
	hoop.global_position = centre
	for i in bounds.size():
		(bounds[i] as Node3D).global_position = centre + Vector3(0, gap * (-1.0 if i == 0 else 1.0), 0)
	# the hips' hoop, turned to the wrestler's heading (the pelvis's +X is its front)
	var fwd := pelvis.global_transform.basis.x
	fwd.y = 0.0
	fwd = fwd.normalized() if fwd.length() > 1e-3 else Vector3.RIGHT
	hips_hoop.global_transform = Transform3D(Basis(fwd, Vector3.UP, fwd.cross(Vector3.UP)), hips)
	var f := clampi(int(round(maxf(t, 0.0) / dt)), 0, off.size() - 1)
	_clock.set_shader_parameter("fill", off[f] / grace if gap >= 0.0 and off.size() > 0 else 0.0)

	var err := hips.y - goal                     # + too high, - too low
	var k := clampf(absf(err) / (TILT_FULL * sigma), 0.0, 1.0)
	var tilt := -signf(err) * k * TILT_MAX         # up when too low
	var colour := BAD.lerp(GOOD, exp(-pow(err / sigma, 2.0)))
	var length := lerpf(ARROW_LEN.x, ARROW_LEN.y, k)
	# left / right on screen: the camera's right, kept level
	var right := Vector3.RIGHT
	var cam := get_viewport().get_camera_3d()
	if cam:
		var r := cam.global_transform.basis.x
		r.y = 0.0
		if r.length() > 1e-3:
			right = r.normalized()
	for s in 2:
		var side := -1.0 if s == 0 else 1.0
		var out := right * side
		var dir := (out * cos(tilt) + Vector3.UP * sin(tilt)).normalized()
		var a: Dictionary = arrows[s]
		var root: Node3D = a["root"]
		# +Y along dir; the other axes any frame round it
		var x := dir.cross(Vector3.UP if absf(dir.y) < 0.99 else Vector3.FORWARD).normalized()
		var z := x.cross(dir)
		root.global_transform = Transform3D(Basis(x, dir, z), centre + out * (RADIUS + ARROW_GAP))
		var head: float = (a["tip"].mesh as CylinderMesh).height
		var shaft_len := maxf(length - head, 0.01)
		(a["shaft"] as MeshInstance3D).scale = Vector3(1, shaft_len, 1)
		(a["shaft"] as MeshInstance3D).position = Vector3(0, shaft_len / 2.0, 0)
		(a["tip"] as MeshInstance3D).position = Vector3(0, shaft_len + head / 2.0, 0)
		(a["mat"] as StandardMaterial3D).albedo_color = colour
