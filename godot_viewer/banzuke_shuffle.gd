extends Control
## A banzuke changing from one basho's order to the next: the text sheet
## (text_banzuke.gd), or with --picture the picture poster, which moves its
## own figures and lettering live (picture_shuffle.gd: no slips, figures and
## names pass over each other). The text sheet: the frame
## stays (its basho and host cross-fade), each wrestler's column flies from
## its old place to its new one, squeezing past the others (shuffle_planner.gd:
## bowed paths, a dip in size, delays, picked to overlap least), lifted off the
## sheet on a paper slip with a hard shadow while it flies; a retiree leaves
## off the nearest edge, a newcomer comes in from theirs, and a column that
## changes rank but not place (同 / MAEGASHIRA) cross-fades where it is.
##
## Before / after: the banzuke basho N was fought on (the wrestlers'
## histories, banzuke_data.order_at) and the one the files hold now. With no
## history yet, or --demo, a made-up "before": the current order with each
## wrestler shuffled a few places, two big jumps, one retiree (only before)
## and one newcomer (only after), seeded by --seed.
##
##   godot --path godot_viewer res://banzuke_shuffle.tscn -- [--picture] [--demo] [--seed=N]
##       [--kanji] [--titles=Y,O] [--size=1800x2400] [--length=S] [--hold=S]
##       [--shot=/abs/out.png --at=S] [--paths]
##
## Plays hold, transition (--length, 5 s), hold, and loops; space restarts,
## P shows the planned paths. Closed form: set_time(t).

const Sheet = preload("res://text_banzuke.gd")
const PictureShuffle = preload("res://picture_shuffle.gd")
const Data = preload("res://banzuke_data.gd")
const Ink = preload("res://banzuke_ink.gd")
const Planner = preload("res://shuffle_planner.gd")

const PAD := 6.0               # px round each column cut from the text sheet
const SHADOW := Vector2(7, 9)  # the flying slip's hard shadow, page px at 1800 wide
const LIFT := 0.04             # the slip grows this much as it lifts

var page_size := Vector2i(1800, 2400)
var length := 5.0
var hold := 1.5
var shot := ""
var at := -1.0
var english := true
var seed := 1
var demo := false
var titles := [0, 0]
var show_paths := false
var picture := false
var pad := PAD
var poster: Control            # --picture: the live poster (picture_shuffle.gd)

var vp: SubViewport
var canvas: Control
var sheets := {}               # "before_frame", "before_columns", ... -> the embedded sheet
var tex := {}                  # "before_frame", "before_columns", ... -> Texture2D
var cols := {}                 # "before" / "after" -> id -> Rect2 on the page
var tracks := {}
var t := 0.0
var _ready_sheets := 0
var _frames := 0


func _ready() -> void:
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--shot="):
			shot = arg.substr(7)
		elif arg.begins_with("--at="):
			at = float(arg.substr(5))
		elif arg.begins_with("--size="):
			var p := arg.substr(7).split("x")
			page_size = Vector2i(int(p[0]), int(p[1]))
		elif arg.begins_with("--length="):
			length = float(arg.substr(9))
		elif arg.begins_with("--hold="):
			hold = float(arg.substr(7))
		elif arg.begins_with("--seed="):
			seed = int(arg.substr(7))
		elif arg.begins_with("--titles="):
			var p := arg.substr(9).split(",")
			titles = [int(p[0]), int(p[1]) if p.size() > 1 else 0]
		elif arg == "--kanji":
			english = false
		elif arg == "--demo":
			demo = true
		elif arg == "--paths":
			show_paths = true
		elif arg == "--picture":
			picture = true

	if picture:
		_ready_picture()
		return
	var states := _states([])
	for when in ["before", "after"]:
		for part in ["frame", "columns"]:
			var s: Control = Sheet.new()
			s.embedded = true
			s.english = english
			s.part = part
			s.page_size = page_size
			s.seed = seed
			s.preset = states[when]["entries"]
			s.basho_preset = states[when]["basho"]
			s.drawn.connect(_on_drawn)
			sheets[when + "_" + part] = s
			add_child(s)

	var bg := ColorRect.new()
	bg.color = Color("3b3637")
	bg.set_anchors_preset(Control.PRESET_FULL_RECT)
	add_child(bg)
	vp = SubViewport.new()
	vp.size = page_size
	vp.disable_3d = true
	vp.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	add_child(vp)
	_add_canvas()
	set_process(false)


