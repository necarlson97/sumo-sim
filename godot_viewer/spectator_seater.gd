extends RefCounted
## Fills a venue's pillows (spectator_pillows.gd) with spectators: the ones
## nearest the ring first, with noise so the front isn't solid and the back
## isn't empty, and masu boxes tending to fill (or stay empty) together.
##
##   seat(seats, {"density": 0.1})   # a share of the pillows ...
##   seat(seats, {"count": 20})      # ... or a head count (wins over density)
##   + "shimpan": true / false (the five judges; default true), "shimpan_color":
##     Color (their robes are exactly its grey; default a grey SHIMPAN_DARKER
##     below the spectators' robes' OKLab lightness), "seed": int
##   + colours, each a Color or a [from, to] range (picked along it per head):
##     "robe" (default ROBE), "skin" (default SKIN), "pillow" (default: the
##     robe's, a shade darker: PILLOW_SHADE). A single colour gets only a barely
##     perceptible hue shift (HUE_JITTER), so the crowd almost blends into the
##     background, as it does by default (ROBE is the ground plane's colour).
##
## Returns [{"at", "yaw", "pose", "skin", "robe", "scale", "shimpan"}], the
## judges first. Same seed and seats, same crowd: denser settings keep the
## sparser ones' spectators where they were (the order is fixed by the seed).

const Spectator = preload("res://spectator.gd")
const SpectatorPoses = preload("res://spectator_poses.gd")

const NOISE := 0.9          # m (score) of each spectator's own noise, sd ...
const GROUP_NOISE := 0.8    # ... and their masu box's, shared
const YAW_JITTER := 0.18    # rad
const SCALE := Vector2(0.9, 1.08)
const SEATS := {"kneel": 0.45, "cross": 0.35, "side": 0.2}
const ARMS := {"neutral": 1.0}   # for now everyone sits neutral (pray / point / overhead: e.g. 0.07 / 0.07 / 0.06)
const SHIMPAN_DARKER := 0.05           # judges' robes: grey, this much below the robes' OKLab lightness
const ROBE := Color("d6cfde")           # the ground plane's
const SKIN := Color("e3dbde")           # a little lighter
const PILLOW_SHADE := 0.08              # pillows: the robe colours darkened this much
const HUE_JITTER := 0.012               # of the hue circle, either way, for a single colour
const LIGHT_JITTER := 0.015             # and of lightness


static func seat(seats: Dictionary, opts := {}) -> Array:
	var rng := RandomNumberGenerator.new()
	rng.seed = int(opts.get("seed", 7))
	var pillows: Array = seats.get("pillows", [])
	var out: Array = []
	if opts.get("shimpan", true):
		var jr := RandomNumberGenerator.new()    # their own stream: judges on or off, the crowd stays the same
		jr.seed = int(opts.get("seed", 7)) + 991
		for s in seats.get("shimpan", []):
			var robe := Spectator.shimpan_robe(Color(opts["shimpan_color"])) if opts.has("shimpan_color") \
				else shimpan_robe(opts.get("robe", ROBE))
			jr.randf()       # (was a lightness jitter; kept so the rest of their stream stays put)
			out.append({"at": s["at"], "yaw": s["yaw"], "pose": "kneel", "skin": tone(opts.get("skin", SKIN), jr),
				"robe": robe, "scale": jr.randf_range(0.97, 1.05), "shimpan": true})
	var n := pillows.size()
	var want := int(opts["count"]) if opts.has("count") else roundi(float(opts.get("density", 0.0)) * n)
	want = clampi(want, 0, n)
	var group_noise := {}
	var order: Array = []
	for i in n:
		var p: Dictionary = pillows[i]
		var g: int = p["group"]
		if not group_noise.has(g):
			group_noise[g] = rng.randfn(0.0, GROUP_NOISE) if p["kind"] == "masu" else 0.0
		order.append([float(p["score"]) + group_noise[g] + rng.randfn(0.0, NOISE), i])
	order.sort_custom(func(a, b): return a[0] < b[0])
	var by_seat := SpectatorPoses.by_seat()
	# each pillow's look is drawn from its own seeded stream, so it doesn't change with the head count
	for k in want:
		var i: int = order[k][1]
		var p: Dictionary = pillows[i]
		var r := RandomNumberGenerator.new()
		r.seed = int(opts.get("seed", 7)) * 100003 + i
		var s := _pick(r, SEATS)
		var a := _pick(r, ARMS)
		var pose: String = by_seat.get(s, {}).get(a, by_seat.get(s, {}).get("neutral", "kneel"))
		out.append({"at": p["at"], "yaw": float(p["yaw"]) + r.randf_range(-YAW_JITTER, YAW_JITTER), "pose": pose,
			"skin": tone(opts.get("skin", SKIN), r),
			"robe": tone(opts.get("robe", ROBE), r),
			"scale": r.randf_range(SCALE.x, SCALE.y), "shimpan": false})
	return out


## The judges' robe by default: a grey SHIMPAN_DARKER below the OKLab lightness
## of the spectators' robe `spec` (a Color, or a range's middle).
static func shimpan_robe(spec) -> Color:
	var c: Color = spec if spec is Color else (spec[0] as Color).lerp(spec[1], 0.5)
	return Color.from_ok_hsl(0.0, 0.0, clampf(c.ok_hsl_l - SHIMPAN_DARKER, 0.0, 1.0))


## A colour from `spec`: a Color, barely hue-shifted, or a [from, to] range,
## somewhere along it.
static func tone(spec, r: RandomNumberGenerator) -> Color:
	if spec is Array:
		return Color(spec[0]).lerp(Color(spec[1]), r.randf())
	var c := Color(spec)
	return Color.from_hsv(fposmod(c.h + r.randf_range(-HUE_JITTER, HUE_JITTER), 1.0), c.s,
		clampf(c.v + r.randf_range(-LIGHT_JITTER, LIGHT_JITTER), 0.0, 1.0), c.a)


## Each pillow's colour (seeded, so it stays put), from opts "pillow", else
## the robe colour(s) a shade darker.
static func pillow_colors(pillows: Array, opts := {}) -> Array:
	var spec = opts.get("pillow", null)
	if spec == null:
		var robe = opts.get("robe", ROBE)
		spec = [Color(robe[0]).darkened(PILLOW_SHADE), Color(robe[1]).darkened(PILLOW_SHADE)] if robe is Array 			else Color(robe).darkened(PILLOW_SHADE)
	var out: Array = []
	for i in pillows.size():
		var r := RandomNumberGenerator.new()
		r.seed = int(opts.get("seed", 7)) * 7919 + i
		out.append(tone(spec, r))
	return out


static func _pick(r: RandomNumberGenerator, weights: Dictionary) -> String:
	var total := 0.0
	for k in weights:
		total += float(weights[k])
	var x := r.randf() * total
	for k in weights:
		x -= float(weights[k])
		if x <= 0.0:
			return k
	return weights.keys()[0]
