extends Control
## The replay grid: several replays side by side on one shared clock, for
## comparing matched episodes (same seed, different variant) at a glance. Each
## cell is main.tscn's viewer, embedded (replay_viewer.gd `embedded`), in its own
## SubViewport with its own world, labelled with the file name and the meta
## "note"; once its episode ends a cell holds its last frame and gets a frame and
## a tag in the verdict's colour (A WON / A LOST / TIME UP / ENDED, the kimarite,
## PASS / FAIL as the gate judges it, and the episode's return). Bottom left, the
## reward so far (the replay's "train" "reward", summed up to the clock) until it ends.
##
##   godot --path godot_viewer res://replay_grid.tscn -- --replays=/abs/a.json,/abs/b.json
##   godot --path godot_viewer res://replay_grid.tscn -- --dir=/abs/runs/hand_probe --match=*_pull_*.json
##
## --match takes comma-separated globs (default *.json); files are sorted by path. A glob
## with a "/" matches the path under --dir, so it descends (`--match=*/w100_*.json`: every
## subfolder's); --recurse makes name-only globs search subfolders too. A cell from a
## subfolder is labelled "sub/name".
## --cols=N (default: whatever makes the cells biggest), --shrink=K renders each
## cell at 1/K resolution (default 1), --fx=icons,dust,skin,gyoji,sagari picks the
## add-ons per cell (default icons,sagari; `all`, or `none`).
## Camera: one placement for every cell, each following its own pair:
## --yaw=RAD --pitch=RAD --dist=M, --look=X,Y,Z fixes the target (follow off).
## Keys: Space pause · ← → step · R restart · [ ] speed · F follow · C cards · Esc quit
## (or back from a solo cell); click a cell to toggle it full-window; drag orbit,
## wheel zoom; the bar at the bottom scrubs.
## Paging: --page=N (6 by default, rounded up to whole rows with --cols: 8 for 4 cols, 10 for 5; 0 for all on one page) shows N replays at a time (the cells sized to the ones on the
## page), PgDn / PgUp step through the pages (Home / End: first / last), and
## --start-page=K (1-based) opens on page K. Only the page's replays are loaded.
## Each wrestler gets the viewer's body-only stat card (stat_card.gd `body_only`:
## the stamina figure and walk pad), A on the left and B on the right, fitted to
## the cell's height: off by default (hard to read at grid size), C toggles them,
## --cards=body starts with them on. --solo=N opens with cell N full-window;
## --bench=S prints frame, script, render and GPU time medians over S s once the page has loaded, then quits.
## Still: `-- --shot=/abs/out.png [--at=S]` saves the whole grid and quits.

const Style = preload("res://style.gd")
const ReplayScene = preload("res://main.tscn")
const StatCard = preload("res://stat_card.gd")
const PASS_COLOR := Color("4fc46a")    # as event_icons.gd
const FAIL_COLOR := Color("ff5f4a")
const LOOP_PAUSE := 1.5                # s every cell holds its end before the clock loops
const GAP := 6.0
const BAR_H := 46.0
const CLICK_SLOP := 5.0                # px a press may move and still count as a click
const CARD_MARGIN := 8.0               # body cards: clear of the cell's sides
const CARD_TOP := 44.0                 # ... under the name label
const CARD_FOOT := 42.0                # ... over the reward / verdict tags

const MAX_DEPTH := 8                   # subfolder levels --dir descends at most

