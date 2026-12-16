extends Control
## Unfurl lab: unfurl.gd's paper unrolling (and rolling back up), for tuning the
## look on the pages it will carry.
##
##   -- [--page=banzuke|kanji|tegata|ukiyoe|F:\abs\image.png] [--wrestler=ID]
##      [--style=kakejiku|makimono|split|curl] [--wear=W] [--tilt=PITCH,YAW]
##      [--duration=S] [--progress=P] [--set=key=value;...] [--clean]
##      [--shot=F:\abs\out.png [--at=S]]
##
## The page's default style: banzuke sheets a hanging scroll, tegata a curl,
## portraits a hand scroll. --progress holds it there (no play); --set sets
## unfurl.gdshader uniforms (thickness, core, wear_depth, wear_freq, nicks,
## wear_band, wear_dark, wear_seed, shadow_depth, ...); --at counts from the
## play's start. Keys: space unfurl / furl, R replay, 1-4 style, P next page,
## [ ] wear, , . step the progress (stops the play), T tilt on / off, H the help line.

const Unfurl = preload("res://unfurl.gd")
const TextBanzuke = preload("res://text_banzuke.gd")
const Tegata = preload("res://tegata.gd")
const Style = preload("res://style.gd")

const PAGES := ["banzuke", "kanji", "tegata", "ukiyoe"]
const STYLE_KEYS := ["kakejiku", "makimono", "split", "curl"]
const DEFAULT_STYLE := {"banzuke": "kakejiku", "kanji": "kakejiku", "tegata": "curl", "ukiyoe": "makimono"}
const TABLE := Color("e9e2d6")
const TILT := Vector2(-8.0, 6.0)

var unfurl: Unfurl
var page := "banzuke"
var style := ""
var wrestler := ""
var shot := ""
var at := 2.5
var hold := -1.0          # --progress
var _clock := 0.0
var _ready_page := false
var _help: Label
var _tilt_on := true
var _loading: Node = null


func _ready() -> void:
	var bg := ColorRect.new()
	bg.color = TABLE
	bg.set_anchors_preset(Control.PRESET_FULL_RECT)
	add_child(bg)
	unfurl = Unfurl.new()
	var clean := false
	for arg in OS.get_cmdline_user_args():
		var kv := arg.trim_prefix("--").split("=", true, 1)
		var v: String = kv[1] if kv.size() > 1 else ""
		match kv[0]:
			"page": page = v
			"style": style = v
			"wrestler": wrestler = v
			"wear": unfurl.wear = v.to_float()
			"duration": unfurl.duration = v.to_float()
			"progress": hold = v.to_float()
			"shot": shot = v
			"at": at = v.to_float()
			"clean": clean = true
			"tilt":
				var p := v.split(",")
				unfurl.tilt = Vector2(p[0].to_float(), p[1].to_float() if p.size() > 1 else 0.0)
				_tilt_on = unfurl.tilt != Vector2.ZERO
			"set":
				for pair in v.split(";", false):
					var p := pair.split("=")
					if p.size() == 2:
						unfurl.overrides[p[0].strip_edges()] = p[1].to_float()
	if _tilt_on and unfurl.tilt == Vector2.ZERO:
		unfurl.tilt = TILT
	add_child(unfurl)
	_help = Label.new()
	_help.add_theme_color_override("font_color", Style.INK)
	_help.add_theme_font_size_override("font_size", 14)
	_help.position = Vector2(12, 8)
	_help.visible = not clean
	add_child(_help)
	_load_page()


