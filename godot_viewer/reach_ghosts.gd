extends Node3D
## Reach ghosts: where each wrestler's policy asks its hands, feet and head to be, as
## translucent copies of the hand spheres, sole boxes and head sphere in the wrestler's own
## skin colour with an ink rim (the head with a nose nub pointing the asked gaze), and an ink
## line from the real one to the ghost's rim, as wide as that part's effort action asks
## (Wrestler.effort: W_MIN at 0, W_MAX at 1; the head's is the trunk and neck's).
## The asked target is the action's (plus the gait's offsets) before the slew limit
## (Wrestler.reach_ghosts: targets_cmd, foot_rot_cmd, gaze_cmd), so a ghost leads the part by
## however far the slew, IK and PD lag; a part doing what it is asked swallows its ghost.
##
## From the replay's "reach" (sumo/replay.py has the row layout): [{prefix, rows (per frame:
## hand_l, hand_r, foot_l, foot_r centres, the feet's quaternions, each limb's effort, then the
## head's centre, quaternion and effort)}]. Replays from before the effort was logged draw every
## line at EFFORT_OLD; ones from before the head was (2026-12-01) have no head ghost.
## Shown for every wrestler but props, in one of three modes (`set_mode`): 0 none (the
## default), 1 hands and feet, 2 hands, feet and head. B cycles them (the choice holds across
## replays, replay_viewer.gd `reach_mode`), `--reach=N` starts on mode N.

const Style = preload("res://style.gd")

const FILL_ALPHA := 0.32
const RIM_ALPHA := 0.55
const RIM := 0.006           # m the ink rim stands off the ghost
const LINE_ALPHA := 0.6
const W_MIN := 0.003         # m wide, the line at effort 0
const W_MAX := 0.03          # at effort 1
const EFFORT_OLD := 0.6      # (Wrestler.reset_control's effort) for rows without one
const NUB := 0.35           # the head ghost's nose nub, x the head's radius
const PARTS := ["hand_l", "hand_r", "foot_l", "foot_r", "head"]
# where each part's numbers sit in a row (sumo/replay.py): centre, quaternion (-1: none, a
# sphere's turn doesn't show), effort
const CENTRE := [0, 3, 6, 9, 24]
const QUAT := [-1, -1, 12, 16, 27]
const EFFORT := [20, 21, 22, 23, 31]
const ROW := 32

var dt := 0.02
## per shown wrestler: {rows, ghosts (a Node3D per part), inner (Node3D per part: the geom's
## own frame), half (Vector3 per part: a box's half extents plus the rim, or x the sphere's
## radius plus the rim), box (bool per part), real ([body Node3D, local Vector3] per part)}
var _sets: Array = []
var _lines: ImmediateMesh
var _line_mat: StandardMaterial3D


const MODES := 3             # none, hands + feet, hands + feet + head
const HEAD := 4               # the head's index in PARTS

var head_on := true


## The mode they start in: `--reach=N` (0 none, 1 hands and feet, 2 and the head); 0 otherwise.
static func start_mode() -> int:
	for a in OS.get_cmdline_user_args():
		if a.begins_with("--reach="):
			return clampi(int(a.substr(8)), 0, MODES - 1)
	return 0


func set_mode(m: int) -> void:
	visible = m > 0
	head_on = m >= 2


func _mat(c: Color, cull: int) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	m.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	m.albedo_color = c
	m.cull_mode = cull
	m.no_depth_test = false
	m.disable_receive_shadows = true
	return m


func _shape(g: Dictionary, grow: float) -> Mesh:
	var s: Array = g["size"]
	if g["type"] == "box":
		var b := BoxMesh.new()
		b.size = Vector3(s[0], s[1], s[2]) + Vector3.ONE * 2.0 * grow
		return b
	var sp := SphereMesh.new()
	sp.radius = float(s[0]) + grow
	sp.height = 2.0 * sp.radius
	sp.radial_segments = 24
	sp.rings = 12
	return sp


