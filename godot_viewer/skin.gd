extends RefCounted
## One wrestler's skin moving without the physics knowing: a dent and a ring
## where each blow lands, the skin pulled toward a gripping hand (and snapping
## back when the hold ends), and the soft parts (belly, chest, upper arms,
## thighs) jiggling as the body speeds up and slows. The vertices move in
## skin.gdshaderinc, which everything drawn on the skin includes (toon, its
## outline, toon_mark for the belly button and hair, wraps), all given the same
## uniforms per body part, so marks, hair and bandages ride the skin beneath.
##
## Everything is a function of the clock `t` (closed-form damped springs, no
## state carried from frame to frame), so slow motion, pausing, scrubbing back
## and stills at --at all just work: update(t) after posing the bodies.
##
## Sources:
##   hits    add_hit(t, part, local point, smacking force N, closing speed m/s):
##           the replay's "ripples" (sumo/replay.py), or a lab's blows. The
##           smacking force sets the size; the closing speed the sharpness (a
##           fast slap: a tight, quick dent and short, fast ripples; a slow
##           shove: a broad soft push that springs back).
##   grips   tracks, one per hand, a sample per `dt` from t = 0: [part or "" (not
##           held), the anchor in that part's frame, hand minus anchor (world)].
##           While held the skin round the anchor is pulled toward the hand by
##           the stretch plus GRIP_INTO (at most grip_max); when it lets go it
##           springs back with an overshoot and a ring.
##   jiggle  each soft geom's centre per `dt` (track_frames from a replay up
##           front, or record(t) as it plays): the soft mass is a damped spring
##           driven by the acceleration, plus a kick from blows landing on it.
##   squash  the belly and chest go flat where another body presses into them (no
##           state: read off the posed bodies each update, so it needs no replay data):
##           two soft parts (bellies, chests: the other wrestler's Skin in `others`,
##           link()) meet on a shared flat face halfway through their overlap; a firm
##           part (arm, head, belt, ...) leaves its own shape pressed in; the skin just
##           round the press swells a little. A wrestler's own parts press only where
##           the physics lets them collide (body.py _excludes, no parent / child).
##
## A source spreads past its own part through the joints (the child part's
## origin), its distance counted along the way, so it reaches the forearm by
## way of the elbow but never leaks across to a forearm resting on the belly,
## and it fades to HOP_FADE beyond each joint, up to MAX_HOPS joints away.

const Style = preload("res://style.gd")
const Wounds = preload("res://wounds.gd")

const PARENT := {
	"abdomen": "pelvis", "chest": "abdomen", "head": "chest",
	"upper_arm_l": "chest", "forearm_l": "upper_arm_l", "upper_arm_r": "chest", "forearm_r": "upper_arm_r",
	"thigh_l": "pelvis", "shin_l": "thigh_l", "foot_l": "shin_l",
	"thigh_r": "pelvis", "shin_r": "thigh_r", "foot_r": "shin_r",
}
const MAX := 8                 # sources a part shows at once (skin.gdshaderinc's arrays)
const MAX_HOPS := 2            # joints a source spreads across
const HOP_FADE := 0.45         # of it left past each joint ...
const HOP_FADE_LEN := 0.08     # ... reached this far (m) past the joint

## Blows. Sizes go as (smacking force / SMACK_FULL)^SIZE_POW, so small ones
## still show (toon shading hides shallow dents: these are larger than life);
## Vector2s run from a slow shove (x) to a fast slap (y).
const SMACK_FULL := 4000.0     # N for the biggest dent
const SMACK_SPEED := 2.0       # m/s: HitConfig.smack_speed, the sharpest
const SIZE_POW := 0.4
const DENT_MAX := 0.05         # m deep at SMACK_FULL
const DENT_R := Vector2(0.14, 0.06)     # m, the dent's radius
const DENT_W := Vector2(14.0, 38.0)     # rad/s it springs back at
const DENT_ZETA := 0.35
const RING_MAX := 0.012        # m, ring amplitude at SMACK_FULL
const RING_LAMBDA := Vector2(0.16, 0.06)   # m, wavelength
const RING_SPEED := Vector2(0.9, 2.4)      # m/s across the skin
const RING_TAU := Vector2(0.3, 0.12)       # s it dies away over
const RING_DECAY := 0.22       # m it dies away over, spreading
const HIT_LIFE := 0.9          # s a blow moves the skin for

