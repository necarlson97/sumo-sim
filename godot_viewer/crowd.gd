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
## (17 meshes each, posed on the CPU) instead of the instances, for comparison;
## `--crowd-shadows=0` stops them casting shadows, `--crowd-idle=K` scales their
## breathing and head bobbing (spectator_instances.gd IDLE; 0 still). Colours (robes, skin,
## cushions) are the seater's, pale by default so the crowd almost blends in.
## The seating is seeded, so every replay gets the same crowd, and a denser
## setting keeps the sparser one's spectators where they were.
##
## Everyone is drawn by spectator_instances.gd: a MultiMesh per seat, each
## spectator an instance posed in the vertex shader from a bone texture of
## clips (spectator_clips.gd, recorded from the spring body by
## spectator_bake.tscn), each on their own start time, so the CPU sets one
## uniform a frame however many move. With --crowd-faces, each face is its own
## node placed on the head from the same bone data.
##
## Reactions: the replay cues the crowd (_plan_reactions has the list): a
## few cheer at the tachiai, those facing a wrestler come to the edge point or
## pray, and everyone cheers in a wave when the bout ends. One clip at a time
## each; the win cheer waits for one already playing.
##
## Knocked into: just before a wrestler part (the replay's geoms, as capsules)
## first touches a spectator's spheres (head, chest, hips, knees; found once per
## replay), the still spectator is swapped for a simulated one, the gyoji's
## active ragdoll (point_body.gd) held in their pose, which the wrestler then
## really hits: any touch knocks them over, clutching where they were hit and
## slowly curling up. Only a wrestler's touch does that: simulated
## spectators push each other, but the still ones are fixed colliders
## (STILL_CAPS, colliders_near(), also the gyoji's) that the falling ones
## land against and that stay seated, so there are no pile-ups. The bodies
## run at SIM_H (coarser than the gyoji's) and are recorded (sim_recording.gd)
## ahead of the playhead, so playing and scrubbing only look the recording up.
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
const Instances = preload("res://spectator_instances.gd")
const ReplayGeoms = preload("res://replay_geoms.gd")
const Rig = preload("res://announcer_rig.gd")
const SimRecording = preload("res://sim_recording.gd")

const MODES := ["off", "shimpan", "10%", "50%", "100%"]
const SEED := 7
const MIRROR_SHARE := 0.5       # of the spectators drawn mirrored (left for right), for variety
const CUSHION_TONES := 6        # pillow colours drawn (each one MultiMesh): the seater's, bucketed
const EYES := ["beady", "wide", "squint", "half_lidded", "small squint", "thin beady", "less wide", "tired wide"]
const MOUTHS := ["flat", "small smile", "small flat", "smirk", "open", "small smirk", "grin", "frown"]
# knocking over
const NEAR := 1.2               # m inside the mound's foot a wrestler's pelvis must be past before parts are checked
const REACH := 2.0              # m: spectators further than this from the pelvis aren't checked
const LEAD := 0.15              # s before the first touch a spectator is swapped for a simulated one
const MAX_STEPS := 2400         # simulation steps per rendered frame, when catching up
const BODY_NEAR := 1.6          # m between hips for simulated spectators to push each other
const BODY_REACH := 1.2         # m from a simulated spectator's hips: the capsules it is tested against
const CELL := 1.0               # m, the still spectators' collider grid
## a still spectator as a collider: a few coarse capsules [from, to, radius] ("hips" / "shoulders": the midpoints)
const STILL_CAPS := [["hips", "shoulders", 0.17], [Rig.HEAD, Rig.HEAD, 0.12], [Rig.HIP_L, Rig.KNEE_L, 0.09],
	[Rig.HIP_R, Rig.KNEE_R, 0.09], [Rig.KNEE_L, Rig.ANKLE_L, 0.07], [Rig.KNEE_R, Rig.ANKLE_R, 0.07]]
