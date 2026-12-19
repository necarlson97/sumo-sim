extends RefCounted
## The drawn (ukiyo-e) faces on face.gd's patches, every scene's default (with brows, no nose; `--faces=NAME` another). The features come from
## assets/ukiyoe_face/ (scripts/ukiyoe_face3d.py: the Drive `eyes`, `mouths` and `eyebrows` drawings put in the 3D
## art's face frame), drawn by face_ukiyoe.gdshader. A feature not drawn falls back to the 3D art.
##
## Pupils look: each frame the pupil moves toward where the face's `look_target` (the other wrestler's head) lies,
## as far as its room in the white allows (LOOK_YAW / LOOK_PITCH take it to the room's edge), with small fixed
## jumps (JITTER every ~0.6 s, from the replay clock, so scrubbing holds). No target: ahead, jumps only.
##
## Brows: one more layer per side, the `eyebrows` drawing for the wrestler's build turned, bent and raised in the
## shader. Their rest is the portraits' (ukiyoe_faces.brow_look: the eyes' style, the personality, a little of their
## own, exported per wrestler), and the bout moves them (`tracks`, worked out once per replay from the face log):
##   effort (pushing)          knit: lowered, inner ends down          KNIT
##   off balance / at the edge alarm: up, inner ends up, arched        ALARM
##   worn out (stamina)        worry: inner ends drift up              WORRY
##   hit / wincing, per side   a hard scowl, decaying                  HIT
##   striking                  a quick knit                            STRIKE
##   after the result          won: up and relaxed; lost: sagging      WON / LOST
## Each row adds (raise in eye widths, tilt degrees with the inner end up, arch) times its level 0..1.

const DIR := "../assets/ukiyoe_face"
const LOOK_YAW := deg_to_rad(40.0)      # the target this far to a side takes the pupil to its room's edge
const LOOK_PITCH := deg_to_rad(28.0)
const JITTER := 0.12                    # the fixed jumps, as a share of the way to the edge
const JUMP_GAP := 0.6                   # s between them (~ a person's fixations)
const BROW_LEN := 0.9                   # a brow's drawing scaled to this many eye widths long (sets its thickness)
const BROW_KEEP := 0.3                  # ... this share of it from the inner end drawn as is,
const BROW_RUN := 1.25                  # ... the rest stretched outward to make it this many eye widths long
# what moves the brows: (raise, tilt deg, arch) at full level
const KNIT := Vector3(-0.05, -10.0, -0.02)
const ALARM := Vector3(0.11, 14.0, 0.04)
const WORRY := Vector3(0.03, 10.0, 0.0)
const HIT := Vector3(-0.07, -16.0, 0.0)
const STRIKE := Vector3(-0.03, -8.0, 0.0)
const WON := Vector3(0.08, 4.0, 0.04)
const LOST := Vector3(0.03, 15.0, -0.02)
const HIT_DECAY := 0.5                  # s
const STRIKE_DECAY := 0.35
const SMOOTH := 0.18                    # s, the levels' easing
const OUTCOME_RISE := 0.6               # s
const TILT_MAX := 28.0
const BROW_GAP := 12.0                  # frame px a brow keeps over the top of its eye (brow_clear)
const TOP_STEP := 6.0                   # faces.json eyes' "top": a sample every this many frame px

const SCALE := 1.3                      # the drawn features this much bigger than the 3D art, about the frame's centre

## The faces shown, in the order the replay viewer's Y cycles them (`--faces=NAME` starts on one):
## 0 the 3D art (cartoon), 1 drawn with brows and a nose, 2 drawn with brows (the default), 3 drawn eyes and mouth alone.
const MODES := ["cartoon", "ukiyoe", "ukiyoe-brows", "ukiyoe-plain"]
const DEFAULT_MODE := 2
const MODE_LABELS := ["cartoon", "ukiyo-e", "ukiyo-e, no nose", "ukiyo-e, plain"]

static var mode := _start_mode()
static var on := mode > 0               # drawn features at all
static var scale := _arg_float("--face-scale=", SCALE)
static var brow_run := _arg_float("--brow-run=", BROW_RUN)
static var _shader: Shader = null
static var _meta := {}
static var _tex := {}
static var _tops := {}


static func _start_mode() -> int:
	for a in OS.get_cmdline_user_args():
		if a.begins_with("--faces="):
			var m := MODES.find(a.trim_prefix("--faces="))
			return m if m >= 0 else DEFAULT_MODE
	return DEFAULT_MODE


static func set_mode(m: int) -> void:
	mode = posmod(m, MODES.size())
	on = mode > 0


static func brows() -> bool:
	return mode == 1 or mode == 2


static func nose() -> bool:
	return mode == 1


static func shader() -> Shader:
	if _shader == null:
		_shader = load("res://face_ukiyoe.gdshader")
	return _shader


static func _arg_float(prefix: String, fallback: float) -> float:
	for a in OS.get_cmdline_user_args():
		if a.begins_with(prefix):
			return a.trim_prefix(prefix).to_float()
	return fallback


