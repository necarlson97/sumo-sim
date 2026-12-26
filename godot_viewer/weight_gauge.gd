extends Node3D
## The lift's weight gauges (DrillsAll's lift episodes): where B's weight is, as a
## progress bar in the weight icon (assets/icons/weight.png, weight_gauge.gdshader)
## beside each head, on its outer side on screen (the lift assist's chevrons sit over
## B's head), with the share in % under it:
##   B   the share the clay carries (their feet, or whatever touches it; 1 - carried, by Newton on their whole body:
##       strategies.SlotTracker._carry), in B's colour: drains as they are lifted
##   A   my honest share (`lift_share`: my own, the assist taken out, counted only while
##       they aren't dropping or being driven over, smoothed; what lift pays and wins on),
##       in A's colour, with the assist's share stacked on it in the gyoji's robe colour
##       (the stage's help, as the chevrons); a solid line at my own raw share (before the
##       honesty gates: a gap between it and the fill is the gates zeroing it) and a
##       dotted one at LIFT_MARK (the free lift, strategies.LIFT_FREE, and the assist's
##       gate, DrillsAll.lift_gate_carried). A's % is the honest share.
## The two needn't sum to 1: the gates cut A's fill, and B's vertical acceleration is in
## the carried share. `--weight=0` leaves them out (I, the icons, hides them too).
##
## From the replay's "drill_help" rows' "carry" (sumo/replay.py; lift replays since
## 2026-12-12): [carried, lift_share, my own raw share, the assist's share], and its
## "a_head" / "b_head".
## The carry rung (Carry.help_row, replays from 2026-12-20) writes the same rows with no assist
## and no raw share apart (A's fill is the carried share itself: all of it A's, nothing gates it);
## its meta "carry" "mark" (the share the hold at the goal needs) moves the dotted line there, and
## both fills are eased (its carried share is this step's, not smoothed). From 2026-12-21's replays (rows' "hold"),
## each gauge's solid line is the running mean the rule judges against its dotted one: A's the carried share's
## over `hold_mean_s` against the hold's mark, B's the share not carried over `drop_dwell` (the drop meter x
## `drop_share`) against `drop_share` (dropped there, if B touches the clay); and B's fill splits into what
## the clay bears and, stacked on it in a pale A's colour (CarryMarks.legs_colour), what A's shins and feet bear
## (rows' "legs": counted as on the clay, never as carried).
## From 2026-12-22's replays (rows' "belly"), the belly icon (assets/icons/belly.png) under A's %, filled the same
## way from the bottom up: the share of B's weight A's trunk (belt, belly, chest) holds up, 0 .. all of it, in A's
## colour, a dotted line at meta "belly_cap" (where the belly pay is full: no more past it).
## drills_advanced's lift episodes from 2026-12-26 (meta "carry" "kind" "lift": Drills._lift_marks) keep the lift
## gauges above and add the belly icon (no line: lift has no belly pay); carry_marks.gd draws their kg, legs and balance.

const Style = preload("res://style.gd")
const CarryMarks = preload("res://carry_marks.gd")

const SIZE := 0.34            # m, the art's square
const BESIDE := 0.08          # m between the head's side and the art's
const UP := -0.04             # m the art's centre sits over the head's centre (under the grip icons)
const EASE := 0.12            # s: the raw and assist shares follow over about this long
const LIFT_MARK := 0.6
const BELLY := 0.3            # m, the belly icon's square (its art is tall: ~0.57 as wide)
const BELLY_V := Vector2(0.975, 0.033)   # the belly art's bottom and top, in icon UV (y down)
const EMPTY := 0.9            # the empty weight: ink this far toward paper (paler than the grey dummy)

var dt := 0.02
var _heads: Array = []        # [A's head, B's head] (Node3D)
var _head_r := 0.11
var _quads: Array = []        # [A's, B's] MeshInstance3D
var _labels: Array = []
var _vals: Array = []         # per frame [b_feet, a_honest, a_assist, a_raw]
var _mat: ShaderMaterial
var _mark := LIFT_MARK
var _carry := false       # the carry rung's rows (see above)
var _judged := false      # ... with "hold" rows: the judged means as the gauges' lines
var _drop_share := -1.0
var _cvals: Array = []
var _meta: Dictionary = {}    # carry, per frame [A fill, A line, B clay, B on A's legs, B line, belly]
var _belly: MeshInstance3D
var _belly_mat: ShaderMaterial
var _lift_belly := false      # a drills lift episode with the carry marks' rows (meta "carry" "kind" "lift"): its belly


