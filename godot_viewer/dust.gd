extends Node3D
## Clay dust kicked up off the dohyo, in three sizes:
##
##   light   puffs: soft spheres merged into one cloud (metaballs), swelling
##           as they drift out and rise a little, then shrinking away
##   medium  slugs: clay pellets thrown on arcs, each drawn with its trail the
##           pellet's own width (a slight taper), so it reads as one thick
##           arcing stroke; it shortens into a bead as it lands, then sinks
##   heavy   a ring on the clay spreading from a big impact
##   hit     a blow landing on a wrestler: 1-3 pellets in their colour flung off
##           the spot it landed, shrinking away in the air after `hit_life`
##           (-1: falling to the clay)
##   win     the bout-ending touch: a ring in the winner's colour, whatever the
##           force (with the impact's dust too if it was hard enough), and a
##           thinner echo ring just after it
##
## All of it is worked out from the time since it was thrown (update(t)), so
## slowmo and scrubbing work as for the skin. Every source is one cluster,
## raymarched by dust.gdshader in a box round it; rings are flat quads
## (dust_ring.gdshader).
##
## Sources, in physical units so a replay can feed them straight in:
##   impact(t, at, smack, dir)  a blow to the ground at `at` (on the clay) with
##          smacking force `smack` (N, as HitConfig's), thrown out round it or
##          mostly along `dir` (horizontal) if given
##   win(t, at, colour, smack)  the bout-ending touch: as impact() (no dust under
##          IMPACT_MIN) but always ringing, in `colour`
##   hit(t, at, out, colour, k)  a blow landing at `at` (on the body, in the air),
##          its pellets thrown round `out` (away from the body), `k` 0..1 how hard
##   slide(samples)  a foot sliding: [t, at, vel, load] per sample (the sole's
##          leading edge, its level velocity in m/s, its load in body weights);
##          dust comes off with load × speed (the work friction grinds in)
## Each turns into a dust amount 0..1 (IMPACT_*, SLIDE_*) that sets how many
## puffs and pellets fly, how big, how far and how fast.

const MAX_PUFFS := 24         # per cluster; keep in step with dust.gdshader
const MAX_SLUGS := 12
const SLUG_PTS := 6
const GRAVITY := 9.81

const IMPACT_MIN := 2000.0    # N: smacking force that raises the first wisp
const IMPACT_FULL := 12000.0  # N: full dust (amount 1), log scale between
const SLIDE_MIN := 0.06       # body weights × m/s below which a slide is clean
const SLIDE_FULL := 1.2       # ... at which it throws full dust
const RING_FORCE := 8000.0    # N: smacking force from which an impact rings
const SLIDE_PUFFS := Vector2(30.0, 72.0)    # puffs per s while sliding: x + y × amount
const SLIDE_SLUGS := 48.0                    # pellets per s at full amount (× amount²)
const SLIDE_HALF_WIDTH := 0.08    # m: a sliding sole's puffs start up to this far to the side

const PUFF_DRAG := 7.0        # 1/s: how quickly a puff's throw dies
const PUFF_RISE := 0.06       # m/s it drifts up
const SLUG_DRAG := 1.2        # 1/s
const SLUG_DT := 0.012        # s between trail points (length = speed × 5 of these)
const SLUG_TAPER := 0.35      # the tail's radius is this much less than the head's
const SLUG_LINGER := 0.18     # s a landed bead sits on the clay ...
const SLUG_SINK := 0.14       # ... then sinks over
const RING_TIME := 0.45       # s
const HIT_PELLETS := Vector2(1.0, 3.0)    # pellets a blow flings, light .. hard
const HIT_SPEED := Vector2(1.1, 2.2)      # m/s they leave at, likewise
const HIT_SPREAD := 40.0                  # degrees off `out` they scatter
const HIT_RADIUS := Vector2(0.012, 0.019) # m, light .. hard
const HIT_CLAY_MIX := 0.1                 # their colour toward the clay (less than the dust's)
const HIT_SHRINK := 0.08                  # s at the end of a pellet's `hit_life` it shrinks away over
const RING_FADE := 0.15       # s at the end of a ring's life it fades out over
const WIN_RING := Vector2(0.4, 0.75)      # m: a win ring's radius, softest .. full-dust touch
const WIN_WIDTH := Vector2(0.045, 0.08)   # m: its band
const WIN_TIME := 0.9         # s it lasts
const WIN_ECHO := 0.14        # s after it the echo ring starts (0.6 its width, 1.25 its radius)

