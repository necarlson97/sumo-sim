extends RefCounted
## Plans an ukiyo-e portrait's background (ukiyoe_bg.gdshader draws it): the wrestler's own clouds and
## ground strokes, seeded off their id, the sky's ink in their stable's hue, and the clouds' drift.
## After scripts/ukiyoe_bg.py (git history), which made the same as stills; not a pixel copy.
##
##   var plan := UkiyoeBg.plan(id, stable_hue, Vector2(1080, 1440))
##   UkiyoeBg.apply(material, plan)          # once
##   UkiyoeBg.drift(material, plan, t)       # each frame, to animate (t seconds)

const PAPER := Color(0.886, 0.761, 0.592)    # sRGB, measured off the reference's bare paper
const SKY_INK := Vector2(0.34, 0.062)        # OKLab lightness, chroma of the sky's ink at full strength
const GROUND_INK := Vector3(0.50, 0.035, 65) # OKLab lightness, chroma, hue (degrees): a warm grey
const CLOUD_CLOSE := 0.8                     # the smooth union's reach between tiers, in tier half heights
const WIND := 10.0                           # px a second (at 1080 wide) the clouds drift, on average
const MAX_LENS := 48
const MAX_SLIVER := 18


## sky_chroma: the sky ink's chroma, SKY_INK's by default; 0 a grey sky (the unknown portrait's).
static func plan(id: String, stable_hue: float, size: Vector2, sky_chroma := -1.0) -> Dictionary:
	var rng := RandomNumberGenerator.new()
	rng.seed = hash("ukiyoe_bg/" + id)
	var W := size.x
	var H := size.y
	var u := minf(W, H) / 1122.0
	var lenses: Array = []      # [Vector4(cx, cy, half length, half height), Vector4(tip, cloud, phase, 0)]
	var ks := Vector4.ONE * 12.0
	var y0s := Vector4.ZERO
	var y1s := Vector4.ZERO
	var spans: Array = []       # each cloud's x extent
	var sides := ["left", "right"]
	if rng.randf() < 0.5:
		sides.reverse()
	var clouds := [[sides[0], rng.randf_range(0.30, 0.45)], [sides[1], rng.randf_range(0.50, 0.62)]]
	if rng.randf() < 0.3:
		clouds.append(["free", rng.randf_range(0.12, 0.22)])
	for k in clouds.size():
		var r := H * rng.randf_range(0.020, 0.026)
		ks[k] = CLOUD_CLOSE * r
		var parts := _cloud(rng, W, clouds[k][0], clouds[k][1] * H, r)
		var x0 := INF
		var x1 := -INF
		var ya := INF
		var yb := -INF
		for pt in parts:
			if lenses.size() >= MAX_LENS:
				break
			lenses.append([pt[0], Vector4(pt[1], k, rng.randf() * TAU, 0)])
			x0 = minf(x0, pt[0].x - pt[0].z)
			x1 = maxf(x1, pt[0].x + pt[0].z)
			ya = minf(ya, pt[0].y - pt[0].w * 1.1)       # the meander moves a lens up to 0.1 of its height
			yb = maxf(yb, pt[0].y + pt[0].w * 1.1)
		spans.append(Vector2(x0, x1))
		var pad := ks[k] + 6.0 * u + 4.0                    # the smoothing's reach, the cut edge's wander
		y0s[k] = ya - pad
		y1s[k] = yb + pad
	var wind := (1.0 if rng.randf() < 0.5 else -1.0) * WIND * W / 1080.0
	var speeds: Array = []
	for k in clouds.size():
		speeds.append(wind * rng.randf_range(0.7, 1.3))
	var g := _ground(rng, W, H, u)
	return {"size": size, "seed": rng.randf() * 100.0, "lenses": lenses, "k": ks, "y0": y0s, "y1": y1s, "spans": spans,
		"speeds": speeds, "strokes": g[0], "slivers": g[1],
		"sky": transmit(oklch(SKY_INK.x, SKY_INK.y if sky_chroma < 0.0 else sky_chroma, stable_hue_rad(stable_hue))),
		"ground": transmit(oklch(GROUND_INK.x, GROUND_INK.y, deg_to_rad(GROUND_INK.z)))}