func _add_canvas() -> void:
	canvas = Control.new()
	canvas.size = Vector2(page_size)
	canvas.texture_filter = CanvasItem.TEXTURE_FILTER_LINEAR_WITH_MIPMAPS
	canvas.draw.connect(_draw_canvas)
	vp.add_child(canvas)
	var show := TextureRect.new()
	show.texture = vp.get_texture()
	show.set_anchors_preset(Control.PRESET_FULL_RECT)
	show.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	show.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
	show.offset_left = 16
	show.offset_top = 16
	show.offset_right = -16
	show.offset_bottom = -16
	add_child(show)


## --picture: the poster built once with everyone, moving its own figures; the
## canvas (paths) goes on its page.
func _ready_picture() -> void:
	var path := ProjectSettings.globalize_path("res://").path_join("../data/museum_bodies.json").simplify_path()
	var only: Array = (JSON.parse_string(FileAccess.get_file_as_string(path))["wrestlers"] as Dictionary).keys()
	var states := _states(only)
	poster = PictureShuffle.new()
	poster.before_entries = states["before"]["entries"]
	poster.after_entries = states["after"]["entries"]
	poster.basho_before = states["before"]["basho"]
	poster.english = english
	poster.page_size = page_size
	poster.seed = seed
	var bg := ColorRect.new()
	bg.color = Color("3b3637")
	bg.set_anchors_preset(Control.PRESET_FULL_RECT)
	add_child(bg)
	var t0 := Time.get_ticks_msec()
	add_child(poster)
	tracks = poster.tracks
	vp = poster.vp
	_add_canvas()
	_report(Time.get_ticks_msec() - t0)
	t = at if at >= 0.0 else 0.0
	set_time(t)


func _report(ms: int) -> void:
	var kinds := {}
	for id in tracks:
		kinds[tracks[id]["kind"]] = kinds.get(tracks[id]["kind"], 0) + 1
	print("banzuke_shuffle: %s, built and planned in %d ms, overlap %.2f" % [kinds, ms, Planner.overlap(tracks)])


## {"before": {entries, basho}, "after": {...}}: the basho the histories
## record last against the files' ranks now, or the made-up pair.
func _states(only: Array) -> Dictionary:
	var now := Data.entries(titles, only)
	var n := Data.last_basho()
	if not demo and n > 0:
		var prev := Data.order_at(n)
		if not prev[0].is_empty():
			return {"before": {"entries": Data.entries_from_order(prev[0], prev[1], {}, only), "basho": n - 1},
					"after": {"entries": now, "basho": n}}
	# made up: shuffle the current order a few places each, two long jumps,
	# a retiree and a newcomer
	var rng := RandomNumberGenerator.new()
	rng.seed = seed
	var order: Array = now.map(func(e): return e["id"])
	var held := {}
	for e in now:
		if e["group"] in ["yokozuna", "ozeki"]:
			held[e["id"]] = e["group"]
	var keys := {}
	for i in order.size():
		keys[order[i]] = i + rng.randfn(0.0, 2.0)
	for j in 2:
		var id = order[rng.randi_range(4, order.size() - 1)]
		keys[id] += (-1.0 if j == 0 else 1.0) * rng.randf_range(10.0, 18.0)
	var newcomer = order[rng.randi_range(order.size() / 2, order.size() - 1)]
	var retiree = order[rng.randi_range(4, order.size() - 1)]
	while retiree == newcomer:
		retiree = order[rng.randi_range(4, order.size() - 1)]
	var before := order.filter(func(id): return id != newcomer)
	before.sort_custom(func(x, y): return keys[x] < keys[y])
	var after := order.filter(func(id): return id != retiree)
	# the titles go with the places, as --titles previews them
	var tb := {}
	var ta := {}
	var tl: Array = held.values()
	for i in tl.size():
		if i < before.size():
			tb[before[i]] = tl[i]
		if i < after.size():
			ta[after[i]] = tl[i]
	return {"before": {"entries": Data.entries_from_order(before, tb, {}, only), "basho": maxi(n - 1, 0)},
			"after": {"entries": Data.entries_from_order(after, ta, {}, only), "basho": n}}


func _on_drawn() -> void:
	_ready_sheets += 1
	if _ready_sheets < 4:
		return
	for when in ["before", "after"]:
		tex[when + "_frame"] = sheets[when + "_frame"].texture
		tex[when + "_columns"] = sheets[when + "_columns"].texture
		cols[when] = sheets[when + "_columns"].columns
	var page := Rect2(Vector2.ZERO, Vector2(page_size))
	var t0 := Time.get_ticks_msec()
	tracks = Planner.plan(cols["before"], cols["after"], page)
	_report(Time.get_ticks_msec() - t0)
	t = at if at >= 0.0 else 0.0
	set_process(true)


