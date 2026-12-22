extends Control
## Ukiyo-e lab: wrestlers' ukiyo-e portraits (ukiyoe_portrait.gd) laid out on a table.
##
##   -- [--wrestler=ID] | [--sheet [--only=a,b,...] [--cols=N]] [--gyoji[=ID,..]] [--zoom=Z]
##      [--drift[=K]] [--time=S] [--flat] [--step=T[,T...]] [--shot=F:\abs\out.png [--at=S]]
##
## One portrait (the first roster wrestler by default), or `--sheet` for a grid
## of every roster wrestler (or `--only`). `--gyoji` steps through the gyoji instead: today's four most senior
## (as the banzukes), or the ids given (with `--sheet`, side by side), from data/ukiyoe/gyoji/
## (`scripts\ukiyoe.py --gyoji top --export`). Pictures come from data/ukiyoe/ (run
## `scripts\ukiyoe.py --export` after changing a drawing). One portrait hangs as a
## loose curl (unfurl.gd "curl_up", no rods), uncurling upward as the lab opens; the
## arrows (right / down / space on, left / up back) step through the wrestlers: the
## portrait curls up to its top edge as the next rises rolled from below the screen and
## uncurls upward behind it, the old curl lifting off the top as the new one opens
## (steps pressed mid-swap queue up). `--flat` shows the plain portrait instead
## (the arrows swap it outright). `--step=T,...` steps right at those seconds, `--at=S`
## takes the `--shot` then (0.6 s by default; a scroll starts flat for a still unless
## steps are asked). The window fits the portraits;
## `--zoom` scales it (default 2 for one, 1 for a sheet). `--drift` sets the
## clouds drifting (K times ukiyoe_bg.gd WIND; D toggles it), `--time` puts them
## that many seconds on (for stills).

const Style = preload("res://style.gd")
const Roster = preload("res://roster_data.gd")
const Portrait = preload("res://ukiyoe_portrait.gd")
const GyojiDress = preload("res://gyoji_dress.gd")

const Unfurl = preload("res://unfurl.gd")
const UnfurlPaper = preload("res://unfurl_paper.gd")

const GAP := 28.0
const MARGIN := 40.0
# The swap (s from the key): the old portrait curls up to its top edge ("curl_down" run
# backwards) as the new one, rolled at its bottom edge ("curl_up"), rises from below the
# screen; the new one starts uncurling upward with the old half curled, and as the old
# curl lifts off the top the new one finishes, both at OPEN_FROM + OPEN_SECS.
const FURL_SECS := 0.8
const RISE_SECS := 0.55
const OPEN_FROM := 0.4
const OPEN_SECS := 0.9
const LIFT_FROM := 0.8
const LIFT_SECS := 0.5
const FRONT := 0.3           # the leaving page this far in front (x its height), scaled to look unmoved:
                             # clear of the new one's curl, which stands out of its page
const PAGE_K := 2.5          # page px per portrait px (sharp at the window's zoom and a little past it)

var shot := ""
var _shot_wait := 0.6
var _ids: Array = []
var _index := 0
var _sheet := false
var _cols := 7
var _zoom := 0.0
var _drift := 0.0
var _time := 0.0
var _flat := false
var _at := 0.6
var _steps: Array = []        # --step times still to come
var _clock := 0.0             # s since the lab opened
var _u: Unfurl                # the scroll's view (one world for both scrolls)
var _cur := {}                # {paper, vp}: the scroll on show
var _old := {}                # the one leaving, during a swap
var _swap_t := -1.0           # s into the swap; < 0 none
var _open_t := 0.0            # s since the shown scroll started unrolling
var _queued := 0              # steps pressed mid-swap