## One kumo: 3-6 lenses of mixed sizes stacked so they only just overlap, each offset sideways from the
## last, some with a smaller lens running on past their tip. "left" / "right" root it past that edge (the
## tiers reaching in), "free" floats it. [[Vector4(cx, cy, half length, half height), tip], ...]
static func _cloud(rng: RandomNumberGenerator, W: float, side: String, y_centre: float, r: float) -> Array:
	var n := rng.randi_range(3, 6)
	var bs: Array = []
	for k in n:
		bs.append(r * rng.randf_range(0.5, 1.1) * sqrt(3.5 / n))
	var ys: Array = [0.0]
	for k in range(1, n):
		ys.append(ys[k - 1] + (bs[k - 1] + bs[k]) * rng.randf_range(0.72, 0.9))
	var mean := 0.0
	for y in ys:
		mean += y / n
	var reach: Array = []
	for k in n:
		ys[k] += y_centre - mean
		reach.append(rng.randf_range(2.5, 10.0) * r * (0.5 + bs[k] / r) / 1.3)
	reach[rng.randi_range(0, n - 1)] *= 1.3
	var parts: Array = []
	var d := 1.0 if side == "left" else -1.0
	var root := -0.01 * W if side == "left" else 1.01 * W
	var cx := W * rng.randf_range(0.25, 0.75)
	for k in n:
		var tip := rng.randf_range(1.2, 1.55)
		var ends: Array = []
		var c := 0.0
		var half := 0.0
		if side == "free":
			half = reach[k] * 0.45
			c = cx + rng.randf_range(-0.35, 0.35) * reach[k]
			ends = [[c - half, -1.0], [c + half, 1.0]]
		else:
			var tip_x: float = root + d * reach[k]
			half = reach[k] * rng.randf_range(0.6, 0.75)
			c = tip_x - d * half
			ends = [[tip_x, d]]
		parts.append([Vector4(c, ys[k], half, bs[k]), tip])
		for e in ends:
			if rng.randf() < 0.35:
				var b2: float = bs[k] * rng.randf_range(0.45, 0.75)
				var a2 := b2 * rng.randf_range(2.0, 4.0)
				parts.append([Vector4(e[0] + e[1] * a2 * rng.randf_range(0.55, 0.8),
					ys[k] + rng.randf_range(-0.4, 0.4) * bs[k], a2, b2), rng.randf_range(1.2, 1.55)])
	return parts


## 2-3 overlapping strokes along the bottom, dry slivers flicking out past their ends, all one region of
## ink (no paper caught inside it): [strokes (a, b, thickness, peak), slivers (x0, y, x1, half width)].
static func _ground(rng: RandomNumberGenerator, W: float, H: float, u: float) -> Array:
	var n := rng.randi_range(2, 3)
	var cuts: Array = [rng.randf_range(0.35, 0.65) * W] if n == 2 \
		else [rng.randf_range(0.28, 0.4) * W, rng.randf_range(0.6, 0.72) * W]
	var edges: Array = [-0.02 * W] + cuts + [1.02 * W]
	var bottom := H * 0.992
	var strokes: Array = []
	var flicks: Array = []                                  # [x_in, y, x_out, half width]
	for i in n:
		var a: float = edges[i] - rng.randf_range(0.04, 0.14) * W
		var b: float = edges[i + 1] + rng.randf_range(0.04, 0.14) * W
		var thick := H * rng.randf_range(0.08, 0.10)
		strokes.append(Vector4(a, b, thick, rng.randf_range(0.35, 0.65)))
		for e in [[a, -1.0], [b, 1.0]]:
			for _j in rng.randi_range(1, 3):
				var y := bottom - thick * rng.randf_range(0.05, 0.4)
				var ln := W * rng.randf_range(0.02, 0.07)
				var x_in: float = e[0] - e[1] * W * rng.randf_range(0.0, 0.08)
				if flicks.size() < MAX_SLIVER:
					flicks.append([x_in, y, x_in + e[1] * ln, H * rng.randf_range(0.002, 0.005)])
	var slivers: Array = []
	for f in flicks:
		var s := _open_flick(f, strokes, bottom, H)
		if s.z != s.x:
			slivers.append(s)
	return [strokes, slivers]


## The strokes' top at x (the shader's, less its wobble); bottom where none reaches.
static func _ground_top(x: float, strokes: Array, bottom: float) -> float:
	var top := bottom
	for st in strokes:
		var uu: float = (x - st.x) / (st.y - st.x)
		if uu < 0.0 or uu > 1.0:
			continue
		var v: float = (st.w - uu) / st.w if uu < st.w else (uu - st.w) / (1.0 - st.w)
		top = minf(top, bottom - st.z * pow(sqrt(clampf(1.0 - v * v, 0.0, 1.0)), 0.8))
	return top


