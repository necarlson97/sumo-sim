extends RefCounted
## The announcer's skeleton, kinematically: point names, rest lengths, two-bone
## IK and the reading / writing of announcer_poses.gd. No physics here; the
## announcer body (a point-mass ragdoll like gyoji.gd's) springs toward the
## poses this checks and edits. Used by the pose library's announcer tab
## (announcer_editor.gd) and the headless check (announcer_pose_check.gd).
##
## Points and frame are the gyoji's (gyoji.gd): +X the announcer's left, +Y up,
## +Z forward, metres, ground at y = 0. The rest lengths are the gyoji's links,
## measured on its "start" pose (gyoji.gd _build_poses), copied into START
## below; announcer_pose_check.gd compares them with gyoji.gd while it still
## builds them.

enum { HIP_L, HIP_R, SH_L, SH_R, CHEST, HEAD, ELB_L, HAND_L, ELB_R, HAND_R,
	KNEE_L, ANKLE_L, TOE_L, KNEE_R, ANKLE_R, TOE_R, N }
const NAMES := ["HIP_L", "HIP_R", "SH_L", "SH_R", "CHEST", "HEAD", "ELB_L", "HAND_L", "ELB_R", "HAND_R",
	"KNEE_L", "ANKLE_L", "TOE_L", "KNEE_R", "ANKLE_R", "TOE_R"]
const TORSO := [HIP_L, HIP_R, SH_L, SH_R, CHEST, HEAD]
## what an "upper_only" pose may move (gyoji.gd's UPPER): the hips and legs stay
const UPPER := [SH_L, SH_R, CHEST, HEAD, ELB_L, HAND_L, ELB_R, HAND_R]
const MIRROR := [HIP_R, HIP_L, SH_R, SH_L, CHEST, HEAD, ELB_R, HAND_R, ELB_L, HAND_L,
	KNEE_R, ANKLE_R, TOE_R, KNEE_L, ANKLE_L, TOE_L]
const ARMS := {"_l": [SH_L, ELB_L, HAND_L], "_r": [SH_R, ELB_R, HAND_R]}
const LEGS := {"_l": [HIP_L, KNEE_L, ANKLE_L, TOE_L], "_r": [HIP_R, KNEE_R, ANKLE_R, TOE_R]}
const LIMBS := [[SH_L, ELB_L], [ELB_L, HAND_L], [SH_R, ELB_R], [ELB_R, HAND_R],
	[HIP_L, KNEE_L], [KNEE_L, ANKLE_L], [HIP_R, KNEE_R], [KNEE_R, ANKLE_R]]
const TOLERANCE := 0.02          # share of a rest length a pose's link may be off by

## The gyoji's "start" pose (gyoji.gd _build_poses), left side; the right
## mirrors it but for the gunbai hand.
const START_L := {HIP_L: Vector3(0.10, 0.80, 0.0), SH_L: Vector3(0.17, 1.27, 0.13), CHEST: Vector3(0.0, 1.10, 0.16),
	HEAD: Vector3(0.0, 1.47, 0.22), ELB_L: Vector3(0.36, 1.03, -0.08), HAND_L: Vector3(0.17, 0.87, 0.03),
	KNEE_L: Vector3(0.18, 0.45, 0.16), ANKLE_L: Vector3(0.21, 0.08, 0.0), TOE_L: Vector3(0.23, 0.035, 0.17)}
const START_HAND_R := Vector3(-0.20, 0.88, 0.13)

static var _links: Array = []    # [a, b, rest], as gyoji.gd links them


static func start() -> PackedVector3Array:
	var s := PackedVector3Array()
	s.resize(N)
	for i in START_L:
		s[i] = START_L[i]
		s[MIRROR[i]] = mirror_v(START_L[i])
	s[HAND_R] = START_HAND_R
	return s


## Every link the ragdoll holds: the rigid torso (all pairs of its six
## points), the limbs, each foot, and knee to toe (which holds the ankle's angle).
static func links() -> Array:
	if _links.is_empty():
		var s := start()
		var pairs: Array = []
		for a in TORSO.size():
			for b in range(a + 1, TORSO.size()):
				pairs.append([TORSO[a], TORSO[b]])
		pairs += LIMBS
		pairs += [[ANKLE_L, TOE_L], [ANKLE_R, TOE_R], [KNEE_L, TOE_L], [KNEE_R, TOE_R]]
		for pr in pairs:
			_links.append([pr[0], pr[1], s[pr[0]].distance_to(s[pr[1]])])
	return _links


static func rest(a: int, b: int) -> float:
	for l in links():
		if (l[0] == a and l[1] == b) or (l[0] == b and l[1] == a):
			return l[2]
	return -1.0