static var clay_mix := 0.35   # how far every colour is mixed toward the dohyo's clay
## s a blow's pellet lasts, shrinking away in the air over its last HIT_SHRINK;
## -1: until it lands, lingers and sinks like the dust's (`--hit-life=S`)
static var hit_life := 0.3
## m, an ink rim outside the thud and win rings' band (`--ring-ink=M`; 0: none, the default, 0.006 the old rim)
static var ring_ink := 0.0
static var _args_read := false

var ground := 0.0             # the clay's height
var sun_dir := Vector3(0.4, 0.8, 0.3)    # toward the light
var _sources: Array = []
var _box := BoxMesh.new()
var _ring_mesh := PlaneMesh.new()
var _ring_mat: ShaderMaterial


func _init() -> void:
	if not _args_read:
		_args_read = true
		for arg in OS.get_cmdline_user_args():
			if arg.begins_with("--hit-life="):
				hit_life = float(arg.substr(11))
			elif arg.begins_with("--ring-ink="):
				ring_ink = float(arg.substr(11))
	_box.size = Vector3.ONE
	_ring_mesh.size = Vector2(2.0, 2.0)
	_ring_mat = ShaderMaterial.new()
	_ring_mat.shader = load("res://dust_ring.gdshader")
	_ring_mat.set_shader_parameter("clay_mix", clay_mix)
	_ring_mat.set_shader_parameter("ink_m", ring_ink)


func clear() -> void:
	for s in _sources:
		(s["mi"] as Node).queue_free()
		for r in s["rings"]:
			(r["mi"] as Node).queue_free()
	_sources.clear()


## A smacking-force blow to the clay (see the header).
func impact(t: float, at: Vector3, smack: float, dir := Vector3.ZERO) -> void:
	if smack < IMPACT_MIN:
		return
	var src := _new_source()
	_throw(src, t, at, smack, dir)
	if smack >= RING_FORCE:
		var a := _impact_amount(smack)
		_add_ring(src, t, at, 0.2 + 0.45 * a, 0.02 + 0.035 * a, RING_TIME)


## The bout-ending touch (see the header): the impact's dust, if it had any,
## under a ring (and its echo) in the winner's `colour` instead of the dust's.
func win(t: float, at: Vector3, colour: Color, smack := 0.0, dir := Vector3.ZERO) -> void:
	var src := _new_source()
	if smack >= IMPACT_MIN:
		_throw(src, t, at, smack, dir)
	var a := _impact_amount(smack)
	var r := lerpf(WIN_RING.x, WIN_RING.y, a)
	var w := lerpf(WIN_WIDTH.x, WIN_WIDTH.y, a)
	_add_ring(src, t, at, r, w, WIN_TIME, colour)
	_add_ring(src, t + WIN_ECHO, at, r * 1.25, w * 0.6, WIN_TIME, colour)


## A blow landing on a wrestler (see the header): pellets in `colour`.
func hit(t: float, at: Vector3, out: Vector3, colour: Color, k: float) -> void:
	k = clampf(k, 0.0, 1.0)
	var src := _new_source()
	var m: ShaderMaterial = src["mat"]
	var shade := Color(colour.r * 0.74, colour.g * 0.72, colour.b * 0.86)    # Style.SHADE
	m.set_shader_parameter("slug_lit", colour)
	m.set_shader_parameter("slug_shade", shade)
	m.set_shader_parameter("ink", Color(colour.r * 0.3, colour.g * 0.3, colour.b * 0.38).lerp(Color("2e2f45"), 0.5))
	m.set_shader_parameter("clay_mix", HIT_CLAY_MIX)
	var rng := RandomNumberGenerator.new()
	rng.seed = hash([_sources.size(), t, at])
	out = out.normalized() if out.length() > 1e-6 else Vector3.UP
	# a little up, so they arc before falling
	out = (out + Vector3.UP * 0.5).normalized()
	var side := out.cross(Vector3.UP if absf(out.y) < 0.95 else Vector3.RIGHT).normalized()
	for i in roundi(lerpf(HIT_PELLETS.x, HIT_PELLETS.y, k) + rng.randf_range(-0.3, 0.3)):
		var off := deg_to_rad(rng.randf_range(0.0, HIT_SPREAD))
		var d := out.rotated(side, off).rotated(out, rng.randf_range(0.0, TAU))
		_add_slug(src, t + rng.randf_range(0.0, 0.02), at + d * 0.02,
			d * rng.randf_range(HIT_SPEED.x, HIT_SPEED.y) * (0.8 + 0.4 * k),
			rng.randf_range(HIT_RADIUS.x, HIT_RADIUS.y) * (0.85 + 0.3 * k), true, hit_life)