var files: PackedStringArray = []
var base_dir := ""                     # --dir: a cell's label names its subfolder under it
var recurse := false                   # --recurse: name-only --match globs search subfolders too
var page_size := 6                     # replays per page (--page=0: all on one)
var page_given := false                # --page was given (else --cols rounds page_size up to whole rows)
var page := 0                          # current page, 0-based
var cols := 0
var shrink := 1
var fx := {"icons": true, "sagari": true}
var show_cards := false                # a body-only stat card per wrestler (C toggles; --cards=body: on)
var shot := {}
var cells: Array = []                  # {path, root, container, sv, cam, viewer, name, note, tag, tag_label, frame, end_t, dur, target, aimed}
var to_load := 0                       # next file to load (one per frame)
var solo := -1
var solo_start := -1                   # --solo=N (1-based): cell N full-window once the page has loaded
var bench := 0.0                       # --bench=S: frame time medians over S s once loaded, then quit (_bench_step)
var bench_t := 0.0
var bench_rows := []                   # per frame: frame, process, physics, render cpu, gpu ms, draw calls
var bench_vps := []
var t := 0.0
var speed := 1.0
var paused := false
var follow := true
var look := Vector3(0, 0.9, 0)

var cam_yaw := 0.6                     # replay_viewer.gd's, a little closer
var cam_pitch := -0.35
var cam_dist := 4.2

var grid: Control
var bar: HSlider
var clock: Label
var status: Label
var page_label: Label
var press_at = null                    # where the left button went down (null: up)
var dragged := false


func _ready() -> void:
	get_tree().root.theme = Style.theme()
	set_anchors_preset(Control.PRESET_FULL_RECT)
	# The whole-window root must let mouse events through, or the GUI marks them
	# handled and _unhandled_input (orbit, zoom, click to solo) never sees them.
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	var dir := ""
	var globs := "*.json"
	for arg in OS.get_cmdline_user_args():
		var v := arg.substr(arg.find("=") + 1) if arg.contains("=") else ""
		if arg.begins_with("--replays="):
			for p in v.split(",", false):
				files.append(_abs(p.strip_edges()))
		elif arg.begins_with("--dir="):
			dir = _abs(v)
		elif arg.begins_with("--match="):
			globs = v
		elif arg == "--recurse":
			recurse = true
		elif arg.begins_with("--cols="):
			cols = maxi(int(v), 1)
		elif arg.begins_with("--page="):
			page_size = maxi(int(v), 0)
			page_given = true
		elif arg.begins_with("--start-page="):
			page = maxi(int(v) - 1, 0)
		elif arg.begins_with("--shrink="):
			shrink = clampi(int(v), 1, 8)
		elif arg.begins_with("--fx="):
			fx = {}
			for k in v.split(",", false):
				fx[k] = true
			if fx.has("all"):
				fx = {"icons": true, "dust": true, "skin": true, "gyoji": true, "sagari": true}
		elif arg.begins_with("--cards="):
			show_cards = v != "none"
		elif arg.begins_with("--solo="):
			solo_start = int(v) - 1
		elif arg.begins_with("--bench="):
			bench = float(v)
		elif arg.begins_with("--shot="):
			shot["path"] = v
		elif arg.begins_with("--at="):
			shot["at"] = float(v)
		elif arg.begins_with("--yaw="):
			cam_yaw = float(v)
		elif arg.begins_with("--pitch="):
			cam_pitch = clampf(float(v), -1.55, 1.3)
		elif arg.begins_with("--dist="):
			cam_dist = clampf(float(v), 1.0, 30.0)
		elif arg.begins_with("--look="):
			var xyz := v.split(",")
			look = Vector3(float(xyz[0]), float(xyz[1]), float(xyz[2]))
			follow = false
	if bench > 0.0:
		DisplayServer.window_set_vsync_mode(DisplayServer.VSYNC_DISABLED)
	if cols > 0 and not page_given and page_size > 0:
		page_size = ceili(float(page_size) / cols) * cols   # whole rows: 6 for 2-3 cols, 8 for 4, 10 for 5
	if dir == "" and files.is_empty():
		dir = _default_dir()           # (a scene built on the grid: mocap_lab.gd)
	if dir != "":
		base_dir = dir
		var gs: Array = []
		for g in globs.split(",", false):
			gs.append(g.strip_edges())
		var deep := recurse
		for g in gs:
			deep = deep or g.contains("/")
		var found := _find(dir, "", gs, deep)
		found.sort()
		for f in found:
			files.append(dir.path_join(f))
	_build_ui()
	_show_page(page)
	resized.connect(_layout)
	if files.is_empty():
		status.text = "no replays: --replays=/abs/a.json,... or --dir=/abs/dir [--match=*_x.json]"