func set_time(seconds: float) -> void:
	t = seconds
	if poster:
		poster.set_progress(clampf((t - hold) / length, 0.0, 1.0))
	canvas.queue_redraw()


func _process(delta: float) -> void:
	if shot != "":
		_frames += 1
		set_time(maxf(at, 0.0))
		if _frames == (8 if picture else 3):
			vp.get_texture().get_image().save_png(shot)
			get_tree().quit()
		return
	var total := hold + length + hold * 1.5
	set_time(fmod(t + delta, total))


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventKey and event.pressed and not event.echo:
		if event.keycode == KEY_SPACE:
			set_time(0.0)
		elif event.keycode == KEY_P:
			show_paths = not show_paths
			canvas.queue_redraw()


func _draw_canvas() -> void:
	if tracks.is_empty():
		return
	var T := clampf((t - hold) / length, 0.0, 1.0)
	var u := page_size.x / 1800.0
	if picture:
		if show_paths:
			_draw_paths(u)
		return
	var bf: Texture2D = tex["before_frame"]
	var af: Texture2D = tex["after_frame"]
	var bc: Texture2D = tex["before_columns"]
	var ac: Texture2D = tex["after_columns"]
	var page := Rect2(Vector2.ZERO, Vector2(page_size))
	# the frame: its words change in the middle
	canvas.draw_texture_rect(bf, page, false)
	var ff := smoothstep(0.4, 0.6, T)
	if ff > 0.0:
		canvas.draw_texture_rect(af, page, false, Color(1, 1, 1, ff))
	# columns that stay under the ones that fly, the furthest flights on top
	var order: Array = tracks.keys()
	order.sort_custom(func(x, y): return _flight(x, T) < _flight(y, T))
	for id in order:
		var tr: Dictionary = tracks[id]
		var s := Planner.progress(tr, T)
		var r := Planner.rect_at(tr, T)
		var lift := smoothstep(0.0, 0.12, s) * smoothstep(1.0, 0.88, s) if tr["kind"] != "stay" else 0.0
		var k := (1.0 + LIFT * lift)
		var scale := r.size / ((tr["from"] as Rect2).size.lerp(tr["to"].size, s))
		var grow := pad * u * scale
		var dest := Rect2(r.get_center() - r.size * k / 2.0 - grow * k, r.size * k + grow * 2.0 * k)
		if lift > 0.0:
			canvas.draw_rect(Rect2(dest.position + SHADOW * u * lift, dest.size), Color(Ink.INK, 0.22 * lift))
			canvas.draw_rect(dest, Color(Ink.PAPER, lift))
			_ruled(dest, u, lift)
		# its old lettering fades into its new over the middle of its flight
		var fade := smoothstep(0.3, 0.7, s) if tr["kind"] != "stay" else smoothstep(0.4, 0.6, T)
		if tr["kind"] != "enter" and fade < 1.0:
			canvas.draw_texture_rect_region(bc, dest, (tr["from"] as Rect2).grow(pad * u), Color(1, 1, 1, 1.0 - fade))
		if tr["kind"] != "exit" and fade > 0.0:
			canvas.draw_texture_rect_region(ac, dest, (tr["to"] as Rect2).grow(pad * u), Color(1, 1, 1, fade))
	if show_paths:
		_draw_paths(u)


## A flying slip's thin ink border, so it reads as a slip of paper.
func _ruled(r: Rect2, u: float, a: float) -> void:
	canvas.draw_rect(r, Color(Ink.INK, 0.5 * a), false, 1.5 * u)


## How high a column flies at T, for drawing order: 0 for those at rest.
func _flight(id, T: float) -> float:
	var tr: Dictionary = tracks[id]
	var s := Planner.progress(tr, T)
	if tr["kind"] == "stay" or s <= 0.0 or s >= 1.0:
		return 0.0
	return 1.0 + tr["from"].get_center().distance_to(tr["to"].get_center())


## Every mover's planned path (P / --paths): sampled centres, coloured by kind.
func _draw_paths(u: float) -> void:
	var colours := {"move": Color("e07a5f"), "exit": Color("6d9dc5"), "enter": Color("81b29a")}
	for id in tracks:
		var tr: Dictionary = tracks[id]
		if tr["kind"] == "stay":
			continue
		var pts := PackedVector2Array()
		for i in 33:
			pts.append(Planner._rect_s(tr, i / 32.0).get_center())
		canvas.draw_polyline(pts, colours[tr["kind"]], 3.0 * u, true)
		canvas.draw_circle(pts[-1], 6.0 * u, colours[tr["kind"]])
