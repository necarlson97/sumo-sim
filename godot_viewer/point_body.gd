extends RefCounted
## The point-mass active ragdoll shared by the gyoji (gyoji.gd), knocked-over
## spectators (crowd.gd) and the spectator clip bake (spectator_clips.gd): the
## physics only, no drawing, no deciding where to go.
##
## The body is point masses on the announcer rig's 16 points (announcer_rig.gd:
## the gyoji's points), plus any extra points an owner adds (the gyoji's gunbai
## and staff), held at fixed distances: a rigid torso + head (every pair of its
## six points), limb chains, each foot, and knee to toe within ANKLE_FLEX (which
## holds the ankle's angle, a crouch bending it). Elbows and knees have joint
## limits too (`bends`, solve_bends(), run at the end of solve_links()): each
## folds no further than ELBOW_FOLD / KNEE_FOLD (shoulder to hand, hip to ankle
## at least that far apart), a knee never bends forward (the shin not ahead of
## the thigh's hinge plane, the hinge across the torso, KNEE_SLACK), and an
## elbow whose upper arm points down never folds its forearm backward past
## ELBOW_SLACK (above the shoulder the hinge can turn anywhere, so it's left
## free there, fading over ELBOW_DOWN). A pose is only a target each
## point is pulled toward with a spring capped at a maximum acceleration, so the
## body lags, overshoots and can fail to get there:
##
##   drive_stand   targets in the body's frame (the legs "push off the
##                 ground"), gravity paid for: standing, sitting, cheering
##   drive_flail   knocked over: targets relative to the torso, every pull paid
##                 for by an equal and opposite push on the torso, so a flailing
##                 body thrashes against the ground instead of flying; the pull's
##                 cap tires away to nothing over FLAIL_FADE, so they go limp
##
## Knocked over (knock()), the "hurt" pose: the hand on the other side from
## where the blow landed clutches that spot (IK, following the struck part; a
## blow on the back is clutched round the flank by the same side's hand), the
## other arm braces out to the side, or is drawn in front of the chest if it
## was the one hit; a hit leg is drawn up, the others kick (flail 1 / 2's legs,
## looped at FLAIL_PERIOD). While down, the parts collide with each other, all
## but neighbours.
##
## Outside capsules (a replay's wrestler parts, another ragdoll's) push the
## parts out of them (collide_capsules); one moving into the body faster than
## `knock_speed`, or pushing for KNOCK_PUSH, knocks it over.
##
## The owner runs a step: acc = gravity_acc(); drive_*(..., acc);
## integrate(acc, sim); then ITERATIONS passes of solve_links(), collide_*;
## finish(sim). Frame: the body's own (+X its left, +Y up, +Z forward, metres);
## `ground` (a Callable (x, z) -> height, or none; `flat_ground` a height
## everywhere) and `ring` (the bales' circle, 0 for none) are in it too. `h`
## is the step (H by default; the crowd's spectators run coarser).

const Rig = preload("res://announcer_rig.gd")
const DohyoShape = preload("res://dohyo_shape.gd")

enum { HIP_L, HIP_R, SH_L, SH_R, CHEST, HEAD, ELB_L, HAND_L, ELB_R, HAND_R,
	KNEE_L, ANKLE_L, TOE_L, KNEE_R, ANKLE_R, TOE_R, N_BODY }

const H := 1.0 / 120.0                 # s per simulation step
const ITERATIONS := 6                  # constraint passes per step
const GRAVITY := Vector3(0, -9.81, 0)
const STAND := Vector3(140.0, 14.0, 0.0)  # spring 1/s^2, damping 1/s toward the pose
const STAND_CAP := {"torso": 22.0, "limb": 30.0, "hand": 45.0}   # m/s^2 at most
const FLAIL := Vector3(160.0, 12.0, 30.0)  # spring, damping, cap (m/s^2) once knocked
const FLAIL_PERIOD := 0.55             # s per flail 1 -> 2 -> 1
const FLAIL_FADE := 2.5               # s after being knocked over until they lie limp
const FRICTION_STAND := 0.05           # share of the sliding undone per step on the ground
const FRICTION_DOWN := 0.35
const KNOCK_SPEED := 0.5               # m/s an outside part must be moving into the body
const KNOCK_PUSH := 0.3                # s of steady pushing also knocks them over
const CLUTCH_BACK := Vector3(0.05, 0.24, -0.04)  # torso frame: a spot behind z (m) is clutched on the flank instead, at least y out to the side and no further back than z
const CLUTCH_POLE := Vector3(-1.0, -0.5, -0.3)  # the clutching right arm's elbow bends this way (torso frame, X left; mirrored for the left)
const ANKLE_FLEX := Vector2(45.0, 105.0)  # degrees between shin and foot (82 standing)
const ELBOW_FOLD := 30.0               # degrees between upper arm and forearm at the most bent (poses: 36 and up)
const KNEE_FOLD := 25.0                # degrees between thigh and shin at the most bent (seiza: 30)
const KNEE_SLACK := 0.1                # how far ahead of straight the shin may swing (cos; poses: -0.01 at most)
const ELBOW_SLACK := 0.6               # how far behind its hinge plane a forearm may point (cos; poses: -0.45 at most)
const ELBOW_DOWN := Vector2(0.2, 0.5)  # the upper arm's downness (cos from the spine's down) over which the elbow's limit fades in