## The files under `root`/`rel` (paths relative to `root`, "/" between folders) that a glob
## matches: a glob with a "/" against the relative path ("*" spans folders, so
## `*/w100_*.json` is any subfolder's), one without against the file name. `deep`
## descends into subfolders (hidden ones skipped), down to MAX_DEPTH.
func _find(root: String, rel: String, gs: Array, deep: bool, depth := 0) -> Array:
	var out: Array = []
	var d := DirAccess.open(root.path_join(rel) if rel != "" else root)
	if d == null:
		return out
	for f in d.get_files():
		var r := rel.path_join(f) if rel != "" else f
		for g in gs:
			if (r if g.contains("/") else f).match(g):
				out.append(r)
				break
	if deep and depth < MAX_DEPTH:
		for sub in d.get_directories():
			if not sub.begins_with("."):
				out.append_array(_find(root, rel.path_join(sub) if rel != "" else sub, gs, deep, depth + 1))
	return out


## The folder to play when neither --dir nor --replays is given ("": none): the newest
## replay folder (a probe batch, gate replays, a highlights round), a page at a time.
## Scenes that extend the grid override it.
func _default_dir() -> String:
	var d := SceneSwitcher.newest_replay_dir()
	if d != "" and page_size <= 0:
		page_size = SceneSwitcher.GRID_PAGE
	return d


func _abs(p: String) -> String:
	if p.is_absolute_path():
		return p
	return ProjectSettings.globalize_path("res://").path_join("..").path_join(p).simplify_path()


# ---------------------------------------------------------------------- pages

func _pages() -> int:
	if page_size <= 0 or files.is_empty():
		return 1
	return ceili(float(files.size()) / page_size)


## Swap the grid's cells for page p's (clamped): the old viewers are freed, the
## new ones load one a frame as at the start. The clock carries on.
func _show_page(p: int) -> void:
	page = clampi(p, 0, _pages() - 1)
	for c in cells:
		grid.remove_child(c["root"])
		c["root"].queue_free()
	cells.clear()
	to_load = 0
	solo = -1
	var n := files.size() if page_size <= 0 else page_size
	var first := page * n
	for i in range(first, mini(first + n, files.size())):
		_add_cell(files[i])
	bar.max_value = maxf(_span(), 1.0)
	_layout()
	if _pages() > 1:
		page_label.text = "page %d / %d  (%d–%d of %d)" % [page + 1, _pages(), first + 1,
			mini(first + n, files.size()), files.size()]
	page_label.visible = _pages() > 1


# ---------------------------------------------------------------------- cells

