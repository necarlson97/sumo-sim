extends Node3D
## Sagari: the tassels tucked into the front of each wrestler's mawashi.
## Purely visual, like the gyoji (gyoji.gd): add this node under the replay
## viewer (main.tscn does) and it runs itself; remove it and nothing else
## changes. Each frame it reads the viewer's `replay` and `play_time` only.
##
## Each wrestler wears N tassels, every other one a little longer (LEN_ALT), in
## one of two styles:
##   stiff  each tassel a rigid rod: two point masses (top, tip) held at a
##          fixed distance. Rods have no spin, so nothing can roll.
##   rope   each tassel a chain of ROPE_POINTS point masses, neighbours held at
##          fixed distances, and every other one eased (ROPE_BEND) toward a
##          straight line between them, so the rope is limp but not shapeless.
## Either way each link is drawn as a capsule (no outline, the band in the same
## colour) and collides as a capsule of COLLIDE_R. Which is worn ("auto", the
## default): none in a training replay; in a bout (meta "east" / "west"), stiff
## for a Yokozuna, Ozeki, Sekiwake or Komusubi (by their roster rank) and rope
## for everyone else (really all makuuchi wear stiff ones, but this way the
## sagari vary). Z cycles: auto, all stiff, all rope, mixed (the first wrestler
## stiff, the second rope), none; start with
## `-- --sagari=auto|stiff|rope|mixed|none`.
##
## Attached: the tops are pinned to anchors on an arc across the front of the
## mawashi (its capsule from the replay, low down: ANCHOR_DROP), just inside
## it: the band (not drawn while worn) and the top TUCKED of each tassel are
## hidden in the belt and don't collide. Each tassel swings freely about its
## top (only a little drag, SWING_DRAG, toward moving with the body), knocking
## against the others and the wrestler's thighs as they walk. Detached: the
## pins go, and the tops are tied into a band instead: neighbours at their
## spacing, every other one kept from folding closer than BAND_FOLD of theirs
## and eased toward how the band would lie flat by BAND_STIFF (so it bends but
## doesn't crumple). Stiff tips are tied to their neighbours' tips and tops
## too (softly, COMB), at their distances as worn, making a strip of quads:
## stiff edgewise, so the rods stay splayed side by side as they were, but free
## to curl and twist like a curtain; ropes just hang off the band. It then
## falls and gets pushed and dragged around the clay by both wrestlers, its
## tassels still knocking against each other. Once it has lain still for
## SLEEP_STEPS with no wrestler near, it sleeps (costs nothing) until one comes
## near.
##
## Tearing off: while attached, the opponent's parts are watched. If, in one
## step, any one tassel is shoved harder than TEAR_FORCE (its points' mass x
## how far the opponent's parts pushed them / H^2), or it is jammed (its links
## left stretched or squashed by more than TEAR_STRAIN in all after solving,
## i.e. it is caught between things) for TEAR_HOLD steps while the opponent is
## touching it, the whole sagari comes off. The wearer's own body only pushes
## them about.
##
## For testing, X tears every sagari off at the current replay time;
## `-- --tear-sagari=S[,S...]` does it at replay times S. Tears are kept with
## the replay's time, like the gyoji's shoves.
##
## The simulation is position-based dynamics on the replay clock at a fixed
## step (as gyoji.gd), so pause, speed, stepping and --shot all work. A
## snapshot of the state is kept every SNAP_EVERY s of replay time; going back
## in time restarts from the latest snapshot before it instead of from 0.
##
## kesho_fringe.gd extends this for the kesho-mawashi's fringe (a set's tassel
## count is its own, "n"; it overrides the clock, pins and colliders).

const Style = preload("res://style.gd")
const DohyoShape = preload("res://dohyo_shape.gd")
const Roster = preload("res://roster_data.gd")

const H := 1.0 / 120.0                 # s per simulation step
const ITERATIONS := 6                  # constraint passes per step with a sagari off ...
const ITERATIONS_ROPE := 4             # ... with ropes on (contacts on the first and last only) ...
const ITERATIONS_ON := 2               # ... and with only stiff ones on (a pinned rod is solved exactly in one)
const GRAVITY := Vector3(0, -9.81, 0)
const MAX_STEPS := 2400                # per rendered frame, when catching up
const SNAP_EVERY := 1.0                # s of replay time between snapshots
const STYLES := ["auto", "stiff", "rope", "mixed", "none"]
const STIFF_RANKS := "YOSK"            # auto: roster rank letters (roster_data.gd RANKS) that wear stiff sagari

