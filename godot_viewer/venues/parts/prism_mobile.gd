@tool
extends "res://venues/venue_part.gd"
## A hanging mobile of flat-shaded solids (Prism Hall's hero prop, in the
## spirit of a Calder): from this node (the hook, under the dome's apex) a wire
## drops to the top arm; every arm is a thin bowed rod hung at its balance
## point (the lever rule on the masses below each end: a solid's volume, an
## arm's whole subtree), holding a solid or another arm on a wire at each end.
## The shape is TREE: each entry has a wire `drop` and either an `arm` length
## with `left` / `right`, or a `solid` (prism_kit.gd: cube, tetra, octa, icosa,
## prism, pyramid) of `size` in a palette `role`.
##
## Closed form in the replay clock: every arm turns about its wire at its own
## slow rate (the top one is the whole mobile orbiting, `orbit` s a turn),
## alternate ones the other way, wandering a little; the solids turn too. Hard
## thuds and the bout-ending touch set each wire swaying a little (a damped
## pendulum per wire, summed, kicked away from where it landed once the shake
## has come up through the frame, SHAKE_SPEED: near instant). Nothing casts a shadow.

const Kit = preload("res://venues/prism_kit.gd")

const FORCE_MIN := 1500.0       # N: smacking force that first stirs it
const FORCE_FULL := 5000.0      # N: a full kick (log scale between)
const FOOT_SHARE := 0.35        # of a foot's thud that counts
const SWING := 0.035            # rad: a full kick's swing
const WIN_SWING := 0.02
const MAX_SWING := 0.07
const DAMPING := 0.05           # of critical
const SHAKE_SPEED := 3500.0     # m/s: sound through the concrete frame up to the hook (near instant)

const TREE := {"drop": 4.0, "arm": 4.8,
	"left": {"drop": 1.1, "solid": "octa", "size": 0.85, "role": "strong"},
	"right": {"drop": 1.3, "arm": 3.4,
		"left": {"drop": 0.75, "solid": "cube", "size": 0.66, "role": "paper"},
		"right": {"drop": 0.9, "arm": 2.4,
			"left": {"drop": 0.55, "solid": "tetra", "size": 0.6, "role": "deep"},
			"right": {"drop": 0.7, "arm": 1.6,
				"left": {"drop": 0.4, "solid": "icosa", "size": 0.4, "role": "gold"},
				"right": {"drop": 0.5, "solid": "pyramid", "size": 0.42, "role": "base"}}}}}

@export var scale_all := 2.0             # the whole mobile's size (arms, drops, solids, rods) against TREE
@export var solid_scale := 2.5           # the solids' size on top of scale_all (balance is unchanged: every solid scales alike)
@export var drop_scale := 0.7            # the wires below the top one: their drop on top of scale_all (keeps the bottom off the ring)
@export var top_drop := 3.5              # m: the top wire's drop from the hook (replaces TREE's)
@export var orbit := 240.0               # s for the whole mobile to turn once
@export var arm_period := Vector2(70.0, 130.0)    # s a turn for the arms below (the range, by depth)
@export var solid_period := 45.0         # s a turn for a solid on its wire
@export var wander := 0.35               # rad: how far each arm's turn drifts round its steady rate
@export var rounding := 0.07             # the solids' edges rounded, a share of their size (prism_kit.gd rounded())
@export var bow := 0.06                  # m each rod bows up at its middle
@export var rod_role := "deep"
@export var wire_role := "deep"

var _hangs: Array = []     # [pivot, spin, wire length, depth, seed, is solid]
var _kicks: Array = []     # [t, xz Vector3 where it landed, swing]
var _driven := false


func _make(v: Node) -> void:
	_hangs.clear()
	var root := Node3D.new()
	root.name = "Mobile"
	put(root)
	_hang(v, root, _scaled(TREE, true), 0, 0)


## TREE at this mobile's scale.
func _scaled(e: Dictionary, top := false) -> Dictionary:
	var o := e.duplicate()
	o["drop"] = top_drop if top else float(e["drop"]) * scale_all * drop_scale
	if e.has("solid"):
		o["size"] = float(e["size"]) * scale_all * solid_scale
	else:
		o["arm"] = float(e["arm"]) * scale_all
		o["left"] = _scaled(e["left"])
		o["right"] = _scaled(e["right"])
	return o


## The mass under an entry: its solid's volume or its subtree's.
static func _mass(e: Dictionary) -> float:
	if e.has("solid"):
		return Kit.volume(e["solid"], e["size"])
	return _mass(e["left"]) + _mass(e["right"])


