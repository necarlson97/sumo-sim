extends "res://sagari.gd"
## The fringe along a kesho-mawashi's hem (kesho_mawashi.gd `fit(..., fringe)`),
## simulated as sagari: sagari.gd's rope tassels, worn (tops pinned along the
## hem, just up inside it), knocking against each other and the wearer's legs,
## resting on the clay if they reach it. FRINGE_LEN long, as thick as a sagari
## (ROD_R), as many as fit along the hem side by side without overlapping, in
## the hem band's colour. They collide as drawn (not sagari's fatter COLLIDE_R),
## so neighbours just touch.
##
## Not a replay's: the wearer is a posed_wrestler.gd, and the pins and leg
## colliders are read off its nodes. top_level, so its frame is the world's
## wherever it is parented. The clock is its own: _process, or set_time(t)
## (shows; the dohyo-iri calls it on its group's children). The wearer stands
## still, so once settled it sleeps (sagari.gd `_sleep_worn`) until their legs
## move; a jump in time doesn't replay the gap, it just carries on from there.

const FRINGE_LEN := 0.10               # m a strand hangs below the hem, to the tip
const FRINGE_OVERLAP := 0.002          # m of a strand's top up inside the hem
const FRINGE_POINTS := 4               # points per strand
const FRINGE_GAP := 1.0                # centre spacing, as a share of a strand's width (1: touching)
const FRINGE_TUCK := 0.3               # share of the first link, from the top, that doesn't collide
const LEGS := ["thigh_l", "thigh_r", "shin_l", "shin_r", "foot_l", "foot_r"]
const JUMP := 0.5                      # s: a clock jump bigger than this isn't simulated

var _wearer                            # posed_wrestler.gd
var _clocked := false


## `w`: the posed wrestler; `hem`: points along the hem's lower edge, mid-
## thickness, in their pelvis frame, side to side; `color`: the strands'.
func setup(w, hem: PackedVector3Array, color: Color) -> void:
	top_level = true
	transform = Transform3D.IDENTITY
	_wearer = w
	_collide_r = ROD_R
	_sleep_worn = true
	_flat = false
	_ring = DohyoShape.value("ring_radius")
	_sets.clear()
	_tassels = 0

	# as many strands as fit along the hem, centres FRINGE_GAP widths apart
	var arc := PackedFloat32Array([0.0])
	for i in range(1, hem.size()):
		arc.append(arc[i - 1] + hem[i].distance_to(hem[i - 1]))
	var total := arc[hem.size() - 1]
	var width := 2.0 * ROD_R * FRINGE_GAP
	var n := maxi(int(floor((total - 2.0 * ROD_R) / width)) + 1, 2)
	var sp := (total - 2.0 * ROD_R) / float(n - 1)
	var down: Vector3 = (w.pelvis.global_transform.basis.inverse() * Vector3.DOWN).normalized()
	var k := FRINGE_POINTS
	var length := FRINGE_LEN + FRINGE_OVERLAP - 2.0 * ROD_R   # top cap's centre to the tip cap's
	var anchors: Array = []
	var rest: Array = []
	var lens := PackedFloat32Array()
	var seg := PackedFloat32Array()
	var j := 0
	for i in n:
		var s := ROD_R + sp * i
		while j < hem.size() - 2 and arc[j + 1] < s:
			j += 1
		var p := hem[j].lerp(hem[j + 1], clampf((s - arc[j]) / maxf(arc[j + 1] - arc[j], 1e-9), 0.0, 1.0))
		var top := p + down * (ROD_R - FRINGE_OVERLAP)   # the top cap's crown just up inside the hem
		anchors.append(top)
		rest.append(top + down * length)
		lens.append(length)
		seg.append(length / float(k - 1))
	_add_set({"prefix": "", "pelvis": -1, "n": n, "k": k, "len": length, "lens": lens, "seg": seg,
		"anchors": anchors, "rest": rest, "spacing": sp, "band_flat": PackedFloat32Array(),
		"tip_gap": PackedFloat32Array(), "diag_a": PackedFloat32Array(), "diag_b": PackedFloat32Array(),
		"tuck": FRINGE_TUCK, "mass": MASS / float(k), "color": color})
	_any_rope = k > 2

	# the legs, as capsules in their parts' frames (sagari.gd _geom_capsule's shapes)
	_caps.clear()
	for kind in LEGS:
		if not w.geoms.has(kind):
			continue
		var g: Dictionary = w.geoms[kind][1]
		var size: Array = g["size"]
		var c := {"node": w.geoms[kind][0]}
		match str(g["type"]):
			"capsule":
				c["r"] = float(size[0])
				c["axis"] = 1
				c["half"] = maxf(float(size[1]) * 0.5 - float(size[0]), 0.0)
			"box":
				c["r"] = minf(size[1], size[2]) * 0.5
				c["axis"] = 0
				c["half"] = maxf(float(size[0]) * 0.5 - float(c["r"]), 0.0)
			_:
				c["r"] = float(size[0])
				c["axis"] = 1
				c["half"] = 0.0
		_caps.append(c)
	_build_meshes()
	_ready_ok = true
	_snaps.clear()
	_reset()


func _unhandled_input(_event: InputEvent) -> void:
	pass                                   # no X / Z: they're the sagari's


func _process(delta: float) -> void:
	if not _ready_ok:
		return
	if not _clocked:
		_advance_to(_sim_t + delta)


## The fringe at show time t.
func set_time(t: float) -> void:
	_clocked = true
	if _ready_ok:
		_advance_to(t)


func _advance_to(t: float) -> void:
	if t < _sim_t - 1e-6 or t > _sim_t + JUMP:
		_sim_t = t                         # a jump: carry on from here as it lies
		_prev = _x.duplicate()
	var steps := 0
	while _sim_t + H <= t + 1e-9 and steps < MAX_STEPS:
		_step()
		steps += 1
	_draw(clampf((t - (_sim_t - H)) / H, 0.0, 1.0))


func _start_t() -> float:
	return _sim_t


func _pelvis_xf(_w: int, _t: float) -> Transform3D:
	return _wearer.pelvis.global_transform


## The legs as world capsules now (sagari.gd's cache layout; wrestler 0, the
## wearer, so nothing counts toward tearing it off), with how far they moved
## since the last step.
func _cache_wrestlers(t: float) -> void:
	var old := _wcache
	var out: Array = []
	for k in _caps.size():
		var c: Dictionary = _caps[k]
		var xf: Transform3D = (c["node"] as Node3D).global_transform
		var ax: Vector3 = (xf.basis.x if int(c["axis"]) == 0 else xf.basis.y).normalized() * float(c["half"])
		var a := xf.origin - ax
		var e := xf.origin + ax
		var da := Vector3.ZERO
		var db := Vector3.ZERO
		if k < old.size():
			da = a - (old[k][0] as Vector3)
			db = e - (old[k][1] as Vector3)
		var rr := Vector3.ONE * (float(c["r"]) + _collide_r)
		out.append([a, e, float(c["r"]), da, db, 0, a.min(e) - rr, a.max(e) + rr])
	_wcache = out
	_wcache_t = t


## Wakes when a leg near it has moved (the wearer is always near).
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
		if (c[3] as Vector3).length_squared() + (c[4] as Vector3).length_squared() > SLEEP_MOVE * SLEEP_MOVE \
				and not _apart(c[6], c[7], lo, hi):
			return true
	return false