## A cell's frame: the SubViewport (own world, own camera) holding an embedded
## viewer, and its labels over it. The replay itself loads later (_load_next).
func _add_cell(path: String) -> void:
	var c := {"path": path, "end_t": INF, "dur": 0.0, "target": look, "aimed": false, "viewer": null, "cards": []}
	var root := Control.new()
	root.mouse_filter = Control.MOUSE_FILTER_IGNORE
	root.clip_contents = true
	grid.add_child(root)
	var box := SubViewportContainer.new()
	box.stretch = true
	box.stretch_shrink = shrink
	box.texture_filter = CanvasItem.TEXTURE_FILTER_LINEAR
	box.mouse_filter = Control.MOUSE_FILTER_IGNORE
	box.set_anchors_preset(Control.PRESET_FULL_RECT)
	root.add_child(box)
	var sv := SubViewport.new()
	sv.own_world_3d = true
	sv.handle_input_locally = false
	box.add_child(sv)
	var cam := Camera3D.new()
	cam.fov = 50.0
	cam.current = true
	sv.add_child(cam)

	var frame := Panel.new()
	frame.mouse_filter = Control.MOUSE_FILTER_IGNORE
	frame.set_anchors_preset(Control.PRESET_FULL_RECT)
	frame.visible = false
	root.add_child(frame)

	var head := PanelContainer.new()
	head.mouse_filter = Control.MOUSE_FILTER_IGNORE
	head.add_theme_stylebox_override("panel", Style.box(Color(Style.PAPER, 0.85), 8, Vector2(7, 2)))
	head.anchor_right = 1.0
	head.offset_left = 6
	head.offset_top = 6
	head.offset_right = -6
	head.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	var lines := VBoxContainer.new()
	lines.add_theme_constant_override("separation", -3)
	var shown := path.get_file().get_basename()
	if base_dir != "" and path.begins_with(base_dir + "/"):
		var rel := path.substr(base_dir.length() + 1)
		if rel.contains("/"):
			shown = rel.get_base_dir().path_join(shown)
	var name_label := Style.label(shown, 12, Style.INK, 800)
	name_label.clip_text = true
	name_label.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	var note := Style.label("", 10, Style.INK_SOFT, 600)
	note.clip_text = true
	note.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	note.visible = false
	lines.add_child(name_label)
	lines.add_child(note)
	head.add_child(lines)
	root.add_child(head)

	var score := PanelContainer.new()      # bottom left: the reward so far
	score.mouse_filter = Control.MOUSE_FILTER_IGNORE
	score.visible = false
	score.add_theme_stylebox_override("panel", Style.box(Color(Style.PAPER, 0.85), 8, Vector2(7, 2)))
	var score_label := Style.label("", 12, Style.INK, 800)
	score.add_child(score_label)
	root.add_child(score)
	score.anchor_top = 1.0
	score.anchor_bottom = 1.0
	score.grow_vertical = Control.GROW_DIRECTION_BEGIN
	score.offset_left = 10
	score.offset_right = 10
	score.offset_top = -10
	score.offset_bottom = -10

	var tag := PanelContainer.new()        # bottom right, once the episode has ended
	tag.mouse_filter = Control.MOUSE_FILTER_IGNORE
	tag.visible = false
	var tag_label := Style.label("", 12, Style.PAPER, 800)
	tag.add_child(tag_label)
	root.add_child(tag)
	tag.anchor_left = 1.0
	tag.anchor_right = 1.0
	tag.anchor_top = 1.0
	tag.anchor_bottom = 1.0
	tag.grow_horizontal = Control.GROW_DIRECTION_BEGIN
	tag.grow_vertical = Control.GROW_DIRECTION_BEGIN
	tag.offset_left = -10
	tag.offset_right = -10
	tag.offset_top = -10
	tag.offset_bottom = -10

	c.merge({"root": root, "container": box, "sv": sv, "cam": cam, "frame": frame,
		"note": note, "tag": tag, "tag_label": tag_label, "score": score, "score_label": score_label,
		"rewards": PackedFloat32Array()})
	cells.append(c)


