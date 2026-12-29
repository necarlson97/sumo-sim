class_name SceneSwitcher
extends CanvasLayer
## F3 in any scene: a menu of the viewer's scenes, each with its defaults (the autoload
## `Switcher`, project.godot). Type to filter, up / down to pick, Enter (or a double click)
## to go, Esc or F3 to close; the scene pauses while it's open.
##
## Going to a scene relaunches Godot on it (same binary, same window spot) rather than
## changing scenes in this process: some forty scripts read the command line directly,
## about thirty keep static state, and scenes set vsync, window size, shader globals and
## start Python helpers, so a scene change would carry all of that into the next scene.
## The scenes' close handlers run first (walk lab and showcase stop their servers).
##
## "← Back" returns to the scene this process was switched from (user://scene_switcher.json).
## `-- --switcher-list` prints every entry as JSON and quits (for smoke tests).

const Style = preload("res://style.gd")

const OPEN_KEY := KEY_F3
const HISTORY := "user://scene_switcher.json"
const LIVE_SCREEN := 3          # the live viewer's display (CLAUDE.md: left)
const GRID_PAGE := 6          # replays a page when the grid opens a folder on its own

var _popup: PopupPanel
var _filter: LineEdit
var _tree: Tree
var _note: Label
var _entries: Array = []
var _was_paused := false


# ------------------------------------------------------------------- finding files

static func root_dir() -> String:
	return ProjectSettings.globalize_path("res://").path_join("..").simplify_path()


## Paths under the repo matching PATTERN ("runs/interviews/*/interview.json"; `*` and `?`
## within one segment).
static func glob(pattern: String) -> PackedStringArray:
	var paths := PackedStringArray([root_dir()])
	for seg in pattern.split("/", false):
		var next := PackedStringArray()
		for p in paths:
			if not (seg.contains("*") or seg.contains("?")):
				var q := p.path_join(seg)
				if FileAccess.file_exists(q) or DirAccess.dir_exists_absolute(q):
					next.append(q)
				continue
			var d := DirAccess.open(p)
			if d == null:
				continue
			for n in d.get_directories() + d.get_files():
				if n.match(seg):
					next.append(p.path_join(n))
		paths = next
	return paths


## Paths matching any of PATTERNS, newest first.
static func newest(patterns: Array, keep := Callable()) -> PackedStringArray:
	var found: Array = []
	for pat in patterns:
		for p in glob(pat):
			if keep.is_null() or keep.call(p):
				found.append([FileAccess.get_modified_time(p), p])
	found.sort_custom(func(a, b): return a[0] > b[0])
	var out := PackedStringArray()
	for f in found:
		out.append(f[1])
	return out


## True if `dir` holds a replay: a .json (not index.json) opening as one does, `{"head"` (or
## `{"dt"`, before head lines). A probe's result lists and an A/B's specs aren't replays.
static func _has_replay(dir: String) -> bool:
	var d := DirAccess.open(dir)
	if d == null:
		return false
	for f in d.get_files():
		if f.ends_with(".json") and f != "index.json":
			var fa := FileAccess.open(dir.path_join(f), FileAccess.READ)
			if fa:
				var start := fa.get_buffer(8).get_string_from_utf8()
				if start.begins_with('{"head"') or start.begins_with('{"dt"'):
					return true
	return false


## The folder of replays written last: a probe batch, a rung's gate replays or a highlights
## round ("" if none).
static func newest_replay_dir() -> String:
	var dirs := newest(["runs/probe/*", "runs/gate_replays/*/*", "runs/highlights/*/*"],
			func(p: String) -> bool: return DirAccess.dir_exists_absolute(p) and _has_replay(p))
	return dirs[0] if not dirs.is_empty() else ""


static func newest_interview() -> String:
	var f := newest(["runs/interviews/*/interview.json"])
	return f[0] if not f.is_empty() else ""


static func _ago(path: String) -> String:
	if not FileAccess.file_exists(path):
		return "never"
	var s := Time.get_unix_time_from_system() - FileAccess.get_modified_time(path)
	if s < 120:
		return "%d s ago" % s
	if s < 7200:
		return "%d min ago" % (s / 60)
	if s < 172800:
		return "%d h ago" % (s / 3600)
	return "%d days ago" % (s / 86400)


static func _rel(path: String) -> String:
	var r := root_dir() + "/"
	return path.substr(r.length()) if path.begins_with(r) else path


# ----------------------------------------------------------------------- the menu