const SIM_H := 1.0 / 60.0       # s per step of the simulated spectators (the gyoji: 1/120)
const SIM_ITER := 4             # link / contact passes per step (the gyoji: 6)
const AHEAD := 4000             # us a frame spent recording ahead of the playhead
const END_HOLD := 1.5           # s recorded past the last frame (the viewer holds it)
const SLEEP_SPEED := 0.03       # m/s: down SHOCK_FADE and this still, a simulated spectator stops being stepped ...
const WAKE := 1.5               # ... until a wrestler part comes this close
# the win cheer
const WAVE_SPEED := 20.0        # m/s out from the nearest spectator
const WAVE_JITTER := 0.12       # s, each spectator's own lag at most
const CHEER := "overhead"       # the clip
# other cues (_plan_reactions)
const TACHIAI_SHARE := 0.1      # of the crowd who cheer at the tachiai
const EDGE_IN := 0.5            # m inside the bales a wrestler's pelvis comes: an edge moment ...
const EDGE_OUT := 0.8           # ... over once it's back this far in
const EDGE_SLICE := 45.0        # degrees: the pie slice of spectators toward that point who react ...
const EDGE_ODDS := {"point": 0.25, "pray": 0.1}   # ... this share each (the rest do nothing)
const EDGE_LAG := 0.3           # s: within this of the moment

var mode := "off"
var _chosen := false            # the mode came from the command line or the A key: venues don't change it
var _ground: Node = null        # the host's ground the crowd was built for (a venue seats and colours it)
var faces := false
var baked := true
var shadows := true             # spectators cast shadows (`--crowd-shadows=0` for none)
var idle := 1.0                 # scales their idling (`--crowd-idle=K`)
var _data = null
var _built_key := []
## per spectator: {node (baked MeshInstance3D, or a live figure), ap (its
## AnimationPlayer, baked), base: Transform3D, pose, seat, spheres: [[Vector3
## world, r]], touch: s (first wrestler touch) or NAN, cheer: s or NAN, clip,
## sim (its simulated body, or null), face, shimpan, skin, robe, info}
var _people: Array = []
var _cued: Array = []           # the people with any cues
var _cue_events: Array = []     # [t, person, cue] every cue's start, by t
var _cue_next := 0              # the next of them to put on
var _cue_at := -INF             # the time they were last put on for
var _cues_key := []             # what the cues were planned from: [win t, clash t]
var _edges: Array = []          # [t, angle] wrestlers coming to the edge (_find_edges)
var shimpan := true            # seat the five judges (a host may set false: interview.gd's empty hall)
var _inst: Node3D = null        # spectator_instances.gd: everyone, baked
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
var _rec := SimRecording.new(SIM_H)   # the simulated spectators, recorded: {person index: points}
var _grid := {}                 # Vector2i cell -> [person index]: still spectators' colliders
var _still_key := []           # capsules_at(): what _still_low was made for
var _still_low: Array = []      # per person, their still capsules low enough
var collider_version := 0       # bumped whenever the crowd (its colliders) changes; the gyoji re-records
var _bench := 0.0               # s per setting, 0: no benchmark
var _bench_i := -1
var _bench_t := 0.0
var _bench_frames := 0
var _bench_out: Array = []


func _ready() -> void:
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--crowd="):
			mode = arg.substr(8)
			_chosen = true
		elif arg == "--crowd-faces":
			faces = true
		elif arg == "--crowd-shadows=0":
			shadows = false
		elif arg.begins_with("--crowd-idle="):
			idle = float(arg.substr(13))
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
		_chosen = true
		get_viewport().set_input_as_handled()


## A mode picked by hand (the footer's crowd dropdown): venues don't change it then, as with A.
func pick(m: String) -> void:
	set_mode(m)
	_chosen = true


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
	var g = host.get("ground") if host else null
	if g != _ground:
		# a venue fills its own seats, as full as it likes unless told otherwise
		_ground = g
		if not _chosen:
			mode = str(g.get("crowd_mode")) if g and g.get("crowd_mode") != null else "off"
		_built_key = []
		_data = null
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
	_drop_sims()
	for c in get_children():
		c.queue_free()
	_people.clear()
	_grid.clear()
	collider_version += 1
	_cued.clear()
	_cue_events.clear()
	_cues_key = []
	_inst = null
	_sims.clear()
	_swaps.clear()


func _setup(data: Dictionary) -> void:
	_dohyo = DohyoShape.in_replay(data)
	_floor_y = -DohyoShape.value("clay_height") if _dohyo else 0.0
	_frames = data["frames"]
	_dt = float(data["dt"])
	_duration = _frames.size() * _dt
	var key := [mode, _floor_y, faces, baked, shimpan]
	if key != _built_key:
		_build(_floor_y)
		_built_key = key
		_keep_clear()
	_ring = float(data.get("ring_radius", DohyoShape.value("ring_radius")))
	_wrestlers = ReplayGeoms.wrestlers(data)
	_cues_key = []
	_find_edges()
	_find_touches()
	_reset_sim()


