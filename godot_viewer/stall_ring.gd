extends Node3D
## A no-progress ending (goto_facing's stall: no `stall_gain` m nearer the spot
## over `stall_window` s ends the episode), drawn as crouch_walk's hip clock
## (height_hoop.gd) lying on the clay: an ink ring round the point under the
## hips, the size of that hips hoop (HIPS_RADIUS), that red
## fills clockwise (seen from above) from straight in front of the wrestler as
## the stall clock runs, full when it ends the episode. Getting nearer the spot
## empties it again. With the hips within `ok_dist` of the spot (the target's
## "at": close enough to count) the whole ring is green instead (height_hoop.gd's
## GOOD), and the clock can't run. The hint arrow's tail sits on it (hint_arrow.gd).
##
## From the replay's "stall" (sumo/replay.py): {body (the pelvis), level (per
## frame, 0..1, null = none), ok_dist (m)}. Hidden while there is none (a lead-in).

const Style = preload("res://style.gd")
const HeightHoop = preload("res://height_hoop.gd")

const TUBE := HeightHoop.HIPS_TUBE      # m, the ring's thickness (radius)
const RADIUS := HeightHoop.HIPS_RADIUS  # m, as crouch_walk's hips hoop

var dt := 0.02
var levels: Array = []
var pelvis: Node3D
var spot := Vector3.INF       # the target's "at" (INF: none)
var ok_dist := 0.0
var ring: MeshInstance3D
var _clock: ShaderMaterial


## False if the replay has no no-progress ending (then nothing is built).
func setup(data: Dictionary, bodies: Array) -> bool:
	var st = data.get("stall")
	if not st is Dictionary:
		return false
	dt = data["dt"]
	levels = st["level"]
	pelvis = bodies[int(st["body"])]
	ok_dist = float(st.get("ok_dist", 0.0))
	var tg = data.get("target")
	if tg is Dictionary and tg.has("at") and not tg.has("follow"):
		spot = Vector3(tg["at"][0], 0, tg["at"][2])
	_clock = ShaderMaterial.new()
	_clock.shader = Shader.new()
	_clock.shader.code = HeightHoop.CLOCK_SHADER
	_clock.set_shader_parameter("base", Style.INK)
	_clock.set_shader_parameter("fill_color", HeightHoop.BAD)
	ring = MeshInstance3D.new()
	var torus := TorusMesh.new()
	torus.inner_radius = RADIUS - TUBE
	torus.outer_radius = RADIUS + TUBE
	torus.rings = 96
	torus.ring_segments = 8
	ring.mesh = torus
	ring.material_override = _clock
	ring.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	ring.visible = false
	add_child(ring)
	return true


## The stall clock at t (0..1), or -1 for none.
func _level(t: float) -> float:
	if levels.is_empty():
		return -1.0
	var f := maxf(t, 0.0) / dt
	var i := clampi(int(f), 0, levels.size() - 1)
	var j := mini(i + 1, levels.size() - 1)
	var a = levels[i]
	var b = levels[j]
	if a == null or b == null:
		var c = a if f - i < 0.5 else b
		return -1.0 if c == null else float(c)
	return lerpf(float(a), float(b), f - i)


func update(t: float) -> void:
	if ring == null:
		return
	var level := _level(t)
	ring.visible = level >= 0.0
	if not ring.visible:
		return
	# lying on the clay, turned to the wrestler's heading (the pelvis's +X is its front)
	var hips := pelvis.global_position
	var fwd := pelvis.global_transform.basis.x
	fwd.y = 0.0
	fwd = fwd.normalized() if fwd.length() > 1e-3 else Vector3.RIGHT
	ring.global_transform = Transform3D(Basis(fwd, Vector3.UP, fwd.cross(Vector3.UP)), Vector3(hips.x, TUBE, hips.z))
	var close := spot != Vector3.INF and Vector2(hips.x - spot.x, hips.z - spot.z).length() <= ok_dist
	_clock.set_shader_parameter("base", HeightHoop.GOOD if close else Style.INK)
	_clock.set_shader_parameter("fill", 0.0 if close else level)
