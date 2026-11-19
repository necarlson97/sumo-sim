extends Node3D
## The crowd round the dohyo: cushions (spectator_pillows.gd), filled by
## spectator_seater.gd with spectators (spectator.gd) and the five shimpan.
## Purely visual, like the gyoji: a child of the replay viewer (main.tscn's
## Crowd) that reads its `replay` and `play_time` and nothing else.
##
## Off by default. A cycles off -> shimpan only -> 10% -> 50% -> 100% (of the
## cushions; the shimpan sit in all but off). `-- --crowd=off|shimpan|N%|N`
## starts on one (N alone: a head count), `--crowd-faces` gives them faces
## (random art, blinking), `--crowd-bake=0` draws every spectator as live parts
## (17 meshes each) instead of the shared baked mesh per pose, for comparison;
## `--crowd-shadows=0` stops them casting shadows. Colours (robes, skin,
## cushions) are the seater's, pale by default so the crowd almost blends in.
## The seating is seeded, so every replay gets the same crowd, and a denser
## setting keeps the sparser one's spectators where they were.
##
## Still, a spectator is their pose's baked mesh, shared. Moving, they play a
## clip (spectator_clips.gd, recorded from the spring body by
## spectator_bake.tscn) on their seat's skinned mesh, through an AnimationPlayer.
##
## Reactions: the replay cues the crowd. For now one: at the bout-ending touch
## (event_icons.gd win_touch, as the dust's win ring; else the result's time
## when the bout was decided), a cheer goes out from the ring in a wave
## (WAVE_SPEED m/s from the bales, a little jitter each), every spectator but
## the shimpan playing one of their seat's "overhead" clips. New cues go in
## _plan_reactions().
##
## Knocked into: just before a wrestler part (the replay's geoms, as capsules)
## first touches a spectator's spheres (head, chest, hips, knees; found once per
## replay), the still spectator is swapped for a simulated one, the gyoji's
## active ragdoll (point_body.gd) held in their pose, which the wrestler then
## really hits: any touch knocks them over, flailing, clutching where they were
## hit, then going limp. Simulated spectators push each other, and any still
## one they touch becomes simulated too (and topples if hit hard enough), so
## they fall in dominoes. The simulation runs on the replay clock from the
## first such swap, so pause and stepping work; going back re-simulates.
##
## Benchmark: `-- --crowd-bench=S` runs every setting for S seconds each (vsync
## off) and prints the frame time and head count of each, then quits.

const Style = preload("res://style.gd")
const Face = preload("res://face.gd")
const DohyoShape = preload("res://dohyo_shape.gd")
const Spectator = preload("res://spectator.gd")
const Pillows = preload("res://spectator_pillows.gd")
const Seater = preload("res://spectator_seater.gd")
const Clips = preload("res://spectator_clips.gd")
const PointBody = preload("res://point_body.gd")
const ReplayGeoms = preload("res://replay_geoms.gd")
const Rig = preload("res://announcer_rig.gd")

const MODES := ["off", "shimpan", "10%", "50%", "100%"]
const SEED := 7
const SHIMPAN_CUSHION := Color("6f6a80")
const CUSHION_TONES := 6        # pillow colours drawn (each one MultiMesh): the seater's, bucketed
const EYES := ["beady", "wide", "squint", "half_lidded", "small squint", "thin beady", "less wide", "tired wide"]
const MOUTHS := ["flat", "small smile", "small flat", "smirk", "open", "small smirk", "grin", "frown"]
# knocking over
const NEAR := 1.2               # m inside the mound's foot a wrestler's pelvis must be past before parts are checked
const REACH := 2.0              # m: spectators further than this from the pelvis aren't checked
const LEAD := 0.15              # s before the first touch a spectator is swapped for a simulated one
const MAX_STEPS := 2400         # simulation steps per rendered frame, when catching up
const BODY_NEAR := 1.6          # m between hips for simulated spectators to push each other
const TOUCH_NEAR := 1.3         # m from a simulated spectator's hips to the still ones checked for touches
const SLEEP_SPEED := 0.03       # m/s: limp and this still, a simulated spectator stops being stepped ...
const WAKE := 1.5               # ... until a wrestler part comes this close
# the win cheer
const WAVE_SPEED := 10.0        # m/s out from the bales
const WAVE_JITTER := 0.12       # s, each spectator's own lag at most
const CHEER := "overhead"       # the clip