## Head count and colour settings for the seater: "shimpan", "N%" (of the
## cushions) or "N" (heads).
func _opts() -> Dictionary:
	var o := {"seed": SEED, "shimpan": shimpan}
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
	var seats: Dictionary = _ground.seats(floor_y) if _ground and _ground.has_method("seats") else Pillows.dohyo(floor_y)
	var opts := _opts()
	if _ground and _ground.has_method("crowd_opts"):
		opts.merge(_ground.crowd_opts(), true)
	var tones := Seater.pillow_colors(seats["pillows"], opts)
	# (a pillow with "cushion": false is a bare seat: a bench, a bleacher's tread)
	var order: Array = range(tones.size()).filter(func(i): return seats["pillows"][i].get("cushion", true))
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
	var judge: Color = opts["shimpan_pillow"] if opts.has("shimpan_pillow") else _shimpan_cushion(order.map(func(i): return tones[i]))
	_cushions(seats["shimpan"], judge, floor_y)
	var rng := RandomNumberGenerator.new()
	rng.seed = SEED
	var flip := RandomNumberGenerator.new()      # its own stream, so the faces stay who they were
	flip.seed = SEED + 71
	var by_seat := Spectator.SpectatorPoses.by_seat()
	for s in Seater.seat(seats, opts):
		var pose: String = s["pose"]
		var sc: float = s["scale"]
		# mirrored: their own x flipped, so everything placed through base (colliders, faces,
		# figures, a knocked one's simulation, which runs in this frame) is mirrored with them
		var mirror := -1.0 if flip.randf() < MIRROR_SHARE else 1.0
		var base := Transform3D(Basis(Vector3.UP, s["yaw"]).scaled(Vector3.ONE * sc) * Basis.from_scale(Vector3(mirror, 1, 1)), s["at"])
		var info := {"eyes": EYES[rng.randi() % EYES.size()], "mouth": MOUTHS[rng.randi() % MOUTHS.size()],
			"name": "spectator%d" % _people.size()}
		var seat := _seat_of(pose, by_seat)
		var pp := {"i": _people.size(), "base": base, "mirrored": mirror < 0.0, "pose": pose, "seat": seat, "touch": NAN,
			"cues": [], "active": null, "sim": null, "face": null, "shimpan": s["shimpan"], "skin": s["skin"], "robe": s["robe"],
			"info": info, "node": null, "moving": false, "still": Clips.still_row(pose, Instances.seat_pose(seat)),
			"row": 0, "start": Instances.FAR}
		pp["row"] = pp["still"]
		if baked:
			if faces:
				pp["face"] = _face(info, s["skin"])
		else:
			var node := _figure(pp)
			node.transform = base
			add_child(node)
			node.set_named_pose(pose)
			pp["node"] = node
			pp["face"] = node.face
			if not shadows:
				_no_shadows(node)
		var p: PackedVector3Array = Spectator.poses()[pose]["p"]
		var spheres: Array = []
		for e in [[p[Rig.HEAD], 0.13], [p[Rig.CHEST], 0.17], [Rig.hips_mid(p), 0.18], [p[Rig.KNEE_L], 0.1], [p[Rig.KNEE_R], 0.1]]:
			spheres.append([base * (e[0] as Vector3), float(e[1]) * sc])
		pp["spheres"] = spheres
		var caps: Array = []
		for col in STILL_CAPS:
			caps.append([base * _cap_end(p, col[0]), base * _cap_end(p, col[1]), float(col[2]) * sc, Vector3.ZERO, INF])
		pp["caps"] = caps
		var cell := Vector2i(floori(base.origin.x / CELL), floori(base.origin.z / CELL))
		if not _grid.has(cell):
			_grid[cell] = []
		_grid[cell].append(pp["i"])
		_people.append(pp)
	collider_version += 1
	if baked:
		_inst = Instances.new()
		_inst.shadows = shadows
		_inst.idle = idle
		add_child(_inst)
		_inst.setup(_people.map(func(pp): return {"base": pp["base"], "mirrored": pp["mirrored"], "seat": pp["seat"], "row": pp["row"],
			"start": pp["start"], "robe": pp["robe"], "skin": pp["skin"]}))