func _load_next() -> void:
	var c: Dictionary = cells[to_load]
	to_load += 1
	status.text = "loading %d / %d …" % [to_load, cells.size()] if to_load < cells.size() else ""
	var viewer: Node3D = ReplayScene.instantiate()
	viewer.embedded = true
	for n in ["Gyoji", "Gyoji2", "Sagari"]:
		var key := "gyoji" if n.begins_with("Gyoji") else "sagari"
		var g := viewer.get_node_or_null(n)
		if g and not fx.has(key):
			viewer.remove_child(g)
			g.free()
	c["sv"].add_child(viewer)
	if not viewer.load_replay(c["path"]):
		c["note"].text = "can't read this file (not a replay, or still being written)"
		c["note"].visible = true
		viewer.queue_free()                # (nothing to draw: the cell keeps its label)
		return
	# the heavy add-ons, unless asked for (--fx)
	if not fx.has("skin"):
		for sk in viewer.skins:
			viewer.bruise_views.erase(sk)
		viewer.skins.clear()
	if not fx.has("dust") and viewer.dust:
		viewer.dust.queue_free()
		viewer.dust = null
	if not fx.has("icons") and viewer.icons:
		viewer.icons.queue_free()
		viewer.icons = null
	c["viewer"] = viewer
	c["dur"] = (viewer.frames.size() - 1) * viewer.dt
	var sum := 0.0                         # running total per frame
	var cum := PackedFloat32Array()
	for r in viewer.replay.get("train", {}).get("reward", []):
		sum += float(r)
		cum.append(sum)
	c["rewards"] = cum
	c["score"].visible = not cum.is_empty()
	var data: Dictionary = viewer.replay
	var meta: Dictionary = data.get("meta", {})
	if str(meta.get("note", "")) != "":
		c["note"].text = str(meta["note"])
		c["note"].visible = true
	var res = data.get("result")
	c["end_t"] = float(res["t"]) if res is Dictionary and res.has("t") else c["dur"]
	var end := _end_of(data)
	c["tag_label"].text = end[0]
	c["tag"].add_theme_stylebox_override("panel", Style.box(end[1], 8, Vector2(7, 2)))
	var ring := StyleBoxFlat.new()
	ring.draw_center = false
	ring.border_color = end[1]
	ring.set_border_width_all(4)
	c["frame"].add_theme_stylebox_override("panel", ring)
	if show_cards:
		_build_cards(c, viewer)
	bar.max_value = _span()


## The viewer's body-only stat cards (replay_viewer.gd _build_cards): wrestler A
## on the left and B on the right, or a lone wrestler on the right; props get none.
func _build_cards(c: Dictionary, viewer: Node3D) -> void:
	var data: Dictionary = viewer.replay
	var info := {}
	for f in data.get("faces", []):
		info[f["prefix"]] = f
	var prefixes: Array = []
	for b in data["bodies"]:
		var n: String = b
		if n.ends_with("_pelvis") and not Style.is_prop(data, n.trim_suffix("pelvis")):
			prefixes.append(n.trim_suffix("pelvis"))
	for i in prefixes.size():
		var card := StatCard.new()
		card.body_only = true
		card.set_meta("on_left", prefixes.size() > 1 and i == 0)
		c["root"].add_child(card)
		# under the labels and tags, over the 3D
		c["root"].move_child(card, c["container"].get_index() + 1)
		card.setup(data, prefixes[i], info.get(prefixes[i], {}), card.get_meta("on_left"),
			viewer.wounds.get(prefixes[i]))
		c["cards"].append(card)
	_fit_cards(c)


## C: the body cards on or off, built for the loaded cells the first time they're shown.
func _toggle_cards() -> void:
	show_cards = not show_cards
	for c in cells:
		if show_cards and c["cards"].is_empty() and c["viewer"] != null:
			_build_cards(c, c["viewer"])
		for card in c["cards"]:
			card.visible = show_cards


## Fit a cell's body cards to its height (scaled down too if the figure's
## smallest still doesn't fit), against its left / right edges.
func _fit_cards(c: Dictionary) -> void:
	var cell: Vector2 = c["root"].size
	var room := maxf(cell.y - CARD_TOP - CARD_FOOT, 40.0)
	for card in c["cards"]:
		card.scale = Vector2.ONE
		card.fit_height(room)
		var s := minf(1.0, room / maxf(card.size.y, 1.0))
		card.scale = Vector2(s, s)
		var w: float = card.size.x * s
		card.position = Vector2(CARD_MARGIN if card.get_meta("on_left") else cell.x - w - CARD_MARGIN, CARD_TOP)