## The worst link in `p`: [relative error, "A-B"].
static func worst(p: PackedVector3Array) -> Array:
	var e := 0.0
	var which := ""
	for l in links():
		var r: float = l[2]
		var d := absf(p[l[0]].distance_to(p[l[1]]) - r) / r
		if d > e:
			e = d
			which = "%s-%s" % [NAMES[l[0]], NAMES[l[1]]]
	return [e, which]


static func mirror_v(v: Vector3) -> Vector3:
	return Vector3(-v.x, v.y, v.z)


## The pose with left and right swapped (point_left <-> point_right). The
## gyoji's forearms differ (the right, the gunbai hand's, is longer), so each
## arm is then re-reached by IK to its mirrored hand, bending toward its
## mirrored elbow.
static func mirrored(p: PackedVector3Array) -> PackedVector3Array:
	var m := PackedVector3Array()
	m.resize(N)
	for i in N:
		m[MIRROR[i]] = mirror_v(p[i])
	for s in ARMS:
		arm(m, s, m[ARMS[s][2]], m[ARMS[s][1]])
	return m


static func hips_mid(p: PackedVector3Array) -> Vector3:
	return (p[HIP_L] + p[HIP_R]) * 0.5


## A pose's torso frame (origin mid-hips, X left, Y up the spine, Z forward), as gyoji.gd.
static func torso_frame(p: PackedVector3Array) -> Transform3D:
	var hips := hips_mid(p)
	var up := ((p[SH_L] + p[SH_R]) * 0.5 - hips).normalized()
	var left := (p[HIP_L] - p[HIP_R] + p[SH_L] - p[SH_R])
	left = (left - up * left.dot(up)).normalized()
	return Transform3D(Basis(left, up, left.cross(up)), hips)


## Move the torso, arms riding along, by `xf` (applied in the pose's frame).
static func move_upper(p: PackedVector3Array, xf: Transform3D, with_hips := true) -> void:
	for i in TORSO + [ELB_L, HAND_L, ELB_R, HAND_R]:
		if with_hips or not i in [HIP_L, HIP_R]:
			p[i] = xf * p[i]


# ---------------------------------------------------------------------- IK

## Two-bone IK: put chain [root, mid, end]'s end on `tgt` (or as near as it
## reaches), the root staying put. The mid joint bends toward `pole_at` when
## given, else the way it already bends, else toward `fallback`.
static func ik(p: PackedVector3Array, chain: Array, tgt: Vector3, fallback: Vector3, pole_at = null) -> void:
	var s: Vector3 = p[chain[0]]
	var l1 := rest(chain[0], chain[1])
	var l2 := rest(chain[1], chain[2])
	var to := tgt - s
	if to.length() < 1e-5:
		return
	var d := clampf(to.length(), absf(l1 - l2) + 1e-3, l1 + l2 - 1e-4)
	var dir := to.normalized()
	var a := (l1 * l1 - l2 * l2 + d * d) / (2.0 * d)
	var h := sqrt(maxf(l1 * l1 - a * a, 0.0))
	var k: Vector3 = p[chain[1]]
	var pole := (k - s) - dir * (k - s).dot(dir)
	if pole_at != null:
		var q := (pole_at as Vector3) - s
		q = q - dir * q.dot(dir)
		if q.length() > 1e-4:
			pole = q
	var e: Vector3 = p[chain[2]]
	if pole_at == null and ((k - s).angle_to(e - k) < deg_to_rad(10.0) or pole.length() < 1e-3):
		pole = fallback - dir * fallback.dot(dir)
	if pole.length() < 1e-5:
		pole = Vector3.FORWARD.cross(dir)
	p[chain[1]] = s + dir * a + pole.normalized() * h
	p[chain[2]] = s + dir * d


static func arm(p: PackedVector3Array, side: String, hand: Vector3, elbow_at = null) -> void:
	var sx := 1.0 if side == "_l" else -1.0
	ik(p, ARMS[side], hand, Vector3(0.6 * sx, -0.4, -0.7), elbow_at)   # elbows down, back, out


## Leg IK: ankle to `ankle`, knee toward `knee_at` (else forward), then the toe
## set back on its circle (see fix_toe), nearest where the foot pointed.
static func leg(p: PackedVector3Array, side: String, ankle: Vector3, knee_at = null) -> void:
	var c: Array = LEGS[side]
	var foot: Vector3 = p[c[3]] - p[c[2]]
	var sx := 1.0 if side == "_l" else -1.0
	ik(p, [c[0], c[1], c[2]], ankle, Vector3(0.15 * sx, 0.0, 1.0), knee_at)
	p[c[3]] = p[c[2]] + foot
	fix_toe(p, side)