## The shimpan's cushion colour: a grey at the spectators' cushions' mean OKLab
## lightness (mid grey with none), unless the opts name one ("shimpan_pillow":
## a venue's `shimpan_pillow_role`).
static func _shimpan_cushion(tones: Array) -> Color:
	if tones.is_empty():
		return Color.from_ok_hsl(0.0, 0.0, 0.5)
	var l := 0.0
	for c in tones:
		l += (c as Color).ok_hsl_l / tones.size()
	return Color.from_ok_hsl(0.0, 0.0, l)


## A STILL_CAPS end in pose p: a point, or the hips' / shoulders' midpoint.
static func _cap_end(p: PackedVector3Array, e) -> Vector3:
	if e is String:
		return Rig.hips_mid(p) if e == "hips" else (p[Rig.SH_L] + p[Rig.SH_R]) * 0.5
	return p[e]


func _no_shadows(fig: Node) -> void:
	for part in fig.get_children():
		if part is GeometryInstance3D:
			(part as GeometryInstance3D).cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF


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
		mm.set_instance_transform(i, Transform3D(Basis(Vector3.UP, list[i]["yaw"]), Vector3(at.x, at.y - Pillows.CUSHION.y * 0.5, at.z)))
	var mmi := MultiMeshInstance3D.new()
	mmi.multimesh = mm
	mmi.material_override = Style.toon(color, 0.004)
	add_child(mmi)


## A face for an instanced spectator (--crowd-faces): its own node, placed on
## the head each frame from the bone data (_draw), as announcer_figure.gd places one.
func _face(info: Dictionary, skin: Color) -> Node3D:
	var head := Node3D.new()
	add_child(head)
	var pivot := Node3D.new()
	pivot.basis = Basis(Vector3(0, 0, 1), Vector3.UP, Vector3(-1, 0, 0))
	head.add_child(pivot)
	var f := Face.new()
	pivot.add_child(f)
	f.setup(info, 0.02, maxf(_duration, 60.0), Vector3.ZERO, Spectator.HEAD_R)
	f.tint(skin)
	return f


## Hide everyone seated within a host's `crowd_clear` segments: [[a, b, radius], ...]
## (Vector3 ends, m on the floor plane), so nobody sits in a fixed shot (interview.gd).
func _keep_clear() -> void:
	var host := get_parent()
	var segs = host.get("crowd_clear") if host else null
	if not segs is Array or (segs as Array).is_empty():
		return
	for pp in _people:
		var at: Vector3 = (pp["base"] as Transform3D).origin
		var p := Vector2(at.x, at.z)
		for sg in segs:
			var a := Vector2(sg[0].x, sg[0].z)
			var b := Vector2(sg[1].x, sg[1].z)
			var ab := b - a
			var k := clampf((p - a).dot(ab) / maxf(ab.length_squared(), 1e-6), 0.0, 1.0)
			if p.distance_to(a + ab * k) < float(sg[2]):
				_set_shown(pp, false)
				break


## Show or hide pp's own drawing (an instance, or its live figure, and any face).
func _set_shown(pp: Dictionary, shown: bool) -> void:
	if baked:
		_inst.set_hidden(pp["i"], not shown)
		if pp["face"]:
			(pp["face"].get_parent().get_parent() as Node3D).visible = shown
	else:
		(pp["node"] as Node3D).visible = shown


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

## How many spectators sit now, the shimpan left out (replay_sound.gd's crowd tiers).
func head_count() -> int:
	var n := 0
	for pp in _people:
		if not pp["shimpan"]:
			n += 1
	return n


## Everyone seated, for a camera among them (announcer_cams.gd crowd cameras):
## [{head: Vector3 (this node's frame, the still pose's head centre), chest,
## shimpan: bool}], in seating order; empty while the crowd is off.
func seated() -> Array:
	var out: Array = []
	for pp in _people:
		out.append({"head": pp["spheres"][0][0], "chest": pp["spheres"][1][0], "shimpan": pp["shimpan"]})
	return out