func _impact_amount(smack: float) -> float:
	return clampf(log(maxf(smack, 1.0) / IMPACT_MIN) / log(IMPACT_FULL / IMPACT_MIN), 0.0, 1.0)


func _add_ring(src: Dictionary, t: float, at: Vector3, r: float, w: float, life: float, tint := Color(0, 0, 0, 0)) -> void:
	var ring := MeshInstance3D.new()
	ring.mesh = _ring_mesh
	ring.material_override = _ring_mat
	ring.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	ring.visible = false
	add_child(ring)
	ring.set_instance_shader_parameter("tint", tint)
	src["rings"].append({"mi": ring, "t0": t, "at": Vector3(at.x, ground + 0.003, at.z),
		"r": r, "w": w, "life": life})


## An impact's puffs and pellets into `src`.
func _throw(src: Dictionary, t: float, at: Vector3, smack: float, dir: Vector3) -> void:
	var a := _impact_amount(smack)
	var rng := RandomNumberGenerator.new()
	rng.seed = hash([_sources.size(), t, at])
	dir = Vector3(dir.x, 0.0, dir.z).normalized() if dir.length() > 1e-6 else Vector3.ZERO
	var g := Vector3(at.x, ground, at.z)
	for i in 3 + roundi(9.0 * a):
		var out := _azimuth(rng, dir)
		var jitter := out * rng.randf_range(0.0, 0.04)
		src["puffs"].append({"t0": t + rng.randf_range(0.0, 0.03), "p0": g + jitter,
			"v": out * rng.randf_range(0.5, 1.4) * (0.4 + a) + Vector3.UP * rng.randf_range(0.1, 0.5) * (0.4 + a),
			"r0": rng.randf_range(0.025, 0.05) * (0.7 + 0.8 * a),
			"life": rng.randf_range(0.5, 0.9) * (0.8 + 0.7 * a)})
	for i in floori(11.0 * a):
		var out := _azimuth(rng, dir)
		var up := deg_to_rad(rng.randf_range(35.0, 70.0))
		var speed := rng.randf_range(1.0, 2.4) * (0.5 + 0.8 * a)
		_add_slug(src, t + rng.randf_range(0.0, 0.02), g + out * 0.03,
			(out * cos(up) + Vector3.UP * sin(up)) * speed, rng.randf_range(0.009, 0.016) * (0.8 + 0.5 * a))