## Grips.
const GRIP_INTO := 0.01        # m past the stretch the skin goes into the hand
const GRIP_R := 0.07           # m, the pulled patch's radius ...
const GRIP_SPREAD := 1.0       # ... plus this much per m of pull past GRIP_SPREAD_FROM,
const GRIP_SPREAD_FROM := 0.02 #     so a long pull draws up a broad tent, not a spike
const GRIP_EASE := 0.08        # s a new hold takes to pull in
const SNAP_W := 38.0           # rad/s it springs back at once let go
const SNAP_ZETA := 0.28
const SNAP_RING := 0.25        # ring amplitude per m of pull let go
const SNAP_LAMBDA := 0.07
const SNAP_SPEED := 1.6
const SNAP_LIFE := 0.6

## Jiggle: soft geom -> [Hz, damping ratio, gain, most it moves (m), mode (1 limb, 2 torso)].
const JIGGLE := {
	"abdomen": [3.2, 0.22, 1.0, 0.035, 2],
	"chest": [4.2, 0.28, 0.6, 0.02, 2],
	"upper_arm_l": [5.5, 0.3, 0.7, 0.015, 1], "upper_arm_r": [5.5, 0.3, 0.7, 0.015, 1],
	"thigh_l": [5.0, 0.35, 0.45, 0.012, 1], "thigh_r": [5.0, 0.35, 0.45, 0.012, 1],
}
const JIGGLE_WINDOW := 1.2     # s of history the spring is summed over
const JIGGLE_FADED := 4.6      # decay lengths (1/(zeta w)) summed over: the kernel is down to 1%
const JIGGLE_REST := 1e-4      # m below which a part's jiggle is drawn as none
const KICK := 0.5              # m/s the soft mass is knocked at SMACK_FULL

## Squash.
const SQUASH := ["abdomen", "chest"]      # the soft parts (bodies' contact softness, docs/soft_belly.md)
const SQUASH_OWN_SKIP := {                # a wrestler's own parts that never press into them
	"abdomen": ["abdomen", "pelvis", "chest", "thigh_l", "thigh_r"],
	"chest": ["chest", "abdomen", "head", "upper_arm_l", "upper_arm_r"],
}
const SQUASH_MAX := 4          # presses a part shows at once (skin.gdshaderinc's arrays)
const SQUASH_MIN := 0.002      # m of overlap before it shows
const BULGE_K := 0.6           # the swell round a press, of its depth (the pressed cap's volume, spread over the band)
const BULGE_BAND := Vector2(0.04, 2.5)    # m wide at least, else this many times the depth

## The squash on or off (--squash=0 off, to compare).
static var squash := true
## The jiggle on or off (--jiggle=0 off, to compare).
static var jiggle_on := true
## The most a press swells the skin round it, m (--bulge-max=M; 0: no cap). A deep press (an own arm
## sunk 13 cm into the soft belly) swelled the flank ~8 cm at BULGE_K, reading as an artifact.
static var bulge_max := 0.03

## Scales everything (hit lab --skin=K; 0 turns it off).
static var strength := 1.0
static var grip_max := 0.07    # m, the most a grip pulls the skin: past GripConfig.reach_flesh, under
                               # most of reach_mawashi (hit lab --grip-max)
## Time spent (µs) and calls, summed over every Skin, for profiling (hit lab --profile).
static var prof := {"update_us": 0, "update_n": 0, "record_us": 0, "record_n": 0, "sources": 0,
	"jig_us": 0, "src_us": 0}