static func meta() -> Dictionary:
	if _meta.is_empty():
		var path := ProjectSettings.globalize_path("res://").path_join(DIR + "/faces.json").simplify_path()
		var f := FileAccess.open(path, FileAccess.READ)
		_meta = JSON.parse_string(f.get_as_text()) if f else {"eyes": {}, "mouths": [], "brows": {}, "wrestlers": {}}
		if f == null:
			push_warning("no drawn faces: run scripts\\ukiyoe_face3d.py (" + path + ")")
	return _meta


## The drawn texture for kind/art, or null.
static func texture(kind: String, art: String) -> Texture2D:
	# the talking shapes (face.gd mouth_spans, "rhubarb/ai") are drawn beside the rest (mouths/ai.png)
	var key := kind + "/" + art.trim_prefix("rhubarb/").replace(" ", "_").to_lower()
	if not _tex.has(key):
		var path := ProjectSettings.globalize_path("res://").path_join("%s/%s.png" % [DIR, key]).simplify_path()
		var img: Image = Image.load_from_file(path) if FileAccess.file_exists(path) else null
		if img != null:
			img.generate_mipmaps()
		_tex[key] = ImageTexture.create_from_image(img) if img else null
	return _tex[key]


static func eye_info(art: String) -> Dictionary:
	return meta()["eyes"].get(art.replace(" ", "_").to_lower(), {})


## The pupil's centre (frame px) for an eye whose drawn centre is c, looking `look` (x toward the image's right,
## y down; length 1 at the room's edge), held in its room (`ring`: the room's outline, frame px).
static func pupil_at(c: Vector2, ring: Array, look: Vector2) -> Vector2:
	var m := look.length()
	if m < 1e-4 or ring.is_empty():
		return c
	var d := look / m
	var reach := 0.0
	for p in ring:
		reach = maxf(reach, (Vector2(p[0], p[1]) - c).dot(d))
	return c + d * minf(m, 1.0) * reach


## Where `face` (a face.gd node: +x ahead, +y up, -z the wrestler's left) sees `target`, as a look for pupil_at
## (image x toward the wrestler's left, y down), plus the fixed jumps for clock t (seeded per face).
static func look(face: Node3D, target: Node3D, t: float, seed: int) -> Vector2:
	var out := Vector2.ZERO
	if target != null and is_instance_valid(target) and target.is_inside_tree():
		var v := face.global_transform.affine_inverse() * target.global_position
		if v.x > 0.0:
			var yaw := atan2(-v.z, v.x)
			var pitch := atan2(v.y, Vector2(v.x, v.z).length())
			out = Vector2(yaw / LOOK_YAW, -pitch / LOOK_PITCH)
			if out.length() > 1.0:
				out = out.normalized()
	var k := int(floor(t / JUMP_GAP + float(seed % 97) / 97.0))
	var h := hash(Vector2i(k, seed))
	out += Vector2(float(h & 1023) / 1023.0 - 0.5, float((h >> 10) & 1023) / 1023.0 - 0.5) * 2.0 * JITTER
	return out


## A wrestler's front nose's texture (their own set's, else their build's), or null.
static func nose_for(name: String) -> Texture2D:
	var w: Dictionary = meta()["wrestlers"].get(name, {})
	return texture("noses", str(w.get("nose", "md_fr")))


## How much further up (frame px) a brow of `build` posed (lift px, tilt rad, arch) must go to stay BROW_GAP over the
## top of the eye `eye` (the resting style: a blink or wince doesn't move it): the eyes sit at different heights in the
## frame (glare's lid rises ~130 px over beady's) and the brows are placed for beady's. Inverts the shader's mode 2 on
## the brow's underside (faces.json brows' "bottom", eyes' "top", from ukiyoe_face3d.py). 0 when it clears.
static func brow_clear(build: String, eye: String, lift: float, tilt: float, arch: float) -> float:
	var m := meta()
	var b: Dictionary = m["brows"].get(build, {})
	var top := _eye_top(eye.replace(" ", "_").to_lower())
	if not b.has("bottom") or top.is_empty():
		return 0.0
	var place: Dictionary = m["brow_place"]
	var pl := Vector2(place["inner"][0], place["inner"][1])
	var inner := Vector2(b["inner"][0], b["inner"][1])
	var half := float(b["length"]) / 2.0
	var sc := BROW_LEN * float(place["eye_w"]) / float(b["length"])
	var ks := brow_keep_stretch()
	var ct := cos(tilt)
	var st := sin(tilt)
	var need := 0.0
	for s in b["bottom"]:
		var q := Vector2(s[0], s[1]) - inner
		var u := clampf((-q.x - half) / half, -1.0, 1.0)
		q.y -= arch * half * (1.0 - u * u)
		q *= sc
		if -q.x > ks.x:
			q.x = -(ks.x + (-q.x - ks.x) * ks.y)
		var p := pl + Vector2(ct * q.x + st * q.y, -st * q.x + ct * q.y) - Vector2(0.0, lift)
		var k := int(round(p.x / TOP_STEP))
		if top.has(k):
			need = maxf(need, p.y + BROW_GAP - float(top[k]))
	return need


