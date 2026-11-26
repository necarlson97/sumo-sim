extends RefCounted
## A school of small fish as boids (aquarium.gd's, reusable): `count` fish that
## keep apart, line up with and close on their neighbours, keep off the walls
## (`walls`: a Callable p -> push, the owner's tank), off `pillars` (crystal
## clusters: [Vector3(x, top, z), radius]) and away from `movers` (the bigger
## fish: a Callable t -> PackedVector3Array of where they are), wandering a
## little each. Positions only, in the owner's frame.
##
## Not closed form: stepped at STEP s from a seeded start and recorded
## (sim_recording.gd) every RECORD s, ahead of the playhead, so playing and
## scrubbing look up frames (positions; the heading comes from the next frame).
## The recording loops every LOOP s (one jump then) to keep it bounded.

const SimRecording = preload("res://sim_recording.gd")
const STEP := 1.0 / 20.0
const RECORD := 0.1
const LOOP := 600.0

var count := 200
var seed := 1
var speed := Vector2(0.35, 0.7)        # m/s: slowest, fastest
var radius := 0.6                      # m: who counts as a neighbour
var apart := 0.2                       # m: closer than this they push apart
var k_align := 2.0
var k_cohere := 1.1
var k_apart := 0.045
var k_wall := 3.0
var k_flee := 4.0
var flee_r := 1.0                      # m round a bigger fish
var k_wander := 0.35
var spawn: Array = []                  # Vector3 centres the school starts round (one shoal each)

var walls: Callable
var movers: Callable
var pillars: Array = []

var pos := PackedVector3Array()
var vel := PackedVector3Array()
var rec := SimRecording.new(RECORD)
var _t := 0.0
var _sub := 0


func reset() -> void:
	var rng := RandomNumberGenerator.new()
	rng.seed = seed
	pos.resize(count)
	vel.resize(count)
	for i in count:
		var c: Vector3 = spawn[i % spawn.size()] if not spawn.is_empty() else Vector3.ZERO
		pos[i] = c + Vector3(rng.randf_range(-0.5, 0.5), rng.randf_range(-0.25, 0.25), rng.randf_range(-0.5, 0.5))
		var a := rng.randf() * TAU
		vel[i] = Vector3(cos(a), 0, sin(a)) * speed.x
	_t = 0.0
	_sub = 0
	rec.clear()
	rec.push(pos.duplicate())


## Positions round time t (looped): [frame a, frame b, share]. Steps the school
## on to t first, and ahead within a small budget.
func at(t: float) -> Array:
	if rec.frames.is_empty():
		reset()
	var tl := fposmod(t, LOOP)
	rec.run(_step_record, tl, tl + 3.0, 1500, int(LOOP / RECORD) + 1)
	return rec.pair(tl)


## Smooth positions and headings at t (looped): [positions, unit headings], a
## Catmull-Rom curve through the four recorded frames round t (its tangent
## the heading), so neither jumps at a frame. Steps the school on first.
func pose(t: float) -> Array:
	if rec.frames.is_empty():
		reset()
	var tl := fposmod(t, LOOP)
	rec.run(_step_record, tl + 2.0 * RECORD, tl + 3.0, 1500, int(LOOP / RECORD) + 1)
	var fr: Array = rec.frames
	var last := fr.size() - 1
	var f := clampf(tl / RECORD, 0.0, float(last))
	var i1 := int(floor(f))
	var u := f - i1
	var p0: PackedVector3Array = fr[maxi(i1 - 1, 0)]
	var p1: PackedVector3Array = fr[i1]
	var p2: PackedVector3Array = fr[mini(i1 + 1, last)]
	var p3: PackedVector3Array = fr[mini(i1 + 2, last)]
	var out := PackedVector3Array()
	var dirs := PackedVector3Array()
	out.resize(count)
	dirs.resize(count)
	var u2 := u * u
	var u3 := u2 * u
	for i in count:
		var a := p0[i]
		var b := p1[i]
		var c := p2[i]
		var d := p3[i]
		out[i] = 0.5 * ((2.0 * b) + (c - a) * u + (2.0 * a - 5.0 * b + 4.0 * c - d) * u2 + (3.0 * b - a - 3.0 * c + d) * u3)
		var tg := 0.5 * ((c - a) + (2.0 * a - 5.0 * b + 4.0 * c - d) * 2.0 * u + (3.0 * b - a - 3.0 * c + d) * 3.0 * u2)
		dirs[i] = tg.normalized() if tg.length_squared() > 1e-10 else (c - b).normalized()
	return [out, dirs]


func _step_record() -> void:
	var per := int(round(RECORD / STEP))
	for k in per:
		_step()
	rec.push(pos.duplicate())


func _key(p: Vector3) -> Vector3i:
	return Vector3i(floori(p.x / radius), floori(p.y / radius), floori(p.z / radius))


func _step() -> void:
	var grid := {}
	for i in count:
		var key := _key(pos[i])
		if not grid.has(key):
			grid[key] = PackedInt32Array()
		var arr: PackedInt32Array = grid[key]
		arr.append(i)
		grid[key] = arr
	var big: PackedVector3Array = movers.call(_t) if movers.is_valid() else PackedVector3Array()
	var r2 := radius * radius
	var a2 := apart * apart
	var nv := PackedVector3Array()
	nv.resize(count)
	for i in count:
		var p := pos[i]
		var v := vel[i]
		var ali := Vector3.ZERO
		var coh := Vector3.ZERO
		var sep := Vector3.ZERO
		var n := 0
		var key := _key(p)
		for dx in [-1, 0, 1]:
			for dy in [-1, 0, 1]:
				for dz in [-1, 0, 1]:
					var cell: Variant = grid.get(key + Vector3i(dx, dy, dz))
					if cell == null:
						continue
					for j in (cell as PackedInt32Array):
						if j == i:
							continue
						var d := pos[j] - p
						var dl2 := d.length_squared()
						if dl2 > r2:
							continue
						n += 1
						ali += vel[j]
						coh += pos[j]
						if dl2 < a2:
							sep -= d / maxf(dl2, 1e-4)
		var acc := Vector3.ZERO
		if n > 0:
			acc += (ali / n - v) * k_align + (coh / n - p) * k_cohere + sep * k_apart
		if walls.is_valid():
			acc += (walls.call(p) as Vector3) * k_wall
		for pl in pillars:
			var c: Vector3 = pl[0]
			var pr: float = pl[1]
			if p.y > c.y + 0.1:
				continue
			var h := Vector3(p.x - c.x, 0, p.z - c.z)
			var hl := h.length()
			if hl < pr + 0.25 and hl > 1e-4:
				acc += h / hl * (pr + 0.25 - hl) / 0.25 * k_wall
		for m in big:
			var d := p - m
			var dl := d.length()
			if dl < flee_r and dl > 1e-4:
				acc += d / dl * (flee_r - dl) / flee_r * k_flee
		var f := float(i)
		acc += Vector3(sin(_t * 0.7 + f * 1.3), 0.3 * sin(_t * 0.9 + f * 2.1), cos(_t * 0.6 + f * 0.7)) * k_wander
		v += acc * STEP
		v.y *= 0.96
		var sp := v.length()
		if sp > speed.y:
			v *= speed.y / sp
		elif sp < speed.x:
			v = (v / maxf(sp, 1e-4)) * speed.x if sp > 1e-4 else Vector3(speed.x, 0, 0)
		nv[i] = v
	for i in count:
		vel[i] = nv[i]
		pos[i] += nv[i] * STEP
	_t += STEP
