extends Node3D
## The velocity hint (the goto rungs' hand-hold, and the box / mannequin / drills
## walk-at-them hint): what the stage writes into wrestler A's velocity command.
## It is drawn as an arrow (assets/icons/arrow.png) lying flat on the clay, a
## progress bar like the stat card's direction pad (dir_pad.gd; here
## arrow_gauge_floor.gdshader): a pale empty arrow, filled from its base toward
## its tip in the gyoji's robe colour (the stage's ask, as the referee's) by the
## hint's speed over its speed at full hand-hold (`full`, 0..1). So it fills less
## as the hand-hold dial comes down over the climb, and empties as the hint slows
## near the spot. (Within one episode the hand-hold stays the same: Stage.hh_time
## is inf on these stages; a stage with an opening hand-hold would empty it as
## that ends.) Its tail sits on the stall ring (stall_ring.gd: crouch_walk's hips
## hoop size, round the point under the hips), and it points the way the hint
## asks them to walk; with no hint for a
## while (at the spot, a lead-in) it stays empty, pointing its last way.
##
## From the replay's "hint" (sumo/replay.py): {body (the pelvis), full (m/s), vel (per frame, world [x, z] m/s, null = none)}.

const EventIcons = preload("res://event_icons.gd")
const Style = preload("res://style.gd")

const SIZE := 0.30            # m, the art's square
const HeightHoop = preload("res://height_hoop.gd")
# m from the point under the hips to the arrow's tail: just outside the stall ring
const RADIUS := HeightHoop.HIPS_RADIUS + HeightHoop.HIPS_TUBE
const LIFT := 0.006           # m above the clay (over the O / X floor marks)
const EMPTY := 0.7           # the empty arrow: the robe colour this far toward paper

var dt := 0.02
var vels: Array = []
var full := 0.35
var pelvis: Node3D
var mi: MeshInstance3D
var _dir := Vector3.ZERO      # the last way it pointed (zero: never yet)


## False if the replay has no velocity hint (then nothing is built).
func setup(data: Dictionary, bodies: Array, robe: Color) -> bool:
	var h = data.get("hint")
	if not h is Dictionary:
		return false
	var art := EventIcons._material("arrow", true)    # (loads and caches the icon)
	if art == null:
		return false
	var mat := ShaderMaterial.new()
	mat.shader = load("res://arrow_gauge_floor.gdshader")
	mat.set_shader_parameter("icon", art.get_shader_parameter("icon"))
	mat.set_shader_parameter("fill", robe)
	mat.set_shader_parameter("bg", robe.lerp(Style.PAPER, EMPTY))
	mat.set_shader_parameter("outline", Style.PAPER)
	mat.render_priority = 12      # over the O / X floor marks, as the other arrows
	dt = data["dt"]
	vels = h["vel"]
	full = maxf(float(h.get("full", 0.35)), 1e-3)
	pelvis = bodies[int(h["body"])]
	mi = MeshInstance3D.new()
	mi.mesh = EventIcons._mesh(EventIcons.FLOOR)
	mi.material_override = mat
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.visible = false
	add_child(mi)
	return true


## The hint at t (world, level), or null for none.
func _vel(t: float):
	if vels.is_empty():
		return null
	var f := maxf(t, 0.0) / dt
	var i := clampi(int(f), 0, vels.size() - 1)
	var j := mini(i + 1, vels.size() - 1)
	var a = vels[i]
	var b = vels[j]
	if a == null or b == null:
		var c = a if f - i < 0.5 else b
		return null if c == null else Vector3(c[0], 0, c[1])
	return Vector3(a[0], 0, a[1]).lerp(Vector3(b[0], 0, b[1]), f - i)


func update(t: float) -> void:
	if mi == null:
		return
	var v = _vel(t)
	var value := 0.0
	if v != null and (v as Vector3).length() > 1e-4:
		_dir = (v as Vector3).normalized()
		value = clampf((v as Vector3).length() / full, 0.0, 1.0)
	mi.visible = _dir != Vector3.ZERO
	if not mi.visible:
		return
	var hips := pelvis.global_position
	# the art's tip is the plane's -Z edge: laid along the way, its tail on the circle
	var at := Vector3(hips.x, LIFT, hips.z) + _dir * (RADIUS + SIZE / 2.0)
	var b := Basis(Vector3.UP.cross(-_dir), Vector3.UP, -_dir).scaled(Vector3.ONE * SIZE)
	mi.global_transform = Transform3D(b, at)
	mi.set_instance_shader_parameter("value", value)