const N := 7                           # tassels per sagari
const ROPE_POINTS := 6                 # points per rope tassel (a stiff one has 2)
const ROPE_BEND := 0.05                # share per pass every other rope point is eased toward straight
const ROD_LEN := 0.65                  # tassel length, as a share of the thigh capsule's length ...
const LEN_ALT := 0.1                   # ... every other one this share longer, the rest this much shorter
const ROD_R := 0.013                   # m, drawn (and resting on the clay)
const COLLIDE_R := 0.018               # m, as a collider (fatter than drawn: fewer misses)
const TUCKED := 0.1                    # share of a worn tassel, from its top, inside the mawashi: it doesn't collide
const BAND_R := 0.012                  # m, the band's collider once detached ...
const BAND_SIZE := Vector2(0.04, 0.012) # ... and as drawn (then only): height, thickness
const MASS := 0.05                     # kg per tassel, shared between its points
const ANCHOR_DROP := 0.6               # anchors this share of the mawashi's radius below its middle ...
const ANCHOR_GAP := -0.01              # ... and this far (m) out from its surface (in: tucked into it)
const SIDE_ANGLE := 0.8                # rad round each end of the mawashi the arc reaches
const SPLAY := 0.14                    # rad the worn shape leans out from straight down (sets the dropped strip's shape)
const SWING_DRAG := 1.0                # 1/s: worn tassels' drag toward moving with the body (else they swing free)
const BAND_FOLD := 0.93                # detached: every other top no closer than this share of 2 spacings ...
const BAND_STIFF := 0.2                # ... and pulled this share per pass toward lying flat
const SLEEP_MOVE := 0.0005             # m: a dropped sagari whose points all move less than this a step ...
const SLEEP_STEPS := 30                # ... for this many steps, with no wrestler near, stops (until one comes near)
const COMB := 0.5                      # detached stiff: share of a tip's error to its neighbours closed per pass
const FRICTION_GROUND := 0.45          # share of the sliding undone per step on the clay
const FRICTION_BODY := 0.25            # share of a touching part's own movement passed on
const TEAR_FORCE := 12.0               # N on one tassel from the opponent in one step
const TEAR_STRAIN := 0.03              # m a tassel's links are left out of length in all, jammed ...
const TEAR_HOLD := 3                   # ... for this many steps running
const MAX_PUSH := 0.08                 # m one contact may move a point per pass

# the dohyo (as gyoji.gd)
static var CLAY_TOP := DohyoShape.value("clay_top_half")
static var CLAY_BASE := DohyoShape.value("clay_base_half")
static var CLAY_DEPTH := DohyoShape.value("clay_height")
static var BALE := DohyoShape.value("bale_radius")
static var _style := ""                # STYLES entry, kept across replays

var _data = null
var _ready_ok := false
var _frames: Array = []
var _dt := 0.02
var _ring := 2.275
var _flat := false
var _bodies: Array = []                # replay body index -> wrestler index
var _caps: Array = []                  # every wrestler geom as a capsule: {w, body, a, b, r}
# per wrestler: {prefix, pelvis, k (points per tassel), base (first point),
# lens, seg (link lengths), anchors / rest (local tops / tips), ...}
var _sets: Array = []
var _any_rope := false
var _tassels := 0                      # tassels in all sets (set w's are t0 .. t0 + n - 1)
var _collide_r := COLLIDE_R            # m, a tassel as a collider (fringe.gd: as drawn)
var _sleep_worn := false               # worn sets sleep too when still (fringe.gd: the wearer stands still)
var _tears: Array = []                 # replay times every sagari is torn off at (X / --tear-sagari)

# state (tassel i of wrestler w: points base + i k .. + k - 1, top first)
var _sim_t := 0.0
var _x := PackedVector3Array()
var _prev := PackedVector3Array()
var _v := PackedVector3Array()
var _rest_prev := PackedVector3Array() # per point, its rest spot at the last step (for its velocity)
var _attached: Array = []              # per wrestler
var _jam: PackedInt32Array = PackedInt32Array()   # per tassel (t0 + i): steps jammed running
var _still: PackedInt32Array = PackedInt32Array() # per wrestler: steps a dropped sagari has barely moved (asleep at SLEEP_STEPS)
var _wcache: Array = []                # per capsule: [a, b, r, da, db, w, lo, hi]
var _wcache_t := -1.0
var _snaps: Array = []                 # [{t, ...state}], in time order

# drawing
var _links: Array = []                 # per wrestler: MultiMeshInstance3D, a capsule per link
var _bands: Array = []                 # per wrestler: MultiMeshInstance3D


func _process(_delta: float) -> void:
	var host := get_parent()
	var data = host.get("replay") if host else null
	if not data is Dictionary or (data as Dictionary).get("frames", []).is_empty():
		for c in get_children():
			(c as Node3D).visible = false
		return
	if not is_same(data, _data):
		_setup(data)
	if not _ready_ok:
		return
	var t: float = maxf(float(host.get("play_time")), 0.0)
	if t < _sim_t - 1e-6:
		_rewind(t)
	var steps := 0
	while _sim_t + H <= t + 1e-9 and steps < MAX_STEPS:
		_step()
		steps += 1
		if _sim_t >= (_snaps.back()["t"] if not _snaps.is_empty() else 0.0) + SNAP_EVERY - 1e-6:
			_snaps.append(_snapshot())
	_draw(clampf((t - (_sim_t - H)) / H, 0.0, 1.0))


func key_hints() -> String:
	return "X drop sagari · Z sagari style"


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventKey and event.pressed and not event.echo:
		if event.keycode == KEY_X and _ready_ok:
			_add_tear(_sim_t)
		elif event.keycode == KEY_Z and _data != null:
			_style = STYLES[(STYLES.find(_style) + 1) % STYLES.size()]
			_build()


## The drawing style in use (STYLES; "" before the first replay), for snip.gd.
func style() -> String:
	return _style


## Every sagari torn off at replay time t. Snapshots after it are dropped, as
## the future they hold no longer happens.
func _add_tear(t: float) -> void:
	_tears.append(t)
	_snaps = _snaps.filter(func(s): return s["t"] <= t)


# ------------------------------------------------------------------ setup