func _hang(v: Node, parent: Node3D, e: Dictionary, depth: int, idx: int) -> void:
	var pivot := Node3D.new()
	parent.add_child(pivot)
	var drop: float = e["drop"]
	var wire := MeshInstance3D.new()
	wire.mesh = _tube(Vector3.ZERO, Vector3(0, -drop, 0), 0.006 * sqrt(scale_all))
	wire.material_override = _toon(v, wire_role, 0.0)
	wire.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	pivot.add_child(wire)
	var spin := Node3D.new()
	spin.position = Vector3(0, -drop, 0)
	pivot.add_child(spin)
	var sd := float(depth) * 3.7 + float(idx) * 1.3 + 0.4
	if e.has("solid"):
		var size: float = e["size"]
		var mi := MeshInstance3D.new()
		mi.mesh = Kit.solid(e["solid"], size, rounding)
		mi.material_override = _toon(v, e["role"], 0.0)
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		mi.position = Vector3(0, -size * 0.5, 0)
		if e["solid"] == "cube":       # balanced on a corner
			mi.basis = _corner_down()
		mi.add_child(VenueMesh.hull_outline(mi.mesh, v.ink(), 0.012 * sqrt(scale_all * solid_scale)))
		spin.add_child(mi)
		_hangs.append([pivot, spin, drop + size * 0.5, depth, sd, true])
		return
	var L: float = e["arm"]
	var ml := _mass(e["left"])
	var mr := _mass(e["right"])
	var dl := L * mr / (ml + mr)      # the lever rule: ml dl = mr dr
	var dr := L - dl
	var rod := MeshInstance3D.new()
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	var seg := 10
	for k in seg:
		var x0 := lerpf(-dl, dr, float(k) / seg)
		var x1 := lerpf(-dl, dr, float(k + 1) / seg)
		VenueMesh.tube_into(st, Vector3(x0, _bow(x0, dl, dr), 0), Vector3(x1, _bow(x1, dl, dr), 0), 0.018 * scale_all, 6)
	rod.mesh = st.commit()
	rod.material_override = _toon(v, rod_role, 0.0)
	rod.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	spin.add_child(rod)
	# a small knot where it hangs
	var knot := MeshInstance3D.new()
	knot.mesh = Kit.solid("octa", 0.07 * scale_all)
	knot.material_override = _toon(v, rod_role, 0.0)
	knot.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	spin.add_child(knot)
	_hangs.append([pivot, spin, drop, depth, sd, false])
	for s in [["left", -dl], ["right", dr]]:
		var end := Node3D.new()
		end.position = Vector3(s[1], _bow(s[1], dl, dr), 0)
		spin.add_child(end)
		_hang(v, end, e[s[0]], depth + 1, idx * 2 + (0 if s[0] == "left" else 1))


func _bow(x: float, dl: float, dr: float) -> float:
	var u := (x + dl) / (dl + dr) * 2.0 - 1.0
	return bow * scale_all * (1.0 - u * u)


static func _corner_down() -> Basis:
	# turn the cube's (1, 1, 1) diagonal to point straight down
	var d := Vector3(1, 1, 1).normalized()
	var ax := d.cross(Vector3.DOWN).normalized()
	return Basis(ax, d.angle_to(Vector3.DOWN))


static func _tube(a: Vector3, b: Vector3, r: float) -> ArrayMesh:
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	VenueMesh.tube_into(st, a, b, r, 5)
	return st.commit()


# --------------------------------------------------------------- reactions

func plan(_data: Dictionary, win: Dictionary, thuds: Array) -> void:
	_kicks.clear()
	for th in thuds:
		var smack := float(th["smack"]) * (FOOT_SHARE if str(th.get("part", "")).begins_with("foot") else 1.0)
		if smack < FORCE_MIN:
			continue
		var k := clampf(log(smack / FORCE_MIN) / log(FORCE_FULL / FORCE_MIN), 0.0, 1.0)
		var a: Array = th["at"]
		_kicks.append([float(th["t"]), Vector3(a[0], 0, a[2]), SWING * (0.3 + 0.7 * k)])
	if not win.is_empty():
		_kicks.append([float(win["t"]), win["at"] as Vector3, WIN_SWING])


static func _swing(tau: float, omega: float) -> float:
	if tau <= 0.0:
		return 0.0
	var wd := omega * sqrt(1.0 - DAMPING * DAMPING)
	return exp(-DAMPING * omega * tau) * sin(wd * tau)


func update(t: float) -> void:
	_driven = true
	var here := global_position
	for h in _hangs:
		var depth: int = h[3]
		var sd: float = h[4]
		var spin: Node3D = h[1]
		var period: float
		if h[5]:
			period = solid_period * (0.8 + 0.4 * fposmod(sd * 0.618, 1.0))
		elif depth == 0:
			period = orbit
		else:
			period = lerpf(arm_period.y, arm_period.x, clampf(float(depth - 1) / 3.0, 0.0, 1.0))
		var dir := 1.0 if (depth % 2 == 0) else -1.0
		var ang := sd * 2.1 + dir * TAU * t / period + wander * sin(t * 0.031 + sd) + wander * 0.5 * sin(t * 0.017 + sd * 2.3)
		spin.basis = Basis(Vector3.UP, ang)
		# the wire's sway from the kicks
		var length: float = h[2]
		var omega := sqrt(9.81 / maxf(length, 0.2))
		var rot := Vector3.ZERO
		var pv: Node3D = h[0]
		for kk in _kicks:
			var from: Vector3 = kk[1]
			var out := Vector3(here.x - from.x, 0, here.z - from.z)
			var dist := out.length()
			out = out / dist if dist > 0.3 else Vector3(cos(sd), 0, sin(sd))
			var tau := t - float(kk[0]) - (dist + 18.0) / SHAKE_SPEED
			rot += Vector3.DOWN.cross(out) * float(kk[2]) * _swing(tau, omega)
		rot = rot.limit_length(MAX_SWING)
		if rot.length() > 1e-6:
			var par := pv.get_parent() as Node3D       # (turned by the arm above: the swing is in the world's frame)
			var ax := (par.global_basis.inverse() * rot).normalized()
			pv.basis = Basis(ax, rot.length())
		else:
			pv.basis = Basis()


func _process(_delta: float) -> void:
	if not _driven and not _hangs.is_empty():
		update(Time.get_ticks_msec() / 1000.0)
		_driven = false