## False if the replay has no lift carry rows (then nothing is built).
func setup(data: Dictionary, bodies: Array, robe: Color, a_colour: Color, b_colour: Color) -> bool:
	if "--weight=0" in OS.get_cmdline_user_args():
		return false
	var h = data.get("drill_help")
	if not h is Dictionary or not h.has("a_head") or not h.has("b_head"):
		return false
	var rows: Array = h.get("rows", [])
	if not rows.any(func(r): return r is Dictionary and r.has("carry")):
		return false
	var path := ProjectSettings.globalize_path("res://").path_join("../assets/icons/weight.png").simplify_path()
	if not FileAccess.file_exists(path):
		return false
	dt = data["dt"]
	_lift_belly = h.get("carry") is Dictionary and str(h["carry"].get("kind", "")) == "lift"
	if h.get("carry") is Dictionary and not _lift_belly:
		_carry = true
		_mark = float(h["carry"].get("mark", LIFT_MARK))
		_judged = rows.any(func(r): return r is Dictionary and r.has("hold"))
		if _judged:
			_drop_share = float(h["carry"].get("drop_share", -1.0))
	_meta = h["carry"] if _carry else {}
	_heads = [bodies[int(h["a_head"])], bodies[int(h["b_head"])]]
	for g in data["geoms"]:
		if int(g["body"]) == int(h["b_head"]) and str(g["name"]).ends_with("head"):
			_head_r = float(g["size"][0])
	_ease(rows)
	var img := Image.load_from_file(path)
	img.fix_alpha_edges()
	img.generate_mipmaps()
	_mat = ShaderMaterial.new()
	_mat.shader = load("res://weight_gauge.gdshader")
	_mat.set_shader_parameter("icon", ImageTexture.create_from_image(img))
	_mat.render_priority = 11
	var q := QuadMesh.new()
	q.size = Vector2.ONE
	var empty := Style.INK.lerp(Style.PAPER, EMPTY)
	for i in 2:
		var c: Color = a_colour if i == 0 else b_colour
		var mi := MeshInstance3D.new()
		mi.mesh = q
		mi.material_override = _mat
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		mi.scale = Vector3.ONE * SIZE
		mi.set_instance_shader_parameter("bg", empty)
		mi.set_instance_shader_parameter("fill", c)
		mi.set_instance_shader_parameter("fill2", robe if not _carry or i == 0 else CarryMarks.legs_colour(a_colour))
		mi.set_instance_shader_parameter("line", Style.INK)
		mi.set_instance_shader_parameter("mark", _mark if i == 0 else _drop_share)
		add_child(mi)
		_quads.append(mi)
		var l := Label3D.new()
		l.font = Style.font(800)
		l.font_size = 26
		l.pixel_size = 0.0035
		l.modulate = c.darkened(0.35)
		l.outline_size = 10
		l.outline_modulate = Style.PAPER
		l.billboard = BaseMaterial3D.BILLBOARD_ENABLED
		l.no_depth_test = true
		l.render_priority = 12
		l.outline_render_priority = 11
		add_child(l)
		_labels.append(l)
	if (_carry or _lift_belly) and rows.any(func(r): return r is Dictionary and r.has("belly")):
		var bpath := path.get_base_dir().path_join("belly.png")
		if FileAccess.file_exists(bpath):
			var bimg := Image.load_from_file(bpath)
			bimg.fix_alpha_edges()
			bimg.generate_mipmaps()
			_belly_mat = ShaderMaterial.new()
			_belly_mat.shader = _mat.shader
			_belly_mat.set_shader_parameter("icon", ImageTexture.create_from_image(bimg))
			_belly_mat.set_shader_parameter("base_v", BELLY_V.x)
			_belly_mat.set_shader_parameter("top_v", BELLY_V.y)
			_belly_mat.render_priority = 11
			_belly = MeshInstance3D.new()
			_belly.mesh = q
			_belly.material_override = _belly_mat
			_belly.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			_belly.scale = Vector3.ONE * BELLY
			_belly.set_instance_shader_parameter("bg", empty)
			_belly.set_instance_shader_parameter("fill", a_colour)
			_belly.set_instance_shader_parameter("line", Style.INK)
			_belly.set_instance_shader_parameter("mark", float(_meta.get("belly_cap", -1.0)))
			add_child(_belly)
	return true