func _setup(data: Dictionary) -> void:
	_data = data
	_tears.clear()
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--tear-sagari="):
			for s in arg.substr(14).split(","):
				_tears.append(float(s))
		elif arg.begins_with("--sagari=") and _style == "" and STYLES.has(arg.substr(9)):
			_style = arg.substr(9)
	if _style == "":
		_style = "auto"
	_frames = data["frames"]
	_dt = float(data["dt"])
	_ring = float(data.get("ring_radius", DohyoShape.value("ring_radius")))
	_flat = not DohyoShape.in_replay(data)
	_build()


## The sagari for the current replay and style, simulated from the start.
func _build() -> void:
	var data: Dictionary = _data
	_ready_ok = false
	var names: Array = data["bodies"]
	_bodies.clear()
	_bodies.resize(names.size())
	_bodies.fill(-1)
	_sets.clear()
	_caps.clear()
	var geoms := {}
	for g in data["geoms"]:
		geoms[str(g["name"])] = g
	var ids := {}                     # prefix -> roster id
	for f in data.get("faces", []):
		ids[str(f.get("prefix", ""))] = str(f.get("name", ""))
	_tassels = 0
	for i in names.size():
		var name := str(names[i])
		if not name.ends_with("_pelvis"):
			continue
		var prefix := name.trim_suffix("pelvis")
		if not (geoms.has(prefix + "mawashi") and geoms.has(prefix + "thigh_l")):
			continue
		var kind := _kind_for(data, ids.get(prefix, ""), _sets.size())
		if kind == "none":
			continue
		var rope := kind == "rope"
		var s := _build_set(prefix, i, geoms[prefix + "mawashi"], geoms[prefix + "thigh_l"], ROPE_POINTS if rope else 2)
		_add_set(s)
	_any_rope = _sets.any(func(s): return int(s["k"]) > 2)
	for k in _sets.size():
		for i in names.size():
			if str(names[i]).begins_with(_sets[k]["prefix"]):
				_bodies[i] = k
	for g in data["geoms"]:
		var w: int = _bodies[int(g["body"])] if int(g["body"]) < _bodies.size() else -1
		if w >= 0:
			var c := _geom_capsule(g)
			c["w"] = w
			_caps.append(c)
	_build_meshes()
	if _sets.is_empty():
		return
	_ready_ok = true
	_snaps.clear()
	_reset()
	_snaps.append(_snapshot())


## Append set s (its "n" tassels of "k" points), numbering its points and tassels on.
func _add_set(s: Dictionary) -> void:
	var last: Dictionary = _sets.back() if not _sets.is_empty() else {}
	s["base"] = int(last["base"]) + int(last["n"]) * int(last["k"]) if not last.is_empty() else 0
	s["t0"] = _tassels
	_tassels += int(s["n"])
	_sets.append(s)


## "stiff", "rope" or "none" for wrestler `id`, the n-th to get a sagari, in
## the current style.
func _kind_for(data: Dictionary, id: String, n: int) -> String:
	match _style:
		"stiff", "rope", "none":
			return _style
		"mixed":
			return "rope" if n % 2 == 1 else "stiff"
	var meta: Dictionary = data.get("meta", {})
	if not (meta.has("east") or meta.has("west")):
		return "none"                 # training (or anything that isn't a bout)
	var rank := str(Roster.load_entry("wrestlers", id).get("rank", ""))
	return "stiff" if rank != "" and STIFF_RANKS.contains(rank[0]) else "rope"


## One wrestler's sagari of k points per tassel, in their pelvis frame (+X
## forward, +Y up): the anchors on an arc round the front of the mawashi
## capsule (along Z), and each tassel's rest tip.
func _build_set(prefix: String, pelvis: int, maw: Dictionary, thigh: Dictionary, k: int) -> Dictionary:
	var r := float(maw["size"][0])
	var half := maxf(float(maw["size"][1]) * 0.5 - r, 0.0)   # the straight part, either side of the middle
	var c := Vector3(maw["pos"][0], maw["pos"][1], maw["pos"][2])
	var dy := ANCHOR_DROP * r
	var rho := sqrt(r * r - dy * dy) + ANCHOR_GAP   # the arc's radius at the anchors' height
	var reach := half + rho * SIDE_ANGLE
	var anchors: Array = []
	var rest: Array = []
	var length := ROD_LEN * float(thigh["size"][1])
	var lens := PackedFloat32Array()      # long, short, long, ... (the middle one long)
	var seg := PackedFloat32Array()       # each tassel's link length
	for i in N:
		lens.append(length * (1.0 + LEN_ALT * (1.0 if (i + (N >> 1)) % 2 == 0 else -1.0)))
		seg.append(lens[i] / float(k - 1))
	for i in N:
		var s := lerpf(-reach, reach, float(i) / float(N - 1))
		var p: Vector3
		var n: Vector3
		if absf(s) <= half:
			p = Vector3(rho, 0, s)
			n = Vector3(1, 0, 0)
		else:
			var a := (absf(s) - half) / rho
			n = Vector3(cos(a), 0, signf(s) * sin(a))
			p = Vector3(0, 0, signf(s) * half) + n * rho
		p += c + Vector3(0, -dy, 0)
		anchors.append(p)
		rest.append(p + (Vector3.DOWN * cos(SPLAY) + n * sin(SPLAY)) * lens[i])
	# the strip's shape once off: each quad (two neighbouring tassels) as worn
	var tip_gap := PackedFloat32Array()
	var diag_a := PackedFloat32Array()     # tip i to top i + 1
	var diag_b := PackedFloat32Array()     # tip i + 1 to top i
	for i in N - 1:
		tip_gap.append((rest[i] as Vector3).distance_to(rest[i + 1]))
		diag_a.append((rest[i] as Vector3).distance_to(anchors[i + 1]))
		diag_b.append((rest[i + 1] as Vector3).distance_to(anchors[i]))
	# ... and its band laid flat: quad by quad onto a plane, each next top
	# `spacing` from this top and diag_a from this tip, each next tip its length
	# from its top and tip_gap from this tip; band_flat[i] = top i to top i + 2 there
	var sp := (anchors[1] as Vector3).distance_to(anchors[0])
	var ft: Array = [Vector2.ZERO]
	var fp: Array = [Vector2(0, -lens[0])]
	for i in N - 1:
		var top := _circles(ft[i], sp, fp[i], diag_a[i], 1.0)
		ft.append(top)
		fp.append(_circles(top, lens[i + 1], fp[i], tip_gap[i], -1.0))
	var band_flat := PackedFloat32Array()
	for i in N - 2:
		band_flat.append((ft[i] as Vector2).distance_to(ft[i + 2]))
	var rgba: Array = maw["rgba"]
	return {"prefix": prefix, "pelvis": pelvis, "n": N, "k": k, "len": length, "lens": lens, "seg": seg,
		"anchors": anchors, "rest": rest, "spacing": sp, "band_flat": band_flat,
		"tip_gap": tip_gap, "diag_a": diag_a, "diag_b": diag_b,
		"tuck": minf(TUCKED * float(k - 1), 0.9),     # of a worn tassel's first link
		"mass": MASS / float(k), "color": Color(rgba[0], rgba[1], rgba[2])}