func _ready() -> void:
	var only := ""
	var single := ""
	var gyoji := ""
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--shot="):
			shot = arg.substr(7)
		elif arg.begins_with("--wrestler="):
			single = arg.substr(11)
		elif arg == "--sheet":
			_sheet = true
		elif arg.begins_with("--only="):
			only = arg.substr(7)
			_sheet = true
		elif arg.begins_with("--zoom="):
			_zoom = float(arg.substr(7))
		elif arg == "--drift":
			_drift = 1.0
		elif arg.begins_with("--drift="):
			_drift = float(arg.substr(8))
		elif arg.begins_with("--time="):
			_time = float(arg.substr(7))
		elif arg.begins_with("--cols="):
			_cols = maxi(1, int(arg.substr(7)))
		elif arg == "--flat":
			_flat = true
		elif arg.begins_with("--at="):
			_at = float(arg.substr(5))
		elif arg == "--gyoji":
			gyoji = "top"
		elif arg.begins_with("--gyoji="):
			gyoji = arg.substr(8)
		elif arg.begins_with("--step="):
			for t in arg.substr(7).split(",", false):
				_steps.append(float(t))
	_ids = Array(only.split(",", false)) if only != "" else _roster()
	if gyoji != "":
		_ids = []
		for g in (GyojiDress.top(4) if gyoji == "top" else Array(gyoji.split(",", false))):
			_ids.append(Portrait.GYOJI + str(g["id"] if g is Dictionary else g))
	if single != "":
		_index = maxi(_ids.find(single), 0)
		if not _ids.has(single):
			_ids.insert(0, single)
	set_anchors_preset(Control.PRESET_FULL_RECT)
	_shot_wait = _at
	_build()


func _roster() -> Array:
	var ids: Array = []
	var d := DirAccess.open(Roster.dir().path_join("wrestlers"))
	if d:
		for f in d.get_files():
			if f.ends_with(".json"):
				ids.append(f.get_basename())
	ids.sort()
	return ids


func _build() -> void:
	for c in get_children():
		c.queue_free()
	var bg := ColorRect.new()
	bg.color = Style.GRAY_2
	bg.set_anchors_preset(Control.PRESET_FULL_RECT)
	add_child(bg)
	var grain := ColorRect.new()
	grain.set_anchors_preset(Control.PRESET_FULL_RECT)
	var gm := ShaderMaterial.new()
	gm.shader = load("res://paper.gdshader")
	grain.material = gm
	add_child(grain)

	var ids: Array = _ids if _sheet else [_ids[_index]]
	var cols := mini(_cols, ids.size()) if _sheet else 1
	var rows := ceili(float(ids.size()) / cols)
	var cell := Portrait.CARD + Vector2.ONE * GAP
	var want := Vector2(cols, rows) * cell - Vector2.ONE * GAP + Vector2.ONE * MARGIN * 2.0
	var zoom := _zoom if _zoom > 0.0 else (1.0 if _sheet else 2.0)
	var win := get_window()
	win.content_scale_mode = Window.CONTENT_SCALE_MODE_CANVAS_ITEMS
	win.content_scale_aspect = Window.CONTENT_SCALE_ASPECT_KEEP
	win.content_scale_size = Vector2i(want)
	win.size = Vector2i(want * zoom)
	if not _sheet and not _flat:
		_build_scroll()
		return
	for i in ids.size():
		var p := Portrait.new()
		add_child(p)
		p.setup(str(ids[i]))
		p.drift = _drift
		p.time = _time
		p.position = Vector2(MARGIN, MARGIN) + Vector2(i % cols, i / cols) * cell


func _unhandled_input(event: InputEvent) -> void:
	if not (event is InputEventKey and event.pressed):
		return
	if event.keycode == KEY_D:
		_drift = 0.0 if _drift != 0.0 else 1.0
		for c in get_children():
			if c is Portrait:
				c.drift = _drift
		for s in [_cur, _old]:
			if s.has("portrait") and is_instance_valid(s["portrait"]):
				s["portrait"].drift = _drift
		return
	if _sheet:
		return
	if event.keycode in [KEY_RIGHT, KEY_DOWN, KEY_SPACE]:
		_step(1)
	elif event.keycode in [KEY_LEFT, KEY_UP]:
		_step(-1)


func _step(d: int) -> void:
	if _u == null:            # --flat: swapped outright
		_index = (_index + d + _ids.size()) % _ids.size()
		_build()
		return
	if _swap_t >= 0.0:        # mid-swap: after it (one direction at a time)
		_queued = d if signi(_queued) != d else _queued + d
		return
	_index = (_index + d + _ids.size()) % _ids.size()
	_old = _cur
	# the view's own paper (it frames the camera) when it is the spare, else a new one
	_cur = _scroll(str(_ids[_index]), _u.paper if _old["paper"] != _u.paper else null)
	_old["paper"].style = "curl_down"     # flat it looks the same; it rolls up to its top edge
	_cur["paper"].style = "curl_up"
	_cur["paper"].progress = 0.0
	_cur["paper"].position = Vector3.ZERO
	_cur["paper"].scale = Vector3.ONE
	_swap_t = 0.0
	_place_swap()