const TORSO := [HIP_L, HIP_R, SH_L, SH_R, CHEST, HEAD]
const UPPER := [SH_L, SH_R, CHEST, HEAD, ELB_L, HAND_L, ELB_R, HAND_R]
const MIRROR := [HIP_R, HIP_L, SH_R, SH_L, CHEST, HEAD, ELB_R, HAND_R, ELB_L, HAND_L,
	KNEE_R, ANKLE_R, TOE_R, KNEE_L, ANKLE_L, TOE_L]
const MASS := [7.0, 7.0, 6.0, 6.0, 6.0, 5.0, 2.0, 1.2, 2.0, 1.2, 4.0, 2.0, 1.0, 4.0, 2.0, 1.0]
const RADIUS := [0.09, 0.09, 0.08, 0.08, 0.08, 0.105, 0.045, 0.05, 0.045, 0.05,
	0.06, 0.045, 0.035, 0.06, 0.045, 0.035]
## limb bones [a, b, radius]; also colliders
const LIMBS := [[SH_L, ELB_L, 0.055], [ELB_L, HAND_L, 0.045], [SH_R, ELB_R, 0.055], [ELB_R, HAND_R, 0.045],
	[HIP_L, KNEE_L, 0.075], [KNEE_L, ANKLE_L, 0.055], [HIP_R, KNEE_R, 0.075], [KNEE_R, ANKLE_R, 0.055]]
const FEET := [[ANKLE_L, TOE_L], [ANKLE_R, TOE_R]]
const TORSO_COLLIDERS := [[HIP_L, SH_L, 0.1], [HIP_R, SH_R, 0.1], [HIP_L, HIP_R, 0.1], [SH_L, SH_R, 0.1],
	[HEAD, HEAD, 0.105], [HAND_L, HAND_L, 0.05], [HAND_R, HAND_R, 0.05], [ANKLE_L, TOE_L, 0.04], [ANKLE_R, TOE_R, 0.04]]
const COLLIDERS := LIMBS + TORSO_COLLIDERS
const LEFT := [HIP_L, SH_L, ELB_L, HAND_L, KNEE_L, ANKLE_L, TOE_L]
const RIGHT := [HIP_R, SH_R, ELB_R, HAND_R, KNEE_R, ANKLE_R, TOE_R]

var h := H                             # s per step (an owner may run coarser: the crowd's spectators)
var flat_ground := NAN                 # the ground's height everywhere, if it's flat (cheaper than `ground`)
var n := N_BODY                        # points: the body's, then the owner's extras
var x := PackedVector3Array()
var prev := PackedVector3Array()
var v := PackedVector3Array()
var inv := PackedFloat32Array()        # 1 / mass
var radius := PackedFloat32Array()
var free := PackedByteArray()          # extras: 1 once they are simulated (a dropped gunbai)
var links: Array = []                  # [a, b, rest] or [a, b, min, max]
var bends: Array = []                  # elbows and knees: [root, joint, end, least root-end distance, slack, is_knee]
var rest := {}                         # Vector2i(a, b) -> length
var self_pairs: Array = []             # collider pairs that may touch each other, [[a, b, r], [c, d, r]]
var start := PackedVector3Array()      # the gyoji's start pose (Rig.start()): rest lengths, the hurt pose's parts
var flail1 := PackedVector3Array()
var flail2 := PackedVector3Array()
var hurt := {}                         # arm / leg points for the hurt pose: {"brace"|"cradle"|"curl": {index: local point}}, left side
var ground := Callable()               # (x, z) -> the ground's height there; none: no ground
var ring := 0.0                        # m: the bales' inner edge (ring_radius), 0: none
var bale := 0.0                        # m: the bales' radius
var knock_speed := KNOCK_SPEED         # m/s; -INF: any touch knocks them over
var on_knock := Callable()             # called once, as they are knocked over (the gyoji drops the gunbai)