var parts := {}                # part -> Node3D (its joint at the origin)
var hits: Array = []           # [t, part, local point, smacking force, speed], by t
var grip_tracks: Array = []    # {"dt", "samples"}
var track_dt := 0.02
var _parts_mats := {}          # part -> [ShaderMaterial] with the skin uniforms
var _shapes := {}              # part -> [[MeshInstance3D, type, radius, half length]]
var _soft: Array = []          # [part, MeshInstance3D, geom, PackedVector3Array of centres]
var _paths := {}               # "from>to" -> [parts on the way], within MAX_HOPS
var _was_on := {}              # part -> whether last update set anything
var _t0 := 0.0                 # record(): the clock at sample 0
var _uses_skin := {}           # Shader -> has skin_count
var others: Array = []         # the other wrestlers' Skins (link()), whose parts press into this one's, as WeakRefs:
                               # held outright, two linked Skins kept each other (and their materials) alive for good
var _squash_on := {}           # part -> whether last update set any squash


## `geoms`: geom kind -> [MeshInstance3D, replay geom] for this wrestler (kinds
## without the prefix); `parts_`: part name -> its Node3D. Everything under a
## part (not under another part) drawn with a skin shader joins in.
func setup(geoms: Dictionary, parts_: Dictionary) -> void:
	parts = parts_
	var part_nodes := {}
	for part in parts:
		part_nodes[parts[part]] = true
	for part in parts:
		_parts_mats[part] = []
		_collect(parts[part], part, part_nodes)
	for kind in geoms:
		var mi: MeshInstance3D = geoms[kind][0]
		var g: Dictionary = geoms[kind][1]
		var part := Wounds.part_of(kind)
		if not parts.has(part) or not g["type"] in ["sphere", "capsule"]:
			continue
		var r := float(g["size"][0])
		var half := float(g["size"][1]) / 2.0 - r if g["type"] == "capsule" else 0.0
		if not _shapes.has(part):
			_shapes[part] = []
		_shapes[part].append([mi, g["type"], r, half])
		if JIGGLE.has(kind):
			_soft.append([part, mi, g, PackedVector3Array()])
	for a in parts:
		for b in parts:
			var p := _path(a, b)
			if not p.is_empty() and p.size() - 1 <= MAX_HOPS:
				_paths[a + ">" + b] = p


func _collect(node: Node, part: String, part_nodes: Dictionary) -> void:
	for c in node.get_children():
		if part_nodes.has(c):
			continue
		if c is MeshInstance3D and c.material_override is ShaderMaterial and _has_skin(c.material_override):
			var m := Style.own_material(c)
			_parts_mats[part].append(m)
			var nxt := m.next_pass
			while nxt is ShaderMaterial:
				if _has_skin(nxt):
					_parts_mats[part].append(nxt)
				nxt = nxt.next_pass
		_collect(c, part, part_nodes)


func _has_skin(m: ShaderMaterial) -> bool:
	var sh: Shader = m.shader
	if sh == null:
		return false
	if not _uses_skin.has(sh):
		var yes := false
		for u in sh.get_shader_uniform_list():
			if u["name"] == "skin_count":
				yes = true
				break
		_uses_skin[sh] = yes
	return _uses_skin[sh]


## The parts from `a` to `b` through the body tree ([] if not connected).
func _path(a: String, b: String) -> Array:
	var up_a := [a]
	while PARENT.has(up_a[-1]):
		up_a.append(PARENT[up_a[-1]])
	var up_b := [b]
	while PARENT.has(up_b[-1]):
		up_b.append(PARENT[up_b[-1]])
	for i in up_a.size():
		var j := up_b.find(up_a[i])
		if j >= 0:
			var p := up_a.slice(0, i + 1)
			var down := up_b.slice(0, j)
			down.reverse()
			return p + down
	return []


## Each Skin in `all` presses into the others (call once they're set up).
static func link(all: Array) -> void:
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--squash="):
			squash = arg.get_slice("=", 1) != "0"
		elif arg.begins_with("--jiggle="):
			jiggle_on = arg.get_slice("=", 1) != "0"
		elif arg.begins_with("--bulge-max="):
			bulge_max = float(arg.get_slice("=", 1))
	for sk in all:
		sk.others = all.filter(func(o): return o != sk).map(func(o): return weakref(o))


func reset() -> void:
	hits.clear()
	for tr in grip_tracks:
		tr["samples"].clear()
	for s in _soft:
		s[3] = PackedVector3Array()
	_t0 = 0.0


# ---------------------------------------------------------------------- sources