var mode := "off"
var faces := false
var baked := true
var shadows := true             # spectators cast shadows (`--crowd-shadows=0` for none)
var _data = null
var _built_key := []
## per spectator: {node (baked MeshInstance3D, or a live figure), ap (its
## AnimationPlayer, baked), base: Transform3D, pose, seat, spheres: [[Vector3
## world, r]], touch: s (first wrestler touch) or NAN, cheer: s or NAN, clip,
## sim (its simulated body, or null), face, shimpan, skin, robe, info}
var _people: Array = []
var _cue: Array = []            # the people with a cheer, for the frame loop
var _win_t := NAN               # the bout-ending touch the cheers were planned for
var _ring := 2.275
var _dohyo := true
var _floor_y := 0.0
var _duration := 0.0
var _frames: Array = []
var _dt := 0.02
var _wrestlers: Array = []      # ReplayGeoms.wrestlers()
var _swaps: Array = []          # [t, person] (t: their touch - LEAD), by t
# the simulation
var _sim_t := 0.0
var _next_swap := 0
var _sims: Array = []           # {pp, b: PointBody, fig, xf (body -> world), inv, s (scale), hold (pose), asleep}
var _wcache: Array = []         # wrestler capsules at _sim_t: [a, b, r, velocity] (world)
var _wcache_t := -1.0
var _bench := 0.0               # s per setting, 0: no benchmark
var _bench_i := -1
var _bench_t := 0.0
var _bench_frames := 0
var _bench_out: Array = []


func _ready() -> void:
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--crowd="):
			mode = arg.substr(8)
		elif arg == "--crowd-faces":
			faces = true
		elif arg == "--crowd-shadows=0":
			shadows = false
		elif arg == "--crowd-bake=0":
			baked = false
		elif arg.begins_with("--crowd-bench="):
			_bench = float(arg.substr(14))


func key_hints() -> String:
	return "A crowd"


func _unhandled_input(event: InputEvent) -> void:
	if get_parent() and get_parent().get("embedded"):
		return
	if event is InputEventKey and event.pressed and not event.echo and event.keycode == KEY_A:
		var i := MODES.find(mode)
		set_mode(MODES[(i + 1) % MODES.size()])
		get_viewport().set_input_as_handled()


func set_mode(m: String) -> void:
	mode = m
	_built_key = []
	_data = null


# ---------------------------------------------------------------------- loop

func _process(delta: float) -> void:
	if _bench > 0.0:
		_bench_step(delta)
	var host := get_parent()
	var data = host.get("replay") if host else null
	if mode == "off" or not data is Dictionary or (data as Dictionary).get("frames", []).is_empty():
		if not _people.is_empty() or get_child_count() > 0:
			_clear()
		_built_key = []
		_data = null
		return
	if not is_same(data, _data):
		_data = data
		_setup(data)
	var t := maxf(float(host.get("play_time")), 0.0)
	_plan_reactions()
	_simulate(t)
	_draw(t)


func _clear() -> void:
	for c in get_children():
		c.queue_free()
	_people.clear()
	_cue.clear()
	_sims.clear()
	_swaps.clear()


func _setup(data: Dictionary) -> void:
	_dohyo = DohyoShape.in_replay(data)
	_floor_y = -DohyoShape.value("clay_height") if _dohyo else 0.0
	_frames = data["frames"]
	_dt = float(data["dt"])
	_duration = _frames.size() * _dt
	var key := [mode, _floor_y, faces, baked]
	if key != _built_key:
		_build(_floor_y)
		_built_key = key
	_ring = float(data.get("ring_radius", DohyoShape.value("ring_radius")))
	_wrestlers = ReplayGeoms.wrestlers(data)
	_win_t = NAN
	for pp in _people:
		pp["cheer"] = NAN
	_cue.clear()
	_find_touches()
	_reset_sim()


