extends Node3D
## Recover's planned catch footstep (sumo/recover.py FootstepPlan: the footstep_plan / footstep_bonus reward
## terms) on the clay, in the colour of the wrestler taking it:
##   * while a plan is open: the planned foot's footprint at the spot (the capture footprint's
##     art, toes along the heading; a right foot mirrored), faint while it waits for the foot to
##     lift and solid once it is up (WAIT_FADE); a dashed line from the swing sole to it
##     (its length is the miss the pay is taken from); round the spot two rings, `sigma` (the
##     pay falls to 1 / e there; ink) and `near` (nothing paid past it; soft ink);
##   * when it closes, for HOLD s, fading: a landing turns the footprint and the line (frozen
##     where the foot came down) GOOD if it was paid (within near), BAD if not, a ring pops out
##     from the spot, and a label gives the miss and the pay ("22 cm  +7.9"; past near:
##     "1.12 m  0"); a dropped plan (no lift in `patience` s,
##     or the XCoM back inside) gets an ink X and "dropped".
## The spot is re-aimed every control step (where the XCoM will be when the foot lands), so it
## runs ahead of the event_icons capture footprint as the fall speeds up.
##
## From the replay's "footstep_plan" (sumo/replay.py): {feet (the foot bodies, left, right), rows
## (per frame [foot, x, z, state, miss, bonus] or null), sigma, near, lift, land}.
## `closes` lists every plan's end for shot_plan.gd's moments: {t, state, miss, bonus}.

const Style = preload("res://style.gd")
const HeightHoop = preload("res://height_hoop.gd")
const DohyoShape = preload("res://dohyo_shape.gd")
const MARK := preload("res://plan_mark.gdshader")

enum { WAIT, AIR, LAND, MISS, DROP }
const SIZE := 0.34            # m: the footprint art's square (event_icons CAPTURE_SIZE)
const LIFT := 0.006           # m above the clay (over the capture footprint's 0.004)
const WAIT_FADE := 0.55       # the footprint's opacity before the foot lifts
const DARKER := 0.3           # the footprint's tint, darkened from the wrestler's (they're often the clay's hue)
const RING_W := 0.012         # m: the sigma / near rings' line
const LINE_W := 0.025         # m: the dashed line's width
const HOLD := 1.0             # s a closed plan stays up, fading over its second half
const POP := 0.45             # s the landing's ring takes to pop out
const POP_R := Vector2(0.08, 0.5)   # m: its radius from .. to
const GOOD := HeightHoop.GOOD
const BAD := HeightHoop.BAD

var dt := 0.02
var rows: Array = []
var feet: Array = []          # the foot body nodes, left, right
var sigma := 0.2
var near := 0.45
var tint := Style.CORAL
var closes: Array = []
var _dohyo := false
var _foot: MeshInstance3D     # the open plan's
var _line: MeshInstance3D
var _cfoot: MeshInstance3D    # the closed one's (both can show: a new plan often opens the next step)
var _cline: MeshInstance3D
var _x: MeshInstance3D
var _ring_s: MeshInstance3D
var _ring_n: MeshInstance3D
var _pop: MeshInstance3D
var _label: Label3D
var _sole_at := {}            # closing frame -> where the swing sole came down (world, on the clay)


## False if the replay has no planned footsteps (then nothing is built). `foot_mat` / `x_mat`:
## event_icons' floor art for the footprint and the X (null skips that mark), `plane` its 1 m
## PlaneMesh, `colour` the wrestler's. "lift" / "land" (the most a landing pays) aren't drawn:
## the label gives the pay.
func setup(data: Dictionary, bodies: Array, foot_mat: Material, x_mat: Material, plane: Mesh, colour: Color) -> bool:
	var sp = data.get("footstep_plan", data.get("step_plan"))   # ("step_plan" in replays before 2026-11-22)
	if not sp is Dictionary or bodies.is_empty():
		return false
	dt = data["dt"]
	rows = sp["rows"]
	for b in sp["feet"]:
		feet.append(bodies[int(b)])
	sigma = float(sp.get("sigma", sigma))
	near = float(sp.get("near", near))
	tint = colour.darkened(DARKER)
	_dohyo = DohyoShape.in_replay(data)
	for i in rows.size():
		var r = rows[i]
		var prev = rows[i - 1] if i > 0 else null
		# (the last frame can be recorded twice: the same close again isn't a second one)
		if r != null and int(r[3]) >= LAND and not (prev != null and prev == r):
			closes.append({"t": i * dt, "i": i, "state": int(r[3]), "miss": float(r[4]), "bonus": float(r[5])})
			var fp: Array = data["frames"][i]["p"][int(sp["feet"][int(r[0])])]
			_sole_at[i] = _ground(float(fp[0]), float(fp[2]))
	_foot = _flat(plane, foot_mat) if foot_mat else null
	_cfoot = _flat(plane, foot_mat) if foot_mat else null
	_x = _flat(plane, x_mat) if x_mat else null
	_line = _mark(plane, 1.0)
	_cline = _mark(plane, 1.0)
	_ring_s = _mark(plane, 0.0)
	_ring_n = _mark(plane, 0.0)
	_pop = _mark(plane, 0.0)
	_label = Label3D.new()
	_label.font = Style.font(800)
	_label.font_size = 30
	_label.pixel_size = 0.004
	_label.outline_size = 12
	_label.outline_modulate = Style.PAPER
	_label.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	_label.no_depth_test = true
	_label.render_priority = 11
	_label.outline_render_priority = 10
	_label.visible = false
	add_child(_label)
	return true