func add_hit(t: float, part: String, local: Vector3, smack: float, speed: float) -> void:
	if not parts.has(part):
		return
	var h := [t, part, local, smack, speed]
	var i := hits.size()
	while i > 0 and float(hits[i - 1][0]) > t:
		i -= 1
	hits.insert(i, h)


## A blow at world point `at` on `part`, now (the part as posed).
func add_hit_world(t: float, part: String, at: Vector3, smack: float, speed: float) -> void:
	if parts.has(part):
		add_hit(t, part, (parts[part] as Node3D).global_transform.affine_inverse() * at, smack, speed)


## A grip track (see the header); returns its index for push_grip.
func add_grip_track(dt: float, samples: Array = []) -> int:
	grip_tracks.append({"dt": dt, "samples": samples})
	return grip_tracks.size() - 1


## The next sample of track `k`: held on `part` with the anchor at world point
## `anchor` and the hand at `hand`, or part "" for not held.
func push_grip(k: int, part: String, anchor := Vector3.ZERO, hand := Vector3.ZERO) -> void:
	var s: Array = grip_tracks[k]["samples"]
	if part == "" or not parts.has(part):
		s.append(["", Vector3.ZERO, Vector3.ZERO])
	else:
		s.append([part, (parts[part] as Node3D).global_transform.affine_inverse() * anchor, hand - anchor])


## The soft geoms' centres through a replay's frames, for the jiggle.
func track_frames(frames: Array, dt: float) -> void:
	track_dt = dt
	_t0 = 0.0
	for s in _soft:
		var g: Dictionary = s[2]
		var k := int(g["body"])
		var gp: Array = g["pos"]
		var local := Vector3(gp[0], gp[1], gp[2])
		var out := PackedVector3Array()
		out.resize(frames.size())
		for i in frames.size():
			var q: Array = frames[i]["q"][k]
			var p: Array = frames[i]["p"][k]
			out[i] = Basis(Quaternion(q[0], q[1], q[2], q[3])) * local + Vector3(p[0], p[1], p[2])
		s[3] = out


## Note the soft geoms' centres now (labs, streaming), a sample per track_dt.
## A clock running backwards starts the record over.
func record(t: float) -> void:
	if _soft.is_empty():
		return
	var t_us := Time.get_ticks_usec()
	_record(t)
	prof["record_us"] += Time.get_ticks_usec() - t_us
	prof["record_n"] += 1


func _record(t: float) -> void:
	var n: int = (_soft[0][3] as PackedVector3Array).size()
	if n > 0 and t < _t0 + (n - 1) * track_dt - 1e-6:
		for s in _soft:
			s[3] = PackedVector3Array()
		n = 0
	if n == 0:
		_t0 = t
	if t + 1e-6 < _t0 + n * track_dt:
		return
	for s in _soft:
		var xs: PackedVector3Array = s[3]      # (a copy: packed arrays go by value)
		xs.append((s[1] as MeshInstance3D).global_transform.origin)
		s[3] = xs


# ---------------------------------------------------------------------- update

## Pose the skin at time `t` (s); the bodies must already be posed there.
func update(t: float) -> void:
	var t_us := Time.get_ticks_usec()
	prof["sources"] += _update(t)
	prof["update_us"] += Time.get_ticks_usec() - t_us
	prof["update_n"] += 1


