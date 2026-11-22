extends "res://announcer_stage.gd"
## The overlay's announcer (same markers) in front of a show filling the
## window: the show ([load: world_map]) plays in the Show SubViewport, its own
## world and camera, kept the window's size and drawn as the background (an
## environment of the canvas below layer 0). With no show, the house sky.

const BACK_LAYER := -1

var _back: TextureRect
var _env: Environment


func _ready() -> void:
	super._ready()
	for c in get_children():
		if c is WorldEnvironment:
			_env = (c as WorldEnvironment).environment
	var layer := CanvasLayer.new()
	layer.layer = BACK_LAYER
	add_child(layer)
	_back = TextureRect.new()
	_back.set_anchors_preset(Control.PRESET_FULL_RECT)
	_back.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_back.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	_back.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_COVERED
	_back.texture = ($Show as SubViewport).get_texture()
	layer.add_child(_back)
	_set_back(false)


func _set_back(on: bool) -> void:
	_back.visible = on
	if _env:
		_env.background_mode = Environment.BG_CANVAS if on else Environment.BG_SKY
		_env.background_canvas_max_layer = BACK_LAYER


func show_attached(s: Node) -> void:
	super.show_attached(s)
	_set_back(true)


func show_detached() -> void:
	super.show_detached()
	_set_back(false)


## The Show viewport is drawn filling the window (covering, centred), so
## [arrow:] can point at things in the show.
func viewport_map(vp: SubViewport):
	if vp != $Show or not _back.visible:
		return null
	var r := _back.get_global_rect()
	var vs := Vector2(vp.size)
	if vs.x <= 0.0 or vs.y <= 0.0:
		return null
	var k := maxf(r.size.x / vs.x, r.size.y / vs.y)
	return Transform2D(0.0, Vector2(k, k), 0.0, r.position + (r.size - vs * k) * 0.5)


func stage_update(_t: float) -> void:
	var vp := $Show as SubViewport
	var want := Vector2i(get_viewport().get_visible_rect().size)
	if show_node and vp.size != want and want.x > 0 and want.y > 0:
		vp.size = want
	(vp as SubViewport).render_target_update_mode = SubViewport.UPDATE_ALWAYS if show_node else SubViewport.UPDATE_DISABLED
