extends Node3D
## Echoes of a wrestler driving the other back (event_icons.gd's drive spans): as
## the hips travel, every ECHO_GAP m a snapshot of the whole body is left where it
## was, drawn as its exterior silhouette only (no inner lines, see-through inside),
## a translucent near-white shade of the wrestler's hue, fading out over ECHO_FADE.
## So a hard drive trails two or three of them, a slow one one.
##
## Each snapshot is the wrestler's geoms posed at its frame, drawn twice: a fill
## that writes nothing but the stencil (its slot's ref), then an inflated back-face
## hull (as outline.gdshader) drawn only where the stencil isn't its ref, writing
## the ref as it goes, so only the band round the outside shows and each pixel of
## it is tinted once (no darker overlaps where parts' hulls cross). The wrestler's
## live body is drawn into each echo's fill too, so an echo only ever shows outside
## the body as it is now, as seen (never as lines across it, when the camera is behind the
## pusher and the echoes trail toward it). Each slot has
## its own ref and render priority (fill, then its outline), so one echo doesn't
## mask another. Worked out from the replay clock (update(t)), so pause, slowmo
## and scrubbing all work.
##
##   var de := DriveEcho.new()
##   de.setup(spans, frames, geoms, body_at, dt, bodies)   # see setup()
##   ... de.update(play_time) every frame

const Style = preload("res://style.gd")

const ECHO_GAP := 0.15        # m the hips travel between snapshots
const MIN_TRAVEL := 0.35      # m (level) the hips must cover over a span, else no echoes:
                              # less and they barely leave the body, reading as its outline flashing
const ECHO_FADE := 0.4       # s each one takes to fade out
const ECHO_ALPHA := 0.85      # its line's opacity when left
const ECHO_WIDTH := 0.016     # m, the silhouette line (the body's own ink line is 0.007)
const ECHO_DRIFT := 0.0       # m/s each one slides back (against the drive) as it fades
const ECHO_WHITE := 0.78      # the line's colour: the wrestler's skin this far toward paper
const MASK_LIFT := 0.004     # m the live mask stands off the body (so it wins the depth test)
const SLOTS := 3              # echoes per wrestler at once (oldest goes first)
const REF_BASE := 101         # stencil refs REF_BASE.. (smoke_trails.gdshader uses 77)
const PRIORITY_BASE := -40    # fill / outline render priorities from here, two per slot

# the three passes; `{depth}` is "" or ", depth_test_disabled", `{debug}` a line
# overriding the colour in --echo-debug
const FILL_CODE := """shader_type spatial;
render_mode unshaded, cull_back, depth_draw_never, shadows_disabled{depth};
stencil_mode write, compare_always, {ref};
void fragment() { ALBEDO = vec3(0.0); ALPHA = 0.0; {debug} }
"""
const MASK_CODE := """shader_type spatial;
render_mode unshaded, cull_back, depth_draw_never, shadows_disabled;
stencil_mode write, compare_always, {ref};
void vertex() { VERTEX += NORMAL * {lift}; }
void fragment() { ALBEDO = vec3(0.0); ALPHA = 0.0; {debug} }
"""
const LINE_CODE := """shader_type spatial;
render_mode unshaded, cull_front, depth_draw_never, shadows_disabled{depth};
stencil_mode read, write, compare_not_equal, {ref};
uniform vec3 tint : source_color = vec3(1.0);
uniform float alpha = 0.0;
uniform float width = 0.01;
void vertex() { VERTEX += NORMAL * width; }
void fragment() { ALBEDO = tint; ALPHA = alpha; {debug} }
"""
# --echo-debug: each echo's fill red, the live body's mask blue, the line solid magenta
const DEBUG := {
	"fill": "ALBEDO = vec3(1.0, 0.15, 0.1); ALPHA = 0.3;",
	"mask": "ALBEDO = vec3(0.1, 0.35, 1.0); ALPHA = 0.3;",
	"line": "ALBEDO = vec3(1.0, 0.0, 0.9); ALPHA = alpha > 0.0 ? 1.0 : 0.0;",
}

var dt := 0.02
var drift := ECHO_DRIFT
var min_travel := MIN_TRAVEL  # --echo-travel=M
var debug := false            # --echo-debug
var depth_test := true        # --echo-depth=0 draws the echoes over everything
var _walkers: Array = []   # per wrestler: {shots: [[t, frame]], slots: [{root, parts, line, frame}]}
var _bench := 0.0             # --echo-bench=S: s per phase (0: no benchmark)
var _bench_state := {}
var _body_at: Callable
var _bodies: Array