## Head count and colour settings for the seater: "shimpan", "N%" (of the
## cushions) or "N" (heads).
func _opts() -> Dictionary:
	var o := {"seed": SEED, "shimpan": true}
	if mode == "shimpan":
		o["density"] = 0.0
	elif mode.ends_with("%"):
		o["density"] = float(mode.trim_suffix("%")) / 100.0
	else:
		o["count"] = int(mode)
	return o


func _build(floor_y: float) -> void:
	_clear()
	if Clips.load_all().is_empty():
		Clips.save(Clips.record_all())      # spectator_bake.tscn hasn't been run yet
	var seats := Pillows.dohyo(floor_y)
	var opts := _opts()
	var tones := Seater.pillow_colors(seats["pillows"], opts)
	var order: Array = range(tones.size())
	order.sort_custom(func(a, b): return (tones[a] as Color).get_luminance() < (tones[b] as Color).get_luminance())
	var per := ceili(order.size() / float(CUSHION_TONES))
	for k in CUSHION_TONES:
		var ids: Array = order.slice(k * per, (k + 1) * per)
		if ids.is_empty():
			continue
		var mean := Color(0, 0, 0)
		for i in ids:
			mean += tones[i] / float(ids.size())
		_cushions(ids.map(func(i): return seats["pillows"][i]), Color(mean, 1.0), floor_y)
	_cushions(seats["shimpan"], SHIMPAN_CUSHION, floor_y)
	var rng := RandomNumberGenerator.new()
	rng.seed = SEED
	var by_seat := Spectator.SpectatorPoses.by_seat()
	for s in Seater.seat(seats, opts):
		var pose: String = s["pose"]
		var sc: float = s["scale"]
		var base := Transform3D(Basis(Vector3.UP, s["yaw"]).scaled(Vector3.ONE * sc), s["at"])
		var info := {"eyes": EYES[rng.randi() % EYES.size()], "mouth": MOUTHS[rng.randi() % MOUTHS.size()],
			"name": "spectator%d" % _people.size()}
		var pp := {"base": base, "pose": pose, "seat": _seat_of(pose, by_seat), "touch": NAN, "cheer": NAN,
			"clip": {}, "sim": null, "face": null, "shimpan": s["shimpan"], "skin": s["skin"], "robe": s["robe"],
			"info": info, "ap": null, "moving": false}
		var node: Node3D
		if baked:
			var mi := MeshInstance3D.new()
			mi.mesh = Spectator.bake(pose, self)
			mi.set_surface_override_material(0, Style.toon(s["skin"]))
			mi.set_surface_override_material(1, Style.toon(s["robe"]))
			node = mi
		else:
			node = _figure(pp)
		node.transform = base
		if not shadows and node is GeometryInstance3D:
			(node as GeometryInstance3D).cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		add_child(node)
		pp["node"] = node
		if baked:
			pp["ap"] = Clips.attach_player(node)
			Clips.show_still(node, pose, self, true)
			if faces:
				pp["face"] = _face(node, info)
		else:
			node.set_named_pose(pose)
			pp["face"] = node.face
		var p: PackedVector3Array = Spectator.poses()[pose]["p"]
		var spheres: Array = []
		for e in [[p[Rig.HEAD], 0.13], [p[Rig.CHEST], 0.17], [Rig.hips_mid(p), 0.18], [p[Rig.KNEE_L], 0.1], [p[Rig.KNEE_R], 0.1]]:
			spheres.append([base * (e[0] as Vector3), float(e[1]) * sc])
		pp["spheres"] = spheres
		_people.append(pp)


