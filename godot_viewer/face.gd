extends Node3D
## One wrestler's cartoon face: a slightly bent patch just in front of the head,
## carrying three layers drawn from ../assets: the mouth and the two eyes.
##
## The art is 720x720 and every piece shares the same face frame. Eye images
## hold only the image-left eye, which sits on the wrestler's RIGHT side (we
## look at them face on); the wrestler's left eye is the same image mirrored.
##
## Expressions follow the replay clock, so pause / step / restart all work:
## Closed eyes come in two: closed_soft (a blink, worn out: lids resting shut) and
## closed_hard (screwed shut: knocked, wincing, hit). "closed" is read as closed_soft.
##   eyes   knocked       -> both closed_hard for KNOCK_SHUT s after a head blow that
##                           drained KNOCK_DRAIN or more of stamina (`knock_t`,
##                           from knocks(); event_icons.gd swaps the daze spiral
##                           for a ring of stars on the same blows)
##          stamina < 5%  -> both closed_soft
##          blinking      -> both closed_soft (every 2-6 s, like a person)
##          wincing       -> each eye on its own: closed_hard while its side of the body is
##                           pressed or struck hard (the replay's "winces", from
##                           SumoEnv's WINCE_FORCE) and WINCE_HOLD s after, so force
##                           on both sides shuts both. Replays recorded before
##                           winces (and the hit lab) shut the hit side's eye 0.5 s
##                           per hit instead.
##          otherwise     -> resting
##   mouth  just hit      -> gritted (0.5 s)   \ whichever happened last;
##          struck / grabbed the opponent -> o_shout (0.3 s) / a tie shows o_shout first
##          stamina < 10% -> wavy
##          otherwise     -> resting
## `mouth_spans` ([t0, t1, art], set after setup) override the mouth while they
## last; the gyoji (gyoji.gd) talks and shouts with them.
## `mouth_override` / `eyes_override` (art names, "" for none) win over all of
## that; the announcer (announcer.gd) lip-syncs with the first. Blinks still
## close overridden eyes.

const Style = preload("res://style.gd")
const Uk = preload("res://face_ukiyoe.gd")   # `--faces=ukiyoe`: the drawn features, looking pupils, moving brows

const HIT_TIME := 0.5
const WINCE_HOLD := 0.25     # s an eye stays shut past the end of its wince span
const STRIKE_TIME := 0.3
const BLINK_TIME := 0.15
const BLINK_GAP := Vector2(2.0, 6.0)     # s between blinks (~15 a minute)
const WAVY_BELOW := 0.10
const CLOSED_BELOW := 0.05
const KNOCK_DRAIN := 0.8     # share of stamina a head blow takes to knock them silly
const KNOCK_SHUT := 1.0      # s both eyes stay shut after it
const DEFAULT_FACE := ["beady", "flat"]
const FALLBACK := {"eyes": "beady", "mouths": "flat"}   # for art that isn't drawn yet
const CLOSED_SOFT := "closed_soft"     # lids resting shut: a blink, worn out
const CLOSED_HARD := "closed_hard"     # screwed shut: knocked, wincing, hit
const ALIAS := {"eyes/closed": CLOSED_SOFT}   # older names (announcer scripts' [eyes: closed])

# patch shape, in head radii: half-width, how far in front of the head it floats,
# and how much it bends toward the head (0 flat card, 1 painted onto the sphere)
const HALF_SIZE := 0.7
const BROW_HALF := 0.95     # the drawn brows' patches reach further round the head (a long brow runs outward)
const GAP := 1.03
const BEND := 0.8
const LAYER_STEP := 0.006
const GRID := 12

static var _textures := {}
static var _meshes := {}
static var _art_shader: Shader = load("res://face_art.gdshader")