func _load_page() -> void:
	_ready_page = false
	if style == "" or style == DEFAULT_STYLE.get(_page_prev, ""):
		style = DEFAULT_STYLE.get(page, "makimono")
	_page_prev = page
	if _loading:
		_loading.queue_free()
		_loading = null
	match page:
		"banzuke", "kanji":
			var b := TextBanzuke.new()
			b.embedded = true
			b.english = page == "banzuke"
			b.page_size = Vector2i(1200, 1600)
			b.drawn.connect(func(): _show(b.texture))
			add_child(b)
			_loading = b
		"tegata":
			var vp := SubViewport.new()
			vp.transparent_bg = true
			vp.render_target_update_mode = SubViewport.UPDATE_ALWAYS
			vp.size = Vector2i(Tegata.CARD * 2.0)
			var holder := Control.new()
			holder.scale = Vector2(2, 2)
			vp.add_child(holder)
			var t := Tegata.new()
			holder.add_child(t)
			t.setup(wrestler if wrestler != "" else _first_wrestler())
			add_child(vp)
			_loading = vp
			for i in 4:
				await RenderingServer.frame_post_draw
			var img := vp.get_texture().get_image()
			img.generate_mipmaps()
			_show(ImageTexture.create_from_image(img))
		"ukiyoe":
			_show_file(_first_portrait())
		_:
			_show_file(page)


var _page_prev := ""


func _show_file(path: String) -> void:
	var img := Image.load_from_file(path) if path != "" else null
	if img == null:
		push_error("unfurl lab: no image at '%s'" % path)
		img = Image.create(600, 800, false, Image.FORMAT_RGBA8)
		img.fill(Style.PAPER)
	img.generate_mipmaps()
	_show(ImageTexture.create_from_image(img))


func _show(tex: Texture2D) -> void:
	unfurl.style = style
	unfurl.texture = tex
	_ready_page = true
	_clock = 0.0
	if hold >= 0.0:
		unfurl.progress = hold
	else:
		unfurl.unfurl()
	_update_help()


func _first_wrestler() -> String:
	var ids: Array = []
	for f in DirAccess.get_files_at(preload("res://roster_data.gd").dir().path_join("wrestlers")):
		if f.ends_with(".json"):
			ids.append(f.get_basename())
	ids.sort()
	return ids[0] if not ids.is_empty() else ""


## The first portrait under runs/ukiyoe/<pose>/ (not the check sheets).
func _first_portrait() -> String:
	var root := ProjectSettings.globalize_path("res://").path_join("../runs/ukiyoe").simplify_path()
	for pose in ["philosopher", "crouched"]:
		var d := root.path_join(pose)
		var files := Array(DirAccess.get_files_at(d))
		files.sort()
		for f in files:
			if f.ends_with(".png") and not f.begins_with("check") and not f.ends_with("_test.png"):
				return d.path_join(f)
	return ""


func _process(delta: float) -> void:
	if not _ready_page:
		return
	_clock += delta
	if shot != "" and _clock >= at:
		get_viewport().get_texture().get_image().save_png(shot)
		print("saved ", shot)
		get_tree().quit()
	if Engine.get_process_frames() % 10 == 0:
		_update_help()


func _update_help() -> void:
	_help.text = "%s  |  %s  |  wear %.2f  |  progress %.2f   —   space unfurl/furl  R replay  1-4 style  P page  [ ] wear  , . step  T tilt  H hide" % [
		page, style, unfurl.wear, unfurl.progress]


func _unhandled_input(event: InputEvent) -> void:
	if not (event is InputEventKey and event.pressed and not event.echo):
		return
	match event.keycode:
		KEY_SPACE:
			if unfurl.progress > 0.5:
				unfurl.furl()
			else:
				unfurl.unfurl()
		KEY_R:
			unfurl.unfurl()
		KEY_1, KEY_2, KEY_3, KEY_4:
			style = STYLE_KEYS[event.keycode - KEY_1]
			unfurl.style = style
			unfurl.unfurl()
		KEY_P:
			var i := PAGES.find(page)
			page = PAGES[(i + 1) % PAGES.size()]
			_load_page()
		KEY_BRACKETLEFT:
			unfurl.wear = maxf(0.0, unfurl.wear - 0.1)
		KEY_BRACKETRIGHT:
			unfurl.wear = minf(1.0, unfurl.wear + 0.1)
		KEY_COMMA, KEY_PERIOD:
			unfurl.playing = false
			unfurl.progress = clampf(unfurl.progress + (0.05 if event.keycode == KEY_PERIOD else -0.05), 0.0, 1.0)
		KEY_T:
			_tilt_on = not _tilt_on
			unfurl.tilt = TILT if _tilt_on else Vector2.ZERO
			unfurl.style = style
		KEY_H:
			_help.visible = not _help.visible
	_update_help()
