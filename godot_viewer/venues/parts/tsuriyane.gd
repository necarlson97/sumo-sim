@tool
extends "res://venues/venue_part.gd"
## The tsuriyane: a shinmei-style gabled roof over the dohyo (ridge running
## east-west, chigi crossed at the gables, katsuogi logs across the ridge), on
## a square frame of beams, hung round with the mizuhiki-maku curtain (the
## stable's crest on each face), with a fusa tassel at each inside corner.
## This node's origin is the ring's centre at the clay's height.
##
## The fusa swing in the replay clock: every ground thud from FORCE_MIN up (a
## foot's counts FOOT_SHARE of its force, so footwork doesn't keep them going;
## a body hitting the clay does) and the bout-ending touch kick each tassel outward, away from where it
## landed, after the time the shake takes to reach it (SHAKE_SPEED). Each kick
## is a damped pendulum, summed; the tassel's skirt follows its cord a little
## late and a little further, so it whips.

const BanzukeInk = preload("res://banzuke_ink.gd")

const FORCE_MIN := 1500.0       # N: smacking force that first stirs them
const FORCE_FULL := 5000.0      # N: full swing (log scale between)
const FOOT_SHARE := 0.35        # of a foot's thud that counts
const SWING := 0.26             # rad: a full kick's swing
const WIN_SWING := 0.14         # rad: the bout-ending touch's own kick
const MAX_SWING := 0.45         # rad: summed kicks are capped here
const DAMPING := 0.07           # of critical
const SHAKE_SPEED := 25.0       # m/s
const SKIRT_LAG := 0.14         # s the skirt trails its cord ...
const SKIRT_OVER := 1.3         # ... swinging this much further
# the four colours of the corners (seiryu, suzaku, byakko, genbu), each mixed
# toward the venue's own colour so they sit in it
const FUSA := {"ne": Color("4fa39a"), "se": Color("e2665a"), "sw": Color("f3ede4"), "nw": Color("35323f")}
const FUSA_MIX := 0.3

@export var frame_half := 5.6:      # m: the frame's beams run over the pillars here
	set(v):
		frame_half = v
		changed()
@export var frame_y := 5.6:         # m: the beams' tops
	set(v):
		frame_y = v
		changed()
@export var overhang := 1.0:        # m the eaves reach past the frame
	set(v):
		overhang = v
		changed()
@export var rise := 2.2:            # m from the eaves up to the ridge
	set(v):
		rise = v
		changed()
@export var curtain := 0.85:        # m: the maku's drop below the beams
	set(v):
		curtain = v
		changed()
@export var fusa_length := 2.2:     # m from the beam to the skirt's hem
	set(v):
		fusa_length = v
		changed()
@export var fusa_inset := 0.75:     # m in from each corner, toward the ring
	set(v):
		fusa_inset = v
		changed()

@export var lamp_energy := 0.5:     # the omni light hung in the roof (0: none)
	set(v):
		lamp_energy = v
		changed()
@export var lamp_range := 10.0:
	set(v):
		lamp_range = v
		changed()

var _roof: Node3D = null
var _eave_y := 6.0
var _eave := 6.6
var _fusa: Array = []       # {pivot: Node3D, skirt: Node3D, at: Vector3, length}
var _kicks: Array = []      # [t, at: Vector3, swing]