var knocked := false
var knock_t := 0.0
var hit := {}                          # where the knocking blow landed: {i, j, u (along i -> j), off (torso frame, axis to surface), side, hand (the clutching one): 1 left, -1 right}
var contact := {}                      # the latest outside contact, the same shape
var push_time := 0.0
var flail_phase := 0.0
var target_prev := PackedVector3Array()


## `extra_mass` / `extra_radius`: the owner's extra points (indices from N_BODY on).
func _init(extra_mass: Array = [], extra_radius: Array = []) -> void:
	n = N_BODY + extra_mass.size()
	x.resize(n)
	prev.resize(n)
	v.resize(n)
	inv.resize(n)
	radius.resize(n)
	free.resize(n)
	target_prev.resize(N_BODY)
	for i in n:
		var m: float = MASS[i] if i < N_BODY else extra_mass[i - N_BODY]
		inv[i] = 1.0 / m
		radius[i] = RADIUS[i] if i < N_BODY else extra_radius[i - N_BODY]
		free[i] = 1 if i < N_BODY else 0
	start = Rig.start()
	_build_links()
	_build_poses()
	build_self_pairs()


func _build_links() -> void:
	var s := start
	for a in TORSO.size():
		for b in range(a + 1, TORSO.size()):
			_link(s, TORSO[a], TORSO[b])
	for l in LIMBS:
		_link(s, l[0], l[1])
	for f in FEET:
		_link(s, f[0], f[1])
	for leg in [[KNEE_L, ANKLE_L, TOE_L], [KNEE_R, ANKLE_R, TOE_R]]:
		var shin := s[leg[0]].distance_to(s[leg[1]])
		var foot := s[leg[1]].distance_to(s[leg[2]])
		var reach := func(deg: float) -> float:
			return sqrt(shin * shin + foot * foot - 2.0 * shin * foot * cos(deg_to_rad(deg)))
		links.append([leg[0], leg[2], reach.call(ANKLE_FLEX.x), reach.call(ANKLE_FLEX.y)])
	for c in [[SH_L, ELB_L, HAND_L, ELBOW_FOLD, ELBOW_SLACK, false], [SH_R, ELB_R, HAND_R, ELBOW_FOLD, ELBOW_SLACK, false],
			[HIP_L, KNEE_L, ANKLE_L, KNEE_FOLD, KNEE_SLACK, true], [HIP_R, KNEE_R, ANKLE_R, KNEE_FOLD, KNEE_SLACK, true]]:
		var l1 := s[c[0]].distance_to(s[c[1]])
		var l2 := s[c[1]].distance_to(s[c[2]])
		var least := sqrt(l1 * l1 + l2 * l2 - 2.0 * l1 * l2 * cos(deg_to_rad(c[3])))
		bends.append([c[0], c[1], c[2], least, c[4], c[5]])


func _link(p: PackedVector3Array, a: int, b: int) -> void:
	var d := p[a].distance_to(p[b])
	rest[Vector2i(a, b)] = d
	links.append([a, b, d])