## The carry rung's per-frame gauges (_cvals): the shares eased, the judged means as recorded.
func _ease_carry(rows: Array, a: float) -> void:
	var meta: Dictionary = _meta
	var weight := maxf(float(meta.get("b_kg", 1.0)) * float(meta.get("w", 1.0)), 1e-3)
	var feet := 1.0
	var mine := 0.0
	var legs := 0.0
	var seen := false
	var belly := -1.0
	var last := [0.0, -1.0, 1.0, 0.0, -1.0, 0.0]
	for r in rows:
		if r is Dictionary and r.has("carry"):
			var c: Array = r["carry"]
			var lg := minf(float(r["legs"][0]) / weight, 1.0) if r.has("legs") else 0.0
			if not seen:
				feet = 1.0 - float(c[0])
				mine = float(c[1])
				legs = lg
				seen = true
			feet += (1.0 - float(c[0]) - feet) * a
			mine += (float(c[1]) - mine) * a
			legs += (lg - legs) * a
			var bl := float(r["belly"][0]) if r.has("belly") else 0.0
			belly = bl if belly < 0.0 else belly + (bl - belly) * a
			var f := clampf(feet, 0.0, 1.0)
			var on_legs := clampf(legs, 0.0, f)
			var a_line := float(r["hold"][0]) if r.has("hold") else -1.0
			var b_line := clampf(float(r["kg"][1]) * _drop_share, 0.0, 1.0) if _judged and r.has("kg") else -1.0
			last = [clampf(mine, 0.0, 1.0), a_line, f - on_legs, on_legs, b_line, clampf(belly, 0.0, 1.0)]
		_cvals.append(last.duplicate())


## Per frame [B's feet, A's honest, the assist's, A's raw own]: the carried and honest
## shares are smoothed already (SlotTracker); the raw own and the assist's follow over EASE.
func _ease(rows: Array) -> void:
	var a := clampf(dt / EASE, 0.0, 1.0)
	var raw := 0.0
	var assist := 0.0
	var last := [1.0, 0.0, 0.0, 0.0, -1.0, 0.0]   # (a lead-in: on their own feet; [5] the belly, as _cvals')
	var seen := false
	var belly := -1.0
	if _carry:
		_ease_carry(rows, a)
		return
	for r in rows:
		if r is Dictionary and r.has("carry"):
			var c: Array = r["carry"]
			if not seen:
				raw = float(c[2])
				assist = float(c[3])
				seen = true
			raw += (float(c[2]) - raw) * a
			assist += (float(c[3]) - assist) * a
			var bl := float(r["belly"][0]) if r.has("belly") else 0.0
			belly = bl if belly < 0.0 else belly + (bl - belly) * a
			last = [clampf(1.0 - float(c[0]), 0.0, 1.0), clampf(float(c[1]), 0.0, 1.0), clampf(assist, 0.0, 1.0), raw,
				-1.0, clampf(belly, 0.0, 1.0)]
		_vals.append(last.duplicate())


func update(t: float) -> void:
	if _quads.is_empty():
		return
	var cam := get_viewport().get_camera_3d()
	if cam == null:
		return
	var src: Array = _cvals if _carry else _vals
	var v: Array = src[clampi(int(round(maxf(t, 0.0) / dt)), 0, src.size() - 1)]
	var right := cam.global_transform.basis.x
	var pa: Vector3 = (_heads[0] as Node3D).global_position
	var pb: Vector3 = (_heads[1] as Node3D).global_position
	var side := 1.0 if (pa - pb).dot(right) >= 0.0 else -1.0     # A's outer side on screen
	for i in 2:
		var head: Vector3 = pa if i == 0 else pb
		var out := right * (side if i == 0 else -side)
		var at := head + out * (_head_r + BESIDE + 0.5 * SIZE) + Vector3.UP * UP
		var mi: MeshInstance3D = _quads[i]
		mi.global_position = at
		var shown: float = v[1] if i == 0 else v[0]
		if _carry:
			shown = float(v[0]) if i == 0 else float(v[2]) + float(v[3])    # (B's %: all it isn't carried)
			mi.set_instance_shader_parameter("value", float(v[0]) if i == 0 else float(v[2]))
			mi.set_instance_shader_parameter("value2", 0.0 if i == 0 else float(v[3]))
			mi.set_instance_shader_parameter("ghost", float(v[1]) if i == 0 else float(v[4]))
		else:
			mi.set_instance_shader_parameter("value", shown)
		if i == 0 and not _carry:
			mi.set_instance_shader_parameter("value2", minf(float(v[2]), 1.0 - shown))
			mi.set_instance_shader_parameter("ghost", clampf(float(v[3]), 0.0, 1.0) if float(v[3]) > 0.005 else -1.0)
		var l: Label3D = _labels[i]
		l.text = "%d%%" % roundi(100.0 * shown)
		l.global_position = at - cam.global_transform.basis.y * (0.5 * SIZE + 0.03)
		if i == 0 and _belly:
			_belly.global_position = at - cam.global_transform.basis.y * (0.5 * SIZE + 0.03 + 0.035 + 0.5 * BELLY)
			_belly.set_instance_shader_parameter("value", float(v[5]))