## A sliding foot, sample by sample (see the header).
func slide(samples: Array) -> void:
	var src := _new_source()
	var rng := RandomNumberGenerator.new()
	rng.seed = hash([_sources.size(), samples.size(), samples[0][0] if samples.size() else 0.0])
	var puff_acc := 0.0
	var slug_acc := 0.0
	var prev := -INF
	for smp in samples:
		var t: float = smp[0]
		var step := clampf(t - prev, 0.0, 0.05) if prev > -INF else 1.0 / 60.0    # s this sample stands for
		prev = t
		var at: Vector3 = smp[1]
		var vel: Vector3 = Vector3(smp[2].x, 0.0, smp[2].z)
		var speed := vel.length()
		var power: float = float(smp[3]) * speed
		if power < SLIDE_MIN or speed < 1e-4:
			continue
		var a := clampf(power / SLIDE_FULL, 0.0, 1.0)
		var fwd := vel / speed
		var side := fwd.cross(Vector3.UP)
		var g := Vector3(at.x, ground, at.z)
		puff_acc += (SLIDE_PUFFS.x + SLIDE_PUFFS.y * a) * step
		while puff_acc >= 1.0:
			puff_acc -= 1.0
			# a bow wave: off either side of the sole's front, thrown outward and
			# a little ahead; the drag stops them so the foot passes and they
			# are left as a wake down both sides of its path
			var s := 1.0 if rng.randf() < 0.5 else -1.0
			src["puffs"].append({"t0": t, "p0": g + side * s * rng.randf_range(0.04, SLIDE_HALF_WIDTH) - fwd * rng.randf_range(0.0, 0.06),
				"v": side * s * rng.randf_range(0.3, 0.8) * (0.5 + a) + vel * rng.randf_range(0.2, 0.6)
					+ Vector3.UP * rng.randf_range(0.1, 0.3) * (0.5 + a),
				"r0": rng.randf_range(0.02, 0.04) * (0.6 + 0.9 * a),
				"life": rng.randf_range(0.45, 0.8) * (0.8 + 0.5 * a)})
		slug_acc += SLIDE_SLUGS * a * a * step
		while slug_acc >= 1.0:
			slug_acc -= 1.0
			var out := fwd.rotated(Vector3.UP, deg_to_rad(rng.randf_range(-25.0, 25.0)))
			var up := deg_to_rad(rng.randf_range(20.0, 45.0))
			var v := (out * cos(up) + Vector3.UP * sin(up)) * rng.randf_range(0.8, 1.6) * (0.6 + a)
			_add_slug(src, t, g + side * rng.randf_range(-0.04, 0.04), v,
				rng.randf_range(0.008, 0.013) * (0.8 + 0.5 * a))


## Show everything as it is at time t.
func update(t: float) -> void:
	for s in _sources:
		_update_source(s, t)


func _new_source() -> Dictionary:
	var mi := MeshInstance3D.new()
	mi.mesh = _box
	var m := ShaderMaterial.new()
	m.shader = load("res://dust.gdshader")
	m.set_shader_parameter("clay_mix", clay_mix)
	mi.material_override = m
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.visible = false
	add_child(mi)
	var src := {"mi": mi, "mat": m, "puffs": [], "slugs": [], "rings": []}
	_sources.append(src)
	return src


## A level direction: any way round, or (with `dir`) mostly within 60° of it.
func _azimuth(rng: RandomNumberGenerator, dir: Vector3) -> Vector3:
	if dir == Vector3.ZERO or rng.randf() < 0.3:
		return Vector3.FORWARD.rotated(Vector3.UP, rng.randf() * TAU)
	return dir.rotated(Vector3.UP, deg_to_rad(rng.randf_range(-60.0, 60.0)))


## A pellet thrown from p0 (on the clay, unless `airborne`) at v, radius r; finds
## where it lands. `life` >= 0 cuts it short: gone that many s on, landed or not.
func _add_slug(src: Dictionary, t0: float, p0: Vector3, v: Vector3, r: float, airborne := false, life := -1.0) -> void:
	p0.y = maxf(p0.y, ground + r) if airborne else ground + r
	var lo := 0.0
	var hi := 0.02
	while hi < 3.0 and _ballistic(p0, v, SLUG_DRAG, hi).y > ground + r:
		lo = hi
		hi += 0.02
	for i in 12:
		var mid := (lo + hi) * 0.5
		if _ballistic(p0, v, SLUG_DRAG, mid).y > ground + r:
			lo = mid
		else:
			hi = mid
	src["slugs"].append({"t0": t0, "p0": p0, "v": v, "r": r, "land": hi, "life": life})


## Where a throw from p (velocity v, linear drag k) is u seconds on, falling.
static func _ballistic(p: Vector3, v: Vector3, k: float, u: float) -> Vector3:
	var e := (1.0 - exp(-k * u)) / k
	var y := p.y + (v.y + GRAVITY / k) * e - GRAVITY * u / k
	return Vector3(p.x + v.x * e, y, p.z + v.z * e)