## Flail 1 / 2 (legs kicking, arms up) and the hurt pose's parts, from the start pose.
func _build_poses() -> void:
	var s := start
	flail1 = variant(s, 0.0, 0.0, {
		ELB_L: Vector3(0.38, 1.55, 0.10), HAND_L: Vector3(0.42, 1.88, 0.18),
		ELB_R: Vector3(-0.30, 1.05, 0.30), HAND_R: Vector3(-0.20, 0.95, 0.58),
		KNEE_L: Vector3(0.18, 0.62, 0.38), ANKLE_L: Vector3(0.20, 0.30, 0.48), TOE_L: Vector3(0.21, 0.27, 0.65),
		KNEE_R: Vector3(-0.22, 0.42, 0.10), ANKLE_R: Vector3(-0.30, 0.05, 0.06), TOE_R: Vector3(-0.32, 0.02, 0.23)})
	flail2.resize(N_BODY)
	for i in N_BODY:
		flail2[MIRROR[i]] = mirror_v(flail1[i])
	# hurt (left side; mirrored for the right): the free arm braced out to the
	# side, or a hit arm drawn in front of the chest, and a hit leg drawn up
	var brace := variant(s, 0.0, 0.0, {ELB_L: Vector3(0.36, 1.10, 0.06), HAND_L: Vector3(0.58, 0.92, 0.16)})
	var cradle := variant(s, 0.0, 0.0, {ELB_L: Vector3(0.30, 1.02, 0.14), HAND_L: Vector3(0.06, 1.10, 0.38)})
	hurt = {"brace": {ELB_L: brace[ELB_L], HAND_L: brace[HAND_L]},
		"cradle": {ELB_L: cradle[ELB_L], HAND_L: cradle[HAND_L]},
		"curl": {KNEE_L: flail1[KNEE_L], ANKLE_L: flail1[ANKLE_L], TOE_L: flail1[TOE_L]}}


## Which of the body's own parts collide: every pair except neighbours, i.e.
## parts sharing a point (upper arm / forearm, forearm / hand, ...) and parts
## hung on the torso (upper arms, thighs) against the torso, which is rigid
## anyway. `extra`: the owner's colliders ([a, b, r] on its extra points),
## which collide with everything.
func build_self_pairs(extra: Array = []) -> void:
	var parts: Array = COLLIDERS + extra
	self_pairs.clear()
	for m in parts.size():
		for k in range(m + 1, parts.size()):
			var a: Array = parts[m]
			var b: Array = parts[k]
			var shared := false
			for i in [a[0], a[1]]:
				if i in [b[0], b[1]]:
					shared = true
			var a_torso: bool = a[0] in TORSO and a[1] in TORSO
			var b_torso: bool = b[0] in TORSO and b[1] in TORSO
			if shared or (a_torso and (b[0] in TORSO or b[1] in TORSO)) or (b_torso and (a[0] in TORSO or a[1] in TORSO)):
				continue
			self_pairs.append([a, b])


static func mirror_v(p: Vector3) -> Vector3:
	return Vector3(-p.x, p.y, p.z)


## Pose `s` with the upper body (torso, head, arms) raised by `dy`, the knees
## moved forward by `knee_dz`, each foot moved `feet_dx` outward, then the
## points in `set`. Arms are brought back to their rest lengths keeping each
## bone's direction; legs reach from the hip to the ankle (moved in if out of
## reach) with the knee bent toward where it was put.
func variant(s: PackedVector3Array, dy: float, knee_dz: float, set: Dictionary, feet_dx := 0.0) -> PackedVector3Array:
	var p := s.duplicate()
	for i in TORSO + [ELB_L, HAND_L, ELB_R, HAND_R]:
		p[i] += Vector3(0, dy, 0)
	p[KNEE_L] += Vector3(feet_dx * 0.5, 0, knee_dz)
	p[KNEE_R] += Vector3(-feet_dx * 0.5, 0, knee_dz)
	for i in [ANKLE_L, TOE_L]:
		p[i] += Vector3(feet_dx, 0, 0)
	for i in [ANKLE_R, TOE_R]:
		p[i] -= Vector3(feet_dx, 0, 0)
	for i in set:
		p[i] = set[i]
	for chain in [[SH_L, ELB_L, HAND_L], [SH_R, ELB_R, HAND_R]]:
		for k in range(1, chain.size()):
			var a: int = chain[k - 1]
			var b: int = chain[k]
			var d := p[b] - p[a]
			p[b] = p[a] + d.normalized() * float(rest[Vector2i(a, b)])
	for leg in [[HIP_L, KNEE_L, ANKLE_L, TOE_L], [HIP_R, KNEE_R, ANKLE_R, TOE_R]]:
		var hip: Vector3 = p[leg[0]]
		var l1: float = rest[Vector2i(leg[0], leg[1])]
		var l2: float = rest[Vector2i(leg[1], leg[2])]
		var d: Vector3 = p[leg[2]] - hip
		var reach := clampf(d.length(), absf(l1 - l2) + 0.01, l1 + l2 - 0.001)
		var dir := d.normalized()
		var foot: Vector3 = p[leg[3]] - p[leg[2]]
		p[leg[2]] = hip + dir * reach
		var along := (l1 * l1 - l2 * l2 + reach * reach) / (2.0 * reach)
		var pole: Vector3 = p[leg[1]] - hip
		pole = pole - dir * pole.dot(dir)
		if pole.length() < 1e-4:
			pole = Vector3.BACK
		p[leg[1]] = hip + dir * along + pole.normalized() * sqrt(maxf(l1 * l1 - along * along, 0.0))
		p[leg[3]] = p[leg[2]] + foot.normalized() * float(rest[Vector2i(leg[2], leg[3])])
	return p