## Where circles round a (radius ra) and b (radius rb) cross, on the `side`
## (+1 / -1) of a -> b's left; the nearest point if they don't.
static func _circles(a: Vector2, ra: float, b: Vector2, rb: float, side: float) -> Vector2:
	var d := a.distance_to(b)
	if d < 1e-6:
		return a + Vector2(ra, 0)
	var u := (b - a) / d
	var x := clampf((d * d + ra * ra - rb * rb) / (2.0 * d), -ra, ra)
	var y := sqrt(maxf(ra * ra - x * x, 0.0))
	return a + u * x + Vector2(-u.y, u.x) * y * side


## A wrestler geom as a capsule in its body's frame: {body, a, b, r} (as gyoji.gd).
func _geom_capsule(g: Dictionary) -> Dictionary:
	var size: Array = g["size"]
	var q: Array = g["quat"]
	var p: Array = g["pos"]
	var xf := Transform3D(Basis(Quaternion(q[0], q[1], q[2], q[3])), Vector3(p[0], p[1], p[2]))
	var r: float
	var half := Vector3.ZERO
	match str(g["type"]):
		"capsule":
			r = size[0]
			half = Vector3(0, maxf(float(size[1]) * 0.5 - r, 0.0), 0)
		"box":
			r = minf(size[1], size[2]) * 0.5
			half = Vector3(maxf(float(size[0]) * 0.5 - r, 0.0), 0, 0)
		_:
			r = size[0]
	return {"body": int(g["body"]), "a": xf * (-half), "b": xf * half, "r": r}


func _build_meshes() -> void:
	for c in get_children():
		c.queue_free()
	_links.clear()
	_bands.clear()
	for s in _sets:
		var k: int = s["k"]
		var n: int = s["n"]
		var cap := CapsuleMesh.new()
		cap.radius = ROD_R
		cap.height = float(s["len"]) / float(k - 1) + 2.0 * ROD_R      # scaled to each link's length
		cap.radial_segments = 12
		cap.rings = 2
		var mm := MultiMesh.new()
		mm.transform_format = MultiMesh.TRANSFORM_3D
		mm.mesh = cap
		mm.instance_count = n * (k - 1)
		var mi := MultiMeshInstance3D.new()
		mi.multimesh = mm
		mi.material_override = Style.toon(s["color"], 0.0, true)     # no outline; a body's (outline_through.gdshader)
		add_child(mi)
		_links.append(mi)
		var box := BoxMesh.new()
		box.size = Vector3(1, 1, 1)
		var bm := MultiMesh.new()
		bm.transform_format = MultiMesh.TRANSFORM_3D
		bm.mesh = box
		bm.instance_count = maxi(n - 1, 1)
		var bi := MultiMeshInstance3D.new()
		bi.multimesh = bm
		bi.material_override = mi.material_override          # the band in the same
		add_child(bi)
		_bands.append(bi)


# ------------------------------------------------------------------ replay

func _body_xf(k: int, i0: int, i1: int, a: float) -> Transform3D:
	var fa: Dictionary = _frames[i0]
	var fb: Dictionary = _frames[i1]
	var pa: Array = fa["p"][k]
	var pb: Array = fb["p"][k]
	var qa: Array = fa["q"][k]
	var qb: Array = fb["q"][k]
	var q := Quaternion(qa[0], qa[1], qa[2], qa[3]).slerp(Quaternion(qb[0], qb[1], qb[2], qb[3]), a)
	return Transform3D(Basis(q), Vector3(pa[0], pa[1], pa[2]).lerp(Vector3(pb[0], pb[1], pb[2]), a))


func _frame_at(t: float) -> Array:
	var f := clampf(t / _dt, 0.0, float(_frames.size() - 1))
	var i0 := int(floor(f))
	return [i0, mini(i0 + 1, _frames.size() - 1), f - i0]


