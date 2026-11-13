extends Node3D
## One wrestler's cartoon face: a slightly bent patch just in front of the head,
## carrying three layers drawn from ../assets: the mouth and the two eyes.
##
## The art is 720x720 and every piece shares the same face frame. Eye images
## hold only the image-left eye, which sits on the wrestler's RIGHT side (we
## look at them face on); the wrestler's left eye is the same image mirrored.
##
## Expressions follow the replay clock, so pause / step / restart all work:
##   eyes   stamina < 5%  -> both closed
##          blinking      -> both closed (every 2-6 s, like a person)
##          just hit      -> the eye on the hit side of the body closed (0.5 s)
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

const HIT_TIME := 0.5
const STRIKE_TIME := 0.3
const BLINK_TIME := 0.15
const BLINK_GAP := Vector2(2.0, 6.0)     # s between blinks (~15 a minute)
const WAVY_BELOW := 0.10
const CLOSED_BELOW := 0.05
const DEFAULT_FACE := ["beady", "flat"]
const FALLBACK := {"eyes": "beady", "mouths": "flat"}   # for art that isn't drawn yet

# patch shape, in head radii: half-width, how far in front of the head it floats,
# and how much it bends toward the head (0 flat card, 1 painted onto the sphere)
const HALF_SIZE := 0.7
const GAP := 1.03
const BEND := 0.8
const LAYER_STEP := 0.006
const GRID := 12

static var _textures := {}
static var _meshes := {}

var eyes_rest: String
var mouth_rest: String
var dt := 0.02
var stamina := PackedFloat32Array()
var hit_t := PackedFloat32Array()
var hit_side: Array = []
var strike_t := PackedFloat32Array()
var blink_t := PackedFloat32Array()
var mouth_spans: Array = []
var mouth_override := ""
var eyes_override := ""

var _eye_r: MeshInstance3D   # image as drawn
var _eye_l: MeshInstance3D   # mirrored
var _mouth: MeshInstance3D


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
	_mouth = _layer(0, false)
	_eye_r = _layer(1, false)
	_eye_l = _layer(1, true)
	update(0.0)


func update(t: float) -> void:
	var st := 1.0
	if not stamina.is_empty():
		st = stamina[clampi(int(round(t / dt)), 0, stamina.size() - 1)]
	var hi := _last(hit_t, t)
	var hit_on := hi >= 0 and t - hit_t[hi] < HIT_TIME
	var si := _last(strike_t, t)
	var strike_on := si >= 0 and t - strike_t[si] < STRIKE_TIME
	var bi := _last(blink_t, t)
	var blinking := bi >= 0 and t - blink_t[bi] < BLINK_TIME

	var eye_l := eyes_override if eyes_override != "" else eyes_rest
	var eye_r := eye_l
	if st < CLOSED_BELOW or blinking:
		eye_l = "closed"
		eye_r = "closed"
	elif hit_on:
		if hit_side[hi] == "l":
			eye_l = "closed"
		else:
			eye_r = "closed"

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


## Index of the last time <= t in a sorted array, or -1.
func _last(times: PackedFloat32Array, t: float) -> int:
	return times.bsearch(t, false) - 1


func _show(mi: MeshInstance3D, kind: String, art: String) -> void:
	if mi.get_meta("art", "") == art:
		return
	mi.set_meta("art", art)
	var tex := _texture(kind, art)
	if tex == null:
		tex = _texture(kind, FALLBACK[kind])
	(mi.material_override as StandardMaterial3D).albedo_texture = tex


func _layer(depth: int, mirrored: bool) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	mi.mesh = _mesh(depth, mirrored)
	var m := StandardMaterial3D.new()
	m.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	m.cull_mode = BaseMaterial3D.CULL_DISABLED
	m.texture_filter = BaseMaterial3D.TEXTURE_FILTER_LINEAR_WITH_MIPMAPS_ANISOTROPIC
	m.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED   # flat ink, like the UI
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
## forward; up is +y and the wrestler's left is -z). Image left -> wrestler's right.
static func _mesh(depth: int, mirrored: bool) -> ArrayMesh:
	var key := "%d_%s" % [depth, mirrored]
	if _meshes.has(key):
		return _meshes[key]
	var r := GAP + depth * LAYER_STEP
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	for j in GRID + 1:
		for i in GRID + 1:
			var u := float(i) / GRID
			var v := float(j) / GRID
			var side := (u - 0.5) * 2.0 * HALF_SIZE      # + = toward the wrestler's left
			var up := (0.5 - v) * 2.0 * HALF_SIZE
			var on_sphere := sqrt(maxf(r * r - side * side - up * up, 0.0))
			var p := Vector3(lerpf(r, on_sphere, BEND), up, -side)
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