## A live spectator figure in pp's colours (and face, with --crowd-faces).
func _figure(pp: Dictionary) -> Node3D:
	var fig = Spectator.new()
	fig.skin = pp["skin"]
	fig.robe = pp["robe"]
	fig.with_face = faces
	fig.face_info = pp["info"]
	return fig


func _seat_of(pose: String, by_seat: Dictionary) -> String:
	for seat in by_seat:
		if pose in (by_seat[seat] as Dictionary).values():
			return seat
	return "kneel"


## Cushions in one MultiMesh (one draw, plus its outline).
func _cushions(list: Array, color: Color, floor_y: float) -> void:
	if list.is_empty():
		return
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.mesh = Style.rounded_box(Pillows.CUSHION / 2.0, 0.03)
	mm.instance_count = list.size()
	for i in list.size():
		var at: Vector3 = list[i]["at"]
		mm.set_instance_transform(i, Transform3D(Basis(Vector3.UP, list[i]["yaw"]), Vector3(at.x, floor_y + Pillows.CUSHION.y * 0.5, at.z)))
	var mmi := MultiMeshInstance3D.new()
	mmi.multimesh = mm
	mmi.material_override = Style.toon(color, 0.004)
	add_child(mmi)


## A face riding the head bone of a baked spectator's skeleton (placed as
## announcer_figure.gd places one on its head).
func _face(mi: MeshInstance3D, info: Dictionary) -> Node3D:
	var at := BoneAttachment3D.new()
	at.bone_idx = Spectator.HEAD_PART
	mi.get_node("Skel").add_child(at)
	var pivot := Node3D.new()
	pivot.basis = Basis(Vector3(0, 0, 1), Vector3.UP, Vector3(-1, 0, 0))
	at.add_child(pivot)
	var f := Face.new()
	pivot.add_child(f)
	f.setup(info, 0.02, maxf(_duration, 60.0), Vector3.ZERO, Spectator.HEAD_R)
	return f


# ---------------------------------------------------------------------- touches

## Who a wrestler touches in this replay, and when first (the swap to a
## simulated spectator comes LEAD before).
func _find_touches() -> void:
	_swaps.clear()
	for pp in _people:
		pp["touch"] = NAN
	var near := DohyoShape.value("clay_base_half") - NEAR
	for fi in _frames.size():
		var f: Dictionary = _frames[fi]
		for w in _wrestlers:
			var pa: Array = f["p"][w["pelvis"]]
			if maxf(absf(pa[0]), absf(pa[2])) < near:
				continue
			var pel := Vector3(pa[0], 0, pa[2])
			var cands: Array = []
			for pp in _people:
				var sp: Vector3 = pp["spheres"][2][0]
				if is_nan(pp["touch"]) and Vector2(sp.x - pel.x, sp.z - pel.z).length() < REACH:
					cands.append(pp)
			if cands.is_empty():
				continue
			var caps := ReplayGeoms.world(w["geoms"], _frames, [fi, fi, 0.0])
			for pp in cands:
				if _touches(caps, pp):
					pp["touch"] = fi * _dt
	for pp in _people:
		if not is_nan(pp["touch"]):
			_swaps.append([maxf(float(pp["touch"]) - LEAD, 0.0), pp])
	_swaps.sort_custom(func(a, b): return a[0] < b[0])


## Whether any capsule [a, b, r, ...] (world) touches pp's spheres.
static func _touches(caps: Array, pp: Dictionary) -> bool:
	for c in caps:
		for s in pp["spheres"]:
			var q := _closest(c[0], c[1], s[0])
			if q.distance_to(s[0]) < float(c[2]) + float(s[1]):
				return true
	return false


static func _closest(a: Vector3, b: Vector3, p: Vector3) -> Vector3:
	var ab := b - a
	var l := ab.length_squared()
	if l < 1e-9:
		return a
	return a + ab * clampf((p - a).dot(ab) / l, 0.0, 1.0)


# ---------------------------------------------------------------------- simulated spectators