func _make(v: Node) -> void:
	_fusa.clear()
	var F := frame_half
	var beam := Vector2(0.4, 0.36)     # depth, height
	# the frame
	for k in 4:
		var a := k * PI / 2.0
		var xf := Transform3D(Basis(Vector3.UP, a), Basis(Vector3.UP, a) * Vector3(0, frame_y - beam.y * 0.5, F))
		put_box(v, Vector3(2.0 * F + beam.x, beam.y, beam.x), "wood", xf, 0.04, 0.016)
	# the roof: two slabs from the eaves to the ridge, under their own node (the cutaway hides it)
	_roof = Node3D.new()
	_roof.name = "Roof"
	put(_roof)
	into = _roof
	var eave := F + overhang
	var eave_y := frame_y + 0.25
	var ridge_y := eave_y + rise
	var slope := Vector2(eave, rise)
	var ang := atan2(rise, eave)
	var thick := 0.32
	for s in [1.0, -1.0]:
		var b := Basis(Vector3.RIGHT, s * ang)
		var mid := Vector3(0, (eave_y + ridge_y) * 0.5, s * eave * 0.5) + b * Vector3(0, -thick * 0.5, 0) * 1.0
		put_box(v, Vector3(2.0 * eave + 0.4, thick, slope.length() + 0.15), "shade", Transform3D(b, mid), 0.06, 0.02)
		# a pale band along the eave's edge, the thatch's cut ends
		var edge := Vector3(0, eave_y - 0.02, s * (eave + 0.02)) + b * Vector3(0, -thick * 0.5, 0)
		put_box(v, Vector3(2.0 * eave + 0.42, 0.16, 0.12), "light", Transform3D(b, edge), 0.03, 0.012)
	# gable walls under the roof's ends
	for e in [1.0, -1.0]:
		var tri := PackedVector2Array([Vector2(-F, frame_y), Vector2(F, frame_y), Vector2(0, ridge_y - 0.4)])
		var mesh := VenueMesh.prism(tri, 0.18)
		put_mesh(mesh, _toon(v, "shade", 0.0), Transform3D(Basis(Vector3.UP, PI / 2.0), Vector3(e * F, 0, 0)), 0.016, v)
	# ridge beam, katsuogi and chigi
	var ridge := put_lathe(v, VenueMesh.cylinder_profile(0.2, -eave - 0.2, eave + 0.2, 0.06), "wood",
		Transform3D(Basis(Vector3.BACK, PI / 2.0), Vector3(0, ridge_y, 0)), 0.016)
	ridge.name = "Ridge"
	for i in 5:
		var x := lerpf(-eave * 0.7, eave * 0.7, i / 4.0)
		put_lathe(v, VenueMesh.cylinder_profile(0.13, -0.5, 0.5, 0.06), "wood",
			Transform3D(Basis(Vector3.RIGHT, PI / 2.0), Vector3(x, ridge_y + 0.22, 0)), 0.014)
		for z in [-0.5, 0.5]:
			put_lathe(v, VenueMesh.cylinder_profile(0.135, -0.05, 0.05, 0.03), "gold",
				Transform3D(Basis(Vector3.RIGHT, PI / 2.0), Vector3(x, ridge_y + 0.22, z)), 0.01)
	for e in [1.0, -1.0]:
		for s in [1.0, -1.0]:
			var b := Basis(Vector3.RIGHT, s * ang)
			var top := Vector3(e * (eave + 0.05), ridge_y + 0.95 * sin(ang) * 1.2, -s * 0.95 * cos(ang) * 1.2)
			var bot := Vector3(e * (eave + 0.05), ridge_y - 1.2 * sin(ang), s * 1.2 * cos(ang))
			put_box(v, Vector3(0.12, 0.16, (top - bot).length()), "wood", Transform3D(b, (top + bot) * 0.5), 0.03, 0.012)
	into = null
	_eave_y = eave_y
	_eave = eave
	for mi in _roof.find_children("*", "GeometryInstance3D", true, false):
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF    # (the lamp lights the ring from under it)
	# the lamp inside the roof: the ring's light, a pool round the dohyo
	if lamp_energy > 0.0:
		var lamp := OmniLight3D.new()
		lamp.name = "Lamp"
		lamp.light_color = Color(1, 1, 1).lerp(v.tone("gold"), 0.3)
		lamp.light_energy = lamp_energy
		lamp.omni_range = lamp_range
		lamp.omni_attenuation = 0.6
		lamp.shadow_enabled = true
		lamp.shadow_opacity = 0.6
		put(lamp, Transform3D(Basis(), Vector3(0, frame_y - 0.6, 0)))
	# the curtain on each face: a gold band, the drop, a darker hem
	var icon := BanzukeInk.stable_icon(v.stable_id)
	for k in 4:
		var a := k * PI / 2.0
		var bas := Basis(Vector3.UP, a)
		var out := F + beam.x * 0.5 + 0.04
		var w := 2.0 * out
		var top_y := frame_y - beam.y
		put_box(v, Vector3(w, curtain, 0.05), "base", Transform3D(bas, bas * Vector3(0, top_y - curtain * 0.5, out)), 0.02, 0.012)
		put_box(v, Vector3(w + 0.02, 0.1, 0.07), "gold", Transform3D(bas, bas * Vector3(0, top_y - 0.05, out)), 0.02, 0.01)
		put_box(v, Vector3(w + 0.02, 0.12, 0.07), "deep", Transform3D(bas, bas * Vector3(0, top_y - curtain + 0.06, out)), 0.02, 0.01)
		# the curtain gathered up at its thirds, with a gold knot each
		for u in [-1.0 / 3.0, 1.0 / 3.0]:
			put_lathe(v, _knot(0.09), "gold", Transform3D(bas, bas * Vector3(u * w, top_y - 0.18, out + 0.06)), 0.01, 16)
		if icon:
			var q := QuadMesh.new()
			q.size = Vector2(0.62, 0.62)
			var m := StandardMaterial3D.new()
			m.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
			m.albedo_texture = icon
			m.albedo_color = v.tone("gold")
			m.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA_SCISSOR
			m.alpha_scissor_threshold = 0.5
			var crest := MeshInstance3D.new()
			crest.mesh = q
			crest.material_override = m
			crest.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			put(crest, Transform3D(bas, bas * Vector3(0, top_y - curtain * 0.5 + 0.02, out + 0.035)))
	# the fusa
	var corners := {"ne": Vector3(1, 0, -1), "se": Vector3(1, 0, 1), "sw": Vector3(-1, 0, 1), "nw": Vector3(-1, 0, -1)}
	for name in corners:
		var c: Vector3 = corners[name]
		# lightened into the venue's band: the colour's hue and chroma, the band's lightness
		var raw: Color = (FUSA[name] as Color).lerp(v.tone("base"), FUSA_MIX)
		var col := Color.from_ok_hsl(raw.ok_hsl_h, raw.ok_hsl_s, clampf(raw.ok_hsl_l, lerpf(v.band.x, v.band.y, 0.6), v.band.y))
		var at := c * (F - fusa_inset) + Vector3(0, frame_y - beam.y, 0)
		_fusa.append(_tassel(v, name, at, col))