var eyes_rest: String
var mouth_rest: String
var dt := 0.02
var stamina := PackedFloat32Array()
var hit_t := PackedFloat32Array()
var hit_side: Array = []
var has_winces := false                  # the replay has "winces": they shut the eyes, not hits
var wince_l0 := PackedFloat32Array()     # left eye's wince spans: starts
var wince_l1 := PackedFloat32Array()     # and ends
var wince_r0 := PackedFloat32Array()     # right eye's
var wince_r1 := PackedFloat32Array()
var strike_t := PackedFloat32Array()
var blink_t := PackedFloat32Array()
var knock_t := PackedFloat32Array()      # knocks(): head blows that shut both eyes
var knock_clock = null                   # replay time for knock_t, if not update's t (the portrait's own clock)
var mouth_spans: Array = []
var mouth_override := ""
var eyes_override := ""

var _eye_r: MeshInstance3D   # image as drawn
var _eye_l: MeshInstance3D   # mirrored
var _mouth: MeshInstance3D

# the drawn faces (face_ukiyoe.gd, `--faces=ukiyoe`)
var look_target: Node3D = null           # where the pupils look (the other wrestler's head); null: ahead
var outcome := 0                         # +1 won, -1 lost, 0 neither (the brows after `outcome_t`)
var outcome_t := 0.0
var _info := {}
var _seed := 0
var _brow := {}                          # Uk.brow_for: build, rest
var _brow_r: MeshInstance3D = null       # the wrestler's right (image-left), as drawn
var _brow_l: MeshInstance3D = null
var _nose: MeshInstance3D = null       # the drawn front nose (Y's first drawn mode)
var _built_mode := -1                    # the Uk.mode the layers were built for
var _skin = null                         # tint's, kept for a rebuild
var _tracks = null                       # Uk.tracks, built on the first update
var _brow_pose := {}                     # "side frame eye" -> Vector3(lift, tilt, arch): brow_clear walks every
                                         # underside sample, so each frame's pose is worked out once (loops, pauses)


## `info`: a replay "faces" entry (or {} for a replay recorded before faces).
## `center` / `radius`: the head sphere, in the head body's frame.
func setup(info: Dictionary, replay_dt: float, duration: float, center: Vector3, radius: float) -> void:
	dt = replay_dt
	eyes_rest = info["eyes"] if info.get("eyes") else DEFAULT_FACE[0]
	mouth_rest = info["mouth"] if info.get("mouth") else DEFAULT_FACE[1]
	for s in info.get("stamina", []):
		stamina.append(s)
	for h in info.get("hits", []):
		hit_t.append(h[0])
		hit_side.append(h[1])
	has_winces = info.has("winces")
	for w in info.get("winces", []):     # in t0 order per side
		if w[2] == "l":
			wince_l0.append(w[0])
			wince_l1.append(w[1])
		else:
			wince_r0.append(w[0])
			wince_r1.append(w[1])
	for s in info.get("strikes", []):
		strike_t.append(s)
	var rng := RandomNumberGenerator.new()
	rng.seed = hash(str(info.get("name", "")) + str(info.get("prefix", "")))
	var t := rng.randf_range(0.3, BLINK_GAP.y)
	while t < duration:
		blink_t.append(t)
		t += rng.randf_range(BLINK_GAP.x, BLINK_GAP.y)

	position = center
	scale = Vector3.ONE * radius
	_info = info
	_seed = hash(str(info.get("name", "")) + str(info.get("prefix", "")))
	_build_layers()
	update(0.0)


## The patches for the face mode now (Uk.mode); again whenever it changes (update), so every face follows the
## replay viewer's Y, the gyoji's and the cards' too.
func _build_layers() -> void:
	for mi in [_mouth, _eye_r, _eye_l, _brow_r, _brow_l, _nose]:
		if mi != null:
			remove_child(mi)
			mi.queue_free()
	_brow_r = null
	_brow_l = null
	_nose = null
	_tracks = null
	_brow_pose.clear()
	_built_mode = Uk.mode
	_mouth = _layer(0, false)
	_eye_r = _layer(1, false)
	_eye_l = _layer(1, true)
	if Uk.on:
		var info := _info
		_brow = Uk.brow_for(str(info.get("name", ""))) if Uk.brows() else {}
		if not _brow.is_empty():
			_brow_r = _brow_layer(false)
			_brow_l = _brow_layer(true)
		var nose := Uk.nose_for(str(info.get("name", ""))) if Uk.nose() else null
		if nose != null:
			_nose = _layer(2, false)          # over the eyes (its skin shape covers them), under the brows
			var m := _nose.material_override as ShaderMaterial
			m.set_shader_parameter("mode", 3)
			m.set_shader_parameter("art", nose)
	if _skin != null:
		tint(_skin)