## The still spectators' capsules near world point `at` (within `r` of it), as
## fixed colliders [a, b, r, velocity 0, knock speed INF]: what knocked-over
## spectators (and the gyoji, gyoji.gd) land against. `skip_sims`: leave out
## those swapped for simulated ones (the crowd's own simulation; the gyoji's,
## recorded on its own, takes everyone as sitting).
## Every spectator as capsules at replay time t ([a, b, r], world) that reach
## below height `below`: the seated ones as they sit (STILL_CAPS), the
## knocked-over ones as recorded; for things they push about
## (venues/parts/smoke_trails.gd).
func capsules_at(t: float, below: float) -> Array:
	if _still_key != [collider_version, below]:
		_still_key = [collider_version, below]
		_still_low.clear()
		for pp in _people:
			var mine: Array = []
			for c in pp["caps"]:
				if minf((c[0] as Vector3).y, (c[1] as Vector3).y) - float(c[2]) < below:
					mine.append([c[0], c[1], c[2]])
			_still_low.append(mine)
	var pr := _rec.pair(t)
	var fa: Dictionary = pr[0] if pr[0] != null else {}
	var fb: Dictionary = pr[1] if pr[1] != null else {}
	var out: Array = []
	for i in _people.size():
		if fa.has(i):
			continue        # knocked over: below
		out.append_array(_still_low[i])
	for sm in _sims:
		var i: int = sm["pp"]["i"]
		if not fa.has(i):
			continue
		var pa: PackedVector3Array = fa[i]
		var pb: PackedVector3Array = fb.get(i, pa)
		var xf: Transform3D = sm["xf"]
		var s: float = sm["s"]
		for c in PointBody.COLLIDERS:
			var a: Vector3 = xf * pa[c[0]].lerp(pb[c[0]], pr[2])
			var b: Vector3 = xf * pa[c[1]].lerp(pb[c[1]], pr[2])
			if minf(a.y, b.y) - float(c[2]) * s < below:
				out.append([a, b, float(c[2]) * s])
	return out


func colliders_near(at: Vector3, r: float, skip_sims := false) -> Array:
	var out: Array = []
	var reach := r + 0.9
	for cx in range(floori((at.x - reach) / CELL), floori((at.x + reach) / CELL) + 1):
		for cz in range(floori((at.z - reach) / CELL), floori((at.z + reach) / CELL) + 1):
			for i in _grid.get(Vector2i(cx, cz), []):
				var pp: Dictionary = _people[i]
				if skip_sims and pp["sim"] != null:
					continue
				for c in pp["caps"]:
					if _closest(c[0], c[1], at).distance_to(at) < r + float(c[2]):
						out.append(c)
	return out


func _reset_sim() -> void:
	for sm in _sims:
		if sm["shown"]:
			_set_shown(sm["pp"], true)
		(sm["fig"] as Node).queue_free()
	_drop_sims()
	_sim_t = 0.0
	_next_swap = 0
	_wcache = []
	_wcache_t = -1.0
	_rec.clear()
	_rec.push({})


## Forget the simulated spectators (a person and their simulation point at each other).
func _drop_sims() -> void:
	for sm in _sims:
		sm["pp"]["sim"] = null
		sm.clear()
	_sims.clear()


func _exit_tree() -> void:
	_drop_sims()


## Record the simulated spectators up to replay time t, then ahead of it
## while the frame has time (AHEAD), so playing and scrubbing just look it up.
func _simulate(t: float) -> void:
	if _swaps.is_empty():
		return
	_rec.run(_record_step, t, _duration + END_HOLD, AHEAD, MAX_STEPS)


func _record_step() -> void:
	if _sims.is_empty() and _next_swap >= _swaps.size():
		_rec.done = true        # nobody left to swap in
		return
	_step(_sim_t + SIM_H)
	var snap := {}
	for sm in _sims:
		snap[sm["pp"]["i"]] = (sm["b"] as PointBody).x.duplicate()
	_rec.push(snap)