## The brows' (keep, stretch): frame px from the inner end drawn as is, and how much the rest is stretched to run
## brow_run eye widths (shader brow_keep / brow_stretch).
static func brow_keep_stretch() -> Vector2:
	var eye_w := float(meta()["brow_place"]["eye_w"])
	var keep := BROW_KEEP * BROW_LEN * eye_w
	return Vector2(keep, maxf(brow_run * eye_w - keep, 1.0) / (BROW_LEN * eye_w - keep))


## An eye style's top edge, frame x / TOP_STEP -> y (cached).
static func _eye_top(eye: String) -> Dictionary:
	if not _tops.has(eye):
		var d := {}
		for xy in meta()["eyes"].get(eye, {}).get("top", []):
			d[int(round(float(xy[0]) / TOP_STEP))] = float(xy[1])
		_tops[eye] = d
	return _tops[eye]


## A wrestler's brow: {build, rest: Vector4(raise, tilt, arch, cock)}, {} without a drawn brow.
static func brow_for(name: String) -> Dictionary:
	var m := meta()
	var w: Dictionary = m["wrestlers"].get(name, {})
	var build := str(w.get("build", "median"))
	if not m["brows"].has(build):
		return {}
	var b: Array = w.get("brow", [0.0, 0.0, 0.0, 0.0])
	return {"build": build, "rest": Vector4(b[0], b[1], b[2], b[3])}


## Per frame and side ("r": the wrestler's right, the image-left brow; "l"), the brows' (raise, tilt, arch) offsets
## from the face log `info` (a replay "faces" entry) and the result (outcome +1 won, -1 lost, 0 neither, from t_end).
static func tracks(info: Dictionary, dt: float, n: int, outcome: int, t_end: float) -> Dictionary:
	var eff: Array = info.get("effort", [])
	var bal: Array = info.get("balance", [])
	var ring: Array = info.get("ring", [])
	var st: Array = info.get("stamina", [])
	var knit := PackedFloat32Array()
	var alarm := PackedFloat32Array()
	var worry := PackedFloat32Array()
	knit.resize(n)
	alarm.resize(n)
	worry.resize(n)
	var a := 1.0 - exp(-dt / SMOOTH)
	var lk := 0.0
	var la := 0.0
	var lw := 0.0
	for i in n:
		var e := float(eff[i]) if i < eff.size() and eff[i] != null else 0.0
		var k := clampf((e - 0.25) / 0.5, 0.0, 1.0)
		var al := 0.0
		if i < bal.size() and bal[i] is Array and bal[i].size() >= 7:
			var b: Array = bal[i]
			var d := Vector2(b[2], b[3]).distance_to(Vector2(b[4], b[5])) if float(b[6]) > 0.5 else 0.6
			al = clampf((d - 0.15) / 0.25, 0.0, 1.0)
		if i < ring.size() and ring[i] is Array and ring[i].size() >= 2:
			var r := Vector2(ring[i][0], ring[i][1]).length()
			al = maxf(al, 0.6 * clampf((r - 1.6) / 0.6, 0.0, 1.0))
		var s := float(st[i]) if i < st.size() else 1.0
		var w := clampf((0.45 - s) / 0.35, 0.0, 1.0)
		lk += (k - lk) * a
		la += (al - la) * a
		lw += (w - lw) * a
		knit[i] = lk
		alarm[i] = la
		worry[i] = lw
	var out := {}
	for side in ["r", "l"]:
		var raise := PackedFloat32Array()
		var tilt := PackedFloat32Array()
		var arch := PackedFloat32Array()
		raise.resize(n)
		tilt.resize(n)
		arch.resize(n)
		for i in n:
			var t := i * dt
			var hit := 0.0
			for h in info.get("hits", []):
				if str(h[1]) == side and t >= float(h[0]):
					hit = maxf(hit, exp(-(t - float(h[0])) / HIT_DECAY))
			for wc in info.get("winces", []):
				if str(wc[2]) == side and t >= float(wc[0]):
					hit = maxf(hit, 1.0 if t <= float(wc[1]) else exp(-(t - float(wc[1])) / HIT_DECAY))
			var strike := 0.0
			for s in info.get("strikes", []):
				if t >= float(s):
					strike = maxf(strike, exp(-(t - float(s)) / STRIKE_DECAY))
			var v := KNIT * knit[i] + ALARM * alarm[i] + WORRY * worry[i] + HIT * hit + STRIKE * strike
			if outcome != 0 and t >= t_end:
				v += (WON if outcome > 0 else LOST) * clampf((t - t_end) / OUTCOME_RISE, 0.0, 1.0)
			raise[i] = v.x
			tilt[i] = v.y
			arch[i] = v.z
		out[side] = [raise, tilt, arch]
	return out
