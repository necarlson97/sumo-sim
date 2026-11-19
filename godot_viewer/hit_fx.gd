extends Node3D
## Everything a blow sets off on one wrestler, in one place: hit(ev) hands the
## blow to each effect, step(dt) advances them on a fixed clock and redraw()
## shows them, so a lab can fast-forward and a replay can re-run from 0.
##
## A blow `ev`:
##   part      the collider it landed on ("head", "chest", ...: posed_wrestler geom kinds)
##   point     where, in world space
##   dir       unit world direction the blow travels
##   strength  0..1, about 1 for a full-power thrust
##
## Effects so far:
##   wince      the face shuts the eye on the struck side and grits (face.gd)
##   flinch     the head snaps away from the blow on a damped spring
##   nosebleed  near the middle of the face (nosebleed.gd)
##   bruise     where it landed, anywhere but the pelvis / mawashi (bruises.gd),
##              sized by `strength`, or by ev["bruise"] (0..1) if given
##   impact     a quick starburst where it landed
##   skin       a dent and a ring where it landed, and a kick to soft parts
##              (skin.gd), sized by ev["smack"] (N) and sharpened by ev["speed"]
##              (m/s) if given, else from `strength`; skin.gd's grips and jiggle
##              run on the same clock (record() each step)
## Room for more: sweat spray, a camera kick for big blows, ...
##
## The marks that last (bruises, blood) are kept in `wounds` (wounds.gd), which
## other views can draw (a portrait) and which saves and loads.

const Nosebleed = preload("res://nosebleed.gd")
const Bruises = preload("res://bruises.gd")
const Wounds = preload("res://wounds.gd")
const SkinFx = preload("res://skin.gd")
const Style = preload("res://style.gd")

const FLINCH_KICK := 4.0      # rad/s of head turn per unit strength
const FLINCH_K := 260.0       # spring stiffness (1/s²)
const FLINCH_DAMP := 0.45     # damping ratio
const STAR_TIME := 0.16       # s the starburst shows
const STAR_R := 0.07          # m, at full strength

var w                         # posed_wrestler.gd
var nosebleed
var bruises                   # bruises.gd, on w's skin
var skin                      # skin.gd: dents, ripples, grip pulls, jiggle
var prof := {}                # redraw's parts: name -> µs summed (hit lab --profile)
var wounds                    # wounds.gd: the bruises and blood
var t := 0.0
var events: Array = []        # blows taken, oldest first (each gets "t")

var _head: Node3D
var _rest_head := Basis.IDENTITY
var _theta := Vector3.ZERO    # head flinch, axis * angle in the head's own frame
var _omega := Vector3.ZERO
var _star: MeshInstance3D


## `wounds_`: marks to start from (a loaded wounds.gd), else none.
func setup(wrestler, wounds_ = null) -> void:
	w = wrestler
	wounds = wounds_ if wounds_ != null else Wounds.new()
	_head = w.parts["head"]
	_rest_head = _head.basis
	nosebleed = Nosebleed.new()
	add_child(nosebleed)
	nosebleed.setup(w, wounds)
	bruises = Bruises.new()
	bruises.setup(w.geoms, wounds)
	skin = SkinFx.new()
	skin.track_dt = 1.0 / 120.0
	skin.setup(w.geoms, w.parts)
	_star = MeshInstance3D.new()
	_star.mesh = _star_mesh()
	var m := StandardMaterial3D.new()
	m.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	m.billboard_mode = BaseMaterial3D.BILLBOARD_ENABLED
	m.no_depth_test = true
	m.vertex_color_use_as_albedo = true
	m.render_priority = 10
	_star.material_override = m
	_star.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_star.top_level = true
	_star.visible = false
	add_child(_star)


func reset() -> void:
	t = 0.0
	events.clear()
	_theta = Vector3.ZERO
	_omega = Vector3.ZERO
	if w.face:
		w.face.hit_t = PackedFloat32Array()
		w.face.hit_side = []
	wounds.clear()
	nosebleed.redraw()
	bruises.update()
	skin.reset()