## Every entry: group, label, scene, args, note, and optionally screen (a fixed display).
func _build_entries() -> Array:
	var e: Array = []
	var add := func(group: String, label: String, scene: String, args := [], note := "", extra := {}) -> void:
		var d := {"group": group, "label": label, "scene": "res://" + scene, "args": args, "note": note}
		d.merge(extra)
		e.append(d)
	var live := root_dir().path_join("replays/live.json")
	var live_age := Time.get_unix_time_from_system() - FileAccess.get_modified_time(live) \
			if FileAccess.file_exists(live) else 1e9
	add.call("Viewers", "Live training", "main.tscn", ["--live"],
			"live.py last wrote an episode %s.%s" % [_ago(live),
			"" if live_age < 600 else " Start it with scripts\\live.ps1 (-NoViewer) to see new ones."],
			{"screen": LIVE_SCREEN})
	add.call("Viewers", "Replay viewer", "main.tscn", [], "The last replay.")
	add.call("Viewers", "Replay viewer: open a file", "main.tscn", ["--open"], "The OS file picker, in replays\\.")
	var grid := newest_replay_dir()
	add.call("Viewers", "Replay grid", "replay_grid.tscn",
			["--dir=" + grid, "--page=%d" % GRID_PAGE] if grid != "" else [],
			"The newest replay folder: %s (%s)." % [_rel(grid), _ago(grid)] if grid != "" else "No replay folders found.")
	add.call("Viewers", "Policy showcase: play", "policy_showcase.tscn", [], "The ladder's best policy under your control (starts scripts/showcase.py).")
	add.call("Viewers", "Policy showcase: rung", "policy_showcase.tscn", ["--mode=rung"], "The current rung's own command.")
	add.call("Viewers", "Training montage", "training_montage.tscn")
	add.call("Viewers", "Canon timeline", "timeline.tscn", [], "Stables and wrestlers through the canon, up to today (Tab: the other view).")
	add.call("Viewers", "Canon timeline: demo", "timeline.tscn", ["--demo"], "A made-up canon of 12 basho, for while the real one has none.")
	add.call("Posters & shows", "World map", "world_map.tscn")
	add.call("Posters & shows", "World map: print", "world_map.tscn", ["--paper"])
	add.call("Posters & shows", "Banzuke (English)", "text_banzuke.tscn")
	add.call("Posters & shows", "Banzuke (kanji)", "text_banzuke.tscn", ["--kanji"])
	add.call("Posters & shows", "Picture banzuke (English)", "picture_banzuke.tscn")
	add.call("Posters & shows", "Picture banzuke (kanji)", "picture_banzuke.tscn", ["--kanji"])
	add.call("Posters & shows", "Ukiyo-e crowd banzuke", "ukiyoe_crowd.tscn", [], "The roster as one ukiyo-e mass (N / B: another seed).")
	add.call("Posters & shows", "Makuuchi dohyo-iri", "makuuchi_dohyo_iri.tscn")
	add.call("Posters & shows", "Kenshō parade", "sponsor_flag.tscn")
	add.call("Posters & shows", "Kenshō parade: sponsors", "sponsor_flag.tscn", ["--banners=sponsors"])
	add.call("Posters & shows", "Versus", "versus.tscn", [], "Two roster wrestlers at random (N: another pair, M: cards / standing / compact).")
	var iv := newest_interview()
	if iv != "":
		add.call("Posters & shows", "Interview (newest)", "interview.tscn", ["--interview=" + iv], _rel(iv))
	var timelines := newest(["voiceover/*/*.timeline.json"])
	for i in mini(timelines.size(), 8):
		var t: String = timelines[i]
		var name := t.get_base_dir().get_file()
		if t.get_file() != "script.timeline.json":
			name += " / " + t.get_file().trim_suffix(".timeline.json")
		add.call("Announcer", "Announcer: " + name, "announcer.tscn", ["--timeline=" + t], "%s (built %s)." % [_rel(t), _ago(t)])
	add.call("Labs", "Walk lab", "walk_lab.tscn", [], "Starts scripts/walk_lab.py --serve.")
	add.call("Labs", "Shikiri lab", "shikiri_lab.tscn", [], "Records runs/shikiri_lab.json first if it's missing.")
	add.call("Labs", "Lift lab", "lift_lab.tscn", [], "Records the set's replays first if only best.json exists.")
	add.call("Labs", "Strike lab", "strike_lab.tscn")
	add.call("Labs", "Choreo lab", "choreo_lab.tscn", [], "The ritual clips on a puppet; records them first if there are none.")
	add.call("Labs", "Hit lab", "hit_lab.tscn")
	add.call("Labs", "Dust lab", "dust_lab.tscn")
	add.call("Labs", "Hair lab", "hair_lab.tscn")
	add.call("Labs", "Gyoji lab", "gyoji_lab.tscn")
	add.call("Labs", "Sea lab", "sea_lab.tscn")
	add.call("Labs", "Tegata lab", "tegata_lab.tscn")
	add.call("Labs", "Ukiyo-e lab", "ukiyoe_lab.tscn", ["--sheet", "--zoom=0.6"])
	add.call("Labs", "Turing lab", "turing_lab.tscn")
	add.call("Labs", "Unfurl lab", "unfurl_lab.tscn", [], "Paper unrolling (unfurl.gd): 1-4 style, P page, [ ] wear.")
	add.call("Labs", "Pose library", "pose_library.tscn")
	add.call("Labs", "Kimarite museum", "kimarite_museum.tscn")
	add.call("Viewers", "Kimarite deck", "kimarite_deck.tscn", [], "Which bout endings replays have reached; Tab switches deck, R reindexes.")
	add.call("Labs", "Stare-down", "stare_down.tscn", [], "The shikiri photo: scene_stare_* poses (pose library); L look at each other.")
	add.call("Labs", "Girth check", "girth_compare.tscn", [], "Real wrestlers' photos beside our bodies at their height and weight; N old / new body, M overlay.")
	add.call("Tools", "Spectator clips", "spectator_bake.tscn", [], "Plays the baked crowd clips (no --rebake).")
	return e