## A flick cut short where, past a gap of paper under it, the strokes rise back toward it: the paper under it
## would be shut in. Vector4(x0, y, x1, half width), x0 == x1 when nothing is left.
static func _open_flick(f: Array, strokes: Array, bottom: float, H: float) -> Vector4:
	var x_in: float = f[0]
	var y: float = f[1]
	var x_out: float = f[2]
	var w: float = f[3]
	var dir := signf(x_out - x_in)
	var reach := y + w + H * 0.008                          # ink this high could meet it, with the shader's wobbles
	var steps := 64
	var gap := false
	var end := x_out
	var prev := INF
	for j in steps + 1:
		var x := lerpf(x_in, x_out, float(j) / steps)
		var top := _ground_top(x, strokes, bottom)
		if top > y + w:
			gap = true
		if gap and top < reach and top < prev:
			end = x - dir * (w + H * 0.006)                   # stop short by its round end and the wobble
			if (end - x_in) * dir < 0.0:
				end = x_in
			break
		prev = top
	return Vector4(minf(x_in, end), y, maxf(x_in, end), w)


## Hands the plan to the background's material.
static func apply(m: ShaderMaterial, p: Dictionary) -> void:
	var lc := PackedVector4Array()
	var lp := PackedVector4Array()
	for l in p["lenses"]:
		lc.append(l[0])
		lp.append(l[1])
	m.set_shader_parameter("print_px", p["size"])
	m.set_shader_parameter("seed", p["seed"])
	m.set_shader_parameter("paper", PAPER)
	m.set_shader_parameter("sky_transmit", p["sky"])
	m.set_shader_parameter("ground_transmit", p["ground"])
	m.set_shader_parameter("lens_n", lc.size())
	m.set_shader_parameter("lens_c", _pad(lc, MAX_LENS))
	m.set_shader_parameter("lens_p", _pad(lp, MAX_LENS))
	m.set_shader_parameter("cloud_k", p["k"])
	m.set_shader_parameter("cloud_y0", p["y0"])
	m.set_shader_parameter("cloud_y1", p["y1"])
	m.set_shader_parameter("stroke_n", p["strokes"].size())
	m.set_shader_parameter("strokes", _pad(PackedVector4Array(p["strokes"]), 3))
	m.set_shader_parameter("sliver_n", p["slivers"].size())
	m.set_shader_parameter("slivers", _pad(PackedVector4Array(p["slivers"]), MAX_SLIVER))
	drift(m, p, 0.0)


## The clouds at time t (seconds): each drifts with the wind at its own speed, wrapping round once it is
## off the far edge (a cloud rooted past an edge shows its other end as it leaves: the lenses are
## symmetric), and the lenses meander.
static func drift(m: ShaderMaterial, p: Dictionary, t: float) -> void:
	var W: float = p["size"].x
	var shift := Vector4.ZERO
	for k in p["spans"].size():
		var s: Vector2 = p["spans"][k]
		var span := s.y - s.x
		var v: float = p["speeds"][k]
		var x0: float = fposmod(s.x + v * t + span, W + span) - span     # x0 wraps in [-span, W)
		shift[k] = x0 - s.x
	m.set_shader_parameter("cloud_shift", shift)
	m.set_shader_parameter("t", t)


static func _pad(a: PackedVector4Array, n: int) -> PackedVector4Array:
	var out := a.duplicate()
	out.resize(n)
	return out


# ------------------------------------------------------------------ colour (OKLab, linear light)

static func oklab_to_lin(L: float, a: float, b: float) -> Vector3:
	var l := pow(L + 0.3963377774 * a + 0.2158037573 * b, 3.0)
	var m := pow(L - 0.1055613458 * a - 0.0638541728 * b, 3.0)
	var s := pow(L - 0.0894841775 * a - 1.2914855480 * b, 3.0)
	return Vector3(4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
		-1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
		-0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s).clamp(Vector3.ZERO, Vector3.ONE)


static func oklch(L: float, C: float, hue: float) -> Vector3:
	return oklab_to_lin(L, C * cos(hue), C * sin(hue))


static func lin(c: Color) -> Vector3:
	var l := c.srgb_to_linear()
	return Vector3(l.r, l.g, l.b)


## The OKLab hue of a stable's hue turn (an HSV hue, as Style.gd reads it).
static func stable_hue_rad(turn: float) -> float:
	var c := lin(Color.from_hsv(fposmod(turn, 1.0), 0.8, 0.9))
	var l := pow(0.4122214708 * c.x + 0.5363325363 * c.y + 0.0514459929 * c.z, 1.0 / 3.0)
	var m := pow(0.2119034982 * c.x + 0.6806995451 * c.y + 0.1073969566 * c.z, 1.0 / 3.0)
	var s := pow(0.0883024619 * c.x + 0.2817188376 * c.y + 0.6299787005 * c.z, 1.0 / 3.0)
	var a := 1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s
	var b := 0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s
	return atan2(b, a)


## What a full layer of ink `ink` (linear) lets through on the paper.
static func transmit(ink: Vector3) -> Vector3:
	var p := lin(PAPER)
	return Vector3(clampf(ink.x / p.x, 0.02, 1.0), clampf(ink.y / p.y, 0.02, 1.0), clampf(ink.z / p.z, 0.02, 1.0))