## How the episode ended, from A's side, and the colour that says pass / fail:
## ["A WON · yorikiri · PASS", colour].
func _end_of(data: Dictionary) -> Array:
	var res = data.get("result")
	var meta: Dictionary = data.get("meta", {})
	if not res is Dictionary:
		return ["END", Style.INK_SOFT]
	var parts: Array[String] = []
	if res.get("truncated", false) or res.get("stalled", false):
		# CUT: training's early cut (stages.Stage.early_cut) ended it, as a time-out
		parts.append(("CUT" if res.get("cut", false) else "TIME UP") if res.get("truncated", false) else "STALLED")
	elif res.get("win", false) and not res.get("loss", false):
		parts.append("A WON")
	elif res.get("loss", false) and not res.get("win", false):
		parts.append("A LOST")
	else:
		parts.append("ENDED")
	if str(res.get("kimarite", meta.get("kimarite", ""))) != "":
		parts.append(str(res.get("kimarite", meta.get("kimarite", ""))))
	# the gate's verdict, as event_icons.gd _verdict reads it
	var v := -1
	if meta.has("success"):
		v = 1 if bool(meta["success"]) else 0
	elif res.has("success"):
		v = 1 if bool(res["success"]) else 0
	elif res.has("slot"):
		v = 1 if bool(res.get("win", false)) else 0
	if v >= 0:
		parts.append("PASS" if v == 1 else "FAIL")
	var ret = meta.get("return")
	if ret == null and data.get("train", {}).has("reward"):
		ret = 0.0
		for r in data["train"]["reward"]:
			ret += float(r)
	if ret != null:
		parts.append("R %.1f" % float(ret))
	return [" · ".join(parts), Style.INK_SOFT if v < 0 else (PASS_COLOR if v == 1 else FAIL_COLOR)]


## The shared clock's length: the longest replay.
func _span() -> float:
	var s := 0.0
	for c in cells:
		s = maxf(s, c["dur"])
	return s


# ---------------------------------------------------------------------- layout

## Columns: --cols, else the count that makes the cells biggest at about 4:3.
func _layout() -> void:
	var area := Rect2(GAP, GAP, size.x - 2 * GAP, size.y - BAR_H - 2 * GAP)
	grid.position = area.position
	grid.size = area.size
	var n := cells.size()
	if n == 0:
		return
	if solo >= 0:
		for i in n:
			_show_cell(i, i == solo, Rect2(Vector2.ZERO, area.size))
		return
	var nc := cols
	if nc <= 0:
		var best := -1.0
		for k in range(1, n + 1):
			var rows := ceili(float(n) / k)
			var w := (area.size.x - GAP * (k - 1)) / k
			var h := (area.size.y - GAP * (rows - 1)) / rows
			var s := minf(w, h * 4.0 / 3.0)
			if s > best + 0.5:
				best = s
				nc = k
	var nr := ceili(float(n) / nc)
	var cw := (area.size.x - GAP * (nc - 1)) / nc
	var ch := (area.size.y - GAP * (nr - 1)) / nr
	for i in n:
		_show_cell(i, true, Rect2(Vector2((i % nc) * (cw + GAP), (i / nc) * (ch + GAP)), Vector2(cw, ch)))


func _show_cell(i: int, on: bool, r: Rect2) -> void:
	var c: Dictionary = cells[i]
	c["root"].visible = on
	c["sv"].render_target_update_mode = SubViewport.UPDATE_ALWAYS if on else SubViewport.UPDATE_DISABLED
	if c["viewer"]:
		c["viewer"].process_mode = Node.PROCESS_MODE_INHERIT if on else Node.PROCESS_MODE_DISABLED
	if not on:
		return                             # (keeps its size: a hidden cell grown to the window reallocated every target)
	c["root"].position = r.position
	c["root"].size = r.size
	if on and not c["cards"].is_empty():
		_fit_cards(c)