## Every wrestler part as a world capsule at time t: [a, b, r, how far a and b
## moved since the last step (zero unless that cache was the step before),
## wrestler, and its bounds grown by COLLIDE_R (lo, hi)].
func _cache_wrestlers(t: float) -> void:
	var fr := _frame_at(t)
	var old := _wcache if absf(_wcache_t - (t - H)) < 1e-6 else []
	_wcache_t = t
	var xfs := {}
	var out: Array = []
	for k in _caps.size():
		var c: Dictionary = _caps[k]
		var b: int = c["body"]
		if not xfs.has(b):
			xfs[b] = _body_xf(b, fr[0], fr[1], fr[2])
		var xf: Transform3D = xfs[b]
		var a: Vector3 = xf * (c["a"] as Vector3)
		var e: Vector3 = xf * (c["b"] as Vector3)
		var da := Vector3.ZERO
		var db := Vector3.ZERO
		if k < old.size():
			da = a - (old[k][0] as Vector3)
			db = e - (old[k][1] as Vector3)
		var rr := Vector3.ONE * (float(c["r"]) + _collide_r)
		out.append([a, e, float(c["r"]), da, db, int(c["w"]), a.min(e) - rr, a.max(e) + rr])
	_wcache = out


func _pelvis_xf(w: int, t: float) -> Transform3D:
	var fr := _frame_at(t)
	return _body_xf(_sets[w]["pelvis"], fr[0], fr[1], fr[2])


## Point m of tassel i's rest spot in the pelvis frame (straight from the
## anchor to the rest tip).
func _rest_local(s: Dictionary, i: int, m: int) -> Vector3:
	var a: Vector3 = s["anchors"][i]
	return a.lerp(s["rest"][i], float(m) / float(int(s["k"]) - 1))


# ------------------------------------------------------------------ simulation

func _reset() -> void:
	_sim_t = _start_t()
	var last: Dictionary = _sets.back()
	var n: int = int(last["base"]) + int(last["n"]) * int(last["k"])
	_x.resize(n)
	_prev.resize(n)
	_v.resize(n)
	_rest_prev.resize(n)
	_jam.resize(_tassels)
	_jam.fill(0)
	_still.resize(_sets.size())
	_still.fill(0)
	_attached.clear()
	_wcache = []
	_wcache_t = -1.0
	for w in _sets.size():
		_attached.append(true)
		var s: Dictionary = _sets[w]
		var k: int = s["k"]
		var xf := _pelvis_xf(w, _sim_t)
		for i in int(s["n"]):
			for m in k:
				var p: int = int(s["base"]) + i * k + m
				_x[p] = xf * _rest_local(s, i, m)
				_v[p] = Vector3.ZERO
				_rest_prev[p] = _x[p]
	_prev = _x.duplicate()


## The simulation's start time (fringe.gd: when its clock began).
func _start_t() -> float:
	return 0.0


func _snapshot() -> Dictionary:
	return {"t": _sim_t, "x": _x.duplicate(), "prev": _prev.duplicate(), "v": _v.duplicate(),
		"rest_prev": _rest_prev.duplicate(), "attached": _attached.duplicate(), "jam": _jam.duplicate(), "still": _still.duplicate(),
		"wcache": _wcache.duplicate(true), "wcache_t": _wcache_t}


## Back to the latest snapshot at or before t (the first is always at 0).
func _rewind(t: float) -> void:
	while _snaps.size() > 1 and _snaps.back()["t"] > t + 1e-6:
		_snaps.pop_back()
	if _snaps.is_empty():
		_reset()
		_snaps.append(_snapshot())
		return
	var s: Dictionary = _snaps.back()
	_sim_t = s["t"]
	_x = (s["x"] as PackedVector3Array).duplicate()
	_prev = (s["prev"] as PackedVector3Array).duplicate()
	_v = (s["v"] as PackedVector3Array).duplicate()
	_rest_prev = (s["rest_prev"] as PackedVector3Array).duplicate()
	_attached = (s["attached"] as Array).duplicate()
	_jam = (s["jam"] as PackedInt32Array).duplicate()
	_still = (s["still"] as PackedInt32Array).duplicate()
	_wcache = (s["wcache"] as Array).duplicate(true)
	_wcache_t = s["wcache_t"]