## A ball-ish knot for lathe(): radius r.
static func _knot(r: float) -> PackedVector2Array:
	var p := PackedVector2Array()
	for k in 9:
		var a := PI * k / 8.0
		p.append(Vector2(r * sin(a), -r * cos(a)))
	return p


## One fusa hung from `at`: cord, knot, collar and the tasselled skirt, the
## skirt on its own pivot under the knot.
func _tassel(v: Node, name: String, at: Vector3, col: Color) -> Dictionary:
	var L := fusa_length
	var cord := L * 0.3
	var skirt_len := L - cord - 0.2
	var pivot := Node3D.new()
	pivot.name = "Fusa_" + name
	put(pivot, Transform3D(Basis(), at))
	var m := Style.toon(col, 0.0).duplicate()
	var o := ShaderMaterial.new()
	o.shader = Style.shader("outline")
	o.set_shader_parameter("color", col.darkened(0.35).lerp(v.ink(), 0.25))
	o.set_shader_parameter("width", 0.01)
	m.next_pass = o
	var cord_mi := MeshInstance3D.new()
	cord_mi.mesh = VenueMesh.lathe(VenueMesh.cylinder_profile(0.035, -cord, 0.0, 0.015), 12)
	cord_mi.material_override = m
	pivot.add_child(cord_mi)
	var knot := MeshInstance3D.new()
	knot.mesh = VenueMesh.lathe(_knot(0.13), 20)
	knot.material_override = m
	knot.position = Vector3(0, -cord - 0.1, 0)
	pivot.add_child(knot)
	var skirt := Node3D.new()
	skirt.position = Vector3(0, -cord - 0.2, 0)
	pivot.add_child(skirt)
	var prof := PackedVector2Array([Vector2(0, 0.02), Vector2(0.1, 0.0), Vector2(0.13, -0.1), Vector2(0.15, -0.25),
		Vector2(0.2, -skirt_len * 0.6), Vector2(0.27, -skirt_len + 0.08), Vector2(0.26, -skirt_len + 0.02),
		Vector2(0.18, -skirt_len), Vector2(0.0, -skirt_len)])
	var sk := MeshInstance3D.new()
	sk.mesh = VenueMesh.lathe(prof, 28)
	sk.material_override = m
	skirt.add_child(sk)
	var band := MeshInstance3D.new()
	band.mesh = VenueMesh.lathe(VenueMesh.cylinder_profile(0.15, -0.22, -0.12, 0.03), 20)
	band.material_override = _toon(v, "gold", 0.008)
	skirt.add_child(band)
	return {"pivot": pivot, "skirt": skirt, "at": at, "name": name}