# ------------------------------------------------------------------ the scroll

## One view (unfurl.gd) holding the shown scroll; a swap adds the next to its world.
func _build_scroll() -> void:
	_u = Unfurl.new()
	_u.style = "curl_up"
	add_child(_u)
	_cur = _scroll(str(_ids[_index]), _u.paper)
	_open_t = 1e3 if shot != "" and _steps.is_empty() else 0.0     # a still: flat


## A scroll of wrestler `id`'s portrait, drawn live (the clouds drift) into a page of its
## own; `paper` the view's own, else a new one beside it in the view's world.
func _scroll(id: String, paper: UnfurlPaper = null) -> Dictionary:
	var vp := SubViewport.new()
	vp.size = Vector2i((Portrait.CARD * PAGE_K).ceil())
	vp.transparent_bg = true
	vp.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	add_child(vp)
	var holder := Control.new()
	holder.scale = Vector2.ONE * PAGE_K
	vp.add_child(holder)
	var p := Portrait.new()
	holder.add_child(p)
	p.setup(id)
	p.drift = _drift
	p.time = _time
	if paper == null:
		paper = UnfurlPaper.new()
		paper.style = _u.style
		paper.page_height = _u.paper.page_height
		_u.paper.get_parent().add_child(paper)
	paper.position = Vector3.ZERO
	paper.texture = vp.get_texture()
	return {"paper": paper, "vp": vp, "portrait": p}


## Off screen by `k` (1: the roll clear of the view's top or bottom edge), in m.
func _off() -> float:
	return _u.paper.page.y * 1.25


func _place_swap() -> void:
	var t := _swap_t
	var op: UnfurlPaper = _old["paper"]
	op.progress = 1.0 - UnfurlPaper.ease_in_out(clampf(t / FURL_SECS, 0.0, 1.0))
	# in front of the new page by FRONT, shrunk about the view's axis so it looks where it was
	var cam_z: float = _u._cam.global_position.z
	var z := FRONT * op.page.y
	var s := (cam_z - z) / cam_z
	op.scale = Vector3.ONE * s
	op.position = Vector3(0.0, _off() * s * UnfurlPaper.ease_in_out(clampf((t - LIFT_FROM) / LIFT_SECS, 0.0, 1.0)), z)
	var np: UnfurlPaper = _cur["paper"]
	var rise := clampf(t / RISE_SECS, 0.0, 1.0)
	np.position.y = -_off() * pow(1.0 - rise, 3.0)          # eased out: arriving as it starts to open
	np.progress = np.progress_at(t, OPEN_FROM, INF, OPEN_SECS)


func _process_scroll(delta: float) -> void:
	if _swap_t < 0.0:
		_open_t += delta
		_cur["paper"].progress = _cur["paper"].progress_at(_open_t, 0.0, INF, OPEN_SECS)
		return
	_swap_t += delta
	_place_swap()
	if _swap_t >= LIFT_FROM + LIFT_SECS:
		_old["vp"].queue_free()
		if _old["paper"] == _u.paper:     # the view's own paper frames the camera: keep it, as the next spare
			_old["paper"].position = Vector3(0, _off(), 0.0)
			_old["paper"].scale = Vector3.ONE
			_old["paper"].texture = null
		else:
			_old["paper"].queue_free()
		_old = {}
		_open_t = _swap_t - OPEN_FROM
		_swap_t = -1.0
		if _queued != 0:
			var d := signi(_queued)
			_queued -= d
			_step(d)


func _process(delta: float) -> void:
	_clock += delta
	while not _steps.is_empty() and _clock >= float(_steps[0]):
		_steps.pop_front()
		_step(1)
	if _u != null and not _cur.is_empty():
		_process_scroll(delta)
	if shot != "":
		_shot_wait -= delta
		if _shot_wait <= 0.0:
			get_viewport().get_texture().get_image().save_png(shot)
			get_tree().quit()
