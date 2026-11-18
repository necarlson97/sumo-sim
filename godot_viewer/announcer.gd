extends Node3D
## The announcer: the gyoji's body (announcer_figure.gd draws it: pink skin,
## off-white robe, the gyoji's face) as a point-mass active ragdoll like
## gyoji.gd's. Each point is pulled toward its place in the current pose
## (announcer_poses.gd) by a spring capped at a maximum acceleration, then the
## links (announcer_rig.gd) are put back to their rest lengths, so moving
## between poses lags, overshoots a little and settles. The feet stay on the
## ground (y = 0 in this node's frame).
##
## Everything follows a clock the host sets with `advance(t)` (the
## announcer director's show time), so pausing and scrubbing work: going back,
## or jumping far ahead, restarts the simulation SETTLE before t from the pose
## held then (the springs settle well inside that).
##
## Poses: each script line (the timeline's "line" events) changes to another
## pose tagged "idle" (seeded, never the same twice running), unless the line
## names one with [pose:]; [pose: NAME, S] holds NAME for S s and then picks
## an idle one again (if nothing else changed the pose meanwhile).
##
## On top: blinks (face.gd, seeded), breathing (the belly and chest swell),
## a slow weight shift, the head turning toward `look_at_world` (null: with
## the torso; `look_point` turns the announcer's own look_* markers into such
## points), and the mouth shape the host sets in `mouth` (an art name in
## assets/mouths/rhubarb/).
##
## This node's transform places the announcer; a scaled node makes a giant
## (the desktop dohyo scene), the simulation runs in local metres either way.

const Rig = preload("res://announcer_rig.gd")
const PosesData = preload("res://announcer_poses.gd")
const Figure = preload("res://announcer_figure.gd")

const H := 1.0 / 120.0                 # s per simulation step
const ITERATIONS := 6                  # link passes per step
const SETTLE := 3.0                    # s simulated before t after a jump
const SPRING := 140.0                  # 1/s^2 toward the pose (gyoji.gd STAND)
const DAMP := 14.0                     # 1/s
const CAP := {"torso": 22.0, "limb": 30.0, "hand": 45.0}   # m/s^2 at most
const FRICTION := 0.3                  # share of a grounded point's sliding undone per step
const BREATH_RATE := 14.0              # breaths a minute
const BREATH_SWELL := 0.05             # belly / chest scale at full breath
const SWAY := 0.012                    # m the hips shift side to side ...
const SWAY_PERIOD := 6.5               # ... over this many seconds
const LOOK_RATE := 6.0                 # 1/s the head turns toward its target
const LOOK_YAW := 75.0                 # degrees the head turns from the torso at most
const LOOK_PITCH := 40.0
const JUMP := 0.5                      # s: a clock step bigger than this snaps the head
## Look markers riding with the announcer (its frame: +X its left, +Z forward),
## for [look: up] and so on: small glances that need no scene marker. Left and
## right are the announcer's own, as in the pose names. Angles from the head
## (at about 1.55 m): up / down go as far as the head tilts (LOOK_PITCH), left /
## right about 45 degrees, the diagonals about 35 each way.
const LOOK_MARKERS := {
	"up": Vector3(0.0, 2.6, 0.6),
	"down": Vector3(0.0, 0.5, 0.9),
	"left": Vector3(0.9, 1.55, 0.9),
	"right": Vector3(-0.9, 1.55, 0.9),
	"up_left": Vector3(0.6, 2.25, 0.85),
	"up_right": Vector3(-0.6, 2.25, 0.85),
	"down_left": Vector3(0.6, 0.85, 0.85),
	"down_right": Vector3(-0.6, 0.85, 0.85),
}

var poses := {}                        # name -> Rig.load_all entry
var pose_track: Array = []             # [t, name], sorted
var idle: Array = []                   # pose names tagged "idle"
var look_at_world = null               # Vector3 (world) or null: ahead
var mouth := "x"
var eyes := ""                         # eyes art override ("" the gyoji's own)
var figure: Node3D