## Swap pp for a simulated spectator at time t, in the pose they're in then.
## Its figure is shown (and pp's own drawing hidden) only while the recording
## at the playhead has it (_draw).
func _swap_in(pp: Dictionary, t: float) -> void:
	if pp["sim"] != null:
		return
	var e: Dictionary = Spectator.blended(pp["pose"])
	var cue = _active_cue(pp, t)
	if cue != null and t <= float(cue[0]) + float(cue[2]["len"]):
		e = Clips.pose(cue[2], t - float(cue[0]), pp["pose"])
	var base: Transform3D = pp["base"]
	var s := base.basis.y.length()      # (get_scale() goes negative on a mirrored one)
	var b := PointBody.new()
	b.h = SIM_H
	b.reset(e["p"])
	# out among the seats the floor is flat: its height in the body's frame
	var floor_y := DohyoShape.ground_y(base.origin.x, base.origin.z) if _dohyo else _floor_y
	if base.origin.y - Pillows.CUSHION.y > floor_y + 0.1:
		floor_y = base.origin.y - Pillows.CUSHION.y     # sitting up on a venue's platform: they fall onto it
	b.flat_ground = (floor_y - base.origin.y) / s
	var fig := _figure(pp)
	fig.transform = base
	fig.visible = false
	add_child(fig)
	fig.set_pose(e["p"], null)
	if not shadows:
		_no_shadows(fig)
	var sm := {"pp": pp, "b": b, "fig": fig, "xf": base, "inv": base.affine_inverse(), "s": s,
		"hold": e["p"], "asleep": false, "shown": false}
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
	for k in hips_w.size():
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
			b.drive_hurt(b.hurt_target(), acc)
		else:
			b.drive_stand(sm["hold"], acc)
		var sim: Array = range(PointBody.N_BODY)
		b.integrate(acc, sim)
		for it in SIM_ITER:
			b.solve_links()
			if not caps.is_empty() and (it == 0 or it == SIM_ITER - 1):
				b.collide_capsules(caps, PointBody.COLLIDERS, it == 0, t)
			if b.knocked:
				if it % 2 == 1:
					b.collide_self()
				for i in sim:
					b.collide_ground(i, PointBody.FRICTION_DOWN)
		b.finish(sim)
		if b.knocked and t - b.knock_t > PointBody.SHOCK_FADE:
			var fast := 0.0
			for i in PointBody.N_BODY:
				fast = maxf(fast, b.v[i].length())
			sm["asleep"] = fast < SLEEP_SPEED
	_sim_t = t


## The wrestlers' capsules at time t (world), with their velocities.
func _cache_wrestlers(t: float) -> void:
	var prev := _wcache if absf(_wcache_t - (t - SIM_H)) < 1e-6 else []
	_wcache = []
	_wcache_t = t
	var fr := ReplayGeoms.frame_at(_frames, _dt, t)
	var k := 0
	for w in _wrestlers:
		for c in ReplayGeoms.world(w["geoms"], _frames, fr):
			var vel := Vector3.ZERO
			if k < prev.size():
				vel = (((c[0] as Vector3) + (c[1] as Vector3)) - ((prev[k][0] as Vector3) + (prev[k][1] as Vector3))) * 0.5 / SIM_H
			_wcache.append([c[0], c[1], c[2], vel])
			k += 1


func _wrestler_near(at: Vector3, d: float) -> bool:
	for c in _wcache:
		if _closest(c[0], c[1], at).distance_to(at) < d:
			return true
	return false


## What may touch simulated spectator k this step, near them and in their
## body's frame: the wrestlers' capsules (any touch knocks them over), the
## other simulated spectators' parts (knocking only if fast enough) and, once
## they're falling, the still spectators (fixed, never knocking: they stay put).
func _local_caps(sm: Dictionary, hips: Vector3, k: int, hips_w: Array) -> Array:
	var inv: Transform3D = sm["inv"]
	var s: float = sm["s"]
	var out: Array = []
	for c in _wcache:
		if _closest(c[0], c[1], hips).distance_to(hips) < BODY_REACH + float(c[2]):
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
			if _closest(a, e, hips).distance_to(hips) > BODY_REACH:
				continue
			var vel: Vector3 = oxf.basis * ((ob.v[col[0]] + ob.v[col[1]]) * 0.5)
			out.append([inv * a, inv * e, float(col[2]) * os / s, inv.basis * vel])
	if (sm["b"] as PointBody).knocked:
		for c in colliders_near(hips, BODY_REACH, true):
			out.append([inv * (c[0] as Vector3), inv * (c[1] as Vector3), float(c[2]) / s, Vector3.ZERO, INF])
	return out


# ---------------------------------------------------------------------- reactions