## `spans`: per wrestler driving, {prefix, colour, pelvis (body index), spans:
## [[first, end) frames]}; `frames`: the replay's frame count; `geoms`: the replay's
## geoms; `body_at`: (body index, frame) -> Transform3D; `bodies`: the viewer's body
## nodes (posed for the playhead), for the live mask. False if there's no drive.
func setup(spans: Array, n_frames: int, geoms: Array, body_at: Callable, frame_dt: float,
		bodies: Array) -> bool:
	_bodies = bodies
	dt = frame_dt
	_body_at = body_at
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--echo-drift="):      # m/s, to try other drifts
			drift = float(arg.split("=")[1])
		elif arg.begins_with("--echo-travel="):   # m, to try other MIN_TRAVELs (0: off)
			min_travel = float(arg.split("=")[1])
		elif arg == "--echo-debug":
			debug = true
		elif arg.begins_with("--echo-depth="):
			depth_test = arg.split("=")[1] != "0"
		elif arg.begins_with("--echo-bench="):
			_bench = float(arg.split("=")[1])
	var ref := REF_BASE
	for w in spans:
		var shots := _snapshots(w["spans"], int(w["pelvis"]), n_frames)
		if shots.is_empty():
			continue
		var mine: Array = geoms.filter(func(g): return str(g["name"]).begins_with(str(w["prefix"])))
		var tint: Color = (w["colour"] as Color).lerp(Style.PAPER, ECHO_WHITE)
		var slots: Array = []
		for i in SLOTS:
			slots.append(_slot(mine, tint, ref, PRIORITY_BASE + 2 * (ref - REF_BASE)))
			ref += 1
		_walkers.append({"shots": shots, "slots": slots})
	return not _walkers.is_empty()


## [t, frame, dir] per snapshot: the first frame of each span, then each frame the
## pelvis has moved ECHO_GAP (level) from the last one; dir is the hips' level
## heading there (for the drift). Spans whose hips end less than MIN_TRAVEL from
## where they started get none.
func _snapshots(spans: Array, pelvis: int, n_frames: int) -> Array:
	var out: Array = []
	for s in spans:
		var first := int(s[0])
		var end := mini(int(s[1]), n_frames)
		if end - first < 1:
			continue
		var a: Vector3 = _body_at.call(pelvis, first).origin
		var b: Vector3 = _body_at.call(pelvis, end - 1).origin
		if Vector2(b.x - a.x, b.z - a.z).length() < min_travel:
			continue
		var last := Vector3.INF
		for f in range(first, end):
			var at: Vector3 = _body_at.call(pelvis, f).origin
			at.y = 0.0
			if last == Vector3.INF or at.distance_to(last) >= ECHO_GAP:
				var ahead: Vector3 = _body_at.call(pelvis, mini(f + 3, n_frames - 1)).origin
				var dir := Vector3(ahead.x - at.x, 0.0, ahead.z - at.z)
				out.append([f * dt, f, dir.normalized() if dir.length() > 1e-4 else Vector3.ZERO])
				last = at
	return out


## One echo's meshes: per body, a pivot holding that body's geoms, each drawn with
## the slot's fill and (next pass) its silhouette line.
func _slot(geoms: Array, tint: Color, ref: int, priority: int) -> Dictionary:
	var fill := _material(FILL_CODE, "fill", ref, priority)
	var line := _material(LINE_CODE, "line", ref, priority + 1)
	line.set_shader_parameter("tint", tint)
	line.set_shader_parameter("width", ECHO_WIDTH)
	fill.next_pass = line
	var root := Node3D.new()
	root.visible = false
	add_child(root)
	var parts := _pose_set(root, geoms, fill, line)
	var live_root := Node3D.new()     # the body now: fill only (masks the echo)
	live_root.visible = false
	add_child(live_root)
	var live := _pose_set(live_root, geoms, fill, null, ref)
	return {"root": root, "parts": parts, "live_root": live_root, "live": live, "line": line, "frame": -1}


func _material(code: String, kind: String, ref: int, priority: int) -> ShaderMaterial:
	var m := ShaderMaterial.new()
	m.shader = Shader.new()
	m.shader.code = code.format({"ref": ref, "depth": "" if depth_test else ", depth_test_disabled",
		"debug": DEBUG[kind] if debug else "", "lift": MASK_LIFT})
	m.render_priority = priority
	return m


## Per body, a pivot under `root` holding that body's geoms drawn with `fill`
## (plus `line`, its next pass, if given).
func _pose_set(root: Node3D, geoms: Array, fill: ShaderMaterial, line: ShaderMaterial, ref := 0) -> Dictionary:
	var mat := fill
	if line == null:
		# the live body's mask: as the fill, but stood off the body a little so it
		# isn't lost to z-fighting with it. Depth tested, so the pusher's parts hidden
		# behind the opponent don't cut the echo where nothing is seen in front of it
		mat = _material(MASK_CODE, "mask", ref, fill.render_priority)
	var parts := {}    # body index -> pivot
	for g in geoms:
		var b := int(g["body"])
		if not parts.has(b):
			var pivot := Node3D.new()
			root.add_child(pivot)
			parts[b] = pivot
		var mi := Style.geom_mesh(g)
		mi.remove_from_group(Style.INK_GROUP)     # (not a body: its own line, not the ink view's, ink_view.gd)
		mi.material_override = mat
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		(parts[b] as Node3D).add_child(mi)
	return parts