## False if the replay has no reach rows (then nothing is built).
## `geoms`: geom name -> the replay's geom; `colour`: prefix -> Color.
func setup(data: Dictionary, bodies: Array, geoms: Dictionary, colour: Callable) -> bool:
	var reach = data.get("reach")
	if not reach is Array or (reach as Array).is_empty():
		return false
	dt = data["dt"]
	for r in reach:
		var p: String = r["prefix"]
		if Style.is_prop(data, p):
			continue
		var skin: Color = colour.call(p)
		var fill := _mat(Color(skin.lightened(0.15), FILL_ALPHA), BaseMaterial3D.CULL_BACK)
		# (writing depth hides the rim shell's far side behind the fill: only its edge shows)
		fill.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_ALWAYS
		var rim := _mat(Color(Style.INK, RIM_ALPHA), BaseMaterial3D.CULL_FRONT)
		# drawn after the fill whatever the camera: transparent objects sort by distance, and the two
		# share a centre, so without this a small camera move could draw the rim first, its far side
		# then showing through the fill (a darker ghost)
		rim.render_priority = 1
		var ghosts: Array = []
		var inners: Array = []
		var halves: Array = []
		var boxes: Array = []
		var real: Array = []
		for part in PARTS:
			var g: Dictionary = geoms.get(p + part, {})
			if g.is_empty():
				return false
			var gq: Array = g["quat"]
			var gp: Array = g["pos"]
			var holder := Node3D.new()
			# the geom's own turn in its body (the sole box's); the recorded quaternion is the body's
			var inner := Node3D.new()
			inner.quaternion = Quaternion(gq[0], gq[1], gq[2], gq[3])
			holder.add_child(inner)
			for layer in [[0.0, fill], [RIM, rim]]:
				var mi := MeshInstance3D.new()
				mi.mesh = _shape(g, layer[0])
				mi.material_override = layer[1]
				mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
				inner.add_child(mi)
			if part == "head":
				# the gaze: a nub on the face side (the head body's +x, forward), poking out of the sphere
				var hr := float(g["size"][0])
				var nub := {"type": "sphere", "size": [hr * NUB]}
				for layer in [[0.0, fill], [RIM, rim]]:
					var mi := MeshInstance3D.new()
					mi.mesh = _shape(nub, layer[0])
					mi.material_override = layer[1]
					mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
					mi.position = Vector3(hr * (1.0 - 0.4 * NUB), 0.0, 0.0)
					holder.add_child(mi)
			add_child(holder)
			ghosts.append(holder)
			inners.append(inner)
			var sz: Array = g["size"]
			var box: bool = g["type"] == "box"
			boxes.append(box)
			halves.append(Vector3(sz[0], sz[1], sz[2]) * 0.5 + Vector3.ONE * RIM if box
					else Vector3.ONE * (float(sz[0]) + RIM))
			real.append([bodies[int(g["body"])], Vector3(gp[0], gp[1], gp[2])])
		_sets.append({"rows": r["rows"], "ghosts": ghosts, "inner": inners, "half": halves, "box": boxes,
				"real": real})
	if _sets.is_empty():
		return false
	_lines = ImmediateMesh.new()
	var lm := MeshInstance3D.new()
	lm.mesh = _lines
	lm.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_line_mat = _mat(Color(Style.INK, LINE_ALPHA), BaseMaterial3D.CULL_DISABLED)
	add_child(lm)
	return true


