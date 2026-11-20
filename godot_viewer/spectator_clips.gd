extends RefCounted
## Spectator clips: short moves out of a seat's neutral pose into an action
## (spectator_poses.gd: overhead, pray, point) and back, recorded once from the
## spring body (point_body.gd, as the gyoji stands: each point pulled toward the
## pose by a capped spring, so the arms lag, overshoot a little and settle) and
## played back by every spectator from their own start time. The crowd's
## cheer is the "overhead" clip; the rest are there for later cues.
##
## spectator_bake.tscn records them (record_all()) into CLIPS_PATH and shows them
## looping; the crowd only reads that file (load_all()). Each clip comes in
## VARIANTS (spring strength, hold), so a cheering crowd doesn't move in lockstep.
##
## A clip: {"seat", "action", "from" (the seat's neutral pose), "to" (the action
## pose), "len" (s), "p": [PackedVector3Array per frame], "look": [Vector3 per
## frame], "k": [0 .. 1 per frame, how far from "from" toward "to" the arms
## are]}, frames FPS apart, in the spectator's frame (spectator_poses.gd).
## Playing a clip from another pose of the same seat (a spectator sitting in
## "kneel_pray" cheering) adds that pose's difference from "from", faded out as
## the arms get to the action (k) and back in as they return: pose(), below.

const PointBody = preload("res://point_body.gd")
const Spectator = preload("res://spectator.gd")
const SpectatorPoses = preload("res://spectator_poses.gd")
const Rig = preload("res://announcer_rig.gd")

const CLIPS_PATH := "res://spectator_clips.json"
const FPS := 30.0
const ACTIONS := ["overhead", "pray", "point"]
## per variant: the spring's strength (of point_body STAND), how long (s) the
## action pose is the target, then the neutral one until the clip ends
const VARIANTS := [{"spring": 1.0, "hold": 0.45}, {"spring": 1.35, "hold": 0.35}, {"spring": 0.75, "hold": 0.6}]
const SETTLE := 0.8           # s recorded after the target goes back to neutral
const LOOK_RATE := 6.0        # 1/s the head turns toward the pose's look (announcer.gd's)
const ARMS := [Rig.ELB_L, Rig.HAND_L, Rig.ELB_R, Rig.HAND_R]

static var _clips := {}       # name -> clip, once loaded


static func clip_name(seat: String, action: String, variant: int) -> String:
	return "%s_%s_%d" % [seat, action, variant]


## Record one clip with the spring body.
static func record(seat: String, action: String, variant: int) -> Dictionary:
	var by_seat := SpectatorPoses.by_seat()
	var from_name: String = by_seat[seat]["neutral"]
	var to_name: String = by_seat[seat][action]
	var from: Dictionary = Spectator.poses()[from_name]
	var to: Dictionary = Spectator.poses()[to_name]
	var spec: Dictionary = VARIANTS[variant]
	var body := PointBody.new()
	body.reset(from["p"])
	var hold: float = spec["hold"]
	var length := hold + SETTLE
	var frames: Array = []
	var looks: Array = []
	var ks: Array = []
	var look := _look_of(from, from["p"])
	var t := 0.0
	var next_frame := 0.0
	while next_frame <= length + 1e-6:
		if t >= next_frame - 1e-6:
			frames.append(body.x.slice(0, PointBody.N_BODY))
			looks.append(look)
			ks.append(_progress(body.x, from["p"], to["p"]))
			next_frame += 1.0 / FPS
		var target: Dictionary = to if t < hold else from
		var acc := body.gravity_acc()
		body.drive_stand(target["p"], acc, spec["spring"])
		body.integrate(acc, range(PointBody.N_BODY))
		for _k in PointBody.ITERATIONS:
			body.solve_links()
		body.finish(range(PointBody.N_BODY))
		t += PointBody.H
		var want := _look_of(target, body.x)
		look = look.slerp(want, 1.0 - exp(-LOOK_RATE * PointBody.H)).normalized()
	return {"seat": seat, "action": action, "variant": variant, "from": from_name, "to": to_name,
		"len": (frames.size() - 1) / FPS, "p": frames, "look": looks, "k": ks}


## Every clip: each seat, action and variant.
static func record_all() -> Dictionary:
	var out := {}
	for seat in SpectatorPoses.by_seat():
		for action in ACTIONS:
			if not SpectatorPoses.by_seat()[seat].has(action):
				continue
			for v in VARIANTS.size():
				out[clip_name(seat, action, v)] = record(seat, action, v)
	return out