func _step() -> void:
	var t := _sim_t + H
	for tt in _tears:
		if tt >= _sim_t - 1e-9 and tt < t - 1e-9:
			for w in _sets.size():
				_attached[w] = false
	_cache_wrestlers(t)

	# drives: gravity, and a little drag on worn tassels toward moving with the body
	var n := _x.size()
	var acc := PackedVector3Array()
	acc.resize(n)
	acc.fill(GRAVITY)
	var anchors := PackedVector3Array()   # per tassel, worn
	anchors.resize(_tassels)
	for w in _sets.size():
		if not _attached[w]:
			continue
		var xf := _pelvis_xf(w, t)
		var s: Dictionary = _sets[w]
		var k: int = s["k"]
		for i in int(s["n"]):
			var top: int = int(s["base"]) + i * k
			anchors[int(s["t0"]) + i] = xf * (s["anchors"][i] as Vector3)
			for m in range(1, k):
				var rest: Vector3 = xf * _rest_local(s, i, m)
				var rv := (rest - _rest_prev[top + m]) / H
				_rest_prev[top + m] = rest
				acc[top + m] += (rv - _v[top + m]) * SWING_DRAG

	# integrate
	_prev = _x.duplicate()
	for p in n:
		_v[p] = (_v[p] + acc[p] * H) * 0.999
		_x[p] += _v[p] * H
	for w in _sets.size():
		if _attached[w]:
			var s: Dictionary = _sets[w]
			for i in int(s["n"]):
				_x[int(s["base"]) + i * int(s["k"])] = anchors[int(s["t0"]) + i]

	# constraints and contacts
	var pushed := PackedFloat32Array()   # per tassel: how far the opponent moved it this step
	pushed.resize(_tassels)
	var awake: Array = []
	for w in _sets.size():
		if _still[w] < SLEEP_STEPS or _wrestler_near(w):
			awake.append(w)
		else:
			for p in _points(w):    # asleep: put back where it lay
				_x[p] = _prev[p]
	var passes := ITERATIONS if _attached.has(false) else ITERATIONS_ROPE if _any_rope else ITERATIONS_ON
	for it in passes:
		for w in awake:
			_solve_set(w)
		if it == 0 or it == passes - 1 or (it == passes >> 1 and not _any_rope):
			for w in awake:
				_collide_wrestlers(w, pushed, it == 0)
				_collide_tassels(w)
		for w in awake:
			var b0: int = _sets[w]["base"]
			for p in range(b0, b0 + int(_sets[w]["n"]) * int(_sets[w]["k"])):
				_collide_ground(p, it == passes - 1)

	for p in n:
		_v[p] = (_x[p] - _prev[p]) / H
	for w in _sets.size():
		if _attached[w] and not _sleep_worn:
			continue
		var moved := 0.0
		for p in _points(w):
			moved = maxf(moved, _x[p].distance_squared_to(_prev[p]))
		_still[w] = _still[w] + 1 if moved < SLEEP_MOVE * SLEEP_MOVE else 0

	# tearing off
	for w in _sets.size():
		if not _attached[w]:
			continue
		var s: Dictionary = _sets[w]
		var k: int = s["k"]
		var seg: PackedFloat32Array = s["seg"]
		var tear := false
		for i in int(s["n"]):
			var j: int = int(s["t0"]) + i
			var top: int = int(s["base"]) + i * k
			var strain := 0.0
			for m in k - 1:
				strain += absf(_x[top + m].distance_to(_x[top + m + 1]) - seg[i])
			if pushed[j] > 0.0 and strain > TEAR_STRAIN:
				_jam[j] += 1
			else:
				_jam[j] = 0
			if float(s["mass"]) * pushed[j] / (H * H) > TEAR_FORCE or _jam[j] >= TEAR_HOLD:
				tear = true
		if tear:
			_attached[w] = false
	_sim_t = t


## Wrestler w's point indices.
func _points(w: int) -> Array:
	var s: Dictionary = _sets[w]
	return range(int(s["base"]), int(s["base"]) + int(s["n"]) * int(s["k"]))


## The tassels (and, detached, the band and the stiff comb), one pass.
func _solve_set(w: int) -> void:
	var s: Dictionary = _sets[w]
	var k: int = s["k"]
	var base: int = s["base"]
	var seg: PackedFloat32Array = s["seg"]
	var attached: bool = _attached[w]
	var nt: int = s["n"]
	for i in nt:
		var top := base + i * k
		_link(top, top + 1, seg[i], 1.0, not attached)     # worn, the top is pinned
		for m in range(1, k - 1):
			_link(top + m, top + m + 1, seg[i], 1.0, true)
		for m in k - 2:                                    # rope: eased toward straight
			_link(top + m, top + m + 2, 2.0 * seg[i], ROPE_BEND, m > 0 or not attached)
	if attached:
		return
	var sp: float = s["spacing"]
	for i in nt - 1:
		_link(base + i * k, base + (i + 1) * k, sp, 1.0, true)
	for i in nt - 2:
		var a := base + i * k
		var b := base + (i + 2) * k
		if _x[a].distance_to(_x[b]) < BAND_FOLD * 2.0 * sp:
			_link(a, b, BAND_FOLD * 2.0 * sp, 1.0, true)
		else:
			_link(a, b, (s["band_flat"] as PackedFloat32Array)[i], BAND_STIFF, true)
	if k == 2:
		var tip_gap: PackedFloat32Array = s["tip_gap"]
		var diag_a: PackedFloat32Array = s["diag_a"]
		var diag_b: PackedFloat32Array = s["diag_b"]
		for i in nt - 1:
			var top := base + i * 2
			_link(top + 1, top + 2, diag_a[i], COMB, true)
			_link(top + 3, top, diag_b[i], COMB, true)
			_link(top + 1, top + 3, tip_gap[i], COMB, true)


## Points a and b to `rest` apart (closing `share` of the error); a stays put
## unless `both` (a worn top is pinned).
func _link(a: int, b: int, rest: float, share: float, both: bool) -> void:
	var d := _x[b] - _x[a]
	var len := d.length()
	if len < 1e-6:
		return
	var c := d * ((len - rest) / len * share)
	if both:
		_x[a] += c * 0.5
		_x[b] -= c * 0.5
	else:
		_x[b] -= c