## --bench: a second to settle, then medians over `bench` s of the frame, the scripts'
## process time, physics, the render thread's CPU time and every viewport's GPU time.
func _bench_step(delta: float) -> void:
	bench_t += delta
	if bench_t < 1.0:
		return
	if bench_rows.is_empty():
		bench_vps = [get_viewport()]
		bench_vps.append_array(get_tree().root.find_children("*", "SubViewport", true, false))
		for v in bench_vps:
			RenderingServer.viewport_set_measure_render_time(v.get_viewport_rid(), true)
	var gpu := 0.0
	var rcpu := 0.0
	for v in bench_vps:
		if is_instance_valid(v):
			gpu += RenderingServer.viewport_get_measured_render_time_gpu(v.get_viewport_rid())
			rcpu += RenderingServer.viewport_get_measured_render_time_cpu(v.get_viewport_rid())
	bench_rows.append([delta * 1000.0, Performance.get_monitor(Performance.TIME_PROCESS) * 1000.0,
		Performance.get_monitor(Performance.TIME_PHYSICS_PROCESS) * 1000.0, rcpu, gpu,
		Performance.get_monitor(Performance.RENDER_TOTAL_DRAW_CALLS_IN_FRAME)])
	if bench_t >= 1.0 + bench:
		var med := []
		for k in 6:
			var col := []
			for r in bench_rows:
				col.append(r[k])
			col.sort()
			med.append(col[col.size() / 2])
		print("replay grid bench: %d cells, solo %d, %d frames, median ms: frame %.2f  process %.2f  physics %.2f  render cpu %.2f  gpu %.2f (%d viewports)  draw calls %d" % [
			cells.size(), solo + 1, bench_rows.size(), med[0], med[1], med[2], med[3], med[4], bench_vps.size(), med[5]])
		get_tree().quit()


func _cell_at(p: Vector2) -> int:
	for i in cells.size():
		var root: Control = cells[i]["root"]
		if root.visible and root.get_global_rect().has_point(p):
			return i
	return -1


# ---------------------------------------------------------------------- frame

func _process(delta: float) -> void:
	if to_load < cells.size():
		_load_next()
		return
	var span := _span()
	if span <= 0.0:                        # nothing on this page could be read
		if not cells.is_empty() and status.text == "":
			status.text = "no readable replays on this page"
		if not shot.is_empty():
			_take_shot()                   # (still saves, so a --shot never hangs)
		return
	if solo_start >= 0 and solo_start < cells.size():
		solo = solo_start
		solo_start = -1
		_layout()
	if bench > 0.0:
		_bench_step(delta)
	if not shot.is_empty():
		_take_shot()
	elif not paused:
		t += delta * speed
		if t > span + LOOP_PAUSE:
			t = 0.0
	for c in cells:
		var viewer = c["viewer"]
		if viewer == null or not c["root"].visible:
			continue
		viewer.play_time = minf(t, c["dur"])
		for card in c["cards"]:
			card.update(minf(t, c["dur"]))
		var ended: bool = t >= c["end_t"] - 1e-4
		c["tag"].visible = ended
		var cum: PackedFloat32Array = c["rewards"]
		c["score"].visible = not cum.is_empty() and not ended   # (the tag carries the total then)
		if not cum.is_empty():
			var k := clampi(int(floor(minf(t, c["dur"]) / viewer.dt + 1e-6)), 0, cum.size() - 1)
			c["score_label"].text = "reward %.1f" % cum[k]
		c["frame"].visible = ended
		var aim := look
		if follow:
			var f: Vector3 = viewer.follow_point()
			aim = Vector3(f.x, 0.9, f.z)
		c["target"] = aim if not c["aimed"] or not shot.is_empty() else (c["target"] as Vector3).lerp(aim, 0.1)
		c["aimed"] = true
		var off := Vector3(cos(cam_pitch) * sin(cam_yaw), -sin(cam_pitch), cos(cam_pitch) * cos(cam_yaw)) * cam_dist
		var cam: Camera3D = c["cam"]
		cam.position = c["target"] + off
		cam.look_at(c["target"], Vector3.UP)
	bar.set_value_no_signal(minf(t, span))
	clock.text = "%.2f / %.2f s   ×%s%s%s" % [minf(t, span), span, _num(speed),
		"   PAUSED" if paused else "", "   FOLLOW OFF" if not follow else ""]


func _num(x: float) -> String:
	return str(snappedf(x, 0.001))