# ---------------------------------------------------------------------- state

## Start at rest in body points `p` (N_BODY of them; extras are the owner's).
func reset(p: PackedVector3Array) -> void:
	knocked = false
	knock_t = 0.0
	hit = {}
	contact = {}
	push_time = 0.0
	flail_phase = 0.0
	for i in n:
		v[i] = Vector3.ZERO
		if i < N_BODY:
			x[i] = p[i]
			target_prev[i] = p[i]
		free[i] = 1 if i < N_BODY else 0
	prev = x.duplicate()


## Knocked over at time `t` by `blow` (a hit_at(); {}: the chest, from the front).
func knock(t: float, blow := {}) -> bool:
	if knocked:
		return false
	knocked = true
	knock_t = t
	hit = blow if not blow.is_empty() else hit_at(CHEST, CHEST, torso_frame(x) * Vector3(0, 0.25, 0.04), torso_frame(x).basis.z, 0.12)
	if on_knock.is_valid():
		on_knock.call()
	return true


## How much fight a knocked-over body has left: 1 when knocked, 0 after FLAIL_FADE.
func flail_strength(t: float) -> float:
	return 1.0 - smoothstep(0.0, FLAIL_FADE, t - knock_t)


## The hurt pose this step (flail 1 / 2 under it, advancing their loop).
func flail_target() -> PackedVector3Array:
	flail_phase = fmod(flail_phase + TAU / FLAIL_PERIOD * h, TAU)
	var w := 0.5 - 0.5 * cos(flail_phase)
	var p := PackedVector3Array()
	p.resize(N_BODY)
	for i in N_BODY:
		p[i] = flail1[i].lerp(flail2[i], w)
	return hurt_pose(p)


# ---------------------------------------------------------------------- drives

func gravity_acc() -> PackedVector3Array:
	var acc := PackedVector3Array()
	acc.resize(n)
	acc.fill(GRAVITY)
	return acc


## Every body point pulled toward `targets` (the body's frame), gravity paid for.
## `scale`: of the spring and damping (a slower or snappier body).
func drive_stand(targets: PackedVector3Array, acc: PackedVector3Array, scale := 1.0) -> PackedVector3Array:
	for i in N_BODY:
		var tgt := targets[i]
		var tv := (tgt - target_prev[i]) / h
		target_prev[i] = tgt
		var a := -GRAVITY + (tgt - x[i]) * (STAND.x * scale) + (tv - v[i]) * (STAND.y * sqrt(scale))
		var cap: float = STAND_CAP["torso"] if i in TORSO else STAND_CAP["hand"] if i in [HAND_L, HAND_R] else STAND_CAP["limb"]
		acc[i] += a.limit_length(cap)
	return acc


## Knocked over: the limbs pull toward `p` (a pose, e.g. flail_target()) relative
## to the torso, and the torso pays for it; tiring over FLAIL_FADE from `t`.
func drive_flail(p: PackedVector3Array, t: float, acc: PackedVector3Array) -> PackedVector3Array:
	var strength := flail_strength(t)
	var frame := torso_frame(x) * torso_frame(p).affine_inverse()
	var tv := Vector3.ZERO
	var tm := 0.0
	for i in TORSO:
		tv += v[i] * MASS[i]
		tm += MASS[i]
	tv /= tm
	var total := Vector3.ZERO
	for i in N_BODY:
		if i in TORSO:
			continue
		var a := ((frame * p[i]) - x[i]) * FLAIL.x + (tv - v[i]) * FLAIL.y
		a = a.limit_length(FLAIL.z * strength)
		acc[i] += a
		total += a * MASS[i]
	for i in TORSO:
		acc[i] -= total / tm
	return acc


# ---------------------------------------------------------------------- stepping