## The drawn brow's layer (the build's texture, placed over the eye; the shader poses it).
func _brow_layer(mirrored: bool) -> MeshInstance3D:
	var mi := _layer(3, mirrored, BROW_HALF)
	var m := mi.material_override as ShaderMaterial
	var meta: Dictionary = Uk.meta()
	var b: Dictionary = meta["brows"][_brow["build"]]
	var place: Dictionary = meta["brow_place"]
	m.set_shader_parameter("mode", 2)
	m.set_shader_parameter("mask", Uk.texture("brows", _brow["build"]))
	m.set_shader_parameter("place", Vector2(place["inner"][0], place["inner"][1]))
	m.set_shader_parameter("brow_inner", Vector2(b["inner"][0], b["inner"][1]))
	m.set_shader_parameter("brow_size", Vector2(b["size"][0], b["size"][1]))
	m.set_shader_parameter("brow_scale", Uk.BROW_LEN * float(place["eye_w"]) / float(b["length"]))
	var ks := Uk.brow_keep_stretch()
	m.set_shader_parameter("brow_keep", ks.x)
	m.set_shader_parameter("brow_stretch", ks.y)
	m.set_shader_parameter("brow_half", float(b["length"]) / 2.0)
	return mi


## The art's black drawn as a dark shade of skin `skin` (Style.face_ink); call after setup.
func tint(skin: Color) -> void:
	_skin = skin
	for mi in [_mouth, _eye_r, _eye_l, _brow_r, _brow_l, _nose]:
		if mi == null:
			continue
		(mi.material_override as ShaderMaterial).set_shader_parameter("ink", Style.face_ink(skin))
		if mi == _nose:
			(mi.material_override as ShaderMaterial).set_shader_parameter("skin", skin)


func update(t: float) -> void:
	if _built_mode != Uk.mode:
		_build_layers()
	var st := 1.0
	if not stamina.is_empty():
		st = stamina[clampi(int(round(t / dt)), 0, stamina.size() - 1)]
	var hi := _last(hit_t, t)
	var hit_on := hi >= 0 and t - hit_t[hi] < HIT_TIME
	var si := _last(strike_t, t)
	var strike_on := si >= 0 and t - strike_t[si] < STRIKE_TIME
	var bi := _last(blink_t, t)
	var blinking := bi >= 0 and t - blink_t[bi] < BLINK_TIME
	var kt: float = t if knock_clock == null else knock_clock
	var ki := _last(knock_t, kt)
	var knocked := ki >= 0 and kt - knock_t[ki] < KNOCK_SHUT

	var eye_l := eyes_override if eyes_override != "" else eyes_rest
	var eye_r := eye_l
	if knocked:
		eye_l = CLOSED_HARD
		eye_r = CLOSED_HARD
	elif st < CLOSED_BELOW or blinking:
		eye_l = CLOSED_SOFT
		eye_r = CLOSED_SOFT
	elif has_winces:
		if _wincing(wince_l0, wince_l1, t):
			eye_l = CLOSED_HARD
		if _wincing(wince_r0, wince_r1, t):
			eye_r = CLOSED_HARD
	elif hit_on:
		if hit_side[hi] == "l":
			eye_l = CLOSED_HARD
		else:
			eye_r = CLOSED_HARD

	var mouth := mouth_rest
	if st < WAVY_BELOW:
		mouth = "wavy"
	if strike_on and (not hit_on or strike_t[si] >= hit_t[hi]):
		mouth = "o_shout"
	elif hit_on:
		mouth = "gritted"
	for span in mouth_spans:
		if t >= span[0] and t < span[1]:
			mouth = span[2]

	if mouth_override != "":
		mouth = mouth_override
	_show(_eye_l, "eyes", eye_l)
	_show(_eye_r, "eyes", eye_r)
	_show(_mouth, "mouths", mouth)
	if Uk.on:
		_drawn_update(t)