## --shot: hold the clock at --at for a few frames (bodies posed, cameras on
## them), then save the window and quit.
func _take_shot() -> void:
	t = float(shot.get("at", 2.0))
	paused = true
	shot["frames"] = int(shot.get("frames", 0)) + 1
	if shot["frames"] >= 12:
		get_viewport().get_texture().get_image().save_png(shot["path"])
		get_tree().quit()


# ---------------------------------------------------------------------- ui

func _build_ui() -> void:
	var bg := ColorRect.new()
	bg.color = Style.GRAY_2
	bg.mouse_filter = Control.MOUSE_FILTER_IGNORE
	bg.set_anchors_preset(Control.PRESET_FULL_RECT)
	add_child(bg)
	grid = Control.new()
	grid.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(grid)

	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 14)
	row.anchor_top = 1.0
	row.anchor_bottom = 1.0
	row.anchor_right = 1.0
	row.offset_left = 14
	row.offset_right = -14
	row.offset_top = -BAR_H + 4
	row.offset_bottom = -6
	add_child(row)
	clock = Style.label("", 13, Style.INK, 700)
	clock.custom_minimum_size.x = 250
	row.add_child(clock)
	bar = HSlider.new()
	bar.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	bar.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	bar.step = 0.0
	bar.max_value = 1.0
	bar.focus_mode = Control.FOCUS_NONE
	bar.value_changed.connect(func(v: float) -> void:
		t = v
		paused = true)
	row.add_child(bar)
	status = Style.label("", 12, Style.INK_SOFT, 700)
	row.add_child(status)
	page_label = Style.label("", 12, Style.INK, 800)
	page_label.visible = false
	row.add_child(page_label)
	var keys := Style.label("SPACE pause · ← → step · R restart · [ ] speed · F follow · C cards%s · click a cell: solo · drag orbit · wheel zoom"
		% (" · PGUP PGDN page" if page_size > 0 and page_size < files.size() else ""), 11, Style.INK_SOFT, 700)
	row.add_child(keys)


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventMouseButton:
		if event.button_index == MOUSE_BUTTON_LEFT:
			if event.pressed:
				press_at = event.position
				dragged = false
			else:
				if press_at != null and not dragged:
					var i := _cell_at(event.position)
					if i >= 0:
						solo = -1 if solo == i else i
						_layout()
				press_at = null
		elif event.pressed and event.button_index == MOUSE_BUTTON_WHEEL_UP:
			cam_dist = maxf(1.0, cam_dist * 0.9)
		elif event.pressed and event.button_index == MOUSE_BUTTON_WHEEL_DOWN:
			cam_dist = minf(30.0, cam_dist * 1.1)
	elif event is InputEventMouseMotion and press_at != null:
		if dragged or (event.position - (press_at as Vector2)).length() > CLICK_SLOP:
			dragged = true
			cam_yaw -= event.relative.x * 0.01
			cam_pitch = clampf(cam_pitch - event.relative.y * 0.01, -1.55, 1.3)
	elif event is InputEventKey and event.pressed:
		var step := 0.02
		match event.keycode:
			KEY_ESCAPE:
				if solo >= 0:
					solo = -1
					_layout()
				else:
					get_tree().quit()
			KEY_SPACE:
				paused = not paused
			KEY_RIGHT:
				paused = true
				t = minf(t + step, _span())
			KEY_LEFT:
				paused = true
				t = maxf(t - step, 0.0)
			KEY_R:
				t = 0.0
			KEY_BRACKETLEFT:
				speed = maxf(0.0625, speed * 0.5)
			KEY_BRACKETRIGHT:
				speed = minf(8.0, speed * 2.0)
			KEY_F:
				follow = not follow
			KEY_C:
				_toggle_cards()
			KEY_PAGEDOWN:
				if page < _pages() - 1:
					_show_page(page + 1)
			KEY_PAGEUP:
				if page > 0:
					_show_page(page - 1)
			KEY_HOME:
				if page != 0:
					_show_page(0)
			KEY_END:
				if page != _pages() - 1:
					_show_page(_pages() - 1)
