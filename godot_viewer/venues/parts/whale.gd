@tool
extends "res://venues/venue_part.gd"
## A whale far out at sea (Tide Hall), surfacing once per replay: its back
## rises through the water before the bout ends, it blows exactly on the
## bout-ending touch (`win["t"]`, else a decided result's t), rolls forward and
## dives, flukes last, and is gone. Nothing else moves it, so a replay with no
## decided end has no whale. Closed form in the replay clock. The node sits on
## the water at the whale's spot, its local +X the way it swims.
## waterline() gives calm_sea.gd its footprint while it is up, so lines spread
## from it too (wider ones: it's far off). `--whale-at=S` makes it blow at S
## (in the editor, or a replay with no end, to look at it).

@export var length := 14.0:
	set(v):
		length = v
		changed()
@export var lead := 3.5            # s it surfaces before the blow (less if the bout is shorter)
@export var swim := 0.27           # m/s forward
@export var spout_height := 8.0    # m
@export var body_role := "shade"
@export var spout_role := "paper"

const PUFFS := 16
const DIVE_PITCH := 1.0     # rad nose down at the steepest
const DIVE_FROM := 0.1      # the dive's spot, as a share of the length from the middle, at its start (near the head) ...
const DIVE_RISE := 0.7     # the tail's most over the water as it goes, as a share of the body's radius (the flukes rise past it)
const DIVE_TO := -0.8       # ... and its end (past the tail: all under)
const END_HOLD := 1.5      # s the viewer holds a replay's last frame (replay_viewer.gd's)

var _blow := -1e9           # replay time of the blow
var _lead := 3.5
var _after := 1.4          # s it has after the blow (the replay's held end)
var _pivot: Node3D
var _fluke: Node3D
var _puffs: Array = []
var _driven := false


func _make(v: Node) -> void:
	var L := length
	var R := L * 0.12
	_pivot = Node3D.new()
	put(_pivot)
	into = _pivot
	# the body: a lathe round its length (along +X), a blunt head, a long taper
	var prof := PackedVector2Array()
	for p in [[0.0, -0.5], [0.05, -0.47], [0.16, -0.40], [0.42, -0.25], [0.78, -0.08], [0.98, 0.12], [1.0, 0.25], [0.9, 0.38], [0.62, 0.46], [0.25, 0.5], [0.0, 0.505]]:
		prof.append(Vector2(p[0] * R, p[1] * L))
	var body_xf := Transform3D(Basis(Vector3(0, 0, 1), -PI / 2.0), Vector3.ZERO)     # +Y (head) to +X
	put_lathe(v, prof, body_role, body_xf, 0.08, 24)
	# a small dorsal fin, two thirds back
	var fin := PackedVector2Array([Vector2(-0.6, 0), Vector2(0.5, 0), Vector2(-0.2, 0.55), Vector2(-0.55, 0.5)])
	put_mesh(VenueMesh.prism(fin, 0.12), _toon(v, body_role, 0.08), Transform3D(Basis(), Vector3(-L * 0.18, R * 0.55, 0)))
	# the flukes, on a pivot at the tail (raised as it dives)
	_fluke = Node3D.new()
	_fluke.position = Vector3(-L * 0.5, 0, 0)
	_pivot.add_child(_fluke)
	into = _fluke
	var fl := PackedVector2Array()
	var W := L * 0.22
	for p in [[0.0, 0.0], [-0.35, 0.25], [-0.75, 0.8], [-0.95, 1.0], [-0.7, 0.55], [-0.62, 0.0], [-0.7, -0.55], [-0.95, -1.0], [-0.75, -0.8], [-0.35, -0.25]]:
		fl.append(Vector2(p[0] * W, p[1] * W))
	# the fluke shape in x (back) and z (across), flat: a prism in XY turned so its Y is Z
	put_mesh(VenueMesh.prism(fl, 0.14), _toon(v, body_role, 0.08), Transform3D(Basis(Vector3.RIGHT, PI / 2.0), Vector3.ZERO))
	into = null
	# the spout: puffs that rise, swell and shrink away (crisp, no fade)
	_puffs.clear()
	var puff_mat := _toon(v, spout_role, 0.1)
	for i in PUFFS:
		var s := SphereMesh.new()
		s.radius = 0.5
		s.height = 1.0
		s.radial_segments = 16
		s.rings = 8
		var mi := MeshInstance3D.new()
		mi.mesh = s
		mi.material_override = puff_mat
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		put(mi)
		_puffs.append(mi)
	_cmdline_blow()
	_pose(0.0)


func _cmdline_blow() -> void:
	for a in OS.get_cmdline_user_args():
		if a.begins_with("--whale-at="):
			_blow = float(a.substr(11))
			_lead = lead