## The toe is held by two links, to the ankle and to the knee, so it lives on
## a circle about the shin's line: put it at the circle's point nearest it.
static func fix_toe(p: PackedVector3Array, side: String, want = null) -> void:
	var c: Array = LEGS[side]
	var knee: Vector3 = p[c[1]]
	var ankle: Vector3 = p[c[2]]
	var lf := rest(c[2], c[3])
	var lk := rest(c[1], c[3])
	var u := knee - ankle
	var d := u.length()
	u /= d
	var a := (lf * lf - lk * lk + d * d) / (2.0 * d)
	var r := sqrt(maxf(lf * lf - a * a, 0.0))
	var center := ankle + u * a
	var t: Vector3 = (want as Vector3) if want != null else p[c[3]]
	var off := t - center
	off = off - u * off.dot(u)
	if off.length() < 1e-5:
		off = Vector3.BACK - u * Vector3.BACK.dot(u)
	p[c[3]] = center + off.normalized() * r


## Turn the whole foot about the ankle so the toe goes toward `want`, then onto its circle.
static func aim_foot(p: PackedVector3Array, side: String, want: Vector3) -> void:
	fix_toe(p, side, want)


# ---------------------------------------------------------------------- the pose file

## Every pose in full (16 points): unlisted points from "stand".
## Returns name -> {"tags", "upper_only", "look" (or null), "p": PackedVector3Array}.
static func load_all(src: Dictionary) -> Dictionary:
	var out := {}
	var stand := PackedVector3Array()
	stand.resize(N)
	var sp: Dictionary = src.get("stand", {}).get("p", {})
	var base := start()
	for i in N:
		stand[i] = sp.get(NAMES[i], base[i])
	for n in src:
		var e: Dictionary = src[n]
		var p := stand.duplicate()
		var pts: Dictionary = e.get("p", {})
		for k in pts:
			var i := NAMES.find(k)
			if i >= 0:
				p[i] = pts[k]
		out[n] = {"tags": Array(e.get("tags", [])).duplicate(), "upper_only": bool(e.get("upper_only", false)),
			"look": e.get("look", null), "p": p}
	return out


## The POSES block's text for full poses `all` (as load_all gives): each pose
## lists only the points more than half a millimetre off "stand".
static func poses_text(all: Dictionary) -> String:
	var stand: PackedVector3Array = all["stand"]["p"]
	var out := "const POSES := {\n"
	for n in all:
		var e: Dictionary = all[n]
		var p: PackedVector3Array = e["p"]
		out += "\t\"%s\": {\"tags\": [%s]" % [n, ", ".join(Array(e["tags"]).map(func(t): return "\"%s\"" % t))]
		if e.get("upper_only", false):
			out += ", \"upper_only\": true"
		if e.get("look") != null:
			out += ", \"look\": %s" % vec(e["look"], 2)
		out += ",\n\t\t\"p\": {"
		var items: Array = []
		for i in N:
			if n == "stand" or p[i].distance_to(stand[i]) > 0.0005:
				items.append("\"%s\": %s" % [NAMES[i], vec(p[i])])
		for k in items.size():
			if k % 3 == 0:
				out += "\n\t\t\t"
			else:
				out += " "
			out += items[k] + ","
		out += "\n\t\t}},\n" if not items.is_empty() else "},\n"
	return out + "}"


static func vec(v: Vector3, decimals := 3) -> String:
	var f := "%." + str(decimals) + "f"
	return "Vector3(%s, %s, %s)" % [f % v.x, f % v.y, f % v.z]


## Round every point to the millimetre the file keeps.
static func rounded(p: PackedVector3Array) -> PackedVector3Array:
	var q := p.duplicate()
	for i in N:
		q[i] = (q[i] * 1000.0).round() / 1000.0
	return q


## Write `all` into announcer_poses.gd's POSES block, keeping the rest of the file.
static func save(all: Dictionary, path := "res://announcer_poses.gd") -> String:
	var full := ProjectSettings.globalize_path(path)
	var src := FileAccess.get_file_as_string(full).replace("\r\n", "\n")   # a Windows checkout's line ends
	var a := src.find("const POSES := {\n")
	var b := src.find("\n}\n", a)
	if a < 0 or b < 0:
		return "couldn't find the POSES block in %s; not saved" % path
	var f := FileAccess.open(full, FileAccess.WRITE)
	f.store_string(src.substr(0, a) + poses_text(all) + src.substr(b + 2))
	f.close()
	return ""


## The POSES dictionary as the file holds it now (re-read and compiled, so a
## save shows without restarting).
static func read_file(path := "res://announcer_poses.gd") -> Dictionary:
	var full := ProjectSettings.globalize_path(path)
	var s := GDScript.new()
	s.source_code = FileAccess.get_file_as_string(full)
	if s.reload() != OK:
		return {}
	return s.get_script_constant_map().get("POSES", {})