# --------------------------------------------------------------- reactions

func plan(_data: Dictionary, win: Dictionary, thuds: Array) -> void:
	_kicks.clear()
	for th in thuds:
		var smack := float(th["smack"]) * (FOOT_SHARE if str(th.get("part", "")).begins_with("foot") else 1.0)
		if smack < FORCE_MIN:
			continue
		var k := clampf(log(smack / FORCE_MIN) / log(FORCE_FULL / FORCE_MIN), 0.0, 1.0)
		var a: Array = th["at"]
		_kicks.append([float(th["t"]), Vector3(a[0], 0, a[2]), SWING * (0.25 + 0.75 * k)])
	if not win.is_empty():
		_kicks.append([float(win["t"]), win["at"] as Vector3, WIN_SWING])


## A kick's swing `tau` s after it reached the tassel (0 before).
static func _swing(tau: float, omega: float) -> float:
	if tau <= 0.0:
		return 0.0
	var wd := omega * sqrt(1.0 - DAMPING * DAMPING)
	return exp(-DAMPING * omega * tau) * sin(wd * tau)


func update(t: float) -> void:
	var omega := sqrt(9.81 / (fusa_length * 0.65))
	for f in _fusa:
		var at: Vector3 = f["at"]
		var rot := Vector3.ZERO      # rotation vector of the cord
		var rot2 := Vector3.ZERO     # ... and where the skirt is headed
		for kk in _kicks:
			var from: Vector3 = kk[1]
			var out := Vector3(at.x - from.x, 0, at.z - from.z)
			var dist := out.length()
			out = out / maxf(dist, 1e-3)
			var axis := Vector3.DOWN.cross(out)
			var tau := t - float(kk[0]) - dist / SHAKE_SPEED
			rot += axis * float(kk[2]) * _swing(tau, omega)
			rot2 += axis * float(kk[2]) * SKIRT_OVER * _swing(tau - SKIRT_LAG, omega)
		rot = rot.limit_length(MAX_SWING)
		rot2 = rot2.limit_length(MAX_SWING * SKIRT_OVER)
		var pv: Node3D = f["pivot"]
		pv.basis = Basis(rot.normalized(), rot.length()) if rot.length() > 1e-5 else Basis()
		var rel := rot2 - rot
		var sk: Node3D = f["skirt"]
		sk.basis = Basis(rel.normalized(), rel.length()) if rel.length() > 1e-5 else Basis()


## Cutaway: the roof goes while it stands between the camera, above the eaves,
## and the ring (the line from the camera to the ring's middle passes the
## eaves' height inside the roof's outline).
func _process(_delta: float) -> void:
	if _roof == null or not cutaway():
		return
	var vp := get_viewport()
	var cam := vp.get_camera_3d() if vp else null
	if cam == null:
		return
	var c := to_local(cam.global_position)
	var aim := Vector3(0, 0.8, 0)
	var hide := false
	if c.y > _eave_y:
		var k := (c.y - _eave_y) / maxf(c.y - aim.y, 1e-3)
		var p := c.lerp(aim, k)
		hide = absf(p.x) < _eave + 0.3 and absf(p.z) < _eave + 0.3
	_roof.visible = not hide