## update(); returns how many sources it drew.
func _update(t: float) -> int:
	var ts := Time.get_ticks_usec()
	var sources: Array = []    # [weight, part, centre (world), dent (world), dent radius, ring amp, k, phase, ring decay]
	if strength > 0.0:
		_hit_sources(t, sources)
		_grip_sources(t, sources)
	prof["src_us"] = prof.get("src_us", 0) + Time.get_ticks_usec() - ts
	if sources.size() > MAX:
		sources.sort_custom(func(a, b): return a[0] > b[0])
		sources.resize(MAX)
	var tj := Time.get_ticks_usec()
	var jig := _jiggle(t) if strength > 0.0 and jiggle_on else {}
	prof["jig_us"] = prof.get("jig_us", 0) + Time.get_ticks_usec() - tj
	for part in _parts_mats:
		var mats: Array = _parts_mats[part]
		if mats.is_empty():
			continue
		var a := PackedVector4Array()
		var b := PackedVector4Array()
		var c := PackedVector4Array()
		var d := PackedVector4Array()
		for s in sources:
			var path: Array = _paths.get(str(s[1]) + ">" + part, [])
			if path.is_empty():
				continue
			var at: Vector3 = s[2]
			var travelled := 0.0
			var w0 := 1.0
			var fade := 1.0
			for i in range(1, path.size()):
				var jp := _joint(path[i - 1], path[i])
				travelled += at.distance_to(jp)
				at = jp
				if i > 1:
					w0 *= HOP_FADE
				fade = HOP_FADE
			var reach: float = maxf(float(s[4]), 4.0 * float(s[8]) if float(s[5]) != 0.0 else 0.0)
			if travelled > reach:
				continue
			var dent: Vector3 = s[3] * w0
			a.append(Vector4(at.x, at.y, at.z, travelled))
			b.append(Vector4(dent.x, dent.y, dent.z, s[4]))
			c.append(Vector4(float(s[5]) * w0, s[6], s[7], s[8]))
			d.append(Vector4(fade, HOP_FADE_LEN, 0.0, 0.0))
		if part in SQUASH:
			_set_squash(part, mats)
		var jg: Array = jig.get(part, [])
		var on := not a.is_empty() or not jg.is_empty()
		if not on and not _was_on.get(part, true):
			continue
		_was_on[part] = on
		for m in mats:
			var sm: ShaderMaterial = m
			sm.set_shader_parameter("skin_count", a.size())
			if not a.is_empty():
				sm.set_shader_parameter("skin_a", a)
				sm.set_shader_parameter("skin_b", b)
				sm.set_shader_parameter("skin_c", c)
				sm.set_shader_parameter("skin_d", d)
			if jg.is_empty():
				sm.set_shader_parameter("jiggle", Vector4.ZERO)
			else:
				sm.set_shader_parameter("jiggle", jg[0])
				sm.set_shader_parameter("jiggle_c", jg[1])
				sm.set_shader_parameter("jiggle_ax", jg[2])
				sm.set_shader_parameter("jiggle_f", jg[3])
	return sources.size()


## A shape's segment in the world now: [end, end, radius].
static func _seg(sh: Array) -> Array:
	var xf: Transform3D = (sh[0] as MeshInstance3D).global_transform
	var axis := xf.basis.y.normalized() * float(sh[3])
	return [xf.origin - axis, xf.origin + axis, float(sh[2])]


## The presses into soft `part` now, deepest first: [depth, a, b, c] (skin.gdshaderinc's squash_*).
func _squashes(part: String) -> Array:
	var out: Array = []
	if strength <= 0.0 or not squash:
		return out
	var firm: Array = []        # [shape, soft]
	var skip: Array = SQUASH_OWN_SKIP.get(part, [])
	for q in _shapes:
		if not q in skip:
			for sh in _shapes[q]:
				firm.append([sh, false])
	for w in others:
		var o = w.get_ref()
		if o == null:
			continue
		for q in o._shapes:
			for sh in o._shapes[q]:
				firm.append([sh, q in SQUASH])
	for mine in _shapes.get(part, []):
		var A := _seg(mine)
		for f in firm:
			var B := _seg(f[0])
			var cp := Geometry3D.get_closest_points_between_segments(A[0], A[1], B[0], B[1])
			var v: Vector3 = cp[1] - cp[0]
			var d := v.length()
			var pen: float = float(A[2]) + float(B[2]) - d
			if pen < SQUASH_MIN or d < 1e-5:
				continue
			var n := v / d
			var depth: float = pen * 0.5 if f[1] else pen      # two soft parts share it
			var c := Vector4(maxf(BULGE_BAND.x, BULGE_BAND.y * depth), (minf(BULGE_K * depth, bulge_max) if bulge_max > 0.0 else BULGE_K * depth) * strength, 0.0, 0.0)
			if f[1]:
				var at: Vector3 = cp[0] + n * (float(A[2]) - depth)
				out.append([depth, Vector4(at.x, at.y, at.z, 1.0), Vector4(n.x, n.y, n.z, 0.0), c])
			else:
				var b0: Vector3 = B[0]
				var b1: Vector3 = B[1]
				out.append([depth, Vector4(b0.x, b0.y, b0.z, 2.0), Vector4(b1.x, b1.y, b1.z, float(B[2])), c])
	out.sort_custom(func(x, y): return x[0] > y[0])
	if out.size() > SQUASH_MAX:
		out.resize(SQUASH_MAX)
	return out