func _ready() -> void:
	process_mode = Node.PROCESS_MODE_ALWAYS
	layer = 128
	if "--switcher-list" in OS.get_cmdline_user_args():
		print(JSON.stringify(_build_entries()))
		get_tree().quit()


func _input(event: InputEvent) -> void:
	if event is InputEventKey and event.pressed and not event.echo and event.keycode == OPEN_KEY:
		get_viewport().set_input_as_handled()
		_open()


func _open() -> void:
	if _popup == null:
		_build_ui()
	if _popup.visible:
		_popup.hide()
		return
	_entries = _build_entries()
	_was_paused = get_tree().paused
	get_tree().paused = true
	_filter.text = ""
	_fill("")
	_popup.popup_centered(Vector2i(560, 640))
	_filter.grab_focus.call_deferred()


func _build_ui() -> void:
	_popup = PopupPanel.new()
	_popup.theme = Style.theme()
	_popup.popup_hide.connect(func() -> void: get_tree().paused = _was_paused)
	_popup.window_input.connect(func(ev: InputEvent) -> void:
		if ev is InputEventKey and ev.pressed and not ev.echo and ev.keycode == OPEN_KEY:
			_popup.hide())
	add_child(_popup)
	var box := VBoxContainer.new()
	box.add_theme_constant_override("separation", 8)
	_popup.add_child(box)
	var title := Label.new()
	title.text = "Go to a scene  (F3)"
	box.add_child(title)
	_filter = LineEdit.new()
	_filter.placeholder_text = "filter"
	_filter.text_changed.connect(_fill)
	_filter.text_submitted.connect(func(_t: String) -> void: _go_selected())
	_filter.gui_input.connect(_filter_keys)
	box.add_child(_filter)
	_tree = Tree.new()
	_tree.hide_root = true
	_tree.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_tree.item_selected.connect(_show_note)
	_tree.item_activated.connect(_go_selected)
	box.add_child(_tree)
	_note = Label.new()
	_note.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_note.custom_minimum_size = Vector2(0, 70)
	_note.modulate = Color(1, 1, 1, 0.75)
	box.add_child(_note)


func _filter_keys(ev: InputEvent) -> void:
	if not (ev is InputEventKey and ev.pressed):
		return
	if ev.keycode == KEY_DOWN or ev.keycode == KEY_UP:
		_step(1 if ev.keycode == KEY_DOWN else -1)
		_filter.accept_event()


func _items() -> Array:
	var out: Array = []
	var it := _tree.get_root().get_first_child() if _tree.get_root() else null
	while it:
		if it.is_selectable(0):
			out.append(it)
		it = it.get_next_in_tree()
	return out