## Where a pose's head looks (its "look", else ahead with the torso), as a unit vector.
static func _look_of(pose: Dictionary, p: PackedVector3Array) -> Vector3:
	if pose["look"] != null and (pose["look"] as Vector3).length() > 1e-3:
		return (pose["look"] as Vector3).normalized()
	return Rig.torso_frame(p).basis.z


## How far the arms in `p` have gone from `a` toward `b`, 0 .. 1.
static func _progress(p: PackedVector3Array, a: PackedVector3Array, b: PackedVector3Array) -> float:
	var num := 0.0
	var den := 0.0
	for i in ARMS:
		var d := b[i] - a[i]
		num += (p[i] - a[i]).dot(d)
		den += d.length_squared()
	return clampf(num / den, 0.0, 1.0) if den > 1e-8 else 0.0


# ---------------------------------------------------------------------- file

static func save(clips: Dictionary, path := CLIPS_PATH) -> void:
	var out := {"fps": FPS, "clips": {}}
	for n in clips:
		var c: Dictionary = clips[n]
		var flat: Array = []
		for p in c["p"]:
			for q in p:
				flat.append_array([snappedf(q.x, 0.0001), snappedf(q.y, 0.0001), snappedf(q.z, 0.0001)])
		var looks: Array = []
		for q in c["look"]:
			looks.append_array([snappedf(q.x, 0.001), snappedf(q.y, 0.001), snappedf(q.z, 0.001)])
		out["clips"][n] = {"seat": c["seat"], "action": c["action"], "variant": c["variant"], "from": c["from"],
			"to": c["to"], "len": c["len"], "p": flat, "look": looks,
			"k": (c["k"] as Array).map(func(k): return snappedf(k, 0.001))}
	var f := FileAccess.open(path, FileAccess.WRITE)
	f.store_string(JSON.stringify(out))
	f.close()
	_clips = clips


## Every clip, read from CLIPS_PATH once (empty when it's missing: run spectator_bake.tscn).
static func load_all() -> Dictionary:
	if not _clips.is_empty() or not FileAccess.file_exists(CLIPS_PATH):
		return _clips
	var d = JSON.parse_string(FileAccess.get_file_as_string(CLIPS_PATH))
	if not d is Dictionary:
		push_error("spectator clips: can't read " + CLIPS_PATH)
		return _clips
	for n in d["clips"]:
		var c: Dictionary = d["clips"][n]
		var flat: Array = c["p"]
		var frames: Array = []
		var per := PointBody.N_BODY * 3
		for f in flat.size() / per:
			var p := PackedVector3Array()
			p.resize(PointBody.N_BODY)
			for i in PointBody.N_BODY:
				var o := f * per + i * 3
				p[i] = Vector3(flat[o], flat[o + 1], flat[o + 2])
			frames.append(p)
		var looks: Array = []
		var lf: Array = c["look"]
		for f in lf.size() / 3:
			looks.append(Vector3(lf[f * 3], lf[f * 3 + 1], lf[f * 3 + 2]))
		_clips[n] = {"seat": c["seat"], "action": c["action"], "variant": int(c["variant"]), "from": c["from"],
			"to": c["to"], "len": float(c["len"]), "p": frames, "look": looks, "k": c["k"]}
	return _clips


## The clips for `seat` and `action`, one per variant (empty: none recorded).
static func variants(seat: String, action: String) -> Array:
	var out: Array = []
	for v in VARIANTS.size():
		var c = load_all().get(clip_name(seat, action, v))
		if c != null:
			out.append(c)
	return out


# ---------------------------------------------------------------------- playing

## Clip `c` at `tau` s, played from the seat pose `base` (a pose name of the
## same seat; "" or c's own "from": as recorded): {"p", "look"}. Outside the
## clip, its first or last frame.
static func pose(c: Dictionary, tau: float, base := "") -> Dictionary:
	var frames: Array = c["p"]
	var f := clampf(tau * FPS, 0.0, frames.size() - 1.0)
	var i0 := int(floor(f))
	var i1 := mini(i0 + 1, frames.size() - 1)
	var a := f - i0
	var p0: PackedVector3Array = frames[i0]
	var p1: PackedVector3Array = frames[i1]
	var p := PackedVector3Array()
	p.resize(p0.size())
	for i in p0.size():
		p[i] = p0[i].lerp(p1[i], a)
	var look: Vector3 = (c["look"][i0] as Vector3).slerp(c["look"][i1], a)
	if base != "" and base != c["from"]:
		var k := lerpf(float(c["k"][i0]), float(c["k"][i1]), a)
		var bp: Dictionary = Spectator.poses()[base]
		var fp: PackedVector3Array = Spectator.poses()[c["from"]]["p"]
		var keep := 1.0 - k
		for i in p.size():
			p[i] += ((bp["p"] as PackedVector3Array)[i] - fp[i]) * keep
		look = look.slerp(_look_of(bp, bp["p"]), keep)
	return {"p": p, "look": look}