func _set_squash(part: String, mats: Array) -> void:
	var sq := _squashes(part)
	if sq.is_empty() and not _squash_on.get(part, true):
		return
	_squash_on[part] = not sq.is_empty()
	var a := PackedVector4Array()
	var b := PackedVector4Array()
	var c := PackedVector4Array()
	for e in sq:
		a.append(e[1])
		b.append(e[2])
		c.append(e[3])
	for m in mats:
		var sm: ShaderMaterial = m
		sm.set_shader_parameter("squash_count", sq.size())
		if not sq.is_empty():
			sm.set_shader_parameter("squash_a", a)
			sm.set_shader_parameter("squash_b", b)
			sm.set_shader_parameter("squash_c", c)


## Where parts `a` and `b` (next to each other) meet: the child's origin.
func _joint(a: String, b: String) -> Vector3:
	var child: String = b if PARENT.get(b, "") == a else a
	return (parts[child] as Node3D).global_position


## The skin point on `part` nearest world point `x`, and the outward normal there.
func _surface(part: String, x: Vector3) -> Array:
	var best := INF
	var out := [x, Vector3.UP]
	for sh in _shapes.get(part, []):
		var xf: Transform3D = (sh[0] as MeshInstance3D).global_transform
		var axis := xf.basis.y.normalized() * float(sh[3])
		var on := Geometry3D.get_closest_point_to_segment(x, xf.origin - axis, xf.origin + axis)
		var v := x - on
		var dist := v.length() - float(sh[2])
		if dist < best:
			best = dist
			var n := v / v.length() if v.length() > 1e-6 else xf.basis.x.normalized()
			out = [on + n * float(sh[2]), n]
	return out


## Index of the first hit at or after time `t` (hits are kept by time).
func _first_hit(t: float) -> int:
	var lo := 0
	var hi := hits.size()
	while lo < hi:
		var mid := (lo + hi) >> 1
		if float(hits[mid][0]) < t:
			lo = mid + 1
		else:
			hi = mid
	return lo


func _hit_sources(t: float, sources: Array) -> void:
	for i in range(_first_hit(t - HIT_LIFE), hits.size()):
		var h: Array = hits[i]
		var age := t - float(h[0])
		if age > HIT_LIFE:
			continue
		if age < 0.0:
			break
		var part: String = h[1]
		var size := strength * _size(float(h[3]))
		var s := clampf(float(h[4]) / SMACK_SPEED, 0.0, 1.0)
		var at: Vector3 = (parts[part] as Node3D).global_transform * (h[2] as Vector3)
		var surf := _surface(part, at)
		var w := lerpf(DENT_W.x, DENT_W.y, s)
		var depth := DENT_MAX * size * _bump(age, w, DENT_ZETA)
		var tau := lerpf(RING_TAU.x, RING_TAU.y, s)
		var k := TAU / lerpf(RING_LAMBDA.x, RING_LAMBDA.y, s)
		var amp := RING_MAX * size * exp(-age / tau)
		var dent: Vector3 = -(surf[1] as Vector3) * depth
		sources.append([maxf(absf(depth), amp), part, surf[0], dent, lerpf(DENT_R.x, DENT_R.y, s),
			amp, k, k * lerpf(RING_SPEED.x, RING_SPEED.y, s) * age, RING_DECAY])


## How big a blow of smacking force `smack` (N) shows, 0..1.
static func _size(smack: float) -> float:
	return pow(clampf(smack / SMACK_FULL, 0.0, 1.0), SIZE_POW)


## A damped spring knocked from rest at 0, scaled to peak at 1.
static func _bump(age: float, w: float, zeta: float) -> float:
	var wd := w * sqrt(1.0 - zeta * zeta)
	var tp := atan2(wd, zeta * w) / wd
	return exp(-zeta * w * age) * sin(wd * age) / (exp(-zeta * w * tp) * sin(wd * tp))


