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


# ---------------------------------------------------------------------- skinned playback

static var _library: AnimationLibrary = null
static var _anim_names := {}  # [clip name, base] -> animation name


## The AnimationLibrary every spectator's player shares (animations added to it
## as needed by animation()).
static func library() -> AnimationLibrary:
	if _library == null:
		_library = AnimationLibrary.new()
	return _library


## Clip `c` played from `base` (pose()) as an animation of the rig's bones
## (Spectator.rig_mesh / skeleton), in library(): its name there. Built once.
static func animation(c: Dictionary, base: String) -> String:
	var key := "%s__%s_%d" % [base, c["to"], int(c["variant"])]
	if library().has_animation(key):
		return key
	var anim := Animation.new()
	var frames: int = (c["p"] as Array).size()
	anim.length = (frames - 1) / FPS
	var bones := 0
	var tracks: Array = []
	for f in frames:
		var e := pose(c, f / FPS, base)
		var xfs := Spectator.part_xforms(e["p"], e["look"])
		if tracks.is_empty():
			bones = xfs.size()
			for b in bones:
				var tp := anim.add_track(Animation.TYPE_POSITION_3D)
				anim.track_set_path(tp, "Skel:b%d" % b)
				var tr := anim.add_track(Animation.TYPE_ROTATION_3D)
				anim.track_set_path(tr, "Skel:b%d" % b)
				tracks.append([tp, tr])
		for b in bones:
			var xf: Transform3D = xfs[b]
			anim.position_track_insert_key(tracks[b][0], f / FPS, xf.origin)
			anim.rotation_track_insert_key(tracks[b][1], f / FPS, xf.basis.get_rotation_quaternion())
	library().add_animation(key, anim)
	return key


## Give MeshInstance3D `mi` (a spectator) a skeleton and an AnimationPlayer
## (manual: it moves only when seek()ed) for show_clip(). Returns the player.
static func attach_player(mi: MeshInstance3D) -> AnimationPlayer:
	mi.add_child(Spectator.skeleton())
	var ap := AnimationPlayer.new()
	ap.name = "Clips"
	ap.callback_mode_process = AnimationMixer.ANIMATION_CALLBACK_MODE_PROCESS_MANUAL
	ap.add_animation_library("", library())
	mi.add_child(ap)
	return ap


## `mi` showing clip `c` at `tau` s, from seat pose `base` (attach_player()'s
## player `ap`). start_clip() once, then seek() each frame, is the cheap way.
static func show_clip(mi: MeshInstance3D, ap: AnimationPlayer, c: Dictionary, base: String, tau: float) -> void:
	start_clip(mi, ap, c, base)
	ap.seek(clampf(tau, 0.0, float(c["len"])), true)


## `mi` onto its seat's skinned mesh, playing clip `c` (from `base`) in `ap`.
static func start_clip(mi: MeshInstance3D, ap: AnimationPlayer, c: Dictionary, base: String) -> void:
	var rig := Spectator.rig_mesh(c["from"], mi)
	if mi.mesh != rig["mesh"]:
		mi.mesh = rig["mesh"]
		mi.skin = rig["skin"]
		mi.skeleton = NodePath("Skel")
	var name := animation(c, base)
	if ap.assigned_animation != name:
		ap.play(name)


## `mi` back to its still pose `pose` (the shared baked mesh, no skin); the
## skeleton is set to it too, so anything riding a bone (a face) stays put.
static func show_still(mi: MeshInstance3D, pose: String, host: Node, force := false) -> void:
	var m := Spectator.bake(pose, host)
	if mi.mesh == m and not force:
		return
	mi.mesh = m
	mi.skin = null
	mi.skeleton = NodePath()
	var sk := mi.get_node_or_null("Skel") as Skeleton3D
	if sk:
		var e := Spectator.blended(pose)
		var xfs := Spectator.part_xforms(e["p"], e["look"])
		for b in xfs.size():
			sk.set_bone_pose_position(b, (xfs[b] as Transform3D).origin)
			sk.set_bone_pose_rotation(b, (xfs[b] as Transform3D).basis.get_rotation_quaternion())