## The drawn faces' moving parts: the pupils look, the brows follow the bout.
func _drawn_update(t: float) -> void:
	var lk := Uk.look(self, look_target, t, _seed)
	for pair in [[_eye_r, 1.0], [_eye_l, -1.0]]:
		var mi: MeshInstance3D = pair[0]
		var info: Dictionary = mi.get_meta("drawn", {})
		if not info.has("pupil"):
			continue
		var p: Array = info["pupil"]
		var c := Uk.pupil_at(Vector2(p[0], p[1]), info.get("room", []), Vector2(lk.x * pair[1], lk.y))
		(mi.material_override as ShaderMaterial).set_shader_parameter("pupil", Vector3(c.x, c.y, p[2]))
	if _brow_r == null:
		return
	if _tracks == null:
		var n := stamina.size()
		_tracks = Uk.tracks(_info, dt, n, outcome, outcome_t) if n > 0 else {}
	var i := clampi(int(round(t / dt)), 0, stamina.size() - 1)
	var rest: Vector4 = _brow["rest"]
	var eye_w := float(Uk.meta()["brow_place"]["eye_w"])
	var eye := eyes_override if eyes_override != "" else eyes_rest
	for pair in [[_brow_r, "r", rest.w], [_brow_l, "l", 0.0]]:
		var m := (pair[0] as MeshInstance3D).material_override as ShaderMaterial
		var key := "%s %d %s" % [pair[1], i, eye]
		var pose: Vector3 = _brow_pose.get(key, Vector3(INF, 0, 0))
		if pose.x == INF:
			pose = _brow_at(pair[1], float(pair[2]), i, rest, eye_w, eye)
			_brow_pose[key] = pose
		m.set_shader_parameter("lift", pose.x)
		m.set_shader_parameter("tilt", pose.y)
		m.set_shader_parameter("arch", pose.z)


## One brow's (lift px, tilt rad, arch) at frame i, kept clear of eye style `eye`.
func _brow_at(side: String, cock: float, i: int, rest: Vector4, eye_w: float, eye: String) -> Vector3:
	var raise := rest.x + cock
	var tilt := rest.y
	var arch := rest.z
	var tr = _tracks.get(side) if _tracks is Dictionary else null
	if tr != null and i >= 0:
		raise += tr[0][i]
		tilt += tr[1][i]
		arch += tr[2][i]
	var a := deg_to_rad(clampf(tilt, -Uk.TILT_MAX, Uk.TILT_MAX))
	var lift := raise * eye_w
	lift += Uk.brow_clear(_brow["build"], eye, lift, a, arch)
	return Vector3(lift, a, arch)


## Is an eye with wince spans t0..t1 shut at t? (One side's spans don't
## overlap, so only the latest one started matters.)
func _wincing(t0: PackedFloat32Array, t1: PackedFloat32Array, t: float) -> bool:
	var i := _last(t0, t)
	return i >= 0 and t <= t1[i] + WINCE_HOLD


## When `prefix` took a head blow draining KNOCK_DRAIN or more, from a replay's
## "events" impacts (each wrestler's are the ones they took), sorted.
static func knocks(data: Dictionary, prefix: String) -> PackedFloat32Array:
	var out := PackedFloat32Array()
	for ev in data.get("events", []):
		if ev.get("prefix") != prefix:
			continue
		for imp in ev.get("impacts", []):
			if imp.get("region") == "head" and float(imp.get("drain", 0.0)) >= KNOCK_DRAIN:
				out.append(float(imp["t"]))
	out.sort()
	return out