func _reset_sim() -> void:
	for sm in _sims:
		var pp: Dictionary = sm["pp"]
		pp["sim"] = null
		(pp["node"] as Node3D).visible = true
		(sm["fig"] as Node).queue_free()
	_sims.clear()
	_sim_t = 0.0
	_next_swap = 0
	_wcache = []
	_wcache_t = -1.0


## Run the simulated spectators on to replay time t (from the start again if
## t went back); with none yet, the clock skips ahead to the next swap.
func _simulate(t: float) -> void:
	if t < _sim_t - 1e-6:
		_reset_sim()
	var h := PointBody.H
	var steps := 0
	while steps < MAX_STEPS and _sim_t + h <= t + 1e-9:
		if _sims.is_empty():
			var next := INF if _next_swap >= _swaps.size() else float(_swaps[_next_swap][0])
			if next > t:
				_sim_t += floorf((t - _sim_t) / h) * h
				break
			if next > _sim_t + h:
				_sim_t += floorf((next - _sim_t) / h) * h
				continue
		_step(_sim_t + h)
		steps += 1


## Swap pp for a simulated spectator at time t, in the pose they're in then.
func _swap_in(pp: Dictionary, t: float) -> void:
	if pp["sim"] != null:
		return
	var e: Dictionary = Spectator.blended(pp["pose"])
	var c: Dictionary = pp["clip"]
	if not c.is_empty() and t >= float(pp["cheer"]) and t <= float(pp["cheer"]) + float(c["len"]):
		e = Clips.pose(c, t - float(pp["cheer"]), pp["pose"])
	var base: Transform3D = pp["base"]
	var s := base.basis.get_scale().x
	var b := PointBody.new()
	b.reset(e["p"])
	var floor_y := _floor_y
	var dohyo := _dohyo
	b.ground = func(x: float, z: float) -> float:
		var w := base * Vector3(x, 0.0, z)
		return ((DohyoShape.ground_y(w.x, w.z) if dohyo else floor_y) - base.origin.y) / s
	var fig := _figure(pp)
	fig.transform = base
	add_child(fig)
	fig.set_pose(e["p"], null)
	if not shadows:
		for part in fig.get_children():
			if part is GeometryInstance3D:
				(part as GeometryInstance3D).cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	(pp["node"] as Node3D).visible = false
	var sm := {"pp": pp, "b": b, "fig": fig, "xf": base, "inv": base.affine_inverse(), "s": s,
		"hold": e["p"], "asleep": false}
	pp["sim"] = sm
	_sims.append(sm)


func _step(t: float) -> void:
	while _next_swap < _swaps.size() and float(_swaps[_next_swap][0]) <= t:
		_swap_in(_swaps[_next_swap][1], t)
		_next_swap += 1
	_cache_wrestlers(t)
	var hips_w: Array = []
	for sm in _sims:
		hips_w.append((sm["xf"] as Transform3D) * Rig.hips_mid(sm["b"].x))
	for k in hips_w.size():          # any swapped in by a touch this step start next step
		var sm: Dictionary = _sims[k]
		var b: PointBody = sm["b"]
		if sm["asleep"]:
			if _wrestler_near(hips_w[k], WAKE):
				sm["asleep"] = false
			else:
				continue
		var caps := _local_caps(sm, hips_w[k], k, hips_w)
		var acc := b.gravity_acc()
		if b.knocked:
			b.drive_flail(b.flail_target(), t, acc)
		else:
			b.drive_stand(sm["hold"], acc)
		var sim: Array = range(PointBody.N_BODY)
		b.integrate(acc, sim)
		for it in PointBody.ITERATIONS:
			b.solve_links()
			if not caps.is_empty() and (it == 0 or it == PointBody.ITERATIONS - 1):
				b.collide_capsules(caps, PointBody.COLLIDERS, it == 0, t)
			if b.knocked:
				if it % 2 == 1:
					b.collide_self()
				for i in sim:
					b.collide_ground(i, PointBody.FRICTION_DOWN)
		b.finish(sim)
		if b.knocked:
			_touch_still(sm, hips_w[k], t)
			if t - b.knock_t > PointBody.FLAIL_FADE:
				var fast := 0.0
				for i in PointBody.N_BODY:
					fast = maxf(fast, b.v[i].length())
				sm["asleep"] = fast < SLEEP_SPEED
	_sim_t = t