## Every point in `sim` moved on by `acc` (a little air drag); prev kept for finish().
func integrate(acc: PackedVector3Array, sim: Array) -> void:
	prev = x.duplicate()
	for i in sim:
		v[i] = (v[i] + acc[i] * h) * 0.999
		x[i] += v[i] * h


## Velocities from how far each point in `sim` actually moved this step.
func finish(sim: Array) -> void:
	for i in sim:
		v[i] = (x[i] - prev[i]) / h


func solve_links() -> void:
	for l in links:
		if l.size() == 3:
			solve_link(l[0], l[1], l[2])
		else:
			var len := x[l[0]].distance_to(x[l[1]])
			if len < l[2] or len > l[3]:
				solve_link(l[0], l[1], clampf(len, l[2], l[3]))
	solve_bends()


## The elbows' and knees' limits (see the header): folded no further than their
## least root-end distance, and bent the right way about a hinge across the
## torso. The bend's fix pushes joint and end apart along the hinge plane's
## normal, each by its lightness; the links then put the lengths back.
func solve_bends() -> void:
	var tf := torso_frame(x)
	var left := tf.basis.x
	var down := -tf.basis.y
	for b in bends:
		var r: int = b[0]
		var j: int = b[1]
		var e: int = b[2]
		var span := x[r].distance_to(x[e])
		if span < float(b[3]):
			solve_link(r, e, float(b[3]))
		var upper := x[j] - x[r]
		var lower := x[e] - x[j]
		var ul := upper.length()
		var ll := lower.length()
		if ul < 1e-6 or ll < 1e-6:
			continue
		var u := upper / ul
		# the hinge plane's normal on the side the end must stay (the knee's
		# shin: behind; the elbow's forearm: in front), shrinking as the bone
		# swings off the hinge; the elbow's slack opens up as the arm rises
		var nrm := u.cross(left)
		var slack: float = b[4]
		if b[5]:
			nrm = -nrm
		else:
			slack += 2.0 * (1.0 - smoothstep(ELBOW_DOWN.x, ELBOW_DOWN.y, u.dot(down)))
		var nn := nrm.length_squared()
		if nn < 1e-6:
			continue
		var g := lower.dot(nrm) + slack * ll * sqrt(nn)
		if g >= 0.0:
			continue
		var lam := -g / ((inv[j] + inv[e]) * nn)
		x[e] += nrm * (lam * inv[e])
		x[j] -= nrm * (lam * inv[j])


func solve_link(a: int, b: int, length: float) -> void:
	var d := x[b] - x[a]
	var len := d.length()
	if len < 1e-6:
		return
	var w := inv[a] + inv[b]
	var c := (len - length) / (len * w)
	x[a] += d * (c * inv[a])
	x[b] -= d * (c * inv[b])


## The ground (and its slopes) and the ring of bales, with some friction.
func collide_ground(i: int, friction: float) -> void:
	var r: float = radius[i]
	var p := x[i]
	var g: float
	if not is_nan(flat_ground):
		g = flat_ground + r
	elif ground.is_valid():
		g = ground.call(p.x, p.z) + r
	else:
		return
	if p.y < g:
		p.y = g
		p.x = lerpf(p.x, prev[i].x, friction)
		p.z = lerpf(p.z, prev[i].z, friction)
	if ring > 0.0:
		var flat := Vector2(p.x, p.z)
		var dist := flat.length()
		if dist > 1e-4:
			var c := flat / dist * DohyoShape.bale_centre(ring, p.x, p.z)
			var off := p - Vector3(c.x, 0.0, c.y)
			var ol := off.length()
			if ol < r + bale and ol > 1e-6:
				p += off / ol * (r + bale - ol)
	x[i] = p