func _grip_sources(t: float, sources: Array) -> void:
	for tr in grip_tracks:
		var dt: float = tr["dt"]
		var s: Array = tr["samples"]
		if s.is_empty() or t < 0.0:
			continue
		var i := mini(int(floor(t / dt)), s.size() - 1)
		if s[i][0] != "":
			var held := t - i * dt
			var j := i - 1
			while j >= 0 and s[j][0] != "" and held < GRIP_EASE:
				held += dt
				j -= 1
			var pull := _pull(s[i], smoothstep(0.0, GRIP_EASE, held))
			sources.append([pull[1].length(), s[i][0], pull[0], pull[1], _grip_r(pull[1].length()), 0.0, 0.0, 0.0, RING_DECAY])
			continue
		# just let go? spring back from the last held sample
		var back := int(ceil(SNAP_LIFE / dt))
		for j in range(i - 1, maxi(i - back, 0) - 1, -1):
			if s[j][0] == "":
				continue
			var age := t - (j + 1) * dt
			var pull := _pull(s[j], 1.0)
			var wd := SNAP_W * sqrt(1.0 - SNAP_ZETA * SNAP_ZETA)
			var dent: Vector3 = pull[1] * (exp(-SNAP_ZETA * SNAP_W * age) * cos(wd * age))
			var amp: float = SNAP_RING * (pull[1] as Vector3).length() * exp(-age / 0.15)
			var k := TAU / SNAP_LAMBDA
			sources.append([maxf(dent.length(), amp), s[j][0], pull[0], dent, _grip_r(pull[1].length()), amp, k, k * SNAP_SPEED * age, RING_DECAY])
			break


## The pulled patch's radius for a pull of `mag` m.
func _grip_r(mag: float) -> float:
	return GRIP_R + GRIP_SPREAD * maxf(mag - GRIP_SPREAD_FROM, 0.0)


## A held grip sample's [skin point (world), pull (world)], eased in by `ease`.
func _pull(sample: Array, ease: float) -> Array:
	var part: String = sample[0]
	var anchor: Vector3 = (parts[part] as Node3D).global_transform * (sample[1] as Vector3)
	var hand: Vector3 = anchor + (sample[2] as Vector3)
	var surf := _surface(part, anchor)
	var dir: Vector3 = hand - (surf[0] as Vector3)
	if dir.dot(surf[1]) < 0.002:
		dir = surf[1]
	var mag := minf((sample[2] as Vector3).length() + GRIP_INTO, grip_max) * ease * strength
	return [surf[0], dir.normalized() * mag]