## Index of the last time <= t in a sorted array, or -1.
func _last(times: PackedFloat32Array, t: float) -> int:
	return times.bsearch(t, false) - 1


func _show(mi: MeshInstance3D, kind: String, art: String) -> void:
	if mi.get_meta("art", "") == art:
		return
	mi.set_meta("art", art)
	art = ALIAS.get(kind + "/" + art, art)
	var m := mi.material_override as ShaderMaterial
	if Uk.on:
		var drawn := Uk.texture(kind, art)
		mi.set_meta("drawn", Uk.eye_info(art) if drawn != null and kind == "eyes" else {})
		if drawn != null:
			m.set_shader_parameter("mode", 1 if kind == "eyes" else 0)
			m.set_shader_parameter("mask" if kind == "eyes" else "art", drawn)
			m.set_shader_parameter("pupil", Vector3.ZERO)
			return
		m.set_shader_parameter("mode", 0)     # not drawn: the 3D art stands in
	var tex := _texture(kind, art)
	if tex == null:
		tex = _texture(kind, FALLBACK[kind])
	m.set_shader_parameter("art", tex)


func _layer(depth: int, mirrored: bool, half := HALF_SIZE) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	mi.mesh = _mesh(depth, mirrored, half)
	var m := ShaderMaterial.new()
	m.shader = Uk.shader() if Uk.on else _art_shader      # flat ink, like the UI; rides the skin (skin.gd)
	if Uk.on:
		m.set_shader_parameter("face_scale", Uk.scale)
	m.render_priority = depth
	mi.material_override = m
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(mi)
	return mi


static func _texture(kind: String, art: String) -> Texture2D:
	var key := kind + "/" + art
	if not _textures.has(key):
		var path := ProjectSettings.globalize_path("res://").path_join("../assets/%s.png" % key).simplify_path()
		var img: Image = Image.load_from_file(path) if FileAccess.file_exists(path) else null
		if img == null:
			push_warning("face art missing: " + path)
			_textures[key] = null
		else:
			img.fix_alpha_edges()     # bleed colour into clear pixels, or filtering darkens the rim
			img.generate_mipmaps()
			_textures[key] = ImageTexture.create_from_image(img)
	return _textures[key]


## The bent patch for a unit head centred on the origin, facing +x (head-local
## forward; up is +y and the wrestler's left is -z). Image left -> wrestler's right. `half` past HALF_SIZE reaches
## further with the same art scale (its UVs run past 0..1: only the brows' shader, which discards outside its art).
static func _mesh(depth: int, mirrored: bool, half := HALF_SIZE) -> ArrayMesh:
	var key := "%d_%s_%.3f" % [depth, mirrored, half]
	if _meshes.has(key):
		return _meshes[key]
	var r := GAP + depth * LAYER_STEP
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	for j in GRID + 1:
		for i in GRID + 1:
			var u := float(i) / GRID
			var v := float(j) / GRID
			var side := (u - 0.5) * 2.0 * half      # + = toward the wrestler's left
			var up := (0.5 - v) * 2.0 * half
			var on_sphere := sqrt(maxf(r * r - side * side - up * up, 0.0))
			var p := Vector3(lerpf(r, on_sphere, BEND), up, -side)
			var k := half / HALF_SIZE
			u = 0.5 + (u - 0.5) * k
			v = 0.5 + (v - 0.5) * k
			st.set_uv(Vector2(1.0 - u if mirrored else u, v))
			st.set_normal(Vector3(maxf(p.x, 0.2), p.y, p.z).normalized())
			st.add_vertex(p)
	for j in GRID:
		for i in GRID:
			var a := j * (GRID + 1) + i
			var b := a + 1
			var c := a + GRID + 1
			var d := c + 1
			for idx in [a, b, c, b, d, c]:
				st.add_index(idx)
	var mesh := st.commit()
	_meshes[key] = mesh
	return mesh