func _update_source(src: Dictionary, t: float) -> void:
	var puffs := PackedVector4Array()
	var slugs := PackedVector4Array()
	var lo := Vector3(INF, INF, INF)
	var hi := -lo
	for p in src["puffs"]:
		var u: float = t - float(p["t0"])
		var life: float = p["life"]
		if u < 0.0 or u >= life:
			continue
		var e := (1.0 - exp(-PUFF_DRAG * u)) / PUFF_DRAG
		var at: Vector3 = p["p0"] + (p["v"] as Vector3) * e + Vector3.UP * PUFF_RISE * u
		var k := u / life
		var r: float = float(p["r0"]) * (0.35 + 0.65 * (1.0 - exp(-u / 0.08))) * (1.0 + 0.6 * k) \
			* sqrt(1.0 - smoothstep(0.6, 1.0, k))
		at.y = maxf(at.y, ground)
		puffs.append(Vector4(at.x, at.y, at.z, r))
	for sl in src["slugs"]:
		var u: float = t - float(sl["t0"])
		var land: float = sl["land"]
		var life: float = sl["life"]
		if u < 0.0 or u >= land + SLUG_LINGER + SLUG_SINK or (life >= 0.0 and u >= life):
			continue
		var scale := lerpf(0.6, 1.0, minf(u / 0.03, 1.0)) \
			* (1.0 - smoothstep(land + SLUG_LINGER, land + SLUG_LINGER + SLUG_SINK, u))
		if life >= 0.0:     # shrinking away where it is
			scale *= 1.0 - smoothstep(life - minf(HIT_SHRINK, life), life, u)
		for j in SLUG_PTS:
			var uj := clampf(u - j * SLUG_DT, 0.0, land)
			var at := _ballistic(sl["p0"], sl["v"], SLUG_DRAG, uj)
			at.y = maxf(at.y, ground + float(sl["r"]))
			if u > land + SLUG_LINGER:     # sinking into the clay
				at.y -= float(sl["r"]) * (1.0 - scale)
			var r: float = float(sl["r"]) * scale * (1.0 - SLUG_TAPER * j / (SLUG_PTS - 1.0))
			slugs.append(Vector4(at.x, at.y, at.z, r))
	# keep the newest (they're in throw order)
	if puffs.size() > MAX_PUFFS:
		puffs = puffs.slice(puffs.size() - MAX_PUFFS)
	if slugs.size() > MAX_SLUGS * SLUG_PTS:
		slugs = slugs.slice(slugs.size() - MAX_SLUGS * SLUG_PTS)
	var mi: MeshInstance3D = src["mi"]
	var n_puffs := puffs.size()
	var n_slugs := slugs.size() / SLUG_PTS
	mi.visible = n_puffs + n_slugs > 0
	if mi.visible:
		var blend := 0.04
		for q in puffs + slugs:
			var c := Vector3(q.x, q.y, q.z)
			var pad := q.w + blend + 0.01
			lo = lo.min(c - Vector3.ONE * pad)
			hi = hi.max(c + Vector3.ONE * pad)
		mi.transform = Transform3D(Basis.from_scale((hi - lo).max(Vector3.ONE * 0.01)), (lo + hi) * 0.5)
		puffs.resize(MAX_PUFFS)
		slugs.resize(MAX_SLUGS * SLUG_PTS)
		var m: ShaderMaterial = src["mat"]
		m.set_shader_parameter("puff_n", n_puffs)
		m.set_shader_parameter("puffs", puffs)
		m.set_shader_parameter("slug_n", n_slugs)
		m.set_shader_parameter("slugs", slugs)
		m.set_shader_parameter("blend", blend)
		m.set_shader_parameter("sun_dir", sun_dir)
	for ring in src["rings"]:
		var u: float = t - float(ring["t0"])
		var rmi: MeshInstance3D = ring["mi"]
		var life: float = ring["life"]
		rmi.visible = u >= 0.0 and u < life
		if not rmi.visible:
			continue
		var big: float = ring["r"]
		var r := big * (1.0 - exp(-u / (0.07 * life / RING_TIME)))
		var w := minf(float(ring["w"]) * (1.0 - u / life), r)
		rmi.transform = Transform3D(Basis.from_scale(Vector3.ONE * (big + 0.02)), ring["at"])
		rmi.set_instance_shader_parameter("radius", r)
		rmi.set_instance_shader_parameter("width", w)
		rmi.set_instance_shader_parameter("fade", clampf((life - u) / RING_FADE, 0.0, 1.0))