func _step(d: int) -> void:
	var items := _items()
	if items.is_empty():
		return
	var i := items.find(_tree.get_selected())
	i = clampi(i + d, 0, items.size() - 1) if i >= 0 else 0
	items[i].select(0)
	_tree.scroll_to_item(items[i])


func _fill(text: String) -> void:
	_tree.clear()
	var root := _tree.create_item()
	var words := text.to_lower().split(" ", false)
	var here := _here()
	var shown: Array = []
	var back = _history().get("back")
	if back is Dictionary and words.is_empty():
		shown.append({"group": "", "label": "← Back: " + str(back.get("label", "")), "scene": back["scene"],
				"args": back.get("args", []), "note": "Where this window was switched from.", "back": true})
	for en in _entries:
		var hay: String = (en["group"] + " " + en["label"]).to_lower()
		if Array(words).all(func(w: String) -> bool: return hay.contains(w)):
			shown.append(en)
	var group := ""
	var first: TreeItem = null
	for en in shown:
		if en["group"] != group and en["group"] != "":
			group = en["group"]
			var g := _tree.create_item(root)
			g.set_text(0, group)
			g.set_selectable(0, false)
			g.set_custom_color(0, Color(Style.INK, 0.5))
		var it := _tree.create_item(root)
		var cur: bool = en["scene"] == here[0] and en["args"] == here[1]
		it.set_text(0, ("   " if en["group"] != "" else "") + en["label"] + ("   (here)" if cur else ""))
		it.set_metadata(0, en)
		if first == null:
			first = it
	if first:
		first.select(0)
	else:
		_note.text = "nothing matches"


func _show_note() -> void:
	var it := _tree.get_selected()
	if it == null:
		return
	var en: Dictionary = it.get_metadata(0)
	var cmd: String = en["scene"].trim_prefix("res://")
	if not en["args"].is_empty():
		cmd += "  -- " + " ".join(PackedStringArray(en["args"]))
	_note.text = ("%s\n%s" % [en["note"], cmd]) if en["note"] != "" else cmd


func _go_selected() -> void:
	var it := _tree.get_selected()
	if it != null:
		go(it.get_metadata(0))


# ---------------------------------------------------------------------- switching

## This process's scene and user args.
func _here() -> Array:
	var cur := get_tree().current_scene
	var scene := cur.scene_file_path if cur else ""
	return [scene, Array(OS.get_cmdline_user_args())]


func _history() -> Dictionary:
	var d = JSON.parse_string(FileAccess.get_file_as_string(HISTORY)) if FileAccess.file_exists(HISTORY) else null
	return d if d is Dictionary else {}


## Relaunch Godot on ENTRY's scene in this window's place, then quit.
func go(entry: Dictionary) -> void:
	var here := _here()
	var hist := _history()
	var label: String = here[0].get_file().get_basename().capitalize()
	var cur = hist.get("current")
	if cur is Dictionary and cur.get("scene") == here[0] and cur.get("args") == here[1]:
		label = cur.get("label", label)
	var label_to: String = entry["label"].trim_prefix("← Back: ")
	hist = {"back": {"scene": here[0], "args": here[1], "label": label},
			"current": {"scene": entry["scene"], "args": entry["args"], "label": label_to}}
	var f := FileAccess.open(HISTORY, FileAccess.WRITE)
	if f:
		f.store_string(JSON.stringify(hist))
		f.close()
	var win := get_window()
	var args := PackedStringArray()
	if entry.has("screen"):
		args.append_array(["--screen", str(entry["screen"])])
	else:
		args.append_array(["--screen", str(DisplayServer.window_get_current_screen())])
		if win.mode == Window.MODE_MAXIMIZED:
			args.append("--maximized")
		elif win.mode == Window.MODE_FULLSCREEN or win.mode == Window.MODE_EXCLUSIVE_FULLSCREEN:
			args.append("--fullscreen")
		else:
			args.append_array(["--position", "%d,%d" % [win.position.x, win.position.y],
					"--resolution", "%dx%d" % [win.size.x, win.size.y]])
	args.append_array(["--path", ProjectSettings.globalize_path("res://").trim_suffix("/"), entry["scene"], "--"])
	args.append_array(PackedStringArray(entry["args"]))
	# Let the scene clean up first (walk lab / showcase stop their servers, freeing the
	# port before the next one looks for it).
	get_tree().root.propagate_notification(NOTIFICATION_WM_CLOSE_REQUEST)
	OS.create_process(OS.get_executable_path(), args)
	get_tree().quit()