# ---------------------------------------------------------------------- bone texture

## The crowd draws spectators as MultiMeshes posed in the vertex shader
## (crowd.gdshaderinc, spectator_instances.gd) from one texture: a row per clip
## played from a still pose (row()), every frame's bone skinning matrices
## (pose x inverse rest, the rest being the seat's mesh, Spectator.crowd_mesh)
## along it. Rows are added as cues need them; bone_image() is the texture's data.
## A still spectator plays a row from far ahead of its start: frame 0, the pose.

const BONES := 17                       # Spectator.PARTS
static var _rows := {}                  # key -> row index
static var _row_data: Array = []        # per row: Array of frames, each Array of BONES Transform3D (skinning)
static var _rests := {}                 # seat neutral pose -> [rest^-1 per bone]


static func _rest_inv(seat_pose: String) -> Array:
	if not _rests.has(seat_pose):
		var e := Spectator.blended(seat_pose)
		_rests[seat_pose] = Spectator.part_xforms(e["p"], e["look"]).map(func(x): return (x as Transform3D).affine_inverse())
	return _rests[seat_pose]


## The row for clip `c` played from still pose `base` ("" : c's own "from").
static func row(c: Dictionary, base := "") -> int:
	if base == "":
		base = c["from"]
	var key := "%s__%s_%d" % [base, c["to"], int(c["variant"])]
	if _rows.has(key):
		return _rows[key]
	var inv := _rest_inv(c["from"])
	var frames: Array = []
	for f in (c["p"] as Array).size():
		var e := pose(c, f / FPS, base)
		var xfs := Spectator.part_xforms(e["p"], e["look"])
		var mats: Array = []
		for b in BONES:
			mats.append((xfs[b] as Transform3D) * (inv[b] as Transform3D))
		frames.append(mats)
	_rows[key] = _row_data.size()
	_row_data.append(frames)
	return _rows[key]


## A row for still pose `base` alone (one frame), e.g. the shimpan's.
static func still_row(base: String, seat_pose: String) -> int:
	var key := "%s__still" % base
	if _rows.has(key):
		return _rows[key]
	var inv := _rest_inv(seat_pose)
	var e := Spectator.blended(base)
	var xfs := Spectator.part_xforms(e["p"], e["look"])
	var mats: Array = []
	for b in BONES:
		mats.append((xfs[b] as Transform3D) * (inv[b] as Transform3D))
	_rows[key] = _row_data.size()
	_row_data.append([mats])
	return _rows[key]


## The bone data as an image (RGBA float, each matrix three texels: its
## rows, frames along x, rows down y) and per row its frame count, for
## crowd.gdshaderinc. Built fresh each call (the caller keeps the texture).
static func bone_image() -> Dictionary:
	var most := 1
	for frames in _row_data:
		most = maxi(most, frames.size())
	var w := most * BONES * 3
	var h := maxi(_row_data.size(), 1)
	var data := PackedFloat32Array()
	data.resize(w * h * 4)
	for r in _row_data.size():
		var frames: Array = _row_data[r]
		for f in frames.size():
			for b in BONES:
				var m: Transform3D = frames[f][b]
				var o := (r * w + (f * BONES + b) * 3) * 4
				for k in 3:
					data[o + k * 4] = m.basis.x[k]
					data[o + k * 4 + 1] = m.basis.y[k]
					data[o + k * 4 + 2] = m.basis.z[k]
					data[o + k * 4 + 3] = m.origin[k]
	var counts := PackedFloat32Array()
	counts.resize(256)
	for r in mini(_row_data.size(), 256):
		counts[r] = (_row_data[r] as Array).size()
	return {"image": Image.create_from_data(w, h, false, Image.FORMAT_RGBAF, data.to_byte_array()), "frames": counts,
		"rows": _row_data.size()}


## Bone `b`'s pose (the spectator's frame) on row `r` at `tau` s into it.
static func bone_pose(r: int, b: int, tau: float, seat_pose: String) -> Transform3D:
	var frames: Array = _row_data[r]
	var f := clampf(tau * FPS, 0.0, frames.size() - 1.0)
	var i0 := int(floor(f))
	var i1 := mini(i0 + 1, frames.size() - 1)
	var m: Transform3D = (frames[i0][b] as Transform3D).interpolate_with(frames[i1][b], f - i0)
	return m * (_rest_inv(seat_pose)[b] as Transform3D).affine_inverse()