## The replay's cues for the crowd, each a clip some spectators play
## (re-planned whenever what they're timed from changes: the event icons find
## the clash and the bout-ending touch after the replay is set up):
##   tachiai    TACHIAI_SHARE of them cheer ("overhead"), in a wave from the
##              clash (event_icons clash_t, the first hard contact)
##   edge       a wrestler's pelvis coming within EDGE_IN of the bales (_edges):
##              those in the EDGE_SLICE pie slice toward that point point or
##              pray (EDGE_ODDS; the rest do nothing), within EDGE_LAG
##   win        everyone cheers in a wave from the bout-ending touch
## A spectator plays one clip at a time: a cue landing while they're still in
## one is dropped, but the win cheer waits for it to end and then goes.
## The wave: WAVE_SPEED m/s out from the nearest one, who goes exactly at the
## moment, plus up to WAVE_JITTER each.
func _plan_reactions() -> void:
	var icons = get_parent().get("icons")
	var win: Dictionary = icons.win_touch if icons != null and "win_touch" in icons else {}
	var win_t := float(win["t"]) if win.has("t") else -1.0
	var result = _data.get("result") if _data is Dictionary else null
	if win_t < 0.0 and result is Dictionary and result.has("t") and result.get("win") != result.get("loss") \
			and not result.get("truncated", false) and not result.get("stalled", false):
		win_t = float(result["t"])   # decided, but no touch down (pushed out, or a drill dummy that doesn't log touches)
	var clash := float(icons.clash_t) if icons != null and "clash_t" in icons else -1.0
	var key := [win_t, clash]
	if key == _cues_key:
		return
	_cues_key = key
	var crowd: Array = _people.filter(func(pp): return not pp["shimpan"])
	var reqs: Array = []        # [t, person, action, waits (the win cheer), pick]
	if clash >= 0.0:
		var rng := RandomNumberGenerator.new()
		rng.seed = SEED + 31
		var few: Array = crowd.filter(func(_pp): return rng.randf() < TACHIAI_SHARE)
		for w in _wave(clash, few, SEED + 37):
			reqs.append([w[0], w[1], CHEER, false, w[2]])
	for ei in _edges.size():
		var e: Array = _edges[ei]
		var rng := RandomNumberGenerator.new()
		rng.seed = SEED + 53 + 7 * ei
		for pp in crowd:
			var roll := rng.randf()
			var lag := rng.randf_range(0.0, EDGE_LAG)
			var pick := rng.randi()
			var at: Vector3 = (pp["base"] as Transform3D).origin
			if absf(wrapf(atan2(at.z, at.x) - float(e[1]), -PI, PI)) > deg_to_rad(EDGE_SLICE) * 0.5:
				continue
			var odds := 0.0
			for action in EDGE_ODDS:
				odds += float(EDGE_ODDS[action])
				if roll < odds:
					reqs.append([float(e[0]) + lag, pp, action, false, pick])
					break
	if win_t >= 0.0:
		for w in _wave(win_t, crowd, SEED + 17):
			reqs.append([w[0], w[1], CHEER, true, w[2]])
	reqs.sort_custom(func(a, b): return a[0] < b[0])
	# every spectator back to still; their cues, one clip at a time
	for pp in _cued:
		if pp["moving"]:
			pp["node"].set_named_pose(pp["pose"])
			pp["moving"] = false
	for pp in _people:
		pp["cues"] = []
		pp["active"] = null
		pp["row"] = pp["still"]
		pp["start"] = Instances.FAR
		if baked:
			_inst.set_cue(pp["i"], pp["row"], pp["start"])
	_cued.clear()
	_cue_events.clear()
	for r in reqs:
		var pp: Dictionary = r[1]
		var clips := Clips.variants(pp["seat"], r[2])
		if clips.is_empty():
			continue
		var c: Dictionary = clips[int(r[4]) % clips.size()]
		var start: float = r[0]
		var cues: Array = pp["cues"]
		if not cues.is_empty():
			var busy: float = float(cues[-1][0]) + float(cues[-1][2]["len"])
			if start < busy:
				if not r[3]:
					continue
				start = busy
		if cues.is_empty():
			_cued.append(pp)
		var cue := [start, Clips.row(c, pp["pose"]), c]
		cues.append(cue)
		_cue_events.append([start, pp, cue])
	_cue_events.sort_custom(func(a, b): return a[0] < b[0])
	_cue_next = 0
	_cue_at = -INF
	if baked:
		_inst.refresh()
	_reset_sim()      # a swap takes the pose it's in, which the cues may change


## When each of `people` starts a wave from time t: [[t, person, pick]], the
## nearest at t itself, the rest WAVE_SPEED m/s further out, with jitter.
func _wave(t: float, people: Array, seed: int) -> Array:
	var rng := RandomNumberGenerator.new()
	rng.seed = seed
	var out: Array = []
	var first := INF
	for pp in people:
		var at: Vector3 = (pp["base"] as Transform3D).origin
		var lag := maxf(Vector2(at.x, at.z).length() - _ring, 0.0) / WAVE_SPEED + rng.randf_range(0.0, WAVE_JITTER)
		first = minf(first, lag)
		out.append([lag, pp, rng.randi()])
	for w in out:
		w[0] = t + float(w[0]) - first
	return out