## Each soft part's jiggle uniforms at `t`: part -> [jiggle, jiggle_c, jiggle_ax, jiggle_f].
func _jiggle(t: float) -> Dictionary:
	var out := {}
	for sd in _soft:
		var part: String = sd[0]
		var mi: MeshInstance3D = sd[1]
		var xs: PackedVector3Array = sd[3]
		var spec: Array = JIGGLE[part]
		var w := TAU * float(spec[0])
		var zeta := float(spec[1])
		var wd := w * sqrt(1.0 - zeta * zeta)
		var x := Vector3.ZERO
		var n := xs.size()
		var window := minf(JIGGLE_WINDOW, JIGGLE_FADED / (zeta * w))   # past it the spring has forgotten
		if n >= 3:
			var last := mini(int(floor((t - _t0) / track_dt)), n - 2)
			var first := maxi(1, last - int(window / track_dt))
			while last >= first and t - (_t0 + last * track_dt) < 0.0:
				last -= 1
			if last >= first:
				# the kernel exp(-zeta w age) sin(wd age) by a complex rotation per
				# sample back (age grows by track_dt), not exp and sin each time
				var age0 := t - (_t0 + last * track_dt)
				var mag := exp(-zeta * w * age0)
				var cr := mag * cos(wd * age0)
				var ci := mag * sin(wd * age0)
				var zm := exp(-zeta * w * track_dt)
				var zr := zm * cos(wd * track_dt)
				var zi := zm * sin(wd * track_dt)
				var acc := Vector3.ZERO
				for j in range(last, first - 1, -1):
					acc += (xs[j + 1] - 2.0 * xs[j] + xs[j - 1]) * ci
					var nr := cr * zr - ci * zi
					ci = cr * zi + ci * zr
					cr = nr
				x -= acc / (wd * track_dt)        # (Δ² x / dt²) · kernel / wd · dt
		for i in range(_first_hit(t - window), hits.size()):
			var h: Array = hits[i]
			var age := t - float(h[0])
			if age < 0.0:
				break
			if h[1] != part:
				continue
			var at: Vector3 = (parts[part] as Node3D).global_transform * (h[2] as Vector3)
			var surf := _surface(part, at)
			var kick := KICK * _size(float(h[3]))
			x -= (surf[1] as Vector3) * (kick * exp(-zeta * w * age) * sin(wd * age) / wd)
		x *= float(spec[2]) * strength
		var most := float(spec[3])
		var size := x.length()
		if size < JIGGLE_REST:
			continue               # at rest: leave the part's uniforms alone
		if size > 1e-6:
			x *= most * tanh(size / most) / size   # soft limit
		var xf := mi.global_transform
		var axis := xf.basis.y.normalized()
		var g: Dictionary = sd[2]
		var half := float(g["size"][1]) / 2.0 if g["type"] == "capsule" else float(g["size"][0])
		if int(spec[4]) == 1:
			x -= axis * x.dot(axis)                  # a limb's flesh sways across it, not along
		var front := ((parts[part] as Node3D).global_basis * Vector3.RIGHT).normalized()
		out[part] = [Vector4(x.x, x.y, x.z, float(spec[4])), Vector4(xf.origin.x, xf.origin.y, xf.origin.z, half),
			Vector4(axis.x, axis.y, axis.z, 0.0), Vector4(front.x, front.y, front.z, 0.0)]
	return out


# ---------------------------------------------------------------------- replays

## A Skin per wrestler prefix in `skins` (already set up) fed from a replay:
## each one's own "ripples" (or, in replays from before them, "impacts"), the
## opponent's holds on it, and its soft geoms' path through the frames.
static func from_replay(skins: Dictionary, data: Dictionary) -> void:
	var names: Array = data["bodies"]
	var dt := float(data.get("dt", 0.02))
	var fields: Array = data.get("grip_fields", [])
	var stride := fields.size()
	var ax := fields.find("ax")
	var px := fields.find("px")
	for pre in skins:
		skins[pre].track_frames(data["frames"], dt)
	for ev in data.get("events", []):
		var pre: String = ev.get("prefix", "")
		if skins.has(pre):
			var sk = skins[pre]
			var rips: Array = ev.get("ripples", [])
			var from_impacts: bool = rips.is_empty() and not ev.has("ripples")
			for r in (ev.get("impacts", []) if from_impacts else rips):
				var body := int(r.get("body", -1))
				if body < 0 or body >= names.size():
					continue
				var l: Array = r["local"]
				var smack := float(r.get("peak", 0.0) if from_impacts else r.get("smack", 0.0))
				sk.add_hit(float(r["t"]), str(names[body]).trim_prefix(pre), Vector3(l[0], l[1], l[2]),
					smack, float(r.get("speed", SMACK_SPEED)))
		if ax < 0 or px < 0:
			continue        # (replays from before the anchors were logged)
		var rows: Array = ev.get("grips", [])
		for h in 2:
			var per := {}  # held skin's prefix -> samples
			for q in skins:
				if q != pre:
					per[q] = []
			for row in rows:
				var body := int(row[h * stride])
				var held := str(names[body]) if body >= 0 and body < names.size() else ""
				for q in per:
					if held.begins_with(q):
						var o := h * stride
						per[q].append([held.trim_prefix(q), Vector3(row[o + ax], row[o + ax + 1], row[o + ax + 2]),
							Vector3(row[o + px], row[o + px + 1], row[o + px + 2])])
					else:
						per[q].append(["", Vector3.ZERO, Vector3.ZERO])
			for q in per:
				var any := false
				for smp in per[q]:
					if smp[0] != "":
						any = true
						break
				if any:
					skins[q].add_grip_track(dt, per[q])