## Each tassel's bounds (grown by COLLIDE_R), and with `band` (detached) the
## band piece to the next top in them too.
func _tassel_bounds(w: int, band: bool) -> Array:
	var s: Dictionary = _sets[w]
	var k: int = s["k"]
	var base: int = s["base"]
	var nt: int = s["n"]
	var lo := PackedVector3Array()
	var hi := PackedVector3Array()
	lo.resize(nt)
	hi.resize(nt)
	for i in nt:
		var top := base + i * k
		var l := _x[top]
		var h := _x[top]
		for m in range(1, k):
			l = l.min(_x[top + m])
			h = h.max(_x[top + m])
		if band and i + 1 < nt:
			l = l.min(_x[top + k])
			h = h.max(_x[top + k])
		var g := Vector3.ONE * _collide_r
		lo[i] = l - g
		hi[i] = h + g
	return [lo, hi]


static func _apart(alo: Vector3, ahi: Vector3, blo: Vector3, bhi: Vector3) -> bool:
	return alo.x > bhi.x or alo.y > bhi.y or alo.z > bhi.z or ahi.x < blo.x or ahi.y < blo.y or ahi.z < blo.z


## Tassels knock against each other (worn, their pinned tops stay put).
func _collide_tassels(w: int) -> void:
	var s: Dictionary = _sets[w]
	var k: int = s["k"]
	var base: int = s["base"]
	var free := 0.0 if _attached[w] else 1.0
	var reach := 2.0 * _collide_r
	var nt: int = s["n"]
	var b := _tassel_bounds(w, false)
	var lo: PackedVector3Array = b[0]
	var hi: PackedVector3Array = b[1]
	for i in nt:
		for j in range(i + 1, nt):
			if _apart(lo[i], hi[i], lo[j], hi[j]):
				continue
			for ma in k - 1:
				var a := base + i * k + ma
				for mb in k - 1:
					var c := base + j * k + mb
					var cp := Geometry3D.get_closest_points_between_segments(_x[a], _x[a + 1], _x[c], _x[c + 1])
					var d := cp[0] - cp[1]
					var l2 := d.length_squared()
					if l2 >= reach * reach:
						continue
					var l := sqrt(l2)
					var n := d / l if l > 1e-6 else Vector3.UP
					var u := _along(a, a + 1, cp[0])
					var v := _along(c, c + 1, cp[1])
					var wa := (1.0 - u) * (free if ma == 0 else 1.0)
					var wc := (1.0 - v) * (free if mb == 0 else 1.0)
					var denom := wa * wa + u * u + wc * wc + v * v
					if denom < 0.04:      # touching right by the pinned tops: leave it to the pins
						continue
					var lam := minf((reach - l) / denom, MAX_PUSH)
					_x[a] += n * (lam * wa)
					_x[a + 1] += n * (lam * u)
					_x[c] -= n * (lam * wc)
					_x[c + 1] -= n * (lam * v)


## Where along segment a -> b a point lies, 0 .. 1.
func _along(a: int, b: int, p: Vector3) -> float:
	var seg := _x[b] - _x[a]
	if seg.length_squared() < 1e-9:
		return 0.0
	return clampf((p - _x[a]).dot(seg) / seg.length_squared(), 0.0, 1.0)


## Whether any wrestler part is within reach of wrestler w's sagari (to wake it).
func _wrestler_near(w: int) -> bool:
	var pts := _points(w)
	var lo := _x[pts[0]]
	var hi := _x[pts[0]]
	for p in pts:
		lo = lo.min(_x[p])
		hi = hi.max(_x[p])
	lo -= Vector3.ONE * 0.05
	hi += Vector3.ONE * 0.05
	for c in _wcache:
		if not _apart(c[6], c[7], lo, hi):
			return true
	return false


## Wrestler parts push the tassels (and a dropped band) out of them, and drag
## them along a little. Contacts from the opponent count toward tearing off.
func _collide_wrestlers(w: int, pushed: PackedFloat32Array, first: bool) -> void:
	var s: Dictionary = _sets[w]
	var k: int = s["k"]
	var base: int = s["base"]
	var tuck: float = s["tuck"]
	var attached: bool = _attached[w]
	var nt: int = s["n"]
	var t0: int = s["t0"]
	var b := _tassel_bounds(w, not attached)
	var tlo: PackedVector3Array = b[0]
	var thi: PackedVector3Array = b[1]
	var lo := tlo[0]
	var hi := thi[0]
	for i in nt:
		lo = lo.min(tlo[i])
		hi = hi.max(thi[i])
	for c in _wcache:
		var clo: Vector3 = c[6]
		var chi: Vector3 = c[7]
		if _apart(clo, chi, lo, hi):
			continue
		var count: bool = attached and int(c[5]) != w
		for i in nt:
			if _apart(clo, chi, tlo[i], thi[i]):
				continue
			var top := base + i * k
			for m in k - 1:
				if k > 2 and _apart(clo, chi, _x[top + m].min(_x[top + m + 1]), _x[top + m].max(_x[top + m + 1])):
					continue
				var pin := attached and m == 0
				_push_segment(top + m, top + m + 1, _collide_r, c, pin, tuck if pin else 0.0, count, pushed, t0 + i, first)
			if not attached and i + 1 < nt:
				_push_segment(top, top + k, BAND_R, c, false, 0.0, false, pushed, t0 + i, first)