## Show the echoes as they are `t` s into the replay.
func update(t: float) -> void:
	if _bench > 0.0 and _bench_step():
		for w in _walkers:
			for sl in w["slots"]:
				(sl["root"] as Node3D).visible = false
				(sl["live_root"] as Node3D).visible = false
		return
	for w in _walkers:
		var shots: Array = w["shots"]
		var slots: Array = w["slots"]
		for sl in slots:
			(sl["root"] as Node3D).visible = false
			(sl["live_root"] as Node3D).visible = false
		# the newest snapshot already left, then back through the ones still fading
		var lo := 0
		var hi := shots.size()     # first snapshot after t
		while lo < hi:
			var mid := (lo + hi) / 2
			if float(shots[mid][0]) <= t:
				lo = mid + 1
			else:
				hi = mid
		var i := lo - 1
		var shown := 0
		while i >= 0 and shown < SLOTS:
			var age := t - float(shots[i][0])
			if age >= ECHO_FADE:
				break
			var sl: Dictionary = slots[i % SLOTS]     # by index, so an echo keeps its slot
			var frame: int = shots[i][1]
			if sl["frame"] != frame:
				for b in sl["parts"]:
					(sl["parts"][b] as Node3D).transform = _body_at.call(int(b), frame)
				sl["frame"] = frame
			(sl["root"] as Node3D).position = -(shots[i][2] as Vector3) * drift * age
			var k := 1.0 - age / ECHO_FADE
			(sl["line"] as ShaderMaterial).set_shader_parameter("alpha", ECHO_ALPHA * k * k)
			(sl["root"] as Node3D).visible = true
			for b in sl["live"]:
				(sl["live"][b] as Node3D).global_transform = (_bodies[int(b)] as Node3D).global_transform
			(sl["live_root"] as Node3D).visible = true
			shown += 1
			i -= 1


# ---------------------------------------------------------------------- benchmark
# `-- --echo-bench=S`: pauses the replay at the moment with the most echoes showing,
# then, vsync off, alternates echoes off / on for S s each (BENCH_ROUNDS times) and
# prints each phase's mean frame time and the viewport's measured CPU / GPU render
# time, then the difference, and quits.

const BENCH_ROUNDS := 3
const BENCH_SETTLE := 1.0     # s skipped at the start of each phase


## True while the echoes should be hidden (an "off" phase).
func _bench_step() -> bool:
	var b := _bench_state
	var vp := get_viewport().get_viewport_rid()
	if b.is_empty():
		var viewer := get_tree().current_scene
		var at := _bench_moment()
		viewer.set("paused", true)
		viewer.set("play_time", at)
		DisplayServer.window_set_vsync_mode(DisplayServer.VSYNC_DISABLED)
		Engine.max_fps = 0
		RenderingServer.viewport_set_measure_render_time(vp, true)
		b.merge({"phase": 0, "t0": Time.get_ticks_usec(), "n": 0, "cpu": 0.0, "gpu": 0.0,
			"last": Time.get_ticks_usec(), "res": {"off": [], "on": []}, "at": at})
		print("echo bench at t=%.2f, %d s per phase" % [at, _bench])
	var off: bool = b["phase"] % 2 == 0
	var now := Time.get_ticks_usec()
	var age := (now - int(b["t0"])) / 1e6
	if age > BENCH_SETTLE:
		b["n"] += 1
		b["cpu"] += RenderingServer.viewport_get_measured_render_time_cpu(vp)
		b["gpu"] += RenderingServer.viewport_get_measured_render_time_gpu(vp)
	if age > BENCH_SETTLE + _bench:
		var n := maxi(int(b["n"]), 1)
		var row := [1000.0 * _bench / n, b["cpu"] / n, b["gpu"] / n]
		(b["res"]["off" if off else "on"] as Array).append(row)
		print("echo bench %-3s frame %6.3f ms  render cpu %6.3f ms  gpu %6.3f ms" % ["off" if off else "on", row[0], row[1], row[2]])
		b["phase"] += 1
		b.merge({"t0": now, "n": 0, "cpu": 0.0, "gpu": 0.0}, true)
		if b["phase"] >= 2 * BENCH_ROUNDS:
			var mean := func(rows: Array, k: int) -> float:
				return rows.reduce(func(a, r): return a + r[k], 0.0) / rows.size()
			var res: Dictionary = b["res"]
			print("echo bench: echoes add frame %+.3f ms, render cpu %+.3f ms, gpu %+.3f ms" % [
				mean.call(res["on"], 0) - mean.call(res["off"], 0),
				mean.call(res["on"], 1) - mean.call(res["off"], 1),
				mean.call(res["on"], 2) - mean.call(res["off"], 2)])
			get_tree().quit()
		off = b["phase"] % 2 == 0
	return off


## The replay time with the most echoes showing (just after a snapshot, ties to
## the earliest).
func _bench_moment() -> float:
	var best := 0.0
	var most := -1
	for w in _walkers:
		for shot in w["shots"]:
			var t := float(shot[0]) + 0.02
			var count := 0
			for v in _walkers:
				for s2 in v["shots"]:
					if t - float(s2[0]) >= 0.0 and t - float(s2[0]) < ECHO_FADE:
						count += 1
			if count > most:
				most = count
				best = t
	return best