func _row(rows: Array, t: float) -> Array:
	var f := maxf(t, 0.0) / dt
	var i := clampi(int(f), 0, rows.size() - 1)
	var j := mini(i + 1, rows.size() - 1)
	var a: Array = rows[i]
	var b: Array = rows[j]
	var k := clampf(f - i, 0.0, 1.0)
	var n_ok := mini(a.size(), b.size())
	var out: Array = []
	out.resize(ROW)
	out.fill(EFFORT_OLD)
	for e in PARTS.size():
		var c: int = CENTRE[e]
		if c + 3 > n_ok:
			continue
		for n in range(c, c + 3):
			out[n] = lerpf(a[n], b[n], k)
		var ef: int = EFFORT[e]
		if ef < n_ok:
			out[ef] = lerpf(a[ef], b[ef], k)
	for o in QUAT:
		if o < 0 or o + 4 > n_ok:
			continue
		var qa := Quaternion(a[o], a[o + 1], a[o + 2], a[o + 3])
		var qb := Quaternion(b[o], b[o + 1], b[o + 2], b[o + 3])
		var qq := qa.normalized().slerp(qb.normalized(), k)
		out[o] = qq.x
		out[o + 1] = qq.y
		out[o + 2] = qq.z
		out[o + 3] = qq.w
	return out


## Where the segment from `from` to the ghost's centre crosses its rim (world), or null if
## `from` is inside it already (the limb has all but reached it: no line).
func _edge(from: Vector3, inner: Node3D, half: Vector3, box: bool):
	var xf := inner.global_transform
	if not box:
		var d := from - xf.origin
		if d.length() <= half.x:
			return null
		return xf.origin + d.normalized() * half.x
	var f := xf.affine_inverse() * from      # in the box's frame, centre at 0
	var cut := 0.0                           # the share of from -> centre outside the box
	for ax in 3:
		var a := absf(f[ax])
		if a > half[ax]:
			cut = maxf(cut, (a - half[ax]) / a)
	if cut <= 0.0:
		return null
	return xf * (f * (1.0 - cut))


## Two triangles from a to b, `w` wide, turned to face the camera.
func _ribbon(a: Vector3, b: Vector3, w: float, eye: Vector3) -> void:
	var along := b - a
	var side := along.cross(eye - (a + b) * 0.5)
	if side.length_squared() < 1e-12:        # (looking straight down the line: any side will do)
		side = along.cross(Vector3.UP if absf(along.normalized().y) < 0.9 else Vector3.RIGHT)
	side = side.normalized() * (0.5 * w)
	for v in [a - side, a + side, b + side, a - side, b + side, b - side]:
		_lines.surface_add_vertex(v)


func update(t: float) -> void:
	if not visible or _sets.is_empty():
		return
	var cam := get_viewport().get_camera_3d()
	if cam == null:
		return
	var eye := cam.global_position
	_lines.clear_surfaces()
	var any := false
	for s in _sets:
		var rows: Array = s["rows"]
		if rows.is_empty():
			continue
		var r := _row(rows, t)
		var n_row: int = (rows[0] as Array).size()
		for e in PARTS.size():
			var g: Node3D = s["ghosts"][e]
			var c: int = CENTRE[e]
			g.visible = c + 3 <= n_row and (e != HEAD or head_on)   # (no head in older replays)
			if not g.visible:
				continue
			var at := Vector3(r[c], r[c + 1], r[c + 2])
			var turn := Basis.IDENTITY
			var o: int = QUAT[e]
			if o >= 0:
				turn = Basis(Quaternion(r[o], r[o + 1], r[o + 2], r[o + 3]))
			g.global_transform = Transform3D(turn, at)
			var rb: Array = s["real"][e]
			var body: Node3D = rb[0]
			var from: Vector3 = body.global_transform * (rb[1] as Vector3)
			var to = _edge(from, s["inner"][e], s["half"][e], s["box"][e])
			if to == null:
				continue
			if not any:
				_lines.surface_begin(Mesh.PRIMITIVE_TRIANGLES, _line_mat)
				any = true
			_ribbon(from, to, lerpf(W_MIN, W_MAX, clampf(r[EFFORT[e]], 0.0, 1.0)), eye)
	if any:
		_lines.surface_end()