var _p := PackedVector3Array()
var _v := PackedVector3Array()
var _sim_t := -1.0
var _cap := PackedFloat32Array()
var _look := Vector3.FORWARD * -1.0    # head direction, local (+Z forward)
var _last_t := 0.0


func _ready() -> void:
	poses = Rig.load_all(PosesData.POSES)
	for n in poses:
		if "idle" in poses[n]["tags"]:
			idle.append(n)
	if idle.is_empty():
		idle = ["stand"]
	figure = Figure.new()
	add_child(figure)
	for n in LOOK_MARKERS:
		var m := Marker3D.new()
		m.name = "look_" + n
		m.position = LOOK_MARKERS[n]
		add_child(m)
	_cap.resize(Rig.N)
	for i in Rig.N:
		_cap[i] = CAP["torso"] if i in Rig.TORSO else CAP["hand"] if i in [Rig.HAND_L, Rig.HAND_R] else CAP["limb"]
	_look = Vector3(0, 0, 1)


## `events`: the timeline's events (dictionaries with "t", "type", ...); the
## pose ones become the pose track. `duration`: the show's length (blinks).
func setup(events: Array, duration: float) -> void:
	pose_track.clear()
	# actions [t, priority, kind, pose, id]: at one moment a named pose beats a
	# line's idle pick, which beats a timed pose running out
	var acts: Array = []
	for e in events:
		var t := float(e["t"])
		if e.get("type") == "pose":
			var n := str(e["pose"])
			if not poses.has(n):
				push_warning("announcer: no pose %s (line %s)" % [n, e.get("line", "?")])
				n = "stand"
			acts.append([t, 0, "pose", n, acts.size()])
			if e.has("for"):
				acts.append([t + float(e["for"]), 2, "expire", n, acts.size() - 1])
		elif e.get("type") == "line" and not e.get("posed", false):
			acts.append([t, 1, "idle", "", -1])
	acts.sort_custom(func(a, b): return a[0] < b[0] - 1e-4 or (absf(a[0] - b[0]) <= 1e-4 and a[1] < b[1]))
	var rng := RandomNumberGenerator.new()
	rng.seed = 1357
	var cur := "stand"
	var cur_id := -2
	var last_t := -INF
	var named_now := false      # a named pose already set at this moment
	for a in acts:
		if a[0] > last_t + 1e-4:
			named_now = false
		last_t = a[0]
		match a[2]:
			"pose":
				cur = a[3]
				cur_id = a[4]
				named_now = true
			"idle":
				if named_now:
					continue
				cur = _pick_idle(rng, cur)
				cur_id = -1
			"expire":
				if cur_id != a[4]:
					continue
				cur = _pick_idle(rng, cur)
				cur_id = -1
		if not pose_track.is_empty() and absf(pose_track[-1][0] - a[0]) <= 1e-4:
			pose_track[-1][1] = cur
		else:
			pose_track.append([float(a[0]), cur])
	figure.face.blink_t.clear()
	var blink_rng := RandomNumberGenerator.new()
	blink_rng.seed = 8642
	var bt := blink_rng.randf_range(0.5, 3.0)
	while bt < duration + 10.0:
		figure.face.blink_t.append(bt)
		bt += blink_rng.randf_range(2.0, 6.0)
	_sim_t = -1.0


func _pick_idle(rng: RandomNumberGenerator, cur: String) -> String:
	if idle.size() == 1:
		return idle[0]
	var n: String = cur
	while n == cur:
		n = idle[rng.randi_range(0, idle.size() - 1)]
	return n


## The world point of the announcer's own marker look_<name>, or null when it has none.
func look_point(name: String):
	var m := get_node_or_null("look_" + name) as Node3D
	return m.global_position if m else null


func pose_at(t: float) -> String:
	var lo := 0
	var hi := pose_track.size() - 1
	if hi < 0 or pose_track[0][0] > t:
		return "stand"
	while lo < hi:
		var mid := (lo + hi + 1) / 2
		if pose_track[mid][0] <= t:
			lo = mid
		else:
			hi = mid - 1
	return pose_track[lo][1]


