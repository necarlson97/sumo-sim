## On the owner view's camera (ink_view.gd): hands ink_fx.gd its colour buffer (each
## pixel's frontmost hull's palette code, ink_owner.gdshader), read on the render
## thread by the ink view's opening.
extends CompositorEffect

var color := RID()
var size := Vector2i.ZERO


func _init() -> void:
	effect_callback_type = EFFECT_CALLBACK_TYPE_POST_OPAQUE


func _render_callback(_type: int, render_data: RenderData) -> void:
	var buffers := render_data.get_render_scene_buffers() as RenderSceneBuffersRD
	if buffers == null:
		return
	color = buffers.get_texture("render_buffers", "color")
	size = buffers.get_internal_size()