## The body's own parts pushed apart (see build_self_pairs).
func collide_self() -> void:
	for pair in self_pairs:
		var a: Array = pair[0]
		var b: Array = pair[1]
		if not (free[a[0]] and free[b[0]]):
			continue
		var i: int = a[0]
		var j: int = a[1]
		var k: int = b[0]
		var l: int = b[1]
		var lim := (x[i].distance_to(x[j]) + x[k].distance_to(x[l])) * 0.5 + float(a[2]) + float(b[2])
		if ((x[i] + x[j]) * 0.5).distance_squared_to((x[k] + x[l]) * 0.5) > lim * lim:
			continue
		var cp := Geometry3D.get_closest_points_between_segments(x[i], x[j], x[k], x[l])
		var d := cp[0] - cp[1]
		var dist := d.length()
		var reach: float = float(a[2]) + float(b[2])
		if dist >= reach:
			continue
		var nrm := d / dist if dist > 1e-6 else Vector3.UP
		var u := along(i, j, cp[0])
		var w := along(k, l, cp[1])
		# each end moves by its share of the contact point and its lightness
		var wi := inv[i] * (1.0 - u)
		var wj := inv[j] * u if j != i else 0.0
		var wk := inv[k] * (1.0 - w)
		var wl := inv[l] * w if l != k else 0.0
		var denom := wi * (1.0 - u) + wj * u + wk * (1.0 - w) + wl * w
		if denom < 1e-9:
			continue
		var lam := (reach - dist) / denom
		x[i] += nrm * (lam * wi)
		if j != i:
			x[j] += nrm * (lam * wj)
		x[k] -= nrm * (lam * wk)
		if l != k:
			x[l] -= nrm * (lam * wl)


## Where along segment i -> j a point lies, 0 .. 1 (0 for a sphere).
func along(i: int, j: int, p: Vector3) -> float:
	var seg := x[j] - x[i]
	if i == j or seg.length_squared() < 1e-9:
		return 0.0
	return clampf((p - x[i]).dot(seg) / seg.length_squared(), 0.0, 1.0)


## Outside capsules ([a, b, r, velocity] and optionally their own knock speed,
## in the body's frame) push `colliders` ([i, j, r]) out of them. On the first
## pass (`first`) contacts are noted: one moving into the body faster than
## knock_speed (or its own), or pushing for KNOCK_PUSH, knocks it over at `t`.
## Returns whether anything touched.
func collide_capsules(caps: Array, colliders: Array, first: bool, t: float) -> bool:
	var pushed := false
	# bounding spheres first (centre, radius), so far pairs skip the segment test
	var cm := PackedVector3Array()
	var cr := PackedFloat32Array()
	cm.resize(caps.size())
	cr.resize(caps.size())
	for k in caps.size():
		var w: Array = caps[k]
		cm[k] = ((w[0] as Vector3) + (w[1] as Vector3)) * 0.5
		cr[k] = (w[0] as Vector3).distance_to(w[1]) * 0.5 + float(w[2])
	for c in colliders:
		var i: int = c[0]
		var j: int = c[1]
		var r: float = c[2]
		var mid := (x[i] + x[j]) * 0.5
		var half := x[i].distance_to(x[j]) * 0.5 + r
		for k in caps.size():
			var lim := half + cr[k]
			if mid.distance_squared_to(cm[k]) > lim * lim:
				continue
			var w: Array = caps[k]
			var cp := Geometry3D.get_closest_points_between_segments(x[i], x[j], w[0], w[1])
			var d := cp[0] - cp[1]
			var dist := d.length()
			var reach: float = r + float(w[2])
			if dist >= reach:
				continue
			var nrm := d / dist if dist > 1e-6 else Vector3.UP
			var seg := x[j] - x[i]
			var u := 0.0 if seg.length_squared() < 1e-9 else clampf((cp[0] - x[i]).dot(seg) / seg.length_squared(), 0.0, 1.0)
			var wi := inv[i] * (1.0 - u)
			var wj := inv[j] * u if j != i else 0.0
			var denom := wi * (1.0 - u) + wj * u
			if denom < 1e-9:
				continue
			var lam := (reach - dist) / denom
			x[i] += nrm * (lam * wi)
			if j != i:
				x[j] += nrm * (lam * wj)
			if first and i < N_BODY:
				pushed = true
				if not knocked:
					contact = hit_at(i, j, cp[0], nrm, r)
				var ks := knock_speed
				if w.size() > 4:
					ks = w[4]
				if (w[3] as Vector3).dot(nrm) > ks:
					knock(t, contact)
	if first:
		push_time = push_time + h if pushed else 0.0
		if push_time > KNOCK_PUSH:
			knock(t, contact)
	return pushed


# ---------------------------------------------------------------------- hurt