## The wrestlers' capsules at time t (world), with their velocities.
func _cache_wrestlers(t: float) -> void:
	var prev := _wcache if absf(_wcache_t - (t - PointBody.H)) < 1e-6 else []
	_wcache = []
	_wcache_t = t
	var fr := ReplayGeoms.frame_at(_frames, _dt, t)
	var k := 0
	for w in _wrestlers:
		for c in ReplayGeoms.world(w["geoms"], _frames, fr):
			var vel := Vector3.ZERO
			if k < prev.size():
				vel = (((c[0] as Vector3) + (c[1] as Vector3)) - ((prev[k][0] as Vector3) + (prev[k][1] as Vector3))) * 0.5 / PointBody.H
			_wcache.append([c[0], c[1], c[2], vel])
			k += 1


func _wrestler_near(at: Vector3, d: float) -> bool:
	for c in _wcache:
		if _closest(c[0], c[1], at).distance_to(at) < d:
			return true
	return false


## What may touch simulated spectator k this step, in their body's frame: the
## wrestlers' capsules near them (any touch knocks them over) and the other
## simulated spectators' parts near them (knocking only if fast enough).
func _local_caps(sm: Dictionary, hips: Vector3, k: int, hips_w: Array) -> Array:
	var inv: Transform3D = sm["inv"]
	var s: float = sm["s"]
	var out: Array = []
	for c in _wcache:
		if _closest(c[0], c[1], hips).distance_to(hips) > REACH:
			continue
		out.append([inv * (c[0] as Vector3), inv * (c[1] as Vector3), float(c[2]) / s, inv.basis * (c[3] as Vector3), -INF])
	for j in hips_w.size():
		if j == k or (hips_w[j] as Vector3).distance_to(hips) > BODY_NEAR:
			continue
		var o: Dictionary = _sims[j]
		var ob: PointBody = o["b"]
		var oxf: Transform3D = o["xf"]
		var os: float = o["s"]
		for col in PointBody.COLLIDERS:
			var a: Vector3 = oxf * ob.x[col[0]]
			var e: Vector3 = oxf * ob.x[col[1]]
			var vel: Vector3 = oxf.basis * ((ob.v[col[0]] + ob.v[col[1]]) * 0.5)
			out.append([inv * a, inv * e, float(col[2]) * os / s, inv.basis * vel])
	return out


## A falling spectator touching a still one swaps them in (they then get pushed for real).
func _touch_still(sm: Dictionary, hips: Vector3, t: float) -> void:
	var b: PointBody = sm["b"]
	var xf: Transform3D = sm["xf"]
	var s: float = sm["s"]
	var caps: Array = []
	for pp in _people:
		if pp["sim"] != null:
			continue
		var sp: Vector3 = pp["spheres"][2][0]
		if sp.distance_to(hips) > TOUCH_NEAR:
			continue
		if caps.is_empty():
			for col in PointBody.COLLIDERS:
				caps.append([xf * b.x[col[0]], xf * b.x[col[1]], float(col[2]) * s])
		if _touches(caps, pp):
			_swap_in(pp, t)


# ---------------------------------------------------------------------- reactions