func hit(ev: Dictionary) -> void:
	ev["t"] = t
	events.append(ev)
	_wince(ev)
	_flinch(ev)
	nosebleed.on_hit(ev)
	_bruise(ev)
	var k := float(ev["strength"])
	skin.add_hit_world(t, Wounds.part_of(str(ev["part"])), ev["point"], float(ev.get("smack", k * SkinFx.SMACK_FULL)),
		float(ev.get("speed", 0.4 + 1.6 * k)))


func step(dt: float) -> void:
	skin.record(t)
	t += dt
	# semi-implicit spring: the head's flinch settles back to rest
	var c := 2.0 * FLINCH_DAMP * sqrt(FLINCH_K)
	_omega += (-FLINCH_K * _theta - c * _omega) * dt
	_theta += _omega * dt
	nosebleed.step(dt)


func redraw() -> void:
	var ang := _theta.length()
	_head.basis = _rest_head * (Basis(_theta / ang, ang) if ang > 1e-6 else Basis.IDENTITY)
	var t0 := Time.get_ticks_usec()
	if w.face:
		w.face.update(t)
	if w.breath:
		w.breath.update(t)
	var t1 := Time.get_ticks_usec()
	nosebleed.redraw()
	var t2 := Time.get_ticks_usec()
	bruises.update()
	var t3 := Time.get_ticks_usec()
	skin.update(t)
	var t4 := Time.get_ticks_usec()
	_draw_star()
	var t5 := Time.get_ticks_usec()
	for kv in [["face+breath", t1 - t0], ["nosebleed", t2 - t1], ["bruises", t3 - t2], ["skin", t4 - t3], ["star", t5 - t4]]:
		prof[kv[0]] = prof.get(kv[0], 0) + kv[1]


# ---------------------------------------------------------------------- effects

func _wince(ev: Dictionary) -> void:
	if not w.face or ev["part"] != "head":
		return
	var local: Vector3 = _head.global_transform.affine_inverse() * (ev["point"] as Vector3)
	w.face.hit_t.append(t)
	w.face.hit_side.append("l" if local.z < 0.0 else "r")


func _bruise(ev: Dictionary) -> void:
	var k := float(ev.get("bruise", ev["strength"]))
	var part := Wounds.part_of(str(ev["part"]))
	if k <= 0.0 or not w.parts.has(part):
		return
	var at: Vector3 = (w.parts[part] as Node3D).global_transform.affine_inverse() * (ev["point"] as Vector3)
	wounds.bruise(part, at, k, wounds.t)


func _flinch(ev: Dictionary) -> void:
	if ev["part"] != "head":
		return
	var inv := _head.global_basis.inverse()
	var d: Vector3 = (inv * (ev["dir"] as Vector3)).normalized()
	var arm: Vector3 = _head.global_transform.affine_inverse() * (ev["point"] as Vector3)
	# tip the way it's pushed, plus a turn from an off-centre blow
	var axis := Vector3.UP.cross(d) + arm.cross(d) / maxf(arm.length(), 1e-3) * 0.6
	_omega += axis * FLINCH_KICK * float(ev["strength"])


func _draw_star() -> void:
	if events.is_empty():
		_star.visible = false
		return
	var ev: Dictionary = events[-1]
	var age := t - float(ev["t"])
	if age < 0.0 or age > STAR_TIME:
		_star.visible = false
		return
	var k := age / STAR_TIME
	_star.visible = true
	_star.global_position = ev["point"]
	_star.scale = Vector3.ONE * STAR_R * (0.5 + 0.5 * float(ev["strength"])) * sin(PI * sqrt(k))


## A flat 8-point starburst, butter with an ink rim, radius 1 facing +z.
static func _star_mesh() -> ArrayMesh:
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	for layer in 2:
		var sc := 1.0 if layer == 0 else 0.8
		var col := Style.INK if layer == 0 else Style.BUTTER
		var z := 0.0 if layer == 0 else 0.001
		for i in 16:
			var a0 := TAU * i / 16.0
			var a1 := TAU * (i + 1) / 16.0
			var r0 := (1.0 if i % 2 == 0 else 0.45) * sc
			var r1 := (1.0 if (i + 1) % 2 == 0 else 0.45) * sc
			for p in [Vector3(0, 0, z), Vector3(cos(a0) * r0, sin(a0) * r0, z), Vector3(cos(a1) * r1, sin(a1) * r1, z)]:
				st.set_color(col)
				st.add_vertex(p)
	return st.commit()