## Segment i -> j (radius ri) out of capsule c. With `pinned`, i doesn't move,
## and the first `tuck` of the segment (inside the mawashi) is out of reach.
func _push_segment(i: int, j: int, ri: float, c: Array, pinned: bool, tuck: float, count: bool,
		pushed: PackedFloat32Array, tassel: int, drag: bool) -> void:
	var from := _x[i].lerp(_x[j], tuck)
	var cp := Geometry3D.get_closest_points_between_segments(from, _x[j], c[0], c[1])
	var d := cp[0] - cp[1]
	var reach: float = ri + float(c[2])
	var dist := d.length_squared()
	if dist >= reach * reach:
		return
	dist = sqrt(dist)
	var n := d / dist if dist > 1e-6 else Vector3.UP
	var u := _along(i, j, cp[0])
	var wi := 0.0 if pinned else 1.0 - u
	var wj := u
	var denom := wi * wi + wj * wj
	if denom < 0.04:          # touching right by a pinned top: leave it to the pin
		return
	var lam := minf((reach - dist) / denom, MAX_PUSH)
	# the part's own movement at the contact, of which a share drags the tassel along
	var cs: Vector3 = c[1] - c[0]
	var v := 0.0 if cs.length_squared() < 1e-9 else clampf((cp[1] - (c[0] as Vector3)).dot(cs) / cs.length_squared(), 0.0, 1.0)
	var moved: Vector3 = (c[3] as Vector3).lerp(c[4], v)
	var slide := Vector3.ZERO
	if drag:
		var own := (_x[i] - _prev[i]).lerp(_x[j] - _prev[j], u)
		slide = (moved - own)
		slide = (slide - n * slide.dot(n)) * FRICTION_BODY
	var di := (n * lam + slide) * wi
	var dj := (n * lam + slide) * wj
	_x[i] += di
	_x[j] += dj
	if count:
		pushed[tassel] += di.length() + dj.length()


static func _ground(x: float, z: float) -> float:
	return DohyoShape.ground_y(x, z)


## The clay (and its slopes) and the ring of bales, with some friction (once a
## step, on the last pass); on a flat-floor replay just the floor.
func _collide_ground(k: int, friction: bool) -> void:
	var p := _x[k]
	var r := ROD_R
	if p.y > r + BALE:        # above the clay and the bales (the clay is highest, 0, inside)
		return
	var g := (0.0 if _flat else _ground(p.x, p.z)) + r
	if p.y < g:
		p.y = g
	if friction and p.y < g + 1e-4:    # resting on it (earlier passes lifted it there)
		p.x = lerpf(p.x, _prev[k].x, FRICTION_GROUND)
		p.z = lerpf(p.z, _prev[k].z, FRICTION_GROUND)
	var flat := Vector2(p.x, p.z)
	var dist := flat.length()
	if dist > 1e-4 and not _flat:
		var c := flat / dist * DohyoShape.bale_centre(_ring, p.x, p.z)
		var off := p - Vector3(c.x, 0.0, c.y)
		var ol := off.length()
		if ol < r + BALE and ol > 1e-6:
			p += off / ol * (r + BALE - ol)
	_x[k] = p


# ------------------------------------------------------------------ drawing

func _draw(alpha: float) -> void:
	for w in _sets.size():
		var s: Dictionary = _sets[w]
		var k: int = s["k"]
		var base: int = s["base"]
		var nt: int = s["n"]
		var p := PackedVector3Array()
		p.resize(nt * k)
		for q in nt * k:
			p[q] = _prev[base + q].lerp(_x[base + q], alpha)
		var fwd := _pelvis_xf(w, _sim_t).basis.x.normalized()
		var mm: MultiMesh = (_links[w] as MultiMeshInstance3D).multimesh
		var seg: PackedFloat32Array = s["seg"]
		var full: float = float(s["len"]) / float(k - 1) + 2.0 * ROD_R
		for i in nt:
			for m in k - 1:
				var a := p[i * k + m]
				var b := p[i * k + m + 1]
				var basis := _basis_along(b - a, fwd)
				basis.y *= (seg[i] + 2.0 * ROD_R) / full
				mm.set_instance_transform(i * (k - 1) + m, Transform3D(basis, (a + b) * 0.5))
		# the band: a flat strip through the tops, its face toward the tassels' side
		var bm: MultiMesh = (_bands[w] as MultiMeshInstance3D).multimesh
		var sp: float = s["spacing"]
		for i in nt - 1:
			var a := p[i * k]
			var b := p[(i + 1) * k]
			var along := b - a
			var down := ((p[i * k + 1] - a) + (p[(i + 1) * k + 1] - b)) * 0.5
			var y := along.normalized() if along.length() > 1e-6 else Vector3.RIGHT
			var out := y.cross(down).normalized()
			if out.length() < 0.5:
				out = fwd
			var x := y.cross(out).normalized()
			var basis := Basis(x * BAND_SIZE.x, y * maxf(along.length(), sp * 0.5), out * BAND_SIZE.y)
			bm.set_instance_transform(i, Transform3D(basis, (a + b) * 0.5))
	for c in get_children():
		(c as Node3D).visible = true
	for w in _sets.size():       # worn, the band is inside the mawashi
		(_bands[w] as Node3D).visible = not _attached[w]


## A basis with Y along `dir` (unit length), the rest picked off `hint`.
static func _basis_along(dir: Vector3, hint: Vector3) -> Basis:
	var y := dir.normalized() if dir.length() > 1e-6 else Vector3.DOWN
	var z := hint - y * hint.dot(y)
	if z.length() < 1e-4:
		z = Vector3.FORWARD - y * Vector3.FORWARD.dot(y)
	z = z.normalized()
	return Basis(y.cross(z), y, z)