func plan(data: Dictionary, win: Dictionary, _thuds: Array) -> void:
	var t := -1.0
	if win.has("t"):
		t = float(win["t"])
	else:
		var r = data.get("result")
		if r is Dictionary and r.has("t") and r.get("win") != r.get("loss") \
				and not r.get("truncated", false) and not r.get("stalled", false):
			t = float(r["t"])
	_blow = t if t >= 0.0 else -1e9
	_lead = clampf(t, 1.5, lead) if t >= 0.0 else lead
	var frames: Array = data.get("frames", [])
	var end := (frames.size() - 1) * float(data.get("dt", 0.02)) + END_HOLD
	_after = clampf(end - t - 0.1, 1.2, 4.0) if t >= 0.0 else 1.4
	_cmdline_blow()


## Where the whale is at replay time t: [visible, x along, depth of its
## axis (+ up), pitch (+ nose down), fluke raise 0..1]. After the blow it has
## `_after` s (the replay's time left past the touch: the viewer holds the end
## only END_HOLD s) to blow and dive. The dive rolls it forward through one
## spot on the water, as a whale arches down: the head goes under there first
## and the body slides on along its own length after it, tipping steeper,
## until the flukes, raised last, follow it down.
func _state(t: float) -> Array:
	var s := t - _blow
	var A := _after
	if s < -_lead - 0.5 or s > A:
		return [false, 0.0, -10.0, 0.0, 0.0]
	var L := length
	var R := L * 0.12
	var up := smoothstep(-_lead, -_lead + minf(1.6, _lead * 0.6), s)     # breaks the surface
	var y0 := lerpf(-R * 1.6, -R * 0.3, up)
	var dive := smoothstep(0.1 * A, 0.95 * A, s)
	# where along the body (m from its middle, + to the head) it crosses the dive's spot
	var u := lerpf(DIVE_FROM * L, DIVE_TO * L, dive)
	# tipped only so far that the body still behind the spot lifts its tail
	# `rise` over the water (it's rigid: tipping steeply early would fling
	# the tail up), steepening as less of it is left behind
	var rise := lerpf(0.15, DIVE_RISE, dive) * R * smoothstep(0.0, 0.1, dive)
	var pitch := minf(DIVE_PITCH, atan2(rise, maxf(u + 0.5 * L, 0.0)))
	var x := s * swim + DIVE_FROM * L - u * cos(pitch)
	var y := y0 + u * sin(pitch)
	var fluke := smoothstep(0.35, 0.8, dive)
	return [true, x, y, pitch, fluke]


func _pose(t: float) -> void:
	if _pivot == null:
		return
	var st := _state(t)
	_pivot.visible = st[0]
	_pivot.position = Vector3(st[1], st[2], 0)
	_pivot.rotation = Vector3(0, 0, -float(st[3]))
	# the tail lifts out as the body tips: turn the flukes up toward vertical
	_fluke.rotation = Vector3(0, 0, -float(st[4]) * 0.5)
	# the spout, from the blowhole (just behind the head), above the water
	var s := t - _blow
	var A := _after
	var hole: Vector3 = Vector3(st[1] + length * 0.26, 0.3, 0)
	for i in PUFFS:
		var mi: MeshInstance3D = _puffs[i]
		var h := float(i) / PUFFS
		var born := h * 0.12 * A
		var age := s - born
		var life := A * (0.6 + 0.12 * sin(i * 2.3)) - born
		if age <= 0.0 or age >= life:
			mi.visible = false
			continue
		var k := age / life
		var rise := spout_height * (0.3 + 0.7 * h) * (1.0 - pow(1.0 - minf(age / (life * 0.55), 1.0), 3.0))
		var spread := spout_height * 0.07 * (0.3 + 2.2 * k) * (h + 0.3)
		var ang := i * 2.4
		var side := Vector3(cos(ang) * spread, 0, sin(ang) * spread * 0.6)
		var size := spout_height * 0.16 * (0.55 + 0.6 * h) * sin(PI * pow(k, 0.45))
		mi.visible = size > 0.01
		mi.position = hole + Vector3(0, rise, 0) + side + Vector3(-k * 0.6, 0, 0)     # the wind leans it back a little
		mi.scale = Vector3.ONE * maxf(size, 0.001)


func waterline() -> Array:
	var xf := global_transform
	var s0 := -_lead + 0.6       # breaks the surface
	var s1 := 0.8 * _after       # gone under (but the flukes)
	var c := xf * Vector3(swim * (s0 + s1) * 0.5, 0, 0)     # (it swims on: lines from the middle of its run)
	return [{"at": Vector2(c.x, c.z), "half": Vector2(length * 0.42 + swim * (s1 - s0) * 0.25, length * 0.08), "yaw": xf.basis.get_euler().y,
		"round": length * 0.08, "in": _blow + s0, "out": _blow + s1, "strength": 0.8, "width": 6.0, "contact": true}]


func update(t: float) -> void:
	_driven = true
	_pose(t)


func _process(_delta: float) -> void:
	if not _driven and _pivot:
		if _blow < -1e8:
			_blow = 3.0
		_pose(fmod(Time.get_ticks_msec() / 1000.0, 8.0))