## The replay's cues for the crowd: for now the win cheer, timed from the
## bout-ending touch (the viewer's event icons find it; re-planned if they
## haven't yet when the replay is set up, or it changes).
func _plan_reactions() -> void:
	var icons = get_parent().get("icons")
	var win: Dictionary = icons.win_touch if icons != null and "win_touch" in icons else {}
	var t := float(win["t"]) if win.has("t") else NAN
	var result = _data.get("result") if _data is Dictionary else null
	if is_nan(t) and result is Dictionary and result.has("t") and result.get("win") != result.get("loss") \
			and not result.get("truncated", false) and not result.get("stalled", false):
		t = float(result["t"])       # decided, but no touch down (pushed out, or a drill dummy that doesn't log touches)
	if is_same(t, _win_t) or (is_nan(t) and is_nan(_win_t)):
		return
	_win_t = t
	var rng := RandomNumberGenerator.new()
	rng.seed = SEED + 17
	for pp in _cue:
		if pp["moving"]:
			if baked:
				Clips.show_still(pp["node"], pp["pose"], self)
			else:
				pp["node"].set_named_pose(pp["pose"])
			pp["moving"] = false
	_cue.clear()
	for pp in _people:
		pp["cheer"] = NAN
		var jitter := rng.randf_range(0.0, WAVE_JITTER)
		var pick := rng.randi()
		if is_nan(t) or pp["shimpan"]:
			continue
		var clips := Clips.variants(pp["seat"], CHEER)
		if clips.is_empty():
			continue
		pp["clip"] = clips[pick % clips.size()]
		var at: Vector3 = (pp["base"] as Transform3D).origin
		var out := maxf(Vector2(at.x, at.z).length() - _ring, 0.0)
		pp["cheer"] = t + out / WAVE_SPEED + jitter
		if baked:
			Clips.animation(pp["clip"], pp["pose"])     # built now, not mid-wave
		_cue.append(pp)
	_reset_sim()      # a swap takes the pose it's in, which the cheer may change


# ---------------------------------------------------------------------- drawing

func _draw(t: float) -> void:
	for pp in _cue:
		if pp["sim"] != null:
			continue
		var c: Dictionary = pp["clip"]
		var tau := t - float(pp["cheer"])
		var moving := tau > 0.0 and tau < float(c["len"])
		if baked:
			if moving:
				if not pp["moving"]:
					Clips.start_clip(pp["node"], pp["ap"], c, pp["pose"])
					pp["moving"] = true
				(pp["ap"] as AnimationPlayer).seek(tau, true)
			elif pp["moving"]:
				Clips.show_still(pp["node"], pp["pose"], self)
				pp["moving"] = false
		elif moving:
			var e := Clips.pose(c, tau, pp["pose"])
			pp["node"].set_pose(e["p"], e["look"])
			pp["moving"] = true
		elif pp["moving"]:
			pp["node"].set_named_pose(pp["pose"])
			pp["moving"] = false
	var alpha := clampf((t - (_sim_t - PointBody.H)) / PointBody.H, 0.0, 1.0)
	for sm in _sims:
		var b: PointBody = sm["b"]
		var p := PackedVector3Array()
		p.resize(PointBody.N_BODY)
		for i in PointBody.N_BODY:
			p[i] = b.prev[i].lerp(b.x[i], alpha)
		sm["fig"].set_pose(p, null)
		if faces and sm["fig"].face:
			sm["fig"].face.update(t)
	if faces:
		for pp in _people:
			if pp["face"] and pp["sim"] == null:
				pp["face"].update(t)


# ---------------------------------------------------------------------- benchmark

func _bench_step(delta: float) -> void:
	if _bench_i < 0:
		DisplayServer.window_set_vsync_mode(DisplayServer.VSYNC_DISABLED)
		Engine.max_fps = 0
		_bench_i = 0
		set_mode(MODES[0])
		_bench_t = -1.5
		return
	_bench_t += delta
	if _bench_t < 0.0:
		return              # settling (building, shader compiles)
	_bench_frames += 1
	if _bench_t < _bench:
		return
	var ms := 1000.0 * _bench_t / _bench_frames
	_bench_out.append("%-8s %4d heads  %6.2f ms  %6.1f fps" % [mode, _people.size(), ms, 1000.0 / ms])
	print("crowd bench (%s): %s" % ["baked" if baked else "parts", _bench_out.back()])
	_bench_i += 1
	_bench_frames = 0
	_bench_t = -1.5
	if _bench_i >= MODES.size():
		print("crowd bench done")
		get_tree().quit()
		return
	set_mode(MODES[_bench_i])