## The moments a wrestler's pelvis comes within EDGE_IN of the bales (leaving
## again past EDGE_OUT before the next): [t, angle round the ring (atan2(z, x))].
func _find_edges() -> void:
	_edges.clear()
	if not _dohyo:
		return
	for w in _wrestlers:
		var p0: Array = _frames[0]["p"][w["pelvis"]]
		var near := Vector2(p0[0], p0[2]).length() > _ring - EDGE_IN     # starting there isn't coming to it
		for fi in _frames.size():
			var pa: Array = _frames[fi]["p"][w["pelvis"]]
			var r := Vector2(pa[0], pa[2]).length()
			if not near and r > _ring - EDGE_IN:
				near = true
				_edges.append([fi * _dt, atan2(pa[2], pa[0])])
			elif near and r < _ring - EDGE_OUT:
				near = false
	_edges.sort_custom(func(a, b): return a[0] < b[0])


## pp's cue playing (or last played) at time t, or null before their first.
static func _active_cue(pp: Dictionary, t: float):
	var on = null
	for c in pp["cues"]:
		if float(c[0]) <= t:
			on = c
	return on


## Put the cues that have started by t on (all of them again after going back).
func _apply_cues(t: float) -> void:
	if t < _cue_at:
		for pp in _cued:
			_set_active(pp, _active_cue(pp, t))
		_cue_next = _cue_events.bsearch_custom(t, func(e, x): return float(e[0]) <= x)
	else:
		while _cue_next < _cue_events.size() and float(_cue_events[_cue_next][0]) <= t:
			_set_active(_cue_events[_cue_next][1], _cue_events[_cue_next][2])
			_cue_next += 1
	_cue_at = t


func _set_active(pp: Dictionary, cue) -> void:
	pp["active"] = cue
	pp["row"] = pp["still"] if cue == null else cue[1]
	pp["start"] = Instances.FAR if cue == null else float(cue[0])
	if baked:
		_inst.set_cue(pp["i"], pp["row"], pp["start"])


# ---------------------------------------------------------------------- drawing

func _draw(t: float) -> void:
	_apply_cues(t)
	if baked:
		_inst.set_time(t)
		if _ground and _ground.has_method("crowd_cut"):
			var cam := get_viewport().get_camera_3d()
			if cam:
				_inst.set_cut(_ground.crowd_cut(), Vector2(cam.global_position.x, cam.global_position.z))
	else:
		for pp in _cued:           # live parts (--crowd-bake=0)
			if pp["sim"] != null:
				continue
			var cue = pp["active"]
			var tau := t - float(pp["start"])
			if cue != null and tau > 0.0 and tau < float(cue[2]["len"]):
				var e := Clips.pose(cue[2], tau, pp["pose"])
				pp["node"].set_pose(e["p"], e["look"])
				pp["moving"] = true
			elif pp["moving"]:
				pp["node"].set_named_pose(pp["pose"])
				pp["moving"] = false
	var pr := _rec.pair(t)
	var fa: Dictionary = pr[0] if pr[0] != null else {}
	var fb: Dictionary = pr[1] if pr[1] != null else {}
	for sm in _sims:
		var i: int = sm["pp"]["i"]
		var shown := fa.has(i)
		if shown != sm["shown"]:
			sm["shown"] = shown
			(sm["fig"] as Node3D).visible = shown
			_set_shown(sm["pp"], not shown)
		if not shown:
			continue
		var pa: PackedVector3Array = fa[i]
		var pb: PackedVector3Array = fb.get(i, pa)
		var p := PackedVector3Array()
		p.resize(PointBody.N_BODY)
		for q in PointBody.N_BODY:
			p[q] = pa[q].lerp(pb[q], pr[2])
		sm["fig"].set_pose(p, null)
		if faces and sm["fig"].face:
			sm["fig"].face.update(t)
	if faces:
		for pp in _people:
			if pp["face"] == null or (pp["sim"] != null and pp["sim"]["shown"]):
				continue
			if baked:
				var head := Clips.bone_pose(pp["row"], Spectator.HEAD_PART, t - float(pp["start"]),
					Instances.seat_pose(pp["seat"]))
				var bob: Vector3 = _inst.head_offset(_inst.instance_id(pp["i"]), t)
				(pp["face"].get_parent().get_parent() as Node3D).transform = (pp["base"] as Transform3D) 					* Transform3D(Basis(), bob) * head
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