## A blow on collider i -> j (radius r) at `at` on its axis (or, for i == j,
## anywhere: the torso's middle for a shove), pushed along `push` (into the
## body), as a `hit`: kept relative to the part, so a hand reaching for it
## follows the part as it moves. The side is the part's (a limb, or a side of
## the torso), else which side of the spine it landed.
func hit_at(i: int, j: int, at: Vector3, push: Vector3, r: float) -> Dictionary:
	var seg := x[j] - x[i]
	var u := 0.0 if i == j or seg.length_squared() < 1e-9 else clampf((at - x[i]).dot(seg) / seg.length_squared(), 0.0, 1.0)
	var tf := torso_frame(x)
	var off := tf.basis.inverse() * (at - push.normalized() * (r + RADIUS[HAND_L] * 0.8) - x[i].lerp(x[j], u))
	var side := 0
	if i in LEFT and j in LEFT:
		side = 1
	elif i in RIGHT and j in RIGHT:
		side = -1
	else:
		side = 1 if (tf.affine_inverse() * (at - push.normalized() * r)).x >= 0.0 else -1
	# the other side's hand clutches, but the back is reached round the flank by the same side's
	var back: bool = i in TORSO and j in TORSO and (tf.affine_inverse() * (at - push.normalized() * r)).z < CLUTCH_BACK.x
	return {"i": i, "j": j, "u": u, "off": off, "side": side, "hand": side if back else -side}


## The knocked-over pose (see the header): `base` (flail 1 / 2, for the legs)
## with the arms and a hit leg set, and the other side's hand reaching by IK for
## where the blow landed.
func hurt_pose(base: PackedVector3Array) -> PackedVector3Array:
	var p := base.duplicate()
	var side: int = hit["side"]
	var hand: int = hit["hand"]
	var hi: int = hit["i"]
	var hj: int = hit["j"]
	# the free arm: drawn in if it was hit, else braced; a hit leg drawn up
	var arm := [ELB_L, HAND_L] if hand < 0 else [ELB_R, HAND_R]
	var leg := [KNEE_L, ANKLE_L, TOE_L] if side > 0 else [KNEE_R, ANKLE_R, TOE_R]
	var sets: Array = [["cradle" if (hi in arm or hj in arm) else "brace", -hand]]
	if hi in leg or hj in leg:
		sets.append(["curl", side])
	for k in sets:
		var part: Dictionary = hurt[k[0]]
		for i in part:
			if k[1] > 0:
				p[i] = part[i]
			else:
				p[MIRROR[i]] = mirror_v(part[i])
	# the spot, from the struck part as it is now, into the pose's frame
	var tf := torso_frame(x)
	var at := x[hi].lerp(x[hj], float(hit["u"])) + tf.basis * (hit["off"] as Vector3)
	if hi in TORSO and hj in TORSO:
		# no reaching through the body for the back: the hand goes round to the flank
		var l := tf.affine_inverse() * at
		if hand == side and l.z < CLUTCH_BACK.x:
			l = Vector3(side * maxf(absf(l.x), CLUTCH_BACK.y), l.y, maxf(l.z, CLUTCH_BACK.z))
			at = tf * l
	var goal := (tf * torso_frame(p).affine_inverse()).affine_inverse() * at
	var c := [SH_R, ELB_R, HAND_R] if hand < 0 else [SH_L, ELB_L, HAND_L]
	var pole := CLUTCH_POLE if hand < 0 else mirror_v(CLUTCH_POLE)
	var ik := two_bone(p[c[0]], goal, rest[Vector2i(c[0], c[1])], rest[Vector2i(c[1], c[2])], pole)
	p[c[1]] = ik[0]
	p[c[2]] = ik[1]
	return p


## Two-bone IK from `root` toward `goal` (moved in if out of reach), the joint
## bent toward `pole`: [joint, end].
static func two_bone(root: Vector3, goal: Vector3, l1: float, l2: float, pole: Vector3) -> Array:
	var d := goal - root
	var reach := clampf(d.length(), absf(l1 - l2) + 0.01, l1 + l2 - 0.001)
	var dir := d.normalized() if d.length() > 1e-5 else Vector3.DOWN
	var end := root + dir * reach
	var al := (l1 * l1 - l2 * l2 + reach * reach) / (2.0 * reach)
	var side := pole - dir * pole.dot(dir)
	if side.length() < 1e-4:
		side = Vector3.DOWN - dir * dir.y
	return [root + dir * al + side.normalized() * sqrt(maxf(l1 * l1 - al * al, 0.0)), end]


## A pose's torso frame (origin mid-hips, X left, Y up the spine, Z forward).
static func torso_frame(p: PackedVector3Array) -> Transform3D:
	return Rig.torso_frame(p)