func _flat(plane: Mesh, mat: Material) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	mi.mesh = plane
	mi.material_override = mat
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.visible = false
	add_child(mi)
	return mi


func _mark(plane: Mesh, kind: float) -> MeshInstance3D:
	var m := ShaderMaterial.new()
	m.shader = MARK
	m.render_priority = -115 if Style.outline_over() else 11   # as event_icons' floor art
	var mi := _flat(plane, m)
	mi.set_instance_shader_parameter("kind", kind)
	return mi


func _ground(x: float, z: float) -> Vector3:
	return Vector3(x, (DohyoShape.ground_y(x, z) if _dohyo else 0.0) + LIFT, z)


## The frame on show at t.
func _frame(t: float) -> int:
	return clampi(int(round(maxf(t, 0.0) / dt)), 0, rows.size() - 1)


func _ring(mi: MeshInstance3D, at: Vector3, r: float, colour: Color, a: float) -> void:
	var span := 2.0 * r + 4.0 * RING_W
	mi.global_transform = Transform3D(Basis.IDENTITY.scaled(Vector3(span, 1.0, span)), at)
	mi.set_instance_shader_parameter("span", span)
	mi.set_instance_shader_parameter("radius", r)
	mi.set_instance_shader_parameter("width", RING_W)
	mi.set_instance_shader_parameter("color", colour)
	mi.set_instance_shader_parameter("fade", a)
	mi.visible = a > 0.005


func _show_line(mi: MeshInstance3D, from: Vector3, to: Vector3, colour: Color, a: float) -> void:
	var d := Vector3(to.x - from.x, 0.0, to.z - from.z)
	var n := d.length()
	mi.visible = n > 0.02 and a > 0.005
	if not mi.visible:
		return
	var x := d / n
	var b := Basis(x * n, Vector3.UP, x.cross(Vector3.UP).normalized() * -LINE_W)
	mi.global_transform = Transform3D(b, (from + to) * 0.5)
	mi.set_instance_shader_parameter("span", n)
	mi.set_instance_shader_parameter("dash", 0.06)
	mi.set_instance_shader_parameter("color", colour)
	mi.set_instance_shader_parameter("fade", a)


func _show_foot(mi: MeshInstance3D, at: Vector3, foot: int, colour: Color, a: float) -> void:
	if mi == null:
		return
	var body: Node3D = feet[foot]
	var f := body.global_transform.basis.x
	f.y = 0.0
	f = f.normalized() if f.length() > 1e-3 else Vector3.RIGHT
	var side := -1.0 if foot == 1 else 1.0
	mi.global_transform = Transform3D(Basis(Vector3.UP.cross(-f) * side, Vector3.UP, -f).scaled(Vector3.ONE * SIZE), at)
	mi.set_instance_shader_parameter("tint", colour)
	mi.set_instance_shader_parameter("fade", a)
	mi.visible = a > 0.005


func _sole(foot: int) -> Vector3:
	var p: Vector3 = (feet[foot] as Node3D).global_position
	return _ground(p.x, p.z)


func update(t: float) -> void:
	if _label == null:
		return
	for mi in [_foot, _cfoot, _x, _line, _cline, _ring_s, _ring_n, _pop]:
		if mi:
			mi.visible = false
	_label.visible = false
	var i := _frame(t)
	var r = rows[i]
	if r != null and int(r[3]) < LAND:             # open
		var at := _ground(float(r[1]), float(r[2]))
		var up := int(r[3]) == AIR
		_show_foot(_foot, at, int(r[0]), tint, 1.0 if up else WAIT_FADE)
		_show_line(_line, _sole(int(r[0])), at, Style.INK, 0.8)
		_ring(_ring_s, at, sigma, Style.INK, 0.7)
		_ring(_ring_n, at, near, Style.INK_SOFT, 0.6)
	# the latest close within HOLD
	var c := {}
	for e in closes:
		if e["t"] <= t + 0.5 * dt and t - e["t"] < HOLD:
			c = e
	if c.is_empty():
		return
	var age := t - float(c["t"])
	var a := clampf(2.0 * (1.0 - age / HOLD), 0.0, 1.0)
	var row: Array = rows[int(c["i"])]
	var foot := int(row[0])
	var at := _ground(float(row[1]), float(row[2]))
	_label.global_position = at + Vector3(0, 0.28, 0)
	_label.visible = a > 0.005
	_label.outline_modulate = Color(Style.PAPER, a)
	if c["state"] == DROP:
		if _x:
			_x.global_transform = Transform3D(Basis.IDENTITY.scaled(Vector3.ONE * 0.24), at)
			_x.set_instance_shader_parameter("tint", Style.INK_SOFT)
			_x.set_instance_shader_parameter("fade", a)
			_x.visible = a > 0.005
		_label.text = "dropped"
		_label.modulate = Color(Style.INK_SOFT, a)
		return
	var colour := GOOD if c["state"] == LAND else BAD
	_show_foot(_cfoot, at, foot, colour, a)
	_show_line(_cline, _sole_at[c["i"]], at, colour.darkened(0.3), a)
	if age < POP:
		var s := age / POP
		_ring(_pop, at, lerpf(POP_R.x, POP_R.y, 1.0 - pow(1.0 - s, 2.0)), colour, 1.0 - s)
	var miss := float(c["miss"])
	var dist := ("%d cm" % roundi(miss * 100.0)) if miss < 1.0 else ("%.2f m" % miss)
	_label.text = "%s  %s" % [dist, ("+%.1f" % float(c["bonus"])) if c["bonus"] > 0.0 else "0"]
	_label.modulate = Color(colour.darkened(0.25), a)