## Run the body to show time `t` and draw it.
func advance(t: float) -> void:
	if _sim_t < 0.0 or t < _sim_t - 1e-6 or t - _sim_t > SETTLE:
		_reset(maxf(t - SETTLE, 0.0))
	while _sim_t + H <= t + 1e-9:
		_step(_sim_t + H)
	_draw(t)


func _target(t: float) -> PackedVector3Array:
	var p: PackedVector3Array = (poses.get(pose_at(t), poses["stand"])["p"] as PackedVector3Array).duplicate()
	# a slow weight shift: the hips and upper body sway, the feet stay
	var s := SWAY * sin(TAU * t / SWAY_PERIOD)
	for i in Rig.TORSO + [Rig.ELB_L, Rig.HAND_L, Rig.ELB_R, Rig.HAND_R]:
		p[i].x += s
	for i in [Rig.KNEE_L, Rig.KNEE_R]:
		p[i].x += s * 0.5
	return p


func _reset(t: float) -> void:
	_p = _target(t)
	_v.resize(Rig.N)
	_v.fill(Vector3.ZERO)
	_sim_t = t


func _step(t: float) -> void:
	var tgt := _target(t)
	var old := _p.duplicate()
	for i in Rig.N:
		var acc := (tgt[i] - _p[i]) * SPRING - _v[i] * DAMP
		acc = acc.limit_length(_cap[i])
		_v[i] += acc * H
		_p[i] += _v[i] * H
	for _k in ITERATIONS:
		for l in Rig.links():
			_solve(l[0], l[1], l[2])
		for i in Rig.N:
			if _p[i].y < 0.0:
				_p[i].y = 0.0
				var slide := Vector3(_p[i].x - old[i].x, 0.0, _p[i].z - old[i].z)
				_p[i] -= slide * FRICTION
	for i in Rig.N:
		_v[i] = (_p[i] - old[i]) / H
	_sim_t = t


func _solve(a: int, b: int, rest: float) -> void:
	var d := _p[b] - _p[a]
	var len := d.length()
	if len < 1e-6:
		return
	var corr := d * (0.5 * (len - rest) / len)
	_p[a] += corr
	_p[b] -= corr


func _draw(t: float) -> void:
	var dt := absf(t - _last_t)
	_last_t = t
	var frame := Rig.torso_frame(_p)
	var want := frame.basis.z
	if look_at_world is Vector3:
		var local: Vector3 = global_transform.affine_inverse() * (look_at_world as Vector3) - _p[Rig.HEAD]
		if local.length() > 1e-3:
			want = _clamp_look(local.normalized(), frame.basis)
	if dt > JUMP:
		_look = want
	else:
		_look = _look.slerp(want, 1.0 - exp(-LOOK_RATE * dt)) if _look.length() > 0.5 else want
	figure.set_pose(_p, _look)
	var b := 0.5 - 0.5 * cos(TAU * t * BREATH_RATE / 60.0)
	for k in [2, 3]:
		var mi: Node3D = figure.torso[k]
		mi.scale = Vector3(1.0 + BREATH_SWELL * b * (1.0 if k == 2 else 0.6), 1.0, 1.0 + BREATH_SWELL * b)
	figure.face.mouth_override = "rhubarb/" + mouth
	figure.face.eyes_override = eyes
	figure.face.update(t)


## `dir` (local) kept within LOOK_YAW / LOOK_PITCH of the torso's forward.
func _clamp_look(dir: Vector3, torso: Basis) -> Vector3:
	var x := dir.dot(torso.x)
	var y := dir.dot(torso.y)
	var z := dir.dot(torso.z)
	var yaw := clampf(atan2(x, z), -deg_to_rad(LOOK_YAW), deg_to_rad(LOOK_YAW))
	var pitch := clampf(asin(clampf(y, -1.0, 1.0)), -deg_to_rad(LOOK_PITCH), deg_to_rad(LOOK_PITCH))
	var flat := torso.x * sin(yaw) + torso.z * cos(yaw)
	return (flat * cos(pitch) + torso.y * sin(pitch)).normalized()
